#!/usr/bin/env python3
"""Context Engine - Intelligent code retrieval and context management.

Provides semantic search, code analysis, and context-aware retrieval
similar to Augment's context engine.
"""

from typing import Dict, List, Any, Optional
from datetime import datetime
from collections import OrderedDict
import json

from context_indexer import CodeIndexer, CodeElement
from semantic_search import SemanticSearch, SearchResult


class ContextCache:
    """LRU cache for context retrieval."""

    def __init__(self, max_size: int = 1000):
        self.max_size = max_size
        self.cache: OrderedDict = OrderedDict()
        self.hits = 0
        self.misses = 0

    def get(self, key: str) -> Optional[Any]:
        """Get value from cache."""
        if key in self.cache:
            self.hits += 1
            self.cache.move_to_end(key)
            return self.cache[key]
        self.misses += 1
        return None

    def put(self, key: str, value: Any) -> None:
        """Put value in cache."""
        if key in self.cache:
            self.cache.move_to_end(key)
        self.cache[key] = value
        if len(self.cache) > self.max_size:
            self.cache.popitem(last=False)

    def clear(self) -> None:
        """Clear cache."""
        self.cache.clear()
        self.hits = 0
        self.misses = 0

    def get_stats(self) -> Dict[str, Any]:
        """Get cache statistics."""
        total = self.hits + self.misses
        hit_rate = self.hits / total if total > 0 else 0
        return {
            "hits": self.hits,
            "misses": self.misses,
            "hit_rate": hit_rate,
            "size": len(self.cache)
        }


class ContextEngine:
    """Main context engine for intelligent code retrieval."""

    def __init__(self, workspace_root: str = ".", verbose: bool = False):
        self.workspace_root = workspace_root
        self.verbose = verbose
        
        # Components
        self.indexer = CodeIndexer(workspace_root, verbose=verbose)
        self.search = SemanticSearch(verbose=verbose)
        self.cache = ContextCache(max_size=1000)
        
        # State
        self.indexed = False
        self.index_time: Optional[str] = None

    def initialize(self) -> Dict[str, Any]:
        """Initialize the context engine."""
        if self.verbose:
            print("🚀 Initializing Context Engine")

        # Index workspace
        index = self.indexer.index_workspace()
        self.search.set_index(index)
        self.indexed = True
        self.index_time = datetime.now().isoformat()

        stats = self.indexer.get_statistics()
        if self.verbose:
            print(f"✅ Context Engine initialized")
            print(f"   Files: {stats['total_files']}")
            print(f"   Functions: {stats['total_functions']}")
            print(f"   Classes: {stats['total_classes']}")

        return stats

    def search_code(self, query: str, top_k: int = 5) -> List[SearchResult]:
        """Search for relevant code."""
        cache_key = f"search:{query}:{top_k}"
        cached = self.cache.get(cache_key)
        if cached:
            return cached

        results = self.search.search(query, top_k=top_k)
        self.cache.put(cache_key, results)

        return results

    def get_context(self, query: str, max_tokens: int = 4000) -> Dict[str, Any]:
        """Get context for a query."""
        cache_key = f"context:{query}:{max_tokens}"
        cached = self.cache.get(cache_key)
        if cached:
            return cached

        # Search for relevant code
        results = self.search_code(query, top_k=10)

        # Build context
        context = {
            "query": query,
            "timestamp": datetime.now().isoformat(),
            "results": [r.to_dict() for r in results],
            "total_results": len(results),
            "token_estimate": sum(
                len(r.code_element.name.split()) + 
                len(r.code_element.docstring.split())
                for r in results
            )
        }

        self.cache.put(cache_key, context)
        return context

    def get_code_element(self, name: str) -> Optional[CodeElement]:
        """Get a specific code element by name."""
        results = self.indexer.search_by_name(name)
        return results[0] if results else None

    def get_file_context(self, file_path: str) -> Optional[Dict[str, Any]]:
        """Get context for a specific file."""
        cache_key = f"file:{file_path}"
        cached = self.cache.get(cache_key)
        if cached:
            return cached

        file_index = self.indexer.get_file_index(file_path)
        if not file_index:
            return None

        context = {
            "file_path": file_path,
            "functions": [f.to_dict() for f in file_index.functions],
            "classes": [c.to_dict() for c in file_index.classes],
            "imports": [i.to_dict() for i in file_index.imports],
            "file_size": file_index.file_size,
            "line_count": file_index.line_count
        }

        self.cache.put(cache_key, context)
        return context

    def get_related_code(self, code_element: CodeElement, max_results: int = 5) -> List[SearchResult]:
        """Get code related to a specific element."""
        query = f"{code_element.name} {code_element.docstring}"
        return self.search_code(query, top_k=max_results)

    def get_statistics(self) -> Dict[str, Any]:
        """Get engine statistics."""
        indexer_stats = self.indexer.get_statistics()
        cache_stats = self.cache.get_stats()

        return {
            "indexer": indexer_stats,
            "cache": cache_stats,
            "indexed": self.indexed,
            "index_time": self.index_time
        }

    def refresh_index(self) -> Dict[str, Any]:
        """Refresh the code index."""
        if self.verbose:
            print("🔄 Refreshing index")

        self.cache.clear()
        return self.initialize()

    def get_summary(self) -> str:
        """Get a summary of the context engine."""
        stats = self.get_statistics()
        indexer = stats["indexer"]
        cache = stats["cache"]

        summary = f"""
Context Engine Summary:
  Files Indexed: {indexer['total_files']}
  Functions: {indexer['total_functions']}
  Classes: {indexer['total_classes']}
  Total Lines: {indexer['total_lines']}
  Cache Hit Rate: {cache['hit_rate']:.1%}
  Cache Size: {cache['size']}/{self.cache.max_size}
"""
        return summary

    # =========================================================================
    # CHUNK-AWARE RETRIEVAL METHODS
    # =========================================================================

    def get_chunk_context(
        self,
        query: str,
        chunk_id: str,
        section: str = "",
        max_tokens: int = 1500,
        include_previous_chunks: bool = True
    ) -> Dict[str, Any]:
        """Get context scoped to a specific chunk's needs.

        Provides smaller, focused context slices for chunk-based document building.

        Args:
            query: The context query
            chunk_id: ID of the chunk being generated
            section: Document section being worked on
            max_tokens: Maximum tokens for context (smaller for chunks)
            include_previous_chunks: Whether to include context from previous chunks

        Returns:
            Context dictionary with chunk-scoped results
        """
        cache_key = f"chunk_context:{chunk_id}:{query}:{max_tokens}"
        cached = self.cache.get(cache_key)
        if cached:
            return cached

        # Build section-aware query
        section_query = f"{section}: {query}" if section else query

        # Get fewer results for chunk context (smaller scope)
        results = self.search_code(section_query, top_k=5)

        # Estimate tokens and trim if needed
        context_items = []
        current_tokens = 0

        for result in results:
            item_tokens = self._estimate_result_tokens(result)
            if current_tokens + item_tokens <= max_tokens:
                context_items.append(result.to_dict())
                current_tokens += item_tokens
            else:
                break

        context = {
            "query": query,
            "chunk_id": chunk_id,
            "section": section,
            "timestamp": datetime.now().isoformat(),
            "results": context_items,
            "total_results": len(context_items),
            "token_estimate": current_tokens,
            "max_tokens": max_tokens
        }

        self.cache.put(cache_key, context)
        return context

    def get_section_context(
        self,
        section: str,
        document_type: str = "",
        max_tokens: int = 2000
    ) -> Dict[str, Any]:
        """Get context for an entire document section.

        Retrieves relevant context for building a specific section of a document.

        Args:
            section: Section name (e.g., "characters", "locations", "plot")
            document_type: Type of document being built
            max_tokens: Maximum tokens for context

        Returns:
            Section-scoped context dictionary
        """
        cache_key = f"section_context:{section}:{document_type}:{max_tokens}"
        cached = self.cache.get(cache_key)
        if cached:
            return cached

        # Build section-specific query
        query = f"{document_type} {section}" if document_type else section

        # Get results
        results = self.search_code(query, top_k=8)

        # Build context with token budgeting
        context_items = []
        current_tokens = 0

        for result in results:
            item_tokens = self._estimate_result_tokens(result)
            if current_tokens + item_tokens <= max_tokens:
                context_items.append(result.to_dict())
                current_tokens += item_tokens

        context = {
            "section": section,
            "document_type": document_type,
            "timestamp": datetime.now().isoformat(),
            "results": context_items,
            "total_results": len(context_items),
            "token_estimate": current_tokens,
            "max_tokens": max_tokens
        }

        self.cache.put(cache_key, context)
        return context

    def get_previous_chunk_context(
        self,
        chunk_ids: List[str],
        max_tokens: int = 1000
    ) -> Dict[str, Any]:
        """Get context from previously generated chunks.

        Enables continuity between chunks by providing context from earlier chunks.

        Args:
            chunk_ids: List of previous chunk IDs to retrieve context from
            max_tokens: Maximum tokens for context

        Returns:
            Context from previous chunks
        """
        cache_key = f"prev_chunks:{':'.join(chunk_ids[:5])}:{max_tokens}"
        cached = self.cache.get(cache_key)
        if cached:
            return cached

        # This would integrate with ChunkManager to retrieve actual chunk content
        # For now, return a placeholder structure
        context = {
            "previous_chunk_ids": chunk_ids,
            "timestamp": datetime.now().isoformat(),
            "chunk_summaries": [],  # Would be populated by ChunkManager
            "token_estimate": 0,
            "max_tokens": max_tokens
        }

        self.cache.put(cache_key, context)
        return context

    def _estimate_result_tokens(self, result: SearchResult) -> int:
        """Estimate token count for a search result."""
        # Rough estimate: ~4 chars per token
        text_length = (
            len(result.code_element.name) +
            len(result.code_element.docstring) +
            len(str(result.code_element.file_path))
        )
        return text_length // 4 + 10  # Add buffer for formatting


# Example usage
if __name__ == "__main__":
    # Create context engine
    engine = ContextEngine(workspace_root=".", verbose=True)
    
    # Initialize
    stats = engine.initialize()
    
    # Search for code
    print("\n" + "="*60)
    print("SEARCHING FOR: 'task execution'")
    print("="*60)
    results = engine.search_code("task execution", top_k=3)
    for result in results:
        print(f"\n✓ {result.code_element.name} ({result.code_element.type})")
        print(f"  Score: {result.relevance_score:.2f}")
        print(f"  Match: {result.match_type}")
        print(f"  File: {result.code_element.file_path}")
    
    # Get context
    print("\n" + "="*60)
    print("GETTING CONTEXT FOR: 'reasoning and planning'")
    print("="*60)
    context = engine.get_context("reasoning and planning")
    print(f"Found {context['total_results']} relevant code elements")
    
    # Print summary
    print("\n" + "="*60)
    print("ENGINE SUMMARY")
    print("="*60)
    print(engine.get_summary())

