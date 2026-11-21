"""Deterministic visible labels for generated reference plates."""
from __future__ import annotations

import os
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


def _label_font(size: int) -> ImageFont.ImageFont:
    names = (["arialbd.ttf", "segoeuib.ttf", "arial.ttf"] if os.name == "nt"
             else ["DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"])
    for name in names:
        try:
            return ImageFont.truetype(name, size=size)
        except OSError:
            continue
    return ImageFont.load_default()


def stamp_reference_label(path: Path | str, label: str) -> Path:
    """Stamp a crisp white name chip onto a finished image, reproducibly."""
    target = Path(path)
    text = " ".join(str(label or "").split())
    if not text:
        return target

    with Image.open(target) as source:
        image = source.convert("RGBA")
    draw = ImageDraw.Draw(image, "RGBA")
    width, height = image.size
    size = max(12, min(34, width // 24))
    font = _label_font(size)
    padding = max(6, size // 3)
    bbox = draw.textbbox((0, 0), text, font=font)
    text_w, text_h = bbox[2] - bbox[0], bbox[3] - bbox[1]
    max_w = max(1, width - 2 * padding)
    while text_w > max_w and size > 12:
        size -= 1
        font = _label_font(size)
        bbox = draw.textbbox((0, 0), text, font=font)
        text_w, text_h = bbox[2] - bbox[0], bbox[3] - bbox[1]
    box_w = min(width, text_w + 2 * padding)
    box_h = min(height, text_h + 2 * padding)
    left, top = width - box_w - padding // 2, padding // 2
    draw.rounded_rectangle((left, top, left + box_w, top + box_h), radius=max(2, padding // 2),
                           fill=(255, 255, 255, 232), outline=(28, 34, 42, 235), width=max(1, size // 16))
    draw.text((left + padding - bbox[0], top + padding - bbox[1]), text,
              font=font, fill=(16, 20, 26, 255))

    temporary = target.with_name(f".{target.stem}.tagging.tmp.png")
    image.convert("RGB").save(temporary, format="PNG", optimize=True)
    temporary.replace(target)
    return target
