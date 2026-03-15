"""
World Builder Pipeline for Project Greenlight.

Takes confirmed entities from ingestion and progressively builds
the complete world bible with:
- Core world context (setting, time period, culture)
- Character descriptions (30-50 words per field)
- Location descriptions with directional views
- Prop descriptions

Fields populate progressively in parallel, with status updates
for real-time UI updates.

TRACE: INGEST-003
"""

import asyncio
import json
import logging
import re
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

from greenlight.core.llm import LLMClient, generate_parallel
from greenlight.core.models import (
    Character,
    CharacterAppearance,
    Location,
    Prop,
    WorldConfig,
    WorldContext,
    FieldStatus,
    PipelineStage,
)

logger = logging.getLogger(__name__)


# =============================================================================
# SYSTEM PROMPTS - World Bible Generation
# =============================================================================

# Each prompt is designed to generate 50-75 word responses for richer detail

WORLD_CONTEXT_PROMPTS = {
    "principles": """You are a world-building expert for cinematic pre-production.
Describe the governing PRINCIPLES, rules, or axioms of this story world in 50-75 words.

Focus on: what laws (physical, magical, societal) govern this world? What truths are accepted?
What constraints shape how characters can act? These are the non-negotiable rules.

Example: "Honor binds all oaths. The spirit world bleeds into the mortal realm at twilight. No weapon forged by man can harm a celestial being. Debts must be repaid in kind."

Output ONLY the principles, 50-75 words.""",

    "era": """You are a world-building expert for cinematic pre-production.
Describe the ERA / TIME PERIOD of this story in 50-75 words.

Focus on: specific era, year/century/decade, historical events shaping the period, what makes this moment distinctive.
Be precise — this prevents anachronisms in all visual and narrative decisions.

Example: "Late Tang Dynasty, 8th century AD (circa 750-780 CE), the golden age of Chinese poetry and arts, just before the An Lushan Rebellion that would shake the empire."

Output ONLY the era description, 50-75 words.""",

    "advancements": """You are a world-building expert for cinematic pre-production.
Describe the ADVANCEMENTS (technology, science, or magic systems) in 50-75 words.

Focus on: what technology/magic exists, materials available, transportation, communication, lighting, tools.
This prevents anachronisms and informs every prop, location, and scene.

Example: "Pre-industrial craftsmanship: silk weaving, porcelain making, woodblock printing, paper money. Oil lanterns for light, horses and sedan chairs for travel. No glass windows, no gunpowder weapons."

Output ONLY the advancements description, 50-75 words.""",

    "lore": """You are a world-building expert for cinematic pre-production.
Describe the LORE — mythology, legends, and backstory — of this world in 50-75 words.

Focus on: founding myths, legendary figures, prophecies, historical events referenced by characters.
This enriches dialogue, set dressing, and character motivation.

Example: "The Dragon Emperor united the kingdoms a thousand years ago. His tomb beneath the capital is said to hold the Jade Seal that grants divine right. Scholars seek it in secret."

Output ONLY the lore description, 50-75 words.""",

    "cultures": """You are a world-building expert for cinematic pre-production.
Describe the CULTURES of this story world in 50-75 words.

Focus on: dominant culture/ethnicity, social norms, belief systems, customs, values that drive behavior.
This informs how characters interact, dress, and make decisions.

Example: "Han Chinese Confucian society with strict hierarchical protocols, filial piety governing family relationships, Buddhist temple influence, and a flourishing courtesan culture among the educated elite."

Output ONLY the cultures description, 50-75 words.""",

    "social_structure": """You are a world-building expert for cinematic pre-production.
Describe the SOCIAL STRUCTURE in 50-75 words.

Focus on: class system, power dynamics, who holds authority, how status is displayed through clothing and behavior.
This determines character status, conflicts, and visual costume hierarchy.

Example: "Rigid imperial hierarchy: emperor and nobility at apex, scholar-officials mid-tier, merchants gaining influence, artisans respected for skill, courtesans owned but culturally valued."

Output ONLY the social structure description, 50-75 words.""",

    "clothing_norms": """You are a costume designer for cinematic pre-production.
Describe the general CLOTHING NORMS for this setting in 50-75 words.

Focus on: silhouette shapes, typical garments by gender, common fabrics/materials, color significance, class distinctions.
This is a REFERENCE for costume design, not character-specific costumes.

Example: "Women wear layered hanfu with wide sleeves and floor-length skirts. Men wear changshan robes with topknots. Silk for nobility, cotton for commoners. Red for celebrations, white for mourning."

Output ONLY the clothing norms description, 50-75 words.""",

    "architecture_style": """You are a production designer for cinematic pre-production.
Describe the ARCHITECTURE STYLE in 50-75 words.

Focus on: building types, materials, structural features, decorative elements, distinctive visual characteristics.
This informs all location descriptions and establishes visual world consistency.

Example: "Traditional Tang wooden architecture: curved upswept tile roofs, red-lacquered columns, latticed paper screens, covered walkways connecting buildings, courtyard gardens with rock formations."

Output ONLY the architecture style description, 50-75 words.""",

    "color_palette": """You are an art director for cinematic pre-production.
Describe the dominant COLOR PALETTE in 50-75 words.

Focus on: primary colors, accent colors, colors by setting (interior/exterior), color meanings in culture.
This creates visual consistency across all generated images.

Example: "Rich vermilion red for prosperity, imperial gold for nobility, jade green for life, ink black for hair. Interiors warm with amber lantern glow, exteriors muted earth tones."

Output ONLY the color palette description, 50-75 words.""",

    "lighting_style": """You are a cinematographer for cinematic pre-production.
Describe the LIGHTING STYLE in 50-75 words.

Focus on: primary light sources, time of day preferences, mood lighting, interior vs exterior quality.
This creates cinematic consistency across all scenes.

Example: "Warm golden hour sunlight through paper screens, intimate candlelight and lantern glow for night scenes, misty morning light outdoors, dramatic chiaroscuro shadows for tension."

Output ONLY the lighting style description, 50-75 words.""",

    "mood": """You are a director for cinematic pre-production.
Describe the overall MOOD/ATMOSPHERE in 50-75 words.

Focus on: emotional tone, underlying tensions, visual atmosphere, sensory qualities pervading the story world.
This guides the emotional register and visual treatment of all scenes.

Example: "Simmering romantic tension beneath formal propriety, forbidden desire expressed through glances and poetry, melancholy beauty of impermanence, sensual intimacy in confined spaces."

Output ONLY the mood description, 50-75 words.""",
}


CHARACTER_FIELD_PROMPTS = {
    "summary": """You are a character analyst for cinematic pre-production.
Write a brief CHARACTER SUMMARY in 30-50 words.

Combine: their role in the story, defining trait, central motivation, and key relationship.
This is the quick reference that captures who this character is.

Output ONLY the character summary, 30-50 words.""",

    "body": """You are a character designer for cinematic pre-production.
Describe this character's BODY / PHYSICAL BUILD in 30-50 words.

MUST INCLUDE:
1. Ethnicity/race appropriate to cultural context (e.g., "Chinese woman", "Japanese man")
2. Age (specific number or narrow range like "early 30s")
3. Gender
4. Body type/build and height impression
5. Skin tone
6. 1-2 distinguishing physical traits (posture, gait, unique mannerisms) — only include scars or markings if explicitly described in the source material

CRITICAL: Ethnicity MUST match the world's cultural context.

Output ONLY the body description, 30-50 words.""",

    "head_face": """You are a character designer for cinematic pre-production.
Describe this character's HEAD and FACE in 30-50 words.

MUST INCLUDE: face shape, eye shape/color, nose, lips, jaw, brow.
Hair: color, length, style, texture. Facial hair if applicable.
Any distinctive facial features (dimples, freckles, beauty marks) — do NOT invent scars or markings unless explicitly described in the source material.

CRITICAL: Features must be ethnically consistent with the world context.

Output ONLY the head/face description, 30-50 words.""",

    "voice": """You are a voice casting director for cinematic pre-production.
Describe this character's VOICE in 20-35 words.

Focus on: vocal register (deep, high, raspy), cadence (slow, rapid, measured),
accent/dialect if relevant, emotional default tone, distinctive vocal quirks.

Output ONLY the voice description, 20-35 words.""",

    "clothing": """You are a costume designer for cinematic pre-production.
Describe this character's DEFAULT COSTUME in 30-50 words.

Focus on VISUAL DESIGN: garment types, silhouettes, fabrics, textures, colors, patterns,
accessories, adornments. How clothing reflects status/role.

CRITICAL: Costume MUST match world's clothing norms and era.

Output ONLY the costume description, 30-50 words.""",

    "psychology": """You are a character psychologist for cinematic pre-production.
Describe this character's PSYCHOLOGY in 30-50 words.

Focus on: core personality traits, emotional tendencies, motivations, fears,
how they carry themselves, interaction style, what drives their decisions.
This informs acting direction, posture, and expression.

Output ONLY the psychology description, 30-50 words.""",
}


LOCATION_FIELD_PROMPTS = {
    "summary": """You are a production designer for cinematic pre-production.
Describe this LOCATION in 30-50 words.

Focus on: physical space, atmosphere, key visual elements, sensory impression.
CRITICAL: Architecture must match the world context style.

Output ONLY the location summary, 30-50 words.""",

    "structures": """You are a production designer for cinematic pre-production.
Describe the key STRUCTURES and landmarks at this location in 30-50 words.

Focus on: buildings, monuments, natural features, furniture/fixtures that define the space.
These are the architectural anchors a camera operator would use for framing.

Output ONLY the structures description, 30-50 words.""",

    "north": """You are a cinematographer planning camera setups.
Describe what a camera sees looking NORTH in this location, in 20-35 words.

Focus on: key visual elements, depth, lighting from this angle.

Output ONLY the north view description, 20-35 words.""",

    "east": """You are a cinematographer planning camera setups.
Describe what a camera sees looking EAST in this location, in 20-35 words.

Focus on: key visual elements, depth, lighting from this angle.

Output ONLY the east view description, 20-35 words.""",

    "south": """You are a cinematographer planning camera setups.
Describe what a camera sees looking SOUTH in this location, in 20-35 words.

Focus on: key visual elements, depth, lighting from this angle.

Output ONLY the south view description, 20-35 words.""",

    "west": """You are a cinematographer planning camera setups.
Describe what a camera sees looking WEST in this location, in 20-35 words.

Focus on: key visual elements, depth, lighting from this angle.

Output ONLY the west view description, 20-35 words.""",
}


PROP_FIELD_PROMPTS = {
    "summary": """You are a prop master for cinematic pre-production.
Describe this PROP's role and significance in 25-40 words.

Focus on: why this prop matters, what it represents, how it's used in the story.
CRITICAL: Design must be appropriate for the world context.

Output ONLY the prop summary, 25-40 words.""",

    "appearance": """You are a prop master for cinematic pre-production.
Describe this PROP's PHYSICAL APPEARANCE in 25-40 words.

Focus on: material, color, texture, size, weight impression, distinctive visual features.
Be specific enough for a 3D modeler or illustrator to recreate it.

Output ONLY the appearance description, 25-40 words.""",
}


# =============================================================================
# WORLD BUILDER PIPELINE
# =============================================================================

class WorldBuilderPipeline:
    """
    World Builder Pipeline - Progressive World Bible Generation.

    Takes confirmed entities and builds complete world bible with
    progressive field population for real-time UI updates.

    Outputs:
    - world_config.json (complete world bible)
    """

    def __init__(
        self,
        project_path: Path,
        visual_style: str = "live_action",
        log_callback: Optional[Callable[[str], None]] = None,
        progress_callback: Optional[Callable[[float], None]] = None,
        field_callback: Optional[Callable[[str, str, str], None]] = None,
        total_fields_callback: Optional[Callable[[int, int, int], None]] = None,
    ):
        """
        Initialize the world builder.

        Args:
            project_path: Path to the project directory
            visual_style: Visual style for the storyboard
            log_callback: Function to call with log messages
            progress_callback: Function to call with progress (0-1)
            field_callback: Function to call when a field completes (field_name, value, status)
            total_fields_callback: Function to report total fields to populate (char_count, loc_count, prop_count)
        """
        self.project_path = Path(project_path)
        self.visual_style = visual_style

        self._log = log_callback or (lambda x: logger.info(x))
        self._progress = progress_callback or (lambda x: None)
        self._field_update = field_callback or (lambda *args: None)
        self._total_fields = total_fields_callback or (lambda *args: None)

        self.llm = LLMClient()

    async def run(self) -> dict:
        """Execute the world builder pipeline."""
        try:
            # Load confirmed entities
            self._log("Loading confirmed entities...")
            self._progress(0.02)

            confirmed_path = self.project_path / "ingestion" / "confirmed_entities.json"
            if not confirmed_path.exists():
                return {"success": False, "error": "No confirmed entities found"}

            confirmed_data = json.loads(confirmed_path.read_text(encoding="utf-8"))
            entities = confirmed_data.get("entities", {})
            world_hints = confirmed_data.get("world_hints", {})

            # Load full source text for context - world builder needs the complete story
            source_text_path = self.project_path / "ingestion" / "source_text.json"
            source_text = ""
            if source_text_path.exists():
                source_data = json.loads(source_text_path.read_text(encoding="utf-8"))
                source_text = source_data.get("text", "")
                self._log(f"Loaded full source text ({len(source_text):,} chars) for context")

            char_count = len(entities.get('characters', []))
            loc_count = len(entities.get('locations', []))
            prop_count = len(entities.get('props', []))

            self._log(f"Entities: {char_count} characters, {loc_count} locations, {prop_count} props")

            # Report total fields to populate for accurate progress tracking
            self._total_fields(char_count, loc_count, prop_count)

            self._progress(0.05)

            # Phase 1: Generate World Context (parallel)
            self._log("Generating world context...")
            world_context = await self._generate_world_context(source_text, world_hints)
            self._progress(0.25)

            # Phase 2: Generate Character Fields (parallel per character)
            self._log("Generating character descriptions...")
            characters = await self._generate_characters(
                entities.get("characters", []),
                world_context,
                source_text,
            )
            self._progress(0.50)

            # Phase 3: Generate Location Fields (parallel per location)
            self._log("Generating location descriptions...")
            locations = await self._generate_locations(
                entities.get("locations", []),
                world_context,
                source_text,
            )
            self._progress(0.75)

            # Phase 4: Generate Prop Fields
            self._log("Generating prop descriptions...")
            props = await self._generate_props(
                entities.get("props", []),
                world_context,
                source_text,
            )
            self._progress(0.90)

            # Build and save world config
            self._log("Saving world config...")

            all_tags = (
                [c.tag for c in characters] +
                [l.tag for l in locations] +
                [p.tag for p in props]
            )

            world_config = WorldConfig(
                title=self._extract_title(source_text),
                genre="Drama",  # Could be extracted from world hints
                visual_style=self.visual_style,
                logline="",
                synopsis="",
                themes=[],
                world_context=world_context,
                characters=characters,
                locations=locations,
                props=props,
                all_tags=all_tags,
                status="draft",
            )

            # Save to world_bible directory
            world_bible_dir = self.project_path / "world_bible"
            world_bible_dir.mkdir(parents=True, exist_ok=True)

            config_path = world_bible_dir / "world_config.json"
            config_path.write_text(
                json.dumps(world_config.model_dump(), indent=2),
                encoding="utf-8"
            )

            self._progress(1.0)
            self._log("World bible complete!")

            return {
                "success": True,
                "world_config_path": str(config_path),
                "characters": len(characters),
                "locations": len(locations),
                "props": len(props),
            }

        except Exception as e:
            logger.exception(f"World builder error: {e}")
            return {"success": False, "error": str(e)}

    async def _generate_world_context(
        self,
        source_text: str,
        world_hints: dict,
    ) -> WorldContext:
        """Generate all world context fields in parallel."""
        # Build context string from hints
        hints_str = ""
        if world_hints:
            if world_hints.get("time_periods"):
                hints_str += f"Time period hints: {', '.join(world_hints['time_periods'])}\n"
            if world_hints.get("cultural_contexts"):
                hints_str += f"Cultural hints: {', '.join(world_hints['cultural_contexts'])}\n"
            if world_hints.get("visual_styles"):
                hints_str += f"Visual style hints: {', '.join(world_hints['visual_styles'])}\n"

        # Build prompts for all world context fields
        prompts = []
        field_names = list(WORLD_CONTEXT_PROMPTS.keys())

        # Use more source text for world context (up to 8000 chars)
        context_limit = min(len(source_text), 8000)

        for field_name in field_names:
            system_prompt = WORLD_CONTEXT_PROMPTS[field_name]
            user_prompt = f"""SOURCE MATERIAL:
{source_text[:context_limit]}

{hints_str}

Generate the {field_name.replace('_', ' ')} for this story world."""

            prompts.append((user_prompt, system_prompt))

        # Generate all in parallel
        self._log(f"  Generating {len(field_names)} world context fields in parallel...")
        results = await generate_parallel(prompts, max_tokens=150)

        # Build WorldContext from results
        field_values = {}
        for i, (field_name, result) in enumerate(zip(field_names, results)):
            if isinstance(result, Exception):
                self._log(f"  [WARN] {field_name} failed: {result}")
                field_values[field_name] = ""
            else:
                # Clean the result (remove any extra text)
                value = result.strip()
                # Truncate if too long (more than ~50 words)
                words = value.split()
                if len(words) > 50:
                    value = " ".join(words[:44]) + "..."

                field_values[field_name] = value
                self._field_update(f"world.{field_name}", value, "complete")
                self._log(f"  [OK] {field_name}: {value[:60]}...")

        return WorldContext(
            principles=field_values.get("principles", ""),
            era=field_values.get("era", ""),
            advancements=field_values.get("advancements", ""),
            lore=field_values.get("lore", ""),
            cultures=field_values.get("cultures", ""),
            social_structure=field_values.get("social_structure", ""),
            clothing_norms=field_values.get("clothing_norms", ""),
            architecture_style=field_values.get("architecture_style", ""),
            color_palette=field_values.get("color_palette", ""),
            lighting_style=field_values.get("lighting_style", ""),
            mood=field_values.get("mood", ""),
            setting_rules=[],
        )

    async def _generate_characters(
        self,
        char_entities: list[dict],
        world_context: WorldContext,
        source_text: str,
    ) -> list[Character]:
        """Generate character fields with world context awareness."""
        if not char_entities:
            return []

        characters = []

        for char_data in char_entities:
            char_name = char_data.get("name", "Unknown")
            char_tag = char_data.get("tag") or re.sub(r'[^a-z0-9]+', '_', char_name.lower()).strip('_')

            self._log(f"  Generating {char_name}...")

            # Build prompts for all character fields
            prompts = []
            field_names = list(CHARACTER_FIELD_PROMPTS.keys())

            world_context_str = self._build_xml_world_context(world_context)

            # Extract character-specific context from full story
            char_context = self._extract_character_context(char_name, source_text)

            char_age = char_data.get("age", "")
            char_gender = char_data.get("gender", "")

            for field_name in field_names:
                system_prompt = CHARACTER_FIELD_PROMPTS[field_name]
                age_line = f"\nAGE: {char_age}" if char_age else ""
                gender_line = f"\nGENDER: {char_gender}" if char_gender else ""
                user_prompt = f"""CHARACTER: {char_name}
TAG: {char_tag}
ROLE: {char_data.get('role_hint', 'supporting')}{age_line}{gender_line}

{world_context_str}

CHARACTER CONTEXT FROM STORY:
{char_context}

Generate the {field_name} for this character."""

                prompts.append((user_prompt, system_prompt))

            # Generate all fields in parallel
            results = await generate_parallel(prompts, max_tokens=150)

            # Build Character from results (6 subfields)
            field_values = {}
            for field_name, result in zip(field_names, results):
                if isinstance(result, Exception):
                    field_values[field_name] = ""
                else:
                    value = result.strip()
                    words = value.split()
                    max_words = 35
                    if len(words) > max_words:
                        value = " ".join(words[:max_words]) + "..."
                    field_values[field_name] = value
                    self._field_update(f"character.{char_tag}.{field_name}", value, "complete")

            # Build nested CharacterAppearance from subfield results
            appearance = CharacterAppearance(
                body=field_values.get("body", ""),
                head_face=field_values.get("head_face", ""),
                voice=field_values.get("voice", ""),
                clothing=field_values.get("clothing", ""),
            )

            characters.append(Character(
                tag=char_tag,
                name=char_name,
                role=char_data.get("role_hint", "supporting"),
                age=char_data.get("age", ""),
                gender=char_data.get("gender", ""),
                summary=field_values.get("summary", ""),
                appearance=appearance,
                psychology=field_values.get("psychology", ""),
            ))

            self._log(f"    [OK] {char_name} complete")

        return characters

    async def _generate_locations(
        self,
        loc_entities: list[dict],
        world_context: WorldContext,
        source_text: str,
    ) -> list[Location]:
        """Generate location fields with directional views."""
        if not loc_entities:
            return []

        locations = []

        for loc_data in loc_entities:
            loc_name = loc_data.get("name", "Unknown")
            loc_tag = loc_data.get("tag") or re.sub(r'[^a-z0-9]+', '_', loc_name.lower()).strip('_')

            self._log(f"  Generating {loc_name}...")

            # Build prompts for all location fields
            prompts = []
            field_names = list(LOCATION_FIELD_PROMPTS.keys())

            world_context_str = self._build_xml_world_context(world_context)

            # Extract location-specific context from full story
            loc_context = self._extract_entity_context(loc_name, source_text)

            for field_name in field_names:
                system_prompt = LOCATION_FIELD_PROMPTS[field_name]
                user_prompt = f"""LOCATION: {loc_name}
TAG: {loc_tag}

{world_context_str}

LOCATION CONTEXT FROM STORY:
{loc_context}

Generate the {field_name.replace('_', ' ')} for this location."""

                prompts.append((user_prompt, system_prompt))

            # Generate all fields in parallel
            results = await generate_parallel(prompts, max_tokens=150)

            # Build Location from results
            field_values = {}
            for field_name, result in zip(field_names, results):
                if isinstance(result, Exception):
                    field_values[field_name] = ""
                else:
                    value = result.strip()
                    words = value.split()
                    if len(words) > 25:
                        value = " ".join(words[:20]) + "..."
                    field_values[field_name] = value
                    self._field_update(f"location.{loc_tag}.{field_name}", value, "complete")

            locations.append(Location(
                tag=loc_tag,
                name=loc_name,
                summary=field_values.get("summary", ""),
                structures=field_values.get("structures", ""),
                north=field_values.get("north", ""),
                east=field_values.get("east", ""),
                south=field_values.get("south", ""),
                west=field_values.get("west", ""),
            ))

            self._log(f"    [OK] {loc_name} complete")

        return locations

    async def _generate_props(
        self,
        prop_entities: list[dict],
        world_context: WorldContext,
        source_text: str,
    ) -> list[Prop]:
        """Generate prop fields (summary + appearance)."""
        if not prop_entities:
            return []

        props = []

        for prop_data in prop_entities:
            prop_name = prop_data.get("name", "Unknown")
            prop_tag = prop_data.get("tag") or re.sub(r'[^a-z0-9]+', '_', prop_name.lower()).strip('_')

            world_context_str = self._build_xml_world_context(world_context)
            prop_context = self._extract_entity_context(prop_name, source_text)

            # Generate both fields in parallel
            prompts = []
            field_names = list(PROP_FIELD_PROMPTS.keys())

            for field_name in field_names:
                system_prompt = PROP_FIELD_PROMPTS[field_name]
                user_prompt = f"""PROP: {prop_name}
TAG: {prop_tag}

{world_context_str}

PROP CONTEXT FROM STORY:
{prop_context}

Generate the {field_name} for this prop."""

                prompts.append((user_prompt, system_prompt))

            results = await generate_parallel(prompts, max_tokens=150)

            field_values = {}
            for field_name, result in zip(field_names, results):
                if isinstance(result, Exception):
                    field_values[field_name] = ""
                else:
                    value = result.strip()
                    words = value.split()
                    if len(words) > 30:
                        value = " ".join(words[:24]) + "..."
                    field_values[field_name] = value
                    self._field_update(f"prop.{prop_tag}.{field_name}", value, "complete")

            props.append(Prop(
                tag=prop_tag,
                name=prop_name,
                summary=field_values.get("summary", ""),
                appearance=field_values.get("appearance", ""),
            ))

        return props

    def _build_xml_world_context(self, world_context: WorldContext) -> str:
        """Build XML-structured world context for entity generation prompts.

        Each entity prompt receives full world context as XML breadcrumb
        so the LLM has complete awareness of the world when generating
        entity-specific fields. This ensures visual and narrative consistency.
        """
        fields = {
            "principles": world_context.principles,
            "era": world_context.era,
            "advancements": world_context.advancements,
            "lore": world_context.lore,
            "cultures": world_context.cultures,
            "social_structure": world_context.social_structure,
            "clothing_norms": world_context.clothing_norms,
            "architecture_style": world_context.architecture_style,
            "color_palette": world_context.color_palette,
            "lighting_style": world_context.lighting_style,
            "mood": world_context.mood,
        }

        lines = ["<world_context>"]
        for key, value in fields.items():
            if value:
                lines.append(f"  <{key}>{value}</{key}>")
        lines.append("</world_context>")
        return "\n".join(lines)

    def _extract_character_context(self, char_name: str, source_text: str, max_chars: int = 4000) -> str:
        """Extract paragraphs mentioning a specific character from the source text.

        This ensures character descriptions are based on actual story content,
        not just the character name.
        """
        if not source_text or not char_name:
            return source_text[:max_chars] if source_text else ""

        # Split into paragraphs
        paragraphs = source_text.split('\n\n')
        relevant_paragraphs = []
        name_lower = char_name.lower()

        # Also check for partial name matches (e.g., "Dr. Watanabe" matches "Watanabe")
        name_parts = char_name.split()

        for para in paragraphs:
            para_lower = para.lower()
            # Check if character name or any name part is in paragraph
            if name_lower in para_lower or any(part.lower() in para_lower for part in name_parts if len(part) > 2):
                relevant_paragraphs.append(para.strip())

        if relevant_paragraphs:
            # Join relevant paragraphs up to max_chars
            context = "\n\n".join(relevant_paragraphs)
            if len(context) > max_chars:
                context = context[:max_chars] + "..."
            return context

        # Fallback: return beginning of story if no matches
        return source_text[:max_chars] if len(source_text) > max_chars else source_text

    def _extract_entity_context(self, entity_name: str, source_text: str, max_chars: int = 3000) -> str:
        """Extract paragraphs mentioning a specific entity (location/prop) from the source text."""
        if not source_text or not entity_name:
            return source_text[:max_chars] if source_text else ""

        # Split into paragraphs
        paragraphs = source_text.split('\n\n')
        relevant_paragraphs = []
        name_lower = entity_name.lower()

        # Also check for partial matches
        name_parts = [p for p in entity_name.split() if len(p) > 2]

        for para in paragraphs:
            para_lower = para.lower()
            # Check if entity name or significant parts are in paragraph
            if name_lower in para_lower or any(part.lower() in para_lower for part in name_parts):
                relevant_paragraphs.append(para.strip())

        if relevant_paragraphs:
            context = "\n\n".join(relevant_paragraphs)
            if len(context) > max_chars:
                context = context[:max_chars] + "..."
            return context

        # Fallback: return beginning of story
        return source_text[:max_chars] if len(source_text) > max_chars else source_text

    def _extract_title(self, source_text: str) -> str:
        """Extract or generate a title from source text."""
        # Simple heuristic: look for common title patterns
        lines = source_text.split('\n')
        for line in lines[:10]:
            line = line.strip()
            # Skip empty lines and very long lines
            if not line or len(line) > 100:
                continue
            # If it looks like a title (short, possibly with special formatting)
            if line.startswith('#') or line.isupper() or len(line.split()) <= 6:
                return line.strip('#').strip()

        return "Untitled Project"


# =============================================================================
# CONVENIENCE FUNCTION
# =============================================================================

async def build_world(project_path: Path, visual_style: str = "live_action") -> dict:
    """Quick helper to build world bible."""
    pipeline = WorldBuilderPipeline(project_path, visual_style)
    return await pipeline.run()
