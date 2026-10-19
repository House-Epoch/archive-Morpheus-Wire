"""Storage service for file management."""
import os
import shutil
import uuid
from pathlib import Path
from typing import Optional, BinaryIO
from datetime import datetime


class StorageService:
    """Service for managing file storage (local with Supabase-ready interface)."""
    
    def __init__(self, base_dir: str = "uploads"):
        self.base_dir = Path(base_dir)
        self.base_dir.mkdir(parents=True, exist_ok=True)
        
        # Create subdirectories
        self.frames_dir = self.base_dir / "frames"
        self.references_dir = self.base_dir / "references"
        self.outputs_dir = self.base_dir / "outputs"
        self.scripts_dir = self.base_dir / "scripts"
        
        for d in [self.frames_dir, self.references_dir, self.outputs_dir, self.scripts_dir]:
            d.mkdir(exist_ok=True)
    
    async def save_file(
        self,
        file: BinaryIO,
        filename: str,
        bucket: str = "frames",
        production_id: Optional[str] = None
    ) -> dict:
        """Save a file to storage."""
        bucket_dir = self._get_bucket_dir(bucket)
        
        # Create production subdirectory if specified
        if production_id:
            bucket_dir = bucket_dir / production_id
            bucket_dir.mkdir(exist_ok=True)
        
        # Generate unique filename if needed
        file_path = bucket_dir / filename
        if file_path.exists():
            stem = file_path.stem
            suffix = file_path.suffix
            unique_id = uuid.uuid4().hex[:8]
            filename = f"{stem}_{unique_id}{suffix}"
            file_path = bucket_dir / filename
        
        # Save file
        with open(file_path, "wb") as f:
            shutil.copyfileobj(file, f)
        
        return {
            "path": str(file_path),
            "filename": filename,
            "bucket": bucket,
            "size": file_path.stat().st_size,
            "created_at": datetime.utcnow().isoformat()
        }
    
    async def get_file(self, path: str) -> Optional[bytes]:
        """Get file contents."""
        file_path = Path(path)
        if not file_path.exists():
            return None
        
        with open(file_path, "rb") as f:
            return f.read()
    
    async def delete_file(self, path: str) -> bool:
        """Delete a file."""
        file_path = Path(path)
        if file_path.exists():
            file_path.unlink()
            return True
        return False
    
    async def list_files(
        self,
        bucket: str = "frames",
        production_id: Optional[str] = None,
        pattern: str = "*"
    ) -> list[dict]:
        """List files in a bucket."""
        bucket_dir = self._get_bucket_dir(bucket)
        
        if production_id:
            bucket_dir = bucket_dir / production_id
        
        if not bucket_dir.exists():
            return []
        
        files = []
        for file_path in bucket_dir.glob(pattern):
            if file_path.is_file():
                files.append({
                    "path": str(file_path),
                    "filename": file_path.name,
                    "size": file_path.stat().st_size,
                    "modified_at": datetime.fromtimestamp(
                        file_path.stat().st_mtime
                    ).isoformat()
                })
        
        return files
    
    async def copy_file(self, source: str, dest_bucket: str, dest_name: str) -> dict:
        """Copy a file to another location."""
        source_path = Path(source)
        if not source_path.exists():
            raise FileNotFoundError(f"Source file not found: {source}")
        
        dest_dir = self._get_bucket_dir(dest_bucket)
        dest_path = dest_dir / dest_name
        
        shutil.copy2(source_path, dest_path)
        
        return {
            "path": str(dest_path),
            "filename": dest_name,
            "bucket": dest_bucket
        }
    
    def _get_bucket_dir(self, bucket: str) -> Path:
        """Get directory for a bucket."""
        bucket_map = {
            "frames": self.frames_dir,
            "references": self.references_dir,
            "outputs": self.outputs_dir,
            "scripts": self.scripts_dir
        }
        return bucket_map.get(bucket, self.base_dir / bucket)
    
    def get_file_url(self, path: str) -> str:
        """Get URL for a file (for local dev, returns file path)."""
        # In production with Supabase, this would return a signed URL
        return f"/api/files/{path}"
    
    async def create_production_directory(self, production_id: str) -> dict:
        """Create directories for a new production."""
        for bucket in ["frames", "references", "outputs"]:
            bucket_dir = self._get_bucket_dir(bucket) / production_id
            bucket_dir.mkdir(exist_ok=True)
        
        return {
            "production_id": production_id,
            "directories_created": ["frames", "references", "outputs"]
        }

