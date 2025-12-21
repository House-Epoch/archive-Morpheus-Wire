"""
Lucid Lines AI - PageRank Calculator
Calculates importance scores for nodes based on graph structure.
"""

import logging
from typing import Dict, List, Optional, Tuple
from collections import defaultdict

logger = logging.getLogger(__name__)


class PageRankCalculator:
    """
    Calculates PageRank scores for story elements.
    Used to determine narrative importance based on connections.
    """
    
    def __init__(
        self,
        damping_factor: float = 0.85,
        max_iterations: int = 100,
        convergence_threshold: float = 1e-6
    ):
        self.damping_factor = damping_factor
        self.max_iterations = max_iterations
        self.convergence_threshold = convergence_threshold
    
    def calculate(
        self,
        nodes: List[str],
        edges: List[Tuple[str, str, float]]
    ) -> Dict[str, float]:
        """
        Calculate PageRank scores for all nodes.
        
        Args:
            nodes: List of node IDs
            edges: List of (source, target, weight) tuples
            
        Returns:
            Dictionary mapping node IDs to PageRank scores
        """
        if not nodes:
            return {}
        
        n = len(nodes)
        
        # Initialize scores uniformly
        scores = {node: 1.0 / n for node in nodes}
        
        # Build adjacency lists
        outgoing = defaultdict(list)  # node -> [(target, weight)]
        incoming = defaultdict(list)  # node -> [(source, weight)]
        out_weights = defaultdict(float)  # node -> total outgoing weight
        
        for source, target, weight in edges:
            if source in scores and target in scores:
                outgoing[source].append((target, weight))
                incoming[target].append((source, weight))
                out_weights[source] += weight
        
        # Iterative calculation
        for iteration in range(self.max_iterations):
            new_scores = {}
            max_diff = 0.0
            
            for node in nodes:
                # Calculate incoming score contribution
                incoming_score = 0.0
                for source, weight in incoming[node]:
                    if out_weights[source] > 0:
                        contribution = scores[source] * weight / out_weights[source]
                        incoming_score += contribution
                
                # Apply damping factor
                new_score = (
                    (1 - self.damping_factor) / n +
                    self.damping_factor * incoming_score
                )
                
                new_scores[node] = new_score
                max_diff = max(max_diff, abs(new_score - scores[node]))
            
            scores = new_scores
            
            # Check convergence
            if max_diff < self.convergence_threshold:
                logger.debug(f"PageRank converged after {iteration + 1} iterations")
                break
        
        # Normalize scores to sum to 1
        total = sum(scores.values())
        if total > 0:
            scores = {k: v / total for k, v in scores.items()}
        
        return scores
    
    def get_top_nodes(
        self,
        scores: Dict[str, float],
        n: int = 10
    ) -> List[Tuple[str, float]]:
        """Get the top N nodes by PageRank score."""
        sorted_nodes = sorted(
            scores.items(),
            key=lambda x: x[1],
            reverse=True
        )
        return sorted_nodes[:n]
    
    def calculate_personalized(
        self,
        nodes: List[str],
        edges: List[Tuple[str, str, float]],
        seed_nodes: List[str],
        seed_weight: float = 0.5
    ) -> Dict[str, float]:
        """
        Calculate personalized PageRank from seed nodes.
        Useful for finding nodes related to specific story elements.
        """
        if not nodes or not seed_nodes:
            return {}
        
        n = len(nodes)
        
        # Initialize with bias toward seed nodes
        scores = {}
        seed_set = set(seed_nodes)
        for node in nodes:
            if node in seed_set:
                scores[node] = seed_weight / len(seed_nodes)
            else:
                scores[node] = (1 - seed_weight) / (n - len(seed_nodes)) if n > len(seed_nodes) else 0
        
        # Build adjacency lists
        outgoing = defaultdict(list)
        incoming = defaultdict(list)
        out_weights = defaultdict(float)
        
        for source, target, weight in edges:
            if source in scores and target in scores:
                outgoing[source].append((target, weight))
                incoming[target].append((source, weight))
                out_weights[source] += weight
        
        # Personalization vector
        personalization = {}
        for node in nodes:
            if node in seed_set:
                personalization[node] = 1.0 / len(seed_nodes)
            else:
                personalization[node] = 0.0
        
        # Iterative calculation with personalization
        for iteration in range(self.max_iterations):
            new_scores = {}
            max_diff = 0.0
            
            for node in nodes:
                incoming_score = 0.0
                for source, weight in incoming[node]:
                    if out_weights[source] > 0:
                        contribution = scores[source] * weight / out_weights[source]
                        incoming_score += contribution
                
                new_score = (
                    (1 - self.damping_factor) * personalization[node] +
                    self.damping_factor * incoming_score
                )
                
                new_scores[node] = new_score
                max_diff = max(max_diff, abs(new_score - scores[node]))
            
            scores = new_scores
            
            if max_diff < self.convergence_threshold:
                break
        
        # Normalize
        total = sum(scores.values())
        if total > 0:
            scores = {k: v / total for k, v in scores.items()}
        
        return scores

