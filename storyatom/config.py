"""Runtime configuration loaded from environment / .env."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

# Workspace root = parent of the storyatom package
WORKSPACE_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(WORKSPACE_ROOT / ".env")


def _int(name: str, default: int) -> int:
    raw = _env(name)
    if raw is None or raw.strip() == "":
        return default
    return int(raw)


def _env(name: str, default: str = "", env: Mapping[str, str] | None = None) -> str:
    """Read an env var, tolerating case variants of its name.

    Environment variables are case-sensitive on Linux, so a key exported as
    `Deepseek_api` is invisible to `os.getenv("DEEPSEEK_API")`. That failure is
    silent and expensive: a missing provider key does not stop the run, it
    quietly routes every phase to the other provider. Exact match wins; a
    case-insensitive scan is the fallback.

    `env` exists so the collision cases stay testable on Windows, where the
    process environment is itself case-insensitive and two spellings of one name
    cannot coexist to be told apart.
    """
    source: Mapping[str, str] = os.environ if env is None else env
    value = source.get(name)
    if value is not None and value.strip():
        return value
    target = name.lower()
    for key, candidate in source.items():
        if key.lower() == target and candidate.strip():
            return candidate
    return default


@dataclass(frozen=True)
class Config:
    xai_api_key: str
    xai_base_url: str
    xai_model: str
    xai_service_tier: str
    deepseek_api: str
    deepseek_base_url: str
    deepseek_model: str
    host: str
    port: int
    sandbox_root: Path
    creative_freedom: str
    scope: str
    max_concurrency: int
    max_upload_mb: int
    prompts_dir: Path
    workspace_root: Path

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024


def load_config() -> Config:
    root = WORKSPACE_ROOT
    sandbox = Path(_env("STORYATOM_SANDBOX_ROOT", "sandboxes"))
    if not sandbox.is_absolute():
        sandbox = root / sandbox
    return Config(
        xai_api_key=_env("XAI_API_KEY", "").strip(),
        xai_base_url=_env("XAI_BASE_URL", "https://api.x.ai/v1").rstrip("/"),
        xai_model=_env("XAI_MODEL", "grok-4.3"),
        xai_service_tier=_env("STORYATOM_XAI_SERVICE_TIER", "standard").strip().lower(),
        deepseek_api=_env("DEEPSEEK_API", "").strip(),
        deepseek_base_url=_env("DEEPSEEK_BASE_URL", "https://api.deepseek.com").rstrip("/"),
        deepseek_model=_env("DEEPSEEK_MODEL", "deepseek-v4-flash"),
        host=_env("STORYATOM_HOST", "0.0.0.0"),
        port=_int("STORYATOM_PORT", 8787),
        sandbox_root=sandbox,
        creative_freedom=_env("STORYATOM_CREATIVE_FREEDOM", "balanced"),
        scope=_env("STORYATOM_SCOPE", "full-feature"),
        max_concurrency=max(1, _int("STORYATOM_MAX_CONCURRENCY", 4)),
        max_upload_mb=max(1, _int("STORYATOM_MAX_UPLOAD_MB", 25)),
        prompts_dir=root / "agent_prompts",
        workspace_root=root,
    )
