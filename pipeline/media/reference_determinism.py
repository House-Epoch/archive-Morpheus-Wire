"""Morpheus Wire — Reference Determinism & Plate Integrity Audit.

Guarantees deterministic media generation as codified in commit 69853a1ce87b7fb48fe081c3bcb5ce0b521deb54:
If a valid, decodable image of size >= 10 KB already exists on disk, it is preserved and skipped.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image

LOGGER = logging.getLogger("morpheuswire.determinism")

MIN_VALID_IMAGE_BYTES = 10 * 1024  # 10 KB minimum file size threshold for non-corrupt plates


def is_reference_satisfied(plate_path: Path | str) -> bool:
    """Check if an image plate already exists and is fully satisfied on disk.

    Rules:
    - Path must exist and be a regular file.
    - File size must be >= 10 KB (guards against 0-byte or truncated files).
    - Image format must be decodable by Pillow without error.
    """
    p = Path(plate_path).resolve()
    if not p.is_file():
        return False

    try:
        size = p.stat().st_size
        if size < MIN_VALID_IMAGE_BYTES:
            LOGGER.debug("Plate %s rejected: size %d bytes < threshold %d", p.name, size, MIN_VALID_IMAGE_BYTES)
            return False

        with Image.open(p) as img:
            img.verify()
        return True
    except Exception as exc:
        LOGGER.debug("Plate %s rejected: corrupted or undecodable image (%s)", p.name, exc)
        return False


def audit_project_references(project_dir: Path | str) -> Dict[str, Any]:
    """Scan and audit all entity reference plates in the project directory."""
    root = Path(project_dir).resolve()
    ref_dir = root / "references"

    satisfied: List[str] = []
    missing_or_corrupt: List[str] = []

    # Read entities from story_context.json
    story_ctx_path = root / "story_context.json"
    story_ctx: Dict[str, Any] = {}
    if story_ctx_path.is_file():
        try:
            import json
            story_ctx = json.loads(story_ctx_path.read_text(encoding="utf-8"))
        except Exception:
            pass

    # Check cast
    cast_dict = story_ctx.get("cast") or {}
    cast_items = list(cast_dict.values()) if isinstance(cast_dict, dict) else cast_dict
    for c in cast_items:
        cid = c.get("cid") if isinstance(c, dict) else str(c)
        plate = ref_dir / "cast" / f"{cid}.png"
        if is_reference_satisfied(plate):
            satisfied.append(cid)
        else:
            missing_or_corrupt.append(cid)

    # Check locations
    loc_dict = story_ctx.get("locations") or {}
    loc_items = list(loc_dict.values()) if isinstance(loc_dict, dict) else loc_dict
    for l in loc_items:
        cid = l.get("cid") if isinstance(l, dict) else str(l)
        plate = ref_dir / "locations" / f"{cid}.png"
        if is_reference_satisfied(plate):
            satisfied.append(cid)
        else:
            missing_or_corrupt.append(cid)

    # Check props
    prop_dict = story_ctx.get("props") or {}
    prop_items = list(prop_dict.values()) if isinstance(prop_dict, dict) else prop_dict
    for p in prop_items:
        cid = p.get("cid") if isinstance(p, dict) else str(p)
        plate = ref_dir / "props" / f"{cid}.png"
        if is_reference_satisfied(plate):
            satisfied.append(cid)
        else:
            missing_or_corrupt.append(cid)

    total = len(satisfied) + len(missing_or_corrupt)
    percent = round((len(satisfied) / total) * 100, 1) if total > 0 else 0.0

    return {
        "total_entities": total,
        "satisfied_count": len(satisfied),
        "missing_count": len(missing_or_corrupt),
        "satisfied_percent": percent,
        "satisfied_cids": satisfied,
        "missing_cids": missing_or_corrupt,
    }
