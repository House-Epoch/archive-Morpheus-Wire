"""
Project Scanner

Scans a project folder to auto-detect frames, references, and script.
Expected structure:
  project_folder/
  ├── frames/          # Frame images
  ├── references/      # Reference sheet images
  └── script.md        # Optional script file
"""

from pathlib import Path
from typing import Optional
from uuid import uuid4
from datetime import datetime

from ..models.entities import Project, Frame, ReferenceSheet


class ProjectScanner:
    """Scans project folders and auto-populates assets."""
    
    FRAME_EXTENSIONS = {'.png', '.jpg', '.jpeg', '.webp', '.tiff'}
    REFERENCE_EXTENSIONS = {'.png', '.jpg', '.jpeg', '.webp'}
    SCRIPT_NAMES = {'script.md', 'script.txt', 'guidance.md', 'guidance.txt'}
    
    def scan_project(self, folder_path: str) -> Project:
        """
        Scan a folder and create a Project with detected assets.
        
        Args:
            folder_path: Path to the project folder
        
        Returns:
            Project with populated paths and counts
        """
        path = Path(folder_path)
        if not path.exists():
            raise ValueError(f"Folder not found: {folder_path}")
        
        project_id = str(uuid4())
        
        # Detect subfolders
        frames_path = self._find_subfolder(path, ['frames', 'Frames', 'FRAMES'])
        references_path = self._find_subfolder(path, ['references', 'References', 'refs', 'Refs'])
        
        # Detect script
        script_path, script_content = self._find_script(path)
        
        # Count assets
        frame_count = self._count_files(frames_path, self.FRAME_EXTENSIONS) if frames_path else 0
        reference_count = self._count_files(references_path, self.REFERENCE_EXTENSIONS) if references_path else 0
        
        return Project(
            id=project_id,
            name=path.name,
            folder_path=str(path.absolute()),
            script_path=script_path,
            script_content=script_content,
            frames_path=str(frames_path) if frames_path else None,
            references_path=str(references_path) if references_path else None,
            frame_count=frame_count,
            reference_count=reference_count
        )
    
    def scan_frames(self, project: Project) -> list[Frame]:
        """Scan and parse all frames in the project."""
        frames = []
        
        if not project.frames_path:
            return frames
        
        frames_dir = Path(project.frames_path)
        if not frames_dir.exists():
            return frames
        
        for file_path in sorted(frames_dir.iterdir()):
            if file_path.suffix.lower() in self.FRAME_EXTENSIONS:
                frame = self._parse_frame_filename(file_path, project.id)
                if frame:
                    frames.append(frame)
        
        return frames
    
    def scan_references(self, project: Project) -> list[ReferenceSheet]:
        """Scan all reference sheets in the project."""
        references = []
        
        if not project.references_path:
            return references
        
        refs_dir = Path(project.references_path)
        if not refs_dir.exists():
            return references
        
        for file_path in sorted(refs_dir.iterdir()):
            if file_path.suffix.lower() in self.REFERENCE_EXTENSIONS:
                ref = self._parse_reference_filename(file_path, project.id)
                if ref:
                    references.append(ref)
        
        return references
    
    def _find_subfolder(self, root: Path, names: list[str]) -> Optional[Path]:
        """Find a subfolder by possible names."""
        for name in names:
            subfolder = root / name
            if subfolder.exists() and subfolder.is_dir():
                return subfolder
        return None
    
    def _find_script(self, root: Path) -> tuple[Optional[str], Optional[str]]:
        """Find and read script file."""
        for name in self.SCRIPT_NAMES:
            script_path = root / name
            if script_path.exists():
                try:
                    content = script_path.read_text(encoding='utf-8')
                    return str(script_path), content
                except Exception:
                    return str(script_path), None
        return None, None
    
    def _count_files(self, folder: Path, extensions: set) -> int:
        """Count files with given extensions."""
        return sum(1 for f in folder.iterdir() if f.suffix.lower() in extensions)
    
    def _parse_frame_filename(self, file_path: Path, project_id: str) -> Optional[Frame]:
        """Parse frame filename: scene.frame.suffix.ext or scene.frame.ext"""
        name = file_path.stem
        parts = name.split('.')
        
        try:
            scene_number = int(parts[0])
            frame_in_scene = int(parts[1]) if len(parts) > 1 else 1
            suffix = parts[2] if len(parts) > 2 else None
            
            return Frame(
                id=str(uuid4()),
                production_id=project_id,
                scene_number=scene_number,
                frame_number=scene_number * 1000 + frame_in_scene,
                frame_in_scene=frame_in_scene,
                suffix=suffix,
                file_path=str(file_path),
                original_filename=file_path.name
            )
        except (ValueError, IndexError):
            # Fallback: use filename as-is
            return Frame(
                id=str(uuid4()),
                production_id=project_id,
                scene_number=0,
                frame_number=0,
                file_path=str(file_path),
                original_filename=file_path.name
            )
    
    def _parse_reference_filename(self, file_path: Path, project_id: str) -> Optional[ReferenceSheet]:
        """Parse reference filename: entity_id.ext or type_name.ext"""
        name = file_path.stem
        
        # Detect entity type from prefix
        entity_type = 'character'
        if name.startswith('prop_'):
            entity_type = 'prop'
        elif name.startswith('loc_') or name.startswith('location_'):
            entity_type = 'location'
        elif name.startswith('char_') or name.startswith('character_'):
            entity_type = 'character'
        
        # Create display name
        display_name = name.replace('_', ' ').title()
        
        return ReferenceSheet(
            id=str(uuid4()),
            production_id=project_id,
            entity_id=name,
            entity_type=entity_type,
            display_name=display_name,
            file_path=str(file_path),
            original_filename=file_path.name
        )

