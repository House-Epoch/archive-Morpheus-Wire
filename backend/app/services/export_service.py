"""
Export Service

Packages corrected frames for export with manifest and optional archive.
"""

import json
import zipfile
import shutil
from typing import Optional
from pathlib import Path
from uuid import uuid4
from datetime import datetime

from ..models.prompts import EditResult, ExportPackage
from ..models.entities import Frame, Production
from ..core.config import settings


class ExportService:
    """
    Packages corrected frames for export.
    
    Export includes:
    - Corrected frame images
    - Manifest JSON with metadata
    - Optional ZIP archive
    """
    
    def __init__(self, export_dir: Optional[Path] = None):
        self.export_dir = export_dir or Path(settings.UPLOAD_DIR) / 'exports'
        self.export_dir.mkdir(parents=True, exist_ok=True)
    
    async def create_export(
        self,
        production: Production,
        frames: list[Frame],
        results: list[EditResult],
        include_originals: bool = False,
        create_archive: bool = True
    ) -> ExportPackage:
        """
        Create an export package.
        
        Args:
            production: Production being exported
            frames: All frames in the production
            results: Edit results for corrected frames
            include_originals: Whether to include original frames
            create_archive: Whether to create a ZIP archive
        
        Returns:
            ExportPackage with paths and statistics
        """
        export_id = str(uuid4())
        export_path = self.export_dir / production.id / export_id
        export_path.mkdir(parents=True, exist_ok=True)
        
        # Create subdirectories
        corrected_dir = export_path / 'corrected'
        corrected_dir.mkdir(exist_ok=True)
        
        if include_originals:
            originals_dir = export_path / 'originals'
            originals_dir.mkdir(exist_ok=True)
        
        # Build frame lookup
        frame_map = {f.id: f for f in frames}
        result_map = {r.frame_id: r for r in results}
        
        # Copy files and build manifest
        manifest_entries = []
        corrected_count = 0
        verified_count = 0
        
        for frame in frames:
            result = result_map.get(frame.id)
            
            entry = {
                'frame_id': frame.id,
                'scene_number': frame.scene_number,
                'frame_number': frame.frame_number,
                'original_filename': frame.original_filename,
                'status': frame.status
            }
            
            # Copy corrected frame if available
            if result and result.status == 'success' and result.edited_file_path:
                src = Path(result.edited_file_path)
                if src.exists():
                    dst = corrected_dir / f"{frame.scene_number}.{frame.frame_in_scene}{src.suffix}"
                    shutil.copy2(src, dst)
                    entry['corrected_path'] = str(dst.relative_to(export_path))
                    corrected_count += 1
                    
                    if result.verification_status == 'passed':
                        verified_count += 1
                        entry['verified'] = True
            
            # Copy original if requested
            if include_originals:
                src = Path(frame.file_path)
                if src.exists():
                    dst = originals_dir / f"{frame.scene_number}.{frame.frame_in_scene}{src.suffix}"
                    shutil.copy2(src, dst)
                    entry['original_path'] = str(dst.relative_to(export_path))
            
            manifest_entries.append(entry)
        
        # Write manifest
        manifest = {
            'export_id': export_id,
            'production_id': production.id,
            'production_name': production.name,
            'created_at': datetime.utcnow().isoformat(),
            'statistics': {
                'total_frames': len(frames),
                'corrected_frames': corrected_count,
                'verified_frames': verified_count
            },
            'frames': manifest_entries
        }
        
        manifest_path = export_path / 'manifest.json'
        with open(manifest_path, 'w') as f:
            json.dump(manifest, f, indent=2)
        
        # Create archive if requested
        archive_path = None
        if create_archive:
            archive_path = self._create_archive(export_path, production.name, export_id)
        
        return ExportPackage(
            id=export_id,
            production_id=production.id,
            frame_count=len(frames),
            corrected_count=corrected_count,
            verified_count=verified_count,
            manifest_path=str(manifest_path),
            archive_path=str(archive_path) if archive_path else None,
            created_at=datetime.utcnow()
        )
    
    def _create_archive(
        self,
        export_path: Path,
        production_name: str,
        export_id: str
    ) -> Path:
        """Create a ZIP archive of the export."""
        # Sanitize production name for filename
        safe_name = "".join(c for c in production_name if c.isalnum() or c in ' -_').strip()
        safe_name = safe_name.replace(' ', '_')
        
        archive_name = f"{safe_name}_{export_id[:8]}.zip"
        archive_path = export_path.parent / archive_name
        
        with zipfile.ZipFile(archive_path, 'w', zipfile.ZIP_DEFLATED) as zf:
            for file_path in export_path.rglob('*'):
                if file_path.is_file():
                    arcname = file_path.relative_to(export_path)
                    zf.write(file_path, arcname)
        
        return archive_path
    
    def list_exports(self, production_id: str) -> list[dict]:
        """List all exports for a production."""
        exports = []
        prod_dir = self.export_dir / production_id
        
        if not prod_dir.exists():
            return exports
        
        for export_dir in prod_dir.iterdir():
            if export_dir.is_dir():
                manifest_path = export_dir / 'manifest.json'
                if manifest_path.exists():
                    with open(manifest_path) as f:
                        manifest = json.load(f)
                        exports.append({
                            'export_id': manifest.get('export_id'),
                            'created_at': manifest.get('created_at'),
                            'statistics': manifest.get('statistics')
                        })
        
        return sorted(exports, key=lambda x: x.get('created_at', ''), reverse=True)

