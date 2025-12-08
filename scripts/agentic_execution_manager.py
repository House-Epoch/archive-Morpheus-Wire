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


# =============================================================================
# CHUNK-AWARE EXECUTION
# =============================================================================

@dataclass
class ChunkExecutionResult(ExecutionResult):
    """Result of chunk task execution."""
    chunk_id: str = ""
    section: str = ""
    chunk_order: int = 0
    content: str = ""
    validation_passed: bool = False
    validation_errors: List[str] = field(default_factory=list)
    retry_count: int = 0

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        base = super().to_dict()
        base.update({
            "chunk_id": self.chunk_id,
            "section": self.section,
            "chunk_order": self.chunk_order,
            "content_length": len(self.content),
            "validation_passed": self.validation_passed,
            "validation_errors": self.validation_errors,
            "retry_count": self.retry_count
        })
        return base


class ChunkExecutionManager(ExecutionManager):
    """Execution manager with chunk-aware task execution and validation."""

    def __init__(
        self,
        max_workers: int = 4,
        verbose: bool = False,
        validator: Callable = None,
        max_retries: int = 3
    ):
        """Initialize chunk execution manager.

        Args:
            max_workers: Maximum concurrent workers
            verbose: Enable verbose logging
            validator: Chunk validation function
            max_retries: Maximum retry attempts for failed chunks
        """
        super().__init__(max_workers=max_workers, verbose=verbose)
        self.logger = VerboseLogger("ChunkExecutionManager", verbose=verbose)
        self.validator = validator
        self.max_retries = max_retries
        self.chunk_results: Dict[str, ChunkExecutionResult] = {}

    def execute_chunk_task(
        self,
        chunk_id: str,
        section: str,
        chunk_order: int,
        generator_func: Callable,
        generator_args: Dict[str, Any] = None,
        validate: bool = True
    ) -> ChunkExecutionResult:
        """Execute a chunk generation task with validation.

        Args:
            chunk_id: Unique chunk identifier
            section: Document section
            chunk_order: Order within section
            generator_func: Function to generate chunk content
            generator_args: Arguments for generator function
            validate: Whether to validate after generation

        Returns:
            ChunkExecutionResult with generation and validation outcome
        """
        generator_args = generator_args or {}
        start_time = time.time()
        retry_count = 0

        self.logger.log('execution', f"Generating chunk {chunk_id} ({section}:{chunk_order})")

        while retry_count <= self.max_retries:
            try:
                # Generate chunk content
                content = generator_func(**generator_args)

                if not content:
                    raise ValueError("Generator returned empty content")

                # Validate if requested
                validation_passed = True
                validation_errors = []

                if validate and self.validator:
                    self.logger.log('debug', f"Validating chunk {chunk_id}")
                    try:
                        validation_result = self.validator(content, section)
                        if isinstance(validation_result, dict):
                            validation_passed = validation_result.get("is_valid", True)
                            validation_errors = validation_result.get("errors", [])
                        else:
                            validation_passed = bool(validation_result)
                    except Exception as e:
                        validation_passed = False
                        validation_errors = [f"Validation error: {str(e)}"]

                if validation_passed:
                    # Success
                    duration = time.time() - start_time
                    result = ChunkExecutionResult(
                        task_id=f"chunk_{chunk_id}",
                        success=True,
                        chunk_id=chunk_id,
                        section=section,
                        chunk_order=chunk_order,
                        content=content,
                        validation_passed=True,
                        duration=duration,
                        retry_count=retry_count
                    )

                    self.chunk_results[chunk_id] = result
                    self.logger.success(f"Chunk {chunk_id} generated and validated")

                    return result
                else:
                    # Validation failed, retry
                    retry_count += 1
                    self.logger.log('warning', f"Chunk {chunk_id} validation failed, retry {retry_count}/{self.max_retries}")

                    # Add validation errors to generator args for retry
                    generator_args["previous_errors"] = validation_errors
                    generator_args["retry_attempt"] = retry_count

            except Exception as e:
                retry_count += 1
                self.logger.error(f"Chunk {chunk_id} generation failed: {str(e)}")

                if retry_count > self.max_retries:
                    break

                generator_args["previous_error"] = str(e)
                generator_args["retry_attempt"] = retry_count

        # All retries exhausted
        duration = time.time() - start_time
        result = ChunkExecutionResult(
            task_id=f"chunk_{chunk_id}",
            success=False,
            chunk_id=chunk_id,
            section=section,
            chunk_order=chunk_order,
            content="",
            validation_passed=False,
            validation_errors=validation_errors if 'validation_errors' in dir() else [],
            error=f"Failed after {retry_count} retries",
            duration=duration,
            retry_count=retry_count
        )

        self.chunk_results[chunk_id] = result
        self.logger.error(f"Chunk {chunk_id} failed after {retry_count} retries")

        return result

    def execute_section_chunks(
        self,
        section: str,
        chunk_configs: List[Dict[str, Any]],
        generator_func: Callable,
        sequential: bool = True
    ) -> List[ChunkExecutionResult]:
        """Execute all chunks for a section.

        Args:
            section: Section name
            chunk_configs: List of chunk configurations
            generator_func: Function to generate chunk content
            sequential: Whether to execute sequentially (for dependencies)

        Returns:
            List of ChunkExecutionResults
        """
        results = []

        self.logger.log('execution', f"Executing {len(chunk_configs)} chunks for section '{section}'")

        if sequential:
            # Execute sequentially to maintain dependencies
            previous_content = ""
            for config in chunk_configs:
                # Add previous content for context
                config["previous_content"] = previous_content

                result = self.execute_chunk_task(
                    chunk_id=config.get("chunk_id", f"{section}_{len(results)}"),
                    section=section,
                    chunk_order=config.get("chunk_order", len(results)),
                    generator_func=generator_func,
                    generator_args=config
                )

                results.append(result)

                if result.success:
                    previous_content = result.content
        else:
            # Execute in parallel
            futures = {}
            for config in chunk_configs:
                chunk_id = config.get("chunk_id", f"{section}_{len(futures)}")
                future = self.executor.submit(
                    self.execute_chunk_task,
                    chunk_id=chunk_id,
                    section=section,
                    chunk_order=config.get("chunk_order", len(futures)),
                    generator_func=generator_func,
                    generator_args=config
                )
                futures[future] = chunk_id

            for future in as_completed(futures):
                result = future.result()
                results.append(result)

        # Sort by chunk order
        results.sort(key=lambda r: r.chunk_order)

        success_count = len([r for r in results if r.success])
        self.logger.log('info', f"Section '{section}': {success_count}/{len(results)} chunks succeeded")

        return results

    def execute_document_chunks(
        self,
        sections: List[str],
        section_configs: Dict[str, List[Dict[str, Any]]],
        generator_func: Callable,
        parallel_sections: bool = False
    ) -> Dict[str, List[ChunkExecutionResult]]:
        """Execute chunks for an entire document.

        Args:
            sections: List of section names in order
            section_configs: Chunk configurations per section
            generator_func: Function to generate chunk content
            parallel_sections: Whether to execute sections in parallel

        Returns:
            Dictionary of section -> results
        """
        all_results = {}

        self.logger.log('execution', f"Executing document with {len(sections)} sections")

        if parallel_sections:
            # Execute sections in parallel
            futures = {}
            for section in sections:
                configs = section_configs.get(section, [])
                future = self.executor.submit(
                    self.execute_section_chunks,
                    section=section,
                    chunk_configs=configs,
                    generator_func=generator_func,
                    sequential=True  # Within section, still sequential
                )
                futures[future] = section

            for future in as_completed(futures):
                section = futures[future]
                all_results[section] = future.result()
        else:
            # Execute sections sequentially
            previous_section_content = ""
            for section in sections:
                configs = section_configs.get(section, [])

                # Add previous section context
                for config in configs:
                    config["previous_section_content"] = previous_section_content

                results = self.execute_section_chunks(
                    section=section,
                    chunk_configs=configs,
                    generator_func=generator_func,
                    sequential=True
                )

                all_results[section] = results

                # Collect section content for next section
                previous_section_content = "\n".join([
                    r.content for r in results if r.success
                ])

        # Summary
        total_chunks = sum(len(r) for r in all_results.values())
        success_chunks = sum(len([c for c in r if c.success]) for r in all_results.values())
        self.logger.success(f"Document complete: {success_chunks}/{total_chunks} chunks succeeded")

        return all_results

    def get_chunk_results(self) -> Dict[str, ChunkExecutionResult]:
        """Get all chunk execution results."""
        return self.chunk_results

    def get_failed_chunks(self) -> List[ChunkExecutionResult]:
        """Get all failed chunk results."""
        return [r for r in self.chunk_results.values() if not r.success]

    def get_section_results(self, section: str) -> List[ChunkExecutionResult]:
        """Get results for a specific section."""
        return [
            r for r in self.chunk_results.values()
            if r.section == section
        ]

