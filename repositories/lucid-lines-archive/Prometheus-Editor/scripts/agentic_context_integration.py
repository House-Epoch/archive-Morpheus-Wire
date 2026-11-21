#!/usr/bin/env python3
"""Agentic Context Integration - Connects context engine to agentic agent.

Enables the agent to retrieve and reason with code context intelligently.
"""

from typing import Dict, List, Any, Optional
from dataclasses import dataclass
from context_engine import ContextEngine, SearchResult
from verbose_logger import VerboseLogger


@dataclass
class ContextAwareDecision:
    """A decision made with context awareness."""
    decision: str
    reasoning: str
    relevant_code: List[SearchResult]
    confidence: float
    context_used: Dict[str, Any]


class AgenticContextIntegration:
    """Integrates context engine with agentic agent."""

    def __init__(self, workspace_root: str = ".", verbose: bool = False):
        self.context_engine = ContextEngine(workspace_root, verbose=verbose)
        self.verbose = verbose
        self.logger = VerboseLogger("AgenticContextIntegration", verbose=verbose)
        self.decision_history: List[ContextAwareDecision] = []

    def initialize(self) -> Dict[str, Any]:
        """Initialize context integration."""
        self.logger.log('info', "Initializing Agentic Context Integration")

        stats = self.context_engine.initialize()

        self.logger.success("Context integration ready")

        return stats

    def get_context_for_goal(self, goal: str) -> Dict[str, Any]:
        """Get context relevant to a goal."""
        self.logger.log('info', f"Retrieving context for goal: {goal}")

        context = self.context_engine.get_context(goal, max_tokens=4000)

        self.logger.log('debug', f"Found {context['total_results']} relevant code elements")

        return context

    def make_context_aware_decision(
        self,
        decision_point: str,
        options: List[str],
        goal: str
    ) -> ContextAwareDecision:
        """Make a decision with context awareness."""
        self.logger.log('reasoning', f"Making context-aware decision: {decision_point}")

        # Get relevant context
        context = self.context_engine.get_context(decision_point, max_tokens=4000)
        results = context["results"]

        # Analyze options with context
        best_option = None
        best_score = 0

        for option in options:
            # Search for code related to this option
            option_results = self.context_engine.search_code(option, top_k=5)

            # Score based on relevance
            score = sum(r.relevance_score for r in option_results) / len(option_results) if option_results else 0

            if score > best_score:
                best_score = score
                best_option = option

        # Create decision
        decision = ContextAwareDecision(
            decision=best_option or options[0],
            reasoning=f"Selected '{best_option}' based on code relevance analysis",
            relevant_code=[SearchResult(**r) if isinstance(r, dict) else r for r in results],
            confidence=min(best_score, 1.0),
            context_used=context
        )

        self.decision_history.append(decision)

        self.logger.log('info', f"Decision: {decision.decision} (Confidence: {decision.confidence:.2%})")

        return decision

    def get_code_suggestions(self, task: str, max_suggestions: int = 5) -> List[Dict[str, Any]]:
        """Get code suggestions for a task."""
        self.logger.log('info', f"Getting code suggestions for: {task}")

        results = self.context_engine.search_code(task, top_k=max_suggestions)

        suggestions = []
        for result in results:
            suggestion = {
                "code_element": result.code_element.name,
                "type": result.code_element.type,
                "file": result.code_element.file_path,
                "relevance": result.relevance_score,
                "explanation": result.explanation,
                "docstring": result.code_element.docstring
            }
            suggestions.append(suggestion)

        self.logger.log('debug', f"Found {len(suggestions)} suggestions")

        return suggestions

    def analyze_code_for_pattern(self, pattern_name: str) -> Dict[str, Any]:
        """Analyze code for a specific pattern."""
        self.logger.log('info', f"Analyzing code for pattern: {pattern_name}")

        results = self.context_engine.search_code(pattern_name, top_k=10)

        analysis = {
            "pattern": pattern_name,
            "occurrences": len(results),
            "examples": [
                {
                    "name": r.code_element.name,
                    "file": r.code_element.file_path,
                    "type": r.code_element.type,
                    "relevance": r.relevance_score
                }
                for r in results
            ],
            "summary": f"Found {len(results)} occurrences of '{pattern_name}' pattern"
        }

        return analysis

    def get_decision_history(self) -> List[Dict[str, Any]]:
        """Get history of context-aware decisions."""
        return [
            {
                "decision": d.decision,
                "reasoning": d.reasoning,
                "confidence": d.confidence,
                "relevant_code_count": len(d.relevant_code)
            }
            for d in self.decision_history
        ]

    def get_context_summary(self) -> str:
        """Get summary of context engine state."""
        return self.context_engine.get_summary()

    def refresh_context(self) -> Dict[str, Any]:
        """Refresh the context index."""
        self.logger.log('info', "Refreshing context index")

        return self.context_engine.refresh_index()

    def get_statistics(self) -> Dict[str, Any]:
        """Get integration statistics."""
        engine_stats = self.context_engine.get_statistics()

        return {
            "engine": engine_stats,
            "decisions_made": len(self.decision_history),
            "avg_confidence": (
                sum(d.confidence for d in self.decision_history) / len(self.decision_history)
                if self.decision_history else 0
            )
        }


# =============================================================================
# CHUNK CONTEXT PROVIDER
# =============================================================================

@dataclass
class ChunkContextRequest:
    """Request for chunk-scoped context."""
    chunk_id: str
    task_id: str
    section: str
    chunk_order: int
    query: str
    max_tokens: int = 1500
    include_previous: bool = True
    previous_chunk_ids: List[str] = None

    def __post_init__(self):
        if self.previous_chunk_ids is None:
            self.previous_chunk_ids = []


@dataclass
class ChunkContextResponse:
    """Response with chunk-scoped context."""
    chunk_id: str
    task_id: str
    section: str
    context: Dict[str, Any]
    previous_context: Dict[str, Any]
    token_estimate: int
    timestamp: str


class ChunkContextProvider:
    """Provides context scoped to individual chunks for document building.

    Tracks per-chunk metadata and provides focused context slices
    for incremental document generation.
    """

    def __init__(
        self,
        context_integration: AgenticContextIntegration,
        verbose: bool = False
    ):
        """Initialize chunk context provider.

        Args:
            context_integration: The agentic context integration instance
            verbose: Enable verbose logging
        """
        self.integration = context_integration
        self.context_engine = context_integration.context_engine
        self.verbose = verbose
        self.logger = VerboseLogger("ChunkContextProvider", verbose=verbose)

        # Track chunk metadata
        self.chunk_metadata: Dict[str, Dict[str, Any]] = {}
        self.section_chunks: Dict[str, List[str]] = {}  # section -> chunk_ids

    def register_chunk(
        self,
        chunk_id: str,
        task_id: str,
        section: str,
        chunk_order: int,
        references: List[str] = None,
        dependencies: List[str] = None
    ) -> None:
        """Register a chunk for context tracking.

        Args:
            chunk_id: Unique chunk identifier
            task_id: ID of the task generating this chunk
            section: Document section this chunk belongs to
            chunk_order: Order within the section
            references: Tags/references in this chunk
            dependencies: Chunk IDs this depends on
        """
        from datetime import datetime

        self.chunk_metadata[chunk_id] = {
            "chunk_id": chunk_id,
            "task_id": task_id,
            "section": section,
            "chunk_order": chunk_order,
            "references": references or [],
            "dependencies": dependencies or [],
            "created_at": datetime.now().isoformat(),
            "validation_status": "pending",
            "context_requests": 0
        }

        # Track by section
        if section not in self.section_chunks:
            self.section_chunks[section] = []
        if chunk_id not in self.section_chunks[section]:
            self.section_chunks[section].append(chunk_id)
            # Sort by chunk order
            self.section_chunks[section].sort(
                key=lambda cid: self.chunk_metadata.get(cid, {}).get("chunk_order", 0)
            )

        self.logger.log('debug', f"Registered chunk {chunk_id} for section '{section}'")

    def get_chunk_context(self, request: ChunkContextRequest) -> ChunkContextResponse:
        """Get context scoped to a specific chunk.

        Args:
            request: Chunk context request

        Returns:
            ChunkContextResponse with focused context
        """
        from datetime import datetime

        self.logger.log('info', f"Getting context for chunk {request.chunk_id}")

        # Register chunk if not already registered
        if request.chunk_id not in self.chunk_metadata:
            self.register_chunk(
                chunk_id=request.chunk_id,
                task_id=request.task_id,
                section=request.section,
                chunk_order=request.chunk_order
            )

        # Update request count
        self.chunk_metadata[request.chunk_id]["context_requests"] += 1

        # Get chunk-scoped context from engine
        context = self.context_engine.get_chunk_context(
            query=request.query,
            chunk_id=request.chunk_id,
            section=request.section,
            max_tokens=request.max_tokens,
            include_previous_chunks=request.include_previous
        )

        # Get previous chunk context if requested
        previous_context = {}
        if request.include_previous and request.previous_chunk_ids:
            previous_context = self.context_engine.get_previous_chunk_context(
                chunk_ids=request.previous_chunk_ids,
                max_tokens=request.max_tokens // 3  # Allocate 1/3 tokens to previous
            )

        # Calculate total token estimate
        token_estimate = context.get("token_estimate", 0) + previous_context.get("token_estimate", 0)

        response = ChunkContextResponse(
            chunk_id=request.chunk_id,
            task_id=request.task_id,
            section=request.section,
            context=context,
            previous_context=previous_context,
            token_estimate=token_estimate,
            timestamp=datetime.now().isoformat()
        )

        self.logger.log('debug', f"Context retrieved: {token_estimate} tokens estimated")

        return response

    def get_section_context(
        self,
        section: str,
        document_type: str = "",
        max_tokens: int = 2000
    ) -> Dict[str, Any]:
        """Get context for an entire section.

        Args:
            section: Section name
            document_type: Type of document
            max_tokens: Maximum tokens

        Returns:
            Section context dictionary
        """
        return self.context_engine.get_section_context(
            section=section,
            document_type=document_type,
            max_tokens=max_tokens
        )

    def get_previous_chunks_in_section(self, section: str, before_order: int) -> List[str]:
        """Get chunk IDs that come before a given order in a section.

        Args:
            section: Section name
            before_order: Get chunks with order less than this

        Returns:
            List of chunk IDs
        """
        if section not in self.section_chunks:
            return []

        return [
            cid for cid in self.section_chunks[section]
            if self.chunk_metadata.get(cid, {}).get("chunk_order", 0) < before_order
        ]

    def update_chunk_validation(self, chunk_id: str, status: str, errors: List[str] = None) -> None:
        """Update validation status for a chunk.

        Args:
            chunk_id: Chunk ID
            status: Validation status (pending, valid, invalid)
            errors: List of validation errors if any
        """
        if chunk_id in self.chunk_metadata:
            self.chunk_metadata[chunk_id]["validation_status"] = status
            if errors:
                self.chunk_metadata[chunk_id]["validation_errors"] = errors
            self.logger.log('debug', f"Updated chunk {chunk_id} validation: {status}")

    def get_chunk_metadata(self, chunk_id: str) -> Optional[Dict[str, Any]]:
        """Get metadata for a chunk.

        Args:
            chunk_id: Chunk ID

        Returns:
            Chunk metadata or None
        """
        return self.chunk_metadata.get(chunk_id)

    def get_section_summary(self, section: str) -> Dict[str, Any]:
        """Get summary of chunks in a section.

        Args:
            section: Section name

        Returns:
            Section summary
        """
        chunk_ids = self.section_chunks.get(section, [])

        valid_count = sum(
            1 for cid in chunk_ids
            if self.chunk_metadata.get(cid, {}).get("validation_status") == "valid"
        )

        return {
            "section": section,
            "total_chunks": len(chunk_ids),
            "valid_chunks": valid_count,
            "pending_chunks": len(chunk_ids) - valid_count,
            "chunk_ids": chunk_ids
        }

    def get_statistics(self) -> Dict[str, Any]:
        """Get provider statistics."""
        total_chunks = len(self.chunk_metadata)
        total_requests = sum(
            m.get("context_requests", 0) for m in self.chunk_metadata.values()
        )

        return {
            "total_chunks_tracked": total_chunks,
            "total_context_requests": total_requests,
            "sections": list(self.section_chunks.keys()),
            "chunks_per_section": {
                section: len(chunks) for section, chunks in self.section_chunks.items()
            }
        }


# Example usage
if __name__ == "__main__":
    # Create integration
    integration = AgenticContextIntegration(workspace_root=".", verbose=True)
    
    # Initialize
    print("="*60)
    print("INITIALIZING AGENTIC CONTEXT INTEGRATION")
    print("="*60)
    stats = integration.initialize()
    
    # Get context for a goal
    print("\n" + "="*60)
    print("GETTING CONTEXT FOR GOAL")
    print("="*60)
    context = integration.get_context_for_goal("implement task execution")
    
    # Make a context-aware decision
    print("\n" + "="*60)
    print("MAKING CONTEXT-AWARE DECISION")
    print("="*60)
    decision = integration.make_context_aware_decision(
        decision_point="How to execute tasks",
        options=["parallel execution", "sequential execution", "smart execution"],
        goal="execute multiple tasks efficiently"
    )
    
    # Get code suggestions
    print("\n" + "="*60)
    print("GETTING CODE SUGGESTIONS")
    print("="*60)
    suggestions = integration.get_code_suggestions("task management", max_suggestions=3)
    for sugg in suggestions:
        print(f"\n✓ {sugg['code_element']} ({sugg['type']})")
        print(f"  Relevance: {sugg['relevance']:.2f}")
        print(f"  File: {sugg['file']}")
    
    # Print statistics
    print("\n" + "="*60)
    print("STATISTICS")
    print("="*60)
    stats = integration.get_statistics()
    print(f"Decisions Made: {stats['decisions_made']}")
    print(f"Average Confidence: {stats['avg_confidence']:.2%}")

