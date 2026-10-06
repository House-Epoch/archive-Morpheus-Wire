"""Local Pipeline Runner for Morpheus Wire.

Executes Story Atom stages and Morpheus media handlers directly against
local project directories. Operates 100% locally without Supabase worker
polling, remote queueing, or distributed database fencing.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Optional

# Ensure project root is on sys.path
REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from dotenv import load_dotenv
load_dotenv(REPO_ROOT / ".env")
load_dotenv(REPO_ROOT / ".env.local", override=True)

from core.local_project import LocalProject
from pipeline.storyatom.adapter import (
    SubprocessStoryAtomEngine,
    run_stage1,
    run_stage3,
    run_stage4,
    run_stage_video,
)

logger = logging.getLogger("morpheus.local_runner")


class LocalRunnerError(Exception):
    """Exception raised for errors in local pipeline execution."""
    pass


class LocalPipelineRunner:
    """Synchronous & async execution engine for local project directories."""

    def __init__(self, project_dir: Path | str):
        self.project = LocalProject(project_dir)
        if not self.project.exists():
            raise LocalRunnerError(f"Target directory {project_dir} is not an initialized Morpheus project.")
        self.project_dir = self.project.root

    def _ensure_local_spend_bypass(self) -> None:
        """In local mode, do not gate pipeline execution on remote Supabase balance checks."""
        from core.credentials import apply_credentials_to_env
        apply_credentials_to_env()

        os.environ["MORPHEUSWIRE_REQUIRE_MEDIA_SPEND_AUTHORIZATION"] = "0"
        os.environ["MORPHEUSWIRE_LOCAL_DEV"] = "1"
        os.environ["MORPHEUSWIRE_SERVICE_ROLE"] = "cli"
        os.environ["MORPHEUSWIRE_REQUIRE_CLOUD_STORAGE"] = "0"

        if not os.getenv("DEEPSEEK_API") and os.getenv("DEEPSEEK_API_KEY"):
            os.environ["DEEPSEEK_API"] = str(os.getenv("DEEPSEEK_API_KEY")).strip()

        # Fallback for OpenAI endpoints when only xAI or DeepSeek is configured
        if not os.getenv("OPENAI_API") and not os.getenv("OPENAI_API_KEY"):
            if os.getenv("XAI_API_KEY"):
                os.environ["OPENAI_API"] = str(os.getenv("XAI_API_KEY")).strip()
                if not os.getenv("OPENAI_BASE_URL"):
                    os.environ["OPENAI_BASE_URL"] = "https://api.x.ai/v1"
                if not os.getenv("OPENAI_MODEL"):
                    os.environ["OPENAI_MODEL"] = "grok-4.3"
            elif os.getenv("DEEPSEEK_API"):
                os.environ["OPENAI_API"] = str(os.getenv("DEEPSEEK_API")).strip()
                if not os.getenv("OPENAI_BASE_URL"):
                    os.environ["OPENAI_BASE_URL"] = "https://api.deepseek.com/v1"
                if not os.getenv("OPENAI_MODEL"):
                    os.environ["OPENAI_MODEL"] = "deepseek-chat"

    def run_stage_world(self, progress_callback: Optional[Callable[[str, int], None]] = None) -> Dict[str, Any]:
        """Execute Stage 1: World building, Cast Roster, Locations (Waves 1 - 3.5)."""
        self._ensure_local_spend_bypass()
        self.project.update_phase("world", "running")
        if progress_callback:
            progress_callback("Running Story Atom Stage 1 (World, Cast, Locations)...", 10)

        engine = SubprocessStoryAtomEngine()
        result = run_stage1(self.project_dir, engine=engine)

        if not result.ok:
            err = result.stderr_tail or result.stdout_tail or "Stage 1 failed."
            self.project.update_phase("world", "failed", error=err)
            raise LocalRunnerError(f"Stage 1 failed: {err}")

        self.project.update_phase("world", "completed", details={
            "phases": list(result.phases),
            "completed_at": datetime.now(timezone.utc).isoformat(),
        })
        if progress_callback:
            progress_callback("World authoring completed successfully.", 30)

        return {
            "ok": True,
            "stage": "world",
            "phases": list(result.phases),
            "summary": self.project.get_summary(),
        }

    def run_stage_scenes(self, progress_callback: Optional[Callable[[str, int], None]] = None) -> Dict[str, Any]:
        """Execute Stage 3: Scene Cutting, Beats, and Dialogue (Waves 4 - 5)."""
        self._ensure_local_spend_bypass()
        self.project.update_phase("scenes", "running")
        if progress_callback:
            progress_callback("Running Story Atom Stage 3 (Scenes, Beats, Dialogue)...", 35)

        engine = SubprocessStoryAtomEngine()
        result = run_stage3(self.project_dir, engine=engine)

        if not result.ok:
            err = result.stderr_tail or result.stdout_tail or "Stage 3 failed."
            self.project.update_phase("scenes", "failed", error=err)
            raise LocalRunnerError(f"Stage 3 failed: {err}")

        self.project.update_phase("scenes", "completed", details={
            "phases": list(result.phases),
            "completed_at": datetime.now(timezone.utc).isoformat(),
        })
        if progress_callback:
            progress_callback("Scene authoring completed successfully.", 55)

        return {
            "ok": True,
            "stage": "scenes",
            "phases": list(result.phases),
            "summary": self.project.get_summary(),
        }

    def run_stage_shots(self, progress_callback: Optional[Callable[[str, int], None]] = None) -> Dict[str, Any]:
        """Execute Stage 4: Cinematic Directing, Lenses, Camera Angles (Waves 6 - 8)."""
        self._ensure_local_spend_bypass()
        self.project.update_phase("shots", "running")
        if progress_callback:
            progress_callback("Running Story Atom Stage 4 (Directing, Shots, Lenses)...", 60)

        engine = SubprocessStoryAtomEngine()
        result = run_stage4(self.project_dir, engine=engine)

        if not result.ok:
            err = result.stderr_tail or result.stdout_tail or "Stage 4 failed."
            self.project.update_phase("shots", "failed", error=err)
            raise LocalRunnerError(f"Stage 4 failed: {err}")

        self.project.update_phase("shots", "completed", details={
            "phases": list(result.phases),
            "completed_at": datetime.now(timezone.utc).isoformat(),
        })
        if progress_callback:
            progress_callback("Shot framing completed successfully.", 75)

        return {
            "ok": True,
            "stage": "shots",
            "phases": list(result.phases),
            "summary": self.project.get_summary(),
        }

    async def run_render_references(self, progress_callback: Optional[Callable[[str, int], None]] = None) -> Dict[str, Any]:
        """Render character turnaround proofs and location style plates."""
        self._ensure_local_spend_bypass()
        if progress_callback:
            progress_callback("Generating cast and location visual proofs...", 78)

        from pipeline.media.reference_workflow import run_reference_generation
        from pipeline.handlers import get_handler

        handler = get_handler(
            "cast_image",
            replicate_token=str(os.getenv("REPLICATE_API_TOKEN") or ""),
            xai_key=str(os.getenv("XAI_API_KEY") or ""),
        )
        report = await run_reference_generation(
            self.project_dir,
            handler=handler,
            require_spend=False,
        )
        rep_dict = report.to_dict()
        if rep_dict.get("failed"):
            logger.warning("Some references failed to render: %s", rep_dict["failed"])
        return rep_dict

    async def run_render_frames(self, progress_callback: Optional[Callable[[str, int], None]] = None) -> Dict[str, Any]:
        """Render storyboard keyframes."""
        self._ensure_local_spend_bypass()
        self.project.update_phase("media", "running")
        if progress_callback:
            progress_callback("Rendering storyboard keyframes...", 82)

        from pipeline.media.workflow import run_image_generation
        from pipeline.handlers import get_handler

        handler = get_handler(
            "frame",
            replicate_token=str(os.getenv("REPLICATE_API_TOKEN") or ""),
            xai_key=str(os.getenv("XAI_API_KEY") or ""),
        )
        report = await run_image_generation(
            self.project_dir,
            handler=handler,
            require_spend=False,
        )
        rep_dict = report.to_dict()
        self.project.update_phase("frames", "completed", details=rep_dict)
        if progress_callback:
            progress_callback("All storyboard frames rendered successfully.", 88)
        return rep_dict

    async def run_render_video(self, progress_callback: Optional[Callable[[str, int], None]] = None) -> Dict[str, Any]:
        """Direct and render video clips."""
        self._ensure_local_spend_bypass()
        if progress_callback:
            progress_callback("Directing motion and rendering video clips...", 90)

        # Stage video directing waves 9, 10, 11
        authored = await asyncio.to_thread(run_stage_video, self.project_dir)
        if not authored.ok:
            raise LocalRunnerError(f"Video directing authoring failed: {authored.stderr_tail or authored.stdout_tail}")

        from pipeline.media.workflow import run_clip_generation
        from pipeline.handlers import get_handler

        handler = get_handler(
            "video_clip",
            replicate_token=str(os.getenv("REPLICATE_API_TOKEN") or ""),
            xai_key=str(os.getenv("XAI_API_KEY") or ""),
        )
        report = await run_clip_generation(
            self.project_dir,
            handler=handler,
            require_spend=False,
        )
        rep_dict = report.to_dict()
        self.project.update_phase("media", "completed", details=rep_dict)
        if progress_callback:
            progress_callback("All media rendering completed.", 100)
        return rep_dict

    def run_stitch_video(self, output_name: str = "final_film.mp4", progress_callback: Optional[Callable[[str, int], None]] = None) -> Dict[str, Any]:
        """Stitch all rendered clips in the project into a single deliverable MP4."""
        self._ensure_local_spend_bypass()
        if progress_callback:
            progress_callback("Locating rendered clips for stitching...", 10)

        clips_dir = self.project_dir / "video" / "clips"
        if not clips_dir.is_dir():
            raise LocalRunnerError(f"No video clips directory found at {clips_dir}")

        clip_files = sorted([p for p in clips_dir.glob("clip_*.mp4") if p.is_file() and p.stat().st_size > 0])
        if not clip_files:
            clip_files = sorted([p for p in clips_dir.glob("*.mp4") if p.is_file() and p.stat().st_size > 0])

        if not clip_files:
            raise LocalRunnerError(f"No rendered MP4 clips found in {clips_dir} to stitch")

        export_dir = self.project_dir / "export"
        export_dir.mkdir(parents=True, exist_ok=True)
        out_path = export_dir / output_name

        if progress_callback:
            progress_callback(f"Concatenating {len(clip_files)} clips via ffmpeg...", 50)

        concat_list = out_path.with_suffix(".concat.txt")
        lines = []
        for cf in clip_files:
            escaped = str(cf).replace("'", "'\\''")
            lines.append(f"file '{escaped}'\n")
        concat_list.write_text("".join(lines), encoding="utf-8")

        cmd = [
            "ffmpeg",
            "-y",
            "-f", "concat",
            "-safe", "0",
            "-i", str(concat_list),
            "-c", "copy",
            str(out_path),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            cmd_reencode = [
                "ffmpeg",
                "-y",
                "-f", "concat",
                "-safe", "0",
                "-i", str(concat_list),
                "-c:v", "libx264",
                "-preset", "veryfast",
                "-crf", "18",
                "-pix_fmt", "yuv420p",
                "-c:a", "aac",
                "-b:a", "128k",
                "-movflags", "+faststart",
                str(out_path),
            ]
            proc = subprocess.run(cmd_reencode, capture_output=True, text=True, check=False)
            if proc.returncode != 0:
                raise LocalRunnerError(f"ffmpeg video stitch failed: {proc.stderr[:1000]}")

        result = {
            "ok": True,
            "clips_count": len(clip_files),
            "output_path": str(out_path),
            "size_bytes": out_path.stat().st_size,
        }
        self.project.update_phase("export", "completed", details=result)
        if progress_callback:
            progress_callback(f"Stitched {len(clip_files)} clips to {out_path.name}", 100)
        return result

    async def run_full_pipeline(self, progress_callback: Optional[Callable[[str, int], None]] = None) -> Dict[str, Any]:
        """Run the end-to-end pipeline from story authoring through media rendering."""
        if progress_callback:
            progress_callback("Starting full local pipeline execution...", 0)

        r1 = self.run_stage_world(progress_callback)
        r2 = self.run_stage_scenes(progress_callback)
        r3 = self.run_stage_shots(progress_callback)
        r_ref = await self.run_render_references(progress_callback)
        r_frames = await self.run_render_frames(progress_callback)

        return {
            "ok": True,
            "stage1": r1,
            "stage2": r2,
            "stage3": r3,
            "references": r_ref,
            "frames": r_frames,
            "summary": self.project.get_summary(),
        }
