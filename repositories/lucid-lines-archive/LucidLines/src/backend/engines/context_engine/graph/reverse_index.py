"""
Lucid Lines AI - Reverse Index
Maps source file locations to graph nodes for efficient updates.
"""

from dataclasses import dataclass, field
from typing import Dict, List, Set, Optional, Tuple
from collections import defaultdict


@dataclass
class SourceSpan:
    """Represents a span in a source file."""
    file: str           # e.g., "script.json"
    path: str           # JSON path, e.g., "episodes[0].scenes[2].content"
    start: int = 0      # Character offset start
    end: int = 0        # Character offset end
    
    def overlaps(self, other: "SourceSpan") -> bool:
        """Check if this span overlaps with another."""
        if self.file != other.file or self.path != other.path:
            return False
        return not (self.end <= other.start or self.start >= other.end)
    
    def contains(self, offset: int) -> bool:
        """Check if this span contains a character offset."""
        return self.start <= offset < self.end


class ReverseIndex:
    """
    Maps source file locations to graph nodes.
    Enables efficient updates when source content changes.
    """
    
    def __init__(self):
        # file -> path -> list of (span, node_id)
        self._file_index: Dict[str, Dict[str, List[Tuple[SourceSpan, str]]]] = defaultdict(
            lambda: defaultdict(list)
        )
        
        # node_id -> list of source spans
        self._node_sources: Dict[str, List[SourceSpan]] = defaultdict(list)
    
    def add_mapping(self, node_id: str, span: SourceSpan) -> None:
        """Add a mapping from a source span to a node."""
        self._file_index[span.file][span.path].append((span, node_id))
        self._node_sources[node_id].append(span)
    
    def remove_node(self, node_id: str) -> None:
        """Remove all mappings for a node."""
        spans = self._node_sources.pop(node_id, [])
        
        for span in spans:
            path_entries = self._file_index[span.file][span.path]
            self._file_index[span.file][span.path] = [
                (s, nid) for s, nid in path_entries if nid != node_id
            ]
    
    def get_nodes_at(self, file: str, path: str, offset: int) -> Set[str]:
        """Get all nodes that have a source span containing the offset."""
        result = set()
        
        for span, node_id in self._file_index[file][path]:
            if span.contains(offset):
                result.add(node_id)
        
        return result
    
    def get_nodes_in_file(self, file: str) -> Set[str]:
        """Get all nodes referenced in a file."""
        result = set()
        
        for path_entries in self._file_index[file].values():
            for _, node_id in path_entries:
                result.add(node_id)
        
        return result
    
    def get_nodes_at_path(self, file: str, path: str) -> Set[str]:
        """Get all nodes at a specific JSON path."""
        return {node_id for _, node_id in self._file_index[file][path]}
    
    def get_affected_nodes(self, file: str, path: str, start: int, end: int) -> Set[str]:
        """Get all nodes affected by a change in a span."""
        change_span = SourceSpan(file=file, path=path, start=start, end=end)
        result = set()
        
        for span, node_id in self._file_index[file][path]:
            if span.overlaps(change_span):
                result.add(node_id)
        
        return result
    
    def get_sources_for_node(self, node_id: str) -> List[SourceSpan]:
        """Get all source spans for a node."""
        return self._node_sources.get(node_id, []).copy()
    
    def update_spans_after_edit(
        self,
        file: str,
        path: str,
        edit_start: int,
        old_length: int,
        new_length: int
    ) -> None:
        """
        Update span offsets after an edit.
        Shifts spans that come after the edit point.
        """
        delta = new_length - old_length
        edit_end = edit_start + old_length
        
        for span, _ in self._file_index[file][path]:
            if span.start >= edit_end:
                # Span is entirely after the edit - shift it
                span.start += delta
                span.end += delta
            elif span.end > edit_start:
                # Span overlaps with edit - adjust end
                span.end = max(span.start, span.end + delta)
    
    def clear_file(self, file: str) -> Set[str]:
        """Clear all mappings for a file. Returns affected node IDs."""
        affected = self.get_nodes_in_file(file)
        
        # Remove from node sources
        for node_id in affected:
            self._node_sources[node_id] = [
                s for s in self._node_sources[node_id] if s.file != file
            ]
        
        # Clear file index
        self._file_index.pop(file, None)
        
        return affected
    
    def clear(self) -> None:
        """Clear all mappings."""
        self._file_index.clear()
        self._node_sources.clear()

