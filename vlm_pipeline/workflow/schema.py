"""Declarative Assembly Graph Schema.

The VLM only emits instances of this strictly-typed AST.
It never writes raw geometry or bmesh code directly.
"""

from typing import List, Dict, Any, Literal, Optional
from pydantic import BaseModel, Field, model_validator

from vlm_pipeline.library.catalog import COMPONENT_CATALOG


class Transform3D(BaseModel):
    """Spatial placement in millimeters and degrees."""
    translation_mm: List[float] = Field(
        default=[0.0, 0.0, 0.0],
        description="[x, y, z] position in millimeters"
    )
    rotation_deg: List[float] = Field(
        default=[0.0, 0.0, 0.0],
        description="[rx, ry, rz] Euler rotation in degrees"
    )


class ComponentInstance(BaseModel):
    """An instantiated building block in the assembly."""
    instance_id: str
    component_type: str
    operation: str = "UNION"
    parameters: Dict[str, Any] = Field(default_factory=dict)
    transform: Transform3D = Field(default_factory=Transform3D)

    @model_validator(mode="before")
    @classmethod
    def normalize_fields(cls, data: Any) -> Any:
        if isinstance(data, dict):
            op = str(data.get("operation", "UNION")).upper()
            if op in ["SUBTRACT", "SUBTRACTION", "CUT"]:
                data["operation"] = "DIFFERENCE"
            elif op in ["ADD", "JOIN", "FUSE"]:
                data["operation"] = "UNION"
            elif op in ["INTERSECTION"]:
                data["operation"] = "INTERSECT"
            data["operation"] = op if op in ["BASE", "UNION", "DIFFERENCE", "INTERSECT"] else "UNION"
        return data

    @model_validator(mode="after")
    def validate_against_catalog(self):
        comp_def = COMPONENT_CATALOG.get(self.component_type)
        if not comp_def:
            valid_types = list(COMPONENT_CATALOG.keys())
            raise ValueError(f"Unknown component_type '{self.component_type}'. Must be one of: {valid_types}")

        # Check parameter bounds
        for param in comp_def.parameters:
            val = self.parameters.get(param.name, param.default)
            if param.min_val is not None and val < param.min_val:
                raise ValueError(
                    f"Parameter '{param.name}' ({val}) below minimum allowed ({param.min_val} {param.unit})"
                )
            if param.max_val is not None and val > param.max_val:
                raise ValueError(
                    f"Parameter '{param.name}' ({val}) exceeds maximum allowed ({param.max_val} {param.unit})"
                )
            # Ensure filled
            self.parameters[param.name] = val

        return self


# =============================================================================
# GENERATIVE CAD FEATURE TREE SCHEMA (Continuous Sketches & Atomic 3D Operators)
# =============================================================================

class SketchProfile(BaseModel):
    """A planar 2D sketch profile defined by shape, parameters, or spline points."""
    plane: Literal["XY", "XZ", "YZ"] = "XY"
    offset_mm: float = Field(default=0.0, description="Offset along plane normal (e.g. Z elevation for XY plane)")
    shape: Literal["spline", "polygon", "circle", "ellipse", "rectangle"] = "spline"
    points: List[List[float]] = Field(default_factory=list, description="2D control points [[x, y], ...]")
    parameters: Dict[str, Any] = Field(default_factory=dict, description="radius, x_radius, y_radius, width, height, etc.")


class GenerativeFeature(BaseModel):
    """An atomic generative 3D operation (Loft, Revolve, Sweep, Extrude) in the CAD feature tree."""
    feature_id: str
    operation: Literal["LOFT", "REVOLVE", "SWEEP", "EXTRUDE", "PLANE_CUT", "ORGANIC_SHAPE"]
    boolean: Literal["BASE", "UNION", "DIFFERENCE", "INTERSECT"] = "UNION"
    profiles: List[SketchProfile] = Field(default_factory=list, description="Sketches for LOFT (multiple) or EXTRUDE/REVOLVE/SWEEP (single)")
    path_points: List[List[float]] = Field(default_factory=list, description="3D trajectory path for SWEEP [[x, y, z], ...]")
    revolve_axis: Literal["X", "Y", "Z"] = "Z"
    revolve_angle_deg: float = 360.0
    extrude_depth: float = 10.0
    extrude_both: bool = False
    cut_plane: Literal["XY", "XZ", "YZ"] = "XY"
    cut_offset: float = 0.0
    organic_type: Optional[str] = None  # e.g. "bird_figurine", "revolved_vessel"
    organic_parameters: Dict[str, Any] = Field(default_factory=dict)
    transform: Transform3D = Field(default_factory=Transform3D)


class GenerativeCADPlan(BaseModel):
    """Complete declarative generative CAD plan supporting arbitrary organic & mechanical geometry."""
    part_name: str
    description: str
    target_material: str = "PLA"
    features: List[GenerativeFeature] = Field(
        min_length=1,
        description="Ordered sequence of generative CAD features"
    )

    @model_validator(mode="after")
    def validate_features(self):
        if self.features[0].boolean != "BASE":
            self.features[0].boolean = "BASE"

        # Bambu P1S Build Volume Check (256 x 256 x 256 mm)
        for feat in self.features:
            tx, ty, tz = feat.transform.translation_mm
            if abs(tx) > 128 or abs(ty) > 128 or tz < -5 or tz > 256:
                raise ValueError(
                    f"Feature '{feat.feature_id}' position [{tx}, {ty}, {tz}] exceeds Bambu P1S bed envelope (256x256x256mm)"
                )
        return self


class AssemblyPlan(BaseModel):
    """Complete declarative assembly plan."""
    part_name: str
    description: str
    target_material: str = "PLA"
    components: List[ComponentInstance] = Field(
        min_length=1,
        description="List of component building blocks to assemble"
    )

    @model_validator(mode="after")
    def validate_assembly(self):
        # Enforce that the first component is the BASE
        if self.components[0].operation != "BASE":
            self.components[0].operation = "BASE"

        # Bambu P1S Build Volume Check (256 x 256 x 256 mm)
        for comp in self.components:
            tx, ty, tz = comp.transform.translation_mm
            if abs(tx) > 128 or abs(ty) > 128 or tz < -5 or tz > 256:
                raise ValueError(
                    f"Component '{comp.instance_id}' position [{tx}, {ty}, {tz}] exceeds Bambu P1S bed envelope (256x256x256mm)"
                )
        return self


# =============================================================================
# GENERATIVE CAD FEATURE TREE SCHEMA (Continuous Sketches & Atomic 3D Operators)
# =============================================================================

class SketchProfile(BaseModel):
    """A planar 2D sketch profile defined by shape, parameters, or spline points."""
    plane: Literal["XY", "XZ", "YZ"] = "XY"
    offset_mm: float = Field(default=0.0, description="Offset along plane normal (e.g. Z elevation for XY plane)")
    shape: Literal["spline", "polygon", "circle", "ellipse", "rectangle"] = "spline"
    points: List[List[float]] = Field(default_factory=list, description="2D control points [[x, y], ...]")
    parameters: Dict[str, Any] = Field(default_factory=dict, description="radius, x_radius, y_radius, width, height, etc.")


class GenerativeFeature(BaseModel):
    """An atomic generative 3D operation (Loft, Revolve, Sweep, Extrude) in the CAD feature tree."""
    feature_id: str
    operation: Literal["LOFT", "REVOLVE", "SWEEP", "EXTRUDE", "PLANE_CUT", "ORGANIC_SHAPE"]
    boolean: Literal["BASE", "UNION", "DIFFERENCE", "INTERSECT"] = "UNION"
    profiles: List[SketchProfile] = Field(default_factory=list, description="Sketches for LOFT (multiple) or EXTRUDE/REVOLVE/SWEEP (single)")
    path_points: List[List[float]] = Field(default_factory=list, description="3D trajectory path for SWEEP [[x, y, z], ...]")
    revolve_axis: Literal["X", "Y", "Z"] = "Z"
    revolve_angle_deg: float = 360.0
    extrude_depth: float = 10.0
    extrude_both: bool = False
    cut_plane: Literal["XY", "XZ", "YZ"] = "XY"
    cut_offset: float = 0.0
    organic_type: Optional[str] = None  # e.g. "bird_figurine", "revolved_vessel"
    organic_parameters: Dict[str, Any] = Field(default_factory=dict)
    transform: Transform3D = Field(default_factory=Transform3D)


class GenerativeCADPlan(BaseModel):
    """Complete declarative generative CAD plan supporting arbitrary organic & mechanical geometry."""
    part_name: str
    description: str
    target_material: str = "PLA"
    features: List[GenerativeFeature] = Field(
        min_length=1,
        description="Ordered sequence of generative CAD features"
    )

    @model_validator(mode="after")
    def validate_features(self):
        if self.features[0].boolean != "BASE":
            self.features[0].boolean = "BASE"

        # Bambu P1S Build Volume Check (256 x 256 x 256 mm)
        for feat in self.features:
            tx, ty, tz = feat.transform.translation_mm
            if abs(tx) > 128 or abs(ty) > 128 or tz < -5 or tz > 256:
                raise ValueError(
                    f"Feature '{feat.feature_id}' position [{tx}, {ty}, {tz}] exceeds Bambu P1S bed envelope (256x256x256mm)"
                )
        return self
