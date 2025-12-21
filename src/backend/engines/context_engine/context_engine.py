"""
Lucid Lines AI - Context Engine
The heart of the narrative tracking system.
Manages the 3-layer architecture: Symbolic, Graph, and Mathematical layers.
"""

import json
import logging
from pathlib import Path
from typing import Dict, List, Optional, Any, Set
from datetime import datetime

from .graph.graph_core import GraphCore, NodeData, EdgeData, TemporalRange, SourceLocation
from .graph.temporal_index import TemporalIndex, TemporalPosition, TemporalState
from .graph.reverse_index import ReverseIndex, SourceSpan
from .formatters.display_formatter import DisplayFormatter
from .symbol_registry import get_element_symbol, get_relationship_symbol, get_relationship_weight

logger = logging.getLogger(__name__)


class ContextEngine:
    """
    The Context Engine - core of Lucid Lines AI.
    
    Three-layer architecture:
    1. Symbolic Layer: Token-efficient representation for LLM communication
    2. Graph Layer: Node/edge relationships and adjacency
    3. Mathematical Layer: PageRank, embeddings, similarity (to be added)
    """
    
    def __init__(self, project_path: Optional[Path] = None):
        self.project_path = project_path
        
        # Core components
        self.graph = GraphCore()
        self.temporal_index = TemporalIndex()
        self.reverse_index = ReverseIndex()
        self.formatter = DisplayFormatter()
        
        # Context budget for LLM calls
        self.context_budget = 2000  # tokens
        
        # Load existing graph if project path provided
        if project_path:
            self._load_graph()
    
    def _load_graph(self) -> None:
        """Load graph from project's context_graph.json."""
        if not self.project_path:
            return
        
        graph_file = self.project_path / "context_graph.json"
        if not graph_file.exists():
            return
        
        try:
            with open(graph_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            
            # Load nodes
            for node_data in data.get("nodes", []):
                node = self._dict_to_node(node_data)
                self.graph.add_node(node)
            
            # Load edges
            for edge_data in data.get("edges", []):
                edge = self._dict_to_edge(edge_data)
                self.graph.add_edge(edge)
            
            logger.info(f"Loaded graph: {self.graph.node_count()} nodes, {self.graph.edge_count()} edges")
            
        except Exception as e:
            logger.error(f"Error loading graph: {e}")
    
    def save_graph(self) -> None:
        """Save graph to project's context_graph.json."""
        if not self.project_path:
            return
        
        graph_file = self.project_path / "context_graph.json"
        
        try:
            data = self.graph.to_dict()
            with open(graph_file, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
            
            logger.info(f"Saved graph: {self.graph.node_count()} nodes, {self.graph.edge_count()} edges")
            
        except Exception as e:
            logger.error(f"Error saving graph: {e}")
    
    # === Node Operations ===
    
    def create_node(
        self,
        element_type: str,
        name: str,
        display_name: Optional[str] = None,
        metadata: Optional[Dict] = None
    ) -> str:
        """Create a new node in the graph."""
        node_id = GraphCore.generate_node_id(element_type, name)
        color = GraphCore.get_color_from_id(node_id)
        
        node = NodeData(
            id=node_id,
            type=element_type,
            name=name,
            display_name=display_name or name,
            color_hex=color,
            metadata=metadata or {}
        )
        
        self.graph.add_node(node)
        return node_id
    
    def get_node(self, node_id: str) -> Optional[Dict]:
        """Get a node by ID, formatted for display."""
        node = self.graph.get_node(node_id)
        if node:
            return self.formatter.format_node_for_display(node.to_dict())
        return None
    
    def find_node_by_name(self, name: str) -> Optional[Dict]:
        """Find a node by name."""
        node = self.graph.get_node_by_name(name)
        if node:
            return self.formatter.format_node_for_display(node.to_dict())
        return None
    
    # === Edge Operations ===
    
    def create_edge(
        self,
        source_id: str,
        target_id: str,
        relation: str,
        label: str = "",
        bidirectional: bool = False
    ) -> bool:
        """Create an edge between two nodes."""
        edge = EdgeData(
            source=source_id,
            target=target_id,
            relation=relation,
            relation_symbol=get_relationship_symbol(relation),
            weight=get_relationship_weight(relation),
            label=label,
            bidirectional=bidirectional
        )
        
        return self.graph.add_edge(edge)
    
    def get_connections(self, node_id: str) -> Dict[str, List[Dict]]:
        """Get all connections for a node."""
        outgoing = self.graph.get_edges_from(node_id)
        incoming = self.graph.get_edges_to(node_id)

        return {
            "outgoing": [self.formatter.format_edge_for_display(e.to_dict()) for e in outgoing],
            "incoming": [self.formatter.format_edge_for_display(e.to_dict()) for e in incoming],
        }

    # === Context Retrieval ===

    def get_context_for_node(self, node_id: str, depth: int = 2) -> Dict[str, Any]:
        """
        Get context around a node up to specified depth.
        Returns related nodes and their relationships.
        """
        visited: Set[str] = set()
        context_nodes: List[Dict] = []
        context_edges: List[Dict] = []

        def traverse(current_id: str, current_depth: int):
            if current_depth > depth or current_id in visited:
                return

            visited.add(current_id)
            node = self.graph.get_node(current_id)
            if node:
                context_nodes.append(self.formatter.format_node_for_display(node.to_dict()))

            # Get neighbors
            neighbors = self.graph.get_neighbors(current_id)
            for neighbor_id in neighbors:
                # Add edges
                edges = self.graph.get_edges_between(current_id, neighbor_id)
                for edge in edges:
                    context_edges.append(self.formatter.format_edge_for_display(edge.to_dict()))

                # Recurse
                traverse(neighbor_id, current_depth + 1)

        traverse(node_id, 0)

        return {
            "nodes": context_nodes,
            "edges": context_edges,
            "center": node_id,
            "depth": depth,
        }

    def get_context_at_position(self, position: TemporalPosition) -> Dict[str, Any]:
        """Get all context at a specific temporal position."""
        node_ids = self.temporal_index.get_nodes_at(position)

        nodes = []
        for node_id in node_ids:
            node = self.graph.get_node(node_id)
            if node:
                node_dict = self.formatter.format_node_for_display(node.to_dict())
                # Add temporal state
                state = self.temporal_index.get_state_at(node_id, position)
                if state:
                    node_dict["temporalState"] = state.states
                nodes.append(node_dict)

        return {
            "position": position.to_string(),
            "positionDisplay": self.formatter.format_temporal_position(position.to_string()),
            "nodes": nodes,
        }

    def get_nodes_by_type(self, element_type: str) -> List[Dict]:
        """Get all nodes of a specific type."""
        nodes = self.graph.get_nodes_by_type(element_type)
        return [self.formatter.format_node_for_display(n.to_dict()) for n in nodes]

    def get_characters(self) -> List[Dict]:
        """Get all character nodes."""
        result = []
        for char_type in ["char_major", "char_support", "char_minor"]:
            result.extend(self.get_nodes_by_type(char_type))
        return result

    def get_locations(self) -> List[Dict]:
        """Get all location nodes."""
        result = []
        for loc_type in ["loc_major", "loc_minor"]:
            result.extend(self.get_nodes_by_type(loc_type))
        return result

    def get_plot_points(self) -> List[Dict]:
        """Get all plot point nodes."""
        result = []
        for plot_type in ["plot_critical", "plot_minor"]:
            result.extend(self.get_nodes_by_type(plot_type))
        return result

    # === Graph Statistics ===

    def get_stats(self) -> Dict[str, Any]:
        """Get graph statistics."""
        return {
            "nodeCount": self.graph.node_count(),
            "edgeCount": self.graph.edge_count(),
            "characterCount": len(self.get_characters()),
            "locationCount": len(self.get_locations()),
            "plotPointCount": len(self.get_plot_points()),
        }

    def get_full_graph(self) -> Dict[str, Any]:
        """Get the full graph formatted for display."""
        return self.formatter.format_graph_for_display(self.graph.to_dict())

    # === Helper Methods ===

    def _dict_to_node(self, data: Dict) -> NodeData:
        """Convert dictionary to NodeData."""
        return NodeData(
            id=data.get("id", ""),
            type=data.get("type", ""),
            name=data.get("name", ""),
            display_name=data.get("display_name", data.get("name", "")),
            color_hex=data.get("color_hex", "#808080"),
            created_at=datetime.fromisoformat(data["created_at"]) if "created_at" in data else datetime.now(),
            updated_at=datetime.fromisoformat(data["updated_at"]) if "updated_at" in data else datetime.now(),
            importance_score=data.get("importance_score", 0.0),
            world_bible_ref=data.get("world_bible_ref"),
            metadata=data.get("metadata", {}),
        )

    def _dict_to_edge(self, data: Dict) -> EdgeData:
        """Convert dictionary to EdgeData."""
        return EdgeData(
            source=data.get("source", ""),
            target=data.get("target", ""),
            relation=data.get("relation", ""),
            relation_symbol=data.get("relation_symbol", "→"),
            weight=data.get("weight", 1.0),
            label=data.get("label", ""),
            bidirectional=data.get("bidirectional", False),
            metadata=data.get("metadata", {}),
        )

