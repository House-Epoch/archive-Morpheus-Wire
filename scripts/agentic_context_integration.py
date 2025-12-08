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

