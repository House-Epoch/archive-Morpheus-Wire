"""
Archive Utilities - Centralized file archiving for Prometheus Director

When a file is archived, it is moved to an 'archive' subfolder within
the same directory, with a timestamp suffix.

Usage:
    from archive_utils import archive_file, archive_with_reason, archive_folder
    
    # Archive a single file (creates archive/ subfolder)
    archived_path = archive_file(Path("config/character_config.json"))
    # Result: config/archive/character_config_20231215_143022.json
    
    # Archive with a reason tag
    archived_path = archive_with_reason(path, "backup")
    # Result: config/archive/character_config_backup_20231215_143022.json
"""

import shutil
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Union


def get_archive_dir(file_path: Path, subfolder: str = "archive") -> Path:
    """Get or create the archive directory for a file."""
    archive_dir = file_path.parent / subfolder
    archive_dir.mkdir(parents=True, exist_ok=True)
    return archive_dir


def generate_archive_name(file_path: Path, timestamp: str = None, reason: str = None) -> str:
    """Generate an archive filename with timestamp and optional reason."""
    if timestamp is None:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    stem = file_path.stem
    suffix = file_path.suffix
    if reason:
        return f"{stem}_{reason}_{timestamp}{suffix}"
    return f"{stem}_{timestamp}{suffix}"


def archive_file(file_path: Union[str, Path], subfolder: str = "archive",
                 copy: bool = False, timestamp: str = None, verbose: bool = True) -> Optional[Path]:
    """Archive a file to an archive subfolder."""
    file_path = Path(file_path)
    if not file_path.exists() or not file_path.is_file():
        return None
    archive_dir = get_archive_dir(file_path, subfolder)
    archive_name = generate_archive_name(file_path, timestamp)
    archive_path = archive_dir / archive_name
    if copy:
        shutil.copy2(file_path, archive_path)
        action = "Copied"
    else:
        shutil.move(str(file_path), str(archive_path))
        action = "Archived"
    if verbose:
        print(f"  [{action.upper()}] {file_path.name} -> {subfolder}/{archive_name}")
    return archive_path


def archive_with_reason(file_path: Union[str, Path], reason: str, subfolder: str = "archive",
                        copy: bool = True, verbose: bool = True) -> Optional[Path]:
    """Archive a file with a reason tag in the filename."""
    file_path = Path(file_path)
    if not file_path.exists() or not file_path.is_file():
        return None
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    archive_dir = get_archive_dir(file_path, subfolder)
    archive_name = generate_archive_name(file_path, timestamp, reason)
    archive_path = archive_dir / archive_name
    if copy:
        shutil.copy2(file_path, archive_path)
        action = "Copied"
    else:
        shutil.move(str(file_path), str(archive_path))
        action = "Archived"
    if verbose:
        print(f"  [{action.upper()}] {file_path.name} -> {subfolder}/{archive_name}")
    return archive_path


def archive_files(file_paths: List[Union[str, Path]], subfolder: str = "archive",
                  copy: bool = False, verbose: bool = True) -> List[Path]:
    """Archive multiple files to their respective archive subfolders."""
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    archived = []
    for file_path in file_paths:
        result = archive_file(file_path, subfolder, copy, timestamp, verbose)
        if result:
            archived.append(result)
    return archived


def archive_folder(folder_path: Union[str, Path], subfolder: str = "archive",
                   timestamp: str = None, verbose: bool = True) -> Optional[Path]:
    """Archive an entire folder to an archive subfolder."""
    folder_path = Path(folder_path)
    if not folder_path.exists() or not folder_path.is_dir():
        return None
    if timestamp is None:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    archive_dir = folder_path.parent / subfolder
    archive_dir.mkdir(parents=True, exist_ok=True)
    archive_name = f"{folder_path.name}_{timestamp}"
    archive_path = archive_dir / archive_name
    shutil.move(str(folder_path), str(archive_path))
    if verbose:
        print(f"  [ARCHIVED] {folder_path.name}/ -> {subfolder}/{archive_name}/")
    return archive_path


def ensure_archive_dir(base_dir: Union[str, Path], subfolder: str = "archive") -> Path:
    """Ensure an archive directory exists within a base directory."""
    archive_dir = Path(base_dir) / subfolder
    archive_dir.mkdir(parents=True, exist_ok=True)
    return archive_dir


# =============================================================================
# CHUNK PERSISTENCE UTILITIES
# Atomic operations for crash-safe chunk storage and recovery
# =============================================================================

import json
import tempfile
import os
from typing import Dict, Any


def atomic_append_chunk(
    chunk_file: Union[str, Path],
    chunk_data: Dict[str, Any],
    verbose: bool = False
) -> bool:
    """Atomically append a chunk to a JSON Lines file.

    Uses write-to-temp-then-rename pattern for crash safety.
    Each line in the file is a complete JSON object.

    Args:
        chunk_file: Path to the chunk storage file (.jsonl)
        chunk_data: Chunk data to append
        verbose: Enable verbose logging

    Returns:
        True if successful
    """
    chunk_file = Path(chunk_file)
    chunk_file.parent.mkdir(parents=True, exist_ok=True)

    try:
        # Read existing content
        existing_lines = []
        if chunk_file.exists():
            with open(chunk_file, 'r', encoding='utf-8') as f:
                existing_lines = f.readlines()

        # Add new chunk
        new_line = json.dumps(chunk_data, ensure_ascii=False) + "\n"
        existing_lines.append(new_line)

        # Write to temp file first
        temp_fd, temp_path = tempfile.mkstemp(
            suffix='.jsonl',
            dir=chunk_file.parent
        )
        try:
            with os.fdopen(temp_fd, 'w', encoding='utf-8') as f:
                f.writelines(existing_lines)

            # Atomic rename
            os.replace(temp_path, chunk_file)

            if verbose:
                print(f"  [CHUNK] Appended to {chunk_file.name}")

            return True
        except Exception:
            # Clean up temp file on error
            if os.path.exists(temp_path):
                os.unlink(temp_path)
            raise

    except Exception as e:
        if verbose:
            print(f"  [ERROR] Failed to append chunk: {e}")
        return False


def checkpoint_chunks(
    chunks_dir: Union[str, Path],
    checkpoint_id: str,
    chunk_ids: List[str],
    metadata: Dict[str, Any] = None,
    verbose: bool = False
) -> Path:
    """Create a checkpoint of current chunk state.

    Saves a manifest of all chunks at this point for recovery.

    Args:
        chunks_dir: Directory containing chunks
        checkpoint_id: Unique checkpoint identifier
        chunk_ids: List of chunk IDs to include
        metadata: Additional checkpoint metadata
        verbose: Enable verbose logging

    Returns:
        Path to checkpoint file
    """
    chunks_dir = Path(chunks_dir)
    checkpoints_dir = chunks_dir / "checkpoints"
    checkpoints_dir.mkdir(parents=True, exist_ok=True)

    checkpoint_data = {
        "checkpoint_id": checkpoint_id,
        "created_at": datetime.now().isoformat(),
        "chunk_ids": chunk_ids,
        "chunk_count": len(chunk_ids),
        "metadata": metadata or {}
    }

    checkpoint_file = checkpoints_dir / f"checkpoint_{checkpoint_id}.json"

    # Atomic write
    temp_fd, temp_path = tempfile.mkstemp(
        suffix='.json',
        dir=checkpoints_dir
    )
    try:
        with os.fdopen(temp_fd, 'w', encoding='utf-8') as f:
            json.dump(checkpoint_data, f, indent=2)

        os.replace(temp_path, checkpoint_file)

        if verbose:
            print(f"  [CHECKPOINT] Created {checkpoint_id} with {len(chunk_ids)} chunks")

        return checkpoint_file
    except Exception:
        if os.path.exists(temp_path):
            os.unlink(temp_path)
        raise


def load_chunks_from_checkpoint(
    chunks_dir: Union[str, Path],
    checkpoint_id: str = None,
    verbose: bool = False
) -> Dict[str, Any]:
    """Load chunks from a checkpoint.

    Args:
        chunks_dir: Directory containing chunks
        checkpoint_id: Specific checkpoint (latest if None)
        verbose: Enable verbose logging

    Returns:
        Dictionary with checkpoint data and loaded chunks
    """
    chunks_dir = Path(chunks_dir)
    checkpoints_dir = chunks_dir / "checkpoints"

    if not checkpoints_dir.exists():
        return {"error": "No checkpoints directory found", "chunks": []}

    # Find checkpoint file
    if checkpoint_id:
        checkpoint_file = checkpoints_dir / f"checkpoint_{checkpoint_id}.json"
    else:
        # Find latest checkpoint
        checkpoint_files = sorted(
            checkpoints_dir.glob("checkpoint_*.json"),
            key=lambda p: p.stat().st_mtime,
            reverse=True
        )
        if not checkpoint_files:
            return {"error": "No checkpoints found", "chunks": []}
        checkpoint_file = checkpoint_files[0]

    if not checkpoint_file.exists():
        return {"error": f"Checkpoint {checkpoint_id} not found", "chunks": []}

    # Load checkpoint
    with open(checkpoint_file, 'r', encoding='utf-8') as f:
        checkpoint_data = json.load(f)

    # Load chunks
    chunks = []
    chunk_ids = checkpoint_data.get("chunk_ids", [])

    for chunk_id in chunk_ids:
        chunk_file = chunks_dir / f"{chunk_id}.json"
        if chunk_file.exists():
            try:
                with open(chunk_file, 'r', encoding='utf-8') as f:
                    chunk = json.load(f)
                chunks.append(chunk)
            except json.JSONDecodeError:
                if verbose:
                    print(f"  [WARNING] Could not load chunk {chunk_id}")

    if verbose:
        print(f"  [LOADED] {len(chunks)}/{len(chunk_ids)} chunks from checkpoint")

    return {
        "checkpoint_id": checkpoint_data.get("checkpoint_id"),
        "created_at": checkpoint_data.get("created_at"),
        "metadata": checkpoint_data.get("metadata", {}),
        "chunks": chunks,
        "loaded_count": len(chunks),
        "expected_count": len(chunk_ids)
    }


def get_latest_checkpoint(chunks_dir: Union[str, Path]) -> Optional[str]:
    """Get the ID of the latest checkpoint.

    Args:
        chunks_dir: Directory containing chunks

    Returns:
        Checkpoint ID or None
    """
    chunks_dir = Path(chunks_dir)
    checkpoints_dir = chunks_dir / "checkpoints"

    if not checkpoints_dir.exists():
        return None

    checkpoint_files = sorted(
        checkpoints_dir.glob("checkpoint_*.json"),
        key=lambda p: p.stat().st_mtime,
        reverse=True
    )

    if not checkpoint_files:
        return None

    # Extract ID from filename
    filename = checkpoint_files[0].stem
    return filename.replace("checkpoint_", "")


def list_checkpoints(chunks_dir: Union[str, Path]) -> List[Dict[str, Any]]:
    """List all available checkpoints.

    Args:
        chunks_dir: Directory containing chunks

    Returns:
        List of checkpoint summaries
    """
    chunks_dir = Path(chunks_dir)
    checkpoints_dir = chunks_dir / "checkpoints"

    if not checkpoints_dir.exists():
        return []

    checkpoints = []
    for checkpoint_file in sorted(checkpoints_dir.glob("checkpoint_*.json")):
        try:
            with open(checkpoint_file, 'r', encoding='utf-8') as f:
                data = json.load(f)
            checkpoints.append({
                "checkpoint_id": data.get("checkpoint_id"),
                "created_at": data.get("created_at"),
                "chunk_count": data.get("chunk_count", 0),
                "file": str(checkpoint_file)
            })
        except json.JSONDecodeError:
            continue

    return checkpoints

