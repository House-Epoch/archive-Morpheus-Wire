"""Canonical identifiers for the Morpheus Wire v0.2.1 pipeline contract."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any


PIPELINE_SPEC_VERSION = "0.2.1"
PIPELINE_ENGINE = "ensemble_v0_2_1"

# Existing graph-v5 projects keep running without a migration rewrite. New
# projects are stamped with PIPELINE_ENGINE so the selected product contract is
# explicit instead of being inferred from the graph schema version.
PIPELINE_ENGINE_ALIASES = frozenset({PIPELINE_ENGINE, "ensemble_v3_1"})
PIPELINE_OPERATIONS = frozenset(
    {
        "skeleton_generation",
        "preproduction_build",
        "reference_build",
        "script_generation",
        "frame_generation",
        "video_generation",
    }
)


def uses_ensemble_engine(config: Mapping[str, Any] | None) -> bool:
    """Return whether an onboarding payload selects the direct ensemble."""

    payload = config or {}
    marker = payload.get("pipelineEngine") or payload.get("pipeline_engine") or ""
    return str(marker).strip() in PIPELINE_ENGINE_ALIASES


__all__ = [
    "PIPELINE_ENGINE",
    "PIPELINE_ENGINE_ALIASES",
    "PIPELINE_OPERATIONS",
    "PIPELINE_SPEC_VERSION",
    "uses_ensemble_engine",
]
