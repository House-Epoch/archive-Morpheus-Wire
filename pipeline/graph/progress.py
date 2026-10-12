"""Content-free progress events for local pipeline operations."""

from __future__ import annotations

import logging
from typing import Any

LOGGER = logging.getLogger("morpheus.pipeline.progress")


def emit_activity(**fields: Any) -> None:
    """Emit safe structured progress metadata to the local process log."""
    safe = {
        key: value
        for key, value in fields.items()
        if key in {"kind", "id", "action", "done", "total", "state"}
    }
    LOGGER.info("provider_operation_progress", extra={"activity": safe})


__all__ = ["emit_activity"]
