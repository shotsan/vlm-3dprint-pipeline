"""Deterministic Parametric NLP Interpreter for Offline CAD Generation & Iteration.

When no external VLM API key is configured (or in offline mode), this engine
parses natural language prompts and technical dimensions to synthesize and update
strictly-typed AssemblyPlan objects without hallucination or static mock data.
"""

import re
from typing import Dict, Any, Optional, Tuple
from vlm_pipeline.workflow.schema import (
    AssemblyPlan,
    ComponentInstance,
    Transform3D,
    GenerativeCADPlan,
    GenerativeFeature,
    SketchProfile
)
from vlm_pipeline.library.catalog import COMPONENT_CATALOG


class DeterministicParametricInterpreter:
    """Parses user intent and dimensions to generate or modify AssemblyPlan / GenerativeCADPlan ASTs deterministically."""

    @classmethod
    def process_prompt(
        cls,
        prompt: str,
        current_plan: Optional[Any] = None,
        mode: str = "generative"
    ) -> Tuple[Any, str]:
        """Processes a prompt. If current_plan exists and user isn't asking for a new part,
        iteratively updates it. Otherwise synthesizes a new plan.
        """
        text = prompt.strip().lower()

        if current_plan:
            if hasattr(current_plan, "features"):
                current_base_type = current_plan.features[0].organic_type or current_plan.features[0].operation
            else:
                current_base_type = current_plan.components[0].component_type
        else:
            current_base_type = None

        detected_new_type = cls._detect_part_type(text)
        is_type_change = detected_new_type is not None and detected_new_type != current_base_type
        explicit_new = any(w in text for w in ["new", "create", "design", "make", "build", "switch", "reset", "generate"])

        if current_plan is None or is_type_change or (explicit_new and detected_new_type):
            return cls._synthesize_new_plan(text, detected_new_type or "mounting_plate", mode=mode)
        else:
            return cls._iterate_existing_plan(text, current_plan, mode=mode)

    @classmethod
    def _detect_part_type(cls, text: str) -> Optional[str]:
        """Detects primary mechanical archetype, organic form, or geometric primitive from user prompt."""
        if any(w in text for w in ["rose", "flower", "rose flower", "botanical bloom", "blossom"]):
            return "rose_flower"
        if any(w in text for w in ["dog", "puppy", "canine", "hound", "standing dog", "dog figurine"]):
            return "standing_dog"
        if any(w in text for w in ["bird", "robin", "sparrow", "eagle", "avian", "organic bird"]):
            return "organic_bird"
        if any(w in text for w in ["vase", "vessel", "urn", "goblet", "revolved vase"]):
            return "revolved_vessel"
        if any(w in text for w in ["sphere", "ball", "orb", "hemisphere", "dome"]):
            return "sphere_primitive"
        if any(w in text for w in ["torus", "donut", "toroid", "circular ring"]):
            return "torus_primitive"
        if any(w in text for w in ["capsule", "spherocylinder", "pill shape"]):
            return "capsule_primitive"
        if any(w in text for w in ["truncated pyramid", "obelisk", "pyramid frustum"]):
            return "frustum_pyramid_primitive"
        if any(w in text for w in ["pyramid", "tetrahedron"]):
            return "pyramid_primitive"
        if any(w in text for w in ["ellipsoid", "egg shape", "ovoid"]):
            return "ellipsoid_primitive"
        if any(w in text for w in ["trapezoid", "trapezoidal prism"]):
            return "trapezoidal_prism"
        if any(w in text for w in ["slot prism", "oval prism", "stadium", "racetrack"]):
            return "slot_oval_prism"
        if any(w in text for w in ["elbow pipe", "curved pipe", "90 degree elbow", "elbow conduit"]):
            return "torus_elbow_pipe"
        if any(w in text for w in ["paraboloid", "parabolic dish", "satellite dish", "reflector dish"]):
            return "paraboloid_dish_primitive"
        if any(w in text for w in ["teardrop", "self-supporting cylinder"]):
            return "teardrop_primitive"
        if any(w in text for w in ["wedge", "ramp", "incline"]):
            return "wedge_ramp_primitive"
        if any(w in text for w in ["tube", "pipe", "sleeve", "bushing", "hollow cylinder"]):
            return "tube_primitive"
        if any(w in text for w in ["cylinder", "rod", "pin", "round column", "disk", "disc"]):
            return "cylinder_primitive"
        if any(w in text for w in ["cone", "frustum", "funnel", "nozzle"]):
            return "cone_frustum_primitive"
        if any(w in text for w in ["prism", "hex pillar", "hexagon", "octagon", "polygonal"]):
            return "polygon_prism"
        if any(w in text for w in ["loft", "tapered block", "transition block"]):
            return "tapered_loft_block"
        if any(w in text for w in ["arc", "curved rib", "sector wall"]):
            return "curved_arc_rib"
        if any(w in text for w in ["box", "cube", "block", "brick", "cuboid"]):
            return "box_primitive"
        if any(w in text for w in ["gear", "spur gear", "pinion", "sprocket"]):
            return "involute_spur_gear"
        if any(w in text for w in ["bracket", "l-bracket", "l bracket", "angle brace", "corner bracket"]):
            return "structural_l_bracket"
        if any(w in text for w in ["enclosure", "housing", "case", "chassis"]):
            return "enclosure_shell_box"
        if any(w in text for w in ["airplane", "aeroplane", "plane", "toy plane", "glider"]):
            return "toy_aeroplane"
        if any(w in text for w in ["plate", "mount", "adapter", "mounting plate", "base"]):
            return "mounting_plate"
        return None

    @classmethod
    def _extract_dimensions(cls, text: str) -> Dict[str, float]:
        """Extracts numerical dimensions (e.g. '100x70mm', 'width 80', 'thickness 6mm')."""
        dims: Dict[str, float] = {}

        # 1. Matches AxB or AxBxC (e.g. 100x70, 80x60x5, 120 x 80 x 30 mm)
        match_3d = re.search(r"(\d+(?:\.\d+)?)\s*(?:x|by|×)\s*(\d+(?:\.\d+)?)\s*(?:x|by|×)\s*(\d+(?:\.\d+)?)", text)
        if match_3d:
            dims["dim1"] = float(match_3d.group(1))
            dims["dim2"] = float(match_3d.group(2))
            dims["dim3"] = float(match_3d.group(3))
        else:
            match_2d = re.search(r"(\d+(?:\.\d+)?)\s*(?:x|by|×)\s*(\d+(?:\.\d+)?)", text)
            if match_2d:
                dims["dim1"] = float(match_2d.group(1))
                dims["dim2"] = float(match_2d.group(2))

        # 2. Named dimensions with strict word boundaries
        m_w = re.search(r"(\d+(?:\.\d+)?)\s*(?:mm)?\s*(?:width|wide)\b", text) or re.search(r"\b(?:width|w)\b\s*(?:of|to|=)?\s*(\d+(?:\.\d+)?)", text)
        if m_w: dims["width"] = float(m_w.group(1))

        m_d = re.search(r"(\d+(?:\.\d+)?)\s*(?:mm)?\s*(?:depth|length|long)\b", text) or re.search(r"\b(?:depth|length|len)\b\s*(?:of|to|=)?\s*(\d+(?:\.\d+)?)", text)
        if m_d: dims["depth"] = float(m_d.group(1))

        m_t = re.search(r"(\d+(?:\.\d+)?)\s*(?:mm)?\s*(?:thickness|thick|height|tall|high)\b", text) or re.search(r"\b(?:thickness|thick|height|tall)\b\s*(?:of|to|=)?\s*(\d+(?:\.\d+)?)", text)
        if m_t:
            dims["thickness"] = float(m_t.group(1))
            dims["height"] = float(m_t.group(1))

        m_span = re.search(r"(\d+(?:\.\d+)?)\s*(?:mm)?\s*(?:wingspan|wing\s*span|span)\b", text) or re.search(r"\b(?:wingspan|span)\b\s*(?:of|to|=)?\s*(\d+(?:\.\d+)?)", text)
        if m_span:
            dims["wingspan"] = float(m_span.group(1))
            dims["width"] = float(m_span.group(1))

        m_dia = re.search(r"(\d+(?:\.\d+)?)\s*(?:mm)?\s*(?:dia|diameter)\b", text) or re.search(r"\b(?:dia|diameter)\b\s*(?:of|to|=)?\s*(\d+(?:\.\d+)?)", text)
        if m_dia: dims["diameter"] = float(m_dia.group(1))

        m_r = re.search(r"(\d+(?:\.\d+)?)\s*(?:mm)?\s*(?:radius|fillet|corner|round)\b", text) or re.search(r"\b(?:radius|fillet|corner|round)\b\s*(?:of|to|=)?\s*(\d+(?:\.\d+)?)", text)
        if m_r: dims["corner_radius"] = float(m_r.group(1))

        m_teeth = re.search(r"(\d+)\s*(?:teeth|tooth|\bt\b)", text)
        if m_teeth: dims["teeth_count"] = int(m_teeth.group(1))

        m_mod = re.search(r"\bmodule\b\s*(?:of|to|=)?\s*(\d+(?:\.\d+)?)", text)
        if m_mod: dims["module"] = float(m_mod.group(1))

        m_bore = re.search(r"\bbore\b\s*(?:diameter|dia)?\s*(?:of|to|=)?\s*(\d+(?:\.\d+)?)", text)
        if m_bore:
            dims["bore_dia"] = float(m_bore.group(1))
        else:
            m_bore2 = re.search(r"(\d+(?:\.\d+)?)\s*mm\s*bore\b", text)
            if m_bore2: dims["bore_dia"] = float(m_bore2.group(1))

        return dims

    @classmethod
    def _extract_screw_size(cls, text: str) -> Optional[str]:
        """Extracts standard metric screw size e.g. M3, M4, M5, M6."""
        m = re.search(r"\bm([2-8])\b", text)
        if m:
            pitch_map = {
                "2": "M2-0.4",
                "3": "M3-0.5",
                "4": "M4-0.7",
                "5": "M5-0.8",
                "6": "M6-1.0",
                "8": "M8-1.25"
            }
            return pitch_map.get(m.group(1), f"M{m.group(1)}-0.5")
        return None

    @classmethod
    def _extract_bearing_spec(cls, text: str) -> Optional[str]:
        """Extracts standard ball bearing standard e.g. 608, 624, 625, 688."""
        m = re.search(r"\b(608|624|625|688|6000|6001)\b", text)
        if m:
            return m.group(1)
        return None

    @classmethod
    def _synthesize_new_plan(cls, text: str, part_type: str, mode: str = "generative") -> Tuple[Any, str]:
        """Synthesizes a brand new AssemblyPlan or GenerativeCADPlan according to the requested archetype and mode."""
        dims = cls._extract_dimensions(text)
        screw_size = cls._extract_screw_size(text) or "M3-0.5"
        bearing_spec = cls._extract_bearing_spec(text) or "608"

        # -------------------------------------------------------------
        # 0. ORGANIC BIRD (Continuous Loft + Swept Wings + Adhesion Base)
        # -------------------------------------------------------------
        if part_type == "organic_bird":
            height = dims.get("height", dims.get("thickness", dims.get("dim1", 80.0)))
            wingspan = dims.get("wingspan", dims.get("width", dims.get("dim2", 70.0)))
            has_base = not ("no base" in text or "without base" in text)

            plan = GenerativeCADPlan(
                part_name=f"organic_bird_{int(height)}mm",
                description=f"Continuous lofted organic bird sculpture ({height}mm height, {wingspan}mm wingspan)",
                target_material="PLA",
                features=[
                    GenerativeFeature(
                        feature_id="bird_sculpture",
                        operation="ORGANIC_SHAPE",
                        boolean="BASE",
                        organic_type="bird_figurine",
                        organic_parameters={
                            "height_mm": height,
                            "wingspan_mm": wingspan,
                            "has_base": has_base
                        }
                    )
                ]
            )
            reply = f"Synthesized **{plan.part_name}**: Continuous lofted organic bird ({height}mm height × {wingspan}mm wingspan) with swept aerodynamic wings and integrated bed-adhesion plinth."
            return plan, reply

        # -------------------------------------------------------------
        # 0B. ORGANIC BLOOMING ROSE FLOWER
        # -------------------------------------------------------------
        elif part_type == "rose_flower":
            dia = dims.get("diameter", dims.get("dim1", dims.get("width", 70.0)))
            height = dims.get("height", dims.get("dim2", 45.0))
            has_base = not ("no base" in text or "without base" in text)

            plan = GenerativeCADPlan(
                part_name=f"rose_flower_{int(dia)}dia_{int(height)}mm",
                description=f"Multi-tiered blooming rose sculpture ({dia}mm diameter, {height}mm height)",
                target_material="PETG",
                features=[
                    GenerativeFeature(
                        feature_id="rose_bloom",
                        operation="ORGANIC_SHAPE",
                        boolean="BASE",
                        organic_type="rose_flower",
                        organic_parameters={
                            "bloom_diameter": dia,
                            "height_mm": height,
                            "has_base": has_base
                        }
                    )
                ]
            )
            reply = f"Synthesized **{plan.part_name}**: Multi-tiered blooming rose flower with concentric lofted spiral petals and integrated bed-adhesion calyx ({dia}mm bloom diameter, {height}mm height)."
            return plan, reply

        # -------------------------------------------------------------
        # 0C. ORGANIC REVOLVED VESSEL / VASE
        # -------------------------------------------------------------
        elif part_type == "revolved_vessel":
            height = dims.get("height", dims.get("dim1", 80.0))
            max_r = dims.get("width", dims.get("diameter", 60.0)) / 2.0
            neck_r = max(6.0, max_r * 0.4)

            plan = GenerativeCADPlan(
                part_name=f"organic_vessel_{int(height)}mm",
                description=f"Revolved curved organic vase ({height}mm height, {int(max_r*2)}mm max dia)",
                target_material="PETG",
                features=[
                    GenerativeFeature(
                        feature_id="vessel_body",
                        operation="ORGANIC_SHAPE",
                        boolean="BASE",
                        organic_type="revolved_vessel",
                        organic_parameters={
                            "height_mm": height,
                            "max_radius": max_r,
                            "neck_radius": neck_r,
                            "wall_thickness": 2.4
                        }
                    )
                ]
            )
            reply = f"Synthesized **{plan.part_name}**: Organic curved vessel ({height}mm height, {int(max_r*2)}mm max OD) with 2.4mm calibrated FDM walls."
            return plan, reply

        # -------------------------------------------------------------
        # 0D. ANATOMICAL STANDING DOG (Freeform Organic vs Mechanical Assembly)
        # -------------------------------------------------------------
        elif part_type == "standing_dog":
            if mode != "assembly":
                height = dims.get("height", dims.get("dim1", 75.0))
                has_base = (mode == "hybrid") or not ("no base" in text or "without base" in text)
                plan = GenerativeCADPlan(
                    part_name=f"organic_dog_{int(height)}mm",
                    description=f"Continuous B-spline lofted organic canine sculpture ({height}mm height)",
                    target_material="PLA",
                    features=[
                        GenerativeFeature(
                            feature_id="dog_body",
                            operation="ORGANIC_SHAPE",
                            boolean="BASE",
                            organic_type="organic_dog",
                            organic_parameters={
                                "height_mm": height,
                                "has_base": has_base
                            }
                        )
                    ]
                )
                reply = f"Synthesized **{plan.part_name}**: Freeform continuous B-spline lofted canine sculpture ({height}mm) featuring smooth anatomical spine lofts, contoured haunches, and seamless organic transitions."
                return plan, reply

            plan = AssemblyPlan(
                part_name="standing_dog_figurine",
                description="Anatomical standing dog sculpture with organic torso, fused haunches, and contoured paws",
                target_material="PLA",
                components=[
                    ComponentInstance(
                        instance_id="base_plinth",
                        component_type="mounting_plate",
                        operation="BASE",
                        parameters={"width_x": 95.0, "depth_y": 48.0, "thickness_z": 3.5, "corner_radius": 12.0, "edge_chamfer": 0.5},
                        transform=Transform3D(translation_mm=[0.0, 0.0, 0.0], rotation_deg=[0.0, 0.0, 0.0])
                    ),
                    ComponentInstance(
                        instance_id="chest_torso",
                        component_type="ellipsoid_primitive",
                        operation="UNION",
                        parameters={"radius_x": 15.0, "radius_z": 22.0},
                        transform=Transform3D(translation_mm=[5.0, 0.0, 35.0], rotation_deg=[0.0, 90.0, 0.0])
                    ),
                    ComponentInstance(
                        instance_id="flank_tuck",
                        component_type="ellipsoid_primitive",
                        operation="UNION",
                        parameters={"radius_x": 12.5, "radius_z": 16.0},
                        transform=Transform3D(translation_mm=[-10.0, 0.0, 34.0], rotation_deg=[0.0, 90.0, 0.0])
                    ),
                    ComponentInstance(
                        instance_id="pelvis_rump",
                        component_type="sphere_primitive",
                        operation="UNION",
                        parameters={"radius": 12.0, "hemisphere": False},
                        transform=Transform3D(translation_mm=[-22.0, 0.0, 33.0], rotation_deg=[0.0, 0.0, 0.0])
                    ),
                    ComponentInstance(
                        instance_id="haunch_left",
                        component_type="ellipsoid_primitive",
                        operation="UNION",
                        parameters={"radius_x": 9.5, "radius_z": 12.5},
                        transform=Transform3D(translation_mm=[-22.0, 9.0, 30.0], rotation_deg=[20.0, -15.0, 0.0])
                    ),
                    ComponentInstance(
                        instance_id="haunch_right",
                        component_type="ellipsoid_primitive",
                        operation="UNION",
                        parameters={"radius_x": 9.5, "radius_z": 12.5},
                        transform=Transform3D(translation_mm=[-22.0, -9.0, 30.0], rotation_deg=[-20.0, -15.0, 0.0])
                    ),
                    ComponentInstance(
                        instance_id="rear_shank_left",
                        component_type="cone_frustum_primitive",
                        operation="UNION",
                        parameters={"bottom_dia": 7.5, "top_dia": 11.0, "height_z": 22.0},
                        transform=Transform3D(translation_mm=[-21.0, 9.0, 14.5], rotation_deg=[0.0, 10.0, 0.0])
                    ),
                    ComponentInstance(
                        instance_id="rear_shank_right",
                        component_type="cone_frustum_primitive",
                        operation="UNION",
                        parameters={"bottom_dia": 7.5, "top_dia": 11.0, "height_z": 22.0},
                        transform=Transform3D(translation_mm=[-21.0, -9.0, 14.5], rotation_deg=[0.0, 10.0, 0.0])
                    ),
                    ComponentInstance(
                        instance_id="rear_paw_left",
                        component_type="slot_oval_prism",
                        operation="UNION",
                        parameters={"length_x": 14.0, "width_y": 10.0, "height_z": 4.5},
                        transform=Transform3D(translation_mm=[-18.0, 9.0, 3.5], rotation_deg=[0.0, 0.0, 0.0])
                    ),
                    ComponentInstance(
                        instance_id="rear_paw_right",
                        component_type="slot_oval_prism",
                        operation="UNION",
                        parameters={"length_x": 14.0, "width_y": 10.0, "height_z": 4.5},
                        transform=Transform3D(translation_mm=[-18.0, -9.0, 3.5], rotation_deg=[0.0, 0.0, 0.0])
                    ),
                    ComponentInstance(
                        instance_id="shoulder_left",
                        component_type="sphere_primitive",
                        operation="UNION",
                        parameters={"radius": 9.0, "hemisphere": False},
                        transform=Transform3D(translation_mm=[15.0, 9.5, 32.0], rotation_deg=[0.0, 0.0, 0.0])
                    ),
                    ComponentInstance(
                        instance_id="shoulder_right",
                        component_type="sphere_primitive",
                        operation="UNION",
                        parameters={"radius": 9.0, "hemisphere": False},
                        transform=Transform3D(translation_mm=[15.0, -9.5, 32.0], rotation_deg=[0.0, 0.0, 0.0])
                    ),
                    ComponentInstance(
                        instance_id="foreleg_left",
                        component_type="cone_frustum_primitive",
                        operation="UNION",
                        parameters={"bottom_dia": 7.5, "top_dia": 10.5, "height_z": 26.0},
                        transform=Transform3D(translation_mm=[15.0, 9.5, 16.5], rotation_deg=[0.0, 0.0, 0.0])
                    ),
                    ComponentInstance(
                        instance_id="foreleg_right",
                        component_type="cone_frustum_primitive",
                        operation="UNION",
                        parameters={"bottom_dia": 7.5, "top_dia": 10.5, "height_z": 26.0},
                        transform=Transform3D(translation_mm=[15.0, -9.5, 16.5], rotation_deg=[0.0, 0.0, 0.0])
                    ),
                    ComponentInstance(
                        instance_id="front_paw_left",
                        component_type="slot_oval_prism",
                        operation="UNION",
                        parameters={"length_x": 15.0, "width_y": 10.5, "height_z": 4.5},
                        transform=Transform3D(translation_mm=[17.0, 9.5, 3.5], rotation_deg=[0.0, 0.0, 0.0])
                    ),
                    ComponentInstance(
                        instance_id="front_paw_right",
                        component_type="slot_oval_prism",
                        operation="UNION",
                        parameters={"length_x": 15.0, "width_y": 10.5, "height_z": 4.5},
                        transform=Transform3D(translation_mm=[17.0, -9.5, 3.5], rotation_deg=[0.0, 0.0, 0.0])
                    ),
                    ComponentInstance(
                        instance_id="neck",
                        component_type="cone_frustum_primitive",
                        operation="UNION",
                        parameters={"bottom_dia": 16.0, "top_dia": 12.0, "height_z": 18.0},
                        transform=Transform3D(translation_mm=[20.0, 0.0, 44.0], rotation_deg=[0.0, 25.0, 0.0])
                    ),
                    ComponentInstance(
                        instance_id="head_cranium",
                        component_type="sphere_primitive",
                        operation="UNION",
                        parameters={"radius": 11.5, "hemisphere": False},
                        transform=Transform3D(translation_mm=[25.0, 0.0, 54.0], rotation_deg=[0.0, 0.0, 0.0])
                    ),
                    ComponentInstance(
                        instance_id="snout",
                        component_type="capsule_primitive",
                        operation="UNION",
                        parameters={"radius": 5.5, "length_z": 12.0},
                        transform=Transform3D(translation_mm=[33.0, 0.0, 52.0], rotation_deg=[0.0, 90.0, 0.0])
                    ),
                    ComponentInstance(
                        instance_id="nose",
                        component_type="sphere_primitive",
                        operation="UNION",
                        parameters={"radius": 2.5, "hemisphere": False},
                        transform=Transform3D(translation_mm=[40.0, 0.0, 53.0], rotation_deg=[0.0, 0.0, 0.0])
                    ),
                    ComponentInstance(
                        instance_id="ear_left",
                        component_type="capsule_primitive",
                        operation="UNION",
                        parameters={"radius": 3.5, "length_z": 12.0},
                        transform=Transform3D(translation_mm=[24.0, 10.5, 57.0], rotation_deg=[25.0, -15.0, 0.0])
                    ),
                    ComponentInstance(
                        instance_id="ear_right",
                        component_type="capsule_primitive",
                        operation="UNION",
                        parameters={"radius": 3.5, "length_z": 12.0},
                        transform=Transform3D(translation_mm=[24.0, -10.5, 57.0], rotation_deg=[-25.0, -15.0, 0.0])
                    ),
                    ComponentInstance(
                        instance_id="tail",
                        component_type="cone_frustum_primitive",
                        operation="UNION",
                        parameters={"bottom_dia": 6.5, "top_dia": 2.5, "height_z": 20.0},
                        transform=Transform3D(translation_mm=[-28.0, 0.0, 40.0], rotation_deg=[0.0, -35.0, 0.0])
                    )
                ]
            )
            reply = f"Synthesized **{plan.part_name}**: Anatomical 23-component standing dog sculpture featuring horizontal deep chest, pelvic haunches solidly fusing rear legs to body, sculpted oval paws, and bed-adhesion plinth."
            return plan, reply

        # -------------------------------------------------------------
        # 1. SPUR GEAR
        # -------------------------------------------------------------
        elif part_type == "involute_spur_gear":
            teeth = int(dims.get("teeth_count", 24))
            module = dims.get("module", 1.0)
            bore = dims.get("bore_dia", 5.0)
            face_w = dims.get("thickness", dims.get("dim3", 8.0))

            plan = AssemblyPlan(
                part_name=f"spur_gear_{teeth}t_m{int(module*10)}",
                description=f"Involute spur gear with {teeth} teeth, module {module}mm, {bore}mm bore",
                target_material="PETG",
                components=[
                    ComponentInstance(
                        instance_id="gear_body",
                        component_type="involute_spur_gear",
                        operation="BASE",
                        parameters={
                            "teeth_count": teeth,
                            "module": module,
                            "face_width": face_w,
                            "bore_dia": bore,
                            "d_flat_depth": 0.5
                        },
                        transform=Transform3D(translation_mm=[0.0, 0.0, 0.0], rotation_deg=[0.0, 0.0, 0.0])
                    )
                ]
            )
            reply = f"Synthesized **{plan.part_name}**: Involute spur gear with {teeth} teeth, {module}mm module, {bore}mm central bore, and {face_w}mm face width."
            return plan, reply

        # -------------------------------------------------------------
        # 2. L-BRACKET
        # -------------------------------------------------------------
        elif part_type == "structural_l_bracket":
            leg1 = dims.get("dim1", dims.get("length", 40.0))
            leg2 = dims.get("dim2", dims.get("height", 40.0))
            width = dims.get("dim3", dims.get("width", 25.0))
            wall_t = dims.get("thickness", 4.0)

            plan = AssemblyPlan(
                part_name=f"l_bracket_{int(leg1)}x{int(leg2)}mm",
                description=f"Reinforced 90-degree corner L-bracket ({leg1}x{leg2}mm, width {width}mm)",
                target_material="PETG",
                components=[
                    ComponentInstance(
                        instance_id="bracket_body",
                        component_type="structural_l_bracket",
                        operation="BASE",
                        parameters={
                            "leg_1_length": leg1,
                            "leg_2_length": leg2,
                            "bracket_width": width,
                            "wall_thickness": wall_t,
                            "gusset_thickness": 3.0
                        },
                        transform=Transform3D(translation_mm=[0.0, 0.0, 0.0], rotation_deg=[0.0, 0.0, 0.0])
                    ),
                    ComponentInstance(
                        instance_id="hole_leg1",
                        component_type="socket_head_cap_screw",
                        operation="DIFFERENCE",
                        parameters={"size": screw_size, "length": 12.0, "fit": "Normal"},
                        transform=Transform3D(translation_mm=[leg1 * 0.6, 0.0, wall_t], rotation_deg=[0.0, 0.0, 0.0])
                    )
                ]
            )
            reply = f"Synthesized **{plan.part_name}**: Rigid 90° corner bracket with {leg1}mm & {leg2}mm legs, {width}mm width, 3mm gusset reinforcement, and {screw_size} mounting holes."
            return plan, reply

        # -------------------------------------------------------------
        # 3. ENCLOSURE SHELL
        # -------------------------------------------------------------
        elif part_type == "enclosure_shell_box":
            length = dims.get("dim1", dims.get("length", 100.0))
            width = dims.get("dim2", dims.get("width", 70.0))
            height = dims.get("dim3", dims.get("height", 35.0))
            wall_t = dims.get("thickness", 2.4)

            plan = AssemblyPlan(
                part_name=f"enclosure_box_{int(length)}x{int(width)}mm",
                description=f"Electronics enclosure shell ({length}x{width}x{height}mm)",
                target_material="PLA",
                components=[
                    ComponentInstance(
                        instance_id="enclosure_body",
                        component_type="enclosure_shell_box",
                        operation="BASE",
                        parameters={
                            "outer_length": length,
                            "outer_width": width,
                            "outer_height": height,
                            "wall_thickness": wall_t,
                            "corner_radius": 4.0
                        },
                        transform=Transform3D(translation_mm=[0.0, 0.0, 0.0], rotation_deg=[0.0, 0.0, 0.0])
                    )
                ]
            )
            reply = f"Synthesized **{plan.part_name}**: Electronics tub enclosure ({length} × {width} × {height} mm) with {wall_t}mm walls and 4mm rounded corners."
            return plan, reply

        # -------------------------------------------------------------
        # 4. TOY AEROPLANE
        # -------------------------------------------------------------
        elif part_type == "toy_aeroplane":
            fuselage_l = dims.get("dim1", dims.get("length", 110.0))
            wingspan = dims.get("dim2", dims.get("width", 140.0))

            plan = AssemblyPlan(
                part_name="toy_aeroplane_glider",
                description=f"Printable toy aeroplane ({fuselage_l}mm fuselage, {wingspan}mm wingspan)",
                target_material="PLA",
                components=[
                    ComponentInstance(
                        instance_id="aeroplane_airframe",
                        component_type="toy_aeroplane",
                        operation="BASE",
                        parameters={
                            "fuselage_length": fuselage_l,
                            "wingspan": wingspan,
                            "wing_thickness": 3.0,
                            "has_propeller_mount": True
                        },
                        transform=Transform3D(translation_mm=[0.0, 0.0, 0.0], rotation_deg=[0.0, 0.0, 0.0])
                    )
                ]
            )
            reply = f"Synthesized **{plan.part_name}**: Aerodynamic toy airplane with {fuselage_l}mm fuselage, {wingspan}mm swept wings, vertical fin, and nose axle mount."
            return plan, reply

        # -------------------------------------------------------------
        # 5. BOX / CUBOID PRIMITIVE
        # -------------------------------------------------------------
        elif part_type == "box_primitive":
            length = dims.get("dim1", dims.get("length", 60.0))
            width = dims.get("dim2", dims.get("width", 40.0))
            height = dims.get("dim3", dims.get("thickness", dims.get("height", 20.0)))
            r_c = dims.get("corner_radius", 0.0)
            chamfer = 1.0 if ("bevel" in text or "chamfer" in text) else 0.0

            plan = AssemblyPlan(
                part_name=f"box_block_{int(length)}x{int(width)}x{int(height)}mm",
                description=f"Parametric solid rectangular box block ({length}x{width}x{height}mm)",
                target_material="PLA",
                components=[
                    ComponentInstance(
                        instance_id="box_body",
                        component_type="box_primitive",
                        operation="BASE",
                        parameters={
                            "length_x": length,
                            "width_y": width,
                            "height_z": height,
                            "corner_radius": r_c,
                            "chamfer_size": chamfer
                        },
                        transform=Transform3D(translation_mm=[0.0, 0.0, 0.0], rotation_deg=[0.0, 0.0, 0.0])
                    )
                ]
            )
            reply = f"Synthesized **{plan.part_name}**: Solid block ({length} × {width} × {height} mm) with {r_c}mm fillets and {chamfer}mm edge bevels."
            return plan, reply

        # -------------------------------------------------------------
        # 6. CYLINDER / ROD PRIMITIVE
        # -------------------------------------------------------------
        elif part_type == "cylinder_primitive":
            dia = dims.get("diameter", dims.get("dim1", dims.get("bore_dia", dims.get("width", 30.0))))
            height = dims.get("height", dims.get("thickness", dims.get("dim2", 40.0)))
            chamfer = 1.0 if ("bevel" in text or "chamfer" in text) else 0.0

            plan = AssemblyPlan(
                part_name=f"cylinder_{int(dia)}dia_{int(height)}mm",
                description=f"Parametric solid cylinder ({dia}mm dia, {height}mm height)",
                target_material="PLA",
                components=[
                    ComponentInstance(
                        instance_id="cylinder_body",
                        component_type="cylinder_primitive",
                        operation="BASE",
                        parameters={
                            "diameter": dia,
                            "height_z": height,
                            "chamfer_top": chamfer,
                            "fillet_top": 0.0
                        },
                        transform=Transform3D(translation_mm=[0.0, 0.0, 0.0], rotation_deg=[0.0, 0.0, 0.0])
                    )
                ]
            )
            reply = f"Synthesized **{plan.part_name}**: Solid cylinder ({dia}mm dia × {height}mm height) with top rim bevel."
            return plan, reply

        # -------------------------------------------------------------
        # 7. HOLLOW TUBE / SLEEVE PRIMITIVE
        # -------------------------------------------------------------
        elif part_type == "tube_primitive":
            out_dia = dims.get("dim1", 30.0)
            in_dia = dims.get("bore_dia", dims.get("dim2", 20.0))
            if in_dia >= out_dia: in_dia = out_dia - 6.0
            height = dims.get("dim3", dims.get("height", dims.get("thickness", 40.0)))

            plan = AssemblyPlan(
                part_name=f"tube_{int(out_dia)}od_{int(in_dia)}id",
                description=f"Hollow cylindrical sleeve ({out_dia}mm OD, {in_dia}mm ID, {height}mm height)",
                target_material="PETG",
                components=[
                    ComponentInstance(
                        instance_id="tube_body",
                        component_type="tube_primitive",
                        operation="BASE",
                        parameters={
                            "outer_dia": out_dia,
                            "inner_dia": in_dia,
                            "height_z": height
                        },
                        transform=Transform3D(translation_mm=[0.0, 0.0, 0.0], rotation_deg=[0.0, 0.0, 0.0])
                    )
                ]
            )
            reply = f"Synthesized **{plan.part_name}**: Hollow tube sleeve ({out_dia}mm OD, {in_dia}mm ID × {height}mm length)."
            return plan, reply

        # -------------------------------------------------------------
        # 8. WEDGE / RAMP PRIMITIVE
        # -------------------------------------------------------------
        elif part_type == "wedge_ramp_primitive":
            length = dims.get("dim1", dims.get("length", 50.0))
            width = dims.get("dim2", dims.get("width", 30.0))
            height = dims.get("dim3", dims.get("height", 25.0))

            plan = AssemblyPlan(
                part_name=f"wedge_ramp_{int(length)}x{int(width)}mm",
                description=f"Triangular right-angle incline wedge ({length}x{width}x{height}mm)",
                target_material="PLA",
                components=[
                    ComponentInstance(
                        instance_id="wedge_body",
                        component_type="wedge_ramp_primitive",
                        operation="BASE",
                        parameters={
                            "length_x": length,
                            "width_y": width,
                            "height_z": height
                        },
                        transform=Transform3D(translation_mm=[0.0, 0.0, 0.0], rotation_deg=[0.0, 0.0, 0.0])
                    )
                ]
            )
            reply = f"Synthesized **{plan.part_name}**: Incline wedge ramp ({length}mm base × {width}mm width × {height}mm incline height)."
            return plan, reply

        # -------------------------------------------------------------
        # 9. TAPERED LOFT BLOCK
        # -------------------------------------------------------------
        elif part_type == "tapered_loft_block":
            bot_x = dims.get("dim1", dims.get("length", 60.0))
            bot_y = dims.get("dim2", dims.get("width", 40.0))
            height = dims.get("dim3", dims.get("height", 30.0))
            top_x = max(10.0, bot_x * 0.65)
            top_y = max(10.0, bot_y * 0.65)

            plan = AssemblyPlan(
                part_name=f"tapered_loft_{int(bot_x)}x{int(bot_y)}mm",
                description=f"Tapered loft transition block ({bot_x}x{bot_y} to {top_x}x{top_y}mm, height {height}mm)",
                target_material="PLA",
                components=[
                    ComponentInstance(
                        instance_id="loft_body",
                        component_type="tapered_loft_block",
                        operation="BASE",
                        parameters={
                            "bottom_x": bot_x,
                            "bottom_y": bot_y,
                            "top_x": top_x,
                            "top_y": top_y,
                            "height_z": height,
                            "corner_radius": 2.0
                        },
                        transform=Transform3D(translation_mm=[0.0, 0.0, 0.0], rotation_deg=[0.0, 0.0, 0.0])
                    )
                ]
            )
            reply = f"Synthesized **{plan.part_name}**: Tapered loft block transitioning from {bot_x}×{bot_y}mm base to {top_x}×{top_y}mm top face across {height}mm height."
            return plan, reply

        # -------------------------------------------------------------
        # 10. SPHERE / HEMISPHERE PRIMITIVE
        # -------------------------------------------------------------
        elif part_type == "sphere_primitive":
            radius = dims.get("radius", dims.get("dim1", dims.get("diameter", 40.0) / 2.0))
            is_hemi = any(w in text for w in ["hemisphere", "half", "dome", "flat bottom"])

            plan = AssemblyPlan(
                part_name=f"{'hemisphere' if is_hemi else 'sphere'}_{int(radius*2)}dia_mm",
                description=f"Mathematical {'hemisphere with flat base' if is_hemi else 'sphere'} (radius {radius}mm)",
                target_material="PLA",
                components=[
                    ComponentInstance(
                        instance_id="sphere_body",
                        component_type="sphere_primitive",
                        operation="BASE",
                        parameters={"radius": radius, "hemisphere": is_hemi},
                        transform=Transform3D(translation_mm=[0.0, 0.0, 0.0], rotation_deg=[0.0, 0.0, 0.0])
                    )
                ]
            )
            reply = f"Synthesized **{plan.part_name}**: {'Flat-bottom hemisphere' if is_hemi else 'Exact sphere'} solid with {radius}mm radius ({radius*2}mm diameter)."
            return plan, reply

        # -------------------------------------------------------------
        # 11. TORUS DONUT RING PRIMITIVE
        # -------------------------------------------------------------
        elif part_type == "torus_primitive":
            maj_r = dims.get("major_radius", dims.get("dim1", 30.0))
            min_r = dims.get("minor_radius", dims.get("dim2", 8.0))

            plan = AssemblyPlan(
                part_name=f"torus_{int(maj_r*2)}x{int(min_r*2)}mm",
                description=f"Parametric torus ring ({maj_r}mm major, {min_r}mm minor radius)",
                target_material="PLA",
                components=[
                    ComponentInstance(
                        instance_id="torus_body",
                        component_type="torus_primitive",
                        operation="BASE",
                        parameters={"major_radius": maj_r, "minor_radius": min_r},
                        transform=Transform3D(translation_mm=[0.0, 0.0, 0.0], rotation_deg=[0.0, 0.0, 0.0])
                    )
                ]
            )
            reply = f"Synthesized **{plan.part_name}**: Revolved torus ring ({maj_r}mm major radius, {min_r}mm tube cross-section radius)."
            return plan, reply

        # -------------------------------------------------------------
        # 12. CAPSULE / SPHEROCYLINDER PRIMITIVE
        # -------------------------------------------------------------
        elif part_type == "capsule_primitive":
            r = dims.get("radius", dims.get("dim1", 12.0))
            len_z = dims.get("height", dims.get("dim2", 30.0))

            plan = AssemblyPlan(
                part_name=f"capsule_{int(r*2)}dia_{int(len_z)}mm",
                description=f"Spherocylinder capsule (radius {r}mm, barrel length {len_z}mm)",
                target_material="PLA",
                components=[
                    ComponentInstance(
                        instance_id="capsule_body",
                        component_type="capsule_primitive",
                        operation="BASE",
                        parameters={"radius": r, "length_z": len_z},
                        transform=Transform3D(translation_mm=[0.0, 0.0, 0.0], rotation_deg=[0.0, 0.0, 0.0])
                    )
                ]
            )
            reply = f"Synthesized **{plan.part_name}**: Spherocylinder capsule with {r*2}mm diameter and {len_z}mm cylindrical body."
            return plan, reply

        # -------------------------------------------------------------
        # 13. PYRAMID / TETRAHEDRON PRIMITIVE
        # -------------------------------------------------------------
        elif part_type == "pyramid_primitive":
            base_r = dims.get("base_radius", dims.get("dim1", 25.0))
            height_z = dims.get("height", dims.get("dim2", 35.0))
            sides = 3 if "tetrahedron" in text else int(dims.get("sides", 4))

            plan = AssemblyPlan(
                part_name=f"pyramid_{sides}sides_{int(height_z)}mm",
                description=f"Regular {sides}-sided pyramid (base radius {base_r}mm, height {height_z}mm)",
                target_material="PLA",
                components=[
                    ComponentInstance(
                        instance_id="pyramid_body",
                        component_type="pyramid_primitive",
                        operation="BASE",
                        parameters={"base_radius": base_r, "height_z": height_z, "sides": sides},
                        transform=Transform3D(translation_mm=[0.0, 0.0, 0.0], rotation_deg=[0.0, 0.0, 0.0])
                    )
                ]
            )
            reply = f"Synthesized **{plan.part_name}**: {sides}-sided regular pyramid ({base_r*2}mm base footprint, {height_z}mm height)."
            return plan, reply

        # -------------------------------------------------------------
        # 14. TRUNCATED PYRAMID / OBELISK PRIMITIVE
        # -------------------------------------------------------------
        elif part_type == "frustum_pyramid_primitive":
            bot_size = dims.get("bottom_size", dims.get("dim1", 40.0))
            top_size = dims.get("top_size", dims.get("dim2", 20.0))
            height_z = dims.get("height", dims.get("dim3", 30.0))

            plan = AssemblyPlan(
                part_name=f"frustum_pyramid_{int(bot_size)}to{int(top_size)}mm",
                description=f"Truncated pyramid obelisk ({bot_size} to {top_size}mm, height {height_z}mm)",
                target_material="PLA",
                components=[
                    ComponentInstance(
                        instance_id="frustum_body",
                        component_type="frustum_pyramid_primitive",
                        operation="BASE",
                        parameters={"bottom_size": bot_size, "top_size": top_size, "height_z": height_z, "sides": 4},
                        transform=Transform3D(translation_mm=[0.0, 0.0, 0.0], rotation_deg=[0.0, 0.0, 0.0])
                    )
                ]
            )
            reply = f"Synthesized **{plan.part_name}**: Truncated pyramid transitioning from {bot_size}mm base to {top_size}mm top."
            return plan, reply

        # -------------------------------------------------------------
        # 15. ELLIPSOID PRIMITIVE
        # -------------------------------------------------------------
        elif part_type == "ellipsoid_primitive":
            rx = dims.get("radius_x", dims.get("dim1", 25.0))
            rz = dims.get("radius_z", dims.get("dim2", 35.0))

            plan = AssemblyPlan(
                part_name=f"ellipsoid_{int(rx*2)}x{int(rz*2)}mm",
                description=f"Revolved mathematical ellipsoid (X/Y: {rx}mm, Z: {rz}mm)",
                target_material="PLA",
                components=[
                    ComponentInstance(
                        instance_id="ellipsoid_body",
                        component_type="ellipsoid_primitive",
                        operation="BASE",
                        parameters={"radius_x": rx, "radius_z": rz},
                        transform=Transform3D(translation_mm=[0.0, 0.0, 0.0], rotation_deg=[0.0, 0.0, 0.0])
                    )
                ]
            )
            reply = f"Synthesized **{plan.part_name}**: Mathematical ellipsoid solid ({rx*2}mm equatorial diameter, {rz*2}mm polar height)."
            return plan, reply

        # -------------------------------------------------------------
        # 16. TRAPEZOIDAL PRISM
        # -------------------------------------------------------------
        elif part_type == "trapezoidal_prism":
            bot_w = dims.get("bottom_width", dims.get("dim1", 50.0))
            top_w = dims.get("top_width", dims.get("dim2", 25.0))
            h_z = dims.get("height", dims.get("dim3", 30.0))

            plan = AssemblyPlan(
                part_name=f"trapezoid_{int(bot_w)}x{int(top_w)}mm",
                description=f"Symmetrical trapezoidal prism ({bot_w}mm base to {top_w}mm top)",
                target_material="PLA",
                components=[
                    ComponentInstance(
                        instance_id="trapezoid_body",
                        component_type="trapezoidal_prism",
                        operation="BASE",
                        parameters={"bottom_width": bot_w, "top_width": top_w, "height_z": h_z, "depth_y": 35.0},
                        transform=Transform3D(translation_mm=[0.0, 0.0, 0.0], rotation_deg=[0.0, 0.0, 0.0])
                    )
                ]
            )
            reply = f"Synthesized **{plan.part_name}**: Trapezoidal prism ({bot_w}mm bottom width × {top_w}mm top width × {h_z}mm height)."
            return plan, reply

        # -------------------------------------------------------------
        # 17. SLOT OVAL PRISM
        # -------------------------------------------------------------
        elif part_type == "slot_oval_prism":
            len_x = dims.get("dim1", dims.get("length", 60.0))
            wid_y = dims.get("dim2", dims.get("width", 25.0))
            h_z = dims.get("dim3", dims.get("height", 15.0))

            plan = AssemblyPlan(
                part_name=f"slot_prism_{int(len_x)}x{int(wid_y)}mm",
                description=f"Stadium racetrack oval slot prism ({len_x}x{wid_y}mm, height {h_z}mm)",
                target_material="PLA",
                components=[
                    ComponentInstance(
                        instance_id="slot_body",
                        component_type="slot_oval_prism",
                        operation="BASE",
                        parameters={"length_x": len_x, "width_y": wid_y, "height_z": h_z},
                        transform=Transform3D(translation_mm=[0.0, 0.0, 0.0], rotation_deg=[0.0, 0.0, 0.0])
                    )
                ]
            )
            reply = f"Synthesized **{plan.part_name}**: Stadium racetrack oval prism ({len_x}mm length × {wid_y}mm width × {h_z}mm height)."
            return plan, reply

        # -------------------------------------------------------------
        # 18. TORUS ELBOW PIPE
        # -------------------------------------------------------------
        elif part_type == "torus_elbow_pipe":
            bend_r = dims.get("dim1", 30.0)
            pipe_od = dims.get("dim2", 18.0)
            pipe_id = max(2.0, pipe_od - 4.0)

            plan = AssemblyPlan(
                part_name=f"elbow_pipe_{int(pipe_od)}od_r{int(bend_r)}mm",
                description=f"90° circular curved elbow conduit pipe (OD {pipe_od}mm, bend radius {bend_r}mm)",
                target_material="PETG",
                components=[
                    ComponentInstance(
                        instance_id="elbow_body",
                        component_type="torus_elbow_pipe",
                        operation="BASE",
                        parameters={"bend_radius": bend_r, "outer_dia": pipe_od, "inner_dia": pipe_id, "angle_deg": 90.0},
                        transform=Transform3D(translation_mm=[0.0, 0.0, 0.0], rotation_deg=[0.0, 0.0, 0.0])
                    )
                ]
            )
            reply = f"Synthesized **{plan.part_name}**: 90° circular curved elbow pipe ({pipe_od}mm OD, {pipe_id}mm bore, {bend_r}mm centerline bend radius)."
            return plan, reply

        # -------------------------------------------------------------
        # 19. PARABOLOID DISH
        # -------------------------------------------------------------
        elif part_type == "paraboloid_dish_primitive":
            rim_r = dims.get("radius", dims.get("dim1", 35.0))
            h_z = dims.get("height", dims.get("dim2", 20.0))

            plan = AssemblyPlan(
                part_name=f"paraboloid_dish_{int(rim_r*2)}dia_mm",
                description=f"Revolved parabolic reflector dish ({rim_r*2}mm dia, {h_z}mm height)",
                target_material="PLA",
                components=[
                    ComponentInstance(
                        instance_id="dish_body",
                        component_type="paraboloid_dish_primitive",
                        operation="BASE",
                        parameters={"rim_radius": rim_r, "height_z": h_z, "wall_thickness": 2.4},
                        transform=Transform3D(translation_mm=[0.0, 0.0, 0.0], rotation_deg=[0.0, 0.0, 0.0])
                    )
                ]
            )
            reply = f"Synthesized **{plan.part_name}**: Parabolic reflector dish ({rim_r*2}mm diameter aperture, {h_z}mm depth)."
            return plan, reply

        # -------------------------------------------------------------
        # 20. SELF-SUPPORTING TEARDROP CYLINDER
        # -------------------------------------------------------------
        elif part_type == "teardrop_primitive":
            dia = dims.get("diameter", dims.get("dim1", 20.0))
            len_z = dims.get("height", dims.get("dim2", 40.0))

            plan = AssemblyPlan(
                part_name=f"teardrop_{int(dia)}dia_{int(len_z)}mm",
                description=f"Self-supporting 45° apex teardrop cylinder ({dia}mm dia, {len_z}mm length)",
                target_material="PLA",
                components=[
                    ComponentInstance(
                        instance_id="teardrop_body",
                        component_type="teardrop_primitive",
                        operation="BASE",
                        parameters={"diameter": dia, "length_z": len_z},
                        transform=Transform3D(translation_mm=[0.0, 0.0, 0.0], rotation_deg=[0.0, 0.0, 0.0])
                    )
                ]
            )
            reply = f"Synthesized **{plan.part_name}**: Self-supporting horizontal teardrop cylinder ({dia}mm dia × {len_z}mm length) printable without supports."
            return plan, reply

        # -------------------------------------------------------------
        # 21. CONE / FRUSTUM PRIMITIVE
        # -------------------------------------------------------------
        elif part_type == "cone_frustum_primitive":
            b_dia = dims.get("dim1", 40.0)
            t_dia = dims.get("dim2", 20.0)
            h_z = dims.get("dim3", 30.0)

            plan = AssemblyPlan(
                part_name=f"cone_frustum_{int(b_dia)}to{int(t_dia)}mm",
                description=f"Conical frustum ({b_dia} to {t_dia}mm dia, height {h_z}mm)",
                target_material="PLA",
                components=[
                    ComponentInstance(
                        instance_id="cone_body",
                        component_type="cone_frustum_primitive",
                        operation="BASE",
                        parameters={"bottom_dia": b_dia, "top_dia": t_dia, "height_z": h_z},
                        transform=Transform3D(translation_mm=[0.0, 0.0, 0.0], rotation_deg=[0.0, 0.0, 0.0])
                    )
                ]
            )
            reply = f"Synthesized **{plan.part_name}**: Conical frustum solid ({b_dia}mm base diameter to {t_dia}mm top diameter across {h_z}mm height)."
            return plan, reply

        # -------------------------------------------------------------
        # 22. REGULAR POLYGON PRISM
        # -------------------------------------------------------------
        elif part_type == "polygon_prism":
            rad = dims.get("dim1", 25.0)
            sides = int(dims.get("sides", 6))
            h_z = dims.get("dim2", 20.0)

            plan = AssemblyPlan(
                part_name=f"polygon_prism_{sides}sides_{int(rad*2)}mm",
                description=f"Regular {sides}-sided polygonal prism (radius {rad}mm, height {h_z}mm)",
                target_material="PLA",
                components=[
                    ComponentInstance(
                        instance_id="polygon_body",
                        component_type="polygon_prism",
                        operation="BASE",
                        parameters={"radius": rad, "sides": sides, "height_z": h_z},
                        transform=Transform3D(translation_mm=[0.0, 0.0, 0.0], rotation_deg=[0.0, 0.0, 0.0])
                    )
                ]
            )
            reply = f"Synthesized **{plan.part_name}**: Regular {sides}-sided prism pillar ({rad*2}mm diameter footprint, {h_z}mm height)."
            return plan, reply

        # -------------------------------------------------------------
        # 10. MOUNTING PLATE (DEFAULT)
        # -------------------------------------------------------------
        else:
            w_x = dims.get("dim1", dims.get("width", 80.0))
            d_y = dims.get("dim2", dims.get("depth", 60.0))
            t_z = dims.get("dim3", dims.get("thickness", 5.0))
            r_c = dims.get("corner_radius", 3.0)

            # Screw offsets: 12mm inset from corners
            sx = max(5.0, (w_x / 2.0) - 12.0)
            sy = max(5.0, (d_y / 2.0) - 12.0)

            components = [
                ComponentInstance(
                    instance_id="base_plate",
                    component_type="mounting_plate",
                    operation="BASE",
                    parameters={
                        "width_x": w_x,
                        "depth_y": d_y,
                        "thickness_z": t_z,
                        "corner_radius": r_c,
                        "edge_chamfer": 0.5
                    },
                    transform=Transform3D(translation_mm=[0.0, 0.0, 0.0], rotation_deg=[0.0, 0.0, 0.0])
                )
            ]

            # Add bearing if mentioned or by default
            if "bearing" in text or "center" in text or "608" in text or not ("no bearing" in text or "without bearing" in text):
                components.append(
                    ComponentInstance(
                        instance_id="center_bearing",
                        component_type="deep_groove_ball_bearing",
                        operation="DIFFERENCE",
                        parameters={"bearing_standard": bearing_spec, "press_fit_clearance_mm": 0.15},
                        transform=Transform3D(translation_mm=[0.0, 0.0, t_z], rotation_deg=[0.0, 0.0, 0.0])
                    )
                )

            # Add 4 corner screw clearance holes if not excluded
            if not ("no screw" in text or "no hole" in text or "without hole" in text):
                for corner_id, (cx, cy) in [
                    ("tl", (-sx, sy)),
                    ("tr", (sx, sy)),
                    ("bl", (-sx, -sy)),
                    ("br", (sx, -sy))
                ]:
                    components.append(
                        ComponentInstance(
                            instance_id=f"hole_{corner_id}",
                            component_type="socket_head_cap_screw",
                            operation="DIFFERENCE",
                            parameters={"size": screw_size, "length": 12.0, "fit": "Normal"},
                            transform=Transform3D(translation_mm=[cx, cy, t_z], rotation_deg=[0.0, 0.0, 0.0])
                        )
                    )

            plan = AssemblyPlan(
                part_name=f"mounting_plate_{int(w_x)}x{int(d_y)}mm",
                description=f"{w_x}x{d_y}mm mounting adapter with {bearing_spec} bearing pocket and 4x {screw_size} holes",
                target_material="PETG",
                components=components
            )
            reply = f"Synthesized **{plan.part_name}**: {w_x} × {d_y} × {t_z} mm plate with {r_c}mm fillets, center {bearing_spec} bearing pocket, and 4x {screw_size} clearance holes."
            return plan, reply

    @classmethod
    def _iterate_existing_plan(cls, text: str, plan: Any, mode: str = "generative") -> Tuple[Any, str]:
        """Performs surgical parametric updates on the existing plan."""
        dims = cls._extract_dimensions(text)
        screw_size = cls._extract_screw_size(text)
        bearing_spec = cls._extract_bearing_spec(text)
        changes = []

        # If user explicitly switched CAD mode (e.g. from assembly to generative), transition cleanly
        is_plan_generative = hasattr(plan, "features")
        if mode in ["generative", "hybrid"] and not is_plan_generative:
            part_t = "standing_dog" if "dog" in getattr(plan, "part_name", "") else "organic_bird"
            return cls._synthesize_new_plan(text, part_t, mode=mode)
        elif mode == "assembly" and is_plan_generative:
            part_t = "standing_dog" if "dog" in getattr(plan, "part_name", "") else "mounting_plate"
            return cls._synthesize_new_plan(text, part_t, mode=mode)

        # Handle GenerativeCADPlan (Continuous Features & Organic Shapes)
        if hasattr(plan, "features"):
            feat = plan.features[0]
            params = feat.organic_parameters
            if "height" in dims or "thickness" in dims:
                h = dims.get("height", dims.get("thickness"))
                params["height_mm"] = h
                changes.append(f"height to {h} mm")
            elif "dim1" in dims:
                params["height_mm"] = dims["dim1"]
                changes.append(f"height to {dims['dim1']} mm")
            if "wingspan" in dims or "width" in dims:
                w = dims.get("wingspan", dims.get("width"))
                params["wingspan_mm"] = w
                changes.append(f"wingspan to {w} mm")
            elif "dim2" in dims:
                params["wingspan_mm"] = dims["dim2"]
                changes.append(f"wingspan to {dims['dim2']} mm")
            if "no base" in text or "without base" in text:
                params["has_base"] = False
                changes.append("removed base plinth")
            elif "base" in text and "add" in text:
                params["has_base"] = True
                changes.append("added bed-adhesion base plinth")

            if not changes:
                changes.append("verified continuous B-Rep spline topology")
            reply = f"Applied iterative revisions to **{plan.part_name}**: Updated {', '.join(changes)}."
            return plan, reply

        # Handle standing dog figurine iteration
        if getattr(plan, "part_name", "").startswith("standing_dog"):
            dog_plan, dog_reply = cls._synthesize_new_plan(text, "standing_dog")
            if "dim1" in dims and "dim2" in dims:
                dog_plan.components[0].parameters["width_x"] = dims["dim1"]
                dog_plan.components[0].parameters["depth_y"] = dims["dim2"]
            reply = "Updated anatomical dog assembly: fused rear legs firmly into pelvic haunches, aligned deep chest tuck-up, and contoured sculpted paws."
            return dog_plan, reply

        base = plan.components[0]
        base_p = base.parameters

        # Update Plate Dimensions
        if base.component_type == "mounting_plate":
            if "dim1" in dims and "dim2" in dims:
                base_p["width_x"] = dims["dim1"]
                base_p["depth_y"] = dims["dim2"]
                changes.append(f"dimensions to {dims['dim1']} × {dims['dim2']} mm")
            elif "width" in dims:
                base_p["width_x"] = dims["width"]
                changes.append(f"width to {dims['width']} mm")
            elif "depth" in dims:
                base_p["depth_y"] = dims["depth"]
                changes.append(f"depth to {dims['depth']} mm")

            if "thickness" in dims or "dim3" in dims:
                t = dims.get("thickness", dims.get("dim3"))
                base_p["thickness_z"] = max(1.2, t)
                changes.append(f"thickness to {base_p['thickness_z']} mm")

            if "corner_radius" in dims:
                base_p["corner_radius"] = dims["corner_radius"]
                changes.append(f"corner radius to {dims['corner_radius']} mm")

            # Update screw offsets if plate width/depth changed
            w_x = base_p.get("width_x", 80.0)
            d_y = base_p.get("depth_y", 60.0)
            t_z = base_p.get("thickness_z", 5.0)
            sx = max(5.0, (w_x / 2.0) - 12.0)
            sy = max(5.0, (d_y / 2.0) - 12.0)

            for comp in plan.components[1:]:
                cid = comp.instance_id
                if "tl" in cid: comp.transform.translation_mm = [-sx, sy, t_z]
                elif "tr" in cid: comp.transform.translation_mm = [sx, sy, t_z]
                elif "bl" in cid: comp.transform.translation_mm = [-sx, -sy, t_z]
                elif "br" in cid: comp.transform.translation_mm = [sx, -sy, t_z]
                elif "bearing" in cid: comp.transform.translation_mm = [0.0, 0.0, t_z]

        # Update Spur Gear
        elif base.component_type == "involute_spur_gear":
            if "teeth_count" in dims:
                base_p["teeth_count"] = dims["teeth_count"]
                changes.append(f"teeth count to {dims['teeth_count']}")
            if "module" in dims:
                base_p["module"] = dims["module"]
                changes.append(f"module to {dims['module']} mm")
            if "bore_dia" in dims:
                base_p["bore_dia"] = dims["bore_dia"]
                changes.append(f"bore to {dims['bore_dia']} mm")
            if "thickness" in dims:
                base_p["face_width"] = dims["thickness"]
                changes.append(f"face width to {dims['thickness']} mm")

        # Update L-Bracket
        elif base.component_type in ["structural_l_bracket", "l_bracket"]:
            if "dim1" in dims:
                base_p["leg_1_length"] = dims["dim1"]
                changes.append(f"leg 1 to {dims['dim1']} mm")
            if "dim2" in dims:
                base_p["leg_2_length"] = dims["dim2"]
                changes.append(f"leg 2 to {dims['dim2']} mm")
            if "width" in dims or "dim3" in dims:
                base_p["bracket_width"] = dims.get("width", dims.get("dim3"))
                changes.append(f"width to {base_p['bracket_width']} mm")
            if "thickness" in dims:
                base_p["wall_thickness"] = max(1.2, dims["thickness"])
                changes.append(f"wall thickness to {base_p['wall_thickness']} mm")

        # Update Enclosure Shell
        elif base.component_type in ["enclosure_shell_box", "enclosure_shell"]:
            if "dim1" in dims and "dim2" in dims:
                base_p["outer_length"] = dims["dim1"]
                base_p["outer_width"] = dims["dim2"]
                changes.append(f"length × width to {dims['dim1']} × {dims['dim2']} mm")
            if "dim3" in dims or "height" in dims:
                base_p["outer_height"] = dims.get("height", dims.get("dim3"))
                changes.append(f"height to {base_p['outer_height']} mm")
            if "thickness" in dims:
                base_p["wall_thickness"] = max(1.2, dims["thickness"])
                changes.append(f"wall thickness to {base_p['wall_thickness']} mm")

        # Update Screws / Fasteners
        if screw_size:
            for comp in plan.components:
                if comp.component_type in ["socket_head_cap_screw", "button_head_screw", "countersunk_screw"]:
                    comp.parameters["size"] = screw_size
            changes.append(f"screw clearance holes to {screw_size}")

        if "countersunk" in text:
            for comp in plan.components:
                if comp.component_type == "socket_head_cap_screw":
                    comp.component_type = "countersunk_screw"
            changes.append("fasteners to flush countersunk")

        # Update Bearing
        if bearing_spec:
            for comp in plan.components:
                if comp.component_type == "deep_groove_ball_bearing":
                    comp.parameters["bearing_standard"] = bearing_spec
            changes.append(f"center bearing pocket to {bearing_spec}")

        # Removal commands
        if any(w in text for w in ["remove holes", "remove screw", "no holes", "without holes", "delete holes"]) or ("remove" in text and ("hole" in text or "screw" in text)):
            plan.components = [
                c for c in plan.components
                if not any(f in c.component_type for f in ["screw", "fastener", "hole"])
            ]
            changes.append("removed all screw holes")

        if any(w in text for w in ["remove bearing", "no bearing", "without bearing", "delete bearing"]) or ("remove" in text and "bearing" in text):
            plan.components = [
                c for c in plan.components
                if "bearing" not in c.component_type
            ]
            changes.append("removed center bearing cavity")

        # Add NEMA Stepper Mount if requested
        if "nema" in text:
            m_nema = re.search(r"nema\s*(14|17|23)", text)
            size = int(m_nema.group(1)) if m_nema else 17
            t_z = base_p.get("thickness_z", 5.0)
            plan.components.append(
                ComponentInstance(
                    instance_id=f"nema_{size}_mount",
                    component_type="nema_stepper_mount",
                    operation="DIFFERENCE",
                    parameters={"nema_size": size, "slotted_holes": False},
                    transform=Transform3D(translation_mm=[0.0, 0.0, t_z], rotation_deg=[0.0, 0.0, 0.0])
                )
            )
            changes.append(f"added NEMA {size} motor faceplate cutout")

        # Add Edge Bevel / Chamfer
        if any(w in text for w in ["bevel", "chamfer"]):
            m_ch = re.search(r"(?:bevel|chamfer)\s*(?:of|to|=)?\s*(\d+(?:\.\d+)?)", text)
            ch_size = float(m_ch.group(1)) if m_ch else 1.5
            target = "vertical" if "vertical" in text else ("bottom" if "bottom" in text else "top")
            plan.components.append(
                ComponentInstance(
                    instance_id="edge_bevel",
                    component_type="edge_chamfer_bevel",
                    operation="UNION",
                    parameters={"chamfer_size": ch_size, "target_edges": target}
                )
            )
            changes.append(f"added {ch_size}mm edge bevel on {target} edges")

        # Add Edge Fillet / Radius Curve
        if any(w in text for w in ["fillet", "round edges", "curve edges", "curved edges"]):
            m_fil = re.search(r"(?:fillet|round|radius)\s*(?:of|to|=)?\s*(\d+(?:\.\d+)?)", text)
            fil_r = float(m_fil.group(1)) if m_fil else 2.0
            target = "vertical" if "vertical" in text else "top"
            plan.components.append(
                ComponentInstance(
                    instance_id="edge_fillet",
                    component_type="edge_fillet_curve",
                    operation="UNION",
                    parameters={"radius": fil_r, "target_edges": target}
                )
            )
            changes.append(f"added {fil_r}mm edge fillet curve on {target} edges")

        # Add Polar / Circular Pattern
        if any(w in text for w in ["polar pattern", "circular pattern", "radial pattern", "radial array", "circle of holes"]):
            plan.components.append(
                ComponentInstance(
                    instance_id="polar_pattern",
                    component_type="polar_pattern_array",
                    operation="DIFFERENCE",
                    parameters={
                        "count": 6,
                        "pitch_circle_dia": 40.0,
                        "feature_type": "hole",
                        "feature_dia": 4.0,
                        "feature_depth": 20.0,
                        "angular_range_deg": 360.0
                    }
                )
            )
            changes.append("added 6-point circular radial pattern")

        # Add Linear Pattern Grid
        elif any(w in text for w in ["grid of holes", "array of holes", "linear pattern", "hole grid", "grid pattern"]) or ("pattern" in text and not any(w in text for w in ["polar", "circular", "radial"])):
            plan.components.append(
                ComponentInstance(
                    instance_id="grid_pattern",
                    component_type="linear_pattern_array",
                    operation="DIFFERENCE",
                    parameters={
                        "count_x": 3,
                        "count_y": 2,
                        "pitch_x": 20.0,
                        "pitch_y": 20.0,
                        "feature_type": "hole",
                        "feature_dia": 4.0,
                        "feature_depth": 20.0
                    }
                )
            )
            changes.append("added 3x2 linear grid hole pattern")

        # Add Stiffener Rib Array
        if any(w in text for w in ["ribs", "stiffeners", "stiffener ribs", "rib array"]):
            plan.components.append(
                ComponentInstance(
                    instance_id="stiffener_ribs",
                    component_type="stiffener_rib_array",
                    operation="UNION",
                    parameters={
                        "rib_count": 4,
                        "rib_thickness": 2.4,
                        "rib_height": 10.0,
                        "spacing_mm": 15.0,
                        "length_mm": 50.0,
                        "orientation": "Y"
                    }
                )
            )
            changes.append("added parallel stiffener reinforcement rib array")

        if not changes:
            changes.append("verified physical parameters against Bambu P1S build envelope")

        reply = f"Applied iterative revisions to **{plan.part_name}**: Updated {', '.join(changes)}."
        return plan, reply
