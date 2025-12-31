"""
Morpheus Agent Execution Layer - Speed-optimized generation agents.

This module implements:
- Rubric system for scope/focus calculation
- Context cache for pre-computed data
- Output sanitization (removes glyphs/tags from user-facing output)
- Creative lenses for variance in generation
- Verbose debug logging
"""
import re
import time
import logging
from dataclasses import dataclass
from typing import Dict, List, Optional, Any
from enum import Enum

from .config import get_settings
from .context_engine import ContextEngine, ContextVectorArray, LENGTH_TIER_WEIGHTS

# ═══════════════════════════════════════════════════════════════════
# VERBOSE DEBUG LOGGING
# ═══════════════════════════════════════════════════════════════════
logger = logging.getLogger("morpheus.agents")

def debug_agent(msg: str, data: Any = None):
    """Log agent debug info."""
    if data:
        logger.debug(f"[AGENT] {msg}: {data}")
    else:
        logger.debug(f"[AGENT] {msg}")

def info_agent(msg: str, data: Any = None):
    """Log agent info."""
    if data:
        logger.info(f"[AGENT] {msg}: {data}")
    else:
        logger.info(f"[AGENT] {msg}")


# ═══════════════════════════════════════════════════════════════════
# CREATIVE LENSES (Three Lenses for Variance)
# ═══════════════════════════════════════════════════════════════════
class CreativeLens(Enum):
    """Three lenses for generating varied options."""
    EXPECTED = ("A", "Expected Path", 0.4, "structure")
    CHARACTER = ("B", "Character Lens", 0.6, "character")
    UNEXPECTED = ("C", "Unexpected Angle", 0.8, "surprise")

    def __init__(self, code: str, name: str, temperature: float, focus: str):
        self.code = code
        self.lens_name = name
        self.temperature = temperature
        self.focus = focus


# ═══════════════════════════════════════════════════════════════════
# RUBRIC SYSTEM
# ═══════════════════════════════════════════════════════════════════
@dataclass
class ScopeRubric:
    """Calculates scope (detail level) for operations."""

    TIER_BASE = {
        "short_form": 0.3,
        "short_story": 0.5,
        "medium_production": 0.7,
        "full_production": 0.85,
        "feature_length": 1.0
    }

    OPERATION_MODIFIERS = {
        "outline": 0.6,
        "scene_write": 1.0,
        "dialogue": 0.9,
        "description": 0.8,
        "action": 0.7
    }

    @classmethod
    def calculate(
        cls,
        length_tier: str,
        operation_type: str,
        story_position: float = 0.5,
        is_climax: bool = False
    ) -> float:
        """
        Returns scope score 0.1 (telescopic) to 1.0 (molecular).

        Higher scope = more detail in generation.
        """
        base = cls.TIER_BASE.get(length_tier, 0.7)
        modifier = cls.OPERATION_MODIFIERS.get(operation_type, 0.8)
        position_boost = 0.1 if story_position > 0.7 else 0
        climax_boost = 0.15 if is_climax else 0

        result = min(1.0, base * modifier + position_boost + climax_boost)

        debug_agent("Scope calculated", {
            "tier": length_tier,
            "operation": operation_type,
            "position": story_position,
            "is_climax": is_climax,
            "result": f"{result:.2f}"
        })

        return result


@dataclass
class FocusRubric:
    """Determines WHAT to include at each scope level."""

    FOCUS_LEVELS = {
        1.0: ("molecular", "Full voice, appearance, emotional state, sensory details"),
        0.7: ("focused", "Motivation, goal, scene purpose, key relationships"),
        0.5: ("standard", "Arc progression, key events, core conflict"),
        0.3: ("telescopic", "Core conflict only, minimal detail"),
        0.1: ("summary", "One-line summary level")
    }

    @classmethod
    def get_focus(cls, scope: float) -> tuple:
        """Get focus level and description for a scope value."""
        for threshold, (level, desc) in sorted(cls.FOCUS_LEVELS.items(), reverse=True):
            if scope >= threshold:
                return level, desc
        return "summary", "One-line summary level"


# ═══════════════════════════════════════════════════════════════════
# OUTPUT SANITIZATION
# ═══════════════════════════════════════════════════════════════════
class OutputSanitizer:
    """Strips all notation from user-facing output."""

    # Glyph patterns
    GLYPH_PATTERN = re.compile(r'[◉○◇□△▽●⇒→⇄⬡◈⚑①②③④⑤⑥✓✗◐◑◆■▲▼★☆]')

    # Canonical tag pattern [PREFIX_NAME]
    TAG_PATTERN = re.compile(r'\[([A-Z]+_[A-Z0-9_]+)\]')

    # Weight annotations like (0.85)
    WEIGHT_PATTERN = re.compile(r'\(\d+\.\d+\)')

    # CVA notation
    CVA_PATTERN = re.compile(r'CVA\{[^}]+\}')

    @classmethod
    def sanitize(cls, text: str, entity_names: Dict[str, str] = None) -> str:
        """
        Transform internal notation to clean prose.

        Example:
            "[CHAR_MEI] walked to [LOC_JADE_PAVILION]"
        Becomes:
            "Mei walked to the Jade Pavilion"
        """
        if not text:
            return text

        debug_agent("Sanitizing output", {"input_length": len(text)})

        # Remove glyphs
        text = cls.GLYPH_PATTERN.sub('', text)

        # Replace tags with names if provided
        if entity_names:
            for tag, name in entity_names.items():
                text = text.replace(tag, name)
        else:
            # Convert tags to readable names
            def tag_to_name(match):
                inner = match.group(1)
                parts = inner.split('_', 1)
                if len(parts) > 1:
                    return parts[1].replace('_', ' ').title()
                return inner
            text = cls.TAG_PATTERN.sub(tag_to_name, text)

        # Remove weights and CVA notation
        text = cls.WEIGHT_PATTERN.sub('', text)
        text = cls.CVA_PATTERN.sub('', text)

        # Clean up whitespace
        text = re.sub(r'\s+', ' ', text).strip()

        debug_agent("Sanitization complete", {"output_length": len(text)})
        return text


# ═══════════════════════════════════════════════════════════════════
# THE FOUR QUESTIONS (Creative Foundation)
# ═══════════════════════════════════════════════════════════════════
@dataclass
class FourQuestions:
    """The four questions every generation must answer."""
    want: str = ""      # What does the character WANT? (visceral, immediate)
    obstacle: str = ""  # What's STOPPING them? (obstacle that matters most)
    stakes: str = ""    # What's the WORST that could happen?
    surprise: str = ""  # What would be SURPRISING but INEVITABLE?

    def to_prompt(self) -> str:
        """Convert to prompt section."""
        return f"""FOUR QUESTIONS:
1. WANT: {self.want}
2. OBSTACLE: {self.obstacle}
3. STAKES: {self.stakes}
4. SURPRISE: {self.surprise}"""


# ═══════════════════════════════════════════════════════════════════
# GENERATION AGENT
# ═══════════════════════════════════════════════════════════════════
class GenerationAgent:
    """
    Main agent for story generation operations.

    Handles:
    - Outline generation
    - Scene writing
    - Act spinning
    - Verbose event generation
    """

    def __init__(self, story_id: str, length_tier: str = "medium_production"):
        self.story_id = story_id
        self.length_tier = length_tier
        self.context_engine = ContextEngine(story_id, length_tier)
        self.tier_config = LENGTH_TIER_WEIGHTS.get(length_tier, LENGTH_TIER_WEIGHTS["medium_production"])
        self._operation_start: float = 0

        info_agent("GenerationAgent initialized", {
            "story_id": story_id,
            "length_tier": length_tier
        })

    def build_outline_prompt(
        self,
        title: str,
        premise: str,
        genre: str = "General Fiction",
        world_config: Dict = None,
        lens: CreativeLens = CreativeLens.EXPECTED
    ) -> tuple[str, str]:
        """
        Build system and user prompts for outline generation.

        Returns: (system_prompt, user_prompt)
        """
        self._operation_start = time.time()

        num_acts = self.tier_config["acts"]
        scenes_per_act = self.tier_config["scenes_per_act"]

        info_agent("Building outline prompt", {
            "title": title,
            "genre": genre,
            "lens": lens.lens_name,
            "num_acts": num_acts,
            "scenes_per_act": scenes_per_act
        })

        # System prompt with creative guidance
        system_prompt = f"""You are a master storyteller and narrative architect.
You generate compelling story outlines with clear dramatic structure.

CREATIVE LENS: {lens.lens_name}
- Focus: {lens.focus}
- Temperature guidance: {"Play it safe, hit expectations" if lens == CreativeLens.EXPECTED else "Prioritize emotional truth" if lens == CreativeLens.CHARACTER else "Subvert one expectation meaningfully"}

THE FOUR QUESTIONS (answer these for each major character):
1. What does the character WANT? (visceral, immediate)
2. What's STOPPING them? (obstacle that matters most)
3. What's the WORST that could happen? (stakes)
4. What would be SURPRISING but INEVITABLE? (earned surprise)

Always respond with valid JSON only, no markdown or explanation."""

        # Build world context if available
        world_context = ""
        if world_config:
            world_context = f"\n\nWORLD CONTEXT:\n{self._format_world_config(world_config)}"

        user_prompt = f"""Create a {num_acts}-act story outline for:

TITLE: {title}
PREMISE: {premise}
GENRE: {genre}
LENGTH TIER: {self.length_tier} ({scenes_per_act} scenes per act)
{world_context}

Return a JSON array of acts. Each act must have:
- "act_number": integer (1-{num_acts})
- "title": string (compelling act title)
- "summary": string (2-3 sentence summary with clear dramatic purpose)
- "scenes": array of {scenes_per_act} scene objects with:
  - "scene_number": integer
  - "title": string
  - "summary": string (1-2 sentences)
  - "location": string (specific location name)
  - "characters": array of character names present
  - "purpose": string (what this scene accomplishes dramatically)
- "tensions": array of strings (key dramatic tensions in this act)
- "emotional_arc": string (the emotional journey of this act)
- "four_questions": object with "want", "obstacle", "stakes", "surprise" for the protagonist

Return ONLY the JSON array, no other text."""

        elapsed = (time.time() - self._operation_start) * 1000
        debug_agent("Prompt built", {
            "system_length": len(system_prompt),
            "user_length": len(user_prompt),
            "build_time_ms": f"{elapsed:.2f}"
        })

        return system_prompt, user_prompt

    def _format_world_config(self, world_config: Dict) -> str:
        """Format world config for prompt inclusion."""
        lines = []
        for key, value in world_config.items():
            if isinstance(value, dict):
                lines.append(f"{key}:")
                for k, v in value.items():
                    lines.append(f"  - {k}: {v}")
            elif isinstance(value, list):
                lines.append(f"{key}: {', '.join(str(v) for v in value[:5])}")
            else:
                lines.append(f"{key}: {value}")
        return "\n".join(lines[:20])  # Limit to 20 lines

    def build_scene_prompt(
        self,
        scene_data: Dict,
        context: str,
        previous_prose: Optional[str] = None,
        lens: CreativeLens = CreativeLens.EXPECTED
    ) -> tuple[str, str]:
        """
        Build system and user prompts for scene writing.

        Returns: (system_prompt, user_prompt)
        """
        self._operation_start = time.time()

        target_words = self.tier_config["target_words_per_scene"]
        desc_weight = self.tier_config["description_weight"]
        dialogue_weight = self.tier_config["dialogue_weight"]
        action_weight = self.tier_config["action_weight"]

        info_agent("Building scene prompt", {
            "scene_number": scene_data.get("scene_number"),
            "lens": lens.lens_name,
            "target_words": target_words
        })

        system_prompt = f"""You are a master prose writer creating immersive fiction.
Write vivid, emotionally resonant scenes with strong voice and sensory detail.

CREATIVE LENS: {lens.lens_name}
- Focus: {lens.focus}
- Approach: {"Clear, grounded prose with expected beats" if lens == CreativeLens.EXPECTED else "Deep character interiority and emotional truth" if lens == CreativeLens.CHARACTER else "Unexpected angles, subverted expectations"}

PROSE GUIDELINES:
- Target length: {target_words} words
- Balance: {int(desc_weight*100)}% description, {int(dialogue_weight*100)}% dialogue, {int(action_weight*100)}% action
- Show, don't tell emotions
- Use specific sensory details
- Maintain consistent POV
- Create momentum through conflict and tension

Write ONLY the prose. No headers, comments, or meta-text."""

        # Build context section
        context_section = f"\nCONTEXT:\n{context}" if context else ""

        # Build continuity section
        continuity = ""
        if previous_prose:
            last_para = previous_prose.strip().split('\n\n')[-1][:500]
            continuity = f"\n\nPREVIOUS SCENE ENDED:\n\"{last_para}...\"\n\nContinue naturally from this context."

        user_prompt = f"""Write the following scene:

SCENE {scene_data.get('scene_number', 1)}
Title: {scene_data.get('title', 'Untitled')}
Location: {scene_data.get('location_tag', 'Unknown')}
Time: {scene_data.get('time_of_day', 'Day')}
POV: {scene_data.get('pov_character', 'Third person limited')}

CHARACTERS PRESENT: {', '.join(scene_data.get('characters', ['Protagonist']))}

PURPOSE: {scene_data.get('purpose', 'Advance the plot')}

BEATS TO HIT:
{chr(10).join('- ' + beat for beat in scene_data.get('beats', ['Opening', 'Development', 'Resolution']))}

TARGET EMOTION: {scene_data.get('target_emotional_point', 'Tension')}
STAKES LEVEL: {scene_data.get('target_stakes', 0.5):.1f}/1.0
{context_section}
{continuity}

Write the complete scene prose ({target_words} words target)."""

        elapsed = (time.time() - self._operation_start) * 1000
        debug_agent("Scene prompt built", {
            "system_length": len(system_prompt),
            "user_length": len(user_prompt),
            "build_time_ms": f"{elapsed:.2f}"
        })

        return system_prompt, user_prompt

    def build_verbose_event_prompt(
        self,
        scene_data: Dict,
        entities: List[Dict],
        existing_events: List[Dict] = None
    ) -> tuple[str, str]:
        """
        Build prompts for generating verbose narrative events.

        Returns: (system_prompt, user_prompt)
        """
        self._operation_start = time.time()

        info_agent("Building verbose event prompt", {
            "scene_number": scene_data.get("scene_number"),
            "entity_count": len(entities)
        })

        system_prompt = """You are a narrative analyst creating detailed event breakdowns.
For each significant moment in a scene, create a "verbose event" that tracks:
- What happens (headline + summary)
- Emotional impact on characters
- Relationship changes
- Story consequences

Return a JSON array of events. Each event must have:
- "headline": short (3-5 word) event title
- "summary": 1-2 sentence description
- "beat_type": one of ["opening", "rising", "climax", "falling", "resolution"]
- "primary_entity": the main character affected
- "secondary_entities": array of other characters involved
- "emotional_valence": -1.0 (negative) to 1.0 (positive)
- "emotional_arousal": 0.0 (calm) to 1.0 (intense)
- "arc_significance": 0.0 (minor) to 1.0 (major turning point)
- "relationship_impacts": array of {"from", "to", "change"} objects

Return ONLY the JSON array, no other text."""

        entity_context = "\nENTITIES:\n"
        for entity in entities[:10]:
            entity_context += f"- {entity.get('name', entity.get('entity_id'))}: {entity.get('arc_type', 'unknown arc')}\n"

        existing_context = ""
        if existing_events:
            existing_context = "\n\nEXISTING EVENTS (don't duplicate):\n"
            for evt in existing_events[-5:]:
                existing_context += f"- {evt.get('headline', 'Event')}\n"

        user_prompt = f"""Analyze this scene and generate verbose events:

SCENE {scene_data.get('scene_number', 1)}
Location: {scene_data.get('location_tag', 'Unknown')}
Purpose: {scene_data.get('purpose', 'Unknown')}

SUMMARY:
{scene_data.get('summary', scene_data.get('prose', 'No content')[:500])}
{entity_context}
{existing_context}

Generate 3-6 verbose events that capture the key moments of this scene.
Return ONLY a JSON array."""

        elapsed = (time.time() - self._operation_start) * 1000
        debug_agent("Verbose event prompt built", {"build_time_ms": f"{elapsed:.2f}"})

        return system_prompt, user_prompt

    def build_conflict_resolution_prompt(
        self,
        conflict_data: Dict,
        scene_context: Dict,
        entities: List[Dict]
    ) -> tuple[str, str]:
        """
        Build prompts for resolving a narrative conflict.

        Returns: (system_prompt, user_prompt)
        """
        info_agent("Building conflict resolution prompt", {
            "conflict_type": conflict_data.get("type"),
            "severity": conflict_data.get("severity")
        })

        system_prompt = """You are a story editor helping resolve narrative conflicts.
Analyze conflicts (continuity errors, character inconsistencies, plot holes) and suggest fixes.

Return a JSON object with:
- "analysis": brief explanation of the conflict
- "resolution_type": one of ["minor_edit", "scene_revision", "character_adjustment", "plot_patch"]
- "suggested_fix": specific prose or plot changes to resolve the conflict
- "affected_scenes": array of scene numbers that might need updates
- "confidence": 0.0 to 1.0 confidence in the resolution

Return ONLY the JSON object, no other text."""

        entity_context = "\nENTITIES INVOLVED:\n"
        for entity in entities[:5]:
            entity_context += f"- {entity.get('name')}: {entity.get('current_emotional_point', 'neutral')}\n"

        user_prompt = f"""Resolve this narrative conflict:

CONFLICT TYPE: {conflict_data.get('type', 'unknown')}
SEVERITY: {conflict_data.get('severity', 'medium')}
DESCRIPTION: {conflict_data.get('description', 'Unspecified conflict')}

SCENE CONTEXT:
Scene {scene_context.get('scene_number')}: {scene_context.get('purpose', 'Unknown purpose')}
Location: {scene_context.get('location_tag', 'Unknown')}
{entity_context}

SPECIFIC ISSUE:
{conflict_data.get('details', 'No details provided')}

Provide a resolution that maintains story coherence and character consistency.
Return ONLY a JSON object."""

        return system_prompt, user_prompt

    def build_act_respin_prompt(
        self,
        act_data: Dict,
        story_context: Dict,
        user_guidance: Optional[str] = None,
        lens: CreativeLens = CreativeLens.EXPECTED
    ) -> tuple[str, str]:
        """
        Build prompts for respinning an act with new options.

        Returns: (system_prompt, user_prompt)
        """
        scenes_per_act = self.tier_config["scenes_per_act"]

        info_agent("Building act respin prompt", {
            "act_number": act_data.get("act_number"),
            "lens": lens.lens_name
        })

        system_prompt = f"""You are a master story architect generating alternative act structures.
Create a fresh take on this act while maintaining story continuity.

CREATIVE LENS: {lens.lens_name}
- Approach: {lens.focus}

THE FOUR QUESTIONS (keep these consistent):
1. What does the character WANT?
2. What's STOPPING them?
3. What are the STAKES?
4. What would be SURPRISING but INEVITABLE?

Return a JSON object with:
- "title": new act title
- "summary": 2-3 sentence summary
- "scenes": array of {scenes_per_act} scene objects with scene_number, title, summary, location, characters, purpose
- "tensions": array of key dramatic tensions
- "emotional_arc": the emotional journey
- "four_questions": object with want, obstacle, stakes, surprise
- "differentiation": what makes this version unique from the original

Return ONLY the JSON object, no other text."""

        user_prompt = f"""Generate an alternative version of this act:

ACT {act_data.get('act_number', 1)}: {act_data.get('title', 'Untitled')}

ORIGINAL SUMMARY:
{act_data.get('summary', 'No summary')}

STORY CONTEXT:
Title: {story_context.get('title', 'Untitled')}
Genre: {story_context.get('genre', 'General Fiction')}
Premise: {story_context.get('prompt', 'No premise')}

"""
        if user_guidance:
            user_prompt += f"""USER GUIDANCE:
{user_guidance}

"""
        user_prompt += f"""Generate a fresh take with {scenes_per_act} scenes that:
- Maintains consistency with the story premise
- Explores a different angle or emphasis
- Has clear dramatic purpose

Return ONLY a JSON object."""

        return system_prompt, user_prompt

