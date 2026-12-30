"""Declarative CAD & Assembly Graph Schema.

Supports:
- GenerativeCADPlan: explicit 3D multi-station LOFT, SWEEP, REVOLVE, EXTRUDE, PLANE_CUT features
  with arbitrary 3D station origin, normal, x_dir, and symmetric mirroring.
- AssemblyPlan: precision parametric CSG component assemblies.
"""

from typing import List, Dict, Any, Literal, Optional
from pydantic import BaseModel, Field, model_validator

from vlm_pipeline.library.catalog import COMPONENT_CATALOG


class Transform3D(BaseModel):
    """Spatial placement in millimeters and degrees."""
    translation_mm: List[float] = Field(
        default_factory=lambda: [0.0, 0.0, 0.0],
        description="[x, y, z] position in millimeters"
    )
    rotation_deg: List[float] = Field(
        default_factory=lambda: [0.0, 0.0, 0.0],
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
            self.parameters[param.name] = val

        return self


class SurfaceModifier(BaseModel):
    """Shape-agnostic procedural surface/cellular lattice or organic SDF smooth-blend modifier."""
    pattern: Literal["none", "smooth", "voronoi", "gyroid", "schwarz_p", "diamond"] = Field(
        default="none",
        description="Procedural surface modifier ('smooth' for seamless organic SDF fillet/blending, or cellular lattice)"
    )
    blend_radius_mm: float = Field(default=2.0, ge=0.5, le=10.0, description="SDF crease/junction blend radius in mm when pattern='smooth'")
    cell_size_mm: float = Field(default=9.0, ge=3.0, le=40.0, description="Average Voronoi cell spacing or lattice period in mm")
    strut_thickness_mm: float = Field(default=2.5, ge=1.2, le=10.0, description="Printable strut/rib thickness in mm (>= 1.2mm for 0.4mm nozzle)")
    shell_thickness_mm: float = Field(default=3.0, ge=1.2, le=15.0, description="Hollow shell wall thickness in mm")
    solid_core: bool = Field(default=False, description="False = open see-through hollow Voronoi/lattice skin; True = embossed pattern over solid core")
    preserve_base_mm: float = Field(default=4.5, ge=0.0, le=30.0, description="Height from Z=0 kept solid for reliable bed adhesion")
    preserve_thin_mm: float = Field(default=3.2, ge=0.0, le=15.0, description="Minimum local feature radius kept solid so thin tips never break")
    resolution: int = Field(default=175, ge=80, le=240, description="Voxel grid resolution along longest axis")
    seed: int = Field(default=42, description="Deterministic random seed for Voronoi site distribution")


class AssemblyPlan(BaseModel):
    """Complete declarative mechanical assembly plan."""
    part_name: str
    description: str
    target_material: str = "PLA"
    components: List[ComponentInstance] = Field(
        min_length=1,
        description="List of component building blocks to assemble"
    )
    surface_modifier: Optional[SurfaceModifier] = Field(
        default=None,
        description="Optional procedural surface lattice/skin modifier (voronoi, gyroid, schwarz_p, diamond)"
    )

    @model_validator(mode="after")
    def validate_assembly(self):
        if self.components[0].operation != "BASE":
            self.components[0].operation = "BASE"

        for comp in self.components:
            tx, ty, tz = comp.transform.translation_mm
            if abs(tx) > 128 or abs(ty) > 128 or tz < -5 or tz > 256:
                raise ValueError(
                    f"Component '{comp.instance_id}' position [{tx}, {ty}, {tz}] exceeds build bed envelope (256x256x256mm)"
                )
        return self


# =============================================================================
# GENERATIVE CAD FEATURE TREE SCHEMA (Explicit 3D Sketches & Atomic Operators)
# =============================================================================

class SketchProfile(BaseModel):
    """A 2D cross-section sketch placed on an arbitrary 3D plane (origin + normal) or cardinal plane."""
    # Explicit 3D placement (preferred for freeform organic lofts)
    origin: Optional[List[float]] = Field(
        default=None,
        description="Optional 3D center [x, y, z] in mm. Overrides plane/offset_mm when provided."
    )
    normal: Optional[List[float]] = Field(
        default=None,
        description="Optional 3D plane normal [nx, ny, nz] (loft tangent direction). Defaults to [0, 0, 1]."
    )
    x_dir: Optional[List[float]] = Field(
        default=None,
        description="Optional 3D local X-axis hint [xx, xy, xz] for ellipse/rectangle orientation."
    )
    # Cardinal plane placement (backwards compatible)
    plane: Literal["XY", "XZ", "YZ"] = "XY"
    offset_mm: float = Field(default=0.0, description="Offset along cardinal plane normal when origin is not set")
    shape: Literal["spline", "polygon", "circle", "ellipse", "rectangle", "rounded_rect"] = "ellipse"
    points: List[List[float]] = Field(default_factory=list, description="2D control points [[x, y], ...] for spline/polygon")
    parameters: Dict[str, Any] = Field(
        default_factory=dict,
        description="Shape dimensions: ellipse(x_radius, y_radius), circle(radius), rectangle(width, height), rounded_rect(width, height, radius)"
    )


class GenerativeFeature(BaseModel):
    """An atomic generative 3D operation (LOFT, REVOLVE, SWEEP, EXTRUDE, PLANE_CUT) in the CAD feature tree."""
    feature_id: str
    operation: Literal["LOFT", "REVOLVE", "SWEEP", "EXTRUDE", "PLANE_CUT", "ORGANIC_SHAPE"]
    boolean: Literal["BASE", "UNION", "DIFFERENCE", "INTERSECT"] = "UNION"
    profiles: List[SketchProfile] = Field(
        default_factory=list,
        description="Explicit 3D cross-section stations for LOFT (2+), or single sketch for EXTRUDE/REVOLVE/SWEEP"
    )
    ruled: bool = Field(default=False, description="Use straight ruled transitions between LOFT stations instead of smooth B-spline")
    mirror_y: bool = Field(default=False, description="Mirror this feature symmetrically across the XZ plane (y -> -y) for paired limbs/ears/wings")
    fillet_mm: float = Field(default=0.0, ge=0.0, le=20.0, description="Optional edge fillet radius in mm applied to this feature's sharp edges before boolean union")
    path_points: List[List[float]] = Field(default_factory=list, description="3D trajectory path for SWEEP [[x, y, z], ...]")
    revolve_axis: Literal["X", "Y", "Z"] = "Z"
    revolve_angle_deg: float = 360.0
    extrude_depth: float = 10.0
    extrude_both: bool = False
    cut_plane: Literal["XY", "XZ", "YZ"] = "XY"
    cut_offset: float = 0.0
    organic_type: Optional[str] = None  # Legacy fallback only; prompts do not use this
    organic_parameters: Dict[str, Any] = Field(default_factory=dict)
    transform: Transform3D = Field(default_factory=Transform3D)

    @model_validator(mode="before")
    @classmethod
    def normalize_feature_fields(cls, data: Any) -> Any:
        if isinstance(data, dict):
            b = str(data.get("boolean", "UNION")).upper()
            if b in ["ADD", "JOIN", "FUSE"]:
                data["boolean"] = "UNION"
            elif b in ["SUBTRACT", "SUBTRACTION", "CUT"]:
                data["boolean"] = "DIFFERENCE"
            elif b == "INTERSECTION":
                data["boolean"] = "INTERSECT"
            elif b in ["BASE", "UNION", "DIFFERENCE", "INTERSECT"]:
                data["boolean"] = b
            else:
                data["boolean"] = "UNION"
        return data


class GenerativeCADPlan(BaseModel):
    """Complete declarative generative CAD plan supporting arbitrary organic & mechanical geometry."""
    part_name: str
    description: str
    target_material: str = "PLA"
    features: List[GenerativeFeature] = Field(
        min_length=1,
        description="Ordered sequence of explicit generative CAD features"
    )
    surface_modifier: Optional[SurfaceModifier] = Field(
        default=None,
        description="Optional procedural surface lattice/skin modifier (voronoi, gyroid, schwarz_p, diamond)"
    )

    @model_validator(mode="after")
    def validate_features(self):
        if self.features[0].boolean != "BASE":
            self.features[0].boolean = "BASE"

        for feat in self.features:
            tx, ty, tz = feat.transform.translation_mm
            if abs(tx) > 128 or abs(ty) > 128 or tz < -5 or tz > 256:
                raise ValueError(
                    f"Feature '{feat.feature_id}' position [{tx}, {ty}, {tz}] exceeds build bed envelope (256x256x256mm)"
                )
        return self
