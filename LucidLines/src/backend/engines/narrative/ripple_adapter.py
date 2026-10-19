"""
Lucid Lines AI - Ripple Adapter
Propagates changes through interconnected story elements.
"""

import logging
from typing import Dict, List, Any, Optional, Set
from dataclasses import dataclass, field
from enum import Enum

from ..context_engine import ContextEngine
from ..context_engine.math.importance import ImportanceScorer

logger = logging.getLogger(__name__)


class ChangeType(Enum):
    """Types of changes that can ripple."""
    CHARACTER_MODIFIED = "character_modified"
    CHARACTER_REMOVED = "character_removed"
    LOCATION_MODIFIED = "location_modified"
    PLOT_POINT_MODIFIED = "plot_point_modified"
    ARC_MODIFIED = "arc_modified"
    RELATIONSHIP_CHANGED = "relationship_changed"


@dataclass
class RippleEffect:
    """A single ripple effect from a change."""
    affected_node_id: str
    affected_node_name: str
    affected_node_type: str
    impact_level: float  # 0-1, how much this node is affected
    reason: str
    suggested_action: str
    requires_review: bool = False


@dataclass
class RippleAnalysis:
    """Complete analysis of ripple effects from a change."""
    source_node_id: str
    change_type: ChangeType
    effects: List[RippleEffect] = field(default_factory=list)
    total_affected: int = 0
    max_impact: float = 0.0


class RippleAdapter:
    """
    Analyzes and propagates changes through the story graph.
    Identifies affected elements when something changes.
    """
    
    # Impact weights by relationship type
    RELATIONSHIP_IMPACT = {
        "rel_acts": 0.8,
        "rel_mutual": 0.9,
        "rel_conflict": 0.85,
        "rel_belongs": 0.7,
        "rel_contains": 0.6,
        "rel_located": 0.5,
        "rel_owns": 0.6,
        "rel_causes": 0.9,
        "rel_refs": 0.4,
        "rel_temporal": 0.7,
    }
    
    def __init__(self, context_engine: ContextEngine):
        self.context_engine = context_engine
        self.importance_scorer = ImportanceScorer()
    
    def analyze_change(
        self,
        node_id: str,
        change_type: ChangeType,
        max_depth: int = 3
    ) -> RippleAnalysis:
        """
        Analyze the ripple effects of a change to a node.
        
        Args:
            node_id: The node being changed
            change_type: Type of change
            max_depth: How many hops to trace effects
            
        Returns:
            RippleAnalysis with all affected nodes
        """
        analysis = RippleAnalysis(
            source_node_id=node_id,
            change_type=change_type
        )
        
        # Get the source node
        source_node = self.context_engine.get_node(node_id)
        if not source_node:
            return analysis
        
        # BFS to find affected nodes
        visited: Set[str] = {node_id}
        current_level = [(node_id, 1.0)]  # (node_id, impact)
        
        for depth in range(max_depth):
            next_level = []
            decay = 1.0 / (depth + 1)  # Impact decays with distance
            
            for current_id, current_impact in current_level:
                # Get connected nodes
                neighbors = self.context_engine.get_neighbors(current_id)
                
                for neighbor in neighbors:
                    neighbor_id = neighbor.get("id")
                    if neighbor_id in visited:
                        continue
                    
                    visited.add(neighbor_id)
                    
                    # Calculate impact
                    relation = neighbor.get("relation", "rel_acts")
                    relation_weight = self.RELATIONSHIP_IMPACT.get(relation, 0.5)
                    impact = current_impact * relation_weight * decay
                    
                    if impact > 0.1:  # Only track significant impacts
                        effect = self._create_effect(
                            neighbor,
                            impact,
                            change_type,
                            source_node
                        )
                        analysis.effects.append(effect)
                        next_level.append((neighbor_id, impact))
            
            current_level = next_level
        
        # Sort by impact
        analysis.effects.sort(key=lambda e: e.impact_level, reverse=True)
        analysis.total_affected = len(analysis.effects)
        analysis.max_impact = max(
            (e.impact_level for e in analysis.effects),
            default=0.0
        )
        
        return analysis
    
    def _create_effect(
        self,
        neighbor: Dict[str, Any],
        impact: float,
        change_type: ChangeType,
        source_node: Dict[str, Any]
    ) -> RippleEffect:
        """Create a ripple effect for an affected node."""
        node_type = neighbor.get("type", "unknown")
        node_name = neighbor.get("display_name", neighbor.get("name", "Unknown"))
        
        # Determine suggested action based on change type and node type
        action = self._suggest_action(change_type, node_type, impact)
        reason = self._explain_impact(change_type, source_node, neighbor)
        
        return RippleEffect(
            affected_node_id=neighbor.get("id", ""),
            affected_node_name=node_name,
            affected_node_type=node_type,
            impact_level=impact,
            reason=reason,
            suggested_action=action,
            requires_review=impact > 0.7
        )
    
    def _suggest_action(
        self,
        change_type: ChangeType,
        node_type: str,
        impact: float
    ) -> str:
        """Suggest an action for an affected node."""
        if change_type == ChangeType.CHARACTER_REMOVED:
            if "plot" in node_type:
                return "Review plot point - character may need replacement"
            elif "arc" in node_type:
                return "Arc may need restructuring without this character"
            return "Check for references to removed character"
        
        if change_type == ChangeType.CHARACTER_MODIFIED:
            if impact > 0.7:
                return "Review for consistency with character changes"
            return "Minor review recommended"
        
        if change_type == ChangeType.PLOT_POINT_MODIFIED:
            return "Verify timeline and causality still work"
        
        return "Review for potential inconsistencies"
    
    def _explain_impact(
        self,
        change_type: ChangeType,
        source: Dict[str, Any],
        target: Dict[str, Any]
    ) -> str:
        """Explain why a node is affected."""
        source_name = source.get("display_name", source.get("name", "element"))
        target_name = target.get("display_name", target.get("name", "element"))
        
        if change_type == ChangeType.CHARACTER_REMOVED:
            return f"Connected to removed character '{source_name}'"
        elif change_type == ChangeType.CHARACTER_MODIFIED:
            return f"Related to modified character '{source_name}'"
        elif change_type == ChangeType.PLOT_POINT_MODIFIED:
            return f"Causally linked to modified plot point '{source_name}'"
        
        return f"Connected to changed element '{source_name}'"
    
    def get_affected_summary(self, analysis: RippleAnalysis) -> Dict[str, Any]:
        """Get a summary of ripple effects."""
        by_type: Dict[str, int] = {}
        high_impact = []
        
        for effect in analysis.effects:
            node_type = effect.affected_node_type
            by_type[node_type] = by_type.get(node_type, 0) + 1
            
            if effect.requires_review:
                high_impact.append({
                    "name": effect.affected_node_name,
                    "type": effect.affected_node_type,
                    "action": effect.suggested_action,
                })
        
        return {
            "total_affected": analysis.total_affected,
            "max_impact": analysis.max_impact,
            "by_type": by_type,
            "high_impact_items": high_impact,
        }

