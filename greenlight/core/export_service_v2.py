"""
Export Service v2 for Project Greenlight.

Comprehensive project export system supporting:
- ZIP exports with all assets (references, storyboards, videos)
- Video stitching from frames or segments
- Structured output with organized folders
- Progress tracking for long exports
"""

import asyncio
import io
import json
import logging
import tempfile
import zipfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional
from enum import Enum

from greenlight.core.dal import DAL, AsyncDAL
from greenlight.core.storage_service import StorageService

logger = logging.getLogger(__name__)


class ExportFormat(str, Enum):
    """Available export formats."""
    PROJECT_ZIP = "project_zip"           # Complete project ZIP
    ASSETS_ZIP = "assets_zip"             # Just images/videos
    VIDEO_MP4 = "video_mp4"               # Stitched video
    VIDEO_WITH_AUDIO = "video_with_audio" # Video with audio track
    STORYBOARD_PDF = "storyboard_pdf"     # PDF storyboard
    WORLD_BIBLE_PDF = "world_bible_pdf"   # PDF world bible


class ExportStatus(str, Enum):
    """Export job status."""
    PENDING = "pending"
    RUNNING = "running"
    COMPLETE = "complete"
    ERROR = "error"
    CANCELLED = "cancelled"


@dataclass
class ExportJob:
    """Export job tracking."""
    export_id: str
    project_id: str
    format: ExportFormat
    status: ExportStatus = ExportStatus.PENDING
    progress: float = 0.0
    current_step: str = ""
    error_message: Optional[str] = None
    download_url: Optional[str] = None
    file_size: int = 0
    created_at: datetime = field(default_factory=datetime.now)
    completed_at: Optional[datetime] = None
    metadata: dict = field(default_factory=dict)


# Resolution settings for video export
RESOLUTION_SETTINGS = {
    "480p": {"width": 854, "height": 480, "crf": 28},
    "720p": {"width": 1280, "height": 720, "crf": 23},
    "1080p": {"width": 1920, "height": 1080, "crf": 20},
    "4k": {"width": 3840, "height": 2160, "crf": 18},
}

ASPECT_RATIOS = {
    "16:9": (16, 9),
    "9:16": (9, 16),
    "1:1": (1, 1),
    "4:3": (4, 3),
    "3:4": (3, 4),
}


class ProjectExporter:
    """
    Comprehensive project export service.

    Handles exporting all project assets in various formats
    with progress tracking and background processing support.
    """

    def __init__(
        self,
        project_id: str,
        dal: DAL,
        storage: StorageService,
        async_dal: Optional[AsyncDAL] = None,
        run_id: Optional[str] = None,
    ):
        self.project_id = project_id
        self.dal = dal
        self.storage = storage
        self.async_dal = async_dal
        self.run_id = run_id
        self._cancelled = False
        self._progress_callback: Optional[callable] = None
        self._step_callback: Optional[callable] = None
    
    def set_callbacks(
        self,
        progress_callback: Optional[callable] = None,
        step_callback: Optional[callable] = None,
    ):
        """Set callbacks for progress updates."""
        self._progress_callback = progress_callback
        self._step_callback = step_callback
    
    def _update_progress(self, progress: float, step: str = ""):
        """Update progress and notify callback."""
        if self._progress_callback:
            self._progress_callback(progress)
        if step and self._step_callback:
            self._step_callback(step)
        logger.info(f"Export progress: {progress:.1%} - {step}")
    
    def cancel(self):
        """Cancel the export operation."""
        self._cancelled = True
        logger.info("Export cancelled")
    
    def _check_cancelled(self):
        """Check if export has been cancelled."""
        if self._cancelled:
            raise asyncio.CancelledError("Export was cancelled")
    
    async def export_project_zip(
        self,
        include_references: bool = True,
        include_storyboard: bool = True,
        include_videos: bool = True,
        include_world_bible: bool = True,
    ) -> tuple[bytes, str, str]:
        """
        Export complete project as a structured ZIP file.
        
        Args:
            include_references: Include character/location/prop reference images
            include_storyboard: Include storyboard frames
            include_videos: Include generated video files
            include_world_bible: Include world bible as JSON
        
        Returns:
            Tuple of (data_bytes, content_type, filename)
        """
        self._update_progress(0.0, "Starting project export")
        
        buf = io.BytesIO()
        
        with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as zf:
            # Add README
            self._check_cancelled()
            readme = self._generate_readme()
            zf.writestr("README.md", readme)
            self._update_progress(0.05, "Added README")
            
            # Export world bible
            if include_world_bible:
                self._check_cancelled()
                await self._add_world_bible_to_zip(zf)
                self._update_progress(0.15, "Added world bible")
            
            # Export references
            if include_references:
                self._check_cancelled()
                await self._add_references_to_zip(zf)
                self._update_progress(0.40, "Added reference images")
            
            # Export storyboard
            if include_storyboard:
                self._check_cancelled()
                await self._add_storyboard_to_zip(zf)
                self._update_progress(0.70, "Added storyboard frames")
            
            # Export videos
            if include_videos:
                self._check_cancelled()
                await self._add_videos_to_zip(zf)
                self._update_progress(0.95, "Added video files")
            
            # Add manifest
            self._check_cancelled()
            manifest = self._generate_manifest(zf)
            zf.writestr("manifest.json", json.dumps(manifest, indent=2))
            self._update_progress(1.0, "Export complete")
        
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"greenlight_{self.project_id[:8]}_{timestamp}.zip"
        return buf.getvalue(), "application/zip", filename
    
    async def export_assets_zip(self, format: str = "png") -> tuple[bytes, str, str]:
        """
        Export just images/videos as a flat ZIP (no folder structure).

        Args:
            format: Image format - "png", "jpeg", or "webp"

        Returns:
            Tuple of (data_bytes, content_type, filename)
        """
        self._update_progress(0.0, "Starting assets export")

        frames = self._get_export_frames()
        total = len(frames)
        if not total:
            raise ValueError("No frames found to export")

        self._update_progress(0.05, f"Found {total} frames, downloading...")

        # Parallel download all images
        downloaded = await self._download_images_parallel(frames, url_key="imagePath")
        self._update_progress(0.6, f"Downloaded {sum(1 for d in downloaded if d.get('_image_data'))} images")

        buf = io.BytesIO()
        all_assets = []

        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            for i, frame in enumerate(downloaded):
                self._check_cancelled()
                frame_id = frame.get("id", f"frame_{i:03d}")
                image_data = frame.get("_image_data")

                if image_data:
                    if format in ("jpeg", "webp"):
                        image_data = self._convert_image_format(image_data, format)

                    ext = "jpg" if format == "jpeg" else format
                    zf.writestr(f"{frame_id}.{ext}", image_data)
                    all_assets.append(frame_id)

                self._update_progress(0.6 + (i + 1) / total * 0.35, f"Packaging frame {i+1}/{total}")

            manifest = {
                "export_type": "assets",
                "format": format,
                "frame_count": len(all_assets),
                "frames": all_assets,
                "exported_at": datetime.now().isoformat(),
            }
            zf.writestr("manifest.json", json.dumps(manifest, indent=2))
            self._update_progress(1.0, "Assets export complete")

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"greenlight_assets_{self.project_id[:8]}_{timestamp}.zip"
        return buf.getvalue(), "application/zip", filename
    
    async def export_video(
        self,
        resolution: str = "1080p",
        aspect_ratio: str = "16:9",
        fps: int = 24,
        frame_duration: float = 4.0,
        transition: str = "cut",  # cut, fade, dissolve
        include_audio: bool = False,
    ) -> tuple[bytes, str, str]:
        """
        Export storyboard as a stitched video.
        
        Args:
            resolution: Output resolution (480p, 720p, 1080p, 4k)
            aspect_ratio: Aspect ratio (16:9, 9:16, 1:1, 4:3)
            fps: Frames per second
            frame_duration: Duration per frame in seconds
            transition: Transition type between frames
            include_audio: Whether to include audio (placeholder for future)
        
        Returns:
            Tuple of (data_bytes, content_type, filename)
        """
        self._update_progress(0.0, "Starting video export")
        
        # Get resolution settings
        res = RESOLUTION_SETTINGS.get(resolution, RESOLUTION_SETTINGS["1080p"])
        ar = ASPECT_RATIOS.get(aspect_ratio, ASPECT_RATIOS["16:9"])
        
        # Calculate dimensions maintaining aspect ratio
        width, height = self._calculate_dimensions(
            res["width"], res["height"], ar[0], ar[1]
        )
        
        # Get frames (from production run or storyboard)
        frames = self._get_export_frames()

        if not frames:
            raise ValueError("No frames found to export")

        self._update_progress(0.1, f"Found {len(frames)} frames, downloading...")

        # Parallel download all images
        downloaded = await self._download_images_parallel(frames, url_key="imagePath")
        self._update_progress(0.4, f"Downloaded {sum(1 for d in downloaded if d.get('_image_data'))} images")

        # Create video using ffmpeg
        with tempfile.TemporaryDirectory() as tmpdir:
            tmpdir = Path(tmpdir)

            # Write downloaded images to disk for ffmpeg
            frame_files = []
            for i, frame in enumerate(downloaded):
                self._check_cancelled()
                image_data = frame.get("_image_data")
                if image_data:
                    frame_file = tmpdir / f"frame_{i:04d}.png"
                    frame_file.write_bytes(image_data)
                    frame_files.append((frame_file, frame))
            
            if not frame_files:
                raise ValueError("No frames could be downloaded")
            
            # Build ffmpeg command based on transition type
            self._check_cancelled()
            self._update_progress(0.45, "Building video with ffmpeg")
            
            output_file = tmpdir / "output.mp4"
            
            if transition == "cut":
                await self._create_video_with_cut_transitions(
                    frame_files, output_file, width, height, fps, frame_duration, res["crf"]
                )
            elif transition in ("fade", "dissolve"):
                await self._create_video_with_fade_transitions(
                    frame_files, output_file, width, height, fps, frame_duration, res["crf"], transition
                )
            else:
                raise ValueError(f"Unknown transition type: {transition}")
            
            self._check_cancelled()
            self._update_progress(0.95, "Finalizing video")
            
            # Read output file
            if output_file.exists():
                data = output_file.read_bytes()
            else:
                raise RuntimeError("Video creation failed - output file not found")
            
            self._update_progress(1.0, "Video export complete")
        
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"greenlight_video_{self.project_id[:8]}_{timestamp}.mp4"
        return data, "video/mp4", filename
    
    # =========================================================================
    # Helper methods
    # =========================================================================
    
    def _generate_readme(self) -> str:
        """Generate README.md content for the export."""
        project = self.dal.get_project(self.project_id)
        project_name = project.get("name", "Untitled Project") if project else "Untitled Project"
        
        return f"""# {project_name}

Exported from Project Greenlight on {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}

## Folder Structure

- `world_bible/` - Complete world configuration (JSON)
- `references/` - Reference images organized by type
  - `characters/` - Character reference images
  - `locations/` - Location reference images
  - `props/` - Prop reference images
- `storyboard/` - Storyboard frames
- `videos/` - Generated video files (if any)
- `manifest.json` - Export manifest with all file listings

## Usage

Import images into your video editing software or use them as reference
for production.

---
Generated by Project Greenlight
"""
    
    def _generate_manifest(self, zf: zipfile.ZipFile) -> dict:
        """Generate export manifest."""
        files = []
        for info in zf.infolist():
            files.append({
                "path": info.filename,
                "size": info.file_size,
            })
        
        return {
            "export_type": "project",
            "project_id": self.project_id,
            "exported_at": datetime.now().isoformat(),
            "total_files": len(files),
            "files": files,
        }
    
    async def _add_world_bible_to_zip(self, zf: zipfile.ZipFile):
        """Add world bible to ZIP."""
        # Get world config
        config = self.dal.get_world_config(self.project_id)
        zf.writestr("world_bible/world_config.json", json.dumps(config, indent=2))
        
        # Get pitch
        pitch = self.dal.get_pitch(self.project_id)
        if pitch:
            zf.writestr("world_bible/pitch.md", pitch)
    
    async def _add_references_to_zip(self, zf: zipfile.ZipFile):
        """Add reference images to ZIP."""
        world_config = self.dal.get_world_config(self.project_id)
        
        # Process each entity type
        for entity_type in ["characters", "locations", "props"]:
            entities = world_config.get(entity_type, [])
            
            for entity in entities:
                self._check_cancelled()
                
                tag = entity.get("tag", "")
                if not tag:
                    continue
                
                # Try to download reference image
                try:
                    # List files in references bucket for this project
                    ref_files = self.storage.list_files("references", self.project_id)
                    
                    # Find matching files for this entity
                    tag_lower = tag.lower()
                    for ref_file in ref_files:
                        ref_lower = ref_file.lower()
                        if ref_lower == f"{tag_lower}.png" or ref_lower.startswith(f"{tag_lower}_"):
                            # Download and add to ZIP
                            image_data = await asyncio.to_thread(
                                self.storage.download_image,
                                "references",
                                f"{self.project_id}/{ref_file}"
                            )
                            
                            zf.writestr(
                                f"references/{entity_type}/{ref_file}",
                                image_data
                            )
                except Exception as e:
                    logger.warning(f"Failed to export reference for {tag}: {e}")
    
    async def _add_storyboard_to_zip(self, zf: zipfile.ZipFile):
        """Add storyboard frames to ZIP."""
        frames = self._get_export_frames()

        if not frames:
            return

        downloaded = await self._download_images_parallel(frames, url_key="imagePath")

        for frame in downloaded:
            self._check_cancelled()
            frame_id = frame.get("id", "")
            image_data = frame.get("_image_data")

            if image_data:
                clean_id = frame_id.strip("[]").replace(".", "_")
                zf.writestr(f"storyboard/{clean_id}.png", image_data)

                meta = {
                    "id": frame_id,
                    "scene": frame.get("scene"),
                    "frame": frame.get("frame"),
                    "camera": frame.get("camera"),
                    "prompt": frame.get("prompt"),
                    "characters": frame.get("characters", []),
                    "camera_notation": frame.get("camera_notation"),
                }
                zf.writestr(f"storyboard/{clean_id}.json", json.dumps(meta, indent=2))
    
    async def _add_videos_to_zip(self, zf: zipfile.ZipFile):
        """Add generated videos to ZIP."""
        try:
            # List video files in storyboard storage
            files = self.storage.list_files("storyboard", self.project_id)
            
            for filename in files:
                self._check_cancelled()
                
                if filename.endswith(".mp4"):
                    try:
                        video_data = await asyncio.to_thread(
                            self.storage.download_image,
                            "storyboard",
                            f"{self.project_id}/{filename}"
                        )
                        zf.writestr(f"videos/{filename}", video_data)
                    except Exception as e:
                        logger.warning(f"Failed to export video {filename}: {e}")
        except Exception as e:
            logger.warning(f"Failed to list videos: {e}")
    
    async def _download_images_parallel(
        self, entries: list[dict], url_key: str = "imagePath"
    ) -> list[dict]:
        """Download multiple images in parallel with a shared HTTP client.

        Args:
            entries: List of dicts, each must have a URL at *url_key*.
            url_key: Key in each dict that holds the download URL.

        Returns:
            The same dicts enriched with ``_image_data`` bytes (or ``None``).
        """
        import httpx

        async with httpx.AsyncClient(timeout=60) as client:
            async def _dl(entry: dict) -> dict:
                url = entry.get(url_key)
                if not url:
                    return {**entry, "_image_data": None}
                try:
                    resp = await client.get(url)
                    resp.raise_for_status()
                    return {**entry, "_image_data": resp.content}
                except Exception as e:
                    logger.warning(f"Download failed for {url}: {e}")
                    return {**entry, "_image_data": None}

            results = await asyncio.gather(*[_dl(e) for e in entries])
        return list(results)

    def _get_export_frames(self) -> list[dict]:
        """Get frames for export — from production run if available, else storyboard prompts."""
        if self.run_id:
            row = self.dal.get_staged_prompts(self.run_id)
            if row:
                package = row.get("package", {})
                fmt = row.get("format", "storyboard")
                return self._collect_package_frames(package, fmt)

        frames_data = self.dal.get_storyboard_frames(self.project_id)
        return frames_data.get("frames", [])

    def _collect_package_frames(self, package: dict, fmt: str) -> list[dict]:
        """Extract frame dicts from a staged_prompts package (v1 format)."""
        frames = []
        if fmt == "storyboard":
            for f in package.get("frames", []):
                url = f.get("image_url")
                if not url and f.get("imagePath"):
                    url = f["imagePath"]
                if url and not url.startswith("http"):
                    url = self.storage.get_signed_url("storyboard", url, expires_in=7200)
                frames.append({
                    "id": f"frame_{f.get('frame_number', len(frames) + 1):03d}",
                    "imagePath": url,
                    "video_url": f.get("video_url"),
                    "duration": f.get("duration", "4s"),
                    "trim_in": f.get("trim_in", 0),
                })
        elif fmt == "comic":
            for page in package.get("pages", []):
                for panel in page.get("panels", []):
                    url = panel.get("image_url")
                    if url and not url.startswith("http"):
                        url = self.storage.get_signed_url("storyboard", url, expires_in=7200)
                    pn = page.get("page_number", 1)
                    pln = panel.get("panel_number", 1)
                    frames.append({
                        "id": f"page{pn:02d}_panel{pln:02d}",
                        "imagePath": url,
                    })
        elif fmt == "video":
            for scene in package.get("scenes", []):
                for f in scene.get("frames", []):
                    url = f.get("image_url")
                    if url and not url.startswith("http"):
                        url = self.storage.get_signed_url("storyboard", url, expires_in=7200)
                    video_url = f.get("video_url")
                    if video_url and not video_url.startswith("http"):
                        video_url = self.storage.get_signed_url("storyboard", video_url, expires_in=7200)
                    sn = scene.get("scene_number", 1)
                    fn = f.get("frame_number", len(frames) + 1)
                    frames.append({
                        "id": f"scene{sn:02d}_frame{fn:03d}",
                        "imagePath": url,
                        "video_url": video_url,
                        "duration": f.get("duration", "4s"),
                        "trim_in": f.get("trim_in", 0),
                    })
        return frames
    
    def _convert_image_format(self, data: bytes, target_format: str) -> bytes:
        """Convert image to target format."""
        try:
            from PIL import Image
            img = Image.open(io.BytesIO(data))
            
            output = io.BytesIO()
            if target_format == "jpeg":
                img = img.convert("RGB")
                img.save(output, format="JPEG", quality=95)
            elif target_format == "webp":
                img.save(output, format="WEBP", quality=90)
            else:
                return data
            
            return output.getvalue()
        except ImportError:
            return data
        except Exception as e:
            logger.warning(f"Failed to convert image format: {e}")
            return data
    
    def _calculate_dimensions(
        self, target_width: int, target_height: int, ar_w: int, ar_h: int
    ) -> tuple[int, int]:
        """Calculate even dimensions for video encoding."""
        if ar_w >= ar_h:
            height = target_height
            width = int(height * ar_w / ar_h)
        else:
            width = target_width
            height = int(width * ar_h / ar_w)
        
        # Ensure even dimensions (H.264 requirement)
        width += width % 2
        height += height % 2
        
        return width, height
    
    def _check_ffmpeg(self):
        """Check if ffmpeg is installed."""
        import shutil
        if not shutil.which("ffmpeg"):
            raise RuntimeError(
                "ffmpeg is not installed. "
                "Install it with: sudo apt install ffmpeg (Ubuntu) or brew install ffmpeg (macOS)"
            )
    
    async def _create_video_with_cut_transitions(
        self,
        frame_files: list,
        output_file: Path,
        width: int,
        height: int,
        fps: int,
        duration: float,
        crf: int,
    ):
        """Create video with cut transitions using ffmpeg."""
        import subprocess
        
        self._check_ffmpeg()
        
        with tempfile.TemporaryDirectory() as tmpdir:
            tmpdir = Path(tmpdir)
            
            # Create concat file
            concat_file = tmpdir / "concat.txt"
            with open(concat_file, "w") as f:
                for frame_path, _ in frame_files:
                    # Escape single quotes in path
                    escaped_path = str(frame_path).replace("'", "'\\''")
                    f.write(f"file '{escaped_path}'\n")
                    f.write(f"duration {duration}\n")
                # Add last frame again (ffmpeg requirement)
                if frame_files:
                    escaped_path = str(frame_files[-1][0]).replace("'", "'\\''")
                    f.write(f"file '{escaped_path}'\n")
            
            # Build ffmpeg command
            cmd = [
                "ffmpeg", "-y",
                "-f", "concat",
                "-safe", "0",
                "-i", str(concat_file),
                "-vf", f"scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:black,setsar=1,fps={fps}",
                "-c:v", "libx264",
                "-preset", "medium",
                "-crf", str(crf),
                "-pix_fmt", "yuv420p",
                "-movflags", "+faststart",
                "-an",  # No audio
                str(output_file),
            ]
            
            proc = await asyncio.to_thread(
                subprocess.run,
                cmd,
                capture_output=True,
                timeout=300,
            )
            
            if proc.returncode != 0:
                stderr = proc.stderr.decode("utf-8", errors="replace")
                raise RuntimeError(f"FFmpeg failed: {stderr[:500]}")
    
    async def _create_video_with_fade_transitions(
        self,
        frame_files: list,
        output_file: Path,
        width: int,
        height: int,
        fps: int,
        duration: float,
        crf: int,
        transition_type: str,
    ):
        """Create video with fade transitions using ffmpeg."""
        import subprocess
        
        self._check_ffmpeg()
        
        fade_duration = 0.5  # seconds
        
        with tempfile.TemporaryDirectory() as tmpdir:
            tmpdir = Path(tmpdir)
            
            # Process each frame with fade filter
            inputs = []
            filters = []
            
            for i, (frame_path, _) in enumerate(frame_files):
                inputs.extend(["-loop", "1", "-i", str(frame_path)])
            
            # Build complex filter for crossfades
            filter_parts = []
            for i in range(len(frame_files)):
                # Scale and pad each input
                filter_parts.append(
                    f"[{i}:v]scale={width}:{height}:force_original_aspect_ratio=decrease,"
                    f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:black,setsar=1,fps={fps}[v{i}]"
                )
            
            # Concatenate with fades
            # This is a simplified version - full crossfade requires more complex filter
            concat_inputs = "".join([f"[v{i}]" for i in range(len(frame_files))])
            filter_parts.append(
                f"{concat_inputs}concat=n={len(frame_files)}:v=1:a=0[outv]"
            )
            
            filters = ";".join(filter_parts)
            
            cmd = [
                "ffmpeg", "-y",
                *inputs,
                "-filter_complex", filters,
                "-map", "[outv]",
                "-c:v", "libx264",
                "-preset", "medium",
                "-crf", str(crf),
                "-pix_fmt", "yuv420p",
                "-movflags", "+faststart",
                "-an",
                str(output_file),
            ]
            
            proc = await asyncio.to_thread(
                subprocess.run,
                cmd,
                capture_output=True,
                timeout=300,
            )
            
            if proc.returncode != 0:
                stderr = proc.stderr.decode("utf-8", errors="replace")
                raise RuntimeError(f"FFmpeg failed: {stderr[:500]}")


# =========================================================================
# Background export job management
# =========================================================================

_active_exports: dict[str, ExportJob] = {}


async def create_export_job(
    export_id: str,
    project_id: str,
    format: ExportFormat,
    dal: DAL,
    storage: StorageService,
    **options,
) -> ExportJob:
    """
    Create and run an export job in the background.
    
    Args:
        export_id: Unique export identifier
        project_id: Project to export
        format: Export format
        dal: Data access layer
        storage: Storage service
        **options: Format-specific options
    
    Returns:
        ExportJob tracking object
    """
    job = ExportJob(
        export_id=export_id,
        project_id=project_id,
        format=format,
        status=ExportStatus.RUNNING,
    )
    _active_exports[export_id] = job
    
    try:
        exporter = ProjectExporter(
            project_id, dal, storage,
            run_id=options.get("run_id"),
        )

        def update_progress(progress: float):
            job.progress = progress

        def update_step(step: str):
            job.current_step = step

        exporter.set_callbacks(update_progress, update_step)
        
        # Execute export based on format
        if format == ExportFormat.PROJECT_ZIP:
            data, content_type, filename = await exporter.export_project_zip(
                include_references=options.get("include_references", True),
                include_storyboard=options.get("include_storyboard", True),
                include_videos=options.get("include_videos", True),
                include_world_bible=options.get("include_world_bible", True),
            )
        elif format == ExportFormat.ASSETS_ZIP:
            data, content_type, filename = await exporter.export_assets_zip(
                format=options.get("image_format", "png"),
            )
        elif format == ExportFormat.VIDEO_MP4:
            data, content_type, filename = await exporter.export_video(
                resolution=options.get("resolution", "1080p"),
                aspect_ratio=options.get("aspect_ratio", "16:9"),
                fps=options.get("fps", 24),
                frame_duration=options.get("frame_duration", 4.0),
                transition=options.get("transition", "cut"),
            )
        else:
            raise ValueError(f"Unsupported export format: {format}")
        
        # Upload to storage
        export_path = f"{project_id}/exports/{export_id}/{filename}"
        await asyncio.to_thread(
            storage.upload_image,
            "uploads",
            project_id,
            f"exports/{export_id}/{filename}",
            data,
            content_type,
        )
        
        # Get download URL
        download_url = storage.get_signed_url("uploads", export_path, expires_in=7200)
        
        job.status = ExportStatus.COMPLETE
        job.download_url = download_url
        job.file_size = len(data)
        job.completed_at = datetime.now()
        job.metadata = {
            "filename": filename,
            "content_type": content_type,
        }
        
    except asyncio.CancelledError:
        job.status = ExportStatus.CANCELLED
        job.error_message = "Export was cancelled"
        raise
    
    except Exception as e:
        logger.exception(f"Export job {export_id} failed: {e}")
        job.status = ExportStatus.ERROR
        job.error_message = str(e)
    
    return job


def get_export_job(export_id: str) -> Optional[ExportJob]:
    """Get export job status."""
    return _active_exports.get(export_id)


def cancel_export_job(export_id: str) -> bool:
    """Cancel an active export job."""
    job = _active_exports.get(export_id)
    if job and job.status == ExportStatus.RUNNING:
        job.status = ExportStatus.CANCELLED
        return True
    return False
