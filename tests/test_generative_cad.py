import os
import json
import pathlib
import pytest
import build123d as b3d
from vlm_pipeline.workflow.schema import GenerativeCADPlan, SketchProfile, GenerativeFeature
from vlm_pipeline.library.cad_engine import GenerativeCADBuilder, IndustrialCADBuilder
from vlm_pipeline.workflow.parametric_interpreter import DeterministicParametricInterpreter
from vlm_pipeline.workflow.compiler import AssemblyCompiler
from vlm_pipeline.library.catalog import COMPONENT_CATALOG
from vlm_pipeline.config import config

def test_catalog_exceeds_105_standards():
    """Verify that the verified engineering standards catalog exceeds 105+ parts."""
    total_parts = len(COMPONENT_CATALOG)
    assert total_parts >= 105, f"Expected >= 105 components, but found {total_parts}"
    assert total_parts >= 130, f"Expected >= 130 components with extended primitives, found {total_parts}"

    # Verify categories exist
    categories = {defn.category for defn in COMPONENT_CATALOG.values()}
    assert "primitives" in categories
    assert "fasteners" in categories
    assert "bearings" in categories
    assert "motors" in categories
    assert "structural" in categories
    assert "transmission" in categories
    assert "joinery" in categories
    assert "fluidics" in categories
    assert "electronics" in categories
    assert "dfm" in categories

def test_geometric_primitives_synthesis_and_compilation(tmp_path):
    """Test synthesis and compilation for newly expanded geometric primitives."""
    interpreter = DeterministicParametricInterpreter()
    compiler = AssemblyCompiler()

    primitives_to_test = [
        ("design a sphere with 20mm radius", "sphere_primitive"),
        ("create a torus with 30mm major radius and 6mm minor radius", "torus_primitive"),
        ("make a capsule with 12mm radius and 30mm length", "capsule_primitive"),
        ("generate a 4-sided pyramid with 25mm base radius and 35mm height", "pyramid_primitive"),
        ("create a teardrop self-supporting cylinder 20mm diameter", "teardrop_primitive"),
        ("build a symmetrical trapezoid block 50mm bottom and 25mm top", "trapezoidal_prism"),
    ]

    for prompt, expected_type in primitives_to_test:
        plan, response = interpreter.process_prompt(prompt)
        assert plan.components[0].component_type == expected_type
        artifacts = compiler.compile_to_cad(plan, pathlib.Path(tmp_path))
        assert artifacts["step"].exists()
        assert artifacts["stl"].exists()
        assert artifacts["stl"].stat().st_size > 500

def test_parametric_interpreter_detects_bird():
    interpreter = DeterministicParametricInterpreter()
    plan, response = interpreter.process_prompt("generate a 3d printable bird figurine with 90mm height and 80mm wingspan")
    assert isinstance(plan, GenerativeCADPlan)
    feat = plan.features[0]
    assert feat.operation == "ORGANIC_SHAPE"
    assert feat.organic_type == "bird_figurine"
    assert feat.organic_parameters.get("height_mm") == 90.0
    assert feat.organic_parameters.get("wingspan_mm") == 80.0
    assert "organic_bird" in response

def test_parametric_interpreter_detects_vase():
    interpreter = DeterministicParametricInterpreter()
    plan, response = interpreter.process_prompt("create a revolved vase with 120mm height and 50mm diameter")
    assert isinstance(plan, GenerativeCADPlan)
    feat = plan.features[0]
    assert feat.operation == "ORGANIC_SHAPE"
    assert feat.organic_type == "revolved_vessel"
    assert feat.organic_parameters.get("height_mm") == 120.0
    assert feat.organic_parameters.get("max_radius") == 25.0
    assert "organic_vessel" in response

def test_parametric_interpreter_detects_rose():
    interpreter = DeterministicParametricInterpreter()
    plan, response = interpreter.process_prompt("design rose flower with 60mm diameter and 40mm height")
    assert isinstance(plan, GenerativeCADPlan)
    feat = plan.features[0]
    assert feat.operation == "ORGANIC_SHAPE"
    assert feat.organic_type == "rose_flower"
    assert feat.organic_parameters.get("bloom_diameter") == 60.0
    assert feat.organic_parameters.get("height_mm") == 40.0
    assert "rose_flower" in response

def test_cad_engine_build_rose(tmp_path):
    builder = GenerativeCADBuilder()
    part = builder.build_rose_flower(bloom_diameter=50.0, height_mm=35.0, has_base=True)
    assert part is not None
    assert part.is_valid

    step_file = str(tmp_path / "rose.step")
    stl_file = str(tmp_path / "rose.stl")
    b3d.export_step(part, step_file)
    b3d.export_stl(part, stl_file)
    assert os.path.exists(step_file)
    assert os.path.exists(stl_file)
    assert os.path.getsize(stl_file) > 1000

def test_cad_engine_build_bird(tmp_path):
    builder = GenerativeCADBuilder()
    part = builder.build_organic_bird(height_mm=50.0, wingspan_mm=40.0, has_base=True)
    assert part is not None
    assert part.is_valid

    # Verify export to STEP and STL
    step_file = str(tmp_path / "bird.step")
    stl_file = str(tmp_path / "bird.stl")
    b3d.export_step(part, step_file)
    b3d.export_stl(part, stl_file)
    assert os.path.exists(step_file)
    assert os.path.exists(stl_file)
    assert os.path.getsize(stl_file) > 1000

def test_cad_engine_build_vase(tmp_path):
    builder = GenerativeCADBuilder()
    part = builder.build_revolved_vessel(height_mm=60.0, max_radius=20.0, neck_radius=12.0)
    assert part is not None
    assert part.is_valid

    step_file = str(tmp_path / "vase.step")
    stl_file = str(tmp_path / "vase.stl")
    b3d.export_step(part, step_file)
    b3d.export_stl(part, stl_file)
    assert os.path.exists(stl_file)

def test_compiler_with_generative_plan(tmp_path):
    interpreter = DeterministicParametricInterpreter()
    plan, _ = interpreter.process_prompt("bird figurine 60mm tall with 50mm wingspan")
    compiler = AssemblyCompiler()
    artifacts = compiler.compile_to_cad(plan, pathlib.Path(tmp_path))
    assert "step" in artifacts and "stl" in artifacts
    assert artifacts["step"].exists()
    assert artifacts["stl"].exists()
    assert artifacts["stl"].stat().st_size > 1000

def test_antigravity_default_provider():
    """Verify that Antigravity is configured as the default VLM provider."""
    assert config.vlm_provider == "antigravity"


def test_audit_detects_floating_suspended_shell(tmp_path):
    """Real NumPy/SciPy STL auditor must flag mid-air disconnected shells and pass single watertight solids."""
    from vlm_pipeline.engine.fallback_mesh_engine import FallbackMeshEngine
    from vlm_pipeline.workflow.schema import GenerativeCADPlan, GenerativeFeature, SketchProfile

    # 1. Clean single solid resting on Z=0
    clean_plan = GenerativeCADPlan(
        part_name="clean_column",
        description="Single connected cylinder",
        features=[
            GenerativeFeature(
                feature_id="base",
                operation="LOFT",
                boolean="BASE",
                profiles=[
                    SketchProfile(origin=[0, 0, 0], normal=[0, 0, 1], x_dir=[1, 0, 0], shape="circle", parameters={"radius": 15.0}),
                    SketchProfile(origin=[0, 0, 20], normal=[0, 0, 1], x_dir=[1, 0, 0], shape="circle", parameters={"radius": 15.0}),
                ],
            )
        ],
    )
    clean_out = AssemblyCompiler.compile_to_cad(clean_plan, pathlib.Path(tmp_path) / "clean")
    clean_audit = FallbackMeshEngine.audit_stl(clean_out["stl"])
    assert clean_audit.is_watertight is True
    assert clean_audit.connected_shells == 1
    assert clean_audit.floating_shells == 0
    assert clean_audit.passes_audit is True

    # 2. Disconnected floating solid suspended at Z=[35, 50]
    floating_plan = GenerativeCADPlan(
        part_name="floating_test",
        description="Base plus detached mid-air piece",
        features=[
            GenerativeFeature(
                feature_id="base",
                operation="LOFT",
                boolean="BASE",
                profiles=[
                    SketchProfile(origin=[0, 0, 0], normal=[0, 0, 1], x_dir=[1, 0, 0], shape="circle", parameters={"radius": 15.0}),
                    SketchProfile(origin=[0, 0, 10], normal=[0, 0, 1], x_dir=[1, 0, 0], shape="circle", parameters={"radius": 15.0}),
                ],
            ),
            GenerativeFeature(
                feature_id="spurious_floating_cap",
                operation="LOFT",
                boolean="UNION",
                profiles=[
                    SketchProfile(origin=[0, 0, 35], normal=[0, 0, 1], x_dir=[1, 0, 0], shape="circle", parameters={"radius": 8.0}),
                    SketchProfile(origin=[0, 0, 50], normal=[0, 0, 1], x_dir=[1, 0, 0], shape="circle", parameters={"radius": 8.0}),
                ],
            ),
        ],
    )
    fl_out = AssemblyCompiler.compile_to_cad(floating_plan, pathlib.Path(tmp_path) / "floating")
    fl_audit = FallbackMeshEngine.audit_stl(fl_out["stl"])
    assert fl_audit.connected_shells == 2
    assert fl_audit.floating_shells == 1
    assert fl_audit.passes_audit is False
    assert len(fl_audit.floating_shell_bounds) == 1


def test_plane_cut_honors_cut_plane():
    """PLANE_CUT must cut along the requested cut_plane (YZ cuts X < cut_offset) instead of always cutting Z."""
    from vlm_pipeline.workflow.schema import GenerativeCADPlan, GenerativeFeature, SketchProfile

    plan = GenerativeCADPlan(
        part_name="yz_cut_test",
        description="Box cut along YZ plane at X=0",
        features=[
            GenerativeFeature(
                feature_id="block",
                operation="EXTRUDE",
                boolean="BASE",
                extrude_depth=20.0,
                profiles=[
                    SketchProfile(origin=[0, 0, 0], normal=[0, 0, 1], x_dir=[1, 0, 0], shape="rectangle", parameters={"width": 40.0, "height": 20.0}),
                ],
            ),
            GenerativeFeature(
                feature_id="half_cut",
                operation="PLANE_CUT",
                cut_plane="YZ",
                cut_offset=0.0,
            ),
        ],
    )
    part = GenerativeCADBuilder.build_generative_plan(plan)
    bb = part.bounding_box()
    assert bb.min.X >= -0.1
    assert bb.max.X <= 20.1
    assert bb.min.Z >= -0.1
    assert bb.max.Z >= 19.9


def test_revolve_uses_profile_origin():
    """Off-center REVOLVE must revolve around its profile origin, not global (0, 0, 0)."""
    from vlm_pipeline.workflow.schema import GenerativeCADPlan, GenerativeFeature, SketchProfile

    plan = GenerativeCADPlan(
        part_name="offcenter_revolve_test",
        description="Revolved cylinder centered at X=30",
        features=[
            GenerativeFeature(
                feature_id="knob",
                operation="REVOLVE",
                boolean="BASE",
                revolve_axis="Z",
                revolve_angle_deg=360.0,
                profiles=[
                    SketchProfile(
                        origin=[30.0, 0.0, 0.0],
                        normal=[0.0, -1.0, 0.0],
                        x_dir=[1.0, 0.0, 0.0],
                        shape="polygon",
                        points=[(0.0, 0.0), (8.0, 0.0), (8.0, 15.0), (0.0, 15.0)],
                    )
                ],
            )
        ],
    )
    part = GenerativeCADBuilder.build_generative_plan(plan)
    bb = part.bounding_box()
    assert 21.5 <= bb.min.X <= 22.5
    assert 37.5 <= bb.max.X <= 38.5
    assert -8.5 <= bb.min.Y <= -7.5
    assert 7.5 <= bb.max.Y <= 8.5


def test_stage1_verifier_attributes_floating_feature(tmp_path):
    """Stage 1 verifier must fail and explicitly name the floating feature_id."""
    from vlm_pipeline.workflow.schema import GenerativeCADPlan, GenerativeFeature, SketchProfile
    from vlm_pipeline.workflow.verifier import CADVerifier, render_stl_4view_sheet
    from PIL import Image
    import numpy as np

    plan = GenerativeCADPlan(
        part_name="floating_attr_test",
        description="Base with floating mid-air cylinder",
        features=[
            GenerativeFeature(
                feature_id="grounded_base",
                operation="LOFT",
                boolean="BASE",
                profiles=[
                    SketchProfile(origin=[0, 0, 0], normal=[0, 0, 1], x_dir=[1, 0, 0], shape="circle", parameters={"radius": 18.0}),
                    SketchProfile(origin=[0, 0, 10], normal=[0, 0, 1], x_dir=[1, 0, 0], shape="circle", parameters={"radius": 18.0}),
                ],
            ),
            GenerativeFeature(
                feature_id="floating_ring",
                operation="LOFT",
                boolean="UNION",
                profiles=[
                    SketchProfile(origin=[0, 0, 35], normal=[0, 0, 1], x_dir=[1, 0, 0], shape="circle", parameters={"radius": 10.0}),
                    SketchProfile(origin=[0, 0, 45], normal=[0, 0, 1], x_dir=[1, 0, 0], shape="circle", parameters={"radius": 10.0}),
                ],
            ),
        ],
    )
    out = AssemblyCompiler.compile_to_cad(plan, pathlib.Path(tmp_path) / "cad")
    s1 = CADVerifier.run_stage1(out["stl"], build_report=out.get("build_report"))
    assert s1.passed is False
    assert s1.audit.floating_shells == 1
    assert any("floating_ring" in iss for iss in s1.issues)

    # Render 4-view sheet and verify red highlight pixels appear for the floating shell
    png = render_stl_4view_sheet(out["stl"], pathlib.Path(tmp_path) / "verify_4view.png")
    assert png.exists() and png.stat().st_size > 10000
    arr = np.array(Image.open(png).convert("RGB"))
    red_pixels = np.sum((arr[:, :, 0] > 140) & (arr[:, :, 1] < 80) & (arr[:, :, 2] < 80))
    assert red_pixels > 200


def test_stage1_verifier_catches_severing_difference_cut(tmp_path):
    """Stage 1 verifier must catch a DIFFERENCE cut that slices a solid into a detached floating top."""
    from vlm_pipeline.workflow.schema import GenerativeCADPlan, GenerativeFeature, SketchProfile
    from vlm_pipeline.workflow.verifier import CADVerifier

    plan = GenerativeCADPlan(
        part_name="severed_cut_test",
        description="Column sliced in half by a horizontal DIFFERENCE cut",
        features=[
            GenerativeFeature(
                feature_id="column",
                operation="LOFT",
                boolean="BASE",
                profiles=[
                    SketchProfile(origin=[0, 0, 0], normal=[0, 0, 1], x_dir=[1, 0, 0], shape="circle", parameters={"radius": 12.0}),
                    SketchProfile(origin=[0, 0, 40], normal=[0, 0, 1], x_dir=[1, 0, 0], shape="circle", parameters={"radius": 12.0}),
                ],
            ),
            GenerativeFeature(
                feature_id="bad_slice",
                operation="LOFT",
                boolean="DIFFERENCE",
                profiles=[
                    SketchProfile(origin=[0, 0, 18], normal=[0, 0, 1], x_dir=[1, 0, 0], shape="circle", parameters={"radius": 20.0}),
                    SketchProfile(origin=[0, 0, 24], normal=[0, 0, 1], x_dir=[1, 0, 0], shape="circle", parameters={"radius": 20.0}),
                ],
            ),
        ],
    )
    out = AssemblyCompiler.compile_to_cad(plan, pathlib.Path(tmp_path) / "cad")
    s1 = CADVerifier.run_stage1(out["stl"], build_report=out.get("build_report"))
    assert s1.passed is False
    assert s1.audit.floating_shells == 1
    assert any("bad_slice" in iss for iss in s1.issues)


def test_ingest_stl_and_step_renders_4view_snapshot(tmp_path, monkeypatch):
    """Importing an STL or STEP file must audit geometry, render a 4-view PNG, and auto-attach it for VLM chat."""
    from vlm_pipeline.studio import server as studio_server

    # Isolate SESSION_DIR so test never touches user's live studio workspace
    monkeypatch.setattr(studio_server, "SESSION_DIR", tmp_path)
    monkeypatch.setattr(studio_server, "ACTIVE_PLAN_FILE", tmp_path / "active_plan.json")
    (tmp_path / "cad").mkdir(parents=True, exist_ok=True)

    # Create a real STEP and STL box via build123d
    with b3d.BuildPart() as bp:
        b3d.Box(30, 20, 10)
    src_stl = tmp_path / "source_part.STL"
    src_step = tmp_path / "source_part.STEP"
    b3d.export_stl(bp.part, str(src_stl))
    b3d.export_step(bp.part, str(src_step))

    # 1. Ingest STL
    res_stl = studio_server._ingest_cad_file(src_stl, "source_part.STL")
    assert res_stl["status"] == "success"
    assert res_stl["imported"]["format"] == "STL"
    assert res_stl["imported"]["is_watertight"] is True
    assert 29.5 <= res_stl["imported"]["bbox_mm"]["size_x"] <= 30.5
    assert studio_server.state.image_path == tmp_path / "imported_4view.png"
    assert studio_server.state.image_path.exists()
    assert studio_server.state.image_path.stat().st_size > 10000

    # 2. Ingest STEP (tessellates to STL + renders 4-view PNG)
    res_step = studio_server._ingest_cad_file(src_step, "source_part.STEP")
    assert res_step["status"] == "success"
    assert res_step["imported"]["format"] == "STEP"
    assert res_step["has_step"] is True
    assert studio_server.state.stl_path.exists()
    assert studio_server.state.step_path.exists()
