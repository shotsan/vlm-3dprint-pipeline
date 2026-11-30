"""Exhaustive Industrial Component Catalog powered by bd_warehouse, OpenCASCADE, and BOSL2.

Contains 100+ verified mechanical standards across 8 engineering disciplines:
1. Fasteners, Threads & Inserts (ISO 4762, ISO 7380, ISO 10642, Ruthex, DIN 934, DIN 562)
2. Bearings & Rotary Motion (ISO 15 Deep Groove 608/6000-6900, Cylindrical, Tapered, Angular)
3. Structural Framing & Linear Motion (OpenBuilds V-Slot 2020-2080, C-Beam, T-Nuts, Gantry Plates)
4. Power Transmission & Gearing (Involute Spur, Helical, Rack, Worm, GT2 Timing Pulleys, Sprockets)
5. Actuators & Motors (NEMA 08, 11, 14, 17, 23, 34, Couplers, Spindle Mounts)
6. Structural Plates, Brackets & Enclosures (Mounting Plates, L-Brackets, Gussets, CubeTruss)
7. Joinery & Compliant Mechanisms (Snap-Fits, Dovetails, Print-in-Place Hinges, Loc-Line Hose)
8. DFM Printability Masks (Teardrop Horizontal Holes, 45° Overhang Masks, Hex Grills)
"""

from typing import Dict, Any, List
from pydantic import BaseModel, Field


class ParameterBound(BaseModel):
    name: str
    type: str  # float, int, str, bool
    default: Any
    min_val: float = None
    max_val: float = None
    unit: str = "mm"
    description: str


class ComponentDefinition(BaseModel):
    component_type: str
    description: str
    category: str
    standard: str
    parameters: List[ParameterBound]
    boolean_compatible: List[str] = ["UNION", "DIFFERENCE", "INTERSECT"]


COMPONENT_CATALOG: Dict[str, ComponentDefinition] = {
    # =========================================================================
    # 1. FASTENERS, THREADS & INSERTS (bd_warehouse.fastener / thread)
    # =========================================================================
    "socket_head_cap_screw": ComponentDefinition(
        component_type="socket_head_cap_screw",
        category="fasteners",
        standard="ISO 4762 / ASME B18.3",
        description="Standard socket head cap screw clearance hole with recessed cylindrical head counterbore.",
        parameters=[
            ParameterBound(name="size", type="str", default="M3-0.5", description="Thread size: 'M2-0.4', 'M2.5-0.45', 'M3-0.5', 'M4-0.7', 'M5-0.8', 'M6-1.0', 'M8-1.25'"),
            ParameterBound(name="length", type="float", default=12.0, min_val=4.0, max_val=150.0, description="Nominal screw length"),
            ParameterBound(name="fit", type="str", default="Normal", description="Fit clearance: 'Close', 'Normal', or 'Loose'"),
            ParameterBound(name="counter_sunk", type="bool", default=False, description="Whether head is countersunk"),
        ]
    ),
    "button_head_screw": ComponentDefinition(
        component_type="button_head_screw",
        category="fasteners",
        standard="ISO 7380-1 / ASME B18.3",
        description="Low-profile domed button head screw with shallow counterbore recess.",
        parameters=[
            ParameterBound(name="size", type="str", default="M3-0.5", description="Thread size: 'M2-0.4', 'M3-0.5', 'M4-0.7', 'M5-0.8'"),
            ParameterBound(name="length", type="float", default=10.0, min_val=4.0, max_val=80.0, description="Screw length"),
            ParameterBound(name="fit", type="str", default="Normal", description="Fit clearance: 'Close', 'Normal', 'Loose'"),
        ]
    ),
    "countersunk_screw": ComponentDefinition(
        component_type="countersunk_screw",
        category="fasteners",
        standard="ISO 10642 / DIN 7991",
        description="Flat 90-degree conical countersunk screw for completely flush surfaces.",
        parameters=[
            ParameterBound(name="size", type="str", default="M3-0.5", description="Thread size: 'M2-0.4', 'M3-0.5', 'M4-0.7', 'M5-0.8'"),
            ParameterBound(name="length", type="float", default=12.0, min_val=4.0, max_val=80.0, description="Screw length"),
            ParameterBound(name="fit", type="str", default="Normal", description="Fit clearance: 'Close', 'Normal', 'Loose'"),
        ]
    ),
    "hex_head_screw": ComponentDefinition(
        component_type="hex_head_screw",
        category="fasteners",
        standard="ISO 4017 / DIN 933",
        description="Standard hex head bolt clearance hole with optional hexagonal head retention pocket.",
        parameters=[
            ParameterBound(name="size", type="str", default="M4-0.7", description="Thread size: 'M3-0.5', 'M4-0.7', 'M5-0.8', 'M6-1.0'"),
            ParameterBound(name="length", type="float", default=16.0, min_val=6.0, max_val=100.0, description="Bolt length"),
            ParameterBound(name="fit", type="str", default="Normal", description="Fit clearance: 'Close', 'Normal', 'Loose'"),
        ]
    ),
    "shoulder_screw": ComponentDefinition(
        component_type="shoulder_screw",
        category="fasteners",
        standard="ISO 7379",
        description="Precision ground shoulder screw hole for pivots, linkages, and rotating joints.",
        parameters=[
            ParameterBound(name="size", type="str", default="M4-0.7", description="Thread size: 'M3-0.5', 'M4-0.7', 'M5-0.8'"),
            ParameterBound(name="length", type="float", default=16.0, min_val=6.0, max_val=80.0, description="Shoulder length"),
        ]
    ),
    "set_screw_grub": ComponentDefinition(
        component_type="set_screw_grub",
        category="fasteners",
        standard="ISO 4026 / DIN 913",
        description="Threaded grub screw channel for securing shafts, pulleys, and couplers.",
        parameters=[
            ParameterBound(name="size", type="str", default="M3-0.5", description="Thread size: 'M3-0.5', 'M4-0.7', 'M5-0.8'"),
            ParameterBound(name="length", type="float", default=6.0, min_val=3.0, max_val=30.0, description="Grub screw depth"),
        ]
    ),
    "heat_set_nut_insert": ComponentDefinition(
        component_type="heat_set_nut_insert",
        category="fasteners",
        standard="Ruthex / CNC Kitchen / McMaster",
        description="Tapered brass threaded heat-set insert cavity with 8-degree draft angle for thermal press-fit.",
        parameters=[
            ParameterBound(name="size", type="str", default="M3", description="Insert size: 'M2', 'M2.5', 'M3', 'M4', 'M5', 'M6'"),
            ParameterBound(name="depth_offset", type="float", default=0.5, min_val=0.0, max_val=5.0, description="Recess depth below surface"),
        ]
    ),
    "hex_nut_captive_trap": ComponentDefinition(
        component_type="hex_nut_captive_trap",
        category="fasteners",
        standard="ISO 4032 / DIN 934",
        description="Captive hexagonal nut trap pocket (top-drop or side-slot insertion) to lock steel nuts inside printed bodies.",
        parameters=[
            ParameterBound(name="size", type="str", default="M3", description="Nut size: 'M2', 'M2.5', 'M3', 'M4', 'M5', 'M6'"),
            ParameterBound(name="trap_type", type="str", default="top", description="'top' (recessed face) or 'side_slot' (horizontal slide-in)"),
        ]
    ),
    "square_nut_slot": ComponentDefinition(
        component_type="square_nut_slot",
        category="fasteners",
        standard="DIN 562 (Thin Square Nut)",
        description="Slide-in slot for thin DIN 562 square nuts (standard in Prusa/Voron designs).",
        parameters=[
            ParameterBound(name="size", type="str", default="M3", description="Nut size: 'M3', 'M4', 'M5'"),
        ]
    ),
    "threaded_hole_modeled": ComponentDefinition(
        component_type="threaded_hole_modeled",
        category="fasteners",
        standard="ISO Metric 60° Form",
        description="Directly 3D-modeled internal helical thread for plastic-to-plastic or direct bolt engagement.",
        parameters=[
            ParameterBound(name="size", type="str", default="M6-1.0", description="Thread specification: 'M4-0.7', 'M5-0.8', 'M6-1.0', 'M8-1.25'"),
            ParameterBound(name="depth", type="float", default=15.0, min_val=4.0, max_val=60.0, description="Thread engagement depth"),
        ]
    ),

    # =========================================================================
    # 2. BEARINGS & ROTARY MOTION (bd_warehouse.bearing)
    # =========================================================================
    "deep_groove_ball_bearing": ComponentDefinition(
        component_type="deep_groove_ball_bearing",
        category="bearings",
        standard="ISO 15 Metric Series",
        description="Precision press-fit pocket with inner shaft clearance for standard metric radial ball bearings.",
        parameters=[
            ParameterBound(name="bearing_standard", type="str", default="608", description="Standard size: '608' (Skate/Extruder), '624', '625' (V-Wheel), '6000', '6001', '688', '695'"),
            ParameterBound(name="press_fit_clearance_mm", type="float", default=0.15, min_val=0.05, max_val=0.4, description="FDM tolerance offset for snug press-fit"),
            ParameterBound(name="shaft_clearance_mm", type="float", default=1.0, min_val=0.5, max_val=5.0, description="Through-hole shaft clearance"),
        ]
    ),
    "flanged_ball_bearing": ComponentDefinition(
        component_type="flanged_ball_bearing",
        category="bearings",
        standard="ISO Flanged Series (F608, F623, F624)",
        description="Flanged bearing cavity with step rim to axially retain bearings under belt/rod tension.",
        parameters=[
            ParameterBound(name="bearing_standard", type="str", default="F608", description="'F608', 'F623', 'F624', 'F688'"),
            ParameterBound(name="press_fit_clearance_mm", type="float", default=0.15, min_val=0.05, max_val=0.4, description="Press-fit tolerance"),
        ]
    ),
    "linear_bearing_pocket": ComponentDefinition(
        component_type="linear_bearing_pocket",
        category="bearings",
        standard="LMxxUU / Misumi Linear Series",
        description="Cylindrical housing bore for linear rod motion bearings (LM8UU, LM10UU, LM12UU) with retention circlip grooves.",
        parameters=[
            ParameterBound(name="bearing_type", type="str", default="LM8UU", description="'LM8UU', 'LM10UU', 'LM12UU', 'LM8LUU'"),
            ParameterBound(name="press_fit_clearance_mm", type="float", default=0.15, min_val=0.05, max_val=0.4, description="Tolerance offset"),
        ]
    ),

    # =========================================================================
    # 3. STRUCTURAL FRAMING & LINEAR RAILS (bd_warehouse.open_builds)
    # =========================================================================
    "v_slot_extrusion_mount": ComponentDefinition(
        component_type="v_slot_extrusion_mount",
        category="framing",
        standard="OpenBuilds V-Slot",
        description="Mating interface with alignment tab that nests precisely into 2020 / 2040 V-slot aluminum extrusions.",
        parameters=[
            ParameterBound(name="profile_size", type="str", default="2020", description="'2020', '2040', '4040'"),
            ParameterBound(name="length", type="float", default=40.0, min_val=10.0, max_val=200.0, description="Mount interface length"),
            ParameterBound(name="t_nut_screw_size", type="str", default="M4", description="'M3', 'M4', 'M5'"),
        ]
    ),
    "c_beam_gantry_plate": ComponentDefinition(
        component_type="c_beam_gantry_plate",
        category="framing",
        standard="OpenBuilds C-Beam",
        description="Gantry carriage plate for C-Beam linear actuators with dual V-wheel mounting patterns.",
        parameters=[
            ParameterBound(name="wheel_count", type="int", default=4, min_val=4, max_val=8, description="Number of V-wheels"),
            ParameterBound(name="eccentric_spacer_dia", type="float", default=7.12, description="Bore for eccentric adjustment spacer"),
        ]
    ),
    "t_nut_slot": ComponentDefinition(
        component_type="t_nut_slot",
        category="framing",
        standard="20 Series / 40 Series Drop-In",
        description="Standard T-nut profile cut to slide standard hammer-head or roll-in spring T-nuts into printed parts.",
        parameters=[
            ParameterBound(name="profile_type", type="str", default="20_series", description="'20_series' (6mm slot) or '40_series' (8mm slot)"),
        ]
    ),

    # =========================================================================
    # 4. POWER TRANSMISSION & GEARING (bd_warehouse.gear / sprocket)
    # =========================================================================
    "involute_spur_gear": ComponentDefinition(
        component_type="involute_spur_gear",
        category="transmission",
        standard="AGMA / ISO Involute 20°",
        description="True mathematical involute spur gear with center shaft bore and optional D-shaft flat.",
        parameters=[
            ParameterBound(name="module", type="float", default=1.0, min_val=0.5, max_val=4.0, description="Metric gear module (pitch dia / teeth)"),
            ParameterBound(name="teeth_count", type="int", default=24, min_val=8, max_val=120, description="Number of teeth"),
            ParameterBound(name="face_width", type="float", default=8.0, min_val=2.0, max_val=50.0, description="Gear face thickness"),
            ParameterBound(name="bore_dia", type="float", default=5.0, min_val=2.0, max_val=30.0, description="Center bore diameter (e.g. 5mm for NEMA 17)"),
            ParameterBound(name="d_flat_depth", type="float", default=0.5, min_val=0.0, max_val=2.0, description="D-shaft flat depth (0 for round shaft)"),
        ]
    ),
    "timing_pulley_gt2": ComponentDefinition(
        component_type="timing_pulley_gt2",
        category="transmission",
        standard="Gates GT2 (2mm pitch)",
        description="GT2 timing belt pulley with side retention flanges and set-screw hub.",
        parameters=[
            ParameterBound(name="teeth_count", type="int", default=20, min_val=16, max_val=80, description="Teeth count (16T, 20T, 36T, 60T)"),
            ParameterBound(name="belt_width_mm", type="float", default=6.0, min_val=6.0, max_val=15.0, description="Belt width (6mm or 9mm standard)"),
            ParameterBound(name="bore_dia", type="float", default=5.0, min_val=3.0, max_val=12.0, description="Motor shaft bore"),
        ]
    ),
    "roller_chain_sprocket": ComponentDefinition(
        component_type="roller_chain_sprocket",
        category="transmission",
        standard="ANSI / ISO Roller Chain",
        description="Standard roller chain sprocket with tooth curvature for #25 or 06B chains.",
        parameters=[
            ParameterBound(name="chain_type", type="str", default="#25", description="'#25' (1/4 pitch) or '06B' (8mm)"),
            ParameterBound(name="teeth_count", type="int", default=15, min_val=9, max_val=60, description="Teeth count"),
            ParameterBound(name="bore_dia", type="float", default=6.0, min_val=3.0, max_val=20.0, description="Shaft bore"),
        ]
    ),

    # =========================================================================
    # 5. MOTORS & ACTUATORS (BOSL2 / NEMA Standard)
    # =========================================================================
    "nema_stepper_mount": ComponentDefinition(
        component_type="nema_stepper_mount",
        category="motors",
        standard="NEMA ICS 16-2001",
        description="Standard stepper motor faceplate: center pilot circular register + 4-bolt clearance pattern.",
        parameters=[
            ParameterBound(name="nema_size", type="int", default=17, min_val=8, max_val=34, description="NEMA size: 8, 11, 14, 17, 23, or 34"),
            ParameterBound(name="slotted_holes", type="bool", default=False, description="Whether bolt holes are elongated for belt tensioning"),
            ParameterBound(name="slot_travel_mm", type="float", default=6.0, min_val=0.0, max_val=25.0, description="Belt tensioning adjustment distance"),
        ]
    ),
    "router_spindle_mount": ComponentDefinition(
        component_type="router_spindle_mount",
        category="motors",
        standard="CNC Spindle Clamp",
        description="Split-clamp spindle collar with clamping bolt pinch slot for 52mm, 65mm, or 80mm spindles.",
        parameters=[
            ParameterBound(name="spindle_dia", type="float", default=65.0, min_val=40.0, max_val=100.0, description="Spindle diameter (e.g. 65mm Makita, 52mm 300W DC)"),
            ParameterBound(name="clamp_bolt_size", type="str", default="M5", description="'M4', 'M5', 'M6'"),
        ]
    ),

    # =========================================================================
    # 6. STRUCTURAL PLATES, BRACKETS & ENCLOSURES
    # =========================================================================
    "mounting_plate": ComponentDefinition(
        component_type="mounting_plate",
        category="structural",
        standard="ISO / FDM Optimized",
        description="Planar mounting plate with rounded corners and bottom bed-release chamfer.",
        parameters=[
            ParameterBound(name="width_x", type="float", default=80.0, min_val=10.0, max_val=250.0, description="Width along X axis"),
            ParameterBound(name="depth_y", type="float", default=60.0, min_val=10.0, max_val=250.0, description="Depth along Y axis"),
            ParameterBound(name="thickness_z", type="float", default=4.0, min_val=1.2, max_val=50.0, description="Thickness (min 1.2mm for 3 perimeters)"),
            ParameterBound(name="corner_radius", type="float", default=3.0, min_val=0.0, max_val=25.0, description="Corner fillet radius"),
            ParameterBound(name="edge_chamfer", type="float", default=0.5, min_val=0.0, max_val=3.0, description="Bottom 45° chamfer for bed removal"),
        ]
    ),
    "structural_l_bracket": ComponentDefinition(
        component_type="structural_l_bracket",
        category="structural",
        standard="Reinforced Right-Angle Bracket",
        description="Rigid 90-degree corner bracket with central gusset webbing and mounting bolt patterns.",
        parameters=[
            ParameterBound(name="leg_1_length", type="float", default=30.0, min_val=15.0, max_val=120.0, description="Length of first leg"),
            ParameterBound(name="leg_2_length", type="float", default=30.0, min_val=15.0, max_val=120.0, description="Length of second leg"),
            ParameterBound(name="bracket_width", type="float", default=25.0, min_val=10.0, max_val=80.0, description="Width of bracket"),
            ParameterBound(name="wall_thickness", type="float", default=4.0, min_val=2.0, max_val=12.0, description="Wall thickness"),
            ParameterBound(name="gusset_thickness", type="float", default=3.0, min_val=1.5, max_val=10.0, description="Central triangular web thickness"),
        ]
    ),
    "enclosure_shell_box": ComponentDefinition(
        component_type="enclosure_shell_box",
        category="structural",
        standard="NEMA / IP54 Style Enclosure",
        description="Electronics enclosure tub with corner screw standoffs, cable glands, and lid lip.",
        parameters=[
            ParameterBound(name="outer_length", type="float", default=100.0, min_val=30.0, max_val=240.0, description="Outer length"),
            ParameterBound(name="outer_width", type="float", default=70.0, min_val=30.0, max_val=240.0, description="Outer width"),
            ParameterBound(name="outer_height", type="float", default=35.0, min_val=15.0, max_val=150.0, description="Total box depth"),
            ParameterBound(name="wall_thickness", type="float", default=2.4, min_val=1.2, max_val=6.0, description="Wall thickness (6 perimeters)"),
            ParameterBound(name="corner_radius", type="float", default=4.0, min_val=1.0, max_val=15.0, description="Corner radius"),
        ]
    ),
    "lip_and_groove_rim": ComponentDefinition(
        component_type="lip_and_groove_rim",
        category="structural",
        standard="Interlocking Enclosure Rim",
        description="Step flange mating rim that seals two halves of a printed box against light and dust.",
        parameters=[
            ParameterBound(name="lip_height", type="float", default=2.0, min_val=1.0, max_val=6.0, description="Engagement step height"),
            ParameterBound(name="clearance_fit_mm", type="float", default=0.2, min_val=0.1, max_val=0.5, description="FDM tolerance offset"),
        ]
    ),
    "cubetruss_structural_beam": ComponentDefinition(
        component_type="cubetruss_structural_beam",
        category="structural",
        standard="BOSL2 CubeTruss",
        description="Ultra-lightweight high-rigidity structural spaceframe truss with cross diagonal struts.",
        parameters=[
            ParameterBound(name="truss_size", type="float", default=25.0, min_val=15.0, max_val=60.0, description="Cross-section size of square truss"),
            ParameterBound(name="segments", type="int", default=4, min_val=1, max_val=10, description="Number of bay sections"),
            ParameterBound(name="strut_dia", type="float", default=3.0, min_val=1.5, max_val=8.0, description="Strut member diameter"),
        ]
    ),

    # =========================================================================
    # 7. JOINERY, HINGES & COMPLIANT MECHANISMS (BOSL2)
    # =========================================================================
    "cantilever_snap_fit": ComponentDefinition(
        component_type="cantilever_snap_fit",
        category="joinery",
        standard="Compliant FDM Cantilever",
        description="Cantilever snap-fit arm with strain-limit protection (<1.5% strain for PLA/PETG) and lead-in ramp.",
        parameters=[
            ParameterBound(name="arm_length", type="float", default=22.0, min_val=10.0, max_val=80.0, description="Length of flexible arm"),
            ParameterBound(name="arm_width", type="float", default=6.0, min_val=3.0, max_val=30.0, description="Width of arm"),
            ParameterBound(name="arm_thickness", type="float", default=1.6, min_val=1.2, max_val=4.0, description="Thickness (governs stiffness)"),
            ParameterBound(name="catch_depth", type="float", default=1.2, min_val=0.5, max_val=4.0, description="Hook engagement depth"),
            ParameterBound(name="lead_in_angle_deg", type="float", default=30.0, min_val=20.0, max_val=45.0, description="Ramp engagement angle"),
        ]
    ),
    "print_in_place_knuckle_hinge": ComponentDefinition(
        component_type="print_in_place_knuckle_hinge",
        category="joinery",
        standard="Print-in-Place Hinge",
        description="Pre-assembled knuckle hinge with internal pin printed in a single piece with pre-calibrated 0.3mm gap.",
        parameters=[
            ParameterBound(name="barrel_dia", type="float", default=8.0, min_val=5.0, max_val=20.0, description="Hinge barrel diameter"),
            ParameterBound(name="hinge_length", type="float", default=40.0, min_val=15.0, max_val=150.0, description="Total length"),
            ParameterBound(name="pin_clearance_mm", type="float", default=0.35, min_val=0.25, max_val=0.5, description="Internal gap between pin and knuckle"),
        ]
    ),
    "dovetail_slide_joint": ComponentDefinition(
        component_type="dovetail_slide_joint",
        category="joinery",
        standard="Standard 60° Dovetail",
        description="Trapezoidal dovetail male/female slide joint with end stop for modular component joining.",
        parameters=[
            ParameterBound(name="width_base", type="float", default=12.0, min_val=6.0, max_val=40.0, description="Narrow base width"),
            ParameterBound(name="height", type="float", default=6.0, min_val=3.0, max_val=20.0, description="Depth of dovetail"),
            ParameterBound(name="angle_deg", type="float", default=60.0, min_val=45.0, max_val=75.0, description="Flank angle"),
            ParameterBound(name="clearance_fit_mm", type="float", default=0.18, min_val=0.1, max_val=0.4, description="Slide fit tolerance"),
        ]
    ),
    "snap_pin_joiner": ComponentDefinition(
        component_type="snap_pin_joiner",
        category="joinery",
        standard="BOSL2 Snap Pin",
        description="Double-ended compliant snap-pin for tool-less snap assembly of perpendicular plates.",
        parameters=[
            ParameterBound(name="pin_dia", type="float", default=6.0, min_val=4.0, max_val=16.0, description="Pin diameter"),
            ParameterBound(name="length", type="float", default=14.0, min_val=8.0, max_val=40.0, description="Total pin length"),
        ]
    ),

    # =========================================================================
    # 8. DFM 3D PRINTING UTILITIES (BOSL2 masks)
    # =========================================================================
    "teardrop_horizontal_hole": ComponentDefinition(
        component_type="teardrop_horizontal_hole",
        category="dfm",
        standard="Self-Supporting Horizontal Bore",
        description="Converts horizontal cylindrical holes into 45-degree pointed teardrops to eliminate sagging roof bridges.",
        parameters=[
            ParameterBound(name="diameter", type="float", default=8.0, min_val=2.0, max_val=50.0, description="Hole diameter"),
            ParameterBound(name="length", type="float", default=25.0, min_val=5.0, max_val=150.0, description="Bore depth"),
        ]
    ),
    "hex_mesh_vent_grill": ComponentDefinition(
        component_type="hex_mesh_vent_grill",
        category="dfm",
        standard="Hexagonal Honeycomb Mesh",
        description="Honeycomb hexagonal ventilation grid with 45-degree angled walls for high airflow with zero supports.",
        parameters=[
            ParameterBound(name="hex_width", type="float", default=6.0, min_val=3.0, max_val=20.0, description="Across-flats hex size"),
            ParameterBound(name="wall_thickness", type="float", default=1.6, min_val=1.2, max_val=4.0, description="Strut thickness"),
            ParameterBound(name="area_width", type="float", default=50.0, min_val=15.0, max_val=200.0, description="Total vent pattern width"),
            ParameterBound(name="area_height", type="float", default=30.0, min_val=15.0, max_val=200.0, description="Total vent pattern height"),
        ]
    ),
    "tripod_camera_mount": ComponentDefinition(
        component_type="tripod_camera_mount",
        category="mounts",
        standard="1/4-20 UNC Standard",
        description="Standard photographic tripod threaded nut cavity or Arca-Swiss dovetail profile.",
        parameters=[
            ParameterBound(name="thread_type", type="str", default="1/4-20", description="'1/4-20' or '3/8-16'"),
            ParameterBound(name="mount_style", type="str", default="socket", description="'socket' (nut pocket) or 'arca_swiss' (38mm dovetail rail)"),
        ]
    ),
    "toy_aeroplane": ComponentDefinition(
        component_type="toy_aeroplane",
        category="toys",
        standard="Aerodynamic Glider / Toy Airframe",
        description="Printable aerodynamic toy airplane airframe with fuselage, swept wings, and stabilizer fin.",
        parameters=[
            ParameterBound(name="fuselage_length", type="float", default=110.0, min_val=40.0, max_val=240.0, description="Total fuselage length"),
            ParameterBound(name="wingspan", type="float", default=140.0, min_val=40.0, max_val=240.0, description="Wing tip-to-tip span"),
            ParameterBound(name="wing_thickness", type="float", default=3.0, min_val=1.2, max_val=10.0, description="Airfoil wing thickness"),
            ParameterBound(name="has_propeller_mount", type="bool", default=True, description="Whether nose has propeller hub hole"),
        ]
    ),

    # =========================================================================
    # 9. GEOMETRIC PRIMITIVES & BASIC BLOCKS
    # =========================================================================
    "box_primitive": ComponentDefinition(
        component_type="box_primitive",
        category="primitives",
        standard="Parametric Cuboid Block",
        description="Fundamental rectangular solid block / cuboid with corner fillets and edge chamfers.",
        parameters=[
            ParameterBound(name="length_x", type="float", default=60.0, min_val=1.0, max_val=250.0, description="Length along X axis"),
            ParameterBound(name="width_y", type="float", default=40.0, min_val=1.0, max_val=250.0, description="Width along Y axis"),
            ParameterBound(name="height_z", type="float", default=20.0, min_val=1.0, max_val=250.0, description="Height along Z axis"),
            ParameterBound(name="corner_radius", type="float", default=0.0, min_val=0.0, max_val=30.0, description="Corner fillet radius"),
            ParameterBound(name="chamfer_size", type="float", default=0.0, min_val=0.0, max_val=10.0, description="Top/bottom edge chamfer size"),
        ]
    ),
    "cylinder_primitive": ComponentDefinition(
        component_type="cylinder_primitive",
        category="primitives",
        standard="Parametric Solid Cylinder",
        description="Parametric solid cylinder, pin, rod, column, or circular disk.",
        parameters=[
            ParameterBound(name="diameter", type="float", default=30.0, min_val=1.0, max_val=250.0, description="Cylinder outer diameter"),
            ParameterBound(name="height_z", type="float", default=40.0, min_val=1.0, max_val=250.0, description="Cylinder height along Z axis"),
            ParameterBound(name="chamfer_top", type="float", default=0.0, min_val=0.0, max_val=10.0, description="Top rim chamfer"),
            ParameterBound(name="fillet_top", type="float", default=0.0, min_val=0.0, max_val=10.0, description="Top rim rounding fillet"),
        ]
    ),
    "tube_primitive": ComponentDefinition(
        component_type="tube_primitive",
        category="primitives",
        standard="Parametric Hollow Tube / Sleeve",
        description="Hollow cylindrical tube, bushing, sleeve, or pipe with calibrated wall thickness.",
        parameters=[
            ParameterBound(name="outer_dia", type="float", default=30.0, min_val=2.0, max_val=250.0, description="Tube outer diameter"),
            ParameterBound(name="inner_dia", type="float", default=20.0, min_val=1.0, max_val=240.0, description="Tube inner bore diameter"),
            ParameterBound(name="height_z", type="float", default=40.0, min_val=1.0, max_val=250.0, description="Tube height along Z axis"),
        ]
    ),
    "wedge_ramp_primitive": ComponentDefinition(
        component_type="wedge_ramp_primitive",
        category="primitives",
        standard="Parametric Incline Wedge / Ramp",
        description="Triangular right-angle incline wedge or ramp block.",
        parameters=[
            ParameterBound(name="length_x", type="float", default=50.0, min_val=2.0, max_val=250.0, description="Base length along X axis"),
            ParameterBound(name="width_y", type="float", default=30.0, min_val=2.0, max_val=250.0, description="Width along Y axis"),
            ParameterBound(name="height_z", type="float", default=25.0, min_val=2.0, max_val=250.0, description="Height along Z axis"),
        ]
    ),
    "cone_frustum_primitive": ComponentDefinition(
        component_type="cone_frustum_primitive",
        category="primitives",
        standard="Parametric Conical Frustum",
        description="Tapered cone or frustum solid for funnels, nozzles, centering pins, or draft molds.",
        parameters=[
            ParameterBound(name="bottom_dia", type="float", default=40.0, min_val=1.0, max_val=250.0, description="Bottom base diameter"),
            ParameterBound(name="top_dia", type="float", default=20.0, min_val=0.0, max_val=250.0, description="Top face diameter"),
            ParameterBound(name="height_z", type="float", default=30.0, min_val=1.0, max_val=250.0, description="Height along Z axis"),
        ]
    ),
    "polygon_prism": ComponentDefinition(
        component_type="polygon_prism",
        category="primitives",
        standard="Regular Polygonal Prism",
        description="Regular polygonal prism (hexagonal, octagonal, etc.) for custom shafts, nuts, or columns.",
        parameters=[
            ParameterBound(name="radius", type="float", default=25.0, min_val=2.0, max_val=150.0, description="Circumscribed radius"),
            ParameterBound(name="sides", type="int", default=6, min_val=3, max_val=16, description="Number of polygon sides"),
            ParameterBound(name="height_z", type="float", default=20.0, min_val=1.0, max_val=250.0, description="Extrusion height along Z axis"),
        ]
    ),
    "sphere_primitive": ComponentDefinition(
        component_type="sphere_primitive",
        category="primitives",
        standard="Exact Mathematical Sphere / Hemisphere",
        description="Exact B-Rep spherical solid with optional planar cut for flat-bottom FDM print bed adhesion.",
        parameters=[
            ParameterBound(name="radius", type="float", default=20.0, min_val=2.0, max_val=125.0, description="Spherical radius"),
            ParameterBound(name="hemisphere", type="bool", default=False, description="Whether to bisect with flat base for bed adhesion"),
        ]
    ),
    "torus_primitive": ComponentDefinition(
        component_type="torus_primitive",
        category="primitives",
        standard="Parametric Torus / Donut Ring",
        description="Circular cross-section torus ring with parametric major and minor radii.",
        parameters=[
            ParameterBound(name="major_radius", type="float", default=30.0, min_val=5.0, max_val=120.0, description="Major orbit radius"),
            ParameterBound(name="minor_radius", type="float", default=8.0, min_val=1.0, max_val=40.0, description="Minor cross-section radius"),
        ]
    ),
    "capsule_primitive": ComponentDefinition(
        component_type="capsule_primitive",
        category="primitives",
        standard="Spherocylinder Stadium Capsule",
        description="Elongated cylindrical body capped with tangent hemispherical ends.",
        parameters=[
            ParameterBound(name="radius", type="float", default=12.0, min_val=2.0, max_val=60.0, description="Radius of cylinder and end spheres"),
            ParameterBound(name="length_z", type="float", default=30.0, min_val=2.0, max_val=200.0, description="Cylindrical barrel length"),
        ]
    ),
    "pyramid_primitive": ComponentDefinition(
        component_type="pyramid_primitive",
        category="primitives",
        standard="Regular N-Sided Lofted Pyramid",
        description="Tetrahedral, square, or polygonal regular pyramid with apex point.",
        parameters=[
            ParameterBound(name="base_radius", type="float", default=25.0, min_val=3.0, max_val=125.0, description="Circumscribed radius of base"),
            ParameterBound(name="height_z", type="float", default=35.0, min_val=3.0, max_val=250.0, description="Pyramid apex height"),
            ParameterBound(name="sides", type="int", default=4, min_val=3, max_val=12, description="Number of base sides: 3=tetrahedron, 4=square"),
        ]
    ),
    "frustum_pyramid_primitive": ComponentDefinition(
        component_type="frustum_pyramid_primitive",
        category="primitives",
        standard="Truncated Regular Pyramid / Obelisk",
        description="Four-sided or n-sided truncated pyramid solid with planar top mounting face.",
        parameters=[
            ParameterBound(name="bottom_size", type="float", default=40.0, min_val=5.0, max_val=250.0, description="Bottom base diameter"),
            ParameterBound(name="top_size", type="float", default=20.0, min_val=1.0, max_val=240.0, description="Top plateau diameter"),
            ParameterBound(name="height_z", type="float", default=30.0, min_val=2.0, max_val=250.0, description="Height"),
            ParameterBound(name="sides", type="int", default=4, min_val=3, max_val=12, description="Polygon side count"),
        ]
    ),
    "ellipsoid_primitive": ComponentDefinition(
        component_type="ellipsoid_primitive",
        category="primitives",
        standard="Revolved Mathematical Ellipsoid",
        description="Revolved 3D ellipsoid solid with independent semi-major and semi-minor axes.",
        parameters=[
            ParameterBound(name="radius_x", type="float", default=25.0, min_val=2.0, max_val=125.0, description="Equatorial radius along X/Y"),
            ParameterBound(name="radius_z", type="float", default=35.0, min_val=2.0, max_val=125.0, description="Polar radius along Z"),
        ]
    ),
    "trapezoidal_prism": ComponentDefinition(
        component_type="trapezoidal_prism",
        category="primitives",
        standard="Symmetrical Trapezoidal Solid Block",
        description="Extruded trapezoidal prism with draft angle side faces for molds and dovetails.",
        parameters=[
            ParameterBound(name="bottom_width", type="float", default=50.0, min_val=5.0, max_val=250.0, description="Base bottom width"),
            ParameterBound(name="top_width", type="float", default=25.0, min_val=2.0, max_val=250.0, description="Top plateau width"),
            ParameterBound(name="height_z", type="float", default=30.0, min_val=2.0, max_val=250.0, description="Height along Z"),
            ParameterBound(name="depth_y", type="float", default=35.0, min_val=2.0, max_val=250.0, description="Extrusion depth along Y"),
        ]
    ),
    "slot_oval_prism": ComponentDefinition(
        component_type="slot_oval_prism",
        category="primitives",
        standard="Stadium Racetrack Oval Slotted Prism",
        description="Extruded stadium oval solid with semicircular rounded end caps.",
        parameters=[
            ParameterBound(name="length_x", type="float", default=60.0, min_val=10.0, max_val=250.0, description="Total overall length"),
            ParameterBound(name="width_y", type="float", default=25.0, min_val=4.0, max_val=150.0, description="Width / diameter of round caps"),
            ParameterBound(name="height_z", type="float", default=15.0, min_val=1.0, max_val=250.0, description="Extrusion thickness"),
        ]
    ),
    "torus_elbow_pipe": ComponentDefinition(
        component_type="torus_elbow_pipe",
        category="primitives",
        standard="Circular Revolved Elbow Conduit Pipe",
        description="Revolved 90-degree or custom angle circular curved hollow elbow pipe.",
        parameters=[
            ParameterBound(name="bend_radius", type="float", default=30.0, min_val=8.0, max_val=150.0, description="Centerline bend radius"),
            ParameterBound(name="outer_dia", type="float", default=18.0, min_val=4.0, max_val=80.0, description="Outer pipe diameter"),
            ParameterBound(name="inner_dia", type="float", default=14.0, min_val=2.0, max_val=75.0, description="Inner bore diameter"),
            ParameterBound(name="angle_deg", type="float", default=90.0, min_val=15.0, max_val=180.0, description="Sweep bend angle"),
        ]
    ),
    "paraboloid_dish_primitive": ComponentDefinition(
        component_type="paraboloid_dish_primitive",
        category="primitives",
        standard="Revolved Parabolic Dish Reflector",
        description="Continuous parabolic curve revolved shell for acoustic cones, satellite dishes, or reflectors.",
        parameters=[
            ParameterBound(name="rim_radius", type="float", default=35.0, min_val=5.0, max_val=125.0, description="Outer rim aperture radius"),
            ParameterBound(name="height_z", type="float", default=20.0, min_val=3.0, max_val=150.0, description="Depth of dish"),
            ParameterBound(name="wall_thickness", type="float", default=2.4, min_val=1.2, max_val=8.0, description="Shell wall thickness"),
        ]
    ),
    "teardrop_primitive": ComponentDefinition(
        component_type="teardrop_primitive",
        category="primitives",
        standard="Self-Supporting 45° Teardrop Cylinder",
        description="Solid horizontal cylinder with 45-degree peaked apex ensuring 100% support-free horizontal FDM printing.",
        parameters=[
            ParameterBound(name="diameter", type="float", default=20.0, min_val=3.0, max_val=120.0, description="Nominal diameter of cylinder"),
            ParameterBound(name="length_z", type="float", default=40.0, min_val=5.0, max_val=250.0, description="Extrusion length"),
        ]
    ),

    # =========================================================================
    # 10. CURVES, EDGES & BEVELS
    # =========================================================================
    "edge_chamfer_bevel": ComponentDefinition(
        component_type="edge_chamfer_bevel",
        category="edge_treatments",
        standard="45° Edge Chamfer / Bevel",
        description="45-degree planar bevel/chamfer applied to model edges for tactile deburring or stress reduction.",
        parameters=[
            ParameterBound(name="chamfer_size", type="float", default=1.5, min_val=0.2, max_val=20.0, description="Chamfer setback distance"),
            ParameterBound(name="target_edges", type="str", default="top", description="'top', 'bottom', 'vertical', or 'all'"),
        ]
    ),
    "edge_fillet_curve": ComponentDefinition(
        component_type="edge_fillet_curve",
        category="edge_treatments",
        standard="Tangential Radius Curve / Fillet",
        description="Smooth circular curve/fillet applied to model edges for aerodynamics and structural endurance.",
        parameters=[
            ParameterBound(name="radius", type="float", default=2.0, min_val=0.2, max_val=20.0, description="Fillet curvature radius"),
            ParameterBound(name="target_edges", type="str", default="top", description="'top', 'bottom', 'vertical', or 'all'"),
        ]
    ),
    "curved_arc_rib": ComponentDefinition(
        component_type="curved_arc_rib",
        category="edge_treatments",
        standard="Parametric Curved Arc Rib",
        description="Curved arc circular reinforcement rib or sector wall with defined angular sweep.",
        parameters=[
            ParameterBound(name="inner_radius", type="float", default=25.0, min_val=5.0, max_val=120.0, description="Inner radius of arc"),
            ParameterBound(name="thickness", type="float", default=5.0, min_val=1.2, max_val=30.0, description="Radial wall thickness"),
            ParameterBound(name="height_z", type="float", default=15.0, min_val=2.0, max_val=150.0, description="Rib height along Z axis"),
            ParameterBound(name="arc_angle_deg", type="float", default=90.0, min_val=15.0, max_val=360.0, description="Angular sweep degrees"),
        ]
    ),
    "tapered_loft_block": ComponentDefinition(
        component_type="tapered_loft_block",
        category="edge_treatments",
        standard="Parametric Loft Transition Block",
        description="Tapered loft transition block bridging two dimensional cross-sections with rounded corners.",
        parameters=[
            ParameterBound(name="bottom_x", type="float", default=60.0, min_val=5.0, max_val=250.0, description="Bottom base length X"),
            ParameterBound(name="bottom_y", type="float", default=40.0, min_val=5.0, max_val=250.0, description="Bottom base width Y"),
            ParameterBound(name="top_x", type="float", default=40.0, min_val=2.0, max_val=250.0, description="Top face length X"),
            ParameterBound(name="top_y", type="float", default=25.0, min_val=2.0, max_val=250.0, description="Top face width Y"),
            ParameterBound(name="height_z", type="float", default=30.0, min_val=2.0, max_val=250.0, description="Height along Z axis"),
            ParameterBound(name="corner_radius", type="float", default=2.0, min_val=0.0, max_val=20.0, description="Corner fillet radius"),
        ]
    ),

    # =========================================================================
    # 11. REPEATABLE PATTERNS & ARRAYS
    # =========================================================================
    "linear_pattern_array": ComponentDefinition(
        component_type="linear_pattern_array",
        category="patterns",
        standard="Cartesian Grid Pattern Array",
        description="1D or 2D Cartesian grid array of repeated features (holes, counterbores, or pins).",
        parameters=[
            ParameterBound(name="count_x", type="int", default=3, min_val=1, max_val=20, description="Number of elements along X"),
            ParameterBound(name="count_y", type="int", default=2, min_val=1, max_val=20, description="Number of elements along Y"),
            ParameterBound(name="pitch_x", type="float", default=20.0, min_val=3.0, max_val=100.0, description="Center-to-center pitch X"),
            ParameterBound(name="pitch_y", type="float", default=20.0, min_val=3.0, max_val=100.0, description="Center-to-center pitch Y"),
            ParameterBound(name="feature_type", type="str", default="hole", description="'hole', 'counterbore', or 'boss'"),
            ParameterBound(name="feature_dia", type="float", default=4.0, min_val=1.0, max_val=30.0, description="Feature diameter"),
            ParameterBound(name="feature_depth", type="float", default=15.0, min_val=1.0, max_val=100.0, description="Feature depth or height"),
        ]
    ),
    "polar_pattern_array": ComponentDefinition(
        component_type="polar_pattern_array",
        category="patterns",
        standard="Polar Radial Pattern Array",
        description="Circular radial pattern of repeated features distributed around a pitch circle diameter (PCD).",
        parameters=[
            ParameterBound(name="count", type="int", default=6, min_val=2, max_val=36, description="Number of elements in circle"),
            ParameterBound(name="pitch_circle_dia", type="float", default=40.0, min_val=5.0, max_val=240.0, description="Pitch circle diameter (PCD)"),
            ParameterBound(name="feature_type", type="str", default="hole", description="'hole', 'counterbore', or 'boss'"),
            ParameterBound(name="feature_dia", type="float", default=4.0, min_val=1.0, max_val=30.0, description="Feature diameter"),
            ParameterBound(name="feature_depth", type="float", default=15.0, min_val=1.0, max_val=100.0, description="Feature depth or height"),
            ParameterBound(name="angular_range_deg", type="float", default=360.0, min_val=30.0, max_val=360.0, description="Angular distribution range"),
        ]
    ),
    "stiffener_rib_array": ComponentDefinition(
        component_type="stiffener_rib_array",
        category="patterns",
        standard="Parallel Stiffener Rib Array",
        description="Array of parallel structural stiffener ribs for lightweight rigidity and anti-warping.",
        parameters=[
            ParameterBound(name="rib_count", type="int", default=4, min_val=2, max_val=20, description="Number of parallel ribs"),
            ParameterBound(name="rib_thickness", type="float", default=2.4, min_val=1.2, max_val=10.0, description="Individual rib wall thickness"),
            ParameterBound(name="rib_height", type="float", default=10.0, min_val=2.0, max_val=60.0, description="Height of ribs"),
            ParameterBound(name="spacing_mm", type="float", default=15.0, min_val=4.0, max_val=60.0, description="Pitch between ribs"),
            ParameterBound(name="length_mm", type="float", default=60.0, min_val=5.0, max_val=240.0, description="Length of ribs"),
            ParameterBound(name="orientation", type="str", default="Y", description="Orientation: 'X' or 'Y'"),
        ]
    ),
# =========================================================================
    # 12. EXTENDED FASTENERS, THREADS & LEADSCREWS (ISO, DIN, ASME)
    # =========================================================================
    "acme_leadscrew_nut_mount": ComponentDefinition(
        component_type="acme_leadscrew_nut_mount",
        category="fasteners",
        standard="T8 Trapezoidal Lead Screw Nut / ISO 2901",
        description="Standard 4-hole round or pitch flange mount for T8x8 / T8x4 trapezoidal lead screw brass nut.",
        parameters=[
            ParameterBound(name="pitch_circle_dia", type="float", default=16.0, min_val=10.0, max_val=30.0, description="PCD of mounting screws"),
            ParameterBound(name="hole_size", type="str", default="M3-0.5", description="Mounting screw size"),
            ParameterBound(name="center_bore_dia", type="float", default=10.5, min_val=8.0, max_val=20.0, description="Clearance bore for lead screw"),
        ]
    ),
    "pan_head_screw": ComponentDefinition(
        component_type="pan_head_screw",
        category="fasteners",
        standard="ISO 14583 / ASME B18.6.3",
        description="Wide cylindrical pan head screw clearance pocket with rounded rim.",
        parameters=[
            ParameterBound(name="size", type="str", default="M3-0.5", description="Thread size: 'M2-0.4', 'M3-0.5', 'M4-0.7'"),
            ParameterBound(name="length", type="float", default=10.0, min_val=4.0, max_val=60.0, description="Screw length"),
        ]
    ),
    "washer_recess": ComponentDefinition(
        component_type="washer_recess",
        category="fasteners",
        standard="DIN 125 / ISO 7089",
        description="Recessed cylindrical pocket for flat washer load distribution in plastic.",
        parameters=[
            ParameterBound(name="size", type="str", default="M3", description="Washer nominal size: 'M2', 'M3', 'M4', 'M5', 'M6'"),
            ParameterBound(name="depth", type="float", default=1.0, min_val=0.5, max_val=4.0, description="Recess depth"),
        ]
    ),
    "thumb_screw_knurled": ComponentDefinition(
        component_type="thumb_screw_knurled",
        category="fasteners",
        standard="DIN 653 Thin Knurled Thumb Screw",
        description="Clearance pocket and knurled grip clearance for tool-less hand tightening.",
        parameters=[
            ParameterBound(name="size", type="str", default="M4-0.7", description="Thread size"),
            ParameterBound(name="head_dia", type="float", default=18.0, min_val=10.0, max_val=40.0, description="Knurled head outer diameter"),
        ]
    ),
    "nyloc_nut_trap": ComponentDefinition(
        component_type="nyloc_nut_trap",
        category="fasteners",
        standard="DIN 985 / ISO 7040",
        description="Deep hexagonal pocket sized specifically for tall nylon-insert locking nuts.",
        parameters=[
            ParameterBound(name="size", type="str", default="M3", description="Nut size"),
            ParameterBound(name="press_fit_tol", type="float", default=0.15, min_val=0.05, max_val=0.4, description="Clearance tolerance"),
        ]
    ),
    "wing_nut_pocket": ComponentDefinition(
        component_type="wing_nut_pocket",
        category="fasteners",
        standard="DIN 315 Wing Nut",
        description="Contoured pocket with wing clearance recesses for tool-less finger tightening.",
        parameters=[
            ParameterBound(name="size", type="str", default="M4", description="Nut size"),
            ParameterBound(name="wing_spread", type="float", default=22.0, min_val=12.0, max_val=45.0, description="Total wing wing-span clearance"),
        ]
    ),
    "standoff_hex_spacer": ComponentDefinition(
        component_type="standoff_hex_spacer",
        category="fasteners",
        standard="DIN 7984 / Hex Brass Standoff Boss",
        description="Reinforced hexagonal mounting pillar for PCB and daughterboard standoff support.",
        parameters=[
            ParameterBound(name="thread_size", type="str", default="M3", description="Inner thread size"),
            ParameterBound(name="height", type="float", default=10.0, min_val=3.0, max_val=50.0, description="Standoff pillar height"),
            ParameterBound(name="hex_width", type="float", default=5.5, min_val=4.0, max_val=12.0, description="Width across flats"),
        ]
    ),
    "press_fit_dowel_pin": ComponentDefinition(
        component_type="press_fit_dowel_pin",
        category="fasteners",
        standard="DIN 7 / ISO 2338 Hardened Ground Dowel Pin",
        description="Precision cylindrical pin hole with calibrated FDM press-fit interference.",
        parameters=[
            ParameterBound(name="diameter", type="float", default=4.0, min_val=1.5, max_val=12.0, description="Pin nominal diameter"),
            ParameterBound(name="depth", type="float", default=12.0, min_val=3.0, max_val=40.0, description="Pin pocket depth"),
        ]
    ),
    "circlip_snap_ring_groove": ComponentDefinition(
        component_type="circlip_snap_ring_groove",
        category="fasteners",
        standard="DIN 471 (External) / DIN 472 (Internal)",
        description="Annular retention groove for external shaft or internal bore retaining rings.",
        parameters=[
            ParameterBound(name="groove_type", type="str", default="external", description="'external' or 'internal'"),
            ParameterBound(name="shaft_or_bore_dia", type="float", default=8.0, min_val=3.0, max_val=30.0, description="Base diameter"),
            ParameterBound(name="groove_width", type="float", default=0.9, min_val=0.5, max_val=3.0, description="Ring groove thickness"),
        ]
    ),
    "anti_backlash_nut_block": ComponentDefinition(
        component_type="anti_backlash_nut_block",
        category="fasteners",
        standard="Spring-Loaded Anti-Backlash T8 Nut Housing",
        description="Dual-nut spring pocket block to eliminate axial backlash in Z-axis motion.",
        parameters=[
            ParameterBound(name="spring_pocket_len", type="float", default=15.0, min_val=8.0, max_val=30.0, description="Compression spring cavity length"),
            ParameterBound(name="outer_width", type="float", default=22.0, min_val=14.0, max_val=40.0, description="Housing block width"),
        ]
    ),

    # =========================================================================
    # 13. EXTENDED BEARINGS & ROTARY MOTION
    # =========================================================================
    "needle_roller_bearing": ComponentDefinition(
        component_type="needle_roller_bearing",
        category="bearings",
        standard="ISO 3245 / HK Series Drawn Cup Needle Roller",
        description="Compact high-radial-load needle roller bearing pocket with press-fit shoulder.",
        parameters=[
            ParameterBound(name="series", type="str", default="HK0810", description="'HK0810', 'HK1012', 'HK1212'"),
            ParameterBound(name="outer_dia", type="float", default=12.0, min_val=8.0, max_val=25.0, description="Bearing OD"),
            ParameterBound(name="width", type="float", default=10.0, min_val=6.0, max_val=25.0, description="Bearing length"),
        ]
    ),
    "thrust_ball_bearing": ComponentDefinition(
        component_type="thrust_ball_bearing",
        category="bearings",
        standard="ISO 104 / 51100 Series Miniature Axial Thrust Bearing",
        description="Axial thrust load bearing pocket with dual-washer race retention shoulders.",
        parameters=[
            ParameterBound(name="standard", type="str", default="51100", description="'51100' (10x24x9), '51101' (12x26x9), 'F8-16M' (8x16x5)"),
            ParameterBound(name="outer_dia", type="float", default=24.0, min_val=10.0, max_val=50.0, description="Thrust bearing OD"),
            ParameterBound(name="height", type="float", default=9.0, min_val=4.0, max_val=20.0, description="Total bearing height"),
        ]
    ),
    "pillow_block_bearing_kp08": ComponentDefinition(
        component_type="pillow_block_bearing_kp08",
        category="bearings",
        standard="KP08 / KFL08 Zinc Alloy Mounted Bearing",
        description="2-hole base mounting bracket footprint for self-aligning ball bearing pillow block.",
        parameters=[
            ParameterBound(name="hole_pitch", type="float", default=42.0, min_val=25.0, max_val=70.0, description="Center distance between bolt holes"),
            ParameterBound(name="bolt_size", type="str", default="M5-0.8", description="Mounting screw size"),
            ParameterBound(name="shaft_dia", type="float", default=8.0, min_val=6.0, max_val=20.0, description="Nominal shaft diameter"),
        ]
    ),
    "igus_drylin_bushing_sleeve": ComponentDefinition(
        component_type="igus_drylin_bushing_sleeve",
        category="bearings",
        standard="Igus DryLin RJ4JP-01-08 / RJZM-01-08 Polymer Linear Bushing",
        description="Precision cylindrical sleeve pocket for low-friction self-lubricating linear polymer bushings.",
        parameters=[
            ParameterBound(name="outer_dia", type="float", default=15.0, min_val=10.0, max_val=30.0, description="Bushing outer diameter"),
            ParameterBound(name="length", type="float", default=24.0, min_val=15.0, max_val=60.0, description="Bushing length"),
            ParameterBound(name="retention_lip", type="bool", default=True, description="Whether to include bottom retention rim"),
        ]
    ),
    "flanged_linear_bearing_lmk8uu": ComponentDefinition(
        component_type="flanged_linear_bearing_lmk8uu",
        category="bearings",
        standard="LMK8UU (Square) / LMF8UU (Round) Flanged Linear Bearing",
        description="4-bolt flanged linear ball bearing mounting pocket for CNC gantry carriages.",
        parameters=[
            ParameterBound(name="flange_type", type="str", default="square", description="'square' (LMK) or 'round' (LMF)"),
            ParameterBound(name="bore_dia", type="float", default=8.0, min_val=6.0, max_val=20.0, description="Shaft bore diameter"),
            ParameterBound(name="pcd", type="float", default=24.0, min_val=15.0, max_val=45.0, description="Mounting hole PCD"),
        ]
    ),
    "v_groove_roller_bearing": ComponentDefinition(
        component_type="v_groove_roller_bearing",
        category="bearings",
        standard="OpenBuilds Dual V-Wheel / 625 2RS Bearing",
        description="Delrin/Polycarbonate V-wheel roller bearing assembly clearance pocket for linear motion.",
        parameters=[
            ParameterBound(name="wheel_dia", type="float", default=24.39, min_val=15.0, max_val=40.0, description="V-wheel outer diameter"),
            ParameterBound(name="axle_dia", type="float", default=5.0, min_val=3.0, max_val=10.0, description="Axle bolt clearance diameter"),
        ]
    ),
    "lazy_susan_turntable_bearing": ComponentDefinition(
        component_type="lazy_susan_turntable_bearing",
        category="bearings",
        standard="Standard 3-Inch / 4-Inch Turntable Swivel Bearing Plate",
        description="Square or circular low-profile ball bearing swivel plate mount for displays and robotic arms.",
        parameters=[
            ParameterBound(name="plate_size", type="float", default=75.0, min_val=40.0, max_val=200.0, description="Turntable plate dimension"),
            ParameterBound(name="hole_pitch", type="float", default=62.0, min_val=30.0, max_val=180.0, description="Bolt hole center-to-center pitch"),
        ]
    ),
    "spherical_rod_end_bearing": ComponentDefinition(
        component_type="spherical_rod_end_bearing",
        category="bearings",
        standard="ISO 12240-4 / SI5T / SI8T Female Threaded Rod End Heim Joint",
        description="Spherical bearing eyelet pocket for parallel delta robotics and linkages.",
        parameters=[
            ParameterBound(name="ball_dia", type="float", default=8.0, min_val=4.0, max_val=16.0, description="Spherical ball bore diameter"),
            ParameterBound(name="eye_od", type="float", default=22.0, min_val=10.0, max_val=40.0, description="Eyelet housing outer diameter"),
        ]
    ),

    # =========================================================================
    # 14. EXTENDED MOTORS, SERVOS & ACTUATORS
    # =========================================================================
    "micro_servo_mount_sg90": ComponentDefinition(
        component_type="micro_servo_mount_sg90",
        category="motors",
        standard="TowerPro SG90 / MG90S 9g Micro Servo Footprint",
        description="Recessed pocket with mounting screw tabs and cable relief slot for standard 9g servos.",
        parameters=[
            ParameterBound(name="pocket_length", type="float", default=23.0, min_val=21.0, max_val=26.0, description="Servo body length"),
            ParameterBound(name="pocket_width", type="float", default=12.5, min_val=11.0, max_val=15.0, description="Servo body width"),
            ParameterBound(name="screw_pitch", type="float", default=28.0, min_val=25.0, max_val=32.0, description="Hole center distance"),
        ]
    ),
    "standard_servo_mount_mg996r": ComponentDefinition(
        component_type="standard_servo_mount_mg996r",
        category="motors",
        standard="Futaba S3003 / TowerPro MG995 / MG996R Standard Servo Footprint",
        description="Industrial 4-hole mounting bracket cradle for standard 40x20mm robotics servos.",
        parameters=[
            ParameterBound(name="pocket_length", type="float", default=40.5, min_val=38.0, max_val=45.0, description="Servo body length"),
            ParameterBound(name="pocket_width", type="float", default=20.0, min_val=18.0, max_val=23.0, description="Servo body width"),
            ParameterBound(name="screw_pitch_x", type="float", default=49.5, min_val=46.0, max_val=54.0, description="Mounting screw pitch length"),
        ]
    ),
    "brushless_drone_motor_mount": ComponentDefinition(
        component_type="brushless_drone_motor_mount",
        category="motors",
        standard="FPV Drone Motor Standard (16x19mm / 19x19mm M3 PCD)",
        description="4-slot cross pattern motor plate for 2204-2306 multirotor drone motors.",
        parameters=[
            ParameterBound(name="pcd_inner", type="float", default=16.0, min_val=12.0, max_val=25.0, description="Inner hole pitch circle"),
            ParameterBound(name="pcd_outer", type="float", default=19.0, min_val=14.0, max_val=30.0, description="Outer hole pitch circle"),
            ParameterBound(name="center_shaft_clearance", type="float", default=5.5, min_val=3.0, max_val=12.0, description="Center C-clip bore"),
        ]
    ),
    "dc_gear_motor_tt_bracket": ComponentDefinition(
        component_type="dc_gear_motor_tt_bracket",
        category="motors",
        standard="Yellow TT Hobby Dual-Shaft DC Gearbox Motor (1:48)",
        description="Snap-in cradle with cross-bolt retention for educational 2WD/4WD robot chassis motors.",
        parameters=[
            ParameterBound(name="motor_width", type="float", default=22.5, min_val=18.0, max_val=26.0, description="Motor body width"),
            ParameterBound(name="screw_size", type="str", default="M3-0.5", description="Mounting bolt size"),
        ]
    ),
    "solenoid_actuator_pocket": ComponentDefinition(
        component_type="solenoid_actuator_pocket",
        category="motors",
        standard="JF-0530B / JF-0826B Push-Pull Linear DC Solenoid",
        description="Mounting bracket with slotted stroke guide for electromagnetic linear actuators.",
        parameters=[
            ParameterBound(name="body_length", type="float", default=30.0, min_val=15.0, max_val=60.0, description="Solenoid body length"),
            ParameterBound(name="body_width", type="float", default=15.0, min_val=10.0, max_val=35.0, description="Solenoid body cross section"),
        ]
    ),
    "stepper_flexible_shaft_coupler": ComponentDefinition(
        component_type="stepper_flexible_shaft_coupler",
        category="motors",
        standard="Aluminum Spiral Flexible Beam Coupler (5mm to 8mm)",
        description="Clearance cavity for rotating flexible jaw or spiral beam couplers.",
        parameters=[
            ParameterBound(name="coupler_dia", type="float", default=19.0, min_val=12.0, max_val=35.0, description="Coupler outer diameter"),
            ParameterBound(name="coupler_length", type="float", default=25.0, min_val=15.0, max_val=45.0, description="Coupler length"),
        ]
    ),
    "nema_11_stepper_mount": ComponentDefinition(
        component_type="nema_11_stepper_mount",
        category="motors",
        standard="NEMA 11 (28mm Square Faceplate)",
        description="Precision mounting faceplate for miniature NEMA 11 stepper motors.",
        parameters=[
            ParameterBound(name="pilot_dia", type="float", default=22.0, min_val=18.0, max_val=24.0, description="Pilot boss register"),
            ParameterBound(name="bolt_pitch", type="float", default=23.0, min_val=20.0, max_val=25.0, description="Bolt hole square pitch"),
        ]
    ),
    "nema_23_stepper_mount": ComponentDefinition(
        component_type="nema_23_stepper_mount",
        category="motors",
        standard="NEMA 23 (57mm Square Faceplate / Heavy Duty CNC)",
        description="Heavy-duty 4-bolt faceplate with slotted belt-tensioning ears for NEMA 23 steppers.",
        parameters=[
            ParameterBound(name="pilot_dia", type="float", default=38.1, min_val=30.0, max_val=42.0, description="Center register bore"),
            ParameterBound(name="bolt_pitch", type="float", default=47.14, min_val=44.0, max_val=50.0, description="Bolt hole square pitch"),
            ParameterBound(name="slot_travel", type="float", default=10.0, min_val=0.0, max_val=25.0, description="Belt tensioning travel"),
        ]
    ),
    "endstop_microswitch_mount": ComponentDefinition(
        component_type="endstop_microswitch_mount",
        category="motors",
        standard="KW11 / Omron D2F-5 Miniature Snap-Action Limit Switch",
        description="Two M2/M2.5 mounting pin bosses for mechanical axis limit switches.",
        parameters=[
            ParameterBound(name="pin_pitch", type="float", default=9.5, min_val=6.0, max_val=15.0, description="Distance between mounting holes"),
            ParameterBound(name="pin_dia", type="float", default=2.2, min_val=1.8, max_val=3.0, description="Pin diameter for press-fit"),
        ]
    ),
    "optical_endstop_sensor_mount": ComponentDefinition(
        component_type="optical_endstop_sensor_mount",
        category="motors",
        standard="TCST2103 / RepRap Optical Endstop PCB Module",
        description="Slot bracket for optical infrared beam-break flag homing sensor.",
        parameters=[
            ParameterBound(name="flag_slot_width", type="float", default=3.5, min_val=2.0, max_val=8.0, description="Flag clearance width"),
            ParameterBound(name="hole_pitch", type="float", default=19.0, min_val=12.0, max_val=25.0, description="PCB mounting hole pitch"),
        ]
    ),

    # =========================================================================
    # 15. EXTENDED STRUCTURAL FRAMING, PLATES & BRACKETS
    # =========================================================================
    "corner_cube_connector_2020": ComponentDefinition(
        component_type="corner_cube_connector_2020",
        category="structural",
        standard="OpenBuilds 2020 3-Way Corner Cube Connector",
        description="Rigid 3-axis corner junction cube with counterbored access holes for 2020 extrusions.",
        parameters=[
            ParameterBound(name="cube_size", type="float", default=20.0, min_val=15.0, max_val=40.0, description="Cube side length"),
            ParameterBound(name="screw_size", type="str", default="M5-0.8", description="Mounting screw size"),
        ]
    ),
    "gusset_bracket_45_degree": ComponentDefinition(
        component_type="gusset_bracket_45_degree",
        category="structural",
        standard="Reinforced 45-Degree Structural Corner Gusset",
        description="Triangular diagonal rib bracket for high torsional resistance in aluminum framing.",
        parameters=[
            ParameterBound(name="leg_length", type="float", default=40.0, min_val=20.0, max_val=100.0, description="Length of orthogonal legs"),
            ParameterBound(name="thickness", type="float", default=6.0, min_val=3.0, max_val=15.0, description="Bracket thickness"),
            ParameterBound(name="rib_thickness", type="float", default=3.0, min_val=1.5, max_val=8.0, description="Diagonal web thickness"),
        ]
    ),
    "pipe_tube_clamp_collar": ComponentDefinition(
        component_type="pipe_tube_clamp_collar",
        category="structural",
        standard="Split Two-Piece Tube / Mast Clamping Collar",
        description="Two-piece bolted clamp collar for carbon fiber tubes or steel conduit.",
        parameters=[
            ParameterBound(name="tube_dia", type="float", default=25.0, min_val=10.0, max_val=60.0, description="Clamped tube outer diameter"),
            ParameterBound(name="collar_length", type="float", default=30.0, min_val=15.0, max_val=80.0, description="Axial clamp length"),
            ParameterBound(name="clamp_bolt_size", type="str", default="M4-0.7", description="Tightening screw size"),
        ]
    ),
    "flanged_wall_mounting_bracket": ComponentDefinition(
        component_type="flanged_wall_mounting_bracket",
        category="structural",
        standard="Flanged Wall / Enclosure Heavy Duty Mount",
        description="Robust base plate with 4 outer countersunk screw ears for mounting boxes to walls.",
        parameters=[
            ParameterBound(name="ear_projection", type="float", default=15.0, min_val=8.0, max_val=30.0, description="Flange ear width"),
            ParameterBound(name="hole_dia", type="float", default=4.5, min_val=3.0, max_val=8.0, description="Wall screw clearance diameter"),
        ]
    ),
    "u_channel_bracket": ComponentDefinition(
        component_type="u_channel_bracket",
        category="structural",
        standard="U-Channel Structural Beam Clip",
        description="Three-sided channel bracket for clamping round or rectangular profiles.",
        parameters=[
            ParameterBound(name="channel_width", type="float", default=30.0, min_val=10.0, max_val=80.0, description="Internal channel span"),
            ParameterBound(name="channel_depth", type="float", default=25.0, min_val=10.0, max_val=60.0, description="Internal channel depth"),
            ParameterBound(name="wall_thickness", type="float", default=4.0, min_val=2.0, max_val=8.0, description="Wall thickness"),
        ]
    ),
    "din_rail_mounting_clip": ComponentDefinition(
        component_type="din_rail_mounting_clip",
        category="structural",
        standard="EN 50022 Top-Hat 35mm DIN Rail Clip",
        description="Compliant snap-on mounting clip for standard industrial 35mm electrical DIN rails.",
        parameters=[
            ParameterBound(name="clip_width", type="float", default=15.0, min_val=10.0, max_val=50.0, description="Clip width along rail"),
            ParameterBound(name="release_lever", type="bool", default=True, description="Whether to include flathead screwdriver release tab"),
        ]
    ),
    "honeycomb_structural_panel": ComponentDefinition(
        component_type="honeycomb_structural_panel",
        category="structural",
        standard="Hexagonal Isogrid Lightweight Honeycomb Core",
        description="Weight-optimized structural panel with hollow hexagonal cell lattice.",
        parameters=[
            ParameterBound(name="cell_size", type="float", default=10.0, min_val=4.0, max_val=30.0, description="Hexagon flat-to-flat distance"),
            ParameterBound(name="wall_thickness", type="float", default=1.6, min_val=0.8, max_val=4.0, description="Hex wall thickness"),
            ParameterBound(name="height", type="float", default=8.0, min_val=3.0, max_val=30.0, description="Panel height"),
        ]
    ),

    # =========================================================================
    # 16. EXTENDED GEARING, TRANSMISSION & PULLEYS
    # =========================================================================
    "helical_gear_pair": ComponentDefinition(
        component_type="helical_gear_pair",
        category="transmission",
        standard="ISO 21771 Cylindrical Helical Involute Gear",
        description="Smooth low-noise helical gear with 15-30 degree helix angle for quiet gear trains.",
        parameters=[
            ParameterBound(name="module", type="float", default=1.5, min_val=0.5, max_val=4.0, description="Normal metric module"),
            ParameterBound(name="teeth_count", type="int", default=20, min_val=8, max_val=80, description="Number of teeth"),
            ParameterBound(name="helix_angle_deg", type="float", default=20.0, min_val=10.0, max_val=45.0, description="Helix angle in degrees"),
            ParameterBound(name="face_width", type="float", default=12.0, min_val=4.0, max_val=30.0, description="Gear thickness"),
        ]
    ),
    "internal_ring_gear": ComponentDefinition(
        component_type="internal_ring_gear",
        category="transmission",
        standard="Involute Internal Ring Gear for Epicyclic Planetary Systems",
        description="Internal-toothed annular gear ring designed for compact high-torque planetary reductions.",
        parameters=[
            ParameterBound(name="module", type="float", default=1.0, min_val=0.5, max_val=3.0, description="Gear module"),
            ParameterBound(name="teeth_count", type="int", default=48, min_val=24, max_val=120, description="Number of internal teeth"),
            ParameterBound(name="outer_dia", type="float", default=60.0, min_val=30.0, max_val=150.0, description="Ring external diameter"),
        ]
    ),
    "planetary_gearbox_carrier": ComponentDefinition(
        component_type="planetary_gearbox_carrier",
        category="transmission",
        standard="3-Planet / 4-Planet Epicyclic Carrier Plate",
        description="Precision planet carrier plate with press-fit pin holes and output shaft boss.",
        parameters=[
            ParameterBound(name="planet_count", type="int", default=3, min_val=3, max_val=5, description="Number of planet pinions"),
            ParameterBound(name="orbit_radius", type="float", default=18.0, min_val=10.0, max_val=50.0, description="Orbit circle radius"),
            ParameterBound(name="pin_dia", type="float", default=3.0, min_val=2.0, max_val=8.0, description="Planet axle pin diameter"),
        ]
    ),
    "bevel_gear_miter": ComponentDefinition(
        component_type="bevel_gear_miter",
        category="transmission",
        standard="90-Degree Straight Tooth Miter Bevel Gear",
        description="Conical 45° pitch angle bevel gear for intersecting orthogonal drive shafts.",
        parameters=[
            ParameterBound(name="module", type="float", default=1.5, min_val=0.8, max_val=4.0, description="Gear module"),
            ParameterBound(name="teeth_count", type="int", default=20, min_val=12, max_val=50, description="Number of teeth"),
            ParameterBound(name="bore_dia", type="float", default=5.0, min_val=3.0, max_val=15.0, description="Shaft bore diameter"),
        ]
    ),
    "worm_gear_drive": ComponentDefinition(
        component_type="worm_gear_drive",
        category="transmission",
        standard="Self-Locking Single/Double Start Worm Screw and Helical Wheel",
        description="High-ratio non-backdrivable worm screw for actuators and winches.",
        parameters=[
            ParameterBound(name="module", type="float", default=1.5, min_val=0.5, max_val=3.0, description="Module"),
            ParameterBound(name="starts", type="int", default=1, min_val=1, max_val=4, description="Thread starts: 1 for self-locking"),
            ParameterBound(name="worm_dia", type="float", default=14.0, min_val=8.0, max_val=30.0, description="Worm outer pitch diameter"),
        ]
    ),
    "rack_and_pinion_gear": ComponentDefinition(
        component_type="rack_and_pinion_gear",
        category="transmission",
        standard="Linear Involute Gear Rack Strip",
        description="Linear straight-toothed gear rack with mounting bolt countersinks.",
        parameters=[
            ParameterBound(name="module", type="float", default=1.5, min_val=0.5, max_val=4.0, description="Module"),
            ParameterBound(name="length", type="float", default=120.0, min_val=20.0, max_val=240.0, description="Rack strip length"),
            ParameterBound(name="height", type="float", default=12.0, min_val=6.0, max_val=25.0, description="Rack base height"),
        ]
    ),
    "gt2_belt_tensioner_clamp": ComponentDefinition(
        component_type="gt2_belt_tensioner_clamp",
        category="transmission",
        standard="GT2 2mm Pitch Timing Belt Clamp & Tensioning Block",
        description="Toothed interlocking clamp jaws for securing and pre-tensioning 6mm/9mm GT2 belts.",
        parameters=[
            ParameterBound(name="belt_width", type="float", default=6.0, min_val=6.0, max_val=12.0, description="Belt nominal width"),
            ParameterBound(name="tension_screw_size", type="str", default="M3-0.5", description="Tension adjustment bolt size"),
        ]
    ),
    "gt2_idler_pulley_bracket": ComponentDefinition(
        component_type="gt2_idler_pulley_bracket",
        category="transmission",
        standard="GT2 20T Smooth/Toothed Idler Bearing Fork",
        description="Dual-shear fork bracket supporting an M3/M5 axle for 20T belt idler pulleys.",
        parameters=[
            ParameterBound(name="pulley_outer_dia", type="float", default=18.0, min_val=12.0, max_val=28.0, description="Pulley clearance OD"),
            ParameterBound(name="fork_gap", type="float", default=10.5, min_val=8.0, max_val=16.0, description="Internal fork clearance gap"),
        ]
    ),
    "lead_screw_t8_clamp": ComponentDefinition(
        component_type="lead_screw_t8_clamp",
        category="transmission",
        standard="Split Clamping Shaft Collar for 8mm Leadscrew",
        description="Low-profile split clamp collar with pinch bolt for anti-slip axial retention.",
        parameters=[
            ParameterBound(name="shaft_dia", type="float", default=8.0, min_val=5.0, max_val=16.0, description="Shaft diameter"),
            ParameterBound(name="outer_dia", type="float", default=16.0, min_val=12.0, max_val=30.0, description="Collar OD"),
        ]
    ),
    "v_belt_pulley_profile": ComponentDefinition(
        component_type="v_belt_pulley_profile",
        category="transmission",
        standard="DIN 2211 / RMA 34-Degree V-Belt Sheave Profile",
        description="Deep V-groove pulley sheave for fractional horsepower drive belts.",
        parameters=[
            ParameterBound(name="pulley_dia", type="float", default=45.0, min_val=20.0, max_val=120.0, description="Pitch diameter"),
            ParameterBound(name="groove_angle_deg", type="float", default=34.0, min_val=30.0, max_val=40.0, description="Groove angle"),
        ]
    ),

    # =========================================================================
    # 17. EXTENDED JOINERY, SNAP FITS & COMPLIANT MECHANISMS
    # =========================================================================
    "living_hinge_flexure": ComponentDefinition(
        component_type="living_hinge_flexure",
        category="joinery",
        standard="Continuous Thin Flexible Compliant Hinge (PETG/PP)",
        description="Calibrated 0.3-0.5mm single-layer flexure bridge for 180-degree folding clamshell cases.",
        parameters=[
            ParameterBound(name="hinge_thickness", type="float", default=0.45, min_val=0.3, max_val=0.8, description="Web thickness"),
            ParameterBound(name="hinge_width", type="float", default=40.0, min_val=10.0, max_val=150.0, description="Hinge length"),
            ParameterBound(name="bend_radius", type="float", default=1.2, min_val=0.8, max_val=3.0, description="Relief groove radius"),
        ]
    ),
    "bayonet_twist_lock_joint": ComponentDefinition(
        component_type="bayonet_twist_lock_joint",
        category="joinery",
        standard="Quarter-Turn Bayonet Locking Lug Joint",
        description="Quick-connect 90-degree twist lock with detent notch for lens caps and tool heads.",
        parameters=[
            ParameterBound(name="ring_dia", type="float", default=32.0, min_val=15.0, max_val=100.0, description="Nominal coupling diameter"),
            ParameterBound(name="lug_count", type="int", default=3, min_val=2, max_val=4, description="Number of radial locking lugs"),
            ParameterBound(name="cam_ramp_angle_deg", type="float", default=8.0, min_val=4.0, max_val=15.0, description="Lead cam angle"),
        ]
    ),
    "ball_and_socket_joint": ComponentDefinition(
        component_type="ball_and_socket_joint",
        category="joinery",
        standard="Friction Adjustable Ball and Socket Joint",
        description="Slotted compliant hemispherical socket with pinch collar for articulated arms.",
        parameters=[
            ParameterBound(name="ball_dia", type="float", default=15.0, min_val=8.0, max_val=40.0, description="Spherical ball diameter"),
            ParameterBound(name="socket_clearance", type="float", default=0.2, min_val=0.1, max_val=0.4, description="Swivel clearance tolerance"),
        ]
    ),
    "bistable_compliant_switch": ComponentDefinition(
        component_type="bistable_compliant_switch",
        category="joinery",
        standard="Monolithic Over-Center Bistable Compliant Mechanism",
        description="Single-piece 3D printed compliant mechanism with two stable resting positions.",
        parameters=[
            ParameterBound(name="beam_length", type="float", default=35.0, min_val=20.0, max_val=80.0, description="Flexible curved beam span"),
            ParameterBound(name="beam_thickness", type="float", default=0.8, min_val=0.4, max_val=1.6, description="Compliant leaf thickness"),
        ]
    ),
    "cross_flexure_pivot": ComponentDefinition(
        component_type="cross_flexure_pivot",
        category="joinery",
        standard="Cartwheel Crossed-Leaf Compliant Pivot Joint",
        description="Frictionless stiction-free compliant pivot for high-precision robotic flexures.",
        parameters=[
            ParameterBound(name="outer_dia", type="float", default=25.0, min_val=15.0, max_val=50.0, description="Pivot cylinder outer diameter"),
            ParameterBound(name="blade_thickness", type="float", default=0.6, min_val=0.4, max_val=1.2, description="Flexure blade thickness"),
        ]
    ),
    "spring_detent_latch": ComponentDefinition(
        component_type="spring_detent_latch",
        category="joinery",
        standard="Cantilever Spring Snap-Action Detent Latch",
        description="Tactile snap latch with chamfered entry and undercut retention hook for doors.",
        parameters=[
            ParameterBound(name="arm_length", type="float", default=25.0, min_val=12.0, max_val=50.0, description="Flexible cantilever arm length"),
            ParameterBound(name="detent_depth", type="float", default=2.0, min_val=1.0, max_val=5.0, description="Snap interference depth"),
        ]
    ),
    "snap_fit_annular_ring": ComponentDefinition(
        component_type="snap_fit_annular_ring",
        category="joinery",
        standard="360-Degree Continuous Annular Snap-Fit Rim",
        description="Mating circular ridge and groove for cylindrical caps and press-together containers.",
        parameters=[
            ParameterBound(name="cap_dia", type="float", default=40.0, min_val=15.0, max_val=120.0, description="Cylinder outer diameter"),
            ParameterBound(name="ridge_protrusion", type="float", default=0.6, min_val=0.3, max_val=1.2, description="Radial snap protrusion"),
        ]
    ),
    "sliding_dovetail_stop": ComponentDefinition(
        component_type="sliding_dovetail_stop",
        category="joinery",
        standard="Tapered Locking Dovetail Rail with End Stop",
        description="Self-tightening wedge dovetail rail for repeatable modular tool slide swaps.",
        parameters=[
            ParameterBound(name="rail_length", type="float", default=50.0, min_val=20.0, max_val=120.0, description="Slide length"),
            ParameterBound(name="dovetail_angle_deg", type="float", default=45.0, min_val=30.0, max_val=60.0, description="Flank angle"),
        ]
    ),

    # =========================================================================
    # 18. EXTENDED FLUIDICS, PIPES, NOZZLES & BOTTLE THREADS
    # =========================================================================
    "pco1881_bottle_thread_socket": ComponentDefinition(
        component_type="pco1881_bottle_thread_socket",
        category="fluidics",
        standard="ISBT PCO 1881 Standard Beverage Bottle Neck Thread",
        description="Threaded female socket designed to screw directly onto standard plastic soda/water bottles.",
        parameters=[
            ParameterBound(name="thread_major_dia", type="float", default=27.4, min_val=26.0, max_val=29.0, description="Major diameter"),
            ParameterBound(name="thread_pitch", type="float", default=2.7, min_val=2.0, max_val=3.5, description="Thread pitch"),
            ParameterBound(name="depth", type="float", default=14.0, min_val=10.0, max_val=20.0, description="Internal thread engagement depth"),
        ]
    ),
    "mason_jar_threaded_lid_ring": ComponentDefinition(
        component_type="mason_jar_threaded_lid_ring",
        category="fluidics",
        standard="Standard Regular (70mm) / Wide Mouth (86mm) Mason Jar Thread",
        description="Threaded retaining ring for canning jars, hydroponics setups, and dry storage.",
        parameters=[
            ParameterBound(name="jar_type", type="str", default="regular", description="'regular' (70mm) or 'wide' (86mm)"),
            ParameterBound(name="height", type="float", default=16.0, min_val=10.0, max_val=25.0, description="Ring height"),
        ]
    ),
    "loc_line_flexible_coolant_nozzle": ComponentDefinition(
        component_type="loc_line_flexible_coolant_nozzle",
        category="fluidics",
        standard="1/4-Inch / 1/2-Inch Modular Loc-Line Ball Hose Interface",
        description="Modular ball and snap-socket connector for adjustable mist, coolant, or fume nozzles.",
        parameters=[
            ParameterBound(name="system_size", type="str", default="1/4_inch", description="'1/4_inch' or '1/2_inch'"),
            ParameterBound(name="connector_type", type="str", default="ball", description="'ball' or 'socket'"),
        ]
    ),
    "barbed_hose_fitting": ComponentDefinition(
        component_type="barbed_hose_fitting",
        category="fluidics",
        standard="Multi-Ridge Barbed Fluid / Air Hose Stem",
        description="Series of tapered conical barbs for high-retention sealing of silicone and vinyl tubing.",
        parameters=[
            ParameterBound(name="hose_id", type="float", default=6.0, min_val=3.0, max_val=25.0, description="Hose internal diameter"),
            ParameterBound(name="barb_count", type="int", default=3, min_val=2, max_val=5, description="Number of sealing barbs"),
            ParameterBound(name="stem_length", type="float", default=18.0, min_val=10.0, max_val=35.0, description="Stem length"),
        ]
    ),
    "bowden_ptfe_tube_coupler_pc4_m6": ComponentDefinition(
        component_type="bowden_ptfe_tube_coupler_pc4_m6",
        category="fluidics",
        standard="PC4-M6 / PC4-M10 Pneumatic Push-to-Connect Thread",
        description="M6 or M10 metric threaded hole pocket for standard 4mm PTFE Bowden tube fittings.",
        parameters=[
            ParameterBound(name="thread_spec", type="str", default="M6-1.0", description="'M6-1.0' (PC4-M6) or 'M10-1.0' (PC4-M10)"),
            ParameterBound(name="ptfe_bore_dia", type="float", default=4.2, min_val=4.0, max_val=4.5, description="Through-hole for 4mm OD tube"),
        ]
    ),
    "venturi_suction_funnel": ComponentDefinition(
        component_type="venturi_suction_funnel",
        category="fluidics",
        standard="Bernoulli Venturi Constriction Vacuum Funnel",
        description="Fluid constriction chamber creating low pressure for vacuum generators and aspirators.",
        parameters=[
            ParameterBound(name="inlet_dia", type="float", default=20.0, min_val=10.0, max_val=50.0, description="Inlet cone diameter"),
            ParameterBound(name="throat_dia", type="float", default=6.0, min_val=2.5, max_val=15.0, description="Constriction throat diameter"),
            ParameterBound(name="total_length", type="float", default=50.0, min_val=25.0, max_val=120.0, description="Nozzle total length"),
        ]
    ),

    # =========================================================================
    # 19. EXTENDED ELECTRONICS, SENSOR MOUNTS & ENCLOSURE HARDWARE
    # =========================================================================
    "raspberry_pi_4_mounting_bosses": ComponentDefinition(
        component_type="raspberry_pi_4_mounting_bosses",
        category="electronics",
        standard="Raspberry Pi 4 Model B Standard Mounting Form Factor (58x49mm PCD)",
        description="Four M2.5 standoff boss pillars positioned for Raspberry Pi 4B / 3B+ single board computers.",
        parameters=[
            ParameterBound(name="boss_height", type="float", default=6.0, min_val=3.0, max_val=20.0, description="Standoff boss height"),
            ParameterBound(name="boss_outer_dia", type="float", default=5.5, min_val=4.0, max_val=8.0, description="Boss diameter"),
            ParameterBound(name="screw_type", type="str", default="M2.5", description="'M2.5' clearance or heat-set insert"),
        ]
    ),
    "arduino_uno_mounting_bosses": ComponentDefinition(
        component_type="arduino_uno_mounting_bosses",
        category="electronics",
        standard="Arduino Uno R3 / Leonardo / Mega Asymmetric Hole Pattern",
        description="Four precision standoff bosses matching the legacy offset mounting layout of Arduino Uno.",
        parameters=[
            ParameterBound(name="boss_height", type="float", default=6.0, min_val=3.0, max_val=20.0, description="Standoff pillar height"),
            ParameterBound(name="screw_size", type="str", default="M3", description="Mounting screw size"),
        ]
    ),
    "esp32_wroom_devkit_holder": ComponentDefinition(
        component_type="esp32_wroom_devkit_holder",
        category="electronics",
        standard="ESP32 NodeMCU 30-Pin / 38-Pin Development Board Cradle",
        description="Dual snap-in retaining rail cradle with clearance pocket for bottom header pins.",
        parameters=[
            ParameterBound(name="board_width", type="float", default=28.5, min_val=25.0, max_val=32.0, description="PCB width between rails"),
            ParameterBound(name="board_length", type="float", default=52.0, min_val=45.0, max_val=60.0, description="PCB length"),
        ]
    ),
    "cable_gland_strain_relief_pg7": ComponentDefinition(
        component_type="cable_gland_strain_relief_pg7",
        category="electronics",
        standard="DIN 40430 PG7 / PG9 Waterproof Cable Gland Boss",
        description="Reinforced cylindrical boss with internal threads for watertight cable glands.",
        parameters=[
            ParameterBound(name="gland_size", type="str", default="PG7", description="'PG7' (12.5mm), 'PG9' (15.2mm), 'M12', 'M16'"),
            ParameterBound(name="wall_thickness", type="float", default=3.5, min_val=2.5, max_val=6.0, description="Boss wall thickness"),
        ]
    ),
    "keystone_jack_snap_pocket": ComponentDefinition(
        component_type="keystone_jack_snap_pocket",
        category="electronics",
        standard="Standard Modular Keystone Jack Wall Plate Snap (14.5x16.0mm)",
        description="Standard snap-in cutout with retention tabs for RJ45 Ethernet, HDMI, and USB keystone jacks.",
        parameters=[
            ParameterBound(name="plate_thickness", type="float", default=2.4, min_val=1.6, max_val=3.5, description="Faceplate thickness"),
        ]
    ),
    "toggle_rocker_switch_cutout": ComponentDefinition(
        component_type="toggle_rocker_switch_cutout",
        category="electronics",
        standard="KCD1 / KCD4 Rectangular Snap-In Rocker Power Switch",
        description="Rectangular bezel snap cutout with serrated rib notches for power switches.",
        parameters=[
            ParameterBound(name="switch_type", type="str", default="KCD1", description="'KCD1' (19x13mm) or 'KCD4' (28x21mm)"),
            ParameterBound(name="panel_thickness", type="float", default=2.2, min_val=1.2, max_val=3.5, description="Enclosure panel thickness"),
        ]
    ),
    "potentiometer_dial_boss": ComponentDefinition(
        component_type="potentiometer_dial_boss",
        category="electronics",
        standard="16mm Alpha / RV09 Rotary Potentiometer with Anti-Rotation Lug",
        description="Center shaft clearance hole with recessed index pin slot to prevent pot body spinning.",
        parameters=[
            ParameterBound(name="shaft_dia", type="float", default=7.2, min_val=6.5, max_val=10.0, description="Shaft bushing hole"),
            ParameterBound(name="anti_rotation_offset", type="float", default=7.8, min_val=5.0, max_val=12.0, description="Lug pin center distance"),
        ]
    ),
    "iec_power_inlet_c14_socket": ComponentDefinition(
        component_type="iec_power_inlet_c14_socket",
        category="electronics",
        standard="IEC 60320 C14 Fused Power Entry Module with Rocker Switch",
        description="Standard rectangular snap/screw cutout for fused desktop power entry sockets.",
        parameters=[
            ParameterBound(name="screw_pitch", type="float", default=40.0, min_val=36.0, max_val=45.0, description="Center distance between flange screws"),
            ParameterBound(name="screw_size", type="str", default="M3-0.5", description="Flange screw size"),
        ]
    ),
    "o_ring_gasket_seal_groove": ComponentDefinition(
        component_type="o_ring_gasket_seal_groove",
        category="electronics",
        standard="Continuous IP67 Rubber O-Ring / Silicone Gasket Perimeter Channel",
        description="Dovetail or rectangular groove with 15% squeeze ratio for waterproof enclosure lids.",
        parameters=[
            ParameterBound(name="cord_thickness", type="float", default=2.5, min_val=1.5, max_val=5.0, description="O-ring cord diameter"),
            ParameterBound(name="groove_depth", type="float", default=2.1, min_val=1.2, max_val=4.2, description="Calculated 15% squeeze depth"),
        ]
    ),
    "battery_holder_18650_clip": ComponentDefinition(
        component_type="battery_holder_18650_clip",
        category="electronics",
        standard="Single / Dual 18650 Cylindrical Li-Ion Cell Spring Cradle",
        description="Curved retaining cradle with leaf spring clip ears and terminal wire channels.",
        parameters=[
            ParameterBound(name="cell_count", type="int", default=1, min_val=1, max_val=4, description="Number of parallel battery slots"),
            ParameterBound(name="cell_diameter", type="float", default=18.6, min_val=18.0, max_val=22.0, description="Nominal cell OD clearance"),
            ParameterBound(name="cell_length", type="float", default=65.5, min_val=65.0, max_val=70.0, description="Nominal cell length"),
        ]
    ),
    "pcb_slide_in_card_guide": ComponentDefinition(
        component_type="pcb_slide_in_card_guide",
        category="electronics",
        standard="1.6mm FR4 Circuit Board Slide-In Card Guide Rails",
        description="Opposed vertical or horizontal guide channels for tool-free circuit board insertion.",
        parameters=[
            ParameterBound(name="slot_width", type="float", default=2.0, min_val=1.6, max_val=3.0, description="Slot width for 1.6mm PCB"),
            ParameterBound(name="slot_depth", type="float", default=3.0, min_val=2.0, max_val=6.0, description="Guide channel depth"),
            ParameterBound(name="guide_length", type="float", default=60.0, min_val=20.0, max_val=160.0, description="Length of card guide"),
        ]
    ),

    # =========================================================================
    # 20. EXTENDED DFM & PRINTING ENHANCEMENT MASKS
    # =========================================================================
    "bridging_sacrificial_support_membrane": ComponentDefinition(
        component_type="bridging_sacrificial_support_membrane",
        category="dfm",
        standard="0.2mm Single-Layer Sacrificial Bridging Floor",
        description="Thin 0.2mm printable bridging floor over holes, drilled out with an Allen key post-print.",
        parameters=[
            ParameterBound(name="layer_height", type="float", default=0.2, min_val=0.12, max_val=0.3, description="Sacrificial membrane thickness"),
            ParameterBound(name="span_dia", type="float", default=8.0, min_val=3.0, max_val=25.0, description="Hole diameter"),
        ]
    ),
    "anti_warp_corner_brim_mouse_ear": ComponentDefinition(
        component_type="anti_warp_corner_brim_mouse_ear",
        category="dfm",
        standard="Zero-Lift Anti-Warp Corner Adhesion Disc",
        description="Single-layer 0.2-0.4mm sacrificial disc placed at sharp 90-degree corners to stop corner peeling.",
        parameters=[
            ParameterBound(name="disc_diameter", type="float", default=18.0, min_val=10.0, max_val=30.0, description="Adhesion disc diameter"),
            ParameterBound(name="thickness", type="float", default=0.28, min_val=0.2, max_val=0.6, description="Brim thickness"),
        ]
    )
}
