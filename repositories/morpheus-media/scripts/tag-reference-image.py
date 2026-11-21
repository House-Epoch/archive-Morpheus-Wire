#!/usr/bin/env python3
"""Deterministic top-right identity labels for approved reference images.

Usage: python scripts/tag-reference-image.py input.png output.png --label JULIE
Dependency: Pillow (python -m pip install Pillow). Output is always PNG.
This utility does not upload assets, mutate graph state or spend generation credits.
"""
import argparse
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont


def font_for(size, path=None):
    candidates = [path, "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                  "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf",
                  "C:/Windows/Fonts/arialbd.ttf"]
    for candidate in candidates:
        if candidate:
            try:
                return ImageFont.truetype(candidate, size)
            except OSError:
                continue
    raise RuntimeError("No usable bold TrueType font found; supply --font.")


def stamp(im, label, font_path=None):
    name = " ".join(label.split()).strip()
    if not name or len(name) > 100 or any(ord(c) < 32 for c in name):
        raise ValueError("Label must be printable, nonempty and at most 100 characters")
    src = im.convert("RGBA")
    width, height = src.size
    if width < 160 or height < 120:
        raise ValueError("Image too small for a legible identity tag")
    margin = max(8, round(min(width, height) * .018))
    pad_x = max(10, round(width * .017))
    pad_y = max(7, round(height * .011))
    limit = int(width * .72)
    draw = ImageDraw.Draw(src)
    size = max(12, round(height * .035))
    while size >= 12:
        font = font_for(size, font_path)
        bbox = draw.textbbox((0, 0), name, font=font, stroke_width=0)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        if tw + 2 * pad_x <= limit:
            break
        size -= 1
    if tw + 2 * pad_x > limit:
        raise ValueError("Label too wide for this image: shorten the display name")
    bw, bh = tw + 2 * pad_x, th + 2 * pad_y
    x1, y0 = width - margin, margin
    x0, y1 = x1 - bw, y0 + bh
    draw.rectangle((x0, y0, x1, y1), fill=(0, 0, 0, 255), outline=(0, 0, 0, 255), width=max(2, margin // 5))
    # Offset the glyph ink bounding box for accurate visual centering.
    draw.text((x0 + (bw - tw) / 2 - bbox[0], y0 + (bh - th) / 2 - bbox[1]),
              name, font=font, fill=(255, 255, 255, 255))
    return src


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--label", required=True)
    parser.add_argument("--font", default=None)
    args = parser.parse_args()
    if args.source.resolve() == args.output.resolve():
        parser.error("Output must differ from source; canonical images are immutable")
    with Image.open(args.source) as source:
        result = stamp(source, args.label, args.font)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    result.save(args.output, format="PNG")


if __name__ == "__main__":
    main()
