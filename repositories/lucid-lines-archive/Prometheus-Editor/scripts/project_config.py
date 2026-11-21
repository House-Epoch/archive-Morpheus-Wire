#!/usr/bin/env python3
"""Project Configuration - Handles project paths and settings.

This module provides a unified way to work with any project in the projects/ folder.
It auto-discovers project structure and provides paths to all resources.

Usage:
    from project_config import ProjectConfig
    
    # Load a specific project
    config = ProjectConfig("Genscape_Journey_of_Creator_and_IP")
    
    # Or auto-detect from command line
    config = ProjectConfig.from_args()
    
    # Access paths
    config.characters_dir  # projects/{name}/characters/
    config.script_dir      # projects/{name}/script/
    config.output_dir      # projects/{name}/output/
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Dict, List, Optional


def find_workspace_root() -> Path:
    """Find the workspace root (contains projects/ folder)."""
    # Start from script location and walk up
    current = Path(__file__).resolve().parent

    for _ in range(10):  # Max 10 levels up
        if (current / "projects").is_dir():
            return current
        parent = current.parent
        if parent == current:
            break
        current = parent

    # Fallback to current working directory
    cwd = Path.cwd()
    if (cwd / "projects").is_dir():
        return cwd

    raise RuntimeError("Could not find workspace root (no projects/ folder found)")


# ============================================================================
#  PROJECT TYPE ENUM
# ============================================================================

class ProjectType:
    """Project type constants."""
    SINGLE = "single"
    SERIES = "series"
    SERIES_CHILD = "series_child"


class ProjectConfig:
    """Configuration and paths for a single project."""
    
    def __init__(self, project_name: str, workspace_root: Optional[Path] = None):
        """Initialize project configuration.
        
        Args:
            project_name: Name of the project folder in projects/
            workspace_root: Optional workspace root path (auto-detected if not provided)
        """
        self.workspace_root = workspace_root or find_workspace_root()
        self.project_name = project_name
        self.project_dir = self.workspace_root / "projects" / project_name
        
        if not self.project_dir.is_dir():
            raise ValueError(f"Project not found: {self.project_dir}")

        # Core directories - support both flat and inputs/ subfolder structures
        self.inputs_dir = self.project_dir / "inputs"
        if self.inputs_dir.is_dir():
            # New structure with inputs/ subfolder
            self.characters_dir = self.inputs_dir / "characters"
            self.props_dir = self.inputs_dir / "props"
            self.environment_dir = self.inputs_dir / "environment"
            self.script_dir = self.inputs_dir / "script"
            self.style_moodboard_dir = self.inputs_dir / "style_reference_moodboard"
            self.branding_dir = self.inputs_dir / "branding"
            self.branding_logo_dir = self.branding_dir / "logo"
            self.branding_logo_var_dir = self.branding_dir / "logo_variations"
            self.branding_products_dir = self.branding_dir / "products"
        else:
            # Flat structure (legacy) - folders directly under project
            self.characters_dir = self.project_dir / "characters"
            self.props_dir = self.project_dir / "props"
            self.environment_dir = self.project_dir / "environment"
            self.script_dir = self.project_dir / "script"
            self.style_moodboard_dir = self.project_dir / "style_reference_moodboard"
            self.branding_dir = self.project_dir / "branding"
            self.branding_logo_dir = self.branding_dir / "logo"
            self.branding_logo_var_dir = self.branding_dir / "logo_variations"
            self.branding_products_dir = self.branding_dir / "products"

        self.output_dir = self.project_dir / "output"
        self.config_dir = self.project_dir / "config"

        # Output subdirectories
        self.storyboard_images_dir = self.output_dir / "storyboard_images"
        self.archived_storyboards_dir = self.output_dir / "archived_storyboards"
        self.iterations_dir = self.storyboard_images_dir / "iterations"
        self.logs_dir = self.output_dir / "logs"
        
        # Config files
        self.character_config_path = self.config_dir / "character_config.json"
        # All API keys come from root .env only
        self.env_path = self.workspace_root / ".env"
        
        # Script files
        self.storyboard_prompts_path = self.script_dir / "Storyboard_Prompts.txt"
        self.shot_list_path = self.script_dir / "Shot_List.txt"
        self.story_document_path = self.script_dir / "STORY_DOCUMENT.md"
        self.beat_document_path = self.script_dir / "Beat_Up.md"
        self.world_bible_path = self.script_dir / "WORLD_BIBLE.json"

        # Output files
        self.vlm_edits_path = self.output_dir / "storyboard_vlm_edits.jsonl"
        self.vlm_progress_path = self.output_dir / "vlm_progress.json"
        
        # Load environment - workspace root first, then project-specific
        self._load_env()

    def _load_env_file(self, env_path: Path):
        """Load environment variables from a .env file."""
        if not env_path.is_file():
            return
        with env_path.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    key, _, value = line.partition("=")
                    key = key.strip()
                    value = value.strip()
                    # Remove quotes
                    if (value.startswith('"') and value.endswith('"')) or \
                       (value.startswith("'") and value.endswith("'")):
                        value = value[1:-1]
                    if key and value:
                        os.environ.setdefault(key, value)

    def _load_env(self):
        """Load environment variables from root .env file.

        All API keys are stored in the workspace root .env file.
        """
        self._load_env_file(self.env_path)
    
    def ensure_directories(self):
        """Create all project directories if they don't exist."""
        for d in [
            self.inputs_dir,
            self.characters_dir,
            self.props_dir,
            self.environment_dir,
            self.script_dir,
            self.style_moodboard_dir,
            self.branding_dir,
            self.branding_logo_dir,
            self.branding_logo_var_dir,
            self.branding_products_dir,
            self.output_dir,
            self.config_dir,
            self.storyboard_images_dir,
            self.iterations_dir,
            self.logs_dir,
        ]:
            d.mkdir(parents=True, exist_ok=True)
    
    def get_api_key(self) -> str:
        """Get the Gemini API key from environment."""
        key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
        if not key:
            raise RuntimeError("Please set GEMINI_API_KEY or GOOGLE_API_KEY")
        return key

    def get_replicate_api_key(self) -> str:
        """Get the Replicate API key from environment."""
        key = os.getenv("REPLICATE_API_TOKEN")
        if not key:
            raise RuntimeError("Please set REPLICATE_API_TOKEN for Seedream 4.5 generator")
        return key

    def load_character_config(self) -> Dict:
        """Load character configuration from JSON file."""
        if not self.character_config_path.exists():
            return {"characters": {}, "tag_aliases": {}}
        
        with self.character_config_path.open("r", encoding="utf-8") as f:
            return json.load(f)
    
    def save_character_config(self, config: Dict):
        """Save character configuration to JSON file."""
        self.config_dir.mkdir(parents=True, exist_ok=True)
        with self.character_config_path.open("w", encoding="utf-8") as f:
            json.dump(config, f, indent=2, ensure_ascii=False)
    
    def list_characters(self) -> List[str]:
        """List all character folders."""
        if not self.characters_dir.is_dir():
            return []
        return [d.name for d in self.characters_dir.iterdir() if d.is_dir()]
    
    def list_environments(self) -> List[str]:
        """List all environment folders."""
        if not self.environment_dir.is_dir():
            return []
        return [d.name for d in self.environment_dir.iterdir() if d.is_dir()]
    
    def list_props(self) -> List[str]:
        """List all prop folders."""
        if not self.props_dir.is_dir():
            return []
        return [d.name for d in self.props_dir.iterdir() if d.is_dir()]
    
    def get_character_reference(self, char_name: str) -> Optional[Path]:
        """Get the reference image path for a character."""
        char_dir = self.characters_dir / char_name
        for ext in [".jpg", ".jpeg", ".png", ".webp"]:
            ref = char_dir / f"reference{ext}"
            if ref.is_file():
                return ref
        return None
    
    def get_environment_reference(self, env_name: str) -> Optional[Path]:
        """Get the reference image path for an environment."""
        env_dir = self.environment_dir / env_name
        for ext in [".jpg", ".jpeg", ".png", ".webp"]:
            ref = env_dir / f"reference{ext}"
            if ref.is_file():
                return ref
        return None
    
    @classmethod
    def from_args(cls, default_project: Optional[str] = None) -> "ProjectConfig":
        """Create ProjectConfig from command line arguments.
        
        Usage: script.py [project_name] [other_args...]
        
        If no project name given, uses default_project or prompts user.
        """
        # Check for --project argument
        project_name = None
        for i, arg in enumerate(sys.argv[1:], 1):
            if arg.startswith("--project="):
                project_name = arg.split("=", 1)[1]
                break
            elif arg == "--project" and i < len(sys.argv) - 1:
                project_name = sys.argv[i + 1]
                break
        
        # If not found, check first positional arg
        if not project_name and len(sys.argv) > 1:
            first_arg = sys.argv[1]
            if not first_arg.startswith("-"):
                # Check if it's a valid project name
                root = find_workspace_root()
                if (root / "projects" / first_arg).is_dir():
                    project_name = first_arg
        
        # Use default if still not found
        if not project_name:
            project_name = default_project
        
        if not project_name:
            # List available projects
            root = find_workspace_root()
            projects_dir = root / "projects"
            available = [d.name for d in projects_dir.iterdir() if d.is_dir()]
            if available:
                print("Available projects:")
                for p in available:
                    print(f"  - {p}")
                raise SystemExit("Please specify a project: script.py <project_name>")
            else:
                raise SystemExit("No projects found in projects/ folder")
        
        return cls(project_name)
    
    @classmethod
    def list_projects(cls) -> List[str]:
        """List all available projects."""
        root = find_workspace_root()
        projects_dir = root / "projects"
        if not projects_dir.is_dir():
            return []
        return [d.name for d in projects_dir.iterdir() if d.is_dir()]
    
    def __repr__(self) -> str:
        return f"ProjectConfig({self.project_name!r})"
    
    def print_status(self):
        """Print project configuration status."""
        print("\n" + "=" * 60)
        print(f"  PROJECT: {self.project_name}")
        print("=" * 60)
        print(f"  Root: {self.project_dir}")
        print(f"  Characters: {len(self.list_characters())}")
        print(f"  Environments: {len(self.list_environments())}")
        print(f"  Props: {len(self.list_props())}")
        print(f"  Has storyboard: {self.storyboard_prompts_path.exists()}")
        print(f"  Has character config: {self.character_config_path.exists()}")
        print("=" * 60 + "\n")


# ============================================================================
#  SERIES CONFIG
# ============================================================================

class SeriesConfig:
    """Configuration for a Series project with global inputs and child projects."""

    def __init__(self, series_name: str, workspace_root: Optional[Path] = None):
        """Initialize series configuration.

        Args:
            series_name: Name of the series folder in series/
            workspace_root: Optional workspace root path (auto-detected if not provided)
        """
        self.workspace_root = workspace_root or find_workspace_root()
        self.series_name = series_name
        self.series_dir = self.workspace_root / "series" / series_name

        if not self.series_dir.is_dir():
            raise ValueError(f"Series not found: {self.series_dir}")

        # Global inputs directory (shared across all child projects)
        self.global_inputs_dir = self.series_dir / "global_inputs"
        self.global_characters_dir = self.global_inputs_dir / "characters"
        self.global_props_dir = self.global_inputs_dir / "props"
        self.global_environment_dir = self.global_inputs_dir / "environment"
        self.global_branding_dir = self.global_inputs_dir / "branding"
        self.global_moodboard_dir = self.global_inputs_dir / "style_reference_moodboard"

        # Child projects directory
        self.projects_dir = self.series_dir / "projects"

        # Series-level config
        self.config_dir = self.series_dir / "config"
        self.series_config_path = self.config_dir / "series_config.json"

        # Load environment
        self.env_path = self.workspace_root / ".env"
        self._load_env()

    def _load_env(self):
        """Load environment variables from root .env file."""
        if not self.env_path.is_file():
            return
        with self.env_path.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    key, _, value = line.partition("=")
                    key = key.strip()
                    value = value.strip()
                    if (value.startswith('"') and value.endswith('"')) or \
                       (value.startswith("'") and value.endswith("'")):
                        value = value[1:-1]
                    if key and value:
                        os.environ.setdefault(key, value)

    def ensure_directories(self):
        """Create all series directories if they don't exist."""
        for d in [
            self.global_inputs_dir,
            self.global_characters_dir,
            self.global_props_dir,
            self.global_environment_dir,
            self.global_branding_dir,
            self.global_moodboard_dir,
            self.projects_dir,
            self.config_dir,
        ]:
            d.mkdir(parents=True, exist_ok=True)

    def list_child_projects(self) -> List[str]:
        """List all child projects in this series."""
        if not self.projects_dir.is_dir():
            return []
        return [d.name for d in self.projects_dir.iterdir() if d.is_dir()]

    def get_child_project(self, project_name: str) -> "SeriesChildConfig":
        """Get configuration for a child project."""
        return SeriesChildConfig(self, project_name)

    def create_child_project(self, project_name: str) -> "SeriesChildConfig":
        """Create a new child project in this series."""
        child_dir = self.projects_dir / project_name
        child_dir.mkdir(parents=True, exist_ok=True)

        # Create child project structure
        (child_dir / "script").mkdir(exist_ok=True)
        (child_dir / "moodboard").mkdir(exist_ok=True)
        (child_dir / "character_variations").mkdir(exist_ok=True)
        (child_dir / "output").mkdir(exist_ok=True)
        (child_dir / "config").mkdir(exist_ok=True)

        return SeriesChildConfig(self, project_name)

    @classmethod
    def list_series(cls) -> List[str]:
        """List all available series."""
        root = find_workspace_root()
        series_dir = root / "series"
        if not series_dir.is_dir():
            return []
        return [d.name for d in series_dir.iterdir() if d.is_dir()]

    def __repr__(self) -> str:
        return f"SeriesConfig({self.series_name!r})"


class SeriesChildConfig:
    """Configuration for a child project within a series."""

    def __init__(self, series: SeriesConfig, project_name: str):
        """Initialize child project configuration.

        Args:
            series: Parent series configuration
            project_name: Name of the child project
        """
        self.series = series
        self.project_name = project_name
        self.project_dir = series.projects_dir / project_name

        if not self.project_dir.is_dir():
            raise ValueError(f"Child project not found: {self.project_dir}")

        # Child-specific directories
        self.script_dir = self.project_dir / "script"
        self.moodboard_dir = self.project_dir / "moodboard"
        self.character_variations_dir = self.project_dir / "character_variations"
        self.output_dir = self.project_dir / "output"
        self.config_dir = self.project_dir / "config"

        # Output subdirectories
        self.storyboard_images_dir = self.output_dir / "storyboard_images"
        self.logs_dir = self.output_dir / "logs"

        # Inherit global inputs from series
        self.characters_dir = series.global_characters_dir
        self.props_dir = series.global_props_dir
        self.environment_dir = series.global_environment_dir
        self.branding_dir = series.global_branding_dir
        self.style_moodboard_dir = series.global_moodboard_dir

        # Config files
        self.character_config_path = self.config_dir / "character_config.json"

        # Script files
        self.storyboard_prompts_path = self.script_dir / "Storyboard_Prompts.txt"
        self.shot_list_path = self.script_dir / "Shot_List.txt"
        self.story_document_path = self.script_dir / "STORY_DOCUMENT.md"
        self.beat_document_path = self.script_dir / "Beat_Up.md"
        self.world_bible_path = self.script_dir / "WORLD_BIBLE.json"

        # Iterations directory
        self.iterations_dir = self.storyboard_images_dir / "iterations"

    def ensure_directories(self):
        """Create all child project directories if they don't exist."""
        for d in [
            self.script_dir,
            self.moodboard_dir,
            self.character_variations_dir,
            self.output_dir,
            self.config_dir,
            self.storyboard_images_dir,
            self.iterations_dir,
            self.logs_dir,
        ]:
            d.mkdir(parents=True, exist_ok=True)

        # Also ensure series global directories
        self.series.ensure_directories()

    def get_api_key(self) -> str:
        """Get the Gemini API key from environment."""
        key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
        if not key:
            raise RuntimeError("Please set GEMINI_API_KEY or GOOGLE_API_KEY")
        return key

    def get_replicate_api_key(self) -> str:
        """Get the Replicate API key from environment."""
        key = os.getenv("REPLICATE_API_TOKEN")
        if not key:
            raise RuntimeError("Please set REPLICATE_API_TOKEN for Seedream 4.5 generator")
        return key

    def load_character_config(self) -> Dict:
        """Load character configuration from JSON file."""
        if not self.character_config_path.exists():
            # Fall back to series-level config
            series_config = self.series.config_dir / "character_config.json"
            if series_config.exists():
                with series_config.open("r", encoding="utf-8") as f:
                    return json.load(f)
            return {"characters": {}, "tag_aliases": {}}

        with self.character_config_path.open("r", encoding="utf-8") as f:
            return json.load(f)

    def list_characters(self) -> List[str]:
        """List all character folders (from global inputs)."""
        if not self.characters_dir.is_dir():
            return []
        return [d.name for d in self.characters_dir.iterdir() if d.is_dir()]

    def list_character_variations(self) -> List[str]:
        """List character variations specific to this child project."""
        if not self.character_variations_dir.is_dir():
            return []
        return [d.name for d in self.character_variations_dir.iterdir() if d.is_dir()]

    def __repr__(self) -> str:
        return f"SeriesChildConfig({self.series.series_name!r}, {self.project_name!r})"


# ============================================================================
#  UTILITY FUNCTIONS
# ============================================================================

def detect_project_type(name: str) -> str:
    """Detect whether a name refers to a single project or series.

    Returns: ProjectType.SINGLE, ProjectType.SERIES, or raises ValueError
    """
    root = find_workspace_root()

    # Check if it's a single project
    if (root / "projects" / name).is_dir():
        return ProjectType.SINGLE

    # Check if it's a series
    if (root / "series" / name).is_dir():
        return ProjectType.SERIES

    raise ValueError(f"Project or series not found: {name}")


def list_all_projects() -> Dict[str, List[str]]:
    """List all projects and series.

    Returns:
        Dict with keys 'single' and 'series', each containing list of names
    """
    return {
        "single": ProjectConfig.list_projects(),
        "series": SeriesConfig.list_series()
    }


if __name__ == "__main__":
    # Test: list all projects
    print("Available projects:")
    for p in ProjectConfig.list_projects():
        print(f"  - {p}")
    
    # If a project is specified, show its status
    if len(sys.argv) > 1:
        config = ProjectConfig.from_args()
        config.print_status()

