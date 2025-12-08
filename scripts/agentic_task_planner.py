#!/usr/bin/env python3
"""Agentic Task Planner - Decomposes goals into executable micro-tasks.

Implements the Planning pattern from Agentic Design Patterns.
Converts high-level user goals into structured task graphs with dependencies.
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import List, Dict, Set, Optional, Any
from datetime import datetime
import json
import uuid

from verbose_logger import VerboseLogger


class TaskPriority(Enum):
    """Task priority levels."""
    CRITICAL = 1
    HIGH = 2
    NORMAL = 3
    LOW = 4


class TaskStatus(Enum):
    """Task execution status."""
    PENDING = "pending"
    READY = "ready"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    BLOCKED = "blocked"


@dataclass
class Task:
    """Represents a single executable task."""
    id: str = field(default_factory=lambda: str(uuid.uuid4())[:8])
    name: str = ""
    description: str = ""
    goal: str = ""
    priority: TaskPriority = TaskPriority.NORMAL
    status: TaskStatus = TaskStatus.PENDING
    dependencies: Set[str] = field(default_factory=set)
    estimated_duration: float = 0.0  # seconds
    actual_duration: float = 0.0
    tools_required: List[str] = field(default_factory=list)
    parameters: Dict[str, Any] = field(default_factory=dict)
    result: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    started_at: Optional[str] = None
    completed_at: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        """Convert task to dictionary."""
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "goal": self.goal,
            "priority": self.priority.name,
            "status": self.status.value,
            "dependencies": list(self.dependencies),
            "estimated_duration": self.estimated_duration,
            "actual_duration": self.actual_duration,
            "tools_required": self.tools_required,
            "parameters": self.parameters,
            "result": self.result,
            "error": self.error,
            "created_at": self.created_at,
            "started_at": self.started_at,
            "completed_at": self.completed_at
        }


@dataclass
class TaskGraph:
    """Represents a directed acyclic graph of tasks."""
    id: str = field(default_factory=lambda: str(uuid.uuid4())[:8])
    goal: str = ""
    tasks: Dict[str, Task] = field(default_factory=dict)
    execution_order: List[str] = field(default_factory=list)
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())

    def add_task(self, task: Task) -> None:
        """Add a task to the graph."""
        self.tasks[task.id] = task

    def get_ready_tasks(self) -> List[Task]:
        """Get all tasks that are ready to execute."""
        ready = []
        for task in self.tasks.values():
            if task.status == TaskStatus.PENDING:
                # Check if all dependencies are completed
                deps_met = all(
                    self.tasks[dep_id].status == TaskStatus.COMPLETED
                    for dep_id in task.dependencies
                    if dep_id in self.tasks
                )
                if deps_met:
                    task.status = TaskStatus.READY
                    ready.append(task)
        return sorted(ready, key=lambda t: t.priority.value)

    def get_blocked_tasks(self) -> List[Task]:
        """Get tasks blocked by failed dependencies."""
        blocked = []
        for task in self.tasks.values():
            if task.status == TaskStatus.PENDING:
                for dep_id in task.dependencies:
                    if dep_id in self.tasks:
                        dep = self.tasks[dep_id]
                        if dep.status == TaskStatus.FAILED:
                            task.status = TaskStatus.BLOCKED
                            blocked.append(task)
                            break
        return blocked

    def is_complete(self) -> bool:
        """Check if all tasks are completed."""
        return all(
            t.status in (TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.BLOCKED)
            for t in self.tasks.values()
        )

    def to_dict(self) -> Dict[str, Any]:
        """Convert graph to dictionary."""
        return {
            "id": self.id,
            "goal": self.goal,
            "tasks": {tid: t.to_dict() for tid, t in self.tasks.items()},
            "execution_order": self.execution_order,
            "created_at": self.created_at
        }


class TaskPlanner:
    """Plans and decomposes goals into executable tasks."""

    def __init__(self, verbose: bool = False):
        self.verbose = verbose
        self.logger = VerboseLogger("TaskPlanner", verbose=verbose)
        self.graphs: Dict[str, TaskGraph] = {}

    def plan_goal(self, goal: str, context: Dict[str, Any] = None) -> TaskGraph:
        """Decompose a goal into a task graph."""
        self.logger.log('planning', f"Planning goal: {goal}")

        graph = TaskGraph(goal=goal)

        # This is a placeholder - in real implementation,
        # this would use LLM to decompose the goal
        # For now, return empty graph

        self.graphs[graph.id] = graph
        return graph

    def add_task_to_graph(self, graph_id: str, task: Task) -> None:
        """Add a task to an existing graph."""
        if graph_id in self.graphs:
            self.graphs[graph_id].add_task(task)

    def get_next_tasks(self, graph_id: str) -> List[Task]:
        """Get the next tasks ready for execution."""
        if graph_id in self.graphs:
            return self.graphs[graph_id].get_ready_tasks()
        return []

    def mark_task_complete(self, graph_id: str, task_id: str, result: Dict[str, Any]) -> None:
        """Mark a task as completed."""
        if graph_id in self.graphs:
            graph = self.graphs[graph_id]
            if task_id in graph.tasks:
                task = graph.tasks[task_id]
                task.status = TaskStatus.COMPLETED
                task.result = result
                task.completed_at = datetime.now().isoformat()
                self.logger.success(f"Task {task.name} completed")

    def mark_task_failed(self, graph_id: str, task_id: str, error: str) -> None:
        """Mark a task as failed."""
        if graph_id in self.graphs:
            graph = self.graphs[graph_id]
            if task_id in graph.tasks:
                task = graph.tasks[task_id]
                task.status = TaskStatus.FAILED
                task.error = error
                task.completed_at = datetime.now().isoformat()
                self.logger.error(f"Task {task.name} failed: {error}")

