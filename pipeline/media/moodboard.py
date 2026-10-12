"""Morpheus Wire — Early Intake Moodboard Generator & Style Watermarking Engine.

Produces 9–12 style sample images exploring lighting, color harmony, and texture,
stitches them into a single contact grid, and stamps a prominent diagonal watermark:
'STYLE REFERENCE' (bold black lettering with white outline) across the entirety of the image.

This guarantees multimodal diffusion models (Seedance 2.5, GPT Image 2.5 Flare)
recognize the asset as stylistic conditioning rather than literal scene content.
"""

from __future__ import annotations

import logging
import math
import os
from pathlib import Path
from typing import Any, Callable, List, Optional, Sequence, Tuple

from PIL import Image, ImageDraw, ImageFont

LOGGER = logging.getLogger("morpheuswire.moodboard")

# Target dimensions for individual moodboard thumbnail cells
CELL_WIDTH = 480
CELL_HEIGHT = 270  # 16:9 ratio
GRID_COLUMNS = 3
DEFAULT_SAMPLE_COUNT = 9  # 3x3 grid (or 12 for 3x4)


def find_system_font(size: int = 48, bold: bool = True) -> ImageFont.ImageFont:
    """Find a bold, legible sans-serif font across Windows and POSIX."""
    candidates: List[str] = []
    if os.name == "nt":
        windir = os.environ.get("WINDIR", "C:\\Windows")
        candidates = [
            os.path.join(windir, "Fonts", "impact.ttf"),
            os.path.join(windir, "Fonts", "ariblk.ttf"),  # Arial Black
            os.path.join(windir, "Fonts", "arialbd.ttf"),  # Arial Bold
            os.path.join(windir, "Fonts", "segoeuib.ttf"),  # Segoe UI Bold
            os.path.join(windir, "Fonts", "arial.ttf"),
        ]
    else:
        candidates = [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
            "/System/Library/Fonts/Impact.ttf",
            "/System/Library/Fonts/HelveticaNeue.ttc",
        ]

    for p in candidates:
        if os.path.isfile(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                continue

    return ImageFont.load_default()


def stamp_style_reference_watermark(
    base_image: Image.Image,
    watermark_text: str = "STYLE REFERENCE",
    angle_degrees: float = -35.0,
    opacity: float = 0.82,
) -> Image.Image:
    """Stamp a large, slanted 'STYLE REFERENCE' watermark across base_image.

    Specifications:
    - Slanted diagonally across the entire image center.
    - Bold lettering in solid black with prominent white outline.
    - High contrast and opacity so vision/diffusion models immediately classify it as style input.
    """
    img = base_image.convert("RGBA")
    w, h = img.size

    # Choose font size dynamically based on image diagonal
    diagonal = math.hypot(w, h)
    font_size = max(36, int(diagonal / 14))
    font = find_system_font(font_size, bold=True)

    stroke_width = max(3, int(font_size / 12))

    # Measure text bounding box
    dummy_draw = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    bbox = dummy_draw.textbbox((0, 0), watermark_text, font=font, stroke_width=stroke_width)
    text_w = bbox[2] - bbox[0]
    text_h = bbox[3] - bbox[1]

    # Create a transparent strip with padding for rotation
    padding = stroke_width * 4
    strip_w = text_w + padding * 2
    strip_h = text_h + padding * 2
    text_strip = Image.new("RGBA", (strip_w, strip_h), (0, 0, 0, 0))
    strip_draw = ImageDraw.Draw(text_strip)

    # Colors: solid black fill with crisp white stroke
    fill_alpha = int(255 * opacity)
    fill_color = (10, 10, 10, fill_alpha)
    stroke_color = (255, 255, 255, fill_alpha)

    strip_draw.text(
        (padding - bbox[0], padding - bbox[1]),
        watermark_text,
        font=font,
        fill=fill_color,
        stroke_width=stroke_width,
        stroke_fill=stroke_color,
    )

    # Rotate the strip
    rotated_strip = text_strip.rotate(
        -angle_degrees,
        expand=True,
        resample=Image.Resampling.BICUBIC,
    )

    # Paste rotated watermark into the center of the base image
    rw, rh = rotated_strip.size
    pos_x = (w - rw) // 2
    pos_y = (h - rh) // 2

    watermark_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    watermark_layer.paste(rotated_strip, (pos_x, pos_y), rotated_strip)

    composed = Image.alpha_composite(img, watermark_layer)
    return composed.convert("RGB")


def stitch_moodboard_grid(
    images: Sequence[Image.Image],
    columns: int = GRID_COLUMNS,
    cell_size: Tuple[int, int] = (CELL_WIDTH, CELL_HEIGHT),
    watermark: bool = True,
) -> Image.Image:
    """Stitch a list of images into a uniform grid and apply the style watermark."""
    if not images:
        raise ValueError("Cannot create moodboard from empty image list")

    count = len(images)
    cols = max(1, columns)
    rows = math.ceil(count / cols)
    cell_w, cell_h = cell_size

    grid_w = cols * cell_w
    grid_h = rows * cell_h

    grid_img = Image.new("RGB", (grid_w, grid_h), color=(18, 18, 20))

    for idx, sample in enumerate(images):
        col = idx % cols
        row = idx // cols
        x = col * cell_w
        y = row * cell_h

        # Resize sample to fill cell with crop
        fitted = sample.convert("RGB")
        fitted = _fit_and_crop(fitted, cell_w, cell_h)
        grid_img.paste(fitted, (x, y))

    if watermark:
        grid_img = stamp_style_reference_watermark(grid_img)

    return grid_img


def _fit_and_crop(img: Image.Image, target_w: int, target_h: int) -> Image.Image:
    """Resize image to cover target box and crop center."""
    src_w, src_h = img.size
    scale = max(target_w / src_w, target_h / src_h)
    new_w = int(src_w * scale)
    new_h = int(src_h * scale)
    resized = img.resize((new_w, new_h), Image.Resampling.LANCZOS)

    left = (new_w - target_w) // 2
    top = (new_h - target_h) // 2
    return resized.crop((left, top, left + target_w, top + target_h))


def generate_and_save_moodboard(
    project_dir: Path,
    style_samples: Sequence[Image.Image],
    output_filename: str = "moodboard_grid.png",
    watermark: bool = True,
) -> Path:
    """Assemble samples, apply watermark, and save to <project_dir>/references/<output_filename>."""
    project_dir = Path(project_dir).resolve()
    ref_dir = project_dir / "references"
    ref_dir.mkdir(parents=True, exist_ok=True)

    grid_image = stitch_moodboard_grid(style_samples, watermark=watermark)
    out_path = ref_dir / output_filename
    grid_image.save(out_path, format="PNG", optimize=True)
    LOGGER.info("Saved watermarked moodboard grid: %s (%dx%d)", out_path, grid_image.width, grid_image.height)
    return out_path
