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
    def synthesize_cad_model(prompt: str, output_dir: str = "./output/mcp") -> str:
        """Synthesizes deterministic CAD geometry from a natural language request.
        
        Automatically routes between:
        - 119+ Calibrated Mechanical Standards (gears, bearings, NEMA mounts, fasteners, brackets)
        - Continuous Generative CAD Engine (B-spline lofts, revolves, sweeps, organic bird/vessel forms)
        
        Returns paths to the generated B-Rep STEP and watertight 2-manifold STL.
        """
        interpreter = DeterministicParametricInterpreter()
        plan, explanation = interpreter.process_prompt(prompt)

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
            "dfm_audit": dfm_report
        }
        return json.dumps(result, indent=2)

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
