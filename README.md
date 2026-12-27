# VLM-to-Bambu 3D Printing Pipeline

Autonomous, interactive multimodal CAD-to-manufacturing workstation and pipeline connecting Vision-Language Models and local terminal AI agents (**Google Antigravity**, **Claude Code**, Gemini, Claude, OpenAI) directly to **OpenCASCADE B-Rep solid modeling**, optional **Sculta-Pipe pure-Rust CAD (`vlm-print setup-sculta`)**, **2-stage automated CAD verification**, **procedural Voronoi/TPMS surface modifiers**, **headless OrcaSlicer**, and **Bambu Lab 3D printers** (P2S, P1S, X1C, A1, A1 Mini).

📖 **Documentation Site**: [https://shotsan.github.io/vlm-3dprint-pipeline](https://shotsan.github.io/vlm-3dprint-pipeline)  
📄 **License**: [MIT License](LICENSE)

---

## Real-World Studio Showcase

### Redesigned Workstation UI, Precision Mechanical & Freeform CAD
Clean single-row 3-zone workstation header (`File` / `Export` menus, unified AI Engine & Printer status pill bar, and `Print Profile` / `Slice` / `Print` cluster), Z-up Three.js B-Rep viewport with real NumPy/SciPy watertight & floating-shell telemetry, and live token-by-token Antigravity streaming chat (`--output-format stream-json --resume` + instant Stop/Cancel):

![Bambu VLM Studio — Precision Pinion Gear & Workstation Header](docs/images/studio-pinion-header.png)

![Bambu VLM Studio — Organic Lattice Sculpture Viewport & HUD](docs/images/studio-workspace.png)

![Live Interactive Streaming Chat with Antigravity](docs/images/studio-streaming-chat.png)

### Mandatory 2-Stage CAD Verifier & Auto-Repair (Before Rendering)
Every generated CAD plan compiles into an isolated staging directory and passes **two mandatory verification gates** (with up to 2 automatic repair retries and live Stop/Cancel) before rendering to the 3D viewport:
- **Stage 1 (Deterministic Per-Feature & Topology Gate):** Attributes disconnected/floating solids back to exact `feature_id`(s), detects `DIFFERENCE` cuts that sever a body into floating pieces, and verifies watertight edge pairing, single-body connectivity, `Z=0` grounding, and `256×256×256 mm` envelope bounds.
- **Stage 2 (4-View Solid-Shaded Visual VLM Verifier):** Renders a fast (~2s) solid-shaded 4-view inspection sheet (`Isometric Front`, `Isometric Back`, `Side XZ`, `Front YZ` with dashed green `Z=0` build plate line and crimson-red highlighting on floating shells) for independent visual QA before promoting the model.

![Stage 2 4-View Shaded Verification Sheet](docs/images/studio-verifier-4view.png)

### `.STL` / `.STEP` & GitHub Repository Folder Importer
Upload local `.STL` or `.STEP` files (or paste a GitHub `/tree/` folder URL or raw file URL) to inspect them immediately in the Three.js viewport, tessellate `.STEP` via OpenCASCADE, run real topology audits, slice for Bambu Lab printers, and auto-render a 4-view shaded PNG + exact `X × Y × Z mm` dimensions directly into Antigravity chat:

![Import 3D Model (.STL / .STEP / GitHub URL) Modal](docs/images/studio-import-3d.png)

### Real-Time DFM Inspection & Procedural Surface Modifiers
Inspect watertight 2-manifold geometry with a world-space GLSL **Overhang Heatmap** (`>45°` red, `30–45°` yellow, printable green), **Wireframe** topology inspection, and shape-agnostic procedural **Voronoi / Gyroid / Schwarz-P / Diamond** surface perforation with zero floating islands:

| World-Space Overhang Heatmap | Watertight Manifold Wireframe |
| :---: | :---: |
| ![Overhang Heatmap Shader](docs/images/studio-overhang-heatmap.png) | ![Wireframe Topology View](docs/images/studio-wireframe.png) |

![4-View Procedural Voronoi SDF Surface Audit](docs/images/voronoi-4view-audit.png)

### Official Bambu Lab Slicer & Print Settings Configurator
Configure official flattened Bambu profiles (P2S, P1S, X1C, A1, A1 Mini), nozzle diameters (`0.2–0.8 mm`), calibrated line widths, Tree Slim / Organic / Normal supports, infill patterns, filament temperatures, brim, calibration flags, and AMS slots:

![Bambu Lab Slicer & Print Settings Modal](docs/images/studio-print-settings.png)

---

## Architecture

```text
[Text Prompt / Reference Image / Imported .STL or .STEP or GitHub URL]
      -> [Interactive Streaming Agent (Antigravity `agy` / Claude CLI / VLM API)]
      -> [CAD Compiler: OpenCASCADE B-Rep (`build123d`) OR Sculta-Pipe Pure-Rust Engine (`sculta`)]
      -> [Optional SDF Surface Modifier (Voronoi / Gyroid / Schwarz-P / Diamond)]
      -> [Mandatory 2-Stage Verifier (Stage 1 Topology + Stage 2 4-View Visual VLM)]
            └─ fails -> Auto-Repair Loop (up to 2 retries, cancellable)
            └─ passes -> Promote to Three.js Z-Up Studio Viewport
      -> [Headless OrcaSlicer (Official Bambu P2S/P1S/X1C/A1 Profiles) -> .gcode.3mf]
      -> [Bambu Lab Printer (SSDP LAN FTPS/MQTT, Cloud, or Bambu Studio Handoff)]
```

## Core Capabilities

1. **Interactive Streaming Chat (`POST /api/chat/stream`, `POST /api/chat/cancel`)**: Live SSE token streaming with Google Antigravity (`agy --output-format stream-json --resume`), persistent multi-turn conversation memory, non-blocking 3D viewport interaction, collapsible CAD JSON / Sculta-Pipe script inspector, and immediate cancellation.
2. **Three Complementary CAD Engines**:
   - **⚡ Sculta-Pipe Pure-Rust Engine (Optional external CLI, `vlm-print setup-sculta`)**: Invokes [`wrong-nebula/sculta`](https://github.com/wrong-nebula/sculta) externally via CLI (preserving this repo's MIT license cleanly). Compiles concise pipe scripts (`box | bevel | cut | align_z0(0)`) with inline `assert grounded()` / `assert connected()` contracts to watertight `.STL`, `.STEP`, and 1024px 4-view renders in **~4–10 ms**, and supports **direct boolean modification of imported `.STL` files** via `load("file.stl", yup=false) | repair() | cut(...) | add(...)` (note: Sculta enforces a 200k-face import budget and uses a double-precision polyhedral kernel rather than analytic NURBS).
   - **🌿 Freeform Generative CAD (`GenerativeCADPlan`)**: Explicit 3D multi-station OpenCASCADE `LOFT` (with explicit `origin`, `normal`, `x_dir`, `ruled`, `mirror_y`), `REVOLVE` (profile-origin anchored), `SWEEP`, `EXTRUDE`, and `PLANE_CUT` (`XY`/`XZ`/`YZ`), plus procedural `surface_modifier` skins (`voronoi`, `gyroid`, `schwarz_p`, `diamond`).
   - **⚙️ Precision Mechanical Catalog (`AssemblyPlan`, 130+ standards)**: ISO/DIN fasteners, Ruthex heat-set inserts, ISO 15 & linear bearings, OpenBuilds V-Slot mounts, involute/helical/planetary gears, GT2 pulleys, NEMA 08–34 & servo mounts, enclosures, compliant mechanisms, and DFM aids.
3. **2-Stage CAD Verification & Pure-Python Topology Auditor**:
   - Pure NumPy/SciPy binary & ASCII STL auditor (`FallbackMeshEngine.audit_stl`) verifying exact edge-pairing watertightness, connected shell count, mid-air suspended shells (`min_z > 0.5 mm`), and steep overhang surface area warnings (`>45°`).
   - Staged compilation with per-feature `feature_id` floating/severing attribution + strict 4-view visual QA (`CADVerifier` with programmatic `visual_score >= 6/10` and `silhouette_match != "poor"` gating, plus reference-image directory access), auto-repairing up to 2 times before publishing to the viewport (with explicit `POST /api/verify/force-apply` user override if retries exhaust).
4. **Built-in `Debug` Observability Tab & Structured Logging (`GET /api/debug/traces`, `POST /api/debug/diagnose-active`)**:
   - Dedicated **`Chat` | `Debug`** panel in Studio with live error/warning badges, timestamped execution waterfall, **per-feature OpenCASCADE compile profiler** (timing, Δ volume, bounding boxes, `compound_fallback`/`empty_cut`/`skipped` flags), per-attempt 4-view verification renders, Stage 2 raw verdicts & prompts, exact VLM prompt/response I/O, OrcaSlicer raw output logs, JSON trace export, and persisted `output/studio_active/studio_debug.log` + `debug_traces.jsonl`.
5. **`.STL` / `.STEP` & GitHub Importer (`POST /api/upload-cad`, `POST /api/import-url`)**:
   - Direct local upload or GitHub `/tree/` folder browser + raw URL download, automatic `.STEP` OpenCASCADE tessellation, topology audit, and auto-attached 4-view PNG snapshot + exact dimensions for Antigravity chat.
6. **Official Flattened Bambu Profiles & Hardware Handoff**:
   - Official flattened profiles for **P2S, P1S, X1C, A1, and A1 Mini** (`vlm_pipeline/resources/profiles/bbl_flattened/`).
   - Real SSDP multicast LAN auto-discovery (`239.255.255.250:2021`), implicit FTPS (port 990) + MQTT TLS (port 8883) LAN printing, Bambu Cloud mode, one-click **Bambu Studio** / **OrcaSlicer** desktop handoff, and direct `.STEP` / `.gcode.3MF` export.

## Quickstart

### Installation
```bash
git clone https://github.com/shotsan/vlm-3dprint-pipeline.git
cd vlm-3dprint-pipeline
pip install -e .
```

### Slicer & Optional Sculta Setup
```bash
# Automatically install & configure OrcaSlicer headless engine (~/.local/bin/orca-slicer)
vlm-print setup-slicer

# Optional: install external Sculta pure-Rust CAD CLI (~/.local/bin/sculta) for ⚡ Sculta-Pipe mode
vlm-print setup-sculta
```

### Launch the Interactive Web Studio
```bash
vlm-print studio --port 8000
```
Open `http://127.0.0.1:8000` in your browser. By default, the Studio connects directly to your local authenticated **Google Antigravity (`agy`)** CLI with live streaming chat, or you can switch providers via the top center engine pill (`claude-cli`, `gemini`, `anthropic`, `openai`, or `offline`).

### Environment Setup (Optional)
```bash
# Optional cloud VLM API keys (not needed when using local Antigravity `agy` or `claude-cli`)
export GEMINI_API_KEY="your-gemini-key"
export ANTHROPIC_API_KEY="your-anthropic-key"
export OPENAI_API_KEY="your-openai-key"

# Optional Bambu Lab local LAN credentials (can also be discovered & configured in the Studio UI)
export BAMBU_IP="192.168.1.120"
export BAMBU_SERIAL="your-printer-serial"
export BAMBU_ACCESS_CODE="12345678"
```

### CLI Commands
```bash
# Launch the interactive Web Studio (Three.js viewport + streaming Antigravity chat + verifier + slicer UI)
vlm-print studio --port 8000

# Install & verify headless OrcaSlicer
vlm-print setup-slicer

# Install & verify external Sculta Rust CAD CLI (~/.local/bin/sculta)
vlm-print setup-sculta

# List verified mechanical catalog components and parameter bounds
vlm-print catalog

# Run the end-to-end pipeline on an image or technical sketch
vlm-print run examples/motor_bracket_sample.png --guidance "Mounting holes fit M3 socket head screws"

# Audit any STL file for watertight 2-manifold boundaries, floating shells, and overhangs
vlm-print audit path/to/model.stl

# Query Bambu Lab printer telemetry over local LAN MQTT
vlm-print status

# Run as a FastMCP server for Claude Code or Antigravity
vlm-print mcp
```

## License

This project is licensed under the terms of the [MIT License](LICENSE). Copyright &copy; 2026 shotsan.
