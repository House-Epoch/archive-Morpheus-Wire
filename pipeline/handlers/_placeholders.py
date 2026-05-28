"""Placeholder stubs for handler cross-references."""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

LOGGER = logging.getLogger("morpheuswire-handlers")


def log_missing_reference(
    entity_type: str,
    entity_id: Any,
    context: str = "",
    *,
    reason: str = "",
    extra_meta: dict[str, Any] | None = None,
) -> None:
    """Structured log for a missing reference the handler has chosen to drop.

    Accepts ``reason`` (short reason code) and ``extra_meta`` (arbitrary
    structured payload) so callers can pin correlation context onto the log
    event without hitting ``TypeError`` at runtime — see Devin Review
    BUG_0004 on PR #19.
    """
    LOGGER.warning(
        "Missing %s reference: %s (context: %s, reason: %s, meta: %s)",
        entity_type,
        entity_id,
        context or "unknown",
        reason or "unspecified",
        extra_meta or {},
    )


def ensure_local_placeholder_asset(
    asset_kind: str,
    output_path: Path,
    reason: str = "",
    extra_meta: dict[str, Any] | None = None,
) -> Path:
    """Create a minimal placeholder image when generation fails.

    Returns the path to the written placeholder.
    """
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # Generate a small coloured rectangle with a cross so it is visibly
    # wrong but structurally valid for downstream consumers.
    size = (512, 288) if asset_kind == "frame" else (256, 256)
    img = Image.new("RGB", size, color=(200, 50, 50))
    draw = ImageDraw.Draw(img)
    draw.line([(0, 0), size], fill=(255, 255, 255), width=4)
    draw.line([(0, size[1]), (size[0], 0)], fill=(255, 255, 255), width=4)
    draw.text((10, 10), f"PLACEHOLDER\n{asset_kind}\n{reason[:60]}", fill=(255, 255, 255))
    img.save(output_path)

    LOGGER.warning(
        "Placeholder %s asset written to %s (reason: %s)",
        asset_kind,
        output_path,
        reason,
    )
    return output_path
