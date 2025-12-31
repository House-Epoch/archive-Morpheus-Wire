"""
Morpheus Context Engine (MCE) - Context-aware narrative orchestration.

This module implements the core context engine with:
- Context Vector Array (CVA) compilation
- Glyph notation processing
- Entity context management
- Verbose debug logging
"""
import logging
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any
from enum import Enum

from .config import get_settings
from .tags import EntityCategory, validate_tag, parse_tag, extract_tags_from_text
from .glyphs import FieldGlyph, TabGlyph, CATEGORY_TABS, ENTITY_SYMBOL_POOLS

# Build lookup dictionaries from enums
FIELD_GLYPHS = {fg.name.lower(): fg.glyph for fg in FieldGlyph}
PRIORITY_WEIGHTS = {fg.glyph: fg.weight for fg in FieldGlyph}
TAB_GLYPHS = {tg.number: tg.glyph for tg in TabGlyph}

# ═══════════════════════════════════════════════════════════════════
# VERBOSE DEBUG LOGGING
# ═══════════════════════════════════════════════════════════════════
logger = logging.getLogger("morpheus.context_engine")

def debug_context(msg: str, data: Any = None):
    """Log context engine debug info."""
    if data:
        logger.debug(f"[MCE] {msg}: {data}")
    else:
        logger.debug(f"[MCE] {msg}")

def info_context(msg: str, data: Any = None):
    """Log context engine info."""
    if data:
        logger.info(f"[MCE] {msg}: {data}")
    else:
        logger.info(f"[MCE] {msg}")


# ═══════════════════════════════════════════════════════════════════
# LENGTH TIER WEIGHTS (from execution guide)
# ═══════════════════════════════════════════════════════════════════
LENGTH_TIER_WEIGHTS = {
    "short_form": {
        "acts": 1, "scenes_per_act": 2, "beats_per_scene": 2,
        "description_weight": 0.2, "dialogue_weight": 0.6, "action_weight": 0.2,
        "character_depth": 0.3, "world_building": 0.1,
        "subplot_allowed": False, "max_characters": 3,
        "target_words_per_scene": 400, "context_scope": 0.3, "entity_arcs": False
    },
    "short_story": {
        "acts": 3, "scenes_per_act": 2, "beats_per_scene": 3,
        "description_weight": 0.3, "dialogue_weight": 0.5, "action_weight": 0.2,
        "character_depth": 0.5, "world_building": 0.3,
        "subplot_allowed": False, "max_characters": 5,
        "target_words_per_scene": 600, "context_scope": 0.5, "entity_arcs": True
    },
    "medium_production": {
        "acts": 3, "scenes_per_act": 4, "beats_per_scene": 4,
        "description_weight": 0.35, "dialogue_weight": 0.45, "action_weight": 0.2,
        "character_depth": 0.7, "world_building": 0.5,
        "subplot_allowed": True, "max_subplots": 1, "max_characters": 8,
        "target_words_per_scene": 800, "context_scope": 0.7,
        "entity_arcs": True, "relationship_lines": True
    },
    "full_production": {
        "acts": 3, "scenes_per_act": 8, "beats_per_scene": 5,
        "description_weight": 0.4, "dialogue_weight": 0.4, "action_weight": 0.2,
        "character_depth": 0.85, "world_building": 0.7,
        "subplot_allowed": True, "max_subplots": 2, "max_characters": 12,
        "target_words_per_scene": 1000, "context_scope": 0.85,
        "entity_arcs": True, "relationship_lines": True, "chronograph_enabled": True
    },
    "feature_length": {
        "acts": 3, "scenes_per_act": 15, "beats_per_scene": 6,
        "description_weight": 0.45, "dialogue_weight": 0.35, "action_weight": 0.2,
        "character_depth": 1.0, "world_building": 0.9,
        "subplot_allowed": True, "max_subplots": 4, "max_characters": 20,
        "target_words_per_scene": 1200, "context_scope": 1.0,
        "entity_arcs": True, "relationship_lines": True,
        "chronograph_enabled": True, "full_emotional_library": True
    }
}


@dataclass
class EntityContext:
    """Context for a single entity."""
    tag: str
    name: str
    priority: float = 0.5
    fields: Dict[str, str] = field(default_factory=dict)
    field_priorities: Dict[str, float] = field(default_factory=dict)
    compressed: str = ""

    def to_prompt_text(self) -> str:
        """Convert to prompt-ready text."""
        lines = [f"[{self.tag}] {self.name}"]
        for fname, fval in sorted(self.fields.items(),
                                   key=lambda x: self.field_priorities.get(x[0], 0.5),
                                   reverse=True):
            if self.field_priorities.get(fname, 0.5) >= 0.5:
                lines.append(f"  - {fname}: {fval}")
        return "\n".join(lines)


@dataclass
class RelationshipContext:
    """Context for a relationship between entities."""
    entity_a: str
    entity_b: str
    relationship_type: str
    valence: float = 0.0
    intensity: float = 0.5
    power_balance: float = 0.0
    description: str = ""


@dataclass
class ContextVectorArray:
    """Compiled context for a scene or generation - the CVA."""
    entities: Dict[str, EntityContext] = field(default_factory=dict)
    relationships: List[RelationshipContext] = field(default_factory=list)
    location_context: str = ""
    time_context: str = ""
    pov_character: str = ""
    target_emotional_point: Optional[str] = None
    target_stakes: float = 0.5
    rolling_context: List[str] = field(default_factory=list)
    total_tokens: int = 4000
    allocation: Dict[str, int] = field(default_factory=dict)

    # Debug tracking
    build_time_ms: float = 0.0
    entity_count: int = 0
    relationship_count: int = 0


class ContextEngine:
    """
    Morpheus Context Engine (MCE) - Compiles context for LLM generation.

    Responsibilities:
    - Build Context Vector Arrays (CVA) for scenes
    - Manage entity context with priority weighting
    - Track relationships and emotional states
    - Provide verbose debugging for all operations
    """

    def __init__(self, story_id: str, length_tier: str = "medium_production"):
        self.story_id = story_id
        self.length_tier = length_tier
        self.tier_config = LENGTH_TIER_WEIGHTS.get(length_tier, LENGTH_TIER_WEIGHTS["medium_production"])
        self._cache: Dict[str, Any] = {}
        self._build_start_time: float = 0

        info_context(f"ContextEngine initialized", {
            "story_id": story_id,
            "length_tier": length_tier,
            "context_scope": self.tier_config["context_scope"],
            "max_characters": self.tier_config["max_characters"]
        })

    def build_cva(
        self,
        entities: List[Dict],
        relationships: List[Dict] = None,
        location: str = "",
        time_of_day: str = "",
        pov_character: str = "",
        previous_scenes: List[Dict] = None,
        target_emotional_point: str = None,
        target_stakes: float = 0.5
    ) -> ContextVectorArray:
        """
        Build a Context Vector Array for generation.

        This is the core method that compiles all context into a structured
        format ready for LLM prompting.
        """
        self._build_start_time = time.time()
        debug_context("Building CVA", {
            "entity_count": len(entities),
            "relationship_count": len(relationships) if relationships else 0,
            "location": location,
            "pov": pov_character
        })

        cva = ContextVectorArray()
        cva.location_context = location
        cva.time_context = time_of_day
        cva.pov_character = pov_character
        cva.target_emotional_point = target_emotional_point
        cva.target_stakes = target_stakes

        # Process entities with priority weighting
        for entity_data in entities:
            entity_ctx = self._process_entity(entity_data)
            if entity_ctx:
                cva.entities[entity_ctx.tag] = entity_ctx
                debug_context(f"Added entity to CVA", {
                    "tag": entity_ctx.tag,
                    "priority": entity_ctx.priority
                })

        # Process relationships
        if relationships:
            for rel_data in relationships:
                rel_ctx = self._process_relationship(rel_data)
                if rel_ctx:
                    cva.relationships.append(rel_ctx)

        # Build rolling context from previous scenes
        if previous_scenes:
            cva.rolling_context = self._build_rolling_context(previous_scenes)

        # Calculate token allocation
        cva.allocation = self._calculate_token_allocation(cva)
        cva.entity_count = len(cva.entities)
        cva.relationship_count = len(cva.relationships)
        cva.build_time_ms = (time.time() - self._build_start_time) * 1000

        info_context("CVA build complete", {
            "entities": cva.entity_count,
            "relationships": cva.relationship_count,
            "build_time_ms": f"{cva.build_time_ms:.2f}",
            "token_allocation": cva.allocation
        })

        return cva

    def _process_entity(self, entity_data: Dict) -> Optional[EntityContext]:
        """Process raw entity data into EntityContext."""
        tag = entity_data.get("entity_id") or entity_data.get("tag")
        if not tag:
            return None

        # Calculate priority based on entity type and role
        priority = self._calculate_entity_priority(entity_data)

        ctx = EntityContext(
            tag=tag,
            name=entity_data.get("name", tag),
            priority=priority,
            fields={},
            field_priorities={}
        )

        # Extract relevant fields based on tier config
        if "arc_type" in entity_data:
            ctx.fields["arc"] = entity_data["arc_type"]
            ctx.field_priorities["arc"] = 0.8

        if "current_emotional_point" in entity_data:
            ctx.fields["emotional_state"] = entity_data["current_emotional_point"]
            ctx.field_priorities["emotional_state"] = 0.9

        if "current_stakes" in entity_data:
            ctx.fields["stakes"] = str(entity_data["current_stakes"])
            ctx.field_priorities["stakes"] = 0.7

        return ctx

    def _process_relationship(self, rel_data: Dict) -> Optional[RelationshipContext]:
        """Process raw relationship data into RelationshipContext."""
        return RelationshipContext(
            entity_a=rel_data.get("entity_a_id", ""),
            entity_b=rel_data.get("entity_b_id", ""),
            relationship_type=rel_data.get("relationship_type", "unknown"),
            valence=rel_data.get("current_valence", 0.0),
            intensity=rel_data.get("current_intensity", 0.5),
            power_balance=rel_data.get("current_power_balance", 0.0)
        )

    def _calculate_entity_priority(self, entity_data: Dict) -> float:
        """Calculate priority weight for an entity."""
        priority = 0.5

        # POV characters get highest priority
        if entity_data.get("is_pov"):
            priority = 1.0
        # Main characters get high priority
        elif entity_data.get("entity_type") == "character":
            priority = 0.8
        # Locations in current scene
        elif entity_data.get("entity_type") == "location":
            priority = 0.7

        return priority

    def _build_rolling_context(self, previous_scenes: List[Dict]) -> List[str]:
        """Build rolling context from previous scenes."""
        context_items = []
        decay_factor = 0.85

        for i, scene in enumerate(reversed(previous_scenes[-5:])):
            weight = decay_factor ** i
            if weight >= 0.4:
                summary = scene.get("summary") or scene.get("purpose", "")
                if summary:
                    context_items.append(f"[{weight:.2f}] {summary}")

        debug_context("Built rolling context", {"items": len(context_items)})
        return context_items

    def _calculate_token_allocation(self, cva: ContextVectorArray) -> Dict[str, int]:
        """Calculate token budget allocation."""
        total = cva.total_tokens
        scope = self.tier_config["context_scope"]

        allocation = {
            "entities": int(total * 0.3 * scope),
            "relationships": int(total * 0.1 * scope),
            "rolling_context": int(total * 0.15 * scope),
            "scene_context": int(total * 0.1),
            "generation": int(total * 0.35)
        }

        return allocation

    def to_prompt_context(self, cva: ContextVectorArray) -> str:
        """Convert CVA to prompt-ready context string."""
        sections = []

        # Scene context
        if cva.location_context or cva.time_context:
            sections.append(f"SCENE: {cva.location_context} | {cva.time_context}")

        if cva.pov_character:
            sections.append(f"POV: {cva.pov_character}")

        # Entities (sorted by priority)
        if cva.entities:
            sections.append("\nCHARACTERS & ENTITIES:")
            sorted_entities = sorted(
                cva.entities.values(),
                key=lambda e: e.priority,
                reverse=True
            )
            for entity in sorted_entities[:self.tier_config["max_characters"]]:
                sections.append(entity.to_prompt_text())

        # Relationships
        if cva.relationships:
            sections.append("\nRELATIONSHIPS:")
            for rel in cva.relationships:
                sections.append(
                    f"  {rel.entity_a} ⇄ {rel.entity_b}: {rel.relationship_type} "
                    f"(valence: {rel.valence:.1f}, intensity: {rel.intensity:.1f})"
                )

        # Rolling context
        if cva.rolling_context:
            sections.append("\nPREVIOUS CONTEXT:")
            for item in cva.rolling_context:
                sections.append(f"  {item}")

        # Emotional target
        if cva.target_emotional_point:
            sections.append(f"\nTARGET EMOTION: {cva.target_emotional_point}")
            sections.append(f"STAKES LEVEL: {cva.target_stakes:.1f}")

        result = "\n".join(sections)
        debug_context("Generated prompt context", {"length": len(result)})
        return result

