"""
Lucid Lines AI - Embedding Manager
Manages semantic embeddings for story elements.
"""

import logging
import hashlib
from typing import Dict, List, Optional, Any
from pathlib import Path
import json

logger = logging.getLogger(__name__)


class EmbeddingManager:
    """
    Manages semantic embeddings for story elements.
    Enables similarity search and semantic clustering.
    """
    
    def __init__(self, cache_dir: Optional[Path] = None):
        self.cache_dir = cache_dir or Path("data/embeddings")
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.embeddings: Dict[str, List[float]] = {}
        self._embedding_dim = 384  # Default dimension
    
    async def get_embedding(
        self,
        text: str,
        llm_handler: Any = None
    ) -> List[float]:
        """
        Get embedding for text, using cache if available.
        Falls back to simple hash-based embedding if no LLM available.
        """
        # Check cache
        cache_key = self._get_cache_key(text)
        if cache_key in self.embeddings:
            return self.embeddings[cache_key]
        
        # Try to load from disk cache
        cached = self._load_from_cache(cache_key)
        if cached:
            self.embeddings[cache_key] = cached
            return cached
        
        # Generate embedding
        if llm_handler and hasattr(llm_handler, 'get_embedding'):
            embedding = await llm_handler.get_embedding(text)
        else:
            # Fallback: simple hash-based pseudo-embedding
            embedding = self._generate_pseudo_embedding(text)
        
        # Cache the result
        self.embeddings[cache_key] = embedding
        self._save_to_cache(cache_key, embedding)
        
        return embedding
    
    def compute_similarity(
        self,
        embedding1: List[float],
        embedding2: List[float]
    ) -> float:
        """Compute cosine similarity between two embeddings."""
        if len(embedding1) != len(embedding2):
            return 0.0
        
        dot_product = sum(a * b for a, b in zip(embedding1, embedding2))
        norm1 = sum(a * a for a in embedding1) ** 0.5
        norm2 = sum(b * b for b in embedding2) ** 0.5
        
        if norm1 == 0 or norm2 == 0:
            return 0.0
        
        return dot_product / (norm1 * norm2)
    
    async def find_similar(
        self,
        query_text: str,
        candidates: Dict[str, str],  # id -> text
        top_k: int = 5,
        llm_handler: Any = None
    ) -> List[tuple]:
        """
        Find most similar items to query.
        Returns list of (id, similarity_score) tuples.
        """
        query_embedding = await self.get_embedding(query_text, llm_handler)
        
        similarities = []
        for item_id, item_text in candidates.items():
            item_embedding = await self.get_embedding(item_text, llm_handler)
            similarity = self.compute_similarity(query_embedding, item_embedding)
            similarities.append((item_id, similarity))
        
        # Sort by similarity descending
        similarities.sort(key=lambda x: x[1], reverse=True)
        
        return similarities[:top_k]
    
    async def cluster_by_similarity(
        self,
        items: Dict[str, str],  # id -> text
        threshold: float = 0.7,
        llm_handler: Any = None
    ) -> List[List[str]]:
        """
        Cluster items by semantic similarity.
        Returns list of clusters (each cluster is a list of IDs).
        """
        if not items:
            return []
        
        # Get all embeddings
        embeddings = {}
        for item_id, text in items.items():
            embeddings[item_id] = await self.get_embedding(text, llm_handler)
        
        # Simple greedy clustering
        clusters = []
        assigned = set()
        
        for item_id in items:
            if item_id in assigned:
                continue
            
            # Start new cluster
            cluster = [item_id]
            assigned.add(item_id)
            
            # Find similar items
            for other_id in items:
                if other_id in assigned:
                    continue
                
                similarity = self.compute_similarity(
                    embeddings[item_id],
                    embeddings[other_id]
                )
                
                if similarity >= threshold:
                    cluster.append(other_id)
                    assigned.add(other_id)
            
            clusters.append(cluster)
        
        return clusters
    
    def _get_cache_key(self, text: str) -> str:
        """Generate cache key for text."""
        return hashlib.md5(text.encode()).hexdigest()
    
    def _generate_pseudo_embedding(self, text: str) -> List[float]:
        """Generate a pseudo-embedding based on text hash."""
        # This is a fallback when no real embedding model is available
        # Uses hash to create deterministic pseudo-embedding
        import random
        
        # Seed random with text hash for determinism
        seed = int(hashlib.md5(text.encode()).hexdigest(), 16) % (2**32)
        rng = random.Random(seed)
        
        # Generate pseudo-embedding
        embedding = [rng.gauss(0, 1) for _ in range(self._embedding_dim)]
        
        # Normalize
        norm = sum(x * x for x in embedding) ** 0.5
        if norm > 0:
            embedding = [x / norm for x in embedding]
        
        return embedding
    
    def _load_from_cache(self, cache_key: str) -> Optional[List[float]]:
        """Load embedding from disk cache."""
        cache_file = self.cache_dir / f"{cache_key}.json"
        if cache_file.exists():
            try:
                with open(cache_file, 'r') as f:
                    return json.load(f)
            except Exception as e:
                logger.warning(f"Failed to load cached embedding: {e}")
        return None
    
    def _save_to_cache(self, cache_key: str, embedding: List[float]) -> None:
        """Save embedding to disk cache."""
        cache_file = self.cache_dir / f"{cache_key}.json"
        try:
            with open(cache_file, 'w') as f:
                json.dump(embedding, f)
        except Exception as e:
            logger.warning(f"Failed to cache embedding: {e}")

