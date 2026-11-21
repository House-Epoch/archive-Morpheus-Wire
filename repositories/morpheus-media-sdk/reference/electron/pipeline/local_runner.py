"""Local Pipeline Runner for Morpheus Wire.

Executes Story Atom through installed provider CLIs, preserving project data
in local SQLite and files. Provider inference uses the CLI's account connection.
Media submission requires separate authority.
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
                 media_authorized: bool = False):
        self.project = LocalProject(project_dir)
        if not self.project.exists():
            raise LocalRunnerError(f"Target directory {project_dir} is not an initialized Morpheus project.")
        self.project_dir = self.project.root
        self.outline_model_override = dict(outline_model_override or {})
        self.media_authorized = bool(media_authorized)

    def _prepare_local_execution(self) -> None:
        """Select local persistence; open the media gate only for a stage the creator approved."""
        os.environ["MORPHEUSWIRE_LOCAL_PIPELINE_EXECUTION"] = "1"
        if self.media_authorized:
            # Approval arrives as --authorize-media for this one stage process; the adapter checks it.
            os.environ["MORPHEUSWIRE_LOCAL_MEDIA_AUTHORIZED"] = "1"

    def _require_local_media_authorization(self) -> None:
        # Signing in to Higgsfield is account connectivity, not approval to
        # spend: every paid stage needs the creator's explicit go-ahead.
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
            "frame_director": {"status": "ready", "provider": "higgsfield_cli"},
            "video_director": {"status": "blocked_until_frames", "provider": "higgsfield_cli"},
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

    def run_stage_story(self, progress_callback: Optional[Callable[[str, int], None]] = None) -> Dict[str, Any]:
        """The story_atom skill: Story Atom authors the whole graph from the form and the source, then the
        chronology becomes the directors' handoff. One launch, no per-wave steps."""
        world = self.run_stage_world(progress_callback)
        scenes = self.run_stage_scenes(progress_callback)
        shots = self.run_stage_shots(progress_callback)
        return {"ok": True, "stage": "story", "world": world, "scenes": scenes, "shots": shots}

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

    async def run_moodboard(self, progress_callback: Optional[Callable[[str, int], None]] = None,
                            redo: Optional[set[str]] = None) -> Dict[str, Any]:
        """The media-style moodboard skill: a stamped STYLE REFERENCE grid every later render borrows from."""
        self._prepare_local_execution()
        if not self.media_authorized:
            self._require_local_media_authorization()
        import asyncio as _asyncio
        from pipeline.directing.story_text import project_look
        from pipeline.media.higgsfield_cli_adapter import HiggsfieldCLIAdapter
        from pipeline.media.moodboard import render_moodboard

        manifest = self.project.get_manifest()
        context = (manifest.meta or {}).get("conversation_context") or {}
        result = await _asyncio.to_thread(
            render_moodboard, self.project_dir, HiggsfieldCLIAdapter(), style=manifest.media_style or "live_clear",
            look=project_look(self.project_dir), premise=str(context.get("premise") or manifest.name),
            notes=str(context.get("notes") or ""),
            redo=bool(redo), progress=progress_callback)
        return {"ok": True, "stage": "moodboard", **result}

    async def run_cover(self, progress_callback: Optional[Callable[[str, int], None]] = None) -> Dict[str, Any]:
        """The cover-art skill: one 2:3 cover from the pending request (the Cover art tab or a cover card)."""
        self._prepare_local_execution()
        if not self.media_authorized:
            self._require_local_media_authorization()
        import asyncio as _asyncio
        from pipeline.media import cover_art
        from pipeline.media.higgsfield_cli_adapter import HiggsfieldCLIAdapter

        request = cover_art.pending_request(self.project_dir)
        result = await _asyncio.to_thread(cover_art.render_cover, self.project_dir, HiggsfieldCLIAdapter(),
                                          prompt=request["prompt"], use_ingredients=request["use_ingredients"],
                                          source=request["source"], progress=progress_callback)
        cover_art.clear_request(self.project_dir)
        logger.info("Cover art rendered for %s: %s", self.project_dir.name, result)
        return {"ok": True, "stage": "cover", **result}

    def _ensure_cover(self, adapter: Any, context: Any = None,
                      progress_callback: Optional[Callable[[str, int], None]] = None) -> Dict[str, Any]:
        """Cover art comes before a project's first boards or clips: made from its plates, never over one it has."""
        from pipeline.media.cover_art import ensure_cover

        # The stage's own progress follows; the cover keeps to its first few percent.
        progress = (lambda message, percent: progress_callback(message, min(5, percent // 20))) if progress_callback else None
        cover = ensure_cover(self.project_dir, adapter, context=context, progress=progress)
        logger.info("Cover art before media for %s: %s", self.project_dir.name, cover)
        return cover

    async def run_render_references(self, progress_callback: Optional[Callable[[str, int], None]] = None,
                                    redo: Optional[set[str]] = None) -> Dict[str, Any]:
        """The generate-references skill: every missing plate, deterministically (pipeline/media/reference_plates.py)."""
        self._prepare_local_execution()
        if not self.media_authorized:
            self._require_local_media_authorization()
        if self.project.get_manifest().phases.get("world", {}).get("status") != "completed":
            raise LocalRunnerError("Reference generation requires completed Story Atom authoring.")
        import asyncio as _asyncio
        from pipeline.directing.story_context import save_story_context
        from pipeline.media.higgsfield_cli_adapter import HiggsfieldCLIAdapter
        from pipeline.media.reference_plates import plate, render_plates

        context = load_story_context(self.project_dir, refresh=True)
        result = await _asyncio.to_thread(render_plates, self.project_dir, context, HiggsfieldCLIAdapter(),
                                          redo=redo or (), progress=progress_callback)
        # Point the story context at each entity's first image for every downstream reader.
        for kind, items in (("cast", context.cast), ("props", context.props), ("locations", context.locations)):
            for cid, info in items.items():
                if plate(self.project_dir, kind, cid).is_file():
                    info["reference_image"] = plate(self.project_dir, kind, cid).relative_to(self.project_dir).as_posix()
        save_story_context(self.project_dir, context)
        from pipeline.context_primer import ensure_reference_catalog_pdf
        ensure_reference_catalog_pdf(self.project_dir)
        status = "references_partial" if result["failed"] else "references_completed"
        self.project.update_phase("media", status, details={"references": result})
        if result["failed"]:
            raise LocalRunnerError("Reference coverage is incomplete: " + result["failed"][0]["error"])
        return {"ok": True, "stage": "references", **result}

    async def run_render_frames(self, progress_callback: Optional[Callable[[str, int], None]] = None,
                                force: bool = False, redo: Optional[set[str]] = None) -> Dict[str, Any]:
        """The storyboard skill: one Director Board per contained clip, its six frames cut out as cells."""
        return await self._run_boards_stage("frames", "render_boards", progress_callback, redo)

    async def run_render_video(self, progress_callback: Optional[Callable[[str, int], None]] = None,
                               force: bool = False, redo: Optional[set[str]] = None) -> Dict[str, Any]:
        """The video skill: one Seedance clip per Director Board, led by the board."""
        return await self._run_boards_stage("video", "render_clips", progress_callback, redo)

    async def _run_boards_stage(self, stage: str, operation: str, progress_callback: Optional[Callable[[str, int], None]],
                                redo: Optional[set[str]]) -> Dict[str, Any]:
        self._prepare_local_execution()
        if not self.media_authorized:
            self._require_local_media_authorization()
        if self.project.get_manifest().phases.get("shots", {}).get("status") != "handoff_ready":
            raise LocalRunnerError("Director Boards need the story's shot checkpoint first.")
        handoff_path = str(self.project_dir / "morpheus_director_handoff.json")
        self._verify_handoff_current()
        import asyncio as _asyncio
        from pipeline.directing import director_boards
        from pipeline.media.higgsfield_cli_adapter import HiggsfieldCLIAdapter

        context = load_story_context(self.project_dir)
        adapter = HiggsfieldCLIAdapter()
        cover = await _asyncio.to_thread(self._ensure_cover, adapter, context, progress_callback)
        result = await _asyncio.to_thread(getattr(director_boards, operation), self.project_dir, context,
                                          adapter, redo=redo or (), progress=progress_callback)
        result["cover"] = cover
        if stage == "frames":
            from pipeline.context_primer import ensure_storyboard_pdf
            ensure_storyboard_pdf(self.project_dir)
        director = "frame_director" if stage == "frames" else "video_director"
        status = "partial" if result["failed"] else "completed"
        receipt = self._persist_director_execution(director, status, handoff_path=handoff_path, result=result,
                                                   operation=operation)
        self.project.update_phase("media", f"{stage}_{status}", details={director: receipt})
        if result["failed"]:
            raise LocalRunnerError(f"{stage.capitalize()} coverage is incomplete: " + result["failed"][0]["error"])
        return {"ok": True, "stage": stage, **result}

    def run_stitch_video(self, output_name: str = "final_film.mp4", progress_callback: Optional[Callable[[str, int], None]] = None) -> Dict[str, Any]:
        """Stitch all rendered clips in the project into a single deliverable MP4."""
        self._prepare_local_execution()
        if progress_callback:
            progress_callback("Locating rendered clips for stitching...", 10)

        self._verify_handoff_current()
        from pipeline.directing.director_boards import current_clips
        try:
            clip_files = current_clips(self.project_dir, load_story_context(self.project_dir))
        except ValueError as exc:
            raise LocalRunnerError(str(exc)) from exc

        export_dir = self.project_dir / "export"
        export_dir.mkdir(parents=True, exist_ok=True)
        out_path = export_dir / output_name

        if progress_callback:
            progress_callback(f"Concatenating {len(clip_files)} clips via ffmpeg...", 50)

        # Each clip keeps its native sound unless the edit mutes it; a muted or soundless clip joins with silence.
        from pipeline.media.clip_audio import edit_ready, muted_clips

        muted = set(muted_clips(self.project_dir))
        work = export_dir / ".edit"
        clip_files = [edit_ready(cf, work, mute=cf.stem in muted) for cf in clip_files]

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
        import shutil

        shutil.rmtree(work, ignore_errors=True)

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
            "muted_clips": sorted(muted),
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

    def run_clip_edit(self, progress_callback: Optional[Callable[[str, int], None]] = None) -> Dict[str, Any]:
        """Execute an approved surgical video clip edit (trim -> Seedance 2.5 -> splice)."""
        self._prepare_local_execution()
        if not self.media_authorized:
            self._require_local_media_authorization()
        from pipeline.media.clip_edit import edit_node_clip, load_pending_clip_edit
        from pipeline.media.higgsfield_cli_adapter import HiggsfieldCLIAdapter

        spec = load_pending_clip_edit(self.project_dir)
        cover = self._ensure_cover(HiggsfieldCLIAdapter(), progress_callback=progress_callback)
        if progress_callback:
            progress_callback(
                f"Cutting segment [{spec['start_sec']:.1f}s-{spec['end_sec']:.1f}s] and sending to {spec.get('model') or 'seedance_2_5'}...",
                30,
            )
        video_path = Path(spec["video_path"])
        if not video_path.is_absolute():
            video_path = (self.project_dir / video_path).resolve()
        output_path = Path(spec["output_path"]) if spec.get("output_path") else video_path
        if not output_path.is_absolute():
            output_path = (self.project_dir / output_path).resolve()
        report = edit_node_clip(
            video_path,
            spec["edit_instruction"],
            edit_start_sec=float(spec["start_sec"]),
            edit_end_sec=float(spec["end_sec"]),
            output_path=output_path,
            reference_images=spec.get("reference_images") or [],
            project_dir=self.project_dir,
            model=str(spec.get("model") or "seedance_2_5"),
            dry_run=False,
        )
        if progress_callback:
            progress_callback(
                f"Surgical clip edit spliced ({report['touched_seconds']}s touched, {report['saved_seconds']}s saved).",
                100,
            )
        return {"ok": True, "stage": "clip_edit", **report, "cover": cover}

    async def run_full_pipeline(self, progress_callback: Optional[Callable[[str, int], None]] = None) -> Dict[str, Any]:
        """Run the ordered sequence: story, moodboard, references, Director Boards, clips."""
        if not self.media_authorized:
            self._require_local_media_authorization()
        if self.project.get_manifest().phases.get("world", {}).get("status") != "completed":
            self.run_stage_world(progress_callback)
        self.run_stage_scenes(progress_callback)
        self.run_stage_shots(progress_callback)
        moodboard = await self.run_moodboard(progress_callback)
        references = await self.run_render_references(progress_callback)
        frames = await self.run_render_frames(progress_callback)
        video = await self.run_render_video(progress_callback)
        return {"ok": True, "stage": "all", "moodboard": moodboard, "references": references, "frames": frames, "video": video}
