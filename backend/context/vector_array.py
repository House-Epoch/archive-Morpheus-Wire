"""
Context Vector Array (CVA) - Compiled context for generation.

The CVA is the core data structure that packages all context
for a generation operation.
"""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class EntityContext:
    """Context for a single entity in a scene."""

    tag: str
    name: str
    priority: float = 0.5

    # Compiled fields
    fields: Dict[str, str] = field(default_factory=dict)
    field_priorities: Dict[str, float] = field(default_factory=dict)

    # Pre-compressed representation
    compressed: str = ""

    # Voice for dialogue
    voice_signature: Optional[str] = None

    # Current state
    emotional_point: Optional[str] = None
    stakes: float = 0.5
    arc_position: float = 0.0

    def to_prompt_text(self, include_details: bool = True) -> str:
        """Convert to prompt-ready text."""
        lines = [f"{self.name}"]

        if self.compressed:
            lines[0] = self.compressed
        elif include_details:
            if self.emotional_point:
                lines.append(f"  Emotion: {self.emotional_point}")
            if self.stakes > 0.5:
                lines.append(f"  Stakes: {self.stakes:.1f}")

            # Add high-priority fields
            for fname, fval in sorted(
                self.fields.items(),
                key=lambda x: self.field_priorities.get(x[0], 0.5),
                reverse=True
            )[:3]:
                if self.field_priorities.get(fname, 0.5) >= 0.7:
                    lines.append(f"  {fname}: {fval}")

        return "\n".join(lines)


@dataclass
class RelationshipContext:
    """Context for a relationship between entities."""

    entity_a: str
    entity_b: str
    relationship_type: str

    # Current state
    valence: float = 0.0      # -1 (hostile) to +1 (loving)
    intensity: float = 0.5    # 0 (distant) to 1 (intense)
    power_balance: float = 0.0  # -1 (B dominates) to +1 (A dominates)

    # Derived
    tension_level: float = 0.0
    description: str = ""

    def to_prompt_text(self) -> str:
        """Convert to prompt-ready text."""
        valence_word = "positive" if self.valence > 0 else "negative" if self.valence < 0 else "neutral"
        return (f"{self.entity_a} ⇄ {self.entity_b}: {self.relationship_type} "
                f"({valence_word}, intensity {self.intensity:.1f})")


@dataclass
class ContextVectorArray:
    """
    Compiled context for a scene or generation.

    This is the primary data structure passed to agents for generation.
    It contains everything needed to generate contextually aware prose.
    """

    # Entity context (keyed by tag)
    entities: Dict[str, EntityContext] = field(default_factory=dict)

    # Relationship context
    relationships: List[RelationshipContext] = field(default_factory=list)

    # Scene parameters
    location_context: str = ""
    time_context: str = ""
    pov_character: str = ""

    # Emotional targeting
    target_emotional_point: Optional[str] = None
    target_stakes: float = 0.5

    # Rolling context (weighted summaries of previous scenes)
    rolling_context: List[str] = field(default_factory=list)

    # Token budget
    total_tokens: int = 4000
    allocation: Dict[str, int] = field(default_factory=dict)

    # Performance tracking
    build_time_ms: float = 0.0
    entity_count: int = 0
    relationship_count: int = 0

    def get_entity(self, tag: str) -> Optional[EntityContext]:
        """Get entity context by tag."""
        return self.entities.get(tag)

    def get_pov_entity(self) -> Optional[EntityContext]:
        """Get the POV character's context."""
        if self.pov_character:
            return self.entities.get(self.pov_character)
        return None

    def get_entities_by_priority(self, min_priority: float = 0.0) -> List[EntityContext]:
        """Get entities sorted by priority, filtered by minimum."""
        return sorted(
            [e for e in self.entities.values() if e.priority >= min_priority],
            key=lambda e: e.priority,
            reverse=True
        )

    def get_relationships_for(self, entity_tag: str) -> List[RelationshipContext]:
        """Get all relationships involving an entity."""
        return [
            r for r in self.relationships
            if r.entity_a == entity_tag or r.entity_b == entity_tag
        ]

    def to_prompt_context(self, max_entities: int = 10) -> str:
        """Convert CVA to prompt-ready context string."""
        sections = []

        # Scene header
        if self.location_context or self.time_context:
            sections.append(f"SCENE: {self.location_context} | {self.time_context}")

        if self.pov_character:
            pov_entity = self.get_pov_entity()
            pov_name = pov_entity.name if pov_entity else self.pov_character
            sections.append(f"POV: {pov_name}")

        # Entities
        priority_entities = self.get_entities_by_priority()[:max_entities]
        if priority_entities:
            sections.append("\nCHARACTERS & ENTITIES:")
            for entity in priority_entities:
                sections.append(f"  {entity.to_prompt_text()}")

        # Relationships
        if self.relationships:
            sections.append("\nRELATIONSHIPS:")
            for rel in self.relationships[:5]:
                sections.append(f"  {rel.to_prompt_text()}")

        # Rolling context
        if self.rolling_context:
            sections.append("\nPREVIOUS CONTEXT:")
            for item in self.rolling_context[:5]:
                sections.append(f"  {item}")

        # Emotional target
        if self.target_emotional_point:
            sections.append(f"\nTARGET EMOTION: {self.target_emotional_point}")
            sections.append(f"STAKES LEVEL: {self.target_stakes:.1f}")

        return "\n".join(sections)

    def to_dict(self) -> Dict:
        """Export CVA as dictionary."""
        return {
            "entities": {
                tag: {
                    "tag": e.tag,
                    "name": e.name,
                    "priority": e.priority,
                    "emotional_point": e.emotional_point,
                    "stakes": e.stakes,
                }
                for tag, e in self.entities.items()
            },
            "relationships": [
                {
                    "entity_a": r.entity_a,
                    "entity_b": r.entity_b,
                    "type": r.relationship_type,
                    "valence": r.valence,
                    "intensity": r.intensity,
                }
                for r in self.relationships
            ],
            "scene": {
                "location": self.location_context,
                "time": self.time_context,
                "pov": self.pov_character,
            },
            "emotional_target": {
                "point": self.target_emotional_point,
                "stakes": self.target_stakes,
            },
            "rolling_context": self.rolling_context,
            "metrics": {
                "build_time_ms": self.build_time_ms,
                "entity_count": self.entity_count,
                "relationship_count": self.relationship_count,
                "total_tokens": self.total_tokens,
            }
        }
