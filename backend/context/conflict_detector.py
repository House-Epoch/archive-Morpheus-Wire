"""
Conflict Detector - Identifies continuity issues in generated content.

Detects:
- Timeline conflicts
- Character trait violations
- Object/location state inconsistencies
- Emotional continuity breaks
- Relationship state contradictions
"""

import logging
import re
from dataclasses import dataclass
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger("morpheus.context.conflict")


class ConflictType(Enum):
    """Types of continuity conflicts."""

    TIMELINE = ("timeline", "Event contradicts established timeline")
    CHARACTER = ("character", "Action contradicts character's established traits")
    CONTINUITY = ("continuity", "Object/location state inconsistent")
    EMOTIONAL = ("emotional", "Emotional jump too large between scenes")
    RELATIONSHIP = ("relationship", "Interaction contradicts relationship state")
    FACTUAL = ("factual", "Contradicts established fact")

    def __init__(self, code: str, description: str):
        self.code = code
        self.description = description


class Severity(Enum):
    """Severity levels for conflicts."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


@dataclass
class Conflict:
    """A detected continuity conflict."""

    conflict_type: ConflictType
    severity: Severity
    description: str

    # Context
    scene_id: Optional[str] = None
    entity_tag: Optional[str] = None
    location: Optional[str] = None

    # For fixes
    auto_fixable: bool = False
    suggested_fix: Optional[str] = None

    # Evidence
    conflicting_text: Optional[str] = None
    established_fact: Optional[str] = None

    def to_dict(self) -> Dict:
        return {
            "type": self.conflict_type.code,
            "severity": self.severity.value,
            "description": self.description,
            "scene_id": self.scene_id,
            "entity_tag": self.entity_tag,
            "auto_fixable": self.auto_fixable,
            "suggested_fix": self.suggested_fix,
        }


class ConflictDetector:
    """
    Detects continuity conflicts in story content.

    Runs after scene generation to flag issues.
    """

    # Maximum emotional distance allowed between consecutive scenes
    MAX_EMOTIONAL_JUMP = 0.6

    # Character trait keywords for detection
    TRAIT_KEYWORDS = {
        "brave": ["coward", "afraid", "fled", "ran away"],
        "honest": ["lied", "deceived", "tricked"],
        "loyal": ["betrayed", "abandoned", "turned against"],
        "calm": ["screamed", "raged", "lost control"],
        "kind": ["cruel", "merciless", "heartless"],
    }

    def __init__(self, story_id: str):
        self.story_id = story_id
        self.established_facts: List[str] = []
        self.character_locations: Dict[str, str] = {}
        self.character_traits: Dict[str, List[str]] = {}
        self.previous_emotional_states: Dict[str, str] = {}

    def detect_all(
        self,
        scene_prose: str,
        scene_data: Dict,
        previous_scene: Optional[Dict] = None,
    ) -> List[Conflict]:
        """
        Run all conflict detection checks on a scene.

        Args:
            scene_prose: The generated prose
            scene_data: Scene metadata
            previous_scene: Previous scene data for continuity checks

        Returns:
            List of detected conflicts
        """
        conflicts = []

        # Check character presence
        conflicts.extend(self._check_character_presence(
            scene_prose,
            scene_data.get("characters", [])
        ))

        # Check emotional continuity
        if previous_scene:
            conflicts.extend(self._check_emotional_continuity(
                scene_prose,
                scene_data,
                previous_scene
            ))

        # Check character locations
        conflicts.extend(self._check_character_locations(
            scene_prose,
            scene_data
        ))

        # Check character traits
        conflicts.extend(self._check_character_traits(
            scene_prose,
            scene_data.get("characters", [])
        ))

        # Check established facts
        conflicts.extend(self._check_established_facts(
            scene_prose
        ))

        return conflicts

    def _check_character_presence(
        self,
        prose: str,
        expected_characters: List[str]
    ) -> List[Conflict]:
        """Check if expected characters appear in the scene."""
        conflicts = []
        prose_lower = prose.lower()

        for char in expected_characters:
            # Extract name from tag if needed
            name = char
            if char.startswith("["):
                parts = char[1:-1].split("_", 1)
                if len(parts) > 1:
                    name = parts[1].replace("_", " ").lower()

            if name.lower() not in prose_lower:
                conflicts.append(Conflict(
                    conflict_type=ConflictType.CHARACTER,
                    severity=Severity.LOW,
                    description=f"Character '{char}' listed but not mentioned in scene",
                    entity_tag=char,
                    auto_fixable=False,
                ))

        return conflicts

    def _check_emotional_continuity(
        self,
        prose: str,
        current_scene: Dict,
        previous_scene: Dict,
    ) -> List[Conflict]:
        """Check for jarring emotional jumps."""
        conflicts = []

        prev_emotion = previous_scene.get("target_emotional_point", "")
        curr_emotion = current_scene.get("target_emotional_point", "")

        if not prev_emotion or not curr_emotion:
            return conflicts

        # Simple valence check (would use emotional library in production)
        prev_valence = self._estimate_valence(prev_emotion)
        curr_valence = self._estimate_valence(curr_emotion)

        distance = abs(curr_valence - prev_valence)

        if distance > self.MAX_EMOTIONAL_JUMP:
            # Check if prose has transitional language
            transitions = ["but", "however", "although", "despite",
                          "suddenly", "then", "finally"]
            has_transition = any(t in prose.lower() for t in transitions)

            if not has_transition:
                conflicts.append(Conflict(
                    conflict_type=ConflictType.EMOTIONAL,
                    severity=Severity.MEDIUM,
                    description=f"Abrupt emotional shift from {prev_emotion} to {curr_emotion}",
                    scene_id=current_scene.get("id"),
                    auto_fixable=True,
                    suggested_fix="Add transitional beat to bridge emotional gap",
                ))

        return conflicts

    def _check_character_locations(
        self,
        prose: str,
        scene_data: Dict,
    ) -> List[Conflict]:
        """Check for location consistency violations."""
        conflicts = []

        current_location = scene_data.get("location_tag", "")
        characters = scene_data.get("characters", [])

        for char in characters:
            expected_loc = self.character_locations.get(char)

            # If character was last seen elsewhere and no travel mentioned
            if expected_loc and expected_loc != current_location:
                travel_words = ["arrived", "came", "entered", "walked in",
                               "appeared", "returned", "traveled"]
                has_travel = any(w in prose.lower() for w in travel_words)

                if not has_travel:
                    # This might be okay - just flag as low severity
                    conflicts.append(Conflict(
                        conflict_type=ConflictType.CONTINUITY,
                        severity=Severity.LOW,
                        description=f"{char} was last at {expected_loc}, now at {current_location}",
                        entity_tag=char,
                        location=current_location,
                        auto_fixable=False,
                    ))

        # Update tracked locations
        for char in characters:
            self.character_locations[char] = current_location

        return conflicts

    def _check_character_traits(
        self,
        prose: str,
        characters: List[str],
    ) -> List[Conflict]:
        """Check if actions contradict established traits."""
        conflicts = []
        prose_lower = prose.lower()

        for char in characters:
            traits = self.character_traits.get(char, [])

            for trait in traits:
                contradictions = self.TRAIT_KEYWORDS.get(trait.lower(), [])

                for contradiction in contradictions:
                    # Check if contradiction appears near character's actions
                    if contradiction in prose_lower:
                        # Simple proximity check
                        char_name = char
                        if char.startswith("["):
                            parts = char[1:-1].split("_", 1)
                            if len(parts) > 1:
                                char_name = parts[1].replace("_", " ").lower()

                        # Check if within 50 characters of character name
                        char_pos = prose_lower.find(char_name)
                        cont_pos = prose_lower.find(contradiction)

                        if char_pos >= 0 and cont_pos >= 0:
                            if abs(char_pos - cont_pos) < 100:
                                conflicts.append(Conflict(
                                    conflict_type=ConflictType.CHARACTER,
                                    severity=Severity.MEDIUM,
                                    description=(f"{char} established as '{trait}' "
                                                f"but prose shows '{contradiction}'"),
                                    entity_tag=char,
                                    conflicting_text=contradiction,
                                    auto_fixable=False,
                                ))

        return conflicts

    def _check_established_facts(
        self,
        prose: str,
    ) -> List[Conflict]:
        """Check if prose contradicts established facts."""
        conflicts = []

        # This would use NLP/LLM in production
        # For now, simple keyword-based contradictions

        negation_patterns = [
            ("is alive", "is dead"),
            ("is dead", "is alive"),
            ("has the", "lost the"),
            ("knows", "doesn't know"),
        ]

        for fact in self.established_facts:
            fact_lower = fact.lower()

            for positive, negative in negation_patterns:
                if positive in fact_lower:
                    if negative in prose.lower():
                        conflicts.append(Conflict(
                            conflict_type=ConflictType.FACTUAL,
                            severity=Severity.HIGH,
                            description=f"Contradicts: {fact}",
                            established_fact=fact,
                            auto_fixable=False,
                        ))
                        break

        return conflicts

    def _estimate_valence(self, emotional_point: str) -> float:
        """Estimate emotional valence from point ID."""
        # E_XXYY where XX is valence index (0-24) and YY is arousal index
        if emotional_point.startswith("E_") and len(emotional_point) == 6:
            try:
                valence_idx = int(emotional_point[2:4])
                # Map 0-24 to -1 to +1
                return (valence_idx / 24) * 2 - 1
            except ValueError:
                pass
        return 0.0

    def add_established_fact(self, fact: str) -> None:
        """Add an established fact to track."""
        if fact not in self.established_facts:
            self.established_facts.append(fact)
            logger.debug(f"[Conflict] Added fact: {fact[:50]}...")

    def set_character_trait(self, character: str, trait: str) -> None:
        """Set an established trait for a character."""
        if character not in self.character_traits:
            self.character_traits[character] = []
        if trait not in self.character_traits[character]:
            self.character_traits[character].append(trait)

    def update_character_location(self, character: str, location: str) -> None:
        """Update tracked location for a character."""
        self.character_locations[character] = location

    def clear(self) -> None:
        """Clear all tracked state."""
        self.established_facts.clear()
        self.character_locations.clear()
        self.character_traits.clear()
        self.previous_emotional_states.clear()
