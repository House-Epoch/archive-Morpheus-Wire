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
    "KIMI_API_KEY": "kimi",
    "MOONSHOT_API_KEY": "kimi",
}
# Login commands each CLI owns; run once in a terminal, their own stores persist.
LOGIN = {
    "claude": ["claude", "auth", "login"],
    "codex": ["codex", "login"],
    "grok": ["grok", "login", "--oauth"],
    "kimi": ["kimi", "login", "--region", "global"],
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


# Known user directories where local CLIs are placed on Windows
USER_CLI_DIRS = [
    Path.home() / ".local" / "bin",
    Path.home() / "AppData" / "Roaming" / "npm",
    Path.home() / ".kimi-code" / "bin",
    Path.home() / ".kimi" / "bin",
    Path.home() / ".grok" / "bin",
    Path.home() / "AppData" / "Local" / "agy" / "bin",
]

# Known machine directories for all-users installations
MACHINE_CLI_DIRS = [
    Path(os.environ.get("ProgramFiles", "C:\\Program Files")) / "nodejs",
    Path(os.environ.get("ProgramData", "C:\\ProgramData")) / "npm",
    Path(os.environ.get("ProgramData", "C:\\ProgramData")) / "chocolatey" / "bin",
]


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

    # Prepend user and machine CLI bin folders to PATH so native CLIs are always found
    current_path = env.get("PATH", "")
    all_search_dirs = USER_CLI_DIRS + MACHINE_CLI_DIRS
    dirs_to_add = [str(d) for d in all_search_dirs if d.is_dir() and str(d).lower() not in current_path.lower()]
    if dirs_to_add:
        env["PATH"] = os.pathsep.join(dirs_to_add) + (os.pathsep + current_path if current_path else "")

    return env



def heal_kimi_config(home: Path | None = None) -> None:
    """Fix deprecated v1 keys in ~/.kimi-code/config.toml so Kimi v2 runs without stderr warnings."""
    home = home or Path.home()
    cfg = home / ".kimi-code" / "config.toml"
    if not cfg.is_file():
        return
    try:
        raw = cfg.read_text(encoding="utf-8")
        updated = raw.replace("max_retries_per_step", "max_attempts_per_step")
        updated = re.sub(r"(?m)^default_thinking\s*=\s*(true|false)\s*\r?\n", "", updated)
        if updated != raw:
            cfg.write_text(updated, encoding="utf-8")
    except OSError:
        pass


def _kimi_signed_in(home: Path, saved_keys: list[str]) -> tuple[bool, str]:
    heal_kimi_config(home)
    if saved_keys or os.environ.get("KIMI_API_KEY") or os.environ.get("MOONSHOT_API_KEY"):
        return True, "API key configured"
    v2_dir = home / ".kimi-code"
    cred_files = (
        [v2_dir / "credentials" / "kimi-code.json"]
        if v2_dir.is_dir()
        else [home / ".kimi" / "credentials" / "kimi-code.json"]
    )
    for cred_file in cred_files:
        if cred_file.is_file():
            try:
                data = json.loads(cred_file.read_text(encoding="utf-8"))
                if isinstance(data, dict) and (str(data.get("access_token") or "").strip() or str(data.get("refresh_token") or "").strip()):
                    return True, "Kimi OAuth credentials found"
            except (OSError, ValueError):
                pass
    for cfg in (v2_dir / "config.toml", home / ".kimi" / "config.toml"):
        if cfg.is_file():
            try:
                text = cfg.read_text(encoding="utf-8")
                if re.search(r'(?m)^\s*api_key\s*=\s*"[^"\s]+"', text):
                    return True, "API key in config.toml"
            except OSError:
                pass
    return False, "Not signed in"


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
                              shell=(os.name == "nt" and exe.lower().endswith((".cmd", ".bat"))),
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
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
            code, text = _probe(["claude", "auth", "status"], timeout=10)
            try:
                info = json.loads(text[text.index("{"):])
                logged_in = bool(info.get("loggedIn")) or bool(entry["saved"])
                detail = str(info.get("authMethod") or ("saved token" if entry["saved"] else ""))
                entry.update(signed_in=logged_in, detail=detail if logged_in else "Not signed in")
            except (ValueError, KeyError):
                logged_in = bool(entry["saved"])
                entry.update(signed_in=logged_in, detail="Saved token" if logged_in else "Not signed in")
        elif cli == "codex":
            code, text = _probe(["codex", "login", "status"], timeout=10)
            entry.update(signed_in=(code == 0 and "not logged" not in text.lower()) or bool(entry["saved"]),
                         detail=text.splitlines()[0] if text else "")
        elif cli == "grok":
            code, text = _probe(["grok", "models"], timeout=10)
            lower = text.lower()
            has_key = bool(entry["saved"]) or bool(os.environ.get("XAI_API_KEY"))
            if "you are logged in" in lower:
                entry.update(signed_in=True, detail=text.splitlines()[0].strip())
            elif "not authenticated" in lower or "not signed in" in lower:
                entry.update(signed_in=has_key, detail="API key configured" if has_key else "Not signed in")
            else:
                auth_file = home / ".grok" / "auth.json"
                found = (auth_file.is_file() and auth_file.stat().st_size > 2) or has_key
                entry.update(signed_in=found, detail="Saved login found" if found else "Not signed in")
        elif cli == "kimi":
            signed_in, detail = _kimi_signed_in(home, entry["saved"])
            entry.update(signed_in=signed_in, detail=detail)
        else:
            stores = [home / ".gemini" / "oauth_creds.json"]
            found = any(p.exists() for p in stores) or bool(entry["saved"])
            entry.update(signed_in=True if found else False, detail="OAuth credentials found" if found else "Not signed in")
        out["clis"][cli] = entry
    return out
