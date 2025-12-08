#!/usr/bin/env python3
"""Agentic Execution Manager - Manages concurrent task execution.

Implements the Parallelization and Tool Use patterns.
Handles concurrent execution, tool orchestration, and error recovery.
"""

from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional, Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from enum import Enum
import time
import json

from verbose_logger import VerboseLogger


class ExecutionStrategy(Enum):
    """Task execution strategies."""
    SEQUENTIAL = "sequential"      # Execute one at a time
    PARALLEL = "parallel"          # Execute all concurrently
    SMART = "smart"                # Parallel where possible, sequential where needed


@dataclass
class ExecutionResult:
    """Result of task execution."""
    task_id: str
    success: bool
    output: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    duration: float = 0.0
    tool_calls: List[str] = field(default_factory=list)
    timestamp: str = field(default_factory=lambda: __import__('datetime').datetime.now().isoformat())

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "task_id": self.task_id,
            "success": self.success,
            "output": self.output,
            "error": self.error,
            "duration": self.duration,
            "tool_calls": self.tool_calls,
            "timestamp": self.timestamp
        }


class ExecutionManager:
    """Manages concurrent task execution with tool orchestration."""

    def __init__(self, max_workers: int = 4, verbose: bool = False):
        self.max_workers = max_workers
        self.verbose = verbose
        self.logger = VerboseLogger("ExecutionManager", verbose=verbose)
        self.executor = ThreadPoolExecutor(max_workers=max_workers)
        self.results: Dict[str, ExecutionResult] = {}
        self.tool_registry: Dict[str, Callable] = {}

    def register_tool(self, tool_name: str, tool_func: Callable) -> None:
        """Register a tool for use by tasks."""
        self.tool_registry[tool_name] = tool_func
        self.logger.log('debug', f"Registered tool: {tool_name}")

    def execute_task(self, task_id: str, task_func: Callable,
                    args: Dict[str, Any] = None) -> ExecutionResult:
        """Execute a single task."""
        args = args or {}
        start_time = time.time()

        try:
            self.logger.log('execution', f"Executing task: {task_id}")
            
            output = task_func(**args)
            duration = time.time() - start_time
            
            result = ExecutionResult(
                task_id=task_id,
                success=True,
                output=output,
                duration=duration
            )
            
            if self.verbose:
                print(f"✅ Task {task_id} completed in {duration:.2f}s")
            
            self.results[task_id] = result
            return result
            
        except Exception as e:
            duration = time.time() - start_time
            result = ExecutionResult(
                task_id=task_id,
                success=False,
                error=str(e),
                duration=duration
            )
            
            if self.verbose:
                print(f"❌ Task {task_id} failed: {str(e)}")
            
            self.results[task_id] = result
            return result

    def execute_tasks_parallel(self, tasks: Dict[str, Callable],
                              args_map: Dict[str, Dict[str, Any]] = None) -> List[ExecutionResult]:
        """Execute multiple tasks in parallel."""
        args_map = args_map or {}
        futures = {}
        results = []
        
        if self.verbose:
            print(f"🚀 Executing {len(tasks)} tasks in parallel")
        
        # Submit all tasks
        for task_id, task_func in tasks.items():
            args = args_map.get(task_id, {})
            future = self.executor.submit(self.execute_task, task_id, task_func, args)
            futures[future] = task_id
        
        # Collect results as they complete
        for future in as_completed(futures):
            result = future.result()
            results.append(result)
        
        if self.verbose:
            print(f"✅ All {len(tasks)} tasks completed")
        
        return results

    def execute_tasks_sequential(self, tasks: Dict[str, Callable],
                                args_map: Dict[str, Dict[str, Any]] = None) -> List[ExecutionResult]:
        """Execute tasks sequentially."""
        args_map = args_map or {}
        results = []

        self.logger.log('execution', f"Executing {len(tasks)} tasks sequentially")

        for task_id, task_func in tasks.items():
            args = args_map.get(task_id, {})
            result = self.execute_task(task_id, task_func, args)
            results.append(result)

        return results

    def execute_with_strategy(self, tasks: Dict[str, Callable],
                             strategy: ExecutionStrategy = ExecutionStrategy.SMART,
                             args_map: Dict[str, Dict[str, Any]] = None) -> List[ExecutionResult]:
        """Execute tasks using specified strategy."""
        if strategy == ExecutionStrategy.SEQUENTIAL:
            return self.execute_tasks_sequential(tasks, args_map)
        elif strategy == ExecutionStrategy.PARALLEL:
            return self.execute_tasks_parallel(tasks, args_map)
        else:  # SMART
            # For now, use parallel for all
            return self.execute_tasks_parallel(tasks, args_map)

    def call_tool(self, tool_name: str, **kwargs) -> Any:
        """Call a registered tool."""
        if tool_name not in self.tool_registry:
            raise ValueError(f"Tool not registered: {tool_name}")

        self.logger.log('debug', f"Calling tool: {tool_name}")

        return self.tool_registry[tool_name](**kwargs)

    def get_results(self) -> Dict[str, ExecutionResult]:
        """Get all execution results."""
        return self.results

    def shutdown(self) -> None:
        """Shutdown the executor."""
        self.executor.shutdown(wait=True)
        self.logger.log('info', "Execution manager shutdown")

