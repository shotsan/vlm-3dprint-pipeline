"""Model Context Protocol (MCP) Server for the VLM 3D Printing Pipeline.

Connects Antigravity (agy) and Claude Code directly to the deterministic CAD engine,
119+ engineering component catalog, continuous generative sketch/loft builder,
headless OrcaSlicer FDM slicing, and Bambu Lab P1S 3D printer hardware.
"""

import json
from pathlib import Path
from typing import Dict, Any, Optional

from vlm_pipeline.pipeline import VLM3DPrintPipeline
from vlm_pipeline.vision.analyzer import VisualAnalyzer
from vlm_pipeline.engine.blender_headless import HeadlessBlenderRunner
from vlm_pipeline.engine.fallback_mesh_engine import FallbackMeshEngine
from vlm_pipeline.slicer.orca_slicer import HeadlessSlicer
from vlm_pipeline.bambu.controller import BambuPrinterController
from vlm_pipeline.workflow.parametric_interpreter import DeterministicParametricInterpreter
from vlm_pipeline.workflow.compiler import AssemblyCompiler
from vlm_pipeline.library.catalog import COMPONENT_CATALOG
from vlm_pipeline.config import config


def start_mcp_server():
    """Starts the FastMCP server over standard I/O."""
    try:
        from mcp.server.fastmcp import FastMCP
    except ImportError:
        print("Error: `mcp` library not installed. Install via `pip install mcp`.")
        return

    mcp = FastMCP("Bambu-VLM-Print-Pipeline")

    @mcp.tool()
    def synthesize_cad_model(prompt: str, mode: str = "generative", output_dir: str = "./output/studio_active") -> str:
        """Synthesizes deterministic CAD geometry from a natural language request.
        
        Args:
            prompt: Design description or dimensions.
            mode: Modeling mode ('generative' for freeform B-splines, 'assembly' for precision CSG, 'hybrid' for organic on plinth).
            output_dir: Target output directory (defaults to shared studio session).
        
        Outputs directly to the shared Web Studio active workspace so the 3D viewport updates live.
        Returns paths to the generated B-Rep STEP and watertight 2-manifold STL.
        """
        interpreter = DeterministicParametricInterpreter()
        plan, explanation = interpreter.process_prompt(prompt, mode=mode)

        out_path = Path(output_dir)
        compiler = AssemblyCompiler()
        artifacts = compiler.compile_to_cad(plan, out_path)

        # Audit generated STL
        stl_path = artifacts.get("stl")
        dfm_report = {}
        if stl_path and stl_path.exists():
            audit = FallbackMeshEngine.audit_stl(stl_path)
            dfm_report = audit.model_dump()

        result = {
            "status": "success",
            "explanation": explanation,
            "part_name": getattr(plan, "part_name", "model"),
            "step_path": str(artifacts.get("step")),
            "stl_path": str(artifacts.get("stl")),
            "plan_json": plan.model_dump_json() if hasattr(plan, "model_dump_json") else json.dumps(plan),
            "dfm_audit": dfm_report,
            "viewport_url": "http://127.0.0.1:8000"
        }
        return json.dumps(result, indent=2)

    @mcp.tool()
    def iterate_cad_model(feedback: str, mode: str = "generative", current_plan_json: Optional[str] = None, output_dir: str = "./output/studio_active") -> str:
        """Iteratively modifies an existing CAD design based on feedback and updates the 3D viewport.
        
        Args:
            feedback: Natural language revision request.
            mode: Modeling mode ('generative' for freeform B-splines, 'assembly' for precision CSG, 'hybrid' for organic on plinth).
            current_plan_json: Optional previous plan JSON.
            output_dir: Output workspace directory.
        """
        out_path = Path(output_dir)
        current_plan = None
        if current_plan_json:
            try:
                p_dict = json.loads(current_plan_json)
                if "features" in p_dict:
                    from vlm_pipeline.workflow.schema import GenerativeCADPlan
                    current_plan = GenerativeCADPlan.model_validate(p_dict)
                else:
                    from vlm_pipeline.workflow.schema import AssemblyPlan
                    current_plan = AssemblyPlan.model_validate(p_dict)
            except Exception:
                pass

        plan, explanation = DeterministicParametricInterpreter.process_prompt(feedback, current_plan=current_plan, mode=mode)
        compiler = AssemblyCompiler()
        artifacts = compiler.compile_to_cad(plan, out_path)

        stl_path = artifacts.get("stl")
        dfm_report = {}
        if stl_path and stl_path.exists():
            audit = FallbackMeshEngine.audit_stl(stl_path)
            dfm_report = audit.model_dump()

        return json.dumps({
            "status": "iterated",
            "explanation": explanation,
            "part_name": getattr(plan, "part_name", "model"),
            "step_path": str(artifacts.get("step")),
            "stl_path": str(artifacts.get("stl")),
            "plan_json": plan.model_dump_json() if hasattr(plan, "model_dump_json") else json.dumps(plan),
            "dfm_audit": dfm_report,
            "viewport_url": "http://127.0.0.1:8000"
        }, indent=2)

    @mcp.tool()
    def execute_cad_code(python_code: str, part_name: str = "custom_model", output_dir: str = "./output/studio_active") -> str:
        """Executes a custom build123d / OpenCASCADE Python script and compiles it into 3D B-Rep geometry.
        
        The script should define a variable `result_part` or `part` holding a build123d Part, Solid, or Compound.
        Updates the Web Studio active session so the model renders immediately in the live 3D viewport.
        """
        import build123d as b3d
        import math
        out_path = Path(output_dir)
        out_path.mkdir(parents=True, exist_ok=True)

        exec_scope = {
            "b3d": b3d,
            "build123d": b3d,
            "math": math,
            "np": __import__("numpy")
        }

        exec(python_code, exec_scope)

        cad_part = exec_scope.get("result_part") or exec_scope.get("part") or exec_scope.get("solid")
        if cad_part is None:
            # Check BuildPart context
            for val in exec_scope.values():
                if isinstance(val, (b3d.Part, b3d.Solid, b3d.Compound)):
                    cad_part = val
                    break

        if cad_part is None:
            return json.dumps({"status": "error", "error": "Script must assign a build123d Part, Solid, or Compound to 'result_part' or 'part'."})

        step_file = out_path / f"{part_name}.step"
        stl_file = out_path / f"{part_name}.stl"
        b3d.export_step(cad_part, str(step_file))
        b3d.export_stl(cad_part, str(stl_file), tolerance=0.001, angular_tolerance=0.1)

        audit = FallbackMeshEngine.audit_stl(stl_file)

        return json.dumps({
            "status": "success",
            "part_name": part_name,
            "step_path": str(step_file),
            "stl_path": str(stl_file),
            "is_watertight": audit.is_watertight,
            "non_manifold_edges": audit.non_manifold_edges,
            "viewport_url": "http://127.0.0.1:8000"
        }, indent=2)

    @mcp.tool()
    def compile_cad_plan(plan_json: str, output_dir: str = "./output/mcp") -> str:
        """Directly compiles an AssemblyPlan or GenerativeCADPlan JSON AST into STEP and STL.
        
        Ensures 100% watertight 2-manifold B-Rep solids with OpenCASCADE kernel verification.
        """
        out_path = Path(output_dir)
        plan_dict = json.loads(plan_json)

        if "features" in plan_dict:
            from vlm_pipeline.workflow.schema import GenerativeCADPlan
            plan = GenerativeCADPlan.model_validate(plan_dict)
        else:
            from vlm_pipeline.workflow.schema import AssemblyPlan
            plan = AssemblyPlan.model_validate(plan_dict)

        compiler = AssemblyCompiler()
        artifacts = compiler.compile_to_cad(plan, out_path)

        return json.dumps({
            "status": "compiled",
            "step_path": str(artifacts.get("step")),
            "stl_path": str(artifacts.get("stl")),
        }, indent=2)

    @mcp.tool()
    def list_catalog_components(category: Optional[str] = None) -> str:
        """Lists available verified engineering standards from the 119+ component catalog.
        
        Optionally filter by category: 'fasteners', 'bearings', 'motors', 'structural',
        'transmission', 'joinery', 'fluidics', 'electronics', 'primitives', 'patterns', 'dfm'.
        """
        results = []
        for name, defn in COMPONENT_CATALOG.items():
            if category and defn.category.lower() != category.lower():
                continue
            results.append({
                "component_type": name,
                "category": defn.category,
                "standard": defn.standard,
                "description": defn.description,
                "parameters": [
                    {
                        "name": p.name,
                        "type": p.type,
                        "default": p.default,
                        "min": p.min_val,
                        "max": p.max_val,
                        "unit": p.unit,
                        "desc": p.description
                    }
                    for p in defn.parameters
                ]
            })
        return json.dumps({"total_count": len(results), "components": results}, indent=2)

    @mcp.tool()
    def run_image_to_print_pipeline(image_path: str, guidance: str = "", auto_print: bool = False) -> str:
        """Run the autonomous visual-to-print pipeline from an input image to Bambu Lab P1S."""
        pipeline = VLM3DPrintPipeline()
        summary = pipeline.run(
            image_path=Path(image_path),
            user_guidance=guidance,
            auto_print=auto_print
        )
        return json.dumps(summary, indent=2)

    @mcp.tool()
    def audit_mesh_printability(stl_path: str) -> str:
        """Run DFM printability checks on an STL file (manifoldness, overhangs, volume)."""
        blender = HeadlessBlenderRunner()
        if blender.is_available():
            res = FallbackMeshEngine.audit_stl(Path(stl_path))
            return res.model_dump_json(indent=2)
        else:
            res = FallbackMeshEngine.audit_stl(Path(stl_path))
            return res.model_dump_json(indent=2)

    @mcp.tool()
    def slice_stl_for_bambu(stl_path: str, layer_height_mm: float = 0.20, tree_supports: bool = True) -> str:
        """Headlessly slice an STL file using OrcaSlicer CLI with calibrated Bambu Lab P1S profiles."""
        slicer = HeadlessSlicer()
        res = slicer.slice_to_3mf(
            input_model_path=Path(stl_path),
            output_dir=Path("./output/sliced"),
            layer_height=layer_height_mm,
            enable_tree_supports=tree_supports
        )
        return res.model_dump_json(indent=2)

    @mcp.tool()
    def get_bambu_p1s_status() -> str:
        """Query live nozzle/bed temperatures and print progress from the Bambu Lab P1S via LAN MQTT."""
        controller = BambuPrinterController()
        status = controller.get_status()
        return json.dumps(status, indent=2)

    @mcp.tool()
    def dispatch_print_to_bambu(file_3mf_path: str) -> str:
        """Upload and start printing a sliced 3MF file on the Bambu Lab P1S printer."""
        controller = BambuPrinterController()
        result = controller.print_model(Path(file_3mf_path), auto_start=True)
        return json.dumps(result, indent=2)

    import sys
    print("Starting Bambu-VLM-Print-Pipeline MCP Server on stdio...", file=sys.stderr)
    mcp.run(transport="stdio")


if __name__ == "__main__":
    start_mcp_server()
