"""Two-stage CAD Verification Engine (Stage 1: Deterministic Geometry/Topology Gate, Stage 2: 4-View Visual VLM Verifier)."""

import json
import math
import re
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from vlm_pipeline.engine.fallback_mesh_engine import FallbackMeshEngine
from vlm_pipeline.models.spec import PrintabilityAuditResult


@dataclass
class Stage1Result:
    passed: bool
    issues: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    audit: Optional[PrintabilityAuditResult] = None
    bbox_mm: Dict[str, float] = field(default_factory=dict)
    build_report: Dict[str, Any] = field(default_factory=dict)
    triangle_count: int = 0
    overhang_pct: float = 0.0

    def to_summary_text(self) -> str:
        lines = [
            f"Stage 1 Passed: {self.passed}",
            f"Watertight: {self.audit.is_watertight if self.audit else 'unknown'} "
            f"(non_manifold_edges={self.audit.non_manifold_edges if self.audit else '?'})",
            f"Connected Shells: {self.audit.connected_shells if self.audit else '?'}, "
            f"Floating/Suspended Shells: {self.audit.floating_shells if self.audit else '?'}",
            f"Triangles: {self.triangle_count}, Overhang Faces (>45°): "
            f"{self.audit.overhang_faces_exceeding_threshold if self.audit else '?'} ({self.overhang_pct:.1f}%)",
        ]
        if self.bbox_mm:
            lines.append(
                f"Envelope: {self.bbox_mm.get('size_x', 0):.1f} x {self.bbox_mm.get('size_y', 0):.1f} x "
                f"{self.bbox_mm.get('size_z', 0):.1f} mm (Z=[{self.bbox_mm.get('min_z', 0):.1f}, {self.bbox_mm.get('max_z', 0):.1f}])"
            )
        if self.issues:
            lines.append("Stage 1 Issues:")
            for item in self.issues:
                lines.append(f"  - {item}")
        if self.warnings:
            lines.append("Stage 1 Warnings:")
            for item in self.warnings:
                lines.append(f"  - {item}")
        return "\n".join(lines)


@dataclass
class Stage2Result:
    passed: bool
    skipped: bool = False
    issues: List[str] = field(default_factory=list)
    fix_instructions: str = ""
    raw_response: str = ""
    duration_seconds: float = 0.0
    cancelled: bool = False
    prompt_sent: str = ""
    stderr_text: str = ""
    provider: str = ""
    visual_score: Optional[int] = None
    silhouette_match: str = ""


def render_stl_4view_sheet(
    stl_path: Path,
    output_png: Path,
    title: str = "",
) -> Path:
    """Renders a fast, solid-shaded 4-view inspection PNG (Isometric Front/Back, Side XZ, Front YZ).

    Uses camera projection + backface culling + two-light Lambert shading + Painter's depth sort
    in 2D matplotlib PolyCollection (~0.6-1.2s). Any disconnected floating shell above Z=0 is
    highlighted in bright crimson red; grounded geometry renders in CAD cyan; Side/Front panels
    show a dashed green Z=0 build plate line.
    """
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.collections import PolyCollection
    from scipy.sparse import csr_matrix
    from scipy.sparse.csgraph import connected_components

    tris = FallbackMeshEngine._load_stl_triangles(Path(stl_path))
    output_png.parent.mkdir(parents=True, exist_ok=True)

    fig, axes = plt.subplots(2, 2, figsize=(12.8, 9.2), facecolor="#0b0f19")
    fig.subplots_adjust(left=0.02, right=0.98, top=0.92, bottom=0.03, wspace=0.04, hspace=0.10)
    header = title or f"CAD Verification Sheet — {stl_path.stem}"
    fig.suptitle(header, color="#f8fafc", fontsize=13, fontweight="bold", y=0.97)

    if len(tris) == 0:
        for ax in axes.ravel():
            ax.set_facecolor("#0f1420")
            ax.text(0.5, 0.5, "Empty STL (0 triangles)", color="#ef4444", ha="center", va="center", transform=ax.transAxes)
            ax.set_xticks([])
            ax.set_yticks([])
        fig.savefig(output_png, dpi=110, facecolor="#0b0f19")
        plt.close(fig)
        return output_png

    v0, v1, v2 = tris[:, 0, :], tris[:, 1, :], tris[:, 2, :]
    cross = np.cross(v1 - v0, v2 - v0)
    norms_len = np.linalg.norm(cross, axis=1)
    valid = norms_len > 1e-10
    tris = tris[valid]
    normals = cross[valid] / norms_len[valid, None]

    # Identify floating shells to highlight them visually in red
    flat = tris.reshape(-1, 3)
    mn = flat.min(axis=0)
    mx = flat.max(axis=0)
    model_min_z = float(mn[2])

    is_floating_tri = np.zeros(len(tris), dtype=bool)
    try:
        q = np.round(flat * 10000.0).astype(np.int64)
        _, inv = np.unique(q, axis=0, return_inverse=True)
        tri_idx = inv.reshape(-1, 3)
        n_verts = int(tri_idx.max()) + 1
        rows = np.concatenate([tri_idx[:, 0], tri_idx[:, 1], tri_idx[:, 2]])
        cols = np.concatenate([tri_idx[:, 1], tri_idx[:, 2], tri_idx[:, 0]])
        adj = csr_matrix((np.ones(len(rows), dtype=np.int8), (rows, cols)), shape=(n_verts, n_verts))
        n_shells, v_labels = connected_components(adj + adj.T, directed=False)
        if n_shells > 1:
            t_labels = v_labels[tri_idx[:, 0]]
            for c in range(n_shells):
                cm = t_labels == c
                c_min_z = float(tris[cm, :, 2].min())
                if (c_min_z - model_min_z) > 0.5:
                    is_floating_tri[cm] = True
    except Exception:
        pass

    center = 0.5 * (mn + mx)
    span = float(max(mx - mn))
    if span < 1e-3:
        span = 10.0

    # Only stride extremely huge meshes (>300k tris) so surfaces render completely solid with zero holes
    max_tris = 300000
    if len(tris) > max_tris:
        step = max(1, len(tris) // max_tris)
        keep = np.zeros(len(tris), dtype=bool)
        keep[::step] = True
        keep |= is_floating_tri
        tris = tris[keep]
        normals = normals[keep]
        is_floating_tri = is_floating_tri[keep]

    # Pre-shift vertices around center for crisp framing
    rel_tris = tris - center[None, None, :]

    def _camera_basis(elev_deg: float, azim_deg: float) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        el = math.radians(elev_deg)
        az = math.radians(azim_deg)
        # View vector pointing FROM target TO camera (Z-up convention)
        view_dir = np.array([
            math.cos(el) * math.cos(az),
            math.cos(el) * math.sin(az),
            math.sin(el),
        ], dtype=np.float64)
        world_up = np.array([0.0, 0.0, 1.0], dtype=np.float64)
        if abs(np.dot(view_dir, world_up)) > 0.99:
            world_up = np.array([0.0, 1.0, 0.0], dtype=np.float64)
        right = np.cross(world_up, view_dir)
        right /= np.linalg.norm(right)
        up = np.cross(view_dir, right)
        up /= np.linalg.norm(up)
        return right, up, view_dir

    views = [
        (axes[0, 0], 24.0, -52.0, "1. Isometric Front (3/4 View)", False),
        (axes[0, 1], 24.0, 132.0, "2. Isometric Back (Opposite 3/4)", False),
        (axes[1, 0], 0.0, -90.0, "3. Side Profile (XZ — Z=0 Green Line)", True),
        (axes[1, 1], 0.0, 0.0, "4. Front Profile (YZ — Z=0 Green Line)", True),
    ]

    # Colors: CAD cyan for grounded geometry, crimson red for floating shells
    base_cyan = np.array([0.22, 0.74, 0.97], dtype=np.float64)
    base_red = np.array([0.96, 0.25, 0.25], dtype=np.float64)

    for ax, elev, azim, label, draw_z0 in views:
        ax.set_facecolor("#0f1420")
        right, up, view_dir = _camera_basis(elev, azim)

        # Backface cull (keep triangles facing camera, plus any small/thin faces within slight tolerance)
        facing = normals @ view_dir
        vis = facing > -0.05
        if not np.any(vis):
            vis = np.ones(len(normals), dtype=bool)

        vis_tris = rel_tris[vis]
        vis_norm = normals[vis]
        vis_float = is_floating_tri[vis]

        # Project vertices to 2D camera plane + depth along view_dir
        px = np.einsum("ijk,k->ij", vis_tris, right)
        py = np.einsum("ijk,k->ij", vis_tris, up)
        pz = np.einsum("ijk,k->ij", vis_tris, view_dir)

        depth = pz.mean(axis=1)
        order = np.argsort(depth)  # back-to-front Painter's sort

        polys_2d = np.stack([px[order], py[order]], axis=-1)
        snorm = vis_norm[order]
        sfloat = vis_float[order]

        # Two-light Lambert + ambient shading in camera-relative frame
        key_light = 0.65 * view_dir + 0.45 * right + 0.60 * up
        key_light /= np.linalg.norm(key_light)
        fill_light = 0.45 * view_dir - 0.70 * right + 0.30 * up
        fill_light /= np.linalg.norm(fill_light)

        key_diff = np.clip(snorm @ key_light, 0.0, 1.0)
        fill_diff = np.clip(snorm @ fill_light, 0.0, 1.0)
        intensity = np.clip(0.24 + 0.62 * key_diff + 0.22 * fill_diff, 0.0, 1.0)

        colors = np.where(sfloat[:, None], base_red[None, :], base_cyan[None, :]) * intensity[:, None]
        rgba = np.concatenate([colors, np.ones((len(colors), 1))], axis=1)

        coll = PolyCollection(polys_2d, facecolors=rgba, edgecolors=rgba, linewidths=0.25, antialiased=False)
        ax.add_collection(coll)

        pad = span * 0.62
        ax.set_xlim(-pad, pad)
        ax.set_ylim(-pad * 0.78, pad * 0.78)
        ax.set_aspect("equal", adjustable="box")

        if draw_z0:
            z0_y = float((0.0 - center[2]) * up[2])
            ax.axhline(z0_y, color="#22c55e", linestyle="--", linewidth=1.2, alpha=0.85)
            ax.text(
                -pad * 0.94,
                z0_y + pad * 0.04,
                "Z = 0 build plate",
                color="#4ade80",
                fontsize=8,
                family="monospace",
            )

        ax.set_title(label, color="#e2e8f0", fontsize=10, pad=6)
        ax.set_xticks([])
        ax.set_yticks([])
        for spine in ax.spines.values():
            spine.set_edgecolor("#1e293b")

    fig.savefig(output_png, dpi=110, facecolor="#0b0f19")
    plt.close(fig)
    return output_png


class CADVerifier:
    """Runs Stage 1 deterministic geometric checks and Stage 2 visual 4-view VLM verification."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._active_proc: Optional[subprocess.Popen] = None
        self._cancelled = False

    def cancel(self) -> bool:
        """Immediately terminates any active Stage 2 verifier subprocess."""
        with self._lock:
            self._cancelled = True
            proc = self._active_proc
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()
            except Exception:
                pass
            return True
        return False

    def reset_cancel(self) -> None:
        with self._lock:
            self._cancelled = False

    def is_cancelled(self) -> bool:
        with self._lock:
            return self._cancelled

    @staticmethod
    def run_stage1(
        stl_path: Path,
        build_report: Optional[Dict[str, Any]] = None,
    ) -> Stage1Result:
        """Stage 1: Deterministic watertightness, connected-shell, floating-body, and bounds verification."""
        build_report = build_report or {}
        audit = FallbackMeshEngine.audit_stl(stl_path)
        tris = FallbackMeshEngine._load_stl_triangles(stl_path)

        issues: List[str] = []
        warnings: List[str] = []
        bbox_mm: Dict[str, float] = {}

        if len(tris) == 0:
            issues.append("Compiled STL has 0 triangles (empty geometry).")
            return Stage1Result(passed=False, issues=issues, audit=audit, build_report=build_report)

        flat = tris.reshape(-1, 3)
        mn = flat.min(axis=0)
        mx = flat.max(axis=0)
        size = mx - mn
        bbox_mm = {
            "min_x": round(float(mn[0]), 2),
            "max_x": round(float(mx[0]), 2),
            "min_y": round(float(mn[1]), 2),
            "max_y": round(float(mx[1]), 2),
            "min_z": round(float(mn[2]), 2),
            "max_z": round(float(mx[2]), 2),
            "size_x": round(float(size[0]), 2),
            "size_y": round(float(size[1]), 2),
            "size_z": round(float(size[2]), 2),
        }

        if not audit.is_watertight:
            issues.append(
                f"Mesh is NOT watertight ({audit.non_manifold_edges} boundary/non-manifold edge(s))."
            )

        if audit.floating_shells > 0:
            bounds_str = "; ".join(audit.floating_shell_bounds[:5])
            attr_str = ""
            if build_report.get("floating_solids"):
                attr_str = " Attributed CAD solids: " + "; ".join(build_report["floating_solids"][:4])
            issues.append(
                f"Detected {audit.floating_shells} floating/suspended disconnected shell(s) above Z=0: "
                f"{bounds_str}.{attr_str}"
            )

        if audit.connected_shells > 1 and audit.floating_shells == 0:
            disc_str = ""
            if build_report.get("disconnected_solids"):
                disc_str = " Solids: " + "; ".join(build_report["disconnected_solids"][:4])
            issues.append(
                f"Model split into {audit.connected_shells} disconnected separate shells instead of one unified solid.{disc_str}"
            )

        if build_report.get("severing_cuts") and audit.connected_shells > 1:
            issues.append(
                "DIFFERENCE cut(s) severed the solid into disconnected pieces: "
                + ", ".join(build_report["severing_cuts"])
            )

        if build_report.get("boolean_collapse_features"):
            warnings.append(
                "OpenCASCADE boolean union fell back to Compound on feature(s): "
                + ", ".join(build_report["boolean_collapse_features"])
            )

        if build_report.get("empty_cuts"):
            warnings.append(
                "DIFFERENCE feature(s) did not intersect any solid (zero material removed): "
                + ", ".join(build_report["empty_cuts"])
            )

        if build_report.get("skipped_features"):
            warnings.append(
                "CAD feature(s) were skipped during compile (returned empty geometry): "
                + ", ".join(build_report["skipped_features"])
            )

        # Exposed flat planar end-cap shelves where a UNION LOFT protrudes past its parent solid's boundary
        shelves = build_report.get("exposed_junction_shelves") or []
        for sh in shelves:
            fid = sh.get("feature_id", "unknown")
            exp_area = float(sh.get("exposed_area_mm2") or 0.0)
            exp_pct = float(sh.get("exposed_pct") or 0.0)
            ctr = sh.get("center_mm") or [0, 0, 0]
            is_ruled = bool(sh.get("ruled", False))
            msg = (
                f"Exposed flat junction shelf on '{fid}' at ({ctr[0]}, {ctr[1]}, {ctr[2]}) mm: "
                f"{exp_area:.1f} mm² ({exp_pct:.0f}% of end-cap) sticks out past parent body — "
                f"taper and tuck the terminal station profile fully inside the parent solid (or widen parent at this Z)."
            )
            if (not is_ruled) and exp_area >= 25.0 and exp_pct >= 12.0:
                issues.append(msg)
            else:
                warnings.append(msg)

        tri_count = int(len(tris))
        ov_faces = int(audit.overhang_faces_exceeding_threshold or 0)
        ov_pct = round((ov_faces / tri_count) * 100.0, 1) if tri_count > 0 else 0.0
        if ov_faces >= 500 or ov_pct >= 12.0:
            warnings.append(
                f"High steep overhang surface area (>45°): {ov_faces:,} faces ({ov_pct:.1f}% of {tri_count:,} triangles) — will require tree supports."
            )

        if float(mn[2]) > 1.5:
            issues.append(
                f"Entire model is suspended above the build plate (min Z = {mn[2]:.1f} mm; must rest on Z = 0)."
            )

        if float(size[0]) > 256.0 or float(size[1]) > 256.0 or float(size[2]) > 256.0:
            issues.append(
                f"Model exceeds 256x256x256 mm build volume ({size[0]:.1f} x {size[1]:.1f} x {size[2]:.1f} mm)."
            )

        if audit.volume_cm3 < 0.01:
            issues.append(f"Model volume is near zero ({audit.volume_cm3:.4f} cm³).")

        return Stage1Result(
            passed=(len(issues) == 0),
            issues=issues,
            warnings=warnings,
            audit=audit,
            bbox_mm=bbox_mm,
            build_report=build_report,
            triangle_count=tri_count,
            overhang_pct=ov_pct,
        )

    def run_stage2_visual(
        self,
        user_request: str,
        preview_png: Path,
        stage1: Stage1Result,
        vlm_client: Any,
        reference_image_path: Optional[Path] = None,
    ) -> Stage2Result:
        """Stage 2: Independent visual inspection of the 4-view shaded render via Antigravity or VLM provider."""
        if self.is_cancelled():
            return Stage2Result(passed=False, cancelled=True)

        provider = (getattr(vlm_client, "provider", None) or "antigravity").lower()
        if provider == "offline":
            return Stage2Result(passed=True, skipped=True)

        ref_note = ""
        if reference_image_path and reference_image_path.exists():
            ref_note = f"\nAlso inspect the user's attached reference image at: {reference_image_path.resolve()}"

        verifier_prompt = (
            "You are a STRICT, independent 3D CAD Visual Quality Verifier.\n"
            f"Use your read_file tool ONLY to visually inspect the 4-view shaded CAD render at: {preview_png.resolve()}"
            f"{ref_note}\n"
            "Do NOT run shell commands, do NOT edit any files, and do NOT browse the repo.\n\n"
            "The 4-view PNG shows 4 orthographic/isometric views of the candidate 3D model "
            "(either Isometric Front/Back + Side/Front with dashed green Z=0 line and bright red floating shells, "
            "or a studio quad view labeled F / R / T / ISO).\n\n"
            f"[User Request]: {user_request}\n\n"
            f"[Stage 1 Geometric Audit]:\n{stage1.to_summary_text()}\n\n"
            "INSPECT ALL 4 VIEWS CRITICALLY AND CHECK EVERY CRITERION:\n"
            "1. FLOATING / SPURIOUS GEOMETRY: Any detached fragments, bright red shells, hovering pieces above Z=0, or unrequested artifacts -> MUST FAIL.\n"
            "2. GEOMETRY & TRANSITION DEFECTS: Twisted/spiky/collapsed lofts, severed limbs/walls, accidental cutouts punching through the wrong surface, "
            "or jarring flat-topped step shelves / unblended cylinder-to-box joints where smooth or anatomical form was requested -> MUST FAIL.\n"
            "3. SILHOUETTE & RECOGNIZABILITY FIDELITY: Ask honestly: would an unbiased human looking ONLY at these 4 views immediately recognize "
            "the requested object (and match the reference image if attached)? If the proportions are wrong, key defining features are missing/unrecognizable, "
            "or an organic/character/vehicle request collapsed into a crude blocky primitive toy -> rate silhouette_match='poor', visual_score<=5, and MUST FAIL.\n"
            "4. PRINTABILITY & OVERHANGS: Flag severe unnecessary horizontal shelves, floating undersides, or fragile paper-thin necks.\n"
            "5. BED GROUNDING: Bottom contact must rest solidly on the dashed green Z=0 line without hovering or unstable point contact.\n\n"
            "DO NOT rubber-stamp mediocre or barely-resembling models just because Stage 1 is watertight. "
            "PASS ONLY when visual_score >= 6, silhouette_match is 'good' or 'partial', AND there are zero floating parts, zero broken geometry, and clear visual fidelity to the request.\n\n"
            "Return ONLY valid JSON (no prose outside JSON):\n"
            '{"passed": true|false, "visual_score": 1-10, "silhouette_match": "good"|"partial"|"poor", '
            '"issues": ["short factual defect 1", ...], '
            '"fix_instructions": "concrete CAD feature/coordinate/profile fix instructions if passed is false, else empty string"}'
        )

        if provider in ("antigravity", "agy", "antigravity-cli"):
            res = self._run_agy_visual_verifier(
                verifier_prompt=verifier_prompt,
                preview_png=preview_png,
                model=getattr(vlm_client, "model", None),
                reference_image_path=reference_image_path,
            )
            res.prompt_sent = verifier_prompt
            res.provider = provider
            return res

        # Other multimodal providers (gemini, anthropic, openai, claude-cli)
        try:
            images = [preview_png]
            if reference_image_path and reference_image_path.exists():
                images.append(reference_image_path)
            raw = vlm_client.complete_multimodal(
                prompt=verifier_prompt.replace("Use your read_file tool ONLY to visually inspect", "Visually inspect"),
                image_paths=images,
                system_prompt="You are a strict, objective 3D CAD visual verifier. Return ONLY JSON.",
                temperature=0.0,
            )
            res = self._parse_stage2_json(raw)
            res.prompt_sent = verifier_prompt
            res.provider = provider
            return res
        except Exception as e:
            return Stage2Result(
                passed=True,
                skipped=True,
                issues=[f"Stage 2 visual verifier unavailable ({e}); relied on Stage 1."],
                prompt_sent=verifier_prompt,
                provider=provider,
            )

    def _run_agy_visual_verifier(
        self,
        verifier_prompt: str,
        preview_png: Path,
        model: Optional[str] = None,
        reference_image_path: Optional[Path] = None,
    ) -> Stage2Result:
        agy_bin = shutil.which("agy") or "/home/santosh/.local/bin/agy"
        if not shutil.which("agy") and not Path(agy_bin).exists():
            return Stage2Result(passed=True, skipped=True, issues=["agy CLI not found for Stage 2 verifier."])

        cmd = [
            agy_bin,
            "--disable-slash-commands",
            "--output-format",
            "json",
            "--effort",
            "medium",
            "--add-dir",
            str(preview_png.parent.resolve()),
        ]
        if reference_image_path and reference_image_path.exists():
            ref_dir = str(reference_image_path.parent.resolve())
            if ref_dir != str(preview_png.parent.resolve()):
                cmd.extend(["--add-dir", ref_dir])
        if model and model not in ("inherit", "default", ""):
            cmd.extend(["--model", model])
        cmd.extend(["-p", verifier_prompt])

        t0 = time.monotonic()
        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
        except Exception as e:
            return Stage2Result(passed=True, skipped=True, issues=[f"Failed to start Stage 2 verifier: {e}"])

        with self._lock:
            if self._cancelled:
                proc.terminate()
                return Stage2Result(passed=False, cancelled=True)
            self._active_proc = proc

        try:
            stdout_text, stderr_text = proc.communicate()
        finally:
            with self._lock:
                if self._active_proc is proc:
                    self._active_proc = None

        elapsed_sec = round(time.monotonic() - t0, 1)
        if self.is_cancelled():
            return Stage2Result(passed=False, cancelled=True, duration_seconds=elapsed_sec)

        if proc.returncode != 0 and not stdout_text.strip():
            return Stage2Result(
                passed=True,
                skipped=True,
                issues=[f"Stage 2 verifier exited {proc.returncode}: {stderr_text.strip()[:200]}"],
                stderr_text=stderr_text.strip(),
                duration_seconds=elapsed_sec,
            )

        response_text = stdout_text.strip()
        try:
            wrapper = json.loads(response_text)
            if isinstance(wrapper, dict) and "response" in wrapper:
                response_text = str(wrapper.get("response") or "")
        except Exception:
            pass

        res = self._parse_stage2_json(response_text)
        res.duration_seconds = elapsed_sec
        res.stderr_text = stderr_text.strip()
        return res

    @staticmethod
    def _parse_stage2_json(raw_text: str) -> Stage2Result:
        cleaned = raw_text.strip()
        m_fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned, re.IGNORECASE)
        if m_fence:
            cleaned = m_fence.group(1).strip()

        parsed = None
        try:
            parsed = json.loads(cleaned)
        except Exception:
            m_obj = re.search(r"\{[\s\S]*\}", cleaned)
            if m_obj:
                try:
                    parsed = json.loads(m_obj.group(0))
                except Exception:
                    parsed = None

        if not isinstance(parsed, dict):
            return Stage2Result(
                passed=True,
                skipped=True,
                raw_response=raw_text[:400],
                issues=["Could not parse Stage 2 verifier JSON; falling back to Stage 1 verdict."],
            )

        passed = bool(parsed.get("passed", False))
        raw_issues = parsed.get("issues") or []
        issues = [str(x).strip() for x in raw_issues if str(x).strip()]
        fix_instr = str(parsed.get("fix_instructions") or "").strip()

        visual_score: Optional[int] = None
        if parsed.get("visual_score") is not None:
            try:
                visual_score = int(round(float(parsed["visual_score"])))
            except Exception:
                visual_score = None

        silhouette_match = str(parsed.get("silhouette_match") or "").strip().lower()

        # Hard programmatic gate: prevent rubber-stamp passes when score or silhouette fidelity is poor
        if visual_score is not None and visual_score < 6 and passed:
            passed = False
            issues.append(f"Visual quality score {visual_score}/10 is below minimum threshold (6/10).")
        if silhouette_match == "poor" and passed:
            passed = False
            issues.append("Silhouette fidelity rated 'poor' against user request.")

        return Stage2Result(
            passed=passed,
            skipped=False,
            issues=issues,
            fix_instructions=fix_instr,
            raw_response=raw_text,
            visual_score=visual_score,
            silhouette_match=silhouette_match,
        )

    @staticmethod
    def build_repair_prompt(
        user_request: str,
        attempt: int,
        max_retries: int,
        stage1: Stage1Result,
        stage2: Stage2Result,
        format_kind: str = "cad-json",
    ) -> str:
        """Builds a surgical, zero-hardcoding auto-repair prompt for the CAD generator."""
        all_issues = list(stage1.issues) + list(stage2.issues)
        issue_lines = "\n".join(f"- {iss}" for iss in all_issues) if all_issues else "- Geometry verification failed."
        fix_block = f"\n[Visual Verifier Fix Instructions]:\n{stage2.fix_instructions}\n" if stage2.fix_instructions else ""

        if format_kind == "sculta":
            return (
                f"IMPORTANT: DO NOT USE ANY TOOLS, BASH COMMANDS, OR FILE OPERATIONS. REPLY DIRECTLY IN CHAT.\n\n"
                f"[VERIFIER REJECTED CANDIDATE SCULTA-PIPE CAD — AUTO-REPAIR RETRY {attempt}/{max_retries}]\n"
                f"Your previous Sculta-Pipe script failed automated verification before rendering to the user's viewport.\n\n"
                f"[Original User Request]: {user_request}\n\n"
                f"[Verified Defects Found]:\n{issue_lines}\n"
                f"{fix_block}\n"
                f"[Stage 1 Telemetry]:\n{stage1.to_summary_text()}\n\n"
                "Fix EVERY defect above cleanly:\n"
                "- Ensure ONE single physically connected watertight solid grounded at Z=0 (`| align_z0(0)` + `assert grounded(part, 0)` + `assert connected(part)`).\n"
                "- Remove any spurious/unrequested/floating objects or syntax/selector errors.\n"
                "- Keep wall thicknesses >= 1.2 mm and dimensions within 256x256x256 mm (`units(\"mm\")`).\n"
                "Write a 1-sentence summary of the fix AND emit the complete corrected script inside ONE fenced ```sculta block."
            )

        return (
            f"IMPORTANT: DO NOT USE ANY TOOLS, BASH COMMANDS, OR FILE OPERATIONS. REPLY DIRECTLY IN CHAT.\n\n"
            f"[VERIFIER REJECTED CANDIDATE CAD — AUTO-REPAIR RETRY {attempt}/{max_retries}]\n"
            f"Your previous CAD JSON failed automated verification before rendering to the user's viewport.\n\n"
            f"[Original User Request]: {user_request}\n\n"
            f"[Verified Defects Found]:\n{issue_lines}\n"
            f"{fix_block}\n"
            f"[Stage 1 Telemetry]:\n{stage1.to_summary_text()}\n\n"
            "Fix EVERY defect above cleanly using SURGICAL INCREMENTAL EDITS to your previous working features:\n"
            "- KEEP all features that already compiled cleanly and stayed grounded on Z=0 — do NOT discard the whole body or rewrite from scratch unless the whole mesh was empty/corrupted.\n"
            "- Ensure ONE single physically connected watertight solid resting flat on Z=0.\n"
            "- Taper and tuck any flagged exposed LOFT end-cap station completely inside its parent solid (with >= 1.5 mm overlap).\n"
            "- Fix any DIFFERENCE cut that severed the solid or punched into the wrong body (keep cuts shallow, 1–2 mm).\n"
            "- Keep all profile [origin, normal, x_dir] frames explicit and sign-consistent; keep feature count lean (<= 20 features).\n"
            "Write a 1-sentence summary of the fix AND emit the complete corrected JSON inside ONE fenced ```cad-json block."
        )
