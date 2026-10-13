"""Persistent sign-in for the agent CLIs (Claude, Codex, Grok, Kimi, Antigravity).

Each CLI keeps its own login under the user's home folder, and the engine only
has to launch it with the user's own environment. Two things broke that:

* A studio started from inside a Claude Code session inherited that session's
  private variables (``CLAUDECODE``, ``CLAUDE_CODE_*``, a proxy
  ``ANTHROPIC_BASE_URL``). Every ``claude`` the studio spawned then borrowed the
  host session's login and "expired" as soon as the session was gone.
* Claude's interactive login can lapse. ``claude setup-token`` issues a
  long-lived subscription token instead, read from ``CLAUDE_CODE_OAUTH_TOKEN``.

``apply()`` runs once at engine start: it drops the leaked host-session
variables and loads the tokens saved in ``~/.morpheuswire/cli.env`` (readable by
the current user only, never inside a project or a synced folder). Variables the
user already set in their environment win over the file.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, MutableMapping

# Only these may be saved: long-lived credentials the CLIs read from the environment.
KEYS = {
    "CLAUDE_CODE_OAUTH_TOKEN": "claude",   # from `claude setup-token`
    "ANTHROPIC_API_KEY": "claude",
    "OPENAI_API_KEY": "codex",
    "XAI_API_KEY": "grok",
}
# Login commands each CLI owns; run once in a terminal, their own stores persist.
LOGIN = {
    "claude": ["claude", "setup-token"],
    "codex": ["codex", "login"],
    "grok": ["grok", "login"],
    "kimi": ["kimi", "login"],
    "agy": ["agy"],
}
# Present only when the engine was started from inside a Claude Code session.
_HOST_SESSION = re.compile(r"^(CLAUDECODE|CLAUDE_CODE_(?!OAUTH_TOKEN$)\w+|CLAUDE_AGENT_SDK\w*|CLAUDE_PID|CLAUDE_EFFORT|CLAUDE_PREVIEW\w*)$")


def store_path() -> Path:
    return Path(os.environ.get("MORPHEUS_CLI_ENV") or Path.home() / ".morpheuswire" / "cli.env")


def read(path: Path | None = None) -> dict[str, str]:
    path = path or store_path()
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return {}
    values = {}
    for line in lines:
        key, sep, value = line.partition("=")
        if sep and key.strip() in KEYS and value.strip():
            values[key.strip()] = value.strip()
    return values


def _lock_down(path: Path) -> None:
    """Readable and writable by the current user only."""
    if sys.platform == "win32":
        user = os.environ.get("USERNAME") or ""
        if user:
            subprocess.run(["icacls", str(path), "/inheritance:r", "/grant:r", f"{user}:F"],
                           capture_output=True, stdin=subprocess.DEVNULL, check=False)
    else:
        path.chmod(0o600)


def save(key: str, value: str, path: Path | None = None) -> Path:
    if key not in KEYS:
        raise ValueError(f"{key} is not a supported CLI credential.")
    value = value.strip()
    if not value or any(c in value for c in "\r\n="):
        raise ValueError("The credential is empty or malformed.")
    path = path or store_path()
    values = read(path)
    values[key] = value
    _write(path, values)
    return path


def forget(key: str, path: Path | None = None) -> None:
    path = path or store_path()
    values = read(path)
    if values.pop(key, None) is not None:
        _write(path, values)


def _write(path: Path, values: dict[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text("".join(f"{k}={v}\n" for k, v in sorted(values.items())), encoding="utf-8")
    _lock_down(temp)
    temp.replace(path)


def apply(env: MutableMapping[str, str] | None = None, path: Path | None = None) -> MutableMapping[str, str]:
    """Clean a leaked host session out of ``env`` and add the saved credentials (in place)."""
    env = os.environ if env is None else env
    leaked = "CLAUDECODE" in env or "CLAUDE_CODE_SESSION_ID" in env
    for key in [k for k in env if _HOST_SESSION.match(k)]:
        del env[key]
    if leaked:
        env.pop("ANTHROPIC_BASE_URL", None)   # the host session's proxy, not the user's own setting
    for key, value in read(path).items():
        env.setdefault(key, value)
    return env


def _locate_cli(name: str) -> str | None:
    exe = shutil.which(name)
    if exe:
        return exe
    try:
        from pipeline.llm.local_cli_adapters import get_local_cli_manager
        adapter = get_local_cli_manager().adapters.get(name)
        if adapter:
            return adapter.locate_binary()
    except Exception:
        pass
    return None


def _probe(cmd: list[str], timeout: float = 30) -> tuple[int, str]:
    exe = _locate_cli(cmd[0])
    if not exe:
        return -1, ""
    try:
        done = subprocess.run([exe, *cmd[1:]], capture_output=True, text=True, timeout=timeout,
                              stdin=subprocess.DEVNULL, env=apply(dict(os.environ)),
                              shell=(os.name == "nt" and exe.lower().endswith((".cmd", ".bat"))))
        return done.returncode, (done.stdout + done.stderr).strip()
    except (OSError, subprocess.TimeoutExpired):
        return -2, ""


def status() -> dict[str, Any]:
    """Who each CLI is signed in as, from the CLI itself where it can say; never returns secrets."""
    saved = read()
    home = Path.home()
    out: dict[str, Any] = {"store": str(store_path()), "clis": {}}
    for cli in LOGIN:
        installed = _locate_cli(LOGIN[cli][0]) is not None
        entry: dict[str, Any] = {"installed": installed, "saved": sorted(k for k in saved if KEYS[k] == cli),
                                 "login": " ".join(LOGIN[cli])}
        if not installed:
            entry.update(signed_in=False, detail="Not installed")
        elif cli == "claude":
            code, text = _probe(["claude", "auth", "status"])
            try:
                info = json.loads(text[text.index("{"):])
                entry.update(signed_in=bool(info.get("loggedIn")), detail=str(info.get("authMethod") or ""))
            except ValueError:
                entry.update(signed_in=code == 0, detail="")
        elif cli == "codex":
            code, text = _probe(["codex", "login", "status"])
            entry.update(signed_in=code == 0 and "not logged" not in text.lower(), detail=text.splitlines()[0] if text else "")
        else:
            stores = {"grok": [home / ".grok" / "auth.json"], "kimi": [home / ".kimi-code" / "credentials" / "kimi-code.json", home / ".kimi" / "credentials" / "kimi-code.json"],
                      "agy": [home / ".gemini" / "oauth_creds.json", home / "AppData" / "Local" / "agy" / "bin" / "agy.exe"]}[cli]
            found = any(p.exists() for p in stores) or bool(entry["saved"])
            entry.update(signed_in=found if cli != "agy" else None,
                         detail="Saved login found" if found else ("Use Test to check" if cli == "agy" else "No saved login"))
        out["clis"][cli] = entry
    return out
