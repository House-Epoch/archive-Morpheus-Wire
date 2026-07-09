"""G-H4 — timeouts, cost/spatial budgets, and test frame-gen caps.

Creative **frameBudget** stays separate:

- ``frameBudget=auto`` (or missing) → Stage 1 plans story-driven density.
- ``frameBudget=N`` → hard exact shell/frame count for gates.

**Test stop** (does not rewrite creative auto planning semantics):

- ``MORPHEUSWIRE_TEST_MAX_FRAMES`` / onboarding ``testMaxFrames``
  caps how many frames the harness will **materialize** (shells after
  allocate + Phase 5 compose). Planning may still author a richer auto
  outline; the cap trims what we spend tokens/images on.

Also freezes Q-D and MapCog-related env defaults for workers.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Mapping, Optional

# ── Codes (stable) ───────────────────────────────────────────────────────────

SPATIAL_BUDGET = "SPATIAL_BUDGET"
FRAME_GEN_CAP_REACHED = "FRAME_GEN_CAP_REACHED"
BUDGET_OVER_CAP = "BUDGET_OVER_CAP"

# Env names
ENV_MAX_CAMERAS_PER_BEAT = "MORPHEUSWIRE_MAX_CAMERAS_PER_BEAT"
ENV_TEST_MAX_FRAMES = "MORPHEUSWIRE_TEST_MAX_FRAMES"
ENV_MAPCOG_S0_MAX_CONCURRENT = "MAPCOG_S0_MAX_CONCURRENT"
ENV_MAPCOG_BUILD_TIMEOUT_S = "MAPCOG_BUILD_TIMEOUT_S"
ENV_MAPCOG_ACT_BATCH_SIZE = "MAPCOG_ACT_BATCH_SIZE"
ENV_MAPCOG_ACT_TIMEOUT_S = "MAPCOG_ACT_TIMEOUT_S"

# Defaults (documented in REFACTOR_INDEX / G-H4)
DEFAULT_MAX_CAMERAS_PER_BEAT = 3  # Q-D soft 1, max 3
DEFAULT_MAPCOG_S0_MAX_CONCURRENT = 2
DEFAULT_MAPCOG_BUILD_TIMEOUT_S = 600
DEFAULT_MAPCOG_ACT_BATCH_SIZE = 8
DEFAULT_MAPCOG_ACT_TIMEOUT_S = 180


def _env_int(name: str, default: int, *, minimum: int = 0) -> int:
    raw = (os.getenv(name) or "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return max(minimum, value)


def _env_optional_int(name: str) -> int | None:
    raw = (os.getenv(name) or "").strip()
    if not raw:
        return None
    try:
        value = int(raw)
    except ValueError:
        return None
    return value if value > 0 else None


def max_cameras_per_beat() -> int:
    """Q-D: soft 1 camera/beat, hard max (default 3)."""
    return _env_int(ENV_MAX_CAMERAS_PER_BEAT, DEFAULT_MAX_CAMERAS_PER_BEAT, minimum=1)


def mapcog_s0_max_concurrent() -> int:
    return _env_int(ENV_MAPCOG_S0_MAX_CONCURRENT, DEFAULT_MAPCOG_S0_MAX_CONCURRENT, minimum=1)


def mapcog_build_timeout_s() -> int:
    return _env_int(ENV_MAPCOG_BUILD_TIMEOUT_S, DEFAULT_MAPCOG_BUILD_TIMEOUT_S, minimum=1)


def mapcog_act_batch_size() -> int:
    return _env_int(ENV_MAPCOG_ACT_BATCH_SIZE, DEFAULT_MAPCOG_ACT_BATCH_SIZE, minimum=1)


def mapcog_act_timeout_s() -> int:
    return _env_int(ENV_MAPCOG_ACT_TIMEOUT_S, DEFAULT_MAPCOG_ACT_TIMEOUT_S, minimum=1)


def test_max_frames_from_env() -> int | None:
    """Harness-only compose/shell cap (None = unlimited)."""
    return _env_optional_int(ENV_TEST_MAX_FRAMES)


def test_max_frames_from_config(config: Mapping[str, Any] | None) -> int | None:
    if not isinstance(config, Mapping):
        return None
    for key in ("testMaxFrames", "test_max_frames", "frameGenCap", "frame_gen_cap"):
        raw = config.get(key)
        if raw is None or raw == "":
            continue
        try:
            value = int(raw)
        except (TypeError, ValueError):
            continue
        if value > 0:
            return value
    return None


def resolve_frame_gen_cap(
    *,
    project_dir: Path | str | None = None,
    config: Mapping[str, Any] | None = None,
) -> int | None:
    """Resolve test/harness frame generation cap.

    Priority: env ``MORPHEUSWIRE_TEST_MAX_FRAMES`` → onboarding config
    ``testMaxFrames`` → None (no cap; creative auto/numeric budget alone applies).
    """
    env_cap = test_max_frames_from_env()
    if env_cap is not None:
        return env_cap
    if config is not None:
        return test_max_frames_from_config(config)
    if project_dir is not None:
        try:
            from pipeline.project_runtime_config import load_onboarding_config

            return test_max_frames_from_config(load_onboarding_config(Path(project_dir)))
        except Exception:  # noqa: BLE001
            # Fall back to raw json
            try:
                import json

                path = Path(project_dir) / "source_files" / "onboarding_config.json"
                if path.is_file():
                    raw = json.loads(path.read_text(encoding="utf-8"))
                    if isinstance(raw, dict):
                        return test_max_frames_from_config(raw)
            except Exception:  # noqa: BLE001
                return None
    return None


def clamp_cameras_per_beat(count: int) -> int:
    """Clamp a per-beat camera/shell count to Q-D max."""
    ceiling = max_cameras_per_beat()
    return max(0, min(int(count or 0), ceiling))


def apply_frame_gen_cap_to_targets(
    targets: Mapping[str, int],
    cap: int | None,
    *,
    beat_order: list[str] | None = None,
) -> dict[str, int]:
    """Trim allocated shell targets so sum(targets) <= cap.

    Prefers early beats in *beat_order* (or dict insertion order). Does not
    invent shells; only reduces counts. When cap is None, returns a copy.
    """
    out = {str(k): max(0, int(v or 0)) for k, v in targets.items()}
    if cap is None or cap <= 0:
        return out
    total = sum(out.values())
    if total <= cap:
        return out

    order = [str(b) for b in (beat_order or list(out.keys())) if str(b) in out]
    for key in out:
        if key not in order:
            order.append(key)

    # First pass: ensure we can keep as many primary shells as fit
    remaining = int(cap)
    trimmed: dict[str, int] = {k: 0 for k in out}
    for beat_id in order:
        if remaining <= 0:
            break
        want = out[beat_id]
        if want <= 0:
            continue
        take = min(want, remaining, max_cameras_per_beat())
        trimmed[beat_id] = take
        remaining -= take
    return trimmed


def apply_frame_gen_cap_to_frame_order(
    frame_order: list[str],
    cap: int | None,
) -> list[str]:
    """Return frame_order truncated to *cap* when set."""
    if cap is None or cap <= 0:
        return list(frame_order)
    return list(frame_order)[: int(cap)]


def assert_mapcog_s0_slot_available(active: int) -> None:
    """Raise BudgetError if concurrent S0 exceeds cap."""
    limit = mapcog_s0_max_concurrent()
    if int(active) >= limit:
        raise BudgetError(
            SPATIAL_BUDGET,
            f"MapCog S0 concurrent limit {limit} reached (active={active})",
            limit=limit,
            active=active,
        )


def assert_mapcog_act_batch_size(batch_size: int) -> int:
    """Clamp or reject oversized act batches.

    Returns the allowed batch size. Raises if *batch_size* is non-positive.
    """
    limit = mapcog_act_batch_size()
    size = int(batch_size)
    if size <= 0:
        raise BudgetError(BUDGET_OVER_CAP, "act batch size must be positive", limit=limit)
    if size > limit:
        raise BudgetError(
            SPATIAL_BUDGET,
            f"act batch size {size} exceeds MAPCOG_ACT_BATCH_SIZE={limit}",
            limit=limit,
            requested=size,
        )
    return size


class BudgetError(RuntimeError):
    """Clear over-cap error for workers / API (Confirm G-H4)."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        limit: Any = None,
        active: Any = None,
        requested: Any = None,
    ) -> None:
        self.code = code
        self.limit = limit
        self.active = active
        self.requested = requested
        super().__init__(f"{code}: {message}")

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "message": str(self),
            "limit": self.limit,
            "active": self.active,
            "requested": self.requested,
            "blocking": True,
        }


def budget_defaults_public() -> dict[str, Any]:
    """Admin/docs snapshot of effective defaults."""
    return {
        "maxCamerasPerBeat": max_cameras_per_beat(),
        "testMaxFrames": test_max_frames_from_env(),
        "mapcogS0MaxConcurrent": mapcog_s0_max_concurrent(),
        "mapcogBuildTimeoutS": mapcog_build_timeout_s(),
        "mapcogActBatchSize": mapcog_act_batch_size(),
        "mapcogActTimeoutS": mapcog_act_timeout_s(),
        "env": {
            "MORPHEUSWIRE_MAX_CAMERAS_PER_BEAT": ENV_MAX_CAMERAS_PER_BEAT,
            "MORPHEUSWIRE_TEST_MAX_FRAMES": ENV_TEST_MAX_FRAMES,
            "MAPCOG_S0_MAX_CONCURRENT": ENV_MAPCOG_S0_MAX_CONCURRENT,
            "MAPCOG_BUILD_TIMEOUT_S": ENV_MAPCOG_BUILD_TIMEOUT_S,
            "MAPCOG_ACT_BATCH_SIZE": ENV_MAPCOG_ACT_BATCH_SIZE,
            "MAPCOG_ACT_TIMEOUT_S": ENV_MAPCOG_ACT_TIMEOUT_S,
        },
    }


__all__ = [
    "BUDGET_OVER_CAP",
    "DEFAULT_MAPCOG_ACT_BATCH_SIZE",
    "DEFAULT_MAPCOG_ACT_TIMEOUT_S",
    "DEFAULT_MAPCOG_BUILD_TIMEOUT_S",
    "DEFAULT_MAPCOG_S0_MAX_CONCURRENT",
    "DEFAULT_MAX_CAMERAS_PER_BEAT",
    "ENV_MAPCOG_ACT_BATCH_SIZE",
    "ENV_MAPCOG_ACT_TIMEOUT_S",
    "ENV_MAPCOG_BUILD_TIMEOUT_S",
    "ENV_MAPCOG_S0_MAX_CONCURRENT",
    "ENV_MAX_CAMERAS_PER_BEAT",
    "ENV_TEST_MAX_FRAMES",
    "FRAME_GEN_CAP_REACHED",
    "SPATIAL_BUDGET",
    "BudgetError",
    "apply_frame_gen_cap_to_frame_order",
    "apply_frame_gen_cap_to_targets",
    "assert_mapcog_act_batch_size",
    "assert_mapcog_s0_slot_available",
    "budget_defaults_public",
    "clamp_cameras_per_beat",
    "mapcog_act_batch_size",
    "mapcog_act_timeout_s",
    "mapcog_build_timeout_s",
    "mapcog_s0_max_concurrent",
    "max_cameras_per_beat",
    "resolve_frame_gen_cap",
    "test_max_frames_from_config",
    "test_max_frames_from_env",
]
