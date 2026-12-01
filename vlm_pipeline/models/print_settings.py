"""Configurable Bambu Lab / OrcaSlicer print & dispatch settings (zero hardcoded print defaults)."""

from typing import Dict, Any, Literal
from pydantic import BaseModel, Field


# Official Bambu Lab filament baseline parameters (used as selectable presets, always editable by user)
FILAMENT_PRESETS: Dict[str, Dict[str, Any]] = {
    "PLA": {
        "nozzle_temperature": 220,
        "nozzle_temperature_initial_layer": 220,
        "bed_temperature": 55,
        "bed_temperature_initial_layer": 55,
        "vitrification_temp": 45,
        "density": 1.26,
    },
    "PETG": {
        "nozzle_temperature": 255,
        "nozzle_temperature_initial_layer": 255,
        "bed_temperature": 70,
        "bed_temperature_initial_layer": 70,
        "vitrification_temp": 70,
        "density": 1.27,
    },
    "ABS": {
        "nozzle_temperature": 270,
        "nozzle_temperature_initial_layer": 270,
        "bed_temperature": 95,
        "bed_temperature_initial_layer": 95,
        "vitrification_temp": 100,
        "density": 1.05,
    },
    "ASA": {
        "nozzle_temperature": 270,
        "nozzle_temperature_initial_layer": 270,
        "bed_temperature": 100,
        "bed_temperature_initial_layer": 100,
        "vitrification_temp": 100,
        "density": 1.07,
    },
    "TPU": {
        "nozzle_temperature": 230,
        "nozzle_temperature_initial_layer": 230,
        "bed_temperature": 35,
        "bed_temperature_initial_layer": 35,
        "vitrification_temp": 40,
        "density": 1.21,
    },
}

# Official Bambu Lab nozzle -> calibrated line width / layer height recommendations
NOZZLE_PRESETS: Dict[str, Dict[str, float]] = {
    "0.2": {
        "layer_height": 0.10,
        "initial_layer_height": 0.10,
        "line_width": 0.22,
        "outer_wall_line_width": 0.22,
        "inner_wall_line_width": 0.24,
        "initial_layer_line_width": 0.25,
    },
    "0.4": {
        "layer_height": 0.20,
        "initial_layer_height": 0.20,
        "line_width": 0.42,
        "outer_wall_line_width": 0.42,
        "inner_wall_line_width": 0.45,
        "initial_layer_line_width": 0.50,
    },
    "0.6": {
        "layer_height": 0.30,
        "initial_layer_height": 0.24,
        "line_width": 0.62,
        "outer_wall_line_width": 0.62,
        "inner_wall_line_width": 0.65,
        "initial_layer_line_width": 0.68,
    },
    "0.8": {
        "layer_height": 0.40,
        "initial_layer_height": 0.32,
        "line_width": 0.82,
        "outer_wall_line_width": 0.82,
        "inner_wall_line_width": 0.85,
        "initial_layer_line_width": 0.90,
    },
}

BED_TYPE_TO_MQTT: Dict[str, str] = {
    "Textured PEI Plate": "textured_plate",
    "Smooth PEI Plate / High Temp Plate": "hot_plate",
    "Cool Plate": "cool_plate",
    "Engineering Plate": "eng_plate",
}

PRINTER_MODEL_IDS: Dict[str, str] = {
    "Bambu Lab P2S": "N7",
    "Bambu Lab P1S": "C12",
    "Bambu Lab P1P": "C11",
    "Bambu Lab X1C": "BL-P001",
    "Bambu Lab A1": "N2S",
    "Bambu Lab A1 mini": "N1",
}


class PrintSettings(BaseModel):
    """Complete user-configurable Bambu Lab slicing & MQTT dispatch configuration."""

    # Printer & Hardware
    printer_model: str = Field(default="Bambu Lab P2S")
    nozzle_diameter: float = Field(default=0.4, ge=0.2, le=0.8)
    bed_type: str = Field(default="Textured PEI Plate")

    # Quality & Calibrated Line Widths
    layer_height: float = Field(default=0.20, ge=0.06, le=0.56)
    initial_layer_height: float = Field(default=0.20, ge=0.08, le=0.56)
    line_width: float = Field(default=0.42, ge=0.18, le=1.20)
    outer_wall_line_width: float = Field(default=0.42, ge=0.18, le=1.20)
    inner_wall_line_width: float = Field(default=0.45, ge=0.18, le=1.20)
    initial_layer_line_width: float = Field(default=0.50, ge=0.18, le=1.20)
    seam_position: Literal["aligned", "nearest", "back", "random"] = Field(default="aligned")

    # Strength & Infill
    wall_loops: int = Field(default=3, ge=1, le=10)
    top_shell_layers: int = Field(default=4, ge=1, le=15)
    bottom_shell_layers: int = Field(default=3, ge=1, le=15)
    sparse_infill_density: int = Field(default=15, ge=0, le=100)
    sparse_infill_pattern: Literal[
        "gyroid", "grid", "cubic", "crosshatch", "triangles", "rectilinear", "honeycomb"
    ] = Field(default="gyroid")

    # Supports (Tree & Normal)
    enable_support: bool = Field(default=True)
    support_type: Literal["tree(auto)", "normal(auto)"] = Field(default="tree(auto)")
    support_style: Literal[
        "tree_slim", "tree_organic", "tree_strong", "tree_hybrid", "default", "grid", "snug"
    ] = Field(default="tree_slim")
    support_threshold_angle: int = Field(default=35, ge=5, le=75)
    support_on_build_plate_only: bool = Field(default=True)
    support_top_z_distance: float = Field(default=0.20, ge=0.05, le=0.50)

    # Bed Adhesion
    brim_type: Literal["no_brim", "outer_only", "outer_and_inner", "auto_brim"] = Field(default="auto_brim")
    brim_width: float = Field(default=5.0, ge=0.0, le=20.0)

    # Filament & Temperatures
    filament_type: Literal["PLA", "PETG", "ABS", "ASA", "TPU"] = Field(default="PLA")
    nozzle_temperature: int = Field(default=220, ge=170, le=320)
    nozzle_temperature_initial_layer: int = Field(default=220, ge=170, le=320)
    bed_temperature: int = Field(default=55, ge=0, le=120)
    bed_temperature_initial_layer: int = Field(default=55, ge=0, le=120)

    # Bambu Lab MQTT Print Dispatch Options
    bed_levelling: bool = Field(default=True)
    flow_cali: bool = Field(default=True)
    vibration_cali: bool = Field(default=True)
    timelapse: bool = Field(default=False)
    use_ams: bool = Field(default=False)
    ams_slot: int = Field(default=0, ge=0, le=15)

    def mqtt_bed_type(self) -> str:
        return BED_TYPE_TO_MQTT.get(self.bed_type, "textured_plate")

    def printer_model_id(self) -> str:
        return PRINTER_MODEL_IDS.get(self.printer_model, "")
