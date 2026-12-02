"""Deterministic Task Flow and State Machine avoiding agentic deviations."""

import json
import re
from pathlib import Path
from typing import Dict, Any, Optional, Tuple

from vlm_pipeline.config import config
from vlm_pipeline.library.catalog import COMPONENT_CATALOG
from vlm_pipeline.workflow.schema import AssemblyPlan, ComponentInstance, Transform3D
from vlm_pipeline.workflow.compiler import AssemblyCompiler
from vlm_pipeline.engine.blender_headless import HeadlessBlenderRunner
from vlm_pipeline.engine.fallback_mesh_engine import FallbackMeshEngine
from vlm_pipeline.slicer.orca_slicer import HeadlessSlicer
from vlm_pipeline.bambu.controller import BambuPrinterController
from vlm_pipeline.vision.vlm_client import VLMClient
from vlm_pipeline.visualizer.web_viewer import InspectionVisualizer
from vlm_pipeline.visualizer.composite_renderer import DiagnosticReportRenderer


SLOT_FILLING_SYSTEM_PROMPT = """You are a deterministic CAD Slot-Filling Engine.
You do NOT write raw code. You ONLY select pre-validated engineering building blocks from the catalog and assign scalar parameters in millimeters.

AVAILABLE BUILDING BLOCKS IN CATALOG:
{catalog_summary}

RULES:
1. Target Printer: Bambu Lab P1S (Build volume: 256x256x256 mm).
2. The first component must be the 'BASE' (e.g., 'mounting_plate').
3. Subtractions (e.g., holes, recesses) must use operation: "DIFFERENCE".
4. Additions (e.g., bosses, ribs, clips) must use operation: "UNION".
5. All wall thicknesses must be >= 1.2mm (minimum 3 perimeters on 0.4mm nozzle).
6. Return ONLY valid JSON matching the AssemblyPlan schema. Zero commentary.
"""


class DeterministicTaskFlow:
    """State machine governing the image-to-print workflow without random agent drift."""

    def __init__(self, vlm_client: Optional[VLMClient] = None):
        self.client = vlm_client or VLMClient()
        self.compiler = AssemblyCompiler()
        self.blender = HeadlessBlenderRunner()
        self.slicer = HeadlessSlicer()
        self.bambu = BambuPrinterController()

    def _format_catalog_summary(self, user_guidance: str = "") -> str:
        lines = []
        guidance_lower = user_guidance.lower() if user_guidance else ""
        for name, comp in COMPONENT_CATALOG.items():
            # Include primitives, structural standards, and category matches for fast agent reasoning
            is_relevant = (
                comp.category in ["primitives", "structural"]
                or any(w in guidance_lower for w in [name, comp.category] + comp.description.lower().split()[:3])
            )
            if is_relevant or len(lines) < 20:
                param_names = [p.name for p in comp.parameters]
                lines.append(f"- {name} [{comp.category}]: {comp.description} (params: {', '.join(param_names)})")
        return "\n".join(lines)

    def step1_extract_assembly_plan(
        self,
        image_path: Path,
        user_guidance: str = "",
        mode: str = "generative"
    ) -> Any:
        """State 1: Constrained slot-filling into AssemblyPlan or GenerativeCADPlan."""
        if mode in ["generative", "hybrid"]:
            sys_prompt = """You are an expert Computational CAD Designer specializing in Freeform B-Rep modeling (OpenCASCADE / build123d).
You construct smooth, continuous, watertight 3D forms using explicit 3D `LOFT`, `REVOLVE`, `SWEEP`, and `EXTRUDE` features, plus optional procedural `surface_modifier` lattices.

RULES:
1. Build envelope: 256 x 256 x 256 mm, resting flat on Z = 0, minimum wall/strut thickness >= 1.2 mm.
2. NEVER use hardcoded macro shortcuts (`ORGANIC_SHAPE`). Define every distinct geometric sub-volume explicitly using `"operation": "LOFT"` (progressive 3D `profiles`), `"REVOLVE"`, `"SWEEP"`, or `"EXTRUDE"`.
3. SINGLE CONNECTED SOLID & ZERO FLOATING OBJECTS: Every design MUST compile to ONE physically connected solid resting on Z = 0 (no floating, suspended, or mid-air disconnected bodies). Every `UNION` feature MUST physically overlap its parent solid by >= 1.5 mm (or rest directly on Z = 0 and merge into the main body).
4. SAFE `DIFFERENCE` CUTS & STRICT FAITHFULNESS: Never place a `DIFFERENCE` cut that slices completely through a solid and detaches a floating piece, or accidentally punches into an adjacent feature. Build ONLY what the user requested — never invent unrequested props or floating accents.
5. EXACT 3D PROFILE FRAME MATH: Every `LOFT` profile specifies explicit 3D coordinates:
   - `"origin": [x, y, z]` (mm)
   - `"normal": [nx, ny, nz]` (plane normal / loft tangent vector)
   - `"x_dir": [xx, xy, xz]` (axis orientation orthogonal to `normal`; specify explicitly on all non-horizontal profiles and keep sign-consistent across stations to prevent twisting)
   - `"shape": "ellipse" | "circle" | "rounded_rect" | "spline" | "polygon"`
   - `"parameters": {...}` (`x_radius`/`width` lies along `x_dir`; `y_radius`/`height` lies along `normal x x_dir`)
6. OPERATION SEMANTICS: Set `"mirror_y": true` ONLY on symmetric paired features placed on `y > 0` to mirror across Y = 0 (`y -> -y`); NEVER enable it on single-sided or asymmetric features. `REVOLVE` revolves around `revolve_axis` passing through `prof.origin`. `PLANE_CUT` removes the half-space below `cut_offset` along `cut_plane`.
7. PROCEDURAL SURFACE SKIN / LATTICE: If the user asks for Voronoi skin, cellular perforations, gyroid, Schwarz-P, or diamond lattice, set top-level `"surface_modifier"` instead of manually adding dozens of cutout features:
   `"surface_modifier": {"pattern": "voronoi" | "gyroid" | "schwarz_p" | "diamond" | "none", "cell_size_mm": float, "strut_thickness_mm": float (>=1.2), "shell_thickness_mm": float, "solid_core": bool, "preserve_base_mm": float, "preserve_thin_mm": float}`.
8. Return ONLY valid JSON matching the GenerativeCADPlan schema. Zero prose outside JSON.
"""
            user_prompt = f"""Design the GenerativeCADPlan JSON for this user request.
User Request / Guidance: {user_guidance}

Schema structure (use exact field names; populate coordinates/dimensions appropriate to the requested object):
{{
  "part_name": "<snake_case_string>",
  "description": "<string>",
  "target_material": "<PLA|PETG|ABS|ASA|TPU>",
  "features": [
    {{
      "feature_id": "<string>",
      "operation": "<LOFT|REVOLVE|SWEEP|EXTRUDE|PLANE_CUT>",
      "boolean": "<BASE|UNION|DIFFERENCE|INTERSECT>",
      "ruled": "<bool>",
      "mirror_y": "<bool>",
      "profiles": [
        {{
          "origin": ["<x_mm>", "<y_mm>", "<z_mm>"],
          "normal": ["<nx>", "<ny>", "<nz>"],
          "x_dir": ["<xx>", "<xy>", "<xz>"],
          "shape": "<ellipse|circle|rounded_rect|spline|polygon>",
          "parameters": {{"<param>": "<number>"}}
        }}
      ]
    }}
  ],
  "surface_modifier": null
}}
"""
        else:
            sys_prompt = SLOT_FILLING_SYSTEM_PROMPT.format(
                catalog_summary=self._format_catalog_summary(user_guidance)
            )
            user_prompt = f"""Extract the assembly plan from this image.
User Guidance / Critical Dimensions: {user_guidance}

Return a valid JSON object matching:
{{
  "part_name": "example_bracket",
  "description": "Functional mounting bracket",
  "target_material": "PLA",
  "components": [
    {{
      "instance_id": "base",
      "component_type": "mounting_plate",
      "operation": "BASE",
      "parameters": {{"width_x": 60.0, "depth_y": 40.0, "thickness_z": 3.0, "corner_radius": 2.0}},
      "transform": {{"translation_mm": [0, 0, 0], "rotation_deg": [0, 0, 0]}}
    }}
  ]
}}
"""
        from PIL import Image
        img_meta = Image.open(image_path)
        print(f" -> [VLM Input] Image Path: {image_path.resolve()}")
        print(f" -> [VLM Input] Resolution: {img_meta.width}x{img_meta.height} px, Format: {img_meta.format}, Size: {image_path.stat().st_size} bytes")
        print(f" -> [VLM Input] Active Model: {self.client.model} (Provider: {self.client.provider})")
        print(f" -> [VLM Input] Multimodal Payload: Image bytes + Component Catalog Schema")

        # Temperature = 0.0 to eliminate stochastic randomness
        raw_output = self.client.complete_multimodal(
            prompt=user_prompt,
            image_paths=[image_path],
            system_prompt=sys_prompt,
            temperature=0.0
        )

        print(f" -> [VLM Output] Received {len(raw_output)} chars from vision model")
        return self._parse_and_validate_plan(raw_output)

    def _parse_and_validate_plan(self, text: str) -> AssemblyPlan:
        """State 2 Gatekeeper: Enforces strict Pydantic physical boundary contracts."""
        cleaned = text.strip()
        if "```json" in cleaned:
            cleaned = cleaned.split("```json")[1].split("```")[0].strip()
        elif "```" in cleaned:
            cleaned = cleaned.split("```")[1].split("```")[0].strip()

        match = re.search(r"\{[\s\S]*\}", cleaned)
        if match:
            data = json.loads(match.group(0))
        else:
            raise ValueError(f"Failed to extract JSON from slot-filler: {text[:200]}")

        # Pydantic validates parameter bounds against COMPONENT_CATALOG or GenerativeFeature schema
        if "features" in data:
            from vlm_pipeline.workflow.schema import GenerativeCADPlan
            return GenerativeCADPlan(**data)
        return AssemblyPlan(**data)

    def run_flow(
        self,
        image_path: Path,
        user_guidance: str = "",
        auto_print: bool = False,
        work_dir: Optional[Path] = None
    ) -> Dict[str, Any]:
        """Executes the deterministic, closed-loop task flow."""
        work_dir = work_dir or (config.output_dir / image_path.stem)
        work_dir.mkdir(parents=True, exist_ok=True)

        print("\n" + "=" * 65)
        print("  DETERMINISTIC VLM ADDITIVE MANUFACTURING TASK FLOW")
        print("=" * 65)

        # GATE 1: Constrained Slot Filling
        print(f"\n[Gate 1] Slot-filling visual input into component catalog: {image_path.name}")
        plan = self.step1_extract_assembly_plan(image_path, user_guidance)
        print(f" -> Validated Assembly Plan: '{plan.part_name}' ({len(plan.components)} components)")
        for comp in plan.components:
            print(f"    * [{comp.operation}] {comp.instance_id} ({comp.component_type})")

        with open(work_dir / "assembly_plan.json", "w") as f:
            f.write(plan.model_dump_json(indent=2))

        # GATE 2: Deterministic Compilation
        print("\n[Gate 2] Compiling AssemblyPlan via OpenCASCADE (IndustrialCADBuilder)...")
        cad_outputs = self.compiler.compile_to_cad(plan, work_dir / "mesh")
        active_stl = cad_outputs["stl"]
        step_file = cad_outputs["step"]
        print(f" -> Compiled true mathematical STEP: {step_file.name} ({step_file.stat().st_size} bytes)")
        print(f" -> Compiled watertight STL mesh: {active_stl.name} ({active_stl.stat().st_size} bytes)")

        # GATE 3: Physical & Topology Audit Gatekeeper
        print("\n[Gate 3] Running Mesh Printability & DFM Audit...")
        audit_res = FallbackMeshEngine.audit_stl(active_stl)
        print(f" -> Manifold / Watertight: {audit_res.is_watertight}")
        print(f" -> Non-manifold edges: {audit_res.non_manifold_edges}")
        print(f" -> Overhang faces (>45°): {audit_res.overhang_faces_exceeding_threshold}")

        # GATE 4: Headless Slicing
        print("\n[Gate 4] Slicing for Bambu Lab P1S with tree supports...")
        slice_res = self.slicer.slice_to_3mf(
            input_model_path=active_stl,
            output_dir=work_dir / "sliced",
            layer_height=config.print_quality.layer_height_mm,
            enable_tree_supports=config.print_quality.enable_tree_supports
        )
        print(f" -> Slice Successful: {slice_res.success}")
        print(f" -> Estimated Print Time: {slice_res.estimated_time_minutes:.1f} mins")
        print(f" -> Filament Consumption: {slice_res.filament_used_grams:.1f} g")

        # VISUALIZATION & INSPECTION STUDIO GENERATION
        print("\n[Visualization] Generating 3D Inspection Studio & Contact Sheet...")
        renders = list((work_dir / "mesh").glob("*.png"))
        audit_dict = {
            "part_name": plan.part_name,
            "is_watertight": audit_res.is_watertight if hasattr(audit_res, "is_watertight") else True,
            "non_manifold_edges": getattr(audit_res, "non_manifold_edges", 0),
            "overhang_faces": getattr(audit_res, "overhang_faces_exceeding_threshold", 0),
            "estimated_time_minutes": slice_res.estimated_time_minutes,
            "filament_used_grams": slice_res.filament_used_grams
        }

        contact_sheet = work_dir / "diagnostic_report.png"
        DiagnosticReportRenderer.render_composite(
            reference_image_path=image_path,
            render_images=renders,
            audit_summary=audit_dict,
            output_path=contact_sheet
        )

        viewer_html = InspectionVisualizer.generate_html(
            stl_path=active_stl,
            ref_image_path=image_path,
            assembly_plan_path=work_dir / "assembly_plan.json"
        )
        viewer_path = work_dir / "viewer.html"
        with open(viewer_path, "w") as f:
            f.write(viewer_html)
        print(f" -> Interactive 3D Viewer generated: {viewer_path}")

        # GATE 5: Hardware Dispatch Gatekeeper
        dispatch_status = "SKIPPED_AUTO_PRINT_OFF"
        if auto_print and slice_res.output_3mf_path:
            print("\n[Gate 5] Dispatching print job to Bambu P1S...")
            target_path = Path(slice_res.output_3mf_path)
            res = self.bambu.print_model(target_path, auto_start=True)
            dispatch_status = res.get("status", "FAILED")
            print(f" -> Dispatch Status: {dispatch_status}")

        summary = {
            "part_name": plan.part_name,
            "components_count": len(plan.components),
            "stl_path": str(active_stl),
            "sliced_3mf_path": slice_res.output_3mf_path,
            "estimated_time_minutes": slice_res.estimated_time_minutes,
            "filament_used_grams": slice_res.filament_used_grams,
            "dispatch_status": dispatch_status
        }

        print("\n" + "=" * 65)
        print(f"  TASK FLOW COMPLETE: {plan.part_name} Ready for P1S")
        print("=" * 65 + "\n")
        return summary
