"""
References Pipeline - Generates single reference image per entity.

Simplified approach:
- One image per character (portrait)
- One image per location (establishing shot)
- One image per prop (product shot)

Reference images can be:
1. Auto-generated from entity description
2. Uploaded/replaced by user

Labels are overlaid on reference images with neon green text, thin stroke
outline, and subtle drop shadow. Compact, stylish, non-bold.

TRACE: REFERENCES-001
"""

import asyncio
import json
import logging
from pathlib import Path
from typing import Callable, Optional

from greenlight.core.image_gen import ImageGenerator, ImageRequest, ImageModel
from greenlight.core.models import PipelineStage

logger = logging.getLogger(__name__)


# =============================================================================
# REFERENCE IMAGE LABELING
# =============================================================================

def add_label_to_image(image_path: Path, label: str, position: str = "top") -> bool:
    """
    Overlay a compact stylish label on a reference image.
    Design: regular-weight font, tight spacing, neon green text on
    semi-transparent dark pill, thin stroke. Centered horizontally at top.

    Returns:
        True if successful, False otherwise
    """
    try:
        from PIL import Image, ImageDraw, ImageFont, ImageFilter

        image_path = Path(image_path)

        if not image_path.exists():
            logger.error(f"Image not found for labeling: {image_path}")
            return False

        logger.info(f"Adding label '{label}' to {image_path.name}")

        img = Image.open(image_path).convert("RGBA")
        img_width, img_height = img.size

        # Compact font: 6% of image height, then reduced by 30%
        target_font_size = max(20, int(img_height * 0.06 * 0.7))

        # Prefer regular-weight (not bold) fonts for a stylish, clean look
        font = None
        style_fonts = [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/TTF/DejaVuSans.ttf",
            "Arial.ttf", "arial.ttf",
            "DejaVuSans.ttf",
            "Helvetica.ttf",
            "C:/Windows/Fonts/arial.ttf",
        ]

        font_size = target_font_size
        max_text_width = int(img_width * 0.80)
        for font_name in style_fonts:
            try:
                font = ImageFont.truetype(font_name, font_size)
                logger.info(f"Label font loaded: {font_name} at {font_size}px")
                break
            except (OSError, IOError):
                continue

        if font is None:
            try:
                font = ImageFont.load_default(size=font_size)
                logger.warning(f"Using Pillow default font at {font_size}px (no system fonts found)")
            except TypeError:
                font = ImageFont.load_default()
                logger.warning("Using Pillow bitmap default font — labels will be tiny! Install fonts-dejavu-core.")

        # Shrink if needed to fit width
        temp_draw = ImageDraw.Draw(img)
        for _ in range(20):
            bbox = temp_draw.textbbox((0, 0), label, font=font)
            text_width = bbox[2] - bbox[0]
            if text_width <= max_text_width or font_size <= 14:
                break
            font_size = int(font_size * 0.9)
            for font_name in style_fonts:
                try:
                    font = ImageFont.truetype(font_name, font_size)
                    break
                except (OSError, IOError):
                    continue

        # Final text measurements using textbbox at origin
        bbox = temp_draw.textbbox((0, 0), label, font=font)
        text_width = bbox[2] - bbox[0]
        text_height = bbox[3] - bbox[1]
        # Offsets from origin to actual glyph start (for precise centering)
        text_offset_x = bbox[0]
        text_offset_y = bbox[1]

        # Pill padding
        pad_x = max(12, font_size // 3)
        pad_y = max(6, font_size // 5)

        # Pill dimensions
        pill_width = text_width + 2 * pad_x
        pill_height = text_height + 2 * pad_y

        # Position: horizontally centered at the top of the image
        margin_top = max(12, int(img_height * 0.02))
        pill_x = (img_width - pill_width) // 2
        pill_y = margin_top

        # Text position: centered within the pill
        text_x = pill_x + pad_x - text_offset_x
        text_y = pill_y + pad_y - text_offset_y

        # --- Background pill: semi-transparent dark rounded box ---
        bg_layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
        bg_draw = ImageDraw.Draw(bg_layer)
        bg_draw.rounded_rectangle(
            [pill_x, pill_y, pill_x + pill_width, pill_y + pill_height],
            radius=max(8, font_size // 3),
            fill=(0, 0, 0, 160),
        )
        img = Image.alpha_composite(img, bg_layer)

        # --- Layer 1: Subtle drop shadow ---
        shadow_layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
        shadow_draw = ImageDraw.Draw(shadow_layer)
        shadow_offset = max(1, font_size // 25)
        shadow_draw.text(
            (text_x + shadow_offset, text_y + shadow_offset),
            label, font=font, fill=(0, 0, 0, 100)
        )
        shadow_layer = shadow_layer.filter(ImageFilter.GaussianBlur(radius=max(1, font_size // 30)))

        # --- Layer 2: Thin stroke outline ---
        stroke_layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
        stroke_draw = ImageDraw.Draw(stroke_layer)
        stroke_width = max(1, font_size // 20)
        for dx in range(-stroke_width, stroke_width + 1):
            for dy in range(-stroke_width, stroke_width + 1):
                if dx * dx + dy * dy <= stroke_width * stroke_width:
                    stroke_draw.text(
                        (text_x + dx, text_y + dy),
                        label, font=font, fill=(0, 0, 0, 200)
                    )

        # --- Layer 3: Neon green text ---
        text_layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
        text_draw = ImageDraw.Draw(text_layer)
        neon_green = (57, 255, 20, 255)  # #39FF14
        text_draw.text((text_x, text_y), label, font=font, fill=neon_green)

        # Composite: base (with bg) → shadow → stroke → text
        img = Image.alpha_composite(img, shadow_layer)
        img = Image.alpha_composite(img, stroke_layer)
        img = Image.alpha_composite(img, text_layer)

        # Save as RGB (strip alpha for JPEG compat)
        img = img.convert("RGB")
        img.save(image_path)
        logger.info(f"Successfully labeled {image_path.name} with '{label}'")
        return True

    except Exception as e:
        logger.error(f"Failed to add label to {image_path}: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return False


def get_display_name_from_tag(tag: str) -> str:
    """
    Convert entity tag to display name.
    E.g., "CHAR_MEI" -> "MEI", "LOC_FLORIST_SHOP" -> "FLORIST SHOP"
    """
    # Remove prefix (CHAR_, LOC_, PROP_)
    for prefix in ["CHAR_", "LOC_", "PROP_"]:
        if tag.startswith(prefix):
            name = tag[len(prefix):]
            # Replace underscores with spaces
            return name.replace("_", " ")
    return tag


def label_existing_references(refs_dir: Path, world_config: dict) -> int:
    """
    Add labels to all existing reference images that don't have labels yet.

    Returns number of images labeled.
    """
    labeled = 0

    # Process all entity types
    for entity_type in ["characters", "locations", "props"]:
        for entity in world_config.get(entity_type, []):
            tag = entity.get("tag", "")
            name = entity.get("name", tag)
            ref_path = refs_dir / f"{tag}.png"

            if ref_path.exists():
                display_name = name.upper() if name else get_display_name_from_tag(tag)
                if add_label_to_image(ref_path, display_name):
                    labeled += 1
                    logger.info(f"Labeled: {ref_path.name}")

    return labeled


# =============================================================================
# MEDIA TYPE STYLE REINFORCEMENT TEMPLATES
# These provide style-specific guidance without referencing artists
# =============================================================================

MEDIA_TYPE_STYLES = {
    "live_action": "photorealistic, real person, natural skin, DSLR quality",
    "anime": "anime style, cel-shaded, vibrant colors, stylized proportions",
    "animation_2d": "2D animation, clean line art, painterly, warm colors",
    "animation_3d": "3D CGI render, stylized character design, global illumination",
    "cartoon": "cartoon style, bold outlines, flat colors, exaggerated features",
    "claymation": "claymation, clay texture, fingerprint marks, handcrafted feel",
    "mixed": "mixed media, hybrid visual style",
}

DEFAULT_MEDIA_STYLE = MEDIA_TYPE_STYLES["live_action"]


def get_media_style_prompt(visual_style: str) -> str:
    """Get the reinforcing style prompt for a media type."""
    return MEDIA_TYPE_STYLES.get(visual_style, DEFAULT_MEDIA_STYLE)


# =============================================================================
# REFERENCE PROMPT TEMPLATES - LIVE ACTION (Photorealistic)
# =============================================================================

CHARACTER_REF_PROMPT_LIVE_ACTION = """Portrait reference photo of {name}. Neutral pose, natural expression, standing relaxed facing camera. Clean even studio lighting, simple grey background.

Appearance: {appearance}

Wearing: {clothing}

{style_notes}

Photorealistic, real person, natural skin. Full body visible head to toe. No dramatic lighting, no cinematic effects, no text, no watermarks."""

# =============================================================================
# REFERENCE PROMPT TEMPLATES - STYLIZED (Animation/Anime/etc)
# =============================================================================

CHARACTER_REF_PROMPT_STYLIZED = """Character reference sheet of {name}. Front-facing full body, neutral standing pose, calm expression. Clean gradient background.

Appearance: {appearance}

Wearing: {clothing}

Visual Style: {media_style_prompt}
{style_notes}

Full body visible head to toe, consistent proportions, clean design, sharp details, no text labels."""

# =============================================================================
# LOCATION AND PROP TEMPLATES
# =============================================================================

LOCATION_REF_PROMPT = """Reference photo of {name}. Empty location, no people present. Wide angle showing the full space.

{description}

Visual Style: {media_style_prompt}
{style_notes}

Clean natural lighting, clear view of the environment, no people, no figures. Location reference only."""

PROP_REF_PROMPT = """Reference photo of {name}. Object centered on plain background, no people.

{description}

Visual Style: {media_style_prompt}
{style_notes}

Clean even lighting, sharp focus, object only. No hands, no people. Product reference."""


def get_character_prompt_template(visual_style: str) -> str:
    """Get the appropriate character prompt template based on visual style."""
    if visual_style == "live_action":
        return CHARACTER_REF_PROMPT_LIVE_ACTION
    else:
        return CHARACTER_REF_PROMPT_STYLIZED


class ReferencesPipeline:
    """
    Pipeline for generating single reference image per entity.

    Simplified from multi-angle sheets to single reference images
    that can be auto-generated or user-uploaded.
    """

    def __init__(
        self,
        project_path: Path,
        image_model: str = "p_image",
        entity_filter: Optional[list[str]] = None,  # Generate only specific tags
        log_callback: Optional[Callable[[str], None]] = None,
        stage_callback: Optional[Callable[[str, str, Optional[str]], None]] = None,
        progress_callback: Optional[Callable[[float], None]] = None,
    ):
        self.project_path = Path(project_path)
        self.image_model = self._parse_model(image_model)
        self.entity_filter = entity_filter  # If set, only generate these tags

        self._log = log_callback or (lambda x: logger.info(x))
        self._stage = stage_callback or (lambda *args: None)
        self._progress = progress_callback or (lambda x: None)

        self.generator = ImageGenerator(project_path=project_path)

    def _parse_model(self, model: str) -> ImageModel:
        """Parse model string to enum."""
        model_map = {
            "seedream": ImageModel.SEEDREAM,
            "flux_2_pro": ImageModel.FLUX_2_PRO,
            "p_image_edit": ImageModel.P_IMAGE_EDIT,
            "p_image": ImageModel.P_IMAGE,
            "z_image_turbo": ImageModel.Z_IMAGE_TURBO,
            "nano_banana": ImageModel.NANO_BANANA,
            "nano_banana_pro": ImageModel.NANO_BANANA_PRO,
            "grok_imagine": ImageModel.GROK_IMAGINE,
        }
        return model_map.get(model.lower(), ImageModel.Z_IMAGE_TURBO)

    async def run(self) -> dict:
        """Execute the references pipeline. All images generated in parallel."""
        try:
            # Stage 1: Load World Config
            self._stage("Load World Config", PipelineStage.RUNNING.value)
            self._progress(0.05)

            world_config_path = self.project_path / "world_bible" / "world_config.json"
            if not world_config_path.exists():
                return {"success": False, "error": "No world_config.json found. Run World Builder first."}

            world_config = json.loads(world_config_path.read_text(encoding="utf-8"))
            self._log("Loaded world config")

            characters = world_config.get("characters", [])
            locations = world_config.get("locations", [])
            props = world_config.get("props", [])

            # Filter if specific tags requested
            if self.entity_filter:
                characters = [c for c in characters if c.get("tag") in self.entity_filter]
                locations = [l for l in locations if l.get("tag") in self.entity_filter]
                props = [p for p in props if p.get("tag") in self.entity_filter]

            total_entities = len(characters) + len(locations) + len(props)
            if total_entities == 0:
                self._log("No entities to generate references for")
                return {"success": True, "generated": 0}

            self._log(f"Generating references in parallel: {len(characters)} characters, {len(locations)} locations, {len(props)} props")
            self._stage("Load World Config", PipelineStage.COMPLETE.value)

            # Create references directory
            refs_dir = self.project_path / "references"
            refs_dir.mkdir(parents=True, exist_ok=True)

            visual_style = world_config.get("visual_style", "live_action")
            style_notes = world_config.get("style_notes", "")
            media_style_prompt = get_media_style_prompt(visual_style)

            # Build tasks per type — characters first, then locations, then props
            # Each batch runs in parallel internally, but batches run sequentially
            # so characters populate first (user sees them immediately)
            def _build_char_tasks():
                tasks = []
                for char in characters:
                    tag = char.get("tag", "")
                    name = char.get("name", tag)
                    ref_path = refs_dir / f"{tag}.png"
                    if ref_path.exists():
                        continue
                    char_template = get_character_prompt_template(visual_style)
                    prompt = char_template.format(
                        name=name,
                        appearance=char.get("appearance", char.get("description", "")),
                        clothing=char.get("clothing", "period-appropriate attire"),
                        media_style_prompt=media_style_prompt,
                        style_notes=style_notes,
                    )
                    tasks.append({"name": name, "tag": tag, "prompt": prompt, "path": ref_path})
                return tasks

            def _build_loc_tasks():
                tasks = []
                for loc in locations:
                    tag = loc.get("tag", "")
                    name = loc.get("name", tag)
                    ref_path = refs_dir / f"{tag}.png"
                    if ref_path.exists():
                        continue
                    prompt = LOCATION_REF_PROMPT.format(
                        name=name,
                        description=loc.get("description", ""),
                        media_style_prompt=media_style_prompt,
                        style_notes=style_notes,
                    )
                    tasks.append({"name": name, "tag": tag, "prompt": prompt, "path": ref_path})
                return tasks

            def _build_prop_tasks():
                tasks = []
                for prop in props:
                    tag = prop.get("tag", "")
                    name = prop.get("name", tag)
                    ref_path = refs_dir / f"{tag}.png"
                    if ref_path.exists():
                        continue
                    prompt = PROP_REF_PROMPT.format(
                        name=name,
                        description=prop.get("description", ""),
                        media_style_prompt=media_style_prompt,
                        style_notes=style_notes,
                    )
                    tasks.append({"name": name, "tag": tag, "prompt": prompt, "path": ref_path})
                return tasks

            batches = [
                ("Character References", _build_char_tasks()),
                ("Location References", _build_loc_tasks()),
                ("Prop References", _build_prop_tasks()),
            ]
            all_tasks = sum(len(b[1]) for b in batches)
            skipped = total_entities - all_tasks

            if skipped:
                self._log(f"  Skipping {skipped} entities (already have images)")

            if all_tasks == 0:
                self._progress(1.0)
                return {"success": True, "generated": 0, "skipped": skipped, "failed": 0, "total_entities": total_entities}

            max_concurrent = 20
            sem = asyncio.Semaphore(max_concurrent)
            generated = 0
            failed = 0
            processed = 0
            lock = asyncio.Lock()

            async def _generate_one(task: dict):
                nonlocal generated, failed, processed
                async with sem:
                    self._log(f"  Generating {task['name']}...")
                    result = await self.generator.generate(ImageRequest(
                        prompt=task["prompt"],
                        model=self.image_model,
                        output_path=task["path"],
                        aspect_ratio="3:5",
                        prefix_type="none",
                    ))

                    async with lock:
                        if result.success:
                            add_label_to_image(task["path"], task["name"].upper())
                            generated += 1
                            self._log(f"  {task['name']} - done")
                        else:
                            failed += 1
                            self._log(f"  {task['name']} - failed: {result.error}")
                        processed += 1
                        self._progress(0.1 + (processed / all_tasks) * 0.85)

            # Run batches sequentially: characters → locations → props
            for batch_name, batch_tasks in batches:
                if not batch_tasks:
                    continue
                self._stage(batch_name, PipelineStage.RUNNING.value)
                await asyncio.gather(*[_generate_one(t) for t in batch_tasks])
                self._stage(batch_name, PipelineStage.COMPLETE.value)

            self._stage("Generating References", PipelineStage.COMPLETE.value)
            self._progress(1.0)

            return {
                "success": True,
                "generated": generated,
                "skipped": skipped,
                "failed": failed,
                "total_entities": total_entities,
            }

        except Exception as e:
            logger.exception(f"References pipeline error: {e}")
            return {"success": False, "error": str(e)}

    async def generate_single(self, entity_type: str, tag: str) -> dict:
        """
        Generate reference for a single entity.

        Useful for regenerating one entity's reference after editing.
        """
        world_config_path = self.project_path / "world_bible" / "world_config.json"
        if not world_config_path.exists():
            return {"success": False, "error": "No world_config.json found."}

        world_config = json.loads(world_config_path.read_text(encoding="utf-8"))
        visual_style = world_config.get("visual_style", "live_action")
        style_notes = world_config.get("style_notes", "")
        media_style_prompt = get_media_style_prompt(visual_style)

        refs_dir = self.project_path / "references"
        refs_dir.mkdir(parents=True, exist_ok=True)

        # Find entity
        entity = None
        entities = world_config.get(f"{entity_type}s", [])  # characters, locations, props
        for e in entities:
            if e.get("tag") == tag:
                entity = e
                break

        if not entity:
            return {"success": False, "error": f"Entity {tag} not found."}

        name = entity.get("name", tag)
        ref_path = refs_dir / f"{tag}.png"

        # Delete existing if present (force regenerate)
        if ref_path.exists():
            ref_path.unlink()

        # Build prompt based on type
        if entity_type == "character":
            char_template = get_character_prompt_template(visual_style)
            appearance = entity.get("appearance", entity.get("description", ""))

            prompt = char_template.format(
                name=name,
                appearance=appearance,
                clothing=entity.get("clothing", "period-appropriate attire"),
                media_style_prompt=media_style_prompt,
                style_notes=style_notes,
            )
            aspect = "3:5"
        elif entity_type == "location":
            prompt = LOCATION_REF_PROMPT.format(
                name=name,
                description=entity.get("description", ""),
                media_style_prompt=media_style_prompt,
                style_notes=style_notes,
            )
            aspect = "3:5"
        else:  # prop
            prompt = PROP_REF_PROMPT.format(
                name=name,
                description=entity.get("description", ""),
                media_style_prompt=media_style_prompt,
                style_notes=style_notes,
            )
            aspect = "3:5"

        result = await self.generator.generate(ImageRequest(
            prompt=prompt,
            model=self.image_model,
            output_path=ref_path,
            aspect_ratio=aspect,
            prefix_type="none",
        ))

        if result.success:
            # Add label to the generated image using entity name
            display_name = name.upper()
            add_label_to_image(ref_path, display_name)
            return {"success": True, "path": str(ref_path)}
        else:
            return {"success": False, "error": result.error}


# =============================================================================
# CONVENIENCE FUNCTION
# =============================================================================

async def generate_references(project_path: Path, entity_filter: list[str] = None) -> dict:
    """Quick helper to run references pipeline."""
    pipeline = ReferencesPipeline(project_path, entity_filter=entity_filter)
    return await pipeline.run()
