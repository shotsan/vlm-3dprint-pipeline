"""Tests for Studio Debug Observability, Per-Feature CAD Profiling, and /api/debug/* endpoints."""

from pathlib import Path
from fastapi.testclient import TestClient

from vlm_pipeline.studio.debug_trace import DebugTraceStore
from vlm_pipeline.library.cad_engine import GenerativeCADBuilder
from vlm_pipeline.workflow.schema import GenerativeCADPlan, GenerativeFeature, SketchProfile
from vlm_pipeline.workflow.verifier import CADVerifier


def test_debug_trace_store_persists_runs_and_events(tmp_path: Path):
    store = DebugTraceStore(tmp_path)
    run_id = store.start_run(
        endpoint="/api/chat/stream",
        provider="antigravity",
        model="inherit",
        cad_mode="generative",
        user_message="Design a flanged bracket",
    )
    store.set_run_fields(run_id, prompt_sent="FULL PROMPT", raw_vlm_response="RAW REPLY")
    store.add_step(run_id, "compile.start", "Compiling OpenCASCADE CAD")
    store.add_step(run_id, "stage1.done", "Overhang warning", level="WARN", duration_ms=123.4)
    store.upsert_attempt(run_id, 1, {
        "engine": "cad-json",
        "compile_ms": 250.5,
        "passed": False,
        "stage1": {"passed": True, "issues": [], "warnings": ["High overhangs"]},
        "stage2": {"passed": False, "skipped": False, "issues": ["Silhouette mismatch"]},
    })
    store.finish_run(run_id, status="failed", part_name="flanged_bracket", verified=False)

    # Re-instantiate from disk to confirm JSONL persistence
    reloaded = DebugTraceStore(tmp_path)
    runs = reloaded.list_runs()
    assert len(runs) == 1
    assert runs[0]["run_id"] == run_id
    assert runs[0]["status"] == "failed"
    assert runs[0]["summary"]["error_count"] >= 1
    assert runs[0]["summary"]["warning_count"] >= 2

    detail = reloaded.get_run(run_id)
    assert detail is not None
    assert detail["prompt_sent"] == "FULL PROMPT"
    assert detail["raw_vlm_response"] == "RAW REPLY"
    assert len(detail["attempts"]) == 1
    assert detail["attempts"][0]["stage2"]["issues"] == ["Silhouette mismatch"]

    events = reloaded.list_events()
    assert len(events) >= 2


def test_per_feature_cad_profiling_report(tmp_path: Path):
    plan = GenerativeCADPlan(
        part_name="profiled_pillar",
        description="Two-feature test solid for per-feature profiling.",
        features=[
            GenerativeFeature(
                feature_id="base_pad",
                operation="LOFT",
                boolean="BASE",
                ruled=True,
                profiles=[
                    SketchProfile(origin=[0, 0, 0], normal=[0, 0, 1], x_dir=[1, 0, 0], shape="circle", parameters={"radius": 12.0}),
                    SketchProfile(origin=[0, 0, 8], normal=[0, 0, 1], x_dir=[1, 0, 0], shape="circle", parameters={"radius": 12.0}),
                ],
            ),
            GenerativeFeature(
                feature_id="center_bore",
                operation="LOFT",
                boolean="DIFFERENCE",
                ruled=True,
                profiles=[
                    SketchProfile(origin=[0, 0, -1], normal=[0, 0, 1], x_dir=[1, 0, 0], shape="circle", parameters={"radius": 4.0}),
                    SketchProfile(origin=[0, 0, 9], normal=[0, 0, 1], x_dir=[1, 0, 0], shape="circle", parameters={"radius": 4.0}),
                ],
            ),
        ],
    )
    part, report = GenerativeCADBuilder.build_generative_plan_with_report(plan)
    assert part is not None
    assert report["total_compile_ms"] >= 0.0
    trace = report["feature_trace"]
    assert len(trace) == 2
    assert trace[0]["feature_id"] == "base_pad"
    assert trace[0]["status"] == "ok"
    assert trace[0]["volume_delta_mm3"] > 0
    assert trace[0]["bbox_mm"]["min_z"] == 0.0
    assert trace[1]["feature_id"] == "center_bore"
    assert trace[1]["volume_delta_mm3"] < 0


def test_debug_api_endpoints_and_ui_tab():
    from vlm_pipeline.studio import server

    client = TestClient(server.app)

    r_ui = client.get("/")
    assert r_ui.status_code == 200
    assert 'id="tabDebugBtn"' in r_ui.text
    assert 'id="debugPanel"' in r_ui.text

    r_traces = client.get("/api/debug/traces")
    assert r_traces.status_code == 200
    payload = r_traces.json()
    assert "runs" in payload
    assert "log_file" in payload

    r_events = client.get("/api/debug/events")
    assert r_events.status_code == 200
    assert "events" in r_events.json()


def test_stage2_hard_visual_score_and_silhouette_gate():
    # Even if VLM attempts to rubber-stamp passed=true, low visual_score or poor silhouette must fail
    low_score = CADVerifier._parse_stage2_json(
        '{"passed": true, "visual_score": 4, "silhouette_match": "partial", "issues": [], "fix_instructions": "Smooth hip transition"}'
    )
    assert low_score.passed is False
    assert low_score.visual_score == 4
    assert any("below minimum threshold" in i for i in low_score.issues)

    poor_sil = CADVerifier._parse_stage2_json(
        '{"passed": true, "visual_score": 7, "silhouette_match": "poor", "issues": [], "fix_instructions": "Fix helmet silhouette"}'
    )
    assert poor_sil.passed is False
    assert poor_sil.silhouette_match == "poor"
    assert any("poor" in i for i in poor_sil.issues)

    passing = CADVerifier._parse_stage2_json(
        '{"passed": true, "visual_score": 8, "silhouette_match": "good", "issues": [], "fix_instructions": ""}'
    )
    assert passing.passed is True
    assert passing.visual_score == 8
    assert passing.silhouette_match == "good"


def test_stage1_catches_exposed_junction_shelf_and_passes_when_tucked(tmp_path: Path):
    from vlm_pipeline.workflow.compiler import AssemblyCompiler

    # Bad junction: limb top cap at Z=40 reaches Y=18mm while torso at Z=40 only reaches Y=12mm -> exposed flat shelf!
    bad_plan = GenerativeCADPlan(
        part_name="exposed_shelf_test",
        description="Limb protrudes past waist leaving exposed flat horizontal shelf.",
        features=[
            GenerativeFeature(
                feature_id="torso",
                operation="LOFT",
                boolean="BASE",
                ruled=False,
                profiles=[
                    SketchProfile(origin=[0, 0, 25], normal=[0, 0, 1], x_dir=[1, 0, 0], shape="ellipse", parameters={"x_radius": 10.0, "y_radius": 12.0}),
                    SketchProfile(origin=[0, 0, 55], normal=[0, 0, 1], x_dir=[1, 0, 0], shape="ellipse", parameters={"x_radius": 10.0, "y_radius": 12.0}),
                ],
            ),
            GenerativeFeature(
                feature_id="protruding_thigh",
                operation="LOFT",
                boolean="UNION",
                ruled=False,
                profiles=[
                    SketchProfile(origin=[0, 10, 0], normal=[0, 0, 1], x_dir=[1, 0, 0], shape="ellipse", parameters={"x_radius": 8.0, "y_radius": 8.0}),
                    SketchProfile(origin=[0, 10, 40], normal=[0, 0, 1], x_dir=[1, 0, 0], shape="ellipse", parameters={"x_radius": 8.0, "y_radius": 8.0}),
                ],
            ),
        ],
    )
    out_bad = AssemblyCompiler.compile_to_cad(bad_plan, tmp_path / "bad")
    s1_bad = CADVerifier.run_stage1(out_bad["stl"], build_report=out_bad["build_report"])
    assert len(out_bad["build_report"]["exposed_junction_shelves"]) >= 1
    assert s1_bad.passed is False
    assert any("protruding_thigh" in iss and "shelf" in iss.lower() for iss in s1_bad.issues)

    # Fixed junction: extra tapered root station tucked completely inside torso (Y=5 +/- 5 -> [0, 10] < 12mm)
    good_plan = GenerativeCADPlan(
        part_name="tucked_junction_test",
        description="Limb root tapered and tucked cleanly inside torso.",
        features=[
            GenerativeFeature(
                feature_id="torso",
                operation="LOFT",
                boolean="BASE",
                ruled=False,
                profiles=[
                    SketchProfile(origin=[0, 0, 25], normal=[0, 0, 1], x_dir=[1, 0, 0], shape="ellipse", parameters={"x_radius": 10.0, "y_radius": 12.0}),
                    SketchProfile(origin=[0, 0, 55], normal=[0, 0, 1], x_dir=[1, 0, 0], shape="ellipse", parameters={"x_radius": 10.0, "y_radius": 12.0}),
                ],
            ),
            GenerativeFeature(
                feature_id="tucked_thigh",
                operation="LOFT",
                boolean="UNION",
                ruled=False,
                profiles=[
                    SketchProfile(origin=[0, 10, 0], normal=[0, 0, 1], x_dir=[1, 0, 0], shape="ellipse", parameters={"x_radius": 8.0, "y_radius": 8.0}),
                    SketchProfile(origin=[0, 8.5, 28], normal=[0, 0, 1], x_dir=[1, 0, 0], shape="ellipse", parameters={"x_radius": 7.5, "y_radius": 7.5}),
                    SketchProfile(origin=[0, 4.0, 40], normal=[0, 0, 1], x_dir=[1, 0, 0], shape="ellipse", parameters={"x_radius": 5.0, "y_radius": 5.0}),
                ],
            ),
        ],
    )
    out_good = AssemblyCompiler.compile_to_cad(good_plan, tmp_path / "good")
    s1_good = CADVerifier.run_stage1(out_good["stl"], build_report=out_good["build_report"])
    assert len(out_good["build_report"]["exposed_junction_shelves"]) == 0
    assert s1_good.passed is True


def test_surface_modifier_smooth_blend_watertight(tmp_path: Path):
    from vlm_pipeline.workflow.compiler import AssemblyCompiler
    from vlm_pipeline.workflow.schema import SurfaceModifier

    plan = GenerativeCADPlan(
        part_name="smooth_blended_part",
        description="Two joined solids smoothed via SDF blend.",
        features=[
            GenerativeFeature(
                feature_id="base_body",
                operation="LOFT",
                boolean="BASE",
                ruled=True,
                fillet_mm=1.0,
                profiles=[
                    SketchProfile(origin=[0, 0, 0], normal=[0, 0, 1], x_dir=[1, 0, 0], shape="rounded_rect", parameters={"width": 30, "height": 20, "corner_radius": 3.0}),
                    SketchProfile(origin=[0, 0, 20], normal=[0, 0, 1], x_dir=[1, 0, 0], shape="rounded_rect", parameters={"width": 30, "height": 20, "corner_radius": 3.0}),
                ],
            ),
            GenerativeFeature(
                feature_id="top_boss",
                operation="LOFT",
                boolean="UNION",
                ruled=True,
                profiles=[
                    SketchProfile(origin=[0, 0, 16], normal=[0, 0, 1], x_dir=[1, 0, 0], shape="circle", parameters={"radius": 7.0}),
                    SketchProfile(origin=[0, 0, 32], normal=[0, 0, 1], x_dir=[1, 0, 0], shape="circle", parameters={"radius": 7.0}),
                ],
            ),
        ],
        surface_modifier=SurfaceModifier(pattern="smooth", blend_radius_mm=2.0, resolution=100),
    )
    out = AssemblyCompiler.compile_to_cad(plan, tmp_path / "smooth")
    s1 = CADVerifier.run_stage1(out["stl"], build_report=out["build_report"])
    assert s1.passed is True
    assert s1.audit is not None and s1.audit.is_watertight is True
    assert s1.audit.connected_shells == 1


def test_tilted_mirror_y_loft_preserves_positive_volume_and_watertight(tmp_path: Path):
    from vlm_pipeline.workflow.compiler import AssemblyCompiler

    plan = GenerativeCADPlan(
        part_name="tilted_mirrored_arms",
        description="Torso with tilted symmetric mirrored limbs.",
        features=[
            GenerativeFeature(
                feature_id="torso",
                operation="LOFT",
                boolean="BASE",
                ruled=False,
                profiles=[
                    SketchProfile(origin=[0, 0, 0], normal=[0, 0, 1], x_dir=[1, 0, 0], shape="ellipse", parameters={"x_radius": 14.0, "y_radius": 18.0}),
                    SketchProfile(origin=[0, 0, 60], normal=[0, 0, 1], x_dir=[1, 0, 0], shape="ellipse", parameters={"x_radius": 14.0, "y_radius": 18.0}),
                ],
            ),
            GenerativeFeature(
                feature_id="tilted_arm",
                operation="LOFT",
                boolean="UNION",
                ruled=False,
                mirror_y=True,
                profiles=[
                    SketchProfile(origin=[0, 12, 48], normal=[0.1, 0.35, -0.93], x_dir=[1, 0, 0], shape="ellipse", parameters={"x_radius": 5.0, "y_radius": 4.0}),
                    SketchProfile(origin=[2, 22, 24], normal=[0.1, 0.25, -0.96], x_dir=[1, 0, 0], shape="ellipse", parameters={"x_radius": 4.5, "y_radius": 3.8}),
                    SketchProfile(origin=[4, 24, 8], normal=[0.0, 0.0, -1.0], x_dir=[1, 0, 0], shape="ellipse", parameters={"x_radius": 3.5, "y_radius": 3.0}),
                ],
            ),
        ],
    )
    out = AssemblyCompiler.compile_to_cad(plan, tmp_path / "mirrored")
    trace = out["build_report"]["feature_trace"]
    arm_orig = [t for t in trace if t["feature_id"] == "tilted_arm"][0]
    arm_mir = [t for t in trace if t["feature_id"] == "tilted_arm_mirror"][0]
    assert arm_orig["volume_delta_mm3"] > 500
    assert abs(arm_orig["volume_delta_mm3"] - arm_mir["volume_delta_mm3"]) < 10.0
    s1 = CADVerifier.run_stage1(out["stl"], build_report=out["build_report"])
    assert s1.audit is not None
    assert s1.audit.is_watertight is True
    assert s1.audit.non_manifold_edges == 0
    assert s1.audit.connected_shells == 1


def test_bspline_loft_overshoot_auto_stabilizes_to_ruled(tmp_path: Path):
    """Smooth loft with sharp bend + tightly-spaced wrist stations must not balloon via Runge ringing."""
    from vlm_pipeline.workflow.compiler import AssemblyCompiler

    plan = GenerativeCADPlan(
        part_name="bent_arm_runge_guard",
        description="Sharply bent 9-station arm loft that previously triggered OCCT B-spline overshoot.",
        features=[
            GenerativeFeature(
                feature_id="arm",
                operation="LOFT",
                boolean="BASE",
                ruled=False,
                profiles=[
                    SketchProfile(origin=[0.5, 11.0, 125.0], normal=[0.0, 0.94, -0.341], x_dir=[1.0, 0.0, 0.0], shape="rounded_rect", parameters={"width": 8.0, "height": 7.2, "corner_radius": 2.5}),
                    SketchProfile(origin=[0.2, 21.5, 122.0], normal=[0.0, 0.643, -0.766], x_dir=[1.0, 0.0, 0.0], shape="rounded_rect", parameters={"width": 10.6, "height": 9.8, "corner_radius": 3.4}),
                    SketchProfile(origin=[-0.5, 25.0, 110.5], normal=[0.0, 0.242, -0.97], x_dir=[1.0, 0.0, 0.0], shape="rounded_rect", parameters={"width": 10.2, "height": 9.2, "corner_radius": 3.2}),
                    SketchProfile(origin=[-1.0, 26.8, 99.0], normal=[0.14, 0.07, -0.988], x_dir=[0.99, -0.01, 0.14], shape="rounded_rect", parameters={"width": 8.8, "height": 8.0, "corner_radius": 2.8}),
                    SketchProfile(origin=[1.8, 27.6, 89.0], normal=[0.24, 0.02, -0.971], x_dir=[0.971, -0.005, 0.24], shape="rounded_rect", parameters={"width": 11.6, "height": 9.6, "corner_radius": 2.6}),
                    SketchProfile(origin=[4.2, 27.2, 79.5], normal=[0.24, -0.06, -0.969], x_dir=[0.971, 0.015, 0.24], shape="rounded_rect", parameters={"width": 7.6, "height": 6.4, "corner_radius": 2.0}),
                    SketchProfile(origin=[5.4, 26.8, 74.8], normal=[0.24, -0.06, -0.969], x_dir=[0.971, 0.015, 0.24], shape="rounded_rect", parameters={"width": 10.2, "height": 8.2, "corner_radius": 2.0}),
                    SketchProfile(origin=[6.2, 26.5, 71.2], normal=[0.24, -0.06, -0.969], x_dir=[0.971, 0.015, 0.24], shape="rounded_rect", parameters={"width": 8.8, "height": 7.0, "corner_radius": 1.8}),
                    SketchProfile(origin=[6.6, 26.4, 69.5], normal=[0.24, -0.06, -0.969], x_dir=[0.971, 0.015, 0.24], shape="rounded_rect", parameters={"width": 5.0, "height": 4.0, "corner_radius": 1.2}),
                ],
            ),
        ],
    )
    out = AssemblyCompiler.compile_to_cad(plan, tmp_path / "arm_guard")
    s1 = CADVerifier.run_stage1(out["stl"], build_report=out["build_report"])
    assert s1.audit is not None
    assert s1.audit.is_watertight is True
    assert s1.audit.non_manifold_edges == 0
    # X span must stay tightly bounded (~16 mm), NOT balloon to 53 mm via B-spline overshoot
    assert s1.bbox_mm["max_x"] - s1.bbox_mm["min_x"] < 20.0
    assert s1.bbox_mm["min_y"] > 5.0
