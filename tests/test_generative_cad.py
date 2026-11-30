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
