"""Headless Slicer interface targeting OrcaSlicer / Bambu Studio CLI.

Translates solid 3D geometries (STL/STEP) into machine-specific toolpaths
(.gcode.3mf) calibrated using official Bambu Lab profiles and user-configured PrintSettings.
"""

import json
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Optional, Dict, Any, Tuple

from vlm_pipeline.models.spec import SlicerResult
from vlm_pipeline.models.print_settings import PrintSettings
from vlm_pipeline.slicer.profile_manager import build_runtime_slicer_profiles
from vlm_pipeline.config import config


PROFILES_DIR = Path(__file__).parent.parent / "resources" / "profiles"


class SlicerNotFoundError(RuntimeError):
    """Raised when no slicing engine binary (orca-slicer or bambu-studio) is found in PATH."""
    pass


class HeadlessSlicer:
    """Invokes OrcaSlicer headlessly with genuine flattened Bambu Lab profiles & user PrintSettings."""

    def __init__(self, slicer_bin: Optional[str] = None):
        self.slicer_bin = slicer_bin or self._find_slicer_binary()

    @classmethod
    def _find_slicer_binary(cls) -> str:
        """Locates available slicer binary in PATH or standard local bin locations."""
        custom = os.getenv("ORCA_SLICER_BIN") or os.getenv("BAMBU_STUDIO_BIN")
        if custom and shutil.which(custom):
            return custom

        candidates = [
            shutil.which("orca-slicer"),
            str(Path.home() / ".local" / "bin" / "orca-slicer"),
            shutil.which("bambu-studio"),
            str(Path.home() / ".local" / "bin" / "bambu-studio"),
            shutil.which("prusa-slicer"),
        ]
        for c in candidates:
            if c and Path(c).is_file() and os.access(c, os.X_OK):
                return str(c)

        return config.slicer_bin or "orca-slicer"

    def is_available(self) -> bool:
        """Check if a real slicing CLI is installed and operational."""
        try:
            res = subprocess.run([self.slicer_bin, "--help"], capture_output=True, text=True, timeout=5)
            return res.returncode in [0, 1]
        except Exception:
            return False

    def slice_to_3mf(
        self,
        input_model_path: Path,
        output_dir: Path,
        filament_type: str = "PLA",
        layer_height: float = 0.20,
        enable_tree_supports: bool = True,
        print_settings: Optional[PrintSettings] = None,
    ) -> SlicerResult:
        """
        Runs headless slicing on the target STL using official flattened Bambu Lab profiles
        and the user's explicit PrintSettings, producing a genuine .gcode.3mf archive.
        """
        output_dir.mkdir(parents=True, exist_ok=True)
        output_3mf = output_dir / f"{input_model_path.stem}.gcode.3mf"
        if output_3mf.exists():
            output_3mf.unlink()

        if not self.is_available():
            error_msg = (
                f"Slicer CLI ('{self.slicer_bin}') is NOT installed or found in PATH.\n"
                "A 3D printer cannot print an un-sliced STL file directly.\n"
                "Please run 'vlm-print setup-slicer' or set ORCA_SLICER_BIN."
            )
            return SlicerResult(
                success=False,
                output_3mf_path=None,
                estimated_time_minutes=0.0,
                filament_used_grams=0.0,
                layer_count=0,
                raw_slicer_output=error_msg,
            )

        # Build effective PrintSettings from explicit object or legacy kwargs
        if print_settings is None:
            fil_norm = "PETG" if "petg" in filament_type.lower() else (
                "ABS" if "abs" in filament_type.lower() else (
                    "ASA" if "asa" in filament_type.lower() else (
                        "TPU" if "tpu" in filament_type.lower() else "PLA"
                    )
                )
            )
            effective = PrintSettings(
                filament_type=fil_norm,
                layer_height=layer_height,
                initial_layer_height=layer_height,
                enable_support=enable_tree_supports,
                support_type="tree(auto)",
            )
        else:
            effective = print_settings

        # Generate flattened runtime profiles applying ALL PrintSettings fields
        profile_work_dir = output_dir / "_runtime_profiles"
        machine_profile, process_profile, filament_profile = build_runtime_slicer_profiles(
            settings=effective,
            stl_path=input_model_path,
            work_dir=profile_work_dir,
        )

        load_settings = f"{machine_profile};{process_profile}"
        cmd = [
            self.slicer_bin,
            "--load-settings", load_settings,
            "--load-filaments", str(filament_profile),
            "--slice", "0",
            "--outputdir", str(output_dir),
            "--export-3mf", output_3mf.name,
            str(input_model_path.resolve()),
        ]

        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
            stdout = (proc.stdout or "") + "\n" + (proc.stderr or "")

            if proc.returncode != 0 or not output_3mf.exists():
                return SlicerResult(
                    success=False,
                    output_3mf_path=None,
                    estimated_time_minutes=0.0,
                    filament_used_grams=0.0,
                    raw_slicer_output=stdout.strip()[-2000:],
                )

            # Stamp genuine Bambu hardware model_id (e.g. "N7" for P2S) if OrcaSlicer left it blank
            model_id = effective.printer_model_id()
            if model_id:
                self._patch_slice_info_model_id(output_3mf, model_id)

            # Read back verified metadata from the actual generated 3MF archive
            meta = self._parse_3mf_metadata(output_3mf)

            return SlicerResult(
                success=True,
                output_3mf_path=str(output_3mf),
                estimated_time_minutes=meta["time_min"],
                filament_used_grams=meta["grams"],
                layer_count=meta["layer_count"],
                support_used=meta["support_used"],
                applied_settings=meta["applied_settings"],
                raw_slicer_output=stdout.strip()[-1000:],
            )
        except Exception as e:
            return SlicerResult(
                success=False,
                output_3mf_path=None,
                estimated_time_minutes=0.0,
                filament_used_grams=0.0,
                raw_slicer_output=f"Headless slicing execution failed: {str(e)}",
            )

    @classmethod
    def _patch_slice_info_model_id(cls, archive_3mf: Path, model_id: str) -> None:
        """Sets printer_model_id in Metadata/slice_info.config if empty so Bambu firmware recognizes the printer."""
        try:
            with zipfile.ZipFile(archive_3mf, "r") as zin:
                if "Metadata/slice_info.config" not in zin.namelist():
                    return
                original_xml = zin.read("Metadata/slice_info.config").decode("utf-8", errors="replace")
                if 'key="printer_model_id" value=""' not in original_xml:
                    return
                patched_xml = original_xml.replace(
                    'key="printer_model_id" value=""',
                    f'key="printer_model_id" value="{model_id}"',
                    1,
                )
                with tempfile.NamedTemporaryFile(dir=archive_3mf.parent, suffix=".3mf", delete=False) as tmp:
                    tmp_path = Path(tmp.name)
                with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED) as zout:
                    for item in zin.infolist():
                        if item.filename == "Metadata/slice_info.config":
                            zout.writestr(item, patched_xml.encode("utf-8"))
                        else:
                            zout.writestr(item, zin.read(item.filename))
            tmp_path.replace(archive_3mf)
            try:
                os.chmod(archive_3mf, 0o644)
            except OSError:
                pass
        except Exception:
            pass

    @classmethod
    def _parse_3mf_metadata(cls, archive_3mf: Path) -> Dict[str, Any]:
        """Extracts verified print time, filament weight, support usage, layer count, and applied settings from 3MF."""
        result: Dict[str, Any] = {
            "time_min": 0.0,
            "grams": 0.0,
            "layer_count": 0,
            "support_used": False,
            "applied_settings": {},
        }
        try:
            with zipfile.ZipFile(archive_3mf, "r") as zf:
                names = set(zf.namelist())
                if "Metadata/slice_info.config" in names:
                    with zf.open("Metadata/slice_info.config") as f:
                        root = ET.fromstring(f.read())
                        pred = root.find('.//metadata[@key="prediction"]')
                        if pred is not None and pred.attrib.get("value"):
                            result["time_min"] = round(float(pred.attrib["value"]) / 60.0, 1)

                        sup = root.find('.//metadata[@key="support_used"]')
                        if sup is not None:
                            result["support_used"] = sup.attrib.get("value", "").lower() == "true"

                        fil = root.find(".//filament")
                        if fil is not None:
                            used_g = float(fil.attrib.get("used_g", 0.0) or 0.0)
                            used_m = float(fil.attrib.get("used_m", 0.0) or 0.0)
                            if used_g > 0:
                                result["grams"] = round(used_g, 1)
                            elif used_m > 0:
                                result["grams"] = round(used_m * 3.0, 1)

                if "Metadata/plate_1.gcode" in names:
                    head = zf.read("Metadata/plate_1.gcode")[:2048].decode("utf-8", errors="replace")
                    m = re.search(r"total layer number:\s*(\d+)", head)
                    if m:
                        result["layer_count"] = int(m.group(1))

                if "Metadata/project_settings.config" in names:
                    ps = json.loads(zf.read("Metadata/project_settings.config").decode("utf-8"))
                    keys = [
                        "printer_model", "nozzle_diameter", "curr_bed_type",
                        "layer_height", "initial_layer_print_height",
                        "line_width", "outer_wall_line_width", "inner_wall_line_width", "initial_layer_line_width",
                        "wall_loops", "sparse_infill_density", "sparse_infill_pattern",
                        "enable_support", "support_type", "support_style", "support_threshold_angle",
                        "support_on_build_plate_only", "brim_type", "brim_width",
                        "filament_type", "nozzle_temperature", "textured_plate_temp",
                    ]
                    result["applied_settings"] = {k: ps.get(k) for k in keys if k in ps}
        except Exception:
            pass
        return result
