"""Morpheus chat-agent bindings for the Media-Tools surface.

Surfaces every media-tool operation, skill, and read primitive as a
function-calling tool the chat agent can invoke via natural language.
Read tools are pure synchronous calls into the persistence-backed
context layer. Mutating tools wrap the async skill / operation
entrypoints with ``_run_sync`` — plain ``asyncio.run`` when no loop is
running (the normal case: agent runs execute on worker threads), and a
dedicated thread's loop when a caller invokes a tool from an event-loop
thread (the pre-2026-07 chat handler did exactly that, and bare
``asyncio.run`` turned every edit into a TOOL_ERROR).

Surface, in the same grouping the spec defines:

Read (context-query layer):
    read_timeline_state      → ordered frame list + per-slot media refs
    read_creative_brief      → project's creative brief snapshot
    read_frame_media         → per-frame head image metadata
    list_frame_revisions     → 0..3 prior versions of a frame (size + path)

Mutate (skills):
    edit_frame               → single-frame edit + commit
    regenerate_frame         → re-render from stored prompt + commit
    extend_clip              → extend a video clip + commit
    revert_frame             → swap head ↔ rev_0
    restore_frame_revision   → rotate any rev_N into the head slot
    transition_clips         → seedance AI transition (standalone preview)
    add_frame                → generate candidate + manifest splice

Operation:
    run_mass_edit            → dispatch the chunked operation; returns
                               MassEditResult inline (the agent waits)

The chat agent owns the framing — these tools just do the mechanical
work. No LLM reasoning lives inside any tool body.
"""

from __future__ import annotations

import asyncio
import logging
import os
import threading
from pathlib import Path
from typing import Any, Callable

import httpx

from pipeline.agent.operations.edit_ledger import append_ledger_entry, find_entry_by_key


logger = logging.getLogger("pipeline.llm.media_tools_agent")


def _run_sync(coro: Any) -> Any:
    """Run an async tool body to completion from sync code, loop or no loop.

    Same defensive shape as xai_client's _sync_breaker_guard: when the caller
    is already on an event-loop thread, asyncio.run() raises — run the
    coroutine on a private thread's fresh loop instead so the tool still
    executes rather than surfacing a RuntimeError as a TOOL_ERROR.
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    outcome: dict[str, Any] = {}

    def _target() -> None:
        try:
            outcome["value"] = asyncio.run(coro)
        except BaseException as exc:  # noqa: BLE001 - re-raised on the caller thread
            outcome["error"] = exc

    worker = threading.Thread(target=_target, name="media-tools-run-sync", daemon=True)
    worker.start()
    worker.join()
    if "error" in outcome:
        raise outcome["error"]
    return outcome.get("value")


# Mutating media tools that accept an optional idempotency_key: passing the same
# key on a retry returns the prior recorded result instead of re-running the work.
_IDEMPOTENT_MEDIA_TOOLS = frozenset({
    "edit_frame", "regenerate_frame", "extend_clip", "transition_clips",
    "add_frame", "run_mass_edit", "transform_media",
})


def build_media_tools_agent_tools() -> list[dict[str, Any]]:
    """OpenAI-style tool specs for the chat agent's function-calling surface."""
    tools: list[dict[str, Any]] = [
        {
            "type": "function",
            "name": "read_timeline_state",
            "description": "Return the project's timeline as an ordered list of frames with per-slot media references. Use this to ground reasoning before suggesting any frame-level edit.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
        {
            "type": "function",
            "name": "read_creative_brief",
            "description": "Return the project's creative brief (title, logline, synopsis, tone, genre, source documents).",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
        {
            "type": "function",
            "name": "read_frame_media",
            "description": "Return head-image metadata for a single frame: rel_path, local_abs_path, local_exists, storage_object_path, checksum_sha256. Use to confirm a frame's media is local before triggering an edit.",
            "parameters": {
                "type": "object",
                "properties": {"frame_id": {"type": "string"}},
                "required": ["frame_id"],
            },
        },
        {
            "type": "function",
            "name": "list_frame_revisions",
            "description": "Return the ≤3 retained prior revisions of a frame as {index, rel_path, size_bytes}. Use to decide whether revert/restore is available.",
            "parameters": {
                "type": "object",
                "properties": {"frame_id": {"type": "string"}},
                "required": ["frame_id"],
            },
        },
        {
            "type": "function",
            "name": "edit_frame",
            "description": "Apply a user-style edit prompt to a frame's head image. The prior bytes are archived to the 3-deep revision stack and the new render becomes the new head. Returns the new artifact + commit_id. Pass reference_paths (project-relative image paths, e.g. a cast composite or location reference) when the edit must match an updated asset reference — the edit model receives them as additional image inputs.",
            "parameters": {
                "type": "object",
                "properties": {
                    "frame_id": {"type": "string"},
                    "user_prompt": {"type": "string", "minLength": 1},
                    "reference_paths": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Project-relative reference image paths appended to the edit model's image inputs.",
                    },
                },
                "required": ["frame_id", "user_prompt"],
            },
        },
        {
            "type": "function",
            "name": "regenerate_frame",
            "description": "Re-render a frame from its stored prompt (clean re-roll). Optional override prompt + seed. Same commit semantics as edit_frame.",
            "parameters": {
                "type": "object",
                "properties": {
                    "frame_id": {"type": "string"},
                    "prompt": {"type": "string"},
                    "reuse_seed": {"type": "boolean"},
                    "seed": {"type": "integer"},
                },
                "required": ["frame_id"],
            },
        },
        {
            "type": "function",
            "name": "extend_clip",
            "description": "Extend a video clip by N seconds (1..15) via /internal/extend-video. Optional motion / mood prompt biases the continuation.",
            "parameters": {
                "type": "object",
                "properties": {
                    "frame_id": {"type": "string"},
                    "extend_seconds": {"type": "number", "minimum": 0.5, "maximum": 15},
                    "prompt": {"type": "string"},
                },
                "required": ["frame_id", "extend_seconds"],
            },
        },
        {
            "type": "function",
            "name": "revert_frame",
            "description": "One-step undo. Swaps the current head with rev_0. Calling twice returns to the original state.",
            "parameters": {
                "type": "object",
                "properties": {"frame_id": {"type": "string"}},
                "required": ["frame_id"],
            },
        },
        {
            "type": "function",
            "name": "restore_frame_revision",
            "description": "Rotate a specific revision (index 0..2) back into the head slot. The displaced head moves to rev_0; intermediate revisions shift down.",
            "parameters": {
                "type": "object",
                "properties": {
                    "frame_id": {"type": "string"},
                    "index": {"type": "integer", "minimum": 0, "maximum": 2},
                },
                "required": ["frame_id", "index"],
            },
        },
        {
            "type": "function",
            "name": "transition_clips",
            "description": "Generate an AI transition between two adjacent video clips via Replicate bytedance/seedance-2.0-fast. Uses the last frame of the left clip and first frame of the right clip as anchors plus a baked-in organic-flow prompt. Returns the path of the new transition preview clip (timeline integration is manual).",
            "parameters": {
                "type": "object",
                "properties": {
                    "left_frame_id": {"type": "string"},
                    "right_frame_id": {"type": "string"},
                    "duration_seconds": {
                        "type": "number",
                        "description": "-1 lets the model choose; otherwise 2..10",
                    },
                    "user_prompt": {"type": "string", "description": "Optional additional direction"},
                },
                "required": ["left_frame_id", "right_frame_id"],
            },
        },
        {
            "type": "function",
            "name": "add_frame",
            "description": "Generate a new candidate image from a prompt and splice it into project_manifest.json between the chosen anchors. Bumps subsequent sequenceIndex and inherits scene/cast/location from the neighbor.",
            "parameters": {
                "type": "object",
                "properties": {
                    "prompt": {"type": "string", "minLength": 1},
                    "after_frame_id": {"type": "string"},
                    "before_frame_id": {"type": "string"},
                    "size": {"type": "string"},
                },
                "required": ["prompt"],
            },
        },
        {
            "type": "function",
            "name": "run_mass_edit",
            "description": "Dispatch the chunked mass_edit operation: vision-evaluator pass across ≤8-frame chunks, per-frame edit_media fan-out, per-chunk atomic manifest commit. Runs inline and returns the full MassEditResult when complete. Use for sweeping a project for visual consistency.",
            "parameters": {
                "type": "object",
                "properties": {
                    "frame_ids": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Scope. Omit to apply to all timeline frames.",
                    },
                    "chunk_size": {"type": "integer", "minimum": 1, "maximum": 8},
                },
                "required": [],
            },
        },
        {
            "type": "function",
            "name": "transform_media",
            "description": (
                "Server-side ffmpeg transform on a frame's head media. Pick kind: "
                "aspect_ratio (pad/crop/stretch to a target ratio like '9:16'), "
                "video_codec (h264/h265/vp9/prores re-encode), "
                "image_format (png/jpg/webp re-encode at quality), "
                "thumbnail (extract a still from a video at a timestamp), "
                "strip_audio (remove the audio track from a video), "
                "extract_audio (pull the audio track to mp3/wav/aac/opus). "
                "Always additive: writes a new versioned sibling next to the source."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "frame_id": {"type": "string"},
                    "media_kind": {"type": "string", "enum": ["image", "video"]},
                    "kind": {
                        "type": "string",
                        "enum": [
                            "aspect_ratio", "video_codec", "image_format",
                            "thumbnail", "strip_audio", "extract_audio",
                        ],
                    },
                    "target_aspect": {"type": "string", "description": "e.g. '16:9', '9:16', '1:1'"},
                    "aspect_mode": {"type": "string", "enum": ["pad", "crop", "stretch"]},
                    "target_video_codec": {
                        "type": "string",
                        "enum": ["h264", "h265", "vp9", "prores"],
                    },
                    "target_image_format": {
                        "type": "string",
                        "enum": ["png", "jpg", "jpeg", "webp"],
                    },
                    "target_audio_codec": {
                        "type": "string",
                        "enum": ["aac", "mp3", "wav", "opus"],
                    },
                    "image_quality": {"type": "integer", "minimum": 1, "maximum": 100},
                    "thumbnail_at_seconds": {"type": "number", "minimum": 0},
                    "thumbnail_width": {"type": "integer", "minimum": 1, "maximum": 4096},
                    "keep_audio": {"type": "boolean"},
                },
                "required": ["frame_id", "kind"],
            },
        },
    ]
    # Expose the optional idempotency_key on every mutating media tool so a
    # retried call can be made safe without re-running the work.
    for tool in tools:
        if tool.get("name") in _IDEMPOTENT_MEDIA_TOOLS:
            tool["parameters"]["properties"]["idempotency_key"] = {
                "type": "string",
                "description": "Optional. Reuse the same key on a retry to return the prior result.",
            }
    return tools


def _owner_user_id_from(project_root: Path) -> str:
    # PROJECTS_ROOT / {owner_user_id} / {project_id}
    try:
        return project_root.resolve().parent.name
    except Exception:
        return ""


def make_media_tools_agent_handlers(*, project_root: Path) -> dict[str, Callable[..., Any]]:
    """Sync handlers the executor's tool_map merges in.

    Each handler accepts **kwargs (matching the project_tools.py
    convention), runs the underlying async skill / operation via
    ``asyncio.run``, and returns a JSON-serializable dict.
    """

    # Local imports keep optional deps out of the project_tools.py
    # critical path until an agent actually invokes a media tool.
    from pipeline.agent.context.read_creative_brief import read_creative_brief
    from pipeline.agent.context.read_media_metadata import read_media_metadata
    from pipeline.agent.context.read_timeline_state import read_timeline_state
    from pipeline.agent.operations.mass_edit.commit import (
        EditPair, commit_chunk_edits,
    )
    from pipeline.agent.operations.mass_edit.operation import run_mass_edit
    from pipeline.agent.operations.mass_edit.schema import (
        FrameScope, MassEditInput,
    )
    from pipeline.agent.operations.media_tools.revisions import (
        restore_revision_at_index,
        revision_paths,
        sync_media_commit_to_cloud,
    )
    from pipeline.agent.operations.media_tools.sidecar import (
        resolve_sidecar_url,
    )
    from pipeline.agent.skills.media_tools._schema import MediaRef
    from pipeline.agent.skills.media_tools.add_frame import (
        AddFrameInput, run_add_frame,
    )
    from pipeline.agent.skills.media_tools.edit_media import (
        EditMediaInput, run_edit_media,
    )
    from pipeline.agent.skills.media_tools.extend_clip import (
        ExtendClipInput, run_extend_clip,
    )
    from pipeline.agent.skills.media_tools.regenerate_media import (
        RegenerateMediaInput, run_regenerate_media,
    )
    from pipeline.agent.skills.media_tools.revert_media import (
        RevertMediaInput, run_revert_media,
    )
    from pipeline.agent.skills.media_tools.transform_media import (
        TransformMediaInput, run_transform_media,
    )
    from pipeline.agent.skills.media_tools.transition_clips import (
        TransitionClipsInput, run_transition_clips,
    )
    from media.paths import frame_image_path, frame_video_path
    from pipeline.llm.xai_client import XAIClient

    project_dir = project_root.resolve()
    project_id = project_dir.name
    owner_user_id = _owner_user_id_from(project_dir)

    def _media_ref_for_frame(frame_id: str, kind: str = "image") -> MediaRef:
        rel = frame_image_path(frame_id) if kind == "image" else frame_video_path(frame_id)
        return MediaRef(
            project_id=project_id,
            media_id=f"frame:{frame_id}",
            kind=kind,
            rel_path=rel,
        )

    def _sidecar_url() -> str:
        # The chat agent runs in the per-project sidecar's own process,
        # so SW_SERVER_URL already points at the local sidecar. Use it
        # if set. Fall back to the gateway's runtime resolver (only
        # available in gateway context).
        env_url = os.environ.get("SW_SERVER_URL")
        if env_url:
            return env_url.rstrip("/")
        return _run_sync(resolve_sidecar_url(project_id, project_dir))

    # ---- Read tools (pure sync where possible) ----

    def _read_timeline() -> dict[str, Any]:
        return read_timeline_state(project_id, project_dir).body

    def _read_brief() -> dict[str, Any]:
        return read_creative_brief(project_id, project_dir).body

    def _read_frame_media(*, frame_id: str) -> dict[str, Any]:
        snap = _run_sync(read_media_metadata(project_id, project_dir, frame_id))
        return snap.body

    def _list_frame_revisions(*, frame_id: str) -> dict[str, Any]:
        head_rel = frame_image_path(frame_id)
        revs = revision_paths(project_dir, head_rel)
        return {
            "frame_id": frame_id,
            "revisions": [
                {
                    "index": i,
                    "rel_path": str(p.relative_to(project_dir)),
                    "size_bytes": p.stat().st_size if p.exists() else 0,
                }
                for i, p in enumerate(revs)
            ],
        }

    # ---- Mutating skills (async-wrapped) ----

    def _edit_frame(
        *, frame_id: str, user_prompt: str, reference_paths: list[str] | None = None,
    ) -> dict[str, Any]:
        head_rel = frame_image_path(frame_id)
        reference_refs = [
            MediaRef(
                project_id=project_id,
                media_id=f"ref:{Path(str(rel)).stem}",
                kind="image",
                rel_path=str(rel),
            )
            for rel in (reference_paths or [])
            if str(rel or "").strip()
        ]
        async def go() -> dict[str, Any]:
            env_url = os.environ.get("SW_SERVER_URL")
            sidecar_url = env_url.rstrip("/") if env_url else await resolve_sidecar_url(project_id, project_dir)
            async with httpx.AsyncClient(timeout=300.0) as http:
                result = await run_edit_media(
                    inp=EditMediaInput(
                        media_ref=_media_ref_for_frame(frame_id),
                        user_prompt=user_prompt,
                        reference_media_refs=reference_refs,
                    ),
                    project_dir=project_dir,
                    sidecar_url=sidecar_url,
                    http_client=http,
                )
            outcome = commit_chunk_edits(
                project_dir,
                [EditPair(head_rel_path=head_rel, new_artifact_rel_path=result.output_rel_path)],
            )
            if not outcome.failed_pairs:
                await sync_media_commit_to_cloud(project_dir, outcome.committed_pairs)
            return {
                "frame_id": frame_id,
                "head_rel_path": head_rel,
                "artifact_id": result.artifact_id,
                "prediction_id": result.prediction_id,
                "model": result.model,
                "manifest_commit_id": outcome.commit_id,
                "committed": not outcome.failed_pairs,
                "failure": outcome.failed_pairs[0][1] if outcome.failed_pairs else None,
            }
        return _run_sync(go())

    def _regenerate_frame(
        *, frame_id: str, prompt: str | None = None,
        reuse_seed: bool = False, seed: int | None = None,
    ) -> dict[str, Any]:
        head_rel = frame_image_path(frame_id)
        async def go() -> dict[str, Any]:
            effective_prompt = prompt
            if not effective_prompt:
                snap = read_timeline_state(project_id, project_dir)
                for frame in snap.body.get("frames") or []:
                    fid = frame.get("id") or frame.get("frameId") or frame.get("frame_id")
                    if fid == frame_id:
                        effective_prompt = frame.get("prompt") or frame.get("prompt_text") or ""
                        break
            if not effective_prompt:
                return {"error": f"frame {frame_id} has no prompt; pass one explicitly"}
            env_url = os.environ.get("SW_SERVER_URL")
            sidecar_url = env_url.rstrip("/") if env_url else await resolve_sidecar_url(project_id, project_dir)
            async with httpx.AsyncClient(timeout=300.0) as http:
                result = await run_regenerate_media(
                    inp=RegenerateMediaInput(
                        media_ref=_media_ref_for_frame(frame_id),
                        prompt=effective_prompt,
                        reuse_seed=reuse_seed,
                        seed=seed,
                    ),
                    project_dir=project_dir,
                    sidecar_url=sidecar_url,
                    http_client=http,
                )
            outcome = commit_chunk_edits(
                project_dir,
                [EditPair(head_rel_path=head_rel, new_artifact_rel_path=result.output_rel_path)],
            )
            if not outcome.failed_pairs:
                await sync_media_commit_to_cloud(project_dir, outcome.committed_pairs)
            return {
                "frame_id": frame_id,
                "head_rel_path": head_rel,
                "prediction_id": result.prediction_id,
                "model": result.model,
                "manifest_commit_id": outcome.commit_id,
                "prompt_used": effective_prompt,
                "committed": not outcome.failed_pairs,
            }
        return _run_sync(go())

    def _extend_clip(*, frame_id: str, extend_seconds: float, prompt: str = "") -> dict[str, Any]:
        head_rel = frame_video_path(frame_id)
        async def go() -> dict[str, Any]:
            env_url = os.environ.get("SW_SERVER_URL")
            sidecar_url = env_url.rstrip("/") if env_url else await resolve_sidecar_url(project_id, project_dir)
            async with httpx.AsyncClient(timeout=600.0) as http:
                result = await run_extend_clip(
                    inp=ExtendClipInput(
                        media_ref=_media_ref_for_frame(frame_id, kind="video"),
                        extend_seconds=extend_seconds,
                        prompt=prompt,
                    ),
                    project_dir=project_dir,
                    sidecar_url=sidecar_url,
                    http_client=http,
                )
            outcome = commit_chunk_edits(
                project_dir,
                [EditPair(head_rel_path=head_rel, new_artifact_rel_path=result.output_rel_path)],
            )
            if not outcome.failed_pairs:
                await sync_media_commit_to_cloud(project_dir, outcome.committed_pairs)
            return {
                "frame_id": frame_id,
                "head_rel_path": head_rel,
                "added_seconds": result.added_seconds,
                "prediction_id": result.prediction_id,
                "model": result.model,
                "manifest_commit_id": outcome.commit_id,
                "committed": not outcome.failed_pairs,
            }
        return _run_sync(go())

    def _revert_frame(*, frame_id: str) -> dict[str, Any]:
        result = run_revert_media(
            inp=RevertMediaInput(media_ref=_media_ref_for_frame(frame_id), steps_back=1),
            project_dir=project_dir,
        )
        return {
            "frame_id": frame_id,
            "head_rel_path": result.head_rel_path,
            "reverted": result.reverted,
            "revisions_remaining": result.revisions_remaining,
        }

    def _restore_frame_revision(*, frame_id: str, index: int) -> dict[str, Any]:
        head_rel = frame_image_path(frame_id)
        out = restore_revision_at_index(project_dir, head_rel, int(index))
        if out is None:
            return {"frame_id": frame_id, "restored": False, "reason": f"rev_{index} not present"}
        return {"frame_id": frame_id, "restored": True, "restored_index": int(index)}

    def _transition_clips(
        *, left_frame_id: str, right_frame_id: str,
        duration_seconds: float = -1.0, user_prompt: str = "",
    ) -> dict[str, Any]:
        async def go() -> dict[str, Any]:
            env_url = os.environ.get("SW_SERVER_URL")
            sidecar_url = env_url.rstrip("/") if env_url else await resolve_sidecar_url(project_id, project_dir)
            async with httpx.AsyncClient(timeout=900.0) as http:
                result = await run_transition_clips(
                    inp=TransitionClipsInput(
                        left_clip=_media_ref_for_frame(left_frame_id, kind="video"),
                        right_clip=_media_ref_for_frame(right_frame_id, kind="video"),
                        duration_seconds=duration_seconds,
                        user_prompt=user_prompt,
                    ),
                    project_dir=project_dir,
                    sidecar_url=sidecar_url,
                    http_client=http,
                )
            return {
                "output_rel_path": result.output_rel_path,
                "prediction_id": result.prediction_id,
                "model": result.model,
                "left_duration_seconds": result.left_duration_seconds,
                "right_duration_seconds": result.right_duration_seconds,
            }
        return _run_sync(go())

    def _add_frame(
        *, prompt: str, after_frame_id: str | None = None,
        before_frame_id: str | None = None, size: str = "landscape_16_9",
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        # add_frame self-logs to the ledger (run_add_frame), so honor idempotency
        # here rather than via _ledgered: a repeated key replays the prior result
        # instead of generating and splicing a second frame.
        key = str(idempotency_key or "").strip() or None
        if key:
            prior = find_entry_by_key(project_dir, key)
            if prior is not None:
                replay = dict(prior.get("result") or {})
                replay["idempotent_replay"] = True
                replay["idempotency_key"] = key
                return replay

        async def go() -> dict[str, Any]:
            env_url = os.environ.get("SW_SERVER_URL")
            sidecar_url = env_url.rstrip("/") if env_url else await resolve_sidecar_url(project_id, project_dir)
            async with httpx.AsyncClient(timeout=180.0) as http:
                result = await run_add_frame(
                    inp=AddFrameInput(
                        project_id=project_id,
                        prompt=prompt,
                        after_frame_id=after_frame_id,
                        before_frame_id=before_frame_id,
                        size=size,
                        idempotency_key=idempotency_key,
                    ),
                    project_dir=project_dir,
                    sidecar_url=sidecar_url,
                    http_client=http,
                )
            return {
                "frame_id": result.frame_id,
                "output_rel_path": result.output_rel_path,
                "sequence_index": result.sequence_index,
                "inserted_in_manifest": result.inserted_in_manifest,
                "inserted_in_graph": result.inserted_in_graph,
                "rolled_back": result.rolled_back,
                "error": result.error,
                "prediction_id": result.prediction_id,
                "model": result.model,
            }
        return _run_sync(go())

    def _transform_media(
        *, frame_id: str, kind: str, media_kind: str = "image", **opts: Any,
    ) -> dict[str, Any]:
        media_ref = _media_ref_for_frame(frame_id, kind=media_kind)
        payload: dict[str, Any] = {"media_ref": media_ref, "kind": kind}
        # Forward only the kind-relevant options to keep the call lean.
        for key in (
            "target_aspect", "aspect_mode", "pad_color",
            "target_video_codec", "keep_audio", "target_audio_codec",
            "target_image_format", "image_quality",
            "thumbnail_at_seconds", "thumbnail_width",
        ):
            if key in opts and opts[key] is not None:
                payload[key] = opts[key]
        try:
            result = run_transform_media(
                inp=TransformMediaInput(**payload),
                project_dir=project_dir,
            )
        except FileNotFoundError as exc:
            return {"error": str(exc)}
        except ValueError as exc:
            return {"error": str(exc)}
        return {
            "kind": result.kind,
            "source_rel_path": result.source_media_ref.rel_path,
            "output_rel_path": result.output_rel_path,
            "output_size_bytes": result.output_size_bytes,
            "output_media_kind": result.output_media_ref.kind,
        }

    def _run_mass_edit(
        *, frame_ids: list[str] | None = None, chunk_size: int = 8,
    ) -> dict[str, Any]:
        scope: Any = "all_frames" if not frame_ids else FrameScope(frame_ids=list(frame_ids))
        inp = MassEditInput(
            project_id=project_id, scope=scope, chunk_size=int(chunk_size),
        )

        def _summarize(result: Any) -> dict[str, Any]:
            # Make a halted sweep explicit and re-runnable: report which frames
            # were handled (committed or evaluated-clean) and which remain so the
            # agent can resume by re-running on the remaining frame_ids instead of
            # silently leaving a half-swept project.
            payload = result.model_dump(mode="json")
            handled: list[str] = []
            committed_chunks = 0
            for chunk in result.chunks:
                chunk_frame_ids = list(chunk.evaluation.frame_ids)
                if chunk.status in ("committed", "skipped_no_edits"):
                    handled.extend(chunk_frame_ids)
                    if chunk.status == "committed":
                        committed_chunks += 1
            if frame_ids:
                target_ids = [str(fid) for fid in frame_ids]
            else:
                snap = read_timeline_state(project_id, project_dir).body
                target_ids = [
                    str(frame.get("id") or frame.get("frameId") or frame.get("frame_id") or "")
                    for frame in (snap.get("frames") or [])
                ]
                target_ids = [fid for fid in target_ids if fid]
            handled_set = set(handled)
            remaining = [fid for fid in target_ids if fid not in handled_set]
            halted = result.halted_at_chunk_index is not None
            summary = (
                f"Mass edit committed {result.total_frames_edited} frame edit(s) "
                f"across {committed_chunks} chunk(s)."
            )
            if halted:
                summary += (
                    f" Halted at chunk {result.halted_at_chunk_index}; {len(remaining)} frame(s) "
                    "not yet swept. Re-run mass_edit scoped to remaining_frame_ids to resume."
                )
            else:
                summary += " Completed the full scope."
            payload["completed"] = not halted
            payload["remaining_frame_ids"] = remaining
            payload["summary"] = summary
            return payload

        async def go() -> dict[str, Any]:
            env_url = os.environ.get("SW_SERVER_URL")
            sidecar_url = env_url.rstrip("/") if env_url else await resolve_sidecar_url(project_id, project_dir)
            xai = XAIClient()
            async with httpx.AsyncClient(timeout=900.0) as http:
                result = await run_mass_edit(
                    inp=inp, project_dir=project_dir, sidecar_url=sidecar_url,
                    xai_client=xai, http_client=http,
                )
            return _summarize(result)
        return _run_sync(go())

    def _ledgered(
        tool_name: str,
        target_ids: list[str],
        fn: Callable[[], Any],
        *,
        idempotency_key: str | None = None,
    ) -> Any:
        """Record every mutating call to the edit ledger; with an idempotency_key,
        a repeat call returns the prior result instead of re-running."""
        key = str(idempotency_key or "").strip() or None
        if key:
            prior = find_entry_by_key(project_dir, key)
            if prior is not None:
                replay = dict(prior.get("result") or {})
                replay["idempotent_replay"] = True
                replay["idempotency_key"] = key
                return replay
        result = fn()
        commit_id = result.get("manifest_commit_id") if isinstance(result, dict) else None
        append_ledger_entry(
            project_dir,
            tool=tool_name,
            target_ids=target_ids,
            result=result if isinstance(result, dict) else {},
            idempotency_key=key,
            commit_id=commit_id,
        )
        return result

    return {
        "read_timeline_state": lambda **_: _read_timeline(),
        "read_creative_brief": lambda **_: _read_brief(),
        "read_frame_media": lambda **kw: _read_frame_media(frame_id=str(kw["frame_id"])),
        "list_frame_revisions": lambda **kw: _list_frame_revisions(frame_id=str(kw["frame_id"])),
        "edit_frame": lambda **kw: _ledgered(
            "edit_frame", [str(kw["frame_id"])],
            lambda: _edit_frame(
                frame_id=str(kw["frame_id"]),
                user_prompt=str(kw["user_prompt"]),
                reference_paths=[str(p) for p in (kw.get("reference_paths") or [])],
            ),
            idempotency_key=kw.get("idempotency_key"),
        ),
        "regenerate_frame": lambda **kw: _ledgered(
            "regenerate_frame", [str(kw["frame_id"])],
            lambda: _regenerate_frame(
                frame_id=str(kw["frame_id"]),
                prompt=kw.get("prompt"),
                reuse_seed=bool(kw.get("reuse_seed", False)),
                seed=kw.get("seed"),
            ),
            idempotency_key=kw.get("idempotency_key"),
        ),
        "extend_clip": lambda **kw: _ledgered(
            "extend_clip", [str(kw["frame_id"])],
            lambda: _extend_clip(
                frame_id=str(kw["frame_id"]),
                extend_seconds=float(kw["extend_seconds"]),
                prompt=str(kw.get("prompt") or ""),
            ),
            idempotency_key=kw.get("idempotency_key"),
        ),
        "revert_frame": lambda **kw: _ledgered(
            "revert_frame", [str(kw["frame_id"])],
            lambda: _revert_frame(frame_id=str(kw["frame_id"])),
        ),
        "restore_frame_revision": lambda **kw: _ledgered(
            "restore_frame_revision", [str(kw["frame_id"])],
            lambda: _restore_frame_revision(frame_id=str(kw["frame_id"]), index=int(kw["index"])),
        ),
        "transition_clips": lambda **kw: _ledgered(
            "transition_clips", [str(kw["left_frame_id"]), str(kw["right_frame_id"])],
            lambda: _transition_clips(
                left_frame_id=str(kw["left_frame_id"]),
                right_frame_id=str(kw["right_frame_id"]),
                duration_seconds=float(kw.get("duration_seconds", -1.0)),
                user_prompt=str(kw.get("user_prompt") or ""),
            ),
            idempotency_key=kw.get("idempotency_key"),
        ),
        "add_frame": lambda **kw: _add_frame(
            prompt=str(kw["prompt"]),
            after_frame_id=kw.get("after_frame_id"),
            before_frame_id=kw.get("before_frame_id"),
            size=str(kw.get("size") or "landscape_16_9"),
            idempotency_key=kw.get("idempotency_key"),
        ),
        "run_mass_edit": lambda **kw: _ledgered(
            "run_mass_edit", [str(f) for f in (kw.get("frame_ids") or [])],
            lambda: _run_mass_edit(
                frame_ids=kw.get("frame_ids"),
                chunk_size=int(kw.get("chunk_size", 8)),
            ),
            idempotency_key=kw.get("idempotency_key"),
        ),
        "transform_media": lambda **kw: _ledgered(
            "transform_media", [str(kw["frame_id"])],
            lambda: _transform_media(
                frame_id=str(kw["frame_id"]),
                kind=str(kw["kind"]),
                media_kind=str(kw.get("media_kind") or "image"),
                target_aspect=kw.get("target_aspect"),
                aspect_mode=kw.get("aspect_mode"),
                pad_color=kw.get("pad_color"),
                target_video_codec=kw.get("target_video_codec"),
                keep_audio=kw.get("keep_audio"),
                target_audio_codec=kw.get("target_audio_codec"),
                target_image_format=kw.get("target_image_format"),
                image_quality=kw.get("image_quality"),
                thumbnail_at_seconds=kw.get("thumbnail_at_seconds"),
                thumbnail_width=kw.get("thumbnail_width"),
            ),
            idempotency_key=kw.get("idempotency_key"),
        ),
    }
