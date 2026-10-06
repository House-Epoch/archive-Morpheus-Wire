"""Local credentials store for Morpheus Wire desktop and CLI.

Persists provider API keys and cloud auth tokens to ~/.morpheuswire/credentials.json
so the local pipeline and external agents can authenticate without requiring manual
.env.local editing.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any, Dict, Optional

logger = logging.getLogger("morpheuswire.credentials")

CREDENTIALS_DIR = Path.home() / ".morpheuswire"
CREDENTIALS_FILE = CREDENTIALS_DIR / "credentials.json"

CANONICAL_KEY_MAP = {
    "xai_api_key": "XAI_API_KEY",
    "xai_key": "XAI_API_KEY",
    "XAI_API_KEY": "XAI_API_KEY",
    "replicate_api_token": "REPLICATE_API_TOKEN",
    "replicate_token": "REPLICATE_API_TOKEN",
    "REPLICATE_API_TOKEN": "REPLICATE_API_TOKEN",
    "gemini_api_key": "GEMINI_API_KEY",
    "GEMINI_API_KEY": "GEMINI_API_KEY",
    "openai_api_key": "OPENAI_API_KEY",
    "OPENAI_API_KEY": "OPENAI_API_KEY",
    "anthropic_api_key": "ANTHROPIC_API_KEY",
    "ANTHROPIC_API_KEY": "ANTHROPIC_API_KEY",
    "morpheus_cloud_token": "MORPHEUSWIRE_CLOUD_TOKEN",
    "cloud_token": "MORPHEUSWIRE_CLOUD_TOKEN",
    "MORPHEUSWIRE_CLOUD_TOKEN": "MORPHEUSWIRE_CLOUD_TOKEN",
}


def get_credentials_path() -> Path:
    return CREDENTIALS_FILE


def load_credentials() -> Dict[str, str]:
    """Read saved credentials from ~/.morpheuswire/credentials.json."""
    if not CREDENTIALS_FILE.is_file():
        return {}
    try:
        raw = CREDENTIALS_FILE.read_text(encoding="utf-8")
        data = json.loads(raw)
        if isinstance(data, dict):
            return {str(k): str(v) for k, v in data.items() if v is not None}
        return {}
    except Exception as exc:
        logger.warning("Failed to load credentials from %s: %s", CREDENTIALS_FILE, exc)
        return {}


def save_credentials(credentials: Dict[str, Any]) -> Path:
    """Save credentials to ~/.morpheuswire/credentials.json securely."""
    CREDENTIALS_DIR.mkdir(parents=True, exist_ok=True)
    existing = load_credentials()
    for k, v in credentials.items():
        if v is not None:
            existing[str(k)] = str(v)

    temp_file = CREDENTIALS_DIR / f"credentials_{os.getpid()}.tmp"
    temp_file.write_text(json.dumps(existing, indent=2), encoding="utf-8")
    temp_file.replace(CREDENTIALS_FILE)
    return CREDENTIALS_FILE


def apply_credentials_to_env(overwrite: bool = False) -> Dict[str, str]:
    """Inject stored credentials into os.environ if missing."""
    creds = load_credentials()
    applied: Dict[str, str] = {}
    for raw_key, value in creds.items():
        if not value:
            continue
        env_var = CANONICAL_KEY_MAP.get(raw_key, raw_key.upper())
        if overwrite or env_var not in os.environ or not os.environ[env_var]:
            os.environ[env_var] = value
            applied[env_var] = value
    return applied
