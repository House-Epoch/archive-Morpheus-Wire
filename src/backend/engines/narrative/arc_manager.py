"""
Lucid Lines AI - Arc Manager
Manages story arcs and their relationships.
"""

import logging
from typing import Dict, List, Any, Optional
from dataclasses import dataclass, field
from enum import Enum
import uuid

logger = logging.getLogger(__name__)


class ArcType(Enum):
    """Types of story arcs."""
    MAIN = "main"
    SUBPLOT = "subplot"
    CHARACTER = "character"
    THEMATIC = "thematic"


class ArcStatus(Enum):
    """Status of an arc."""
    SETUP = "setup"
    DEVELOPMENT = "development"
    CLIMAX = "climax"
    RESOLUTION = "resolution"
    COMPLETE = "complete"


@dataclass
class StoryArc:
    """A story arc tracking a narrative thread."""
    id: str
    name: str
    description: str
    arc_type: ArcType
    status: ArcStatus = ArcStatus.SETUP
    primary_character: Optional[str] = None
    related_characters: List[str] = field(default_factory=list)
    theme: Optional[str] = None
    start_marker: str = ""  # S1E1B1 format
    end_marker: str = ""
    parent_arc_id: Optional[str] = None  # For nested arcs
    tension_curve: List[float] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)


class ArcManager:
    """
    Manages story arcs and their progression.
    Tracks how arcs interweave through the narrative.
    """
    
    def __init__(self):
        self.arcs: Dict[str, StoryArc] = {}
    
    def create_arc(
        self,
        name: str,
        description: str,
        arc_type: str = "subplot",
        primary_character: str = None,
        related_characters: List[str] = None,
        theme: str = None,
        parent_arc_id: str = None,
    ) -> StoryArc:
        """Create a new story arc."""
        arc_id = str(uuid.uuid4())[:8]
        
        try:
            arc_type_enum = ArcType(arc_type)
        except ValueError:
            arc_type_enum = ArcType.SUBPLOT
        
        arc = StoryArc(
            id=arc_id,
            name=name,
            description=description,
            arc_type=arc_type_enum,
            primary_character=primary_character,
            related_characters=related_characters or [],
            theme=theme,
            parent_arc_id=parent_arc_id,
        )
        
        self.arcs[arc_id] = arc
        logger.info(f"Created arc: {name} ({arc_type})")
        
        return arc
    
    def get_arc(self, arc_id: str) -> Optional[StoryArc]:
        """Get an arc by ID."""
        return self.arcs.get(arc_id)
    
    def update_arc(
        self,
        arc_id: str,
        updates: Dict[str, Any]
    ) -> Optional[StoryArc]:
        """Update an arc."""
        arc = self.arcs.get(arc_id)
        if not arc:
            return None
        
        for key, value in updates.items():
            if hasattr(arc, key):
                if key == "arc_type" and isinstance(value, str):
                    try:
                        value = ArcType(value)
                    except ValueError:
                        continue
                elif key == "status" and isinstance(value, str):
                    try:
                        value = ArcStatus(value)
                    except ValueError:
                        continue
                setattr(arc, key, value)
        
        return arc
    
    def delete_arc(self, arc_id: str) -> bool:
        """Delete an arc."""
        if arc_id in self.arcs:
            del self.arcs[arc_id]
            return True
        return False
    
    def get_all_arcs(self) -> List[StoryArc]:
        """Get all arcs."""
        return list(self.arcs.values())
    
    def get_main_arcs(self) -> List[StoryArc]:
        """Get main story arcs."""
        return [a for a in self.arcs.values() if a.arc_type == ArcType.MAIN]
    
    def get_character_arcs(self, character_id: str) -> List[StoryArc]:
        """Get arcs related to a character."""
        return [
            a for a in self.arcs.values()
            if a.primary_character == character_id
            or character_id in a.related_characters
        ]
    
    def get_child_arcs(self, parent_arc_id: str) -> List[StoryArc]:
        """Get child arcs of a parent arc."""
        return [
            a for a in self.arcs.values()
            if a.parent_arc_id == parent_arc_id
        ]
    
    def update_tension_curve(
        self,
        arc_id: str,
        tension_values: List[float]
    ) -> Optional[StoryArc]:
        """Update the tension curve for an arc."""
        arc = self.arcs.get(arc_id)
        if arc:
            arc.tension_curve = [max(0, min(1, v)) for v in tension_values]
        return arc
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert manager state to dictionary."""
        return {
            "arcs": [
                {
                    "id": a.id,
                    "name": a.name,
                    "description": a.description,
                    "arc_type": a.arc_type.value,
                    "status": a.status.value,
                    "primary_character": a.primary_character,
                    "related_characters": a.related_characters,
                    "theme": a.theme,
                    "start_marker": a.start_marker,
                    "end_marker": a.end_marker,
                    "parent_arc_id": a.parent_arc_id,
                    "tension_curve": a.tension_curve,
                    "metadata": a.metadata,
                }
                for a in self.arcs.values()
            ]
        }

