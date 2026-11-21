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
        """Decompose a goal into a task graph with real tasks."""
        self.logger.log('planning', f"Planning goal: {goal}")

        graph = TaskGraph(goal=goal)
        context = context or {}

        # Decompose based on goal type
        if "research" in goal.lower() or "world" in goal.lower():
            self._add_research_tasks(graph, context)
        elif "outline" in goal.lower():
            self._add_outline_tasks(graph, context)
        elif "sequence" in goal.lower() or "writing" in goal.lower():
            self._add_sequence_tasks(graph, context)
        elif "story" in goal.lower():
            self._add_story_phase_tasks(graph, context)
        else:
            # Default: create generic tasks
            self._add_generic_tasks(graph, context)

        self.graphs[graph.id] = graph
        self.logger.success(f"Created task graph with {len(graph.tasks)} tasks")
        return graph

    def _add_research_tasks(self, graph: TaskGraph, context: Dict) -> None:
        """Add tasks for research & world-building phase."""
        tasks = [
            Task(name="Extract World Elements", description="Extract locations, characters, props from pitch", priority=TaskPriority.HIGH),
            Task(name="Period Research", description="Research historical/cultural context", priority=TaskPriority.HIGH),
            Task(name="Character Psychology", description="Develop character psychological profiles", priority=TaskPriority.NORMAL),
            Task(name="Location Details", description="Expand location descriptions with period details", priority=TaskPriority.NORMAL),
            Task(name="Props Enrichment", description="Enrich props with visual keywords and production notes", priority=TaskPriority.NORMAL),
            Task(name="Validate World Bible", description="QA check on world bible completeness", priority=TaskPriority.NORMAL),
        ]

        # Set dependencies
        tasks[1].dependencies.add(tasks[0].id)  # Period research depends on extraction
        tasks[2].dependencies.add(tasks[0].id)  # Psychology depends on extraction
        tasks[3].dependencies.add(tasks[1].id)  # Location details depend on period research
        tasks[4].dependencies.add(tasks[0].id)  # Props depend on extraction
        tasks[5].dependencies.update({t.id for t in tasks[:5]})  # Validation depends on all

        for task in tasks:
            graph.add_task(task)

        # Add mandatory tag validation task for world bible
        tag_validation_task = Task(
            name="Validate World Bible Tags",
            description="MANDATORY: Ensure all WORLD_BIBLE entries have proper tag IDs (CHAR_, LOC_, PROP_, ENV_)",
            priority=TaskPriority.CRITICAL
        )
        tag_validation_task.dependencies.add(tasks[5].id)  # Depends on world bible validation
        graph.add_task(tag_validation_task)

    def _add_outline_tasks(self, graph: TaskGraph, context: Dict) -> None:
        """Add tasks for story outline phase."""
        tasks = [
            Task(name="Extract Story Structure", description="Identify acts, sequences, scenes from pitch", priority=TaskPriority.HIGH),
            Task(name="Define Sequences", description="Create sequence seeds with emotional arcs", priority=TaskPriority.HIGH),
            Task(name="Scene Breakdown", description="Break sequences into individual scenes", priority=TaskPriority.NORMAL),
            Task(name="Continuity Check", description="Verify continuity between sequences", priority=TaskPriority.NORMAL),
            Task(name="Validate Outline", description="QA check on story structure", priority=TaskPriority.NORMAL),
        ]

        # Set dependencies
        tasks[1].dependencies.add(tasks[0].id)
        tasks[2].dependencies.add(tasks[1].id)
        tasks[3].dependencies.add(tasks[2].id)
        tasks[4].dependencies.update({t.id for t in tasks[:4]})

        for task in tasks:
            graph.add_task(task)

        # Add mandatory tag validation task for outline
        tag_validation_task = Task(
            name="Validate Outline Tags",
            description="MANDATORY: Verify all scenes in outline reference WORLD_BIBLE tags - DO NOT INVENT TAGS",
            priority=TaskPriority.CRITICAL
        )
        tag_validation_task.dependencies.add(tasks[4].id)  # Depends on outline validation
        graph.add_task(tag_validation_task)

    def _add_sequence_tasks(self, graph: TaskGraph, context: Dict) -> None:
        """Add tasks for sequence-by-sequence writing phase."""
        num_sequences = context.get("num_sequences", 5)

        # Create tasks for each sequence
        seq_tasks = []
        for i in range(num_sequences):
            task = Task(
                name=f"Write Sequence {i+1}",
                description=f"Write sequence {i+1} with full scene details",
                priority=TaskPriority.NORMAL
            )
            seq_tasks.append(task)
            graph.add_task(task)

        # Set linear dependencies between sequences
        for i in range(1, len(seq_tasks)):
            seq_tasks[i].dependencies.add(seq_tasks[i-1].id)

        # Add compilation task
        compile_task = Task(
            name="Compile Sequences",
            description="Merge all sequences into final document",
            priority=TaskPriority.NORMAL
        )
        compile_task.dependencies.update({t.id for t in seq_tasks})
        graph.add_task(compile_task)

        # Add mandatory tag validation task
        tag_validation_task = Task(
            name="Validate Scene Tags",
            description="MANDATORY: Verify all scenes use WORLD_BIBLE tags (CHAR_, LOC_, PROP_, ENV_) - DO NOT INVENT TAGS",
            priority=TaskPriority.CRITICAL
        )
        tag_validation_task.dependencies.add(compile_task.id)
        graph.add_task(tag_validation_task)

    def _add_story_phase_tasks(self, graph: TaskGraph, context: Dict) -> None:
        """Add tasks for complete story writing pipeline."""
        phases = [
            ("Research & World-Building", "Extract world elements and create WORLD_BIBLE.json", TaskPriority.HIGH),
            ("Story Outline", "Create story structure and sequence seeds", TaskPriority.HIGH),
            ("Sequential Writing", "Write sequences with full scene details", TaskPriority.HIGH),
            ("Integration & Polish", "Merge sequences and polish final document", TaskPriority.NORMAL),
            ("Validation", "QA check on final story document", TaskPriority.NORMAL),
        ]

        phase_tasks = []
        for phase_name, description, priority in phases:
            task = Task(name=phase_name, description=description, priority=priority)
            phase_tasks.append(task)
            graph.add_task(task)

        # Set linear dependencies between phases
        for i in range(1, len(phase_tasks)):
            phase_tasks[i].dependencies.add(phase_tasks[i-1].id)

        # Add mandatory tag validation task after validation phase
        tag_validation_task = Task(
            name="Validate All Scene Tags",
            description="MANDATORY: Verify all scenes use WORLD_BIBLE tags (CHAR_, LOC_, PROP_, ENV_) - DO NOT INVENT TAGS",
            priority=TaskPriority.CRITICAL
        )
        tag_validation_task.dependencies.add(phase_tasks[-1].id)  # Depends on validation phase
        graph.add_task(tag_validation_task)

    def _add_generic_tasks(self, graph: TaskGraph, context: Dict) -> None:
        """Add generic tasks for unknown goal types."""
        task = Task(
            name="Process Goal",
            description=f"Process: {graph.goal[:50]}...",
            priority=TaskPriority.NORMAL
        )
        graph.add_task(task)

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

    def add_mandatory_tag_validation(self, graph: TaskGraph, depends_on_task_id: str = None) -> Task:
        """Add a mandatory tag validation task to a graph.

        This task ensures all scenes use WORLD_BIBLE tags and don't invent new ones.

        Args:
            graph: TaskGraph to add the task to
            depends_on_task_id: Task ID this validation depends on (if None, no dependencies)

        Returns:
            The created tag validation task
        """
        tag_validation_task = Task(
            name="Validate Scene Tags (MANDATORY)",
            description="MANDATORY: Verify all scenes use WORLD_BIBLE tags (CHAR_, LOC_, PROP_, ENV_) - DO NOT INVENT TAGS. Every scene must have location tags from WORLD_BIBLE.",
            priority=TaskPriority.CRITICAL,
            parameters={
                "check_all_scenes": True,
                "require_location_tags": True,
                "require_character_tags": True,
                "allow_invented_tags": False,
                "world_bible_source": "WORLD_BIBLE.json"
            }
        )

        if depends_on_task_id:
            tag_validation_task.dependencies.add(depends_on_task_id)

        graph.add_task(tag_validation_task)
        self.logger.log('info', f"Added mandatory tag validation task to graph {graph.id}")

        return tag_validation_task


# =============================================================================
# CHUNKED DOCUMENT TASK PLANNING
# =============================================================================

class ChunkTaskType(Enum):
    """Types of chunk-related tasks."""
    GENERATE_CHUNK = "generate_chunk"
    VALIDATE_CHUNK = "validate_chunk"
    RETRY_CHUNK = "retry_chunk"
    MERGE_CHUNKS = "merge_chunks"
    CHECKPOINT = "checkpoint"


@dataclass
class ChunkTask(Task):
    """A task specifically for chunk generation/validation."""
    chunk_id: str = ""
    section: str = ""
    chunk_order: int = 0
    chunk_type: ChunkTaskType = ChunkTaskType.GENERATE_CHUNK
    token_budget: int = 2000
    validation_required: bool = True
    retry_count: int = 0
    max_retries: int = 3
    previous_chunk_ids: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        base = super().to_dict()
        base.update({
            "chunk_id": self.chunk_id,
            "section": self.section,
            "chunk_order": self.chunk_order,
            "chunk_type": self.chunk_type.value,
            "token_budget": self.token_budget,
            "validation_required": self.validation_required,
            "retry_count": self.retry_count,
            "max_retries": self.max_retries,
            "previous_chunk_ids": self.previous_chunk_ids
        })
        return base


@dataclass
class ChunkedTaskGraph(TaskGraph):
    """Task graph specifically for chunked document generation."""
    document_type: str = ""
    sections: List[str] = field(default_factory=list)
    chunk_size: int = 2000  # Target tokens per chunk
    total_chunks: int = 0
    completed_chunks: int = 0
    failed_chunks: int = 0

    def get_section_tasks(self, section: str) -> List[ChunkTask]:
        """Get all chunk tasks for a section."""
        return [
            t for t in self.tasks.values()
            if isinstance(t, ChunkTask) and t.section == section
        ]

    def get_pending_chunks(self) -> List[ChunkTask]:
        """Get all pending chunk generation tasks."""
        return [
            t for t in self.tasks.values()
            if isinstance(t, ChunkTask)
            and t.chunk_type == ChunkTaskType.GENERATE_CHUNK
            and t.status in (TaskStatus.PENDING, TaskStatus.READY)
        ]

    def get_validation_tasks(self) -> List[ChunkTask]:
        """Get all pending validation tasks."""
        return [
            t for t in self.tasks.values()
            if isinstance(t, ChunkTask)
            and t.chunk_type == ChunkTaskType.VALIDATE_CHUNK
            and t.status in (TaskStatus.PENDING, TaskStatus.READY)
        ]

    def get_progress(self) -> Dict[str, Any]:
        """Get progress summary."""
        chunk_tasks = [t for t in self.tasks.values() if isinstance(t, ChunkTask)]
        gen_tasks = [t for t in chunk_tasks if t.chunk_type == ChunkTaskType.GENERATE_CHUNK]

        completed = len([t for t in gen_tasks if t.status == TaskStatus.COMPLETED])
        failed = len([t for t in gen_tasks if t.status == TaskStatus.FAILED])
        pending = len([t for t in gen_tasks if t.status in (TaskStatus.PENDING, TaskStatus.READY)])

        return {
            "total_chunks": len(gen_tasks),
            "completed": completed,
            "failed": failed,
            "pending": pending,
            "progress_pct": (completed / len(gen_tasks) * 100) if gen_tasks else 0,
            "sections": {
                section: len(self.get_section_tasks(section))
                for section in self.sections
            }
        }

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        base = super().to_dict()
        base.update({
            "document_type": self.document_type,
            "sections": self.sections,
            "chunk_size": self.chunk_size,
            "progress": self.get_progress()
        })
        return base


class ChunkedDocumentPlanner(TaskPlanner):
    """Plans chunked document generation with micro-tasks."""

    # Default section configurations for different document types
    DOCUMENT_SECTIONS = {
        "world_bible": ["characters", "locations", "props", "timeline", "themes"],
        "story_document": ["setup", "rising_action", "climax", "falling_action", "resolution"],
        "storyboard_prompts": ["sequence_1", "sequence_2", "sequence_3"],
        "character_bible": ["background", "personality", "relationships", "arc"],
        "research_doc": ["overview", "analysis", "findings", "recommendations"]
    }

    # Default chunk sizes per document type
    CHUNK_SIZES = {
        "world_bible": 1500,
        "story_document": 2000,
        "storyboard_prompts": 1000,
        "character_bible": 1500,
        "research_doc": 2000
    }

    def __init__(self, verbose: bool = False):
        super().__init__(verbose=verbose)
        self.logger = VerboseLogger("ChunkedDocumentPlanner", verbose=verbose)
        self.chunked_graphs: Dict[str, ChunkedTaskGraph] = {}

    def create_chunked_document_plan(
        self,
        document_type: str,
        sections: List[str] = None,
        chunks_per_section: int = 3,
        chunk_size: int = None,
        goal: str = ""
    ) -> ChunkedTaskGraph:
        """Create a task graph for chunked document generation.

        Args:
            document_type: Type of document to generate
            sections: List of sections (uses defaults if None)
            chunks_per_section: Number of chunks per section
            chunk_size: Target tokens per chunk
            goal: High-level goal description

        Returns:
            ChunkedTaskGraph with all chunk tasks
        """
        self.logger.log('planning', f"Creating chunked plan for {document_type}")

        # Get sections
        if sections is None:
            sections = self.DOCUMENT_SECTIONS.get(document_type, ["content"])

        # Get chunk size
        if chunk_size is None:
            chunk_size = self.CHUNK_SIZES.get(document_type, 2000)

        # Create graph
        graph = ChunkedTaskGraph(
            goal=goal or f"Generate {document_type} in chunks",
            document_type=document_type,
            sections=sections,
            chunk_size=chunk_size
        )

        # Create tasks for each section
        previous_section_last_chunk = None

        for section_idx, section in enumerate(sections):
            section_chunk_ids = []

            for chunk_idx in range(chunks_per_section):
                chunk_id = f"{section}_{chunk_idx}"

                # Create generation task
                gen_task = ChunkTask(
                    name=f"Generate {section} chunk {chunk_idx + 1}",
                    description=f"Generate chunk {chunk_idx + 1} of {chunks_per_section} for section '{section}'",
                    goal=f"Generate content for {section}",
                    chunk_id=chunk_id,
                    section=section,
                    chunk_order=chunk_idx,
                    chunk_type=ChunkTaskType.GENERATE_CHUNK,
                    token_budget=chunk_size,
                    previous_chunk_ids=section_chunk_ids.copy(),
                    priority=TaskPriority.NORMAL
                )

                # Add dependency on previous chunk in section
                if section_chunk_ids:
                    gen_task.dependencies.add(section_chunk_ids[-1])

                # Add dependency on previous section's last chunk (for continuity)
                if previous_section_last_chunk and chunk_idx == 0:
                    gen_task.dependencies.add(previous_section_last_chunk)

                graph.add_task(gen_task)
                section_chunk_ids.append(gen_task.id)

                # Create validation task
                val_task = ChunkTask(
                    name=f"Validate {section} chunk {chunk_idx + 1}",
                    description=f"Validate chunk {chunk_idx + 1} using Claude Haiku",
                    chunk_id=chunk_id,
                    section=section,
                    chunk_order=chunk_idx,
                    chunk_type=ChunkTaskType.VALIDATE_CHUNK,
                    priority=TaskPriority.HIGH
                )
                val_task.dependencies.add(gen_task.id)
                graph.add_task(val_task)

            # Track last chunk of section for next section dependency
            if section_chunk_ids:
                previous_section_last_chunk = section_chunk_ids[-1]

        # Add final merge task
        merge_task = ChunkTask(
            name=f"Merge all {document_type} chunks",
            description="Merge all validated chunks into final document",
            chunk_type=ChunkTaskType.MERGE_CHUNKS,
            priority=TaskPriority.HIGH
        )
        # Depend on all validation tasks
        for task in graph.tasks.values():
            if isinstance(task, ChunkTask) and task.chunk_type == ChunkTaskType.VALIDATE_CHUNK:
                merge_task.dependencies.add(task.id)
        graph.add_task(merge_task)

        # Calculate execution order
        graph.execution_order = self._calculate_execution_order(graph)
        graph.total_chunks = len(sections) * chunks_per_section

        # Store graph
        self.chunked_graphs[graph.id] = graph
        self.graphs[graph.id] = graph

        self.logger.success(f"Created plan with {len(graph.tasks)} tasks for {graph.total_chunks} chunks")

        return graph

    def _calculate_execution_order(self, graph: ChunkedTaskGraph) -> List[str]:
        """Calculate topological execution order."""
        order = []
        visited = set()

        def visit(task_id: str):
            if task_id in visited:
                return
            visited.add(task_id)
            task = graph.tasks.get(task_id)
            if task:
                for dep_id in task.dependencies:
                    visit(dep_id)
                order.append(task_id)

        for task_id in graph.tasks:
            visit(task_id)

        return order

    def schedule_retry(self, graph_id: str, task_id: str) -> Optional[ChunkTask]:
        """Schedule a retry for a failed chunk task.

        Args:
            graph_id: Graph ID
            task_id: Failed task ID

        Returns:
            New retry task or None if max retries exceeded
        """
        if graph_id not in self.chunked_graphs:
            return None

        graph = self.chunked_graphs[graph_id]
        original_task = graph.tasks.get(task_id)

        if not isinstance(original_task, ChunkTask):
            return None

        if original_task.retry_count >= original_task.max_retries:
            self.logger.error(f"Max retries exceeded for {original_task.name}")
            return None

        # Create retry task
        retry_task = ChunkTask(
            name=f"Retry {original_task.section} chunk {original_task.chunk_order + 1}",
            description=f"Retry attempt {original_task.retry_count + 1} for failed chunk",
            chunk_id=original_task.chunk_id,
            section=original_task.section,
            chunk_order=original_task.chunk_order,
            chunk_type=ChunkTaskType.RETRY_CHUNK,
            token_budget=original_task.token_budget,
            retry_count=original_task.retry_count + 1,
            previous_chunk_ids=original_task.previous_chunk_ids,
            priority=TaskPriority.HIGH
        )

        graph.add_task(retry_task)
        self.logger.log('info', f"Scheduled retry for {original_task.name}")

        return retry_task

    def get_chunked_graph(self, graph_id: str) -> Optional[ChunkedTaskGraph]:
        """Get a chunked task graph by ID."""
        return self.chunked_graphs.get(graph_id)

