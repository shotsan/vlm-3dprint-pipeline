"""Integration tests for the external Sculta Rust CAD engine bridge."""

import pathlib
import pytest

from vlm_pipeline.engine.sculta_engine import ScultaEngine
from vlm_pipeline.workflow.verifier import CADVerifier


pytestmark = pytest.mark.skipif(
    not ScultaEngine.is_available(),
    reason="Sculta CLI binary (~/.local/bin/sculta) not installed",
)


def test_sculta_eval_stl_step_and_quad_render(tmp_path):
    """Sculta-Pipe script compiles in milliseconds to watertight STL, STEP, and 4-view PNG passing Stage 1."""
    script = """
units("mm")
bracket = box(50, 34, 6)
  | bevel(vertical, 3, segs=3)
  | cut(cyl(8, 20), at=(0, 0, 0))
  | cut(cyl(1.8, 20), at=[(-18, -10, 0), (-18, 10, 0), (18, -10, 0), (18, 10, 0)])
  | align_z0(0)
assert grounded(bracket, 0)
assert connected(bracket)
"""
    res = ScultaEngine.eval_script(script, tmp_path / "out", part_name="bracket")
    assert res.ok is True, f"Sculta failed: {res.error}"
    assert res.stl_path is not None and res.stl_path.exists()
    assert res.step_path is not None and res.step_path.exists()
    assert res.preview_png is not None and res.preview_png.exists()
    assert res.stl_path.stat().st_size > 1000
    assert res.preview_png.stat().st_size > 5000

    stage1 = CADVerifier.run_stage1(res.stl_path)
    assert stage1.passed is True, f"Stage 1 failed: {stage1.issues}"
    assert stage1.audit.is_watertight is True
    assert stage1.audit.connected_shells == 1
    assert stage1.audit.floating_shells == 0


def test_sculta_assert_rejects_floating_geometry(tmp_path):
    """Inline assert connected() inside Sculta-Pipe must immediately reject floating disconnected bodies."""
    bad_script = """
units("mm")
part = box(20, 20, 5) | add(box(8, 8, 8), at=(0, 0, 25)) | align_z0(0)
assert connected(part)
"""
    res = ScultaEngine.eval_script(bad_script, tmp_path / "bad", part_name="floating")
    assert res.ok is False
    assert "assert" in res.error.lower() or "connected" in res.error.lower()


def test_sculta_direct_stl_import_repair_and_boolean_modify(tmp_path):
    """Sculta must directly load an existing STL, heal it, perform watertight boolean edits, and pass Stage 1."""
    base_script = """
units("mm")
base = box(40, 26, 6) | align_z0(0)
assert grounded(base, 0)
"""
    base_res = ScultaEngine.eval_script(base_script, tmp_path / "base", part_name="orig_part")
    assert base_res.ok is True and base_res.stl_path is not None

    mod_script = f"""
units("mm")
modified = load("{base_res.stl_path.name}", yup=false)
  | repair()
  | add(box(12, 12, 12), at=(10, 0, 6))
  | cut(cyl(2.5, 30), at=(10, 0, 6))
  | align_z0(0)
assert grounded(modified, 0)
assert connected(modified)
"""
    mod_res = ScultaEngine.eval_script(
        mod_script,
        tmp_path / "mod",
        part_name="modified_part",
        allow_import_dir=base_res.stl_path.parent,
    )
    assert mod_res.ok is True, f"STL modify failed: {mod_res.error}"
    stage1 = CADVerifier.run_stage1(mod_res.stl_path)
    assert stage1.passed is True
    assert stage1.audit.is_watertight is True
    assert stage1.audit.floating_shells == 0
    assert stage1.bbox_mm["size_z"] > 11.5


def test_server_extract_and_compile_sculta_staging(tmp_path, monkeypatch):
    """Studio server extracts ```sculta blocks and compiles them cleanly into isolated staging."""
    from vlm_pipeline.studio import server as studio_server

    monkeypatch.setattr(studio_server, "SESSION_DIR", tmp_path)
    (tmp_path / "cad").mkdir(parents=True, exist_ok=True)

    reply = (
        "Here is a 40mm mounting plate with a center bore.\n"
        "```sculta\n"
        "units(\"mm\")\n"
        "mount_plate = box(40, 40, 5) | bevel(vertical, 2) | cut(cyl(6, 12)) | align_z0(0)\n"
        "assert grounded(mount_plate, 0)\n"
        "assert connected(mount_plate)\n"
        "```\n"
    )
    prose, code = studio_server._extract_sculta_block(reply)
    assert "40mm mounting plate" in prose
    assert code is not None and "mount_plate" in code

    cand = studio_server._compile_sculta_candidate_to_staging(code, attempt_idx=1)
    assert cand["stage1"].passed is True
    assert cand["telemetry"]["engine"] == "sculta"
    assert cand["telemetry"]["part_name"] == "mount_plate"
    assert cand["preview_png"].exists()
