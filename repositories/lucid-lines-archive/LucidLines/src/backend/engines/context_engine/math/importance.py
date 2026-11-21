"""
Lucid Lines AI - Importance Scorer
Calculates narrative importance scores for story elements.
"""

import logging
from typing import Dict, List, Any, Optional
from dataclasses import dataclass

from .pagerank import PageRankCalculator
from .embeddings import EmbeddingManager

logger = logging.getLogger(__name__)


@dataclass
class ImportanceFactors:
    """Factors contributing to importance score."""
    pagerank: float = 0.0
    connection_count: float = 0.0
    temporal_presence: float = 0.0
    type_weight: float = 0.0
    semantic_centrality: float = 0.0


class ImportanceScorer:
    """
    Calculates comprehensive importance scores for story elements.
    Combines multiple factors: PageRank, connections, temporal presence, etc.
    """
    
    # Type weights - major elements are inherently more important
    TYPE_WEIGHTS = {
        "char_major": 1.0,
        "char_support": 0.7,
        "char_minor": 0.4,
        "loc_major": 0.8,
        "loc_minor": 0.4,
        "plot_critical": 1.0,
        "plot_major": 0.8,
        "plot_minor": 0.5,
        "arc_main": 0.9,
        "arc_sub": 0.6,
        "faction": 0.7,
        "prop_major": 0.6,
        "prop_minor": 0.3,
    }
    
    # Factor weights for final score calculation
    FACTOR_WEIGHTS = {
        "pagerank": 0.35,
        "connection_count": 0.20,
        "temporal_presence": 0.15,
        "type_weight": 0.20,
        "semantic_centrality": 0.10,
    }
    
    def __init__(self):
        self.pagerank_calc = PageRankCalculator()
        self.embedding_manager = EmbeddingManager()
    
    def calculate_scores(
        self,
        nodes: Dict[str, Dict[str, Any]],
        edges: List[Dict[str, Any]],
        temporal_data: Optional[Dict[str, List[str]]] = None
    ) -> Dict[str, float]:
        """
        Calculate importance scores for all nodes.
        
        Args:
            nodes: Dictionary of node_id -> node_data
            edges: List of edge dictionaries
            temporal_data: Optional dict of node_id -> list of temporal markers
            
        Returns:
            Dictionary of node_id -> importance score (0-1)
        """
        if not nodes:
            return {}
        
        # Calculate PageRank
        node_ids = list(nodes.keys())
        edge_tuples = [
            (e["source"], e["target"], e.get("weight", 1.0))
            for e in edges
            if e["source"] in nodes and e["target"] in nodes
        ]
        
        pagerank_scores = self.pagerank_calc.calculate(node_ids, edge_tuples)
        
        # Calculate connection counts
        connection_counts = self._calculate_connection_counts(node_ids, edges)
        
        # Calculate temporal presence
        temporal_scores = self._calculate_temporal_presence(
            node_ids, temporal_data or {}
        )
        
        # Calculate final scores
        final_scores = {}
        
        for node_id in node_ids:
            node_data = nodes[node_id]
            node_type = node_data.get("type", "char_minor")
            
            factors = ImportanceFactors(
                pagerank=pagerank_scores.get(node_id, 0.0),
                connection_count=connection_counts.get(node_id, 0.0),
                temporal_presence=temporal_scores.get(node_id, 0.0),
                type_weight=self.TYPE_WEIGHTS.get(node_type, 0.5),
                semantic_centrality=0.5,  # Default, can be computed with embeddings
            )
            
            final_scores[node_id] = self._compute_weighted_score(factors)
        
        # Normalize to 0-1 range
        if final_scores:
            max_score = max(final_scores.values())
            if max_score > 0:
                final_scores = {k: v / max_score for k, v in final_scores.items()}
        
        return final_scores
    
    def _calculate_connection_counts(
        self,
        node_ids: List[str],
        edges: List[Dict[str, Any]]
    ) -> Dict[str, float]:
        """Calculate normalized connection counts."""
        counts = {node_id: 0 for node_id in node_ids}
        
        for edge in edges:
            source = edge.get("source")
            target = edge.get("target")
            if source in counts:
                counts[source] += 1
            if target in counts:
                counts[target] += 1
        
        # Normalize
        max_count = max(counts.values()) if counts else 1
        if max_count > 0:
            counts = {k: v / max_count for k, v in counts.items()}
        
        return counts
    
    def _calculate_temporal_presence(
        self,
        node_ids: List[str],
        temporal_data: Dict[str, List[str]]
    ) -> Dict[str, float]:
        """Calculate temporal presence scores."""
        scores = {}
        
        max_presence = 0
        for node_id in node_ids:
            markers = temporal_data.get(node_id, [])
            presence = len(markers)
            scores[node_id] = presence
            max_presence = max(max_presence, presence)
        
        # Normalize
        if max_presence > 0:
            scores = {k: v / max_presence for k, v in scores.items()}
        else:
            scores = {k: 0.5 for k in node_ids}  # Default if no temporal data
        
        return scores
    
    def _compute_weighted_score(self, factors: ImportanceFactors) -> float:
        """Compute final weighted importance score."""
        score = (
            self.FACTOR_WEIGHTS["pagerank"] * factors.pagerank +
            self.FACTOR_WEIGHTS["connection_count"] * factors.connection_count +
            self.FACTOR_WEIGHTS["temporal_presence"] * factors.temporal_presence +
            self.FACTOR_WEIGHTS["type_weight"] * factors.type_weight +
            self.FACTOR_WEIGHTS["semantic_centrality"] * factors.semantic_centrality
        )
        return score
    
    def get_importance_breakdown(
        self,
        node_id: str,
        nodes: Dict[str, Dict[str, Any]],
        edges: List[Dict[str, Any]],
        temporal_data: Optional[Dict[str, List[str]]] = None
    ) -> ImportanceFactors:
        """Get detailed breakdown of importance factors for a node."""
        if node_id not in nodes:
            return ImportanceFactors()
        
        # Calculate all factors
        node_ids = list(nodes.keys())
        edge_tuples = [
            (e["source"], e["target"], e.get("weight", 1.0))
            for e in edges
        ]
        
        pagerank_scores = self.pagerank_calc.calculate(node_ids, edge_tuples)
        connection_counts = self._calculate_connection_counts(node_ids, edges)
        temporal_scores = self._calculate_temporal_presence(
            node_ids, temporal_data or {}
        )
        
        node_data = nodes[node_id]
        node_type = node_data.get("type", "char_minor")
        
        return ImportanceFactors(
            pagerank=pagerank_scores.get(node_id, 0.0),
            connection_count=connection_counts.get(node_id, 0.0),
            temporal_presence=temporal_scores.get(node_id, 0.0),
            type_weight=self.TYPE_WEIGHTS.get(node_type, 0.5),
            semantic_centrality=0.5,
        )

