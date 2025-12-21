"""
Lucid Lines AI - Display Formatter
Converts internal symbolic representation to human-readable format.
CRITICAL: Symbols are NEVER shown to users - this formatter handles all display.
"""

from typing import Dict, List, Optional, Any
from ..symbol_registry import ELEMENT_TYPES, RELATIONSHIPS, STATES, SYMBOL_TO_KEY


# Human-readable type names
TYPE_DISPLAY_NAMES: Dict[str, str] = {
    "char_major": "Major Character",
    "char_support": "Supporting Character",
    "char_minor": "Minor Character",
    "loc_major": "Major Location",
    "loc_minor": "Minor Location",
    "plot_critical": "Critical Plot Point",
    "plot_minor": "Minor Plot Point",
    "arc_main": "Main Arc",
    "arc_sub": "Subplot",
    "prop_major": "Significant Prop",
    "prop_minor": "Common Prop",
    "scene": "Scene",
    "faction": "Faction",
}

# Human-readable relationship names
RELATIONSHIP_DISPLAY_NAMES: Dict[str, str] = {
    "rel_acts": "acts upon",
    "rel_receives": "receives from",
    "rel_mutual": "connected with",
    "rel_contains": "contains",
    "rel_within": "is within",
    "rel_member": "is member of",
    "rel_conflict": "conflicts with",
    "rel_ally": "allied with",
    "rel_owns": "possesses",
    "rel_knows": "knows",
}


class DisplayFormatter:
    """
    Formats internal data structures for user display.
    Ensures symbols are never exposed to users.
    """
    
    @staticmethod
    def format_node_type(type_key: str) -> str:
        """Convert internal type key to display name."""
        return TYPE_DISPLAY_NAMES.get(type_key, type_key.replace("_", " ").title())
    
    @staticmethod
    def format_relationship(relation_key: str) -> str:
        """Convert internal relationship key to display name."""
        return RELATIONSHIP_DISPLAY_NAMES.get(relation_key, relation_key.replace("rel_", "").replace("_", " "))
    
    @staticmethod
    def format_node_id(node_id: str) -> str:
        """
        Format a node ID for display.
        Strips the symbol prefix, returns just the hash.
        """
        if ":" in node_id:
            return node_id.split(":")[1]
        return node_id
    
    @classmethod
    def format_node_for_display(cls, node_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Format a node dictionary for frontend display.
        Removes internal symbols and adds display-friendly fields.
        """
        return {
            "id": cls.format_node_id(node_data.get("id", "")),
            "internalId": node_data.get("id", ""),  # Keep for internal reference
            "type": node_data.get("type", ""),
            "typeDisplay": cls.format_node_type(node_data.get("type", "")),
            "name": node_data.get("name", ""),
            "displayName": node_data.get("display_name", node_data.get("name", "")),
            "color": node_data.get("color_hex", "#808080"),
            "importance": node_data.get("importance_score", 0),
            "metadata": node_data.get("metadata", {}),
        }
    
    @classmethod
    def format_edge_for_display(cls, edge_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Format an edge dictionary for frontend display.
        """
        return {
            "source": cls.format_node_id(edge_data.get("source", "")),
            "target": cls.format_node_id(edge_data.get("target", "")),
            "sourceId": edge_data.get("source", ""),
            "targetId": edge_data.get("target", ""),
            "relation": edge_data.get("relation", ""),
            "relationDisplay": cls.format_relationship(edge_data.get("relation", "")),
            "label": edge_data.get("label", ""),
            "weight": edge_data.get("weight", 1.0),
        }
    
    @classmethod
    def format_graph_for_display(cls, graph_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Format an entire graph for frontend display.
        """
        return {
            "nodes": [cls.format_node_for_display(n) for n in graph_data.get("nodes", [])],
            "edges": [cls.format_edge_for_display(e) for e in graph_data.get("edges", [])],
        }
    
    @staticmethod
    def format_temporal_position(pos_str: str) -> str:
        """
        Format a temporal position for display.
        e.g., "S1E3B15" -> "Season 1, Episode 3, Beat 15"
        """
        import re
        match = re.match(r'S(\d+)E(\d+)B(\d+)', pos_str)
        if match:
            return f"Season {match.group(1)}, Episode {match.group(2)}, Beat {match.group(3)}"
        return pos_str
    
    @staticmethod
    def format_context_summary(context: Dict[str, Any]) -> str:
        """
        Format a context summary for display in the UI.
        """
        parts = []
        
        if "characters" in context:
            chars = context["characters"]
            if chars:
                parts.append(f"Characters: {', '.join(c.get('name', '') for c in chars[:5])}")
        
        if "locations" in context:
            locs = context["locations"]
            if locs:
                parts.append(f"Locations: {', '.join(l.get('name', '') for l in locs[:3])}")
        
        if "plot_points" in context:
            plots = context["plot_points"]
            if plots:
                parts.append(f"Plot Points: {len(plots)} active")
        
        return " | ".join(parts) if parts else "No context available"

