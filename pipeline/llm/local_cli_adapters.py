"""Local CLI Adapters for Morpheus Wire.

Bridges Morpheus pipeline reasoning tasks (Stage 1 World Authoring, Visual
Context extraction, Frame prompt synthesis, Continuity inspection, and
Video motion planning) directly to local CLI tools installed on the user's
machine (Grok CLI, OpenAI Codex CLI, Claude Code CLI, and Moonshot Kimi CLI).

Executes reasoning through installed provider CLIs. Subscription charges and
quota use vary by provider and are not reported as zero-cost estimates here.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger("morpheus.llm.local_cli")
REPO_ROOT = Path(__file__).resolve().parents[2]


def _agy_log_debug(source: str, msg: str, data: Any = None) -> None:
    try:
        log_dir = Path.home() / ".morpheuswire" / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        log_file = log_dir / "agy_debug.log"
        ts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        entry = f"[{ts}] [{source}] {msg}"
        if data is not None:
            if isinstance(data, (dict, list)):
                entry += f"\n{json.dumps(data, indent=2, default=str)}"
            else:
                entry += f"\n{data}"
        with open(log_file, "a", encoding="utf-8") as f:
            f.write(entry + "\n\n")
    except Exception:
        pass


# This execution result/event contract adapts the process lifecycle pattern in
# House-Epoch/VYIO at bc2d28743645296526e08d7359d845e1506c2c46
# (src/main/services/agent-spawner.ts). Nik explicitly authorized reuse.
@dataclass(frozen=True)
class StoryAtomCLIResult:
    provider_id: str
    requested_model_id: str
    actual_model_id: str
    model_identity_source: str
    reasoning_effort: str
    invocation_id: str
    content: str
    input_tokens: int | None
    output_tokens: int | None
    cli_version: str
    elapsed_ms: int
    completion_status: str
    sandbox_policy: str
    approval_policy: str
    # Tool use during the call (Codex reports each command it ran). Telemetry only:
    # it shows whether a model that was handed a context pack actually read it.
    tool_calls: int = 0
    tool_commands: tuple[str, ...] = ()


class StoryAtomCLIError(RuntimeError):
    def __init__(self, message: str, *, state: str = "failed") -> None:
        super().__init__(message)
        self.state = state


_STORYATOM_CODEX_MODELS = {
    "gpt-6.1-sol",
    "gpt-6-astra",
    "gpt-6-sol",
    "gpt-6-luna",
    "gpt-5.6-sol",
    "gpt-5.5",
}
_STORYATOM_AGY_MODELS = {
    "flash",
    "pro",
    "flash_lite",
    "gemini-2.5-flash",
    "gemini-2.5-pro",
    "gemini-3.8-flash",
    "gemini-4-argon",
}
_STORYATOM_REASONING_EFFORTS = {"low", "medium", "high", "xhigh"}

# Story Atom delivers a long call's source and registries as a context pack on disk
# and names the folder on one line of the prompt (storyatom.context.delivery
# CONTEXT_DIR_MARKER). Each runner grants its CLI read access to that folder.
_STORYATOM_CONTEXT_MARKER = re.compile(r"^STORYATOM-CONTEXT-DIR:\s*(.+?)\s*$", re.M)


def _storyatom_context_dirs(text: str) -> list[Path]:
    """Context-pack folders named in a Story Atom prompt that exist on this machine."""
    found: list[Path] = []
    for match in _STORYATOM_CONTEXT_MARKER.finditer(text or ""):
        folder = Path(match.group(1))
        if folder.is_dir() and folder not in found:
            found.append(folder)
    return found


def storyatom_cli_catalog() -> dict[str, Any]:
    """Return honest availability separately from whether a model can execute."""
    adapters: dict[str, BaseCLIAdapter] = {
        "grok": GrokCLIAdapter(),
        "codex": CodexCLIAdapter(),
        "agy": AgyCLIAdapter(),
        "claude": ClaudeCLIAdapter(),
        "kimi": KimiCLIAdapter(),
    }
    items: list[dict[str, Any]] = []
    for provider_id, adapter in adapters.items():
        installed = adapter.is_installed()
        items.append({
            "providerId": provider_id,
            "displayName": adapter.display_name,
            "installed": installed,
            "authentication": "not_checked" if installed else "unavailable",
            "message": "Installed; authentication has not been verified." if installed else "CLI executable not found.",
            "models": [],
        })

    # Installation is availability, not current authentication evidence.
    agy = next((item for item in items if item["providerId"] == "agy"), None)
    if agy and agy["installed"]:
        agy["message"] = "Installed. Run a live connection check before authoring."
        agy["models"] = [
            {
                "label": "Gemini 3.8 Flash (Antigravity CLI)",
                "modelId": "gemini-3.8-flash",
                "reasoningEffort": "high",
                "enabled": True,
                "verification": "installed",
            },
            {
                "label": "Gemini 4 Argon (Antigravity CLI)",
                "modelId": "gemini-4-argon",
                "reasoningEffort": "high",
                "enabled": True,
                "verification": "installed",
            },
            {
                "label": "Gemini Flash (Default)",
                "modelId": "flash",
                "reasoningEffort": "medium",
                "enabled": True,
                "verification": "installed",
            },
            {
                "label": "Gemini Pro",
                "modelId": "pro",
                "reasoningEffort": "high",
                "enabled": True,
                "verification": "installed",
            },
            {
                "label": "Gemini Flash Lite",
                "modelId": "flash_lite",
                "reasoningEffort": "low",
                "enabled": True,
                "verification": "installed",
            },
        ]

    # Supported selections remain separate from live inference receipts.
    codex = next((item for item in items if item["providerId"] == "codex"), None)
    if codex and codex["installed"]:
        codex["message"] = "Installed. Authentication has not been checked in this request."
        codex["models"] = [
            {
                "label": "GPT-6.1 Sol",
                "modelId": "gpt-6.1-sol",
                "reasoningEffort": "medium",
                "enabled": True,
                "verification": "installed",
            },
            {
                "label": "GPT-6 Astra",
                "modelId": "gpt-6-astra",
                "reasoningEffort": "medium",
                "enabled": True,
                "verification": "installed",
            },
            {
                "label": "GPT-6 Luna",
                "modelId": "gpt-6-luna",
                "reasoningEffort": "low",
                "enabled": True,
                "verification": "installed",
            },
        ]
    grok = next((item for item in items if item["providerId"] == "grok"), None)
    if grok and grok["installed"]:
        grok["message"] = "Installed. This model selection is unavailable until its returned identity is verified."
        grok["models"] = [{
            "label": "Grok 4.7",
            "modelId": "grok-4.7",
            "enabled": False,
            "verification": "blocked_model_mismatch",
            "actualModelId": "grok-4.7-build",
        }]
    return {"providers": items}


def _terminate_cli_process(proc: subprocess.Popen[str]) -> None:
    if proc.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
            capture_output=True,
            text=True,
            timeout=5,
        )
    else:
        proc.kill()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()


def run_storyatom_codex(
    *,
    model_id: str,
    reasoning_effort: str,
    system: str,
    user: str,
    timeout_seconds: float,
    cancelled: threading.Event,
    working_directory: Path | None = None,
    on_event: Any = None,
    images: list[Path] | None = None,
    call_env: dict[str, str] | None = None,
) -> StoryAtomCLIResult:
    """Execute one JSON-only Story Atom call with the selected Codex CLI model.

    `call_env` is added to the CLI process's environment (the gateway tags each call
    so the context pack's query log can attribute reads to it)."""
    if model_id not in _STORYATOM_CODEX_MODELS:
        raise StoryAtomCLIError(f"Unsupported Codex model ID: {model_id}")
    if reasoning_effort not in _STORYATOM_REASONING_EFFORTS:
        raise StoryAtomCLIError(f"Unsupported Codex reasoning effort: {reasoning_effort}")
    adapter = CodexCLIAdapter()
    binary = adapter.locate_binary()
    if not binary:
        raise StoryAtomCLIError("Codex CLI is not installed.", state="unavailable")

    invocation_id = str(uuid.uuid4())
    started = time.monotonic()
    prompt = (
        f"{system}\n\n{user}\n\n"
        "Return only the JSON object required by the instructions above. "
        "Do not include markdown fences or commentary."
    )
    valid_images = [Path(img).resolve() for img in (images or []) if Path(img).is_file()]
    last_json_err: Exception | None = None
    for attempt in range(2):
        with tempfile.TemporaryDirectory(prefix="morpheus-storyatom-codex-") as temp_dir:
            command = [
                binary, "--ask-for-approval", "never", "exec", "--ephemeral", "--skip-git-repo-check",
                "--ignore-user-config", "--sandbox", "danger-full-access", "--json",
                "--model", model_id, "-c", f'model_reasoning_effort="{reasoning_effort}"',
                "--color", "never",
            ]
            for img in valid_images:
                command.extend(["-i", str(img)])
            command.append("-")
            try:
                proc = subprocess.Popen(
                    command,
                    cwd=str(working_directory.resolve()) if working_directory else temp_dir,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    bufsize=1,
                    shell=False,
                    env={**os.environ, "PYTHONUTF8": "1", **(call_env or {})},
                    creationflags=(subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0),
                    start_new_session=(os.name != "nt"),
                )
            except OSError as exc:
                raise StoryAtomCLIError(f"Codex CLI could not start: {exc}", state="unavailable") from exc

            output_lines: queue.Queue[str | None] = queue.Queue()
            stderr_lines: list[str] = []

            def pump_stdout() -> None:
                assert proc.stdout is not None
                for line in proc.stdout:
                    output_lines.put(line)
                output_lines.put(None)

            def pump_stderr() -> None:
                assert proc.stderr is not None
                for line in proc.stderr:
                    stderr_lines.append(line)
                    if len(stderr_lines) > 100:
                        del stderr_lines[: len(stderr_lines) - 100]

            stdout_thread = threading.Thread(target=pump_stdout, name=f"codex-{invocation_id}-stdout", daemon=True)
            stderr_thread = threading.Thread(target=pump_stderr, name=f"codex-{invocation_id}-stderr", daemon=True)
            stdout_thread.start()
            stderr_thread.start()
            assert proc.stdin is not None
            attempt_prompt = prompt if attempt == 0 else (
                prompt + "\n\nCRITICAL: Your previous response was invalid, incomplete, or had a JSON syntax error. "
                "Output strictly valid RFC 8259 JSON with a non-empty `nodes` array and no `has_more` key."
            )
            proc.stdin.write(attempt_prompt)
            proc.stdin.close()

            usage: dict[str, Any] = {}
            reported_model = ""
            turn_completed = False
            final_message = ""
            tool_commands: list[str] = []
            deadline = started + max(1.0, float(timeout_seconds))
            stream_done = False
            while proc.poll() is None or not stream_done:
                if cancelled.is_set():
                    _terminate_cli_process(proc)
                    raise StoryAtomCLIError("Codex CLI call cancelled.", state="cancelled")
                if time.monotonic() >= deadline:
                    _terminate_cli_process(proc)
                    raise StoryAtomCLIError("Codex CLI call timed out.", state="timed_out")
                try:
                    line = output_lines.get(timeout=0.1)
                except queue.Empty:
                    continue
                if line is None:
                    stream_done = True
                    continue
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    continue
                event_type = event.get("type")
                item = event.get("item")
                if event_type == "item.completed" and isinstance(item, dict) and item.get("type") == "agent_message":
                    final_message = str(item.get("text") or final_message)
                if event_type == "item.completed" and isinstance(item, dict) and item.get("type") in {
                    "command_execution", "mcp_tool_call", "file_read", "web_search"
                }:
                    tool_commands.append(str(item.get("command") or item.get("tool") or item.get("type"))[:300])
                if event_type == "turn.completed":
                    usage = event.get("usage") if isinstance(event.get("usage"), dict) else {}
                    turn_completed = True
                if isinstance(event.get("model"), str):
                    reported_model = event["model"]
                if on_event and event_type in {"item.started", "item.completed", "turn.completed", "turn.failed"}:
                    on_event({"invocationId": invocation_id, "type": event_type})
            stdout_thread.join(timeout=2)
            stderr_thread.join(timeout=2)
            completion_status = "completed"
            if proc.returncode != 0 and turn_completed and final_message:
                completion_status = "turn_completed_with_cli_shutdown_warning"
            elif proc.returncode != 0:
                details = "".join(stderr_lines).strip()[-1200:]
                if re.search(r"login|unauthori[sz]ed|not authenticated|auth required", details, re.I):
                    raise StoryAtomCLIError("Codex CLI authentication is required.", state="auth_required")
                raise StoryAtomCLIError(details or f"Codex CLI exited with code {proc.returncode}")
            content = final_message.strip()
            if not content:
                last_json_err = StoryAtomCLIError("Codex CLI completed without an assistant response.")
                if attempt == 0 and time.monotonic() + 5.0 < deadline and not cancelled.is_set():
                    continue
                raise last_json_err
            content = _first_json_object(content)
            try:
                parsed = json.loads(content)
            except json.JSONDecodeError as exc:
                last_json_err = StoryAtomCLIError(f"Codex CLI returned invalid JSON: {exc}")
                if attempt == 0 and time.monotonic() + 5.0 < deadline and not cancelled.is_set():
                    continue
                raise last_json_err from exc
            if not isinstance(parsed, dict):
                raise StoryAtomCLIError("Codex CLI response must be one JSON object.")
            if (
                attempt == 0
                and time.monotonic() + 5.0 < deadline
                and not cancelled.is_set()
                and isinstance(parsed.get("nodes"), list)
                and len(parsed["nodes"]) == 0
                and "roster" not in parsed
                and (
                    "has_more" in parsed
                    or "Author the complete chronological event index" in prompt
                    or "Author the complete transient appearance registry" in prompt
                    or "Find the natural story seams and bag" in prompt
                    or "Open every chr_ named in the scene" in prompt
                    or "Draw every assigned evt_ at least once" in prompt
                )
            ):
                continue
            break

    version_result = subprocess.run([binary, "--version"], capture_output=True, text=True, timeout=8)
    cli_version = (version_result.stdout or "").strip().splitlines()[0] if version_result.stdout else "unknown"
    actual_model = reported_model or model_id
    if actual_model != model_id and not actual_model.startswith(model_id):
        raise StoryAtomCLIError(
            f"Codex selected model mismatch: requested {model_id}, CLI reported {actual_model}."
        )
    return StoryAtomCLIResult(
        provider_id="codex",
        requested_model_id=model_id,
        actual_model_id=actual_model,
        model_identity_source="codex_cli_event" if reported_model else "codex_model_flag_accepted",
        reasoning_effort=reasoning_effort,
        invocation_id=invocation_id,
        content=content,
        input_tokens=(int(usage["input_tokens"]) if usage.get("input_tokens") is not None else None),
        output_tokens=(int(usage["output_tokens"]) if usage.get("output_tokens") is not None else None),
        cli_version=cli_version,
        elapsed_ms=round((time.monotonic() - started) * 1000),
        completion_status=completion_status,
        sandbox_policy="danger-full-access",
        approval_policy="never",
        tool_calls=len(tool_commands),
        tool_commands=tuple(tool_commands[:40]),
    )


def run_storyatom_agy(
    *,
    model_id: str,
    reasoning_effort: str,
    system: str,
    user: str,
    timeout_seconds: float,
    cancelled: threading.Event,
    working_directory: Path | None = None,
    on_event: Any = None,
    response_schema: dict[str, Any] | None = None,
    images: list[Path] | None = None,
    call_env: dict[str, str] | None = None,
) -> StoryAtomCLIResult:
    """Execute one JSON-only Story Atom call with the selected Antigravity CLI model."""
    adapter = AgyCLIAdapter(default_model=model_id)
    binary = adapter.locate_binary()
    if not binary:
        raise StoryAtomCLIError("Antigravity CLI (agy) is not installed.", state="unavailable")

    invocation_id = str(uuid.uuid4())
    started = time.monotonic()
    valid_images = [Path(p) for p in (images or []) if p and Path(p).is_file()]
    if _storyatom_context_dirs(user):
        tool_rule = (
            "Some of the input is in context files on disk, named below; read them, then return the "
            "JSON response without modifying any file."
        )
    elif valid_images:
        tool_rule = "You may inspect the provided reference image file paths, then return the JSON response without modifying workspace files."
    else:
        tool_rule = "Do not invoke tools or read or write workspace files."
    prompt = (
        "Generate the requested JSON response using only the input in this message. "
        "All source material and output requirements are included below. "
        f"{tool_rule}\n\n"
        f"{system}\n\n{user}\n\n"
        "Return only the JSON object required by the instructions above. "
        "Do not include markdown fences or commentary."
    )

    _agy_log_debug("StoryAtomCLI", f"Executing run_storyatom_agy (inv={invocation_id}, model={model_id}, effort={reasoning_effort})", {
        "invocation_id": invocation_id,
        "model_id": model_id,
        "reasoning_effort": reasoning_effort,
        "working_directory": str(working_directory) if working_directory else None,
        "prompt_length": len(prompt),
        "images_count": len(valid_images),
    })

    if cancelled.is_set():
        _agy_log_debug("StoryAtomCLI", f"Cancelled before launch: {invocation_id}")
        raise StoryAtomCLIError("Antigravity CLI call cancelled.", state="cancelled")

    # The installed CLI owns authentication and model execution. Stream one
    # user turn through stdin, avoiding Windows command-line length limits and
    # the legacy agentapi bridge's separate language-server credentials.
    # The installed CLI accepts explicit Gemini model/effort identities, not
    # Morpheus's short catalog aliases. Encode the requested effort in the
    # model identity and omit the separate flag for these aliases.
    eff = reasoning_effort if reasoning_effort in {"low", "medium", "high"} else "high"
    if model_id in {"flash", "gemini-3.8-flash"}:
        cli_model = f"gemini-3.8-flash-{eff}"
    elif model_id == "gemini-4-argon":
        cli_model = f"gemini-4-argon-{eff}"
    else:
        cli_model = model_id
    cmd = [binary, "--model", cli_model]
    # The installed Antigravity CLI rejects --effort for its short `flash`
    # alias. Do not claim an effort setting the CLI cannot accept; the model
    # selection remains explicit and the provider owns its default effort.
    if model_id not in {"flash", "gemini-3.8-flash", "gemini-4-argon"}:
        cmd.extend(["--effort", reasoning_effort])
    context_dirs = _storyatom_context_dirs(user)
    for img_dir in dict.fromkeys(str(img.resolve().parent) for img in valid_images):
        cmd.extend(["--add-dir", img_dir])
    for context_dir in context_dirs:
        cmd.extend(["--add-dir", str(context_dir)])
    cmd.extend(["--sandbox", "--disable-slash-commands", "--input-format", "stream-json",
           "--output-format", "stream-json", "--print-timeout", f"{max(1, int(timeout_seconds))}s",
           "-p", ""])
    if response_schema is not None:
        cmd.extend(["--json-schema", json.dumps(response_schema)])
    if context_dirs:
        footer_rule = (
            "\nRead the context files in the folder named above with your file-reading tools; "
            "do not run shell commands (the query.py lines are for other CLIs) and do not modify "
            "any file. Return the requested JSON directly."
        )
    elif valid_images:
        footer_rule = "\nDo not modify workspace files. Return the requested JSON directly."
    else:
        footer_rule = "\nDo not invoke tools or modify workspace files. Return the requested JSON directly."
    input_message = json.dumps({"event": "user", "message": {"role": "user",
        "content": prompt + footer_rule}}) + "\n"

    try:
        # Each inference call receives all context through stdin. Running
        # outside the repository prevents coding-workspace instructions and
        # files from becoming implicit model input.
        with tempfile.TemporaryDirectory(prefix="morpheus-agy-call-") as runtime_dir:
            proc = subprocess.run(
                cmd,
                input=input_message,
                cwd=runtime_dir,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=max(1.0, float(timeout_seconds)),
                shell=False,
                env={**os.environ, **(call_env or {})},
            )
    except subprocess.TimeoutExpired:
        _agy_log_debug("StoryAtomCLI", f"Call timed out after {timeout_seconds}s: {invocation_id}")
        raise StoryAtomCLIError("Antigravity CLI call timed out.", state="timed_out")
    except Exception as exc:
        _agy_log_debug("StoryAtomCLI", f"Call failed with exception: {exc}")
        raise StoryAtomCLIError(f"Antigravity CLI call failed: {exc}", state="failed") from exc

    if proc.returncode != 0:
        details = (proc.stderr or proc.stdout or "").strip()
        _agy_log_debug("StoryAtomCLI", f"Non-zero exit ({proc.returncode}): {details}")
        if re.search(r"login|unauthori[sz]ed|not authenticated|auth required", details, re.I):
            raise StoryAtomCLIError("Antigravity CLI authentication required.", state="auth_required")
        raise StoryAtomCLIError(details or f"Antigravity CLI exited with code {proc.returncode}")

    raw_output = proc.stdout.strip()
    content = ""
    input_tokens = None
    output_tokens = None
    payload = None
    for line in raw_output.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict) and event.get("event") == "result":
            payload = event.get("result")
    if not isinstance(payload, dict) or payload.get("status") != "SUCCESS":
        raise StoryAtomCLIError("Antigravity CLI returned no successful final result.")
    if payload.get("denied_actions"):
        raise StoryAtomCLIError("Antigravity CLI attempted an unsupported tool action. No authored result was accepted.")
    # Schema-mode CLI responses include tool completion text in `response`.
    # Its native `structured_output` is the contract-bearing provider result.
    structured = payload.get("structured_output")
    if response_schema is not None:
        if not isinstance(structured, dict):
            raise StoryAtomCLIError("Antigravity CLI returned no schema-constrained JSON object.")
        content = json.dumps(structured)
    else:
        content = str(payload.get("response") or "")
    usage = payload.get("usage") or {}
    input_tokens = usage.get("input_tokens")
    output_tokens = usage.get("output_tokens")

    parsed = _extract_json_from_text(content)
    if not parsed or not isinstance(parsed, dict):
        try:
            parsed = json.loads(content, strict=False)
        except Exception as exc:
            _agy_log_debug("StoryAtomCLI", "Invalid JSON returned", {"content_length": len(content)})
            raise StoryAtomCLIError(f"Antigravity CLI returned invalid JSON: {exc}") from exc
        if not isinstance(parsed, dict):
            _agy_log_debug("StoryAtomCLI", "Returned JSON is not an object")
            raise StoryAtomCLIError("Antigravity CLI response must be one JSON object.")

    clean_content = json.dumps(parsed)
    elapsed_ms = round((time.monotonic() - started) * 1000)

    try:
        ver_res = subprocess.run([binary, "--version"], capture_output=True, text=True, timeout=5,
                                 shell=(os.name == "nt" and binary.lower().endswith((".cmd", ".bat"))))
        cli_version = ver_res.stdout.strip() if ver_res.returncode == 0 and ver_res.stdout else "not_reported"
    except Exception:
        cli_version = "not_reported"

    result = StoryAtomCLIResult(
        provider_id="agy",
        requested_model_id=model_id,
        actual_model_id=cli_model,
        model_identity_source="requested_model_not_independently_reported_by_cli",
        reasoning_effort=reasoning_effort,
        invocation_id=invocation_id,
        content=clean_content,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cli_version=cli_version,
        elapsed_ms=elapsed_ms,
        completion_status="completed",
        sandbox_policy="native-cli-sandbox",
        approval_policy="native-cli-headless-deny-unapproved-tools",
    )
    _agy_log_debug("StoryAtomCLI", f"Completed run_storyatom_agy in {elapsed_ms}ms", {
        "invocation_id": invocation_id,
        "elapsed_ms": elapsed_ms,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "content_keys": list(parsed.keys()) if isinstance(parsed, dict) else [],
    })
    return result


CONFIG_DIR = Path.home() / ".morpheuswire"
CONFIG_FILE = CONFIG_DIR / "adapters_config.json"


@dataclass
class CLIAdapterStatus:
    name: str
    display_name: str
    installed: bool
    path: str
    authenticated: bool
    message: str
    active: bool = False
    model: str = ""
    latency_ms: Optional[float] = None
    authentication_status: str = "not_checked"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _extract_json_from_text(text: str) -> Optional[Any]:
    """Extract JSON object or array from LLM textual responses."""
    text = text.strip()
    try:
        return json.loads(text, strict=False)
    except Exception:
        pass

    # Try markdown code fence ```json ... ```
    m = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", text)
    if m:
        try:
            return json.loads(m.group(1).strip(), strict=False)
        except Exception:
            pass

    # Try finding outer braces
    first_b = text.find("{")
    last_b = text.rfind("}")
    if first_b != -1 and last_b > first_b:
        try:
            return json.loads(text[first_b : last_b + 1], strict=False)
        except Exception:
            pass

    first_sq = text.find("[")
    last_sq = text.rfind("]")
    if first_sq != -1 and last_sq > first_sq:
        try:
            return json.loads(text[first_sq : last_sq + 1], strict=False)
        except Exception:
            pass

    return None


class BaseCLIAdapter:
    """Base class for host CLI adapters running against local subscriptions."""

    name: str = "base"
    display_name: str = "Base CLI"
    install_recipe: Optional[str] = None
    update_recipe: Optional[str] = None

    def __init__(self, custom_path: Optional[str] = None):
        self.custom_path = custom_path
        self._path: Optional[str] = None

    def _is_usable_binary(self, cand: Path) -> bool:
        try:
            if not cand.is_file():
                return False
            if cand.suffix.lower() in {".cmd", ".bat"}:
                text = cand.read_text(encoding="utf-8", errors="ignore")
                if "agy_cli_bridge.py" in text:
                    return False
            return True
        except OSError:
            return False

    def _resolve_native_binary(self, candidate: str) -> str:
        path = Path(candidate)
        if os.name == "nt" and path.suffix.lower() in {".cmd", ".bat", ".ps1"}:
            if self.name == "codex":
                native = (
                    path.parent
                    / "node_modules"
                    / "@openai"
                    / "codex"
                    / "node_modules"
                    / "@openai"
                    / "codex-win32-x64"
                    / "vendor"
                    / "x86_64-pc-windows-msvc"
                    / "bin"
                    / "codex.exe"
                )
                if native.is_file():
                    return str(native)
            elif self.name == "agy":
                native = Path.home() / "AppData" / "Local" / "agy" / "bin" / "agy.exe"
                if native.is_file():
                    return str(native)
        return candidate

    def locate_binary(self) -> Optional[str]:
        if self.custom_path and os.path.isfile(self.custom_path):
            return self.custom_path

        found = shutil.which(self.name)
        if found and self._is_usable_binary(Path(found)):
            return self._resolve_native_binary(found)

        # Windows extensions fallback
        if os.name == "nt":
            for ext in [".exe", ".cmd", ".bat"]:
                cand = shutil.which(f"{self.name}{ext}")
                if cand and self._is_usable_binary(Path(cand)):
                    return self._resolve_native_binary(cand)

        # Known installation paths on Windows / POSIX
        user_home = Path.home()
        known_locations = self._get_known_locations(user_home)
        for cand in known_locations:
            if self._is_usable_binary(cand):
                return self._resolve_native_binary(str(cand))

        return None

    def _get_known_locations(self, home: Path) -> List[Path]:
        return []

    def is_installed(self) -> bool:
        return self.locate_binary() is not None

    def ensure_installed(self, *, auto_update: bool = False, timeout: float = 300.0) -> Tuple[bool, str]:
        """Ensure the CLI binary is installed (and optionally updated) using its vendor recipe."""
        binary = self.locate_binary()
        if binary and not auto_update:
            return True, binary
        recipe = self.update_recipe if (binary and auto_update and self.update_recipe) else (self.install_recipe or self.update_recipe)
        if not recipe:
            return bool(binary), binary or f"No automated installer configured for {self.display_name}."
        try:
            if os.name == "nt":
                cmd = ["powershell.exe", "-NoLogo", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", recipe]
            else:
                cmd = ["sh", "-c", recipe]
            res = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout,
                stdin=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            refreshed = self.locate_binary()
            if refreshed:
                return True, refreshed
            detail = (res.stderr or res.stdout or f"Exit code {res.returncode}").strip()
            return False, detail[:300]
        except Exception as exc:
            return bool(binary), binary or f"Install/update failed: {exc}"

    def test_connection(self) -> Tuple[bool, str, Optional[float]]:
        """Test authentication and responsiveness.

        Returns (authenticated, message, latency_ms).
        """
        raise NotImplementedError

    async def execute_reasoning(
        self,
        prompt: str,
        system_instruction: str = "",
        response_schema: Optional[Dict[str, Any]] = None,
        timeout: float = 60.0,
    ) -> Dict[str, Any]:
        """Execute a prompt non-interactively and return reasoning result dict."""
        raise NotImplementedError


def _clean_cli_env(extra: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    from core import cli_credentials

    env = dict(cli_credentials.apply(dict(os.environ)))
    env.setdefault("PYTHONUTF8", "1")
    env.setdefault("NO_COLOR", "1")
    if extra:
        env.update(extra)
    return env


class GrokCLIAdapter(BaseCLIAdapter):
    """xAI Grok CLI Adapter using user's active SuperGrok subscription."""

    name = "grok"
    display_name = "xAI Grok CLI (SuperGrok)"
    install_recipe = (
        'if (Test-Path "$HOME\\.grok\\bin\\grok.exe") { & "$HOME\\.grok\\bin\\grok.exe" update } '
        'elseif (Get-Command bash -ErrorAction SilentlyContinue) { curl.exe -fsSL https://x.ai/cli/install.sh | bash } '
        'else { irm https://x.ai/cli/install.ps1 | iex }'
    )
    update_recipe = 'if (Test-Path "$HOME\\.grok\\bin\\grok.exe") { & "$HOME\\.grok\\bin\\grok.exe" update } else { grok update }'

    def _get_known_locations(self, home: Path) -> List[Path]:
        return [
            home / ".grok" / "bin" / "grok.exe",
            home / ".grok" / "bin" / "grok",
            home / "AppData" / "Local" / "Programs" / "grok" / "bin" / "grok.exe",
        ]

    def test_connection(self) -> Tuple[bool, str, Optional[float]]:
        binary = self.locate_binary()
        if not binary:
            return False, "Grok CLI binary not found in PATH or ~/.grok/bin", None

        t0 = time.time()
        try:
            cmd = [binary, "-p", "Respond with GROK_OK", "--no-alt-screen", "--output-format", "plain", "--no-plan", "--no-subagents", "--tools", ""]
            res = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=20,
                stdin=subprocess.DEVNULL,
                env=_clean_cli_env(),
                shell=(os.name == "nt" and binary.lower().endswith((".cmd", ".bat"))),
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            latency = round((time.time() - t0) * 1000, 1)
            stdout = res.stdout.strip()
            stderr = res.stderr.strip()

            if res.returncode == 0 and "GROK_OK" in stdout:
                return True, f"Connected via active xAI subscription ({latency}ms)", latency
            elif res.returncode == 0:
                return True, f"Connected ({latency}ms): {stdout[:80]}", latency
            else:
                err_msg = stderr or stdout or f"Exited with code {res.returncode}"
                return False, f"Grok CLI test failed: {err_msg}", latency
        except subprocess.TimeoutExpired:
            return False, "Connection timed out after 20s", None
        except Exception as exc:
            return False, f"Execution error: {exc}", None

    async def execute_reasoning(
        self,
        prompt: str,
        system_instruction: str = "",
        response_schema: Optional[Dict[str, Any]] = None,
        timeout: float = 60.0,
    ) -> Dict[str, Any]:
        binary = self.locate_binary()
        if not binary:
            raise RuntimeError("Grok CLI binary not found on host.")

        full_prompt = prompt
        if system_instruction:
            full_prompt = f"[SYSTEM INSTRUCTION: {system_instruction}]\n\n{prompt}"

        if response_schema:
            schema_str = json.dumps(response_schema)
            full_prompt += (
                f"\n\nIMPORTANT: Output valid JSON matching this schema only. No markdown fences, no conversational prose:\n{schema_str}"
            )

        def _run_grok() -> subprocess.CompletedProcess[str]:
            with tempfile.TemporaryDirectory(prefix="morpheus-grok-") as temp_dir:
                if len(full_prompt) > 3000:
                    pf = Path(temp_dir) / "prompt.md"
                    pf.write_text(full_prompt, encoding="utf-8")
                    prompt_args = ["--prompt-file", str(pf)]
                else:
                    prompt_args = ["-p", full_prompt]
                cmd = [
                    binary, *prompt_args,
                    "--no-alt-screen", "--output-format", "plain",
                    "--no-plan", "--no-subagents", "--tools", "",
                ]
                return subprocess.run(
                    cmd,
                    cwd=temp_dir,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=timeout,
                    stdin=subprocess.DEVNULL,
                    env=_clean_cli_env(),
                    shell=(os.name == "nt" and binary.lower().endswith((".cmd", ".bat"))),
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )

        loop = asyncio.get_running_loop()
        t0 = time.time()
        res = await loop.run_in_executor(None, _run_grok)
        latency = round((time.time() - t0) * 1000, 1)

        if res.returncode != 0:
            err = res.stderr.strip() or res.stdout.strip() or f"Exit code {res.returncode}"
            raise RuntimeError(f"Grok CLI error: {err}")

        raw_output = res.stdout.strip()
        parsed_json = _extract_json_from_text(raw_output) if response_schema else None

        return {
            "content": raw_output,
            "parsed_json": parsed_json,
            "provider": "grok",
            "model": "grok-cli-supergrok",
            "is_native_subscription": True,
            "tokens_input": len(full_prompt) // 4,
            "tokens_output": len(raw_output) // 4,
            "cost_usd": None,
            "cost_route": "subscription_cost_unverified",
            "latency_ms": latency,
        }


class CodexCLIAdapter(BaseCLIAdapter):
    """OpenAI Codex CLI Adapter using user's active ChatGPT subscription."""

    name = "codex"
    display_name = "OpenAI Codex CLI (ChatGPT Plus/Pro)"
    install_recipe = "npm install -g @openai/codex@latest"
    update_recipe = "npm install -g @openai/codex@latest"

    def __init__(self, custom_path: Optional[str] = None, default_model: str = "gpt-6.1-sol"):
        super().__init__(custom_path)
        self.default_model = default_model

    def _get_known_locations(self, home: Path) -> List[Path]:
        return [
            home / "AppData" / "Roaming" / "npm" / "node_modules" / "@openai" / "codex" / "node_modules" / "@openai" / "codex-win32-x64" / "vendor" / "x86_64-pc-windows-msvc" / "bin" / "codex.exe",
            home / "AppData" / "Local" / "Programs" / "OpenAI" / "Codex" / "bin" / "codex.exe",
            home / "AppData" / "Local" / "Programs" / "codex-cli" / "codex.exe",
            home / ".codex" / "bin" / "codex.exe",
            home / "AppData" / "Roaming" / "npm" / "codex.cmd",
            Path("C:/Program Files/OpenAI/Codex/bin/codex.exe"),
        ]

    def test_connection(self) -> Tuple[bool, str, Optional[float]]:
        binary = self.locate_binary()
        if not binary:
            return False, "Codex CLI binary not found in PATH or AppData", None

        t0 = time.time()
        try:
            cmd = [
                binary,
                "exec",
                "--ephemeral",
                "--skip-git-repo-check",
                "-m",
                self.default_model,
                "Respond with CODEX_OK",
            ]
            res = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=25,
                input="",
                env=_clean_cli_env(),
                shell=(os.name == "nt" and binary.lower().endswith((".cmd", ".bat"))),
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            latency = round((time.time() - t0) * 1000, 1)
            stdout = res.stdout.strip()
            stderr = res.stderr.strip()

            if res.returncode == 0 and "CODEX_OK" in stdout:
                return True, f"Connected via ChatGPT ({self.default_model}, {latency}ms)", latency

            try:
                login_check = subprocess.run(
                    [binary, "login", "status"],
                    capture_output=True,
                    text=True,
                    timeout=10,
                    stdin=subprocess.DEVNULL,
                    env=_clean_cli_env(),
                    shell=(os.name == "nt" and binary.lower().endswith((".cmd", ".bat"))),
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                if login_check.returncode == 0 and "logged in" in login_check.stdout.lower() and "not logged" not in login_check.stdout.lower():
                    return True, f"Connected via ChatGPT ({self.default_model}, {latency}ms)", latency
            except Exception:
                pass

            if "login" in stderr.lower() or "unauthorized" in stderr.lower():
                return False, "Codex login required: click Connect & sign in to authenticate in browser", latency
            if "not supported when using codex with a chatgpt account" in stderr.lower():
                return False, f"Model {self.default_model} unsupported by ChatGPT account tier", latency
            err_msg = stderr or stdout or f"Exited with code {res.returncode}"
            return False, f"Codex sign-in required: {err_msg[:120]}", latency
        except subprocess.TimeoutExpired:
            return False, "Connection timed out after 25s", None
        except Exception as exc:
            return False, f"Execution error: {exc}", None

    async def execute_reasoning(
        self,
        prompt: str,
        system_instruction: str = "",
        response_schema: Optional[Dict[str, Any]] = None,
        timeout: float = 60.0,
    ) -> Dict[str, Any]:
        binary = self.locate_binary()
        if not binary:
            raise RuntimeError("Codex CLI binary not found on host.")

        full_prompt = prompt
        if system_instruction:
            full_prompt = f"System: {system_instruction}\n\nTask: {prompt}"

        if response_schema:
            full_prompt += (
                f"\n\nOutput only valid JSON conforming to this schema:\n{json.dumps(response_schema)}"
            )

        cmd = [
            binary,
            "exec",
            "--ephemeral",
            "--skip-git-repo-check",
            "-m",
            self.default_model,
            full_prompt,
        ]

        loop = asyncio.get_running_loop()
        t0 = time.time()
        res = await loop.run_in_executor(
            None,
            lambda: subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                input="",
                env=_clean_cli_env(),
                shell=(os.name == "nt" and binary.lower().endswith((".cmd", ".bat"))),
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            ),
        )
        latency = round((time.time() - t0) * 1000, 1)

        if res.returncode != 0:
            err = res.stderr.strip() or res.stdout.strip() or f"Exit code {res.returncode}"
            raise RuntimeError(f"Codex CLI error: {err}")

        raw_output = res.stdout.strip()
        parsed_json = _extract_json_from_text(raw_output) if response_schema else None

        return {
            "content": raw_output,
            "parsed_json": parsed_json,
            "provider": "codex",
            "model": f"codex-{self.default_model}",
            "is_native_subscription": True,
            "tokens_input": len(full_prompt) // 4,
            "tokens_output": len(raw_output) // 4,
            "cost_usd": None,
            "cost_route": "subscription_cost_unverified",
            "latency_ms": latency,
        }


class ClaudeCLIAdapter(BaseCLIAdapter):
    """Anthropic Claude Code CLI Adapter using user's active Claude Pro subscription."""

    name = "claude"
    display_name = "Claude Code CLI (Claude Pro)"
    install_recipe = "irm https://claude.ai/install.ps1 | iex"
    update_recipe = "claude update"

    def _get_known_locations(self, home: Path) -> List[Path]:
        return [
            home / ".local" / "bin" / "claude.exe",
            home / ".local" / "bin" / "claude",
            home / "AppData" / "Roaming" / "npm" / "claude.cmd",
            home / "AppData" / "Roaming" / "npm" / "claude",
        ]

    def test_connection(self) -> Tuple[bool, str, Optional[float]]:
        binary = self.locate_binary()
        if not binary:
            return False, "Claude CLI binary not found in PATH or ~/.local/bin", None

        t0 = time.time()
        try:
            cmd = [binary, "-p", "--output-format", "text", "--tools", ""]
            res = subprocess.run(
                cmd,
                input="Respond with CLAUDE_OK",
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=25,
                env=_clean_cli_env(),
                shell=(os.name == "nt" and binary.lower().endswith((".cmd", ".bat"))),
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            latency = round((time.time() - t0) * 1000, 1)
            stdout = res.stdout.strip()
            stderr = res.stderr.strip()
            combined = f"{stderr}\n{stdout}".lower()

            if res.returncode == 0 and "CLAUDE_OK" in stdout:
                return True, f"Connected via Claude Pro ({latency}ms)", latency

            try:
                auth_check = subprocess.run(
                    [binary, "auth", "status"],
                    capture_output=True,
                    text=True,
                    timeout=10,
                    stdin=subprocess.DEVNULL,
                    env=_clean_cli_env(),
                    shell=(os.name == "nt" and binary.lower().endswith((".cmd", ".bat"))),
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                auth_info = json.loads(auth_check.stdout[auth_check.stdout.index("{"):])
                if auth_info.get("loggedIn"):
                    return True, f"Connected via Claude Pro ({latency}ms)", latency
            except Exception:
                pass

            if "expired" in combined or "login" in combined or "oauth" in combined or "authenticate" in combined:
                return False, "Sign-in required: click Connect Claude Code to authenticate in browser", latency
            err_msg = stderr or stdout or f"Exited with code {res.returncode}"
            return False, f"Claude sign-in required: {err_msg[:120]}", latency
        except subprocess.TimeoutExpired:
            return False, "Connection timed out after 25s", None
        except Exception as exc:
            return False, f"Execution error: {exc}", None

    async def execute_reasoning(
        self,
        prompt: str,
        system_instruction: str = "",
        response_schema: Optional[Dict[str, Any]] = None,
        timeout: float = 60.0,
    ) -> Dict[str, Any]:
        binary = self.locate_binary()
        if not binary:
            raise RuntimeError("Claude CLI binary not found on host.")

        full_prompt = prompt
        if system_instruction:
            full_prompt = f"System Instruction: {system_instruction}\n\nUser Prompt: {prompt}"

        if response_schema:
            full_prompt += f"\n\nReturn ONLY a JSON object that satisfies this schema:\n{json.dumps(response_schema)}"

        cmd = [binary, "-p", "--output-format", "text", "--tools", ""]

        loop = asyncio.get_running_loop()
        t0 = time.time()
        res = await loop.run_in_executor(
            None,
            lambda: subprocess.run(
                cmd,
                input=full_prompt,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                env=_clean_cli_env(),
                shell=(os.name == "nt" and binary.lower().endswith((".cmd", ".bat"))),
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            ),
        )
        latency = round((time.time() - t0) * 1000, 1)

        if res.returncode != 0:
            err = res.stderr.strip() or res.stdout.strip() or f"Exit code {res.returncode}"
            raise RuntimeError(f"Claude CLI error: {err}")

        raw_output = res.stdout.strip()
        parsed_json = _extract_json_from_text(raw_output) if response_schema else None

        return {
            "content": raw_output,
            "parsed_json": parsed_json,
            "provider": "claude",
            "model": "claude-code-cli",
            "is_native_subscription": True,
            "tokens_input": len(full_prompt) // 4,
            "tokens_output": len(raw_output) // 4,
            "cost_usd": None,
            "cost_route": "subscription_cost_unverified",
            "latency_ms": latency,
        }


class KimiCLIAdapter(BaseCLIAdapter):
    """Moonshot Kimi CLI Adapter using user's active Kimi subscription."""

    name = "kimi"
    display_name = "Moonshot Kimi CLI"
    install_recipe = (
        'if (Test-Path "$HOME\\.kimi-code\\bin\\kimi.exe") { & "$HOME\\.kimi-code\\bin\\kimi.exe" upgrade -y } '
        'elseif (Get-Command uv -ErrorAction SilentlyContinue) { uv tool install --upgrade kimi-cli } '
        'else { irm https://code.kimi.com/install.ps1 | iex }'
    )
    update_recipe = 'if (Test-Path "$HOME\\.kimi-code\\bin\\kimi.exe") { & "$HOME\\.kimi-code\\bin\\kimi.exe" upgrade -y } else { kimi upgrade -y }'

    def _get_known_locations(self, home: Path) -> List[Path]:
        return [
            home / ".kimi-code" / "bin" / "kimi.exe",
            home / ".kimi-code" / "bin" / "kimi",
            home / ".local" / "bin" / "kimi.exe",
            home / ".local" / "bin" / "kimi",
            home / "AppData" / "Roaming" / "npm" / "kimi.cmd",
            home / "AppData" / "Roaming" / "npm" / "kimi",
            home / ".kimi" / "bin" / "kimi.exe",
        ]

    def test_connection(self) -> Tuple[bool, str, Optional[float]]:
        from core.cli_credentials import heal_kimi_config

        heal_kimi_config()
        binary = self.locate_binary()
        if not binary:
            return False, "Kimi CLI binary not found in PATH, ~/.kimi-code/bin, or npm global", None

        t0 = time.time()
        try:
            cmd = [binary, "-p", "Respond with KIMI_OK", "--output-format", "text"]
            res = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=25,
                stdin=subprocess.DEVNULL,
                env=_clean_cli_env(),
                shell=(os.name == "nt" and binary.lower().endswith((".cmd", ".bat"))),
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            latency = round((time.time() - t0) * 1000, 1)
            stdout = res.stdout.strip()
            stderr = res.stderr.strip()
            lower_err = stderr.lower()

            if res.returncode == 0 and "KIMI_OK" in stdout:
                return True, f"Connected via Moonshot Kimi ({latency}ms)", latency
            if any(tok in lower_err for tok in ("login_required", "requires login", "no credential configured", "authorization grant is invalid")):
                return False, "Sign-in required: click Connect Kimi Code to authenticate in browser", latency
            err_msg = stderr or stdout or f"Exited with code {res.returncode}"
            return False, f"Kimi sign-in required: {err_msg[:120]}", latency
        except subprocess.TimeoutExpired:
            return False, "Connection timed out after 25s", None
        except Exception as exc:
            return False, f"Execution error: {exc}", None

    async def execute_reasoning(
        self,
        prompt: str,
        system_instruction: str = "",
        response_schema: Optional[Dict[str, Any]] = None,
        timeout: float = 60.0,
    ) -> Dict[str, Any]:
        from core.cli_credentials import heal_kimi_config

        heal_kimi_config()
        binary = self.locate_binary()
        if not binary:
            raise RuntimeError("Kimi CLI binary not found on host.")

        full_prompt = prompt
        if system_instruction:
            full_prompt = f"{system_instruction}\n\n{prompt}"

        if response_schema:
            full_prompt += f"\n\nOutput only valid JSON conforming to this schema:\n{json.dumps(response_schema)}"

        def _run_kimi() -> subprocess.CompletedProcess[str]:
            with tempfile.TemporaryDirectory(prefix="morpheus-kimi-") as temp_dir:
                if len(full_prompt) > 3000:
                    call_file = Path(temp_dir) / _STORYATOM_CALL_FILE
                    call_file.write_text(full_prompt, encoding="utf-8")
                    cmd = [binary, "-p", _STORYATOM_FILE_PROMPT, "--output-format", "text", "--yolo"]
                else:
                    cmd = [binary, "-p", full_prompt, "--output-format", "text"]
                return subprocess.run(
                    cmd,
                    cwd=temp_dir,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=timeout,
                    stdin=subprocess.DEVNULL,
                    env=_clean_cli_env(),
                    shell=(os.name == "nt" and binary.lower().endswith((".cmd", ".bat"))),
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )

        loop = asyncio.get_running_loop()
        t0 = time.time()
        res = await loop.run_in_executor(None, _run_kimi)
        latency = round((time.time() - t0) * 1000, 1)

        if res.returncode != 0:
            err = res.stderr.strip() or res.stdout.strip() or f"Exit code {res.returncode}"
            raise RuntimeError(f"Kimi CLI error: {err}")

        raw_output = res.stdout.strip()
        parsed_json = _extract_json_from_text(raw_output) if response_schema else None

        return {
            "content": raw_output,
            "parsed_json": parsed_json,
            "provider": "kimi",
            "model": "kimi-code-cli",
            "is_native_subscription": True,
            "tokens_input": len(full_prompt) // 4,
            "tokens_output": len(raw_output) // 4,
            "cost_usd": None,
            "cost_route": "subscription_cost_unverified",
            "latency_ms": latency,
        }


class AgyCLIAdapter(BaseCLIAdapter):
    """Google Antigravity CLI Adapter using native agy CLI."""

    name = "agy"
    display_name = "Google Antigravity CLI (agy)"
    install_recipe = (
        'if (Test-Path "$env:LOCALAPPDATA\\agy\\bin\\agy.exe") { '
        '& "$env:LOCALAPPDATA\\agy\\bin\\agy.exe" install; & "$env:LOCALAPPDATA\\agy\\bin\\agy.exe" update '
        '} else { npm install -g @google/gemini-cli@latest }'
    )
    update_recipe = (
        'if (Test-Path "$env:LOCALAPPDATA\\agy\\bin\\agy.exe") { '
        '& "$env:LOCALAPPDATA\\agy\\bin\\agy.exe" update '
        '} else { agy update }'
    )

    def __init__(self, custom_path: Optional[str] = None, default_model: str = "flash"):
        super().__init__(custom_path)
        self.default_model = default_model

    def _resolve_cli_model(self) -> str:
        if self.default_model in {"flash", "gemini-3.8-flash", "flash_lite", ""}:
            return "gemini-3.8-flash-low" if self.default_model == "flash_lite" else "gemini-3.8-flash-medium"
        if self.default_model in {"pro", "gemini-4-argon"}:
            return "gemini-4-argon-high"
        return self.default_model

    def _get_known_locations(self, home: Path) -> List[Path]:
        return [
            home / "AppData" / "Local" / "agy" / "bin" / "agy.exe",
            home / ".gemini" / "antigravity" / "bin" / "agy.exe",
            home / ".gemini" / "antigravity" / "bin" / "agy.cmd",
            home / ".gemini" / "antigravity" / "bin" / "agy.bat",
            home / "AppData" / "Roaming" / "npm" / "agy.cmd",
            home / "AppData" / "Roaming" / "npm" / "agy",
        ]

    def test_connection(self) -> Tuple[bool, str, Optional[float]]:
        binary = self.locate_binary()
        if not binary:
            return False, "Antigravity CLI binary not found in PATH or AppData/Local/agy/bin", None

        t0 = time.time()
        try:
            cli_model = self._resolve_cli_model()
            cmd = [
                binary,
                "--model",
                cli_model,
                "-p",
                "Respond with AGY_OK",
                "--output-format",
                "text",
                "--disable-slash-commands",
                "--sandbox",
            ]
            res = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=30,
                stdin=subprocess.DEVNULL,
                shell=(os.name == "nt" and binary.lower().endswith((".cmd", ".bat"))),
            )
            latency = round((time.time() - t0) * 1000, 1)
            stdout = res.stdout.strip()
            stderr = res.stderr.strip()

            if res.returncode == 0 and "AGY_OK" in stdout:
                return True, f"Connected via Antigravity CLI ({latency}ms)", latency
            err_msg = stderr or stdout or f"Exited with code {res.returncode}"
            return False, f"Antigravity sign-in required: {err_msg[:120]}", latency
        except subprocess.TimeoutExpired:
            return False, "Connection timed out after 30s", None
        except Exception as exc:
            return False, f"Execution error: {exc}", None

    async def execute_reasoning(
        self,
        prompt: str,
        system_instruction: str = "",
        response_schema: Optional[Dict[str, Any]] = None,
        timeout: float = 60.0,
        project_dir: Optional[Path | str] = None,
        conversation_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        binary = self.locate_binary()
        if not binary:
            raise RuntimeError("Antigravity CLI binary not found on host.")

        full_prompt = prompt
        full_system = system_instruction
        cache_key = ""

        # Deliver cached Story Atom output graph context per call if project_dir is provided
        if project_dir:
            try:
                from pipeline.llm.storyatom_graph_cache import get_storyatom_graph_cache
                cache_mgr = get_storyatom_graph_cache()
                full_prompt, full_system, cache_key = cache_mgr.prepare_call_context(
                    project_dir=project_dir,
                    prompt=prompt,
                    system_instruction=system_instruction,
                )
            except Exception as exc:
                logger.warning("Failed to inject Story Atom graph context: %s", exc)

        if full_system:
            full_prompt = f"[SYSTEM INSTRUCTION]\n{full_system}\n\n{full_prompt}"

        if response_schema:
            schema_str = json.dumps(response_schema)
            full_prompt += (
                f"\n\nIMPORTANT: Output valid JSON conforming to this schema only. No markdown fences, no conversational prose:\n{schema_str}"
            )

        cli_model = self._resolve_cli_model()
        _agy_log_debug("AgyCLIAdapter", f"execute_reasoning started (model={cli_model}, conv_id={conversation_id})", {
            "model": cli_model,
            "has_system": bool(full_system),
            "project_dir": str(project_dir) if project_dir else None,
            "cache_key": cache_key,
            "has_response_schema": bool(response_schema),
            "prompt_length": len(full_prompt),
            "prompt_preview": full_prompt[:250],
        })

        cmd = [
            binary,
            "--model",
            cli_model,
            "-p",
            full_prompt,
            "--output-format",
            "json",
            "--disable-slash-commands",
            "--sandbox",
        ]
        if conversation_id:
            cmd.extend(["--conversation", conversation_id])

        loop = asyncio.get_running_loop()
        t0 = time.time()
        res = await loop.run_in_executor(
            None,
            lambda: subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout,
                stdin=subprocess.DEVNULL,
                shell=(os.name == "nt" and binary.lower().endswith((".cmd", ".bat"))),
            ),
        )
        latency = round((time.time() - t0) * 1000, 1)

        if res.returncode != 0:
            err = res.stderr.strip() or res.stdout.strip() or f"Exit code {res.returncode}"
            _agy_log_debug("AgyCLIAdapter", f"execute_reasoning failed: {err}")
            raise RuntimeError(f"Antigravity CLI error: {err}")

        raw_output = res.stdout.strip()
        parsed_payload: Optional[Dict[str, Any]] = None
        try:
            parsed_payload = json.loads(raw_output)
        except Exception:
            pass

        content_text = ""
        conv_id = conversation_id or ""
        tokens_in = None
        tokens_out = None
        cache_read = 0

        if isinstance(parsed_payload, dict) and ("content" in parsed_payload or "response" in parsed_payload):
            content_text = str(parsed_payload.get("content") or parsed_payload.get("response") or "")
            conv_id = str(parsed_payload.get("conversation_id") or parsed_payload.get("conversation") or conv_id)
            usage = parsed_payload.get("usage") if isinstance(parsed_payload.get("usage"), dict) else {}
            tokens_in = parsed_payload.get("input_tokens") or usage.get("input_tokens")
            tokens_out = parsed_payload.get("output_tokens") or usage.get("output_tokens")
            cache_read = parsed_payload.get("cache_read_tokens", 0)
        else:
            content_text = raw_output

        parsed_json = _extract_json_from_text(content_text) if response_schema else None

        result = {
            "content": content_text,
            "parsed_json": parsed_json,
            "provider": "agy",
            "model": f"agy-{self.default_model}",
            "conversation_id": conv_id,
            "cache_key": cache_key,
            "is_native_subscription": True,
            "tokens_input": tokens_in or len(full_prompt) // 4,
            "tokens_output": tokens_out or len(content_text) // 4,
            "cache_read_tokens": cache_read,
            "cost_usd": None,
            "cost_route": "subscription_cost_unverified",
            "latency_ms": latency,
        }
        _agy_log_debug("AgyCLIAdapter", f"execute_reasoning succeeded ({latency}ms)", {
            "conversation_id": conv_id,
            "latency_ms": latency,
            "tokens_input": result["tokens_input"],
            "tokens_output": result["tokens_output"],
            "cache_read_tokens": cache_read,
            "has_parsed_json": parsed_json is not None,
        })
        return result

    async def drive_conversation(
        self,
        prompt: str,
        conversation_id: Optional[str] = None,
        system_instruction: str = "",
        project_dir: Optional[Path | str] = None,
        timeout: float = 60.0,
    ) -> Dict[str, Any]:
        """Drive a multi-turn conversation via agy with cached Story Atom graph context."""
        _agy_log_debug("AgyCLIAdapter", f"drive_conversation called: conv_id={conversation_id}, prompt_len={len(prompt)}")
        return await self.execute_reasoning(
            prompt=prompt,
            system_instruction=system_instruction,
            timeout=timeout,
            project_dir=project_dir,
            conversation_id=conversation_id,
        )

    def inquire_graph(
        self,
        project_dir: Path | str,
        query_type: str,
        query_text: str = "",
        **kwargs: Any,
    ) -> Any:
        """Inquire against the cached Story Atom output graph."""
        _agy_log_debug("AgyCLIAdapter", f"inquire_graph: query_type={query_type}, query_text={query_text}")
        from pipeline.llm.storyatom_graph_cache import get_storyatom_graph_cache
        cache_mgr = get_storyatom_graph_cache()
        res = cache_mgr.inquire(project_dir, query_type=query_type, query_text=query_text, **kwargs)
        _agy_log_debug("AgyCLIAdapter", f"inquire_graph completed ({query_type})", {
            "result_type": type(res).__name__,
            "count": len(res) if isinstance(res, (list, dict)) else 1,
        })
        return res

    def edit_graph(
        self,
        project_dir: Path | str,
        cid: str,
        updates: Dict[str, Any],
        reason: str = "",
    ) -> Dict[str, Any]:
        """Apply an authored edit to the cached Story Atom output graph."""
        _agy_log_debug("AgyCLIAdapter", f"edit_graph: cid={cid}, reason={reason}", updates)
        from pipeline.llm.storyatom_graph_cache import get_storyatom_graph_cache
        cache_mgr = get_storyatom_graph_cache()
        res = cache_mgr.edit_node(project_dir, cid=cid, updates=updates, reason=reason)
        _agy_log_debug("AgyCLIAdapter", f"edit_graph completed: cid={cid}", res)
        return res


class LocalCLIManager:
    """Orchestrates local CLI adapters, persistence, testing, and intelligent auto-selection."""

    def __init__(self, config_path: Optional[Path] = None):
        self.config_file = Path(config_path or CONFIG_FILE).resolve()
        self.config_dir = self.config_file.parent
        self.config_dir.mkdir(parents=True, exist_ok=True)
        self.adapters: Dict[str, BaseCLIAdapter] = {
            "grok": GrokCLIAdapter(),
            "codex": CodexCLIAdapter(default_model="gpt-6.1-sol"),
            "agy": AgyCLIAdapter(),
            "claude": ClaudeCLIAdapter(),
            "kimi": KimiCLIAdapter(),
        }
        self.config = self._load_config()
        if not self.config_file.is_file():
            self.save_config()

    def _load_config(self) -> Dict[str, Any]:
        default_config: Dict[str, Any] = {
            "llm": {
                "preferred_engine": "auto",  # auto | grok | codex | agy | claude | kimi
                "codex_model": "gpt-6.1-sol",
                "timeout_seconds": 60,
            },
            "media_mcp": {
                "enabled": False,
                "provider": "higgsfield",
                "transport": "stdio",  # stdio | sse
                "command": "npx -y @higgsfield/mcp-server",
                "endpoint": "http://localhost:3001/sse",
                "image_tool": "generate_image",
                "video_tool": "generate_video",
                "timeout_seconds": 300,
            },
        }

        if self.config_file.is_file():
            try:
                data = json.loads(self.config_file.read_text(encoding="utf-8"))
                # Merge nested keys
                if "llm" in data:
                    default_config["llm"].update(data["llm"])
                if "media_mcp" in data:
                    default_config["media_mcp"].update(data["media_mcp"])
            except Exception as exc:
                logger.warning("Failed to parse %s: %s", self.config_file, exc)

        return default_config

    def save_config(self, new_config: Optional[Dict[str, Any]] = None) -> None:
        if new_config:
            self.config = new_config
        self.config_file.write_text(json.dumps(self.config, indent=2), encoding="utf-8")

    def get_preferred_engine(self) -> str:
        configured = self.config.get("llm", {}).get("preferred_engine", "auto").lower()
        if configured != "auto" and configured in self.adapters:
            return configured
        try:
            from core.local_workspace_registry import DEFAULT_DATABASE, get_global_model_config
            db_path = Path(os.environ.get("MORPHEUS_LOCAL_WORKSPACE_DB") or DEFAULT_DATABASE)
            if db_path.is_file():
                global_cfg = get_global_model_config(db_path) or {}
                provider_id = str(global_cfg.get("providerId") or "").lower().strip()
                if provider_id in self.adapters:
                    return provider_id
        except Exception:
            pass
        return configured

    def set_preferred_engine(self, engine: str) -> None:
        valid = ["auto", "grok", "codex", "agy", "claude", "kimi"]
        eng = engine.lower().strip()
        if eng not in valid:
            raise ValueError(f"Unknown engine '{engine}'. Valid options: {', '.join(valid)}")
        self.config.setdefault("llm", {})["preferred_engine"] = eng
        self.save_config()

    def get_all_statuses(self, live_test: bool = False) -> Dict[str, Any]:
        """Return status for all 5 LLM CLI adapters and MCP configuration."""
        pref = self.get_preferred_engine()
        results: Dict[str, Any] = {}

        for key, adapter in self.adapters.items():
            installed = adapter.is_installed()
            binary_path = adapter.locate_binary() or ""
            is_active = (pref == key) or (pref == "auto" and key in ["codex", "agy", "claude"])

            if live_test and installed:
                auth, msg, latency = adapter.test_connection()
                auth_status = "verified" if auth else "failed"
            else:
                auth = False
                auth_status = "not_checked" if installed else "unavailable"
                msg = "Installed; authentication has not been verified" if installed else "Binary not found in PATH or default locations"
                latency = None

            model = getattr(adapter, "default_model", key)
            status = CLIAdapterStatus(
                name=key,
                display_name=adapter.display_name,
                installed=installed,
                path=binary_path,
                authenticated=auth,
                message=msg,
                active=is_active,
                model=model,
                latency_ms=latency,
                authentication_status=auth_status,
            )
            results[key] = status.to_dict()

        return {
            "preferred_engine": pref,
            "adapters": results,
            "media_mcp": self.config.get("media_mcp", {}),
        }

    def test_adapter(self, engine: str) -> Dict[str, Any]:
        eng = engine.lower().strip()
        adapter = self.adapters.get(eng)
        if not adapter:
            return {"ok": False, "error": f"Unknown adapter {engine}"}

        auth, msg, latency = adapter.test_connection()
        return {
            "ok": auth,
            "engine": eng,
            "display_name": adapter.display_name,
            "installed": adapter.is_installed(),
            "path": adapter.locate_binary() or "",
            "authenticated": auth,
            "message": msg,
            "latency_ms": latency,
        }

    def ensure_adapter(self, engine: str, *, auto_update: bool = False) -> Dict[str, Any]:
        """Ensure an adapter (or higgsfield) is installed and optionally updated."""
        eng = engine.lower().strip()
        if eng == "higgsfield":
            from pipeline.media.higgsfield_cli_adapter import HiggsfieldCLIAdapter
            hf = HiggsfieldCLIAdapter()
            binary = hf.locate_binary()
            if binary and not auto_update:
                return {"ok": True, "engine": "higgsfield", "installed": True, "path": binary}
            cmd = (
                ["powershell.exe", "-NoLogo", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", "npm install -g @higgsfield/cli@latest"]
                if os.name == "nt"
                else ["sh", "-c", "npm install -g @higgsfield/cli@latest"]
            )
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=300, stdin=subprocess.DEVNULL)
            binary = hf.locate_binary()
            return {
                "ok": bool(binary),
                "engine": "higgsfield",
                "installed": bool(binary),
                "path": binary or "",
                "message": (res.stderr or res.stdout or "").strip()[:300],
            }
        adapter = self.adapters.get(eng)
        if not adapter:
            return {"ok": False, "error": f"Unknown adapter {engine}"}
        ok, detail = adapter.ensure_installed(auto_update=auto_update)
        return {
            "ok": ok,
            "engine": eng,
            "display_name": adapter.display_name,
            "installed": adapter.is_installed(),
            "path": adapter.locate_binary() or "",
            "message": detail,
        }

    def resolve_adapter(self) -> Optional[BaseCLIAdapter]:
        pref = self.get_preferred_engine()

        # If specific engine selected
        if pref != "auto":
            cand = self.adapters.get(pref)
            if cand and cand.is_installed():
                return cand
            return None

        # Auto-selection cascade: prioritize Codex, AGY, Claude before Grok/Kimi
        for name in ["codex", "agy", "claude", "grok", "kimi"]:
            cand = self.adapters.get(name)
            if cand and cand.is_installed():
                auth, _, _ = cand.test_connection()
                if auth:
                    return cand

        # Fallback to any installed if testing was skipped
        for name in ["codex", "agy", "claude", "grok", "kimi"]:
            cand = self.adapters.get(name)
            if cand and cand.is_installed():
                return cand

        return None

    async def execute_reasoning(
        self,
        prompt: str,
        system_instruction: str = "",
        response_schema: Optional[Dict[str, Any]] = None,
        timeout: Optional[float] = None,
        project_dir: Optional[Path | str] = None,
        conversation_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        adapter = self.resolve_adapter()
        if not adapter:
            raise RuntimeError("No working local CLI adapter found (Grok, Codex, AGY, Claude, or Kimi).")

        to = timeout or float(self.config.get("llm", {}).get("timeout_seconds", 60))
        if isinstance(adapter, AgyCLIAdapter):
            return await adapter.execute_reasoning(
                prompt=prompt,
                system_instruction=system_instruction,
                response_schema=response_schema,
                timeout=to,
                project_dir=project_dir,
                conversation_id=conversation_id,
            )
        return await adapter.execute_reasoning(
            prompt=prompt,
            system_instruction=system_instruction,
            response_schema=response_schema,
            timeout=to,
        )


_global_manager: Optional[LocalCLIManager] = None


def get_local_cli_manager() -> LocalCLIManager:
    global _global_manager
    if _global_manager is None:
        _global_manager = LocalCLIManager()
    return _global_manager


# Story Atom on the other agent CLIs, so whatever model is selected in the studio runs everything.
_STORYATOM_CALL_FILE = "storyatom_call.md"
_STORYATOM_FILE_PROMPT = (
    f"Read the file {_STORYATOM_CALL_FILE} in the current folder and follow it exactly. "
    "Reply with only the JSON object it asks for: no markdown fences, no commentary."
)


def _first_json_object(text: str) -> str:
    """The JSON object in a CLI's reply (fences and stray prose stripped, minor syntax repaired)."""
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", text).strip()
    try:
        json.loads(text)
        return text
    except json.JSONDecodeError:
        pass
    start, end = text.find("{"), text.rfind("}")
    candidate = text[start:end + 1] if 0 <= start < end else text
    try:
        parsed = json.loads(candidate, strict=False)
        return json.dumps(parsed, ensure_ascii=False)
    except json.JSONDecodeError:
        repaired = re.sub(r",\s*([}\]])", r"\1", candidate)
        try:
            parsed = json.loads(repaired, strict=False)
            return json.dumps(parsed, ensure_ascii=False)
        except json.JSONDecodeError:
            return candidate


def run_storyatom_cli(
    *,
    provider_id: str,
    model_id: str,
    reasoning_effort: str,
    system: str,
    user: str,
    timeout_seconds: float,
    cancelled: threading.Event,
    working_directory: Path | None = None,
    images: list[Path] | None = None,
    call_env: dict[str, str] | None = None,
) -> StoryAtomCLIResult:
    """One JSON-only Story Atom call on Claude Code, Grok or Kimi, with the studio's selected model."""
    adapters = {"claude": ClaudeCLIAdapter, "grok": GrokCLIAdapter, "kimi": KimiCLIAdapter}
    if provider_id not in adapters:
        raise StoryAtomCLIError(f"Story Atom CLI provider {provider_id!r} is not enabled.", state="unavailable")
    binary = adapters[provider_id]().locate_binary()
    if not binary:
        raise StoryAtomCLIError(f"{provider_id} CLI is not installed.", state="unavailable")
    invocation_id = str(uuid.uuid4())
    started = time.monotonic()
    valid_images = [Path(p) for p in (images or []) if p and Path(p).is_file()]
    context_dirs = _storyatom_context_dirs(user)
    prompt = (f"{system}\n\n{user}\n\nReturn only the JSON object required by the instructions above. "
              "Do not include markdown fences or commentary.")
    last_json_error: StoryAtomCLIError | None = None
    for _attempt in range(2):
        with tempfile.TemporaryDirectory(prefix=f"morpheus-storyatom-{provider_id}-") as temp_dir:
            stdin_text = None
            if provider_id == "claude":
                tools_arg = "Read,Grep,Glob,Bash" if context_dirs else ("Read" if valid_images else "")
                command = [binary, "-p", "--output-format", "json", "--tools", tools_arg]
                if valid_images or context_dirs:
                    command += ["--permission-mode", "bypassPermissions"]
                    for img_dir in dict.fromkeys([*(str(img.resolve().parent) for img in valid_images),
                                                  *(str(d) for d in context_dirs)]):
                        command += ["--add-dir", img_dir]
                if model_id:
                    command += ["--model", model_id]
                if reasoning_effort:
                    command += ["--effort", reasoning_effort]
                stdin_text = prompt
            else:
                # Grok and Kimi take the prompt from a file in temp_dir; a Story Atom prompt is far too long for argv.
                call_file = Path(temp_dir, _STORYATOM_CALL_FILE)
                call_file.write_text(prompt, encoding="utf-8")
                img_dirs = list(dict.fromkeys([*(str(img.resolve().parent) for img in valid_images),
                                               *(str(d) for d in context_dirs)]))
                if provider_id == "grok":
                    tools_arg = "Read" if valid_images or context_dirs else ""
                    command = [binary, "--prompt-file", str(call_file), "--no-alt-screen", "--output-format", "plain",
                               "--cwd", temp_dir, "--permission-mode", "acceptEdits",
                               "--no-plan", "--no-subagents", "--tools", tools_arg]
                    if model_id:
                        command += ["-m", model_id]
                    if reasoning_effort:
                        command += ["--reasoning-effort", reasoning_effort]
                else:
                    from core.cli_credentials import heal_kimi_config

                    heal_kimi_config()
                    command = [binary, "-p", _STORYATOM_FILE_PROMPT, "--output-format", "text", "--yolo"]
                    for img_dir in img_dirs:
                        command += ["--add-dir", img_dir]
                    if model_id:
                        command += ["-m", model_id]
            try:
                run_kwargs = {"input": stdin_text} if stdin_text is not None else {"stdin": subprocess.DEVNULL}
                done = subprocess.run(
                    command,
                    cwd=temp_dir,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=max(1.0, float(timeout_seconds)),
                    env=_clean_cli_env(call_env),
                    shell=(os.name == "nt" and binary.lower().endswith((".cmd", ".bat"))),
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    **run_kwargs,
                )
            except subprocess.TimeoutExpired as exc:
                raise StoryAtomCLIError(f"{provider_id} CLI call timed out.", state="timed_out") from exc
            except OSError as exc:
                raise StoryAtomCLIError(f"{provider_id} CLI could not start: {exc}", state="unavailable") from exc
            if cancelled.is_set():
                raise StoryAtomCLIError(f"{provider_id} CLI call cancelled.", state="cancelled")
            if done.returncode != 0:
                details = (done.stderr or done.stdout or "").strip()[-1200:]
                if re.search(r"login|unauthori[sz]ed|not authenticated|not signed in|auth required|expired|no credential configured|authorization grant is invalid", details, re.I):
                    raise StoryAtomCLIError(f"{provider_id} CLI authentication is required.", state="auth_required")
                raise StoryAtomCLIError(details or f"{provider_id} CLI exited with code {done.returncode}")
            reply, input_tokens, output_tokens, actual_model = done.stdout, None, None, model_id
            if provider_id == "claude":
                try:
                    envelope = json.loads(done.stdout)
                    reply = str(envelope.get("result") or "")
                    usage = envelope.get("usage") or {}
                    input_tokens, output_tokens = usage.get("input_tokens"), usage.get("output_tokens")
                    actual_model = next(iter(envelope.get("modelUsage") or {}), model_id) or model_id
                except (ValueError, AttributeError):
                    reply = done.stdout
            content = _first_json_object(reply)
            try:
                parsed = json.loads(content)
            except json.JSONDecodeError as exc:
                last_json_error = StoryAtomCLIError(f"{provider_id} CLI returned invalid JSON: {exc}")
                continue
            if not isinstance(parsed, dict):
                last_json_error = StoryAtomCLIError(f"{provider_id} CLI response must be one JSON object.")
                continue
            break
    else:
        assert last_json_error is not None
        raise last_json_error
    return StoryAtomCLIResult(
        provider_id=provider_id, requested_model_id=model_id, actual_model_id=actual_model or model_id,
        model_identity_source=f"{provider_id}_model_flag_accepted", reasoning_effort=reasoning_effort,
        invocation_id=invocation_id, content=content, input_tokens=input_tokens, output_tokens=output_tokens,
        cli_version="", elapsed_ms=round((time.monotonic() - started) * 1000), completion_status="completed",
        sandbox_policy="temp-folder", approval_policy="never")
