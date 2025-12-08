#!/usr/bin/env python3
"""Agentic State Manager - Manages agent state and context.

Implements the Memory Management pattern.
Maintains conversation history, task state, and context across operations.
"""

from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional
from datetime import datetime
from collections import deque
import json

from verbose_logger import VerboseLogger


@dataclass
class StateSnapshot:
    """A snapshot of agent state at a point in time."""
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())
    conversation_turn: int = 0
    active_tasks: List[str] = field(default_factory=list)
    completed_tasks: List[str] = field(default_factory=list)
    context: Dict[str, Any] = field(default_factory=dict)
    memory: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "timestamp": self.timestamp,
            "conversation_turn": self.conversation_turn,
            "active_tasks": self.active_tasks,
            "completed_tasks": self.completed_tasks,
            "context": self.context,
            "memory": self.memory
        }


class StateManager:
    """Manages agent state, context, and memory."""

    def __init__(self, max_history: int = 100, verbose: bool = False):
        self.max_history = max_history
        self.verbose = verbose
        self.logger = VerboseLogger("StateManager", verbose=verbose)

        # Conversation history
        self.conversation_history: deque = deque(maxlen=max_history)

        # Current state
        self.current_context: Dict[str, Any] = {}
        self.active_tasks: List[str] = []
        self.completed_tasks: List[str] = []

        # Memory systems
        self.short_term_memory: Dict[str, Any] = {}  # Current session
        self.long_term_memory: Dict[str, Any] = {}   # Persistent

        # State snapshots for recovery
        self.snapshots: deque = deque(maxlen=10)

        # Conversation turn counter
        self.turn_count = 0

    def add_message(self, role: str, content: str, metadata: Dict[str, Any] = None) -> None:
        """Add a message to conversation history."""
        message = {
            "role": role,
            "content": content,
            "timestamp": datetime.now().isoformat(),
            "turn": self.turn_count,
            "metadata": metadata or {}
        }
        self.conversation_history.append(message)

        if role == "user":
            self.turn_count += 1

        self.logger.log('debug', f"[{role}] {content[:60]}...")

    def get_conversation_history(self, last_n: int = None) -> List[Dict[str, Any]]:
        """Get conversation history."""
        if last_n:
            return list(self.conversation_history)[-last_n:]
        return list(self.conversation_history)

    def set_context(self, key: str, value: Any) -> None:
        """Set a context value."""
        self.current_context[key] = value
        self.logger.log('debug', f"Context[{key}] = {str(value)[:50]}")

    def get_context(self, key: str = None) -> Any:
        """Get context value(s)."""
        if key:
            return self.current_context.get(key)
        return self.current_context

    def add_active_task(self, task_id: str) -> None:
        """Add an active task."""
        if task_id not in self.active_tasks:
            self.active_tasks.append(task_id)
            self.logger.log('execution', f"Active task: {task_id}")

    def complete_task(self, task_id: str) -> None:
        """Mark a task as completed."""
        if task_id in self.active_tasks:
            self.active_tasks.remove(task_id)
        if task_id not in self.completed_tasks:
            self.completed_tasks.append(task_id)
            self.logger.success(f"Completed task: {task_id}")

    def store_short_term(self, key: str, value: Any) -> None:
        """Store in short-term memory (current session)."""
        self.short_term_memory[key] = {
            "value": value,
            "timestamp": datetime.now().isoformat()
        }
        self.logger.log('debug', f"Short-term memory[{key}]")

    def store_long_term(self, key: str, value: Any) -> None:
        """Store in long-term memory (persistent)."""
        self.long_term_memory[key] = {
            "value": value,
            "timestamp": datetime.now().isoformat()
        }
        self.logger.log('debug', f"Long-term memory[{key}]")

    def recall_short_term(self, key: str) -> Any:
        """Recall from short-term memory."""
        if key in self.short_term_memory:
            return self.short_term_memory[key]["value"]
        return None

    def recall_long_term(self, key: str) -> Any:
        """Recall from long-term memory."""
        if key in self.long_term_memory:
            return self.long_term_memory[key]["value"]
        return None

    def create_snapshot(self) -> StateSnapshot:
        """Create a snapshot of current state."""
        snapshot = StateSnapshot(
            conversation_turn=self.turn_count,
            active_tasks=self.active_tasks.copy(),
            completed_tasks=self.completed_tasks.copy(),
            context=self.current_context.copy(),
            memory={
                "short_term": self.short_term_memory.copy(),
                "long_term": self.long_term_memory.copy()
            }
        )
        self.snapshots.append(snapshot)
        self.logger.log('debug', "State snapshot created")
        return snapshot

    def restore_snapshot(self, snapshot: StateSnapshot) -> None:
        """Restore state from a snapshot."""
        self.turn_count = snapshot.conversation_turn
        self.active_tasks = snapshot.active_tasks.copy()
        self.completed_tasks = snapshot.completed_tasks.copy()
        self.current_context = snapshot.context.copy()
        # Restore memory from snapshot
        if "short_term" in snapshot.memory:
            self.short_term_memory = snapshot.memory["short_term"].copy()
        if "long_term" in snapshot.memory:
            self.long_term_memory = snapshot.memory["long_term"].copy()
        if self.verbose:
            print(f"🔄 State restored from snapshot")

    def clear_session(self) -> None:
        """Clear current session state."""
        self.conversation_history.clear()
        self.current_context.clear()
        self.active_tasks.clear()
        self.completed_tasks.clear()
        self.short_term_memory.clear()
        self.turn_count = 0
        self.logger.log('info', "Session cleared")

    def get_state_summary(self) -> Dict[str, Any]:
        """Get a summary of current state."""
        return {
            "turn_count": self.turn_count,
            "active_tasks": len(self.active_tasks),
            "completed_tasks": len(self.completed_tasks),
            "context_keys": list(self.current_context.keys()),
            "history_length": len(self.conversation_history),
            "short_term_memory_keys": list(self.short_term_memory.keys()),
            "long_term_memory_keys": list(self.long_term_memory.keys())
        }

