"""File-based settings manager for Morpheus Studio local desktop execution.

Manages persistent local configuration at ~/.morpheuswire/settings.json
with optional workspace overrides at config/local_settings.json.
Provides synchronization with adapters_config.json and local SQLite database.
"""

from __future__ import annotations

import copy
import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any

DEFAULT_SETTINGS_DIR = Path.home() / ".morpheuswire"
DEFAULT_SETTINGS_FILE = DEFAULT_SETTINGS_DIR / "settings.json"
REPO_ROOT = Path(__file__).resolve().parents[1]
WORKSPACE_SETTINGS_FILE = REPO_ROOT / "config" / "local_settings.json"

DEFAULT_SETTINGS: dict[str, Any] = {
    "version": 1,
    "app": {
        "name": "Morpheus Studio",
        "mode": "local",
        "theme": "dark",
    },
    "servers": {
        "vitePort": 5173,
        "viteHost": "127.0.0.1",
        "sidecarPort": 8002,
        "sidecarHost": "127.0.0.1",
        "sidecarEnabled": False,
        "pythonPath": "auto",
        "relaunchTimeoutSeconds": 15,
    },
    "llm": {
        "preferredEngine": "agy",
        "providerId": "agy",
        "modelId": "gemini-3.8-flash",
        "reasoningEffort": "high",
        "timeoutSeconds": 120,
    },
    "electron": {
        "windowWidth": 1440,
        "windowHeight": 920,
        "minWidth": 1024,
        "minHeight": 700,
        "devTools": False,
    },
    "workspace": {
        "databasePath": "auto",
        "defaultProjectsDir": "",
    },
}


def get_settings_path() -> Path:
    """Return the active settings file path."""
    custom = os.environ.get("MORPHEUS_SETTINGS_FILE")
    if custom:
        return Path(custom).resolve()
    if WORKSPACE_SETTINGS_FILE.is_file():
        return WORKSPACE_SETTINGS_FILE
    return DEFAULT_SETTINGS_FILE


def _deep_merge(target: dict[str, Any], source: dict[str, Any]) -> dict[str, Any]:
    """Recursively merge source into target."""
    result = copy.deepcopy(target)
    for key, val in source.items():
        if isinstance(val, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], val)
        else:
            result[key] = copy.deepcopy(val)
    return result


def resolve_python_path(configured: str | None = None) -> str:
    """Resolve the effective Python executable path."""
    if configured and configured != "auto":
        p = Path(configured).resolve()
        if p.is_file():
            return str(p)

    venv_win = REPO_ROOT / ".venv" / "Scripts" / "python.exe"
    if venv_win.is_file():
        return str(venv_win)

    venv_posix = REPO_ROOT / ".venv" / "bin" / "python"
    if venv_posix.is_file():
        return str(venv_posix)

    return sys.executable or "python"


def load_settings(target_path: Path | None = None) -> dict[str, Any]:
    """Load settings from file, merging with schema defaults.
    
    If file doesn't exist, it is created with defaults.
    """
    path = target_path or get_settings_path()
    if not path.is_file():
        # Initialize default settings file
        saved = save_settings(DEFAULT_SETTINGS, target_path=path)
        return saved

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        merged = _deep_merge(DEFAULT_SETTINGS, data if isinstance(data, dict) else {})
    except Exception:
        merged = copy.deepcopy(DEFAULT_SETTINGS)

    # Attach computed/resolved runtime metadata (non-destructive)
    merged["_metadata"] = {
        "settingsPath": str(path),
        "resolvedPythonPath": resolve_python_path(merged.get("servers", {}).get("pythonPath")),
        "isWorkspaceOverride": path == WORKSPACE_SETTINGS_FILE,
    }
    return merged


def save_settings(data: dict[str, Any], target_path: Path | None = None) -> dict[str, Any]:
    """Save settings dictionary to disk and synchronize secondary caches."""
    path = target_path or get_settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)

    cleaned = copy.deepcopy(data)
    cleaned.pop("_metadata", None)

    merged = _deep_merge(DEFAULT_SETTINGS, cleaned)
    path.write_text(json.dumps(merged, indent=2), encoding="utf-8")

    # Sync LLM engine selection to adapters_config.json if possible
    try:
        adapters_path = DEFAULT_SETTINGS_DIR / "adapters_config.json"
        if adapters_path.is_file():
            ad_data = json.loads(adapters_path.read_text(encoding="utf-8"))
            llm_info = merged.get("llm", {})
            pref = llm_info.get("preferredEngine") or llm_info.get("providerId")
            if pref and isinstance(ad_data, dict):
                ad_data.setdefault("llm", {})["preferred_engine"] = pref
                adapters_path.write_text(json.dumps(ad_data, indent=2), encoding="utf-8")
    except Exception:
        pass

    merged["_metadata"] = {
        "settingsPath": str(path),
        "resolvedPythonPath": resolve_python_path(merged.get("servers", {}).get("pythonPath")),
        "isWorkspaceOverride": path == WORKSPACE_SETTINGS_FILE,
    }
    return merged


def get_nested_setting(keys_dot_path: str, data: dict[str, Any] | None = None) -> Any:
    """Retrieve a nested setting using dot notation (e.g. 'servers.vitePort')."""
    settings = data or load_settings()
    parts = keys_dot_path.split(".")
    curr: Any = settings
    for part in parts:
        if isinstance(curr, dict) and part in curr:
            curr = curr[part]
        else:
            return None
    return curr


def set_nested_setting(keys_dot_path: str, value: Any, target_path: Path | None = None) -> dict[str, Any]:
    """Set a nested setting using dot notation and write back to disk."""
    settings = load_settings(target_path)
    settings.pop("_metadata", None)
    parts = keys_dot_path.split(".")
    curr = settings
    for i, part in enumerate(parts[:-1]):
        if part not in curr or not isinstance(curr[part], dict):
            curr[part] = {}
        curr = curr[part]

    # Convert primitive values if reasonable
    final_key = parts[-1]
    val: Any = value
    if isinstance(val, str):
        if val.lower() == "true":
            val = True
        elif val.lower() == "false":
            val = False
        elif val.isdigit():
            val = int(val)

    curr[final_key] = val
    return save_settings(settings, target_path=target_path)
