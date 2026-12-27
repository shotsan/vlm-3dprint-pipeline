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
