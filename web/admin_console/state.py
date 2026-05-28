"""Shared Admin Console state and constants."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

logger = logging.getLogger("admin_console.api")
APP_DIR = Path(__file__).resolve().parents[2]

_VALID_GRANT_ROLES = {
    "super_admin",
    "admin",
    "promoter",
    "premium",
    "basic",
    "member",
    "beta_user",
    "trial",
}
_INTERNAL_GRANT_ROLES = {"super_admin", "admin", "promoter"}
_MEMBER_TIER_PERMISSIONS = {"view_directory", "view_beta_news"}
_VALID_PERMISSIONS = {
    "view_directory",
    "view_beta_news",
    "manage_members",
    "front_house",
    "manage_projects",
    "review_requests",
    "advertising_trials",
    "full_pipeline_observability",
}

_TRIAL_INVITE_TOKEN_PREFIX = "mw-trial-"
_DIAGNOSTIC_TOKEN_PREFIX = "dr_"

# Lightweight in-memory TTL cache for the operations snapshot endpoint.
# Safe for single-replica Railway deployments; swap for Redis when scaling.
_snapshot_cache: dict[str, tuple[float, dict[str, Any]]] = {}
_SNAPSHOT_TTL_SECONDS = 3.0
