"""
Lucid Lines AI - Tension Curve
Calculates and manages narrative tension throughout the story.
"""

import logging
from typing import Dict, List, Any, Optional, Tuple
from dataclasses import dataclass
import math

logger = logging.getLogger(__name__)


@dataclass
class TensionPoint:
    """A point on the tension curve."""
    position: float  # 0-1 normalized position in story
    tension: float   # 0-1 tension level
    label: str = ""
    plot_point_id: Optional[str] = None


class TensionCurve:
    """
    Manages narrative tension curves.
    Provides analysis and recommendations for pacing.
    """
    
    # Classic story structure tension templates
    TEMPLATES = {
        "three_act": [
            (0.0, 0.2, "Setup"),
            (0.1, 0.3, "Inciting Incident"),
            (0.25, 0.5, "Rising Action"),
            (0.5, 0.6, "Midpoint"),
            (0.75, 0.85, "Crisis"),
            (0.85, 1.0, "Climax"),
            (0.95, 0.3, "Resolution"),
            (1.0, 0.1, "End"),
        ],
        "five_act": [
            (0.0, 0.2, "Exposition"),
            (0.2, 0.4, "Rising Action"),
            (0.4, 0.6, "Climax"),
            (0.6, 0.8, "Falling Action"),
            (0.8, 0.3, "Denouement"),
            (1.0, 0.1, "End"),
        ],
        "hero_journey": [
            (0.0, 0.2, "Ordinary World"),
            (0.08, 0.3, "Call to Adventure"),
            (0.15, 0.35, "Refusal"),
            (0.2, 0.4, "Meeting Mentor"),
            (0.25, 0.5, "Crossing Threshold"),
            (0.4, 0.6, "Tests & Allies"),
            (0.5, 0.7, "Approach"),
            (0.6, 0.9, "Ordeal"),
            (0.7, 0.75, "Reward"),
            (0.8, 0.85, "Road Back"),
            (0.9, 1.0, "Resurrection"),
            (1.0, 0.3, "Return"),
        ],
    }
    
    def __init__(self):
        self.points: List[TensionPoint] = []
    
    def add_point(
        self,
        position: float,
        tension: float,
        label: str = "",
        plot_point_id: str = None
    ) -> TensionPoint:
        """Add a tension point."""
        point = TensionPoint(
            position=max(0, min(1, position)),
            tension=max(0, min(1, tension)),
            label=label,
            plot_point_id=plot_point_id,
        )
        self.points.append(point)
        self.points.sort(key=lambda p: p.position)
        return point
    
    def get_tension_at(self, position: float) -> float:
        """Get interpolated tension at a position."""
        if not self.points:
            return 0.5
        
        position = max(0, min(1, position))
        
        # Find surrounding points
        before = None
        after = None
        
        for point in self.points:
            if point.position <= position:
                before = point
            if point.position >= position and after is None:
                after = point
        
        if before is None:
            return self.points[0].tension
        if after is None:
            return self.points[-1].tension
        if before.position == after.position:
            return before.tension
        
        # Linear interpolation
        t = (position - before.position) / (after.position - before.position)
        return before.tension + t * (after.tension - before.tension)
    
    def apply_template(self, template_name: str) -> None:
        """Apply a tension template."""
        if template_name not in self.TEMPLATES:
            logger.warning(f"Unknown template: {template_name}")
            return
        
        self.points = []
        for pos, tension, label in self.TEMPLATES[template_name]:
            self.add_point(pos, tension, label)
    
    def analyze_pacing(self) -> Dict[str, Any]:
        """Analyze the current tension curve for pacing issues."""
        if len(self.points) < 2:
            return {"status": "insufficient_data", "issues": []}
        
        issues = []
        
        # Check for flat sections
        for i in range(len(self.points) - 1):
            p1, p2 = self.points[i], self.points[i + 1]
            if abs(p2.tension - p1.tension) < 0.1 and (p2.position - p1.position) > 0.2:
                issues.append({
                    "type": "flat_section",
                    "start": p1.position,
                    "end": p2.position,
                    "message": f"Tension is flat between {p1.label or 'point'} and {p2.label or 'point'}",
                })
        
        # Check for missing climax
        max_tension = max(p.tension for p in self.points)
        if max_tension < 0.8:
            issues.append({
                "type": "weak_climax",
                "message": "Story lacks a strong climax moment (tension never exceeds 0.8)",
            })
        
        # Check climax position
        climax_point = max(self.points, key=lambda p: p.tension)
        if climax_point.position < 0.6:
            issues.append({
                "type": "early_climax",
                "position": climax_point.position,
                "message": "Climax occurs too early in the story",
            })
        
        # Check for proper resolution
        if self.points[-1].tension > 0.5:
            issues.append({
                "type": "unresolved",
                "message": "Story ends with high tension - may feel unresolved",
            })
        
        return {
            "status": "analyzed",
            "max_tension": max_tension,
            "climax_position": climax_point.position,
            "issues": issues,
            "point_count": len(self.points),
        }
    
    def get_curve_data(self, resolution: int = 50) -> List[Tuple[float, float]]:
        """Get curve data for visualization."""
        return [
            (i / resolution, self.get_tension_at(i / resolution))
            for i in range(resolution + 1)
        ]
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "points": [
                {
                    "position": p.position,
                    "tension": p.tension,
                    "label": p.label,
                    "plot_point_id": p.plot_point_id,
                }
                for p in self.points
            ],
            "analysis": self.analyze_pacing(),
        }

