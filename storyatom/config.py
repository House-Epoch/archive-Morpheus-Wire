"""Runtime configuration loaded from environment / .env."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

# Workspace root = parent of the storyatom package
WORKSPACE_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(WORKSPACE_ROOT / ".env")


def _int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return int(raw)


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
    sandbox = Path(os.getenv("STORYATOM_SANDBOX_ROOT", "sandboxes"))
    if not sandbox.is_absolute():
        sandbox = root / sandbox
    return Config(
        xai_api_key=os.getenv("XAI_API_KEY", "").strip(),
        xai_base_url=os.getenv("XAI_BASE_URL", "https://api.x.ai/v1").rstrip("/"),
        xai_model=os.getenv("XAI_MODEL", "grok-4.3"),
        xai_service_tier=os.getenv("STORYATOM_XAI_SERVICE_TIER", "standard").strip().lower(),
        deepseek_api=os.getenv("DEEPSEEK_API", "").strip(),
        deepseek_base_url=os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com").rstrip("/"),
        deepseek_model=os.getenv("DEEPSEEK_MODEL", "deepseek-v4-flash"),
        host=os.getenv("STORYATOM_HOST", "0.0.0.0"),
        port=_int("STORYATOM_PORT", 8787),
        sandbox_root=sandbox,
        creative_freedom=os.getenv("STORYATOM_CREATIVE_FREEDOM", "balanced"),
        scope=os.getenv("STORYATOM_SCOPE", "full-feature"),
        max_concurrency=max(1, _int("STORYATOM_MAX_CONCURRENCY", 4)),
        max_upload_mb=max(1, _int("STORYATOM_MAX_UPLOAD_MB", 25)),
        prompts_dir=root / "agent_prompts",
        workspace_root=root,
    )
