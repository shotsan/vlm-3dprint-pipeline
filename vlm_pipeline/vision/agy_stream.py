"""Interactive streaming bridge for Google Antigravity CLI (`agy --output-format stream-json`).

Provides:
- Persistent multi-turn conversation memory via `--resume <conversation_id>`
- Real-time NDJSON token streaming (`text_delta`, live step/thinking status)
- Immediate cancellation of an active turn (`cancel()`)
"""

import json
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Dict, Generator, List, Optional


class AntigravityStreamBridge:
    """Manages an interactive, cancellable, multi-turn streaming session with `agy`."""

    def __init__(self, state_file: Optional[Path] = None):
        self.state_file = state_file
        self.conversation_id: Optional[str] = None
        self._lock = threading.Lock()
        self._active_proc: Optional[subprocess.Popen] = None
        self._cancelled = False
        self._load_conversation_id()

    def _load_conversation_id(self) -> None:
        if self.state_file and self.state_file.exists():
            try:
                cid = self.state_file.read_text(encoding="utf-8").strip()
                if cid:
                    self.conversation_id = cid
            except Exception:
                pass

    def _save_conversation_id(self, cid: str) -> None:
        self.conversation_id = cid
        if self.state_file:
            try:
                self.state_file.parent.mkdir(parents=True, exist_ok=True)
                self.state_file.write_text(cid, encoding="utf-8")
            except Exception:
                pass

    def reset(self) -> None:
        """Clears conversation memory so the next turn starts a fresh Antigravity session."""
        self.cancel()
        self.conversation_id = None
        if self.state_file and self.state_file.exists():
            try:
                self.state_file.unlink()
            except OSError:
                pass

    def cancel(self) -> bool:
        """Immediately terminates any active `agy` turn."""
        with self._lock:
            self._cancelled = True
            proc = self._active_proc
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()
            except Exception:
                pass
            return True
        return False

    def is_busy(self) -> bool:
        with self._lock:
            return self._active_proc is not None and self._active_proc.poll() is None

    def stream_turn(
        self,
        prompt: str,
        model: Optional[str] = None,
        effort: Optional[str] = None,
        add_dirs: Optional[List[Path]] = None,
    ) -> Generator[Dict[str, Any], None, None]:
        """Runs one interactive turn on `agy`, yielding real-time streaming events."""
        agy_bin = shutil.which("agy") or "/home/santosh/.local/bin/agy"
        if not shutil.which("agy") and not Path(agy_bin).exists():
            yield {"type": "error", "message": "Antigravity CLI ('agy') not found in PATH."}
            return

        cmd = [agy_bin, "--disable-slash-commands", "--output-format", "stream-json"]
        if self.conversation_id:
            cmd.extend(["--resume", self.conversation_id])
        if model and model not in ("inherit", "default", ""):
            cmd.extend(["--model", model])
        if effort and effort in ("low", "medium", "high", "xhigh", "max"):
            cmd.extend(["--effort", effort])
        for d in (add_dirs or []):
            if d and Path(d).exists():
                cmd.extend(["--add-dir", str(Path(d).resolve())])
        cmd.extend(["-p", prompt])

        with self._lock:
            self._cancelled = False

        yield {"type": "status", "message": "Connecting to Antigravity..."}
        turn_t0 = time.monotonic()

        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                bufsize=1,
            )
        except Exception as e:
            yield {"type": "error", "message": f"Failed to launch Antigravity CLI: {e}"}
            return

        with self._lock:
            self._active_proc = proc

        full_text_chunks = []
        final_result: Optional[Dict[str, Any]] = None
        saw_thinking = False

        try:
            assert proc.stdout is not None
            for raw_line in proc.stdout:
                with self._lock:
                    if self._cancelled:
                        yield {"type": "cancelled", "message": "Generation cancelled by user."}
                        return

                line = raw_line.strip()
                if not line:
                    continue
                try:
                    ev = json.loads(line)
                except json.JSONDecodeError:
                    # Fallback plain text line
                    full_text_chunks.append(line)
                    yield {"type": "delta", "text": line + "\n"}
                    continue

                ev_type = ev.get("event")
                if ev_type == "init":
                    cid = ev.get("conversation_id")
                    if cid:
                        self._save_conversation_id(cid)
                    yield {"type": "init", "conversation_id": cid}
                    yield {"type": "status", "message": "Antigravity is thinking..."}

                elif ev_type == "step_update":
                    su = ev.get("step_update") or {}
                    step_type = su.get("step_type", "")
                    state = su.get("state", "")
                    delta = su.get("text_delta")

                    if step_type in ("thinking", "planner_thinking") and not saw_thinking:
                        saw_thinking = True
                        yield {"type": "status", "message": "Antigravity is reasoning..."}
                    elif step_type in ("tool_call", "view_file", "read_file") and state == "ACTIVE":
                        yield {"type": "status", "message": "Antigravity is inspecting attached image..."}

                    if delta:
                        full_text_chunks.append(delta)
                        yield {"type": "delta", "text": delta}
                    elif step_type == "agent_response" and state == "ACTIVE":
                        yield {"type": "status", "message": "Antigravity is responding..."}

                elif ev_type == "result":
                    res = ev.get("result") or {}
                    cid = res.get("conversation_id") or self.conversation_id
                    if cid:
                        self._save_conversation_id(cid)
                    final_result = res

            proc.wait()

            with self._lock:
                if self._cancelled:
                    yield {"type": "cancelled", "message": "Generation cancelled by user."}
                    return

            stderr_text = ""
            if proc.stderr is not None:
                try:
                    stderr_text = proc.stderr.read().strip()
                except Exception:
                    pass

            if proc.returncode != 0 and not final_result:
                # If --resume failed due to an expired/invalid conversation ID, clear it for next turn
                lower_err = stderr_text.lower()
                if self.conversation_id and any(k in lower_err for k in ("not found", "invalid conversation", "resume")):
                    self.conversation_id = None
                    if self.state_file and self.state_file.exists():
                        try:
                            self.state_file.unlink()
                        except OSError:
                            pass
                yield {
                    "type": "error",
                    "message": stderr_text or f"Antigravity CLI exited with code {proc.returncode}.",
                }
                return

            response_text = (
                (final_result.get("response") if final_result else None)
                or "".join(full_text_chunks)
            )
            yield {
                "type": "result",
                "response": response_text,
                "conversation_id": self.conversation_id,
                "duration_seconds": round(time.monotonic() - turn_t0, 1),
                "usage": (final_result or {}).get("usage", {}),
            }
        finally:
            with self._lock:
                if self._active_proc is proc:
                    self._active_proc = None
            if proc.poll() is None:
                try:
                    proc.terminate()
                except Exception:
                    pass
