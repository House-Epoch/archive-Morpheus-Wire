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
import hashlib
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
)
from pipeline.directing.story_context import extract_story_context, load_story_context
from pipeline.local_media_state import LocalMediaLedger

logger = logging.getLogger("morpheus.local_runner")

# What the story is. Project settings (name, scope, style, aspect) can change
# without re-planning it.
STORY_KEYS = ("synopsis", "logline", "premise", "aesthetic", "themes", "cast", "locations", "props", "events")
# Renders attach these to cast, locations and props; they are not story.
RENDER_FIELDS = frozenset({"reference_image", "direction_variants", "tour_family"})


def story_digest(value: Any) -> str:
    """Digest of the authored story, ignoring settings and media renders attach to it."""
    def strip(item: Any) -> Any:
        if isinstance(item, dict):
            return {k: strip(v) for k, v in item.items() if k not in RENDER_FIELDS}
        if isinstance(item, list):
            return [strip(v) for v in item]
        return item
    story = {key: value.get(key) for key in STORY_KEYS} if isinstance(value, dict) else value
    raw = json.dumps(strip(story), sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


class LocalRunnerError(Exception):
    """Exception raised for errors in local pipeline execution."""
    pass


class LocalPipelineRunner:
    """Synchronous & async execution engine for local project directories."""

    def __init__(self, project_dir: Path | str, *, outline_model_override: dict[str, str] | None = None,
                 frame_director: Any | None = None, video_director: Any | None = None,
                 media_authorized: bool = False, reference_director: Any | None = None):
        self.project = LocalProject(project_dir)
        if not self.project.exists():
            raise LocalRunnerError(f"Target directory {project_dir} is not an initialized Morpheus project.")
        self.project_dir = self.project.root
        self.outline_model_override = dict(outline_model_override or {})
        self.media_authorized = bool(media_authorized)
        if media_authorized:
            os.environ["MORPHEUSWIRE_LOCAL_MEDIA_AUTHORIZED"] = "1"
        if frame_director is None and video_director is None and reference_director is None and media_authorized:
            from pipeline.media.higgsfield_local_directors import create_higgsfield_directors
            directors = create_higgsfield_directors(self.project_dir)
            reference_director = directors["references"]
            frame_director, video_director = directors["frame"], directors["video"]
        self.reference_director = reference_director
        self.frame_director = frame_director
        self.video_director = video_director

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

    def _persist_director_handoff(self) -> Dict[str, Any]:
        """Persist the read-only CHR handoff consumed by Morpheus directors.

        Story Atom owns the source graph through Wave 3.5. This file is a local
        receipt, not a second narrative authority: it records the exact context
        digest and chronology order supplied to downstream directors.
        """
        # Keep one immutable in-process context for the ordered Frame -> Video
        # sequence; the persisted digest remains the restart boundary.
        context = getattr(self, "_director_context", None)
        if context is None:
            context = load_story_context(self.project_dir)
            self._director_context = context
        if not context.events:
            raise LocalRunnerError("Story Atom outline/CHR handoff is empty; no Morpheus director run is authorized.")
        source_path = self.project_dir / "story_context.json"
        source_value = json.loads(source_path.read_text(encoding="utf-8")) if source_path.is_file() else context.to_dict()
        receipt = {
            "format": "morpheus.local_director_handoff/v1",
            "project_id": context.project_id,
            "source": "story_atom.wave_3_5_chr",
            "authority": "morpheus.directors_only",
            "context_path": "story_context.json",
            "context_sha256": story_digest(source_value),
            "chronology_ids": [str(event.get("cid") or "") for event in context.events],
            "chronology_sequences": [int(event.get("seq") or index) for index, event in enumerate(context.events, 1)],
            "frame_director": {"status": "ready", "provider": "unconfigured_local_media"},
            "video_director": {"status": "blocked_until_frames", "provider": "unconfigured_local_media"},
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        LocalMediaLedger(self.project_dir).bind_handoff(receipt["context_sha256"])
        self._handoff_context_sha256 = receipt["context_sha256"]
        target = self.project_dir / "morpheus_director_handoff.json"
        temporary = target.with_suffix(".tmp")
        temporary.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
        temporary.replace(target)
        return {"handoff_path": str(target), "handoff": receipt}

    def _verify_handoff_current(self) -> Dict[str, Any]:
        target = self.project_dir / "morpheus_director_handoff.json"
        if not target.is_file():
            raise LocalRunnerError("The story has not been handed to the directors yet; run scenes, then shots.")
        try:
            receipt = json.loads(target.read_text(encoding="utf-8"))
            source_path = self.project_dir / "story_context.json"
            current = story_digest(json.loads(source_path.read_text(encoding="utf-8")))
        except (OSError, ValueError) as exc:
            raise LocalRunnerError("CHR handoff receipt or context is unreadable; refusing downstream media dispatch.") from exc
        expected = getattr(self, "_handoff_context_sha256", current)
        if receipt.get("context_sha256") != expected or (not hasattr(self, "_handoff_context_sha256") and current != expected):
            raise LocalRunnerError("The story changed after scenes were planned; run scenes, then shots, again.")
        if receipt.get("source") != "story_atom.wave_3_5_chr":
            raise LocalRunnerError("CHR handoff has an invalid Story Atom source boundary.")
        return receipt

    def _persist_director_execution(self, stage: str, status: str, **details: Any) -> Dict[str, Any]:
        """Append a diagnosable local receipt for an ordered director dispatch."""
        target = self.project_dir / "morpheus_director_execution.json"
        current: Dict[str, Any] = {"format": "morpheus.local_director_execution/v1", "stages": {}}
        if target.is_file():
            try:
                loaded = json.loads(target.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    current.update(loaded)
            except (OSError, ValueError):
                pass
        current.setdefault("stages", {})[stage] = {
            "status": status,
            "updated_at": datetime.now(timezone.utc).isoformat(),
            **details,
        }
        temporary = target.with_suffix(".tmp")
        temporary.write_text(json.dumps(current, indent=2) + "\n", encoding="utf-8")
        temporary.replace(target)
        return current["stages"][stage]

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
        self._prepare_local_execution()
        if self.project.get_manifest().phases.get("world", {}).get("status") != "completed":
            raise LocalRunnerError("Morpheus scene handoff requires completed Story Atom outline/CHR authoring first.")
        details = self._persist_director_handoff()
        details.update({
            "bypassed": True,
            "reason": "Story Atom stops at Wave 3.5 CHR; Morpheus owns downstream scene/frame direction.",
            "completed_at": datetime.now(timezone.utc).isoformat(),
        })
        self.project.update_phase("scenes", "handoff_ready", details=details)
        if progress_callback:
            progress_callback("Story Atom CHR handed off to Morpheus directors; native scene waves skipped.", 50)
        return {"ok": True, "stage": "scenes", **details, "summary": self.project.get_summary()}

    def run_stage_shots(self, progress_callback: Optional[Callable[[str, int], None]] = None) -> Dict[str, Any]:
        self._prepare_local_execution()
        if self.project.get_manifest().phases.get("scenes", {}).get("status") != "handoff_ready":
            raise LocalRunnerError("Morpheus frame handoff requires the Story Atom CHR handoff checkpoint first.")
        details = {"handoff_path": str(self.project_dir / "morpheus_director_handoff.json"),
                   "handoff": self._verify_handoff_current()}
        details.update({
            "bypassed": True,
            "reason": "Morpheus Frame Director owns frame planning; Story Atom waves 6-8 are never run.",
            "completed_at": datetime.now(timezone.utc).isoformat(),
        })
        self.project.update_phase("shots", "handoff_ready", details=details)
        if progress_callback:
            progress_callback("Morpheus Frame Director checkpoint ready; Story Atom shot waves skipped.", 65)
        return {"ok": True, "stage": "shots", **details, "summary": self.project.get_summary()}

    async def run_render_references(self, progress_callback: Optional[Callable[[str, int], None]] = None) -> Dict[str, Any]:
        """Generate Story Atom references before Frame Director dispatch."""
        self._prepare_local_execution()
        if self.reference_director is None:
            self._require_local_media_authorization()
        if self.project.get_manifest().phases.get("world", {}).get("status") != "completed":
            raise LocalRunnerError("Reference generation requires completed Story Atom authoring.")
        result = await self.reference_director.run(progress_callback=progress_callback)
        self.project.update_phase("media", "references_completed", details={"references": result})
        return {"ok": True, "stage": "references", **result}

    async def run_render_frames(
        self,
        progress_callback: Optional[Callable[[str, int], None]] = None,
        force: bool = False,
        redo: Optional[set[str]] = None,
    ) -> Dict[str, Any]:
        """Run Morpheus Frame Director after CHR, or record a truthful block."""
        self._prepare_local_execution()
        if self.project.get_manifest().phases.get("shots", {}).get("status") != "handoff_ready":
            raise LocalRunnerError("Frame Director requires the Morpheus CHR handoff checkpoint first.")
        self._verify_handoff_current()
        handoff = {"handoff_path": str(self.project_dir / "morpheus_director_handoff.json"),
                   "handoff": self._verify_handoff_current()}
        if self.frame_director is None:
            receipt = self._persist_director_execution(
                "frame_director", "blocked",
                reason="No local non-paid frame provider is configured; no provider job was submitted.",
                handoff_path=handoff["handoff_path"],
            )
            self.project.update_phase("media", "blocked", details={"frame_director": receipt})
            raise LocalRunnerError("Frame Director unavailable: no local non-paid media provider is configured. No provider job was submitted.")
        frame_operation = "generate_cinematic_frame"
        frame_reason = "CHR is complete; generate the first cinematic still from Story Context and authored dialogue before video."
        report = await self.frame_director.run(
            progress_callback=progress_callback, force=force, redo=redo,
            operation=frame_operation, tool_call_reason=frame_reason,
        )
        result = report.to_dict() if hasattr(report, "to_dict") else dict(report)
        receipt = self._persist_director_execution(
            "frame_director", "completed", handoff_path=handoff["handoff_path"], result=result,
            operation=frame_operation,
            tool_call_reason=frame_reason,
        )
        self.project.update_phase("media", "frames_completed", details={"frame_director": receipt})
        return {"ok": True, "stage": "frames", "director": "frame", "receipt": receipt}

    async def run_render_video(
        self,
        progress_callback: Optional[Callable[[str, int], None]] = None,
        force: bool = False,
        redo: Optional[set[str]] = None,
    ) -> Dict[str, Any]:
        """Run Morpheus Video Director after accepted Frame Director output."""
        self._prepare_local_execution()
        self._verify_handoff_current()
        execution_path = self.project_dir / "morpheus_director_execution.json"
        if not execution_path.is_file():
            raise LocalRunnerError("Video Director requires a completed Frame Director dispatch first.")
        try:
            execution = json.loads(execution_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise LocalRunnerError("Video Director receipt is unreadable; refusing an unordered dispatch.") from exc
        frame_receipt = (execution.get("stages") or {}).get("frame_director") or {}
        if frame_receipt.get("status") != "completed":
            raise LocalRunnerError("Video Director requires completed Frame Director output; no provider job was submitted.")
        handoff = {"handoff_path": str(self.project_dir / "morpheus_director_handoff.json"),
                   "handoff": self._verify_handoff_current()}
        if self.video_director is None:
            receipt = self._persist_director_execution(
                "video_director", "blocked",
                reason="No local non-paid video provider is configured; no provider job was submitted.",
                handoff_path=handoff["handoff_path"], prior_stage="frame_director",
            )
            self.project.update_phase("media", "blocked", details={"video_director": receipt})
            raise LocalRunnerError("Video Director unavailable: no local non-paid media provider is configured. No provider job was submitted.")
        video_operation = "generate_dialogue_video"
        video_reason = "Frame Director completed a durable still; use it as the grounded start image for the Video Director."
        report = await self.video_director.run(
            progress_callback=progress_callback, force=force, redo=redo,
            operation=video_operation, tool_call_reason=video_reason,
        )
        result = report.to_dict() if hasattr(report, "to_dict") else dict(report)
        receipt = self._persist_director_execution(
            "video_director", "completed", handoff_path=handoff["handoff_path"], prior_stage="frame_director", result=result,
            operation=video_operation,
            tool_call_reason=video_reason,
        )
        self.project.update_phase("media", "video_completed", details={"video_director": receipt})
        return {"ok": True, "stage": "video", "director": "video", "receipt": receipt}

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

        concat_list.unlink(missing_ok=True)

        # Lay the project's audio tracks under the cut: the song (A1) and the
        # voiceover (VO), with the music ducking under the voice.
        from pipeline.media.audio_tracks import list_audio_tracks, mix_tracks_under_video

        tracks = list_audio_tracks(self.project_dir)
        if tracks:
            if progress_callback:
                progress_callback("Mixing " + " + ".join(t["track"] for t in tracks) + " under the cut...", 80)
            mixed = out_path.with_name(out_path.stem + ".mixed.mp4")
            mix_tracks_under_video(out_path, tracks, self.project_dir, mixed)
            mixed.replace(out_path)

        result = {
            "ok": True,
            "clips_count": len(clip_files),
            "output_path": str(out_path),
            "size_bytes": out_path.stat().st_size,
            "audio_tracks": [t["track"] for t in tracks],
        }
        self.project.update_phase("export", "completed", details=result)
        if progress_callback:
            progress_callback(f"Stitched {len(clip_files)} clips to {out_path.name}", 100)
        return result

    def run_voiceover(self, progress_callback: Optional[Callable[[str, int], None]] = None) -> Dict[str, Any]:
        """Render the approved voiceover script (ElevenLabs via Higgsfield) onto the VO track."""
        from pipeline.media.voiceover import generate_voiceover

        if progress_callback:
            progress_callback("Recording the voiceover...", 20)
        result = generate_voiceover(self.project_dir, authorized=self.media_authorized)
        if progress_callback:
            progress_callback(f"Voiceover ready ({result['track']['duration_sec']:.1f}s)", 100)
        return {"ok": True, "track": result["track"], "model": result["model"], "quoted_credits": result["quoted_credits"]}

    async def run_full_pipeline(self, progress_callback: Optional[Callable[[str, int], None]] = None) -> Dict[str, Any]:
        """Run the ordered local Story Atom -> references -> directors sequence."""
        if self.reference_director is None or self.frame_director is None or self.video_director is None:
            self._require_local_media_authorization()
        if self.project.get_manifest().phases.get("world", {}).get("status") != "completed":
            self.run_stage_world(progress_callback)
        self.run_stage_scenes(progress_callback)
        self.run_stage_shots(progress_callback)
        references = await self.run_render_references(progress_callback)
        frames = await self.run_render_frames(progress_callback)
        video = await self.run_render_video(progress_callback)
        return {"ok": True, "stage": "all", "references": references, "frames": frames, "video": video}
