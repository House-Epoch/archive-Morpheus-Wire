#!/usr/bin/env python3
"""Agentic Task Executor - Maps tasks to actual pipeline work.

Connects task graph tasks to real execution functions in the pipeline.
Handles task execution, status tracking, and result collection.
"""

from dataclasses import dataclass
from typing import Dict, Any, Optional, Callable, List
from enum import Enum
import time

from agentic_task_planner import Task, TaskStatus, TaskGraph
from verbose_logger import VerboseLogger


@dataclass
class TaskExecutionResult:
    """Result of executing a task."""
    task_id: str
    task_name: str
    success: bool
    output: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    duration: float = 0.0
    status: TaskStatus = TaskStatus.COMPLETED


class TaskExecutor:
    """Executes tasks from a task graph with real pipeline work."""

    def __init__(self, verbose: bool = False):
        self.verbose = verbose
        self.logger = VerboseLogger("TaskExecutor", verbose=verbose)
        self.task_handlers: Dict[str, Callable] = {}
        self.results: Dict[str, TaskExecutionResult] = {}

    def register_handler(self, task_name: str, handler: Callable) -> None:
        """Register a handler function for a task type.
        
        Handler signature: handler(task: Task, context: Dict) -> Dict[str, Any]
        """
        self.task_handlers[task_name.lower()] = handler
        if self.verbose:
            print(f"  ✓ Registered handler for: {task_name}")

    def execute_task(self, task: Task, context: Dict[str, Any] = None) -> TaskExecutionResult:
        """Execute a single task."""
        context = context or {}
        start_time = time.time()

        try:
            # Update task status
            task.status = TaskStatus.RUNNING
            task.started_at = __import__('datetime').datetime.now().isoformat()

            # Find handler for this task
            handler = self._find_handler(task)
            if not handler:
                raise ValueError(f"No handler registered for task: {task.name}")

            # Execute the handler
            if self.verbose:
                print(f"  → Executing: {task.name}")

            output = handler(task, context)
            duration = time.time() - start_time

            # Update task
            task.status = TaskStatus.COMPLETED
            task.completed_at = __import__('datetime').datetime.now().isoformat()
            task.actual_duration = duration
            task.result = output

            result = TaskExecutionResult(
                task_id=task.id,
                task_name=task.name,
                success=True,
                output=output,
                duration=duration,
                status=TaskStatus.COMPLETED
            )

            self.results[task.id] = result
            if self.verbose:
                print(f"  ✅ {task.name} completed in {duration:.2f}s")

            return result

        except Exception as e:
            duration = time.time() - start_time
            task.status = TaskStatus.FAILED
            task.error = str(e)
            task.actual_duration = duration

            result = TaskExecutionResult(
                task_id=task.id,
                task_name=task.name,
                success=False,
                error=str(e),
                duration=duration,
                status=TaskStatus.FAILED
            )

            self.results[task.id] = result
            if self.verbose:
                print(f"  ❌ {task.name} failed: {str(e)}")

            return result

    def execute_graph(self, graph: TaskGraph, context: Dict[str, Any] = None) -> List[TaskExecutionResult]:
        """Execute all tasks in a graph respecting dependencies."""
        context = context or {}
        results = []
        completed = set()

        if self.verbose:
            print(f"\n  🎯 Executing task graph: {graph.goal}")
            print(f"     Tasks: {len(graph.tasks)}")

        # Execute tasks in dependency order
        while len(completed) < len(graph.tasks):
            # Find ready tasks (all dependencies completed)
            ready = [t for t in graph.tasks.values()
                    if t.id not in completed and t.dependencies.issubset(completed)]

            if not ready:
                # Check for circular dependencies
                remaining = [t for t in graph.tasks.values() if t.id not in completed]
                if remaining:
                    raise RuntimeError(f"Circular dependency detected: {[t.name for t in remaining]}")
                break

            # Execute ready tasks
            for task in ready:
                result = self.execute_task(task, context)
                results.append(result)
                completed.add(task.id)

        if self.verbose:
            success_count = sum(1 for r in results if r.success)
            print(f"  ✅ Graph execution complete: {success_count}/{len(results)} tasks succeeded")

        return results

    def _find_handler(self, task: Task) -> Optional[Callable]:
        """Find the appropriate handler for a task."""
        # Try exact match first
        if task.name.lower() in self.task_handlers:
            return self.task_handlers[task.name.lower()]

        # Try partial match
        for handler_name, handler in self.task_handlers.items():
            if handler_name in task.name.lower():
                return handler

        return None

