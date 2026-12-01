# VLM-to-Bambu 3D Printing Pipeline

Autonomous, interactive multimodal CAD-to-manufacturing pipeline connecting Vision-Language Models and local terminal AI agents (**Google Antigravity**, **Claude Code**, Gemini, Claude, OpenAI) directly to **OpenCASCADE B-Rep solid modeling**, **procedural Voronoi/TPMS surface modifiers**, **headless OrcaSlicer**, and **Bambu Lab 3D printers** (P2S, P1S, X1C, A1, A1 Mini).

📖 **Documentation Site**: [https://shotsan.github.io/vlm-3dprint-pipeline](https://shotsan.github.io/vlm-3dprint-pipeline)  
📄 **License**: [MIT License](LICENSE)

---

## Real-World Studio Showcase

### Interactive 3D Web Studio & Live Streaming Antigravity Chat
Real-time Z-up Three.js B-Rep viewport with watertight boundary telemetry, explicit CAD AST compilation, and non-blocking token-by-token Antigravity streaming chat (`--output-format stream-json` + `--resume` memory + instant Stop/Cancel):

![Bambu VLM Studio — 3D Solid Viewport & HUD](docs/images/studio-workspace.png)

![Live Interactive Streaming Chat with Antigravity](docs/images/studio-streaming-chat.png)

### Real-Time DFM Inspection & Procedural Surface Modifiers
Inspect watertight 2-manifold geometry with a world-space GLSL **Overhang Heatmap** (`>45°` red, `30–45°` yellow, printable green), **Wireframe** topology inspection, and shape-agnostic procedural **Voronoi / Gyroid / Schwarz-P / Diamond** surface perforation with zero floating islands:

| World-Space Overhang Heatmap | Watertight Manifold Wireframe |
| :---: | :---: |
| ![Overhang Heatmap Shader](docs/images/studio-overhang-heatmap.png) | ![Wireframe Topology View](docs/images/studio-wireframe.png) |

![4-View Procedural Voronoi SDF Surface Audit](docs/images/voronoi-4view-audit.png)

### Official Bambu Lab Slicer & Print Settings Configurator
Configure real flattened official Bambu profiles (P2S, P1S, X1C, A1, A1 Mini), nozzle diameters (`0.2–0.8 mm`), calibrated line widths, Tree Slim / Organic / Normal supports, infill patterns, filament temperatures, brim, and AMS slots:

![Bambu Lab Slicer & Print Settings Modal](docs/images/studio-print-settings.png)

---

## Overview

Rather than letting an LLM output brittle, non-manifold meshes or unverified scripts, this pipeline combines deterministic B-Rep solid modeling with real-time multimodal iteration:

1. **Interactive Multimodal Chat & AST Synthesis**: Converse naturally with local terminal agents (**Google Antigravity `agy`** with live SSE streaming & persistent `--resume` sessions, or **Claude Code CLI**) as well as Gemini, Claude, or OpenAI APIs. Emits typed `AssemblyPlan` (mechanical catalog) or `GenerativeCADPlan` (explicit 3D `LOFT`, `REVOLVE`, `SWEEP`, `EXTRUDE`) JSON ASTs.
2. **Physical Boundary Contract Validation**: Pydantic validators enforce printable limits (minimum wall thickness >= 1.2 mm, ISO screw clearance tolerances, heat-set insert draft angles, and 256×256×256 mm build plate bounds).
3. **Deterministic OpenCASCADE B-Rep Compiler**: Compiles exact mathematical B-Rep solids (`.step`) and watertight 2-manifold meshes (`.stl`) via `build123d` and `bd_warehouse`.
4. **Shape-Agnostic Procedural Surface Modifiers**: Optional `surface_modifier` stage (`voronoi`, `gyroid`, `schwarz_p`, `diamond`) using exact SDF shell hollowing, morphological thin-feature preservation, and 3D connected-component filtering to guarantee zero floating islands and 100% watertight output.
5. **Headless Slicing with Official Flattened Bambu Profiles**: Runs OrcaSlicer CLI against official flattened Bambu Lab P2S, P1S, X1C, A1, and A1 Mini machine/process/filament profiles to produce verified `.gcode.3mf` archives with real print time, filament weight, layer count, and support telemetry.
6. **LAN Discovery, Hardware Dispatch & Desktop Handoff**: Discovers Bambu Lab printers on your network via SSDP multicast (`239.255.255.250:2021`), supports direct LAN FTPS (port 990) + MQTT TLS (port 8883) printing, Bambu Cloud mode, one-click handoff to **Bambu Studio** / **OrcaSlicer**, and direct `.step` / `.gcode.3mf` export.

## Architecture

```text
[Text Prompt / Reference Image]
      -> [Interactive Streaming Agent (Antigravity / Claude CLI / VLM API)]
      -> [Pydantic Physical Contract Validator (AssemblyPlan / GenerativeCADPlan)]
      -> [OpenCASCADE B-Rep Compiler (build123d + bd_warehouse) -> .STEP / .STL]
      -> [Optional SDF Surface Modifier (Voronoi / Gyroid / Schwarz-P / Diamond)]
      -> [Three.js Z-Up Studio: World-Space Overhang Heatmap & Manifold Audit]
      -> [Headless OrcaSlicer (Official Bambu P2S/P1S/X1C/A1 Profiles) -> .gcode.3mf]
      -> [Bambu Lab Printer (SSDP LAN FTPS/MQTT, Cloud, or Bambu Studio Handoff)]
```

## Mechanical Component Catalog & Generative CAD

The pipeline supports two complementary CAD engines:

- **Precision Mechanical Catalog (`AssemblyPlan`, 130+ standards)**: Fasteners (ISO 4762, 7380, 10642, DIN 933/934, Ruthex heat-set inserts, ACME leadscrew nuts), bearings (ISO 15 deep groove, LM8UU/LMK8UU linear, pillow blocks), OpenBuilds V-Slot extrusions, involute spur/helical/bevel/planetary gears, GT2 pulleys, NEMA 08–34 & servo mounts, enclosures, compliant snap-fits, and DFM printing aids (45° teardrop bores, honeycomb vents, anti-warp mouse ears).
- **Freeform Generative CAD (`GenerativeCADPlan`)**: Explicit 3D multi-station `LOFT` (with 3D `origin`, `normal`, `x_dir`, `ruled`, `mirror_y`), `REVOLVE`, `SWEEP`, and `EXTRUDE` operations with clean `BASE` / `JOIN` / `CUT` booleans, plus procedural `surface_modifier` patterns (`voronoi`, `gyroid`, `schwarz_p`, `diamond`).

## Quickstart

### Installation
```bash
git clone https://github.com/shotsan/vlm-3dprint-pipeline.git
cd vlm-3dprint-pipeline
pip install -e .
```

### Slicer Setup
```bash
# Automatically install & configure OrcaSlicer headless engine (~/.local/bin/orca-slicer)
vlm-print setup-slicer
```

### Launch the Interactive Web Studio
```bash
vlm-print studio --port 8000
```
Open `http://127.0.0.1:8000` in your browser. By default, the Studio connects directly to your local authenticated **Google Antigravity (`agy`)** CLI with live streaming chat, or you can switch providers in **Settings** (`claude-cli`, `gemini`, `anthropic`, `openai`, or `offline`).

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
# Launch the interactive Web Studio (Three.js viewport + streaming Antigravity chat + slicer UI)
vlm-print studio --port 8000

# Install & verify headless OrcaSlicer
vlm-print setup-slicer

# List verified mechanical catalog components and parameter bounds
vlm-print catalog

# Run the end-to-end pipeline on an image or technical sketch
vlm-print run examples/motor_bracket_sample.png --guidance "Mounting holes fit M3 socket head screws"

# Audit any STL file for watertight 2-manifold boundaries and overhangs
vlm-print audit path/to/model.stl

# Query Bambu Lab printer telemetry over local LAN MQTT
vlm-print status

# Run as a FastMCP server for Claude Code or Antigravity
vlm-print mcp
```

## Hardware Communication & Print Handoff

- **SSDP Auto-Discovery**: Scans local multicast (`239.255.255.250:2021`) to detect Bambu Lab P2S, P1S, X1C, and A1 series printers, firmware versions, and active connection modes.
- **Local LAN Mode**: Implicit FTPS (port 990 with TLS session reuse) for `.gcode.3mf` upload + MQTT TLS (port 8883) for telemetry and print start.
- **Desktop Handoff**: One-click **Bambu Studio** (Flatpak / native) and **OrcaSlicer** launch with the sliced `.gcode.3mf`, plus direct export to `~/Downloads`.

## License

This project is licensed under the terms of the [MIT License](LICENSE). Copyright &copy; 2026 shotsan.
