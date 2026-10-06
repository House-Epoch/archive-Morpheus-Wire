"""Local CLI Adapters for Morpheus Wire.

Bridges Morpheus pipeline reasoning tasks (Stage 1 World Authoring, Visual
Context extraction, Frame prompt synthesis, Continuity inspection, and
Video motion planning) directly to local CLI tools installed on the user's
machine (Grok CLI, OpenAI Codex CLI, Claude Code CLI, and Moonshot Kimi CLI).

Executes reasoning against the user's personal subscriptions (SuperGrok,
ChatGPT Plus/Pro, Claude Pro, Moonshot Kimi) at $0 API credit cost.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import shutil
import subprocess
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger("morpheus.llm.local_cli")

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

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _extract_json_from_text(text: str) -> Optional[Any]:
    """Extract JSON object or array from LLM textual responses."""
    text = text.strip()
    try:
        return json.loads(text)
    except Exception:
        pass

    # Try markdown code fence ```json ... ```
    m = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", text)
    if m:
        try:
            return json.loads(m.group(1).strip())
        except Exception:
            pass

    # Try finding outer braces
    first_b = text.find("{")
    last_b = text.rfind("}")
    if first_b != -1 and last_b > first_b:
        try:
            return json.loads(text[first_b : last_b + 1])
        except Exception:
            pass

    first_sq = text.find("[")
    last_sq = text.rfind("]")
    if first_sq != -1 and last_sq > first_sq:
        try:
            return json.loads(text[first_sq : last_sq + 1])
        except Exception:
            pass

    return None


class BaseCLIAdapter:
    """Base class for host CLI adapters running against local subscriptions."""

    name: str = "base"
    display_name: str = "Base CLI"

    def __init__(self, custom_path: Optional[str] = None):
        self.custom_path = custom_path
        self._path: Optional[str] = None

    def locate_binary(self) -> Optional[str]:
        if self.custom_path and os.path.isfile(self.custom_path):
            return self.custom_path

        found = shutil.which(self.name)
        if found:
            return found

        # Windows extensions fallback
        if os.name == "nt":
            for ext in [".exe", ".cmd", ".bat"]:
                cand = shutil.which(f"{self.name}{ext}")
                if cand:
                    return cand

        # Known installation paths on Windows / POSIX
        user_home = Path.home()
        known_locations = self._get_known_locations(user_home)
        for cand in known_locations:
            if cand.is_file():
                return str(cand)

        return None

    def _get_known_locations(self, home: Path) -> List[Path]:
        return []

    def is_installed(self) -> bool:
        return self.locate_binary() is not None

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


class GrokCLIAdapter(BaseCLIAdapter):
    """xAI Grok CLI Adapter using user's active SuperGrok subscription."""

    name = "grok"
    display_name = "xAI Grok CLI (SuperGrok)"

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
            cmd = [binary, "-p", "Respond with GROK_OK", "--no-alt-screen", "--output-format", "plain"]
            res = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=20,
                stdin=subprocess.DEVNULL,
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

        cmd = [binary, "-p", full_prompt, "--no-alt-screen", "--output-format", "plain"]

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
            ),
        )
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
            "cost_usd": 0.0,
            "cost_route": "local_cli_grok",
            "latency_ms": latency,
        }


class CodexCLIAdapter(BaseCLIAdapter):
    """OpenAI Codex CLI Adapter using user's active ChatGPT subscription."""

    name = "codex"
    display_name = "OpenAI Codex CLI (ChatGPT Plus/Pro)"

    def __init__(self, custom_path: Optional[str] = None, default_model: str = "gpt-5.5"):
        super().__init__(custom_path)
        self.default_model = default_model

    def _get_known_locations(self, home: Path) -> List[Path]:
        return [
            home / "AppData" / "Local" / "Programs" / "OpenAI" / "Codex" / "bin" / "codex.exe",
            home / "AppData" / "Local" / "Programs" / "codex-cli" / "codex.exe",
            home / ".codex" / "bin" / "codex.exe",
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
                timeout=25,
                input="",
            )
            latency = round((time.time() - t0) * 1000, 1)
            stdout = res.stdout.strip()
            stderr = res.stderr.strip()

            if res.returncode == 0:
                return True, f"Connected via ChatGPT ({self.default_model}, {latency}ms)", latency
            else:
                if "login" in stderr.lower() or "unauthorized" in stderr.lower():
                    return False, "Codex login required: run 'codex login' in terminal", latency
                if "not supported when using codex with a chatgpt account" in stderr.lower():
                    return False, f"Model {self.default_model} unsupported by ChatGPT account tier", latency
                err_msg = stderr or stdout or f"Exited with code {res.returncode}"
                return False, f"Codex error: {err_msg[:120]}", latency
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
                timeout=timeout,
                input="",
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
            "cost_usd": 0.0,
            "cost_route": "local_cli_codex",
            "latency_ms": latency,
        }


class ClaudeCLIAdapter(BaseCLIAdapter):
    """Anthropic Claude Code CLI Adapter using user's active Claude Pro subscription."""

    name = "claude"
    display_name = "Claude Code CLI (Claude Pro)"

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
            cmd = [binary, "-p", "Respond with CLAUDE_OK", "--tools", ""]
            res = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=25,
                stdin=subprocess.DEVNULL,
            )
            latency = round((time.time() - t0) * 1000, 1)
            stdout = res.stdout.strip()
            stderr = res.stderr.strip()

            if res.returncode == 0 and "CLAUDE_OK" in stdout:
                return True, f"Connected via Claude Pro ({latency}ms)", latency
            elif "expired" in stderr.lower() or "login" in stderr.lower() or "oauth" in stderr.lower():
                return False, "OAuth token expired: run 'claude' or 'claude login' in terminal to refresh", latency
            elif res.returncode == 0:
                return True, f"Connected ({latency}ms): {stdout[:80]}", latency
            else:
                err_msg = stderr or stdout or f"Exited with code {res.returncode}"
                return False, f"Claude error: {err_msg[:120]}", latency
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

        cmd = [binary, "-p", full_prompt, "--tools", ""]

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
            "cost_usd": 0.0,
            "cost_route": "local_cli_claude",
            "latency_ms": latency,
        }


class KimiCLIAdapter(BaseCLIAdapter):
    """Moonshot Kimi CLI Adapter using user's active Kimi subscription."""

    name = "kimi"
    display_name = "Moonshot Kimi CLI"

    def _get_known_locations(self, home: Path) -> List[Path]:
        return [
            home / "AppData" / "Roaming" / "npm" / "kimi.cmd",
            home / "AppData" / "Roaming" / "npm" / "kimi",
            home / ".kimi" / "bin" / "kimi.exe",
        ]

    def test_connection(self) -> Tuple[bool, str, Optional[float]]:
        binary = self.locate_binary()
        if not binary:
            return False, "Kimi CLI binary not found in PATH or npm global", None

        t0 = time.time()
        try:
            cmd = [binary, "-p", "Respond with KIMI_OK", "--output-format", "text"]
            res = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=25,
                stdin=subprocess.DEVNULL,
                shell=(os.name == "nt"),
            )
            latency = round((time.time() - t0) * 1000, 1)
            stdout = res.stdout.strip()
            stderr = res.stderr.strip()

            if res.returncode == 0 and "KIMI_OK" in stdout:
                return True, f"Connected via Moonshot Kimi ({latency}ms)", latency
            elif "login_required" in stderr.lower() or "requires login" in stderr.lower():
                return False, "Login required: run 'kimi' in terminal to log in", latency
            elif res.returncode == 0:
                return True, f"Connected ({latency}ms): {stdout[:80]}", latency
            else:
                err_msg = stderr or stdout or f"Exited with code {res.returncode}"
                return False, f"Kimi error: {err_msg[:120]}", latency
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
            raise RuntimeError("Kimi CLI binary not found on host.")

        full_prompt = prompt
        if system_instruction:
            full_prompt = f"{system_instruction}\n\n{prompt}"

        if response_schema:
            full_prompt += f"\n\nOutput only valid JSON conforming to this schema:\n{json.dumps(response_schema)}"

        cmd = [binary, "-p", full_prompt, "--output-format", "text"]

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
                shell=(os.name == "nt"),
            ),
        )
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
            "cost_usd": 0.0,
            "cost_route": "local_cli_kimi",
            "latency_ms": latency,
        }


class LocalCLIManager:
    """Orchestrates local CLI adapters, persistence, testing, and intelligent auto-selection."""

    def __init__(self, config_path: Optional[Path] = None):
        self.config_file = Path(config_path or CONFIG_FILE).resolve()
        self.config_dir = self.config_file.parent
        self.config_dir.mkdir(parents=True, exist_ok=True)
        self.adapters: Dict[str, BaseCLIAdapter] = {
            "grok": GrokCLIAdapter(),
            "codex": CodexCLIAdapter(default_model="gpt-5.5"),
            "claude": ClaudeCLIAdapter(),
            "kimi": KimiCLIAdapter(),
        }
        self.config = self._load_config()
        if not self.config_file.is_file():
            self.save_config()

    def _load_config(self) -> Dict[str, Any]:
        default_config: Dict[str, Any] = {
            "llm": {
                "preferred_engine": "auto",  # auto | grok | codex | claude | kimi
                "codex_model": "gpt-5.5",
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
        return self.config.get("llm", {}).get("preferred_engine", "auto").lower()

    def set_preferred_engine(self, engine: str) -> None:
        valid = ["auto", "grok", "codex", "claude", "kimi"]
        eng = engine.lower().strip()
        if eng not in valid:
            raise ValueError(f"Unknown engine '{engine}'. Valid options: {', '.join(valid)}")
        self.config.setdefault("llm", {})["preferred_engine"] = eng
        self.save_config()

    def get_all_statuses(self, live_test: bool = False) -> Dict[str, Any]:
        """Return status for all 4 LLM CLI adapters and MCP configuration."""
        pref = self.get_preferred_engine()
        results: Dict[str, Any] = {}

        for key, adapter in self.adapters.items():
            installed = adapter.is_installed()
            binary_path = adapter.locate_binary() or ""
            is_active = (pref == key) or (pref == "auto" and key in ["grok", "codex"])

            if live_test and installed:
                auth, msg, latency = adapter.test_connection()
            else:
                auth = installed
                msg = "Installed and detected" if installed else "Binary not found in PATH or default locations"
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

    def resolve_adapter(self) -> Optional[BaseCLIAdapter]:
        pref = self.get_preferred_engine()

        # If specific engine selected
        if pref != "auto":
            cand = self.adapters.get(pref)
            if cand and cand.is_installed():
                return cand
            return None

        # Auto-selection cascade: prioritize Grok and Codex (known live auth)
        for name in ["grok", "codex", "claude", "kimi"]:
            cand = self.adapters.get(name)
            if cand and cand.is_installed():
                auth, _, _ = cand.test_connection()
                if auth:
                    return cand

        # Fallback to any installed if testing was skipped
        for name in ["grok", "codex", "claude", "kimi"]:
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
    ) -> Dict[str, Any]:
        adapter = self.resolve_adapter()
        if not adapter:
            raise RuntimeError("No working local CLI adapter found (Grok, Codex, Claude, or Kimi).")

        to = timeout or float(self.config.get("llm", {}).get("timeout_seconds", 60))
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
