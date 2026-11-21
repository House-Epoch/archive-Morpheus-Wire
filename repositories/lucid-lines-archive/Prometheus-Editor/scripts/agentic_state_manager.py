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


# =============================================================================
# CHUNK STATE MANAGEMENT
# =============================================================================

@dataclass
class ChunkState:
    """State of a document chunk during generation."""
    chunk_id: str
    task_id: str
    section: str
    chunk_order: int
    status: str = "pending"  # pending, generating, validating, valid, invalid, persisted
    content: str = ""
    validation_result: Dict[str, Any] = field(default_factory=dict)
    retry_count: int = 0
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now().isoformat())
    error: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "chunk_id": self.chunk_id,
            "task_id": self.task_id,
            "section": self.section,
            "chunk_order": self.chunk_order,
            "status": self.status,
            "content_length": len(self.content),
            "validation_result": self.validation_result,
            "retry_count": self.retry_count,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "error": self.error
        }


@dataclass
class ChunkRunState:
    """State of an entire chunked document generation run."""
    run_id: str
    document_type: str
    graph_id: str
    status: str = "running"  # running, paused, completed, failed
    chunks: Dict[str, ChunkState] = field(default_factory=dict)
    sections: List[str] = field(default_factory=list)
    current_section: str = ""
    current_chunk_order: int = 0
    started_at: str = field(default_factory=lambda: datetime.now().isoformat())
    last_checkpoint: Optional[str] = None
    total_chunks: int = 0
    completed_chunks: int = 0
    failed_chunks: int = 0

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "run_id": self.run_id,
            "document_type": self.document_type,
            "graph_id": self.graph_id,
            "status": self.status,
            "chunks": {cid: c.to_dict() for cid, c in self.chunks.items()},
            "sections": self.sections,
            "current_section": self.current_section,
            "current_chunk_order": self.current_chunk_order,
            "started_at": self.started_at,
            "last_checkpoint": self.last_checkpoint,
            "total_chunks": self.total_chunks,
            "completed_chunks": self.completed_chunks,
            "failed_chunks": self.failed_chunks,
            "progress_pct": (self.completed_chunks / self.total_chunks * 100) if self.total_chunks else 0
        }


class ChunkStateManager(StateManager):
    """Extended state manager with chunk-aware state tracking."""

    def __init__(self, max_history: int = 100, verbose: bool = False):
        super().__init__(max_history=max_history, verbose=verbose)
        self.logger = VerboseLogger("ChunkStateManager", verbose=verbose)

        # Chunk run tracking
        self.chunk_runs: Dict[str, ChunkRunState] = {}
        self.active_run_id: Optional[str] = None

        # Checkpoint storage
        self.checkpoints: Dict[str, Dict[str, Any]] = {}

    def start_chunk_run(
        self,
        run_id: str,
        document_type: str,
        graph_id: str,
        sections: List[str],
        total_chunks: int
    ) -> ChunkRunState:
        """Start a new chunked document generation run.

        Args:
            run_id: Unique run identifier
            document_type: Type of document being generated
            graph_id: Associated task graph ID
            sections: List of document sections
            total_chunks: Total number of chunks to generate

        Returns:
            New ChunkRunState
        """
        run_state = ChunkRunState(
            run_id=run_id,
            document_type=document_type,
            graph_id=graph_id,
            sections=sections,
            current_section=sections[0] if sections else "",
            total_chunks=total_chunks
        )

        self.chunk_runs[run_id] = run_state
        self.active_run_id = run_id

        self.logger.log('info', f"Started chunk run {run_id} for {document_type}")

        return run_state

    def register_chunk(
        self,
        run_id: str,
        chunk_id: str,
        task_id: str,
        section: str,
        chunk_order: int
    ) -> ChunkState:
        """Register a chunk in a run.

        Args:
            run_id: Run ID
            chunk_id: Chunk ID
            task_id: Associated task ID
            section: Document section
            chunk_order: Order within section

        Returns:
            New ChunkState
        """
        if run_id not in self.chunk_runs:
            raise ValueError(f"Unknown run ID: {run_id}")

        chunk_state = ChunkState(
            chunk_id=chunk_id,
            task_id=task_id,
            section=section,
            chunk_order=chunk_order
        )

        self.chunk_runs[run_id].chunks[chunk_id] = chunk_state

        return chunk_state

    def update_chunk_status(
        self,
        run_id: str,
        chunk_id: str,
        status: str,
        content: str = None,
        validation_result: Dict[str, Any] = None,
        error: str = None
    ) -> None:
        """Update chunk status.

        Args:
            run_id: Run ID
            chunk_id: Chunk ID
            status: New status
            content: Chunk content (if generated)
            validation_result: Validation result (if validated)
            error: Error message (if failed)
        """
        if run_id not in self.chunk_runs:
            return

        run = self.chunk_runs[run_id]
        if chunk_id not in run.chunks:
            return

        chunk = run.chunks[chunk_id]
        chunk.status = status
        chunk.updated_at = datetime.now().isoformat()

        if content is not None:
            chunk.content = content
        if validation_result is not None:
            chunk.validation_result = validation_result
        if error is not None:
            chunk.error = error

        # Update run counters
        if status == "valid" or status == "persisted":
            run.completed_chunks = len([c for c in run.chunks.values() if c.status in ("valid", "persisted")])
        elif status == "invalid":
            run.failed_chunks = len([c for c in run.chunks.values() if c.status == "invalid"])

        # Update current position
        run.current_section = chunk.section
        run.current_chunk_order = chunk.chunk_order

        self.logger.log('debug', f"Chunk {chunk_id} status: {status}")

    def create_chunk_checkpoint(self, run_id: str) -> str:
        """Create a checkpoint for a chunk run.

        Args:
            run_id: Run ID

        Returns:
            Checkpoint ID
        """
        if run_id not in self.chunk_runs:
            raise ValueError(f"Unknown run ID: {run_id}")

        run = self.chunk_runs[run_id]
        checkpoint_id = f"{run_id}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"

        # Store checkpoint
        self.checkpoints[checkpoint_id] = {
            "checkpoint_id": checkpoint_id,
            "run_id": run_id,
            "created_at": datetime.now().isoformat(),
            "run_state": run.to_dict(),
            "state_snapshot": self.create_snapshot().to_dict()
        }

        run.last_checkpoint = checkpoint_id

        self.logger.log('info', f"Created checkpoint {checkpoint_id}")

        return checkpoint_id

    def resume_from_chunk(
        self,
        run_id: str,
        checkpoint_id: str = None
    ) -> Optional[ChunkRunState]:
        """Resume a chunk run from a checkpoint.

        Args:
            run_id: Run ID to resume
            checkpoint_id: Specific checkpoint (latest if None)

        Returns:
            Restored ChunkRunState or None
        """
        # Find checkpoint
        if checkpoint_id is None:
            # Find latest checkpoint for this run
            run_checkpoints = [
                (cid, cp) for cid, cp in self.checkpoints.items()
                if cp.get("run_id") == run_id
            ]
            if not run_checkpoints:
                self.logger.error(f"No checkpoints found for run {run_id}")
                return None

            # Sort by creation time and get latest
            run_checkpoints.sort(key=lambda x: x[1].get("created_at", ""), reverse=True)
            checkpoint_id = run_checkpoints[0][0]

        if checkpoint_id not in self.checkpoints:
            self.logger.error(f"Checkpoint {checkpoint_id} not found")
            return None

        checkpoint = self.checkpoints[checkpoint_id]

        # Restore run state
        run_data = checkpoint.get("run_state", {})

        # Recreate ChunkRunState
        run_state = ChunkRunState(
            run_id=run_data.get("run_id", run_id),
            document_type=run_data.get("document_type", ""),
            graph_id=run_data.get("graph_id", ""),
            status="running",  # Resume as running
            sections=run_data.get("sections", []),
            current_section=run_data.get("current_section", ""),
            current_chunk_order=run_data.get("current_chunk_order", 0),
            started_at=run_data.get("started_at", datetime.now().isoformat()),
            last_checkpoint=checkpoint_id,
            total_chunks=run_data.get("total_chunks", 0),
            completed_chunks=run_data.get("completed_chunks", 0),
            failed_chunks=run_data.get("failed_chunks", 0)
        )

        # Restore chunk states
        for chunk_id, chunk_data in run_data.get("chunks", {}).items():
            chunk_state = ChunkState(
                chunk_id=chunk_data.get("chunk_id", chunk_id),
                task_id=chunk_data.get("task_id", ""),
                section=chunk_data.get("section", ""),
                chunk_order=chunk_data.get("chunk_order", 0),
                status=chunk_data.get("status", "pending"),
                validation_result=chunk_data.get("validation_result", {}),
                retry_count=chunk_data.get("retry_count", 0),
                created_at=chunk_data.get("created_at", ""),
                updated_at=chunk_data.get("updated_at", ""),
                error=chunk_data.get("error")
            )
            run_state.chunks[chunk_id] = chunk_state

        self.chunk_runs[run_id] = run_state
        self.active_run_id = run_id

        self.logger.success(f"Resumed run {run_id} from checkpoint {checkpoint_id}")
        self.logger.log('info', f"Progress: {run_state.completed_chunks}/{run_state.total_chunks} chunks")

        return run_state

    def get_pending_chunks(self, run_id: str) -> List[ChunkState]:
        """Get chunks that still need to be processed.

        Args:
            run_id: Run ID

        Returns:
            List of pending ChunkStates
        """
        if run_id not in self.chunk_runs:
            return []

        run = self.chunk_runs[run_id]
        return [
            chunk for chunk in run.chunks.values()
            if chunk.status in ("pending", "invalid")
        ]

    def get_run_progress(self, run_id: str) -> Dict[str, Any]:
        """Get progress summary for a run.

        Args:
            run_id: Run ID

        Returns:
            Progress summary
        """
        if run_id not in self.chunk_runs:
            return {}

        run = self.chunk_runs[run_id]

        return {
            "run_id": run_id,
            "status": run.status,
            "total_chunks": run.total_chunks,
            "completed_chunks": run.completed_chunks,
            "failed_chunks": run.failed_chunks,
            "pending_chunks": run.total_chunks - run.completed_chunks - run.failed_chunks,
            "progress_pct": (run.completed_chunks / run.total_chunks * 100) if run.total_chunks else 0,
            "current_section": run.current_section,
            "current_chunk_order": run.current_chunk_order,
            "last_checkpoint": run.last_checkpoint
        }

    def complete_run(self, run_id: str, status: str = "completed") -> None:
        """Mark a run as complete.

        Args:
            run_id: Run ID
            status: Final status (completed or failed)
        """
        if run_id in self.chunk_runs:
            self.chunk_runs[run_id].status = status
            self.logger.success(f"Run {run_id} {status}")

