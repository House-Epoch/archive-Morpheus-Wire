#!/usr/bin/env python3
"""Semantic Search - Find relevant code using semantic understanding.

Provides natural language query processing and similarity-based code retrieval.
"""

from typing import List, Dict, Any, Tuple
from dataclasses import dataclass
import re
from collections import Counter
import math


@dataclass
class SearchResult:
    """Result of a semantic search."""
    code_element: Any  # CodeElement
    relevance_score: float
    match_type: str  # "name", "docstring", "semantic"
    explanation: str = ""

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "code_element": self.code_element.to_dict() if hasattr(self.code_element, 'to_dict') else str(self.code_element),
            "relevance_score": self.relevance_score,
            "match_type": self.match_type,
            "explanation": self.explanation
        }


class SemanticSearch:
    """Semantic search engine for code."""

    def __init__(self, verbose: bool = False):
        self.verbose = verbose
        self.index = None
        self.vocabulary: Dict[str, int] = {}
        self.embeddings: Dict[str, List[float]] = {}

    def set_index(self, index: Dict[str, Any]) -> None:
        """Set the code index to search."""
        self.index = index
        self._build_vocabulary()
        if self.verbose:
            print(f"📚 Semantic search ready with {len(self.vocabulary)} terms")

    def search(self, query: str, top_k: int = 5, threshold: float = 0.3) -> List[SearchResult]:
        """Search for relevant code."""
        if not self.index:
            return []

        if self.verbose:
            print(f"🔍 Searching for: {query}")

        results = []

        # Name-based search
        name_results = self._search_by_name(query)
        results.extend(name_results)

        # Docstring-based search
        docstring_results = self._search_by_docstring(query)
        results.extend(docstring_results)

        # Semantic search
        semantic_results = self._semantic_search(query)
        results.extend(semantic_results)

        # Remove duplicates and sort by relevance
        seen = set()
        unique_results = []
        for result in results:
            key = (result.code_element.name, result.code_element.file_path)
            if key not in seen:
                seen.add(key)
                unique_results.append(result)

        # Filter by threshold and sort
        filtered = [r for r in unique_results if r.relevance_score >= threshold]
        sorted_results = sorted(filtered, key=lambda r: r.relevance_score, reverse=True)

        if self.verbose:
            print(f"  Found {len(sorted_results)} results")

        return sorted_results[:top_k]

    def _search_by_name(self, query: str) -> List[SearchResult]:
        """Search by code element name."""
        results = []
        query_terms = query.lower().split()

        for file_index in self.index.values():
            for func in file_index.functions:
                score = self._name_similarity(query_terms, func.name)
                if score > 0:
                    results.append(SearchResult(
                        code_element=func,
                        relevance_score=score,
                        match_type="name",
                        explanation=f"Function name matches query"
                    ))

            for cls in file_index.classes:
                score = self._name_similarity(query_terms, cls.name)
                if score > 0:
                    results.append(SearchResult(
                        code_element=cls,
                        relevance_score=score,
                        match_type="name",
                        explanation=f"Class name matches query"
                    ))

        return results

    def _search_by_docstring(self, query: str) -> List[SearchResult]:
        """Search by docstring content."""
        results = []
        query_terms = set(query.lower().split())

        for file_index in self.index.values():
            for func in file_index.functions:
                if func.docstring:
                    score = self._text_similarity(query_terms, func.docstring)
                    if score > 0:
                        results.append(SearchResult(
                            code_element=func,
                            relevance_score=score * 0.8,  # Slightly lower than name match
                            match_type="docstring",
                            explanation=f"Docstring matches query"
                        ))

            for cls in file_index.classes:
                if cls.docstring:
                    score = self._text_similarity(query_terms, cls.docstring)
                    if score > 0:
                        results.append(SearchResult(
                            code_element=cls,
                            relevance_score=score * 0.8,
                            match_type="docstring",
                            explanation=f"Docstring matches query"
                        ))

        return results

    def _semantic_search(self, query: str) -> List[SearchResult]:
        """Semantic search using TF-IDF."""
        results = []
        query_vector = self._text_to_vector(query)

        for file_index in self.index.values():
            for func in file_index.functions:
                text = f"{func.name} {func.docstring} {func.signature}"
                code_vector = self._text_to_vector(text)
                score = self._cosine_similarity(query_vector, code_vector)
                if score > 0.1:
                    results.append(SearchResult(
                        code_element=func,
                        relevance_score=score * 0.6,  # Lower than direct matches
                        match_type="semantic",
                        explanation=f"Semantic similarity: {score:.2f}"
                    ))

            for cls in file_index.classes:
                text = f"{cls.name} {cls.docstring} {cls.signature}"
                code_vector = self._text_to_vector(text)
                score = self._cosine_similarity(query_vector, code_vector)
                if score > 0.1:
                    results.append(SearchResult(
                        code_element=cls,
                        relevance_score=score * 0.6,
                        match_type="semantic",
                        explanation=f"Semantic similarity: {score:.2f}"
                    ))

        return results

    def _name_similarity(self, query_terms: List[str], name: str) -> float:
        """Calculate name similarity score."""
        name_lower = name.lower()
        matches = sum(1 for term in query_terms if term in name_lower)
        return matches / len(query_terms) if query_terms else 0

    def _text_similarity(self, query_terms: set, text: str) -> float:
        """Calculate text similarity score."""
        text_lower = text.lower()
        matches = sum(1 for term in query_terms if term in text_lower)
        return matches / len(query_terms) if query_terms else 0

    def _text_to_vector(self, text: str) -> Dict[str, float]:
        """Convert text to TF-IDF vector."""
        words = re.findall(r'\w+', text.lower())
        word_counts = Counter(words)
        
        vector = {}
        for word, count in word_counts.items():
            if word in self.vocabulary:
                # TF-IDF calculation
                tf = count / len(words) if words else 0
                idf = math.log(len(self.index) / (1 + self.vocabulary[word]))
                vector[word] = tf * idf

        return vector

    def _cosine_similarity(self, vec1: Dict[str, float], vec2: Dict[str, float]) -> float:
        """Calculate cosine similarity between two vectors."""
        if not vec1 or not vec2:
            return 0.0

        dot_product = sum(vec1.get(k, 0) * vec2.get(k, 0) for k in set(vec1) | set(vec2))
        
        mag1 = math.sqrt(sum(v ** 2 for v in vec1.values()))
        mag2 = math.sqrt(sum(v ** 2 for v in vec2.values()))

        if mag1 == 0 or mag2 == 0:
            return 0.0

        return dot_product / (mag1 * mag2)

    def _build_vocabulary(self) -> None:
        """Build vocabulary from index."""
        word_counts = Counter()

        for file_index in self.index.values():
            for func in file_index.functions:
                words = re.findall(r'\w+', f"{func.name} {func.docstring}".lower())
                word_counts.update(words)

            for cls in file_index.classes:
                words = re.findall(r'\w+', f"{cls.name} {cls.docstring}".lower())
                word_counts.update(words)

        self.vocabulary = dict(word_counts)

