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


def _storyatom_route_result(provider: str, prompt: str, model: str, effort: str,
                            working_directory: Path | None, *, valid_media: list[Path] | None,
                            timeout: float, call_env: dict[str, str] | None,
                            started: float, invocation_id: str) -> StoryAtomCLIResult:
    from pipeline.llm.cli_route_client import call
    if provider == "codex" and effort not in _STORYATOM_REASONING_EFFORTS:
        raise StoryAtomCLIError(f"Unsupported Codex reasoning effort: {effort}")
    try:
        response = call(provider, prompt, cwd=working_directory or Path.cwd(), model=model,
                        effort=effort, media=[str(Path(item).resolve()) for item in (valid_media or [])],
                        allowed_dirs=[str(path.resolve()) for path in _storyatom_context_dirs(prompt)],
                        timeout=timeout, env=call_env)
    except Exception as exc:
        message = str(exc)
        state = "auth_required" if re.search(r"auth|credential|sign.?in|login", message, re.I) else "failed"
        raise StoryAtomCLIError(f"{provider} cli-route call failed: {message[:500]}", state=state) from exc
    content = str(response.get("text") or "")
    if not content.strip():
        raise StoryAtomCLIError(f"{provider} cli-route returned an empty response.")
    return StoryAtomCLIResult(
        provider_id=provider, requested_model_id=model, actual_model_id=model,
        model_identity_source="requested (provider identity not exposed by adapter)",
        reasoning_effort=effort, invocation_id=invocation_id, content=content,
        input_tokens=None, output_tokens=None, cli_version="via cli-route SDK",
        elapsed_ms=int((time.monotonic() - started) * 1000), completion_status="completed",
        sandbox_policy="cli-route defaults; autoGrantPermissions=false",
        approval_policy="permission bypass disabled", tool_calls=0, tool_commands=(),
    )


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
    return _storyatom_route_result("codex", prompt, model_id, reasoning_effort,
                                   working_directory, valid_media=images, timeout=timeout_seconds,
                                   call_env=call_env, started=started, invocation_id=invocation_id)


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
            "Read the context files in the folder named below, then return the "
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

    return _storyatom_route_result("agy", prompt, model_id, reasoning_effort,
                                   working_directory, valid_media=images, timeout=timeout_seconds,
                                   call_env=call_env, started=started, invocation_id=invocation_id)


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
        return _test_route_connection(self)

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


def _test_route_connection(adapter: "BaseCLIAdapter", timeout: float = 30.0) -> Tuple[bool, str, Optional[float]]:
    from pipeline.llm.cli_route_client import call
    started = time.monotonic()
    try:
        result = call(adapter.name, "Reply exactly PING_OK. Do not use tools.",
                      cwd=Path.cwd(), model=getattr(adapter, "default_model", ""), timeout=timeout)
        response = str(result.get("text") or "").strip()
        elapsed = max(0.1, round((time.monotonic() - started) * 1000, 1))
        if not response:
            return False, "Provider returned an empty response through cli-route", elapsed
        if re.search(r"not signed in|no credential|authentication required|login required", response, re.I):
            return False, "Provider authentication unavailable through cli-route", elapsed
        if "PING_OK" not in response:
            return False, f"Provider did not confirm ping through cli-route ({len(response)} chars)", elapsed
        return True, f"Connected through cli-route ({elapsed}ms)", elapsed
    except Exception as exc:
        return False, f"cli-route connection failed: {str(exc)[:160]}", None


async def _execute_via_cli_route(adapter: "BaseCLIAdapter", prompt: str,
                                 system_instruction: str = "",
                                 response_schema: Optional[Dict[str, Any]] = None,
                                 timeout: float = 60.0,
                                 cwd: Path | str | None = None) -> Dict[str, Any]:
    """Route an LLM operation through the shared public cli-route SDK client."""
    import asyncio
    from pipeline.llm.cli_route_client import call
    full_prompt = prompt
    if system_instruction:
        full_prompt = f"System Instruction: {system_instruction}\n\nUser Prompt: {prompt}"
    if response_schema:
        full_prompt += "\n\nReturn only JSON conforming to this schema:\n" + json.dumps(response_schema)
    started = time.monotonic()
    result = await asyncio.to_thread(call, adapter.name, full_prompt, cwd=cwd or Path.cwd(),
                                     model=getattr(adapter, "default_model", ""), timeout=timeout)
    content = str(result.get("text") or "").strip()
    if not content:
        raise RuntimeError(f"{adapter.display_name} returned an empty reply through cli-route")
    return {"content": content,
            "parsed_json": _extract_json_from_text(content) if response_schema else None,
            "provider": adapter.name, "model": getattr(adapter, "default_model", adapter.name),
            "is_native_subscription": True, "tokens_input": len(full_prompt) // 4,
            "tokens_output": len(content) // 4, "cost_usd": None,
            "cost_route": "subscription_cost_unverified",
            "latency_ms": round((time.monotonic() - started) * 1000, 1)}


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
        return _test_route_connection(self)

    async def execute_reasoning(
        self,
        prompt: str,
        system_instruction: str = "",
        response_schema: Optional[Dict[str, Any]] = None,
        timeout: float = 60.0,
    ) -> Dict[str, Any]:
        return await _execute_via_cli_route(self, prompt, system_instruction, response_schema, timeout)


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
        return _test_route_connection(self)

    async def execute_reasoning(
        self,
        prompt: str,
        system_instruction: str = "",
        response_schema: Optional[Dict[str, Any]] = None,
        timeout: float = 60.0,
    ) -> Dict[str, Any]:
        return await _execute_via_cli_route(self, prompt, system_instruction, response_schema, timeout)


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
        return _test_route_connection(self)

    async def execute_reasoning(
        self,
        prompt: str,
        system_instruction: str = "",
        response_schema: Optional[Dict[str, Any]] = None,
        timeout: float = 60.0,
    ) -> Dict[str, Any]:
        return await _execute_via_cli_route(self, prompt, system_instruction, response_schema, timeout)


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
        return _test_route_connection(self)

    async def execute_reasoning(
        self,
        prompt: str,
        system_instruction: str = "",
        response_schema: Optional[Dict[str, Any]] = None,
        timeout: float = 60.0,
    ) -> Dict[str, Any]:
        return await _execute_via_cli_route(self, prompt, system_instruction, response_schema, timeout)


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
        return _test_route_connection(self)

    async def execute_reasoning(
        self,
        prompt: str,
        system_instruction: str = "",
        response_schema: Optional[Dict[str, Any]] = None,
        timeout: float = 60.0,
        project_dir: Optional[Path | str] = None,
        conversation_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        return await _execute_via_cli_route(self, prompt, system_instruction, response_schema, timeout, cwd=project_dir)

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

        from pipeline.llm.local_mcp_policy import validate_mcp_config
        validate_mcp_config(default_config.get("media_mcp", {}))
        return default_config

    def save_config(self, new_config: Optional[Dict[str, Any]] = None) -> None:
        from pipeline.llm.local_mcp_policy import validate_mcp_config
        validate_mcp_config((new_config or self.config).get("media_mcp", {}))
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
    return _storyatom_route_result(provider_id, prompt, model_id, reasoning_effort,
                                   working_directory, valid_media=images, timeout=timeout_seconds,
                                   call_env=call_env, started=started, invocation_id=invocation_id)
