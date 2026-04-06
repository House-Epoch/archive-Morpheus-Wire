#!/usr/bin/env python3
"""image_tagger.py — Stamp entity names onto generated images.

Adds a red strip at the top of the image with bold black text showing the
entity name. Follows the reference_labeler pattern from Project Greenlight.

Used by the pipeline to auto-tag cast composites (including state variants),
location primaries, and prop images after generation.

Can also be run standalone:
    python3 image_tagger.py --project-dir /path/to/project [--watch]
"""

import json
import os
import re
import sys
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

LABEL_HEIGHT_RATIO = 0.08  # 8% of image height
MIN_LABEL_HEIGHT = 50
MAX_LABEL_HEIGHT = 100
LABEL_BG_COLOR = (200, 30, 30)  # Red background
LABEL_TEXT_COLOR = (255, 255, 255)  # White text
SUPPORTED_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}

# Directories to tag (relative to project root)
TAGGED_DIRS = {
    "cast/composites": "cast",
    "locations/primary": "location",
    "props/generated": "prop",
    "assets/active/mood": "mood",
}


# ---------------------------------------------------------------------------
# Font loading (cross-platform)
# ---------------------------------------------------------------------------

def _get_font(size: int) -> ImageFont.FreeTypeFont:
    """Get a bold system font, trying common paths across platforms."""
    font_paths = [
        "C:/Windows/Fonts/arialbd.ttf",
        "C:/Windows/Fonts/arial.ttf",
        "C:/Windows/Fonts/segoeui.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
    ]
    for font_path in font_paths:
        try:
            return ImageFont.truetype(font_path, size)
        except (OSError, IOError):
            continue
    return ImageFont.load_default()


# ---------------------------------------------------------------------------
# Already-labeled detection
# ---------------------------------------------------------------------------

def _is_already_labeled(image_path: Path) -> bool:
    """Check if image already has a red strip at the top."""
    try:
        with Image.open(image_path) as img:
            if img.mode != "RGB":
                img = img.convert("RGB")
            width, height = img.size
            sample_y = min(20, height // 20)
            red_count = 0
            for i in range(5):
                x = int((i + 0.5) * width / 5)
                pixel = img.getpixel((x, sample_y))
                if pixel[0] > 150 and pixel[1] < 100 and pixel[2] < 100:
                    red_count += 1
            return red_count >= 3
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Core tagging function
# ---------------------------------------------------------------------------

def tag_image(image_path: Path, label: str, force: bool = False) -> bool:
    """Add a red label strip at the top of the image. Overwrites in place.

    Returns True if labeled, False if skipped or failed.
    """
    image_path = Path(image_path)
    if not image_path.exists():
        return False
    if image_path.suffix.lower() not in SUPPORTED_EXTENSIONS:
        return False
    if not force and _is_already_labeled(image_path):
        return False

    try:
        with Image.open(image_path) as img:
            if img.mode in ("RGBA", "P"):
                img = img.convert("RGB")
            elif img.mode != "RGB":
                img = img.convert("RGB")

            width, height = img.size

            # Calculate label strip height
            label_height = max(MIN_LABEL_HEIGHT, min(MAX_LABEL_HEIGHT, int(height * LABEL_HEIGHT_RATIO)))

            # Create new image with label strip on top
            new_height = height + label_height
            labeled_img = Image.new("RGB", (width, new_height), LABEL_BG_COLOR)
            labeled_img.paste(img, (0, label_height))

            # Draw label text
            draw = ImageDraw.Draw(labeled_img)
            display_text = f"[{label}]"

            # Start with a large font and scale down if needed
            font_size = label_height - 12
            font = _get_font(font_size)
            bbox = draw.textbbox((0, 0), display_text, font=font)
            text_width = bbox[2] - bbox[0]
            text_height = bbox[3] - bbox[1]

            while text_width > width - 20 and font_size > 14:
                font_size -= 2
                font = _get_font(font_size)
                bbox = draw.textbbox((0, 0), display_text, font=font)
                text_width = bbox[2] - bbox[0]
                text_height = bbox[3] - bbox[1]

            # Center text in the red strip
            x = (width - text_width) // 2
            y = (label_height - text_height) // 2

            draw.text((x, y), display_text, font=font, fill=LABEL_TEXT_COLOR)

            # Save
            save_format = "JPEG" if image_path.suffix.lower() in (".jpg", ".jpeg") else "PNG"
            if save_format == "JPEG":
                labeled_img.save(image_path, format=save_format, quality=95)
            else:
                labeled_img.save(image_path, format=save_format)

            print(f"[ImageTagger] Tagged: {image_path.name} [{label}]")
            return True

    except Exception as e:
        print(f"[ImageTagger] Failed to tag {image_path.name}: {e}", file=sys.stderr)
        return False


# ---------------------------------------------------------------------------
# Label resolution from filename and project data
# ---------------------------------------------------------------------------

def resolve_label(image_path: Path, entity_type: str, project_dir: Path) -> str:
    """Derive a human-readable label from the image filename and project profiles."""
    stem = image_path.stem

    if entity_type == "cast":
        # Check if this is a state variant: cast_001_drew_casual_ref -> "Drew (casual)"
        cast_id, variant_tag = _extract_cast_and_variant(stem)
        profile_path = project_dir / "cast" / f"{cast_id}.json"
        name = None
        if profile_path.exists():
            try:
                profile = json.loads(profile_path.read_text(encoding="utf-8"))
                name = profile.get("name")
            except Exception:
                pass
        if not name:
            name = _humanize_id(cast_id)
        if variant_tag:
            return f"{name} ({variant_tag.replace('_', ' ')})"
        return name

    elif entity_type == "location":
        loc_id = _extract_entity_id(stem, prefix="loc")
        profile_path = project_dir / "locations" / f"{loc_id}.json"
        if profile_path.exists():
            try:
                profile = json.loads(profile_path.read_text(encoding="utf-8"))
                return profile.get("name", _humanize_id(loc_id))
            except Exception:
                pass
        return _humanize_id(loc_id)

    elif entity_type == "prop":
        prop_id = _extract_entity_id(stem, prefix="prop")
        profile_path = project_dir / "props" / f"{prop_id}.json"
        if profile_path.exists():
            try:
                profile = json.loads(profile_path.read_text(encoding="utf-8"))
                return profile.get("name", _humanize_id(prop_id))
            except Exception:
                pass
        return _humanize_id(prop_id)

    elif entity_type == "mood":
        return f"Mood Board {stem}"

    return stem


def _extract_cast_and_variant(stem: str) -> tuple[str, str | None]:
    """Extract cast_id and optional variant tag from filename.

    'cast_001_drew_ref'          -> ('cast_001_drew', None)
    'cast_001_drew_casual_ref'   -> ('cast_001_drew', 'casual')
    'cast_001_drew_work_ref'     -> ('cast_001_drew', 'work')
    'cast_002_molly_home_evening_ref' -> ('cast_002_molly', 'home_evening')
    """
    # Remove _ref suffix
    clean = re.sub(r'_ref$', '', stem)

    # Try to match cast_NNN_name pattern
    match = re.match(r'^(cast_\d+_[a-z]+)(?:_(.+))?$', clean, re.IGNORECASE)
    if match:
        cast_id = match.group(1)
        variant = match.group(2)
        # Variant could be None (base) or a tag like 'casual', 'work', 'home_evening'
        return cast_id, variant

    return clean, None


def _extract_entity_id(stem: str, prefix: str) -> str:
    """Extract entity ID from filename stem. e.g., 'loc_001_kitchen_primary' -> 'loc_001_kitchen'."""
    clean = re.sub(r'_(ref|primary|generated|gen)$', '', stem)
    return clean


def _humanize_id(entity_id: str) -> str:
    """Convert 'cast_001_drew' -> 'Drew' or 'loc_001_snow_white_int' -> 'Snow White Int'."""
    parts = entity_id.split("_")
    name_parts = []
    for p in parts:
        if p in ("cast", "loc", "prop", "mood") or re.match(r'^\d+$', p):
            continue
        name_parts.append(p.capitalize())
    return " ".join(name_parts) if name_parts else entity_id


# ---------------------------------------------------------------------------
# Batch tag all existing images in a project
# ---------------------------------------------------------------------------

def tag_all_project_images(project_dir: Path, force: bool = False) -> int:
    """Tag all existing cast/location/prop/mood images. Returns count tagged."""
    project_dir = Path(project_dir)
    count = 0
    for rel_dir, entity_type in TAGGED_DIRS.items():
        dir_path = project_dir / rel_dir
        if not dir_path.exists():
            continue
        for img_path in sorted(dir_path.glob("*.png")) + sorted(dir_path.glob("*.jpg")):
            label = resolve_label(img_path, entity_type, project_dir)
            if tag_image(img_path, label, force=force):
                count += 1
    return count


# ---------------------------------------------------------------------------
# Watch mode
# ---------------------------------------------------------------------------

def watch_project(project_dir: Path) -> None:
    """Watch project directories and tag new images as they appear."""
    try:
        from watchdog.events import FileSystemEventHandler
        from watchdog.observers import Observer
    except ImportError:
        print("[ImageTagger] watchdog not installed, using polling fallback", file=sys.stderr)
        _poll_watch(project_dir)
        return

    class TagHandler(FileSystemEventHandler):
        def __init__(self, entity_type: str, proj_dir: Path):
            self.entity_type = entity_type
            self.proj_dir = proj_dir

        def on_created(self, event):
            if event.is_directory:
                return
            path = Path(event.src_path)
            if path.suffix.lower() not in (".png", ".jpg", ".jpeg"):
                return
            time.sleep(0.5)
            if path.exists() and path.stat().st_size > 0:
                label = resolve_label(path, self.entity_type, self.proj_dir)
                tag_image(path, label)

    observer = Observer()
    for rel_dir, entity_type in TAGGED_DIRS.items():
        dir_path = project_dir / rel_dir
        dir_path.mkdir(parents=True, exist_ok=True)
        handler = TagHandler(entity_type, project_dir)
        observer.schedule(handler, str(dir_path), recursive=False)
        print(f"[ImageTagger] Watching: {rel_dir}/")

    observer.daemon = True
    observer.start()
    print("[ImageTagger] Watcher running. Press Ctrl+C to stop.")

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        observer.stop()
    observer.join()


def _poll_watch(project_dir: Path) -> None:
    """Fallback polling watcher if watchdog is not available."""
    seen: set[str] = set()
    for rel_dir, _ in TAGGED_DIRS.items():
        dir_path = project_dir / rel_dir
        if dir_path.exists():
            for f in dir_path.iterdir():
                seen.add(str(f))

    print("[ImageTagger] Polling watcher running (5s interval).")
    while True:
        time.sleep(5)
        for rel_dir, entity_type in TAGGED_DIRS.items():
            dir_path = project_dir / rel_dir
            if not dir_path.exists():
                continue
            for f in dir_path.iterdir():
                key = str(f)
                if key not in seen and f.suffix.lower() in (".png", ".jpg", ".jpeg"):
                    seen.add(key)
                    if f.stat().st_size > 0:
                        label = resolve_label(f, entity_type, project_dir)
                        tag_image(f, label)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Tag project images with entity names.")
    parser.add_argument("--project-dir", required=True, help="Path to project directory")
    parser.add_argument("--watch", action="store_true", help="Watch for new images")
    parser.add_argument("--force", action="store_true", help="Re-tag already tagged images")
    parser.add_argument("--file", help="Tag a single file")
    parser.add_argument("--label", help="Label for --file mode")
    args = parser.parse_args()

    project_dir = Path(args.project_dir)

    if args.file:
        label = args.label or Path(args.file).stem
        tag_image(Path(args.file), label, force=args.force)
    elif args.watch:
        count = tag_all_project_images(project_dir, force=args.force)
        print(f"[ImageTagger] Tagged {count} existing images.")
        watch_project(project_dir)
    else:
        count = tag_all_project_images(project_dir, force=args.force)
        print(f"[ImageTagger] Tagged {count} images.")
