"""External CLI bridge for Sculta (pure-Rust headless 3D polyhedral CAD engine).

Invokes the external `sculta` binary (`~/.local/bin/sculta` or PATH) via subprocess so
this MIT-licensed repository stays cleanly decoupled from Sculta's GPL-3.0 codebase.
Provides millisecond watertight CSG evaluation, STL/STEP export, direct STL repair &
boolean editing, printability linting, and 4-view CPU studio rendering.
"""

from dataclasses import dataclass, field
import json
import platform
import shutil
import subprocess
import tarfile
import tempfile
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional


SCULTA_RELEASE_VERSION = "v0.5.1"
SCULTA_MAX_IMPORT_FACES = 195000


@dataclass
class ScultaEvalResult:
    ok: bool
    stl_path: Optional[Path] = None
    step_path: Optional[Path] = None
    preview_png: Optional[Path] = None
    elapsed_ms: float = 0.0
    error: str = ""
    parts: Dict[str, Any] = field(default_factory=dict)
    lint_findings: List[str] = field(default_factory=list)
    lint_contacts: List[Any] = field(default_factory=list)
    raw_json: Dict[str, Any] = field(default_factory=dict)


class ScultaEngine:
    """Wrapper around the external `sculta` CLI binary."""

    _spec_cache: Optional[str] = None

    @staticmethod
    def find_binary() -> Optional[str]:
        found = shutil.which("sculta")
        if found:
            return found
        local_bin = Path.home() / ".local" / "bin" / "sculta"
        if local_bin.is_file():
            return str(local_bin)
        return None

    @classmethod
    def is_available(cls) -> bool:
        return cls.find_binary() is not None

    @classmethod
    def get_version(cls) -> Optional[str]:
        binary = cls.find_binary()
        if not binary:
            return None
        try:
            proc = subprocess.run([binary, "--version"], capture_output=True, text=True, timeout=5)
            if proc.returncode == 0:
                return proc.stdout.strip()
        except Exception:
            pass
        return None

    @classmethod
    def get_spec_reference(cls) -> str:
        """Returns the live compact Sculta-Pipe language spec directly from the installed binary."""
        if cls._spec_cache:
            return cls._spec_cache
        binary = cls.find_binary()
        if not binary:
            return ""
        try:
            proc = subprocess.run([binary, "spec"], capture_output=True, text=True, timeout=5)
            if proc.returncode == 0 and proc.stdout.strip():
                cls._spec_cache = proc.stdout.strip()
                return cls._spec_cache
        except Exception:
            pass
        return ""

    @classmethod
    def eval_script(
        cls,
        script: str,
        output_dir: Path,
        part_name: str = "sculta_model",
        allow_import_dir: Optional[Path] = None,
        render_size: int = 1024,
        export_step: bool = True,
        strict: bool = True,
        scene: bool = False,
    ) -> ScultaEvalResult:
        """Evaluates a Sculta-Pipe script into STL, optional STEP, and 4-view quad PNG with print linting."""
        binary = cls.find_binary()
        if not binary:
            return ScultaEvalResult(
                ok=False,
                error="Sculta CLI not installed. Run `vlm-print setup-sculta` to install ~/.local/bin/sculta.",
            )

        output_dir = Path(output_dir).resolve()
        output_dir.mkdir(parents=True, exist_ok=True)
        stl_path = output_dir / f"{part_name}.stl"
        step_path = output_dir / f"{part_name}.step"
        preview_png = output_dir / f"{part_name}_quad.png"

        outs = [str(stl_path)]
        if export_step:
            outs.append(str(step_path))

        cmd = [
            binary,
            "eval",
            "--unit", "mm",
            "--strict" if strict else "--no-strict",
            "--profile", "print",
            "--critique",
            "--json",
            "--out", ",".join(outs),
            "--render", str(preview_png),
            "--view", "quad",
            "--size", str(render_size),
            "--aa",
        ]
        if scene:
            cmd.append("--scene")
        run_cwd: Optional[str] = None
        if allow_import_dir and Path(allow_import_dir).exists():
            resolved_dir = str(Path(allow_import_dir).resolve())
            cmd.extend(["--allow-import-dir", resolved_dir])
            run_cwd = resolved_dir

        try:
            proc = subprocess.run(cmd, input=script, capture_output=True, text=True, timeout=60, cwd=run_cwd)
        except subprocess.TimeoutExpired:
            return ScultaEvalResult(ok=False, error="Sculta evaluation timed out after 60s.")
        except Exception as exc:
            return ScultaEvalResult(ok=False, error=f"Failed to execute Sculta CLI: {exc}")

        parsed: Dict[str, Any] = {}
        raw_out = (proc.stdout or "").strip()
        if raw_out:
            try:
                parsed = json.loads(raw_out)
            except json.JSONDecodeError:
                # Try last JSON line if stdout has prefix lines
                for line in reversed(raw_out.splitlines()):
                    line = line.strip()
                    if line.startswith("{") and line.endswith("}"):
                        try:
                            parsed = json.loads(line)
                            break
                        except json.JSONDecodeError:
                            continue

        ok = bool(proc.returncode == 0 and parsed.get("ok", False) and stl_path.exists())
        err_msg = ""
        if not ok:
            err_msg = (
                str(parsed.get("error") or "").strip()
                or (proc.stderr or "").strip()
                or raw_out[:400]
                or f"Sculta exited with code {proc.returncode}"
            )

        lint_obj = parsed.get("lint") or {}
        findings_raw = lint_obj.get("findings") or []
        lint_findings: List[str] = []
        for f in findings_raw:
            if isinstance(f, dict):
                lint_findings.append(str(f.get("message") or f.get("code") or f))
            else:
                lint_findings.append(str(f))

        return ScultaEvalResult(
            ok=ok,
            stl_path=stl_path if stl_path.exists() else None,
            step_path=step_path if step_path.exists() else None,
            preview_png=preview_png if preview_png.exists() else None,
            elapsed_ms=float(parsed.get("elapsed_ms") or 0.0),
            error=err_msg,
            parts=parsed.get("parts") or {},
            lint_findings=lint_findings,
            lint_contacts=lint_obj.get("contacts") or [],
            raw_json=parsed,
        )

    @classmethod
    def render_stl_quad(
        cls,
        stl_path: Path,
        output_png: Path,
        size: int = 1024,
    ) -> bool:
        """Renders an existing STL (<200k faces) into a fast 4-view quad studio PNG via `sculta convert`."""
        binary = cls.find_binary()
        if not binary or not Path(stl_path).exists():
            return False
        output_png = Path(output_png)
        output_png.parent.mkdir(parents=True, exist_ok=True)
        cmd = [
            binary,
            "convert",
            "--from-unit", "mm",
            "--to-unit", "mm",
            "--from-up", "z",
            "--to-up", "z",
            "--view", "quad",
            "--size", str(size),
            "--json",
            str(Path(stl_path).resolve()),
            "-o", str(output_png.resolve()),
        ]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
            return proc.returncode == 0 and output_png.exists() and output_png.stat().st_size > 1000
        except Exception:
            return False

    @classmethod
    def install_binary(cls, version: str = SCULTA_RELEASE_VERSION) -> Path:
        """Downloads and installs the official prebuilt static Sculta binary into ~/.local/bin/sculta."""
        sys_name = platform.system().lower()
        arch = platform.machine().lower()
        if sys_name == "linux":
            asset = "sculta-linux-aarch64-musl.tar.gz" if arch in ("aarch64", "arm64") else "sculta-linux-x86_64-musl.tar.gz"
        elif sys_name == "darwin":
            asset = "sculta-macos-aarch64.tar.gz" if arch in ("aarch64", "arm64") else "sculta-macos-x86_64.tar.gz"
        else:
            raise RuntimeError(f"Automatic Sculta install not supported on {sys_name}/{arch}. Download from github.com/wrong-nebula/sculta/releases.")

        url = f"https://github.com/wrong-nebula/sculta/releases/download/{version}/{asset}"
        target_dir = Path.home() / ".local" / "bin"
        target_dir.mkdir(parents=True, exist_ok=True)

        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / asset
            urllib.request.urlretrieve(url, archive)
            with tarfile.open(archive, "r:gz") as tf:
                tf.extractall(tmp)
            installed_sculta: Optional[Path] = None
            for cand in Path(tmp).rglob("*"):
                if cand.is_file() and cand.name in ("sculta", "sculta-mcp"):
                    dst = target_dir / cand.name
                    shutil.copy2(cand, dst)
                    dst.chmod(0o755)
                    if cand.name == "sculta":
                        installed_sculta = dst
            if not installed_sculta:
                raise RuntimeError("Downloaded Sculta archive did not contain 'sculta' executable.")
            return installed_sculta
