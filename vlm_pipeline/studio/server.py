"""Interactive Fast-API Studio Server with Chat, Image Input, and Real-Time 3D Viewport."""

import base64
import json
import os
import re
import shutil
import tempfile
import time
import traceback
from pathlib import Path
from typing import List, Dict, Any, Optional

from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, FileResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel

from vlm_pipeline.config import config
from vlm_pipeline.workflow.schema import AssemblyPlan
from vlm_pipeline.workflow.compiler import AssemblyCompiler
from vlm_pipeline.workflow.task_flow import DeterministicTaskFlow
from vlm_pipeline.engine.fallback_mesh_engine import FallbackMeshEngine
from vlm_pipeline.slicer.orca_slicer import HeadlessSlicer
from vlm_pipeline.slicer.profile_manager import list_available_printers
from vlm_pipeline.models.print_settings import PrintSettings, FILAMENT_PRESETS, NOZZLE_PRESETS
from vlm_pipeline.bambu.controller import BambuPrinterController
from vlm_pipeline.bambu.discovery import BambuDiscoveryService
from vlm_pipeline.vision.vlm_client import VLMClient
from vlm_pipeline.vision.agy_stream import AntigravityStreamBridge
from vlm_pipeline.workflow.verifier import CADVerifier, Stage1Result, Stage2Result, render_stl_4view_sheet
from vlm_pipeline.engine.sculta_engine import ScultaEngine
from vlm_pipeline.studio.debug_trace import DebugTraceStore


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
    sculta_script: Optional[str] = None
    stl_path: Optional[Path] = None
    step_path: Optional[Path] = None
    sliced_3mf_path: Optional[Path] = None
    chat_history: List[Dict[str, Any]] = []
    telemetry: Dict[str, Any] = {}
    print_settings: PrintSettings = PrintSettings()
    pending_candidate: Optional[Dict[str, Any]] = None
    verify_preview_path: Optional[Path] = None
    imported_preview_path: Optional[Path] = None
    imported_model_info: Optional[Dict[str, Any]] = None

state = SessionState()

PRINT_SETTINGS_FILE = SESSION_DIR / "print_settings.json"
ACTIVE_PLAN_FILE = SESSION_DIR / "active_plan.json"
ACTIVE_SCULTA_FILE = SESSION_DIR / "active_sculta.sculta"
if PRINT_SETTINGS_FILE.exists():
    try:
        state.print_settings = PrintSettings(**json.loads(PRINT_SETTINGS_FILE.read_text(encoding="utf-8")))
    except Exception:
        state.print_settings = PrintSettings()

if ACTIVE_PLAN_FILE.exists():
    try:
        _plan_data = json.loads(ACTIVE_PLAN_FILE.read_text(encoding="utf-8"))
        if "features" in _plan_data:
            from vlm_pipeline.workflow.schema import GenerativeCADPlan
            state.assembly_plan = GenerativeCADPlan(**_plan_data)
        elif "components" in _plan_data:
            state.assembly_plan = AssemblyPlan(**_plan_data)
    except Exception:
        state.assembly_plan = None

if ACTIVE_SCULTA_FILE.exists():
    try:
        _sc_text = ACTIVE_SCULTA_FILE.read_text(encoding="utf-8").strip()
        if _sc_text:
            state.sculta_script = _sc_text
    except Exception:
        state.sculta_script = None


def _save_print_settings() -> None:
    try:
        PRINT_SETTINGS_FILE.write_text(state.print_settings.model_dump_json(indent=2), encoding="utf-8")
    except Exception:
        pass


def _save_active_plan() -> None:
    try:
        if state.assembly_plan is not None and hasattr(state.assembly_plan, "model_dump_json"):
            ACTIVE_PLAN_FILE.write_text(state.assembly_plan.model_dump_json(indent=2), encoding="utf-8")
    except Exception:
        pass

# Pre-populate state from existing CAD models if available using REAL mesh audit
cad_dir = SESSION_DIR / "cad"
if cad_dir.exists():
    existing_stls = list(cad_dir.glob("*.stl"))
    if existing_stls:
        latest_stl = max(existing_stls, key=lambda f: f.stat().st_mtime)
        state.stl_path = latest_stl
        step_cand = latest_stl.with_suffix(".step")
        if step_cand.exists():
            state.step_path = step_cand
        try:
            audit = FallbackMeshEngine.audit_stl(latest_stl)
            is_watertight = audit.is_watertight
            non_manifold_edges = audit.non_manifold_edges
            connected_shells = audit.connected_shells
            floating_shells = audit.floating_shells
            floating_shell_bounds = audit.floating_shell_bounds
            audit_notes = audit.audit_notes
        except Exception:
            is_watertight = None
            non_manifold_edges = None
            connected_shells = None
            floating_shells = 0
            floating_shell_bounds = []
            audit_notes = []
        sliced_cand = SESSION_DIR / "sliced" / f"{latest_stl.stem}.gcode.3mf"
        sliced_meta = {}
        if sliced_cand.exists() and sliced_cand.stat().st_mtime >= latest_stl.stat().st_mtime:
            state.sliced_3mf_path = sliced_cand
            sliced_meta = HeadlessSlicer._parse_3mf_metadata(sliced_cand)

        state.telemetry = {
            "part_name": latest_stl.stem,
            "is_watertight": is_watertight,
            "non_manifold_edges": non_manifold_edges,
            "connected_shells": connected_shells,
            "floating_shells": floating_shells,
            "floating_shell_bounds": floating_shell_bounds,
            "audit_notes": audit_notes,
            "is_sliced": state.sliced_3mf_path is not None,
            "slicer_status": "Sliced (3MF Ready)" if state.sliced_3mf_path else "Not Sliced",
            "estimated_time_minutes": sliced_meta.get("time_min", 0.0),
            "filament_used_grams": sliced_meta.get("grams", 0.0),
            "layer_count": sliced_meta.get("layer_count", 0),
            "support_used": sliced_meta.get("support_used", False),
            "applied_settings": sliced_meta.get("applied_settings", {}),
            "stl_size_bytes": latest_stl.stat().st_size,
        }
vlm_client = VLMClient()
agy_bridge = AntigravityStreamBridge(state_file=SESSION_DIR / "agy_conversation_id.txt")
cad_verifier = CADVerifier()
debug_store = DebugTraceStore(SESSION_DIR)
slicer = HeadlessSlicer()
bambu = BambuPrinterController(cloud_session_file=SESSION_DIR / "bambu_cloud_session.json")
if bambu.cloud.is_authenticated:
    bambu.set_mode("cloud")
printer_discovery = BambuDiscoveryService()
printer_discovery.start()


def _get_active_printer_label() -> str:
    """Returns the real active/discovered printer model name without hardcoding."""
    if bambu.model_name:
        return bambu.model_name
    discovered = printer_discovery.get_printers()
    if discovered:
        return discovered[0].get("model_name") or "Bambu Lab Printer"
    return "Configured Printer"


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
    """Resets session state and Antigravity conversation memory for a brand new design."""
    agy_bridge.reset()
    cad_verifier.cancel()
    state.assembly_plan = None
    state.sculta_script = None
    state.image_path = None
    state.chat_history = []
    state.stl_path = None
    state.step_path = None
    state.sliced_3mf_path = None
    state.telemetry = {}
    state.pending_candidate = None
    state.verify_preview_path = None
    state.imported_preview_path = None
    state.imported_model_info = None
    for _p in (ACTIVE_PLAN_FILE, ACTIVE_SCULTA_FILE):
        if _p.exists():
            try:
                _p.unlink()
            except OSError:
                pass
    return {"status": "success", "message": "Session reset. Ready for new component design."}


@app.get("/api/plan")
async def get_active_plan():
    """Returns the live editable CAD JSON AST (explicit loft stations or mechanical assembly)."""
    if state.assembly_plan is None:
        return {"has_plan": False, "plan": None}
    return {
        "has_plan": True,
        "plan": state.assembly_plan.model_dump() if hasattr(state.assembly_plan, "model_dump") else {},
    }


ITERATION_SYSTEM_PROMPT = """You are a senior computational CAD engineer modifying an existing explicit CAD JSON feature tree.
You receive the user's feedback and the compact current CAD JSON.

RULES:
1. Make surgical edits directly to the explicit 3D `profiles` (`origin`, `normal`, `x_dir`, `parameters`), `features`, `components`, or `surface_modifier` as requested.
2. NEVER use hardcoded `ORGANIC_SHAPE` shortcuts. Every body part must be an explicit `LOFT`, `REVOLVE`, `SWEEP`, or `EXTRUDE` feature.
3. PROCEDURAL SURFACE SKIN / LATTICE: If the user asks for Voronoi skin, cellular lattice, gyroid, Schwarz-P, or diamond surface pattern (or adjusting cell size / strut thickness / solid core / removing surface pattern), use `"surface_modifier"` instead of manually creating cutout features:
   `{"surface_modifier": {"pattern": "voronoi"|"gyroid"|"schwarz_p"|"diamond"|"none", "cell_size_mm": 9.0, "strut_thickness_mm": 2.5, "shell_thickness_mm": 3.0, "solid_core": false, "preserve_base_mm": 4.5, "preserve_thin_mm": 3.2}}`
   FAST PATCH RULE: If the user ONLY asks to add/modify/remove a surface_modifier without changing the base shape geometry, return ONLY `{"surface_modifier": {...}}` (do NOT waste time re-emitting unchanged `features`).
4. Ensure seamless junctions (attached sub-features seated inside parent boundary) and printability (wall thickness >= 1.2mm, build volume <= 256x256x256mm, flat bottom at Z = 0).
5. Return ONLY valid JSON. Zero conversational text outside JSON.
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


@app.post("/api/clear-attachment")
async def clear_attachment():
    """Clears the currently attached reference image from the session."""
    state.image_path = None
    return {"status": "success"}


def _sanitize_cad_stem(filename: str) -> str:
    stem = Path(filename).stem
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("._-")
    return safe or "imported_model"


def _ingest_cad_file(src_path: Path, original_name: str, source_url: Optional[str] = None) -> Dict[str, Any]:
    """Loads an imported .STL or .STEP file into the viewport, audits it, and renders a 4-view PNG for VLM chat."""
    ext = src_path.suffix.lower()
    if ext not in (".stl", ".step", ".stp"):
        raise ValueError(f"Unsupported CAD format '{ext}'. Supported formats: .STL, .STEP, .STP")

    safe_stem = _sanitize_cad_stem(original_name)
    cad_dir = SESSION_DIR / "cad"
    cad_dir.mkdir(parents=True, exist_ok=True)
    dst_stl = cad_dir / f"{safe_stem}.stl"
    dst_step: Optional[Path] = None

    if ext == ".stl":
        shutil.copy2(src_path, dst_stl)
    else:
        import build123d as b3d
        dst_step = cad_dir / f"{safe_stem}.step"
        shutil.copy2(src_path, dst_step)
        shape = b3d.import_step(str(dst_step))
        b3d.export_stl(shape, str(dst_stl))

    stage1 = CADVerifier.run_stage1(dst_stl)
    audit = stage1.audit
    preview_png = SESSION_DIR / "imported_4view.png"
    render_stl_4view_sheet(
        dst_stl,
        preview_png,
        title=f"Imported 3D Model — {original_name}",
    )

    # Clear stale generated AST / Sculta script so Antigravity inspects the newly imported model cleanly
    state.assembly_plan = None
    state.sculta_script = None
    for _p in (ACTIVE_PLAN_FILE, ACTIVE_SCULTA_FILE):
        if _p.exists():
            try:
                _p.unlink()
            except OSError:
                pass
    state.pending_candidate = None
    state.sliced_3mf_path = None
    state.stl_path = dst_stl
    state.step_path = dst_step
    state.imported_preview_path = preview_png
    state.image_path = preview_png  # Auto-attach 4-view shaded render to VLM chat

    imported_info = {
        "filename": original_name,
        "part_name": safe_stem,
        "format": ext.lstrip(".").upper(),
        "source_url": source_url,
        "bbox_mm": stage1.bbox_mm,
        "volume_cm3": audit.volume_cm3 if audit else 0.0,
        "surface_area_cm2": audit.surface_area_cm2 if audit else 0.0,
        "is_watertight": audit.is_watertight if audit else False,
        "non_manifold_edges": audit.non_manifold_edges if audit else 0,
        "connected_shells": audit.connected_shells if audit else 0,
        "floating_shells": audit.floating_shells if audit else 0,
        "overhang_faces": audit.overhang_faces_exceeding_threshold if audit else 0,
        "preview_path": str(preview_png.resolve()),
    }
    state.imported_model_info = imported_info

    state.telemetry = {
        "part_name": safe_stem,
        "is_watertight": imported_info["is_watertight"],
        "non_manifold_edges": imported_info["non_manifold_edges"],
        "connected_shells": imported_info["connected_shells"],
        "floating_shells": imported_info["floating_shells"],
        "floating_shell_bounds": audit.floating_shell_bounds if audit else [],
        "audit_notes": audit.audit_notes if audit else [],
        "overhang_faces": imported_info["overhang_faces"],
        "is_sliced": False,
        "slicer_status": "Not Sliced",
        "slicer_available": slicer.is_available(),
        "estimated_time_minutes": 0.0,
        "filament_used_grams": 0.0,
        "surface_pattern": "none",
        "step_size_bytes": dst_step.stat().st_size if (dst_step and dst_step.exists()) else 0,
        "stl_size_bytes": dst_stl.stat().st_size if dst_stl.exists() else 0,
        "imported": True,
    }

    return {
        "status": "success",
        "type": "model",
        "imported": imported_info,
        "telemetry": state.telemetry,
        "stl_url": "/api/model.stl",
        "preview_url": "/api/imported-preview.png",
        "has_step": dst_step is not None,
        "has_sliced_3mf": False,
    }


@app.post("/api/upload-cad")
def upload_cad_file(file: UploadFile = File(...)):
    """Uploads an .STL or .STEP file, renders it in the 3D viewport, and auto-attaches a 4-view PNG to chat."""
    orig_name = Path(file.filename or "model.stl").name
    ext = Path(orig_name).suffix.lower()
    if ext not in (".stl", ".step", ".stp"):
        raise HTTPException(status_code=400, detail=f"Unsupported file type '{ext}'. Upload .STL, .STEP, or .STP.")

    imports_dir = SESSION_DIR / "imports"
    imports_dir.mkdir(parents=True, exist_ok=True)
    tmp_target = imports_dir / f"{_sanitize_cad_stem(orig_name)}{ext}"
    with open(tmp_target, "wb") as buf:
        shutil.copyfileobj(file.file, buf)

    try:
        return _ingest_cad_file(tmp_target, original_name=orig_name)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Failed to import CAD file: {e}")


class ImportUrlRequest(BaseModel):
    url: str


@app.post("/api/import-url")
def import_cad_from_url(req: ImportUrlRequest):
    """Imports a direct .STL/.STEP URL or lists all .STL/.STEP files inside a GitHub folder URL."""
    import requests
    from urllib.parse import urlparse, unquote

    raw_url = (req.url or "").strip()
    parsed = urlparse(raw_url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise HTTPException(status_code=400, detail="Please enter a valid http:// or https:// URL.")

    headers = {"User-Agent": "Bambu-VLM-Studio/1.0"}

    # 1. GitHub folder URL: https://github.com/<owner>/<repo>/tree/<branch>/<subpath>
    gh_tree = re.match(
        r"^https?://github\.com/([^/]+)/([^/]+)/tree/([^/]+)(?:/(.*))?$",
        raw_url.rstrip("/"),
    )
    if gh_tree:
        owner, repo, branch, subpath = gh_tree.group(1), gh_tree.group(2), gh_tree.group(3), (gh_tree.group(4) or "")
        api_url = f"https://api.github.com/repos/{owner}/{repo}/contents/{subpath}"
        try:
            r = requests.get(api_url, params={"ref": branch}, headers=headers, timeout=20)
        except Exception as e:
            raise HTTPException(status_code=502, detail=f"Failed to query GitHub API: {e}")
        if r.status_code != 200:
            raise HTTPException(status_code=400, detail=f"GitHub API returned HTTP {r.status_code}: {r.text[:200]}")
        items = r.json()
        if not isinstance(items, list):
            raise HTTPException(status_code=400, detail="URL does not point to a GitHub folder.")

        cad_files = []
        for it in items:
            if it.get("type") != "file":
                continue
            name = str(it.get("name") or "")
            ext = Path(name).suffix.lower()
            if ext in (".stl", ".step", ".stp") and it.get("download_url"):
                cad_files.append({
                    "name": name,
                    "size": int(it.get("size") or 0),
                    "ext": ext.lstrip(".").upper(),
                    "download_url": it["download_url"],
                })
        return {
            "status": "success",
            "type": "directory",
            "repo": f"{owner}/{repo}",
            "branch": branch,
            "path": subpath or "/",
            "files": cad_files,
        }

    # 2. GitHub blob URL -> raw.githubusercontent.com
    download_url = raw_url
    gh_blob = re.match(
        r"^https?://github\.com/([^/]+)/([^/]+)/blob/([^/]+)/(.+)$",
        raw_url,
    )
    if gh_blob:
        owner, repo, branch, filepath = gh_blob.groups()
        download_url = f"https://raw.githubusercontent.com/{owner}/{repo}/{branch}/{filepath}"

    filename = unquote(Path(urlparse(download_url).path).name) or "imported_model.stl"
    ext = Path(filename).suffix.lower()
    if ext not in (".stl", ".step", ".stp"):
        raise HTTPException(
            status_code=400,
            detail=f"URL must point to a .STL/.STEP file or a GitHub /tree/ folder (got '{filename}').",
        )

    imports_dir = SESSION_DIR / "imports"
    imports_dir.mkdir(parents=True, exist_ok=True)
    tmp_target = imports_dir / f"{_sanitize_cad_stem(filename)}{ext}"

    max_bytes = 100 * 1024 * 1024  # 100 MB safety cap
    total = 0
    try:
        with requests.get(download_url, headers=headers, stream=True, timeout=30) as resp:
            if resp.status_code != 200:
                raise HTTPException(status_code=400, detail=f"Download failed with HTTP {resp.status_code}.")
            with open(tmp_target, "wb") as out_f:
                for chunk in resp.iter_content(chunk_size=65536):
                    if not chunk:
                        continue
                    total += len(chunk)
                    if total > max_bytes:
                        raise HTTPException(status_code=400, detail="File exceeds 100 MB import limit.")
                    out_f.write(chunk)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Failed to download CAD file: {e}")

    try:
        return _ingest_cad_file(tmp_target, original_name=filename, source_url=raw_url)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Failed to parse/render imported CAD file: {e}")


@app.get("/api/imported-preview.png")
async def get_imported_preview():
    """Serves the auto-rendered 4-view shaded PNG snapshot of the imported STL/STEP model."""
    if not state.imported_preview_path or not state.imported_preview_path.exists():
        raise HTTPException(status_code=404, detail="No imported CAD preview available.")
    return FileResponse(
        state.imported_preview_path,
        media_type="image/png",
        headers={"Cache-Control": "no-store"},
    )


class ChatRequest(BaseModel):
    message: str
    mode: str = "generative"  # "generative" (freeform), "assembly" (precision CSG), "hybrid", "deterministic"
    slice: bool = False  # Only slice when explicitly requested


@app.post("/api/chat")
def chat_iterate(req: ChatRequest):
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
                compact_ast = state.assembly_plan.model_dump_json(exclude_defaults=True)
                iteration_prompt = f"""Update the existing CAD design based on user request:
User Feedback: "{user_msg}"
Active Modeling Mode: {req.mode.upper()}
Directive: {mode_directive}

Current Design AST (compact):
{compact_ast}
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
                        assistant_reply = f"Applied iterative revisions via **{vlm_client.provider.upper()}** to **{state.assembly_plan.part_name}**."
                    elif "components" in plan_dict:
                        state.assembly_plan = AssemblyPlan(**plan_dict)
                        assistant_reply = f"Applied iterative revisions via **{vlm_client.provider.upper()}** to **{state.assembly_plan.part_name}**."
                    elif "surface_modifier" in plan_dict:
                        from vlm_pipeline.workflow.schema import SurfaceModifier
                        sm_raw = plan_dict["surface_modifier"]
                        state.assembly_plan.surface_modifier = SurfaceModifier(**sm_raw) if isinstance(sm_raw, dict) else None
                        pat = state.assembly_plan.surface_modifier.pattern if state.assembly_plan.surface_modifier else "none"
                        assistant_reply = f"Applied **{pat.upper()}** procedural surface modifier via **{vlm_client.provider.upper()}** to **{state.assembly_plan.part_name}**."
                    else:
                        assistant_reply = "Updated design parameters."
                else:
                    assistant_reply = "Updated assembly parameters."

        # 2. Persist explicit JSON plan & Compile Updated Geometry via OpenCASCADE
        _save_active_plan()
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
                print_settings=state.print_settings,
            )
            state.sliced_3mf_path = Path(slice_res.output_3mf_path) if (slice_res.success and slice_res.output_3mf_path) else None
            is_sliced = slice_res.success
            slicer_status = "Ready (OrcaSlicer 3MF)" if slice_res.success else "Slicing Failed"
            est_time = slice_res.estimated_time_minutes
            filament_grams = slice_res.filament_used_grams
            if slice_res.success:
                sup_txt = "with supports" if slice_res.support_used else "no supports"
                assistant_reply += (
                    f"\n\n⚡ **Sliced for {state.print_settings.printer_model}**: "
                    f"{est_time:.1f} min, {filament_grams:.1f}g {state.print_settings.filament_type} "
                    f"({state.print_settings.layer_height:.2f}mm LH, {state.print_settings.line_width:.2f}mm LW, {sup_txt})."
                )
            else:
                assistant_reply += f"\n\n⚠️ **Slicing failed**: {slice_res.raw_slicer_output or 'Slicer unavailable'}"
        else:
            is_sliced = False
            slicer_status = "Not Sliced"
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
            "slicer_available": slicer.is_available(),
            "estimated_time_minutes": est_time,
            "filament_used_grams": filament_grams,
            "support_used": slice_res.support_used if explicit_slice else False,
            "applied_settings": slice_res.applied_settings if explicit_slice else {},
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


def _build_interactive_agy_prompt(user_msg: str, mode: str, is_first_turn: bool) -> str:
    """Builds a clean conversational + optional CAD-JSON or Sculta-Pipe prompt (zero hardcoded examples)."""
    mode_map = {
        "generative": "FREEFORM ORGANIC (explicit 3D LOFT/REVOLVE/SWEEP/EXTRUDE features + optional surface_modifier)",
        "assembly": "PRECISION MECHANICAL (AssemblyPlan catalog components + CSG operations + optional surface_modifier)",
        "hybrid": "HYBRID (explicit 3D freeform features anchored to a flat Z=0 base + optional surface_modifier)",
        "sculta": "SCULTA-PIPE RUST ENGINE (fast declarative watertight pipe syntax + assert contracts + direct STL boolean modification)",
    }
    mode_desc = mode_map.get(mode, mode_map["generative"])
    compact_ast = (
        state.assembly_plan.model_dump_json(exclude_defaults=True)
        if state.assembly_plan is not None and hasattr(state.assembly_plan, "model_dump_json")
        else None
    )

    audit_summary = None
    if state.telemetry:
        fl = int(state.telemetry.get("floating_shells") or 0)
        nm = int(state.telemetry.get("non_manifold_edges") or 0)
        if fl > 0 or nm > 0:
            notes = "; ".join(state.telemetry.get("audit_notes") or [])
            audit_summary = (
                f"[Active Mesh Audit WARNING]: watertight={state.telemetry.get('is_watertight')}, "
                f"non_manifold_edges={nm}, connected_shells={state.telemetry.get('connected_shells')}, "
                f"floating_shells={fl}. {notes}"
            )

    has_attached_img = bool(state.image_path and state.image_path.exists())
    img_note = (
        f"[Attached Reference Image]: {state.image_path.name} (path: {state.image_path.resolve()})\n"
        f"You MAY use your read_file tool ONLY to visually inspect this image path before answering. "
        f"Do NOT run shell commands, edit files, or browse any other files."
        if has_attached_img
        else None
    )

    imported_note = None
    if state.imported_model_info:
        im = state.imported_model_info
        bb = im.get("bbox_mm") or {}
        stl_fname = state.stl_path.name if state.stl_path else im.get("filename")
        sculta_load_hint = (
            f"\n- Direct Sculta STL modification: you can load this exact mesh directly with `load(\"{stl_fname}\", yup=false) | repair()` and chain `| add(...)`, `| cut(...)`, `| bevel(...)`, `| align_z0(0)`!"
            if mode == "sculta" and stl_fname
            else ""
        )
        imported_note = (
            f"[Imported 3D Model Loaded in Viewport]: {im.get('filename')} ({im.get('format')})\n"
            f"- Envelope: {bb.get('size_x', 0):.1f} x {bb.get('size_y', 0):.1f} x {bb.get('size_z', 0):.1f} mm "
            f"(X=[{bb.get('min_x', 0):.1f},{bb.get('max_x', 0):.1f}], Y=[{bb.get('min_y', 0):.1f},{bb.get('max_y', 0):.1f}], Z=[{bb.get('min_z', 0):.1f},{bb.get('max_z', 0):.1f}])\n"
            f"- Volume: {im.get('volume_cm3', 0):.2f} cm³, Watertight: {im.get('is_watertight')} "
            f"(non_manifold_edges={im.get('non_manifold_edges')}, shells={im.get('connected_shells')}, floating={im.get('floating_shells')}, overhangs>45°={im.get('overhang_faces')})"
            f"{sculta_load_hint}"
        )

    tool_rule = (
        f"IMPORTANT: You may use read_file ONLY to view the attached image at {state.image_path.resolve()}. "
        f"DO NOT run bash commands, edit files, or explore the workspace. REPLY DIRECTLY IN CHAT.\n\n"
        if has_attached_img
        else "IMPORTANT: DO NOT USE ANY TOOLS, BASH COMMANDS, OR FILE OPERATIONS. REPLY DIRECTLY IN CHAT.\n\n"
    )

    # Sculta-Pipe mode prompt (compact live spec from installed sculta binary)
    if mode == "sculta":
        live_spec = ScultaEngine.get_spec_reference()
        sculta_rules = (
            tool_rule +
            "You are an interactive Computational CAD Assistant collaborating directly with the user inside Bambu VLM Studio using the **Sculta-Pipe** Rust CAD engine.\n"
            "COMMUNICATION RULES:\n"
            "1. Talk naturally, concisely, and interactively. If the user is only asking a question without requesting a geometry change, reply in plain text ONLY (no ```sculta block).\n"
            "2. When creating or modifying 3D geometry, write a brief natural response AND include ONE fenced ```sculta block containing ONLY valid Sculta-Pipe code.\n"
            "3. ALWAYS start the script with `units(\"mm\")` and assign the final part to a descriptive snake_case variable name (the last assigned part exports automatically).\n"
            "4. ALWAYS end the script with `| align_z0(0)` on the final part followed by `assert grounded(<part>, 0)` and `assert connected(<part>)` so floating or disconnected geometry is impossible.\n"
            "5. SEAMLESS ORGANIC JUNCTIONS: Avoid abrupt exposed flat shelves when joining limbs/bosses/plates to a curved body — prefer `| smooth_add(..., k=2.0..5.0)` / `| smooth_cut(..., k=1.5..3.0)` for organic transitions, or tuck/taper root ends cleanly inside the parent body.\n"
            "6. Build volume: 256x256x256 mm, minimum wall thickness >= 1.2 mm. Build ONLY what the user requested (zero unrequested/spurious objects).\n"
            "7. If an imported STL is loaded in the viewport and the user asks to modify it directly, use `load(\"<stl_filename>\", yup=false) | repair()` as the base and apply boolean `| add(...)` / `| cut(...)` / `| smooth_add(...)` / `| smooth_cut(...)`.\n"
            f"\n[Official Installed Sculta-Pipe Spec]:\n{live_spec}\n"
        )
        sections = [sculta_rules]
        if state.sculta_script:
            sections.append(f"[Current Active Sculta-Pipe Script]:\n```sculta\n{state.sculta_script}\n```")
        if imported_note:
            sections.append(imported_note)
        if audit_summary:
            sections.append(audit_summary)
        if img_note:
            sections.append(img_note)
        sections.append(f"[Active Modeling Mode]: {mode_desc}")
        sections.append(f"[User Message]: {user_msg}")
        return "\n\n".join(sections)

    if is_first_turn:
        preamble = (
            tool_rule +
            "You are an interactive Computational CAD Assistant collaborating directly with the user inside Bambu VLM Studio.\n"
            "COMMUNICATION RULES:\n"
            "1. Talk naturally, concisely, and interactively: answer questions, discuss printability/design choices, explain your changes, or ask clarifying questions when the request is ambiguous.\n"
            "2. If the user is only asking a question or discussing ideas without asking to create/change the 3D geometry, reply in plain text/markdown ONLY (do NOT include a cad-json block).\n"
            "3. When creating or modifying 3D geometry, write a brief natural response AND include ONE fenced ```cad-json block containing ONLY valid JSON:\n"
            "   - GenerativeCADPlan: {\"part_name\": str, \"description\": str, \"target_material\": \"PLA\", \"features\": [{\"feature_id\": str, \"operation\": \"LOFT\"|\"REVOLVE\"|\"SWEEP\"|\"EXTRUDE\"|\"PLANE_CUT\", \"boolean\": \"BASE\"|\"UNION\"|\"DIFFERENCE\"|\"INTERSECT\", \"ruled\": bool, \"mirror_y\": bool, \"fillet_mm\": float, \"profiles\": [{\"origin\": [x,y,z], \"normal\": [nx,ny,nz], \"x_dir\": [xx,xy,xz], \"shape\": \"ellipse\"|\"circle\"|\"rounded_rect\"|\"spline\"|\"polygon\", \"parameters\": {...}}]}], \"surface_modifier\": null|{...}}\n"
            "   - NEVER use hardcoded `ORGANIC_SHAPE` shortcuts.\n"
            "   - Procedural surface/lattice skins (`smooth`, `voronoi`, `gyroid`, `schwarz_p`, `diamond`, or `none`): use `surface_modifier` (`pattern`, `blend_radius_mm` for `smooth`, or `cell_size_mm`, `strut_thickness_mm` >= 1.2, `shell_thickness_mm`, `solid_core`, `preserve_base_mm`, `preserve_thin_mm`). Use `pattern: \"smooth\"` (`blend_radius_mm`: 1.5–3.5) when smooth organic SDF seam blending is desired on sculpted forms.\n"
            "   - FAST PATCH: If ONLY changing/adding/removing `surface_modifier` on the existing model, emit ONLY `{\"surface_modifier\": {...}}` inside ```cad-json without re-emitting unchanged features.\n"
            "STRICT PHYSICAL & GEOMETRIC INVARIANTS (CRITICAL — VIOLATIONS CAUSE BROKEN PRINTS):\n"
            "4. SINGLE CONNECTED SOLID & ZERO FLOATING OBJECTS: Every design MUST compile to ONE physically connected solid resting on Z=0 (no floating, suspended, or mid-air disconnected parts). Every `UNION` feature MUST physically overlap its parent solid by >= 1.5 mm (or rest directly on Z=0 and merge into the main body).\n"
            "5. SEAMLESS JUNCTIONS — ZERO EXPOSED END-CAP SHELVES: Every `LOFT` terminates in flat planar end-caps. Whenever a `UNION` loft attaches to a parent body (limb-to-torso, plate-to-chest, handle-to-body, neck-to-head), its root/junction station MUST be tapered smaller and tucked completely INSIDE the parent solid's cross-section at that coordinate so ZERO flat planar shelf protrudes outside the parent wall (verify `|center_y| + y_radius < parent_y_radius` and same for X at the junction Z). Use `fillet_mm` on extruded/lofted plates or bosses to avoid raw 90° flat ledges.\n"
            "6. SAFE `DIFFERENCE` CUTS: Never place a `DIFFERENCE` cut that slices completely through a solid and detaches a floating piece, or accidentally punches into an adjacent feature.\n"
            "7. STRICT FAITHFULNESS: Build ONLY what the user requested. Never invent spurious/unrequested props, decorative cutouts, floating rings/arches, or leave stale disconnected features behind when editing.\n"
            "8. EXACT 3D PROFILE FRAME MATH: Always specify explicit `[origin, normal, x_dir]` (with `x_dir` orthogonal to `normal`) on tilted or non-horizontal profiles. In every profile plane: `x_radius` (or `width`) lies along `x_dir`, and `y_radius` (or `height`) lies along `y_dir = normal x x_dir`. Keep `x_dir` sign-consistent across all stations of a `LOFT` to prevent twisting or ballooning.\n"
            "9. OPERATION SEMANTICS: `mirror_y: true` mirrors across Y=0 (`y -> -y`) — ONLY enable it for symmetric left/right pairs, NEVER for single-sided or asymmetric features. `REVOLVE` revolves around `revolve_axis` passing through `prof.origin`. `PLANE_CUT` subtracts the half-space below `cut_offset` along `cut_plane` (`XY`: Z < cut_offset, `XZ`: Y < cut_offset, `YZ`: X < cut_offset).\n"
            "10. Build volume: 256x256x256 mm, resting flat on Z=0, minimum wall/strut >= 1.2 mm.\n"
        )
        sections = [preamble]
        sections.append(
            f"[Current Active CAD AST (compact)]:\n{compact_ast}"
            if compact_ast
            else "[Current Active CAD AST]: None"
        )
        if imported_note:
            sections.append(imported_note)
        if audit_summary:
            sections.append(audit_summary)
        if img_note:
            sections.append(img_note)
        sections.append(f"[Active Modeling Mode]: {mode_desc}")
        sections.append(f"[User Message]: {user_msg}")
        return "\n\n".join(sections)

    # Resumed turn: keep prompt lean so Antigravity uses native conversation memory + prompt caching
    parts = [f"[Active Modeling Mode]: {mode_desc}"]
    if compact_ast:
        parts.append(f"[Current Active CAD AST (compact)]: {compact_ast}")
    if imported_note:
        parts.append(imported_note)
    if audit_summary:
        parts.append(audit_summary)
    if img_note:
        parts.append(img_note)
    parts.append(f"[User Message]: {user_msg}")
    resumed_reminder = (
        "(Remember: you may call read_file ONLY on the attached image path above if needed; do not run shell commands or edit files. "
        if has_attached_img
        else "(Remember: reply naturally without using tools. "
    )
    parts.append(
        resumed_reminder +
        "Include a ```cad-json block ONLY if creating or modifying the 3D model. "
        "Keep every feature physically connected with >=1.5mm overlap, taper & tuck UNION loft root caps fully inside the parent solid (zero exposed flat junction shelves), zero floating/suspended parts, zero unrequested objects, explicit normal/x_dir frames, and safe DIFFERENCE cuts.)"
    )
    return "\n\n".join(parts)


def _extract_sculta_block(full_text: str) -> tuple[str, Optional[str]]:
    """Separates conversational prose from an optional ```sculta / ```sculta-pipe code block."""
    pattern = re.compile(r"```(?:sculta-pipe|sculta)\s*([\s\S]*?)```", re.IGNORECASE)
    matches = list(pattern.finditer(full_text))
    if matches:
        m = matches[-1]
        code = m.group(1).strip()
        if code:
            prose = (full_text[:m.start()] + full_text[m.end():]).strip()
            return prose, code
    return full_text.strip(), None


def _extract_cad_block(full_text: str) -> tuple[str, Optional[Dict[str, Any]], Optional[str]]:
    """Separates conversational prose from an optional ```cad-json / ```json CAD block."""
    pattern = re.compile(r"```(?:cad-json|json)\s*([\s\S]*?)```", re.IGNORECASE)
    matches = list(pattern.finditer(full_text))
    for m in reversed(matches):
        raw_json = m.group(1).strip()
        try:
            parsed = json.loads(raw_json)
            if isinstance(parsed, dict) and any(k in parsed for k in ("features", "components", "surface_modifier")):
                prose = (full_text[:m.start()] + full_text[m.end():]).strip()
                return prose, parsed, raw_json
        except Exception:
            continue

    # Fallback: if entire response is raw JSON without fences
    stripped = full_text.strip()
    if stripped.startswith("{") and stripped.endswith("}"):
        try:
            parsed = json.loads(stripped)
            if isinstance(parsed, dict) and any(k in parsed for k in ("features", "components", "surface_modifier")):
                return "", parsed, stripped
        except Exception:
            pass

    return full_text.strip(), None, None


MAX_VERIFY_RETRIES = 2


def _build_candidate_plan_from_dict(plan_dict: Dict[str, Any]) -> Any:
    """Validates a full plan or surface_modifier patch into a new plan object without mutating active state."""
    from vlm_pipeline.workflow.schema import GenerativeCADPlan, SurfaceModifier

    if "features" in plan_dict:
        return GenerativeCADPlan(**plan_dict)
    if "components" in plan_dict:
        return AssemblyPlan(**plan_dict)
    if "surface_modifier" in plan_dict:
        if state.assembly_plan is None:
            raise ValueError("Cannot apply surface_modifier: no base 3D model is loaded yet.")
        # Clone active plan cleanly so staged verification never mutates live state on failure
        cloned = state.assembly_plan.model_copy(deep=True)
        sm_raw = plan_dict["surface_modifier"]
        cloned.surface_modifier = SurfaceModifier(**sm_raw) if isinstance(sm_raw, dict) else None
        return cloned
    raise ValueError("CAD JSON must contain 'features', 'components', or 'surface_modifier'.")


def _build_telemetry_dict(plan: Any, stl_path: Path, step_path: Optional[Path], stage1: Stage1Result) -> Dict[str, Any]:
    audit = stage1.audit
    return {
        "part_name": getattr(plan, "part_name", "model"),
        "is_watertight": audit.is_watertight if audit else False,
        "non_manifold_edges": audit.non_manifold_edges if audit else 0,
        "connected_shells": audit.connected_shells if audit else 0,
        "floating_shells": audit.floating_shells if audit else 0,
        "floating_shell_bounds": audit.floating_shell_bounds if audit else [],
        "audit_notes": audit.audit_notes if audit else [],
        "overhang_faces": audit.overhang_faces_exceeding_threshold if audit else 0,
        "is_sliced": False,
        "slicer_status": "Not Sliced",
        "slicer_available": slicer.is_available(),
        "estimated_time_minutes": 0.0,
        "filament_used_grams": 0.0,
        "surface_pattern": (
            plan.surface_modifier.pattern
            if getattr(plan, "surface_modifier", None)
            else "none"
        ),
        "step_size_bytes": step_path.stat().st_size if (step_path and step_path.exists()) else 0,
        "stl_size_bytes": stl_path.stat().st_size if (stl_path and stl_path.exists()) else 0,
    }


def _compile_candidate_to_staging(
    plan_dict: Dict[str, Any],
    raw_json: Optional[str],
    attempt_idx: int,
) -> Dict[str, Any]:
    """Compiles a candidate CAD plan into an isolated staging directory, runs Stage 1 audit, and renders 4-view PNG."""
    candidate_plan = _build_candidate_plan_from_dict(plan_dict)
    verify_dir = SESSION_DIR / "verify"
    staging_dir = verify_dir / f"attempt_{attempt_idx}"
    if staging_dir.exists():
        shutil.rmtree(staging_dir, ignore_errors=True)
    staging_dir.mkdir(parents=True, exist_ok=True)

    cad_outputs = AssemblyCompiler.compile_to_cad(candidate_plan, staging_dir / "cad")
    stl_path = cad_outputs["stl"]
    step_path = cad_outputs.get("step")
    build_report = cad_outputs.get("build_report") or {}

    stage1 = CADVerifier.run_stage1(stl_path, build_report=build_report)
    preview_png = staging_dir / "verify_4view.png"
    render_stl_4view_sheet(
        stl_path,
        preview_png,
        title=f"Verification Sheet (Attempt {attempt_idx}) — {getattr(candidate_plan, 'part_name', 'model')}",
    )

    latest_preview = verify_dir / "latest_4view.png"
    shutil.copy2(preview_png, latest_preview)
    state.verify_preview_path = latest_preview

    telemetry = _build_telemetry_dict(candidate_plan, stl_path, step_path, stage1)
    return {
        "plan": candidate_plan,
        "stl_path": stl_path,
        "step_path": step_path,
        "preview_png": preview_png,
        "stage1": stage1,
        "build_report": build_report,
        "telemetry": telemetry,
        "raw_json": raw_json,
    }


def _infer_sculta_part_name(script: str) -> str:
    """Infers the exported part name from the last top-level assignment in a Sculta-Pipe script."""
    assigned = re.findall(r"^\s*([A-Za-z][A-Za-z0-9_]*)\s*=", script, re.MULTILINE)
    for name in reversed(assigned):
        if not name.startswith("_") and name not in ("units", "assert"):
            return _sanitize_cad_stem(name)
    return "sculta_part"


def _compile_sculta_candidate_to_staging(
    script: str,
    attempt_idx: int,
) -> Dict[str, Any]:
    """Evaluates a Sculta-Pipe script into isolated staging, runs Stage 1 + print lint, and prepares 4-view PNG."""
    verify_dir = SESSION_DIR / "verify"
    staging_dir = verify_dir / f"attempt_{attempt_idx}"
    if staging_dir.exists():
        shutil.rmtree(staging_dir, ignore_errors=True)
    staging_dir.mkdir(parents=True, exist_ok=True)

    part_name = _infer_sculta_part_name(script)
    import_dir = state.stl_path.parent if (state.stl_path and state.stl_path.exists()) else (SESSION_DIR / "cad")

    sc_res = ScultaEngine.eval_script(
        script=script,
        output_dir=staging_dir / "cad",
        part_name=part_name,
        allow_import_dir=import_dir,
        render_size=1024,
        export_step=True,
        strict=True,
    )
    if not sc_res.ok or not sc_res.stl_path:
        raise ValueError(sc_res.error or "Sculta evaluation failed.")

    stage1 = CADVerifier.run_stage1(sc_res.stl_path)
    # Include Sculta print-profile lint findings as Stage 1 warnings (or issues if critical)
    for finding in sc_res.lint_findings:
        stage1.warnings.append(f"Sculta lint: {finding}")

    # Prefer Sculta's fast 10ms 1024px quad PNG when grounded; if floating shells exist, render our red-highlight 4-view sheet
    preview_png = sc_res.preview_png
    if (stage1.audit and stage1.audit.floating_shells > 0) or not (preview_png and preview_png.exists()):
        preview_png = staging_dir / "verify_4view.png"
        render_stl_4view_sheet(
            sc_res.stl_path,
            preview_png,
            title=f"Sculta Verification Sheet (Attempt {attempt_idx}) — {part_name}",
        )

    latest_preview = verify_dir / "latest_4view.png"
    shutil.copy2(preview_png, latest_preview)
    state.verify_preview_path = latest_preview

    audit = stage1.audit
    telemetry = {
        "part_name": part_name,
        "engine": "sculta",
        "sculta_elapsed_ms": round(sc_res.elapsed_ms, 2),
        "is_watertight": audit.is_watertight if audit else False,
        "non_manifold_edges": audit.non_manifold_edges if audit else 0,
        "connected_shells": audit.connected_shells if audit else 0,
        "floating_shells": audit.floating_shells if audit else 0,
        "floating_shell_bounds": audit.floating_shell_bounds if audit else [],
        "audit_notes": audit.audit_notes if audit else [],
        "overhang_faces": audit.overhang_faces_exceeding_threshold if audit else 0,
        "is_sliced": False,
        "slicer_status": "Not Sliced",
        "slicer_available": slicer.is_available(),
        "estimated_time_minutes": 0.0,
        "filament_used_grams": 0.0,
        "surface_pattern": "none",
        "step_size_bytes": sc_res.step_path.stat().st_size if (sc_res.step_path and sc_res.step_path.exists()) else 0,
        "stl_size_bytes": sc_res.stl_path.stat().st_size if sc_res.stl_path.exists() else 0,
    }
    return {
        "plan": None,
        "sculta_script": script,
        "stl_path": sc_res.stl_path,
        "step_path": sc_res.step_path,
        "preview_png": preview_png,
        "stage1": stage1,
        "build_report": {
            "engine": "sculta",
            "sculta_elapsed_ms": round(sc_res.elapsed_ms, 2),
            "lint_findings": sc_res.lint_findings,
            "total_compile_ms": round(sc_res.elapsed_ms, 2),
            "feature_trace": [],
        },
        "telemetry": telemetry,
        "raw_json": None,
    }


def _serialize_stage1_for_debug(stage1: Stage1Result) -> Dict[str, Any]:
    audit = stage1.audit
    br = stage1.build_report or {}
    return {
        "passed": stage1.passed,
        "issues": list(stage1.issues),
        "warnings": list(stage1.warnings),
        "bbox_mm": dict(stage1.bbox_mm or {}),
        "triangle_count": int(getattr(stage1, "triangle_count", 0) or 0),
        "overhang_pct": float(getattr(stage1, "overhang_pct", 0.0) or 0.0),
        "watertight": audit.is_watertight if audit else None,
        "non_manifold_edges": audit.non_manifold_edges if audit else None,
        "connected_shells": audit.connected_shells if audit else None,
        "floating_shells": audit.floating_shells if audit else None,
        "floating_shell_bounds": list(audit.floating_shell_bounds) if audit else [],
        "overhang_faces": audit.overhang_faces_exceeding_threshold if audit else None,
        "volume_cm3": round(float(audit.volume_cm3), 3) if audit else None,
        "surface_area_cm2": round(float(audit.surface_area_cm2), 3) if audit else None,
        "used_compound_fallback": bool(br.get("used_compound_fallback", False)),
        "boolean_collapse_features": list(br.get("boolean_collapse_features") or []),
        "empty_cuts": list(br.get("empty_cuts") or []),
        "severing_cuts": list(br.get("severing_cuts") or []),
        "skipped_features": list(br.get("skipped_features") or []),
        "exposed_junction_shelves": list(br.get("exposed_junction_shelves") or []),
        "total_compile_ms": br.get("total_compile_ms"),
    }


def _serialize_stage2_for_debug(stage2: Stage2Result) -> Dict[str, Any]:
    return {
        "passed": stage2.passed,
        "skipped": stage2.skipped,
        "cancelled": stage2.cancelled,
        "duration_seconds": stage2.duration_seconds,
        "provider": getattr(stage2, "provider", ""),
        "visual_score": getattr(stage2, "visual_score", None),
        "silhouette_match": getattr(stage2, "silhouette_match", ""),
        "issues": list(stage2.issues),
        "fix_instructions": stage2.fix_instructions,
        "raw_response": stage2.raw_response,
        "prompt_sent": getattr(stage2, "prompt_sent", ""),
        "stderr_text": getattr(stage2, "stderr_text", ""),
    }


def _promote_staged_candidate(candidate: Dict[str, Any]) -> Dict[str, Any]:
    """Publishes a verified (or user-approved) staged candidate into the live viewport session."""
    cad_dir = SESSION_DIR / "cad"
    cad_dir.mkdir(parents=True, exist_ok=True)

    src_stl: Path = candidate["stl_path"]
    dst_stl = cad_dir / src_stl.name
    shutil.copy2(src_stl, dst_stl)

    dst_step: Optional[Path] = None
    src_step: Optional[Path] = candidate.get("step_path")
    if src_step and src_step.exists():
        dst_step = cad_dir / src_step.name
        shutil.copy2(src_step, dst_step)

    state.assembly_plan = candidate.get("plan")
    state.sculta_script = candidate.get("sculta_script")
    state.stl_path = dst_stl
    state.step_path = dst_step
    state.sliced_3mf_path = None  # Geometry changed -> invalidate previous slice
    state.telemetry = candidate["telemetry"]
    state.pending_candidate = None
    state.imported_model_info = None
    if state.sculta_script:
        try:
            ACTIVE_SCULTA_FILE.write_text(state.sculta_script, encoding="utf-8")
        except Exception:
            pass
        if ACTIVE_PLAN_FILE.exists():
            try:
                ACTIVE_PLAN_FILE.unlink()
            except OSError:
                pass
    else:
        _save_active_plan()
        if ACTIVE_SCULTA_FILE.exists():
            try:
                ACTIVE_SCULTA_FILE.unlink()
            except OSError:
                pass
    return state.telemetry


@app.get("/api/verify-preview.png")
async def get_verify_preview():
    """Serves the latest 4-view shaded verification PNG sheet."""
    if not state.verify_preview_path or not state.verify_preview_path.exists():
        raise HTTPException(status_code=404, detail="No verification preview image available yet.")
    return FileResponse(
        state.verify_preview_path,
        media_type="image/png",
        headers={"Cache-Control": "no-store"},
    )


@app.post("/api/verify/force-apply")
async def force_apply_pending_candidate():
    """Explicit user override to promote a candidate that did not pass all verification retries."""
    if not state.pending_candidate:
        raise HTTPException(status_code=400, detail="No pending unverified candidate model available.")
    telemetry = _promote_staged_candidate(state.pending_candidate)
    return {
        "status": "success",
        "telemetry": telemetry,
        "stl_url": "/api/model.stl",
        "has_sliced_3mf": False,
        "has_step": bool(state.step_path and state.step_path.exists()),
    }


@app.post("/api/chat/cancel")
async def cancel_active_chat():
    """Immediately cancels any running Antigravity generator or Stage 2 verifier process."""
    gen_cancelled = agy_bridge.cancel()
    ver_cancelled = cad_verifier.cancel()
    was_running = bool(gen_cancelled or ver_cancelled)
    return {"status": "cancelled" if was_running else "idle", "cancelled": was_running}


@app.post("/api/chat/stream")
def chat_stream(req: ChatRequest):
    """Real-time SSE streaming chat with mandatory Stage 1 + Stage 2 verification and auto-repair before rendering."""
    user_msg = req.message.strip()
    if not user_msg and not state.image_path:
        raise HTTPException(status_code=400, detail="Please provide a message or upload an image.")

    state.chat_history.append({"role": "user", "content": user_msg})
    cad_verifier.reset_cancel()

    def sse(event_obj: Dict[str, Any]) -> str:
        return f"data: {json.dumps(event_obj)}\n\n"

    def event_generator():
        provider = (vlm_client.provider or "antigravity").lower()
        run_id = debug_store.start_run(
            endpoint="/api/chat/stream",
            provider=provider,
            model=vlm_client.model,
            cad_mode=req.mode,
            user_message=user_msg,
            conversation_id=agy_bridge.conversation_id,
            attached_image=str(state.image_path) if (state.image_path and state.image_path.exists()) else None,
            imported_model=(state.imported_model_info or {}).get("filename"),
        )
        yield sse({"type": "debug_run", "run_id": run_id})

        def _emit_step(stage: str, message: str, level: str = "INFO", duration_ms: Optional[float] = None, details: Optional[Dict[str, Any]] = None) -> str:
            step = debug_store.add_step(run_id, stage, message, level=level, duration_ms=duration_ms, details=details)
            return sse({"type": "debug_step", "run_id": run_id, "step": step})

        # Non-Antigravity providers fall back to standard request wrapped in SSE events
        if provider not in ("antigravity", "agy", "antigravity-cli"):
            yield sse({"type": "status", "message": f"Running {provider.upper()}..."})
            yield _emit_step("vlm.request", f"Dispatching non-streaming turn to provider={provider}")
            t_req = time.monotonic()
            resp = chat_iterate(req)
            dur_ms = round((time.monotonic() - t_req) * 1000.0, 1)
            if isinstance(resp, JSONResponse):
                body = json.loads(resp.body.decode("utf-8"))
                err_msg = body.get("detail") or body.get("reply") or "Failed"
                yield _emit_step("vlm.error", err_msg, level="ERROR", duration_ms=dur_ms)
                debug_store.finish_run(run_id, status="error", error=err_msg)
                yield sse({"type": "error", "message": err_msg, "run_id": run_id})
                return
            debug_store.set_run_fields(run_id, raw_vlm_response=resp.get("reply", ""), vlm_duration_ms=dur_ms)
            yield _emit_step("cad.compiled", f"Completed via {provider} ({dur_ms:.0f} ms)", duration_ms=dur_ms)
            debug_store.finish_run(
                run_id,
                status="passed",
                part_name=(resp.get("telemetry") or {}).get("part_name"),
                engine=provider,
                verified=None,
                updated_cad=True,
                telemetry=resp.get("telemetry"),
            )
            yield sse({"type": "delta", "text": resp.get("reply", "")})
            yield sse({
                "type": "cad_updated",
                "telemetry": resp.get("telemetry", {}),
                "stl_url": "/api/model.stl",
                "has_sliced_3mf": resp.get("has_sliced_3mf", False),
            })
            yield sse({"type": "done", "reply": resp.get("reply", ""), "updated_cad": True, "run_id": run_id})
            return

        is_first_turn = agy_bridge.conversation_id is None
        prompt = _build_interactive_agy_prompt(user_msg, req.mode, is_first_turn=is_first_turn)
        debug_store.set_run_fields(run_id, prompt_sent=prompt)
        yield _emit_step(
            "vlm.prompt",
            f"Built {'initial' if is_first_turn else 'resumed'} prompt ({len(prompt):,} chars, mode={req.mode})",
            details={"is_first_turn": is_first_turn, "prompt_chars": len(prompt), "mode": req.mode},
        )

        full_response = ""
        total_duration_sec = 0.0
        extra_dirs = [state.image_path.parent] if (state.image_path and state.image_path.exists()) else None
        t_vlm = time.monotonic()

        for ev in agy_bridge.stream_turn(prompt=prompt, model=vlm_client.model, add_dirs=extra_dirs):
            etype = ev.get("type")
            if etype == "init":
                debug_store.set_run_fields(run_id, conversation_id=ev.get("conversation_id"))
                yield sse(ev)
            elif etype == "status":
                yield _emit_step("vlm.status", ev.get("message", ""))
                yield sse(ev)
            elif etype == "delta":
                yield sse(ev)
            elif etype == "cancelled":
                yield _emit_step("vlm.cancelled", ev.get("message", "Cancelled"), level="WARN")
                debug_store.finish_run(run_id, status="cancelled", conversation_id=agy_bridge.conversation_id)
                yield sse(ev)
                return
            elif etype == "error":
                err_msg = ev.get("message", "Antigravity stream error")
                yield _emit_step("vlm.error", err_msg, level="ERROR")
                debug_store.finish_run(run_id, status="error", error=err_msg, conversation_id=agy_bridge.conversation_id)
                yield sse(ev)
                return
            elif etype == "result":
                full_response = ev.get("response", "")
                total_duration_sec += float(ev.get("duration_seconds", 0.0) or 0.0)

        vlm_ms = round((time.monotonic() - t_vlm) * 1000.0, 1)
        debug_store.set_run_fields(run_id, raw_vlm_response=full_response, vlm_duration_ms=vlm_ms)
        yield _emit_step(
            "vlm.response",
            f"Received VLM reply ({len(full_response):,} chars in {vlm_ms / 1000.0:.1f}s)",
            duration_ms=vlm_ms,
        )

        prose, sculta_code = _extract_sculta_block(full_response)
        cad_dict: Optional[Dict[str, Any]] = None
        raw_json: Optional[str] = None
        candidate_kind: Optional[str] = None

        if sculta_code is not None:
            candidate_kind = "sculta"
            debug_store.set_run_fields(run_id, extracted_kind="sculta", extracted_code=sculta_code, engine="sculta")
            yield _emit_step("parse.cad", f"Extracted ```sculta script ({len(sculta_code):,} chars)")
        else:
            prose, cad_dict, raw_json = _extract_cad_block(full_response)
            if cad_dict is not None:
                candidate_kind = "cad-json"
                feat_cnt = len(cad_dict.get("features") or cad_dict.get("components") or [])
                debug_store.set_run_fields(
                    run_id,
                    extracted_kind="cad-json",
                    extracted_code=raw_json or json.dumps(cad_dict, indent=2),
                    engine="opencascade",
                    part_name=cad_dict.get("part_name"),
                )
                yield _emit_step(
                    "parse.cad",
                    f"Extracted ```cad-json plan ({cad_dict.get('part_name', 'unnamed')}, {feat_cnt} feature(s))",
                )
            else:
                debug_store.set_run_fields(run_id, extracted_kind="none")
                yield _emit_step("parse.cad", "No CAD block in response (conversational reply only)")

        updated_cad = False
        verified_ok: Optional[bool] = None
        final_telemetry: Optional[Dict[str, Any]] = None
        final_error: Optional[str] = None

        if candidate_kind is not None:
            max_attempts = MAX_VERIFY_RETRIES + 1
            last_candidate: Optional[Dict[str, Any]] = None
            best_candidate: Optional[Dict[str, Any]] = None
            best_rank: Optional[tuple] = None
            last_issues: List[str] = []
            last_fix_instructions = ""

            for attempt in range(max_attempts):
                if cad_verifier.is_cancelled():
                    yield _emit_step("verify.cancelled", "Verification cancelled by user.", level="WARN")
                    debug_store.finish_run(run_id, status="cancelled", conversation_id=agy_bridge.conversation_id)
                    yield sse({"type": "cancelled", "message": "Verification cancelled by user."})
                    return

                attempt_num = attempt + 1
                engine_label = "Sculta-Pipe (Rust)" if candidate_kind == "sculta" else "OpenCASCADE CAD"
                yield sse({
                    "type": "status",
                    "message": f"Compiling {engine_label} (Attempt {attempt_num}/{max_attempts})...",
                })
                yield _emit_step("compile.start", f"Compiling {engine_label} (Attempt {attempt_num}/{max_attempts})")

                # Stage 1: Staged compile + deterministic topology/connectivity audit + 4-view render
                t_compile = time.monotonic()
                try:
                    if candidate_kind == "sculta":
                        candidate = _compile_sculta_candidate_to_staging(sculta_code or "", attempt_idx=attempt_num)
                    else:
                        candidate = _compile_candidate_to_staging(cad_dict or {}, raw_json, attempt_idx=attempt_num)
                except Exception as compile_err:
                    compile_ms = round((time.monotonic() - t_compile) * 1000.0, 1)
                    tb_str = traceback.format_exc()
                    err_msg = f"{engine_label} compilation failed: {compile_err}"
                    final_error = err_msg
                    last_issues = [err_msg]
                    last_fix_instructions = (
                        "Fix the Sculta-Pipe syntax, selector, or assert contract error so the script evaluates cleanly."
                        if candidate_kind == "sculta"
                        else "Fix the JSON schema or OpenCASCADE geometry error so the plan compiles cleanly."
                    )
                    debug_store.upsert_attempt(run_id, attempt_num, {
                        "engine": candidate_kind,
                        "compile_ms": compile_ms,
                        "compile_error": err_msg,
                        "compile_traceback": tb_str,
                        "code": sculta_code if candidate_kind == "sculta" else raw_json,
                        "passed": False,
                    })
                    yield _emit_step("compile.error", err_msg, level="ERROR", duration_ms=compile_ms)

                    if attempt < MAX_VERIFY_RETRIES:
                        yield sse({
                            "type": "verification_result",
                            "passed": False,
                            "retrying": True,
                            "attempt": attempt_num,
                            "max_attempts": max_attempts,
                            "issues": last_issues,
                            "preview_url": None,
                        })
                        yield sse({
                            "type": "status",
                            "message": f"Compile error — auto-fixing (Retry {attempt_num}/{MAX_VERIFY_RETRIES})...",
                        })
                        repair_prompt = CADVerifier.build_repair_prompt(
                            user_msg,
                            attempt_num,
                            MAX_VERIFY_RETRIES,
                            Stage1Result(passed=False, issues=[err_msg]),
                            Stage2Result(passed=False, issues=[], fix_instructions=last_fix_instructions),
                            format_kind=candidate_kind,
                        )
                        debug_store.upsert_attempt(run_id, attempt_num, {"repair_prompt": repair_prompt})
                        yield _emit_step("repair.start", f"Auto-repair turn {attempt_num}/{MAX_VERIFY_RETRIES} after compile error", level="WARN")
                        repair_response = ""
                        for rev in agy_bridge.stream_turn(prompt=repair_prompt, model=vlm_client.model):
                            retype = rev.get("type")
                            if retype == "status":
                                yield sse({"type": "status", "message": f"Auto-repair ({attempt_num}/{MAX_VERIFY_RETRIES}): {rev.get('message', '')}"})
                            elif retype == "cancelled":
                                debug_store.finish_run(run_id, status="cancelled", conversation_id=agy_bridge.conversation_id)
                                yield sse(rev)
                                return
                            elif retype == "error":
                                debug_store.finish_run(run_id, status="error", error=rev.get("message"), conversation_id=agy_bridge.conversation_id)
                                yield sse(rev)
                                return
                            elif retype == "result":
                                repair_response = rev.get("response", "")
                                total_duration_sec += float(rev.get("duration_seconds", 0.0) or 0.0)
                        debug_store.upsert_attempt(run_id, attempt_num, {"repair_raw_response": repair_response})
                        if candidate_kind == "sculta":
                            rep_prose, rep_code = _extract_sculta_block(repair_response)
                            if rep_code is None:
                                verified_ok = False
                                yield sse({"type": "compile_error", "message": err_msg, "sculta_code": sculta_code})
                                break
                            if rep_prose:
                                prose = rep_prose
                            sculta_code = rep_code
                        else:
                            rep_prose, rep_dict, rep_raw = _extract_cad_block(repair_response)
                            if rep_dict is None:
                                verified_ok = False
                                yield sse({"type": "compile_error", "message": err_msg, "cad_json": raw_json})
                                break
                            if rep_prose:
                                prose = rep_prose
                            cad_dict, raw_json = rep_dict, rep_raw
                        continue
                    else:
                        verified_ok = False
                        yield sse({
                            "type": "compile_error",
                            "message": err_msg,
                            "cad_json": raw_json,
                            "sculta_code": sculta_code,
                        })
                        break

                compile_ms = round((time.monotonic() - t_compile) * 1000.0, 1)
                last_candidate = candidate
                stage1: Stage1Result = candidate["stage1"]
                br = candidate.get("build_report") or stage1.build_report or {}
                attempt_preview_url = debug_store.save_attempt_preview(run_id, attempt_num, candidate.get("preview_png"))
                part_nm = (candidate.get("telemetry") or {}).get("part_name")
                if part_nm:
                    debug_store.set_run_fields(run_id, part_name=part_nm)

                debug_store.upsert_attempt(run_id, attempt_num, {
                    "engine": candidate_kind,
                    "part_name": part_nm,
                    "compile_ms": compile_ms,
                    "compile_error": None,
                    "code": sculta_code if candidate_kind == "sculta" else raw_json,
                    "preview_url": attempt_preview_url,
                    "stage1": _serialize_stage1_for_debug(stage1),
                    "feature_trace": list(br.get("feature_trace") or []),
                })
                s1_lvl = "ERROR" if not stage1.passed else ("WARN" if stage1.warnings else "INFO")
                yield _emit_step(
                    "stage1.done",
                    (
                        f"Attempt {attempt_num} Stage 1 {'PASSED' if stage1.passed else 'FAILED'} in {compile_ms:.0f}ms "
                        f"(shells={stage1.audit.connected_shells if stage1.audit else '?'}, "
                        f"floating={stage1.audit.floating_shells if stage1.audit else '?'}, "
                        f"overhangs={stage1.audit.overhang_faces_exceeding_threshold if stage1.audit else '?'}, "
                        f"issues={len(stage1.issues)}, warnings={len(stage1.warnings)})"
                    ),
                    level=s1_lvl,
                    duration_ms=compile_ms,
                )

                if cad_verifier.is_cancelled():
                    yield _emit_step("verify.cancelled", "Verification cancelled by user.", level="WARN")
                    debug_store.finish_run(run_id, status="cancelled", conversation_id=agy_bridge.conversation_id)
                    yield sse({"type": "cancelled", "message": "Verification cancelled by user."})
                    return

                # Stage 2: Independent 4-view solid-shaded visual verification
                yield sse({
                    "type": "status",
                    "message": f"Stage 2: Visual 4-view verification (Attempt {attempt_num}/{max_attempts})...",
                })
                t_s2 = time.monotonic()
                stage2 = cad_verifier.run_stage2_visual(
                    user_request=user_msg,
                    preview_png=candidate["preview_png"],
                    stage1=stage1,
                    vlm_client=vlm_client,
                    reference_image_path=state.image_path,
                )
                s2_ms = round((time.monotonic() - t_s2) * 1000.0, 1)
                total_duration_sec += float(stage2.duration_seconds or 0.0)

                debug_store.upsert_attempt(run_id, attempt_num, {
                    "stage2": _serialize_stage2_for_debug(stage2),
                    "stage2_ms": s2_ms,
                })

                if stage2.cancelled or cad_verifier.is_cancelled():
                    yield _emit_step("verify.cancelled", "Stage 2 visual verification cancelled.", level="WARN")
                    debug_store.finish_run(run_id, status="cancelled", conversation_id=agy_bridge.conversation_id)
                    yield sse({"type": "cancelled", "message": "Verification cancelled by user."})
                    return

                s2_state = "SKIPPED" if stage2.skipped else ("PASSED" if stage2.passed else "FAILED")
                s2_score_tag = (
                    f", score={stage2.visual_score}/10" if stage2.visual_score is not None else ""
                )
                s2_sil_tag = (
                    f", silhouette={stage2.silhouette_match}" if stage2.silhouette_match else ""
                )
                yield _emit_step(
                    "stage2.done",
                    f"Attempt {attempt_num} Stage 2 Visual QA {s2_state} in {s2_ms / 1000.0:.1f}s (issues={len(stage2.issues)}{s2_score_tag}{s2_sil_tag})",
                    level="ERROR" if (not stage2.passed and not stage2.skipped) else ("WARN" if stage2.skipped else "INFO"),
                    duration_ms=s2_ms,
                )

                passed_all = stage1.passed and stage2.passed
                all_issues = list(stage1.issues) + (list(stage2.issues) if not stage2.passed else [])
                last_issues = all_issues
                last_fix_instructions = stage2.fix_instructions
                debug_store.upsert_attempt(run_id, attempt_num, {"passed": passed_all})

                if passed_all:
                    telemetry = _promote_staged_candidate(candidate)
                    final_telemetry = telemetry
                    updated_cad = True
                    verified_ok = True
                    yield _emit_step("cad.promoted", f"Promoted verified {telemetry.get('part_name', 'model')} to 3D viewport")
                    yield sse({
                        "type": "verification_result",
                        "passed": True,
                        "retrying": False,
                        "attempt": attempt_num,
                        "max_attempts": max_attempts,
                        "issues": [],
                        "warnings": stage1.warnings,
                        "stage2_skipped": stage2.skipped,
                        "stage2_duration": stage2.duration_seconds,
                        "engine": candidate_kind,
                        "sculta_elapsed_ms": telemetry.get("sculta_elapsed_ms"),
                        "preview_url": "/api/verify-preview.png",
                        "run_id": run_id,
                    })
                    yield sse({
                        "type": "cad_updated",
                        "telemetry": telemetry,
                        "stl_url": "/api/model.stl",
                        "has_sliced_3mf": False,
                        "has_step": bool(state.step_path and state.step_path.exists()),
                        "cad_json": raw_json,
                        "sculta_code": sculta_code,
                    })
                    break

                # Verification failed on this attempt — preserve the BEST candidate across attempts
                cand_rank = (
                    1 if stage1.passed else 0,
                    -len(stage1.issues),
                    int(stage2.visual_score or 0),
                    -len(all_issues),
                )
                if best_rank is None or cand_rank > best_rank:
                    best_rank = cand_rank
                    best_candidate = candidate
                state.pending_candidate = best_candidate or candidate
                if attempt < MAX_VERIFY_RETRIES:
                    yield sse({
                        "type": "verification_result",
                        "passed": False,
                        "retrying": True,
                        "attempt": attempt_num,
                        "max_attempts": max_attempts,
                        "issues": all_issues,
                        "fix_instructions": stage2.fix_instructions,
                        "preview_url": "/api/verify-preview.png",
                        "run_id": run_id,
                    })
                    yield sse({
                        "type": "status",
                        "message": f"Verifier caught {len(all_issues)} issue(s) — auto-fixing (Retry {attempt_num}/{MAX_VERIFY_RETRIES})...",
                    })
                    repair_prompt = CADVerifier.build_repair_prompt(
                        user_msg,
                        attempt_num,
                        MAX_VERIFY_RETRIES,
                        stage1,
                        stage2,
                        format_kind=candidate_kind,
                    )
                    debug_store.upsert_attempt(run_id, attempt_num, {"repair_prompt": repair_prompt})
                    yield _emit_step(
                        "repair.start",
                        f"Auto-repair retry {attempt_num}/{MAX_VERIFY_RETRIES} for {len(all_issues)} issue(s)",
                        level="WARN",
                    )
                    repair_response = ""
                    for rev in agy_bridge.stream_turn(prompt=repair_prompt, model=vlm_client.model):
                        retype = rev.get("type")
                        if retype == "status":
                            yield sse({"type": "status", "message": f"Auto-repair ({attempt_num}/{MAX_VERIFY_RETRIES}): {rev.get('message', '')}"})
                        elif retype == "cancelled":
                            debug_store.finish_run(run_id, status="cancelled", conversation_id=agy_bridge.conversation_id)
                            yield sse(rev)
                            return
                        elif retype == "error":
                            debug_store.finish_run(run_id, status="error", error=rev.get("message"), conversation_id=agy_bridge.conversation_id)
                            yield sse(rev)
                            return
                        elif retype == "result":
                            repair_response = rev.get("response", "")
                            total_duration_sec += float(rev.get("duration_seconds", 0.0) or 0.0)
                    debug_store.upsert_attempt(run_id, attempt_num, {"repair_raw_response": repair_response})

                    if candidate_kind == "sculta":
                        rep_prose, rep_code = _extract_sculta_block(repair_response)
                        if rep_code is None:
                            verified_ok = False
                            yield _emit_step("repair.failed", "Auto-repair reply contained no ```sculta block.", level="ERROR")
                            yield sse({
                                "type": "verification_failed",
                                "attempts": attempt_num,
                                "issues": all_issues + ["Auto-repair response did not contain a valid ```sculta block."],
                                "fix_instructions": last_fix_instructions,
                                "preview_url": "/api/verify-preview.png",
                                "sculta_code": sculta_code,
                                "can_force_apply": last_candidate is not None,
                                "run_id": run_id,
                            })
                            break
                        if rep_prose:
                            prose = rep_prose
                        sculta_code = rep_code
                    else:
                        rep_prose, rep_dict, rep_raw = _extract_cad_block(repair_response)
                        if rep_dict is None:
                            verified_ok = False
                            yield _emit_step("repair.failed", "Auto-repair reply contained no ```cad-json block.", level="ERROR")
                            yield sse({
                                "type": "verification_failed",
                                "attempts": attempt_num,
                                "issues": all_issues + ["Auto-repair response did not contain a valid cad-json block."],
                                "fix_instructions": last_fix_instructions,
                                "preview_url": "/api/verify-preview.png",
                                "cad_json": raw_json,
                                "can_force_apply": last_candidate is not None,
                                "run_id": run_id,
                            })
                            break
                        if rep_prose:
                            prose = rep_prose
                        cad_dict, raw_json = rep_dict, rep_raw
                else:
                    verified_ok = False
                    yield _emit_step("verify.exhausted", f"Verification failed after {attempt_num} attempt(s).", level="ERROR")
                    yield sse({
                        "type": "verification_failed",
                        "attempts": attempt_num,
                        "issues": all_issues,
                        "fix_instructions": last_fix_instructions,
                        "preview_url": "/api/verify-preview.png",
                        "cad_json": raw_json,
                        "sculta_code": sculta_code,
                        "can_force_apply": last_candidate is not None,
                        "run_id": run_id,
                    })

        run_status = (
            "passed" if updated_cad
            else ("failed" if verified_ok is False else ("chat_only" if candidate_kind is None else "error"))
        )
        debug_store.finish_run(
            run_id,
            status=run_status,
            part_name=(final_telemetry or state.telemetry or {}).get("part_name"),
            engine=candidate_kind or provider,
            verified=verified_ok,
            updated_cad=updated_cad,
            telemetry=final_telemetry,
            error=final_error,
            conversation_id=agy_bridge.conversation_id,
        )

        final_reply = prose if prose else (
            f"Compiled & verified **{state.telemetry.get('part_name', 'model')}**."
            if updated_cad
            else (
                "Candidate CAD did not pass verification after auto-repair retries. Review the verification sheet below."
                if verified_ok is False
                else full_response.strip()
            )
        )
        state.chat_history.append({"role": "assistant", "content": final_reply})
        yield sse({
            "type": "done",
            "reply": final_reply,
            "conversation_id": agy_bridge.conversation_id,
            "duration_seconds": round(total_duration_sec, 1),
            "updated_cad": updated_cad,
            "verified": verified_ok,
            "cad_json": raw_json,
            "sculta_code": sculta_code,
            "run_id": run_id,
        })

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.get("/api/session")
async def get_session_state():
    """Returns real current session state, loaded model telemetry, slicer availability, and active PrintSettings."""
    has_stl = bool(state.stl_path and state.stl_path.exists())
    has_step = bool(state.step_path and state.step_path.exists())
    has_sliced = bool(state.sliced_3mf_path and state.sliced_3mf_path.exists())
    slicer_available = slicer.is_available()
    return {
        "has_model": has_stl,
        "has_step": has_step,
        "has_sliced_3mf": has_sliced,
        "part_name": state.telemetry.get("part_name") if has_stl else None,
        "slicer_available": slicer_available,
        "slicer_bin": slicer.slicer_bin if slicer_available else None,
        "sculta_available": ScultaEngine.is_available(),
        "sculta_version": ScultaEngine.get_version(),
        "has_sculta_script": bool(state.sculta_script),
        "conversation_id": agy_bridge.conversation_id,
        "telemetry": state.telemetry if has_stl else {},
        "print_settings": state.print_settings.model_dump(),
    }


@app.get("/api/print-settings")
async def get_print_settings():
    """Returns active user-configurable PrintSettings and available printer/filament/nozzle presets."""
    return {
        "settings": state.print_settings.model_dump(),
        "available_printers": list_available_printers(),
        "filament_presets": FILAMENT_PRESETS,
        "nozzle_presets": NOZZLE_PRESETS,
    }


@app.post("/api/print-settings")
async def update_print_settings(new_settings: PrintSettings):
    """Updates active PrintSettings and invalidates stale sliced 3MF so updated settings are always re-sliced."""
    state.print_settings = new_settings
    _save_print_settings()
    # Invalidate previously sliced 3MF since print parameters changed
    state.sliced_3mf_path = None
    if state.telemetry:
        state.telemetry["is_sliced"] = False
        state.telemetry["slicer_status"] = "Settings Changed (Re-slice Required)"
    return {
        "status": "success",
        "settings": state.print_settings.model_dump(),
        "requires_reslice": True,
    }


@app.post("/api/slice")
def trigger_slice():
    """Explicit on-demand slicing endpoint using active PrintSettings & official flattened Bambu profiles."""
    if not state.stl_path or not state.stl_path.exists():
        raise HTTPException(status_code=400, detail="No 3D model loaded to slice. Please generate a model first.")

    t_sl = time.monotonic()
    debug_store.log_event(
        category="slicer.start",
        message=f"Slicing {state.stl_path.name} for {state.print_settings.printer_model} ({state.print_settings.nozzle_diameter}mm)",
        details=state.print_settings.model_dump(),
    )
    slice_res = slicer.slice_to_3mf(
        input_model_path=state.stl_path,
        output_dir=SESSION_DIR / "sliced",
        print_settings=state.print_settings,
    )
    sl_ms = round((time.monotonic() - t_sl) * 1000.0, 1)
    state.sliced_3mf_path = Path(slice_res.output_3mf_path) if (slice_res.success and slice_res.output_3mf_path) else None

    debug_store.log_event(
        category="slicer.done",
        message=(
            f"Slicing {'SUCCEEDED' if slice_res.success else 'FAILED'} in {sl_ms / 1000.0:.1f}s "
            f"(time={slice_res.estimated_time_minutes:.1f}m, grams={slice_res.filament_used_grams:.1f}g, layers={slice_res.layer_count})"
        ),
        level="INFO" if slice_res.success else "ERROR",
        details={
            "duration_ms": sl_ms,
            "output_3mf": str(slice_res.output_3mf_path) if slice_res.output_3mf_path else None,
            "raw_output": (slice_res.raw_slicer_output or "")[-4000:],
        },
    )

    state.telemetry["is_sliced"] = slice_res.success
    state.telemetry["slicer_status"] = "Sliced (3MF Ready)" if slice_res.success else "Slicing Failed"
    state.telemetry["estimated_time_minutes"] = slice_res.estimated_time_minutes
    state.telemetry["filament_used_grams"] = slice_res.filament_used_grams
    state.telemetry["layer_count"] = slice_res.layer_count
    state.telemetry["support_used"] = slice_res.support_used
    state.telemetry["applied_settings"] = slice_res.applied_settings

    return {
        "status": "success" if slice_res.success else "failed",
        "is_sliced": slice_res.success,
        "slicer_status": state.telemetry["slicer_status"],
        "error_detail": slice_res.raw_slicer_output if not slice_res.success else None,
        "printer_label": state.print_settings.printer_model,
        "estimated_time_minutes": slice_res.estimated_time_minutes,
        "filament_used_grams": slice_res.filament_used_grams,
        "layer_count": slice_res.layer_count,
        "support_used": slice_res.support_used,
        "applied_settings": slice_res.applied_settings,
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
    part_name = (
        getattr(state.assembly_plan, "part_name", None)
        or state.telemetry.get("part_name")
        or state.step_path.stem
    )
    return FileResponse(state.step_path, media_type="application/step", filename=f"{part_name}.step")


@app.get("/api/model.3mf")
async def download_3mf():
    """Serves the sliced .gcode.3mf archive ready for Bambu Connect / Bambu Studio / SD card."""
    if not state.sliced_3mf_path or not state.sliced_3mf_path.exists():
        raise HTTPException(status_code=404, detail="No sliced .gcode.3mf file available. Click 'Slice Model' first.")
    try:
        os.chmod(state.sliced_3mf_path, 0o644)
    except OSError:
        pass
    return FileResponse(
        state.sliced_3mf_path,
        media_type="application/octet-stream",
        filename=state.sliced_3mf_path.name,
    )


class Export3MFRequest(BaseModel):
    reveal: bool = False


@app.post("/api/export-3mf")
async def export_3mf_to_downloads(req: Export3MFRequest):
    """Copies the sliced .gcode.3mf to ~/Downloads so it works reliably even in embedded IDE browsers."""
    import subprocess
    if not state.sliced_3mf_path or not state.sliced_3mf_path.exists():
        raise HTTPException(status_code=400, detail="No sliced .gcode.3mf available. Click 'Slice Model' first.")

    downloads_dir = Path.home() / "Downloads"
    downloads_dir.mkdir(parents=True, exist_ok=True)
    dest = downloads_dir / state.sliced_3mf_path.name
    shutil.copy2(state.sliced_3mf_path, dest)
    try:
        os.chmod(dest, 0o644)
    except OSError:
        pass

    revealed = False
    if req.reveal:
        opener = shutil.which("nautilus") or shutil.which("xdg-open")
        if opener:
            try:
                cmd = [opener, "--select", str(dest)] if Path(opener).name == "nautilus" else [opener, str(downloads_dir)]
                subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
                revealed = True
            except Exception:
                pass

    return {
        "status": "success",
        "filename": dest.name,
        "saved_path": str(dest),
        "size_mb": round(dest.stat().st_size / (1024 * 1024), 2),
        "revealed": revealed,
    }


class OpenExternalRequest(BaseModel):
    target: str = "bambu-connect"  # "bambu-connect", "orca", or "folder"


@app.post("/api/open-external")
async def open_external_app(req: OpenExternalRequest):
    """Opens the sliced .gcode.3mf in an actually installed local desktop app (never silently fails)."""
    import subprocess
    from urllib.parse import quote

    if not state.sliced_3mf_path or not state.sliced_3mf_path.exists():
        raise HTTPException(status_code=400, detail="Slice the model first before opening externally.")

    try:
        os.chmod(state.sliced_3mf_path, 0o644)
    except OSError:
        pass

    abs_path = str(state.sliced_3mf_path.resolve())
    name = state.sliced_3mf_path.name

    if req.target == "bambu-connect":
        # Check whether Bambu Connect binary or URL scheme handler is genuinely installed
        bc_bin = shutil.which("bambu-connect")
        scheme_handler = ""
        try:
            q = subprocess.run(
                ["xdg-mime", "query", "default", "x-scheme-handler/bambu-connect"],
                capture_output=True, text=True, timeout=3
            )
            scheme_handler = q.stdout.strip()
        except Exception:
            pass

        if not bc_bin and not scheme_handler:
            return {
                "status": "not_installed",
                "target": "bambu-connect",
                "error": (
                    "Bambu Connect is NOT installed on this Linux machine (no bambu-connect binary or URL handler found). "
                    "Use 'Open in OrcaSlicer' or 'Save to ~/Downloads' instead, or install Bambu Connect from bambulab.com."
                ),
            }

        url = f"bambu-connect://import-file?path={quote(abs_path)}&name={quote(name)}&version=1.0.0"
        try:
            cmd = [bc_bin, url] if bc_bin else ["xdg-open", url]
            subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            return {"status": "launched", "target": "bambu-connect", "url": url, "file_path": abs_path}
        except Exception as e:
            return {"status": "error", "target": "bambu-connect", "error": str(e)}

    if req.target == "bambu-studio":
        # Prefer installed Flatpak Bambu Studio (zero host library mismatch), fall back to binary
        has_flatpak = False
        if shutil.which("flatpak"):
            try:
                chk = subprocess.run(
                    ["flatpak", "info", "com.bambulab.BambuStudio"],
                    capture_output=True, text=True, timeout=5
                )
                has_flatpak = chk.returncode == 0
            except Exception:
                pass

        if has_flatpak:
            try:
                subprocess.Popen(
                    ["flatpak", "run", "com.bambulab.BambuStudio", abs_path],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )
                return {"status": "launched", "target": "bambu-studio", "file_path": abs_path, "filename": name}
            except Exception as e:
                return {"status": "error", "target": "bambu-studio", "error": str(e)}

        bs_bin = shutil.which("bambu-studio") or str(Path.home() / ".local" / "bin" / "bambu-studio")
        if Path(bs_bin).is_file():
            try:
                subprocess.Popen([bs_bin, abs_path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
                return {"status": "launched", "target": "bambu-studio", "file_path": abs_path, "filename": name}
            except Exception as e:
                return {"status": "error", "target": "bambu-studio", "error": str(e)}

        return {"status": "not_installed", "target": "bambu-studio", "error": "Bambu Studio is not installed."}

    if req.target == "orca":
        orca_bin = shutil.which("orca-slicer") or str(Path.home() / ".local" / "bin" / "orca-slicer")
        if not Path(orca_bin).is_file():
            return {"status": "not_installed", "target": "orca", "error": "OrcaSlicer binary not found."}
        try:
            subprocess.Popen([orca_bin, abs_path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            return {"status": "launched", "target": "orca", "file_path": abs_path, "filename": name}
        except Exception as e:
            return {"status": "error", "target": "orca", "error": str(e)}

    return await export_3mf_to_downloads(Export3MFRequest(reveal=True))


@app.get("/api/bambu-connect-url")
async def get_bambu_connect_url():
    """Returns Bambu Connect deep-link metadata plus real installation check."""
    import subprocess
    if not state.sliced_3mf_path or not state.sliced_3mf_path.exists():
        raise HTTPException(status_code=400, detail="Slice the model first before opening in Bambu Connect.")
    from urllib.parse import quote
    abs_path = str(state.sliced_3mf_path.resolve())
    name = state.sliced_3mf_path.name
    url = f"bambu-connect://import-file?path={quote(abs_path)}&name={quote(name)}&version=1.0.0"
    installed = bool(shutil.which("bambu-connect"))
    if not installed:
        try:
            q = subprocess.run(["xdg-mime", "query", "default", "x-scheme-handler/bambu-connect"], capture_output=True, text=True, timeout=3)
            installed = bool(q.stdout.strip())
        except Exception:
            pass
    return {
        "url": url,
        "installed": installed,
        "file_path": abs_path,
        "filename": name,
    }


class PrinterModeUpdate(BaseModel):
    mode: str  # "lan" or "cloud"


@app.post("/api/printer/mode")
async def set_printer_mode(req: PrinterModeUpdate):
    """Switches active printer connection mode between Local LAN and Bambu Cloud."""
    if req.mode not in ("lan", "cloud"):
        raise HTTPException(status_code=400, detail="Mode must be 'lan' or 'cloud'.")
    bambu.set_mode(req.mode)
    return await get_printer_status(rescan=False)


class PrinterConfigUpdate(BaseModel):
    ip: str
    serial: str
    access_code: str = ""
    model_name: str = ""
    printer_name: str = ""


@app.post("/api/printer-config")
async def update_printer_config(req: PrinterConfigUpdate):
    """Configures the active Bambu Lab printer target for Local LAN mode."""
    model_name = req.model_name.strip()
    bambu.configure(
        ip=req.ip.strip(),
        serial=req.serial.strip(),
        access_code=req.access_code.strip(),
        model_name=model_name,
        printer_name=req.printer_name.strip(),
        connection_mode="lan",
    )
    if model_name and model_name in list_available_printers() and state.print_settings.printer_model != model_name:
        state.print_settings.printer_model = model_name
        _save_print_settings()
    return await get_printer_status(rescan=False)


class CloudLoginRequest(BaseModel):
    email: str = ""
    password: str = ""
    access_token: str = ""
    region: str = "global"


@app.post("/api/cloud/login")
async def cloud_login(req: CloudLoginRequest):
    """Signs in to Bambu Cloud (email/password or direct access token) without needing LAN Only Mode."""
    if req.access_token.strip():
        res = bambu.cloud.set_token(req.access_token.strip(), region=req.region, email=req.email)
    else:
        if not req.email.strip() or not req.password:
            raise HTTPException(status_code=400, detail="Provide Bambu Cloud email & password, or an access token.")
        res = bambu.cloud.login(req.email.strip(), req.password, region=req.region)

    if res.get("status") == "AUTHENTICATED":
        bambu.set_mode("cloud")
        devices = res.get("devices") or []
        if devices and not bambu.serial:
            first = devices[0]
            bambu.configure(
                serial=first.get("serial", ""),
                model_name=first.get("model_name", ""),
                printer_name=first.get("name", ""),
                connection_mode="cloud",
            )
    return res


class CloudVerifyRequest(BaseModel):
    email: str
    code: str
    region: str = "global"


@app.post("/api/cloud/verify")
async def cloud_verify(req: CloudVerifyRequest):
    """Completes Bambu Cloud login with the 6-digit email verification code."""
    res = bambu.cloud.verify_code(req.email.strip(), req.code.strip(), region=req.region)
    if res.get("status") == "AUTHENTICATED":
        bambu.set_mode("cloud")
        devices = res.get("devices") or []
        if devices and not bambu.serial:
            first = devices[0]
            bambu.configure(
                serial=first.get("serial", ""),
                model_name=first.get("model_name", ""),
                printer_name=first.get("name", ""),
                connection_mode="cloud",
            )
    return res


@app.post("/api/cloud/logout")
async def cloud_logout():
    """Logs out of Bambu Cloud and removes the local session token."""
    bambu.cloud.logout()
    return await get_printer_status(rescan=False)


class CloudDeviceSelectRequest(BaseModel):
    serial: str
    model_name: str = ""
    name: str = ""


@app.post("/api/cloud/select-device")
async def cloud_select_device(req: CloudDeviceSelectRequest):
    """Selects a bound Bambu Cloud printer and switches to Cloud mode."""
    model_name = req.model_name.strip()
    bambu.configure(
        serial=req.serial.strip(),
        model_name=model_name,
        printer_name=req.name.strip(),
        connection_mode="cloud",
    )
    if model_name and model_name in list_available_printers() and state.print_settings.printer_model != model_name:
        state.print_settings.printer_model = model_name
        _save_print_settings()
    return await get_printer_status(rescan=False)


@app.post("/api/print")
async def trigger_print():
    """Dispatches the sliced 3MF project via active mode (Local LAN or Bambu Cloud) using PrintSettings."""
    if not state.sliced_3mf_path or not state.sliced_3mf_path.exists():
        raise HTTPException(
            status_code=400,
            detail=(
                "Cannot dispatch: Model has not been sliced with current Print Settings. "
                "Click 'Slice Model' first."
            )
        )

    if bambu.connection_mode == "cloud":
        if not bambu.cloud.is_authenticated:
            raise HTTPException(
                status_code=400,
                detail="Not signed in to Bambu Cloud. Sign in via the Printer dialog, or use Download .3MF / Bambu Connect."
            )
        if not bambu.serial:
            raise HTTPException(status_code=400, detail="Select a Bambu Cloud printer first.")
    else:
        if not bambu.ip or not bambu.serial or not bambu.access_code:
            raise HTTPException(
                status_code=400,
                detail="Cannot dispatch via LAN: Printer IP, Serial, and 8-digit LAN Access Code are required."
            )

    res = bambu.print_model(
        state.sliced_3mf_path,
        auto_start=True,
        print_settings=state.print_settings,
    )
    return res


@app.get("/api/printer-status")
async def get_printer_status(rescan: bool = False):
    """Returns real dual-mode (LAN SSDP + Bambu Cloud) printer discovery and live connection status."""
    discovered = printer_discovery.get_printers(rescan_if_empty=rescan)

    # Auto-bind discovered LAN printer metadata if nothing bound yet
    active_discovered = None
    if bambu.serial:
        for p in discovered:
            if p.get("serial") == bambu.serial or (bambu.ip and p.get("ip") == bambu.ip):
                active_discovered = p
                break
    elif discovered:
        active_discovered = discovered[0]
        disc_model = active_discovered.get("model_name", "")
        bambu.configure(
            ip=active_discovered.get("ip", ""),
            serial=active_discovered.get("serial", ""),
            access_code=bambu.access_code,
            model_name=disc_model,
            printer_name=active_discovered.get("name", ""),
        )
        if disc_model and disc_model in list_available_printers() and not PRINT_SETTINGS_FILE.exists():
            state.print_settings.printer_model = disc_model

    # Gather real Bambu Cloud info if signed in
    cloud_devices: List[Dict[str, Any]] = []
    cloud_error: Optional[str] = None
    if bambu.cloud.is_authenticated:
        dev_res = bambu.cloud.get_devices()
        cloud_devices = dev_res.get("devices", [])
        cloud_error = dev_res.get("error")

    cloud_meta = {
        "authenticated": bambu.cloud.is_authenticated,
        "email": bambu.cloud.email,
        "region": bambu.cloud.region,
        "uid": bambu.cloud.uid,
        "devices": cloud_devices,
        "error": cloud_error,
    }

    mode = bambu.connection_mode

    # --- CLOUD MODE ---
    if mode == "cloud":
        matched_cloud = None
        for d in cloud_devices:
            if bambu.serial and d.get("serial") == bambu.serial:
                matched_cloud = d
                break
        if matched_cloud is None and cloud_devices:
            matched_cloud = cloud_devices[0]
            bambu.configure(
                serial=matched_cloud.get("serial", ""),
                model_name=matched_cloud.get("model_name", ""),
                printer_name=matched_cloud.get("name", ""),
                connection_mode="cloud",
            )

        if not bambu.cloud.is_authenticated:
            active_info = None
            if active_discovered:
                active_info = {
                    "ip": active_discovered.get("ip", ""),
                    "serial": active_discovered.get("serial", ""),
                    "name": active_discovered.get("name", ""),
                    "model_code": active_discovered.get("model_code", ""),
                    "model_name": active_discovered.get("model_name", "Bambu Lab Printer"),
                    "connect_mode": active_discovered.get("connect_mode", "cloud"),
                    "firmware": active_discovered.get("firmware", ""),
                    "has_access_code": bool(bambu.access_code),
                }
            return {
                "connection_mode": "cloud",
                "state": "AUTH_REQUIRED",
                "online": False,
                "active_printer": active_info,
                "discovered_printers": discovered,
                "cloud": cloud_meta,
                "mqtt": None,
                "message": "Cloud Mode — sign in to your Bambu Lab account (or use Bambu Connect / .3MF download)",
            }

        if not bambu.serial and not matched_cloud:
            return {
                "connection_mode": "cloud",
                "state": "NO_PRINTER",
                "online": False,
                "active_printer": None,
                "discovered_printers": discovered,
                "cloud": cloud_meta,
                "mqtt": None,
                "message": cloud_error or "Signed in to Bambu Cloud — no bound printers found",
            }

        active_info = {
            "ip": active_discovered.get("ip", "") if active_discovered else bambu.ip,
            "serial": bambu.serial or (matched_cloud.get("serial", "") if matched_cloud else ""),
            "name": bambu.printer_name or (matched_cloud.get("name", "") if matched_cloud else ""),
            "model_code": matched_cloud.get("model_code", "") if matched_cloud else (active_discovered.get("model_code", "") if active_discovered else ""),
            "model_name": bambu.model_name or (matched_cloud.get("model_name", "") if matched_cloud else "Bambu Lab Printer"),
            "connect_mode": "cloud",
            "firmware": active_discovered.get("firmware", "") if active_discovered else "",
            "has_access_code": bool(bambu.access_code),
        }

        mqtt_status = bambu.get_status(timeout_sec=3)
        is_online = bool(mqtt_status.get("online"))
        return {
            "connection_mode": "cloud",
            "state": "ONLINE" if is_online else "OFFLINE",
            "online": is_online,
            "active_printer": active_info,
            "discovered_printers": discovered,
            "cloud": cloud_meta,
            "mqtt": mqtt_status,
            "message": mqtt_status.get("gcode_state", "ONLINE") if is_online else mqtt_status.get("error", "Offline in Bambu Cloud"),
        }

    # --- LOCAL LAN MODE ---
    if not bambu.ip and not active_discovered:
        return {
            "connection_mode": "lan",
            "state": "NO_PRINTER",
            "online": False,
            "active_printer": None,
            "discovered_printers": discovered,
            "cloud": cloud_meta,
            "mqtt": None,
            "message": "No Bambu Lab printer discovered on LAN",
        }

    active_info = {
        "ip": bambu.ip or (active_discovered.get("ip") if active_discovered else ""),
        "serial": bambu.serial or (active_discovered.get("serial") if active_discovered else ""),
        "name": bambu.printer_name or (active_discovered.get("name", "") if active_discovered else ""),
        "model_code": active_discovered.get("model_code", "") if active_discovered else "",
        "model_name": bambu.model_name or (active_discovered.get("model_name") if active_discovered else "Bambu Lab Printer"),
        "connect_mode": active_discovered.get("connect_mode", "unknown") if active_discovered else "manual",
        "firmware": active_discovered.get("firmware", "") if active_discovered else "",
        "has_access_code": bool(bambu.access_code),
    }

    if not bambu.access_code:
        disc_mode = active_info["connect_mode"]
        msg = (
            f"Discovered on LAN (printer in {disc_mode} mode) — enter LAN Access Code or switch to Cloud Mode"
            if disc_mode != "unknown"
            else "Discovered on LAN — enter 8-digit LAN Access Code to connect"
        )
        return {
            "connection_mode": "lan",
            "state": "DISCOVERED",
            "online": False,
            "active_printer": active_info,
            "discovered_printers": discovered,
            "cloud": cloud_meta,
            "mqtt": None,
            "message": msg,
        }

    mqtt_status = bambu.get_status(timeout_sec=3)
    is_online = bool(mqtt_status.get("online"))
    return {
        "connection_mode": "lan",
        "state": "ONLINE" if is_online else "OFFLINE",
        "online": is_online,
        "active_printer": active_info,
        "discovered_printers": discovered,
        "cloud": cloud_meta,
        "mqtt": mqtt_status,
        "message": mqtt_status.get("gcode_state", "ONLINE") if is_online else mqtt_status.get("error", "Unreachable"),
    }


@app.get("/api/debug/traces")
async def list_debug_traces(limit: int = 30):
    """Returns compact summaries of recent Studio pipeline runs + log paths for the Debug tab."""
    return {
        "runs": debug_store.list_runs(limit=limit),
        "log_file": str(debug_store.log_file),
        "traces_file": str(debug_store.traces_file),
        "has_active_model": bool(state.stl_path and state.stl_path.exists()),
        "active_part_name": (state.telemetry or {}).get("part_name"),
    }


@app.get("/api/debug/traces/{run_id}")
async def get_debug_trace(run_id: str):
    """Returns the complete structured trace for a single pipeline run."""
    run = debug_store.get_run(run_id)
    if not run:
        raise HTTPException(status_code=404, detail=f"Trace '{run_id}' not found.")
    return run


@app.get("/api/debug/events")
async def list_debug_events(limit: int = 150):
    """Returns recent structured server/slicer/import/error events (newest first)."""
    return {"events": debug_store.list_events(limit=limit)}


@app.get("/api/debug/attempt-preview/{run_id}/{attempt_num}.png")
async def get_debug_attempt_preview(run_id: str, attempt_num: int):
    """Serves the persisted 4-view verification PNG for a historical run attempt."""
    path = debug_store.get_attempt_preview_path(run_id, attempt_num)
    if not path:
        raise HTTPException(status_code=404, detail="Attempt preview image not found.")
    return FileResponse(path, media_type="image/png", headers={"Cache-Control": "no-store"})


@app.get("/api/debug/export/{run_id}")
async def export_debug_trace(run_id: str):
    """Downloads a full JSON diagnostic bundle for a pipeline run."""
    run = debug_store.get_run(run_id)
    if not run:
        raise HTTPException(status_code=404, detail=f"Trace '{run_id}' not found.")
    return JSONResponse(
        content=run,
        headers={"Content-Disposition": f'attachment; filename="{run_id}.json"'},
    )


@app.post("/api/debug/clear")
async def clear_debug_traces():
    """Clears stored debug traces and event logs."""
    debug_store.clear()
    return {"status": "cleared"}


@app.post("/api/debug/diagnose-active")
def diagnose_active_model():
    """Runs full per-feature CAD compile diagnostics + Stage 1 STL topology audit on the currently loaded model."""
    if not state.stl_path or not state.stl_path.exists():
        raise HTTPException(status_code=400, detail="No active 3D model loaded to diagnose.")

    part_name = (state.telemetry or {}).get("part_name") or state.stl_path.stem
    run_id = debug_store.start_run(
        endpoint="/api/debug/diagnose-active",
        provider="diagnostic",
        model="local-audit",
        cad_mode="sculta" if state.sculta_script else "generative",
        user_message=f"On-demand X-ray audit of active model: {part_name}",
    )

    build_report: Dict[str, Any] = {}
    compile_ms = 0.0
    code_blob = ""
    engine = "stl"

    if state.assembly_plan is not None and hasattr(state.assembly_plan, "features"):
        engine = "opencascade"
        code_blob = state.assembly_plan.model_dump_json(indent=2)
        debug_store.set_run_fields(run_id, extracted_kind="cad-json", extracted_code=code_blob, engine=engine, part_name=part_name)
        debug_store.add_step(run_id, "diagnose.compile", f"Re-compiling {len(state.assembly_plan.features)} features with per-feature profiling...")
        t0 = time.monotonic()
        try:
            from vlm_pipeline.library.cad_engine import GenerativeCADBuilder
            _, build_report = GenerativeCADBuilder.build_generative_plan_with_report(state.assembly_plan)
            compile_ms = round((time.monotonic() - t0) * 1000.0, 1)
            slow = [f for f in build_report.get("feature_trace", []) if f.get("elapsed_ms", 0) >= 1500]
            debug_store.add_step(
                run_id,
                "diagnose.compile.done",
                f"Re-compiled {len(build_report.get('feature_trace', []))} feature passes in {compile_ms:.0f}ms ({len(slow)} slow >=1.5s)",
                level="WARN" if (slow or build_report.get("used_compound_fallback")) else "INFO",
                duration_ms=compile_ms,
            )
        except Exception as exc:
            compile_ms = round((time.monotonic() - t0) * 1000.0, 1)
            debug_store.add_step(run_id, "diagnose.compile.error", f"Compile diagnostic failed: {exc}", level="ERROR", duration_ms=compile_ms)
    elif state.sculta_script:
        engine = "sculta"
        code_blob = state.sculta_script
        debug_store.set_run_fields(run_id, extracted_kind="sculta", extracted_code=code_blob, engine=engine, part_name=part_name)

    t_audit = time.monotonic()
    stage1 = CADVerifier.run_stage1(state.stl_path, build_report=build_report)
    audit_ms = round((time.monotonic() - t_audit) * 1000.0, 1)

    preview_src = state.verify_preview_path if (state.verify_preview_path and state.verify_preview_path.exists()) else None
    if preview_src is None:
        tmp_png = SESSION_DIR / "verify" / "diagnose_4view.png"
        render_stl_4view_sheet(state.stl_path, tmp_png, title=f"Diagnostic 4-View — {part_name}")
        preview_src = tmp_png
    preview_url = debug_store.save_attempt_preview(run_id, 1, preview_src)

    debug_store.upsert_attempt(run_id, 1, {
        "engine": engine,
        "part_name": part_name,
        "compile_ms": compile_ms,
        "code": code_blob,
        "preview_url": preview_url,
        "stage1": _serialize_stage1_for_debug(stage1),
        "feature_trace": list(build_report.get("feature_trace") or []),
        "passed": stage1.passed,
    })
    debug_store.add_step(
        run_id,
        "stage1.done",
        (
            f"STL Audit: watertight={stage1.audit.is_watertight if stage1.audit else '?'}, "
            f"shells={stage1.audit.connected_shells if stage1.audit else '?'}, "
            f"floating={stage1.audit.floating_shells if stage1.audit else '?'}, "
            f"overhangs={stage1.audit.overhang_faces_exceeding_threshold if stage1.audit else '?'} ({stage1.overhang_pct:.1f}%), "
            f"issues={len(stage1.issues)}, warnings={len(stage1.warnings)}"
        ),
        level="ERROR" if not stage1.passed else ("WARN" if stage1.warnings else "INFO"),
        duration_ms=audit_ms,
    )
    debug_store.finish_run(
        run_id,
        status="passed" if stage1.passed else "failed",
        part_name=part_name,
        engine=engine,
        verified=stage1.passed,
        updated_cad=False,
        telemetry=state.telemetry,
    )
    return debug_store.get_run(run_id)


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

    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning", timeout_keep_alive=3600)
