"""Non-route persistence access for gateway project operations."""

from __future__ import annotations

from typing import Any

import persistence


def pipeline_jobs_persistence(client: Any) -> Any | None:
    """Resolve the queue persistence adapter outside the route layer."""
    return persistence.get_pipeline_jobs_persistence(client)


__all__ = ["pipeline_jobs_persistence"]
