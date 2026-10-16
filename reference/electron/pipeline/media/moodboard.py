"""Morpheus Wire — Early Intake Moodboard Generator & Style Watermarking Engine.

Produces six independent style samples (Soul 2, else Z Image, text only): six different
scenes, each in the project's one media style, so later images get a broad reference
point for the look rather than any one scene. They are stitched into a single grid,
and the grid is stamped with a prominent diagonal watermark:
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
DEFAULT_SAMPLE_COUNT = 6  # 3x2 grid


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


# The skill: six Soul 2 samples, each a different scene in the same media style, stamped as one grid.
# The scenes are not the story's: they show how the style renders a range of places, people, light and
# materials. One scene comes from each kind, chosen per project (stable across retries).
SCENE_KINDS = (
    ("a wide exterior: a rain-slicked city street at dusk",
     "a wide exterior: a rocky coastline under gathering storm clouds",
     "a wide exterior: a fishing harbor with moored boats at golden hour",
     "a wide exterior: a snowy mountain village at blue hour"),
    ("an interior: a cluttered artisan workshop with tools on the walls",
     "an interior: a quiet kitchen in soft morning light",
     "an interior: a library aisle between tall wooden shelves",
     "an interior: a dim candlelit hall with stone columns"),
    ("people: a close portrait of an adult stranger lit by a window",
     "people: two adults talking at a cafe table, medium shot",
     "people: adults waiting on a crowded train platform",
     "people: an adult walking alone through a market, full figure"),
    ("nature: a sunlit forest clearing between tall trees",
     "nature: a still lake at dawn with mist on the water",
     "nature: a field of tall grass under a wide sky",
     "nature: an overgrown glass greenhouse full of plants"),
    ("night light: a neon-lit alley after rain",
     "night light: a busy night market under hanging lamps",
     "night light: a rooftop over a dense city skyline at night",
     "night light: a lone streetlamp on an empty road"),
    ("close detail: a still life of fruit, glassware and cloth on a wooden table",
     "close detail: weathered hands holding an old brass instrument",
     "close detail: worn leather, metal and fabric textures side by side",
     "close detail: a desk of paper, ink and small objects in raking light"),
)
SAMPLE_SUBJECTS = tuple(kind[0] for kind in SCENE_KINDS)  # the default set, when no project seed is given


def sample_subjects(seed: str) -> tuple[str, ...]:
    """Six different scenes, one of each kind, picked by the project's seed."""
    import random

    rng = random.Random(seed)
    return tuple(rng.choice(kind) for kind in SCENE_KINDS)


def sample_prompt(*, prefix: str, look: str, visual_style: str, subject: str) -> str:
    """One standalone frame of the media style; a style reference, never a scene from the story."""
    return (f"{prefix} {look} {visual_style} {subject}. One single standalone frame rendered fully in this "
            "media style: its palette, light, texture and rendering. Adults only when people appear. "
            "No panels, no borders, no text, no logos, no watermark.").replace("  ", " ").strip()


_DROPPED = (".png", ".jpg", ".jpeg", ".webp")


def render_moodboard(project_dir: Path, adapter: Any, *, style: str, look: str, premise: str,
                     notes: str = "", redo: bool = False, progress: Any = None, director: Any = None) -> dict[str, Any]:
    """The media-style moodboard skill. Kept once made unless asked again."""
    from pipeline.media.reference_plates import moodboard
    from pipeline.media.reference_determinism import is_reference_satisfied
    from pipeline.media_style import resolve_media_style_prefix
    from pipeline.directing import media_revision as revisions
    from pipeline.directing.director_runtime import LocalDirector

    root = Path(project_dir).resolve()
    target = moodboard(root)
    prefix = resolve_media_style_prefix(None, style)
    dropped = sorted(p for p in (root / "references" / "dropbox").glob("*")
                     if p.is_file() and p.suffix.lower() in _DROPPED)[:3]
    dropped_paths = [p.relative_to(root).as_posix() for p in dropped]
    visual_style = (director or LocalDirector(root)).describe_style(dropped_paths) if dropped else ""
    subjects = sample_subjects(revisions.digest([style, look, root.name]))
    revision = revisions.input_revision(root, plan={"style": style, "look": look, "samples": subjects},
                                        prompt=prefix + visual_style, references=dropped_paths,
                                        route={"model": "text2image_soul_v2", "fallback": "z_image"})
    if is_reference_satisfied(target) and not redo:
        if not revisions.is_current(target, revision):
            raise ValueError("The moodboard's style inputs changed or it has no revision receipt. "
                             "Review and explicitly redo it; the existing grid was preserved.")
        return {"made": [], "kept": [str(target.relative_to(root).as_posix())]}
    samples_dir = target.parent / "samples"
    samples: list[Path] = []
    for index, subject in enumerate(subjects, 1):
        if progress:
            progress(f"Style sample {index}/{len(subjects)}", int(90 * index / len(subjects)))
        destination = samples_dir / f"sample_{index:02d}.png"
        prompt = sample_prompt(prefix=prefix, look=look, visual_style=visual_style, subject=subject)
        sample_revision = revisions.digest([revision, index, prompt])
        if not redo and is_reference_satisfied(destination) and revisions.is_current(destination, sample_revision):
            samples.append(destination)
            continue
        samples.append(adapter.render_image(model="text2image_soul_v2", prompt=prompt, destination=destination,
                                            job_key=f"moodboard:{index}",
                                            extra_args=["--aspect_ratio", "16:9", "--quality", "2k"],
                                            fallback="z_image", fallback_args=["--aspect_ratio", "16:9"]))
        if not is_reference_satisfied(destination):
            raise ValueError(f"Style sample {index} is missing or corrupt; the grid was not accepted.")
        revisions.checkpoint(destination, sample_revision)
    # The creator's own references join the grid: they are the style to match.
    images = []
    for path in [*dropped, *samples]:
        with Image.open(path) as image:
            images.append(image.copy())
    grid = stitch_moodboard_grid(images, columns=3 if len(images) <= 9 else 4)
    target.parent.mkdir(parents=True, exist_ok=True)
    for output, fmt, options in ((target, "PNG", {"optimize": True}),
                                 (target.with_suffix(".pdf"), "PDF", {"resolution": 150})):
        temporary = output.with_name("." + output.name + ".tmp")
        grid.save(temporary, format=fmt, **options)
        temporary.replace(output)
    revisions.checkpoint(target, revision)
    return {"made": [target.relative_to(root).as_posix()], "kept": [], "samples": len(samples), "creator_references": len(dropped)}
