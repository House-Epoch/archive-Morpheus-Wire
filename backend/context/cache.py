"""
Context Cache - Pre-computed context for speed optimization.

Built once per story, updated on changes.
Target: < 500ms to build entire cache.

Features:
- Entity summaries
- Tension matrix
- Voice signatures
- Relationship states
- Cache invalidation on updates
"""

import asyncio
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional

logger = logging.getLogger("morpheus.context.cache")


@dataclass
class CacheEntry:
    """A single cache entry with metadata."""

    key: str
    value: Any
    created_at: datetime = field(default_factory=datetime.now)
    expires_at: Optional[datetime] = None
    version: int = 1

    @property
    def is_expired(self) -> bool:
        if self.expires_at is None:
            return False
        return datetime.now() > self.expires_at


@dataclass
class TensionPair:
    """Tension between two entities."""

    entity_a: str
    entity_b: str
    tension_level: float
    tension_type: str
    description: str


class ContextCache:
    """
    Pre-computed context for speed optimization.

    Stores:
    - Entity summaries: Pre-compressed entity context
    - Tension matrix: Character tension scores
    - Voice signatures: Speech pattern summaries
    - Relationship states: Current relationship metrics
    """

    def __init__(self, story_id: str):
        self.story_id = story_id
        self.entity_summaries: Dict[str, str] = {}
        self.tension_matrix: Dict[str, Dict[str, float]] = {}
        self.voice_signatures: Dict[str, str] = {}
        self.relationship_states: Dict[str, Dict] = {}
        self.entity_states: Dict[str, Dict] = {}

        self.built_at: Optional[datetime] = None
        self.build_time_ms: float = 0.0
        self._version: int = 0

    @property
    def is_built(self) -> bool:
        return self.built_at is not None

    @property
    def version(self) -> int:
        return self._version

    async def build(
        self,
        entities: List[Dict],
        relationships: List[Dict] = None,
        recent_scenes: List[Dict] = None,
    ) -> None:
        """
        Build cache from story data.

        Target: < 500ms
        """
        start = time.time()
        logger.info(f"[Cache] Building cache for story {self.story_id}")

        # Clear existing cache
        self._clear()

        # Process entities
        for entity in entities:
            tag = entity.get("entity_id") or entity.get("tag")
            if not tag:
                continue

            # Build summary
            self.entity_summaries[tag] = self._build_entity_summary(entity)

            # Extract voice signature
            self.voice_signatures[tag] = self._extract_voice_signature(entity)

            # Store current state
            self.entity_states[tag] = {
                "emotional_point": entity.get("current_emotional_point"),
                "stakes": entity.get("current_stakes", 0.5),
                "arc_position": entity.get("current_arc_position", 0.0),
                "location": entity.get("current_location"),
            }

        # Build tension matrix from relationships
        if relationships:
            self._build_tension_matrix(relationships)

        # Process relationship states
        if relationships:
            for rel in relationships:
                rel_key = f"{rel.get('entity_a_id')}::{rel.get('entity_b_id')}"
                self.relationship_states[rel_key] = {
                    "type": rel.get("relationship_type"),
                    "valence": rel.get("current_valence", 0.0),
                    "intensity": rel.get("current_intensity", 0.5),
                    "power_balance": rel.get("current_power_balance", 0.0),
                }

        self.build_time_ms = (time.time() - start) * 1000
        self.built_at = datetime.now()
        self._version += 1

        logger.info(f"[Cache] Built in {self.build_time_ms:.0f}ms - "
                   f"{len(self.entity_summaries)} entities, "
                   f"{len(self.relationship_states)} relationships")

    def _clear(self) -> None:
        """Clear all cached data."""
        self.entity_summaries.clear()
        self.tension_matrix.clear()
        self.voice_signatures.clear()
        self.relationship_states.clear()
        self.entity_states.clear()

    def _build_entity_summary(self, entity: Dict) -> str:
        """Build compressed entity summary."""
        parts = []

        name = entity.get("name", entity.get("entity_id", "Unknown"))
        parts.append(name)

        if entity.get("arc_type"):
            parts.append(f"({entity['arc_type']})")

        if entity.get("core_tension"):
            parts.append(f"[{entity['core_tension']}]")

        # Add key traits if available
        traits = entity.get("traits", [])
        if traits:
            parts.append(f"Traits: {', '.join(traits[:3])}")

        return " ".join(parts)

    def _extract_voice_signature(self, entity: Dict) -> str:
        """Extract voice signature from entity data."""
        if entity.get("voice_signature"):
            return entity["voice_signature"]

        # Build from speech patterns if available
        speech = entity.get("speech_patterns", {})
        if speech:
            parts = []
            if speech.get("vocabulary"):
                parts.append(f"vocab: {speech['vocabulary']}")
            if speech.get("sentence_length"):
                parts.append(f"length: {speech['sentence_length']}")
            if speech.get("formality"):
                parts.append(f"formality: {speech['formality']}")
            return "; ".join(parts)

        return ""

    def _build_tension_matrix(self, relationships: List[Dict]) -> None:
        """Build tension matrix from relationships."""
        for rel in relationships:
            entity_a = rel.get("entity_a_id", "")
            entity_b = rel.get("entity_b_id", "")

            if not entity_a or not entity_b:
                continue

            # Calculate tension from relationship metrics
            valence = rel.get("current_valence", 0.0)
            intensity = rel.get("current_intensity", 0.5)

            # Tension is higher when intensity is high but valence is negative
            tension = intensity * (1 - (valence + 1) / 2)

            # Store bidirectionally
            if entity_a not in self.tension_matrix:
                self.tension_matrix[entity_a] = {}
            if entity_b not in self.tension_matrix:
                self.tension_matrix[entity_b] = {}

            self.tension_matrix[entity_a][entity_b] = tension
            self.tension_matrix[entity_b][entity_a] = tension

    # ═══════════════════════════════════════════════════════════════
    # CACHE INVALIDATION
    # ═══════════════════════════════════════════════════════════════

    def invalidate_entity(self, entity_tag: str) -> None:
        """Invalidate cache for a specific entity."""
        logger.debug(f"[Cache] Invalidating entity: {entity_tag}")

        self.entity_summaries.pop(entity_tag, None)
        self.voice_signatures.pop(entity_tag, None)
        self.entity_states.pop(entity_tag, None)
        self.tension_matrix.pop(entity_tag, None)

        # Remove from other entities' tension entries
        for other_tensions in self.tension_matrix.values():
            other_tensions.pop(entity_tag, None)

        self._version += 1

    def invalidate_relationship(self, entity_a: str, entity_b: str) -> None:
        """Invalidate cache for a relationship."""
        logger.debug(f"[Cache] Invalidating relationship: {entity_a} <-> {entity_b}")

        rel_key = f"{entity_a}::{entity_b}"
        alt_key = f"{entity_b}::{entity_a}"

        self.relationship_states.pop(rel_key, None)
        self.relationship_states.pop(alt_key, None)

        # Update tension matrix
        if entity_a in self.tension_matrix:
            self.tension_matrix[entity_a].pop(entity_b, None)
        if entity_b in self.tension_matrix:
            self.tension_matrix[entity_b].pop(entity_a, None)

        self._version += 1

    def invalidate_all(self) -> None:
        """Invalidate entire cache."""
        logger.debug(f"[Cache] Invalidating all cache for story {self.story_id}")
        self._clear()
        self.built_at = None
        self._version += 1

    # ═══════════════════════════════════════════════════════════════
    # CACHE RETRIEVAL
    # ═══════════════════════════════════════════════════════════════

    def get_entity_summary(self, entity_tag: str) -> Optional[str]:
        """Get cached entity summary."""
        return self.entity_summaries.get(entity_tag)

    def get_voice_signature(self, entity_tag: str) -> Optional[str]:
        """Get cached voice signature."""
        return self.voice_signatures.get(entity_tag)

    def get_entity_state(self, entity_tag: str) -> Optional[Dict]:
        """Get cached entity state."""
        return self.entity_states.get(entity_tag)

    def get_tension(self, entity_a: str, entity_b: str) -> float:
        """Get tension level between two entities."""
        if entity_a in self.tension_matrix:
            return self.tension_matrix[entity_a].get(entity_b, 0.0)
        return 0.0

    def get_relationship_state(
        self,
        entity_a: str,
        entity_b: str
    ) -> Optional[Dict]:
        """Get cached relationship state."""
        rel_key = f"{entity_a}::{entity_b}"
        alt_key = f"{entity_b}::{entity_a}"

        return (self.relationship_states.get(rel_key) or
                self.relationship_states.get(alt_key))

    def get_all_tensions_for(self, entity_tag: str) -> Dict[str, float]:
        """Get all tension scores for an entity."""
        return self.tension_matrix.get(entity_tag, {})

    def to_dict(self) -> Dict:
        """Export cache as dictionary."""
        return {
            "story_id": self.story_id,
            "built_at": self.built_at.isoformat() if self.built_at else None,
            "build_time_ms": self.build_time_ms,
            "version": self._version,
            "entity_count": len(self.entity_summaries),
            "relationship_count": len(self.relationship_states),
            "entity_summaries": self.entity_summaries,
            "voice_signatures": self.voice_signatures,
            "entity_states": self.entity_states,
            "relationship_states": self.relationship_states,
        }
