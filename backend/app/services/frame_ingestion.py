"""
Frame Ingestion Service

Handles frame uploads with filename parsing and metadata extraction.
Filename format: scene.frame.suffix.png (e.g., 4.1.cA.png)
"""

import re
import shutil
from pathlib import Path
from typing import Optional
from uuid import uuid4
from datetime import datetime

from ..models.entities import Frame, FrameMetadata
from ..core.config import settings


class FrameIngestionService:
    """
    Handles frame file uploads and metadata extraction.
    
    Filename format: scene.frame.suffix.png
    - scene: Scene number (integer)
    - frame: Frame number within scene (integer)
    - suffix: Optional identifier (e.g., cA, cB for camera angles)
    """
    
    FILENAME_PATTERN = re.compile(
        r'^(\d+)\.(\d+)(?:\.([a-zA-Z0-9]+))?\.(?:png|jpg|jpeg)$',
        re.IGNORECASE
    )
    
    def __init__(self, upload_dir: Optional[Path] = None):
        self.upload_dir = upload_dir or Path(settings.UPLOAD_DIR)
        self.upload_dir.mkdir(parents=True, exist_ok=True)
    
    async def ingest_frame(
        self,
        file_path: Path,
        production_id: str,
        original_filename: str
    ) -> Frame:
        """
        Ingest a single frame file.
        
        Args:
            file_path: Temporary path to uploaded file
            production_id: ID of the production
            original_filename: Original filename for metadata extraction
        
        Returns:
            Frame object with extracted metadata
        """
        # Parse filename for metadata
        metadata = self._parse_filename(original_filename)
        
        # Generate unique ID and storage path
        frame_id = str(uuid4())
        storage_path = self._get_storage_path(production_id, frame_id, original_filename)
        
        # Move file to permanent storage
        storage_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(file_path), str(storage_path))
        
        # Calculate global frame number
        frame_number = self._calculate_frame_number(
            metadata.scene_number,
            metadata.frame_in_scene
        )
        
        return Frame(
            id=frame_id,
            production_id=production_id,
            scene_number=metadata.scene_number,
            frame_number=frame_number,
            frame_in_scene=metadata.frame_in_scene,
            suffix=metadata.suffix,
            file_path=str(storage_path),
            original_filename=original_filename,
            status='pending',
            created_at=datetime.utcnow()
        )
    
    async def ingest_batch(
        self,
        files: list[tuple[Path, str]],
        production_id: str
    ) -> list[Frame]:
        """
        Ingest multiple frames.
        
        Args:
            files: List of (file_path, original_filename) tuples
            production_id: ID of the production
        
        Returns:
            List of Frame objects
        """
        frames = []
        for file_path, filename in files:
            frame = await self.ingest_frame(file_path, production_id, filename)
            frames.append(frame)
        
        # Sort by frame number
        frames.sort(key=lambda f: (f.scene_number, f.frame_in_scene))
        
        return frames
    
    def _parse_filename(self, filename: str) -> FrameMetadata:
        """Extract metadata from filename."""
        match = self.FILENAME_PATTERN.match(filename)
        
        if match:
            return FrameMetadata(
                scene_number=int(match.group(1)),
                frame_in_scene=int(match.group(2)),
                suffix=match.group(3)
            )
        
        # Fallback: try to extract any numbers
        numbers = re.findall(r'\d+', filename)
        if len(numbers) >= 2:
            return FrameMetadata(
                scene_number=int(numbers[0]),
                frame_in_scene=int(numbers[1]),
                suffix=None
            )
        elif len(numbers) == 1:
            return FrameMetadata(
                scene_number=1,
                frame_in_scene=int(numbers[0]),
                suffix=None
            )
        
        # Last resort: assign sequential number
        return FrameMetadata(
            scene_number=1,
            frame_in_scene=0,
            suffix=None
        )
    
    def _get_storage_path(
        self,
        production_id: str,
        frame_id: str,
        original_filename: str
    ) -> Path:
        """Generate storage path for frame."""
        ext = Path(original_filename).suffix.lower()
        return self.upload_dir / production_id / 'frames' / f"{frame_id}{ext}"
    
    def _calculate_frame_number(
        self,
        scene_number: int,
        frame_in_scene: int
    ) -> int:
        """
        Calculate global frame number.
        
        Uses format: scene * 1000 + frame_in_scene
        This allows up to 999 frames per scene.
        """
        return scene_number * 1000 + frame_in_scene
    
    def get_frame_path(self, frame: Frame) -> Path:
        """Get the file path for a frame."""
        return Path(frame.file_path)
    
    def delete_frame(self, frame: Frame) -> bool:
        """Delete a frame file."""
        path = self.get_frame_path(frame)
        if path.exists():
            path.unlink()
            return True
        return False

