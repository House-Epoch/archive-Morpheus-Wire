"""
Lucid Lines AI - Temporal Index
Tracks story elements across narrative time (series/season/episode/beat).
"""

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Tuple
from collections import defaultdict


@dataclass
class TemporalPosition:
    """Represents a position in narrative time."""
    series: int = 1
    season: int = 1
    episode: int = 1
    beat: int = 1
    
    def to_string(self) -> str:
        """Convert to string format: S{series}E{episode}B{beat}"""
        return f"S{self.series}E{self.episode}B{self.beat}"
    
    @classmethod
    def from_string(cls, pos_str: str) -> "TemporalPosition":
        """Parse from string format."""
        match = re.match(r'S(\d+)E(\d+)B(\d+)', pos_str)
        if match:
            return cls(
                series=int(match.group(1)),
                episode=int(match.group(2)),
                beat=int(match.group(3))
            )
        return cls()
    
    def to_tuple(self) -> Tuple[int, int, int, int]:
        """Convert to sortable tuple."""
        return (self.series, self.season, self.episode, self.beat)
    
    def __lt__(self, other: "TemporalPosition") -> bool:
        return self.to_tuple() < other.to_tuple()
    
    def __le__(self, other: "TemporalPosition") -> bool:
        return self.to_tuple() <= other.to_tuple()
    
    def __eq__(self, other: object) -> bool:
        if not isinstance(other, TemporalPosition):
            return False
        return self.to_tuple() == other.to_tuple()
    
    def __hash__(self) -> int:
        return hash(self.to_tuple())


@dataclass
class TemporalState:
    """State of an element at a specific temporal position."""
    position: TemporalPosition
    states: List[str] = field(default_factory=list)  # e.g., ["injured", "suspicious"]
    notes: str = ""


class TemporalIndex:
    """
    Indexes story elements by their temporal positions.
    Enables queries like "who was present in S1E3?" or "what was Marcus's state at beat 15?"
    """
    
    def __init__(self):
        # position_string -> set of node_ids present at that position
        self._position_to_nodes: Dict[str, Set[str]] = defaultdict(set)
        
        # node_id -> list of temporal states
        self._node_states: Dict[str, List[TemporalState]] = defaultdict(list)
        
        # node_id -> (first_position, last_position)
        self._node_ranges: Dict[str, Tuple[TemporalPosition, Optional[TemporalPosition]]] = {}
    
    def add_presence(self, node_id: str, position: TemporalPosition) -> None:
        """Record that a node is present at a temporal position."""
        pos_str = position.to_string()
        self._position_to_nodes[pos_str].add(node_id)
        
        # Update range
        if node_id not in self._node_ranges:
            self._node_ranges[node_id] = (position, None)
        else:
            first, last = self._node_ranges[node_id]
            if position < first:
                first = position
            if last is None or position > last:
                last = position
            self._node_ranges[node_id] = (first, last)
    
    def add_state(self, node_id: str, state: TemporalState) -> None:
        """Add a state for a node at a specific position."""
        self._node_states[node_id].append(state)
        # Sort by position
        self._node_states[node_id].sort(key=lambda s: s.position.to_tuple())
        # Also record presence
        self.add_presence(node_id, state.position)
    
    def get_nodes_at(self, position: TemporalPosition) -> Set[str]:
        """Get all nodes present at a specific position."""
        return self._position_to_nodes.get(position.to_string(), set()).copy()
    
    def get_state_at(self, node_id: str, position: TemporalPosition) -> Optional[TemporalState]:
        """Get the state of a node at or before a specific position."""
        states = self._node_states.get(node_id, [])
        
        # Find the most recent state at or before the position
        result = None
        for state in states:
            if state.position <= position:
                result = state
            else:
                break
        
        return result
    
    def get_range(self, node_id: str) -> Optional[Tuple[TemporalPosition, Optional[TemporalPosition]]]:
        """Get the temporal range of a node."""
        return self._node_ranges.get(node_id)
    
    def get_nodes_in_range(
        self,
        start: TemporalPosition,
        end: TemporalPosition
    ) -> Set[str]:
        """Get all nodes present within a temporal range."""
        result = set()
        
        for node_id, (first, last) in self._node_ranges.items():
            # Check if ranges overlap
            node_end = last or first
            if first <= end and node_end >= start:
                result.add(node_id)
        
        return result
    
    def get_all_states(self, node_id: str) -> List[TemporalState]:
        """Get all temporal states for a node."""
        return self._node_states.get(node_id, []).copy()
    
    def clear(self) -> None:
        """Clear all temporal data."""
        self._position_to_nodes.clear()
        self._node_states.clear()
        self._node_ranges.clear()

