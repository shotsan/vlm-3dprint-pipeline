"""Deterministic Compiler translating an AssemblyPlan into verified CAD geometry.

Supports the exhaustive mechanical library:
- Fasteners (ISO 4762 Socket Head, Button Head, Countersunk, Hex Head, Ruthex Heat-Set, Hex Nut Traps)
- Bearings (608, 624, 625, 688, 6000, 6001 series)
- Motors (NEMA 8, 11, 14, 17, 23, 34 with belt-tensioning slots)
- Gearing (Involute Spur, D-Shaft bores)
- Structural & Enclosures (Mounting plates, L-brackets, Enclosure tubs)
- DFM (Teardrop self-supporting holes, 45° chamfers)
"""

from pathlib import Path
from typing import Dict, Any
from vlm_pipeline.workflow.schema import AssemblyPlan


class AssemblyCompiler:
    """Compiles a declarative AssemblyPlan into deterministic CAD solids and scripts."""

    @staticmethod
    def compile_to_cad(plan: Any, output_dir: Path) -> Dict[str, Path]:
        """Directly compiles an AssemblyPlan or GenerativeCADPlan into STEP and STL solids."""
        from vlm_pipeline.library.cad_engine import IndustrialCADBuilder, GenerativeCADBuilder

        # Check if plan is a GenerativeCADPlan (Continuous Features & Sketches)
        if hasattr(plan, "features"):
            part, build_report = GenerativeCADBuilder.build_generative_plan_with_report(plan)
            outputs = IndustrialCADBuilder.export_cad(part, output_dir, plan.part_name)
            outputs["build_report"] = build_report
            mod = getattr(plan, "surface_modifier", None)
            if mod is not None and getattr(mod, "pattern", "none") != "none":
                from vlm_pipeline.engine.surface_modifiers import apply_surface_modifier
                mod_info = apply_surface_modifier(outputs["stl"], mod)
                outputs["surface_modifier_info"] = mod_info
                print(f"[Compiler] Applied procedural surface modifier: {mod_info}")
            return outputs

        base_comp = plan.components[0]
        params = base_comp.parameters

        # 1. Build Base Component
        b_type = base_comp.component_type
        if b_type == "box_primitive":
            part = IndustrialCADBuilder.build_box_primitive(
                length_x=params.get("length_x", 60.0),
                width_y=params.get("width_y", 40.0),
                height_z=params.get("height_z", 20.0),
                corner_radius=params.get("corner_radius", 0.0),
                chamfer_size=params.get("chamfer_size", 0.0)
            )
        elif b_type == "cylinder_primitive":
            part = IndustrialCADBuilder.build_cylinder_primitive(
                diameter=params.get("diameter", 30.0),
                height_z=params.get("height_z", 40.0),
                chamfer_top=params.get("chamfer_top", 0.0),
                fillet_top=params.get("fillet_top", 0.0)
            )
        elif b_type == "tube_primitive":
            part = IndustrialCADBuilder.build_tube_primitive(
                outer_dia=params.get("outer_dia", 30.0),
                inner_dia=params.get("inner_dia", 20.0),
                height_z=params.get("height_z", 40.0)
            )
        elif b_type == "wedge_ramp_primitive":
            part = IndustrialCADBuilder.build_wedge_primitive(
                length_x=params.get("length_x", 50.0),
                width_y=params.get("width_y", 30.0),
                height_z=params.get("height_z", 25.0)
            )
        elif b_type == "cone_frustum_primitive":
            part = IndustrialCADBuilder.build_cone_frustum_primitive(
                bottom_dia=params.get("bottom_dia", 40.0),
                top_dia=params.get("top_dia", 20.0),
                height_z=params.get("height_z", 30.0)
            )
        elif b_type == "polygon_prism":
            part = IndustrialCADBuilder.build_polygon_prism(
                radius=params.get("radius", 25.0),
                sides=params.get("sides", 6),
                height_z=params.get("height_z", 20.0)
            )
        elif b_type == "sphere_primitive":
            part = IndustrialCADBuilder.build_sphere_primitive(
                radius=params.get("radius", 20.0),
                hemisphere=params.get("hemisphere", False)
            )
        elif b_type == "torus_primitive":
            part = IndustrialCADBuilder.build_torus_primitive(
                major_radius=params.get("major_radius", 30.0),
                minor_radius=params.get("minor_radius", 8.0)
            )
        elif b_type == "capsule_primitive":
            part = IndustrialCADBuilder.build_capsule_primitive(
                radius=params.get("radius", 12.0),
                length_z=params.get("length_z", 30.0)
            )
        elif b_type == "pyramid_primitive":
            part = IndustrialCADBuilder.build_pyramid_primitive(
                base_radius=params.get("base_radius", 25.0),
                height_z=params.get("height_z", 35.0),
                sides=params.get("sides", 4)
            )
        elif b_type == "frustum_pyramid_primitive":
            part = IndustrialCADBuilder.build_frustum_pyramid_primitive(
                bottom_size=params.get("bottom_size", 40.0),
                top_size=params.get("top_size", 20.0),
                height_z=params.get("height_z", 30.0),
                sides=params.get("sides", 4)
            )
        elif b_type == "ellipsoid_primitive":
            part = IndustrialCADBuilder.build_ellipsoid_primitive(
                radius_x=params.get("radius_x", 25.0),
                radius_z=params.get("radius_z", 35.0)
            )
        elif b_type == "trapezoidal_prism":
            part = IndustrialCADBuilder.build_trapezoidal_prism(
                bottom_width=params.get("bottom_width", 50.0),
                top_width=params.get("top_width", 25.0),
                height_z=params.get("height_z", 30.0),
                depth_y=params.get("depth_y", 35.0)
            )
        elif b_type == "slot_oval_prism":
            part = IndustrialCADBuilder.build_slot_oval_prism(
                length_x=params.get("length_x", 60.0),
                width_y=params.get("width_y", 25.0),
                height_z=params.get("height_z", 15.0)
            )
        elif b_type == "torus_elbow_pipe":
            part = IndustrialCADBuilder.build_torus_elbow_pipe(
                bend_radius=params.get("bend_radius", 30.0),
                outer_dia=params.get("outer_dia", 18.0),
                inner_dia=params.get("inner_dia", 14.0),
                angle_deg=params.get("angle_deg", 90.0)
            )
        elif b_type == "paraboloid_dish_primitive":
            part = IndustrialCADBuilder.build_paraboloid_dish_primitive(
                rim_radius=params.get("rim_radius", 35.0),
                height_z=params.get("height_z", 20.0),
                wall_thickness=params.get("wall_thickness", 2.4)
            )
        elif b_type == "teardrop_primitive":
            part = IndustrialCADBuilder.build_teardrop_primitive(
                diameter=params.get("diameter", 20.0),
                length_z=params.get("length_z", 40.0)
            )
        elif b_type == "tapered_loft_block":
            part = IndustrialCADBuilder.build_tapered_loft(
                bottom_x=params.get("bottom_x", 60.0),
                bottom_y=params.get("bottom_y", 40.0),
                top_x=params.get("top_x", 40.0),
                top_y=params.get("top_y", 25.0),
                height_z=params.get("height_z", 30.0),
                corner_radius=params.get("corner_radius", 2.0)
            )
        elif b_type == "curved_arc_rib":
            part = IndustrialCADBuilder.build_curved_rib(
                inner_radius=params.get("inner_radius", 25.0),
                thickness=params.get("thickness", 5.0),
                height_z=params.get("height_z", 15.0),
                arc_angle_deg=params.get("arc_angle_deg", 90.0)
            )
        elif b_type == "mounting_plate":
            part = IndustrialCADBuilder.build_mounting_plate(
                width_x=params.get("width_x", 80.0),
                depth_y=params.get("depth_y", 60.0),
                thickness_z=params.get("thickness_z", 4.0),
                corner_radius=params.get("corner_radius", 0.0),
                edge_chamfer=params.get("edge_chamfer", 0.0)
            )
        elif b_type == "structural_l_bracket":
            part = IndustrialCADBuilder.build_l_bracket(
                leg_1_length=params.get("leg_1_length", 30.0),
                leg_2_length=params.get("leg_2_length", 30.0),
                bracket_width=params.get("bracket_width", 25.0),
                wall_thickness=params.get("wall_thickness", 4.0),
                gusset_thickness=params.get("gusset_thickness", 3.0)
            )
        elif b_type in ["enclosure_shell", "enclosure_shell_box"]:
            part = IndustrialCADBuilder.build_enclosure_shell(
                outer_length=params.get("outer_length", 100.0),
                outer_width=params.get("outer_width", 70.0),
                outer_height=params.get("outer_height", 35.0),
                wall_thickness=params.get("wall_thickness", 2.4),
                corner_radius=params.get("corner_radius", 4.0)
            )
        elif b_type == "toy_aeroplane":
            part = IndustrialCADBuilder.build_toy_aeroplane(
                fuselage_length=params.get("fuselage_length", 110.0),
                wingspan=params.get("wingspan", 140.0),
                wing_thickness=params.get("wing_thickness", 3.0),
                has_propeller_mount=params.get("has_propeller_mount", True)
            )
        elif b_type in ["involute_spur_gear", "spur_gear"]:
            part = IndustrialCADBuilder.build_involute_spur_gear(
                module=params.get("module", 1.0),
                teeth_count=params.get("teeth_count", 24),
                face_width=params.get("face_width", 8.0),
                bore_dia=params.get("bore_dia", 5.0),
                d_flat_depth=params.get("d_flat_depth", 0.5)
            )
        else:
            part = IndustrialCADBuilder.build_mounting_plate(
                width_x=params.get("width_x", 80.0),
                depth_y=params.get("depth_y", 60.0),
                thickness_z=params.get("thickness_z", 5.0),
                corner_radius=params.get("corner_radius", 3.0),
                edge_chamfer=params.get("edge_chamfer", 0.5)
            )

        # 2. Iterate through secondary components
        for comp in plan.components[1:]:
            c_type = comp.component_type
            p = comp.parameters
            trans = tuple(comp.transform.translation_mm)

            if c_type in ["socket_head_cap_screw", "button_head_screw", "countersunk_screw", "hex_head_screw", "iso_screw_hole"]:
                screw_t = p.get("screw_type", "socket_head")
                if c_type == "button_head_screw":
                    screw_t = "button_head"
                elif c_type == "countersunk_screw":
                    screw_t = "countersunk"
                elif c_type == "hex_head_screw":
                    screw_t = "hex_head"

                part = IndustrialCADBuilder.add_iso_fastener_hole(
                    base_part=part,
                    screw_type=screw_t,
                    size=p.get("size", "M3-0.5"),
                    length=p.get("length", 12.0),
                    fit=p.get("fit", "Normal"),
                    position=trans
                )
            elif c_type in ["heat_set_nut_insert", "heat_set_insert_pocket"]:
                part = IndustrialCADBuilder.add_heat_set_insert_pocket(
                    base_part=part,
                    size=p.get("size", "M3"),
                    position=trans,
                    depth_offset=p.get("depth_offset", 0.5)
                )
            elif c_type == "hex_nut_captive_trap":
                part = IndustrialCADBuilder.add_hex_nut_trap(
                    base_part=part,
                    size=p.get("size", "M3"),
                    trap_type=p.get("trap_type", "top"),
                    position=trans
                )
            elif c_type in ["deep_groove_ball_bearing", "ball_bearing_pocket"]:
                part = IndustrialCADBuilder.add_bearing_pocket(
                    base_part=part,
                    bearing_standard=p.get("bearing_standard", "608"),
                    press_fit_clearance_mm=p.get("press_fit_clearance_mm", 0.15),
                    shaft_clearance_mm=p.get("shaft_clearance_mm", 1.0),
                    position=trans
                )
            elif c_type in ["nema_stepper_mount", "nema_motor_mount"]:
                part = IndustrialCADBuilder.add_nema_motor_mount(
                    base_part=part,
                    nema_size=p.get("nema_size", 17),
                    slotted_holes=p.get("slotted_holes", False),
                    slot_travel_mm=p.get("slot_travel_mm", 6.0),
                    position=trans
                )
            elif c_type == "teardrop_horizontal_hole":
                part = IndustrialCADBuilder.add_teardrop_hole(
                    base_part=part,
                    diameter=p.get("diameter", 8.0),
                    length=p.get("length", 30.0),
                    position=trans
                )
            elif c_type == "linear_pattern_array":
                part = IndustrialCADBuilder.add_linear_pattern_array(
                    base_part=part,
                    count_x=p.get("count_x", 3),
                    count_y=p.get("count_y", 2),
                    pitch_x=p.get("pitch_x", 20.0),
                    pitch_y=p.get("pitch_y", 20.0),
                    feature_type=p.get("feature_type", "hole"),
                    feature_dia=p.get("feature_dia", 4.0),
                    feature_depth=p.get("feature_depth", 15.0),
                    position=trans
                )
            elif c_type == "polar_pattern_array":
                part = IndustrialCADBuilder.add_polar_pattern_array(
                    base_part=part,
                    count=p.get("count", 6),
                    pitch_circle_dia=p.get("pitch_circle_dia", 40.0),
                    feature_type=p.get("feature_type", "hole"),
                    feature_dia=p.get("feature_dia", 4.0),
                    feature_depth=p.get("feature_depth", 15.0),
                    angular_range_deg=p.get("angular_range_deg", 360.0),
                    position=trans
                )
            elif c_type == "stiffener_rib_array":
                part = IndustrialCADBuilder.add_stiffener_rib_array(
                    base_part=part,
                    rib_count=p.get("rib_count", 4),
                    rib_thickness=p.get("rib_thickness", 2.4),
                    rib_height=p.get("rib_height", 10.0),
                    spacing_mm=p.get("spacing_mm", 15.0),
                    length_mm=p.get("length_mm", 60.0),
                    orientation=p.get("orientation", "Y"),
                    position=trans
                )
            elif c_type == "edge_chamfer_bevel":
                part = IndustrialCADBuilder.add_edge_chamfer(
                    base_part=part,
                    chamfer_size=p.get("chamfer_size", 1.5),
                    target_edges=p.get("target_edges", "top")
                )
            elif c_type == "edge_fillet_curve":
                part = IndustrialCADBuilder.add_edge_fillet(
                    base_part=part,
                    radius=p.get("radius", 2.0),
                    target_edges=p.get("target_edges", "top")
                )
            else:
                # Secondary Geometric Primitives (e.g. cylinder, rib, ellipsoid, cone)
                sec_part = None
                if c_type == "cylinder_primitive":
                    sec_part = IndustrialCADBuilder.build_cylinder_primitive(
                        diameter=p.get("diameter", 20.0),
                        height_z=p.get("height_z", 30.0),
                        chamfer_top=p.get("chamfer_top", 0.0),
                        fillet_top=p.get("fillet_top", 0.0)
                    )
                elif c_type == "box_primitive":
                    sec_part = IndustrialCADBuilder.build_box_primitive(
                        length_x=p.get("length_x", 30.0),
                        width_y=p.get("width_y", 30.0),
                        height_z=p.get("height_z", 20.0),
                        corner_radius=p.get("corner_radius", 0.0),
                        chamfer_size=p.get("chamfer_size", 0.0)
                    )
                elif c_type == "cone_frustum_primitive":
                    sec_part = IndustrialCADBuilder.build_cone_frustum_primitive(
                        bottom_dia=p.get("bottom_dia", 30.0),
                        top_dia=p.get("top_dia", 15.0),
                        height_z=p.get("height_z", 25.0)
                    )
                elif c_type == "sphere_primitive":
                    sec_part = IndustrialCADBuilder.build_sphere_primitive(
                        radius=p.get("radius", 15.0),
                        hemisphere=bool(p.get("hemisphere", False))
                    )
                elif c_type == "ellipsoid_primitive":
                    sec_part = IndustrialCADBuilder.build_ellipsoid_primitive(
                        radius_x=p.get("radius_x", 15.0),
                        radius_z=p.get("radius_z", 20.0)
                    )
                elif c_type == "curved_arc_rib":
                    sec_part = IndustrialCADBuilder.build_curved_rib(
                        inner_radius=p.get("inner_radius", 15.0),
                        thickness=p.get("thickness", 3.0),
                        height_z=p.get("height_z", 20.0),
                        arc_angle_deg=p.get("arc_angle_deg", 90.0)
                    )
                elif c_type == "torus_primitive":
                    sec_part = IndustrialCADBuilder.build_torus_primitive(
                        major_radius=p.get("major_radius", 25.0),
                        minor_radius=p.get("minor_radius", 5.0)
                    )
                elif c_type == "capsule_primitive":
                    sec_part = IndustrialCADBuilder.build_capsule_primitive(
                        radius=p.get("radius", 10.0),
                        length_z=p.get("length_z", 25.0)
                    )
                elif c_type == "pyramid_primitive":
                    sec_part = IndustrialCADBuilder.build_pyramid_primitive(
                        base_radius=p.get("base_radius", 20.0),
                        height_z=p.get("height_z", 30.0),
                        sides=int(p.get("sides", 4))
                    )
                elif c_type == "frustum_pyramid_primitive":
                    sec_part = IndustrialCADBuilder.build_frustum_pyramid_primitive(
                        bottom_size=p.get("bottom_size", 30.0),
                        top_size=p.get("top_size", 15.0),
                        height_z=p.get("height_z", 25.0),
                        sides=int(p.get("sides", 4))
                    )
                elif c_type == "slot_oval_prism":
                    sec_part = IndustrialCADBuilder.build_slot_oval_prism(
                        length_x=p.get("length_x", 40.0),
                        width_y=p.get("width_y", 20.0),
                        height_z=p.get("height_z", 10.0)
                    )
                elif c_type == "trapezoidal_prism":
                    sec_part = IndustrialCADBuilder.build_trapezoidal_prism(
                        bottom_width=p.get("bottom_width", 40.0),
                        top_width=p.get("top_width", 20.0),
                        height_z=p.get("height_z", 20.0),
                        depth_y=p.get("depth_y", 25.0)
                    )

                if sec_part is not None:
                    import build123d as b3d
                    rot = getattr(comp.transform, "rotation_deg", [0.0, 0.0, 0.0])
                    if rot and any(r != 0 for r in rot):
                        if rot[0]: sec_part = sec_part.rotate(b3d.Axis.X, rot[0])
                        if rot[1]: sec_part = sec_part.rotate(b3d.Axis.Y, rot[1])
                        if rot[2]: sec_part = sec_part.rotate(b3d.Axis.Z, rot[2])
                    if trans and any(t != 0 for t in trans):
                        sec_part = sec_part.translate(trans)

                    op = getattr(comp, "operation", "UNION")
                    if op == "DIFFERENCE":
                        part = part.cut(sec_part)
                    elif op == "INTERSECTION":
                        part = part.intersect(sec_part)
                    else:  # UNION / BASE
                        part = part.fuse(sec_part)

        # Export STEP & STL
        outputs = IndustrialCADBuilder.export_cad(part, output_dir, plan.part_name)
        mod = getattr(plan, "surface_modifier", None)
        if mod is not None and getattr(mod, "pattern", "none") != "none":
            from vlm_pipeline.engine.surface_modifiers import apply_surface_modifier
            mod_info = apply_surface_modifier(outputs["stl"], mod)
            print(f"[Compiler] Applied procedural surface modifier: {mod_info}")
        return outputs
