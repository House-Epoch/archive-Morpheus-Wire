"""
Lucid Lines AI - Graph Core
Node/Edge registries and adjacency management for the Context Engine.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional, Set, Any
import hashlib

from ..symbol_registry import get_element_symbol


@dataclass
class TemporalRange:
    """Represents a temporal range in the story."""
    first_appearance: Optional[str] = None  # e.g., "S1E1B5"
    last_appearance: Optional[str] = None   # e.g., "S2E4B15" or None if ongoing


@dataclass
class SourceLocation:
    """Tracks where an element is referenced in source files."""
    file: str           # e.g., "script.json"
    path: str           # e.g., "episodes[0].scenes[2].content"
    span: tuple = (0, 0)  # Character positions [start, end]


@dataclass
class NodeData:
    """Complete data structure for a story element node."""
    id: str                                     # e.g., "◉:a4f2b1"
    type: str                                   # e.g., "char_major"
    name: str                                   # e.g., "Marcus"
    display_name: str                           # e.g., "Marcus Thorne"
    color_hex: str                              # e.g., "#a4f2b1"
    created_at: datetime = field(default_factory=datetime.now)
    updated_at: datetime = field(default_factory=datetime.now)
    temporal_range: TemporalRange = field(default_factory=TemporalRange)
    states: Dict[str, List[str]] = field(default_factory=dict)  # temporal -> states
    importance_score: float = 0.0               # PageRank derived, 0.0-1.0
    embedding: List[float] = field(default_factory=list)
    world_bible_ref: Optional[str] = None       # JSON path in world_bible.json
    source_locations: List[SourceLocation] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict:
        """Convert to dictionary for serialization."""
        return {
            "id": self.id,
            "type": self.type,
            "name": self.name,
            "display_name": self.display_name,
            "color_hex": self.color_hex,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
            "temporal_range": {
                "first_appearance": self.temporal_range.first_appearance,
                "last_appearance": self.temporal_range.last_appearance,
            },
            "states": self.states,
            "importance_score": self.importance_score,
            "world_bible_ref": self.world_bible_ref,
            "source_locations": [
                {"file": sl.file, "path": sl.path, "span": sl.span}
                for sl in self.source_locations
            ],
            "metadata": self.metadata,
        }


@dataclass
class EdgeData:
    """Complete data structure for a relationship edge."""
    source: str                     # e.g., "◉:a4f2b1"
    target: str                     # e.g., "◆:12ab4f"
    relation: str                   # e.g., "rel_acts"
    relation_symbol: str            # e.g., "→"
    weight: float = 1.0
    label: str = ""                 # Human readable, e.g., "discovers"
    temporal_range: TemporalRange = field(default_factory=TemporalRange)
    bidirectional: bool = False
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict:
        """Convert to dictionary for serialization."""
        return {
            "source": self.source,
            "target": self.target,
            "relation": self.relation,
            "relation_symbol": self.relation_symbol,
            "weight": self.weight,
            "label": self.label,
            "temporal_range": {
                "start": self.temporal_range.first_appearance,
                "end": self.temporal_range.last_appearance,
            },
            "bidirectional": self.bidirectional,
            "metadata": self.metadata,
        }


class GraphCore:
    """
    Core graph structure for the Context Engine.
    Manages nodes, edges, and adjacency relationships.
    """

    def __init__(self):
        self._nodes: Dict[str, NodeData] = {}           # node_id -> NodeData
        self._edges: List[EdgeData] = []                 # All edges
        self._adjacency_out: Dict[str, Set[str]] = {}   # node_id -> set of target ids
        self._adjacency_in: Dict[str, Set[str]] = {}    # node_id -> set of source ids
        self._name_to_id: Dict[str, str] = {}           # name -> node_id (for lookup)

    @staticmethod
    def generate_node_id(element_type: str, name: str) -> str:
        """Generate a unique node ID from type and name."""
        symbol = get_element_symbol(element_type)
        hash_str = hashlib.md5(name.lower().encode()).hexdigest()[:6]
        return f"{symbol}:{hash_str}"

    @staticmethod
    def get_color_from_id(node_id: str) -> str:
        """Extract color hex from node ID hash."""
        if ":" in node_id:
            hash_part = node_id.split(":")[1]
            return f"#{hash_part}"
        return "#808080"

    def add_node(self, node: NodeData) -> str:
        """Add a node to the graph. Returns the node ID."""
        self._nodes[node.id] = node
        self._name_to_id[node.name.lower()] = node.id
        
        # Initialize adjacency sets
        if node.id not in self._adjacency_out:
            self._adjacency_out[node.id] = set()
        if node.id not in self._adjacency_in:
            self._adjacency_in[node.id] = set()
        
        return node.id

    def get_node(self, node_id: str) -> Optional[NodeData]:
        """Get a node by ID."""
        return self._nodes.get(node_id)

    def get_node_by_name(self, name: str) -> Optional[NodeData]:
        """Get a node by name (case-insensitive)."""
        node_id = self._name_to_id.get(name.lower())
        return self._nodes.get(node_id) if node_id else None

    def update_node(self, node_id: str, **updates) -> bool:
        """Update node properties. Returns True if successful."""
        node = self._nodes.get(node_id)
        if not node:
            return False
        for key, value in updates.items():
            if hasattr(node, key):
                setattr(node, key, value)
        node.updated_at = datetime.now()
        return True

    def remove_node(self, node_id: str) -> bool:
        """Remove a node and all its edges."""
        if node_id not in self._nodes:
            return False
        node = self._nodes.pop(node_id)
        self._name_to_id.pop(node.name.lower(), None)
        # Remove edges
        self._edges = [e for e in self._edges if e.source != node_id and e.target != node_id]
        # Clean adjacency
        self._adjacency_out.pop(node_id, None)
        self._adjacency_in.pop(node_id, None)
        for adj_set in self._adjacency_out.values():
            adj_set.discard(node_id)
        for adj_set in self._adjacency_in.values():
            adj_set.discard(node_id)
        return True

    def add_edge(self, edge: EdgeData) -> bool:
        """Add an edge to the graph."""
        # Validate nodes exist
        if edge.source not in self._nodes or edge.target not in self._nodes:
            return False

        self._edges.append(edge)
        self._adjacency_out[edge.source].add(edge.target)
        self._adjacency_in[edge.target].add(edge.source)

        # Handle bidirectional edges
        if edge.bidirectional:
            self._adjacency_out[edge.target].add(edge.source)
            self._adjacency_in[edge.source].add(edge.target)

        return True

    def get_edges_from(self, node_id: str) -> List[EdgeData]:
        """Get all edges originating from a node."""
        return [e for e in self._edges if e.source == node_id]

    def get_edges_to(self, node_id: str) -> List[EdgeData]:
        """Get all edges pointing to a node."""
        return [e for e in self._edges if e.target == node_id]

    def get_edges_between(self, source_id: str, target_id: str) -> List[EdgeData]:
        """Get all edges between two nodes."""
        return [e for e in self._edges
                if (e.source == source_id and e.target == target_id) or
                   (e.bidirectional and e.source == target_id and e.target == source_id)]

    def get_neighbors(self, node_id: str, direction: str = "both") -> Set[str]:
        """Get neighboring node IDs."""
        if direction == "out":
            return self._adjacency_out.get(node_id, set()).copy()
        elif direction == "in":
            return self._adjacency_in.get(node_id, set()).copy()
        else:  # both
            out_set = self._adjacency_out.get(node_id, set())
            in_set = self._adjacency_in.get(node_id, set())
            return out_set | in_set

    def get_all_nodes(self) -> List[NodeData]:
        """Get all nodes in the graph."""
        return list(self._nodes.values())

    def get_all_edges(self) -> List[EdgeData]:
        """Get all edges in the graph."""
        return self._edges.copy()

    def get_nodes_by_type(self, element_type: str) -> List[NodeData]:
        """Get all nodes of a specific type."""
        return [n for n in self._nodes.values() if n.type == element_type]

    def node_count(self) -> int:
        """Get the number of nodes."""
        return len(self._nodes)

    def edge_count(self) -> int:
        """Get the number of edges."""
        return len(self._edges)

    def to_dict(self) -> dict:
        """Serialize the entire graph to a dictionary."""
        return {
            "nodes": [n.to_dict() for n in self._nodes.values()],
            "edges": [e.to_dict() for e in self._edges],
        }

    def clear(self) -> None:
        """Clear all nodes and edges."""
        self._nodes.clear()
        self._edges.clear()
        self._adjacency_out.clear()
        self._adjacency_in.clear()
        self._name_to_id.clear()

