"""Industrial CAD Engine utilizing build123d, bd_warehouse, and OpenCASCADE.

Constructs mathematically exact B-Rep solids (STEP) and watertight meshes (STL)
using battle-tested industrial fastener, bearing, gearing, and structural libraries.
"""

import math
import time
from pathlib import Path
from typing import Dict, Any, List, Optional
import build123d as b3d
from bd_warehouse.fastener import (
    ClearanceHole,
    InsertHole,
    SocketHeadCapScrew,
    ButtonHeadScrew,
    CounterSunkScrew,
    HexHeadScrew,
    SetScrew,
    HexNut,
    SquareNut,
    HeatSetNut
)
from bd_warehouse.bearing import (
    SingleRowDeepGrooveBallBearing,
    SingleRowCappedDeepGrooveBallBearing,
    PressFitHole
)
from bd_warehouse.gear import SpurGear
from bd_warehouse.open_builds import VSlotLinearRail


class IndustrialCADBuilder:
    """Parametric B-Rep solid generator powered by OpenCASCADE and bd_warehouse."""

    # -------------------------------------------------------------------------
    # 1. STRUCTURAL BASES & PLATES
    # -------------------------------------------------------------------------
    @staticmethod
    def build_mounting_plate(
        width_x: float,
        depth_y: float,
        thickness_z: float,
        corner_radius: float = 0.0,
        edge_chamfer: float = 0.0
    ) -> b3d.Part:
        """Creates a rectangular mounting base with optional corner roundings and bottom chamfer."""
        with b3d.BuildPart() as part:
            with b3d.BuildSketch():
                if corner_radius > 0:
                    b3d.RectangleRounded(width_x, depth_y, radius=corner_radius)
                else:
                    b3d.Rectangle(width_x, depth_y)
            b3d.extrude(amount=thickness_z)

            # Optional 45-degree bed-release bottom chamfer
            if edge_chamfer > 0:
                bottom_edges = part.edges().filter_by(b3d.Axis.Z, reverse=True)
                if bottom_edges:
                    b3d.chamfer(bottom_edges, length=edge_chamfer)

        return part.part

    @staticmethod
    def build_l_bracket(
        leg_1_length: float = 30.0,
        leg_2_length: float = 30.0,
        bracket_width: float = 25.0,
        wall_thickness: float = 4.0,
        gusset_thickness: float = 3.0
    ) -> b3d.Part:
        """Constructs a rigid 90-degree corner L-bracket with a central reinforcement gusset."""
        with b3d.BuildPart() as p:
            # Leg 1 (horizontal base)
            with b3d.Locations((leg_1_length / 2.0, 0, wall_thickness / 2.0)):
                b3d.Box(leg_1_length, bracket_width, wall_thickness)
            # Leg 2 (vertical upright)
            with b3d.Locations((wall_thickness / 2.0, 0, leg_2_length / 2.0)):
                b3d.Box(wall_thickness, bracket_width, leg_2_length)
            # Central triangular reinforcement gusset
            if gusset_thickness > 0:
                with b3d.BuildSketch(b3d.Plane.XZ):
                    b3d.Polygon([
                        (wall_thickness, wall_thickness),
                        (leg_1_length * 0.85, wall_thickness),
                        (wall_thickness, leg_2_length * 0.85)
                    ])
                b3d.extrude(amount=gusset_thickness, both=True)

        return p.part

    @staticmethod
    def build_enclosure_shell(
        outer_length: float = 100.0,
        outer_width: float = 70.0,
        outer_height: float = 35.0,
        wall_thickness: float = 2.4,
        corner_radius: float = 4.0
    ) -> b3d.Part:
        """Constructs a hollow enclosure tub with uniform wall thickness and rounded corners."""
        with b3d.BuildPart() as p:
            with b3d.BuildSketch():
                b3d.RectangleRounded(outer_length, outer_width, radius=corner_radius)
            b3d.extrude(amount=outer_height)
            # Hollow out interior from top
            with b3d.BuildSketch(b3d.Plane.XY.offset(wall_thickness)):
                b3d.RectangleRounded(
                    outer_length - (2 * wall_thickness),
                    outer_width - (2 * wall_thickness),
                    radius=max(1.0, corner_radius - wall_thickness)
                )
            b3d.extrude(amount=outer_height, mode=b3d.Mode.SUBTRACT)

        return p.part

    @staticmethod
    def build_toy_aeroplane(
        fuselage_length: float = 110.0,
        wingspan: float = 140.0,
        wing_thickness: float = 3.0,
        has_propeller_mount: bool = True
    ) -> b3d.Part:
        """Constructs an aerodynamic, 100% 2-manifold printable toy airplane airframe."""
        half_span = wingspan / 2.0
        fuse_r = max(6.0, fuselage_length * 0.075)

        with b3d.BuildPart() as plane:
            # 1. Aerodynamic Fuselage
            with b3d.BuildSketch(b3d.Plane.YZ):
                b3d.Circle(radius=fuse_r)
            b3d.extrude(amount=fuselage_length)

            # 2. Swept Main Wings
            w_root = fuselage_length * 0.35
            w_tip = fuselage_length * 0.15
            with b3d.BuildSketch(b3d.Plane.XY.offset(0.0)):
                b3d.Polygon([
                    (fuselage_length * 0.30, -half_span),
                    (fuselage_length * 0.30 + w_tip, -half_span),
                    (fuselage_length * 0.30 + w_root, 0.0),
                    (fuselage_length * 0.30 + w_tip, half_span),
                    (fuselage_length * 0.30, half_span),
                    (fuselage_length * 0.25, 0.0)
                ])
            b3d.extrude(amount=wing_thickness)

            # 3. Horizontal Stabilizer (Rear)
            h_span = half_span * 0.4
            with b3d.BuildSketch(b3d.Plane.XY.offset(1.0)):
                b3d.Polygon([
                    (fuselage_length * 0.86, -h_span),
                    (fuselage_length * 0.94, -h_span),
                    (fuselage_length * 0.96, 0.0),
                    (fuselage_length * 0.94, h_span),
                    (fuselage_length * 0.86, h_span),
                    (fuselage_length * 0.84, 0.0)
                ])
            b3d.extrude(amount=max(2.0, wing_thickness * 0.8))

            # 4. Vertical Stabilizer Fin
            fin_h = fuse_r * 2.8
            with b3d.BuildSketch(b3d.Plane.XZ.offset(0.0)):
                b3d.Polygon([
                    (fuselage_length * 0.78, fuse_r * 0.5),
                    (fuselage_length * 0.96, fuse_r * 0.5),
                    (fuselage_length * 0.94, fin_h),
                    (fuselage_length * 0.84, fin_h)
                ])
            b3d.extrude(amount=max(2.0, wing_thickness * 0.8), both=True)

            # 5. Optional Propeller / Axle Nose Hole
            if has_propeller_mount:
                with b3d.BuildSketch(b3d.Plane.YZ):
                    b3d.Circle(radius=1.75)  # 3.5mm shaft clearance for M3 pin
                b3d.extrude(amount=15.0, mode=b3d.Mode.SUBTRACT)

        return plane.part

    # -------------------------------------------------------------------------
    # 2. INDUSTRIAL FASTENERS (ISO, ASME, Ruthex)
    # -------------------------------------------------------------------------
    @staticmethod
    def add_iso_fastener_hole(
        base_part: b3d.Part,
        screw_type: str = "socket_head",
        size: str = "M3-0.5",
        length: float = 12.0,
        fit: str = "Normal",
        position: tuple = (0.0, 0.0, 0.0)
    ) -> b3d.Part:
        """Subtracts standard ISO 4762/7380/10642 clearance hole with counterbore."""
        if screw_type == "countersunk":
            fastener = CounterSunkScrew(size=size, length=length)
            counter_sunk = True
        elif screw_type == "button_head":
            fastener = ButtonHeadScrew(size=size, length=length)
            counter_sunk = False
        elif screw_type == "hex_head":
            fastener = HexHeadScrew(size=size, length=length)
            counter_sunk = False
        else:
            fastener = SocketHeadCapScrew(size=size, length=length)
            counter_sunk = False

        with b3d.BuildPart() as p:
            b3d.add(base_part)
            with b3d.Locations(b3d.Location(position)):
                ClearanceHole(fastener=fastener, fit=fit, counter_sunk=counter_sunk)

        return p.part

    @staticmethod
    def add_heat_set_insert_pocket(
        base_part: b3d.Part,
        size: str = "M3",
        position: tuple = (0.0, 0.0, 0.0),
        depth_offset: float = 0.5
    ) -> b3d.Part:
        """Subtracts a standard Ruthex / CNC Kitchen heat-set brass insert pocket with 8° draft angle."""
        heat_set_dims = {
            "M2": {"top_dia": 3.4, "bot_dia": 3.1, "depth": 4.0},
            "M2.5": {"top_dia": 4.2, "bot_dia": 3.9, "depth": 5.7},
            "M3": {"top_dia": 4.2, "bot_dia": 3.9, "depth": 5.7},
            "M4": {"top_dia": 5.8, "bot_dia": 5.4, "depth": 8.1},
            "M5": {"top_dia": 7.0, "bot_dia": 6.6, "depth": 9.5},
            "M6": {"top_dia": 8.8, "bot_dia": 8.3, "depth": 12.7},
        }
        dims = heat_set_dims.get(size, heat_set_dims["M3"])

        with b3d.BuildPart() as p:
            b3d.add(base_part)
            with b3d.Locations(b3d.Location(position)):
                # Conical draft hole for clean heat staking
                b3d.Cone(
                    bottom_radius=dims["top_dia"] / 2.0,
                    top_radius=dims["bot_dia"] / 2.0,
                    height=dims["depth"] + depth_offset,
                    mode=b3d.Mode.SUBTRACT
                )

        return p.part

    @staticmethod
    def add_hex_nut_trap(
        base_part: b3d.Part,
        size: str = "M3",
        trap_type: str = "top",
        position: tuple = (0.0, 0.0, 0.0)
    ) -> b3d.Part:
        """Subtracts a captive hex nut pocket (DIN 934) for locking steel nuts into printed parts."""
        nut_dims = {
            "M2": {"width_across_flats": 4.0, "thickness": 1.6, "bolt_dia": 2.4},
            "M2.5": {"width_across_flats": 5.0, "thickness": 2.0, "bolt_dia": 2.9},
            "M3": {"width_across_flats": 5.5, "thickness": 2.4, "bolt_dia": 3.4},
            "M4": {"width_across_flats": 7.0, "thickness": 3.2, "bolt_dia": 4.5},
            "M5": {"width_across_flats": 8.0, "thickness": 4.0, "bolt_dia": 5.5},
            "M6": {"width_across_flats": 10.0, "thickness": 5.0, "bolt_dia": 6.6},
        }
        dims = nut_dims.get(size, nut_dims["M3"])
        flat_r = (dims["width_across_flats"] + 0.2) / (2.0 * math.cos(math.radians(30)))

        with b3d.BuildPart() as p:
            b3d.add(base_part)
            with b3d.Locations(b3d.Location(position)):
                # Bolt through-hole
                b3d.Cylinder(radius=dims["bolt_dia"] / 2.0, height=30.0, mode=b3d.Mode.SUBTRACT)
                # Hex socket
                with b3d.BuildSketch():
                    b3d.RegularPolygon(radius=flat_r, side_count=6)
                b3d.extrude(amount=dims["thickness"] + 0.3, mode=b3d.Mode.SUBTRACT)

        return p.part

    # -------------------------------------------------------------------------
    # 3. BEARINGS & ROTARY MOTION
    # -------------------------------------------------------------------------
    @staticmethod
    def add_bearing_pocket(
        base_part: b3d.Part,
        bearing_standard: str = "608",
        press_fit_clearance_mm: float = 0.15,
        shaft_clearance_mm: float = 1.0,
        position: tuple = (0.0, 0.0, 0.0)
    ) -> b3d.Part:
        """Subtracts a precision bearing cavity for standard radial bearings with through-shaft bore."""
        bearing_specs = {
            "608": {"od": 22.0, "width": 7.0, "id": 8.0},    # Standard skate/extruder
            "624": {"od": 13.0, "width": 5.0, "id": 4.0},
            "625": {"od": 16.0, "width": 5.0, "id": 5.0},    # V-wheel bearing
            "688": {"od": 16.0, "width": 5.0, "id": 8.0},
            "6000": {"od": 26.0, "width": 8.0, "id": 10.0},
            "6001": {"od": 28.0, "width": 8.0, "id": 12.0},
        }
        spec = bearing_specs.get(bearing_standard, bearing_specs["608"])
        bore_r = (spec["od"] + press_fit_clearance_mm) / 2.0
        depth = spec["width"] + 0.4

        with b3d.BuildPart() as p:
            b3d.add(base_part)
            with b3d.Locations(b3d.Location(position)):
                # Outer bearing pocket
                b3d.Cylinder(radius=bore_r, height=depth, mode=b3d.Mode.SUBTRACT)
                # Inner through-shaft clearance hole
                b3d.Cylinder(radius=(spec["id"] + shaft_clearance_mm) / 2.0, height=depth + 20.0, mode=b3d.Mode.SUBTRACT)

        return p.part

    # -------------------------------------------------------------------------
    # 4. MOTORS & POWER TRANSMISSION
    # -------------------------------------------------------------------------
    @staticmethod
    def add_nema_motor_mount(
        base_part: b3d.Part,
        nema_size: int = 17,
        slotted_holes: bool = False,
        slot_travel_mm: float = 6.0,
        position: tuple = (0.0, 0.0, 0.0)
    ) -> b3d.Part:
        """Cuts standard NEMA stepper motor pattern (NEMA 8, 11, 14, 17, 23, 34)."""
        nema_specs = {
            8: {"bolt_spacing": 16.0, "screw_size": "M2-0.4", "center_bore": 15.0},
            11: {"bolt_spacing": 23.0, "screw_size": "M2.5-0.45", "center_bore": 22.0},
            14: {"bolt_spacing": 26.0, "screw_size": "M3-0.5", "center_bore": 22.0},
            17: {"bolt_spacing": 31.0, "screw_size": "M3-0.5", "center_bore": 22.0},
            23: {"bolt_spacing": 47.1, "screw_size": "M5-0.8", "center_bore": 38.1},
            34: {"bolt_spacing": 69.6, "screw_size": "M6-1.0", "center_bore": 73.0},
        }
        spec = nema_specs.get(nema_size, nema_specs[17])
        half_s = spec["bolt_spacing"] / 2.0

        with b3d.BuildPart() as p:
            b3d.add(base_part)
            with b3d.Locations(b3d.Location(position)):
                # Center circular pilot bore
                b3d.Cylinder(radius=spec["center_bore"] / 2.0, height=25.0, mode=b3d.Mode.SUBTRACT)
                # 4-bolt clearance pattern
                bolt_coords = [
                    (-half_s, -half_s, 0),
                    (half_s, -half_s, 0),
                    (-half_s, half_s, 0),
                    (half_s, half_s, 0),
                ]
                for bx, by, bz in bolt_coords:
                    with b3d.Locations(b3d.Location((bx, by, bz))):
                        if slotted_holes:
                            with b3d.BuildSketch():
                                b3d.SlotOverall(slot_travel_mm + 3.4, 3.4)
                            b3d.extrude(amount=25.0, mode=b3d.Mode.SUBTRACT)
                        else:
                            ClearanceHole(fastener=SocketHeadCapScrew(size=spec["screw_size"], length=12))

        return p.part

    @staticmethod
    def build_involute_spur_gear(
        module: float = 1.0,
        teeth_count: int = 24,
        face_width: float = 8.0,
        bore_dia: float = 5.0,
        d_flat_depth: float = 0.5
    ) -> b3d.Part:
        """Constructs an exact mathematical involute spur gear with center shaft bore."""
        gear = SpurGear(
            module=module,
            tooth_count=teeth_count,
            pressure_angle=20.0,
            thickness=face_width
        )

        with b3d.BuildPart() as p:
            b3d.add(gear)
            # Subtract shaft bore
            if bore_dia > 0:
                with b3d.BuildSketch():
                    b3d.Circle(radius=bore_dia / 2.0)
                    if d_flat_depth > 0:
                        # D-shaft flat
                        b3d.Rectangle(bore_dia, d_flat_depth, mode=b3d.Mode.SUBTRACT)
                b3d.extrude(amount=face_width + 1.0, mode=b3d.Mode.SUBTRACT)

        return p.part

    # -------------------------------------------------------------------------
    # 5. DFM 3D PRINTING UTILITIES
    # -------------------------------------------------------------------------
    @staticmethod
    def add_teardrop_hole(
        base_part: b3d.Part,
        diameter: float = 8.0,
        length: float = 30.0,
        position: tuple = (0.0, 0.0, 0.0)
    ) -> b3d.Part:
        """
        Subtracts a horizontal hole with a 45-degree pointed teardrop top.
        Eliminates bridging droop and requires zero support structures!
        """
        r = diameter / 2.0
        with b3d.BuildPart() as p:
            b3d.add(base_part)
            with b3d.Locations(b3d.Location(position)):
                with b3d.BuildSketch(b3d.Plane.YZ):
                    # Lower half-circle + upper 45° triangle
                    b3d.Circle(radius=r)
                    b3d.Polygon([
                        (0, 0),
                        (r, 0),
                        (0, r * math.sqrt(2)),
                        (-r, 0)
                    ])
                b3d.extrude(amount=length, both=True, mode=b3d.Mode.SUBTRACT)

        return p.part

    # -------------------------------------------------------------------------
    # 6. GEOMETRIC PRIMITIVES & BASIC BLOCKS
    # -------------------------------------------------------------------------
    @staticmethod
    def build_box_primitive(
        length_x: float = 60.0,
        width_y: float = 40.0,
        height_z: float = 20.0,
        corner_radius: float = 0.0,
        chamfer_size: float = 0.0
    ) -> b3d.Part:
        """Constructs a basic rectangular solid block / cuboid with optional fillets and chamfers."""
        with b3d.BuildPart() as p:
            with b3d.BuildSketch():
                if corner_radius > 0:
                    b3d.RectangleRounded(length_x, width_y, radius=corner_radius)
                else:
                    b3d.Rectangle(length_x, width_y)
            b3d.extrude(amount=height_z)

            if chamfer_size > 0:
                top_edges = p.edges().filter_by(b3d.Axis.Z, reverse=True)
                if top_edges:
                    try:
                        b3d.chamfer(top_edges, length=chamfer_size)
                    except Exception:
                        pass
        return p.part

    @staticmethod
    def build_cylinder_primitive(
        diameter: float = 30.0,
        height_z: float = 40.0,
        chamfer_top: float = 0.0,
        fillet_top: float = 0.0
    ) -> b3d.Part:
        """Constructs a parametric solid cylinder, pin, or circular column."""
        with b3d.BuildPart() as p:
            b3d.Cylinder(radius=diameter / 2.0, height=height_z)
            if chamfer_top > 0:
                top_edges = p.edges().filter_by(b3d.Axis.Z, reverse=True)
                if top_edges:
                    try:
                        b3d.chamfer(top_edges, length=chamfer_top)
                    except Exception:
                        pass
            elif fillet_top > 0:
                top_edges = p.edges().filter_by(b3d.Axis.Z, reverse=True)
                if top_edges:
                    try:
                        b3d.fillet(top_edges, radius=fillet_top)
                    except Exception:
                        pass
        return p.part

    @staticmethod
    def build_tube_primitive(
        outer_dia: float = 30.0,
        inner_dia: float = 20.0,
        height_z: float = 40.0
    ) -> b3d.Part:
        """Constructs a hollow cylindrical tube, sleeve, or pipe."""
        with b3d.BuildPart() as p:
            b3d.Cylinder(radius=outer_dia / 2.0, height=height_z)
            b3d.Cylinder(radius=min(inner_dia / 2.0, (outer_dia / 2.0) - 0.4), height=height_z + 1.0, mode=b3d.Mode.SUBTRACT)
        return p.part

    @staticmethod
    def build_wedge_primitive(
        length_x: float = 50.0,
        width_y: float = 30.0,
        height_z: float = 25.0
    ) -> b3d.Part:
        """Constructs an incline triangular ramp / wedge block."""
        with b3d.BuildPart() as p:
            with b3d.BuildSketch(b3d.Plane.XZ):
                b3d.Polygon([(0, 0), (length_x, 0), (0, height_z)])
            b3d.extrude(amount=width_y, both=True)
        return p.part

    @staticmethod
    def build_cone_frustum_primitive(
        bottom_dia: float = 40.0,
        top_dia: float = 20.0,
        height_z: float = 30.0
    ) -> b3d.Part:
        """Constructs a conical frustum or tapered draft solid."""
        with b3d.BuildPart() as p:
            b3d.Cone(bottom_radius=bottom_dia / 2.0, top_radius=max(0.1, top_dia / 2.0), height=height_z)
        return p.part

    @staticmethod
    def build_polygon_prism(
        radius: float = 25.0,
        sides: int = 6,
        height_z: float = 20.0
    ) -> b3d.Part:
        """Constructs a regular polygonal prism (e.g. hex pillar or nut boss)."""
        with b3d.BuildPart() as p:
            with b3d.BuildSketch():
                b3d.RegularPolygon(radius=radius, side_count=max(3, sides))
            b3d.extrude(amount=height_z)
        return p.part

    @staticmethod
    def build_sphere_primitive(
        radius: float = 20.0,
        hemisphere: bool = False
    ) -> b3d.Part:
        """Constructs a mathematical sphere or flat-bottom hemisphere for FDM bed adhesion."""
        with b3d.BuildPart() as p:
            b3d.Sphere(radius=radius)
            if hemisphere:
                b3d.Box(radius * 4, radius * 4, radius * 2, mode=b3d.Mode.SUBTRACT, align=(b3d.Align.CENTER, b3d.Align.CENTER, b3d.Align.MAX))
        return p.part

    @staticmethod
    def build_torus_primitive(
        major_radius: float = 30.0,
        minor_radius: float = 8.0
    ) -> b3d.Part:
        """Constructs a torus donut ring with exact major and minor radii."""
        with b3d.BuildPart() as p:
            b3d.Torus(major_radius=major_radius, minor_radius=minor_radius)
        return p.part

    @staticmethod
    def build_capsule_primitive(
        radius: float = 12.0,
        length_z: float = 30.0
    ) -> b3d.Part:
        """Constructs a spherocylinder capsule with hemispherical rounded ends."""
        with b3d.BuildPart() as p:
            b3d.Cylinder(radius=radius, height=length_z)
            with b3d.Locations((0, 0, length_z / 2.0)):
                b3d.Sphere(radius=radius)
            with b3d.Locations((0, 0, -length_z / 2.0)):
                b3d.Sphere(radius=radius)
        return p.part

    @staticmethod
    def build_pyramid_primitive(
        base_radius: float = 25.0,
        height_z: float = 35.0,
        sides: int = 4
    ) -> b3d.Part:
        """Constructs a regular n-sided pyramid (tetrahedral, square, or polygonal)."""
        with b3d.BuildPart() as p:
            with b3d.BuildSketch(b3d.Plane.XY):
                b3d.RegularPolygon(radius=base_radius, side_count=max(3, sides))
            with b3d.BuildSketch(b3d.Plane.XY.offset(height_z)):
                b3d.RegularPolygon(radius=0.2, side_count=max(3, sides))
            b3d.loft()
        return p.part

    @staticmethod
    def build_frustum_pyramid_primitive(
        bottom_size: float = 40.0,
        top_size: float = 20.0,
        height_z: float = 30.0,
        sides: int = 4
    ) -> b3d.Part:
        """Constructs a truncated pyramid or obelisk with planar top face."""
        with b3d.BuildPart() as p:
            with b3d.BuildSketch(b3d.Plane.XY):
                b3d.RegularPolygon(radius=bottom_size / 2.0, side_count=max(3, sides))
            with b3d.BuildSketch(b3d.Plane.XY.offset(height_z)):
                b3d.RegularPolygon(radius=top_size / 2.0, side_count=max(3, sides))
            b3d.loft()
        return p.part

    @staticmethod
    def build_ellipsoid_primitive(
        radius_x: float = 25.0,
        radius_z: float = 35.0
    ) -> b3d.Part:
        """Constructs a revolved ellipsoid solid."""
        with b3d.BuildPart() as p:
            with b3d.BuildSketch(b3d.Plane.XZ):
                b3d.Ellipse(x_radius=radius_x, y_radius=radius_z)
                b3d.Rectangle(radius_x * 4, radius_z * 4, align=(b3d.Align.MAX, b3d.Align.CENTER), mode=b3d.Mode.SUBTRACT)
            b3d.revolve(axis=b3d.Axis.Z)
        return p.part

    @staticmethod
    def build_trapezoidal_prism(
        bottom_width: float = 50.0,
        top_width: float = 25.0,
        height_z: float = 30.0,
        depth_y: float = 35.0
    ) -> b3d.Part:
        """Constructs a symmetrical trapezoidal prism block."""
        with b3d.BuildPart() as p:
            half_bot = bottom_width / 2.0
            half_top = top_width / 2.0
            with b3d.BuildSketch(b3d.Plane.XZ):
                b3d.Polygon([(-half_bot, 0), (half_bot, 0), (half_top, height_z), (-half_top, height_z)])
            b3d.extrude(amount=depth_y, both=True)
        return p.part

    @staticmethod
    def build_slot_oval_prism(
        length_x: float = 60.0,
        width_y: float = 25.0,
        height_z: float = 15.0
    ) -> b3d.Part:
        """Constructs a stadium racetrack oval slotted prism."""
        with b3d.BuildPart() as p:
            with b3d.BuildSketch():
                b3d.SlotOverall(width=length_x, height=width_y)
            b3d.extrude(amount=height_z)
        return p.part

    @staticmethod
    def build_torus_elbow_pipe(
        bend_radius: float = 30.0,
        outer_dia: float = 18.0,
        inner_dia: float = 14.0,
        angle_deg: float = 90.0
    ) -> b3d.Part:
        """Constructs a circular curved elbow pipe conduit."""
        with b3d.BuildPart() as p:
            with b3d.BuildSketch(b3d.Plane.XZ.offset(bend_radius)):
                b3d.Circle(radius=outer_dia / 2.0)
                b3d.Circle(radius=inner_dia / 2.0, mode=b3d.Mode.SUBTRACT)
            b3d.revolve(axis=b3d.Axis.Z, revolution_arc=angle_deg)
        return p.part

    @staticmethod
    def build_paraboloid_dish_primitive(
        rim_radius: float = 35.0,
        height_z: float = 20.0,
        wall_thickness: float = 2.4
    ) -> b3d.Part:
        """Constructs a revolved parabolic reflector dish."""
        with b3d.BuildPart() as p:
            pts_outer = []
            pts_inner = []
            steps = 15
            for i in range(steps + 1):
                r = (i / steps) * rim_radius
                z = (r / rim_radius) ** 2 * height_z
                pts_outer.append((r, z))
                if i > 0 or wall_thickness > 0:
                    pts_inner.append((max(0.0, r - wall_thickness * 0.7), z + wall_thickness))
            
            with b3d.BuildSketch(b3d.Plane.XZ):
                with b3d.BuildLine():
                    b3d.Spline(pts_outer)
                    b3d.Line(pts_outer[-1], pts_inner[-1])
                    b3d.Spline(list(reversed(pts_inner)))
                    b3d.Line(pts_inner[0], pts_outer[0])
                b3d.make_face()
            b3d.revolve(axis=b3d.Axis.Z)
        return p.part

    @staticmethod
    def build_teardrop_primitive(
        diameter: float = 20.0,
        length_z: float = 40.0
    ) -> b3d.Part:
        """Constructs a self-supporting 45-degree apex teardrop cylinder for FDM printing."""
        r = diameter / 2.0
        with b3d.BuildPart() as p:
            b3d.Cylinder(radius=r, height=length_z)
            with b3d.BuildSketch(b3d.Plane.XY):
                b3d.Polygon([(0, -r), (0, r), (r * 1.414, 0)])
            b3d.extrude(amount=length_z, both=True)
        return p.part

    # -------------------------------------------------------------------------
    # 7. CURVES, EDGES & BEVELS
    # -------------------------------------------------------------------------
    @staticmethod
    def add_edge_chamfer(
        base_part: b3d.Part,
        chamfer_size: float = 1.5,
        target_edges: str = "top"
    ) -> b3d.Part:
        """Applies a 45-degree bevel / chamfer to targeted edges of the solid."""
        with b3d.BuildPart() as p:
            b3d.add(base_part)
            if target_edges == "vertical":
                edges = p.edges().filter_by(b3d.Axis.Z)
            elif target_edges == "all":
                edges = p.edges()
            else:  # top
                edges = p.edges().filter_by(b3d.Axis.Z, reverse=True)
            if edges:
                try:
                    b3d.chamfer(edges, length=chamfer_size)
                except Exception:
                    pass
        return p.part

    @staticmethod
    def add_edge_fillet(
        base_part: b3d.Part,
        radius: float = 2.0,
        target_edges: str = "top"
    ) -> b3d.Part:
        """Applies a tangential circular fillet curve to targeted edges."""
        with b3d.BuildPart() as p:
            b3d.add(base_part)
            if target_edges == "vertical":
                edges = p.edges().filter_by(b3d.Axis.Z)
            elif target_edges == "all":
                edges = p.edges()
            else:  # top
                edges = p.edges().filter_by(b3d.Axis.Z, reverse=True)
            if edges:
                try:
                    b3d.fillet(edges, radius=radius)
                except Exception:
                    pass
        return p.part

    @staticmethod
    def build_curved_rib(
        inner_radius: float = 25.0,
        thickness: float = 5.0,
        height_z: float = 15.0,
        arc_angle_deg: float = 90.0
    ) -> b3d.Part:
        """Constructs a curved arc reinforcement rib or sector wall."""
        r_out = inner_radius + thickness
        with b3d.BuildPart() as p:
            with b3d.BuildSketch():
                b3d.Circle(radius=r_out)
                b3d.Circle(radius=inner_radius, mode=b3d.Mode.SUBTRACT)
                if arc_angle_deg < 360.0:
                    with b3d.BuildSketch(mode=b3d.Mode.INTERSECT):
                        b3d.Rectangle(r_out * 2.5, r_out * 2.5, align=(b3d.Align.MIN, b3d.Align.MIN))
            b3d.extrude(amount=height_z)
        return p.part

    @staticmethod
    def build_tapered_loft(
        bottom_x: float = 60.0,
        bottom_y: float = 40.0,
        top_x: float = 40.0,
        top_y: float = 25.0,
        height_z: float = 30.0,
        corner_radius: float = 2.0
    ) -> b3d.Part:
        """Constructs a loft transition block bridging two dimensional rectangles."""
        with b3d.BuildPart() as p:
            with b3d.BuildSketch(b3d.Plane.XY):
                if corner_radius > 0:
                    b3d.RectangleRounded(bottom_x, bottom_y, radius=corner_radius)
                else:
                    b3d.Rectangle(bottom_x, bottom_y)
            with b3d.BuildSketch(b3d.Plane.XY.offset(height_z)):
                if corner_radius > 0:
                    b3d.RectangleRounded(top_x, top_y, radius=min(corner_radius, top_x / 3.0, top_y / 3.0))
                else:
                    b3d.Rectangle(top_x, top_y)
            b3d.loft()
        return p.part

    # -------------------------------------------------------------------------
    # 8. REPEATABLE PATTERNS & ARRAYS
    # -------------------------------------------------------------------------
    @staticmethod
    def add_linear_pattern_array(
        base_part: b3d.Part,
        count_x: int = 3,
        count_y: int = 2,
        pitch_x: float = 20.0,
        pitch_y: float = 20.0,
        feature_type: str = "hole",
        feature_dia: float = 4.0,
        feature_depth: float = 15.0,
        position: tuple = (0.0, 0.0, 0.0)
    ) -> b3d.Part:
        """Creates a 2D Cartesian grid pattern of repeated holes, counterbores, or pins."""
        with b3d.BuildPart() as p:
            b3d.add(base_part)
            with b3d.Locations(b3d.Location(position)):
                with b3d.GridLocations(x_spacing=pitch_x, y_spacing=pitch_y, x_count=count_x, y_count=count_y):
                    if feature_type == "boss":
                        b3d.Cylinder(radius=feature_dia / 2.0, height=feature_depth, mode=b3d.Mode.ADD)
                    else:
                        b3d.Cylinder(radius=feature_dia / 2.0, height=feature_depth + 10.0, mode=b3d.Mode.SUBTRACT)
        return p.part

    @staticmethod
    def add_polar_pattern_array(
        base_part: b3d.Part,
        count: int = 6,
        pitch_circle_dia: float = 40.0,
        feature_type: str = "hole",
        feature_dia: float = 4.0,
        feature_depth: float = 15.0,
        angular_range_deg: float = 360.0,
        position: tuple = (0.0, 0.0, 0.0)
    ) -> b3d.Part:
        """Creates a circular radial pattern of repeated features distributed around a PCD."""
        with b3d.BuildPart() as p:
            b3d.add(base_part)
            with b3d.Locations(b3d.Location(position)):
                with b3d.PolarLocations(radius=pitch_circle_dia / 2.0, count=count, angular_range=angular_range_deg):
                    if feature_type == "boss":
                        b3d.Cylinder(radius=feature_dia / 2.0, height=feature_depth, mode=b3d.Mode.ADD)
                    else:
                        b3d.Cylinder(radius=feature_dia / 2.0, height=feature_depth + 10.0, mode=b3d.Mode.SUBTRACT)
        return p.part

    @staticmethod
    def add_stiffener_rib_array(
        base_part: b3d.Part,
        rib_count: int = 4,
        rib_thickness: float = 2.4,
        rib_height: float = 10.0,
        spacing_mm: float = 15.0,
        length_mm: float = 60.0,
        orientation: str = "Y",
        position: tuple = (0.0, 0.0, 0.0)
    ) -> b3d.Part:
        """Creates an array of parallel structural reinforcement ribs."""
        with b3d.BuildPart() as p:
            b3d.add(base_part)
            with b3d.Locations(b3d.Location(position)):
                for i in range(rib_count):
                    offset = (i - (rib_count - 1) / 2.0) * spacing_mm
                    if orientation.upper() == "X":
                        with b3d.Locations((0, offset, rib_height / 2.0)):
                            b3d.Box(length_mm, rib_thickness, rib_height)
                    else:
                        with b3d.Locations((offset, 0, rib_height / 2.0)):
                            b3d.Box(rib_thickness, length_mm, rib_height)
        return p.part

    # -------------------------------------------------------------------------
    # 9. EXPORT
    # -------------------------------------------------------------------------
    @staticmethod
    def export_cad(part: b3d.Part, output_dir: Path, base_name: str) -> Dict[str, Path]:
        """Exports mathematical B-Rep STEP and watertight STL."""
        output_dir.mkdir(parents=True, exist_ok=True)
        step_path = output_dir / f"{base_name}.step"
        stl_path = output_dir / f"{base_name}.stl"

        b3d.export_step(part, str(step_path))
        b3d.export_stl(part, str(stl_path), tolerance=0.001, angular_tolerance=0.1)

        return {"step": step_path, "stl": stl_path}


# =============================================================================
# GENERATIVE CAD BUILDER (Continuous Sketches & Atomic 3D Operators)
# =============================================================================

class GenerativeCADBuilder:
    """Parametric B-Rep generator supporting continuous 2D/3D sketches and atomic operators."""

    @staticmethod
    def build_organic_bird(
        height_mm: float = 80.0,
        wingspan_mm: float = 70.0,
        has_base: bool = True
    ) -> b3d.Part:
        """Constructs an organic, continuous-loft bird sculpture with swept wings and flat base."""
        scale = max(0.2, height_mm / 80.0)
        half_w = (wingspan_mm / 2.0)
        with b3d.BuildPart() as p:
            # 1. Torso & Head: Multi-section continuous B-Spline Loft
            with b3d.BuildSketch(b3d.Plane.XY):
                b3d.Ellipse(x_radius=8.0 * scale, y_radius=12.0 * scale)
            with b3d.BuildSketch(b3d.Plane.XY.offset(20.0 * scale)):
                b3d.Ellipse(x_radius=16.0 * scale, y_radius=22.0 * scale)
            with b3d.BuildSketch(b3d.Plane.XY.offset(45.0 * scale)):
                b3d.Ellipse(x_radius=12.0 * scale, y_radius=16.0 * scale)
            with b3d.BuildSketch(b3d.Plane.XY.offset(65.0 * scale)):
                b3d.Circle(radius=10.0 * scale)
            with b3d.BuildSketch(b3d.Plane.XY.offset(78.0 * scale)):
                b3d.Circle(radius=2.0 * scale)
            b3d.loft()

            # 2. Swept Aerodynamic Wings
            with b3d.BuildSketch(b3d.Plane.XY.offset(35.0 * scale)):
                b3d.Polygon([
                    (0, -half_w),
                    (12.0 * scale, -half_w),
                    (20.0 * scale, 0),
                    (12.0 * scale, half_w),
                    (0, half_w),
                    (-8.0 * scale, 0)
                ])
            b3d.extrude(amount=3.0 * scale, both=True)

            # 3. Beak (Revolved conical profile)
            with b3d.Locations((0, 8.0 * scale, 68.0 * scale)):
                with b3d.BuildSketch(b3d.Plane.XZ):
                    b3d.Polygon([(0, 0), (12.0 * scale, 0), (0, 3.0 * scale)])
                b3d.revolve(axis=b3d.Axis.X)

            # 4. Integrated Bed-Adhesion Flat Plinth (Guarantees adhesion on textured PEI)
            if has_base:
                with b3d.BuildSketch(b3d.Plane.XY):
                    b3d.Circle(radius=18.0 * scale)
                b3d.extrude(amount=3.0 * scale)

        return p.part

    @staticmethod
    def build_revolved_vessel(
        height_mm: float = 80.0,
        max_radius: float = 30.0,
        neck_radius: float = 12.0,
        wall_thickness: float = 2.4
    ) -> b3d.Part:
        """Constructs an organic curved vase or vessel via rotational silhouette sweep."""
        h = max(20.0, height_mm)
        r_max = max(10.0, max_radius)
        r_neck = max(5.0, neck_radius)
        t = max(1.2, wall_thickness)

        with b3d.BuildPart() as p:
            with b3d.BuildSketch(b3d.Plane.XZ):
                with b3d.BuildLine():
                    # Outer curve
                    b3d.Spline([
                        (r_max * 0.6, 0),
                        (r_max, h * 0.35),
                        (r_neck, h * 0.75),
                        (r_neck * 1.2, h)
                    ])
                    # Top lip
                    b3d.Line((r_neck * 1.2, h), (r_neck * 1.2 - t, h))
                    # Inner hollow curve
                    b3d.Spline([
                        (r_neck * 1.2 - t, h),
                        (r_neck - t, h * 0.75),
                        (r_max - t, h * 0.35),
                        (r_max * 0.6 - t, t)
                    ])
                    # Bottom floor
                    b3d.Line((r_max * 0.6 - t, t), (0, t))
                    b3d.Line((0, t), (0, 0))
                    b3d.Line((0, 0), (r_max * 0.6, 0))
                b3d.make_face()
            b3d.revolve(axis=b3d.Axis.Z)

        return p.part

    @staticmethod
    @staticmethod
    def build_rose_flower(
        bloom_diameter: float = 70.0,
        height_mm: float = 45.0,
        has_base: bool = True
    ) -> b3d.Part:
        """Constructs an authentic organic blooming rose flower with cupped petals in Fibonacci spiral and flat calyx."""
        scale = bloom_diameter / 65.0
        h_scale = height_mm / 42.0

        parts = []

        # 1. Base pedestal & calyx for 3D print bed adhesion
        with b3d.BuildPart() as pedestal:
            with b3d.BuildSketch(b3d.Plane.XY):
                b3d.Circle(radius=12.0 * scale)
            b3d.extrude(amount=3.0)

            with b3d.BuildSketch(b3d.Plane.XY.offset(3.0)):
                b3d.Circle(radius=12.0 * scale)
            with b3d.BuildSketch(b3d.Plane.XY.offset(10.0 * h_scale)):
                b3d.Circle(radius=7.0 * scale)
            b3d.loft()
        parts.append(pedestal.part)

        # 2. Central bud core (ensures solid interior, no hollow trap)
        with b3d.BuildPart() as core:
            with b3d.BuildSketch(b3d.Plane.XY.offset(8.0 * h_scale)):
                b3d.Circle(radius=5.5 * scale)
            with b3d.BuildSketch(b3d.Plane.XY.offset(36.0 * h_scale)):
                b3d.Circle(radius=1.8 * scale)
            b3d.loft()
        parts.append(core.part)

        # Helper: build cupped spoon petal via compound-curved cross-section loft
        def build_cupped_petal(w_base, w_mid, w_tip, cup_mid, cup_tip, h_petal, thick=1.4):
            sections = [
                (0.0, w_base, 0.0, thick),
                (h_petal * 0.55, w_mid, cup_mid, thick * 1.1),
                (h_petal, w_tip, cup_tip, thick * 0.85)
            ]
            with b3d.BuildPart() as p:
                for z, w, cup, t in sections:
                    with b3d.BuildSketch(b3d.Plane.XY.offset(z)):
                        p1 = (-w / 2.0, 0.0)
                        p2 = (0.0, cup)
                        p3 = (w / 2.0, 0.0)

                        p1_o = (-w / 2.0, t)
                        p2_o = (0.0, cup + t)
                        p3_o = (w / 2.0, t)

                        with b3d.BuildLine():
                            b3d.Spline([p1, p2, p3])
                            b3d.Line(p3, p3_o)
                            b3d.Spline([p3_o, p2_o, p1_o])
                            b3d.Line(p1_o, p1)
                        b3d.make_face()
                b3d.loft()
            return p.part

        # Whorl 1: Inner tight bud petals (4 petals)
        for i in range(4):
            ang = i * (360.0 / 4) + 10.0
            pet = build_cupped_petal(5.0 * scale, 13.0 * scale, 9.0 * scale, 3.0 * scale, 1.2 * scale, 28.0 * h_scale, thick=1.4)
            placed = pet.rotate(b3d.Axis.X, -6.0).translate((0, 3.5 * scale, 9.0 * h_scale)).rotate(b3d.Axis.Z, ang)
            parts.append(placed)

        # Whorl 2: Mid bloom cupped petals (6 petals)
        for i in range(6):
            ang = i * (360.0 / 6) + 35.0
            pet = build_cupped_petal(7.0 * scale, 20.0 * scale, 16.0 * scale, 5.5 * scale, 3.0 * scale, 25.0 * h_scale, thick=1.5)
            placed = pet.rotate(b3d.Axis.X, 18.0).translate((0, 8.0 * scale, 7.5 * h_scale)).rotate(b3d.Axis.Z, ang)
            parts.append(placed)

        # Whorl 3: Outer blooming petals (7 petals)
        for i in range(7):
            ang = i * (360.0 / 7) + 15.0
            pet = build_cupped_petal(9.0 * scale, 28.0 * scale, 22.0 * scale, 7.5 * scale, 2.0 * scale, 23.0 * h_scale, thick=1.6)
            placed = pet.rotate(b3d.Axis.X, 36.0).translate((0, 14.0 * scale, 6.0 * h_scale)).rotate(b3d.Axis.Z, ang)
            parts.append(placed)

        # Whorl 4: Outermost flaring petals (6 petals)
        for i in range(6):
            ang = i * (360.0 / 6) + 48.0
            pet = build_cupped_petal(11.0 * scale, 32.0 * scale, 24.0 * scale, 8.0 * scale, 0.5 * scale, 19.0 * h_scale, thick=1.6)
            placed = pet.rotate(b3d.Axis.X, 52.0).translate((0, 18.0 * scale, 5.0 * h_scale)).rotate(b3d.Axis.Z, ang)
            parts.append(placed)

        # Combine all organic components into a unified B-Rep compound
        return b3d.Compound(children=parts)

    @staticmethod
    def build_organic_dog(
        height_mm: float = 75.0,
        has_base: bool = True
    ) -> b3d.Compound:
        """Constructs an organic, continuous-loft canine sculpture with natural anatomical curvature."""
        scale = max(0.2, height_mm / 96.0)

        def _norm(v):
            length = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
            return (v[0] / length, v[1] / length, v[2] / length) if length > 0 else (0, 0, 1)

        def _dot(a, b):
            return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]

        def _make_loft(stations, ruled=False):
            with b3d.BuildPart() as bp:
                for origin, x_dir, z_dir, rx, ry in stations:
                    plane = b3d.Plane(origin=origin, x_dir=x_dir, z_dir=z_dir)
                    with b3d.BuildSketch(plane):
                        b3d.Ellipse(rx, ry)
                b3d.loft(ruled=ruled)
            return bp.part

        def _xz_stations(specs):
            stations = []
            for x, z, tx, tz, wy, hz in specs:
                z_dir = _norm((tx, 0.0, tz))
                stations.append(((x * scale, 0.0, z * scale), (0.0, 1.0, 0.0), z_dir, wy * scale, hz * scale))
            return stations

        def _horiz_stations(specs):
            stations = []
            for x, y, z, rx_x, ry_y in specs:
                stations.append(((x * scale, y * scale, z * scale), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0), rx_x * scale, ry_y * scale))
            return stations

        parts = []

        # 1. Torso: anatomical canine spine, deep chest, withers, tucked flank
        parts.append(_make_loft(_xz_stations([
            (-33.0, 45.6, 1.0, 0.0, 1.4, 1.4),
            (-32.0, 45.8, 1.0, 0.0, 4.4, 3.8),
            (-29.5, 46.5, 1.0, 0.0, 8.2, 6.5),
            (-25.0, 47.4, 1.0, 0.0, 11.0, 7.9),
            (-18.5, 48.0, 1.0, 0.0, 11.6, 8.4),
            (-10.0, 48.0, 1.0, 0.0, 9.4, 8.0),
            (-1.0, 46.6, 1.0, 0.0, 11.0, 9.6),
            (8.5, 44.8, 1.0, 0.0, 12.6, 12.0),
            (17.5, 45.0, 1.0, 0.0, 13.0, 12.8),
            (25.0, 44.8, 1.0, 0.0, 10.6, 10.4),
            (29.5, 44.4, 1.0, 0.0, 7.0, 6.8),
            (31.6, 44.1, 1.0, 0.0, 3.6, 3.5),
            (32.5, 44.0, 1.0, 0.0, 1.3, 1.3),
        ])))

        # 2. Muscular Arched Neck
        parts.append(_make_loft(_xz_stations([
            (19.5, 47.5, 0.50, 0.866, 10.2, 11.0),
            (23.5, 53.5, 0.47, 0.883, 9.4, 10.2),
            (27.8, 61.5, 0.42, 0.908, 8.1, 8.8),
            (31.2, 69.2, 0.35, 0.937, 7.3, 7.8),
            (33.5, 75.5, 0.30, 0.954, 6.6, 7.0),
        ])))

        # 3. Sculpted Head with Occiput, Stop, and Muzzle
        tilt_x = math.cos(math.radians(-5.0))
        tilt_z = math.sin(math.radians(-5.0))
        parts.append(_make_loft(_xz_stations([
            (25.0, 79.0, tilt_x, tilt_z, 1.8, 1.8),
            (26.5, 78.8, tilt_x, tilt_z, 5.4, 5.1),
            (29.5, 78.4, tilt_x, tilt_z, 8.4, 7.9),
            (34.5, 78.0, tilt_x, tilt_z, 9.4, 8.5),
            (38.8, 77.6, tilt_x, tilt_z, 8.6, 8.0),
            (42.5, 75.3, tilt_x, tilt_z, 6.3, 5.6),
            (47.5, 74.7, tilt_x, tilt_z, 5.2, 4.8),
            (52.5, 74.3, tilt_x, tilt_z, 4.3, 4.1),
            (54.8, 74.3, tilt_x, tilt_z, 2.7, 2.6),
            (55.7, 74.4, tilt_x, tilt_z, 1.2, 1.2),
        ])))

        # 4. Nose Pad
        parts.append(_make_loft(_xz_stations([
            (52.8, 75.8, 1.0, 0.0, 2.2, 1.8),
            (54.8, 76.0, 1.0, 0.0, 2.7, 2.1),
            (56.0, 75.9, 1.0, 0.0, 2.1, 1.7),
            (56.6, 75.8, 1.0, 0.0, 0.9, 0.8),
        ])))

        # 5. Tail: sweeping curve
        parts.append(_make_loft(_xz_stations([
            (-26.5, 49.5, -0.74, 0.67, 3.8, 4.0),
            (-31.5, 53.5, -0.70, 0.71, 3.5, 3.7),
            (-36.2, 58.2, -0.60, 0.80, 3.0, 3.2),
            (-40.0, 63.4, -0.47, 0.88, 2.5, 2.7),
            (-42.8, 68.5, -0.34, 0.94, 1.9, 2.0),
            (-44.4, 72.5, -0.24, 0.97, 1.2, 1.3),
            (-44.8, 74.0, -0.20, 0.98, 0.6, 0.6),
        ])))

        # 6. Ears
        for side in (1.0, -1.0):
            z_dir = _norm((0.14, 0.24 * side, 0.96))
            hint_x = (-0.35, 0.94 * side, 0.0)
            proj = _dot(hint_x, z_dir)
            x_dir = _norm((hint_x[0] - z_dir[0] * proj, hint_x[1] - z_dir[1] * proj, hint_x[2] - z_dir[2] * proj))
            specs = [
                ((32.0 * scale, 4.8 * side * scale, 81.2 * scale), 3.8 * scale, 2.6 * scale),
                ((32.6 * scale, 6.0 * side * scale, 85.0 * scale), 4.2 * scale, 2.4 * scale),
                ((33.4 * scale, 7.4 * side * scale, 89.8 * scale), 3.3 * scale, 1.9 * scale),
                ((34.1 * scale, 8.5 * side * scale, 94.0 * scale), 2.0 * scale, 1.4 * scale),
                ((34.5 * scale, 9.0 * side * scale, 96.4 * scale), 0.8 * scale, 0.7 * scale),
            ]
            ear_stations = [(origin, x_dir, z_dir, rx, ry) for origin, rx, ry in specs]
            parts.append(_make_loft(ear_stations))

        # 7. Forelegs
        for side in (1.0, -1.0):
            parts.append(_make_loft(_horiz_stations([
                (19.5, 7.5 * side, 51.0, 6.2, 4.8),
                (23.0, 9.8 * side, 42.5, 6.2, 5.2),
                (19.5, 10.5 * side, 32.5, 5.0, 4.4),
                (20.8, 10.5 * side, 21.5, 4.3, 3.8),
                (21.8, 10.5 * side, 12.0, 3.8, 3.4),
                (23.5, 10.5 * side, 5.0, 4.0, 3.5),
                (24.0, 10.5 * side, 1.8, 4.0, 3.5),
            ])))

        # 8. Hind Legs with Angulated Hocks
        for side in (1.0, -1.0):
            parts.append(_make_loft(_horiz_stations([
                (-21.0, 6.8 * side, 51.0, 7.2, 5.0),
                (-19.5, 9.8 * side, 42.5, 8.0, 5.8),
                (-16.5, 10.8 * side, 33.5, 5.8, 4.6),
                (-21.5, 11.0 * side, 25.5, 4.8, 3.9),
                (-26.5, 11.0 * side, 17.5, 4.2, 3.4),
                (-26.0, 11.0 * side, 11.0, 3.8, 3.2),
                (-25.2, 11.0 * side, 5.0, 4.0, 3.4),
                (-24.8, 11.0 * side, 1.8, 4.0, 3.4),
            ])))

        # 9. Plinth Base
        if has_base:
            parts.append(_make_loft(
                _horiz_stations([
                    (0.0, 0.0, 0.0, 52.0, 26.0),
                    (0.0, 0.0, 4.0, 50.5, 24.5),
                ]),
                ruled=True,
            ))

        return b3d.Compound(children=parts)

    @staticmethod
    def _vec_norm(v):
        length = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
        if length < 1e-9:
            return (0.0, 0.0, 1.0)
        return (v[0] / length, v[1] / length, v[2] / length)

    @classmethod
    def _make_profile_plane(cls, prof, mirror_y: bool = False) -> b3d.Plane:
        """Constructs an explicit 3D build123d Plane from origin/normal/x_dir or legacy plane/offset_mm."""
        if getattr(prof, "origin", None) is not None and len(prof.origin) == 3:
            ox, oy, oz = float(prof.origin[0]), float(prof.origin[1]), float(prof.origin[2])
            if mirror_y:
                oy = -oy

            raw_n = getattr(prof, "normal", None)
            if raw_n and len(raw_n) == 3:
                nx, ny, nz = float(raw_n[0]), float(raw_n[1]), float(raw_n[2])
                if mirror_y:
                    ny = -ny
                z_dir = cls._vec_norm((nx, ny, nz))
            else:
                z_dir = (0.0, 0.0, 1.0)

            raw_x = getattr(prof, "x_dir", None)
            if raw_x and len(raw_x) == 3:
                hx, hy, hz = float(raw_x[0]), float(raw_x[1]), float(raw_x[2])
                if mirror_y:
                    hy = -hy
                hint_x = (hx, hy, hz)
            else:
                # Choose deterministic orthogonal reference axis aligned with standard CAD planes
                if abs(z_dir[2]) > 0.9:
                    hint_x = (1.0, 0.0, 0.0)
                else:
                    hint_x = (0.0, 1.0, 0.0)

            dot = hint_x[0] * z_dir[0] + hint_x[1] * z_dir[1] + hint_x[2] * z_dir[2]
            px = hint_x[0] - z_dir[0] * dot
            py = hint_x[1] - z_dir[1] * dot
            pz = hint_x[2] - z_dir[2] * dot
            if math.sqrt(px * px + py * py + pz * pz) < 1e-6:
                alt = (1.0, 0.0, 0.0) if abs(z_dir[0]) < 0.9 else (0.0, 1.0, 0.0)
                dot2 = alt[0] * z_dir[0] + alt[1] * z_dir[1] + alt[2] * z_dir[2]
                px = alt[0] - z_dir[0] * dot2
                py = alt[1] - z_dir[1] * dot2
                pz = alt[2] - z_dir[2] * dot2
            x_dir = cls._vec_norm((px, py, pz))
            return b3d.Plane(origin=(ox, oy, oz), x_dir=x_dir, z_dir=z_dir)

        plane_obj = getattr(b3d.Plane, prof.plane).offset(prof.offset_mm)
        if mirror_y and prof.plane == "XZ":
            plane_obj = getattr(b3d.Plane, prof.plane).offset(-prof.offset_mm)
        return plane_obj

    @staticmethod
    def _apply_feature_transform(solid, transform, mirror_y: bool = False):
        """Applies optional Euler rotations and translation_mm to a compiled feature solid."""
        if solid is None or transform is None:
            return solid
        rx, ry, rz = (float(x) for x in transform.rotation_deg)
        tx, ty, tz = (float(x) for x in transform.translation_mm)
        if mirror_y:
            ty = -ty
            rx = -rx
            rz = -rz
        res = solid
        if abs(rx) > 1e-6:
            res = res.rotate(b3d.Axis.X, rx)
        if abs(ry) > 1e-6:
            res = res.rotate(b3d.Axis.Y, ry)
        if abs(rz) > 1e-6:
            res = res.rotate(b3d.Axis.Z, rz)
        if abs(tx) > 1e-6 or abs(ty) > 1e-6 or abs(tz) > 1e-6:
            res = res.translate((tx, ty, tz))
        return res

    @classmethod
    def _build_single_feature(cls, feat, current_part, mirror_y: bool = False):
        """Compiles one GenerativeFeature (optionally Y-mirrored) into a build123d solid."""
        op = feat.operation

        if op == "ORGANIC_SHAPE":
            otype = feat.organic_type or "bird_figurine"
            params = feat.organic_parameters
            if otype == "rose_flower":
                feat_part = cls.build_rose_flower(
                    bloom_diameter=params.get("bloom_diameter", 70.0),
                    height_mm=params.get("height_mm", 45.0),
                    has_base=params.get("has_base", True)
                )
            elif otype == "revolved_vessel":
                feat_part = cls.build_revolved_vessel(
                    height_mm=params.get("height_mm", 80.0),
                    max_radius=params.get("max_radius", 30.0),
                    neck_radius=params.get("neck_radius", 12.0),
                    wall_thickness=params.get("wall_thickness", 2.4)
                )
            elif otype in ["organic_dog", "standing_dog", "dog_figurine", "dog"]:
                feat_part = cls.build_organic_dog(
                    height_mm=params.get("height_mm", 75.0),
                    has_base=params.get("has_base", True)
                )
            else:
                feat_part = cls.build_organic_bird(
                    height_mm=params.get("height_mm", 80.0),
                    wingspan_mm=params.get("wingspan_mm", 70.0),
                    has_base=params.get("has_base", True)
                )
            return cls._apply_feature_transform(feat_part, feat.transform, mirror_y=mirror_y)

        if op == "LOFT":
            if len(feat.profiles) < 2:
                return None

            def _run_loft(use_ruled: bool):
                prof_bbs = []
                with b3d.BuildPart() as lp:
                    for prof in feat.profiles:
                        plane_obj = cls._make_profile_plane(prof, mirror_y=mirror_y)
                        with b3d.BuildSketch(plane_obj) as sk:
                            cls._create_profile_shape(prof)
                        try:
                            prof_bbs.append(sk.sketch.bounding_box())
                        except Exception:
                            pass
                    b3d.loft(ruled=use_ruled)
                    f_rad = float(getattr(feat, "fillet_mm", 0.0) or 0.0)
                    if f_rad > 0.05:
                        try:
                            b3d.fillet(lp.edges(), radius=f_rad)
                        except Exception:
                            try:
                                b3d.fillet(lp.edges(), radius=f_rad * 0.5)
                            except Exception:
                                pass
                return lp.part, prof_bbs

            want_ruled = bool(getattr(feat, "ruled", False))
            loft_part, prof_bbs = _run_loft(want_ruled)

            # Detect OpenCASCADE B-spline loft Runge overshoot / self-intersection ringing
            # (occurs when ruled=False interpolates tightly-spaced or sharply-bent profiles)
            if not want_ruled and loft_part is not None and prof_bbs:
                try:
                    p_min_x = min(float(b.min.X) for b in prof_bbs)
                    p_max_x = max(float(b.max.X) for b in prof_bbs)
                    p_min_y = min(float(b.min.Y) for b in prof_bbs)
                    p_max_y = max(float(b.max.Y) for b in prof_bbs)
                    p_min_z = min(float(b.min.Z) for b in prof_bbs)
                    p_max_z = max(float(b.max.Z) for b in prof_bbs)

                    sbb = loft_part.bounding_box()
                    over_x = max(p_min_x - float(sbb.min.X), float(sbb.max.X) - p_max_x, 0.0)
                    over_y = max(p_min_y - float(sbb.min.Y), float(sbb.max.Y) - p_max_y, 0.0)
                    over_z = max(p_min_z - float(sbb.min.Z), float(sbb.max.Z) - p_max_z, 0.0)

                    tol_x = max(3.5, 0.25 * (p_max_x - p_min_x))
                    tol_y = max(3.5, 0.25 * (p_max_y - p_min_y))
                    tol_z = max(3.5, 0.25 * (p_max_z - p_min_z))
                    vol_bad = float(getattr(loft_part, "volume", 0.0) or 0.0) <= 1e-4

                    if vol_bad or over_x > tol_x or over_y > tol_y or over_z > tol_z:
                        ruled_part, _ = _run_loft(True)
                        if ruled_part is not None and float(getattr(ruled_part, "volume", 0.0) or 0.0) > 1e-4:
                            loft_part = ruled_part
                except Exception:
                    pass

            return cls._apply_feature_transform(loft_part, feat.transform, mirror_y=mirror_y)

        if op == "REVOLVE":
            prof = feat.profiles[0] if feat.profiles else None
            if not prof:
                return None
            axis_dir_map = {"X": (1.0, 0.0, 0.0), "Y": (0.0, 1.0, 0.0), "Z": (0.0, 0.0, 1.0)}
            axis_dir = axis_dir_map.get(feat.revolve_axis, (0.0, 0.0, 1.0))
            if getattr(prof, "origin", None) is not None and len(prof.origin) == 3:
                ox, oy, oz = float(prof.origin[0]), float(prof.origin[1]), float(prof.origin[2])
                if mirror_y:
                    oy = -oy
                axis_obj = b3d.Axis((ox, oy, oz), axis_dir)
            else:
                axis_obj = getattr(b3d.Axis, feat.revolve_axis)
            with b3d.BuildPart() as p:
                plane_obj = cls._make_profile_plane(prof, mirror_y=mirror_y)
                with b3d.BuildSketch(plane_obj):
                    cls._create_profile_shape(prof)
                b3d.revolve(axis=axis_obj, revolution_arc=feat.revolve_angle_deg)
            return cls._apply_feature_transform(p.part, feat.transform, mirror_y=mirror_y)

        if op == "EXTRUDE":
            prof = feat.profiles[0] if feat.profiles else None
            if not prof:
                return None
            with b3d.BuildPart() as p:
                plane_obj = cls._make_profile_plane(prof, mirror_y=mirror_y)
                with b3d.BuildSketch(plane_obj):
                    cls._create_profile_shape(prof)
                b3d.extrude(amount=feat.extrude_depth, both=feat.extrude_both)
                f_rad = float(getattr(feat, "fillet_mm", 0.0) or 0.0)
                if f_rad > 0.05:
                    try:
                        b3d.fillet(p.edges(), radius=f_rad)
                    except Exception:
                        try:
                            b3d.fillet(p.edges(), radius=f_rad * 0.5)
                        except Exception:
                            pass
            return cls._apply_feature_transform(p.part, feat.transform, mirror_y=mirror_y)

        if op == "SWEEP":
            prof = feat.profiles[0] if feat.profiles else None
            if not prof or len(feat.path_points) < 2:
                return None
            pts = [
                (pt[0], -pt[1] if mirror_y else pt[1], pt[2])
                for pt in feat.path_points
            ]
            with b3d.BuildPart() as p:
                with b3d.BuildLine() as path:
                    b3d.Spline(pts)
                plane_obj = cls._make_profile_plane(prof, mirror_y=mirror_y)
                with b3d.BuildSketch(plane_obj):
                    cls._create_profile_shape(prof)
                b3d.sweep(path=path.line)
            return cls._apply_feature_transform(p.part, feat.transform, mirror_y=mirror_y)

        if op == "PLANE_CUT":
            if current_part is not None:
                cut_plane = getattr(feat, "cut_plane", "XY") or "XY"
                cut_off = float(getattr(feat, "cut_offset", 0.0))
                with b3d.BuildPart() as p:
                    b3d.add(current_part)
                    if cut_plane == "XZ":
                        with b3d.Locations((0, cut_off - 150.0, 0)):
                            b3d.Box(400, 300, 400, mode=b3d.Mode.SUBTRACT)
                    elif cut_plane == "YZ":
                        with b3d.Locations((cut_off - 150.0, 0, 0)):
                            b3d.Box(300, 400, 400, mode=b3d.Mode.SUBTRACT)
                    else:
                        with b3d.Locations((0, 0, cut_off - 150.0)):
                            b3d.Box(400, 400, 300, mode=b3d.Mode.SUBTRACT)
                return p.part
            return None

        return None

    @classmethod
    def build_generative_plan_with_report(cls, plan):
        """Compiles a GenerativeCADPlan and returns (part, build_report) with per-feature diagnostics."""
        plan_t0 = time.monotonic()
        part = None
        extra_solids = []  # Only individual solids whose UNION failed even after jitter retry
        feature_bboxes = []  # list of (label, boolean, bbox)
        boolean_collapse_features = []
        severing_cuts = []
        empty_cuts = []
        skipped_features = []
        exposed_junction_shelves = []
        feature_trace = []

        def _solid_count(shape) -> int:
            if shape is None:
                return 0
            try:
                return len(shape.solids())
            except Exception:
                return 1

        def _total_volume(main_part, extras) -> float:
            total = float(getattr(main_part, "volume", 0.0) or 0.0) if main_part is not None else 0.0
            for ex in extras:
                try:
                    total += float(getattr(ex, "volume", 0.0) or 0.0)
                except Exception:
                    pass
            return total

        def _total_solids(main_part, extras) -> int:
            return _solid_count(main_part) + sum(_solid_count(ex) for ex in extras)

        def _bbox_dict(shape) -> Optional[Dict[str, float]]:
            try:
                bb = shape.bounding_box()
                return {
                    "min_x": round(float(bb.min.X), 1),
                    "max_x": round(float(bb.max.X), 1),
                    "min_y": round(float(bb.min.Y), 1),
                    "max_y": round(float(bb.max.Y), 1),
                    "min_z": round(float(bb.min.Z), 1),
                    "max_z": round(float(bb.max.Z), 1),
                }
            except Exception:
                return None

        def _bb_intersects(a_bb, b_bb, tol: float = 0.2) -> bool:
            return not (
                a_bb.max.X < b_bb.min.X - tol or a_bb.min.X > b_bb.max.X + tol
                or a_bb.max.Y < b_bb.min.Y - tol or a_bb.min.Y > b_bb.max.Y + tol
                or a_bb.max.Z < b_bb.min.Z - tol or a_bb.min.Z > b_bb.max.Z + tol
            )

        def _sanitize_solid(solid):
            """Ensures positive-volume valid orientation; fixes inverted shells if possible."""
            if solid is None:
                return None
            try:
                vol = float(getattr(solid, "volume", 0.0) or 0.0)
                if vol < 0.0 and hasattr(solid, "fix"):
                    fixed = solid.fix()
                    if fixed is not None and float(getattr(fixed, "volume", 0.0) or 0.0) > 0.0:
                        return fixed
                return solid
            except Exception:
                return solid

        def _apply_plane_cut_to_shape(shape, feat):
            if shape is None:
                return None
            return cls._build_single_feature(feat, shape, mirror_y=False)

        for feat in plan.features:
            if feat.operation == "PLANE_CUT":
                feat_t0 = time.monotonic()
                prev_vol = _total_volume(part, extra_solids)
                if part is not None:
                    part = _apply_plane_cut_to_shape(part, feat)
                new_extras = []
                for ex in extra_solids:
                    try:
                        cut_ex = _apply_plane_cut_to_shape(ex, feat)
                        if cut_ex is not None and float(getattr(cut_ex, "volume", 0.0) or 0.0) > 1e-3:
                            new_extras.append(cut_ex)
                    except Exception:
                        new_extras.append(ex)
                extra_solids = new_extras
                new_vol = _total_volume(part, extra_solids)
                feature_trace.append({
                    "feature_id": feat.feature_id,
                    "operation": feat.operation,
                    "boolean": feat.boolean,
                    "mirrored": False,
                    "profiles_count": 0,
                    "elapsed_ms": round((time.monotonic() - feat_t0) * 1000.0, 1),
                    "status": "ok",
                    "note": f"cut_plane={getattr(feat, 'cut_plane', 'XY')} offset={getattr(feat, 'cut_offset', 0.0)}",
                    "bbox_mm": _bbox_dict(part),
                    "volume_before_mm3": round(prev_vol, 1),
                    "volume_after_mm3": round(new_vol, 1),
                    "volume_delta_mm3": round(new_vol - prev_vol, 1),
                    "solids_after": _total_solids(part, extra_solids),
                })
                continue

            # Build unmirrored solid ONCE; produce Y-mirror via exact OCCT solid reflection across Plane.XZ
            # (Prevents left-handed profile-plane twist & negative-volume inside-out mirrored lofts!)
            unmirrored_solid = _sanitize_solid(cls._build_single_feature(feat, part, mirror_y=False))
            mirror_passes = [False, True] if getattr(feat, "mirror_y", False) else [False]
            for is_mirrored in mirror_passes:
                feat_t0 = time.monotonic()
                label = f"{feat.feature_id}_mirror" if is_mirrored else feat.feature_id
                prev_vol = _total_volume(part, extra_solids)
                status = "ok"
                note = ""

                if is_mirrored:
                    if unmirrored_solid is None:
                        feat_part = None
                    else:
                        try:
                            feat_part = _sanitize_solid(b3d.mirror(unmirrored_solid, about=b3d.Plane.XZ))
                        except Exception:
                            feat_part = _sanitize_solid(cls._build_single_feature(feat, part, mirror_y=True))
                else:
                    feat_part = unmirrored_solid

                if feat_part is None:
                    skipped_features.append(label)
                    feature_trace.append({
                        "feature_id": label,
                        "operation": feat.operation,
                        "boolean": feat.boolean,
                        "mirrored": is_mirrored,
                        "profiles_count": len(getattr(feat, "profiles", []) or []),
                        "elapsed_ms": round((time.monotonic() - feat_t0) * 1000.0, 1),
                        "status": "skipped",
                        "note": "Returned None (insufficient profiles/path or unsupported op).",
                        "bbox_mm": None,
                        "volume_before_mm3": round(prev_vol, 1),
                        "volume_after_mm3": round(prev_vol, 1),
                        "volume_delta_mm3": 0.0,
                        "solids_after": _total_solids(part, extra_solids),
                    })
                    continue

                add_vol = float(getattr(feat_part, "volume", 0.0) or 0.0)
                if add_vol < -1e-4:
                    skipped_features.append(label)
                    feature_trace.append({
                        "feature_id": label,
                        "operation": feat.operation,
                        "boolean": feat.boolean,
                        "mirrored": is_mirrored,
                        "profiles_count": len(getattr(feat, "profiles", []) or []),
                        "elapsed_ms": round((time.monotonic() - feat_t0) * 1000.0, 1),
                        "status": "invalid_solid",
                        "note": f"Skipped inverted negative-volume solid (volume={add_vol:.2f} mm³).",
                        "bbox_mm": _bbox_dict(feat_part),
                        "volume_before_mm3": round(prev_vol, 1),
                        "volume_after_mm3": round(prev_vol, 1),
                        "volume_delta_mm3": 0.0,
                        "solids_after": _total_solids(part, extra_solids),
                    })
                    continue

                try:
                    fbb = feat_part.bounding_box()
                    feature_bboxes.append((label, feat.boolean, fbb))
                    fbb_dict = {
                        "min_x": round(float(fbb.min.X), 1),
                        "max_x": round(float(fbb.max.X), 1),
                        "min_y": round(float(fbb.min.Y), 1),
                        "max_y": round(float(fbb.max.Y), 1),
                        "min_z": round(float(fbb.min.Z), 1),
                        "max_z": round(float(fbb.max.Z), 1),
                    }
                except Exception:
                    fbb = None
                    fbb_dict = None

                if part is None or (feat.boolean == "BASE" and not is_mirrored):
                    part = feat_part
                elif feat.boolean == "UNION" or (feat.boolean == "BASE" and is_mirrored):
                    # Detect exposed planar end-cap shelves where a LOFT cap partially enters parent & protrudes outside
                    if (
                        part is not None
                        and feat.operation == "LOFT"
                        and len(getattr(feat, "profiles", []) or []) >= 2
                    ):
                        try:
                            part_bb = part.bounding_box()
                            has_rot = any(abs(float(a)) > 1e-3 for a in (feat.transform.rotation_deg or [0, 0, 0]))
                            tx, ty, tz = [float(v) for v in (feat.transform.translation_mm or [0, 0, 0])]
                            if is_mirrored:
                                ty = -ty
                            cap_planes = []
                            if not has_rot:
                                for st_prof in (feat.profiles[0], feat.profiles[-1]):
                                    pl = cls._make_profile_plane(st_prof, mirror_y=is_mirrored)
                                    po = pl.origin + b3d.Vector(tx, ty, tz)
                                    cap_planes.append((po, pl.z_dir))
                            for face in feat_part.faces():
                                if face.geom_type != b3d.GeomType.PLANE:
                                    continue
                                f_area = float(face.area)
                                if f_area < 4.0:
                                    continue
                                f_center = face.center()
                                f_norm = face.normal_at()
                                if cap_planes:
                                    is_end_cap = False
                                    for po, pz in cap_planes:
                                        if abs(float(f_norm.dot(pz))) > 0.95 and abs(float((f_center - po).dot(pz))) < 0.35:
                                            is_end_cap = True
                                            break
                                    if not is_end_cap:
                                        continue
                                f_bb = face.bounding_box()
                                if not _bb_intersects(f_bb, part_bb, tol=0.1):
                                    continue
                                outside = face - part
                                out_area = sum(float(of.area) for of in outside.faces()) if outside is not None else f_area
                                in_area = max(0.0, f_area - out_area)
                                exp_ratio = out_area / f_area if f_area > 0 else 0.0
                                if in_area >= 4.0 and out_area >= 12.0 and 0.08 <= exp_ratio <= 0.92:
                                    shelf_info = {
                                        "feature_id": label,
                                        "ruled": bool(getattr(feat, "ruled", False)),
                                        "cap_area_mm2": round(f_area, 1),
                                        "inside_area_mm2": round(in_area, 1),
                                        "exposed_area_mm2": round(out_area, 1),
                                        "exposed_pct": round(exp_ratio * 100.0, 1),
                                        "center_mm": [round(float(f_center.X), 1), round(float(f_center.Y), 1), round(float(f_center.Z), 1)],
                                        "normal": [round(float(f_norm.X), 2), round(float(f_norm.Y), 2), round(float(f_norm.Z), 2)],
                                    }
                                    exposed_junction_shelves.append(shelf_info)
                                    if status == "ok":
                                        status = "exposed_shelf"
                                    shelf_note = (
                                        f"Exposed flat end-cap shelf: {out_area:.1f}mm² ({exp_ratio*100:.0f}%) "
                                        f"protrudes outside parent at ({f_center.X:.1f}, {f_center.Y:.1f}, {f_center.Z:.1f})."
                                    )
                                    note = f"{note} {shelf_note}".strip()
                        except Exception:
                            pass

                    # Attempt clean boolean UNION onto main `part`; on tangent-coplanar collapse, retry with 0.02mm jitter
                    part_vol = float(getattr(part, "volume", 0.0) or 0.0)
                    fused_ok = False
                    last_union_err = ""
                    for jitter in ((0.0, 0.0, 0.0), (0.02, 0.0, 0.02)):
                        cand_add = feat_part.translate(jitter) if jitter != (0.0, 0.0, 0.0) else feat_part
                        try:
                            with b3d.BuildPart() as p:
                                b3d.add(part)
                                b3d.add(cand_add, mode=b3d.Mode.ADD)
                            fused = p.part
                            new_vol = float(getattr(fused, "volume", 0.0) or 0.0)
                            if new_vol >= max(part_vol, add_vol) * 0.90:
                                part = fused
                                fused_ok = True
                                if jitter != (0.0, 0.0, 0.0):
                                    note = f"{note} Resolved OCCT coplanar tangent union via 0.02mm jitter.".strip()
                                break
                            last_union_err = f"Union volume collapsed ({part_vol:.1f} + {add_vol:.1f} -> {new_vol:.1f} mm³)"
                        except Exception as exc:
                            last_union_err = f"OpenCASCADE union exception ({exc})"

                    if not fused_ok:
                        # Isolate ONLY this failing solid in extra_solids; keep main `part` clean for future unions!
                        extra_solids.append(feat_part)
                        boolean_collapse_features.append(label)
                        status = "compound_fallback"
                        note = f"{note} {last_union_err}; isolated in Compound without poisoning subsequent unions.".strip()
                elif feat.boolean == "DIFFERENCE":
                    prev_sols = _solid_count(part)
                    part_vol = float(getattr(part, "volume", 0.0) or 0.0)
                    try:
                        with b3d.BuildPart() as p:
                            b3d.add(part)
                            b3d.add(feat_part, mode=b3d.Mode.SUBTRACT)
                        sub_res = p.part
                        new_vol = float(getattr(sub_res, "volume", 0.0) or 0.0)
                        # Guard against OCCT boolean explosion where a tiny cut vaporizes >70% of the body
                        if part_vol > 0 and add_vol < part_vol * 0.35 and new_vol < part_vol * 0.30:
                            status = "boolean_corrupted"
                            note = (
                                f"Rejected corrupted OCCT DIFFERENCE cut (tiny {add_vol:.1f}mm³ cutter would have "
                                f"vaporized body {part_vol:.1f} -> {new_vol:.1f} mm³)."
                            )
                        else:
                            part = sub_res
                            new_sols = _solid_count(part)
                            if new_sols > prev_sols:
                                severing_cuts.append((label, prev_sols, new_sols))
                                status = "severed"
                                note = f"Cut split solid from {prev_sols} to {new_sols} solids."
                            elif part_vol > 0 and abs(part_vol - new_vol) < 1e-3:
                                empty_cuts.append(label)
                                status = "empty_cut"
                                note = "Cut did not intersect existing solid (0 mm³ removed)."
                    except Exception as exc:
                        status = "boolean_corrupted"
                        note = f"OCCT DIFFERENCE exception ({exc}); preserved intact solid."

                    # Also subtract from any extra_solid whose AABB overlaps the cutter
                    if extra_solids and fbb is not None:
                        updated_extras = []
                        for ex in extra_solids:
                            try:
                                if _bb_intersects(ex.bounding_box(), fbb, tol=0.1):
                                    with b3d.BuildPart() as px:
                                        b3d.add(ex)
                                        b3d.add(feat_part, mode=b3d.Mode.SUBTRACT)
                                    updated_extras.append(px.part)
                                else:
                                    updated_extras.append(ex)
                            except Exception:
                                updated_extras.append(ex)
                        extra_solids = updated_extras
                elif feat.boolean == "INTERSECT":
                    with b3d.BuildPart() as p:
                        b3d.add(part)
                        b3d.add(feat_part, mode=b3d.Mode.INTERSECT)
                    part = p.part

                cur_vol = _total_volume(part, extra_solids)
                feature_trace.append({
                    "feature_id": label,
                    "operation": feat.operation,
                    "boolean": feat.boolean,
                    "mirrored": is_mirrored,
                    "profiles_count": len(getattr(feat, "profiles", []) or []),
                    "elapsed_ms": round((time.monotonic() - feat_t0) * 1000.0, 1),
                    "status": status,
                    "note": note,
                    "bbox_mm": fbb_dict,
                    "volume_before_mm3": round(prev_vol, 1),
                    "volume_after_mm3": round(cur_vol, 1),
                    "volume_delta_mm3": round(cur_vol - prev_vol, 1),
                    "solids_after": _total_solids(part, extra_solids),
                })

        use_compound = len(extra_solids) > 0
        final_part = b3d.Compound(children=[part] + extra_solids) if (use_compound and part is not None) else part

        # Post-compile solid-level connectivity & attribution report
        report = {
            "total_solids": 0,
            "floating_solids": [],
            "disconnected_solids": [],
            "boolean_collapse_features": boolean_collapse_features,
            "severing_cuts": [f"{lbl} ({a}->{b} solids)" for lbl, a, b in severing_cuts],
            "empty_cuts": empty_cuts,
            "skipped_features": skipped_features,
            "exposed_junction_shelves": exposed_junction_shelves,
            "used_compound_fallback": use_compound,
            "total_compile_ms": round((time.monotonic() - plan_t0) * 1000.0, 1),
            "feature_trace": feature_trace,
        }
        if final_part is not None:
            try:
                sols = final_part.solids()
                report["total_solids"] = len(sols)
                if len(sols) > 1:
                    all_bb = final_part.bounding_box()
                    global_min_z = float(all_bb.min.Z)
                    for idx, s in enumerate(sols):
                        sbb = s.bounding_box()
                        # Attribute solid to overlapping UNION/BASE features
                        matched = []
                        for lbl, btype, fbb in feature_bboxes:
                            if btype not in ("BASE", "UNION"):
                                continue
                            if (
                                fbb.max.X >= sbb.min.X - 0.5 and fbb.min.X <= sbb.max.X + 0.5
                                and fbb.max.Y >= sbb.min.Y - 0.5 and fbb.min.Y <= sbb.max.Y + 0.5
                                and fbb.max.Z >= sbb.min.Z - 0.5 and fbb.min.Z <= sbb.max.Z + 0.5
                            ):
                                matched.append(lbl)
                        desc = (
                            f"Solid #{idx} (vol={getattr(s, 'volume', 0.0):.1f} mm³, "
                            f"X[{sbb.min.X:.1f},{sbb.max.X:.1f}] Y[{sbb.min.Y:.1f},{sbb.max.Y:.1f}] "
                            f"Z[{sbb.min.Z:.1f},{sbb.max.Z:.1f}] mm, features={matched or ['unknown']})"
                        )
                        if float(sbb.min.Z) - global_min_z > 0.5:
                            report["floating_solids"].append(desc)
                        else:
                            report["disconnected_solids"].append(desc)
            except Exception:
                pass

        return final_part, report

    @classmethod
    def build_generative_plan(cls, plan):
        """Compiles a GenerativeCADPlan into a unified, volume-verified OpenCASCADE B-Rep solid or Compound."""
        part, _ = cls.build_generative_plan_with_report(plan)
        return part

    @staticmethod
    def _create_profile_shape(prof):
        """Helper to draw 2D geometry inside an active BuildSketch context."""
        shape = prof.shape
        params = prof.parameters
        if shape == "ellipse":
            b3d.Ellipse(
                x_radius=float(params.get("x_radius", 15.0)),
                y_radius=float(params.get("y_radius", 20.0))
            )
        elif shape == "circle":
            b3d.Circle(radius=float(params.get("radius", 10.0)))
        elif shape == "rectangle":
            b3d.Rectangle(
                width=float(params.get("width", 30.0)),
                height=float(params.get("height", 20.0))
            )
        elif shape == "rounded_rect":
            w = float(params.get("width", 30.0))
            h = float(params.get("height", 20.0))
            raw_r = params.get("radius", params.get("corner_radius", 3.0))
            r = min(float(raw_r), min(w, h) * 0.45)
            b3d.RectangleRounded(width=w, height=h, radius=r)
        elif shape == "polygon" and prof.points:
            b3d.Polygon(prof.points)
        elif shape == "spline" and prof.points:
            with b3d.BuildLine():
                b3d.Spline(prof.points, periodic=True)
            b3d.make_face()
        else:
            b3d.Circle(radius=10.0)
