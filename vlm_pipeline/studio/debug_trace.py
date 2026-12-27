"""Structured Observability, Pipeline Trace Store, and File/Console Logger for Bambu VLM Studio.

Captures full end-to-end execution traces for every CAD generation, verification attempt,
auto-repair turn, STL/STEP import, and OrcaSlicer job so failures, slow compiles, visual
verifier verdicts, and silent geometry issues can be diagnosed directly in the Studio Debug tab.
"""

from __future__ import annotations

import copy
import json
import logging
import shutil
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional


MAX_STORED_RUNS = 40
MAX_STORED_EVENTS = 400
MAX_TEXT_FIELD = 120_000


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _truncate(text: Optional[str], limit: int = MAX_TEXT_FIELD) -> str:
    if not text:
        return ""
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n... [truncated {len(text) - limit} chars]"


def _setup_studio_logger(log_path: Path) -> logging.Logger:
    logger = logging.getLogger("vlm_pipeline.studio")
    logger.setLevel(logging.INFO)
    logger.propagate = False

    if not logger.handlers:
        fmt = logging.Formatter(
            "%(asctime)s [%(levelname)s] [%(name)s] %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        stream_h = logging.StreamHandler()
        stream_h.setFormatter(fmt)
        logger.addHandler(stream_h)

        try:
            log_path.parent.mkdir(parents=True, exist_ok=True)
            file_h = logging.FileHandler(log_path, encoding="utf-8")
            file_h.setFormatter(fmt)
            logger.addHandler(file_h)
        except Exception:
            pass
    return logger


class DebugTraceStore:
    """Thread-safe in-memory + JSONL-persisted observability store for Studio runs and system events."""

    def __init__(self, session_dir: Path) -> None:
        self.session_dir = Path(session_dir)
        self.traces_file = self.session_dir / "debug_traces.jsonl"
        self.events_file = self.session_dir / "debug_events.jsonl"
        self.log_file = self.session_dir / "studio_debug.log"
        self.previews_dir = self.session_dir / "debug_previews"
        self._lock = threading.RLock()
        self._runs: List[Dict[str, Any]] = []
        self._run_index: Dict[str, Dict[str, Any]] = {}
        self._events: List[Dict[str, Any]] = []
        self.logger = _setup_studio_logger(self.log_file)
        self._load_persisted()

    def _load_persisted(self) -> None:
        with self._lock:
            if self.traces_file.exists():
                try:
                    lines = self.traces_file.read_text(encoding="utf-8").splitlines()
                    for line in lines[-MAX_STORED_RUNS:]:
                        line = line.strip()
                        if not line:
                            continue
                        obj = json.loads(line)
                        if isinstance(obj, dict) and obj.get("run_id"):
                            # Mark any previously-running traces from an abrupt server crash as interrupted
                            if obj.get("status") == "running":
                                obj["status"] = "interrupted"
                            self._runs.append(obj)
                            self._run_index[obj["run_id"]] = obj
                except Exception:
                    pass

            if self.events_file.exists():
                try:
                    lines = self.events_file.read_text(encoding="utf-8").splitlines()
                    for line in lines[-MAX_STORED_EVENTS:]:
                        line = line.strip()
                        if not line:
                            continue
                        obj = json.loads(line)
                        if isinstance(obj, dict):
                            self._events.append(obj)
                except Exception:
                    pass

    def _flush_runs(self) -> None:
        try:
            self.session_dir.mkdir(parents=True, exist_ok=True)
            payload = "\n".join(json.dumps(r, default=str) for r in self._runs[-MAX_STORED_RUNS:])
            tmp = self.traces_file.with_suffix(".tmp")
            tmp.write_text(payload + ("\n" if payload else ""), encoding="utf-8")
            tmp.replace(self.traces_file)
        except Exception:
            pass

    def _append_event_disk(self, event: Dict[str, Any]) -> None:
        try:
            self.session_dir.mkdir(parents=True, exist_ok=True)
            with self.events_file.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(event, default=str) + "\n")
        except Exception:
            pass

    def log_event(
        self,
        category: str,
        message: str,
        level: str = "INFO",
        details: Optional[Dict[str, Any]] = None,
        run_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Records a structured studio event to memory, disk, and the Python logger."""
        lvl = (level or "INFO").upper()
        event = {
            "id": uuid.uuid4().hex[:10],
            "timestamp": _utc_now_iso(),
            "level": lvl,
            "category": category,
            "message": message,
            "run_id": run_id,
            "details": details or {},
        }
        with self._lock:
            self._events.append(event)
            if len(self._events) > MAX_STORED_EVENTS:
                self._events = self._events[-MAX_STORED_EVENTS:]
            self._append_event_disk(event)

        log_line = f"[{category}]" + (f" [run={run_id}]" if run_id else "") + f" {message}"
        if lvl == "ERROR":
            self.logger.error(log_line)
        elif lvl == "WARN":
            self.logger.warning(log_line)
        else:
            self.logger.info(log_line)
        return event

    def start_run(
        self,
        *,
        endpoint: str,
        provider: str,
        model: Optional[str],
        cad_mode: str,
        user_message: str,
        conversation_id: Optional[str] = None,
        attached_image: Optional[str] = None,
        imported_model: Optional[str] = None,
    ) -> str:
        """Creates a new structured pipeline run trace and returns its run_id."""
        run_id = f"run_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
        run_obj: Dict[str, Any] = {
            "run_id": run_id,
            "started_at": _utc_now_iso(),
            "ended_at": None,
            "_t0": time.monotonic(),
            "duration_ms": 0.0,
            "status": "running",
            "endpoint": endpoint,
            "provider": provider,
            "model": model or "default",
            "cad_mode": cad_mode,
            "conversation_id": conversation_id,
            "user_message": user_message,
            "attached_image": attached_image,
            "imported_model": imported_model,
            "part_name": None,
            "engine": None,
            "prompt_sent": "",
            "prompt_chars": 0,
            "raw_vlm_response": "",
            "raw_vlm_chars": 0,
            "vlm_duration_ms": 0.0,
            "extracted_kind": None,
            "extracted_code": "",
            "attempts": [],
            "timeline": [],
            "summary": {
                "error_count": 0,
                "warning_count": 0,
                "attempts_count": 0,
                "verified": None,
                "updated_cad": False,
                "watertight": None,
                "connected_shells": None,
                "floating_shells": None,
                "overhang_faces": None,
            },
            "error": None,
        }
        with self._lock:
            self._runs.append(run_obj)
            self._run_index[run_id] = run_obj
            if len(self._runs) > MAX_STORED_RUNS:
                dropped = self._runs[:-MAX_STORED_RUNS]
                self._runs = self._runs[-MAX_STORED_RUNS:]
                for d in dropped:
                    self._run_index.pop(d["run_id"], None)
            self._flush_runs()

        self.log_event(
            category="run.start",
            message=f"{endpoint} provider={provider} mode={cad_mode} msg={user_message[:120]!r}",
            level="INFO",
            run_id=run_id,
        )
        return run_id

    def add_step(
        self,
        run_id: str,
        stage: str,
        message: str,
        level: str = "INFO",
        duration_ms: Optional[float] = None,
        details: Optional[Dict[str, Any]] = None,
    ) -> Optional[Dict[str, Any]]:
        """Appends a timestamped span/event onto a run's execution timeline."""
        lvl = (level or "INFO").upper()
        with self._lock:
            run_obj = self._run_index.get(run_id)
            if not run_obj:
                return None
            t0 = run_obj.get("_t0")
            elapsed_ms = round((time.monotonic() - t0) * 1000.0, 1) if isinstance(t0, (int, float)) else 0.0
            entry = {
                "timestamp": _utc_now_iso(),
                "t_ms": elapsed_ms,
                "level": lvl,
                "stage": stage,
                "message": message,
                "duration_ms": round(float(duration_ms), 1) if duration_ms is not None else None,
                "details": details or {},
            }
            run_obj["timeline"].append(entry)
            if lvl == "ERROR":
                run_obj["summary"]["error_count"] += 1
            elif lvl == "WARN":
                run_obj["summary"]["warning_count"] += 1
            self._flush_runs()

        log_msg = f"[{stage}] [run={run_id}] (+{elapsed_ms:.0f}ms) {message}"
        if lvl == "ERROR":
            self.logger.error(log_msg)
        elif lvl == "WARN":
            self.logger.warning(log_msg)
        else:
            self.logger.info(log_msg)
        return entry

    def set_run_fields(self, run_id: str, **fields: Any) -> None:
        with self._lock:
            run_obj = self._run_index.get(run_id)
            if not run_obj:
                return
            for key, val in fields.items():
                if key in ("prompt_sent", "raw_vlm_response", "extracted_code") and isinstance(val, str):
                    run_obj[key] = _truncate(val)
                    if key == "prompt_sent":
                        run_obj["prompt_chars"] = len(val)
                    elif key == "raw_vlm_response":
                        run_obj["raw_vlm_chars"] = len(val)
                else:
                    run_obj[key] = val
            self._flush_runs()

    def save_attempt_preview(self, run_id: str, attempt_num: int, src_png: Optional[Path]) -> Optional[str]:
        """Copies a staged 4-view verification PNG into persistent debug storage and returns its API URL."""
        if not src_png or not Path(src_png).exists():
            return None
        try:
            self.previews_dir.mkdir(parents=True, exist_ok=True)
            dst = self.previews_dir / f"{run_id}_attempt_{attempt_num}.png"
            shutil.copy2(src_png, dst)
            return f"/api/debug/attempt-preview/{run_id}/{attempt_num}.png"
        except Exception:
            return None

    def get_attempt_preview_path(self, run_id: str, attempt_num: int) -> Optional[Path]:
        safe_id = "".join(c for c in run_id if c.isalnum() or c in ("_", "-"))
        path = self.previews_dir / f"{safe_id}_attempt_{int(attempt_num)}.png"
        return path if path.exists() else None

    def upsert_attempt(self, run_id: str, attempt_num: int, data: Dict[str, Any]) -> None:
        """Creates or updates structured telemetry for a specific verification attempt (1-indexed)."""
        with self._lock:
            run_obj = self._run_index.get(run_id)
            if not run_obj:
                return
            attempts = run_obj["attempts"]
            target = None
            for item in attempts:
                if item.get("attempt") == attempt_num:
                    target = item
                    break
            if target is None:
                target = {"attempt": attempt_num}
                attempts.append(target)

            for k, v in data.items():
                if k in ("repair_prompt", "repair_raw_response", "compile_traceback", "code") and isinstance(v, str):
                    target[k] = _truncate(v)
                else:
                    target[k] = v

            run_obj["summary"]["attempts_count"] = len(attempts)
            self._flush_runs()

    def finish_run(
        self,
        run_id: str,
        *,
        status: str,
        part_name: Optional[str] = None,
        engine: Optional[str] = None,
        verified: Optional[bool] = None,
        updated_cad: bool = False,
        telemetry: Optional[Dict[str, Any]] = None,
        error: Optional[str] = None,
        conversation_id: Optional[str] = None,
    ) -> None:
        with self._lock:
            run_obj = self._run_index.get(run_id)
            if not run_obj:
                return
            t0 = run_obj.pop("_t0", None)
            if isinstance(t0, (int, float)):
                run_obj["duration_ms"] = round((time.monotonic() - t0) * 1000.0, 1)
            run_obj["ended_at"] = _utc_now_iso()
            run_obj["status"] = status
            if part_name:
                run_obj["part_name"] = part_name
            if engine:
                run_obj["engine"] = engine
            if conversation_id:
                run_obj["conversation_id"] = conversation_id
            if error:
                run_obj["error"] = error

            summary = run_obj["summary"]
            summary["verified"] = verified
            summary["updated_cad"] = updated_cad
            if telemetry:
                summary["watertight"] = telemetry.get("is_watertight")
                summary["connected_shells"] = telemetry.get("connected_shells")
                summary["floating_shells"] = telemetry.get("floating_shells")
                summary["overhang_faces"] = telemetry.get("overhang_faces")

            # Recompute warning/error counts including Stage 1/2 attempt issues & warnings
            err_cnt = sum(1 for t in run_obj["timeline"] if t.get("level") == "ERROR")
            warn_cnt = sum(1 for t in run_obj["timeline"] if t.get("level") == "WARN")
            for att in run_obj["attempts"]:
                if att.get("compile_error"):
                    err_cnt += 1
                s1 = att.get("stage1") or {}
                err_cnt += len(s1.get("issues") or [])
                warn_cnt += len(s1.get("warnings") or [])
                s2 = att.get("stage2") or {}
                if s2 and not s2.get("passed") and not s2.get("skipped"):
                    err_cnt += max(1, len(s2.get("issues") or []))
            summary["error_count"] = err_cnt
            summary["warning_count"] = warn_cnt
            self._flush_runs()

        self.log_event(
            category="run.finish",
            message=(
                f"status={status} part={part_name or '-'} duration={run_obj['duration_ms']:.0f}ms "
                f"attempts={len(run_obj['attempts'])} verified={verified} errors={summary['error_count']} warnings={summary['warning_count']}"
            ),
            level="ERROR" if status in ("error", "failed") else ("WARN" if summary["warning_count"] > 0 else "INFO"),
            run_id=run_id,
        )

    def list_runs(self, limit: int = 30) -> List[Dict[str, Any]]:
        """Returns compact summaries of recent runs (newest first)."""
        with self._lock:
            items = []
            for r in reversed(self._runs[-limit:]):
                t0 = r.get("_t0")
                dur_ms = (
                    round((time.monotonic() - t0) * 1000.0, 1)
                    if r.get("status") == "running" and isinstance(t0, (int, float))
                    else r.get("duration_ms", 0.0)
                )
                items.append({
                    "run_id": r["run_id"],
                    "started_at": r.get("started_at"),
                    "ended_at": r.get("ended_at"),
                    "duration_ms": dur_ms,
                    "status": r.get("status"),
                    "endpoint": r.get("endpoint"),
                    "provider": r.get("provider"),
                    "model": r.get("model"),
                    "cad_mode": r.get("cad_mode"),
                    "part_name": r.get("part_name"),
                    "engine": r.get("engine"),
                    "user_message": (r.get("user_message") or "")[:160],
                    "summary": copy.deepcopy(r.get("summary") or {}),
                    "error": r.get("error"),
                })
            return items

    def get_run(self, run_id: str) -> Optional[Dict[str, Any]]:
        """Returns the full deep trace object for a given run_id."""
        with self._lock:
            r = self._run_index.get(run_id)
            if not r:
                return None
            out = copy.deepcopy({k: v for k, v in r.items() if k != "_t0"})
            if r.get("status") == "running" and isinstance(r.get("_t0"), (int, float)):
                out["duration_ms"] = round((time.monotonic() - r["_t0"]) * 1000.0, 1)
            return out

    def list_events(self, limit: int = 150) -> List[Dict[str, Any]]:
        with self._lock:
            return copy.deepcopy(list(reversed(self._events[-limit:])))

    def clear(self) -> None:
        with self._lock:
            self._runs.clear()
            self._run_index.clear()
            self._events.clear()
            for f in (self.traces_file, self.events_file):
                try:
                    if f.exists():
                        f.unlink()
                except OSError:
                    pass
            try:
                if self.previews_dir.exists():
                    shutil.rmtree(self.previews_dir, ignore_errors=True)
            except Exception:
                pass
