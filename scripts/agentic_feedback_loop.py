#!/usr/bin/env python3
"""Agentic Feedback Loop - Evaluates outcomes and enables learning.

Implements the Learning and Adaptation pattern.
Evaluates task outcomes, learns from successes/failures, and adapts strategies.
"""

from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional, Callable
from enum import Enum
from datetime import datetime
import json

from verbose_logger import VerboseLogger


class FeedbackType(Enum):
    """Types of feedback."""
    SUCCESS = "success"
    PARTIAL = "partial"
    FAILURE = "failure"
    TIMEOUT = "timeout"
    ERROR = "error"


@dataclass
class Lesson:
    """A lesson learned from task execution."""
    task_id: str
    pattern: str  # What pattern was observed
    outcome: str  # What was the outcome
    success_rate: float  # 0.0 to 1.0
    applicable_contexts: List[str] = field(default_factory=list)
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "task_id": self.task_id,
            "pattern": self.pattern,
            "outcome": self.outcome,
            "success_rate": self.success_rate,
            "applicable_contexts": self.applicable_contexts,
            "timestamp": self.timestamp
        }


@dataclass
class Feedback:
    """Feedback on task execution."""
    task_id: str
    feedback_type: FeedbackType
    score: float  # 0.0 to 1.0
    message: str
    details: Dict[str, Any] = field(default_factory=dict)
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "task_id": self.task_id,
            "feedback_type": self.feedback_type.value,
            "score": self.score,
            "message": self.message,
            "details": self.details,
            "timestamp": self.timestamp
        }


class FeedbackLoop:
    """Evaluates outcomes and enables learning."""

    def __init__(self, verbose: bool = False):
        self.verbose = verbose
        self.logger = VerboseLogger("FeedbackLoop", verbose=verbose)
        self.feedback_history: List[Feedback] = []
        self.lessons_learned: List[Lesson] = []
        self.strategy_adaptations: List[Dict[str, Any]] = []
        self.evaluator: Optional[Callable] = None

    def set_evaluator(self, evaluator_func: Callable) -> None:
        """Set a custom evaluator function."""
        self.evaluator = evaluator_func
        self.logger.log('debug', "Evaluator function registered")

    def evaluate_task(self, task_id: str, result: Dict[str, Any],
                     expected: Dict[str, Any] = None) -> Feedback:
        """Evaluate a task's execution."""
        self.logger.log('execution', f"Evaluating task: {task_id}")

        # Determine feedback type and score
        if "error" in result:
            feedback_type = FeedbackType.ERROR
            score = 0.0
            message = f"Task failed with error: {result['error']}"
        elif "success" in result and result["success"]:
            feedback_type = FeedbackType.SUCCESS
            score = 1.0
            message = "Task completed successfully"
        else:
            feedback_type = FeedbackType.PARTIAL
            score = 0.5
            message = "Task completed with partial success"

        feedback = Feedback(
            task_id=task_id,
            feedback_type=feedback_type,
            score=score,
            message=message,
            details=result
        )

        self.feedback_history.append(feedback)

        self.logger.quality_score(score, 0.5, score >= 0.5)

        return feedback

    def extract_lesson(self, feedback: Feedback, context: Dict[str, Any] = None) -> Optional[Lesson]:
        """Extract a lesson from feedback."""
        if feedback.score < 0.5:
            return None  # Don't learn from failures yet

        lesson = Lesson(
            task_id=feedback.task_id,
            pattern=f"Pattern for {feedback.task_id}",
            outcome=feedback.message,
            success_rate=feedback.score,
            applicable_contexts=list(context.keys()) if context else []
        )

        self.lessons_learned.append(lesson)

        self.logger.log('info', f"Lesson learned: {lesson.pattern}")

        return lesson

    def adapt_strategy(self, lesson: Lesson, current_strategy: Dict[str, Any]) -> Dict[str, Any]:
        """Adapt strategy based on learned lesson."""
        adapted_strategy = current_strategy.copy()
        
        # Simple adaptation: increase confidence in successful patterns
        if lesson.success_rate > 0.8:
            adapted_strategy["confidence"] = adapted_strategy.get("confidence", 0.5) + 0.1
            adapted_strategy["confidence"] = min(adapted_strategy["confidence"], 1.0)
        
        adaptation = {
            "lesson_id": lesson.task_id,
            "original_strategy": current_strategy,
            "adapted_strategy": adapted_strategy,
            "timestamp": datetime.now().isoformat()
        }
        
        self.strategy_adaptations.append(adaptation)

        self.logger.log('info', "Strategy adapted based on lesson")

        return adapted_strategy

    def get_success_rate(self, task_type: str = None) -> float:
        """Get success rate for tasks."""
        if not self.feedback_history:
            return 0.0

        if task_type:
            relevant = [f for f in self.feedback_history if task_type in f.task_id]
        else:
            relevant = self.feedback_history

        if not relevant:
            return 0.0

        success_count = sum(1 for f in relevant if f.feedback_type == FeedbackType.SUCCESS)
        return success_count / len(relevant)

    def get_lessons_for_context(self, context: str) -> List[Lesson]:
        """Get lessons applicable to a context."""
        return [l for l in self.lessons_learned if context in l.applicable_contexts]

    def get_feedback_summary(self) -> Dict[str, Any]:
        """Get summary of feedback and learning."""
        return {
            "total_feedback": len(self.feedback_history),
            "success_count": sum(1 for f in self.feedback_history if f.feedback_type == FeedbackType.SUCCESS),
            "failure_count": sum(1 for f in self.feedback_history if f.feedback_type == FeedbackType.FAILURE),
            "error_count": sum(1 for f in self.feedback_history if f.feedback_type == FeedbackType.ERROR),
            "lessons_learned": len(self.lessons_learned),
            "strategy_adaptations": len(self.strategy_adaptations),
            "overall_success_rate": self.get_success_rate()
        }

    def reset_learning(self) -> None:
        """Reset all learning data."""
        self.feedback_history.clear()
        self.lessons_learned.clear()
        self.strategy_adaptations.clear()
        self.logger.log('info', "Learning data reset")

