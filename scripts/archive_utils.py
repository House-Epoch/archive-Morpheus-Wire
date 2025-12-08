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

