"""
Rolling Context - Accumulating narrative context across scenes.

Maintains key facts as the story progresses with decay weighting.
Older items become less relevant over time.
"""

import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional, Set

logger = logging.getLogger("morpheus.context.rolling")


@dataclass
class RollingContextItem:
    """A single item in the rolling context."""

    fact: str
    weight: float = 0.85
    scene_id: Optional[str] = None
    entity_tags: List[str] = field(default_factory=list)
    created_at: datetime = field(default_factory=datetime.now)
    fact_type: str = "general"  # general, revelation, decision, relationship_change

    def __post_init__(self):
        # Extract entity tags from fact if not provided
        if not self.entity_tags:
            import re
            tags = re.findall(r'\[([A-Z]+_[A-Z0-9_]+)\]', self.fact)
            self.entity_tags = [f"[{t}]" for t in tags]


class RollingContext:
    """
    Accumulates key facts as the story progresses.

    Features:
    - Automatic weight decay (5% per scene)
    - Entity-based relevance filtering
    - Fact type categorization
    - Deduplication
    """

    DEFAULT_DECAY = 0.95  # 5% decay per scene
    MIN_WEIGHT = 0.3      # Items below this are pruned
    MAX_ITEMS = 20        # Maximum items to keep

    def __init__(
        self,
        story_id: str,
        decay_factor: float = DEFAULT_DECAY,
        max_items: int = MAX_ITEMS,
    ):
        self.story_id = story_id
        self.decay_factor = decay_factor
        self.max_items = max_items
        self.items: List[RollingContextItem] = []
        self._fact_hashes: Set[int] = set()

    def add(
        self,
        fact: str,
        weight: float = 0.85,
        scene_id: Optional[str] = None,
        entity_tags: List[str] = None,
        fact_type: str = "general",
    ) -> bool:
        """
        Add a fact to the rolling context.

        Returns True if added, False if duplicate.
        """
        # Check for duplicate
        fact_hash = hash(fact.lower().strip())
        if fact_hash in self._fact_hashes:
            logger.debug(f"[Rolling] Duplicate fact rejected: {fact[:50]}...")
            return False

        item = RollingContextItem(
            fact=fact,
            weight=weight,
            scene_id=scene_id,
            entity_tags=entity_tags or [],
            fact_type=fact_type,
        )

        self.items.append(item)
        self._fact_hashes.add(fact_hash)

        logger.debug(f"[Rolling] Added fact ({fact_type}): {fact[:50]}...")

        # Prune if needed
        self._prune_if_needed()

        return True

    def add_from_scene(
        self,
        scene_data: Dict,
        extract_key_facts: bool = True,
    ) -> int:
        """
        Add context from a completed scene.

        Returns number of facts added.
        """
        added = 0
        scene_id = scene_data.get("id")

        # Add scene purpose/summary
        summary = scene_data.get("summary") or scene_data.get("purpose")
        if summary:
            if self.add(summary, weight=0.85, scene_id=scene_id):
                added += 1

        # Add key beats
        beats = scene_data.get("beats", [])
        for beat in beats[:3]:  # Max 3 beats per scene
            if self.add(beat, weight=0.75, scene_id=scene_id, fact_type="beat"):
                added += 1

        # Decay existing items
        self._apply_decay()

        return added

    def decay_all(self) -> None:
        """Apply decay to all items (call after each scene)."""
        self._apply_decay()
        self._prune_if_needed()

    def _apply_decay(self) -> None:
        """Apply decay factor to all item weights."""
        for item in self.items:
            item.weight *= self.decay_factor

    def _prune_if_needed(self) -> None:
        """Remove low-weight items and enforce max limit."""
        # Remove items below minimum weight
        before = len(self.items)
        self.items = [item for item in self.items if item.weight >= self.MIN_WEIGHT]

        # Update hash set
        self._fact_hashes = {hash(item.fact.lower().strip()) for item in self.items}

        # Enforce max items (keep highest weight)
        if len(self.items) > self.max_items:
            self.items.sort(key=lambda x: x.weight, reverse=True)
            removed = self.items[self.max_items:]
            self.items = self.items[:self.max_items]

            # Update hash set
            for item in removed:
                self._fact_hashes.discard(hash(item.fact.lower().strip()))

        after = len(self.items)
        if before != after:
            logger.debug(f"[Rolling] Pruned {before - after} items, now {after}")

    def get_relevant(
        self,
        entity_tags: List[str] = None,
        fact_types: List[str] = None,
        min_weight: float = None,
        max_items: int = None,
    ) -> List[str]:
        """
        Get relevant context items.

        Args:
            entity_tags: Filter to items mentioning these entities
            fact_types: Filter to these fact types
            min_weight: Minimum weight threshold
            max_items: Maximum items to return

        Returns:
            List of fact strings
        """
        min_w = min_weight if min_weight is not None else self.MIN_WEIGHT
        max_n = max_items if max_items is not None else self.max_items

        filtered = self.items

        # Filter by entity tags
        if entity_tags:
            tag_set = set(entity_tags)
            filtered = [
                item for item in filtered
                if any(tag in tag_set for tag in item.entity_tags) or
                   any(tag in item.fact for tag in entity_tags)
            ]

        # Filter by fact type
        if fact_types:
            filtered = [item for item in filtered if item.fact_type in fact_types]

        # Filter by weight
        filtered = [item for item in filtered if item.weight >= min_w]

        # Sort by weight
        filtered.sort(key=lambda x: x.weight, reverse=True)

        # Return facts with weights
        return [f"[{item.weight:.2f}] {item.fact}" for item in filtered[:max_n]]

    def get_for_scene(
        self,
        characters_in_scene: List[str],
        location: Optional[str] = None,
        max_items: int = 5,
    ) -> List[str]:
        """
        Get context relevant to a specific scene.

        Prioritizes:
        1. Facts about characters in the scene
        2. Facts about the location
        3. Recent high-weight general facts
        """
        result = []

        # Character-related facts
        char_facts = self.get_relevant(
            entity_tags=characters_in_scene,
            max_items=max_items // 2
        )
        result.extend(char_facts)

        # Location-related facts
        if location:
            loc_facts = self.get_relevant(
                entity_tags=[location],
                max_items=2
            )
            for fact in loc_facts:
                if fact not in result:
                    result.append(fact)

        # Fill with general high-weight facts
        remaining = max_items - len(result)
        if remaining > 0:
            general = self.get_relevant(
                min_weight=0.6,
                max_items=remaining + len(result)
            )
            for fact in general:
                if fact not in result and len(result) < max_items:
                    result.append(fact)

        return result[:max_items]

    def clear(self) -> None:
        """Clear all rolling context."""
        self.items.clear()
        self._fact_hashes.clear()
        logger.debug(f"[Rolling] Cleared all context for story {self.story_id}")

    def to_list(self) -> List[Dict]:
        """Export as list of dicts."""
        return [
            {
                "fact": item.fact,
                "weight": item.weight,
                "scene_id": item.scene_id,
                "entity_tags": item.entity_tags,
                "fact_type": item.fact_type,
                "created_at": item.created_at.isoformat(),
            }
            for item in self.items
        ]

    @classmethod
    def from_list(cls, story_id: str, data: List[Dict]) -> "RollingContext":
        """Create from list of dicts."""
        context = cls(story_id)
        for item_data in data:
            context.add(
                fact=item_data["fact"],
                weight=item_data.get("weight", 0.85),
                scene_id=item_data.get("scene_id"),
                entity_tags=item_data.get("entity_tags", []),
                fact_type=item_data.get("fact_type", "general"),
            )
        return context
