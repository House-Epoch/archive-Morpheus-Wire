"""Small environment-backed feature flags.

Flags use MORPHEUSWIRE_FEATURE_<NAME>, where <NAME> is uppercased and
non-alphanumeric characters are converted to underscores.
"""

from __future__ import annotations

import os
import re

_TRUE_VALUES = {"1", "true", "yes", "on", "enabled"}
_FALSE_VALUES = {"0", "false", "no", "off", "disabled"}


def feature_env_name(name: str) -> str:
    """Return the canonical environment variable name for a feature flag."""
    token = re.sub(r"[^A-Za-z0-9]+", "_", str(name or "")).strip("_").upper()
    if not token:
        raise ValueError("feature flag name is required")
    return f"MORPHEUSWIRE_FEATURE_{token}"


def is_feature_enabled(name: str, *, default: bool = False) -> bool:
    """Read a boolean feature flag from the process environment."""
    raw = os.getenv(feature_env_name(name))
    if raw is None or str(raw).strip() == "":
        return bool(default)
    value = str(raw).strip().lower()
    if value in _TRUE_VALUES:
        return True
    if value in _FALSE_VALUES:
        return False
    return bool(default)


def feature_snapshot(defaults: dict[str, bool]) -> dict[str, bool]:
    """Return a stable feature flag snapshot for diagnostics payloads."""
    return {
        name: is_feature_enabled(name, default=default)
        for name, default in sorted(defaults.items())
    }
