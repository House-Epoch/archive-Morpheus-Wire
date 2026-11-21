#!/usr/bin/env python3
"""Reference folder management for all tag types.

Handles folder creation, media scanning, and cleanup for characters,
environments, and props.
"""

import shutil
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Tuple

# Add scripts directory to path
sys.path.insert(0, str(Path(__file__).resolve().parent))

from project_config import ProjectConfig
from tag_system import tag_to_folder_name


def create_reference_folders(
    project: ProjectConfig,
    characters: Dict[str, List[str]],
    environments: Dict[str, List[str]],
    props: Dict[str, List[str]]
) -> Tuple[List[Path], List[Path], List[Path]]:
    """Create folders for each tag in the appropriate directory.

    Uses unified tag_to_folder_name() to ensure consistent folder naming.

    Returns (created_char_folders, created_env_folders, created_prop_folders).
    """
    created_chars: List[Path] = []
    created_envs: List[Path] = []
    created_props: List[Path] = []

    # Create character folders using unified naming
    for tag in characters:
        folder_name = tag_to_folder_name(tag)
        folder_path = project.characters_dir / folder_name

        if not folder_path.exists():
            folder_path.mkdir(parents=True, exist_ok=True)
            created_chars.append(folder_path)
            print(f"  [NEW] Created character folder: {folder_name}/")
        else:
            print(f"  [EXISTS] Character folder: {folder_name}/")

    # Create environment folders using unified naming
    for tag in environments:
        folder_name = tag_to_folder_name(tag)
        folder_path = project.environment_dir / folder_name

        if not folder_path.exists():
            folder_path.mkdir(parents=True, exist_ok=True)
            created_envs.append(folder_path)
            print(f"  [NEW] Created environment folder: {folder_name}/")
        else:
            print(f"  [EXISTS] Environment folder: {folder_name}/")

    # Create prop folders using unified naming
    for tag in props:
        folder_name = tag_to_folder_name(tag)
        folder_path = project.props_dir / folder_name

        if not folder_path.exists():
            folder_path.mkdir(parents=True, exist_ok=True)
            created_props.append(folder_path)
            print(f"  [NEW] Created prop folder: {folder_name}/")
        else:
            print(f"  [EXISTS] Prop folder: {folder_name}/")

    return created_chars, created_envs, created_props


def find_existing_media_in_folder(folder_path: Path) -> List[Path]:
    """Find all image files in a folder."""
    if not folder_path.exists():
        return []

    extensions = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
    images = []

    for file in folder_path.iterdir():
        if file.is_file() and file.suffix.lower() in extensions:
            if not file.name.startswith((".", "_")):
                images.append(file)

    return sorted(images)


def scan_existing_media(
    project: ProjectConfig,
    characters: Dict[str, List[str]],
    environments: Dict[str, List[str]],
    props: Dict[str, List[str]]
) -> Dict[str, List[Path]]:
    """Scan all reference folders for existing media.

    Returns dict mapping tag -> list of image paths.
    """
    media_map: Dict[str, List[Path]] = {}

    # Scan character folders
    for tag in characters.keys():
        folder_name = tag_to_folder_name(tag)
        folder_path = project.characters_dir / folder_name
        media = find_existing_media_in_folder(folder_path)
        if media:
            media_map[tag] = media
            print(f"    [{tag}] Found {len(media)} reference image(s)")

    # Scan environment folders
    for tag in environments.keys():
        folder_name = tag_to_folder_name(tag)
        folder_path = project.environment_dir / folder_name
        media = find_existing_media_in_folder(folder_path)
        if media:
            media_map[tag] = media
            print(f"    [{tag}] Found {len(media)} reference image(s)")

    # Scan prop folders
    for tag in props.keys():
        folder_name = tag_to_folder_name(tag)
        folder_path = project.props_dir / folder_name
        media = find_existing_media_in_folder(folder_path)
        if media:
            media_map[tag] = media
            print(f"    [{tag}] Found {len(media)} reference image(s)")

    return media_map


def archive_unlisted_folders(
    project: ProjectConfig,
    characters: Dict[str, List[str]],
    environments: Dict[str, List[str]],
    props: Dict[str, List[str]]
) -> List[str]:
    """Archive folders that are not in the current tag lists.

    Returns list of archived folder paths.
    """
    archived = []
    archive_dir = project.inputs_dir / "archived"
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    # Archive unlisted character folders
    chars_dir = project.characters_dir
    expected_char_folders = {tag_to_folder_name(tag) for tag in characters}
    if chars_dir.exists():
        for folder in chars_dir.iterdir():
            if folder.is_dir() and folder.name not in expected_char_folders:
                archive_path = archive_dir / "characters" / f"{folder.name}_{timestamp}"
                archive_path.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(folder), str(archive_path))
                archived.append(f"characters/{folder.name}")

    # Archive unlisted environment folders
    env_dir = project.environment_dir
    expected_env_folders = {tag_to_folder_name(tag) for tag in environments}
    if env_dir.exists():
        for folder in env_dir.iterdir():
            if folder.is_dir() and folder.name not in expected_env_folders:
                archive_path = archive_dir / "environment" / f"{folder.name}_{timestamp}"
                archive_path.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(folder), str(archive_path))
                archived.append(f"environment/{folder.name}")

    # Archive unlisted prop folders
    props_dir = project.props_dir
    expected_prop_folders = {tag_to_folder_name(tag) for tag in props}
    if props_dir.exists():
        for folder in props_dir.iterdir():
            if folder.is_dir() and folder.name not in expected_prop_folders:
                archive_path = archive_dir / "props" / f"{folder.name}_{timestamp}"
                archive_path.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(folder), str(archive_path))
                archived.append(f"props/{folder.name}")

    return archived

