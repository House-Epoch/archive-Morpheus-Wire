"""Morpheus project tools — the Story Atom-native tool surface of the chat agent.

Morpheus is a graph agent: it reads the Story Atom graph, changes it on request,
and explains it. Everything here is a thin, checkable binding over three
existing surfaces:

* :mod:`pipeline.storyatom.graph_handle` — the loaded graph plus Morpheus
  production state (what has been drawn for which picture);
* :mod:`pipeline.storyatom.agent_edit` / :mod:`pipeline.storyatom.graph_edit`
  — name resolution, node edits with a kept backup, and the redraw impact of
  an edit;
* :mod:`pipeline.llm.media_tools_agent` — the media tools (edit / regenerate /
  extend / revert a frame or clip) that already speak Story Atom picture ids.

Rules this module keeps:

1. **Handlers do not author story.** A tool changes fields on a node the user
   named; it never invents story structure. Story Atom re-authors.
2. **Every write returns a receipt with a read-after-write.** Whether an edit
   landed is decided by re-reading the node, never by the model's prose.
3. **Text edits are free and direct; renders are priced.** ``update_graph_node``
   applies immediately. Anything that draws goes through ``plan_preview`` →
   explicit approval → ``plan_commit``, and the render itself is executed by
   the pipeline's spend-gated renderer, never by a raw provider call from chat.
4. **Nothing here reads a second graph.** The v3/v5 narrative graphs were
   retired on 2026-09-03 (see docs/04-decisions/ADR-006).
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import shutil
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import httpx

from core.financials import job_credits_billed
from core.usage_tracking import usage_job_forward_headers
from persistence import get_persistence_client
from pipeline.agent.operations.edit_ledger import append_ledger_entry as _append_ledger_entry
from pipeline.llm.media_tools_agent import (
    build_media_tools_agent_tools,
    make_media_tools_agent_handlers,
)
from pipeline.llm.project_plan_store import ProjectPlanStore
from pipeline.storyatom.agent_edit import (
    EditImpact,
    edit_impact,
    edit_node,
    find_nodes,
    is_story_atom_project,
)
from pipeline.storyatom.graph_edit import (
    GraphEditError,
    create_node,
    delete_node,
    list_graph_backups,
    restore_graph_backup,
)
from pipeline.storyatom.graph_handle import PictureUnit, StoryAtomGraph, open_story_atom_graph
from pipeline.storyatom.story_patch import propose_story_edit
from pipeline.storyatom.context_slice import picture_context as _picture_context
from pipeline.media.estimate import quote_impact

LOGGER = logging.getLogger("pipeline.llm.project_tools")

_TEXT_EXTENSIONS = {
    ".md", ".txt", ".json", ".yaml", ".yml", ".csv", ".py", ".ts", ".tsx", ".js",
    ".html", ".css", ".xml", ".toml", ".ini", ".cfg", ".log", ".srt", ".vtt",
}
# Raw writes are confined to output folders so the agent can leave notes and
# reports without ever touching authored or generated media.
_WRITE_ONLY_PROJECT_DIRS = frozenset({"notes", "reports", "exports", "output", "output_files"})

# Node-type vocabulary the agent uses -> Story Atom cid prefix.
_NODE_PREFIXES: dict[str, str] = {
    "world": "world_",
    "story": "story_",
    "cast": "cast_",
    "state": "state_",
    "age": "age_",
    "extra": "extra_",
    "crowd": "crowd_",
    "location": "loc_",
    "sublocation": "subloc_",
    "prop": "prop_",
    "mode": "mode_",
    "scene": "scene_",
    "beat": "beat_",
    "moment": "chr_",
    "dialogue": "dlg_",
    "frame": "frame_",
    "panel": "panel_",
    "page": "page_",
    "clip": "clip_",
}
_HEAVY_NODE_KEYS = {"rehydrated", "run", "cid_history", "raw", "trace"}


_MUTATING_PROJECT_TOOLS = {
    "graph_write",
    "graph_add",
    "graph_delete",
    "plan_commit",
    "approve",
    "upload_request",
    "update_graph_node",
    "update_graph_nodes",
    "create_graph_node",
    "delete_graph_node",
    "restore_previous_version",
    "write_project_file",
    "append_project_file",
    "update_entity_reference_and_propagate",
    "swap_entity",
    "audio_sync_timeline",
    "surgical_video_edit",
    "ingest_dropbox_reference",
    "tune_frame_anchor",
    # Media-Tools surface (pipeline.llm.media_tools_agent)
    "edit_frame",
    "regenerate_frame",
    "extend_clip",
    "revert_frame",
    "restore_frame_revision",
    "transition_clips",
    "add_frame",
    "run_mass_edit",
    "transform_media",
}
_PLAN_CEREMONY_TOOLS = frozenset({"plan_preview", "plan_commit"})
# The manifest/outline text pipeline was retired with the legacy orchestrator;
# nothing is withheld under this name any more. Kept so callers keep working.
_LEGACY_TEXT_PIPELINE_TOOLS: frozenset[str] = frozenset()
_MEDIA_READ_TOOLS = frozenset(
    {"read_timeline_state", "read_creative_brief", "read_frame_media", "list_frame_revisions"}
)


# ── tool specs ────────────────────────────────────────────────────────────


def _tool(name: str, description: str, properties: dict[str, Any] | None = None, required: tuple[str, ...] = ()) -> dict[str, Any]:
    return {
        "type": "function",
        "name": name,
        "description": description,
        "parameters": {
            "type": "object",
            "properties": dict(properties or {}),
            "required": list(required),
        },
    }


_STR = {"type": "string"}
_INT = {"type": "integer", "minimum": 1}
_OBJ = {"type": "object"}
_BOOL = {"type": "boolean"}

READ_TOOLS: list[dict[str, Any]] = [
    _tool("get_project_index", "Project overview: scope, media style, counts, and every cast / location / prop / scene id with its name. Call this first."),
    _tool("query_graph_database", "List Story Atom nodes of one type (cast, state, age, location, sublocation, prop, scene, beat, moment, dialogue, frame, panel, page) with optional exact-match filters on fields.", {"node_type": _STR, "filters": _OBJ, "max_results": _INT}, ("node_type",)),
    _tool("get_graph_node", "Read one node by its cid (node_type is accepted for compatibility and ignored).", {"node_type": _STR, "node_id": _STR}, ("node_id",)),
    _tool("graph_read", "Alias of get_graph_node.", {"node_id": _STR}, ("node_id",)),
    _tool("resolve_reference", "Resolve a name or phrase the user used ('the crow', 'Wren', 'the lighthouse') to node ids, best match first. Pass kind to narrow (cast, location, prop, scene, frame, state).", {"text": _STR, "kind": _STR}, ("text",)),
    _tool("graph_search", "Alias of resolve_reference.", {"text": _STR, "kind": _STR}, ("text",)),
    _tool("locate_change", "Look up a node by its literal cid, name, alias, or short name fragment. This is lexical lookup, not semantic search: do not pass an entire change request. Start with get_project_index or query_graph_database to discover ids. Inspect candidates with get_graph_node before editing. Wardrobe lives on state_, physiology on age_, identity on cast_.", {"query": _STR}, ("query",)),
    _tool("plan_edit", "Resolve a change request to exact node ids and the pictures it touches, without writing anything.", {"request": _STR, "target_refs": {"type": "array", "items": _STR}}, ("request",)),
    _tool("estimate_edit_cost", "How many references, frames, pages and clips an edit to these nodes forces to be redrawn, and the approximate price. The spend plan prices the actual run.", {"node_type": _STR, "node_id": _STR, "target_refs": {"type": "array", "items": _STR}, "max_frames": _INT}),
    _tool("preview_contact_tree", "Every picture that binds this entity (cast, prop or location) as a subject or setting.", {"entity_id": _STR}, ("entity_id",)),
    _tool("plan_media_edit", "Which pictures a media edit scoped to an entity or explicit picture ids would touch.", {"entity_id": _STR, "picture_ids": {"type": "array", "items": _STR}, "scene_id": _STR}),
    _tool("preview_entity_swap", "Plan painting one cast member or prop INTO the rendered frames where the story places them, without writing anything. entity_id is the character who SHOULD be in the shot (whose plate gets painted onto the figure standing in their blocking position) — never the character whose face was wrongly drawn there. Returns which frames, whether each is an edit-only swap (frame + previous plate + new plate) or a targeted replace (frame + new plate with a description of the figure), which frames are skipped and why, and the credit quote. Use before quoting a recast, a wrong-identity fix, or a reference replacement.", {"entity_id": _STR, "new_reference_rel": _STR, "frame_ids": {"type": "array", "items": _STR}}, ("entity_id",)),
    _tool("get_frame_context", "Everything about one frame or panel: fields, image and video prompts, subjects, location, dialogue ids, and whether its image/video exist.", {"frame_id": _STR}, ("frame_id",)),
    _tool("review_picture", "LOOK at a rendered frame with the vision model, alongside the plates it was drawn from: who is actually in it, whether each figure matches its plate, duplicate faces, wardrobe or staging errors, and a suggested edit prompt. Read-only; costs LLM usage, never media. Use when the user asks what is wrong with a shot or whether a swap or edit is needed.", {"frame_id": _STR, "question": _STR}, ("frame_id",)),
    _tool("search_frames", "Find frames/panels whose prompt or description mentions the query words.", {"query": _STR, "scene_id": _STR, "max_results": _INT}, ("query",)),
    _tool("find_frames_with_cast", "Frames/panels whose subjects include this cast id.", {"cast_id": _STR, "scene_id": _STR, "max_results": _INT}, ("cast_id",)),
    _tool("find_frames_with_entity", "Frames/panels that bind this entity (cast, prop, location) as subject or setting.", {"kind": _STR, "id": _STR, "scene_id": _STR, "max_results": _INT}, ("kind", "id")),
    _tool("get_full_graph_snapshot", "Compact index of every node (cid, type, name) plus counts. Bounded by max_chars.", {"max_chars": _INT}),
    _tool("inventory_media", "What has been drawn: per picture image/video availability, page availability, and reference availability per entity."),
    _tool("list_missing_media", "Pictures, pages and references that Story Atom expects but Morpheus has not rendered yet."),
    _tool("read_script", "The current script as markdown (bounded).", {"max_chars": _INT}),
    _tool("source_excerpt", "Search the user's uploaded source documents for a phrase.", {"query": _STR, "max_results": _INT}, ("query",)),
    _tool("phase_state", "Where the project is in the pipeline: durable status, active phase, approvals, and gate facts."),
    _tool("job_status", "Status of a pipeline job by id.", {"job_id": _STR}, ("job_id",)),
    _tool("get_operation_status", "Alias of job_status.", {"job_id": _STR}, ("job_id",)),
    _tool("list_directory", "List a directory inside the project.", {"path": _STR}),
    _tool("read_project_file", "Read a text file inside the project (bounded).", {"path": _STR, "max_chars": _INT}, ("path",)),
    _tool("read_pdf", "Extract text from a PDF inside the project.", {"path": _STR, "start_page": _INT, "end_page": _INT, "max_chars": _INT}, ("path",)),
    _tool("grep_project_research", "Regex search across project text files.", {"pattern": _STR, "path": _STR, "max_results": _INT, "case_sensitive": _BOOL}, ("pattern",)),
    _tool("list_stash_versions", "Graph backups kept by previous edits, newest first."),
    _tool("read_edit_ledger", "Recent Morpheus edits recorded for this project.", {"limit": _INT}),
    _tool("compile_30s_composite", "Aggregate Story Atom scene beats into continuous 30-second generations with explicit [MM:SS-MM:SS] markers, scene actions, dialogue delivery, camera transitions, and inline asset tags [loc_...png] [cast_...tag-name.png], pruning reference attachments to active window.", {"target_block_sec": {"type": "number"}}),
    _tool("check_cover_ingredients", "Check whether the project has gathered enough ingredients (title, premise, lead cast, key location, visual style) to generate a theatrical movie cover image.", {}),
    _tool("render_catalog_pdf", "Build the 6-up reference catalog PDF (cast, wardrobe, locations, props, dropbox plates) so one document carries the visual roll call.", {}),
    _tool("render_storyboard_pdf", "Build the rolling 8-up storyboard PDF from story moments, including pending stills, so scene flow can be read as one sequence.", {}),
    _tool("get_shot_continuity", "Read the previous shot's concluding observation, posture, and eyeline so the next prompt can open on that ending.", {"frame_id": _STR}),
]

WRITE_TOOLS: list[dict[str, Any]] = [
    _tool("update_graph_node", "Merge fields into one node. Free and immediate for text (name, description, wardrobe, appearance). Returns a receipt with the node re-read after the write and what the change will redraw.", {"node_type": _STR, "node_id": _STR, "updates": _OBJ, "reason": _STR}, ("node_id", "updates")),
    _tool("update_graph_nodes", "Merge fields into several nodes in one call.", {"patches": {"type": "array", "items": {"type": "object", "properties": {"node_type": _STR, "node_id": _STR, "updates": _OBJ}}}, "verify": _BOOL}, ("patches",)),
    _tool("graph_write", "Alias of update_graph_node.", {"node_id": _STR, "updates": _OBJ}, ("node_id", "updates")),
    _tool("create_graph_node", "Add a new entity node (cast, location, prop, extra) with fields. Optional cid; otherwise derived from the name.", {"node_type": _STR, "data": _OBJ}, ("node_type", "data")),
    _tool("graph_add", "Alias of create_graph_node.", {"node_type": _STR, "data": _OBJ}, ("node_type", "data")),
    _tool("delete_graph_node", "Delete an unreferenced node.", {"node_type": _STR, "node_id": _STR}, ("node_id",)),
    _tool("graph_delete", "Alias of delete_graph_node.", {"node_id": _STR}, ("node_id",)),
    _tool("restore_previous_version", "Restore the graph from a kept backup (0 = most recent).", {"version": {"type": "integer", "minimum": 0}}),
    _tool("update_entity_reference_and_propagate", "Compatibility preflight for entity-look changes. It reports impact and can apply graph fields only when propagate=false. Direct reference regeneration and frame propagation are refused; those paid operations must run through the spend-gated media stages.", {"entity_kind": _STR, "entity_id": _STR, "updates": _OBJ, "reference_edit_prompt": _STR, "regenerate_reference": _BOOL, "state_tag": _STR, "propagate": _BOOL, "frame_edit_prompt": _STR, "scene_id": _STR, "max_frames": _INT, "dry_run": _BOOL}, ("entity_kind", "entity_id")),
    _tool("approve", "Approve a human gate (outline, entity, references, script, timeline, video) and continue the pipeline. Requires an idempotency_key.", {"gate": _STR, "idempotency_key": _STR}, ("gate", "idempotency_key")),
    _tool("swap_entity", "After the user approved the quote from preview_entity_swap, with the SAME arguments: record the swap request and hand it to the worker as an entity_swap job. entity_id is the character who should be in the shot; their plate is painted onto the figure in their blocking position. Every listed frame is edited in place (never redrawn), a pre-swap copy is kept, and the clips that start on those frames go stale for the next video run. Priced as one frame image per edited frame.", {"entity_id": _STR, "new_reference_rel": _STR, "frame_ids": {"type": "array", "items": _STR}}, ("entity_id",)),
    _tool("upload_request", "Ask the user to upload an image for a cast/location/prop/frame/cover target. Returns the route the Studio should post to.", {"target_type": _STR, "target_id": _STR, "media_kind": _STR}, ("target_type", "target_id")),
    _tool("audio_sync_timeline", "Register a master audio track (e.g. music video or dialogue source) to Track A1, compute 16-band FFT onset loudness fingerprints, and slice into 30s bar-aligned chunks.", {"audio_file_path": _STR, "bpm": {"type": "number"}, "target_chunk_sec": {"type": "number"}, "track_title": _STR}, ("audio_file_path",)),
    _tool("surgical_video_edit", "Multimodal surgical video touchpoint editor: inspect a video clip, isolate a segment with 0.5s handles, send through Seed Diffuse 2.5 (seedance_2_5) video-to-video for corrections (swapping actors, wardrobe changes, fixing errors), and re-splice into the video without re-rendering the whole clip, preserving Track A1 audio.", {"video_path": _STR, "output_path": _STR, "edit_instruction": _STR, "start_sec": {"type": "number"}, "end_sec": {"type": "number"}, "model_id": _STR, "dry_run": _BOOL}, ("video_path", "output_path", "edit_instruction", "start_sec", "end_sec")),
    _tool("ingest_dropbox_reference", "Ingest a user-provided image/audio reference into project, assign to a character or location or prop node, generate .tag-<slug>.png name label, and bypass base image generation.", {"file_path": _STR, "name": _STR, "ref_type": _STR, "target_node_id": _STR, "always_include": _BOOL}, ("file_path",)),
    _tool("generate_project_cover", "Generate a theatrical movie cover image (2:3 aspect ratio) once enough story ingredients are established, saving to reports/project_cover.png.", {"title": _STR, "tagline": _STR, "visual_prompt": _STR, "aspect_ratio": _STR, "force_regenerate": _BOOL}),
    _tool("tune_frame_anchor", "Record a difference-first image edit for one keyframe still before any video of that shot. Leads with the media-style sentence and states what must stay. Does not spend credits; after approval, run edit_frame with the returned prompt.", {"frame_id": _STR, "instruction": _STR}, ("frame_id", "instruction")),
]

CEREMONY_TOOLS: list[dict[str, Any]] = [
    _tool("plan_preview", "Price and scope a set of operations (graph edits and renders) without executing. Returns preview_id, impact and cost for the approval card.", {"operations": {"type": "array", "items": _OBJ}, "request": _STR}, ("operations",)),
    _tool("plan_commit", "Execute a previewed plan after the user approved it. Graph edits apply now; renders are handed to the spend-gated pipeline.", {"preview_id": _STR, "idempotency_key": _STR, "confirmed": _BOOL}, ("preview_id", "idempotency_key", "confirmed")),
]

RAW_WRITE_TOOLS: list[dict[str, Any]] = [
    _tool("write_project_file", "Write a text file under notes/, reports/, exports/ or output/.", {"path": _STR, "content": _STR}, ("path", "content")),
    _tool("append_project_file", "Append text to a file under notes/, reports/, exports/ or output/.", {"path": _STR, "content": _STR}, ("path", "content")),
]


def _spec_name(spec: dict[str, Any]) -> str:
    return str(spec.get("name") or (spec.get("function") or {}).get("name") or "")


def build_project_tools(
    *,
    allow_raw_writes: bool = False,
    allow_mutations: bool = True,
    allow_plan_ceremony: bool = True,
    allow_legacy_text_tools: bool = True,  # retained for callers; nothing to offer
) -> list[dict[str, Any]]:
    """JSON-schema tool specs for project-scoped agent execution.

    ``allow_mutations`` gates every write and render tool: the chat tier runs
    read-only until the user confirms a proposed change.
    """
    media_specs = build_media_tools_agent_tools()
    tools = list(READ_TOOLS) + [spec for spec in media_specs if _spec_name(spec) in _MEDIA_READ_TOOLS]
    if allow_mutations:
        tools += WRITE_TOOLS
        tools += [spec for spec in media_specs if _spec_name(spec) not in _MEDIA_READ_TOOLS]
        if allow_plan_ceremony:
            tools += CEREMONY_TOOLS
        if allow_raw_writes:
            tools += RAW_WRITE_TOOLS
    return tools


# ── helpers ────────────────────────────────────────────────────────────────


# The sidecar's event loop, registered at boot. Tool bodies run on
# ``asyncio.to_thread`` workers, and the coroutines they need -- the job
# spawner, the persistence client, the plan store -- own objects bound to
# that loop. Running them under a fresh ``asyncio.run`` on the worker thread
# is what produced "Event ... is bound to a different event loop" live on
# 2026-09-04: the approved Bowen swap reached swap_entity and the queue
# hand-off died there. With the host loop known, the worker thread hands the
# coroutine to it and blocks on the result; the loop is free at that point
# because the tool executor is the thing it is waiting on.
_HOST_LOOP: asyncio.AbstractEventLoop | None = None


def register_host_loop(loop: asyncio.AbstractEventLoop | None) -> None:
    """Name the loop that owns the persistence and job machinery (sidecar boot)."""
    global _HOST_LOOP
    _HOST_LOOP = loop


def _run_sync(coro: Any) -> Any:
    """Run a coroutine from a worker thread or from inside a running loop."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        host = _HOST_LOOP
        if host is not None and host.is_running() and not host.is_closed():
            return asyncio.run_coroutine_threadsafe(coro, host).result()
        return asyncio.run(coro)
    box: dict[str, Any] = {}

    def _runner() -> None:
        try:
            box["value"] = asyncio.run(coro)
        except BaseException as exc:  # noqa: BLE001 - re-raised on the caller thread
            box["error"] = exc

    thread = threading.Thread(target=_runner, name="morpheus-tool-sync", daemon=True)
    thread.start()
    thread.join()
    if "error" in box:
        raise box["error"]
    return box.get("value")


def _dumps(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2, default=str)


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _node_name(node: dict[str, Any]) -> str:
    fields = node.get("fields") if isinstance(node.get("fields"), dict) else {}
    for key in ("name", "title", "label", "display_name"):
        value = fields.get(key) or node.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return str(node.get("cid") or "")


def _public_node(node: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in node.items() if key not in _HEAVY_NODE_KEYS}


def _node_brief(node: dict[str, Any]) -> dict[str, Any]:
    return {"cid": str(node.get("cid") or ""), "type": str(node.get("type") or ""), "name": _node_name(node)}


def _prefix_for(kind: str | None) -> str:
    key = str(kind or "").strip().lower()
    if not key:
        return ""
    if key in _NODE_PREFIXES:
        return _NODE_PREFIXES[key]
    return key if key.endswith("_") else f"{key}_"


def _picture_brief(sa: StoryAtomGraph, picture: PictureUnit) -> dict[str, Any]:
    return {
        "cid": picture.cid,
        "kind": picture.kind,
        "scene_id": picture.scene_id,
        "beat_id": picture.beat_id,
        "location_id": picture.location_id,
        "subjects": list(picture.subjects),
        "image_available": sa.image_available(picture.cid),
        "video_available": sa.video_available(picture.cid),
    }


def _impact_cost(
    impact: EditImpact,
    *,
    page_ids: list[str] | None = None,
) -> dict[str, Any]:
    """The approval-card quote for an edit's redraws, priced by ``pipeline.media.estimate``.

    One quote for every surface (WP-11 D4): the card, ``plan_preview`` and the
    upload commit form read the same provider list prices and credit
    conversion as the ledger.
    """
    return quote_impact(impact, page_ids=page_ids).to_dict()


def _merge_impacts(impacts: list[EditImpact]) -> EditImpact:
    merged = EditImpact()
    seen: dict[str, set[str]] = {"references": set(), "frames": set(), "panels": set(), "clips": set(), "mentions": set()}
    for impact in impacts:
        for bucket in seen:
            for cid in getattr(impact, bucket):
                if cid not in seen[bucket]:
                    seen[bucket].add(cid)
                    getattr(merged, bucket).append(cid)
    return merged


def _extract_pdf_text(path: Path, *, start_page: int = 1, end_page: int | None = None) -> tuple[str, int]:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    count = len(reader.pages)
    first = max(1, int(start_page or 1))
    last = min(count, int(end_page or count))
    chunks: list[str] = []
    for index in range(first - 1, last):
        try:
            chunks.append(reader.pages[index].extract_text() or "")
        except Exception:  # noqa: BLE001 - a bad page must not sink the document
            chunks.append("")
    return "\n\n".join(chunks), count


# ── executor ───────────────────────────────────────────────────────────────


def make_project_tool_executor(
    *,
    project_root: Path,
    repo_root: Path,
    skills_dir: Path,
    api_key: str | None = None,
    blocked_tools: frozenset[str] = frozenset(),
    persistence: Any | None = None,
) -> Callable[[str, str], str]:
    """Create the callable that executes project-scoped tool requests.

    ``blocked_tools`` names tools the caller withheld from the offered spec.
    They are refused here too: leaving a tool out of the spec is not
    enforcement, the model can still name it from the system prompt.
    """
    project_root = Path(project_root).resolve()
    repo_root = Path(repo_root).resolve()
    skills_dir = Path(skills_dir).resolve()
    persistence_backend = persistence or get_persistence_client()
    plan_store = ProjectPlanStore(project_root, persistence_backend)
    graph_cache: dict[str, Any] = {}

    # -- graph access ------------------------------------------------------

    def _graph(*, fresh: bool = False) -> StoryAtomGraph:
        if fresh or "sa" not in graph_cache:
            if not is_story_atom_project(project_root):
                raise FileNotFoundError(
                    "This project has no Story Atom graph yet. Run the outline stage first; "
                    "there is nothing to read or edit before it."
                )
            graph_cache["sa"] = open_story_atom_graph(project_root)
        return graph_cache["sa"]

    def _invalidate_graph() -> None:
        graph_cache.pop("sa", None)

    def _actor_id() -> str:
        try:
            from web.sidecar_identity_context import current_request_user_ctx, resolve_spawn_owner_user_id

            actor = str((current_request_user_ctx() or {}).get("id") or "").strip()
            return actor or str(resolve_spawn_owner_user_id() or "").strip()
        except Exception:  # noqa: BLE001 - no identity surface (CLI/tests)
            return ""

    def _record(tool: str, target_ids: list[str], payload: dict[str, Any]) -> None:
        try:
            _append_ledger_entry(
                project_root,
                tool=tool,
                target_ids=[str(t) for t in target_ids if t],
                result={"ok": bool(payload.get("ok", True))},
                commit_id=payload.get("commit_id"),
            )
        except Exception:  # noqa: BLE001 - the ledger must never block an edit
            LOGGER.debug("morpheus_ledger_append_failed", exc_info=True)

    def _publish_graph_edit(
        edit: dict[str, Any],
        *,
        operation: str,
        node_type: str,
        node_id: str,
        payload: dict[str, Any],
        extra_paths: Sequence[Path] = (),
    ) -> None:
        """Await graph, backup and operation receipt before reporting success.

        ``extra_paths`` are further files the edit produced that the worker
        must see (the ADR-010 patch set under ``asks/``).
        """
        async def _publish() -> None:
            if persistence_backend is None:
                from core.storage_policy import require_cloud_project_storage, supabase_configured

                if require_cloud_project_storage() and supabase_configured():
                    raise RuntimeError("Supabase persistence is required for Morpheus graph edits")
                return
            graph_path = Path(str(edit.get("path") or ""))
            backup_path = Path(str(edit.get("backup") or ""))
            await persistence_backend.ensure_project(
                project_root,
                include_graph_snapshot=False,
            )
            for target in (graph_path, backup_path, *[Path(p) for p in extra_paths]):
                if not target.is_file() or not _is_within(target, project_root):
                    raise RuntimeError(f"graph edit persistence target is invalid: {target}")
                result = await persistence_backend.ensure_asset_synced(
                    project_root,
                    target.relative_to(project_root).as_posix(),
                    local_path=target,
                )
                if result is None:
                    raise RuntimeError(f"Supabase did not confirm graph persistence for {target.name}")
            await persistence_backend.record_graph_op(
                project_id=project_root.name,
                operation=operation,
                node_type=node_type,
                node_id=node_id,
                actor=_actor_id() or "morpheus",
                payload=payload,
            )

        try:
            _run_sync(_publish())
        except Exception:
            graph_path = Path(str(edit.get("path") or ""))
            backup_path = Path(str(edit.get("backup") or ""))
            if graph_path.is_file() and backup_path.is_file():
                shutil.copy2(backup_path, graph_path)
                _invalidate_graph()
            raise

    # -- file access -------------------------------------------------------

    def _resolve_read_path(raw_path: str) -> Path:
        if not raw_path:
            raise ValueError("path is required")
        candidate = Path(raw_path).expanduser()
        resolved = candidate.resolve() if candidate.is_absolute() else (project_root / candidate).resolve()
        if _is_within(resolved, project_root):
            return resolved
        raise ValueError(f"read path escapes project sandbox: {raw_path}")

    def _resolve_write_path(raw_path: str) -> Path:
        if not raw_path:
            raise ValueError("path is required")
        candidate = Path(raw_path)
        resolved = candidate.resolve() if candidate.is_absolute() else (project_root / candidate).resolve()
        if not _is_within(resolved, project_root):
            raise ValueError(f"write path escapes project root: {raw_path}")
        relative = resolved.relative_to(project_root)
        if not relative.parts or relative.parts[0] not in _WRITE_ONLY_PROJECT_DIRS:
            raise ValueError(
                f"writes are only allowed inside project output folders: {relative.as_posix()}"
            )
        return resolved

    def _resolve_cwd(raw_path: str | None) -> Path:
        if not raw_path:
            return project_root
        path = _resolve_read_path(raw_path)
        return path.parent if path.is_file() else path

    def _rel(path: Path) -> str:
        try:
            return path.resolve().relative_to(project_root).as_posix()
        except ValueError:
            return path.as_posix()

    # -- reads -------------------------------------------------------------

    def _get_project_index() -> str:
        sa = _graph()
        production = sa.production if isinstance(sa.production, dict) else {}

        def _brief_list(nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
            return [_node_brief(node) for node in nodes]

        frames = sa.frames()
        panels = sa.panels()
        return _dumps(
            {
                "project_id": project_root.name,
                "ready": sa.ready,
                "media_style": sa.media_style,
                "scope": production.get("scope") or "",
                "counts": {**sa.counts(), "frames": len(frames), "panels": len(panels), "pages": len(sa.pages())},
                "cast": _brief_list(sa.cast()),
                "extras": _brief_list(sa.extras()),
                "locations": _brief_list(sa.locations()),
                "sublocations": _brief_list(sa.sublocations()),
                "props": _brief_list(sa.props()),
                "scenes": _brief_list(sa.scenes()),
                "media": {
                    "frames_with_image": sum(1 for p in frames if sa.image_available(p.cid)),
                    "frames_with_video": sum(1 for p in frames if sa.video_available(p.cid)),
                    "pages_with_image": sum(1 for page in sa.pages() if sa.page_available(str(page.get("cid") or ""))),
                },
            }
        )

    def _query_graph_database(node_type: str, filters: dict[str, Any] | None = None, max_results: int | None = None) -> str:
        sa = _graph()
        rows = sa.nodes(_prefix_for(node_type))
        wanted = dict(filters or {})
        if wanted:
            def _match(node: dict[str, Any]) -> bool:
                fields = node.get("fields") if isinstance(node.get("fields"), dict) else {}
                for key, value in wanted.items():
                    actual = fields.get(key, node.get(key))
                    if actual != value and str(actual) != str(value):
                        return False
                return True

            rows = [node for node in rows if _match(node)]
        limit = max(1, int(max_results or 50))
        return _dumps({"node_type": node_type, "total": len(rows), "nodes": [_public_node(node) for node in rows[:limit]]})

    def _get_graph_node(node_id: str, node_type: str | None = None) -> str:
        sa = _graph()
        node = sa.node(str(node_id or "").strip())
        if node is None:
            return _dumps({"found": False, "node_id": node_id, "hint": "Use resolve_reference to turn a name into a cid."})
        return _dumps({"found": True, "node": _public_node(node)})

    def _resolve_reference(text: str, kind: str | None = None) -> str:
        sa = _graph()
        matches = find_nodes(sa, text, prefix=_prefix_for(kind), limit=10)
        payload = []
        for index, match in enumerate(matches):
            row = match.to_dict()
            row["score"] = round(max(0.05, 1.0 - index * 0.1), 2)
            payload.append(row)
        return _dumps({"query": text, "kind": kind or "", "matches": payload})

    def _states_of(sa: StoryAtomGraph, cast_id: str) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for prefix in ("state_", "age_"):
            for node in sa.nodes(prefix):
                fields = node.get("fields") if isinstance(node.get("fields"), dict) else {}
                owner = str(fields.get("cast_id") or node.get("cast_id") or "")
                if owner == cast_id:
                    out.append(_public_node(node))
        return out

    def _locate_change(query: str) -> str:
        sa = _graph()
        matches = find_nodes(sa, query, limit=5)
        if not matches:
            return _dumps({"query": query, "owner": None, "matches": [], "hint": "No node matches those words. Try get_project_index and pick an id."})
        best = matches[0]
        owner_node = sa.node(best.cid) or {}
        owner_type = str(owner_node.get("type") or best.type or "")
        result: dict[str, Any] = {
            "query": query,
            "owner": {"cid": best.cid, "type": owner_type, "name": best.name, "matched_on": best.matched_on},
            "matches": [m.to_dict() for m in matches],
            "impact": edit_impact(sa, best.cid).to_dict(),
        }
        if best.cid.startswith("cast_"):
            states = _states_of(sa, best.cid)
            result["states"] = states
            result["guidance"] = (
                "Wardrobe and outfit words belong on a state_ of this cast, physiology on an age_. "
                "Identity (name, species, genotype) belongs on the cast_ itself."
            )
        return _dumps(result)

    def _plan_edit(request: str = "", target_refs: list[str] | None = None) -> str:
        sa = _graph()
        resolved: list[dict[str, Any]] = []
        unresolved: list[str] = []
        impacts: list[EditImpact] = []
        for ref in target_refs or []:
            ref_text = str(ref or "").strip()
            if not ref_text:
                continue
            node = sa.node(ref_text)
            if node is None:
                found = find_nodes(sa, ref_text, limit=1)
                node = sa.node(found[0].cid) if found else None
            if node is None:
                unresolved.append(ref_text)
                continue
            resolved.append(_node_brief(node))
            impacts.append(edit_impact(sa, str(node.get("cid"))))
        merged = _merge_impacts(impacts)
        return _dumps({"request": request, "resolved": resolved, "unresolved": unresolved, "impact": merged.to_dict(), "cost": _impact_cost(merged)})

    def _estimate_edit_cost(node_type: str | None = None, node_id: str | None = None, target_refs: list[str] | None = None, max_frames: int | None = None) -> str:
        sa = _graph()
        ids = [str(node_id)] if node_id else []
        ids += [str(ref) for ref in (target_refs or []) if ref]
        impacts: list[EditImpact] = []
        targets: list[dict[str, Any]] = []
        for cid in ids:
            node = sa.node(cid)
            if node is None:
                found = find_nodes(sa, cid, limit=1)
                node = sa.node(found[0].cid) if found else None
            if node is None:
                targets.append({"id": cid, "found": False})
                continue
            impact = edit_impact(sa, str(node.get("cid")))
            impacts.append(impact)
            targets.append({**_node_brief(node), "found": True, "impact": impact.to_dict()})
        merged = _merge_impacts(impacts)
        if max_frames:
            merged.frames = merged.frames[: int(max_frames)]
        impacted_panels = set(merged.panels)
        page_ids = list(
            dict.fromkeys(
                str(picture.fields.get("page_id") or "").strip()
                for picture in sa.panels()
                if picture.cid in impacted_panels
                and str(picture.fields.get("page_id") or "").strip()
            )
        )
        affected = merged.to_dict()
        affected["pages"] = page_ids
        cost = _impact_cost(merged, page_ids=page_ids)
        return _dumps({"targets": targets, "affected": affected, **cost})

    def _preview_contact_tree(entity_id: str) -> str:
        sa = _graph()
        target = str(entity_id or "").strip()
        pictures = [
            _picture_brief(sa, picture)
            for picture in sa.pictures()
            if target in picture.subjects or picture.location_id == target
        ]
        impact = edit_impact(sa, target) if sa.node(target) is not None else EditImpact()
        return _dumps({"entity_id": target, "pictures": pictures, "touching_pictures": [p["cid"] for p in pictures], "impact": impact.to_dict()})

    def _plan_media_edit(entity_id: str | None = None, picture_ids: list[str] | None = None, scene_id: str | None = None) -> str:
        sa = _graph()
        wanted = {str(p) for p in (picture_ids or []) if p}
        pictures = []
        for picture in sa.pictures():
            if scene_id and picture.scene_id != scene_id:
                continue
            if wanted and picture.cid not in wanted:
                continue
            if entity_id and not wanted and not (entity_id in picture.subjects or picture.location_id == entity_id):
                continue
            pictures.append(_picture_brief(sa, picture))
        cost = _impact_cost(EditImpact(frames=[p["cid"] for p in pictures if p["kind"] == "frame"], panels=[p["cid"] for p in pictures if p["kind"] == "panel"]))
        return _dumps({"entity_id": entity_id or "", "scene_id": scene_id or "", "pictures": pictures, "touching_pictures": [p["cid"] for p in pictures], "cost": cost})

    def _swap_plan_payload(entity_id: str, new_reference_rel: str | None, frame_ids: list[str] | None) -> tuple[Any, dict[str, Any]]:
        from pipeline.media.entity_swap import plan_entity_swap
        from pipeline.media.estimate import quote_units

        plan = plan_entity_swap(
            _graph(fresh=True),
            str(entity_id or "").strip(),
            new_reference_rel=str(new_reference_rel or "").strip() or None,
            frame_ids=[str(item) for item in (frame_ids or []) if str(item).strip()] or None,
        )
        quote = quote_units(edits=len(plan.edits))
        payload = {**plan.to_dict(), "cost": quote.to_dict()}
        return plan, payload

    def _preview_entity_swap(entity_id: str, new_reference_rel: str | None = None, frame_ids: list[str] | None = None) -> str:
        _plan, payload = _swap_plan_payload(entity_id, new_reference_rel, frame_ids)
        payload["note"] = (
            "Nothing was written. Show the frames and the cost; on approval call swap_entity "
            "with the same arguments."
        )
        return _dumps(payload)

    def _authorize_swap_spend(plan: Any, payload: dict[str, Any]) -> dict[str, Any] | None:
        """Record the chat approval as the spend consent for exactly this quote.

        Per-item billing reserves every frame at the provider boundary and
        refuses without a durable execution authorization for the stage and
        authoring revision. The gate approve route writes one; nothing wrote
        one for a Morpheus-approved swap, so live on 2026-09-04 all 19 Bowen
        frames died on the worker with "media execution authorization
        missing" after the user had said yes to ~19 credits.
        """
        from pipeline.media.billing import (
            create_media_execution_authorization,
            per_item_media_billing_enabled,
        )

        if not per_item_media_billing_enabled():
            return None
        actor = _actor_id()
        if not actor:
            raise RuntimeError("no signed-in actor to authorize the swap spend")
        cost = payload.get("cost") if isinstance(payload.get("cost"), dict) else {}
        estimated = float(cost.get("total_usd") or 0.0)
        scope = uuid.uuid5(uuid.NAMESPACE_URL, ",".join(sorted(plan.frame_ids)))
        return _run_sync(
            create_media_execution_authorization(
                project_dir=project_root,
                stage="frames",
                actor_id=actor,
                idempotency_key=f"swap:{plan.entity_id}:{scope}",
                estimated_max_usd=estimated,
                metadata={
                    "source": "morpheus_swap_entity",
                    "entity_id": plan.entity_id,
                    "frames": len(plan.frame_ids),
                    "billing_mode": "per_item",
                },
            )
        )

    def _swap_entity(entity_id: str, new_reference_rel: str | None = None, frame_ids: list[str] | None = None) -> str:
        from pipeline.media.entity_swap import write_swap_spec

        plan, payload = _swap_plan_payload(entity_id, new_reference_rel, frame_ids)
        if not plan.edits:
            payload.update({"ok": False, "enqueued": False, "error": "no rendered frame shows this entity; nothing to swap"})
            return _dumps(payload)
        try:
            authorization = _authorize_swap_spend(plan, payload)
        except Exception as exc:  # noqa: BLE001 - never hand the worker a job it cannot pay for
            LOGGER.warning("entity_swap_authorization_failed entity=%s", plan.entity_id, exc_info=True)
            payload.update(
                {
                    "ok": False,
                    "enqueued": False,
                    "error": f"spend authorization failed: {type(exc).__name__}: {exc}",
                }
            )
            return _dumps(payload)
        if authorization is not None:
            payload["authorization"] = {
                "id": authorization.get("id") or authorization.get("authorization_id"),
                "stage": "frames",
                "estimated_max_usd": float((payload.get("cost") or {}).get("total_usd") or 0.0),
            }
        spec_path = write_swap_spec(
            project_root,
            plan.entity_id,
            new_reference_rel=new_reference_rel,
            frame_ids=plan.frame_ids,
            actor=_actor_id() or "morpheus",
        )
        _publish_project_files([spec_path])
        job: dict[str, Any] | None = None
        enqueue_error = ""
        try:
            from web.sidecar_app import _spawn_pipeline_phase_job

            job = _run_sync(
                _spawn_pipeline_phase_job(
                    "entity_swap",
                    5,
                    display_name=f"Swap {plan.entity_name} in {len(plan.edits)} frame(s)",
                    running_message=f"Swapping {plan.entity_name} into {len(plan.edits)} frame(s)…",
                    completion_message=f"{plan.entity_name} swapped into {len(plan.edits)} frame(s).",
                    retry_targets=[plan.entity_id],
                )
            )
        except Exception as exc:  # noqa: BLE001 - report, never pretend the job exists
            enqueue_error = f"{type(exc).__name__}: {exc}"
            LOGGER.warning("entity_swap_enqueue_failed entity=%s", plan.entity_id, exc_info=True)
        payload.update(
            {
                "ok": job is not None,
                "enqueued": job is not None,
                "job": job,
                "spec": spec_path.relative_to(project_root).as_posix(),
                "error": enqueue_error or None,
                "note": (
                    "The worker edits each frame in place, keeps a pre-swap copy under frames/pre_swap/, "
                    "and the clips on those frames go stale for the next video run."
                ),
            }
        )
        _record("swap_entity", [plan.entity_id, *plan.frame_ids], payload)
        return _dumps(payload)

    def _review_picture(frame_id: str, question: str = "") -> str:
        from pipeline.llm.vision_review import review_picture

        payload = review_picture(project_root, frame_id, question=question, api_key=api_key)
        return _dumps(payload)

    def _publish_project_files(paths: Sequence[Path]) -> None:
        """Make small request files durable so the worker's hydrated tree carries them."""
        async def _publish() -> None:
            if persistence_backend is None:
                return
            await persistence_backend.ensure_project(project_root, include_graph_snapshot=False)
            for target in paths:
                if target.is_file() and _is_within(target, project_root):
                    await persistence_backend.ensure_asset_synced(
                        project_root,
                        target.relative_to(project_root).as_posix(),
                        local_path=target,
                    )

        try:
            _run_sync(_publish())
        except Exception:  # noqa: BLE001 - the worker can still read a local tree
            LOGGER.warning("project_file_publish_failed", exc_info=True)

    def _get_frame_context(frame_id: str) -> str:
        sa = _graph()
        target = str(frame_id or "").strip()
        for picture in sa.pictures():
            if picture.cid == target:
                return _dumps(
                    {
                        **_picture_brief(sa, picture),
                        "fields": picture.fields,
                        "image_prompt": picture.image_prompt,
                        "video_prompt": picture.video_prompt,
                        "sound_prompt": picture.sound_prompt,
                        "dialogue_ids": list(picture.dialogue_ids),
                        "image_artifact": sa.image_artifact(picture.cid),
                        "video_artifact": sa.video_artifact(picture.cid),
                        "references": sa.frame_reference_ids(picture),
                        # The whole slice one edge out: cast colouring, age
                        # physiology, state wardrobe, blocking marks, location,
                        # scene, event, dialogue — what "expected" means here.
                        "context": _picture_context(sa, picture),
                    }
                )
        node = sa.node(target)
        if node is not None:
            return _dumps({"cid": target, "node": _public_node(node), "note": "not a frame or panel"})
        return _dumps({"found": False, "frame_id": target})

    def _search_frames(query: str, scene_id: str | None = None, max_results: int | None = None) -> str:
        sa = _graph()
        words = [w for w in re.findall(r"[a-z0-9']+", str(query or "").lower()) if len(w) > 2]
        limit = max(1, int(max_results or 20))
        hits: list[dict[str, Any]] = []
        for picture in sa.pictures():
            if scene_id and picture.scene_id != scene_id:
                continue
            haystack = " ".join(
                [picture.image_prompt, picture.video_prompt, json.dumps(picture.fields, ensure_ascii=False, default=str)]
            ).lower()
            score = sum(1 for w in words if w in haystack)
            if words and score == 0:
                continue
            hits.append({**_picture_brief(sa, picture), "score": score, "snippet": picture.image_prompt[:240]})
        hits.sort(key=lambda row: (-row["score"], row["cid"]))
        return _dumps({"query": query, "total": len(hits), "frames": hits[:limit]})

    def _find_frames_with_entity(kind: str, entity_id: str, scene_id: str | None = None, max_results: int | None = None) -> str:
        sa = _graph()
        limit = max(1, int(max_results or 50))
        rows = [
            _picture_brief(sa, picture)
            for picture in sa.pictures()
            if (not scene_id or picture.scene_id == scene_id)
            and (entity_id in picture.subjects or picture.location_id == entity_id)
        ]
        return _dumps({"kind": kind, "id": entity_id, "total": len(rows), "frames": rows[:limit]})

    def _get_full_graph_snapshot(max_chars: int | None = None) -> str:
        sa = _graph()
        index = [_node_brief(node) for node in (sa.graph.get("nodes") or []) if isinstance(node, dict)]
        payload = _dumps({"counts": sa.counts(), "nodes": index})
        limit = int(max_chars or 60000)
        if len(payload) > limit:
            payload = payload[:limit] + "\n...[truncated; query_graph_database by node_type for detail]"
        return payload

    def _inventory_media() -> str:
        sa = _graph()
        pictures = [_picture_brief(sa, picture) for picture in sa.pictures()]
        pages = [{"cid": str(page.get("cid") or ""), "available": sa.page_available(str(page.get("cid") or ""))} for page in sa.pages()]
        references = []
        for node in sa.cast() + sa.locations() + sa.props():
            cid = str(node.get("cid") or "")
            references.append({**_node_brief(node), "reference_available": sa.image_available(cid)})
        return _dumps({"pictures": pictures, "pages": pages, "references": references})

    def _list_missing_media() -> str:
        sa = _graph()
        missing_frames = [picture.cid for picture in sa.frames() if not sa.image_available(picture.cid)]
        missing_clips = [picture.cid for picture in sa.frames() if sa.image_available(picture.cid) and not sa.video_available(picture.cid)]
        missing_pages = [str(page.get("cid") or "") for page in sa.pages() if not sa.page_available(str(page.get("cid") or ""))]
        missing_refs = [str(node.get("cid") or "") for node in sa.cast() + sa.locations() + sa.props() if not sa.image_available(str(node.get("cid") or ""))]
        return _dumps({"frames": missing_frames, "clips": missing_clips, "pages": missing_pages, "references": missing_refs})

    def _read_script(max_chars: int | None = None) -> str:
        text = _graph().script_markdown() or ""
        limit = int(max_chars or 40000)
        return text[:limit] + ("\n...[truncated]" if len(text) > limit else "")

    def _grep(pattern: str, path: str = ".", max_results: int | None = None, case_sensitive: bool = False) -> str:
        if not pattern:
            raise ValueError("pattern is required")
        root = _resolve_cwd(path)
        regex = re.compile(pattern, 0 if case_sensitive else re.IGNORECASE)
        limit = max(1, int(max_results or 20))
        matches: list[dict[str, Any]] = []
        files = [root] if root.is_file() else sorted(p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in _TEXT_EXTENSIONS)
        for file_path in files:
            try:
                text = file_path.read_text(encoding="utf-8", errors="replace")
            except Exception:  # noqa: BLE001
                continue
            for line_no, line in enumerate(text.splitlines(), start=1):
                if regex.search(line):
                    matches.append({"path": _rel(file_path), "line": line_no, "text": line.strip()[:300]})
                    if len(matches) >= limit:
                        return _dumps(matches)
        return _dumps(matches)

    def _source_excerpt(query: str, max_results: int | None = None) -> str:
        source_dir = project_root / "source_files"
        base = source_dir if source_dir.is_dir() else project_root
        return _grep(re.escape(str(query or "")), base.relative_to(project_root).as_posix() if base != project_root else ".", max_results)

    def _phase_state() -> str:
        from web.workspace_progress_storyatom import derive_storyatom_status
        from web.workspace_state import load_workspace_state

        state = load_workspace_state(project_root)
        approvals = dict(state.get("approvals") or {})
        derived = derive_storyatom_status(project_root, approvals)
        payload: dict[str, Any] = {"project_id": project_root.name, "approvals": approvals}
        if derived is None:
            payload["status"] = "unknown"
        else:
            payload["status"], payload["active_phase"] = derived[0], derived[1]
        try:
            payload["gate_facts"] = _graph().gate_facts()
        except Exception as exc:  # noqa: BLE001 - facts are advisory here
            payload["gate_facts_error"] = f"{type(exc).__name__}: {exc}"
        return _dumps(payload)

    def _job_status(job_id: str) -> str:
        job = str(job_id or "").strip()
        if not job:
            raise ValueError("job_id is required")
        payload: dict[str, Any] = {"job_id": job, "found": False}
        try:
            from persistence import get_pipeline_jobs_persistence

            persistence = get_pipeline_jobs_persistence()
            getter = getattr(persistence, "get_pipeline_job", None) if persistence is not None else None
            row = _run_sync(getter(project_root.name, job)) if getter else None
            if row:
                job_payload = row.get("payload") if isinstance(row.get("payload"), dict) else {}
                payload = {
                    "job_id": job,
                    "found": True,
                    "job_key": row.get("job_key"),
                    "status": row.get("status"),
                    "progress": job_payload.get("progress") or row.get("progress") or 0,
                    "message": job_payload.get("message") or row.get("message") or "",
                    "failure_cause": job_payload.get("failure_cause"),
                    "result": job_payload.get("result") or row.get("result"),
                }
        except Exception:  # noqa: BLE001 - job polling is best-effort
            LOGGER.debug("pipeline_job_status_unavailable", exc_info=True)
        return _dumps(payload)

    def _list_directory(path: str = ".") -> str:
        target = _resolve_cwd(path)
        if not target.exists():
            raise FileNotFoundError(f"directory not found: {path}")
        if not target.is_dir():
            raise NotADirectoryError(f"not a directory: {path}")
        rows = [f"Directory: {_rel(target)}"]
        for child in sorted(target.iterdir(), key=lambda item: (item.is_file(), item.name.lower())):
            kind = "dir" if child.is_dir() else "file"
            size = child.stat().st_size if child.is_file() else 0
            rows.append(f"{kind}\t{_rel(child)}\t{size}")
        return "\n".join(rows)

    def _read_project_file(path: str, max_chars: int | None = None) -> str:
        target = _resolve_read_path(path)
        if not target.is_file():
            raise FileNotFoundError(f"file not found: {path}")
        if target.suffix.lower() == ".pdf":
            return _read_pdf(path, max_chars=max_chars)
        text = target.read_text(encoding="utf-8", errors="replace")
        limit = int(max_chars or 50000)
        if len(text) > limit:
            text = text[:limit] + f"\n...[truncated {len(text) - limit} chars]"
        return f"Path: {_rel(target)}\n\n{text}"

    def _read_pdf(path: str, start_page: int | None = None, end_page: int | None = None, max_chars: int | None = None) -> str:
        target = _resolve_read_path(path)
        if target.suffix.lower() != ".pdf":
            raise ValueError("read_pdf only supports .pdf files")
        text, page_count = _extract_pdf_text(target, start_page=start_page or 1, end_page=end_page)
        limit = int(max_chars or 50000)
        truncated = len(text) > limit
        header = [f"Path: {_rel(target)}", f"PDF_PAGE_COUNT: {page_count}", f"PAGES_EXTRACTED: {start_page or 1}-{end_page or page_count}"]
        if truncated:
            header.append(f"NOTE: text truncated to {limit} chars; call read_pdf again with a smaller page range.")
        return "\n".join(header) + "\n\n" + text[:limit]

    def _list_stash_versions() -> str:
        backups = list_graph_backups(project_root)
        rows = []
        for index, backup in enumerate(backups):
            try:
                stat = backup.stat()
                rows.append({"version": index, "path": _rel(backup), "bytes": stat.st_size, "saved_at": datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat()})
            except OSError:
                rows.append({"version": index, "path": _rel(backup)})
        return _dumps({"stash": rows})

    def _read_edit_ledger(limit: int | None = None) -> str:
        from pipeline.agent.operations.edit_ledger import read_ledger

        try:
            entries = read_ledger(project_root)
        except TypeError:
            entries = read_ledger(project_root, limit=int(limit or 50))  # type: ignore[call-arg]
        rows = list(entries or [])[-int(limit or 50):]
        return _dumps({"entries": rows})

    # -- writes ------------------------------------------------------------

    def _update_graph_node(node_id: str, updates: dict[str, Any], node_type: str | None = None, reason: str = "") -> str:
        target = str(node_id or "").strip()
        if not isinstance(updates, dict) or not updates:
            raise ValueError("updates must be a non-empty object of fields to merge")
        actor = _actor_id() or "morpheus"
        # ADR-010: the edit is a patch set first, so the worker writes it into
        # Story Atom's store (lock + stale) before the next wave; the
        # projection edit below is what the Studio shows in the meantime.
        ask = propose_story_edit(
            project_root,
            cid=target,
            updates=updates,
            request=reason or f"morpheus edit to {target}",
            actor=actor,
        )
        result = edit_node(project_root, ask.cids[0], updates, reason=reason or f"morpheus edit to {target}", actor=actor)
        edit_receipt = (result.get("edit") or {}) if isinstance(result, dict) else {}
        _publish_graph_edit(
            edit_receipt,
            operation="patch",
            node_type=str((result or {}).get("type") or node_type or "node"),
            node_id=target,
            payload={"updates": updates, "graphAuthority": "story_atom", "askId": ask.ask_id},
            extra_paths=[ask.path],
        )
        _invalidate_graph()
        after = _graph().node(target) or {}
        # StoryAtomGraph.node() returns authored fields hoisted onto the row;
        # tolerate an unflattened reader too so the receipt always reflects
        # the node that was actually persisted.
        nested = after.get("fields") if isinstance(after.get("fields"), dict) else {}
        receipt = {
            key: after[key] if key in after else nested.get(key)
            for key in updates
        }
        landed = all(receipt.get(key) == value for key, value in updates.items())
        payload = {
            "ok": bool(landed),
            "cid": target,
            "changed": sorted(updates),
            "receipt": receipt,
            "impact": (result.get("impact") if isinstance(result, dict) else None) or edit_impact(_graph(), target).to_dict(),
            "backup": edit_receipt.get("backup"),
            "ask_id": ask.ask_id,
            "store_apply": "pending: written into Story Atom's store before the next stage runs, then locked",
            "note": "Edited nodes are stale by hash; their references, frames and clips redraw on the next paid run for that stage.",
        }
        if not landed:
            payload["error"] = "read-after-write did not match the requested fields"
        _record("update_graph_node", [target], payload)
        return _dumps(payload)

    def _update_graph_nodes(patches: list[dict[str, Any]], verify: bool = True) -> str:
        results = []
        for patch in patches or []:
            if not isinstance(patch, dict):
                continue
            try:
                results.append(json.loads(_update_graph_node(str(patch.get("node_id") or ""), dict(patch.get("updates") or {}), patch.get("node_type"))))
            except (GraphEditError, ValueError, FileNotFoundError) as exc:
                results.append({"ok": False, "cid": patch.get("node_id"), "error": str(exc)})
        return _dumps({"ok": all(r.get("ok") for r in results) and bool(results), "results": results})

    def _slug(text: str) -> str:
        return re.sub(r"[^a-z0-9]+", "_", str(text or "").lower()).strip("_")[:40] or uuid.uuid4().hex[:8]

    def _create_graph_node(node_type: str, data: dict[str, Any]) -> str:
        kind = str(node_type or "").strip().lower()
        prefix = _prefix_for(kind)
        if not prefix:
            raise ValueError("node_type is required")
        fields = dict(data or {})
        cid = str(fields.pop("cid", "") or f"{prefix}{_slug(fields.get('name') or fields.get('title') or kind)}")
        edit = create_node(project_root, cid, kind, fields, reason=f"morpheus created {cid}", actor=_actor_id() or "morpheus")
        _publish_graph_edit(
            edit.to_dict(),
            operation="create",
            node_type=kind,
            node_id=cid,
            payload={"fields": fields, "graphAuthority": "story_atom"},
        )
        _invalidate_graph()
        node = _graph().node(cid)
        payload = {"ok": node is not None, "cid": cid, "node": _public_node(node) if node else None, "backup": edit.backup.as_posix()}
        _record("create_graph_node", [cid], payload)
        return _dumps(payload)

    def _delete_graph_node(node_id: str, node_type: str | None = None) -> str:
        target = str(node_id or "").strip()
        edit = delete_node(project_root, target, reason=f"morpheus deleted {target}", actor=_actor_id() or "morpheus")
        _publish_graph_edit(
            edit.to_dict(),
            operation="delete",
            node_type=str(node_type or "node"),
            node_id=target,
            payload={"graphAuthority": "story_atom"},
        )
        _invalidate_graph()
        payload = {"ok": _graph().node(target) is None, "cid": target, "backup": edit.backup.as_posix()}
        _record("delete_graph_node", [target], payload)
        return _dumps(payload)

    def _restore_previous_version(version: int = 0) -> str:
        backups = list_graph_backups(project_root)
        index = int(version or 0)
        if index < 0 or index >= len(backups):
            raise FileNotFoundError(f"no graph backup v{index}; {len(backups)} kept")
        edit = restore_graph_backup(project_root, backups[index])
        _publish_graph_edit(
            edit.to_dict(),
            operation="restore",
            node_type="graph",
            node_id="",
            payload={"restoredFrom": _rel(backups[index]), "graphAuthority": "story_atom"},
        )
        _invalidate_graph()
        payload = {"ok": True, "restored_from": _rel(backups[index]), "edit": edit.to_dict()}
        _record("restore_previous_version", list(edit.changed_cids), payload)
        return _dumps(payload)

    def _write_project_file(path: str, content: str, *, append: bool = False) -> str:
        target = _resolve_write_path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("a" if append else "w", encoding="utf-8") as handle:
            handle.write(str(content or ""))
        return _dumps({"ok": True, "path": _rel(target), "bytes": target.stat().st_size})

    # -- plan ceremony -----------------------------------------------------

    def _apply_operation(operation: dict[str, Any]) -> dict[str, Any]:
        kind = str(operation.get("kind") or operation.get("type") or "").strip().lower()
        if kind in {"update_graph_node", "graph_write"}:
            patches = operation.get("patches")
            if isinstance(patches, list):
                return json.loads(_update_graph_nodes(patches))
            return json.loads(_update_graph_node(str(operation.get("node_id") or ""), dict(operation.get("updates") or {}), operation.get("node_type")))
        if kind in {"create_graph_node", "graph_add"}:
            return json.loads(_create_graph_node(str(operation.get("node_type") or ""), dict(operation.get("data") or {})))
        if kind in {"delete_graph_node", "graph_delete"}:
            return json.loads(_delete_graph_node(str(operation.get("node_id") or ""), operation.get("node_type")))
        if kind in {"swap", "swap_entity", "entity_swap"}:
            return json.loads(
                _swap_entity(
                    str(operation.get("entity_id") or operation.get("node_id") or ""),
                    operation.get("new_reference_rel"),
                    operation.get("frame_ids"),
                )
            )
        if kind in {"render", "regenerate", "run_dirty_media", "dirty_media"}:
            targets = operation.get("targets") or [{"node_type": operation.get("node_type"), "node_id": operation.get("node_id")}]
            ids = [str(t.get("node_id") or t.get("id") or "") for t in targets if isinstance(t, dict)]
            return {
                "ok": True,
                "kind": "render",
                "targets": ids,
                "executed": False,
                "note": (
                    "Renders are executed by the spend-gated pipeline, not by chat. The edited nodes are stale by "
                    "hash, so the Studio's re-run for the affected stage (references, frames, video) redraws exactly these."
                ),
            }
        raise ValueError(f"unsupported operation kind: {kind or 'missing kind'}")

    def _operation_impact(sa: StoryAtomGraph, operation: dict[str, Any]) -> EditImpact:
        ids: list[str] = []
        if isinstance(operation.get("patches"), list):
            ids += [str(p.get("node_id") or "") for p in operation["patches"] if isinstance(p, dict)]
        if operation.get("node_id"):
            ids.append(str(operation["node_id"]))
        for target in operation.get("targets") or []:
            if isinstance(target, dict):
                ids.append(str(target.get("node_id") or target.get("id") or ""))
        impacts = [edit_impact(sa, cid) for cid in ids if cid and sa.node(cid) is not None]
        return _merge_impacts(impacts)

    def _plan_preview(operations: list[dict[str, Any]], request: str = "") -> str:
        sa = _graph()
        ops = [op for op in (operations or []) if isinstance(op, dict)]
        if not ops:
            raise ValueError("operations must be a non-empty list")
        impact = _merge_impacts([_operation_impact(sa, op) for op in ops])
        renders = [op for op in ops if str(op.get("kind") or op.get("type") or "").lower() in {"render", "regenerate", "run_dirty_media", "dirty_media"}]
        cost = _impact_cost(impact) if renders else {"total_usd": 0.0, "credits": 0, "basis": "text-only edits are free"}
        preview_id = "preview_" + uuid.uuid4().hex[:12]
        preview = {
            "preview_id": preview_id,
            "owner_user_id": _actor_id(),
            "request": request,
            "operations": ops,
            "impact": impact.to_dict(),
            "cost": cost,
            "requires_confirmation": True,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        _run_sync(plan_store.save_preview(preview))
        return _dumps(preview)

    def _plan_commit(preview_id: str, idempotency_key: str, confirmed: bool) -> str:
        key = str(idempotency_key or "").strip()
        if not key or len(key) > 200:
            raise ValueError("plan_commit requires an idempotency_key of at most 200 characters")
        if not confirmed:
            return _dumps({"ok": False, "preview_id": preview_id, "error": "plan_commit requires confirmed=true after the user approved the preview"})
        owner_user_id = _actor_id()
        claim = _run_sync(
            plan_store.claim_commit(
                str(preview_id or ""),
                owner_user_id=owner_user_id,
                idempotency_key=key,
            )
        )
        claim_status = str((claim or {}).get("status") or "")
        if claim_status == "replay":
            prior = claim.get("result")
            if not isinstance(prior, dict):
                raise RuntimeError("durable Morpheus replay is missing its result")
            return _dumps(prior)
        if claim_status == "in_progress":
            return _dumps(
                {
                    "ok": False,
                    "preview_id": preview_id,
                    "idempotency_key": key,
                    "status": "committing",
                    "retryable": True,
                    "error": "this plan commit is already in progress",
                }
            )
        if claim_status == "missing":
            raise KeyError(f"unknown preview_id {preview_id!r}; call plan_preview first")
        if claim_status == "forbidden":
            raise PermissionError("preview belongs to a different project user")
        if claim_status != "claimed":
            raise ValueError("preview was already claimed with different commit data")
        preview = _run_sync(
            plan_store.load_preview(
                str(preview_id or ""),
                owner_user_id=owner_user_id,
            )
        )
        if preview is None:
            raise KeyError(f"unknown preview_id {preview_id!r}; call plan_preview first")
        results = []
        for operation in preview["operations"]:
            try:
                results.append(_apply_operation(operation))
            except (GraphEditError, ValueError, KeyError, FileNotFoundError) as exc:
                results.append({"ok": False, "operation": operation, "error": f"{type(exc).__name__}: {exc}"})
        payload = {
            "ok": all(r.get("ok") for r in results) and bool(results),
            "preview_id": preview_id,
            "idempotency_key": key,
            "commit_id": "commit_" + uuid.uuid4().hex[:12],
            "results": results,
            "cost": preview.get("cost"),
        }
        _run_sync(
            plan_store.complete_commit(
                str(preview_id or ""),
                idempotency_key=key,
                result=payload,
            )
        )
        _record("plan_commit", [str(op.get("node_id") or "") for op in preview["operations"]], payload)
        return _dumps(payload)

    # -- workflow ----------------------------------------------------------

    def _approve(gate: str, idempotency_key: str) -> str:
        normalized_gate = str(gate or "").strip().lower()
        key = str(idempotency_key or "").strip()
        if not normalized_gate or not key:
            raise ValueError("gate and idempotency_key are required")
        actor = _actor_id()
        if os.getenv("RAILWAY_ENVIRONMENT_NAME") and not actor:
            raise PermissionError("authenticated actor is required for workflow approval")
        from web.sidecar_app import _continue_workflow_gate

        result = _run_sync(_continue_workflow_gate(project_root.name, normalized_gate))
        payload = {"ok": True, "approved": True, "gate": normalized_gate, "idempotency_key": key, "actor_id": actor, "workspace": result}
        text = _dumps(payload)
        _record("approve", [normalized_gate], payload)
        return text

    def _upload_request(target_type: str, target_id: str, media_kind: str | None = None) -> str:
        kind = str(target_type or "").strip().lower()
        target = str(target_id or "").strip()
        if not kind or not target:
            raise ValueError("target_type and target_id are required")
        if kind in {"cast", "location", "prop", "entity"}:
            if kind != "entity" and _graph().node(target) is None:
                raise FileNotFoundError(f"graph node not found: {kind}:{target}")
            route = f"/api/projects/{project_root.name}/entities/{target}/upload"
        elif kind in {"cover", "project"}:
            route = f"/api/projects/{project_root.name}/cover"
        elif kind in {"frame", "storyboard", "panel"}:
            route = f"/api/projects/{project_root.name}/storyboard/{target}/upload"
        elif kind == "timeline":
            route = f"/api/projects/{project_root.name}/timeline/{target}/upload"
        else:
            raise ValueError("unsupported upload target_type")
        payload = {
            "ok": True,
            "request_id": "upload_" + uuid.uuid4().hex[:16],
            "target_type": kind,
            "target_id": target,
            "media_kind": str(media_kind or "image"),
            "method": "POST",
            "route": route,
            "requirements": {"content_type": "image/*", "binary_upload": True},
            "graph_mutation": False,
        }
        return _dumps(payload)

    def _post_internal_api(route: str, payload: dict[str, Any], timeout: float = 600.0) -> str:
        port = os.environ.get("SW_PORT", "8000").strip() or "8000"
        base = f"http://127.0.0.1:{port}"
        try:
            response = httpx.post(f"{base}{route}", json=payload, headers=usage_job_forward_headers(), timeout=timeout)
            response.raise_for_status()
            return _dumps(response.json())
        except httpx.ConnectError:
            return _dumps({"ok": False, "error": f"Internal API not reachable on {base}."})
        except httpx.TimeoutException:
            return _dumps({"ok": False, "error": f"Internal API call {route} timed out after {timeout:.0f}s; the operation did not commit."})
        except httpx.HTTPStatusError as exc:
            return _dumps({"ok": False, "error": f"Internal API call {route} failed with HTTP {exc.response.status_code}."})

    def _audio_sync_timeline(audio_file_path: str, bpm: float = 120.0, target_chunk_sec: float = 30.0, track_title: str = "Master Track") -> str:
        from pipeline.media.audio_sync import register_master_audio, auto_slice_timeline_audio
        p = Path(audio_file_path).expanduser()
        abs_audio = p.resolve() if p.is_absolute() else (project_root / p).resolve()
        reg = register_master_audio(project_root, abs_audio, bpm=bpm)
        slices = auto_slice_timeline_audio(abs_audio, bpm=bpm, target_composite_sec=target_chunk_sec)
        _record("audio_sync_timeline", [reg.get("track_id", "A1")], {"track": reg, "slices_count": len(slices)})
        return _dumps({
            "status": "synchronized",
            "track": reg,
            "slices_count": len(slices),
            "slices": slices,
            "message": f"Registered master audio to Track A1 and sliced into {len(slices)} bar-aligned chunks.",
        })

    def _compile_30s_composite(target_block_sec: float = 30.0) -> str:
        from pipeline.media.composite_prompt import compile_30s_composite_prompts
        blocks = compile_30s_composite_prompts(project_root, target_block_sec=target_block_sec)
        return _dumps({
            "status": "compiled",
            "blocks_count": len(blocks),
            "blocks": blocks,
            "message": f"Compiled {len(blocks)} continuous 30-second composite blocks with active asset pruning and transitions.",
        })

    def _surgical_video_edit(video_path: str, output_path: str, edit_instruction: str, start_sec: float, end_sec: float, model_id: str = "seedance_2_5", dry_run: bool = False) -> str:
        from pipeline.media.clip_edit import edit_node_clip
        p_in = Path(video_path).expanduser()
        abs_video = p_in.resolve() if p_in.is_absolute() else (project_root / p_in).resolve()
        p_out = Path(output_path).expanduser()
        abs_out = p_out.resolve() if p_out.is_absolute() else (project_root / p_out).resolve()
        res = edit_node_clip(
            abs_video,
            edit_instruction,
            edit_start_sec=start_sec,
            edit_end_sec=end_sec,
            output_path=abs_out,
            model=model_id,
            dry_run=dry_run,
        )
        _record("surgical_video_edit", [str(abs_video.name)], {"result": res})
        return _dumps({
            "status": "edited" if res.get("status") in {"success", "dry_run"} else res.get("status", "completed"),
            "result": res,
            "message": f"Surgical edit applied across [{start_sec}s-{end_sec}s]. Cost reduction: ~{res.get('cost_reduction_percent', 50):.1f}%.",
        })

    def _ingest_dropbox_reference(file_path: str, name: str | None = None, ref_type: str = "cast", target_node_id: str | None = None, always_include: bool = False) -> str:
        from core.visual_references import ingest_user_reference
        p = Path(file_path).expanduser()
        abs_path = p.resolve() if p.is_absolute() else (project_root / p).resolve()
        res = ingest_user_reference(
            project_root,
            abs_path,
            name=name,
            ref_type=ref_type,
            target_node_id=target_node_id,
            always_include=always_include,
        )
        _record("ingest_dropbox_reference", [res.get("id") or target_node_id or "ref"], {"reference": res})
        return _dumps({
            "status": "ingested",
            "reference": res,
            "message": f"Ingested reference '{res.get('name')}' ({ref_type}) and tagged plate.",
        })

    def _check_cover_ingredients() -> str:
        from pipeline.project_cover import check_cover_ingredients as _check
        res = _check(project_root)
        return _dumps(res)

    def _generate_project_cover(
        title: str | None = None,
        tagline: str | None = None,
        visual_prompt: str | None = None,
        aspect_ratio: str = "2:3",
        force_regenerate: bool = True,
    ) -> str:
        from pipeline.project_cover import generate_theatrical_movie_cover as _gen
        res = _gen(
            project_root,
            title=title,
            tagline=tagline,
            visual_prompt=visual_prompt,
            aspect_ratio=aspect_ratio,
            force_regenerate=force_regenerate,
        )
        _record("generate_project_cover", ["reports/project_cover.png"], {"result": res})
        return _dumps(res)

    def _render_catalog_pdf() -> str:
        from pipeline.directing.visual_memory import render_reference_catalog

        return _dumps(render_reference_catalog(project_root))

    def _render_storyboard_pdf() -> str:
        from pipeline.directing.visual_memory import render_storyboard_document

        return _dumps(render_storyboard_document(project_root))

    def _get_shot_continuity(frame_id: str = "") -> str:
        from pipeline.directing.visual_memory import read_shot_continuity

        return _dumps(read_shot_continuity(project_root, frame_id or ""))

    def _tune_frame_anchor(frame_id: str, instruction: str) -> str:
        from pipeline.directing.visual_memory import compose_frame_anchor

        res = compose_frame_anchor(project_root, frame_id, instruction)
        if res.get("status") == "planned":
            _record("tune_frame_anchor", [frame_id], {"plan": res})
        return _dumps(res)

    tool_map: dict[str, Callable[..., Any]] = {
        "get_project_index": lambda **kw: _get_project_index(),
        "query_graph_database": lambda **kw: _query_graph_database(kw["node_type"], kw.get("filters"), kw.get("max_results")),
        "get_graph_node": lambda **kw: _get_graph_node(kw["node_id"], kw.get("node_type")),
        "graph_read": lambda **kw: _get_graph_node(kw["node_id"]),
        "resolve_reference": lambda **kw: _resolve_reference(kw["text"], kw.get("kind")),
        "graph_search": lambda **kw: _resolve_reference(kw["text"], kw.get("kind")),
        "locate_change": lambda **kw: _locate_change(kw["query"]),
        "plan_edit": lambda **kw: _plan_edit(kw.get("request") or "", kw.get("target_refs") or []),
        "estimate_edit_cost": lambda **kw: _estimate_edit_cost(kw.get("node_type"), kw.get("node_id"), kw.get("target_refs"), kw.get("max_frames")),
        "preview_entity_swap": lambda **kw: _preview_entity_swap(kw["entity_id"], kw.get("new_reference_rel"), kw.get("frame_ids")),
        "review_picture": lambda **kw: _review_picture(kw["frame_id"], str(kw.get("question") or "")),
        "swap_entity": lambda **kw: _swap_entity(kw["entity_id"], kw.get("new_reference_rel"), kw.get("frame_ids")),
        "preview_contact_tree": lambda **kw: _preview_contact_tree(kw["entity_id"]),
        "plan_media_edit": lambda **kw: _plan_media_edit(kw.get("entity_id"), kw.get("picture_ids"), kw.get("scene_id")),
        "get_frame_context": lambda **kw: _get_frame_context(kw["frame_id"]),
        "search_frames": lambda **kw: _search_frames(kw["query"], kw.get("scene_id"), kw.get("max_results")),
        "find_frames_with_cast": lambda **kw: _find_frames_with_entity("cast", kw["cast_id"], kw.get("scene_id"), kw.get("max_results")),
        "find_frames_with_entity": lambda **kw: _find_frames_with_entity(kw["kind"], kw["id"], kw.get("scene_id"), kw.get("max_results")),
        "get_full_graph_snapshot": lambda **kw: _get_full_graph_snapshot(kw.get("max_chars")),
        "inventory_media": lambda **kw: _inventory_media(),
        "list_missing_media": lambda **kw: _list_missing_media(),
        "read_script": lambda **kw: _read_script(kw.get("max_chars")),
        "source_excerpt": lambda **kw: _source_excerpt(kw["query"], kw.get("max_results")),
        "phase_state": lambda **kw: _phase_state(),
        "job_status": lambda **kw: _job_status(kw["job_id"]),
        "get_operation_status": lambda **kw: _job_status(kw["job_id"]),
        "list_directory": lambda **kw: _list_directory(kw.get("path") or "."),
        "read_project_file": lambda **kw: _read_project_file(kw["path"], kw.get("max_chars")),
        "read_pdf": lambda **kw: _read_pdf(kw["path"], kw.get("start_page"), kw.get("end_page"), kw.get("max_chars")),
        "grep_project_research": lambda **kw: _grep(kw["pattern"], kw.get("path") or ".", kw.get("max_results"), bool(kw.get("case_sensitive", False))),
        "list_stash_versions": lambda **kw: _list_stash_versions(),
        "read_edit_ledger": lambda **kw: _read_edit_ledger(kw.get("limit")),
        "update_graph_node": lambda **kw: _update_graph_node(kw["node_id"], dict(kw.get("updates") or {}), kw.get("node_type"), str(kw.get("reason") or "")),
        "update_graph_nodes": lambda **kw: _update_graph_nodes(list(kw.get("patches") or []), bool(kw.get("verify", True))),
        "graph_write": lambda **kw: _update_graph_node(kw["node_id"], dict(kw.get("updates") or {})),
        "create_graph_node": lambda **kw: _create_graph_node(kw["node_type"], dict(kw.get("data") or {})),
        "graph_add": lambda **kw: _create_graph_node(kw["node_type"], dict(kw.get("data") or {})),
        "delete_graph_node": lambda **kw: _delete_graph_node(kw["node_id"], kw.get("node_type")),
        "graph_delete": lambda **kw: _delete_graph_node(kw["node_id"]),
        "restore_previous_version": lambda **kw: _restore_previous_version(int(kw.get("version") or 0)),
        "write_project_file": lambda **kw: _write_project_file(kw["path"], kw.get("content") or ""),
        "append_project_file": lambda **kw: _write_project_file(kw["path"], kw.get("content") or "", append=True),
        "plan_preview": lambda **kw: _plan_preview(list(kw.get("operations") or []), str(kw.get("request") or "")),
        "plan_commit": lambda **kw: _plan_commit(kw["preview_id"], kw["idempotency_key"], bool(kw.get("confirmed", False))),
        "approve": lambda **kw: _approve(kw["gate"], kw["idempotency_key"]),
        "upload_request": lambda **kw: _upload_request(kw["target_type"], kw["target_id"], kw.get("media_kind")),
        "audio_sync_timeline": lambda **kw: _audio_sync_timeline(kw["audio_file_path"], float(kw.get("bpm", 120.0)), float(kw.get("target_chunk_sec", 30.0)), str(kw.get("track_title", "Master Track"))),
        "compile_30s_composite": lambda **kw: _compile_30s_composite(float(kw.get("target_block_sec", 30.0))),
        "surgical_video_edit": lambda **kw: _surgical_video_edit(kw["video_path"], kw["output_path"], kw["edit_instruction"], float(kw["start_sec"]), float(kw["end_sec"]), str(kw.get("model_id", "seedance_2_5")), bool(kw.get("dry_run", False))),
        "ingest_dropbox_reference": lambda **kw: _ingest_dropbox_reference(kw["file_path"], kw.get("name"), str(kw.get("ref_type", "cast")), kw.get("target_node_id"), bool(kw.get("always_include", False))),
        "check_cover_ingredients": lambda **kw: _check_cover_ingredients(),
        "render_catalog_pdf": lambda **kw: _render_catalog_pdf(),
        "render_storyboard_pdf": lambda **kw: _render_storyboard_pdf(),
        "get_shot_continuity": lambda **kw: _get_shot_continuity(str(kw.get("frame_id") or "")),
        "tune_frame_anchor": lambda **kw: _tune_frame_anchor(str(kw.get("frame_id") or ""), str(kw.get("instruction") or "")),
        "generate_project_cover": lambda **kw: _generate_project_cover(
            title=kw.get("title"),
            tagline=kw.get("tagline"),
            visual_prompt=kw.get("visual_prompt"),
            aspect_ratio=str(kw.get("aspect_ratio") or "2:3"),
            force_regenerate=bool(kw.get("force_regenerate", True)),
        ),
    }
    tool_map.update(make_media_tools_agent_handlers(project_root=project_root))

    def _update_entity_reference_and_propagate(
        entity_kind: str,
        entity_id: str,
        *,
        updates: dict[str, Any] | None = None,
        reference_edit_prompt: str = "",
        regenerate_reference: bool = False,
        state_tag: str = "",
        propagate: bool = True,
        frame_edit_prompt: str = "",
        scene_id: str | None = None,
        max_frames: int = 24,
        dry_run: bool = False,
    ) -> str:
        sa = _graph()
        target = str(state_tag or entity_id or "").strip()
        owner = sa.node(target)
        if owner is None:
            raise FileNotFoundError(f"graph node not found: {entity_kind}:{target}")
        impact = edit_impact(sa, target)
        frame_ids = [cid for cid in impact.frames + impact.panels if not scene_id or any(p.cid == cid and p.scene_id == scene_id for p in sa.pictures())]
        scoped = frame_ids[: max(0, int(max_frames))]
        report: dict[str, Any] = {
            "ok": False,
            "entity_kind": entity_kind,
            "entity_id": entity_id,
            "target": target,
            "dry_run": bool(dry_run),
            "impact": impact.to_dict(),
            "reference_rerender": "not_performed",
            "reference_status": "would_be_stale_by_hash" if updates else "unchanged",
            "reference_regenerated": False,
            "frames_in_scope": scoped,
            "frames_beyond_max": frame_ids[len(scoped):],
            "frames_edited": [],
            "frames_failed": [],
            "propagated": False,
        }
        unsupported: list[str] = []
        if regenerate_reference or str(reference_edit_prompt or "").strip():
            unsupported.append("reference_media_mutation")
        if propagate or str(frame_edit_prompt or "").strip():
            unsupported.append("frame_propagation")
        if unsupported:
            report.update(
                {
                    "error_code": "paid_media_mutation_unsupported",
                    "unsupported": unsupported,
                    "error": (
                        "This tool does not regenerate reference plates or edit dependent "
                        "frames. Apply graph fields separately, then request the affected "
                        "references/frames/pages stages through the spend-gated workflow."
                    ),
                }
            )
            _record("update_entity_reference_and_propagate", [target], report)
            return _dumps(report)
        if dry_run:
            report["ok"] = True
            report["preview_only"] = True
            return _dumps(report)
        if not updates:
            report.update(
                {
                    "error_code": "no_supported_mutation",
                    "error": "No graph-field updates were supplied.",
                }
            )
            return _dumps(report)
        node_edit = json.loads(
            _update_graph_node(target, dict(updates), entity_kind)
        )
        report["node_edit"] = node_edit
        report["ok"] = bool(node_edit.get("ok"))
        report["reference_status"] = "stale_by_hash"
        report["note"] = (
            "Graph fields landed. No reference or frame media was regenerated; "
            "the affected stages still require a separately authorized run."
        )
        _record("update_entity_reference_and_propagate", [target], report)
        return _dumps(report)

    tool_map["update_entity_reference_and_propagate"] = lambda **kw: _update_entity_reference_and_propagate(
        str(kw.get("entity_kind") or ""),
        str(kw.get("entity_id") or ""),
        updates=kw.get("updates"),
        reference_edit_prompt=str(kw.get("reference_edit_prompt") or ""),
        regenerate_reference=bool(kw.get("regenerate_reference", False)),
        state_tag=str(kw.get("state_tag") or ""),
        propagate=bool(kw.get("propagate", True)),
        frame_edit_prompt=str(kw.get("frame_edit_prompt") or ""),
        scene_id=kw.get("scene_id"),
        max_frames=int(kw.get("max_frames", 24)),
        dry_run=bool(kw.get("dry_run", False)),
    )

    def _execute(name: str, arguments_json: str) -> str:
        if name in blocked_tools:
            raise ValueError(
                f"{name} is not available for this request. Apply a graph edit directly with "
                "update_graph_node (or update_graph_nodes); the preview/commit tools are for costed render work."
            )
        if name not in tool_map:
            raise ValueError(f"unknown tool: {name}")
        try:
            arguments = json.loads(arguments_json) if arguments_json else {}
        except json.JSONDecodeError as exc:
            raise ValueError(f"invalid tool arguments: {exc}") from exc
        if not isinstance(arguments, dict):
            raise ValueError("tool arguments must be a JSON object")
        LOGGER.info("morpheus_tool_call name=%s project_root=%s arg_keys=%s", name, project_root.name, sorted(arguments))
        result = tool_map[name](**arguments)
        return result if isinstance(result, str) else json.dumps(result, ensure_ascii=False, default=str)

    return _execute


__all__ = [
    "_LEGACY_TEXT_PIPELINE_TOOLS",
    "_MUTATING_PROJECT_TOOLS",
    "_PLAN_CEREMONY_TOOLS",
    "build_project_tools",
    "make_project_tool_executor",
]
