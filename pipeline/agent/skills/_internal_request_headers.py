"""Dependency-light headers for standalone sw_* executable skills."""
from __future__ import annotations

import os
import sys
from pathlib import Path

_APP_ROOT = Path(__file__).resolve().parents[3]
if str(_APP_ROOT) not in sys.path:
    sys.path.insert(0, str(_APP_ROOT))

from core.registered_claim_context import claim_headers_from_env


def internal_request_headers() -> dict[str, str]:
    headers = claim_headers_from_env()
    usage_job = str(os.environ.get("MORPHEUSWIRE_CURRENT_USAGE_JOB_ID") or "").strip()
    if usage_job:
        headers["X-MorpheusWire-Usage-Job-Id"] = usage_job
    secret = str(os.environ.get("MORPHEUSWIRE_INTERNAL_SHARED_SECRET") or "").strip()
    if secret:
        headers["X-MorpheusWire-Internal-Secret"] = secret
    return headers
