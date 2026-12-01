"""Official Bambu Lab profile flattener & dynamic PrintSettings overlay generator."""

import json
import struct
import subprocess
import tempfile
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple

from vlm_pipeline.models.print_settings import PrintSettings, FILAMENT_PRESETS


PROFILES_ROOT = Path(__file__).parent.parent / "resources" / "profiles"
FLATTENED_DIR = PROFILES_ROOT / "bbl_flattened"


def measure_stl_max_z(stl_path: Path) -> float:
    """Computes the real height (Z extent in mm) of a binary or ASCII STL file."""
    try:
        raw = stl_path.read_bytes()
        if len(raw) >= 84:
            tri_count = struct.unpack("<I", raw[80:84])[0]
            if len(raw) == 84 + tri_count * 50 and tri_count > 0:
                min_z = float("inf")
                max_z = float("-inf")
                offset = 84
                for _ in range(tri_count):
                    # skip normal (12 bytes), read 3 vertices (9 floats)
                    vals = struct.unpack_from("<9f", raw, offset + 12)
                    for z in (vals[2], vals[5], vals[8]):
                        if z < min_z:
                            min_z = z
                        if z > max_z:
                            max_z = z
                    offset += 50
                return round(max(0.0, max_z - min_z), 2)
    except Exception:
        pass
    return 50.0


def _load_flattened_from_dir(category_dir: Path, filename: str) -> Optional[Dict[str, Any]]:
    """Resolves the complete 'inherits' hierarchy for a Bambu Studio JSON profile."""
    target_path = category_dir / filename
    if not target_path.exists():
        return None

    by_name: Dict[str, Dict[str, Any]] = {}
    for f in category_dir.glob("*.json"):
        try:
            obj = json.loads(f.read_text(encoding="utf-8"))
            if "name" in obj:
                by_name[obj["name"]] = obj
        except Exception:
            continue

    target = json.loads(target_path.read_text(encoding="utf-8"))
    chain = [target]
    seen = {target.get("name")}
    curr = target
    while curr.get("inherits") and curr["inherits"] in by_name and curr["inherits"] not in seen:
        parent = by_name[curr["inherits"]]
        seen.add(parent.get("name"))
        chain.append(parent)
        curr = parent

    merged: Dict[str, Any] = {}
    for item in reversed(chain):
        merged.update(item)
    merged.pop("inherits", None)
    merged["from"] = "system"
    merged["instantiation"] = "true"
    return merged


def extract_official_bbl_profiles(bambu_studio_bin: Optional[Path] = None) -> Dict[str, int]:
    """Extracts and flattens official Bambu Lab P2S/P1S/X1C/A1 profiles from Bambu Studio AppImage."""
    bin_path = bambu_studio_bin or (Path.home() / ".local" / "bin" / "bambu-studio")
    if not bin_path.exists():
        return {"machine": 0, "process": 0, "filament": 0}

    counts = {"machine": 0, "process": 0, "filament": 0}
    for sub in ("machine", "process", "filament"):
        (FLATTENED_DIR / sub).mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as td:
        tdp = Path(td)
        subprocess.run(
            [str(bin_path), "--appimage-extract", "resources/profiles/BBL/*"],
            cwd=td,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=60,
        )
        bbl = tdp / "squashfs-root" / "resources" / "profiles" / "BBL"
        if not bbl.exists():
            return counts

        # 1. Machine profiles (P2S, P1S, X1C, A1 across nozzles)
        machine_targets = [
            "Bambu Lab P2S 0.2 nozzle.json",
            "Bambu Lab P2S 0.4 nozzle.json",
            "Bambu Lab P2S 0.6 nozzle.json",
            "Bambu Lab P2S 0.8 nozzle.json",
            "Bambu Lab P1S 0.2 nozzle.json",
            "Bambu Lab P1S 0.4 nozzle.json",
            "Bambu Lab P1S 0.6 nozzle.json",
            "Bambu Lab P1S 0.8 nozzle.json",
            "Bambu Lab X1 Carbon 0.4 nozzle.json",
            "Bambu Lab A1 0.4 nozzle.json",
            "Bambu Lab A1 mini 0.4 nozzle.json",
        ]
        m_dir = bbl / "machine"
        for mname in machine_targets:
            flat = _load_flattened_from_dir(m_dir, mname)
            if not flat:
                continue
            # Merge Bambu Studio 2.x separate G-code templates if present (e.g. P2S)
            stem = mname[:-5]
            for suffix in (
                "template machine_start_gcode.json",
                "template machine_end_gcode.json",
                "template layer_change_gcode.json",
                "template change_filament_gcode.json",
            ):
                # Check exact nozzle template or fallback 0.4 template for same model
                tf = m_dir / f"{stem} {suffix}"
                if not tf.exists() and "P2S" in stem:
                    tf = m_dir / f"Bambu Lab P2S 0.4 nozzle {suffix}"
                if tf.exists():
                    tobj = json.loads(tf.read_text(encoding="utf-8"))
                    for k, v in tobj.items():
                        if k not in ("name", "instantiation", "type", "from"):
                            flat[k] = v

            (FLATTENED_DIR / "machine" / mname).write_text(json.dumps(flat, indent=2), encoding="utf-8")
            counts["machine"] += 1

        # 2. Process baseline profiles
        process_targets = [
            "0.20mm Standard @BBL P2S.json",
            "0.16mm Standard @BBL P2S.json",
            "0.12mm High Quality @BBL P2S.json",
            "0.10mm Standard @BBL P2S 0.2 nozzle.json",
            "0.30mm Standard @BBL P2S 0.6 nozzle.json",
            "0.40mm Standard @BBL P2S 0.8 nozzle.json",
            "0.20mm Standard @BBL X1C.json",
            "0.20mm Standard @BBL A1.json",
        ]
        p_dir = bbl / "process"
        for pname in process_targets:
            flat = _load_flattened_from_dir(p_dir, pname)
            if flat:
                (FLATTENED_DIR / "process" / pname).write_text(json.dumps(flat, indent=2), encoding="utf-8")
                counts["process"] += 1

        # 3. Filament baseline profiles
        filament_targets = [
            "Bambu PLA Basic @BBL P2S.json",
            "Bambu PETG Basic @BBL P2S 0.4 nozzle.json",
            "Bambu PETG HF @BBL P2S 0.4 nozzle.json",
            "Bambu ABS @BBL P2S.json",
            "Bambu ASA @BBL P2S 0.4 nozzle.json",
            "Bambu TPU 95A @BBL P2S.json",
            "Bambu PLA Basic @BBL X1C.json",
            "Bambu PETG Basic @BBL X1C.json",
            "Bambu ABS @BBL X1C.json",
        ]
        f_dir = bbl / "filament"
        for fname in filament_targets:
            flat = _load_flattened_from_dir(f_dir, fname)
            if flat:
                (FLATTENED_DIR / "filament" / fname).write_text(json.dumps(flat, indent=2), encoding="utf-8")
                counts["filament"] += 1

    return counts


def _translate_gcode_for_orcaslicer(gcode: str, vit_temp: int, max_print_z: float) -> str:
    """Translates Bambu Studio 2.x template variables so OrcaSlicer 2.2 evaluates P2S G-code cleanly."""
    if not isinstance(gcode, str):
        return gcode
    replacements = [
        ("close_additional_fan_first_x_layers[current_filament_id]", "3"),
        ("additional_fan_full_speed_layer[current_filament_id]", "4"),
        ("first_x_layer_fan_speed[current_filament_id]", "0"),
        ("max_additional_fan[current_filament_id]", "70"),
        ("initial_no_support_filament_id", "initial_no_support_extruder"),
        ("initial_filament_id", "initial_extruder"),
        ("current_filament_id", "current_extruder"),
        ("nozzle_diameter_at_nozzle_id", "nozzle_diameter"),
        ("flush_volumetric_speeds", "filament_max_volumetric_speed"),
        ("flush_temperatures", "nozzle_temperature_initial_layer"),
        ("initial_nozzle_id", "0"),
        ("current_nozzle_id", "0"),
        ("min_vitrification_temperature", str(vit_temp)),
        ("hold_chamber_temp_for_flat_print", "false"),
        ("max_print_z", f"{max_print_z:.2f}"),
        ("max_additional_fan", "70"),
    ]
    out = gcode
    for src, dst in replacements:
        out = out.replace(src, dst)
    return out


def list_available_printers() -> List[str]:
    """Returns printer models that have genuine flattened profiles available."""
    printers = set()
    m_dir = FLATTENED_DIR / "machine"
    if m_dir.exists():
        for f in m_dir.glob("*.json"):
            # e.g. "Bambu Lab P2S 0.4 nozzle.json" -> "Bambu Lab P2S"
            parts = f.stem.rsplit(" ", 2)
            if len(parts) == 3 and parts[2] == "nozzle":
                name = parts[0].replace("X1 Carbon", "X1C")
                printers.add(name)
    if not printers:
        printers.add("Bambu Lab P1S")
    return sorted(printers)


def build_runtime_slicer_profiles(
    settings: PrintSettings,
    stl_path: Path,
    work_dir: Path,
) -> Tuple[Path, Path, Path]:
    """Generates calibrated, fully-flattened machine, process, and filament JSONs applying every PrintSettings field."""
    work_dir.mkdir(parents=True, exist_ok=True)
    max_z = measure_stl_max_z(stl_path)

    # 1. Select flattened machine profile
    model_file_prefix = settings.printer_model.replace("X1C", "X1 Carbon")
    nozzle_str = f"{settings.nozzle_diameter:.1f}"
    m_candidates = [
        FLATTENED_DIR / "machine" / f"{model_file_prefix} {nozzle_str} nozzle.json",
        FLATTENED_DIR / "machine" / f"{model_file_prefix} 0.4 nozzle.json",
        FLATTENED_DIR / "machine" / "Bambu Lab P2S 0.4 nozzle.json",
        PROFILES_ROOT / "machine" / "Bambu Lab P1S 0.4 nozzle.json",
    ]
    machine_src = next((p for p in m_candidates if p.exists()), m_candidates[-1])
    machine_cfg = json.loads(machine_src.read_text(encoding="utf-8"))

    # 2. Select flattened process profile
    is_p2s = "P2S" in settings.printer_model
    p_candidates = [
        FLATTENED_DIR / "process" / (f"0.20mm Standard @BBL P2S.json" if is_p2s else "0.20mm Standard @BBL X1C.json"),
        FLATTENED_DIR / "process" / "0.20mm Standard @BBL P2S.json",
        PROFILES_ROOT / "process" / "0.20mm Standard @BBL X1C.json",
    ]
    process_src = next((p for p in p_candidates if p.exists()), p_candidates[-1])
    process_cfg = json.loads(process_src.read_text(encoding="utf-8"))

    # 3. Select flattened filament profile
    fil_map = {
        "PLA": ["Bambu PLA Basic @BBL P2S.json", "Bambu PLA Basic @BBL X1C.json"],
        "PETG": ["Bambu PETG Basic @BBL P2S 0.4 nozzle.json", "Bambu PETG HF @BBL P2S 0.4 nozzle.json", "Bambu PETG Basic @BBL X1C.json"],
        "ABS": ["Bambu ABS @BBL P2S.json", "Bambu ABS @BBL X1C.json"],
        "ASA": ["Bambu ASA @BBL P2S 0.4 nozzle.json", "Bambu ABS @BBL P2S.json"],
        "TPU": ["Bambu TPU 95A @BBL P2S.json", "Bambu PLA Basic @BBL P2S.json"],
    }
    f_candidates = [FLATTENED_DIR / "filament" / fn for fn in fil_map.get(settings.filament_type, fil_map["PLA"])]
    f_candidates.append(PROFILES_ROOT / "filament" / "Bambu PLA Basic @BBL X1C.json")
    filament_src = next((p for p in f_candidates if p.exists()), f_candidates[-1])
    filament_cfg = json.loads(filament_src.read_text(encoding="utf-8"))

    # Normalize multi-extruder filament arrays to single-extruder length for OrcaSlicer CLI
    for k, v in list(filament_cfg.items()):
        if isinstance(v, list) and len(v) > 1 and k in (
            "nozzle_temperature",
            "nozzle_temperature_initial_layer",
            "filament_flow_ratio",
            "filament_max_volumetric_speed",
            "filament_density",
            "textured_plate_temp",
            "textured_plate_temp_initial_layer",
            "hot_plate_temp",
            "hot_plate_temp_initial_layer",
            "cool_plate_temp",
            "cool_plate_temp_initial_layer",
            "eng_plate_temp",
            "eng_plate_temp_initial_layer",
            "temperature_vitrification",
        ):
            filament_cfg[k] = [v[0]]

    # Apply explicit user filament temperatures & density
    fpreset = FILAMENT_PRESETS.get(settings.filament_type, FILAMENT_PRESETS["PLA"])
    vit_temp = int(fpreset["vitrification_temp"])
    filament_cfg["filament_type"] = [settings.filament_type]
    filament_cfg["nozzle_temperature"] = [str(settings.nozzle_temperature)]
    filament_cfg["nozzle_temperature_initial_layer"] = [str(settings.nozzle_temperature_initial_layer)]
    filament_cfg["textured_plate_temp"] = [str(settings.bed_temperature)]
    filament_cfg["textured_plate_temp_initial_layer"] = [str(settings.bed_temperature_initial_layer)]
    filament_cfg["hot_plate_temp"] = [str(settings.bed_temperature)]
    filament_cfg["hot_plate_temp_initial_layer"] = [str(settings.bed_temperature_initial_layer)]
    filament_cfg["cool_plate_temp"] = [str(settings.bed_temperature)]
    filament_cfg["cool_plate_temp_initial_layer"] = [str(settings.bed_temperature_initial_layer)]
    filament_cfg["eng_plate_temp"] = [str(settings.bed_temperature)]
    filament_cfg["eng_plate_temp_initial_layer"] = [str(settings.bed_temperature_initial_layer)]
    if not filament_cfg.get("filament_density") or str(filament_cfg["filament_density"][0]) == "0":
        filament_cfg["filament_density"] = [str(fpreset["density"])]

    # Translate machine G-code variables & apply nozzle diameter
    machine_cfg["nozzle_diameter"] = [str(settings.nozzle_diameter)]
    machine_cfg["printer_model"] = settings.printer_model
    for gk in ("machine_start_gcode", "machine_end_gcode", "layer_change_gcode", "before_layer_change_gcode", "change_filament_gcode"):
        if gk in machine_cfg and isinstance(machine_cfg[gk], str):
            machine_cfg[gk] = _translate_gcode_for_orcaslicer(machine_cfg[gk], vit_temp=vit_temp, max_print_z=max_z)
    if "G92 E0" not in machine_cfg.get("before_layer_change_gcode", "") and "G92 E0" not in machine_cfg.get("layer_change_gcode", ""):
        machine_cfg["before_layer_change_gcode"] = "G92 E0\n" + machine_cfg.get("before_layer_change_gcode", "")

    # Normalize Bambu Studio 2.x sentinel values for OrcaSlicer compatibility
    for fk in ("solid_infill_filament", "sparse_infill_filament", "wall_filament"):
        if str(process_cfg.get(fk, "1")) == "0":
            process_cfg[fk] = "1"
    if str(process_cfg.get("tree_support_wall_count", "0")) == "-1":
        process_cfg["tree_support_wall_count"] = "0"

    # Apply EVERY user-configured PrintSettings parameter to process_cfg
    process_cfg["curr_bed_type"] = settings.bed_type
    process_cfg["layer_height"] = f"{settings.layer_height:.2f}"
    process_cfg["initial_layer_print_height"] = f"{settings.initial_layer_height:.2f}"
    process_cfg["line_width"] = f"{settings.line_width:.2f}"
    process_cfg["outer_wall_line_width"] = f"{settings.outer_wall_line_width:.2f}"
    process_cfg["inner_wall_line_width"] = f"{settings.inner_wall_line_width:.2f}"
    process_cfg["initial_layer_line_width"] = f"{settings.initial_layer_line_width:.2f}"
    process_cfg["seam_position"] = settings.seam_position

    process_cfg["wall_loops"] = str(settings.wall_loops)
    process_cfg["top_shell_layers"] = str(settings.top_shell_layers)
    process_cfg["bottom_shell_layers"] = str(settings.bottom_shell_layers)
    process_cfg["sparse_infill_density"] = f"{settings.sparse_infill_density}%"
    process_cfg["sparse_infill_pattern"] = settings.sparse_infill_pattern

    process_cfg["enable_support"] = "1" if settings.enable_support else "0"
    process_cfg["support_type"] = settings.support_type
    process_cfg["support_style"] = settings.support_style
    process_cfg["support_threshold_angle"] = str(settings.support_threshold_angle)
    process_cfg["support_on_build_plate_only"] = "1" if settings.support_on_build_plate_only else "0"
    process_cfg["support_top_z_distance"] = f"{settings.support_top_z_distance:.2f}"

    process_cfg["brim_type"] = settings.brim_type
    process_cfg["brim_width"] = f"{settings.brim_width:.1f}" if settings.brim_type != "no_brim" else "0"

    m_out = work_dir / "runtime_machine.json"
    p_out = work_dir / "runtime_process.json"
    f_out = work_dir / "runtime_filament.json"

    m_out.write_text(json.dumps(machine_cfg, indent=2), encoding="utf-8")
    p_out.write_text(json.dumps(process_cfg, indent=2), encoding="utf-8")
    f_out.write_text(json.dumps(filament_cfg, indent=2), encoding="utf-8")

    return m_out, p_out, f_out
