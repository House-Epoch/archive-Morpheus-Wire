#!/usr/bin/env python3
"""Chunk Manager - Incremental document building with validation and recovery.

Enables piecewise construction of large documents (research docs, world bibles,
storyboard prompts) by breaking them into validated chunks that avoid API token limits.

Key Features:
- Per-chunk metadata tracking (task ID, section, order, timestamps, validation status)
- Chunk buffers for incremental document assembly
- On-demand document reconstruction from stored chunks
- Atomic persistence with checkpoint/recovery support
- Integration with Claude Haiku validation

Usage:
    from chunk_manager import ChunkManager, ChunkMetadata
    
    manager = ChunkManager(project_path, document_type="world_bible")
    
    # Add validated chunks
    chunk = manager.create_chunk(
        content="...",
        section="characters",
        task_id="task_123"
    )
    manager.add_chunk(chunk)
    
    # Reconstruct full document
    full_doc = manager.reconstruct_document()
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field, asdict
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Dict, List, Optional, Any, Callable
import hashlib


class ChunkStatus(Enum):
    """Status of a chunk in the pipeline."""
    PENDING = "pending"           # Created but not validated
    VALIDATING = "validating"     # Currently being validated
    VALID = "valid"               # Passed validation
    INVALID = "invalid"           # Failed validation
    RETRY = "retry"               # Scheduled for retry
    PERSISTED = "persisted"       # Saved to disk


class DocumentType(Enum):
    """Types of documents that can be built in chunks."""
    WORLD_BIBLE = "world_bible"
    STORY_DOCUMENT = "story_document"
    STORYBOARD_PROMPTS = "storyboard_prompts"
    CHARACTER_BIBLE = "character_bible"
    LOCATION_BIBLE = "location_bible"
    RESEARCH_DOC = "research_doc"


@dataclass
class ChunkMetadata:
    """Metadata for a single document chunk."""
    chunk_id: str = field(default_factory=lambda: str(uuid.uuid4())[:12])
    task_id: str = ""
    document_type: str = ""
    section: str = ""                    # Target section (e.g., "characters", "locations")
    chunk_order: int = 0                 # Order within section
    parent_chunk_id: Optional[str] = None
    
    # Timestamps
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    validated_at: Optional[str] = None
    persisted_at: Optional[str] = None
    
    # Validation
    status: str = ChunkStatus.PENDING.value
    validation_result: Optional[Dict[str, Any]] = None
    validation_errors: List[str] = field(default_factory=list)
    retry_count: int = 0
    max_retries: int = 3
    
    # References and dependencies
    references: List[str] = field(default_factory=list)  # Tags referenced in chunk
    dependencies: List[str] = field(default_factory=list)  # Chunk IDs this depends on
    
    # Content info
    content_hash: str = ""
    token_estimate: int = 0
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for serialization."""
        return asdict(self)
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ChunkMetadata":
        """Create from dictionary."""
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})


@dataclass
class Chunk:
    """A single chunk of document content with metadata."""
    metadata: ChunkMetadata
    content: str
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for serialization."""
        return {
            "metadata": self.metadata.to_dict(),
            "content": self.content
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Chunk":
        """Create from dictionary."""
        return cls(
            metadata=ChunkMetadata.from_dict(data["metadata"]),
            content=data["content"]
        )


class ChunkBuffer:
    """Buffer for accumulating chunks before document reconstruction."""
    
    def __init__(self, document_type: DocumentType):
        self.document_type = document_type
        self.chunks: Dict[str, List[Chunk]] = {}  # section -> chunks
        self.chunk_index: Dict[str, Chunk] = {}   # chunk_id -> chunk
        
    def add_chunk(self, chunk: Chunk) -> None:
        """Add a chunk to the buffer."""
        section = chunk.metadata.section or "default"
        if section not in self.chunks:
            self.chunks[section] = []
        self.chunks[section].append(chunk)
        self.chunk_index[chunk.metadata.chunk_id] = chunk
        # Sort by chunk_order
        self.chunks[section].sort(key=lambda c: c.metadata.chunk_order)
    
    def get_chunk(self, chunk_id: str) -> Optional[Chunk]:
        """Get a chunk by ID."""
        return self.chunk_index.get(chunk_id)
    
    def get_section_chunks(self, section: str) -> List[Chunk]:
        """Get all chunks for a section in order."""
        return self.chunks.get(section, [])
    
    def get_all_chunks(self) -> List[Chunk]:
        """Get all chunks in order."""
        all_chunks = []
        for section_chunks in self.chunks.values():
            all_chunks.extend(section_chunks)
        return sorted(all_chunks, key=lambda c: (c.metadata.section, c.metadata.chunk_order))
    
    def get_valid_chunks(self) -> List[Chunk]:
        """Get only validated chunks."""
        return [c for c in self.get_all_chunks() 
                if c.metadata.status in (ChunkStatus.VALID.value, ChunkStatus.PERSISTED.value)]
    
    def clear(self) -> None:
        """Clear all chunks."""
        self.chunks.clear()
        self.chunk_index.clear()


class ChunkManager:
    """Manages chunked document building with validation and persistence."""

    # Default chunk size limits (in estimated tokens)
    DEFAULT_CHUNK_SIZE = 2000      # Target chunk size
    MAX_CHUNK_SIZE = 4000          # Maximum chunk size
    MIN_CHUNK_SIZE = 500           # Minimum chunk size

    def __init__(
        self,
        project_path: Path,
        document_type: DocumentType | str,
        chunk_dir: Optional[Path] = None,
        validator: Optional[Callable[[Chunk], bool]] = None
    ):
        """Initialize chunk manager.

        Args:
            project_path: Path to project directory
            document_type: Type of document being built
            chunk_dir: Optional custom directory for chunk storage
            validator: Optional validation function for chunks
        """
        self.project_path = Path(project_path)
        self.document_type = (
            document_type if isinstance(document_type, DocumentType)
            else DocumentType(document_type)
        )

        # Set up chunk storage directory
        self.chunk_dir = chunk_dir or (self.project_path / "chunks" / self.document_type.value)
        self.chunk_dir.mkdir(parents=True, exist_ok=True)

        # Initialize buffer
        self.buffer = ChunkBuffer(self.document_type)

        # Validation callback
        self.validator = validator

        # Metadata file for tracking all chunks
        self.metadata_file = self.chunk_dir / "chunk_manifest.json"
        self._load_manifest()

    def _load_manifest(self) -> None:
        """Load chunk manifest from disk."""
        self.manifest: Dict[str, Any] = {
            "document_type": self.document_type.value,
            "created_at": datetime.now().isoformat(),
            "chunks": {},
            "sections": [],
            "last_checkpoint": None
        }

        if self.metadata_file.exists():
            try:
                with open(self.metadata_file, 'r', encoding='utf-8') as f:
                    self.manifest = json.load(f)
            except (json.JSONDecodeError, IOError):
                pass

    def _save_manifest(self) -> None:
        """Save chunk manifest to disk."""
        self.manifest["updated_at"] = datetime.now().isoformat()
        with open(self.metadata_file, 'w', encoding='utf-8') as f:
            json.dump(self.manifest, f, indent=2)

    def _compute_hash(self, content: str) -> str:
        """Compute content hash for deduplication."""
        return hashlib.sha256(content.encode('utf-8')).hexdigest()[:16]

    def _estimate_tokens(self, content: str) -> int:
        """Estimate token count (rough approximation)."""
        # Rough estimate: ~4 chars per token for English text
        return len(content) // 4

    def create_chunk(
        self,
        content: str,
        section: str,
        task_id: str = "",
        chunk_order: Optional[int] = None,
        references: Optional[List[str]] = None,
        dependencies: Optional[List[str]] = None
    ) -> Chunk:
        """Create a new chunk with metadata.

        Args:
            content: The chunk content
            section: Target section in the document
            task_id: ID of the task that generated this chunk
            chunk_order: Order within section (auto-assigned if None)
            references: Tags/references in this chunk
            dependencies: Chunk IDs this depends on

        Returns:
            New Chunk object
        """
        # Auto-assign chunk order if not provided
        if chunk_order is None:
            existing = self.buffer.get_section_chunks(section)
            chunk_order = len(existing)

        metadata = ChunkMetadata(
            task_id=task_id,
            document_type=self.document_type.value,
            section=section,
            chunk_order=chunk_order,
            references=references or [],
            dependencies=dependencies or [],
            content_hash=self._compute_hash(content),
            token_estimate=self._estimate_tokens(content)
        )

        return Chunk(metadata=metadata, content=content)

    def add_chunk(self, chunk: Chunk, validate: bool = True) -> bool:
        """Add a chunk to the buffer.

        Args:
            chunk: Chunk to add
            validate: Whether to validate before adding

        Returns:
            True if chunk was added successfully
        """
        # Validate if requested and validator is available
        if validate and self.validator:
            chunk.metadata.status = ChunkStatus.VALIDATING.value
            try:
                is_valid = self.validator(chunk)
                if is_valid:
                    chunk.metadata.status = ChunkStatus.VALID.value
                    chunk.metadata.validated_at = datetime.now().isoformat()
                else:
                    chunk.metadata.status = ChunkStatus.INVALID.value
                    return False
            except Exception as e:
                chunk.metadata.status = ChunkStatus.INVALID.value
                chunk.metadata.validation_errors.append(str(e))
                return False
        else:
            # No validation, mark as valid
            chunk.metadata.status = ChunkStatus.VALID.value

        # Add to buffer
        self.buffer.add_chunk(chunk)

        # Update manifest
        self.manifest["chunks"][chunk.metadata.chunk_id] = chunk.metadata.to_dict()
        if chunk.metadata.section not in self.manifest["sections"]:
            self.manifest["sections"].append(chunk.metadata.section)

        return True

    def persist_chunk(self, chunk: Chunk) -> Path:
        """Persist a single chunk to disk.

        Args:
            chunk: Chunk to persist

        Returns:
            Path to persisted chunk file
        """
        chunk_file = self.chunk_dir / f"{chunk.metadata.chunk_id}.json"

        with open(chunk_file, 'w', encoding='utf-8') as f:
            json.dump(chunk.to_dict(), f, indent=2)

        chunk.metadata.status = ChunkStatus.PERSISTED.value
        chunk.metadata.persisted_at = datetime.now().isoformat()

        # Update manifest
        self.manifest["chunks"][chunk.metadata.chunk_id] = chunk.metadata.to_dict()
        self._save_manifest()

        return chunk_file

    def load_chunk(self, chunk_id: str) -> Optional[Chunk]:
        """Load a chunk from disk.

        Args:
            chunk_id: ID of chunk to load

        Returns:
            Loaded Chunk or None if not found
        """
        chunk_file = self.chunk_dir / f"{chunk_id}.json"

        if not chunk_file.exists():
            return None

        try:
            with open(chunk_file, 'r', encoding='utf-8') as f:
                data = json.load(f)
            return Chunk.from_dict(data)
        except (json.JSONDecodeError, IOError):
            return None

    def checkpoint(self) -> Path:
        """Create a checkpoint of current state.

        Returns:
            Path to checkpoint file
        """
        checkpoint_id = datetime.now().strftime("%Y%m%d_%H%M%S")
        checkpoint_file = self.chunk_dir / f"checkpoint_{checkpoint_id}.json"

        # Persist all chunks in buffer
        for chunk in self.buffer.get_all_chunks():
            if chunk.metadata.status != ChunkStatus.PERSISTED.value:
                self.persist_chunk(chunk)

        # Save checkpoint metadata
        checkpoint_data = {
            "checkpoint_id": checkpoint_id,
            "created_at": datetime.now().isoformat(),
            "document_type": self.document_type.value,
            "chunk_ids": list(self.buffer.chunk_index.keys()),
            "sections": list(self.buffer.chunks.keys())
        }

        with open(checkpoint_file, 'w', encoding='utf-8') as f:
            json.dump(checkpoint_data, f, indent=2)

        self.manifest["last_checkpoint"] = checkpoint_id
        self._save_manifest()

        return checkpoint_file

    def restore_from_checkpoint(self, checkpoint_id: Optional[str] = None) -> bool:
        """Restore state from a checkpoint.

        Args:
            checkpoint_id: Specific checkpoint to restore (latest if None)

        Returns:
            True if restoration successful
        """
        if checkpoint_id is None:
            checkpoint_id = self.manifest.get("last_checkpoint")

        if not checkpoint_id:
            return False

        checkpoint_file = self.chunk_dir / f"checkpoint_{checkpoint_id}.json"

        if not checkpoint_file.exists():
            return False

        try:
            with open(checkpoint_file, 'r', encoding='utf-8') as f:
                checkpoint_data = json.load(f)

            # Clear current buffer
            self.buffer.clear()

            # Load all chunks from checkpoint
            for chunk_id in checkpoint_data.get("chunk_ids", []):
                chunk = self.load_chunk(chunk_id)
                if chunk:
                    self.buffer.add_chunk(chunk)

            return True
        except (json.JSONDecodeError, IOError):
            return False

    def reconstruct_document(
        self,
        sections: Optional[List[str]] = None,
        include_invalid: bool = False
    ) -> str:
        """Reconstruct full document from chunks.

        Args:
            sections: Specific sections to include (all if None)
            include_invalid: Whether to include invalid chunks

        Returns:
            Reconstructed document content
        """
        chunks = self.buffer.get_valid_chunks() if not include_invalid else self.buffer.get_all_chunks()

        if sections:
            chunks = [c for c in chunks if c.metadata.section in sections]

        # Group by section
        section_content: Dict[str, List[str]] = {}
        for chunk in chunks:
            section = chunk.metadata.section or "default"
            if section not in section_content:
                section_content[section] = []
            section_content[section].append(chunk.content)

        # Build document based on document type
        if self.document_type == DocumentType.WORLD_BIBLE:
            return self._reconstruct_json_document(section_content)
        else:
            return self._reconstruct_text_document(section_content)

    def _reconstruct_json_document(self, section_content: Dict[str, List[str]]) -> str:
        """Reconstruct a JSON document from sections."""
        result = {}
        for section, contents in section_content.items():
            # Try to parse each content as JSON and merge
            section_data = []
            for content in contents:
                try:
                    parsed = json.loads(content)
                    if isinstance(parsed, list):
                        section_data.extend(parsed)
                    elif isinstance(parsed, dict):
                        section_data.append(parsed)
                    else:
                        section_data.append(parsed)
                except json.JSONDecodeError:
                    # If not JSON, store as string
                    section_data.append(content)

            result[section] = section_data if len(section_data) > 1 else (section_data[0] if section_data else "")

        return json.dumps(result, indent=2, ensure_ascii=False)

    def _reconstruct_text_document(self, section_content: Dict[str, List[str]]) -> str:
        """Reconstruct a text document from sections."""
        parts = []
        for section, contents in section_content.items():
            if section != "default":
                parts.append(f"\n## {section.upper()}\n")
            parts.extend(contents)
        return "\n\n".join(parts)

    def get_statistics(self) -> Dict[str, Any]:
        """Get statistics about current chunk state."""
        all_chunks = self.buffer.get_all_chunks()
        valid_chunks = self.buffer.get_valid_chunks()

        return {
            "document_type": self.document_type.value,
            "total_chunks": len(all_chunks),
            "valid_chunks": len(valid_chunks),
            "sections": list(self.buffer.chunks.keys()),
            "total_tokens": sum(c.metadata.token_estimate for c in all_chunks),
            "valid_tokens": sum(c.metadata.token_estimate for c in valid_chunks),
            "pending_validation": len([c for c in all_chunks if c.metadata.status == ChunkStatus.PENDING.value]),
            "failed_validation": len([c for c in all_chunks if c.metadata.status == ChunkStatus.INVALID.value])
        }

