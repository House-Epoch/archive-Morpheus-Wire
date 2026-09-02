"""Canonical image-format normalization helpers."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from PIL import Image


PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def normalize_png_file(path: Path) -> bool:
    """Atomically rewrite an image as PNG when its bytes do not match its path.

    Returns ``True`` only when the file was rewritten. Invalid or unreadable
    images raise the Pillow/OSError exception so callers can reject or replace
    the provider output instead of publishing mislabeled bytes.
    """
    with path.open("rb") as handle:
        if handle.read(len(PNG_SIGNATURE)) == PNG_SIGNATURE:
            return False

    with Image.open(path) as image:
        image.load()
        has_alpha = image.mode in {"RGBA", "LA"} or "transparency" in image.info
        normalized = image.convert("RGBA" if has_alpha else "RGB")

    temp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            temp_path = Path(handle.name)
        normalized.save(temp_path, format="PNG", optimize=True)
        os.replace(temp_path, path)
        temp_path = None
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)
    return True
