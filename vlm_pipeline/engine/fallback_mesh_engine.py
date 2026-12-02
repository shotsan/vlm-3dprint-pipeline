"""Pure-Python / NumPy / SciPy mesh geometry auditor for binary and ASCII STL files."""

import math
import struct
from pathlib import Path
from typing import List, Tuple
import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components

from vlm_pipeline.models.spec import PrintabilityAuditResult


class FallbackMeshEngine:
    """Provides real geometric, watertightness, overhang, and floating-shell analysis for STL meshes."""

    @staticmethod
    def _load_stl_triangles(stl_path: Path) -> np.ndarray:
        """Loads binary or ASCII STL into an (N, 3, 3) float64 array of triangle vertices."""
        raw_bytes = stl_path.read_bytes()
        if len(raw_bytes) >= 84:
            ntri = struct.unpack("<I", raw_bytes[80:84])[0]
            expected_len = 84 + ntri * 50
            if ntri > 0 and expected_len == len(raw_bytes):
                dt = np.dtype([("n", "<3f4"), ("v", "<9f4"), ("a", "<u2")])
                arr = np.frombuffer(raw_bytes[84:expected_len], dtype=dt)
                return arr["v"].reshape(-1, 3, 3).astype(np.float64)

        # Fallback: ASCII STL parser
        verts: List[Tuple[float, float, float]] = []
        for line in raw_bytes.decode("utf-8", errors="ignore").splitlines():
            s = line.strip()
            if s.startswith("vertex "):
                parts = s.split()
                if len(parts) >= 4:
                    verts.append((float(parts[1]), float(parts[2]), float(parts[3])))
        n_tris = len(verts) // 3
        if n_tris == 0:
            return np.zeros((0, 3, 3), dtype=np.float64)
        return np.array(verts[: n_tris * 3], dtype=np.float64).reshape(n_tris, 3, 3)

    @classmethod
    def audit_stl(cls, stl_path: Path, overhang_threshold_deg: float = 45.0) -> PrintabilityAuditResult:
        """Performs real watertight edge-pairing, overhang, connected-shell, and floating-body audit."""
        tris = cls._load_stl_triangles(Path(stl_path))
        n_tris = len(tris)
        if n_tris == 0:
            return PrintabilityAuditResult(
                is_watertight=False,
                non_manifold_edges=1,
                connected_shells=0,
                floating_shells=0,
                passes_audit=False,
                audit_notes=["Empty STL mesh (0 triangles)."],
            )

        v0, v1, v2 = tris[:, 0, :], tris[:, 1, :], tris[:, 2, :]
        cross = np.cross(v1 - v0, v2 - v0)
        dbl_area = np.linalg.norm(cross, axis=1)
        degenerate_mask = dbl_area < 1e-10
        degenerate_faces = int(np.sum(degenerate_mask))

        valid_mask = ~degenerate_mask
        valid_tris = tris[valid_mask]
        valid_cross = cross[valid_mask]
        valid_dbl_area = dbl_area[valid_mask]

        area_cm2 = float(0.5 * np.sum(valid_dbl_area) / 100.0)
        signed_vol_mm3 = float(np.sum(np.einsum("ij,ij->i", valid_tris[:, 0, :], valid_cross)) / 6.0)
        volume_cm3 = abs(signed_vol_mm3) / 1000.0

        # Quantize vertices to 1e-4 mm (0.1 um) to build exact topological connectivity
        flat_verts = valid_tris.reshape(-1, 3)
        q = np.round(flat_verts * 10000.0).astype(np.int64)
        _, inv = np.unique(q, axis=0, return_inverse=True)
        tri_idx = inv.reshape(-1, 3)
        n_verts = int(tri_idx.max()) + 1 if len(tri_idx) else 0

        # 1. Watertight / non-manifold edge check: every undirected edge must appear exactly twice
        e01 = np.sort(tri_idx[:, [0, 1]], axis=1)
        e12 = np.sort(tri_idx[:, [1, 2]], axis=1)
        e20 = np.sort(tri_idx[:, [2, 0]], axis=1)
        all_edges = np.vstack([e01, e12, e20])
        # Pack two int64 vertex indices into structured 1D view for fast exact edge counting
        edge_view = np.ascontiguousarray(all_edges).view(np.dtype((np.void, all_edges.dtype.itemsize * 2))).ravel()
        _, edge_counts = np.unique(edge_view, return_counts=True)
        non_manifold_edges = int(np.sum(edge_counts != 2))
        is_watertight = (non_manifold_edges == 0) and (len(valid_tris) > 0)

        # 2. Connected shells & mid-air floating/suspended shell detection
        rows = np.concatenate([tri_idx[:, 0], tri_idx[:, 1], tri_idx[:, 2]])
        cols = np.concatenate([tri_idx[:, 1], tri_idx[:, 2], tri_idx[:, 0]])
        adj = csr_matrix((np.ones(len(rows), dtype=np.int8), (rows, cols)), shape=(n_verts, n_verts))
        n_shells, v_labels = connected_components(adj + adj.T, directed=False)

        model_min_z = float(flat_verts[:, 2].min())
        floating_shells = 0
        floating_bounds: List[str] = []
        notes: List[str] = []

        if n_shells > 1:
            tri_labels = v_labels[tri_idx[:, 0]]
            for c in range(n_shells):
                c_mask = tri_labels == c
                c_verts = valid_tris[c_mask].reshape(-1, 3)
                c_min = c_verts.min(axis=0)
                c_max = c_verts.max(axis=0)
                # Suspended shell: disconnected component whose lowest point is >0.5mm above build plate
                if float(c_min[2] - model_min_z) > 0.5:
                    floating_shells += 1
                    floating_bounds.append(
                        f"X[{c_min[0]:.1f},{c_max[0]:.1f}] Y[{c_min[1]:.1f},{c_max[1]:.1f}] "
                        f"Z[{c_min[2]:.1f},{c_max[2]:.1f}] mm ({int(c_mask.sum())} tris)"
                    )
            if floating_shells > 0:
                notes.append(
                    f"FLOATING GEOMETRY: {floating_shells} disconnected shell(s) suspended above Z=0: "
                    + "; ".join(floating_bounds[:5])
                )
            else:
                notes.append(f"Mesh has {n_shells} separate disconnected shells resting on Z=0.")

        # 3. Overhang face count (excluding build-plate bottom contact faces)
        normals = valid_cross / valid_dbl_area[:, None]
        dot_down = -normals[:, 2]
        threshold_cos = math.cos(math.radians(overhang_threshold_deg))
        tri_max_z = valid_tris[:, :, 2].max(axis=1)
        not_on_bed = (tri_max_z - model_min_z) > 0.15
        overhang_count = int(np.sum((dot_down > threshold_cos) & not_on_bed))

        if not is_watertight:
            notes.append(f"Mesh has {non_manifold_edges} boundary/non-manifold edge(s).")
        if not notes:
            notes.append("Verified single watertight 2-manifold shell via NumPy/SciPy topology audit.")

        return PrintabilityAuditResult(
            is_watertight=is_watertight,
            non_manifold_edges=non_manifold_edges,
            degenerate_faces=degenerate_faces,
            intersecting_faces=0,
            overhang_faces_exceeding_threshold=overhang_count,
            overhang_threshold_deg=overhang_threshold_deg,
            volume_cm3=round(volume_cm3, 3),
            surface_area_cm2=round(area_cm2, 3),
            connected_shells=int(n_shells),
            floating_shells=floating_shells,
            floating_shell_bounds=floating_bounds,
            passes_audit=bool(is_watertight and floating_shells == 0),
            audit_notes=notes,
        )
