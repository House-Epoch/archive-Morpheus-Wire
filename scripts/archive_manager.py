"""Archive Manager - Automatic versioning for story and prompt files.

Handles automatic archiving of story documents and generated prompts with
version tracking. Archives are stored in project-level archive folders with
timestamps for easy version history access.

Usage:
    from archive_manager import ArchiveManager
    
    manager = ArchiveManager(project_path)
    
    # Auto-archive before regenerating
    versions = manager.archive_story_and_prompts()
    
    # Get all archived versions
    story_versions = manager.get_story_versions()
    prompt_versions = manager.get_prompt_versions()
    
    # Restore a specific version
    manager.restore_version("story", version_timestamp)
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from archive_utils import archive_with_reason, get_archive_dir


class ArchiveManager:
    """Manages automatic archiving and version tracking for story/prompts."""
    
    # File patterns to archive
    STORY_FILES = ["STORY_DOCUMENT.md", "story.md"]
    PROMPT_FILES = ["Storyboard_Prompts.txt", "storyboard_prompts.txt", "prompts.txt"]
    
    def __init__(self, project_path: Path | str):
        """Initialize archive manager for a project.
        
        Args:
            project_path: Path to the project directory
        """
        self.project_path = Path(project_path)
        self.archive_dir = self.project_path / "archive"
        self.archive_dir.mkdir(parents=True, exist_ok=True)
        self.metadata_file = self.archive_dir / "versions.json"
        self._load_metadata()
    
    def _load_metadata(self) -> None:
        """Load version metadata from file."""
        if self.metadata_file.exists():
            with open(self.metadata_file, 'r') as f:
                self.metadata = json.load(f)
        else:
            self.metadata = {"story": [], "prompts": []}
    
    def _save_metadata(self) -> None:
        """Save version metadata to file."""
        with open(self.metadata_file, 'w') as f:
            json.dump(self.metadata, f, indent=2)
    
    def archive_story_and_prompts(self) -> Dict[str, Optional[Path]]:
        """Archive current story and prompt files before regeneration.
        
        Returns:
            Dict with 'story' and 'prompts' keys containing archived paths
        """
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        results = {"story": None, "prompts": None}
        
        # Archive story file
        for story_file in self.STORY_FILES:
            story_path = self.project_path / story_file
            if story_path.exists():
                archived = archive_with_reason(story_path, "version", copy=True, verbose=False)
                if archived:
                    results["story"] = archived
                    self.metadata["story"].append({
                        "timestamp": timestamp,
                        "filename": archived.name,
                        "path": str(archived)
                    })
                break
        
        # Archive prompt files
        for prompt_file in self.PROMPT_FILES:
            prompt_path = self.project_path / prompt_file
            if prompt_path.exists():
                archived = archive_with_reason(prompt_path, "version", copy=True, verbose=False)
                if archived:
                    results["prompts"] = archived
                    self.metadata["prompts"].append({
                        "timestamp": timestamp,
                        "filename": archived.name,
                        "path": str(archived)
                    })
                break
        
        self._save_metadata()
        return results
    
    def get_story_versions(self) -> List[Dict]:
        """Get all archived story versions."""
        return self.metadata.get("story", [])
    
    def get_prompt_versions(self) -> List[Dict]:
        """Get all archived prompt versions."""
        return self.metadata.get("prompts", [])
    
    def restore_version(self, file_type: str, timestamp: str) -> Optional[Path]:
        """Restore a specific archived version.
        
        Args:
            file_type: "story" or "prompts"
            timestamp: Version timestamp to restore
            
        Returns:
            Path to restored file or None if not found
        """
        versions = self.metadata.get(file_type, [])
        for version in versions:
            if version["timestamp"] == timestamp:
                archived_path = Path(version["path"])
                if archived_path.exists():
                    return archived_path
        return None

