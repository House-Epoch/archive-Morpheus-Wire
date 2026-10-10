"""Local Pipeline Runner for Morpheus Wire.

Executes Story Atom through installed provider CLIs, preserving project data
in local SQLite and files without Supabase workers or queues. Provider inference
uses the CLI's account connection. Media submission requires separate authority.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Optional

# Ensure project root is on sys.path
REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from core.local_project import LocalProject
from pipeline.storyatom.adapter import (
    SubprocessStoryAtomEngine,
    run_stage1,
    run_stage3,
    run_stage4,
)
from pipeline.directing.story_context import extract_story_context

logger = logging.getLogger("morpheus.local_runner")


class LocalRunnerError(Exception):
    """Exception raised for errors in local pipeline execution."""
    pass


class LocalPipelineRunner:
    """Synchronous & async execution engine for local project directories."""

    def __init__(self, project_dir: Path | str, *, outline_model_override: dict[str, str] | None = None):
        self.project = LocalProject(project_dir)
        if not self.project.exists():
            raise LocalRunnerError(f"Target directory {project_dir} is not an initialized Morpheus project.")
        self.project_dir = self.project.root
        self.outline_model_override = dict(outline_model_override or {})

    def _prepare_local_execution(self) -> None:
        """Select local persistence without granting media spending authority."""
        os.environ["MORPHEUSWIRE_LOCAL_PIPELINE_EXECUTION"] = "1"
        os.environ["MORPHEUSWIRE_SERVICE_ROLE"] = "local"
        os.environ["MORPHEUSWIRE_REQUIRE_CLOUD_STORAGE"] = "0"

    def _require_local_media_authorization(self) -> None:
        # Local OAuth is account connectivity, not approval to spend. The
        # legacy handlers can fall back to paid APIs, so do not invoke them
        # before there is an explicit local request/budget/receipt contract.
        raise LocalRunnerError(
            "Local media submission is unavailable: Higgsfield account sign-in "
            "does not authorize paid generation. No provider job was submitted."
        )

    def run_stage_world(self, progress_callback: Optional[Callable[[str, int], None]] = None) -> Dict[str, Any]:
        """Execute Stage 1: World building, Cast Roster, Locations, Chrono, DLGX (Waves 0.5 - 3.5)."""
        self._prepare_local_execution()
        model_selection = None
        run_id = os.environ.get("MORPHEUS_LOCAL_RUN_ID") or str(uuid.uuid4())
        registry_database = Path(os.environ.get("MORPHEUS_LOCAL_WORKSPACE_DB") or (Path.home() / ".morpheuswire" / "local_workspace.sqlite3"))
        from core.local_workspace_registry import begin_outline_run, finish_outline_run
        project_id = self.project.get_manifest().id
        frozen = begin_outline_run(
            registry_database, self.project_dir, project_id, run_id,
            selection_override=self.outline_model_override or None,
        )
        model_selection = {
            "providerId": frozen["providerId"],
            "modelId": frozen["modelId"],
            "reasoningEffort": frozen["reasoningEffort"],
            "configRevision": frozen["configRevision"],
            "sandboxPolicy": frozen["sandboxPolicy"],
            "approvalPolicy": frozen["approvalPolicy"],
            "selectionSource": frozen["selectionSource"],
            "configuredSelection": frozen["configuredSelection"],
        }

        self.project.update_phase("world", "running", details={"run_id": run_id, "model_selection": model_selection})
        if progress_callback:
            progress_callback("Running Story Atom Stage 1 (World, Cast, Locations, Chrono)...", 10)

        engine = SubprocessStoryAtomEngine(model_selection=model_selection, run_id=run_id)
        try:
            result = run_stage1(self.project_dir, engine=engine)
        except BaseException as exc:
            state = "cancelled" if isinstance(exc, KeyboardInterrupt) else "failed"
            finish_outline_run(registry_database, run_id, state, str(exc))
            self.project.update_phase("world", state, error=str(exc))
            raise

        if not result.ok:
            err = result.stderr_tail or result.stdout_tail or "Stage 1 failed."
            state = "timed_out" if "STORYATOM_SUBPROCESS_TIMEOUT" in err else "failed"
            finish_outline_run(registry_database, run_id, state, err)
            self.project.update_phase("world", "failed", error=err)
            raise LocalRunnerError(f"Stage 1 failed: {err}")

        # Extract and cache Wave 3.5 Story Graph context for native directing
        try:
            story_ctx = extract_story_context(self.project_dir)
            self.project.update_phase("world", "completed", details={
                "run_id": run_id,
                "phases": list(result.phases),
                "events_count": len(story_ctx.events),
                "characters_count": len(story_ctx.cast),
                "locations_count": len(story_ctx.locations),
                "props_count": len(story_ctx.props),
                "completed_at": datetime.now(timezone.utc).isoformat(),
            })
            finish_outline_run(registry_database, run_id, "succeeded")
        except BaseException as exc:
            state = "cancelled" if isinstance(exc, KeyboardInterrupt) else "failed"
            self.project.update_phase("world", state, error=str(exc), details={"run_id": run_id})
            finish_outline_run(registry_database, run_id, state, str(exc))
            raise
        if progress_callback:
            progress_callback(f"World authoring completed ({len(story_ctx.events)} events, {len(story_ctx.cast)} characters cached).", 30)

        return {
            "ok": True,
            "stage": "world",
            "phases": list(result.phases),
            "events": len(story_ctx.events),
            "summary": self.project.get_summary(),
        }

    def _run_authoring_stage(self, stage: str, operation: Callable, prerequisite: str,
                             progress_callback: Optional[Callable[[str, int], None]]) -> Dict[str, Any]:
        self._prepare_local_execution()
        if self.project.get_manifest().phases.get(prerequisite, {}).get("status") != "completed":
            raise LocalRunnerError(f"Local {stage} authoring requires completed {prerequisite} authoring first.")
        from core.local_workspace_registry import get_global_model_config, SUPPORTED_OUTLINE_SELECTIONS
        database = Path(os.environ.get("MORPHEUS_LOCAL_WORKSPACE_DB") or (Path.home() / ".morpheuswire" / "local_workspace.sqlite3"))
        selection = get_global_model_config(database)
        if not selection:
            raise LocalRunnerError("Choose a local CLI model in Local Providers before authoring.")
        configured = {key: selection[key] for key in ("providerId", "modelId", "reasoningEffort")}
        if self.outline_model_override:
            override = self.outline_model_override
            if (override.get("providerId"), override.get("modelId"), override.get("reasoningEffort")) not in SUPPORTED_OUTLINE_SELECTIONS:
                raise LocalRunnerError("Unsupported local test provider/model/effort selection.")
            selection = {**selection, **override, "selectionSource": "ephemeral_test_override", "configuredSelection": configured}
        else:
            selection = {**selection, "selectionSource": "global_config", "configuredSelection": configured}
        run_id = os.environ.get("MORPHEUS_LOCAL_RUN_ID") or str(uuid.uuid4())
        engine = SubprocessStoryAtomEngine(model_selection=dict(selection), run_id=run_id)
        details = {"run_id": run_id, "model_selection": dict(selection)}
        self.project.update_phase(stage, "running", details=details)
        if progress_callback:
            progress_callback(f"Running local Story Atom {stage} authoring...", 10)
        try:
            result = operation(self.project_dir, engine=engine)
            if not result.ok:
                raise LocalRunnerError(result.stderr_tail or result.stdout_tail or f"{stage} authoring failed.")
            details["phases"] = list(result.phases)
            self.project.update_phase(stage, "completed", details=details)
        except BaseException as exc:
            self.project.update_phase(stage, "cancelled" if isinstance(exc, KeyboardInterrupt) else "failed",
                error=str(exc), details=details)
            raise
        if progress_callback:
            progress_callback(f"Local {stage} authoring saved by Story Atom.", 100)
        return {"ok": True, "stage": stage, **details, "summary": self.project.get_summary()}

    def run_stage_scenes(self, progress_callback: Optional[Callable[[str, int], None]] = None) -> Dict[str, Any]:
        return self._run_authoring_stage("scenes", run_stage3, "world", progress_callback)

    def run_stage_shots(self, progress_callback: Optional[Callable[[str, int], None]] = None) -> Dict[str, Any]:
        return self._run_authoring_stage("shots", run_stage4, "scenes", progress_callback)

    async def run_render_references(self, progress_callback: Optional[Callable[[str, int], None]] = None) -> Dict[str, Any]:
        """Refuse submission until local spending authority is explicit."""
        self._require_local_media_authorization()

    async def run_render_frames(
        self,
        progress_callback: Optional[Callable[[str, int], None]] = None,
        force: bool = False,
    ) -> Dict[str, Any]:
        """Refuse unapproved media generation without provider fallback."""
        self._require_local_media_authorization()

    async def run_render_video(
        self,
        progress_callback: Optional[Callable[[str, int], None]] = None,
        force: bool = False,
    ) -> Dict[str, Any]:
        """Refuse unapproved media generation without provider fallback."""
        self._require_local_media_authorization()

    def run_stitch_video(self, output_name: str = "final_film.mp4", progress_callback: Optional[Callable[[str, int], None]] = None) -> Dict[str, Any]:
        """Stitch all rendered clips in the project into a single deliverable MP4."""
        self._prepare_local_execution()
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
        """Refuse a combined run before any unapproved media side effect."""
        self._require_local_media_authorization()
