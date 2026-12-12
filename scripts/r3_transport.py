"""Codex CLI text transport for R3. Diagnostics and research output are separate."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

MODEL = "gpt-6-luna"
EFFORT = "medium"
DISABLED = """shell_tool unified_exec view_image apps plugins browser_use browser_use_external
computer_use image_generation multi_agent multi_agent_v2 hooks memories code_mode code_mode_host
workspace_dependencies skill_search plugin_discovery_prefetch sleep_tool""".split()
ALLOWED_ITEMS = {"agent_message", "reasoning", "error"}


def digest_bytes(data):
    return hashlib.sha256(data).hexdigest()


def decode(data):
    if isinstance(data, bytes):
        return data.decode("utf-8", errors="replace")
    return data or ""


def interpret(stdout, stderr, code, timed_out=False):
    messages, diagnostics, unexpected = [], [], []
    usage, thread = None, None
    terminal_error = False
    malformed = False
    for line in decode(stdout).splitlines():
        if not line.strip():
            continue
        try:
            event = json.loads(line)
            kind = event["type"]
        except (ValueError, TypeError, KeyError):
            diagnostics.append({"kind": "invalid_jsonl", "raw": line})
            malformed = True
            continue
        if kind == "thread.started":
            thread = event.get("thread_id")
        elif kind == "turn.completed":
            usage = event.get("usage")
        elif kind in {"error", "turn.failed"}:
            terminal_error = True
            diagnostics.append({"kind": kind, "event": event})
        elif kind in {"item.started", "item.completed"}:
            item = event.get("item", {})
            item_type = item.get("type")
            if item_type not in ALLOWED_ITEMS:
                unexpected.append({"event": kind, "type": item_type, "id": item.get("id")})
            elif item_type == "error":
                diagnostics.append({"kind": "item_diagnostic", "event": event})
            elif item_type == "agent_message" and kind == "item.completed":
                messages.append(item)
    stderr = decode(stderr)
    signal = (json.dumps(diagnostics) + stderr).lower()
    if unexpected:
        status = "unexpected_native_item"
    elif timed_out:
        status = "timeout"
    elif malformed:
        status = "invalid_transport_events"
    elif code or terminal_error or not thread or not usage or not messages:
        status = "quota" if "usage limit" in signal or "insufficient_quota" in signal else "transport_failed"
    else:
        status = "completed"
    return {"status": status, "exit_code": code, "thread": thread, "usage": usage,
            "messages": messages, "diagnostics": diagnostics, "stderr": stderr,
            "unexpected": unexpected}


class CodexTransport:
    mode = "model"

    def __init__(self, schema=None, *, model=MODEL, effort=EFFORT):
        self.exe = shutil.which("codex")
        if not self.exe:
            raise ValueError("Codex CLI unavailable")
        self.version = subprocess.check_output([self.exe, "--version"], text=True).strip()
        self.schema = schema
        self.model = model
        self.effort = effort
        self.config = {"cli": self.version, "model_requested": model, "effort_requested": effort,
                       "server_confirmation": None,
                       "transport": "structured" if schema else "text",
                       "schema_sha256": digest_bytes(schema.read_bytes()) if schema else None}

    def __call__(self, prompt, *, timeout=180):
        command = [self.exe, "-a", "never", "exec", "--ignore-user-config", "--ignore-rules",
                   "--ephemeral", "--skip-git-repo-check", "-s", "read-only", "-m", self.model,
                   "-c", "model_reasoning_effort=" + json.dumps(self.effort), "-c", "project_doc_max_bytes=0",
                   "-c", 'web_search="disabled"', "--json"]
        for feature in DISABLED:
            command += ["--disable", feature]
        command += ["--enable", "skip_host_skill_discovery"]
        if self.schema:
            command += ["--output-schema", str(self.schema.resolve())]
        command += ["-"]
        env = {k: v for k, v in os.environ.items() if not k.startswith("CODEX_") or k == "CODEX_HOME"}
        with tempfile.TemporaryDirectory() as cwd:
            try:
                result = subprocess.run(command, input=prompt.encode(), capture_output=True,
                                        timeout=timeout, cwd=cwd, env=env)
            except subprocess.TimeoutExpired as exc:
                out = interpret(exc.stdout, exc.stderr, None, timed_out=True)
            except OSError as exc:
                out = interpret(b"", str(exc), 1)
            else:
                out = interpret(result.stdout, result.stderr, result.returncode)
        return dict(out, command=command)
