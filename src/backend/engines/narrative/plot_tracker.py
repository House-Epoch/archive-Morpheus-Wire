"""
Lucid Lines AI - Plot Tracker
Tracks plot points and their progression through the narrative.
"""

import logging
from typing import Dict, List, Any, Optional
from dataclasses import dataclass, field
from enum import Enum
import uuid

logger = logging.getLogger(__name__)


class PlotPointType(Enum):
    """Types of plot points."""
    INCITING_INCIDENT = "inciting_incident"
    RISING_ACTION = "rising_action"
    MIDPOINT = "midpoint"
    CRISIS = "crisis"
    CLIMAX = "climax"
    FALLING_ACTION = "falling_action"
    RESOLUTION = "resolution"
    SUBPLOT = "subplot"
    BEAT = "beat"


class PlotPointStatus(Enum):
    """Status of a plot point."""
    PLANNED = "planned"
    DRAFTED = "drafted"
    WRITTEN = "written"
    REVISED = "revised"


@dataclass
class PlotPoint:
    """A single plot point in the narrative."""
    id: str
    title: str
    description: str
    type: PlotPointType
    status: PlotPointStatus = PlotPointStatus.PLANNED
    temporal_marker: str = ""  # S1E1B1 format
    tension_level: float = 0.5  # 0-1 scale
    characters_involved: List[str] = field(default_factory=list)
    locations: List[str] = field(default_factory=list)
    arc_id: Optional[str] = None
    parent_id: Optional[str] = None  # For nested plot points
    order: int = 0
    metadata: Dict[str, Any] = field(default_factory=dict)


class PlotTracker:
    """
    Tracks plot points and their relationships.
    Manages the narrative structure and progression.
    """
    
    def __init__(self):
        self.plot_points: Dict[str, PlotPoint] = {}
        self.order_counter = 0
    
    def create_plot_point(
        self,
        title: str,
        description: str,
        point_type: str = "beat",
        temporal_marker: str = "",
        tension_level: float = 0.5,
        characters: List[str] = None,
        locations: List[str] = None,
        arc_id: str = None,
        parent_id: str = None,
    ) -> PlotPoint:
        """Create a new plot point."""
        point_id = str(uuid.uuid4())[:8]
        
        try:
            plot_type = PlotPointType(point_type)
        except ValueError:
            plot_type = PlotPointType.BEAT
        
        self.order_counter += 1
        
        plot_point = PlotPoint(
            id=point_id,
            title=title,
            description=description,
            type=plot_type,
            temporal_marker=temporal_marker,
            tension_level=max(0, min(1, tension_level)),
            characters_involved=characters or [],
            locations=locations or [],
            arc_id=arc_id,
            parent_id=parent_id,
            order=self.order_counter,
        )
        
        self.plot_points[point_id] = plot_point
        logger.info(f"Created plot point: {title} ({point_type})")
        
        return plot_point
    
    def get_plot_point(self, point_id: str) -> Optional[PlotPoint]:
        """Get a plot point by ID."""
        return self.plot_points.get(point_id)
    
    def update_plot_point(
        self,
        point_id: str,
        updates: Dict[str, Any]
    ) -> Optional[PlotPoint]:
        """Update a plot point."""
        point = self.plot_points.get(point_id)
        if not point:
            return None
        
        for key, value in updates.items():
            if hasattr(point, key):
                if key == "type" and isinstance(value, str):
                    try:
                        value = PlotPointType(value)
                    except ValueError:
                        continue
                elif key == "status" and isinstance(value, str):
                    try:
                        value = PlotPointStatus(value)
                    except ValueError:
                        continue
                setattr(point, key, value)
        
        return point
    
    def delete_plot_point(self, point_id: str) -> bool:
        """Delete a plot point."""
        if point_id in self.plot_points:
            del self.plot_points[point_id]
            return True
        return False
    
    def get_all_points(self) -> List[PlotPoint]:
        """Get all plot points ordered by sequence."""
        return sorted(
            self.plot_points.values(),
            key=lambda p: p.order
        )
    
    def get_points_by_arc(self, arc_id: str) -> List[PlotPoint]:
        """Get all plot points for a specific arc."""
        return sorted(
            [p for p in self.plot_points.values() if p.arc_id == arc_id],
            key=lambda p: p.order
        )
    
    def get_points_by_character(self, character_id: str) -> List[PlotPoint]:
        """Get all plot points involving a character."""
        return [
            p for p in self.plot_points.values()
            if character_id in p.characters_involved
        ]
    
    def reorder_points(self, point_ids: List[str]) -> None:
        """Reorder plot points based on provided ID list."""
        for i, point_id in enumerate(point_ids):
            if point_id in self.plot_points:
                self.plot_points[point_id].order = i + 1
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert tracker state to dictionary."""
        return {
            "plot_points": [
                {
                    "id": p.id,
                    "title": p.title,
                    "description": p.description,
                    "type": p.type.value,
                    "status": p.status.value,
                    "temporal_marker": p.temporal_marker,
                    "tension_level": p.tension_level,
                    "characters_involved": p.characters_involved,
                    "locations": p.locations,
                    "arc_id": p.arc_id,
                    "parent_id": p.parent_id,
                    "order": p.order,
                    "metadata": p.metadata,
                }
                for p in self.get_all_points()
            ]
        }

