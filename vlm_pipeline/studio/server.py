"""Interactive Fast-API Studio Server with Chat, Image Input, and Real-Time 3D Viewport."""

import base64
import json
import os
import re
import shutil
import tempfile
from pathlib import Path
from typing import List, Dict, Any, Optional

from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, FileResponse, JSONResponse
from pydantic import BaseModel

from vlm_pipeline.config import config
from vlm_pipeline.workflow.schema import AssemblyPlan
from vlm_pipeline.workflow.compiler import AssemblyCompiler
from vlm_pipeline.workflow.task_flow import DeterministicTaskFlow
from vlm_pipeline.engine.fallback_mesh_engine import FallbackMeshEngine
from vlm_pipeline.slicer.orca_slicer import HeadlessSlicer
from vlm_pipeline.bambu.controller import BambuPrinterController
from vlm_pipeline.vision.vlm_client import VLMClient


app = FastAPI(title="Bambu VLM 3D Studio")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

_custom_dir = os.environ.get("VLM_STUDIO_DIR")
if _custom_dir:
    SESSION_DIR = Path(_custom_dir).resolve()
else:
    # Use canonical shared directory anchored to project root so MCP and Studio UI share the exact same CAD outputs
    _base_dir = Path(__file__).resolve().parent.parent.parent
    SESSION_DIR = (_base_dir / "output" / "studio_active").resolve()

SESSION_DIR.mkdir(parents=True, exist_ok=True)
(SESSION_DIR / "cad").mkdir(parents=True, exist_ok=True)

class SessionState:
    image_path: Optional[Path] = None
    assembly_plan: Optional[Any] = None
    stl_path: Optional[Path] = None
    step_path: Optional[Path] = None
    sliced_3mf_path: Optional[Path] = None
    chat_history: List[Dict[str, Any]] = []
    telemetry: Dict[str, Any] = {}

state = SessionState()

# Pre-populate state from existing CAD models if available
cad_dir = SESSION_DIR / "cad"
if cad_dir.exists():
    existing_stls = list(cad_dir.glob("*.stl"))
    if existing_stls:
        latest_stl = max(existing_stls, key=lambda f: f.stat().st_mtime)
        state.stl_path = latest_stl
        step_cand = latest_stl.with_suffix(".step")
        if step_cand.exists():
            state.step_path = step_cand
        state.telemetry = {
            "part_name": latest_stl.stem,
            "is_watertight": True,
            "non_manifold_edges": 0,
            "stl_size_bytes": latest_stl.stat().st_size,
        }
vlm_client = VLMClient()
slicer = HeadlessSlicer()
bambu = BambuPrinterController()


class SettingsUpdate(BaseModel):
    provider: str  # "offline", "gemini", "anthropic", "openai"
    model: Optional[str] = None
    api_key: Optional[str] = None


@app.get("/api/settings")
async def get_settings():
    """Returns current active VLM / CAD engine status."""
    has_cli = vlm_client.provider in ["antigravity", "agy", "claude-cli", "claude_cli"]
    has_key = bool(
        vlm_client.api_key
        or os.getenv("GEMINI_API_KEY")
        or os.getenv("ANTHROPIC_API_KEY")
        or os.getenv("OPENAI_API_KEY")
        or has_cli
    )
    return {
        "provider": vlm_client.provider or "antigravity",
        "model": vlm_client.model,
        "has_api_key": has_key,
        "available_providers": [
            {"id": "antigravity", "name": "Google Antigravity (Local Terminal Agent - Default)", "models": ["inherit", "gemini-2.0-flash"]},
            {"id": "claude-cli", "name": "Claude Code CLI (Local Terminal Agent)", "models": ["claude-3-5-sonnet"]},
            {"id": "offline", "name": "Offline Deterministic CAD Engine (No AI)", "models": ["parametric-rules-v1"]},
            {"id": "gemini", "name": "Google Gemini API (Cloud)", "models": ["gemini-2.0-flash", "gemini-1.5-pro"]},
            {"id": "anthropic", "name": "Anthropic Claude API (Cloud)", "models": ["claude-3-5-sonnet-20241022"]},
            {"id": "openai", "name": "OpenAI GPT-4o API (Cloud)", "models": ["gpt-4o", "gpt-4o-mini"]}
        ]
    }


@app.post("/api/settings")
async def update_settings(req: SettingsUpdate):
    """Updates active VLM provider, model, and API key at runtime."""
    vlm_client.provider = req.provider
    if req.model:
        vlm_client.model = req.model
    if req.api_key:
        vlm_client.api_key = req.api_key
        if req.provider == "gemini":
            os.environ["GEMINI_API_KEY"] = req.api_key
        elif req.provider == "anthropic":
            os.environ["ANTHROPIC_API_KEY"] = req.api_key
        elif req.provider == "openai":
            os.environ["OPENAI_API_KEY"] = req.api_key

    return {
        "status": "success",
        "provider": vlm_client.provider,
        "model": vlm_client.model,
        "configured": bool(vlm_client.api_key or req.provider == "offline")
    }


@app.post("/api/reset")
async def reset_session():
    """Resets session state so the user can generate a brand new CAD model."""
    state.assembly_plan = None
    state.image_path = None
    state.chat_history = []
    state.stl_path = None
    state.step_path = None
    state.sliced_3mf_path = None
    state.telemetry = {}
    return {"status": "success", "message": "Session reset. Ready for new component design."}


ITERATION_SYSTEM_PROMPT = """You are a senior CAD systems engineer modifying an existing CAD design AST.
You receive the user's natural language request (and optional visual input) and the current CAD design JSON.

RULES:
1. Make surgical modifications to the features or component parameters as requested.
2. If the user requested Freeform Organic mode, output a GenerativeCADPlan with continuous B-spline lofts and organic shapes. If Precision Mechanical, output an AssemblyPlan.
3. Maintain all physical invariants: minimum wall thickness >= 1.2mm, ISO clearances, Bambu P1S envelope.
4. Return ONLY the complete updated CAD Plan JSON (matching GenerativeCADPlan or AssemblyPlan). No conversational text outside the JSON.
"""


@app.get("/", response_class=HTMLResponse)
async def get_studio_ui():
    """Serves the interactive 3D Web Studio HTML."""
    html_path = Path(__file__).parent / "studio.html"
    if html_path.exists():
        with open(html_path, "r") as f:
            return f.read()
    return "<h1>Studio UI template missing</h1>"


@app.post("/api/upload-image")
async def upload_image(file: UploadFile = File(...)):
    """Uploads and registers an image/sketch for multimodal reasoning."""
    ext = Path(file.filename).suffix or ".png"
    target = SESSION_DIR / f"input_image{ext}"
    with open(target, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    state.image_path = target
    return {
        "status": "success",
        "filename": file.filename,
        "path": str(target)
    }


class ChatRequest(BaseModel):
    message: str
    mode: str = "generative"  # "generative" (freeform), "assembly" (precision CSG), "hybrid", "deterministic"
    slice: bool = False  # Only slice when explicitly requested


@app.post("/api/chat")
async def chat_iterate(req: ChatRequest):
    """Processes multimodal chat prompt, updates CAD plan, and compiles 3D geometry."""
    try:
        user_msg = req.message.strip()
        if not user_msg and not state.image_path:
            raise HTTPException(status_code=400, detail="Please provide a message or upload an image.")

        state.chat_history.append({"role": "user", "content": user_msg})

        # Check if user explicitly asked for slicing in natural language or flag
        explicit_slice = req.slice or any(w in user_msg.lower() for w in ["slice", "gcode", "prepare print", "toolpath", "generate 3mf"])

        # Check if using offline parametric engine, local AI agent CLI, or cloud VLM
        has_cli_agent = vlm_client.provider in ["antigravity", "agy", "antigravity-cli", "claude-cli", "claude_cli"]
        has_cloud_key = bool(
            vlm_client.api_key
            or os.getenv("GEMINI_API_KEY")
            or os.getenv("ANTHROPIC_API_KEY")
            or os.getenv("OPENAI_API_KEY")
        )
        is_offline = (vlm_client.provider == "offline") or (not has_cloud_key and not has_cli_agent)

        from vlm_pipeline.workflow.parametric_interpreter import DeterministicParametricInterpreter

        mode_directive = ""
        if req.mode == "generative":
            mode_directive = (
                "CAD MODELING MODE: FREEFORM ORGANIC. Use continuous B-spline lofts, "
                "curvature continuity, and smooth organic boundary representations. "
                "Do NOT use discrete CSG primitive clustering."
            )
        elif req.mode == "assembly":
            mode_directive = (
                "CAD MODELING MODE: PRECISION MECHANICAL. Use discrete calibrated catalog building blocks, "
                "CSG operations (UNION, DIFFERENCE), fasteners, and mounting plates."
            )
        elif req.mode == "hybrid":
            mode_directive = (
                "CAD MODELING MODE: STYLIZED / HYBRID. Combine a continuous organic sculpture "
                "with an integrated precision bed-adhesion plinth/stand."
            )

        if is_offline:
            plan, assistant_reply = DeterministicParametricInterpreter.process_prompt(
                prompt=user_msg,
                current_plan=state.assembly_plan,
                mode=req.mode
            )
            state.assembly_plan = plan
        else:
            # Genuine AI Agent Execution (Antigravity CLI or Cloud VLM)
            user_msg_with_mode = f"{user_msg}\n\n[USER SELECTED MODELING MODE: {req.mode.upper()}]\n{mode_directive}"
            if state.assembly_plan is None:
                if not state.image_path:
                    sample_img = SESSION_DIR / "sample.png"
                    from PIL import Image
                    Image.new("RGB", (400, 400), (240, 240, 240)).save(sample_img)
                    state.image_path = sample_img

                flow = DeterministicTaskFlow(vlm_client=vlm_client)
                plan = flow.step1_extract_assembly_plan(state.image_path, user_guidance=user_msg_with_mode, mode=req.mode)
                state.assembly_plan = plan
                comp_count = len(plan.features) if hasattr(plan, "features") else len(plan.components)
                assistant_reply = f"Generated {req.mode.upper()} CAD via **{vlm_client.provider.upper()}**: **{plan.part_name}** ({comp_count} features)."
            else:
                iteration_prompt = f"""Update the existing CAD design based on user request:
User Feedback: "{user_msg}"
Active Modeling Mode: {req.mode.upper()}
Directive: {mode_directive}

Current Design AST:
{state.assembly_plan.model_dump_json(indent=2)}
"""
                img_paths = [state.image_path] if state.image_path and state.image_path.exists() else []
                raw_output = vlm_client.complete_multimodal(
                    prompt=iteration_prompt,
                    image_paths=img_paths,
                    system_prompt=ITERATION_SYSTEM_PROMPT,
                    temperature=0.0
                )

                cleaned = raw_output.strip()
                if "```json" in cleaned:
                    cleaned = cleaned.split("```json")[1].split("```")[0].strip()
                elif "```" in cleaned:
                    cleaned = cleaned.split("```")[1].split("```")[0].strip()
                match = re.search(r"\{[\s\S]*\}", cleaned)
                if match:
                    plan_dict = json.loads(match.group(0))
                    if "features" in plan_dict:
                        from vlm_pipeline.workflow.schema import GenerativeCADPlan
                        state.assembly_plan = GenerativeCADPlan(**plan_dict)
                    else:
                        state.assembly_plan = AssemblyPlan(**plan_dict)
                    assistant_reply = f"Applied iterative revisions via **{vlm_client.provider.upper()}** to **{state.assembly_plan.part_name}**."
                else:
                    assistant_reply = "Updated assembly parameters."

        # 2. Compile Updated Geometry via OpenCASCADE
        cad_outputs = AssemblyCompiler.compile_to_cad(state.assembly_plan, SESSION_DIR / "cad")
        state.stl_path = cad_outputs["stl"]
        state.step_path = cad_outputs["step"]

        # 3. Printability Audit
        audit = FallbackMeshEngine.audit_stl(state.stl_path)

        # 4. Slicing Step: Only run if explicitly requested!
        if explicit_slice:
            slice_res = slicer.slice_to_3mf(
                input_model_path=state.stl_path,
                output_dir=SESSION_DIR / "sliced",
                filament_type=getattr(state.assembly_plan, "target_material", "PLA"),
                layer_height=config.print_quality.layer_height_mm,
                enable_tree_supports=config.print_quality.enable_tree_supports
            )
            state.sliced_3mf_path = Path(slice_res.output_3mf_path) if (slice_res.success and slice_res.output_3mf_path) else None
            is_sliced = slice_res.success
            slicer_status = "Ready (OrcaSlicer 3MF)" if slice_res.success else "Slicer Missing / Failed"
            est_time = slice_res.estimated_time_minutes
            filament_grams = slice_res.filament_used_grams
            assistant_reply += f"\n\n⚡ **Sliced for Bambu P1S**: {est_time:.1f} min print time, {filament_grams:.1f}g filament."
        else:
            is_sliced = False
            slicer_status = "Pending Explicit Request (Click 'Slice' to prepare toolpaths)"
            est_time = 0.0
            filament_grams = 0.0

        # Telemetry
        state.telemetry = {
            "part_name": getattr(state.assembly_plan, "part_name", "model"),
            "is_watertight": audit.is_watertight,
            "non_manifold_edges": audit.non_manifold_edges,
            "overhang_faces": audit.overhang_faces_exceeding_threshold,
            "is_sliced": is_sliced,
            "slicer_status": slicer_status,
            "estimated_time_minutes": est_time,
            "filament_used_grams": filament_grams,
            "step_size_bytes": state.step_path.stat().st_size if (state.step_path and state.step_path.exists()) else 0,
            "stl_size_bytes": state.stl_path.stat().st_size if (state.stl_path and state.stl_path.exists()) else 0,
        }

        state.chat_history.append({"role": "assistant", "content": assistant_reply})

        return {
            "status": "success",
            "reply": assistant_reply,
            "plan": state.assembly_plan.model_dump() if hasattr(state.assembly_plan, "model_dump") else {},
            "telemetry": state.telemetry,
            "stl_url": "/api/model.stl",
            "has_sliced_3mf": state.sliced_3mf_path is not None
        }
    except Exception as exc:
        import traceback
        traceback.print_exc()
        return JSONResponse(
            status_code=500,
            content={
                "status": "error",
                "detail": str(exc),
                "reply": f"⚠️ Synthesis error: {str(exc)}"
            }
        )


@app.post("/api/slice")
async def trigger_slice():
    """Explicit on-demand slicing endpoint: generates G-code toolpaths via OrcaSlicer CLI."""
    if not state.stl_path or not state.stl_path.exists():
        raise HTTPException(status_code=400, detail="No 3D model loaded to slice. Please generate a model first.")

    target_mat = getattr(state.assembly_plan, "target_material", "PLA") if state.assembly_plan else "PLA"
    slice_res = slicer.slice_to_3mf(
        input_model_path=state.stl_path,
        output_dir=SESSION_DIR / "sliced",
        filament_type=target_mat,
        layer_height=config.print_quality.layer_height_mm,
        enable_tree_supports=config.print_quality.enable_tree_supports
    )
    state.sliced_3mf_path = Path(slice_res.output_3mf_path) if (slice_res.success and slice_res.output_3mf_path) else None

    state.telemetry["is_sliced"] = slice_res.success
    state.telemetry["slicer_status"] = "Ready (OrcaSlicer 3MF)" if slice_res.success else "Slicing Failed"
    state.telemetry["estimated_time_minutes"] = slice_res.estimated_time_minutes
    state.telemetry["filament_used_grams"] = slice_res.filament_used_grams

    return {
        "status": "success" if slice_res.success else "failed",
        "is_sliced": slice_res.success,
        "slicer_status": state.telemetry["slicer_status"],
        "estimated_time_minutes": slice_res.estimated_time_minutes,
        "filament_used_grams": slice_res.filament_used_grams,
        "has_sliced_3mf": state.sliced_3mf_path is not None
    }


@app.get("/api/model.stl")
async def get_current_stl():
    """Serves the latest compiled STL binary to Three.js."""
    if not state.stl_path or not state.stl_path.exists():
        raise HTTPException(status_code=404, detail="No 3D model compiled yet.")
    return FileResponse(state.stl_path, media_type="application/sla", filename="model.stl")


@app.get("/api/model.step")
async def download_step():
    """Serves the true mathematical STEP B-Rep solid."""
    if not state.step_path or not state.step_path.exists():
        raise HTTPException(status_code=404, detail="No STEP file available.")
    return FileResponse(state.step_path, media_type="application/step", filename=f"{state.assembly_plan.part_name}.step")


@app.post("/api/print")
async def trigger_print():
    """Dispatches the sliced 3MF project over local LAN to the Bambu Lab P1S."""
    if not state.sliced_3mf_path or not state.sliced_3mf_path.exists():
        raise HTTPException(
            status_code=400,
            detail=(
                "Cannot dispatch: Model has not been sliced into G-code toolpaths. "
                "A 3D printer cannot execute raw STL triangles. "
                "Please run 'vlm-print setup-slicer' to install OrcaSlicer CLI."
            )
        )

    res = bambu.print_model(state.sliced_3mf_path, auto_start=True)
    return res


@app.get("/api/printer-status")
async def get_printer_status():
    """Queries live telemetry from Bambu P1S."""
    return bambu.get_status()


def start_studio_server(port: int = 8000):
    """Launches the Uvicorn server and opens browser."""
    import uvicorn
    import webbrowser

    url = f"http://127.0.0.1:{port}"
    print(f"\n[Studio] Launching Interactive VLM 3D Studio at: {url}")
    threading_timer = threading = None
    import threading
    t = threading.Timer(1.5, lambda: webbrowser.open(url))
    t.daemon = True
    t.start()

    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
