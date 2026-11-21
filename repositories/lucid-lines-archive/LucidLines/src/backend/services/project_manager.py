"""
Lucid Lines AI - Project Manager
Handles project file operations and directory management.
"""

import json
import shutil
import logging
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Optional, Any

from ..config import PROJECTS_DIR, TEMPLATES_DIR

logger = logging.getLogger(__name__)


# Default project structure
PROJECT_FILES = {
    "project.json": {
        "id": "",
        "name": "",
        "description": "",
        "created_at": "",
        "updated_at": "",
        "settings": {
            "default_model": "claude_opus",
            "context_budget": 2000,
            "auto_save": True
        }
    },
    "world_bible.json": {
        "characters": [],
        "locations": [],
        "factions": [],
        "props": [],
        "world_rules": [],
        "themes": []
    },
    "narrative_outlines.json": {
        "outlines": []
    },
    "script.json": {
        "id": "",
        "title": "",
        "episodes": []
    },
    "visual_script.json": {
        "frames": []
    },
    "context_graph.json": {
        "nodes": [],
        "edges": []
    }
}


class ProjectManager:
    """Manages project files and directories."""
    
    def __init__(self):
        # Ensure projects directory exists
        PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
    
    def list_projects(self) -> List[Dict[str, Any]]:
        """List all projects."""
        projects = []
        
        for project_dir in PROJECTS_DIR.iterdir():
            if project_dir.is_dir():
                project_file = project_dir / "project.json"
                if project_file.exists():
                    try:
                        with open(project_file, "r", encoding="utf-8") as f:
                            project_data = json.load(f)
                            projects.append(project_data)
                    except Exception as e:
                        logger.error(f"Error reading project {project_dir.name}: {e}")
        
        return sorted(projects, key=lambda p: p.get("updated_at", ""), reverse=True)
    
    def create_project(self, name: str, description: str = "") -> Dict[str, Any]:
        """Create a new project."""
        # Generate project ID from name
        project_id = name.lower().replace(" ", "_").replace("-", "_")
        project_id = "".join(c for c in project_id if c.isalnum() or c == "_")
        
        # Ensure unique ID
        base_id = project_id
        counter = 1
        while (PROJECTS_DIR / project_id).exists():
            project_id = f"{base_id}_{counter}"
            counter += 1
        
        # Create project directory
        project_path = PROJECTS_DIR / project_id
        project_path.mkdir(parents=True)
        
        # Create subdirectories
        (project_path / "assets").mkdir()
        (project_path / "assets" / "characters").mkdir()
        (project_path / "assets" / "locations").mkdir()
        (project_path / "assets" / "storyboard").mkdir()
        
        # Create project files
        now = datetime.now().isoformat()
        
        for filename, template in PROJECT_FILES.items():
            file_path = project_path / filename
            data = template.copy()
            
            if filename == "project.json":
                data["id"] = project_id
                data["name"] = name
                data["description"] = description
                data["created_at"] = now
                data["updated_at"] = now
            elif filename == "script.json":
                data["id"] = project_id
                data["title"] = name
            
            with open(file_path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
        
        logger.info(f"Created project: {project_id}")
        
        return self.get_project(project_id)
    
    def get_project(self, project_id: str) -> Optional[Dict[str, Any]]:
        """Get project metadata."""
        project_path = PROJECTS_DIR / project_id
        project_file = project_path / "project.json"
        
        if not project_file.exists():
            return None
        
        try:
            with open(project_file, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            logger.error(f"Error reading project {project_id}: {e}")
            return None
    
    def get_project_path(self, project_id: str) -> Optional[Path]:
        """Get the path to a project directory."""
        project_path = PROJECTS_DIR / project_id
        return project_path if project_path.exists() else None
    
    def update_project(self, project_id: str, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Update project metadata."""
        project = self.get_project(project_id)
        if not project:
            return None
        
        project.update(updates)
        project["updated_at"] = datetime.now().isoformat()
        
        project_file = PROJECTS_DIR / project_id / "project.json"
        with open(project_file, "w", encoding="utf-8") as f:
            json.dump(project, f, indent=2, ensure_ascii=False)
        
        return project
    
    def delete_project(self, project_id: str) -> bool:
        """Delete a project."""
        project_path = PROJECTS_DIR / project_id
        if not project_path.exists():
            return False

        try:
            shutil.rmtree(project_path)
            logger.info(f"Deleted project: {project_id}")
            return True
        except Exception as e:
            logger.error(f"Error deleting project {project_id}: {e}")
            return False

    # === File Operations ===

    def read_file(self, project_id: str, filename: str) -> Optional[Dict[str, Any]]:
        """Read a JSON file from a project."""
        project_path = PROJECTS_DIR / project_id
        file_path = project_path / filename

        if not file_path.exists():
            return None

        try:
            with open(file_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            logger.error(f"Error reading {filename} from {project_id}: {e}")
            return None

    def write_file(self, project_id: str, filename: str, data: Dict[str, Any]) -> bool:
        """Write a JSON file to a project."""
        project_path = PROJECTS_DIR / project_id
        if not project_path.exists():
            return False

        file_path = project_path / filename

        try:
            with open(file_path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)

            # Update project timestamp
            self.update_project(project_id, {})
            return True
        except Exception as e:
            logger.error(f"Error writing {filename} to {project_id}: {e}")
            return False

    def get_world_bible(self, project_id: str) -> Optional[Dict[str, Any]]:
        """Get the world bible for a project."""
        return self.read_file(project_id, "world_bible.json")

    def save_world_bible(self, project_id: str, data: Dict[str, Any]) -> bool:
        """Save the world bible for a project."""
        return self.write_file(project_id, "world_bible.json", data)

    def get_narrative_outlines(self, project_id: str) -> Optional[Dict[str, Any]]:
        """Get narrative outlines for a project."""
        return self.read_file(project_id, "narrative_outlines.json")

    def save_narrative_outlines(self, project_id: str, data: Dict[str, Any]) -> bool:
        """Save narrative outlines for a project."""
        return self.write_file(project_id, "narrative_outlines.json", data)

    def get_script(self, project_id: str) -> Optional[Dict[str, Any]]:
        """Get the script for a project."""
        return self.read_file(project_id, "script.json")

    def save_script(self, project_id: str, data: Dict[str, Any]) -> bool:
        """Save the script for a project."""
        return self.write_file(project_id, "script.json", data)

    def get_visual_script(self, project_id: str) -> Optional[Dict[str, Any]]:
        """Get the visual script for a project."""
        return self.read_file(project_id, "visual_script.json")

    def save_visual_script(self, project_id: str, data: Dict[str, Any]) -> bool:
        """Save the visual script for a project."""
        return self.write_file(project_id, "visual_script.json", data)

    def get_context_graph(self, project_id: str) -> Optional[Dict[str, Any]]:
        """Get the context graph for a project."""
        return self.read_file(project_id, "context_graph.json")

    def save_context_graph(self, project_id: str, data: Dict[str, Any]) -> bool:
        """Save the context graph for a project."""
        return self.write_file(project_id, "context_graph.json", data)


# Global instance
project_manager = ProjectManager()

