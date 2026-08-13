"""Project-scoped client-side tools for Grok agent runners."""

from __future__ import annotations

import json
import logging
import base64
import hashlib
import mimetypes
import os
import re
import shlex
import shutil
import subprocess
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

from core.usage_tracking import usage_job_forward_headers
from pipeline.agent.operations.edit_ledger import append_ledger_entry as _append_ledger_entry
from pipeline.agent.operations.media_tools.revisions import ensure_media_head_local_sync
from pipeline.graph.api import get_frame_context, query_graph
from pipeline.graph.prompt_assembler import assemble_image_prompt, assemble_video_prompt
from pipeline.graph.store import GraphStore
from media.paths import cast_composite_path, frame_image_path, frame_video_path
from web.workspace_api import (
    attach_entity_image,
    create_graph_node,
    delete_graph_node,
    get_graph_node,
    mark_project_file_change,
    patch_graph_node,
    write_context_review_from_graph,
)
from web.workspace_graph_v5 import is_direct_graph, load_graph_v5
from pipeline.video_prompt_projection import build_video_request_projection
from .xai_client import SyncXAIClient, build_prompt_cache_key


_TEXT_EXTENSIONS = {
    ".md",
    ".txt",
    ".json",
    ".yaml",
    ".yml",
    ".csv",
    ".py",
    ".js",
    ".ts",
    ".tsx",
    ".jsx",
    ".html",
    ".css",
    ".sh",
    ".log",
}

_WRITE_ONLY_PROJECT_PREFIXES = (
    "creative_output/",
    "logs/",
    "dispatch/",
    "graph/",
    "frames/",
    "video/",
    "audio/",
    "assets/",
    "cast/",
    "locations/",
    "props/",
)

STORYBOARD_REP_MODEL = "grok-latest"
STORYBOARD_REP_SYSTEM_PROMPT = """\
You are the Morpheus storyboard REP audit lead for a cinematic image pipeline.
You receive up to 8 continuous rendered frame images, frame/manifest facts,
existing deterministic continuity warnings, and the user's requested fix.

Run one structured REP audit:
- Visual continuity pass: inspect the actual images for cast identity,
  wardrobe, pose, location, lighting, prop state, screen geography, and
  whether adjacent frames flow logically.
- Manifest truth pass: compare visible pixels against the frame facts and
  manifest excerpts. The manifest is the source of intent.
- User-request matcher: identify which fixes are explicitly requested by the
  user and which are inferred continuity fixes.
- Anchor selector: choose the most visually consistent anchor image that
  should be used as image2, the continuity reference for image-edit regeneration.
- Edit-prompt compiler: write concise edit prompts that can be passed to an
  image edit tool with the anchor/input image and the target frame reference
  images.
- Sensitivity aggregator: only mark a fix high confidence when it remains
  stable if one visual cue is ambiguous.

Image edit contract:
- image1 is always the target frame image being edited.
- image2 is always the most stable anchor/reference frame image.
- Each edit_prompt must start from "Edit image1" and include the required
  correction plus "maintain complete continuity to reference frame image2."

Return JSON only. Do not mutate the project. Do not claim generation happened.
"""

STORYBOARD_REP_CACHE_KEY = build_prompt_cache_key(
    "morpheus-storyboard-rep-audit",
    STORYBOARD_REP_SYSTEM_PROMPT,
)

STORYBOARD_REP_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "status": {"type": "string"},
        "summary": {"type": "string"},
        "anchor_frame_id": {"type": "string"},
        "user_request_matches": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "frame_id": {"type": "string"},
                    "matched_request": {"type": "string"},
                    "confidence": {"type": "number"},
                    "reason": {"type": "string"},
                },
                "required": ["frame_id", "matched_request", "confidence", "reason"],
            },
        },
        "fixes": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "target_frame_id": {"type": "string"},
                    "source": {"type": "string", "enum": ["user_requested", "rep_inferred", "deterministic_warning"]},
                    "severity": {"type": "string", "enum": ["info", "warn", "hard"]},
                    "issue_type": {"type": "string"},
                    "anchor_frame_id": {"type": "string"},
                    "visual_evidence": {"type": "string"},
                    "manifest_mismatch": {"type": "string"},
                    "edit_prompt": {"type": "string"},
                    "confidence": {"type": "number"},
                },
                "required": [
                    "target_frame_id",
                    "source",
                    "severity",
                    "issue_type",
                    "anchor_frame_id",
                    "visual_evidence",
                    "manifest_mismatch",
                    "edit_prompt",
                    "confidence",
                ],
            },
        },
        "global_notes": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["status", "summary", "anchor_frame_id", "user_request_matches", "fixes", "global_notes"],
}


def _clip_tool_text(value: Any, max_chars: int) -> str:
    text = str(value or "").strip()
    if max_chars <= 0 or len(text) <= max_chars:
        return text
    return text[:max_chars].rstrip() + f"\n...[truncated {len(text) - max_chars} chars]"


def _image_to_data_url(path: Path) -> str:
    mime = mimetypes.guess_type(str(path))[0] or "image/png"
    return f"data:{mime};base64,{base64.b64encode(path.read_bytes()).decode('ascii')}"


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _format_storyboard_edit_prompt(value: Any) -> str:
    prompt = _clip_tool_text(value, 1400)
    if not prompt:
        prompt = "apply the requested visual continuity correction"
    if not prompt.lower().startswith("edit image1"):
        prompt = f"Edit image1: {prompt}"
    if "reference frame image2" not in prompt.lower():
        prompt = prompt.rstrip(" .") + ". Maintain complete continuity to reference frame image2."
    return prompt



_MUTATING_PROJECT_TOOLS = {
    "graph_write",
    "graph_add",
    "graph_delete",
    "plan_commit",
    "approve",
    "upload_request",
    "update_graph_node",
    "update_graph_nodes",
    "update_manifest_frame_blocks",
    "create_graph_node",
    "delete_graph_node",
    "refresh_manifest_projection",
    "sync_context_review_from_graph",
    "apply_rep_fix",
    "edit_skeleton_section",
    "edit_scene_draft",
    "reassemble_creative_output",
    "mark_text_dirty",
    "restore_previous_version",
    "generate_image_with_nanobanana",
    "edit_image_with_nanobanana",
    "generate_video_with_grok",
    "extend_video_with_grok",
    "regenerate_frame_image",
    "regenerate_video_clip",
    "regenerate_cast_composite",
    "regenerate_location_reference",
    "regenerate_prop_reference",
    "write_project_file",
    "append_project_file",
    # Media-Tools surface — chat agent's mutating bindings (slice D + transforms)
    "edit_frame",
    "regenerate_frame",
    "extend_clip",
    "revert_frame",
    "restore_frame_revision",
    "transition_clips",
    "add_frame",
    "run_mass_edit",
    "transform_media",
    # Composite workflow: entity reference refresh + frame propagation
    "update_entity_reference_and_propagate",
    "apply_lineage_edit",
    # Graph-level dirty media workflow (inject → dirty → re-render cascade)
    "list_graph_dirty",
    "preview_dirty_cascade",
    "run_dirty_media",
}


def _morpheus_operation_tool_specs() -> list[dict[str, Any]]:
    """Stable operation names used by the Morpheus conversational surface.

    These are deliberately thin contracts over the existing project tools and
    workflow services. Keeping the names stable lets the prompt library and a
    future MCP adapter use one operation vocabulary without removing the older
    granular names used by current projects.
    """
    return [
        {
            "type": "function",
            "name": "graph_read",
            "description": "Read one graph node or a bounded graph collection through the validated graph API.",
            "parameters": {
                "type": "object",
                "properties": {
                    "node_type": {"type": "string"},
                    "node_id": {"type": "string"},
                    "max_results": {"type": "integer", "minimum": 1},
                },
                "required": ["node_type"],
            },
        },
        {
            "type": "function",
            "name": "graph_search",
            "description": "Search graph nodes, frame text, and relations without mutating the project.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "node_type": {"type": "string"},
                    "max_results": {"type": "integer", "minimum": 1},
                },
                "required": ["query"],
            },
        },
        {
            "type": "function",
            "name": "graph_write",
            "description": "Submit validated graph patch operations; application requires plan_commit confirmation.",
            "parameters": {
                "type": "object",
                "properties": {
                    "operation": {"type": "object"},
                    "expected_graph_hash": {"type": "string"},
                    "idempotency_key": {"type": "string"},
                },
                "required": ["operation"],
            },
        },
        {
            "type": "function",
            "name": "graph_add",
            "description": "Propose creation of one validated cast, location, or prop graph node.",
            "parameters": {
                "type": "object",
                "properties": {
                    "node_type": {"type": "string", "enum": ["cast", "location", "prop"]},
                    "data": {"type": "object"},
                },
                "required": ["node_type", "data"],
            },
        },
        {
            "type": "function",
            "name": "graph_delete",
            "description": "Propose deletion of one validated cast, location, or prop graph node.",
            "parameters": {
                "type": "object",
                "properties": {
                    "node_type": {"type": "string", "enum": ["cast", "location", "prop"]},
                    "node_id": {"type": "string"},
                },
                "required": ["node_type", "node_id"],
            },
        },
        {
            "type": "function",
            "name": "source_excerpt",
            "description": "Read an exact excerpt from a project's frozen normalized source document.",
            "parameters": {
                "type": "object",
                "properties": {
                    "document_id": {"type": "string"},
                    "start": {"type": "integer", "minimum": 0},
                    "end": {"type": "integer", "minimum": 0},
                    "excerpt": {"type": "string"},
                },
                "required": ["document_id"],
            },
        },
        {
            "type": "function",
            "name": "plan_preview",
            "description": "Resolve targets and estimate the downstream impact of a proposed operation without mutation.",
            "parameters": {
                "type": "object",
                "properties": {
                    "request": {"type": "string"},
                    "target_refs": {"type": "array", "items": {"type": "string"}},
                    "operation": {"type": "object"},
                },
                "required": ["target_refs"],
            },
        },
        {
            "type": "function",
            "name": "estimate_edit_cost",
            "description": (
                "Price a proposed edit BEFORE proposing it. Expands the target through the "
                "graph DAG, finds every downstream node that would re-render, and costs each "
                "render lane from the rate card. Returns affected ids plus credits. "
                "Never state a price you did not get from this tool — you cannot estimate "
                "credits yourself. mode='targeted' (default) costs a character/entity swap: "
                "only the frames that actually show the entity. mode='cascade' costs a full "
                "invalidation re-render: every frame in every beat the entity plays in, which "
                "is wider and dearer. Narrow with state_tag to price one wardrobe/age variant "
                "instead of the whole entity."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "node_kind": {
                        "type": "string",
                        "enum": ["entity", "frame", "scene", "beat", "act", "clip", "page", "world", "story"],
                        "description": "Graph kind of the node being edited. Cast, props and locations are all 'entity'.",
                    },
                    "node_id": {"type": "string", "description": "Id of the node being edited."},
                    "mode": {
                        "type": "string",
                        "enum": ["targeted", "cascade"],
                        "description": "targeted = only frames showing the entity; cascade = full invalidation closure.",
                    },
                    "state_tag": {
                        "type": "string",
                        "description": "Restrict to one state variant (e.g. a wardrobe or age state id).",
                    },
                    "scene_id": {"type": "string", "description": "Restrict to one beat/scene."},
                    "max_frames": {
                        "type": "integer",
                        "minimum": 1,
                        "description": "Cap the frames priced; the remainder is reported as deferred.",
                    },
                },
                "required": ["node_kind", "node_id"],
            },
        },
        {
            "type": "function",
            "name": "plan_commit",
            "description": "Apply a previously previewed operation only after explicit confirmation and hash validation.",
            "parameters": {
                "type": "object",
                "properties": {
                    "preview_id": {"type": "string"},
                    "idempotency_key": {"type": "string"},
                    "confirmed": {"type": "boolean"},
                },
                "required": ["preview_id", "idempotency_key", "confirmed"],
            },
        },
        {
            "type": "function",
            "name": "job_status",
            "description": "Read normalized status for a background operation or pipeline job.",
            "parameters": {
                "type": "object",
                "properties": {"job_id": {"type": "string"}},
                "required": ["job_id"],
            },
        },
        {
            "type": "function",
            "name": "phase_state",
            "description": "Read the graph-derived active phase, gate, progress, and blocking state.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
        {
            "type": "function",
            "name": "approve",
            "description": "Approve a workflow gate through the authoritative approval service and ledger.",
            "parameters": {
                "type": "object",
                "properties": {
                    "gate": {"type": "string"},
                    "idempotency_key": {"type": "string"},
                },
                "required": ["gate", "idempotency_key"],
            },
        },
        {
            "type": "function",
            "name": "upload_request",
            "description": "Validate a media-upload target and return the existing authenticated upload route and requirements.",
            "parameters": {
                "type": "object",
                "properties": {
                    "target_type": {"type": "string"},
                    "target_id": {"type": "string"},
                    "media_kind": {"type": "string"},
                },
                "required": ["target_type", "target_id"],
            },
        },
    ]


# The costed-plan ceremony. Correct for work that spends credits; actively
# harmful for a text edit, because `plan_edit` resolves references to FRAMES —
# prose on a world/story/scene/beat node cannot resolve through it, and a
# preview that resolves nothing cannot be committed.
_PLAN_CEREMONY_TOOLS = frozenset({"plan_preview", "plan_commit"})

# Tools that edit the legacy authored-text pipeline: outline_skeleton.md,
# scene_NN_draft.md, creative_output/manifest.md, and the rehydration that
# rebuilds a graph from them. On a direct-graph-v5 project none of those files
# exist — Story Atom authors the graph, and the graph is the truth — so
# offering these to Morpheus there is offering it a way to fail. It is a graph
# agent: it reads the graph, changes the graph, and explains the graph.
_LEGACY_TEXT_PIPELINE_TOOLS = frozenset(
    {
        "edit_skeleton_section",
        "edit_scene_draft",
        "reassemble_creative_output",
        "mark_text_dirty",
        "update_manifest_frame_blocks",
        "refresh_manifest_projection",
    }
)


def build_project_tools(
    *,
    allow_raw_writes: bool = False,
    allow_mutations: bool = True,
    allow_plan_ceremony: bool = True,
    allow_legacy_text_tools: bool = True,
) -> list[dict[str, Any]]:
    """Return JSON-schema tool specs for project-scoped agent execution.

    `allow_raw_writes` (default False): chat-mode operator agent doesn't
    get raw write_project_file / append_project_file tools — it must
    use the structured edit_skeleton_section / edit_scene_draft skill
    wrappers so every change is auto-stashed for restore.

    `allow_mutations` gates every write/regeneration tool. The Morpheus chat
    agent runs read-only until the user confirms a proposed change.

    Pipeline agents (manifest authoring at Phase 1, node-REP at
    Phase 2, etc.) NEED to create files from scratch — outline_skeleton.
    md doesn't exist before Phase 1 runs, so the structured editors
    can't create it. They get allow_raw_writes=True. Live audit caught
    Phase 1 hanging at "outline_skeleton.md missing after skeleton pass"
    because the agent had no way to write it.
    """
    tools: list[dict[str, Any]] = [
        {
            "type": "function",
            "name": "query_graph_database",
            "description": (
                "Query the project's narrative graph like a database using node type and exact-match filters."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "node_type": {"type": "string"},
                    "filters": {"type": "object"},
                    "max_results": {"type": "integer", "minimum": 1},
                },
                "required": ["node_type"],
            },
        },
        {
            "type": "function",
            "name": "get_frame_context",
            "description": (
                "Load the full context packet for a frame, including scene, dialogue, cast states, prop states, and location state."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "frame_id": {"type": "string"},
                },
                "required": ["frame_id"],
            },
        },
        {
            "type": "function",
            "name": "get_full_graph_snapshot",
            "description": (
                "Return the full narrative graph as JSON. Use sparingly because large projects can produce a very large payload."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "max_chars": {"type": "integer", "minimum": 1000},
                },
            },
        },
        {
            "type": "function",
            "name": "query_graph_relations",
            "description": (
                "Traverse graph edges for a node id and return matching related nodes. "
                "Use this when exact-match node queries are not enough."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "start_node": {"type": "string"},
                    "edge_type": {"type": "string"},
                    "direction": {"type": "string", "enum": ["out", "in", "both"]},
                    "max_results": {"type": "integer", "minimum": 1},
                },
                "required": ["start_node"],
            },
        },
        {
            "type": "function",
            "name": "search_frames",
            "description": (
                "Locate which frames an action, event, beat, or moment happens in by keyword-searching every "
                "frame's text: action_summary, shot/background/lighting/emotion descriptions, dialogue, and the "
                "parent scene's text. This is the way to answer unfocused 'where does X happen' / 'which frames "
                "show Y' questions when nothing is selected — pass the user's wording, get back the matching "
                "frames ranked by relevance and ordered by timeline, each with the matched terms, which fields "
                "matched, and a snippet, then drill in with get_frame_context or act with the media tools. "
                "Complements find_frames_with_cast (which scopes by character presence)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Words describing the action/event/moment, e.g. 'the pager warning' or 'rooftop chase'.",
                    },
                    "scene_id": {
                        "type": "string",
                        "description": "Optional beat/scene id to restrict the search to one scene.",
                    },
                    "max_results": {"type": "integer", "minimum": 1},
                },
                "required": ["query"],
            },
        },
        {
            "type": "function",
            "name": "find_frames_with_cast",
            "description": (
                "Mechanically resolve every frame a cast member appears in, ordered by timeline position, "
                "by scanning each frame's cast_visible roster. This is the canonical way to scope a "
                "character-appearance change or a presence-driven rerender across stages 5 and 6: call it "
                "with the cast_id, then feed the returned frame_ids straight into run_mass_edit, edit_frame, "
                "or regenerate_frame. Each frame entry reports its sequence_index, scene_id, per-frame cast "
                "state tag, shot_description, image_path, and whether the rendered image exists locally so "
                "you can plan which frames still need a re-render."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "cast_id": {"type": "string", "description": "Graph cast node id, e.g. cast_mei."},
                    "scene_id": {
                        "type": "string",
                        "description": "Optional beat/scene id to restrict the sweep to one scene.",
                    },
                    "max_results": {"type": "integer", "minimum": 1},
                },
                "required": ["cast_id"],
            },
        },
        {
            "type": "function",
            "name": "find_frames_with_entity",
            "description": (
                "General timeline-ordered presence locator: resolve every frame an entity appears in by kind. "
                "kind=cast (cast_visible), location (location_id), prop (prop_visible), dialogue_speaker (a "
                "speaking cast id or speaker tag in the frame's dialogue), or state_tag (any cast appearing in "
                "that state). Returns frame_ids plus per-frame facts (sequence_index, scene_id, a per-kind "
                "detail, shot_description, image_exists, video_exists). Feed frame_ids into run_mass_edit / "
                "edit_frame / regenerate_frame to scope a sweep. Use this instead of dumping the full graph "
                "when you need the exact frame set for any entity."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "kind": {
                        "type": "string",
                        "enum": ["cast", "location", "prop", "dialogue_speaker", "state_tag"],
                    },
                    "id": {"type": "string", "description": "Entity id (or state tag when kind=state_tag)."},
                    "scene_id": {"type": "string", "description": "Optional beat/scene id to restrict the sweep."},
                    "max_results": {"type": "integer", "minimum": 1},
                },
                "required": ["kind", "id"],
            },
        },
        {
            "type": "function",
            "name": "resolve_reference",
            "description": (
                "Map a natural-language reference to canonical graph id(s) before you act, so you never guess "
                "ids or miss because the user's words differ from graph keys. Handles scene<->beat aliasing "
                "('scene 2' / 'scene_02' -> the beat id), entity name->id for cast/location/prop "
                "(case-insensitive), frame-range expansion ('#8-#10' or 'f_008-f_010' -> the frame_ids), and a "
                "fuzzy 'did you mean' fallback. Returns ranked matches [{id,type,name,score}] and, for ranges, "
                "expanded_frame_ids. Run this first whenever the user names something in prose."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "text": {"type": "string", "description": "The user's phrase, e.g. 'Mei', 'scene 2', '#8-#10'."},
                    "kind": {
                        "type": "string",
                        "description": "Optional filter: cast, location, prop, scene, or frame.",
                    },
                },
                "required": ["text"],
            },
        },
        {
            "type": "function",
            "name": "get_project_index",
            "description": (
                "Cheap orienting table-of-contents for the project: counts (frames/cast/locations/props/scenes/"
                "dialogue), the frame_order, id->name maps for cast/locations/props, the scene->frame-range map, "
                "and a cast->frame-count rollup. Use this to orient before acting instead of pulling the full "
                "graph snapshot. Read-only."
            ),
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
        {
            "type": "function",
            "name": "plan_edit",
            "description": (
                "Read-only PREFLIGHT for a proposed edit. Pass the change you intend (request) and the targets "
                "as references (target_refs) — ids, prose ('scene 2', 'Mei'), explicit 'kind:id' ('cast:cast_mei'), "
                "or ranges ('#8-#10'). It mechanically resolves the exact frame set, reports any references that "
                "did NOT resolve (missing_refs), and returns resolved_frame_ids + a summary describing what would "
                "be touched. Run this BEFORE asking the user to confirm so the approval plan shows a verified "
                "frame list, then feed resolved_frame_ids into the edit tools. It never mutates anything."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "request": {"type": "string", "description": "The change you intend to make."},
                    "target_refs": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "References to resolve: ids, prose, 'kind:id', or ranges.",
                    },
                },
                "required": ["target_refs"],
            },
        },
        {
            "type": "function",
            "name": "verify_edit",
            "description": (
                "Read-only POST-CONDITION check. After an edit/regeneration, pass the frame_ids you changed and "
                "verify_edit re-reads them and confirms the expected fields/media are present, returning "
                "{verified, failed:[{frame_id,reason}], all_ok}. Use it to confirm an edit actually landed "
                "instead of assuming it did. Optional expect: {image:bool (default true), video:bool, "
                "shot_description_contains:str}."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "frame_ids": {"type": "array", "items": {"type": "string"}},
                    "expect": {
                        "type": "object",
                        "description": "Optional expectations: image, video, shot_description_contains.",
                    },
                },
                "required": ["frame_ids"],
            },
        },
        {
            "type": "function",
            "name": "read_edit_ledger",
            "description": (
                "Read the append-only edit ledger (logs/edit_ledger.jsonl) of mutating tool calls so you can "
                "answer 'did this already happen?' or audit recent changes. Returns the most recent entries "
                "(newest last), optionally filtered to a frame_id. Each entry has ts, tool, target_ids, "
                "idempotency_key, commit_id, and result."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "limit": {"type": "integer", "minimum": 1},
                    "frame_id": {"type": "string", "description": "Optional filter to entries touching this frame."},
                },
            },
        },
        {
            "type": "function",
            "name": "get_operation_status",
            "description": (
                "Poll a background operation (e.g. a mass_edit sweep) by job_id and report its "
                "status/progress/message/result from the job store. Use this to follow a long-running sweep "
                "instead of blocking, and to tell the user where it stands. Returns found=false when the job "
                "is unknown or background job persistence is unavailable. Read-only."
            ),
            "parameters": {
                "type": "object",
                "properties": {"job_id": {"type": "string"}},
                "required": ["job_id"],
            },
        },
        {
            "type": "function",
            "name": "get_graph_node",
            "description": (
                "Read a structured graph node by type and id from the project's narrative graph. "
                "Use this when the user is focused on a cast member, location, prop, scene, or frame."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "node_type": {"type": "string"},
                    "node_id": {"type": "string"},
                },
                "required": ["node_type", "node_id"],
            },
        },
        {
            "type": "function",
            "name": "update_manifest_frame_blocks",
            "description": (
                "Patch one or more //:Frames blocks in creative_output/manifest.md, the canonical source "
                "for graph rehydration. Use this as Morpheus's primary write path for frame/storyboard "
                "changes after user confirmation. Each patch targets a /:id frame id and updates or "
                "removes manifest fields such as location, cast_visible, dialogue, "
                "background_visual_description, shot_description, lighting, and emotion."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "patches": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "frame_id": {"type": "string"},
                                "updates": {
                                    "type": "object",
                                    "description": (
                                        "Map manifest field name to replacement value. Scalars become /:field=value. "
                                        "Arrays replace repeated fields and may contain full /:field::tags=value lines. "
                                        "Null removes the field."
                                    ),
                                },
                            },
                            "required": ["frame_id", "updates"],
                        },
                        "minItems": 1,
                    },
                    "verify": {"type": "boolean"},
                },
                "required": ["patches"],
            },
        },
        {
            "type": "function",
            "name": "update_graph_node",
            "description": (
                "Patch one canonical graph node with nested field updates. This is the current-schema "
                "edit path for manifest/frame/entity details. It refreshes the project_manifest.json "
                "projection and marks the right downstream phase dirty so generated media can rehydrate."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "node_type": {
                        "type": "string",
                        "description": (
                            "Graph node class. Clothes use state. Hair/body use age. "
                            "Identity uses cast. Also: location, prop, frame, beat, scene."
                        ),
                    },
                    "node_id": {"type": "string"},
                    "updates": {
                        "type": "object",
                        "description": "Nested JSON object to merge into the node, e.g. {\"shot_description\":\"...\"} or {\"identity\":{\"hair\":\"...\"}}.",
                    },
                },
                "required": ["node_type", "node_id", "updates"],
            },
        },
        {
            "type": "function",
            "name": "update_graph_nodes",
            "description": (
                "Patch multiple canonical graph nodes as one verified operation. Use this for frame ranges "
                "or multi-item visual edits, e.g. frames #8-#10. Resolve every target id first, include one "
                "patch per target, and this tool refreshes project_manifest.json once after all patches."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "patches": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "node_type": {"type": "string"},
                                "node_id": {"type": "string"},
                                "updates": {
                                    "type": "object",
                                    "description": "Nested JSON object to merge into this node.",
                                },
                            },
                            "required": ["node_type", "node_id", "updates"],
                        },
                        "minItems": 1,
                    },
                    "verify": {
                        "type": "boolean",
                        "description": "When true, read back each patched node and return the changed fields.",
                    },
                },
                "required": ["patches"],
            },
        },
        {
            "type": "function",
            "name": "create_graph_node",
            "description": (
                "Create a new cast, location, or prop node from operator-provided details. "
                "Use only when the user explicitly asks to add a missing entity."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "node_type": {"type": "string", "enum": ["cast", "location", "prop"]},
                    "data": {
                        "type": "object",
                        "description": "Entity payload with at least name and optional description/metadata.",
                    },
                },
                "required": ["node_type", "data"],
            },
        },
        {
            "type": "function",
            "name": "delete_graph_node",
            "description": (
                "Delete a cast, location, or prop node when the user explicitly asks for removal. "
                "This refuses if existing frame/dialogue references would become invalid."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "node_type": {"type": "string", "enum": ["cast", "location", "prop"]},
                    "node_id": {"type": "string"},
                },
                "required": ["node_type", "node_id"],
            },
        },
        {
            "type": "function",
            "name": "refresh_manifest_projection",
            "description": (
                "Reload the canonical graph, save it, and refresh project_manifest.json plus flat projections. "
                "Use after graph edits when the user asks to rehydrate or when UI cards look stale."
            ),
            "parameters": {"type": "object", "properties": {}},
        },
        {
            "type": "function",
            "name": "sync_context_review_from_graph",
            "description": (
                "Write source_files/context_review.md from the current graph entity notes. "
                "Use when user-provided entity edits should be carried into a future script rebuild."
            ),
            "parameters": {"type": "object", "properties": {}},
        },
        {
            "type": "function",
            "name": "audit_storyboard_continuity",
            "description": (
                "Run the full Morpheus storyboard REP audit. It inspects up to 8 continuous rendered "
                "frame images with grok-4-1-fast-reasoning, compares them to manifest/frame facts and "
                "the user's requested fix, chooses the most consistent anchor image, and returns a "
                "fix list that primes Morpheus for targeted manifest patches or image-edit regeneration. "
                "Also includes deterministic continuity warnings as fallback context."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "scene_id": {
                        "type": "string",
                        "description": "Optional scene id to limit the audit, e.g. scene_01.",
                    },
                    "frame_ids": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": (
                            "Optional focused frame ids or selected timeline frames. The audit keeps "
                            "their graph order and caps the continuous image window at 8 frames."
                        ),
                    },
                    "user_request": {
                        "type": "string",
                        "description": "The user's requested fix, so the REP pass can identify explicit asks versus inferred fixes.",
                    },
                    "max_frames": {"type": "integer", "minimum": 1, "maximum": 8},
                    "max_issues": {"type": "integer", "minimum": 1},
                },
            },
        },
        {
            "type": "function",
            "name": "inventory_media",
            "description": (
                "Read-only product inventory of every reference socket (cast base, age, state, location, "
                "sublocation, prop) and whether its plate exists on disk. Use this to answer 'what media "
                "does this project have?' before tailoring or regenerating. Never mutates. Prefer "
                "list_missing_media when the user only wants holes. For one wardrobe/state plate, follow "
                "up with plan_media_edit."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "kind": {
                        "type": "string",
                        "enum": ["base", "age", "state", "location", "subloc", "prop"],
                        "description": "Optional filter to one socket kind.",
                    },
                    "max_rows": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": 200,
                        "description": "Cap on returned rows (default 80). The counts still cover the full set.",
                    },
                },
            },
        },
        {
            "type": "function",
            "name": "list_missing_media",
            "description": (
                "Read-only backward-fill list: every reference socket whose plate is missing. This is the "
                "product hole list. Empty STATE sockets (base exists, wardrobe plate does not) appear here. "
                "Use plan_media_edit on a state_ id, then update_entity_reference_and_propagate with "
                "state_tag + regenerate_reference to fill one hole without redrawing the cast base."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "kind": {
                        "type": "string",
                        "enum": ["base", "age", "state", "location", "subloc", "prop"],
                        "description": "Optional filter to one socket kind.",
                    },
                    "max_rows": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": 200,
                    },
                },
            },
        },
        {
            "type": "function",
            "name": "preview_contact_tree",
            "description": (
                "Read-only contact tree for one entity: ages/states/sublocs, pictures (frames/panels), "
                "and pages that name it. Use this when the user edits an earlier phase or wants to "
                "change/remove a cast — it is the walk-forward list to current media. Never mutates."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "entity_id": {
                        "type": "string",
                        "description": "cast_, xtr_, loc_, subloc_, state_, or prop_ cid.",
                    },
                },
                "required": ["entity_id"],
            },
        },
        {
            "type": "function",
            "name": "plan_lineage_edit",
            "description": (
                "Read-only plan for changing, replacing, or removing an entity down the contact tree. "
                "replace rewires pictures to replacement_id. remove strips them and drops ages/states. "
                "change means a look/detail edit (use update_entity_reference_and_propagate). "
                "Does not spend. After confirm, apply_lineage_edit then regen affected pictures."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "entity_id": {"type": "string"},
                    "action": {
                        "type": "string",
                        "enum": ["change", "replace", "remove"],
                    },
                    "replacement_id": {
                        "type": "string",
                        "description": "Required for replace — the cast who takes their place.",
                    },
                },
                "required": ["entity_id", "action"],
            },
        },
        {
            "type": "function",
            "name": "apply_lineage_edit",
            "description": (
                "Enact a replace or remove down the contact tree: rewire or strip every picture that "
                "names the entity, drop their ages/states on remove, then report what to regen. "
                "Do NOT use delete_graph_node for a cast who still appears in frames — that tool refuses. "
                "This is the walk-forward path. Confirm first. Then regen the patched pictures."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "entity_id": {"type": "string"},
                    "action": {
                        "type": "string",
                        "enum": ["replace", "remove"],
                    },
                    "replacement_id": {"type": "string"},
                },
                "required": ["entity_id", "action"],
            },
        },
        {
            "type": "function",
            "name": "locate_change",
            "description": (
                "Walk the WHOLE graph and name the node that actually owns this change. "
                "Clothes/coats/dresses/outfits/shoes/hats live on state_ wardrobe — never on the cast_. "
                "Hair/body live on age_. Name/eyes live on cast_. Call this BEFORE update_graph_node "
                "whenever the user names a look, garment, or person. Pass their words as query. "
                "Never mutates."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "The user's words, e.g. 'Wren should be wearing a longer coat'.",
                    },
                    "entity_id": {
                        "type": "string",
                        "description": "Optional cast_ / xtr_ id if already resolved.",
                    },
                },
                "required": ["query"],
            },
        },
        {
            "type": "function",
            "name": "plan_media_edit",
            "description": (
                "Read-only plan for editing or regenerating one piece of media. Pass a state_ id to see "
                "wardrobe, whether the plate exists, which frames/panels show it, and the exact "
                "update_entity_reference_and_propagate arguments (state_tag, regenerate_reference). "
                "Does not spend. Confirm with the user before calling the mutating tool."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "state_id": {
                        "type": "string",
                        "description": "A state_ cid, e.g. state_mei_bridal_flowering.",
                    },
                    "item": {
                        "type": "string",
                        "description": "Optional spend-planner item id (cast:cast_mei:base) when not a state.",
                    },
                },
            },
        },
        {
            "type": "function",
            "name": "audit_project",
            "description": (
                "Read-only whole-project QA scan. Runs the deterministic continuity/asset checks across "
                "EVERY timeline frame (no LLM, no mutation, fast) and returns a ranked report: counts by "
                "severity (hard/warn/info), by issue type, and by scene, plus the affected frame ids, a "
                "summary line, and repair hints. Checks frame images, rendered video clips (only once the "
                "project has clips), shot descriptions, dangling cast/location refs, unknown cast states, "
                "frame-prompt cast drift, and adjacent cast/location continuity jumps. Use this to answer "
                "'what needs fixing across the project?' before deciding what to edit; it never changes "
                "anything. For a deep image-level look at a specific window, follow up with "
                "audit_storyboard_continuity on the flagged frame ids."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "scene_id": {
                        "type": "string",
                        "description": "Optional scene/beat id to limit the scan, e.g. scene_01.",
                    },
                    "max_issues": {
                        "type": "integer",
                        "minimum": 1,
                        "description": "Cap on collected issues (default 1000 — effectively whole-project).",
                    },
                },
            },
        },
        {
            "type": "function",
            "name": "apply_rep_fix",
            "description": (
                "Apply a single REP-audit fix as a localized media edit anchored to the target "
                "frame's original contact-point image (and an optional anchor frame for visual "
                "continuity). Records the fix as a discrete entry in graph/fix_log.jsonl and patches "
                "ONLY the target frame's image pointer. Does NOT trigger graph rehydration or "
                "materialize_all — use this instead of update_graph_nodes + refresh_manifest_projection "
                "for every item emitted by audit_storyboard_continuity."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "target_frame_id": {
                        "type": "string",
                        "description": "Frame whose image should be edited or regenerated.",
                    },
                    "edit_prompt": {
                        "type": "string",
                        "description": "Edit instruction. For mode=edit it is sent to Nano Banana with image1=target, image2=anchor.",
                    },
                    "anchor_frame_id": {
                        "type": "string",
                        "description": "Optional anchor frame whose composed image is used as image2 for continuity reference.",
                    },
                    "source": {
                        "type": "string",
                        "enum": ["user_requested", "rep_inferred", "deterministic_warning"],
                    },
                    "severity": {"type": "string", "enum": ["info", "warn", "hard"]},
                    "issue_type": {
                        "type": "string",
                        "description": "Tag from the REP audit (e.g. adjacent_cast_continuity_jump, frame_image_missing_or_unresolved).",
                    },
                    "mode": {
                        "type": "string",
                        "enum": ["edit", "regenerate"],
                        "description": "edit = Nano Banana image edit anchored to current image; regenerate = full re-render of the frame.",
                    },
                    "seed": {"type": "integer"},
                },
                "required": ["target_frame_id", "edit_prompt"],
            },
        },
        {
            "type": "function",
            "name": "list_directory",
            "description": (
                "List files and subdirectories relative to the project root. "
                "Reads are confined to this project's sandbox — repo paths are not accessible."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Project-relative path. Defaults to '.'",
                    }
                },
            },
        },
        {
            "type": "function",
            "name": "read_project_file",
            "description": (
                "Read a text file inside this project's sandbox (creative_output/, graph/, "
                "logs/, frames/, etc.). Repo source code, agent prompts, and any path "
                "outside the project are not accessible. For PDFs, use read_pdf instead."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "start_line": {"type": "integer", "minimum": 1},
                    "end_line": {"type": "integer", "minimum": 1},
                    "max_chars": {"type": "integer", "minimum": 1},
                },
                "required": ["path"],
            },
        },
        {
            "type": "function",
            "name": "read_pdf",
            "description": (
                "Extract text from a PDF in source_files/. Use repeated calls over page "
                "ranges to read the full document."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "start_page": {"type": "integer", "minimum": 1},
                    "end_page": {"type": "integer", "minimum": 1},
                    "max_chars": {"type": "integer", "minimum": 1},
                },
                "required": ["path"],
            },
        },
        {
            "type": "function",
            "name": "edit_skeleton_section",
            "description": (
                "Replace one tagged section in creative_output/outline_skeleton.md. "
                "Use this for narrative source-of-truth edits to CAST, LOCATION, PROP, SCENE, STAGING, or STORY_FOUNDATION blocks."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "section_type": {
                        "type": "string",
                        "enum": ["cast", "location", "prop", "scene_spec", "staging", "story_foundation"],
                    },
                    "entity_id": {
                        "type": "string",
                        "description": "ID or scene number to find, e.g. cast_mei, loc_library, prop_book, scene_03, or 3.",
                    },
                    "new_content": {"type": "string"},
                },
                "required": ["section_type", "entity_id", "new_content"],
            },
        },
        {
            "type": "function",
            "name": "edit_scene_draft",
            "description": (
                "Edit creative_output/scenes/scene_NN_draft.md. Provide new_content for the fully edited draft. "
                "If new_content is omitted, the edit instructions are appended as a structured Morpheus edit note."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "scene_number": {"type": "integer", "minimum": 1},
                    "edit_instructions": {"type": "string"},
                    "target_section": {
                        "type": "string",
                        "enum": ["full", "opening", "dialogue", "staging", "closing"],
                    },
                    "new_content": {"type": "string"},
                },
                "required": ["scene_number", "edit_instructions"],
            },
        },
        {
            "type": "function",
            "name": "reassemble_creative_output",
            "description": (
                "Rebuild creative_output/creative_output.md from sorted creative_output/scenes/scene_NN_draft.md files."
            ),
            "parameters": {
                "type": "object",
                "properties": {},
            },
        },
        {
            "type": "function",
            "name": "mark_text_dirty",
            "description": (
                "Mark a creative text path dirty so Phase 3+ is invalidated and the graph rehydrates from the changed text."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "rel_path": {
                        "type": "string",
                        "description": "Project-relative text path, e.g. creative_output/outline_skeleton.md.",
                    },
                },
                "required": ["rel_path"],
            },
        },
        {
            "type": "function",
            "name": "list_stash_versions",
            "description": (
                "List every prior-version snapshot in the project's morpheus stash "
                "(creative_output/.morpheus_stash/). Each tracked file keeps at most 2 prior "
                "versions: v0 = most recent prior, v1 = the one before that. Use this to find "
                "what is restorable before calling restore_previous_version."
            ),
            "parameters": {"type": "object", "properties": {}},
        },
        {
            "type": "function",
            "name": "restore_previous_version",
            "description": (
                "Restore a prior-version snapshot of an outline or scene-draft file from the "
                "morpheus stash. Stashes the current contents first so the restore is itself "
                "reversible. After restoring, call mark_text_dirty + reassemble_creative_output "
                "if you want the graph to rehydrate from the restored text."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "rel_path": {
                        "type": "string",
                        "description": "Project-relative path of the file to restore (e.g. creative_output/outline_skeleton.md).",
                    },
                    "version": {
                        "type": "integer",
                        "description": "Stash version: 0 = most recent prior, 1 = the one before. Defaults to 0.",
                    },
                },
                "required": ["rel_path"],
            },
        },
        {
            "type": "function",
            "name": "grep_project_research",
            "description": (
                "Search project and support files for text matches. Use this for fast research across prompts, reports, logs, and creative output."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "pattern": {"type": "string"},
                    "path": {"type": "string"},
                    "max_results": {"type": "integer", "minimum": 1},
                    "case_sensitive": {"type": "boolean"},
                },
                "required": ["pattern"],
            },
        },
        {
            "type": "function",
            "name": "generate_image_with_nanobanana",
            "description": (
                "Generate a new image through the Nano Banana chain with optional reference images."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "prompt": {"type": "string"},
                    "output_path": {"type": "string"},
                    "size": {"type": "string"},
                    "seed": {"type": "integer"},
                    "reference_images": {"type": "array", "items": {"type": "string"}},
                    "image_search": {"type": "boolean"},
                    "google_search": {"type": "boolean"},
                },
                "required": ["prompt", "output_path"],
            },
        },
        {
            "type": "function",
            "name": "edit_image_with_nanobanana",
            "description": (
                "Edit an existing image through the Nano Banana edit chain."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "input_path": {"type": "string"},
                    "prompt": {"type": "string"},
                    "output_path": {"type": "string"},
                    "size": {"type": "string"},
                    "seed": {"type": "integer"},
                    "image_search": {"type": "boolean"},
                    "google_search": {"type": "boolean"},
                },
                "required": ["input_path", "prompt", "output_path"],
            },
        },
        {
            "type": "function",
            "name": "generate_video_with_grok",
            "description": "Generate a video clip from a frame image using Grok video on Replicate.",
            "parameters": {
                "type": "object",
                "properties": {
                    "image_path": {"type": "string"},
                    "prompt": {"type": "string"},
                    "output_path": {"type": "string"},
                    "dialogue_text": {"type": "string"},
                    "duration": {"type": "integer", "minimum": 1, "maximum": 10},
                    "frame_id": {"type": "string"},
                },
                "required": ["image_path", "prompt", "output_path"],
            },
        },
        {
            "type": "function",
            "name": "extend_video_with_grok",
            "description": "Extend an existing video clip using Grok video extension on Replicate.",
            "parameters": {
                "type": "object",
                "properties": {
                    "video_path": {"type": "string"},
                    "output_path": {"type": "string"},
                    "prompt": {"type": "string"},
                    "duration": {"type": "integer", "minimum": 1, "maximum": 10},
                },
                "required": ["video_path", "output_path"],
            },
        },
        {
            "type": "function",
            "name": "list_graph_dirty",
            "description": (
                "List the graph-v5 dirty ledger (what needs media rework after injects/edits). "
                "Each row names dirty kind (entity/frame/clip/page), target id, reason, and the "
                "render operation that would rebuild it. Call this after update_graph_node to "
                "preview cascade, then run_dirty_media to spend only on those targets."
            ),
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
        {
            "type": "function",
            "name": "preview_dirty_cascade",
            "description": (
                "Plan the dirty cascade for one graph node WITHOUT writing the ledger or spending. "
                "Use before committing a user edit to show what media would re-run "
                "(e.g. cast → frames → clips)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "kind": {
                        "type": "string",
                        "description": "Dirty kind or node type: entity|cast|prop|location|frame|clip|page|scene|beat",
                    },
                    "target_id": {"type": "string"},
                    "reason": {"type": "string"},
                },
                "required": ["kind", "target_id"],
            },
        },
        {
            "type": "function",
            "name": "run_dirty_media",
            "description": (
                "Execute the media rebuild tree for current graph.dirty in cascade order: "
                "entity references → frames → clips → pages. Uses dirty_only + explicit target "
                "lists so nothing unscoped can spend. Prefer after update_graph_node / injects; "
                "requires a costed approval / spend grant path for live provider work when "
                "configured. Optional kinds filters to a subset (e.g. only entity)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "kinds": {
                        "type": "array",
                        "items": {
                            "type": "string",
                            "enum": ["entity", "frame", "clip", "page", "cast", "prop", "location"],
                        },
                        "description": "Optional filter of dirty kinds to run",
                    },
                },
                "required": [],
            },
        },
        {
            "type": "function",
            "name": "regenerate_frame_image",
            "description": (
                "Rebuild a frame image from the current graph-assembled prompt, persist the prompt JSON, "
                "generate the image, and update graph + manifest asset pointers."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "frame_id": {"type": "string"},
                    "force": {"type": "boolean"},
                },
                "required": ["frame_id"],
            },
        },
        {
            "type": "function",
            "name": "regenerate_video_clip",
            "description": (
                "Rebuild a frame video clip from the current graph-assembled video prompt, persist the prompt JSON, "
                "generate the clip, and update graph + manifest asset pointers."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "frame_id": {"type": "string"},
                    "duration": {"type": "integer", "minimum": 2, "maximum": 10},
                    "force": {"type": "boolean"},
                },
                "required": ["frame_id"],
            },
        },
        {
            "type": "function",
            "name": "regenerate_cast_composite",
            "description": (
                "Rebuild a cast member's composite portrait (the canonical reference image used by every "
                "frame). Pulls the current identity, state variants, media style, and world-era fields "
                "from the graph, runs the composite prompt assembler, generates the "
                "image, and writes the new path back onto the cast graph node. Use this after edits to "
                "the cast wardrobe text so the visual matches the new description without waiting for a "
                "full Phase 4 rerun."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "cast_id": {"type": "string"},
                    "force": {"type": "boolean"},
                },
                "required": ["cast_id"],
            },
        },
        {
            "type": "function",
            "name": "regenerate_location_reference",
            "description": (
                "Rebuild a location's canonical reference image from its LocationPromptNode/current graph "
                "description, world-era fields, media style, and directional-view logic. Writes the new path "
                "back onto the location node."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "location_id": {"type": "string"},
                    "force": {"type": "boolean"},
                },
                "required": ["location_id"],
            },
        },
        {
            "type": "function",
            "name": "regenerate_prop_reference",
            "description": (
                "Rebuild a prop's canonical reference image from its PropPromptNode/current graph description, "
                "world-era fields, media style, and state/use fields. Writes the new path back onto the prop node."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "prop_id": {"type": "string"},
                    "force": {"type": "boolean"},
                },
                "required": ["prop_id"],
            },
        },
    ]
    if allow_raw_writes:
        tools.extend([
            {
                "type": "function",
                "name": "write_project_file",
                "description": (
                    "Write a file in the project sandbox. Overwrites if it exists, "
                    "creates intermediate directories. Use this for outputs that "
                    "the structured editors don't cover — outline_skeleton.md, scene "
                    "draft initial creation, manifest writes. The chat-mode operator "
                    "agent does NOT have this tool; only pipeline agents do."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {
                            "type": "string",
                            "description": "Project-relative path.",
                        },
                        "content": {
                            "type": "string",
                            "description": "Full file contents.",
                        },
                    },
                    "required": ["path", "content"],
                },
            },
            {
                "type": "function",
                "name": "append_project_file",
                "description": (
                    "Append text to a project-sandbox file. Creates the file if "
                    "missing. Pipeline-agent only."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string"},
                        "content": {"type": "string"},
                    },
                    "required": ["path", "content"],
                },
            },
        ])
    tools.append(
        {
            "type": "function",
            "name": "update_entity_reference_and_propagate",
            "description": (
                "THE workflow tool for asset-change requests: update a cast/location/prop "
                "reference and apply the change to every frame that shows it, in one call. "
                "Steps it performs: (1) optional graph-node field updates, (2) reference image "
                "refresh — either an edit of the current reference (reference_edit_prompt) or a "
                "full regeneration from the assembled prompt (regenerate_reference=true), "
                "(3) find all frames showing the entity (optionally filtered to one state_tag or "
                "scene_id), (4) edit each frame's head image with the refreshed reference attached "
                "as a model input. Use dry_run=true first when the user has not confirmed scope; "
                "it returns the matched frames without changing anything. Prefer this over hand-"
                "chaining update_graph_node + regenerate_cast_composite + find_frames_with_entity "
                "+ edit_frame."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "entity_kind": {"type": "string", "enum": ["cast", "location", "prop"]},
                    "entity_id": {"type": "string"},
                    "updates": {
                        "type": "object",
                        "description": "Optional graph-node field updates applied before the media refresh.",
                    },
                    "reference_edit_prompt": {
                        "type": "string",
                        "description": "Edit instruction applied to the CURRENT reference image (e.g. 'change the rain slicker from yellow to bright orange').",
                    },
                    "regenerate_reference": {
                        "type": "boolean",
                        "description": "Regenerate the reference from the graph-assembled prompt instead of editing the current image. Use after updates changed the node's appearance fields.",
                    },
                    "state_tag": {
                        "type": "string",
                        "description": (
                            "A state_ id (e.g. state_mei_bridal_flowering). "
                            "With regenerate_reference=true this redraws THAT state plate only, "
                            "not the cast base. Propagation then touches only frames showing this state."
                        ),
                    },
                    "scene_id": {"type": "string", "description": "Restrict propagation to one beat/scene."},
                    "propagate": {"type": "boolean", "description": "Set false to only refresh the reference without touching frames."},
                    "frame_edit_prompt": {
                        "type": "string",
                        "description": "Instruction for the per-frame edits. Defaults to matching the entity to the attached updated reference.",
                    },
                    "max_frames": {"type": "integer", "minimum": 1, "maximum": 60},
                    "dry_run": {"type": "boolean"},
                },
                "required": ["entity_kind", "entity_id"],
            },
        }
    )

    # Media-Tools surface (slice D): append read + mutating bindings for
    # the chat agent. The mutating subset is gated by allow_mutations
    # below — read tools stay regardless.
    from pipeline.llm.media_tools_agent import build_media_tools_agent_tools
    tools.extend(build_media_tools_agent_tools())
    tools.extend(_morpheus_operation_tool_specs())
    if not allow_mutations:
        tools = [tool for tool in tools if str(tool.get("name") or "") not in _MUTATING_PROJECT_TOOLS]
    if not allow_plan_ceremony:
        tools = [tool for tool in tools if str(tool.get("name") or "") not in _PLAN_CEREMONY_TOOLS]
    if not allow_legacy_text_tools:
        tools = [
            tool
            for tool in tools
            if str(tool.get("name") or "") not in _LEGACY_TEXT_PIPELINE_TOOLS
        ]
    return tools


def make_project_tool_executor(
    *,
    project_root: Path,
    repo_root: Path,
    skills_dir: Path,
    api_key: str | None = None,
    blocked_tools: frozenset[str] = frozenset(),
) -> Any:
    """Create a callable that executes project-scoped tool requests.

    ``blocked_tools`` names tools this caller withheld from the offered spec.
    They must be refused HERE too, because leaving a tool out of the spec is
    not enforcement: the model can still name it from memory or from the system
    prompt, and the executor's tool map contains every tool regardless of what
    was offered.

    Observed live on a timeline gate: `plan_commit` was withheld from the spec
    for a pre-approved edit and the model called it anyway — m_core.md lists it
    by name — so the executor ran it and the edit died on
    `KeyError: 'preview_id'`. Withholding the menu while leaving the kitchen
    open just moves the failure.
    """
    project_root = project_root.resolve()
    repo_root = repo_root.resolve()
    skills_dir = skills_dir.resolve()
    preview_store: dict[str, dict[str, Any]] = {}
    idempotency_results: dict[str, str] = {}

    def _resolve_read_path(raw_path: str) -> Path:
        if not raw_path:
            raise ValueError("path is required")
        candidate = Path(raw_path).expanduser()
        if candidate.is_absolute():
            resolved = candidate.resolve()
            if _is_within(resolved, project_root):
                return resolved
            raise ValueError(f"read path escapes project sandbox: {raw_path}")

        direct_project = (project_root / candidate).resolve()
        if _is_within(direct_project, project_root):
            return direct_project
        raise ValueError(f"read path escapes project sandbox: {raw_path}")

    def _resolve_write_path(raw_path: str) -> Path:
        if not raw_path:
            raise ValueError("path is required")
        candidate = Path(raw_path)
        if candidate.is_absolute():
            resolved = candidate.resolve()
            if _is_within(resolved, project_root):
                return resolved
            raise ValueError(f"write path escapes project root: {raw_path}")

        normalized = candidate.as_posix().lstrip("./")
        if normalized and not normalized.startswith(_WRITE_ONLY_PROJECT_PREFIXES):
            raise ValueError(
                "writes are only allowed inside project output folders: "
                f"{normalized}"
            )
        resolved = (project_root / normalized).resolve()
        if not _is_within(resolved, project_root):
            raise ValueError(f"write path escapes project root: {raw_path}")
        return resolved

    def _resolve_cwd(raw_path: str | None) -> Path:
        if not raw_path:
            return project_root
        path = _resolve_read_path(raw_path)
        if path.is_file():
            return path.parent
        return path

    def _backend_base_url() -> str:
        port = os.environ.get("SW_PORT", "8000").strip() or "8000"
        return f"http://127.0.0.1:{port}"

    def _load_graph_store() -> Any:
        store = GraphStore(project_root)
        if not store.exists():
            raise FileNotFoundError("narrative graph not found")
        return store.load()

    def _discovery_graph() -> Any:
        """Read-only graph for frame discovery, on either schema.

        Legacy projects keep the real GraphStore. Direct-v5 projects — which
        never write narrative_graph.json — get the attribute-compatible view
        from pipeline.agent.graph_read_v5 instead of a FileNotFoundError.

        Kept separate from `_load_graph_store` on purpose: that function still
        backs write paths (`_refresh_manifest_projection` → `materialize_all`)
        which must not be handed a synthesized graph. Read tools call this;
        writers keep calling the store and keep failing loudly on v5 rather
        than silently materializing the wrong shape.
        """
        payload = load_graph_v5(project_root)
        if is_direct_graph(payload):
            from pipeline.agent.graph_read_v5 import build_read_view
            from pipeline.graph.v5.models import NarrativeGraphV5

            return build_read_view(NarrativeGraphV5.model_validate(payload))
        return _load_graph_store()

    def _authoritative_graph_payload() -> dict[str, Any]:
        graph_v5 = load_graph_v5(project_root)
        if is_direct_graph(graph_v5):
            return graph_v5
        return _load_graph_store().model_dump(mode="json")

    def _graph_content_hash() -> str:
        payload = json.dumps(
            _authoritative_graph_payload(),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def _record_operation_event(event_type: str, details: dict[str, Any]) -> None:
        """Best-effort operation audit using the existing workflow ledger run."""
        try:
            from pipeline.kernel.workflow_ledger import LEDGER_REL_PATH, LocalWorkflowLedger

            db_path = project_root / LEDGER_REL_PATH
            if not db_path.is_file():
                return
            import sqlite3

            with sqlite3.connect(str(db_path), timeout=5.0) as connection:
                row = connection.execute(
                    "SELECT run_id FROM pipeline_runs ORDER BY started_at DESC LIMIT 1"
                ).fetchone()
            if row:
                LocalWorkflowLedger(
                    project_root,
                    run_id=str(row[0]),
                    project_id=project_root.name,
                ).record_event(event_type, details=details)
        except Exception:  # noqa: BLE001 - audit must not block the operation surface
            logging.getLogger(__name__).debug("morpheus_operation_event_failed", exc_info=True)

    def _project_relative(path: Path) -> str:
        return path.resolve().relative_to(project_root).as_posix()

    def _graph_registries(graph: Any) -> dict[str, Any]:
        return {
            "project": {"project": graph.project},
            "world": {"world": graph.world},
            "visual": {"visual": graph.visual},
            "cast": graph.cast,
            "location": graph.locations,
            "prop": graph.props,
            "beat": graph.beats,
            "scene": graph.beats,
            "frame": graph.frames,
            "dialogue": graph.dialogue,
            "cast_frame_state": graph.cast_frame_states,
            "prop_frame_state": graph.prop_frame_states,
            "location_frame_state": graph.location_frame_states,
        }

    def _find_graph_node(graph: Any, node_id: str) -> tuple[str, dict[str, Any]] | None:
        for node_type, registry in _graph_registries(graph).items():
            if not isinstance(registry, dict):
                continue
            node = registry.get(node_id)
            if node is None:
                continue
            if hasattr(node, "model_dump"):
                return node_type, node.model_dump(mode="json")
            if isinstance(node, dict):
                return node_type, node
        return None

    def _save_prompt_json(path: Path, payload: dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        mark_project_file_change(project_root, _project_relative(path), source="morpheus_prompt_refresh")

    def _update_manifest_frame_asset(frame_id: str, field_name: str, rel_path: str) -> None:
        manifest_path = project_root / "project_manifest.json"
        if not manifest_path.exists():
            return
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception:
            manifest = {}
        if not isinstance(manifest, dict):
            manifest = {}
        frames = manifest.get("frames")
        if not isinstance(frames, list):
            frames = []
            manifest["frames"] = frames
        target_frame: dict[str, Any] | None = None
        for item in frames:
            if isinstance(item, dict) and str(item.get("frameId") or "").strip() == frame_id:
                target_frame = item
                break
        if target_frame is None:
            target_frame = {"frameId": frame_id}
            frames.append(target_frame)
        target_frame[field_name] = rel_path
        manifest["updatedAt"] = datetime.now(timezone.utc).isoformat()
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    def _persist_frame_asset(frame_id: str, *, image_rel: str | None = None, video_rel: str | None = None) -> None:
        updates: dict[str, Any] = {}
        if image_rel:
            updates["composed_image_path"] = image_rel
            _update_manifest_frame_asset(frame_id, "generatedImagePath", image_rel)
            mark_project_file_change(project_root, image_rel, source="morpheus_regenerate_frame")
        if video_rel:
            updates["video_path"] = video_rel
            _update_manifest_frame_asset(frame_id, "videoPath", video_rel)
            mark_project_file_change(project_root, video_rel, source="morpheus_regenerate_video")
        if updates:
            patch_graph_node(project_root, "frame", frame_id, updates, modified_by="morpheus_apply_mode")

    def _refresh_manifest_projection() -> str:
        from pipeline.graph.materializer import materialize_all
        from pipeline.graph.runtime_state import save_graph_projection

        if _is_direct_v5_project():
            # Direct-v5 keeps no project_manifest.json to rebuild: the workspace
            # view is projected from narrative_graph.v5.json on every read
            # (web.workspace_graph_v5.project_graph_v5_for_workspace). Saying so
            # is the honest answer; the alternative was FileNotFoundError on a
            # graph that is present and current, which read to the agent as a
            # broken project and stopped edits that had already landed.
            payload = load_graph_v5(project_root)
            return json.dumps(
                {
                    "ok": True,
                    "graph": "graph/narrative_graph.v5.json",
                    "manifest": None,
                    "schema": "direct_graph_v5",
                    "counts": {
                        key: len(payload.get(key) or [])
                        for key in ("frames", "cast", "props", "locations", "scenes", "beats")
                    },
                    "note": (
                        "Direct-v5 project: the graph is authoritative and the "
                        "workspace view is projected on read, so there is no "
                        "manifest to refresh."
                    ),
                },
                ensure_ascii=False,
                indent=2,
            )
        graph = _load_graph_store()
        save_graph_projection(graph, project_root)
        counts = materialize_all(graph, project_root)
        return json.dumps(
            {
                "ok": True,
                "graph": "graph/narrative_graph.json",
                "manifest": "project_manifest.json",
                "counts": counts,
            },
            ensure_ascii=False,
            indent=2,
        )

    def _sync_context_review_from_graph() -> str:
        path = write_context_review_from_graph(project_root)
        return json.dumps(
            {
                "ok": True,
                "path": path.relative_to(project_root).as_posix(),
                "note": "Context review synced for future Phase 1/script rebuilds.",
            },
            ensure_ascii=False,
            indent=2,
        )

    def _storyboard_media_status(rel_path: str | None, storage_object_path: str | None = None) -> str:
        value = str(rel_path or "").strip()
        storage_value = str(storage_object_path or "").strip()
        if not value and not storage_value:
            return "missing"
        if storage_value:
            return "storage"
        try:
            resolved = _resolve_read_path(value)
        except Exception:
            return "unresolved"
        return "local" if resolved.exists() else "missing_local"

    def _ordered_frame_ids(graph: Any) -> list[str]:
        order = list(getattr(graph, "frame_order", None) or [])
        if order:
            return [str(frame_id) for frame_id in order if str(frame_id or "").strip()]
        return [
            fid
            for fid, _frame in sorted(
                (getattr(graph, "frames", None) or {}).items(),
                key=lambda item: int(getattr(item[1], "sequence_index", 0) or 0),
            )
        ]

    def _manifest_frame_blocks_for(frame_ids: list[str]) -> dict[str, str]:
        manifest_path = project_root / "creative_output" / "manifest.md"
        if not manifest_path.exists() or not frame_ids:
            return {}
        try:
            lines = manifest_path.read_text(encoding="utf-8", errors="replace").splitlines()
        except Exception:
            return {}
        wanted = set(frame_ids)
        blocks: dict[str, str] = {}
        for start, end in _manifest_frame_block_spans(lines):
            block = lines[start:end]
            frame_id = _manifest_frame_id_for_block(block)
            if frame_id in wanted:
                blocks[frame_id] = "\n".join(block)
        return blocks

    def _resolve_optional_project_path(value: Any) -> Path | None:
        raw = str(value or "").strip()
        if not raw:
            return None
        try:
            return _resolve_read_path(raw)
        except Exception:
            return None

    def _frame_image_rel(frame: Any, frame_id: str) -> str:
        return str(getattr(frame, "composed_image_path", None) or frame_image_path(frame_id) or "").strip()

    def _prompt_reference_images(graph: Any, frame_id: str) -> list[str]:
        prompt_node = (getattr(graph, "frame_prompt_nodes", None) or {}).get(frame_id)
        refs: list[str] = []
        if prompt_node is not None:
            for mapping_name in ("cast_media_paths", "prop_media_paths", "location_media_paths"):
                mapping = getattr(prompt_node, mapping_name, None) or {}
                if isinstance(mapping, dict):
                    refs.extend(str(value).strip() for value in mapping.values() if str(value or "").strip())
        frame = (getattr(graph, "frames", None) or {}).get(frame_id)
        if frame is not None:
            for item in getattr(frame, "cast_visible", None) or []:
                value = str(getattr(item, "media_path", "") or "").strip()
                if value:
                    refs.append(value)
            for item in getattr(frame, "prop_visible", None) or []:
                value = str(getattr(item, "media_path", "") or "").strip()
                if value:
                    refs.append(value)
        deduped: list[str] = []
        seen: set[str] = set()
        for ref in refs:
            if ref in seen:
                continue
            seen.add(ref)
            deduped.append(ref)
        return deduped

    def _select_rep_frame_window(
        graph: Any,
        *,
        ordered_ids: list[str],
        checked_ids: list[str],
        scene_id: str | None,
        frame_ids: list[str] | None,
        max_frames: int | None,
    ) -> list[str]:
        cap = max(1, min(8, int(max_frames or 8)))
        available = [fid for fid in ordered_ids if fid in (getattr(graph, "frames", None) or {})]
        if scene_id:
            available = [
                fid
                for fid in available
                if str(getattr((getattr(graph, "frames", None) or {}).get(fid), "beat_id", "") or "") == str(scene_id)
            ]
        focused = [str(fid).strip() for fid in (frame_ids or []) if str(fid or "").strip()]
        focused = [fid for fid in focused if fid in available]
        if focused:
            indices = sorted({available.index(fid) for fid in focused})
            first = indices[0]
            last = indices[-1]
            selected_span = last - first + 1
            max_start = max(0, len(available) - cap)
            if selected_span >= cap:
                start = (first + last - cap + 1) // 2
            else:
                before_count = (cap - selected_span) // 2
                start = first - before_count
            start = max(0, min(start, max_start))
            end = min(len(available), start + cap)
            if end - start < cap and start > 0:
                start = max(0, end - cap)
            return available[start:end]
        if checked_ids:
            return [fid for fid in checked_ids if fid in available][:cap]
        return available[:cap]

    def _frame_rep_fact(graph: Any, frame_id: str, manifest_blocks: dict[str, str]) -> dict[str, Any]:
        frame = (getattr(graph, "frames", None) or {}).get(frame_id)
        if frame is None:
            return {"frame_id": frame_id}
        image_rel = _frame_image_rel(frame, frame_id)
        image_path = _resolve_optional_project_path(image_rel)
        reference_images = _prompt_reference_images(graph, frame_id)
        dialogue_turns = []
        for turn in getattr(frame, "dialogue", None) or []:
            dialogue_turns.append(
                {
                    "cast_id": str(getattr(turn, "cast_id", "") or ""),
                    "speaker_tag": str(getattr(turn, "speaker_tag", "") or ""),
                    "tone_delivery": str(getattr(turn, "tone_delivery", "") or ""),
                    "text": str(getattr(turn, "text", "") or ""),
                    "text_coordinate": str(getattr(turn, "text_coordinate", "") or ""),
                }
            )
        cast_visible = []
        for item in getattr(frame, "cast_visible", None) or []:
            cast_visible.append(
                {
                    "cast_id": str(getattr(item, "cast_id", "") or ""),
                    "position": str(getattr(item, "position", "") or ""),
                    "depth": str(getattr(item, "depth", "") or ""),
                    "head_facing": str(getattr(item, "head_facing", "") or ""),
                    "body_facing": str(getattr(item, "body_facing", "") or ""),
                    "state": str(getattr(item, "state", "") or ""),
                    "interaction_document": str(getattr(item, "interaction_document", "") or ""),
                    "media_path": str(getattr(item, "media_path", "") or ""),
                }
            )
        return {
            "frame_id": frame_id,
            "sequence_index": int(getattr(frame, "sequence_index", 0) or 0),
            "beat_id": str(getattr(frame, "beat_id", "") or ""),
            "scene_id": str(getattr(frame, "beat_id", "") or ""),
            "location_id": str(getattr(frame, "location_id", "") or ""),
            "image_path": image_rel,
            "image_exists": bool(image_path and image_path.exists()),
            "frame_reference_images": reference_images,
            "cast_visible": cast_visible,
            "dialogue": dialogue_turns,
            "background_visual_description": str(getattr(frame, "background_visual_description", "") or ""),
            "sfx_description": str(getattr(frame, "sfx_description", "") or ""),
            "atmospheric_sound_description": str(getattr(frame, "atmospheric_sound_description", "") or ""),
            "shot_description": str(getattr(frame, "shot_description", "") or ""),
            "lighting": str(getattr(frame, "lighting", "") or ""),
            "emotion": str(getattr(frame, "emotion", "") or ""),
            "manifest_block": _clip_tool_text(manifest_blocks.get(frame_id, ""), 4000),
        }

    def _normalise_rep_storyboard_audit(raw: dict[str, Any], frame_facts: list[dict[str, Any]]) -> dict[str, Any]:
        frame_ids = {str(fact.get("frame_id") or "") for fact in frame_facts}
        facts_by_id = {str(fact.get("frame_id") or ""): fact for fact in frame_facts}
        default_anchor = str(frame_facts[0].get("frame_id") or "") if frame_facts else ""
        anchor = str(raw.get("anchor_frame_id") or default_anchor).strip()
        if anchor not in frame_ids:
            anchor = default_anchor
        fixes: list[dict[str, Any]] = []
        for item in raw.get("fixes") or []:
            if not isinstance(item, dict):
                continue
            target = str(item.get("target_frame_id") or "").strip()
            if target not in frame_ids:
                continue
            fix_anchor = str(item.get("anchor_frame_id") or anchor).strip()
            if fix_anchor not in frame_ids:
                fix_anchor = anchor
            target_fact = facts_by_id.get(target, {})
            anchor_fact = facts_by_id.get(fix_anchor, {})
            source = str(item.get("source") or "rep_inferred").strip()
            if source not in {"user_requested", "rep_inferred", "deterministic_warning"}:
                source = "rep_inferred"
            severity = str(item.get("severity") or "warn").strip()
            if severity not in {"info", "warn", "hard"}:
                severity = "warn"
            fixes.append(
                {
                    "target_frame_id": target,
                    "source": source,
                    "severity": severity,
                    "issue_type": _clip_tool_text(item.get("issue_type"), 120),
                    "anchor_frame_id": fix_anchor,
                    "image1_role": "target_edit_image",
                    "image1_path": target_fact.get("image_path") or "",
                    "image2_role": "stable_anchor_reference_frame",
                    "image2_path": anchor_fact.get("image_path") or "",
                    "input_image_path": target_fact.get("image_path") or "",
                    "anchor_reference_image_path": anchor_fact.get("image_path") or "",
                    "target_image_path": target_fact.get("image_path") or "",
                    "frame_reference_images": target_fact.get("frame_reference_images") or [],
                    "visual_evidence": _clip_tool_text(item.get("visual_evidence"), 700),
                    "manifest_mismatch": _clip_tool_text(item.get("manifest_mismatch"), 700),
                    "edit_prompt": _format_storyboard_edit_prompt(item.get("edit_prompt")),
                    "confidence": max(0.0, min(1.0, _safe_float(item.get("confidence"), 0.0))),
                    "edit_job_images": [
                        {
                            "slot": "image1",
                            "role": "target_edit_image",
                            "path": target_fact.get("image_path") or "",
                        },
                        {
                            "slot": "image2",
                            "role": "stable_anchor_reference_frame",
                            "path": anchor_fact.get("image_path") or "",
                        },
                    ],
                    "recommended_tool_sequence": [
                        "Apply any required manifest correction with update_manifest_frame_blocks after user confirmation.",
                        "Then run an image edit job with image1_path as the target image and image2_path as the stable continuity reference.",
                    ],
                }
            )
        return {
            "status": str(raw.get("status") or "complete"),
            "model": STORYBOARD_REP_MODEL,
            "summary": _clip_tool_text(raw.get("summary"), 1200),
            "anchor_frame_id": anchor,
            "frame_count": len(frame_facts),
            "user_request_matches": raw.get("user_request_matches") if isinstance(raw.get("user_request_matches"), list) else [],
            "fixes": fixes,
            "global_notes": raw.get("global_notes") if isinstance(raw.get("global_notes"), list) else [],
        }

    def _run_storyboard_rep_audit(
        graph: Any,
        *,
        frame_window: list[str],
        deterministic_issues: list[dict[str, Any]],
        user_request: str,
    ) -> dict[str, Any]:
        if not frame_window:
            return {"status": "skipped:no_frames", "model": STORYBOARD_REP_MODEL, "fixes": []}
        if not os.getenv("XAI_API_KEY"):
            return {"status": "skipped:no_api_key", "model": STORYBOARD_REP_MODEL, "frame_ids": frame_window, "fixes": []}

        manifest_blocks = _manifest_frame_blocks_for(frame_window)
        frame_facts = [_frame_rep_fact(graph, frame_id, manifest_blocks) for frame_id in frame_window]
        content: list[dict[str, Any]] = []
        image_labels: list[str] = []
        for fact in frame_facts:
            image_path = _resolve_optional_project_path(fact.get("image_path"))
            if image_path is None or not image_path.exists():
                continue
            image_labels.append(str(fact.get("frame_id") or "unknown"))
            content.append({"type": "image_url", "image_url": {"url": _image_to_data_url(image_path)}})
        if not image_labels:
            return {
                "status": "skipped:no_local_images",
                "model": STORYBOARD_REP_MODEL,
                "frame_ids": frame_window,
                "fixes": [],
            }

        packet = {
            "user_request": user_request or "",
            "image_order": image_labels,
            "frame_facts": frame_facts,
            "deterministic_issues": deterministic_issues[:20],
            "output_contract": {
                "fixes": (
                    "Each fix must be actionable for Morpheus. The edit_prompt should describe the desired "
                    "visual correction relative to anchor_frame_id and the target frame manifest facts."
                ),
                "anchor_frame_id": "Choose the most visually consistent image in the provided continuous window.",
            },
        }
        content.append(
            {
                "type": "text",
                "text": (
                    "Images are provided in this frame-id order: "
                    + ", ".join(image_labels)
                    + "\n\nStoryboard REP audit packet:\n"
                    + _clip_tool_text(json.dumps(packet, ensure_ascii=False, separators=(",", ":")), 50000)
                ),
            }
        )
        try:
            raw = SyncXAIClient(api_key=api_key).generate_json(
                messages=[
                    {"role": "system", "content": STORYBOARD_REP_SYSTEM_PROMPT},
                    {"role": "user", "content": content},
                ],
                schema=STORYBOARD_REP_SCHEMA,
                model=STORYBOARD_REP_MODEL,
                task_hint="morpheus_storyboard_rep_audit",
                temperature=0.2,
                max_tokens=2200,
                cache_key=STORYBOARD_REP_CACHE_KEY,
                schema_name="morpheus_storyboard_rep_audit",
            )
        except Exception as exc:
            return {
                "status": f"failed:{type(exc).__name__}",
                "model": STORYBOARD_REP_MODEL,
                "frame_ids": frame_window,
                "error": str(exc),
                "fixes": [],
            }
        return _normalise_rep_storyboard_audit(raw, frame_facts)

    def _cast_state_known(cast_node: Any, state_tag: str) -> bool:
        tag = str(state_tag or "").strip()
        if not tag or tag in {"base", "base_reset", "restore_base"}:
            return True
        variants = getattr(cast_node, "state_variants", None) or {}
        if tag in variants:
            return True
        # Age-owned states: each age carries its own state set; checking only
        # the legacy default-age map produced false "no matching state
        # variant" warnings for valid non-default-age states.
        for age_variant in (getattr(cast_node, "age_variants", None) or {}).values():
            if tag in (getattr(age_variant, "states", None) or {}):
                return True
        return False

    def _frame_cast_map(graph: Any, frame: Any) -> dict[str, dict[str, str]]:
        out: dict[str, dict[str, str]] = {}
        for item in getattr(frame, "cast_visible", None) or []:
            cast_id = str(getattr(item, "cast_id", "") or "").strip()
            if not cast_id:
                continue
            out[cast_id] = {
                "position": str(getattr(item, "position", "") or ""),
                "depth": str(getattr(item, "depth", "") or ""),
                "head_facing": str(getattr(item, "head_facing", "") or ""),
                "body_facing": str(getattr(item, "body_facing", "") or ""),
                "state": str(getattr(item, "state", "") or "base"),
                "interaction_document": str(getattr(item, "interaction_document", "") or ""),
                "media_path": str(getattr(item, "media_path", "") or ""),
            }
        if out:
            return out
        frame_id = str(getattr(frame, "frame_id", "") or "")
        for state_id, state in (getattr(graph, "cast_frame_states", None) or {}).items():
            if str(getattr(state, "frame_id", "") or "") != frame_id:
                continue
            cast_id = str(getattr(state, "cast_id", "") or "").strip()
            if not cast_id:
                continue
            out[cast_id] = {
                "position": str(getattr(state, "screen_position", "") or getattr(state, "spatial_position", "") or ""),
                "depth": "",
                "head_facing": str(getattr(state, "eye_direction", "") or ""),
                "body_facing": str(getattr(state, "facing_direction", "") or ""),
                "state": str(getattr(state, "active_state_tag", "") or "base"),
                "interaction_document": " ".join(
                    part
                    for part in [
                        str(getattr(state, "action", "") or ""),
                        str(getattr(state, "movement", "") or ""),
                        str(getattr(state, "acting_cue", "") or ""),
                    ]
                    if part
                ),
                "media_path": "",
            }
        return out

    def _collect_storyboard_issues(
        graph: Any,
        *,
        scene_id: str | None,
        max_issues: int,
        include_video: bool = False,
    ) -> tuple[list[dict[str, Any]], list[str]]:
        """Deterministic, read-only continuity/asset scan across the timeline.

        Shared by audit_storyboard_continuity (windowed) and audit_project
        (whole-project). No LLM, no mutation. When include_video is set and the
        project already has at least one rendered clip, frames missing a clip
        are flagged too. Returns (issues, checked_frame_ids).
        """
        max_count = max(1, int(max_issues))
        issues: list[dict[str, Any]] = []

        def _add(issue: dict[str, Any]) -> None:
            if len(issues) < max_count:
                issues.append(issue)

        order = _ordered_frame_ids(graph)
        frames = getattr(graph, "frames", None) or {}
        project_has_video = False
        if include_video:
            for fid in order:
                fr = frames.get(fid)
                if fr is None:
                    continue
                # Consider both an explicit node video_path and the default
                # per-frame clip path, so projects that render to the default
                # location (with video_path unset) still count as having clips.
                vp = str(getattr(fr, "video_path", None) or frame_video_path(fid) or "").strip()
                if vp:
                    va = _resolve_optional_project_path(vp)
                    if va and va.exists():
                        project_has_video = True
                        break

        checked_ids: list[str] = []
        previous_frame: Any | None = None
        previous_cast_map: dict[str, dict[str, str]] = {}
        movement_words = re.compile(
            r"\b(move|moves|moving|step|steps|turn|turns|cross|crosses|shift|shifts|pan|push|track|cut|reaction|reframe|whip|tilt)\b",
            re.IGNORECASE,
        )

        for frame_id in order:
            frame = frames.get(frame_id)
            if frame is None:
                continue
            if scene_id and str(getattr(frame, "beat_id", "") or "") != str(scene_id):
                continue
            checked_ids.append(frame_id)

            image_status = _storyboard_media_status(
                getattr(frame, "composed_image_path", None),
                getattr(frame, "storage_object_path", None),
            )
            if image_status in {"missing", "unresolved", "missing_local"}:
                _add(
                    {
                        "severity": "hard" if image_status == "missing" else "warn",
                        "frame_id": frame_id,
                        "type": "frame_image_missing_or_unresolved",
                        "detail": f"Frame image status is {image_status}; regenerate_frame_image can rebuild this panel.",
                    }
                )

            if include_video and project_has_video:
                video_rel = str(getattr(frame, "video_path", None) or frame_video_path(frame_id) or "").strip()
                video_abs = _resolve_optional_project_path(video_rel)
                if not (video_abs and video_abs.exists()):
                    _add(
                        {
                            "severity": "warn",
                            "frame_id": frame_id,
                            "type": "frame_video_missing",
                            "detail": "Frame has no rendered video clip; regenerate_video_clip can produce it.",
                        }
                    )

            if not str(getattr(frame, "shot_description", "") or "").strip():
                _add(
                    {
                        "severity": "warn",
                        "frame_id": frame_id,
                        "type": "missing_shot_description",
                        "detail": "Frame has no shot_description, so frame/video prompt intent may be underspecified.",
                    }
                )

            location_id = str(getattr(frame, "location_id", "") or "").strip()
            if location_id and location_id not in (getattr(graph, "locations", None) or {}):
                _add(
                    {
                        "severity": "hard",
                        "frame_id": frame_id,
                        "type": "unknown_location",
                        "detail": f"Frame references missing location_id {location_id}.",
                    }
                )

            frame_prompt = (getattr(graph, "frame_prompt_nodes", None) or {}).get(frame_id)
            prompt_cast_ids = set(getattr(frame_prompt, "visible_cast_ids", None) or []) if frame_prompt else set()
            frame_cast_ids = set(getattr(frame, "cast_ids", None) or [])
            cast_map = _frame_cast_map(graph, frame)
            if cast_map:
                frame_cast_ids.update(cast_map.keys())
            if prompt_cast_ids and frame_cast_ids and prompt_cast_ids != frame_cast_ids:
                _add(
                    {
                        "severity": "warn",
                        "frame_id": frame_id,
                        "type": "frame_prompt_cast_drift",
                        "detail": f"Frame prompt visible_cast_ids {sorted(prompt_cast_ids)} differs from frame cast ids {sorted(frame_cast_ids)}.",
                    }
                )

            for cast_id, cast_state in cast_map.items():
                cast_node = (getattr(graph, "cast", None) or {}).get(cast_id)
                if cast_node is None:
                    _add(
                        {
                            "severity": "hard",
                            "frame_id": frame_id,
                            "type": "unknown_cast",
                            "detail": f"Frame references missing cast_id {cast_id}.",
                        }
                    )
                    continue
                state_tag = cast_state.get("state") or "base"
                if not _cast_state_known(cast_node, state_tag):
                    _add(
                        {
                            "severity": "warn",
                            "frame_id": frame_id,
                            "type": "unknown_cast_state",
                            "detail": f"{cast_id} uses state {state_tag!r}, but the cast node has no matching state variant.",
                        }
                    )
                media_path = cast_state.get("media_path") or getattr(cast_node, "composite_path", None)
                media_status = _storyboard_media_status(media_path, getattr(cast_node, "storage_object_path", None))
                if media_status == "missing":
                    _add(
                        {
                            "severity": "warn",
                            "frame_id": frame_id,
                            "type": "cast_reference_missing",
                            "detail": f"{cast_id} has no usable reference image path for this frame.",
                        }
                    )

            if previous_frame is not None:
                current_location = str(getattr(frame, "location_id", "") or "")
                previous_location = str(getattr(previous_frame, "location_id", "") or "")
                if current_location == previous_location:
                    common_cast = sorted(set(previous_cast_map).intersection(cast_map))
                    for cast_id in common_cast:
                        prev = previous_cast_map[cast_id]
                        curr = cast_map[cast_id]
                        changed = [
                            field
                            for field in ("position", "head_facing", "body_facing", "state")
                            if str(prev.get(field) or "") and str(curr.get(field) or "") and prev.get(field) != curr.get(field)
                        ]
                        motion_context = " ".join(
                            [
                                curr.get("interaction_document", ""),
                                str(getattr(frame, "shot_description", "") or ""),
                                str(getattr(frame, "source_text", "") or ""),
                            ]
                        )
                        if len(changed) >= 2 and not movement_words.search(motion_context):
                            _add(
                                {
                                    "severity": "warn",
                                    "frame_id": frame_id,
                                    "previous_frame_id": getattr(previous_frame, "frame_id", ""),
                                    "type": "adjacent_cast_continuity_jump",
                                    "detail": f"{cast_id} changes {', '.join(changed)} without an obvious movement/reframe cue.",
                                }
                            )
                elif current_location and previous_location:
                    shot_text = str(getattr(frame, "shot_description", "") or "")
                    if not movement_words.search(shot_text):
                        _add(
                            {
                                "severity": "info",
                                "frame_id": frame_id,
                                "previous_frame_id": getattr(previous_frame, "frame_id", ""),
                                "type": "location_change_without_transition_cue",
                                "detail": f"Location changes {previous_location} -> {current_location}; confirm this is an intended cut.",
                            }
                        )

            previous_frame = frame
            previous_cast_map = cast_map

        return issues, checked_ids

    def _audit_storyboard_continuity(
        scene_id: str | None = None,
        max_issues: int | None = None,
        frame_ids: list[str] | None = None,
        user_request: str = "",
        max_frames: int | None = None,
    ) -> str:
        graph = _discovery_graph()
        max_count = max(1, int(max_issues or 20))
        issues, checked_ids = _collect_storyboard_issues(
            graph, scene_id=scene_id, max_issues=max_count
        )
        order = _ordered_frame_ids(graph)
        repair_hints = []
        issue_types = {issue.get("type") for issue in issues}
        if "frame_image_missing_or_unresolved" in issue_types:
            repair_hints.append("Use regenerate_frame_image on the affected frame ids.")
        if "adjacent_cast_continuity_jump" in issue_types:
            repair_hints.append("Patch the affected frame shot_description/cast_visible interaction text, then regenerate the frame image.")
        if "unknown_cast_state" in issue_types:
            repair_hints.append("Patch the cast state_variants or update the frame cast_visible state to an existing tag.")
        if "frame_prompt_cast_drift" in issue_types:
            repair_hints.append("Refresh the manifest projection after patching the canonical frame fields.")
        frame_window = _select_rep_frame_window(
            graph,
            ordered_ids=order,
            checked_ids=checked_ids,
            scene_id=scene_id,
            frame_ids=frame_ids,
            max_frames=max_frames,
        )
        rep_audit = _run_storyboard_rep_audit(
            graph,
            frame_window=frame_window,
            deterministic_issues=issues,
            user_request=user_request,
        )

        return json.dumps(
            {
                "checked_frames": len(checked_ids),
                "scene_id": scene_id or "",
                "frame_window": frame_window,
                "issue_count": len(issues),
                "issues": issues,
                "repair_hints": repair_hints,
                "rep_storyboard_audit": rep_audit,
            },
            ensure_ascii=False,
            indent=2,
        )

    def _audit_project(max_issues: int | None = None, scene_id: str | None = None) -> str:
        graph = _discovery_graph()
        issues, checked_ids = _collect_storyboard_issues(
            graph,
            scene_id=scene_id,
            max_issues=int(max_issues or 1000),
            include_video=True,
        )
        severity_rank = {"hard": 0, "warn": 1, "info": 2}
        issues.sort(key=lambda issue: severity_rank.get(str(issue.get("severity")), 3))

        frames = getattr(graph, "frames", None) or {}
        by_severity: dict[str, int] = {}
        by_type: dict[str, int] = {}
        by_scene: dict[str, int] = {}
        affected: list[str] = []
        seen: set[str] = set()
        for issue in issues:
            severity = str(issue.get("severity") or "warn")
            by_severity[severity] = by_severity.get(severity, 0) + 1
            issue_type = str(issue.get("type") or "unknown")
            by_type[issue_type] = by_type.get(issue_type, 0) + 1
            frame_id = str(issue.get("frame_id") or "")
            frame = frames.get(frame_id)
            scene = str(getattr(frame, "beat_id", "") or "") if frame is not None else ""
            if scene:
                by_scene[scene] = by_scene.get(scene, 0) + 1
            if frame_id and frame_id not in seen:
                seen.add(frame_id)
                affected.append(frame_id)

        repair_hints: list[str] = []
        types = set(by_type)
        if "frame_image_missing_or_unresolved" in types:
            repair_hints.append("Regenerate the missing frame images (regenerate_frame_image / regenerate_frame).")
        if "frame_video_missing" in types:
            repair_hints.append("Render the missing clips (regenerate_video_clip).")
        if "adjacent_cast_continuity_jump" in types:
            repair_hints.append("Patch shot_description / cast_visible interaction text on the flagged frames, then regenerate.")
        if "unknown_cast_state" in types:
            repair_hints.append("Add the missing cast state_variant or repoint the frame cast_visible state to an existing tag.")
        if {"unknown_location", "unknown_cast"} & types:
            repair_hints.append("Fix the dangling cast/location reference in the manifest, then refresh_manifest_projection.")
        if "frame_prompt_cast_drift" in types:
            repair_hints.append("Refresh the manifest projection after patching the canonical frame fields.")

        hard = by_severity.get("hard", 0)
        warn = by_severity.get("warn", 0)
        info = by_severity.get("info", 0)
        summary = (
            f"Scanned {len(checked_ids)} frames: {len(issues)} issue(s) "
            f"({hard} hard, {warn} warn, {info} info)."
            if issues
            else f"Scanned {len(checked_ids)} frames: no issues found."
        )

        return json.dumps(
            {
                "checked_frames": len(checked_ids),
                "scene_id": scene_id or "",
                "issue_count": len(issues),
                "by_severity": by_severity,
                "by_type": by_type,
                "by_scene": by_scene,
                "affected_frame_ids": affected,
                "issues": issues,
                "repair_hints": repair_hints,
                "summary": summary,
            },
            ensure_ascii=False,
            indent=2,
        )

    def _inventory_media(
        kind: str | None = None,
        *,
        missing_only: bool = False,
        max_rows: int | None = None,
    ) -> str:
        from pipeline.llm.agent_local import inventory, missing, open_project

        try:
            sa = open_project(project_root)
        except Exception as exc:  # noqa: BLE001 - surface as a tool error
            return json.dumps({"ok": False, "error": f"could not open project graph: {exc}"})
        rows = missing(sa) if missing_only else inventory(sa)
        kind_filter = str(kind or "").strip()
        if kind_filter:
            rows = [row for row in rows if row.get("kind") == kind_filter]
        total = len(rows)
        present = sum(1 for row in rows if row.get("present"))
        holes = total - present
        cap = int(max_rows or 80)
        return json.dumps(
            {
                "ok": True,
                "total": total,
                "present": present,
                "missing": holes,
                "kind": kind_filter or None,
                "rows": rows[:cap],
                "truncated": total > cap,
                "next": (
                    "plan_media_edit on a state_ id, then "
                    "update_entity_reference_and_propagate with state_tag + "
                    "regenerate_reference to fill one hole."
                ),
            },
            ensure_ascii=False,
            indent=2,
        )

    def _locate_change(query: str, entity_id: str = "") -> str:
        from pipeline.llm.agent_local import locate_change, open_project

        try:
            sa = open_project(project_root)
        except Exception as exc:  # noqa: BLE001
            return json.dumps({"ok": False, "error": f"could not open project graph: {exc}"})
        return json.dumps(
            locate_change(sa, query, entity_id=entity_id),
            ensure_ascii=False,
            indent=2,
        )

    def _plan_media_edit(state_id: str | None = None, item: str | None = None) -> str:
        from pipeline.llm.agent_local import inventory, open_project, plan_state

        want_state = str(state_id or "").strip()
        want_item = str(item or "").strip()
        if not want_state and not want_item:
            return json.dumps(
                {
                    "ok": False,
                    "error": "pass state_id (state_…) or item (cast:cast_mei:base)",
                }
            )
        try:
            sa = open_project(project_root)
        except Exception as exc:  # noqa: BLE001 - surface as a tool error
            return json.dumps({"ok": False, "error": f"could not open project graph: {exc}"})
        if want_state:
            return json.dumps(plan_state(sa, want_state), ensure_ascii=False, indent=2)
        rows = {row["item"]: row for row in inventory(sa)}
        hit = rows.get(want_item)
        if hit is None:
            return json.dumps({"ok": False, "error": f"no socket named {want_item!r}"})
        return json.dumps(
            {
                "ok": True,
                "item": want_item,
                "kind": hit.get("kind"),
                "media": hit.get("media"),
                "media_present": hit.get("present"),
                "detail": hit.get("detail"),
                "agent_tool": "update_entity_reference_and_propagate",
                "notes": [
                    "This is a socket plan, not a spend. Confirm before regenerating.",
                    "Empty state plates use state_tag + regenerate_reference; do not redraw the cast base.",
                ],
            },
            ensure_ascii=False,
            indent=2,
        )

    def _preview_contact_tree(entity_id: str) -> str:
        from pipeline.llm.agent_local import contact_tree, open_project

        try:
            sa = open_project(project_root)
        except Exception as exc:  # noqa: BLE001
            return json.dumps({"ok": False, "error": f"could not open project graph: {exc}"})
        return json.dumps(contact_tree(sa, entity_id), ensure_ascii=False, indent=2)

    def _plan_lineage_edit(entity_id: str, action: str, replacement_id: str = "") -> str:
        from pipeline.llm.agent_local import open_project, plan_lineage

        try:
            sa = open_project(project_root)
        except Exception as exc:  # noqa: BLE001
            return json.dumps({"ok": False, "error": f"could not open project graph: {exc}"})
        return json.dumps(
            plan_lineage(sa, entity_id, action=action, replacement_id=replacement_id),
            ensure_ascii=False,
            indent=2,
        )

    def _apply_lineage_edit(entity_id: str, action: str, replacement_id: str = "") -> str:
        from pipeline.llm.agent_local import apply_lineage

        return json.dumps(
            apply_lineage(
                project_root,
                entity_id,
                action=action,
                replacement_id=replacement_id,
            ),
            ensure_ascii=False,
            indent=2,
        )

    def _apply_rep_fix(
        target_frame_id: str,
        edit_prompt: str,
        anchor_frame_id: str | None = None,
        source: str = "rep_inferred",
        severity: str = "warn",
        issue_type: str = "rep_fix",
        mode: str = "edit",
        seed: int | None = None,
    ) -> str:
        # Single-item localized fix: edit the target frame's image (anchored to
        # the user-supplied or REP-chosen anchor frame for visual continuity)
        # and append a fix-node ledger record. Patches ONLY the target frame's
        # composed_image_path — never calls _refresh_manifest_projection or
        # materialize_all, so each fix stays surgical instead of triggering a
        # full progress-investigation loop.
        import secrets

        target_id = str(target_frame_id or "").strip()
        if not target_id:
            raise ValueError("target_frame_id is required")
        prompt_text = str(edit_prompt or "").strip()
        if not prompt_text:
            raise ValueError("edit_prompt is required")
        mode_normalized = str(mode or "edit").strip().lower()
        if mode_normalized not in {"edit", "regenerate"}:
            raise ValueError("mode must be one of: edit, regenerate")

        # Read-only frame lookup, so it goes through the schema-agnostic
        # discovery view — the legacy store raised "narrative graph not found"
        # here on every direct-v5 project, which killed REP fixes outright.
        graph = _discovery_graph()
        target_frame = (getattr(graph, "frames", None) or {}).get(target_id)
        if target_frame is None:
            raise ValueError(f"unknown target_frame_id: {target_id}")

        def _existing_image_rel(frame: Any, frame_id: str) -> str:
            """The frame's image on disk, by node pointer or convention.

            The v5 read view carries no composed_image_path (v5 renders land on
            the conventional path), so reading the attribute alone reported
            "nothing to edit" for frames whose image was right there. Existence
            is checked because the caller's next move is to edit this file.
            """
            rel = _frame_image_rel(frame, frame_id)
            return rel if rel and (project_root / rel).exists() else ""

        target_image_rel = _existing_image_rel(target_frame, target_id)

        anchor_id = str(anchor_frame_id or "").strip() or None
        anchor_image_rel = ""
        if anchor_id:
            anchor_frame = (getattr(graph, "frames", None) or {}).get(anchor_id)
            if anchor_frame is not None:
                anchor_image_rel = _existing_image_rel(anchor_frame, anchor_id)

        fix_id = (
            "fix_"
            + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
            + "_"
            + secrets.token_hex(3)
        )
        applied_at = datetime.now(timezone.utc).isoformat(timespec="seconds")

        applied_image_rel = ""
        edit_response: dict[str, Any] = {}

        if mode_normalized == "edit":
            if not target_image_rel:
                raise ValueError(
                    f"target frame {target_id} has no composed_image_path to edit; "
                    "use mode='regenerate' or run regenerate_frame_image first"
                )
            target_abs = _resolve_read_path(target_image_rel)
            suffix = target_abs.suffix or ".png"
            fix_filename = f"{target_abs.stem}.{fix_id}{suffix}"
            output_rel = (Path(target_image_rel).parent / fix_filename).as_posix()
            formatted_prompt = _format_storyboard_edit_prompt(prompt_text)
            edit_response = json.loads(
                _edit_image_with_nanobanana(
                    input_path=target_image_rel,
                    prompt=formatted_prompt,
                    output_path=output_rel,
                    seed=seed,
                )
            )
            applied_image_rel = output_rel
            _persist_frame_asset(target_id, image_rel=applied_image_rel)
        else:
            regen_response = json.loads(_regenerate_frame_image(target_id, force=True))
            applied_image_rel = str(
                regen_response.get("graph_image_path") or target_image_rel
            )
            edit_response = regen_response

        fix_record = {
            "id": fix_id,
            "applied_at": applied_at,
            "applied_by": "morpheus_apply_rep_fix",
            "mode": mode_normalized,
            "source": source,
            "severity": severity,
            "issue_type": issue_type,
            "target_frame_id": target_id,
            "anchor_frame_id": anchor_id or "",
            "edit_prompt": prompt_text,
            "previous_image_path": target_image_rel,
            "applied_image_path": applied_image_rel,
            "contact_points": {
                "target_image": target_image_rel,
                "anchor_image": anchor_image_rel,
            },
        }

        fix_log_path = project_root / "graph" / "fix_log.jsonl"
        fix_log_path.parent.mkdir(parents=True, exist_ok=True)
        with fix_log_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(fix_record, ensure_ascii=False) + "\n")
        mark_project_file_change(
            project_root,
            fix_log_path.relative_to(project_root).as_posix(),
            source="morpheus_apply_rep_fix",
        )

        return json.dumps(
            {
                "ok": True,
                "fix_id": fix_id,
                "target_frame_id": target_id,
                "anchor_frame_id": anchor_id or "",
                "applied_image_path": applied_image_rel,
                "fix_log": fix_log_path.relative_to(project_root).as_posix(),
                "edit_response": edit_response,
            },
            ensure_ascii=False,
            indent=2,
        )

    def _list_directory(path: str = ".") -> str:
        target = _resolve_cwd(path)
        if not target.exists():
            raise FileNotFoundError(f"directory not found: {path}")
        if not target.is_dir():
            raise NotADirectoryError(f"not a directory: {path}")
        rows: list[str] = [f"Directory: {target}"]
        for child in sorted(target.iterdir(), key=lambda item: (item.is_file(), item.name.lower())):
            kind = "dir" if child.is_dir() else "file"
            try:
                rel = child.relative_to(project_root)
            except ValueError:
                rel = child.relative_to(repo_root)
            size = child.stat().st_size if child.is_file() else 0
            rows.append(f"{kind}\t{rel.as_posix()}\t{size}")
        return "\n".join(rows)

    def _read_text_file(path: str, start_line: int | None = None, end_line: int | None = None, max_chars: int | None = None) -> str:
        target = _resolve_read_path(path)
        if target.suffix.lower() == ".pdf":
            raise ValueError("Use read_pdf for PDF documents")
        if not target.exists():
            raise FileNotFoundError(path)
        text = target.read_text(encoding="utf-8", errors="replace")
        if start_line or end_line:
            lines = text.splitlines()
            start_idx = max((start_line or 1) - 1, 0)
            end_idx = end_line if end_line is not None else len(lines)
            text = "\n".join(lines[start_idx:end_idx])
        limit = max_chars or 40000
        truncated = len(text) > limit
        if truncated:
            text = text[:limit]
        header = [f"Path: {target}"]
        if truncated:
            header.append(
                f"NOTE: output truncated to {limit} chars; narrow the request with line ranges if needed."
            )
        return "\n".join(header) + "\n\n" + text

    def _read_pdf(path: str, start_page: int | None = None, end_page: int | None = None, max_chars: int | None = None) -> str:
        target = _resolve_read_path(path)
        if target.suffix.lower() != ".pdf":
            raise ValueError("read_pdf only supports .pdf files")
        text, page_count = _extract_pdf_text(
            target,
            start_page=start_page or 1,
            end_page=end_page,
        )
        limit = max_chars or 50000
        truncated = len(text) > limit
        if truncated:
            text = text[:limit]
        header = [
            f"Path: {target}",
            f"PDF_PAGE_COUNT: {page_count}",
            f"PAGES_EXTRACTED: {start_page or 1}-{end_page or page_count}",
        ]
        if truncated:
            header.append(
                f"NOTE: text truncated to {limit} chars; call read_pdf again with a smaller page range."
            )
        return "\n".join(header) + "\n\n" + text

    def _write_file(path: str, content: str) -> str:
        target = _resolve_write_path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        try:
            rel_path = target.relative_to(project_root).as_posix()
        except ValueError:
            rel_path = path
        mark_project_file_change(project_root, rel_path, source="morpheus_write_file")
        return f"WROTE {target} ({len(content)} chars)"

    def _append_file(path: str, content: str) -> str:
        target = _resolve_write_path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("a", encoding="utf-8") as handle:
            handle.write(content)
        try:
            rel_path = target.relative_to(project_root).as_posix()
        except ValueError:
            rel_path = path
        mark_project_file_change(project_root, rel_path, source="morpheus_append_file")
        return f"APPENDED {target} ({len(content)} chars)"

    def _scene_draft_path(scene_number: int) -> Path:
        if int(scene_number) <= 0:
            raise ValueError("scene_number must be >= 1")
        return project_root / "creative_output" / "scenes" / f"scene_{int(scene_number):02d}_draft.md"

    def _skeleton_tags_for_section(section_type: str) -> set[str]:
        mapping = {
            "cast": {"CAST"},
            "location": {"LOCATION", "LOCATION_DIR"},
            "prop": {"PROP"},
            "scene_spec": {"SCENE"},
            "staging": {"SCENE_STAGING"},
            "story_foundation": {"STORY_FOUNDATION", "FOUNDATION", "THEME", "THEMATIC"},
        }
        normalized = str(section_type or "").strip().lower()
        if normalized not in mapping:
            raise ValueError(f"unsupported section_type: {section_type}")
        return mapping[normalized]

    def _skeleton_match_needles(entity_id: str) -> set[str]:
        raw = str(entity_id or "").strip()
        lowered = raw.lower()
        needles = {lowered} if lowered else set()
        scene_match = re.search(r"(\d+)", lowered)
        if scene_match:
            scene_num = int(scene_match.group(1))
            needles.update(
                {
                    str(scene_num),
                    f"{scene_num:02d}",
                    f"scene_{scene_num:02d}",
                    f"scene {scene_num}",
                    f"scene {scene_num:02d}",
                }
            )
        return {needle for needle in needles if needle}

    # ── Versioning stash ────────────────────────────────────────────
    # Before any agent-driven write to the outline or scene drafts we
    # snapshot the prior content into creative_output/.morpheus_stash/.
    # We keep at most 2 prior versions per file (v0 = most recent prior,
    # v1 = the one before that). On the next stash, v0 rotates to v1
    # and v1 is dropped. restore_previous_version puts a stashed copy
    # back into place, itself stashing the current contents first so
    # restores are reversible.
    _STASH_DIR = project_root / "creative_output" / ".morpheus_stash"
    _STASH_MAX_VERSIONS = 2

    def _stash_path_for(rel_path: str, version: int) -> Path:
        safe = rel_path.replace("/", "__")
        return _STASH_DIR / f"{safe}.v{version}"

    def _stash_before_edit(rel_path: str) -> dict[str, Any]:
        target = (project_root / rel_path).resolve()
        if not _is_within(target, project_root):
            raise ValueError(f"stash target escapes project root: {rel_path}")
        if not target.exists():
            return {"stashed": False, "reason": "no_prior_file"}
        _STASH_DIR.mkdir(parents=True, exist_ok=True)
        # Rotate: v0 -> v1, v1 dropped. Then write current bytes to v0.
        v_oldest = _stash_path_for(rel_path, _STASH_MAX_VERSIONS - 1)
        if v_oldest.exists():
            v_oldest.unlink()
        for v in range(_STASH_MAX_VERSIONS - 2, -1, -1):
            src = _stash_path_for(rel_path, v)
            dst = _stash_path_for(rel_path, v + 1)
            if src.exists():
                src.rename(dst)
        v0 = _stash_path_for(rel_path, 0)
        v0.write_bytes(target.read_bytes())
        return {
            "stashed": True,
            "rel_path": rel_path,
            "stash_path": v0.relative_to(project_root).as_posix(),
            "bytes": v0.stat().st_size,
        }

    def _manifest_line_field_key(line: str) -> str:
        match = re.match(r"^\s*/:\s*([A-Za-z0-9_]+)", line or "")
        return match.group(1).strip().lower() if match else ""

    def _manifest_frame_block_spans(lines: list[str]) -> list[tuple[int, int]]:
        starts = [
            index
            for index, line in enumerate(lines)
            if re.match(r"^\s*//:\s*Frames?\b", line, flags=re.IGNORECASE)
        ]
        spans: list[tuple[int, int]] = []
        for offset, start in enumerate(starts):
            next_start = starts[offset + 1] if offset + 1 < len(starts) else len(lines)
            end = next_start
            for index in range(start + 1, next_start):
                if re.match(r"^\s*///", lines[index]):
                    end = index
                    break
            spans.append((start, end))
        return spans

    def _manifest_frame_id_for_block(block: list[str]) -> str:
        for line in block:
            if _manifest_line_field_key(line) != "id":
                continue
            _prefix, _sep, value = line.partition("=")
            return value.strip()
        return ""

    def _manifest_update_lines(field: str, value: Any) -> list[str]:
        normalized_field = str(field or "").strip().lower()
        if not normalized_field:
            raise ValueError("manifest update field names cannot be empty")
        if value is None:
            return []
        if isinstance(value, list):
            lines: list[str] = []
            for item in value:
                text = str(item or "").strip()
                if not text:
                    continue
                if text.startswith("/:"):
                    if _manifest_line_field_key(text) != normalized_field:
                        raise ValueError(
                            f"manifest line for {normalized_field!r} has mismatched field: {text}"
                        )
                    lines.append(text)
                else:
                    lines.append(f"/:{normalized_field}={text}")
            return lines
        text_value = str(value).strip()
        if not text_value:
            return []
        if text_value.startswith("/:"):
            if _manifest_line_field_key(text_value) != normalized_field:
                raise ValueError(f"manifest line for {normalized_field!r} has mismatched field: {text_value}")
            return [text_value]
        return [f"/:{normalized_field}={text_value}"]

    def _patch_manifest_block(block: list[str], updates: dict[str, Any]) -> tuple[list[str], list[str]]:
        normalized_updates = {str(key).strip().lower(): value for key, value in updates.items() if str(key).strip()}
        remove_fields = set(normalized_updates)
        kept = [
            line
            for line in block
            if _manifest_line_field_key(line) not in remove_fields
        ]

        insertion_index = 1
        for index, line in enumerate(kept):
            if _manifest_line_field_key(line) == "id":
                insertion_index = index + 1
                break

        replacement_lines: list[str] = []
        for field, value in normalized_updates.items():
            replacement_lines.extend(_manifest_update_lines(field, value))

        return kept[:insertion_index] + replacement_lines + kept[insertion_index:], sorted(normalized_updates)

    def _update_manifest_frame_blocks(patches: list[dict[str, Any]], verify: bool = True) -> str:
        if not isinstance(patches, list) or not patches:
            raise ValueError("patches must be a non-empty list")
        rel_path = "creative_output/manifest.md"
        manifest_path = project_root / rel_path
        if not manifest_path.exists():
            raise FileNotFoundError(rel_path)

        lines = manifest_path.read_text(encoding="utf-8", errors="replace").splitlines()
        spans = _manifest_frame_block_spans(lines)
        if not spans:
            raise ValueError("creative_output/manifest.md contains no //:Frames blocks")

        frame_spans: dict[str, tuple[int, int]] = {}
        for start, end in spans:
            frame_id = _manifest_frame_id_for_block(lines[start:end])
            if frame_id:
                frame_spans[frame_id] = (start, end)

        normalized_patches: list[tuple[str, dict[str, Any]]] = []
        for index, patch in enumerate(patches, start=1):
            if not isinstance(patch, dict):
                raise ValueError(f"patch {index} must be an object")
            frame_id = str(patch.get("frame_id") or "").strip()
            updates = patch.get("updates")
            if not frame_id or not isinstance(updates, dict):
                raise ValueError(f"patch {index} requires frame_id and object updates")
            if frame_id not in frame_spans:
                raise ValueError(f"frame_id {frame_id!r} not found in creative_output/manifest.md")
            normalized_patches.append((frame_id, updates))

        _stash_before_edit(rel_path)
        results: list[dict[str, Any]] = []
        for frame_id, updates in sorted(normalized_patches, key=lambda item: frame_spans[item[0]][0], reverse=True):
            start, end = frame_spans[frame_id]
            new_block, updated_fields = _patch_manifest_block(lines[start:end], updates)
            lines[start:end] = new_block
            results.append(
                {
                    "frame_id": frame_id,
                    "updated_fields": updated_fields,
                }
            )

        manifest_path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
        mark_project_file_change(project_root, rel_path, source="morpheus_manifest_edit")

        verified: dict[str, dict[str, list[str]]] = {}
        if verify:
            updated_lines = manifest_path.read_text(encoding="utf-8", errors="replace").splitlines()
            patched_ids = {item[0] for item in normalized_patches}
            for start, end in _manifest_frame_block_spans(updated_lines):
                frame_id = _manifest_frame_id_for_block(updated_lines[start:end])
                if frame_id not in patched_ids:
                    continue
                field_map: dict[str, list[str]] = {}
                for line in updated_lines[start:end]:
                    key = _manifest_line_field_key(line)
                    if key:
                        field_map.setdefault(key, []).append(line)
                verified[frame_id] = field_map

        return json.dumps(
            {
                "ok": True,
                "path": rel_path,
                "updated_count": len(results),
                "results": list(reversed(results)),
                "verified": verified,
                "invalidation": "Phase 3+ dirty; graph will rehydrate from creative_output/manifest.md",
            },
            ensure_ascii=False,
            indent=2,
        )

    def _restore_previous_version(rel_path: str, version: int = 0) -> str:
        if version not in range(_STASH_MAX_VERSIONS):
            raise ValueError(
                f"version must be 0..{_STASH_MAX_VERSIONS - 1}; got {version}"
            )
        stash = _stash_path_for(rel_path, version)
        if not stash.exists():
            raise FileNotFoundError(
                f"no stashed v{version} for {rel_path} — nothing to restore"
            )
        target = (project_root / rel_path).resolve()
        if not _is_within(target, project_root):
            raise ValueError(f"restore target escapes project root: {rel_path}")
        # Read the stash bytes BEFORE re-stashing — _stash_before_edit
        # rotates v0→v1, which would overwrite the bytes we want to restore.
        stash_bytes = stash.read_bytes()
        # Stash current contents first so the restore is itself reversible.
        pre_restore = _stash_before_edit(rel_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(stash_bytes)
        mark_project_file_change(project_root, rel_path, source="morpheus_restore")
        return json.dumps(
            {
                "restored": rel_path,
                "from_version": version,
                "pre_restore_stash": pre_restore,
                "invalidation": "Phase 3+ dirty; rehydrate after restore if you want the graph to follow",
            },
            ensure_ascii=False,
            indent=2,
        )

    def _list_stash_versions() -> str:
        if not _STASH_DIR.exists():
            return json.dumps({"stash": []}, ensure_ascii=False, indent=2)
        entries: dict[str, dict[int, dict[str, Any]]] = {}
        for path in sorted(_STASH_DIR.iterdir()):
            name = path.name
            if "." not in name or not name.split(".")[-1].startswith("v"):
                continue
            base, ver_token = name.rsplit(".", 1)
            try:
                version = int(ver_token[1:])
            except ValueError:
                continue
            rel_path = base.replace("__", "/")
            entries.setdefault(rel_path, {})[version] = {
                "bytes": path.stat().st_size,
                "stashed_at": datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc).isoformat(),
            }
        flat = [
            {"rel_path": rp, "versions": dict(sorted(versions.items()))}
            for rp, versions in sorted(entries.items())
        ]
        return json.dumps({"stash": flat}, ensure_ascii=False, indent=2)

    def _edit_skeleton_section(section_type: str, entity_id: str, new_content: str) -> str:
        skeleton_path = project_root / "creative_output" / "outline_skeleton.md"
        if not skeleton_path.exists():
            raise FileNotFoundError("creative_output/outline_skeleton.md not found")
        _stash_before_edit("creative_output/outline_skeleton.md")
        tags = _skeleton_tags_for_section(section_type)
        needles = _skeleton_match_needles(entity_id)
        text = skeleton_path.read_text(encoding="utf-8", errors="replace")
        lines = text.splitlines()
        tag_re = re.compile(r"^\s*///([A-Z0-9_]+)\s*:", re.IGNORECASE)
        starts: list[tuple[int, str]] = []
        for idx, line in enumerate(lines):
            match = tag_re.match(line)
            if match:
                starts.append((idx, match.group(1).upper()))
        starts.append((len(lines), ""))

        target_start: int | None = None
        target_end: int | None = None
        for pos, (start, tag) in enumerate(starts[:-1]):
            if tag not in tags:
                continue
            end = starts[pos + 1][0]
            block_text = "\n".join(lines[start:end]).lower()
            if not needles or any(needle in block_text for needle in needles):
                target_start = start
                target_end = end
                break
        if target_start is None or target_end is None:
            raise ValueError(f"no matching {section_type} section found for {entity_id!r}")

        replacement = str(new_content or "").strip("\n")
        if not replacement:
            raise ValueError("new_content is required")
        new_lines = lines[:target_start] + replacement.splitlines() + lines[target_end:]
        skeleton_path.write_text("\n".join(new_lines).rstrip() + "\n", encoding="utf-8")
        mark_project_file_change(project_root, "creative_output/outline_skeleton.md", source="morpheus_action")
        return json.dumps(
            {
                "path": "creative_output/outline_skeleton.md",
                "section_type": section_type,
                "entity_id": entity_id,
                "line_start": target_start + 1,
                "old_line_count": target_end - target_start,
                "new_line_count": len(replacement.splitlines()),
                "invalidation": "Phase 3+ dirty; graph will rehydrate from text",
            },
            ensure_ascii=False,
            indent=2,
        )

    def _edit_scene_draft(
        scene_number: int,
        edit_instructions: str,
        target_section: str | None = None,
        new_content: str | None = None,
    ) -> str:
        draft_path = _scene_draft_path(scene_number)
        if not draft_path.exists():
            raise FileNotFoundError(f"scene draft not found: {draft_path.relative_to(project_root).as_posix()}")
        _stash_before_edit(draft_path.relative_to(project_root).as_posix())
        original = draft_path.read_text(encoding="utf-8", errors="replace")
        if new_content is not None and str(new_content).strip():
            updated = str(new_content).strip("\n") + "\n"
            operation = "replaced_full_draft"
        else:
            timestamp = datetime.now(timezone.utc).isoformat()
            section = str(target_section or "full").strip() or "full"
            instructions = str(edit_instructions or "").strip()
            if not instructions:
                raise ValueError("edit_instructions is required when new_content is omitted")
            note = (
                "\n\n"
                f"///MORPHEUS_EDIT: scene_number={int(scene_number):02d}\n"
                f"| target_section: {section}\n"
                f"| edited_at: {timestamp}\n"
                f"| instructions: {instructions}\n"
            )
            updated = original.rstrip() + note
            operation = "appended_edit_note"
        draft_path.write_text(updated, encoding="utf-8")
        rel_path = draft_path.relative_to(project_root).as_posix()
        mark_project_file_change(project_root, rel_path, source="morpheus_action")
        return json.dumps(
            {
                "path": rel_path,
                "scene_number": int(scene_number),
                "operation": operation,
                "target_section": target_section or "full",
                "old_chars": len(original),
                "new_chars": len(updated),
                "invalidation": "Phase 3+ dirty; call reassemble_creative_output if scene drafts changed",
            },
            ensure_ascii=False,
            indent=2,
        )

    def _reassemble_creative_output() -> str:
        creative_dir = project_root / "creative_output"
        scenes_dir = creative_dir / "scenes"
        output_path = creative_dir / "creative_output.md"
        if not scenes_dir.exists():
            raise FileNotFoundError("creative_output/scenes directory not found")

        def _scene_sort_key(path: Path) -> int:
            match = re.search(r"scene_(\d+)_draft\.md$", path.name)
            return int(match.group(1)) if match else 10**9

        draft_paths = sorted(scenes_dir.glob("scene_*_draft.md"), key=_scene_sort_key)
        parts: list[str] = []
        for draft_path in draft_paths:
            text = draft_path.read_text(encoding="utf-8", errors="replace").strip()
            if text:
                parts.append(text)
        if not parts:
            raise ValueError("no scene draft content found")
        creative_dir.mkdir(parents=True, exist_ok=True)
        _stash_before_edit("creative_output/creative_output.md")
        assembled_text = "\n\n".join(parts).strip() + "\n"
        output_path.write_text(assembled_text, encoding="utf-8")
        mark_project_file_change(project_root, "creative_output/creative_output.md", source="morpheus_action")
        return json.dumps(
            {
                "path": "creative_output/creative_output.md",
                "scene_count": len(parts),
                "chars": len(assembled_text),
                "invalidation": "Phase 3+ dirty; graph will rehydrate from assembled text",
            },
            ensure_ascii=False,
            indent=2,
        )

    def _mark_text_dirty(rel_path: str) -> str:
        normalized = Path(str(rel_path or "")).as_posix().lstrip("./")
        if not normalized:
            raise ValueError("rel_path is required")
        if not normalized.startswith("creative_output/"):
            raise ValueError("mark_text_dirty only accepts creative_output/ paths")
        result = mark_project_file_change(project_root, normalized, source="morpheus_action")
        return json.dumps(
            {
                "path": normalized,
                "result": result,
            },
            ensure_ascii=False,
            indent=2,
        )

    def _query_graph_database(
        node_type: str,
        filters: dict[str, Any] | None = None,
        max_results: int | None = None,
    ) -> str:
        graph_v5 = load_graph_v5(project_root)
        if is_direct_graph(graph_v5):
            normalized_type = str(node_type or "").strip().lower().rstrip("s")
            collection_name = dict(
                event="events",
                cast="cast",
                location="locations",
                sublocation="sublocations",
                prop="props",
                dialogue="dialogue",
                scene="scenes",
                beat="beats",
                frame="frames",
                clip="video_clips",
                page="pages",
            ).get(normalized_type)
            if normalized_type in {"project", "world", "story", "spatial_world"}:
                candidate = graph_v5.get(normalized_type)
                results = [candidate] if isinstance(candidate, dict) else []
            elif collection_name is not None:
                results = [item for item in graph_v5.get(collection_name) or [] if isinstance(item, dict)]
            else:
                results = []

            def matches(item: dict[str, Any]) -> bool:
                for key, expected in (filters or {}).items():
                    actual = item.get(key)
                    if isinstance(actual, list):
                        if expected not in actual and actual != expected:
                            return False
                    elif actual != expected:
                        return False
                return True

            results = [item for item in results if matches(item)]
        else:
            store = GraphStore(project_root)
            if not store.exists():
                raise FileNotFoundError("narrative graph not found")
            results = query_graph(store.load(), node_type, filters or None)
        if max_results:
            results = results[: max(1, int(max_results))]
        return json.dumps(results, ensure_ascii=False, indent=2)

    def _get_frame_context_tool(frame_id: str) -> str:
        graph = _discovery_graph()
        context = get_frame_context(graph, frame_id)
        return json.dumps(context, ensure_ascii=False, indent=2, default=str)

    def _get_full_graph_snapshot(max_chars: int | None = None) -> str:
        payload = json.dumps(_authoritative_graph_payload(), ensure_ascii=False, indent=2)
        limit = max_chars or 200000
        if len(payload) > limit:
            payload = payload[:limit] + "\n...TRUNCATED..."
        return payload

    def _query_graph_relations(
        start_node: str,
        edge_type: str | None = None,
        direction: str = "out",
        max_results: int | None = None,
    ) -> str:
        graph = _discovery_graph()
        direction_normalized = str(direction or "out").strip().lower()
        if direction_normalized not in {"out", "in", "both"}:
            raise ValueError(f"unsupported relation direction: {direction}")

        relations: list[dict[str, Any]] = []
        for edge in graph.edges:
            edge_payload = edge.model_dump(mode="json") if hasattr(edge, "model_dump") else dict(edge)
            edge_kind = str(edge_payload.get("edge_type") or "").strip()
            if edge_type and edge_kind != edge_type:
                continue
            if direction_normalized in {"out", "both"} and edge_payload.get("source_id") == start_node:
                related_id = str(edge_payload.get("target_id") or "")
                related = _find_graph_node(graph, related_id)
                relations.append(
                    {
                        "direction": "out",
                        "edge": edge_payload,
                        "related_node_type": related[0] if related else None,
                        "related_node_id": related_id,
                        "related_node": related[1] if related else None,
                    }
                )
            if direction_normalized in {"in", "both"} and edge_payload.get("target_id") == start_node:
                related_id = str(edge_payload.get("source_id") or "")
                related = _find_graph_node(graph, related_id)
                relations.append(
                    {
                        "direction": "in",
                        "edge": edge_payload,
                        "related_node_type": related[0] if related else None,
                        "related_node_id": related_id,
                        "related_node": related[1] if related else None,
                    }
                )
        if max_results:
            relations = relations[: max(1, int(max_results))]
        return json.dumps(relations, ensure_ascii=False, indent=2)

    _ENTITY_KINDS = ("cast", "location", "prop", "dialogue_speaker", "state_tag")

    def _frame_matches_entity(frame: Any, kind: str, entity_id: str) -> tuple[bool, str | None]:
        """Whether entity_id appears in frame under kind, plus a short detail."""
        if kind == "cast":
            for item in getattr(frame, "cast_visible", None) or []:
                if str(getattr(item, "cast_id", "") or "").strip() == entity_id:
                    return True, (str(getattr(item, "state", "") or "").strip() or None)
            return False, None
        if kind == "location":
            return (str(getattr(frame, "location_id", "") or "").strip() == entity_id), None
        if kind == "prop":
            for item in getattr(frame, "prop_visible", None) or []:
                if str(getattr(item, "prop_id", "") or "").strip() == entity_id:
                    detail = (
                        str(getattr(item, "state", "") or getattr(item, "active_state_tag", "") or "").strip()
                        or None
                    )
                    return True, detail
            return False, None
        if kind == "dialogue_speaker":
            for turn in getattr(frame, "dialogue", None) or []:
                turn_cast = str(getattr(turn, "cast_id", "") or "").strip()
                turn_tag = str(getattr(turn, "speaker_tag", "") or "").strip()
                if entity_id in (turn_cast, turn_tag):
                    return True, (turn_tag or turn_cast or None)
            return False, None
        if kind == "state_tag":
            for item in getattr(frame, "cast_visible", None) or []:
                if str(getattr(item, "state", "") or "").strip() == entity_id:
                    return True, (str(getattr(item, "cast_id", "") or "").strip() or None)
            return False, None
        raise ValueError(f"unsupported entity kind: {kind!r}")

    def _find_frames_with_entity(
        kind: str,
        entity_id: str,
        scene_id: str | None = None,
        max_results: int | None = None,
    ) -> str:
        normalized_kind = str(kind or "").strip().lower()
        if normalized_kind not in _ENTITY_KINDS:
            raise ValueError(
                f"unsupported entity kind: {kind!r}; expected one of {', '.join(_ENTITY_KINDS)}"
            )
        target = str(entity_id or "").strip()
        if not target:
            raise ValueError("entity_id is required")
        graph = _discovery_graph()
        frames = getattr(graph, "frames", None) or {}
        scene_filter = str(scene_id or "").strip()
        matches: list[dict[str, Any]] = []
        for frame_id in _ordered_frame_ids(graph):
            frame = frames.get(frame_id)
            if frame is None:
                continue
            beat_id = str(getattr(frame, "beat_id", "") or "")
            if scene_filter and beat_id != scene_filter:
                continue
            matched, detail = _frame_matches_entity(frame, normalized_kind, target)
            if not matched:
                continue
            image_rel = _frame_image_rel(frame, frame_id)
            image_path = _resolve_optional_project_path(image_rel)
            video_rel = str(getattr(frame, "video_path", None) or frame_video_path(frame_id) or "").strip()
            video_path = _resolve_optional_project_path(video_rel)
            matches.append(
                {
                    "frame_id": frame_id,
                    "sequence_index": int(getattr(frame, "sequence_index", 0) or 0),
                    "scene_id": beat_id,
                    "detail": detail,
                    "shot_description": _clip_tool_text(getattr(frame, "shot_description", ""), 240),
                    "image_path": image_rel,
                    "image_exists": bool(image_path and image_path.exists()),
                    "video_exists": bool(video_path and video_path.exists()),
                }
            )
        if max_results:
            matches = matches[: max(1, int(max_results))]
        return json.dumps(
            {
                "kind": normalized_kind,
                "entity_id": target,
                "scene_id": scene_filter or None,
                "frame_count": len(matches),
                "frame_ids": [entry["frame_id"] for entry in matches],
                "frames": matches,
            },
            ensure_ascii=False,
            indent=2,
        )

    def _find_frames_with_cast(
        cast_id: str,
        scene_id: str | None = None,
        max_results: int | None = None,
    ) -> str:
        # Thin backward-compatible alias over _find_frames_with_entity("cast", ...)
        # that preserves the original cast_id / cast_state field names.
        payload = json.loads(
            _find_frames_with_entity("cast", cast_id, scene_id=scene_id, max_results=max_results)
        )
        payload["cast_id"] = payload.pop("entity_id")
        payload.pop("kind", None)
        for frame in payload["frames"]:
            frame["cast_state"] = frame.pop("detail")
        return json.dumps(payload, ensure_ascii=False, indent=2)

    def _resolve_reference(text: str, kind: str | None = None) -> str:
        """Map a natural-language reference to canonical graph id(s).

        Handles scene<->beat aliasing, entity name->id (cast/location/prop),
        frame-range expansion (#8-#10 / f_008-f_010), and a fuzzy
        "did you mean" fallback. Read-only.
        """
        raw = str(text or "").strip()
        if not raw:
            raise ValueError("text is required")
        graph = _discovery_graph()
        order = _ordered_frame_ids(graph)
        kind_filter = str(kind or "").strip().lower() or None

        # 1. Frame-range / single-frame expansion: "#8-#10", "f_008-f_010", "8".
        range_match = re.match(
            r"^#?\s*(?:f_?)?(\d{1,4})\s*(?:[-–to]+\s*#?\s*(?:f_?)?(\d{1,4}))?\s*$",
            raw,
            re.IGNORECASE,
        )
        if (kind_filter in (None, "frame")) and range_match:
            start = int(range_match.group(1))
            end = int(range_match.group(2)) if range_match.group(2) else start
            if start > end:
                start, end = end, start
            existing = {fid for fid in order}
            expanded = [f"f_{n:03d}" for n in range(start, end + 1)]
            present = [fid for fid in expanded if fid in existing]
            return json.dumps(
                {
                    "query": raw,
                    "kind": "frame",
                    "matches": [{"id": fid, "type": "frame", "name": fid, "score": 1.0} for fid in present],
                    "expanded_frame_ids": present,
                    "missing_frame_ids": [fid for fid in expanded if fid not in existing],
                },
                ensure_ascii=False,
                indent=2,
            )

        candidates: list[dict[str, Any]] = []
        lowered = raw.lower()

        def _consider(node_id: str, node_type: str, name: str) -> None:
            node_id = str(node_id or "").strip()
            name = str(name or "").strip()
            if not node_id:
                return
            id_l, name_l = node_id.lower(), name.lower()
            if lowered == id_l or lowered == name_l:
                score = 1.0
            elif lowered in id_l or lowered in name_l or (name_l and name_l in lowered):
                score = 0.7
            else:
                tokens = {t for t in re.split(r"[^a-z0-9]+", lowered) if t}
                target_tokens = {t for t in re.split(r"[^a-z0-9]+", f"{id_l} {name_l}") if t}
                overlap = tokens & target_tokens
                if not overlap:
                    return
                score = 0.3 + 0.2 * (len(overlap) / max(1, len(tokens)))
            candidates.append({"id": node_id, "type": node_type, "name": name or node_id, "score": round(score, 3)})

        # 2. Scene<->beat aliasing. Scenes ARE beats; map "scene 2"/"scene_02".
        if kind_filter in (None, "scene", "beat"):
            scene_num = re.match(r"^scene[\s_-]*0*(\d{1,3})$", lowered)
            beats = getattr(graph, "beats", None) or {}
            for beat_id in beats:
                bid_l = str(beat_id).lower()
                if lowered == bid_l:
                    candidates.append({"id": beat_id, "type": "scene", "name": beat_id, "score": 1.0})
                elif scene_num:
                    num = int(scene_num.group(1))
                    # Match scene_02 exactly, or an id ending in the number as a
                    # whole segment (b2) — but not scene_12/scene_22 for "scene 2".
                    if f"scene_{num:02d}" == bid_l or re.search(rf"(?<!\d){num}$", bid_l):
                        candidates.append({"id": beat_id, "type": "scene", "name": beat_id, "score": 0.8})

        # 3. Entity name->id for cast/location/prop.
        registries = (
            ("cast", getattr(graph, "cast", None) or {}),
            ("location", getattr(graph, "locations", None) or {}),
            ("prop", getattr(graph, "props", None) or {}),
        )
        for node_type, registry in registries:
            if kind_filter not in (None, node_type):
                continue
            for node_id, node in registry.items():
                name = getattr(node, "name", "") if not isinstance(node, dict) else node.get("name", "")
                _consider(node_id, node_type, name)

        # Dedup by id keeping the highest score; rank desc.
        best: dict[str, dict[str, Any]] = {}
        for cand in candidates:
            prev = best.get(cand["id"])
            if prev is None or cand["score"] > prev["score"]:
                best[cand["id"]] = cand
        ranked = sorted(best.values(), key=lambda c: (-c["score"], c["id"]))[:10]
        return json.dumps(
            {"query": raw, "kind": kind_filter, "matches": ranked, "expanded_frame_ids": None},
            ensure_ascii=False,
            indent=2,
        )

    def _get_project_index() -> str:
        """Cheap orienting table-of-contents read (counts, id lists, rollups)."""
        graph = _discovery_graph()
        order = _ordered_frame_ids(graph)
        frames = getattr(graph, "frames", None) or {}
        cast = getattr(graph, "cast", None) or {}
        locations = getattr(graph, "locations", None) or {}
        props = getattr(graph, "props", None) or {}
        beats = getattr(graph, "beats", None) or {}
        dialogue = getattr(graph, "dialogue", None) or {}

        scene_to_frames: dict[str, list[str]] = {}
        cast_frame_counts: dict[str, int] = {}
        for frame_id in order:
            frame = frames.get(frame_id)
            if frame is None:
                continue
            beat_id = str(getattr(frame, "beat_id", "") or "")
            if beat_id:
                scene_to_frames.setdefault(beat_id, []).append(frame_id)
            seen_cast: set[str] = set()
            for item in getattr(frame, "cast_visible", None) or []:
                cid = str(getattr(item, "cast_id", "") or "").strip()
                if cid and cid not in seen_cast:
                    seen_cast.add(cid)
                    cast_frame_counts[cid] = cast_frame_counts.get(cid, 0) + 1

        scene_ranges = {
            scene: {"frame_count": len(fids), "first": fids[0], "last": fids[-1]}
            for scene, fids in scene_to_frames.items()
        }

        def _name_map(registry: dict[str, Any]) -> dict[str, str]:
            out: dict[str, str] = {}
            for node_id, node in registry.items():
                name = getattr(node, "name", "") if not isinstance(node, dict) else node.get("name", "")
                out[str(node_id)] = str(name or node_id)
            return out

        try:
            manifest = json.loads((project_root / "project_manifest.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            manifest = {}

        return json.dumps(
            {
                "counts": {
                    "frames": len(order),
                    "cast": len(cast),
                    "locations": len(locations),
                    "props": len(props),
                    "scenes": len(beats),
                    "dialogue": len(dialogue),
                },
                "status": str(manifest.get("status") or ""),
                "frame_order": order,
                "cast": _name_map(cast),
                "locations": _name_map(locations),
                "props": _name_map(props),
                "scenes": sorted(scene_ranges.keys()),
                "scene_frame_ranges": scene_ranges,
                "cast_frame_counts": cast_frame_counts,
            },
            ensure_ascii=False,
            indent=2,
        )

    def _frame_ids_for_reference(ref: str) -> tuple[list[str], str]:
        """Resolve one reference string to ordered frame ids + how it resolved.

        Accepts explicit "kind:id" (cast:cast_mei), frame ids/ranges, scene
        references, or entity names (via resolve_reference's fuzzy match).
        """
        ref = str(ref or "").strip()
        if not ref:
            return [], "unresolved"
        # An exact frame id resolves to itself. Nothing did this before, so the
        # one reference the agent is most likely to hold — a frame id it just
        # got back from its own discovery tools — came back as `missing`, and
        # `plan_preview` then priced an empty set and reported the edit as
        # costing nothing. Checked before the `kind:` split because a frame id
        # may legitimately contain a colon.
        frames_registry = getattr(_discovery_graph(), "frames", None) or {}
        if ref in frames_registry:
            return [ref], "frame"
        if ":" in ref:
            kind, _, rid = ref.partition(":")
            kind, rid = kind.strip().lower(), rid.strip()
            if kind in _ENTITY_KINDS and rid:
                payload = json.loads(_find_frames_with_entity(kind, rid))
                return payload["frame_ids"], f"{kind}:{rid}"
            # `frame:<id>` is the form the agent's own prose markup uses.
            if kind == "frame" and rid in frames_registry:
                return [rid], "frame"
        resolved = json.loads(_resolve_reference(ref))
        if resolved.get("kind") == "frame" and resolved.get("expanded_frame_ids") is not None:
            return list(resolved["expanded_frame_ids"]), "frame_range"
        matches = resolved.get("matches") or []
        if not matches:
            return [], "unresolved"
        top = matches[0]
        top_type, top_id = str(top.get("type")), str(top.get("id"))
        if top_type in ("scene", "beat"):
            graph = _discovery_graph()
            beat = (getattr(graph, "beats", None) or {}).get(top_id)
            frame_ids = list(getattr(beat, "frame_ids", None) or []) if beat is not None else []
            if not frame_ids:
                frames = getattr(graph, "frames", None) or {}
                frame_ids = [
                    fid for fid in _ordered_frame_ids(graph)
                    if str(getattr(frames.get(fid), "beat_id", "") or "") == top_id
                ]
            return frame_ids, f"scene:{top_id}"
        if top_type in ("cast", "location", "prop"):
            payload = json.loads(_find_frames_with_entity(top_type, top_id))
            return payload["frame_ids"], f"{top_type}:{top_id}"
        return [], "unresolved"

    def _plan_edit(request: str = "", target_refs: list[str] | None = None) -> str:
        """Read-only preflight: resolve the target frame set for a proposed edit,
        confirm the references resolve, and describe exactly what would be touched
        BEFORE any mutation."""
        refs = [str(r).strip() for r in (target_refs or []) if str(r).strip()]
        order = _ordered_frame_ids(_discovery_graph())
        order_index = {fid: i for i, fid in enumerate(order)}
        resolved: set[str] = set()
        per_ref: list[dict[str, Any]] = []
        missing: list[str] = []
        def _names_this_node(ref_text: str, resolved_as: str) -> bool:
            """Did the caller name this node, rather than land near it?

            `resolve_reference` matches fuzzily on ids: on a project with one
            cast member, the invented id `cast_nobody_at_all` comes back as
            `cast:cast_ines_varo`. A guess like that with zero frames must stay
            in `missing_refs` — promoting it would hand the agent a
            confident-looking target it never asked for, and the next step is
            an edit applied to the wrong entity.

            But people write "Captain Ines Varo" for a node named "Ines Varo",
            and requiring an exact string rejected that — the live World-gate
            edit resolved the location and then stalled on the cast because of
            the honorific. Containment of the node's NAME is the discriminator
            that admits the title while still rejecting the invented id, which
            shares an id prefix but none of the name.
            """
            kind, _, node_id = str(resolved_as or "").partition(":")
            if not node_id:
                return False
            candidate = ref_text.strip().lower()
            if candidate in {node_id.lower(), f"{kind.lower()}:{node_id.lower()}"}:
                return True
            name = str((get_graph_node(project_root, kind, node_id) or {}).get("name") or "").strip().lower()
            if not name:
                return False
            # Either direction: "Captain Ines Varo" contains "Ines Varo", and
            # "Ines" is contained by it. Both are the human naming the node.
            return name in candidate or candidate in name

        # Resolved to a real node, but that node has no frames yet. Before this
        # was split out, these were reported as `missing_refs` — so at a World
        # gate, where nothing has been framed, every entity read as "did not
        # resolve". Live, that made the agent abandon a rename with "plan
        # preview found zero matches for Anvil Nine ... or Captain Ines Varo"
        # for entities that were both present in the graph.
        frameless: list[dict[str, str]] = []
        for ref in refs:
            frame_ids, resolved_as = _frame_ids_for_reference(ref)
            per_ref.append({"ref": ref, "resolved_as": resolved_as, "frame_ids": frame_ids})
            if frame_ids:
                resolved.update(frame_ids)
            elif resolved_as != "unresolved" and _names_this_node(ref, resolved_as):
                frameless.append({"ref": ref, "resolved_as": resolved_as})
            else:
                missing.append(ref)
        ordered_ids = sorted(resolved, key=lambda fid: order_index.get(fid, len(order_index)))
        if not refs:
            summary = (
                "No target_refs given. Pass the frames or entities to target as ids or prose "
                "(e.g. 'scene 2', 'Mei', 'cast:cast_mei', '#8-#10') so I can resolve the exact frame set."
            )
        else:
            summary = f"Resolved {len(ordered_ids)} frame(s) from {len(refs)} reference(s)."
            if frameless:
                names = ", ".join(item["resolved_as"] for item in frameless)
                summary += (
                    f" {len(frameless)} reference(s) resolved to a node with no frames yet"
                    f" ({names}) — the node EXISTS and can be edited directly with"
                    " update_graph_node; it simply has nothing rendered to re-render."
                )
            if missing:
                summary += f" {len(missing)} did not resolve: {', '.join(missing)}."
        return json.dumps(
            {
                "request": str(request or ""),
                "target_refs": refs,
                "resolved_frame_ids": ordered_ids,
                "missing_refs": missing,
                "resolved_without_frames": frameless,
                "per_ref": per_ref,
                "summary": summary,
            },
            ensure_ascii=False,
            indent=2,
        )

    def _verify_edit(frame_ids: list[str], expect: dict[str, Any] | None = None) -> str:
        """Read-only post-condition check: re-read frames and confirm expected
        fields/media are present after an edit."""
        ids = [str(f).strip() for f in (frame_ids or []) if str(f).strip()]
        if not ids:
            raise ValueError("frame_ids is required")
        expect = expect if isinstance(expect, dict) else {}
        contains = str(expect.get("shot_description_contains") or "").strip().lower()
        graph = _discovery_graph()
        frames = getattr(graph, "frames", None) or {}
        verified: list[dict[str, Any]] = []
        failed: list[dict[str, Any]] = []
        for fid in ids:
            frame = frames.get(fid)
            if frame is None:
                failed.append({"frame_id": fid, "reason": "frame not found in graph"})
                continue
            image_path = _resolve_optional_project_path(_frame_image_rel(frame, fid))
            image_ok = bool(image_path and image_path.exists())
            video_rel = str(getattr(frame, "video_path", None) or frame_video_path(fid) or "").strip()
            video_path = _resolve_optional_project_path(video_rel)
            video_ok = bool(video_path and video_path.exists())
            reasons: list[str] = []
            if expect.get("image", True) and not image_ok:
                reasons.append("image missing")
            if expect.get("video") and not video_ok:
                reasons.append("video missing")
            if contains and contains not in str(getattr(frame, "shot_description", "") or "").lower():
                reasons.append(f"shot_description missing {contains!r}")
            record = {"frame_id": fid, "image_exists": image_ok, "video_exists": video_ok}
            if reasons:
                failed.append({**record, "reason": "; ".join(reasons)})
            else:
                verified.append(record)
        return json.dumps(
            {"verified": verified, "failed": failed, "all_ok": not failed},
            ensure_ascii=False,
            indent=2,
        )

    def _read_edit_ledger(limit: int | None = None, frame_id: str | None = None) -> str:
        from pipeline.agent.operations.edit_ledger import read_ledger
        entries = read_ledger(project_root, limit=int(limit or 20), frame_id=frame_id)
        return json.dumps({"count": len(entries), "entries": entries}, ensure_ascii=False, indent=2)

    def _get_operation_status(job_id: str) -> str:
        """Read a background operation (mass_edit) job's status/progress/result
        from the pipeline_jobs store. Returns found=False when the job is unknown
        or job persistence is unavailable (graceful, never raises)."""
        import asyncio

        from pipeline.agent.operations.mass_edit.runner import get_mass_edit_job

        job = str(job_id or "").strip()
        if not job:
            raise ValueError("job_id is required")
        row = asyncio.run(get_mass_edit_job(project_root.name, job))
        if not row:
            return json.dumps(
                {
                    "job_id": job,
                    "found": False,
                    "detail": "No job with that id, or background job persistence is unavailable.",
                },
                ensure_ascii=False,
                indent=2,
            )
        return json.dumps(
            {
                "job_id": job,
                "found": True,
                "status": row.get("status"),
                "progress": row.get("progress"),
                "message": row.get("message"),
                "result": row.get("result") or {},
            },
            ensure_ascii=False,
            indent=2,
        )

    def _graph_read(node_type: str, node_id: str | None = None, max_results: int | None = None) -> str:
        if node_id:
            normalized = str(node_type or "").strip().lower().rstrip("s")
            collections = {
                "event": "event" + "s",
                "cast": "cast",
                "location": "locations",
                "prop": "props",
                "scene": "scenes",
                "beat": "beats",
                "frame": "frames",
                "dialogue": "dialogue",
            }
            payload = _authoritative_graph_payload()
            collection = payload.get(collections.get(normalized, normalized))
            candidates = collection.values() if isinstance(collection, dict) else collection or []
            id_keys = {"id", f"{normalized}_id", "node_id"}
            for candidate in candidates:
                if isinstance(candidate, dict) and str(next((candidate.get(key) for key in id_keys if candidate.get(key)), "")) == str(node_id):
                    return json.dumps(candidate, ensure_ascii=False, indent=2)
            raise FileNotFoundError(f"graph node not found: {node_type}:{node_id}")
        return _query_graph_database(node_type, max_results=max_results)

    def _graph_search(query: str, node_type: str | None = None, max_results: int | None = None) -> str:
        needle = str(query or "").strip().lower()
        if not needle:
            raise ValueError("query is required")
        types = [str(node_type).strip()] if node_type else [
            "cast", "location", "prop", "scene", "beat", "frame", "dialogue"
        ]
        matches: list[dict[str, Any]] = []
        for current_type in types:
            try:
                rows = json.loads(_query_graph_database(current_type))
            except Exception:
                rows = []
            if not isinstance(rows, list):
                rows = [rows] if isinstance(rows, dict) else []
            for row in rows:
                if not isinstance(row, dict):
                    continue
                haystack = json.dumps(row, ensure_ascii=False, sort_keys=True).lower()
                if needle in haystack:
                    matches.append({"node_type": current_type, "node": row})
        if max_results:
            matches = matches[: max(1, int(max_results))]
        return json.dumps({"query": query, "matches": matches}, ensure_ascii=False, indent=2)

    def _source_excerpt(
        document_id: str,
        start: int | None = None,
        end: int | None = None,
        excerpt: str | None = None,
    ) -> str:
        index_path = project_root / "source_files" / "source_index.json"
        try:
            index = json.loads(index_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise FileNotFoundError("source index not found") from exc
        record = (index.get("documents") or {}).get(str(document_id))
        if not isinstance(record, dict):
            raise FileNotFoundError(f"source document not found: {document_id}")
        normalized_path = str(record.get("normalized_path") or "").replace("\\", "/")
        path = _resolve_read_path(normalized_path)
        text_value = path.read_text(encoding="utf-8")
        if excerpt:
            needle = str(excerpt)
            start_offset = text_value.find(needle)
            if start_offset < 0:
                raise ValueError("excerpt is not present in normalized source")
            end_offset = start_offset + len(needle)
        else:
            start_offset = max(0, int(start or 0))
            end_offset = len(text_value) if end is None else int(end)
        if end_offset < start_offset or end_offset > len(text_value):
            raise ValueError("source excerpt bounds are invalid")
        value = text_value[start_offset:end_offset]
        return json.dumps(
            {
                "document_id": document_id,
                "normalized_sha256": record.get("normalized_sha256") or "",
                "start": start_offset,
                "end": end_offset,
                "excerpt": value,
            },
            ensure_ascii=False,
            indent=2,
        )

    def _direct_graph_model() -> Any | None:
        """The validated v5 graph, or None on legacy-manifest projects."""
        from pipeline.graph.v5.models import NarrativeGraphV5

        payload = load_graph_v5(project_root)
        if not is_direct_graph(payload):
            return None
        try:
            return NarrativeGraphV5.model_validate(payload)
        except Exception:  # noqa: BLE001 - costing degrades, it never blocks
            return None

    def _estimate_edit_cost(
        node_kind: str,
        node_id: str,
        mode: str = "targeted",
        state_tag: str = "",
        scene_id: str = "",
        max_frames: int | None = None,
    ) -> str:
        from pipeline.agent.edit_cost import quote_edit

        graph = _direct_graph_model()
        if graph is None:
            # Legacy manifest projects have no v5 DAG to expand, so there is no
            # honest quote to give. Say so rather than returning a zero the
            # model would read as "free".
            return json.dumps(
                {
                    "available": False,
                    "reason": "cost estimation requires a direct graph-v5 project",
                },
                ensure_ascii=False,
                indent=2,
            )
        # quote_edit expands the DAG from the target but never checks the target
        # is real, so a hallucinated id came back `available: true` with a price
        # attached — on Phycho Cheer it quoted cast_julie_rivera, which does not
        # exist. A quote for a node that isn't there is worse than no quote:
        # the approval card shows the user a cost for nothing.
        kind_norm = str(node_kind or "").strip().lower()
        target = str(node_id or "").strip()
        check_types: tuple[str, ...] = ()
        if kind_norm == "entity":
            check_types = ("cast", "location", "prop")
        elif kind_norm in {"scene", "beat", "frame"}:
            check_types = (kind_norm,)
        if target and check_types:
            known = {i for t in check_types for i in _known_node_ids(t)}
            if known and target not in known:
                near = sorted({n for t in check_types for n in _near_miss_node_ids(t, target)})
                return json.dumps(
                    {
                        "available": False,
                        "reason": f"no {kind_norm} node with id '{target}' — nothing to price",
                        "did_you_mean": near,
                    },
                    ensure_ascii=False,
                    indent=2,
                )

        estimate = quote_edit(
            graph,
            kind=str(node_kind or "").strip(),
            target_id=target,
            mode="cascade" if str(mode or "").strip().lower() == "cascade" else "targeted",
            state_tag=str(state_tag or ""),
            scene_id=str(scene_id or ""),
            max_frames=int(max_frames) if max_frames else None,
            project_dir=project_root,
        )
        payload = {"available": True, **estimate.to_form()}
        _record_operation_event(
            "morpheus_estimate_edit_cost",
            {
                "node_kind": node_kind,
                "node_id": node_id,
                "mode": payload["target"]["mode"],
                "credits_billed": payload["credits_billed"],
                "total_nodes": payload["affected"]["total_nodes"],
            },
        )
        return json.dumps(payload, ensure_ascii=False, indent=2)

    def _auto_cost_for_operation(operation: dict[str, Any]) -> dict[str, Any] | None:
        """Cost a preview's operation without waiting to be asked.

        The model is not a reliable narrator of its own price: before this,
        ``estimated_cost_units`` was whatever it put in the payload and
        ``estimated_provider_calls`` defaulted to 1. Deriving the quote from
        the operation's own target means the form carries computed numbers even
        when the model skips ``estimate_edit_cost`` — which is exactly the case
        where a fabricated price would otherwise reach the user.
        """
        node_kind = str(
            operation.get("node_type") or operation.get("node_kind") or ""
        ).strip()
        node_id = str(operation.get("node_id") or operation.get("target_id") or "").strip()
        if not node_kind or not node_id:
            return None
        graph = _direct_graph_model()
        if graph is None:
            return None
        # cast/prop/location are all `entity` to the DAG; anything else passes
        # through so frame/scene/page edits cost against their own kind.
        if node_kind in {"cast", "prop", "location", "sublocation"}:
            node_kind = "entity"
        try:
            from pipeline.agent.edit_cost import quote_edit

            estimate = quote_edit(
                graph,
                kind=node_kind,
                target_id=node_id,
                mode="cascade" if operation.get("cascade") else "targeted",
                state_tag=str(operation.get("state_tag") or ""),
                scene_id=str(operation.get("scene_id") or ""),
                project_dir=project_root,
            )
        except Exception:  # noqa: BLE001 - a preview still previews without a price
            logging.getLogger(__name__).debug("auto_cost_unavailable", exc_info=True)
            return None
        return estimate.to_form()

    def _cost_for_frames(frame_ids: list[str]) -> dict[str, Any] | None:
        """Price a re-render of exactly these frames.

        The operation-based quote above needs a node_kind/node_id the model
        only supplies when it passes a full operation payload. A preview that
        merely resolved target_refs has something better — the actual frame
        list — and the number of images IS the cost. Without this the preview
        reported "zero provider calls, no cost" for a real edit, which the
        agent then relayed to the user as free.
        """
        ids = [str(item).strip() for item in frame_ids if str(item).strip()]
        if not ids:
            return None
        graph = _direct_graph_model()
        if graph is None:
            return None
        try:
            from pipeline.agent.edit_cost import EditScope, estimate_edit_cost

            frame_set = set(ids)
            scope = EditScope(
                kind="frame",
                target_id=ids[0],
                mode="targeted",
                frame_ids=tuple(ids),
                # Clips and pages ride the frames they are built from, so a
                # frame re-render that feeds one has to carry its cost too.
                clip_beat_ids=tuple(
                    dict.fromkeys(
                        clip.beat_id
                        for clip in graph.video_clips
                        if clip.hero_frame_id in frame_set
                    )
                ),
                page_ids=tuple(
                    page.page_id
                    for page in graph.pages
                    if any(fid in frame_set for fid in page.frame_ids)
                ),
            )
            return estimate_edit_cost(
                graph, scope, project_dir=project_root
            ).to_form()
        except Exception:  # noqa: BLE001 - a preview still previews without a price
            logging.getLogger(__name__).debug("frame_cost_unavailable", exc_info=True)
            return None

    def _plan_preview(
        request: str = "",
        target_refs: list[str] | None = None,
        operation: dict[str, Any] | None = None,
    ) -> str:
        refs = [str(item).strip() for item in (target_refs or []) if str(item).strip()]
        try:
            resolved = json.loads(_plan_edit(request=request, target_refs=refs))
        except Exception as exc:  # noqa: BLE001 - preview should report unresolved targets
            resolved = {"target_refs": refs, "resolved_frame_ids": [], "missing_refs": [str(exc)]}
        preview_id = "preview_" + uuid.uuid4().hex[:16]
        operation_payload = dict(operation or {})
        current_graph_hash = _graph_content_hash()
        expected_graph_hash = str(operation_payload.get("expected_graph_hash") or "").strip()
        if expected_graph_hash and expected_graph_hash != current_graph_hash:
            raise ValueError("expected_graph_hash does not match the current graph")
        affected_ids = list(dict.fromkeys([
            *(str(item) for item in resolved.get("resolved_frame_ids") or []),
            *(str(item) for item in operation_payload.get("target_ids") or []),
        ]))
        # Computed, never quoted from the model. `cost` carries the affected-node
        # breakdown and both credit figures; the flat estimated_* fields below
        # are derived from it so older readers see the same numbers instead of
        # the model's own guess.
        cost = _auto_cost_for_operation(operation_payload) if operation_payload else None
        if cost is None:
            # No operation payload (or one without a target) — price the frames
            # the refs actually resolved to. A preview that knows which images
            # it touches always knows what it costs.
            cost = _cost_for_frames(list(resolved.get("resolved_frame_ids") or []))
        # Distinguishes "priced at zero" from "never priced". Reporting an
        # unpriced plan as 0 provider calls is what let the agent tell a user
        # an edit was free, which is worse than admitting it is unknown.
        priced = cost is not None
        payload = {
            "preview_id": preview_id,
            "project_id": project_root.name,
            "graph_content_hash": current_graph_hash,
            "request": str(request or ""),
            "target_refs": refs,
            "resolved_frame_ids": resolved.get("resolved_frame_ids") or [],
            "missing_refs": resolved.get("missing_refs") or [],
            "affected_ids": affected_ids,
            "operation": operation_payload,
            "cost": cost,
            "estimated_provider_calls": (
                sum(line["count"] for line in cost["lines"])
                if cost
                else int(operation_payload.get("estimated_provider_calls") or (1 if operation_payload else 0))
            ),
            "estimated_asset_count": (
                cost["affected"]["total_nodes"] if cost else len(affected_ids)
            ),
            "estimated_cost_units": (
                cost["credits_billed"] if cost else operation_payload.get("estimated_cost_units")
            ),
            "priced": priced,
            "pricing_note": (
                ""
                if priced
                else (
                    "This plan is UNPRICED, not free. Do not tell the user it costs "
                    "nothing — say the price could not be computed, or call "
                    "estimate_edit_cost for the target before proposing it."
                )
            ),
            "status": "ready" if not resolved.get("missing_refs") else "needs_review",
        }
        preview_store[preview_id] = payload
        _record_operation_event("morpheus_plan_preview", {"preview_id": preview_id, "affected_ids": affected_ids})
        return json.dumps(payload, ensure_ascii=False, indent=2)

    def _spend_actor_id() -> str:
        """The human this commit is billed to.

        The authenticated caller of the current sidecar request first, then the
        owner this process was spawned for. Never the agent: a spend
        authorization records who consented, and an agent-authored actor id
        would make an unattributable charge look approved.
        """
        try:
            from web.sidecar_identity_context import (
                current_request_user_ctx,
                resolve_spawn_owner_user_id,
            )

            actor = str((current_request_user_ctx() or {}).get("id") or "").strip()
            return actor or str(resolve_spawn_owner_user_id() or "").strip()
        except Exception:  # noqa: BLE001 - no identity surface (CLI/tests)
            return ""

    def _spend_grant_for_preview(preview: dict[str, Any], idempotency_key: str) -> Any:
        """Permission to pay for this commit, capped at the quoted price.

        Returns None — meaning "no permission" — whenever the pieces that make
        consent meaningful are missing: no computed cost (nothing was quoted),
        or no identifiable actor (nobody to attribute the charge to). The
        render then fails at the spend gate, which is the correct outcome: a
        plan the user was never shown a price for must not bill them.
        """
        cost = preview.get("cost")
        if not isinstance(cost, dict):
            return None
        try:
            quoted_usd = float(cost.get("total_usd") or 0.0)
        except (TypeError, ValueError):
            return None
        if quoted_usd <= 0:
            return None
        actor = _spend_actor_id()
        if not actor:
            return None
        from pipeline.ensemble.media_runtime import SpendGrant

        return SpendGrant(
            actor_id=actor,
            max_usd=quoted_usd,
            idempotency_key=f"morpheus-commit:{idempotency_key}"[:200],
        )

    def _apply_operation(operation: dict[str, Any], spend_grant: Any = None) -> str:
        kind = str(operation.get("kind") or operation.get("type") or "").strip().lower()
        if kind in {"update_graph_node", "graph_write"}:
            patches = operation.get("patches")
            if isinstance(patches, list):
                return _update_graph_nodes(patches, verify=True)
            return _update_graph_node(
                str(operation.get("node_type") or ""),
                str(operation.get("node_id") or ""),
                dict(operation.get("updates") or {}),
            )
        if kind in {"create_graph_node", "graph_add"}:
            return _create_graph_node(str(operation.get("node_type") or ""), dict(operation.get("data") or {}))
        if kind in {"delete_graph_node", "graph_delete"}:
            return _delete_graph_node(str(operation.get("node_type") or ""), str(operation.get("node_id") or ""))
        if kind in {"run_dirty_media", "dirty_media"}:
            return _run_dirty_media(kinds=operation.get("kinds"))
        if kind in {"render", "regenerate"}:
            # The whole point of the costed approval card. Before this, a
            # confirmed plan could only rewrite graph *text*: the user approved
            # "make her jacket red", paid the quoted credits, and the pictures
            # never changed. A commit that cannot re-render cannot deliver the
            # edit it charged for.
            targets = operation.get("targets")
            if not isinstance(targets, list) or not targets:
                targets = [
                    {
                        "node_type": operation.get("node_type"),
                        "node_id": operation.get("node_id"),
                    }
                ]
            results: list[dict[str, Any]] = []
            for item in targets:
                if not isinstance(item, dict):
                    continue
                node_type = str(item.get("node_type") or item.get("kind") or "").strip().lower()
                node_id = str(item.get("node_id") or item.get("id") or "").strip()
                handler = {
                    "frame": _regenerate_frame_image,
                    "cast": _regenerate_cast_composite,
                    "location": _regenerate_location_reference,
                    "prop": _regenerate_prop_reference,
                    "clip": _regenerate_video_clip,
                }.get(node_type)
                if handler is None:
                    raise ValueError(
                        f"unsupported render target kind: {node_type or 'missing node_type'}"
                    )
                if not node_id:
                    raise ValueError(f"render target of kind {node_type} requires an id")
                # Keep going after a per-target failure so one dead node cannot
                # strand the rest of an approved batch half-rendered with no
                # record of which half. Every outcome is reported.
                try:
                    results.append(
                        {
                            "node_type": node_type,
                            "node_id": node_id,
                            "ok": True,
                            "result": json.loads(
                                handler(node_id, spend_grant=spend_grant)
                            ),
                        }
                    )
                except Exception as exc:  # noqa: BLE001 - reported, not swallowed
                    results.append(
                        {
                            "node_type": node_type,
                            "node_id": node_id,
                            "ok": False,
                            "failure": f"{type(exc).__name__}: {exc}"[:300],
                        }
                    )
            return json.dumps(
                {
                    "applied": True,
                    "kind": "render",
                    "rendered": [item for item in results if item["ok"]],
                    "failed": [item for item in results if not item["ok"]],
                    "ok": all(item["ok"] for item in results),
                },
                ensure_ascii=False,
                indent=2,
            )
        raise ValueError(f"unsupported plan operation: {kind or 'missing kind'}")

    def _plan_commit(preview_id: str, idempotency_key: str, confirmed: bool) -> str:
        if not confirmed:
            raise PermissionError("plan_commit requires explicit confirmed=true")
        key = str(idempotency_key or "").strip()
        if not key:
            raise ValueError("idempotency_key is required")
        if key in idempotency_results:
            return idempotency_results[key]
        preview = preview_store.get(str(preview_id or "").strip())
        if not preview:
            raise KeyError("preview not found or expired")
        current_hash = _graph_content_hash()
        if current_hash != preview.get("graph_content_hash"):
            raise ValueError("graph changed after preview; create a new plan_preview")
        operation = dict(preview.get("operation") or {})
        # The approval the user actually gave, turned into permission to pay.
        # The ceiling is the quote from `estimate_edit_cost` that was shown on
        # the card — not a number the model chose here, and not open-ended. A
        # preview with no computed cost mints no grant, so an unpriced plan can
        # never spend: it fails at the gate exactly as before.
        grant = _spend_grant_for_preview(preview, key)
        result = (
            json.loads(_apply_operation(operation, spend_grant=grant))
            if operation
            else {"applied": False, "detail": "preview had no mutation operation"}
        )
        payload = {
            "committed": bool(operation),
            "preview_id": preview_id,
            "idempotency_key": key,
            "graph_content_hash_before": current_hash,
            "authorized_max_usd": getattr(grant, "max_usd", None),
            "result": result,
        }
        encoded = json.dumps(payload, ensure_ascii=False, indent=2)
        idempotency_results[key] = encoded
        _record_operation_event("morpheus_plan_commit", {"preview_id": preview_id, "idempotency_key": key})
        return encoded

    def _job_status(job_id: str) -> str:
        payload = json.loads(_get_operation_status(job_id))
        if not payload.get("found"):
            try:
                import asyncio
                from persistence import get_pipeline_jobs_persistence

                persistence = get_pipeline_jobs_persistence()
                getter = getattr(persistence, "get_pipeline_job", None) if persistence is not None else None
                row = asyncio.run(getter(project_root.name, str(job_id))) if getter else None
                if row:
                    job_payload = row.get("payload") if isinstance(row.get("payload"), dict) else {}
                    payload = {
                        "found": True,
                        "status": row.get("status"),
                        "progress": job_payload.get("progress") or row.get("progress") or 0,
                        "message": job_payload.get("message") or row.get("message") or "",
                        "result": job_payload.get("result") or row.get("result"),
                        "error": row.get("error") or job_payload.get("error"),
                    }
            except Exception:  # noqa: BLE001 - job polling remains best-effort
                logging.getLogger(__name__).debug("pipeline_job_status_unavailable", exc_info=True)
        return json.dumps(
            {
                "job_id": job_id,
                "found": bool(payload.get("found")),
                "status": payload.get("status") or "unknown",
                "progress": payload.get("progress") or 0,
                "message": payload.get("message") or payload.get("detail") or "",
                "result": payload.get("result"),
                "failure": payload.get("error") or payload.get("failure"),
            },
            ensure_ascii=False,
            indent=2,
        )

    def _phase_state() -> str:
        from web.workspace_progress_v5 import ensemble_runtime_progress
        from web.workspace_state import load_workspace_state

        state = load_workspace_state(project_root)
        progress = ensemble_runtime_progress(project_root, dict(state.get("approvals") or {}))
        if progress is None:
            return json.dumps({"project_id": project_root.name, "status": "unknown"}, indent=2)
        return json.dumps(
            {
                "project_id": project_root.name,
                **progress,
                "approvals": dict(state.get("approvals") or {}),
            },
            ensure_ascii=False,
            indent=2,
        )

    def _approve(gate: str, idempotency_key: str) -> str:
        normalized_gate = str(gate or "").strip().lower()
        key = str(idempotency_key or "").strip()
        if not normalized_gate or not key:
            raise ValueError("gate and idempotency_key are required")
        if key in idempotency_results:
            return idempotency_results[key]
        from web.sidecar_identity_context import current_request_user_ctx

        actor = current_request_user_ctx()
        if os.getenv("RAILWAY_ENVIRONMENT_NAME") and not str(actor.get("id") or "").strip():
            raise PermissionError("authenticated actor is required for workflow approval")
        import asyncio
        from web.sidecar_app import _continue_workflow_gate

        result = asyncio.run(_continue_workflow_gate(project_root.name, normalized_gate))
        payload = json.dumps(
            {"approved": True, "gate": normalized_gate, "idempotency_key": key, "actor_id": actor.get("id") or "", "workspace": result},
            ensure_ascii=False,
            indent=2,
        )
        idempotency_results[key] = payload
        _record_operation_event("morpheus_approval", {"gate": normalized_gate, "actor_id": actor.get("id") or ""})
        return payload

    def _upload_request(target_type: str, target_id: str, media_kind: str | None = None) -> str:
        kind = str(target_type or "").strip().lower()
        target = str(target_id or "").strip()
        if not kind or not target:
            raise ValueError("target_type and target_id are required")
        if kind in {"cast", "location", "prop", "entity"}:
            entity_type = kind if kind != "entity" else "entity"
            if kind != "entity" and get_graph_node(project_root, entity_type, target) is None:
                raise FileNotFoundError(f"graph node not found: {entity_type}:{target}")
            route = f"/api/projects/{project_root.name}/entities/{target}/upload"
        elif kind in {"cover", "project"}:
            route = f"/api/projects/{project_root.name}/cover"
        elif kind in {"frame", "storyboard"}:
            route = f"/api/projects/{project_root.name}/storyboard/{target}/upload"
        elif kind == "timeline":
            route = f"/api/projects/{project_root.name}/timeline/{target}/upload"
        else:
            raise ValueError("unsupported upload target_type")
        request_id = "upload_" + uuid.uuid4().hex[:16]
        payload = {
            "request_id": request_id,
            "target_type": kind,
            "target_id": target,
            "media_kind": str(media_kind or "image"),
            "method": "POST",
            "route": route,
            "requirements": {"content_type": "image/*", "binary_upload": True},
            "graph_mutation": False,
        }
        _record_operation_event("morpheus_upload_request", {"request_id": request_id, "target_type": kind, "target_id": target})
        return json.dumps(payload, ensure_ascii=False, indent=2)

    def _ledger_record(tool_name: str, target_ids: list[str], result_json: str) -> str:
        """Append a compact ledger entry for a graph/manifest mutation and return
        the original tool result JSON unchanged."""
        ok: Any = True
        commit_id = None
        try:
            parsed = json.loads(result_json) if isinstance(result_json, str) else {}
            if isinstance(parsed, dict):
                ok = parsed.get("ok", True)
                commit_id = parsed.get("commit_id") or parsed.get("manifest_commit_id")
        except (TypeError, ValueError):
            pass
        _append_ledger_entry(
            project_root,
            tool=tool_name,
            target_ids=[str(t) for t in target_ids if t],
            result={"ok": ok},
            commit_id=commit_id,
        )
        return result_json

    # Common English filler that adds noise to a "where does X happen" query.
    # Stripping it focuses the search on the words that actually describe the
    # action (e.g. "where does the betrayal happen" -> ["betrayal"]).
    _SEARCH_STOPWORDS = frozenset({
        "the", "a", "an", "in", "on", "of", "and", "or", "to", "is", "are", "was",
        "were", "be", "been", "does", "do", "did", "where", "which", "what", "who",
        "when", "how", "why", "show", "shows", "showing", "happen", "happens",
        "happening", "scene", "scenes", "frame", "frames", "story", "with", "at",
        "by", "for", "this", "that", "it", "they", "she", "he", "we", "i", "as",
        "into", "from", "about", "any", "all",
    })
    # Frame attributes worth searching, in snippet-preference order.
    _FRAME_SEARCH_ATTRS = (
        "action_summary", "narrative_beat", "source_text", "shot_description",
        "background_visual_description", "emotion", "lighting",
        "sfx_description", "atmospheric_sound_description",
    )

    def _search_corpus_path() -> Path:
        return project_root / "logs" / "search_index.json"

    def _search_signature() -> dict[str, list[int] | None]:
        signature: dict[str, list[int] | None] = {}
        for key, rel in (("graph", "graph/narrative_graph.json"), ("manifest", "project_manifest.json")):
            try:
                stat = (project_root / rel).stat()
                signature[key] = [int(stat.st_mtime_ns), int(stat.st_size)]
            except OSError:
                signature[key] = None
        return signature

    def _build_search_corpus(graph: Any) -> dict[str, dict[str, Any]]:
        frames = getattr(graph, "frames", None) or {}
        beats = getattr(graph, "beats", None) or {}
        corpus: dict[str, dict[str, Any]] = {}
        for frame_id, frame in frames.items():
            field_texts: dict[str, str] = {}
            for attr in _FRAME_SEARCH_ATTRS:
                value = str(getattr(frame, attr, "") or "").strip()
                if value:
                    field_texts[attr] = value
            dialogue = " ".join(
                str(getattr(turn, "text", "") or "").strip()
                for turn in (getattr(frame, "dialogue", None) or [])
            ).strip()
            if dialogue:
                field_texts["dialogue"] = dialogue
            beat = beats.get(str(getattr(frame, "beat_id", "") or ""))
            if beat is not None:
                beat_text = " ".join(
                    str(getattr(beat, attr, "") or "").strip()
                    for attr in ("title", "summary", "description", "narrative", "narrative_beat")
                ).strip()
                if beat_text:
                    field_texts["scene"] = beat_text
            corpus[frame_id] = {
                "sequence_index": int(getattr(frame, "sequence_index", 0) or 0),
                "scene_id": str(getattr(frame, "beat_id", "") or ""),
                "image_path": _frame_image_rel(frame, frame_id),
                "fields": field_texts,
            }
        return corpus

    def _load_or_build_search_corpus() -> dict[str, dict[str, Any]]:
        # Reuse a persisted corpus when the graph + manifest are unchanged so
        # repeated searches avoid reloading the full graph; rebuild + persist
        # on any mtime/size change; fall back to a fresh build if the cache is
        # unreadable.
        signature = _search_signature()
        path = _search_corpus_path()
        try:
            if path.exists():
                cached = json.loads(path.read_text(encoding="utf-8"))
                if (
                    isinstance(cached, dict)
                    and cached.get("signature") == signature
                    and isinstance(cached.get("frames"), dict)
                ):
                    return cached["frames"]
        except (OSError, json.JSONDecodeError):
            pass
        corpus = _build_search_corpus(_discovery_graph())
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                json.dumps({"signature": signature, "frames": corpus}, ensure_ascii=False),
                encoding="utf-8",
            )
        except OSError:
            pass
        return corpus

    def _search_frames(
        query: str,
        scene_id: str | None = None,
        max_results: int | None = None,
    ) -> str:
        raw_query = str(query or "").strip()
        if not raw_query:
            raise ValueError("query is required")
        tokens = [token for token in re.split(r"[^a-z0-9]+", raw_query.lower()) if token]
        terms = [token for token in tokens if len(token) > 1 and token not in _SEARCH_STOPWORDS]
        if not terms:
            # Everything was filler/stopwords — fall back to the raw tokens so
            # a one-word query like "fire" still searches.
            terms = [token for token in tokens if token]
        if not terms:
            raise ValueError("query has no searchable terms")

        corpus = _load_or_build_search_corpus()
        scene_filter = str(scene_id or "").strip()

        matches: list[dict[str, Any]] = []
        for frame_id, entry in corpus.items():
            beat_id = str(entry.get("scene_id") or "")
            if scene_filter and beat_id != scene_filter:
                continue
            field_texts = entry.get("fields") or {}
            matched_terms: set[str] = set()
            matched_fields: list[str] = []
            for field, text in field_texts.items():
                lowered = str(text).lower()
                hits = [term for term in terms if term in lowered]
                if hits:
                    matched_fields.append(field)
                    matched_terms.update(hits)
            if not matched_terms:
                continue
            snippet_field = matched_fields[0]
            image_rel = str(entry.get("image_path") or "")
            image_path = _resolve_optional_project_path(image_rel)
            matches.append(
                {
                    "frame_id": frame_id,
                    "sequence_index": int(entry.get("sequence_index", 0) or 0),
                    "scene_id": beat_id,
                    "score": len(matched_terms),
                    "matched_terms": sorted(matched_terms),
                    "matched_fields": matched_fields,
                    "snippet": f"{snippet_field}: {_clip_tool_text(field_texts[snippet_field], 240)}",
                    "image_path": image_rel,
                    "image_exists": bool(image_path and image_path.exists()),
                }
            )
        matches.sort(key=lambda entry: (-entry["score"], entry["sequence_index"], entry["frame_id"]))
        if max_results:
            matches = matches[: max(1, int(max_results))]
        return json.dumps(
            {
                "query": raw_query,
                "terms": terms,
                "scene_id": scene_filter or None,
                "frame_count": len(matches),
                "frame_ids": [entry["frame_id"] for entry in matches],
                "frames": matches,
            },
            ensure_ascii=False,
            indent=2,
        )

    def _grep_project_research(
        pattern: str,
        path: str = ".",
        max_results: int | None = None,
        case_sensitive: bool = False,
    ) -> str:
        if not pattern:
            raise ValueError("pattern is required")
        root = _resolve_cwd(path)
        flags = 0 if case_sensitive else re.IGNORECASE
        regex = re.compile(pattern, flags)
        matches: list[dict[str, Any]] = []
        limit = max(1, int(max_results or 20))

        def _iter_files(base: Path):
            if base.is_file():
                yield base
                return
            for child in sorted(base.rglob("*")):
                if child.is_file() and child.suffix.lower() in _TEXT_EXTENSIONS:
                    yield child

        for file_path in _iter_files(root):
            try:
                text = file_path.read_text(encoding="utf-8", errors="replace")
            except Exception:
                continue
            for line_no, line in enumerate(text.splitlines(), start=1):
                if regex.search(line):
                    try:
                        rel = file_path.relative_to(project_root)
                    except ValueError:
                        rel = file_path.relative_to(repo_root)
                    matches.append(
                        {
                            "path": rel.as_posix(),
                            "line": line_no,
                            "text": line.strip(),
                        }
                    )
                    if len(matches) >= limit:
                        return json.dumps(matches, ensure_ascii=False, indent=2)
        return json.dumps(matches, ensure_ascii=False, indent=2)

    def _post_internal_api(route: str, payload: dict[str, Any], timeout: float = 600.0) -> str:
        try:
            response = httpx.post(
                f"{_backend_base_url()}{route}",
                json=payload,
                headers=usage_job_forward_headers(),
                timeout=timeout,
            )
            response.raise_for_status()
            return json.dumps(response.json(), ensure_ascii=False, indent=2)
        except httpx.ConnectError as exc:
            return json.dumps({
                "ok": False,
                "error": f"Local sidecar not reachable on {_backend_base_url()}. Ensure server.py is running.",
            }, ensure_ascii=False, indent=2)
        except httpx.TimeoutException:
            return json.dumps({
                "ok": False,
                "error": (
                    f"Internal API call {route} timed out after {timeout:.0f}s. The sidecar may be "
                    "busy or its event loop blocked; the operation did not commit."
                ),
            }, ensure_ascii=False, indent=2)
        except httpx.HTTPStatusError as exc:
            return json.dumps({
                "ok": False,
                "error": f"Internal API call {route} failed with HTTP {exc.response.status_code}.",
            }, ensure_ascii=False, indent=2)

    def _generate_image_with_nanobanana(
        prompt: str,
        output_path: str,
        size: str = "landscape_16_9",
        seed: int | None = None,
        reference_images: list[str] | None = None,
        image_search: bool = False,
        google_search: bool = False,
    ) -> str:
        resolved_output = _resolve_write_path(output_path)
        refs = [str(_resolve_read_path(ref)) for ref in (reference_images or [])]
        payload: dict[str, Any] = {
            "prompt": prompt,
            "size": size,
            "output_path": str(resolved_output),
            "output_format": resolved_output.suffix.lstrip(".") or "png",
            "reference_images": refs,
            "image_search": bool(image_search),
            "google_search": bool(google_search),
        }
        if seed is not None:
            payload["seed"] = int(seed)
        return _post_internal_api("/internal/fresh-generation", payload)

    def _edit_image_with_nanobanana(
        input_path: str,
        prompt: str,
        output_path: str,
        size: str = "landscape_16_9",
        seed: int | None = None,
        image_search: bool = False,
        google_search: bool = False,
    ) -> str:
        resolved_input = _resolve_read_path(input_path)
        resolved_output = _resolve_write_path(output_path)
        payload: dict[str, Any] = {
            "input_path": str(resolved_input),
            "prompt": prompt,
            "size": size,
            "output_path": str(resolved_output),
            "output_format": resolved_output.suffix.lstrip(".") or "png",
            "image_search": bool(image_search),
            "google_search": bool(google_search),
        }
        if seed is not None:
            payload["seed"] = int(seed)
        return _post_internal_api("/internal/edit-image", payload)

    def _generate_video_with_grok(
        image_path: str,
        prompt: str,
        output_path: str,
        dialogue_text: str = "",
        duration: int = 5,
        frame_id: str = "",
    ) -> str:
        resolved_image = _resolve_read_path(image_path)
        resolved_output = _resolve_write_path(output_path)
        payload: dict[str, Any] = {
            "image_path": str(resolved_image),
            "prompt": prompt,
            "dialogue_text": dialogue_text,
            "output_path": str(resolved_output),
            "duration": int(duration),
        }
        if frame_id:
            payload["frame_id"] = frame_id
        return _post_internal_api("/internal/generate-video", payload, timeout=1800.0)

    def _extend_video_with_grok(
        video_path: str,
        output_path: str,
        prompt: str = "",
        duration: int = 5,
        frame_id: str = "",
    ) -> str:
        resolved_video = _resolve_read_path(video_path)
        resolved_output = _resolve_write_path(output_path)
        payload = {
            "video_path": str(resolved_video),
            "output_path": str(resolved_output),
            "prompt": prompt,
            "duration": int(duration),
        }
        if frame_id:
            payload["frame_id"] = frame_id
        return _post_internal_api("/internal/extend-video", payload, timeout=1800.0)

    def _is_direct_v5_project() -> bool:
        from pipeline.agent.render_v5 import project_is_direct_v5

        return project_is_direct_v5(project_root)

    def _v5_regenerate(
        node_type: str,
        target_id: str,
        *,
        expected_rel: str = "",
        pointer_field: str = "",
        path_key: str = "graph_image_path",
        reason: str = "morpheus_regenerate",
        spend_grant: Any = None,
    ) -> str:
        """Re-render one node through the v5 ensemble engine.

        The legacy siblings of this function assemble a prompt from the v3
        GraphStore and POST it to an /internal render route. A direct-v5
        project has no v3 graph, so on those projects this drives
        `pipeline.agent.render_v5` — the same media runtime the pipeline uses —
        scoped to this one node.

        The response keeps the legacy key names (`graph_image_path` /
        `graph_video_path`, `prompt_path`) because callers read them:
        `_update_entity_reference_and_propagate` attaches the returned
        reference to every frame it then sweeps, and would silently propagate
        "no reference" if this reported the new artifact under a new name.
        """
        from pipeline.agent.render_v5 import render_target

        payload = render_target(
            project_root,
            kind=node_type,
            target_id=target_id,
            reason=reason,
            spend_grant=spend_grant,
        )
        # The engine writes to the convention path and records it on the node;
        # prefer what the graph actually says over what we expected, so a
        # relocated artifact is reported where it really landed.
        produced = str(expected_rel or "")
        if pointer_field:
            node = get_graph_node(project_root, node_type, target_id) or {}
            produced = str(node.get(pointer_field) or produced)
        # Only claim a path the render actually produced. Reporting a
        # conventional path for a render that failed is what lets a caller
        # attach a missing file as a reference and propagate the failure.
        if produced and not (project_root / produced).exists():
            produced = ""
        payload[path_key] = produced
        if produced:
            mark_project_file_change(
                project_root, produced, source=f"morpheus_regenerate_{node_type}"
            )
        return json.dumps(payload, ensure_ascii=False, indent=2)

    def _list_graph_dirty() -> str:
        from pipeline.agent.render_v5 import list_dirty

        rows = list_dirty(project_root)
        return json.dumps(
            {"ok": True, "count": len(rows), "dirty": rows},
            ensure_ascii=False,
            indent=2,
        )

    def _preview_dirty_cascade(
        kind: str, target_id: str, reason: str = "preview"
    ) -> str:
        from pipeline.agent.render_v5 import preview_dirty_cascade

        rows = preview_dirty_cascade(
            project_root, kind=kind, target_id=target_id, reason=reason
        )
        return json.dumps(
            {
                "ok": True,
                "kind": kind,
                "target_id": target_id,
                "count": len(rows),
                "cascade": rows,
            },
            ensure_ascii=False,
            indent=2,
        )

    def _run_dirty_media(kinds: list[str] | None = None) -> str:
        from pipeline.agent.render_v5 import RenderBridgeError, run_dirty_media

        try:
            payload = run_dirty_media(
                project_root,
                kinds=list(kinds) if isinstance(kinds, list) else None,
            )
        except RenderBridgeError as exc:
            raise ValueError(str(exc)) from exc
        return json.dumps(payload, ensure_ascii=False, indent=2)

    def _regenerate_frame_image(
        frame_id: str, force: bool = False, spend_grant: Any = None
    ) -> str:
        if _is_direct_v5_project():
            return _v5_regenerate(
                "frame",
                frame_id,
                expected_rel=frame_image_path(frame_id),
                reason="morpheus_regenerate_frame",
                spend_grant=spend_grant,
            )
        graph = _load_graph_store()
        prompt_payload = assemble_image_prompt(graph, frame_id, project_dir=project_root)
        output_rel = str(prompt_payload.get("out_path") or frame_image_path(frame_id))
        output_abs = _resolve_write_path(output_rel)
        prompt_path = project_root / "frames" / "prompts" / f"{frame_id}_image.json"
        _save_prompt_json(prompt_path, prompt_payload)
        reference_images = [
            str(_resolve_read_path(path_value))
            for path_value in (prompt_payload.get("reference_images") or [])
            if str(path_value or "").strip()
        ]

        if force and output_abs.exists():
            output_abs.unlink()

        response = json.loads(
            _post_internal_api(
                "/internal/generate-frame",
                {
                    "prompt": prompt_payload.get("prompt") or "",
                    "prompt_sheet_nodes_text": prompt_payload.get("prompt_sheet_nodes_text") or "",
                    "size": prompt_payload.get("size") or "landscape_16_9",
                    "output_path": str(output_abs),
                    "output_format": output_abs.suffix.lstrip(".") or "png",
                    "reference_images": reference_images,
                    "frame_id": frame_id,
                },
                timeout=1800.0,
            )
        )
        rel_output = _project_relative(output_abs)
        _persist_frame_asset(frame_id, image_rel=rel_output)
        response["graph_image_path"] = rel_output
        response["prompt_path"] = _project_relative(prompt_path)
        return json.dumps(response, ensure_ascii=False, indent=2)

    def _regenerate_cast_composite(
        cast_id: str, force: bool = False, spend_grant: Any = None
    ) -> str:
        """Rebuild a cast composite portrait from the current graph-assembled
        prompt. Mirrors `_regenerate_frame_image` but pipes through the
        composite-prompt assembler (which carries the current identity,
        state variants, media style, and world-era anchor). Persists the new image
        path back onto the cast graph node so downstream phases reference it.

        Added so the agent's execute mode can finish wardrobe-edit punch
        lists without bouncing the user out to "click Continue on Phase 4".
        """
        if _is_direct_v5_project():
            return _v5_regenerate(
                "cast",
                cast_id,
                expected_rel=cast_composite_path(cast_id),
                pointer_field="composite_path",
                reason="morpheus_regenerate_cast",
                spend_grant=spend_grant,
            )
        from pipeline.graph.prompt_assembler import (
            assemble_composite_prompt,
            cast_uploaded_reference_path,
        )
        graph = _load_graph_store()

        def _readable(rel: str) -> Path | None:
            """Absolute path for a graph-declared reference, or None.

            A stale or out-of-sandbox pointer degrades to "no reference" — it
            must not raise out of a regeneration that used to send none at all.
            """
            if not str(rel or "").strip():
                return None
            try:
                resolved = _resolve_read_path(rel)
            except ValueError:
                return None
            return resolved if resolved.exists() else None

        # The v5 workspace node carries `uploaded_base_identity`; the legacy
        # CastNode this GraphStore loads has no such field, so resolve the
        # supplied identity from the richer shape and hand it to the assembler.
        node = get_graph_node(project_root, "cast", cast_id) or {}
        upload_rel = cast_uploaded_reference_path(node)
        # Only claim a supplied identity this render can actually attach. The
        # upload branch assembles "edit the supplied photograph" AND drops the
        # physical descriptors, on the premise that the pixels carry them — so
        # a recorded pointer that is not readable here (stale or cloud-backed
        # workspace) would send that prompt with `reference_images: []` and
        # render an unconstrained new person. Falling back to the descriptor
        # prompt is the weaker result; inventing someone is the wrong one.
        if upload_rel and _readable(upload_rel) is None:
            logging.getLogger("pipeline.llm.project_tools").warning(
                "cast_regenerate_upload_unreadable cast_id=%s uploaded_base_identity=%s",
                cast_id,
                upload_rel,
            )
            upload_rel = ""
        # upload_resolved: this caller has a project root and has just checked
        # the file, so its answer stands even when empty — otherwise the
        # assembler would fall back to the node and re-claim the same
        # unreadable upload this just rejected.
        prompt_payload = assemble_composite_prompt(
            graph, cast_id, uploaded_reference=upload_rel, upload_resolved=True
        )
        output_rel = str(prompt_payload.get("out_path") or cast_composite_path(cast_id))
        output_abs = _resolve_write_path(output_rel)
        prompt_path = project_root / "cast" / "prompts" / f"{cast_id}_composite.json"

        # The supplied identity usually LIVES at the composite path this render
        # is about to write. Version it aside first (project convention:
        # `_replaced_{stamp}`) so the operator's pixels survive the rebuild, and
        # condition the render on the preserved copy — regenerating over an
        # upload with no reference attached is how the drop got discarded.
        reference_images = [
            str(path)
            for path in (
                _readable(ref) for ref in (prompt_payload.get("reference_images") or [])
            )
            if path is not None
        ]
        preserved_rel = ""
        preserved_abs: Path | None = None
        restore_to: Path | None = None
        if reference_images:
            upload_abs = _readable(upload_rel)
            if upload_abs is not None and upload_abs.resolve() == output_abs.resolve():
                stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
                preserved = upload_abs.with_name(
                    f"{upload_abs.stem}_replaced_{stamp}{upload_abs.suffix}"
                )
                counter = 1
                while preserved.exists():
                    preserved = upload_abs.with_name(
                        f"{upload_abs.stem}_replaced_{stamp}_{counter}{upload_abs.suffix}"
                    )
                    counter += 1
                shutil.move(str(upload_abs), str(preserved))
                preserved_rel = _project_relative(preserved)
                preserved_abs = preserved
                restore_to = upload_abs
                reference_images = [str(preserved)]
        prompt_payload["reference_images"] = [
            _project_relative(Path(ref)) for ref in reference_images
        ]
        _save_prompt_json(prompt_path, prompt_payload)

        if force and output_abs.exists():
            output_abs.unlink()

        response = json.loads(
            _post_internal_api(
                "/internal/generate-frame",
                {
                    "prompt": prompt_payload.get("prompt") or "",
                    "size": prompt_payload.get("size") or "portrait_9_16",
                    "output_path": str(output_abs),
                    "output_format": output_abs.suffix.lstrip(".") or "png",
                    "reference_images": reference_images,
                    "frame_id": f"composite_{cast_id}",
                },
                timeout=1800.0,
            )
        )

        # `_post_internal_api` reports a timeout, refused connection, or 5xx as
        # {"ok": false} rather than raising, so a failed render arrives here
        # with nothing written. Patching composite_path now would point the
        # card at a file that does not exist — and because the upload LIVED at
        # that path, versioning it aside means a transient sidecar hiccup
        # blanks the operator's reference. Put it back and report the failure.
        if response.get("ok") is False or not output_abs.exists():
            if preserved_abs is not None and restore_to is not None and preserved_abs.exists():
                shutil.move(str(preserved_abs), str(restore_to))
            logging.getLogger("pipeline.llm.project_tools").warning(
                "cast_regenerate_render_failed cast_id=%s restored_upload=%s error=%s",
                cast_id,
                preserved_abs is not None,
                response.get("error") or "render produced no output",
            )
            response.setdefault("ok", False)
            response["cast_id"] = cast_id
            response["prompt_path"] = _project_relative(prompt_path)
            return json.dumps(response, ensure_ascii=False, indent=2)

        rel_output = _project_relative(output_abs)
        # Update the cast node's composite_path so timeline/frame references
        # pick up the new image. Mirrors the frame-image persist path.
        node_updates: dict[str, Any] = {
            "composite_path": rel_output,
            "composite_status": "agent_locked",
        }
        if preserved_rel:
            # Re-point the supplied identity at where it now lives, so the next
            # regeneration (and the ensemble's own upload detection) still finds
            # it instead of reading the render that replaced it.
            node_updates["uploaded_base_identity"] = preserved_rel
            mark_project_file_change(
                project_root, preserved_rel, source="morpheus_regenerate_cast"
            )
        patch_graph_node(
            project_root,
            "cast",
            cast_id,
            node_updates,
            modified_by="morpheus_apply_mode",
        )
        mark_project_file_change(project_root, rel_output, source="morpheus_regenerate_cast")
        response["graph_image_path"] = rel_output
        response["prompt_path"] = _project_relative(prompt_path)
        response["cast_id"] = cast_id
        return json.dumps(response, ensure_ascii=False, indent=2)

    def _refresh_location_view_cells(location_id: str) -> dict[str, Any]:
        """Re-cut the active grid layout from the primary and re-point frames.

        EVERY path that changes locations/primary/{id}.png must run this:
        the per-frame resolver serves locations/variants/{id}_{view}.png,
        so a changed primary otherwise leaves frames on stale cells. The cut also
        rewrites the {id}.grid.json provenance sidecar the resolver checks.
        """
        from media.paths import location_grid_provenance_path
        from pipeline.handlers.location_grid import extract_location_variants
        from pipeline.spatial.location_contract import infer_location_grid_mode

        summary: dict[str, Any] = {
            "cells_recut": [],
            "frames_repointed": 0,
            "grid_mode": "",
        }
        grid_primary = project_root / "locations" / "primary" / f"{location_id}.png"
        if not grid_primary.exists():
            summary["note"] = "grid primary missing; cells not re-cut"
            return summary
        provenance = project_root / location_grid_provenance_path(location_id)
        persisted_mode = ""
        persisted_cells: list[str] = []
        if provenance.exists():
            try:
                metadata = json.loads(provenance.read_text(encoding="utf-8")) or {}
                persisted_mode = str(metadata.get("grid_mode") or "")
                persisted_cells = [str(key) for key in metadata.get("cells") or []]
            except Exception:  # noqa: BLE001 - a fresh cut rewrites bad provenance
                pass
        mode = infer_location_grid_mode(
            persisted_mode=persisted_mode,
            variant_keys=persisted_cells,
        )
        summary["grid_mode"] = mode
        try:
            variants = extract_location_variants(
                grid_primary, location_id, grid_mode=mode
            )
        except Exception as exc:  # noqa: BLE001 - cut is best-effort
            summary["note"] = f"cell re-cut failed: {exc}"
            return summary
        summary["cells_recut"] = sorted(variants.keys())
        try:
            store = GraphStore(project_root)
            if store.exists():
                from pipeline.graph.runtime_state import (
                    mark_location_view_variant_asset,
                    refresh_frame_location_media_paths,
                )

                graph = store.load()
                stamped = False
                for view_key in variants.keys():
                    try:
                        if mark_location_view_variant_asset(graph, location_id, view_key):
                            stamped = True
                    except Exception:  # noqa: BLE001 - one bad variant must not break the rest
                        continue
                repointed = int(refresh_frame_location_media_paths(graph) or 0)
                summary["frames_repointed"] = repointed
                if stamped or repointed:
                    store.save(graph)
        except Exception as exc:  # noqa: BLE001 - pointer refresh is additive
            summary["note"] = f"variant/pointer refresh incomplete: {exc}"
        for view_key in variants.keys():
            mark_project_file_change(
                project_root,
                f"locations/variants/{location_id}_{view_key}.png",
                source="morpheus_location_cell_refresh",
            )
        return summary

    def _regenerate_location_reference(
        location_id: str, force: bool = False, spend_grant: Any = None
    ) -> str:
        if _is_direct_v5_project():
            payload = json.loads(
                _v5_regenerate(
                    "location",
                    location_id,
                    expected_rel=f"locations/primary/{location_id}.png",
                    pointer_field="primary_image_path",
                    reason="morpheus_regenerate_location",
                    spend_grant=spend_grant,
                )
            )
            # Frames resolve a location through the cut view cells, never the
            # primary grid, so a fresh grid that is not re-cut leaves every
            # frame on the pre-edit cells. Same follow-up the legacy path does.
            if payload.get("graph_image_path"):
                payload["location_views"] = _refresh_location_view_cells(location_id)
            payload["location_id"] = location_id
            return json.dumps(payload, ensure_ascii=False, indent=2)
        from pipeline.graph.prompt_assembler import assemble_location_prompt

        graph = _load_graph_store()
        prompt_payload = assemble_location_prompt(graph, location_id)
        output_rel = str(prompt_payload.get("out_path") or f"locations/primary/{location_id}.png")
        output_abs = _resolve_write_path(output_rel)
        prompt_path = project_root / "locations" / "prompts" / f"{location_id}_location.json"
        _save_prompt_json(prompt_path, prompt_payload)

        if force and output_abs.exists():
            output_abs.unlink()

        # The primary IS the configured versioned grid (3x3 spectrum by default):
        # handler (same endpoint as Phase 4), never /internal/generate-frame —
        # a flat image here poisons every view cell cut from it.
        grid_request: dict[str, Any] = {
            "prompt": prompt_payload.get("prompt") or "",
            "location_id": location_id,
            "output_path": str(output_abs),
            "output_format": output_abs.suffix.lstrip(".") or "png",
            "template_type": prompt_payload.get("template_type") or "exterior",
        }
        for key in (
            "seed",
            "cardinal_views",
            "floorplan",
            "root_floorplan",
            "sub_anchor",
            "spatial_construct",
            # Resolved style prefix — without it the grid handler falls back
            # to live_clear and leads a styled base prompt with the wrong
            # aesthetic on regeneration.
            "media_style",
        ):
            value = prompt_payload.get(key)
            if value:
                grid_request[key] = value
        response = json.loads(
            _post_internal_api(
                "/internal/generate-location-grid",
                grid_request,
                timeout=1800.0,
            )
        )
        rel_output = _project_relative(output_abs)
        patch_graph_node(
            project_root,
            "location",
            location_id,
            {"primary_image_path": rel_output, "image_status": "agent_locked"},
            modified_by="morpheus_apply_mode",
        )
        mark_project_file_change(project_root, rel_output, source="morpheus_regenerate_location")
        response["location_views"] = _refresh_location_view_cells(location_id)
        response["graph_image_path"] = rel_output
        response["prompt_path"] = _project_relative(prompt_path)
        response["location_id"] = location_id
        return json.dumps(response, ensure_ascii=False, indent=2)

    def _regenerate_prop_reference(
        prop_id: str, force: bool = False, spend_grant: Any = None
    ) -> str:
        if _is_direct_v5_project():
            payload = json.loads(
                _v5_regenerate(
                    "prop",
                    prop_id,
                    expected_rel=f"props/generated/{prop_id}.png",
                    pointer_field="image_path",
                    reason="morpheus_regenerate_prop",
                    spend_grant=spend_grant,
                )
            )
            payload["prop_id"] = prop_id
            return json.dumps(payload, ensure_ascii=False, indent=2)
        from pipeline.graph.prompt_assembler import assemble_prop_prompt

        graph = _load_graph_store()
        prompt_payload = assemble_prop_prompt(graph, prop_id)
        output_rel = str(prompt_payload.get("out_path") or f"props/generated/{prop_id}.png")
        output_abs = _resolve_write_path(output_rel)
        prompt_path = project_root / "props" / "prompts" / f"{prop_id}_prop.json"
        _save_prompt_json(prompt_path, prompt_payload)

        if force and output_abs.exists():
            output_abs.unlink()

        response = json.loads(
            _post_internal_api(
                "/internal/generate-frame",
                {
                    "prompt": prompt_payload.get("prompt") or "",
                    "size": prompt_payload.get("size") or "portrait_9_16",
                    "output_path": str(output_abs),
                    "output_format": output_abs.suffix.lstrip(".") or "png",
                    "reference_images": [],
                    "frame_id": f"prop_{prop_id}",
                },
                timeout=1800.0,
            )
        )
        rel_output = _project_relative(output_abs)
        patch_graph_node(
            project_root,
            "prop",
            prop_id,
            {"image_path": rel_output, "image_status": "agent_locked"},
            modified_by="morpheus_apply_mode",
        )
        mark_project_file_change(project_root, rel_output, source="morpheus_regenerate_prop")
        response["graph_image_path"] = rel_output
        response["prompt_path"] = _project_relative(prompt_path)
        response["prop_id"] = prop_id
        return json.dumps(response, ensure_ascii=False, indent=2)

    def _regenerate_video_clip(
        frame_id: str,
        duration: int | None = None,
        force: bool = False,
        spend_grant: Any = None,
    ) -> str:
        if _is_direct_v5_project():
            # v5 renders video per beat, not per frame: the clip covers the
            # beat its hero frame belongs to. Marking the frame id dirty would
            # plan a *frame* record and re-render the still instead, so resolve
            # the owning beat and target the clip node itself.
            frame = (_discovery_graph().frames or {}).get(frame_id)
            beat_id = str(getattr(frame, "beat_id", "") or "").strip()
            if not beat_id:
                raise FileNotFoundError(
                    f"frame {frame_id} not found in the graph, or has no beat to clip"
                )
            payload = json.loads(
                _v5_regenerate(
                    "clip",
                    f"clip_{beat_id}",
                    expected_rel=frame_video_path(frame_id),
                    path_key="graph_video_path",
                    reason="morpheus_regenerate_clip",
                    spend_grant=spend_grant,
                )
            )
            payload["frame_id"] = frame_id
            payload["beat_id"] = beat_id
            return json.dumps(payload, ensure_ascii=False, indent=2)
        graph = _load_graph_store()
        prompt_payload = assemble_video_prompt(graph, frame_id, project_dir=project_root)
        if duration is not None:
            prompt_payload["duration"] = max(2, min(10, int(duration)))
        prompt_path = project_root / "video" / "prompts" / f"{frame_id}_video.json"
        _save_prompt_json(prompt_path, prompt_payload)
        projected = build_video_request_projection(prompt_payload)
        output_rel = frame_video_path(frame_id)
        output_abs = _resolve_write_path(output_rel)
        input_image_path = str(projected.get("input_image_path") or frame_image_path(frame_id))
        resolved_input_image = str(_resolve_read_path(input_image_path))

        if force and output_abs.exists():
            output_abs.unlink()

        response = json.loads(
            _post_internal_api(
                "/internal/generate-video",
                {
                    "image_path": resolved_input_image,
                    "prompt": projected.get("motion_prompt") or prompt_payload.get("prompt") or "",
                    "dialogue_text": projected.get("dialogue_text") or "",
                    "reference_images": [
                        str(_resolve_read_path(path_value))
                        for path_value in (projected.get("reference_images") or prompt_payload.get("reference_images") or [])
                        if str(path_value or "").strip()
                    ],
                    "prompt_sheet_video_text": projected.get("prompt_sheet_video_text") or prompt_payload.get("prompt_sheet_video_text") or "",
                    "output_path": str(output_abs),
                    "duration": int(projected.get("duration") or prompt_payload.get("duration") or 5),
                    "frame_id": frame_id,
                },
                timeout=1800.0,
            )
        )
        rel_output = _project_relative(output_abs)
        _persist_frame_asset(frame_id, video_rel=rel_output)
        response["graph_video_path"] = rel_output
        response["prompt_path"] = _project_relative(prompt_path)
        return json.dumps(response, ensure_ascii=False, indent=2)

    _NODE_ID_COLLECTIONS = {
        "event": "events",
        "cast": "cast",
        "location": "locations",
        "prop": "props",
        "scene": "scenes",
        "beat": "beats",
        "frame": "frames",
        "dialogue": "dialogue",
    }

    def _known_node_ids(node_type: str) -> list[str]:
        normalized = str(node_type or "").strip().lower().rstrip("s")
        payload = _authoritative_graph_payload()
        collection = payload.get(_NODE_ID_COLLECTIONS.get(normalized, normalized))
        items = collection.values() if isinstance(collection, dict) else collection or []
        id_keys = ("id", f"{normalized}_id", "node_id")
        found: list[str] = []
        for candidate in items:
            if not isinstance(candidate, dict):
                continue
            value = next((candidate.get(key) for key in id_keys if candidate.get(key)), "")
            if value:
                found.append(str(value))
        return found

    def _id_tokens(value: Any) -> set[str]:
        return {t for t in re.split(r"[^a-z0-9]+", str(value or "").lower()) if t}

    def _near_miss_node_ids(node_type: str, node_id: str) -> list[str]:
        """Real ids whose tokens contain, or are contained by, the requested id.

        Deliberately a containment rule rather than the fuzzy score used by
        resolve_reference: `cast_julie_rivera` only scores 0.5 against
        `cast_julie`, which is not a margin worth trusting. Token containment
        is exact — {cast, julie} is a subset of {cast, julie, rivera} — so a
        single hit is a real answer rather than a guess.
        """
        want = _id_tokens(node_id)
        if not want:
            return []
        return [
            real
            for real in _known_node_ids(node_type)
            if (tokens := _id_tokens(real)) and (tokens <= want or want <= tokens)
        ]

    def _get_graph_node(node_type: str, node_id: str) -> str:
        node = get_graph_node(project_root, node_type, node_id)
        if node is not None:
            return json.dumps(node, ensure_ascii=False, indent=2)

        # The model rebuilds an id out of the character's NAME — "Julie Rivera"
        # becomes cast_julie_rivera — even on the turn right after
        # resolve_reference handed it cast_julie at score 1.0. A bare 404 ends
        # the turn there: live on Phycho Cheer the hair edit died at exactly
        # this call, three runs running, and the agent reported the node fetch
        # failed rather than trying the id it had already resolved. This is a
        # read, so resolving an unambiguous near miss costs nothing and is
        # reported back so the model learns the canonical id for its write.
        near = _near_miss_node_ids(node_type, node_id)
        if len(near) == 1:
            resolved_id = near[0]
            node = get_graph_node(project_root, node_type, resolved_id)
            if node is not None:
                payload = dict(node) if isinstance(node, dict) else {"node": node}
                payload["resolved_from"] = {
                    "requested_id": str(node_id),
                    "canonical_id": resolved_id,
                    "note": (
                        f"'{node_id}' does not exist; resolved to the one node it could "
                        f"mean. Use '{resolved_id}' for any write."
                    ),
                }
                return json.dumps(payload, ensure_ascii=False, indent=2)

        detail = f"graph node not found: {node_type}:{node_id}"
        if near:
            detail += f". Did you mean one of: {', '.join(sorted(near))}? Use the id exactly."
        else:
            sample = sorted(_known_node_ids(node_type))[:12]
            if sample:
                detail += f". Known {node_type} ids include: {', '.join(sample)}."
        raise FileNotFoundError(detail)

    # Graph node type -> the dirty kind it belongs to. cast/prop/location are
    # all "entity" to the invalidation planner and the inject layer.
    _INJECT_KIND_BY_NODE_TYPE = {
        "cast": "entity",
        "prop": "entity",
        "location": "entity",
        "sublocation": "entity",
        "scene": "scene",
        "beat": "beat",
        "frame": "frame",
        "clip": "clip",
        "page": "page",
        "story": "story",
        "world": "world",
    }

    def _inject_edit(node_type: str, node_id: str, updates: dict[str, Any]) -> str:
        """Record an agent edit as an inject over Story Atom's output.

        Story Atom owns the authored nodes and regenerates them on a phase
        re-run, so an in-place edit is gone the next time it runs with no
        record it existed. An inject states what to use instead and readers
        resolve the two, so the edit survives re-authoring and the vendored
        process is never touched.

        Raises on failure rather than returning a report of it: the execute
        tier's receipt gate reads a raised tool call as "did not commit", and
        an edit that could not be applied must never be narratable as done.
        """
        from pipeline.agent.graph_sdk import GraphSDK
        from web.workspace_graph_v5 import _normalize_v5_updates

        kind = _INJECT_KIND_BY_NODE_TYPE.get(str(node_type or "").strip().lower())
        if kind is None:
            raise ValueError(f"unsupported node_type for an edit: {node_type!r}")

        # Same normalization the legacy door applies, because this is now the
        # ONLY door for a v5 project. CastNode is _Strict and has no free-text
        # field — physical detail lives in `phenotype` — so `_normalize_v5_updates`
        # folds identity/appearance/description/physical_description into it.
        # The inject layer validates keys straight against model_fields, so
        # without this every one of those keys is rejected before it can be
        # translated. Live on Phycho Cheer, "change Julie's hair everywhere"
        # died on
        #     no field in this edit is writable on the target node —
        #     identity: CastNode has no field 'identity'
        # while the exact alias for `identity` sat unused one layer over. The
        # alias table was written for the legacy path and #347 moved every
        # write off it.
        updates = _normalize_v5_updates(node_type, updates)

        receipt = GraphSDK(project_root).edit(
            kind, node_id, updates, reason="morpheus_edit", actor="morpheus"
        )
        if not receipt.committed:
            detail = receipt.error or "the edit did not apply"
            if receipt.rejected:
                detail += " — " + "; ".join(
                    f"{key}: {why}" for key, why in receipt.rejected.items()
                )
            raise ValueError(detail)

        # Trickle-down: the nodes built from this one are now stale. Marked
        # after the inject lands so a failed edit cannot leave the project
        # claiming work is outstanding that nothing asked for.
        try:
            from pipeline.graph.v5.invalidation import mark_dirty

            mark_dirty(
                project_root,
                kind=kind,
                target_id=node_id,
                reason="morpheus_inject",
                source="morpheus_edit",
            )
        except Exception as exc:  # noqa: BLE001 - the edit landed either way
            logging.getLogger(__name__).warning(
                "inject_dirty_failed node=%s:%s error=%s", kind, node_id, exc
            )
        return json.dumps(receipt.to_dict(), ensure_ascii=False, indent=2)

    def _update_graph_node(node_type: str, node_id: str, updates: dict[str, Any]) -> str:
        # Clothes/condition live on state_; body lives on age_. The v5 inject
        # door only knows cast/location/prop, so those ids must be written on
        # the Story Atom node (and the nested v5 age.states row) or the coat
        # never moves.
        target = str(node_id or "").strip()
        kind = str(node_type or "").strip().lower()
        if kind in {"state", "age"} or target.startswith(("state_", "age_")):
            from pipeline.llm.agent_local import patch_owning_fields

            receipt = patch_owning_fields(project_root, target, dict(updates or {}))
            if not receipt.get("ok"):
                raise ValueError(receipt.get("error") or f"could not write {target}")
            return json.dumps(receipt, ensure_ascii=False, indent=2)
        if _is_direct_v5_project():
            return _inject_edit(node_type, node_id, updates)
        patched = patch_graph_node(project_root, node_type, node_id, updates, modified_by="morpheus_apply_mode")
        return json.dumps(patched, ensure_ascii=False, indent=2)

    def _update_graph_nodes(patches: list[dict[str, Any]], verify: bool = True) -> str:
        if not isinstance(patches, list) or not patches:
            raise ValueError("patches must be a non-empty list")

        results: list[dict[str, Any]] = []
        for index, patch in enumerate(patches, start=1):
            if not isinstance(patch, dict):
                raise ValueError(f"patch {index} must be an object")
            node_type = str(patch.get("node_type") or "").strip()
            node_id = str(patch.get("node_id") or "").strip()
            updates = patch.get("updates")
            if not node_type or not node_id or not isinstance(updates, dict):
                raise ValueError(f"patch {index} requires node_type, node_id, and object updates")
            # Same path as the single-node edit, so a batch cannot quietly
            # bypass the inject layer and write straight into the authored
            # graph. A batch that edited the base while a single edit injected
            # would make "did this survive a re-author" depend on which tool
            # the model happened to pick.
            if str(node_type or "").strip().lower() in {"state", "age"} or str(node_id).startswith(
                ("state_", "age_")
            ):
                receipt = json.loads(_update_graph_node(node_type, node_id, updates))
                results.append(
                    {
                        "node_type": node_type,
                        "node_id": node_id,
                        "updated_keys": sorted(updates.keys()),
                        **({"verified": receipt.get("readback") or {}} if verify else {}),
                    }
                )
                continue
            if _is_direct_v5_project():
                receipt = json.loads(_inject_edit(node_type, node_id, updates))
                results.append(
                    {
                        "node_type": node_type,
                        "node_id": node_id,
                        "updated_keys": sorted(updates.keys()),
                        **({"verified": receipt.get("readback") or {}} if verify else {}),
                    }
                )
                continue
            patched = patch_graph_node(
                project_root,
                node_type,
                node_id,
                updates,
                modified_by="morpheus_apply_mode",
            )
            result: dict[str, Any] = {
                "node_type": node_type,
                "node_id": node_id,
                "updated_keys": sorted(updates.keys()),
            }
            if verify:
                result["verified"] = {
                    key: patched.get(key)
                    for key in updates.keys()
                    if isinstance(patched, dict)
                }
            results.append(result)

        # Do NOT auto-call _refresh_manifest_projection() here. Per-message
        # rehydration triggers materialize_all() over every cast/location/
        # prop/frame/dialogue node, which fans out into a full graph snapshot
        # upsert and a "progress investigation" loop on every Morpheus turn.
        # Refresh is now an explicit user-driven step (refresh_manifest_projection
        # tool) reserved for genuinely structural changes, not per-node patches.
        return json.dumps(
            {
                "ok": True,
                "updated_count": len(results),
                "results": results,
            },
            ensure_ascii=False,
            indent=2,
        )

    def _create_graph_node(node_type: str, data: dict[str, Any]) -> str:
        created = create_graph_node(project_root, node_type, data, modified_by="morpheus_apply_mode")
        return json.dumps(created, ensure_ascii=False, indent=2)

    def _delete_graph_node(node_type: str, node_id: str) -> str:
        result = delete_graph_node(project_root, node_type, node_id, modified_by="morpheus_apply_mode")
        return json.dumps(result, ensure_ascii=False, indent=2)

    tool_map = {
        "query_graph_database": lambda **kwargs: _query_graph_database(
            kwargs["node_type"],
            filters=kwargs.get("filters"),
            max_results=kwargs.get("max_results"),
        ),
        "get_frame_context": lambda **kwargs: _get_frame_context_tool(kwargs["frame_id"]),
        "get_full_graph_snapshot": lambda **kwargs: _get_full_graph_snapshot(kwargs.get("max_chars")),
        "query_graph_relations": lambda **kwargs: _query_graph_relations(
            kwargs["start_node"],
            edge_type=kwargs.get("edge_type"),
            direction=kwargs.get("direction", "out"),
            max_results=kwargs.get("max_results"),
        ),
        "search_frames": lambda **kwargs: _search_frames(
            kwargs["query"],
            scene_id=kwargs.get("scene_id"),
            max_results=kwargs.get("max_results"),
        ),
        "find_frames_with_cast": lambda **kwargs: _find_frames_with_cast(
            kwargs["cast_id"],
            scene_id=kwargs.get("scene_id"),
            max_results=kwargs.get("max_results"),
        ),
        "find_frames_with_entity": lambda **kwargs: _find_frames_with_entity(
            kwargs["kind"],
            kwargs["id"],
            scene_id=kwargs.get("scene_id"),
            max_results=kwargs.get("max_results"),
        ),
        "resolve_reference": lambda **kwargs: _resolve_reference(
            kwargs["text"],
            kind=kwargs.get("kind"),
        ),
        "get_project_index": lambda **kwargs: _get_project_index(),
        "plan_edit": lambda **kwargs: _plan_edit(
            request=kwargs.get("request") or "",
            target_refs=kwargs.get("target_refs") or [],
        ),
        "verify_edit": lambda **kwargs: _verify_edit(
            kwargs.get("frame_ids") or [],
            expect=kwargs.get("expect"),
        ),
        "read_edit_ledger": lambda **kwargs: _read_edit_ledger(
            limit=kwargs.get("limit"),
            frame_id=kwargs.get("frame_id"),
        ),
        "get_operation_status": lambda **kwargs: _get_operation_status(kwargs["job_id"]),
        "graph_read": lambda **kwargs: _graph_read(
            kwargs["node_type"],
            node_id=kwargs.get("node_id"),
            max_results=kwargs.get("max_results"),
        ),
        "graph_search": lambda **kwargs: _graph_search(
            kwargs["query"],
            node_type=kwargs.get("node_type"),
            max_results=kwargs.get("max_results"),
        ),
        "graph_write": lambda **kwargs: _plan_preview(
            request="graph_write",
            target_refs=list(kwargs.get("operation", {}).get("target_refs") or []),
            operation={
                **dict(kwargs.get("operation") or {}),
                "kind": "graph_write",
                "expected_graph_hash": kwargs.get("expected_graph_hash"),
                "idempotency_key": kwargs.get("idempotency_key"),
            },
        ),
        "graph_add": lambda **kwargs: _plan_preview(
            request="graph_add",
            target_refs=[],
            operation={"kind": "graph_add", "node_type": kwargs["node_type"], "data": kwargs["data"]},
        ),
        "graph_delete": lambda **kwargs: _plan_preview(
            request="graph_delete",
            target_refs=[],
            operation={"kind": "graph_delete", "node_type": kwargs["node_type"], "node_id": kwargs["node_id"]},
        ),
        "source_excerpt": lambda **kwargs: _source_excerpt(
            kwargs["document_id"],
            start=kwargs.get("start"),
            end=kwargs.get("end"),
            excerpt=kwargs.get("excerpt"),
        ),
        "plan_preview": lambda **kwargs: _plan_preview(
            request=kwargs.get("request") or "",
            target_refs=kwargs.get("target_refs") or [],
            operation=kwargs.get("operation"),
        ),
        # Read-only by construction: it loads the graph and prices it, and is
        # deliberately absent from _MUTATING_PROJECT_TOOLS so a suggest-mode
        # session can still quote. Withholding the quote from the mode that
        # only ever proposes work is what forced the model to make prices up.
        "estimate_edit_cost": lambda **kwargs: _estimate_edit_cost(
            kwargs["node_kind"],
            kwargs["node_id"],
            mode=str(kwargs.get("mode") or "targeted"),
            state_tag=str(kwargs.get("state_tag") or ""),
            scene_id=str(kwargs.get("scene_id") or ""),
            max_frames=kwargs.get("max_frames"),
        ),
        "plan_commit": lambda **kwargs: _plan_commit(
            kwargs["preview_id"], kwargs["idempotency_key"], bool(kwargs.get("confirmed")),
        ),
        "job_status": lambda **kwargs: _job_status(kwargs["job_id"]),
        "phase_state": lambda **kwargs: _phase_state(),
        "approve": lambda **kwargs: _approve(kwargs["gate"], kwargs["idempotency_key"]),
        "upload_request": lambda **kwargs: _upload_request(
            kwargs["target_type"], kwargs["target_id"], kwargs.get("media_kind"),
        ),
        "get_graph_node": lambda **kwargs: _get_graph_node(kwargs["node_type"], kwargs["node_id"]),
        "update_manifest_frame_blocks": lambda **kwargs: _ledger_record(
            "update_manifest_frame_blocks",
            [str(p.get("frame_id")) for p in (kwargs.get("patches") or []) if isinstance(p, dict)],
            _update_manifest_frame_blocks(kwargs["patches"], verify=bool(kwargs.get("verify", True))),
        ),
        "update_graph_node": lambda **kwargs: _ledger_record(
            "update_graph_node",
            [str(kwargs.get("node_id"))],
            _update_graph_node(kwargs["node_type"], kwargs["node_id"], kwargs["updates"]),
        ),
        "update_graph_nodes": lambda **kwargs: _ledger_record(
            "update_graph_nodes",
            [str(p.get("node_id")) for p in (kwargs.get("patches") or []) if isinstance(p, dict)],
            _update_graph_nodes(kwargs["patches"], verify=bool(kwargs.get("verify", True))),
        ),
        "create_graph_node": lambda **kwargs: _ledger_record(
            "create_graph_node",
            [str((kwargs.get("data") or {}).get("id") or "")],
            _create_graph_node(kwargs["node_type"], kwargs["data"]),
        ),
        "delete_graph_node": lambda **kwargs: _ledger_record(
            "delete_graph_node",
            [str(kwargs.get("node_id") or "")],
            _delete_graph_node(kwargs["node_type"], kwargs["node_id"]),
        ),
        "refresh_manifest_projection": lambda **kwargs: _refresh_manifest_projection(),
        "sync_context_review_from_graph": lambda **kwargs: _sync_context_review_from_graph(),
        "audit_storyboard_continuity": lambda **kwargs: _audit_storyboard_continuity(
            scene_id=kwargs.get("scene_id"),
            max_issues=kwargs.get("max_issues"),
            frame_ids=kwargs.get("frame_ids") or [],
            user_request=kwargs.get("user_request") or "",
            max_frames=kwargs.get("max_frames"),
        ),
        "inventory_media": lambda **kwargs: _inventory_media(
            kind=kwargs.get("kind"),
            missing_only=False,
            max_rows=kwargs.get("max_rows"),
        ),
        "list_missing_media": lambda **kwargs: _inventory_media(
            kind=kwargs.get("kind"),
            missing_only=True,
            max_rows=kwargs.get("max_rows"),
        ),
        "preview_contact_tree": lambda **kwargs: _preview_contact_tree(
            kwargs.get("entity_id") or "",
        ),
        "plan_lineage_edit": lambda **kwargs: _plan_lineage_edit(
            kwargs.get("entity_id") or "",
            action=kwargs.get("action") or "",
            replacement_id=kwargs.get("replacement_id") or "",
        ),
        "apply_lineage_edit": lambda **kwargs: _apply_lineage_edit(
            kwargs.get("entity_id") or "",
            action=kwargs.get("action") or "",
            replacement_id=kwargs.get("replacement_id") or "",
        ),
        "locate_change": lambda **kwargs: _locate_change(
            kwargs.get("query") or "",
            entity_id=kwargs.get("entity_id") or "",
        ),
        "plan_media_edit": lambda **kwargs: _plan_media_edit(
            state_id=kwargs.get("state_id"),
            item=kwargs.get("item"),
        ),
        "audit_project": lambda **kwargs: _audit_project(
            max_issues=kwargs.get("max_issues"),
            scene_id=kwargs.get("scene_id"),
        ),
        "apply_rep_fix": lambda **kwargs: _apply_rep_fix(
            target_frame_id=kwargs["target_frame_id"],
            edit_prompt=kwargs["edit_prompt"],
            anchor_frame_id=kwargs.get("anchor_frame_id"),
            source=kwargs.get("source", "rep_inferred"),
            severity=kwargs.get("severity", "warn"),
            issue_type=kwargs.get("issue_type", "rep_fix"),
            mode=kwargs.get("mode", "edit"),
            seed=kwargs.get("seed"),
        ),
        "list_directory": lambda **kwargs: _list_directory(kwargs.get("path", ".")),
        "read_project_file": lambda **kwargs: _read_text_file(
            kwargs["path"],
            start_line=kwargs.get("start_line"),
            end_line=kwargs.get("end_line"),
            max_chars=kwargs.get("max_chars"),
        ),
        # Raw writes — only surfaced when build_project_tools(
        # allow_raw_writes=True). Chat-mode operator agent ignores
        # these because they're never advertised on its tool list.
        "write_project_file": lambda **kwargs: _write_file(
            kwargs["path"], kwargs["content"]
        ),
        "append_project_file": lambda **kwargs: _append_file(
            kwargs["path"], kwargs["content"]
        ),
        "read_pdf": lambda **kwargs: _read_pdf(
            kwargs["path"],
            start_page=kwargs.get("start_page"),
            end_page=kwargs.get("end_page"),
            max_chars=kwargs.get("max_chars"),
        ),
        "edit_skeleton_section": lambda **kwargs: _edit_skeleton_section(
            kwargs["section_type"],
            kwargs["entity_id"],
            kwargs["new_content"],
        ),
        "edit_scene_draft": lambda **kwargs: _edit_scene_draft(
            int(kwargs["scene_number"]),
            kwargs["edit_instructions"],
            target_section=kwargs.get("target_section"),
            new_content=kwargs.get("new_content"),
        ),
        "reassemble_creative_output": lambda **kwargs: _reassemble_creative_output(),
        "mark_text_dirty": lambda **kwargs: _mark_text_dirty(kwargs["rel_path"]),
        "restore_previous_version": lambda **kwargs: _restore_previous_version(
            kwargs["rel_path"],
            version=int(kwargs.get("version", 0)),
        ),
        "list_stash_versions": lambda **kwargs: _list_stash_versions(),
        "grep_project_research": lambda **kwargs: _grep_project_research(
            kwargs["pattern"],
            path=kwargs.get("path", "."),
            max_results=kwargs.get("max_results"),
            case_sensitive=bool(kwargs.get("case_sensitive", False)),
        ),
        "generate_image_with_nanobanana": lambda **kwargs: _generate_image_with_nanobanana(
            kwargs["prompt"],
            kwargs["output_path"],
            size=kwargs.get("size", "landscape_16_9"),
            seed=kwargs.get("seed"),
            reference_images=kwargs.get("reference_images") or [],
            image_search=bool(kwargs.get("image_search", False)),
            google_search=bool(kwargs.get("google_search", False)),
        ),
        "edit_image_with_nanobanana": lambda **kwargs: _edit_image_with_nanobanana(
            kwargs["input_path"],
            kwargs["prompt"],
            kwargs["output_path"],
            size=kwargs.get("size", "landscape_16_9"),
            seed=kwargs.get("seed"),
            image_search=bool(kwargs.get("image_search", False)),
            google_search=bool(kwargs.get("google_search", False)),
        ),
        "generate_video_with_grok": lambda **kwargs: _generate_video_with_grok(
            kwargs["image_path"],
            kwargs["prompt"],
            kwargs["output_path"],
            dialogue_text=kwargs.get("dialogue_text", ""),
            duration=kwargs.get("duration", 5),
            frame_id=kwargs.get("frame_id", ""),
        ),
        "extend_video_with_grok": lambda **kwargs: _extend_video_with_grok(
            kwargs["video_path"],
            kwargs["output_path"],
            prompt=kwargs.get("prompt", ""),
            duration=kwargs.get("duration", 5),
            frame_id=kwargs.get("frame_id", ""),
        ),
        "list_graph_dirty": lambda **kwargs: _list_graph_dirty(),
        "preview_dirty_cascade": lambda **kwargs: _preview_dirty_cascade(
            kwargs["kind"],
            kwargs["target_id"],
            reason=str(kwargs.get("reason") or "preview"),
        ),
        "run_dirty_media": lambda **kwargs: _run_dirty_media(
            kinds=kwargs.get("kinds"),
        ),
        "regenerate_frame_image": lambda **kwargs: _regenerate_frame_image(
            kwargs["frame_id"],
            force=bool(kwargs.get("force", False)),
        ),
        "regenerate_video_clip": lambda **kwargs: _regenerate_video_clip(
            kwargs["frame_id"],
            duration=kwargs.get("duration"),
            force=bool(kwargs.get("force", False)),
        ),
        "regenerate_cast_composite": lambda **kwargs: _regenerate_cast_composite(
            kwargs["cast_id"],
            force=bool(kwargs.get("force", False)),
        ),
        "regenerate_location_reference": lambda **kwargs: _regenerate_location_reference(
            kwargs["location_id"],
            force=bool(kwargs.get("force", False)),
        ),
        "regenerate_prop_reference": lambda **kwargs: _regenerate_prop_reference(
            kwargs["prop_id"],
            force=bool(kwargs.get("force", False)),
        ),
    }

    # Media-Tools surface (slice D): merge in the chat-agent bindings.
    from pipeline.llm.media_tools_agent import make_media_tools_agent_handlers
    tool_map.update(make_media_tools_agent_handlers(project_root=project_root))

    # ── Composite workflow: entity reference update + frame propagation ──
    # One deterministic lever for the highest-value chat workflow: change a
    # cast/location/prop reference (node fields, an image edit, or a full
    # regeneration), then sweep every frame that shows the entity and edit
    # each frame image WITH the refreshed reference attached as a model
    # input. Chaining these four tools ad hoc is exactly where the LLM
    # planner used to drop the ball (plan with zero actions, or edit the
    # reference and never touch the frames) — so the chain lives in code.
    _ENTITY_POINTER_FIELDS = {
        "cast": ("composite_path", "composite_status"),
        "location": ("primary_image_path", "image_status"),
        "prop": ("image_path", "image_status"),
    }

    def _canonical_entity_id(target: str) -> str:
        """Resolve an id the model rebuilt from a display name.

        The model reconstructs ids out of names — "Julie Rivera" becomes
        `julie` or `cast_julie_rivera` — even straight after resolve_reference
        handed it `cast_julie`. The inject door already tolerates this via
        `_locate_forgiving`, whose docstring notes it was seen "on every single
        live run of the Phycho Cheer hair edit". This tool did not, and the
        consequence was worse than a clean miss: an unknown id fell through to
        `cast_composite_path(target)`, which happily fabricated
        `cast/composites/julie_ref.png` for a character that does not exist
        under that id. The user then got a missing-image error naming a file
        nobody ever should have looked for, three layers from the actual cause.

        Raises with the real ids when nothing matches, so a wrong name is
        reported as a wrong name.
        """
        if not is_direct_graph(load_graph_v5(project_root)):
            return target
        from pipeline.agent.graph_sdk import _all_ids, _locate_forgiving
        from pipeline.graph.v5.models import NarrativeGraphV5

        try:
            graph = NarrativeGraphV5.model_validate(load_graph_v5(project_root))
        except Exception:  # noqa: BLE001 - a graph we cannot parse is not ours to correct
            return target
        located, canonical = _locate_forgiving(graph, "entity", target)
        if located is None:
            known = sorted(_all_ids(graph, "entity"))[:12]
            detail = f"no entity node named {target!r}"
            if known:
                detail += f"; known ids include: {', '.join(known)}"
            raise ValueError(detail)
        return canonical

    def _update_entity_reference_and_propagate(
        entity_kind: str,
        entity_id: str,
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
        kind = str(entity_kind or "").strip().lower()
        if kind not in _ENTITY_POINTER_FIELDS:
            raise ValueError("entity_kind must be one of cast|location|prop")
        target = str(entity_id or "").strip()
        if not target:
            raise ValueError("entity_id is required")
        # Before ANY path is built from it: the convention fallback below turns
        # an unrecognised id into a plausible-looking filename rather than an
        # error, so an id that never existed has to die here.
        target = _canonical_entity_id(target)
        pointer_field, status_field = _ENTITY_POINTER_FIELDS[kind]
        report: dict[str, Any] = {
            "entity_kind": kind,
            "entity_id": target,
            "steps": [],
            "ok": True,
        }

        def _resolve_frame_scope() -> tuple[list[str], str, Any]:
            """Frames this edit would touch. Read-only — safe before mutating.

            Ledger first on direct-graph projects (records carrying this
            entity's provenance), entity sweep as the legacy-manifest fallback
            and as the safety net when the ledger holds nothing for the target.
            Returns ``(matched_ids, scope_source, graph_model_or_None)``.
            """
            model = None
            matched: list[str] = []
            wanted = str(state_tag or "").strip().lower()
            if is_direct_graph(load_graph_v5(project_root)):
                from pipeline.graph.v5.invalidation import dirty_targets
                from pipeline.graph.v5.models import NarrativeGraphV5

                try:
                    model = NarrativeGraphV5.model_validate(load_graph_v5(project_root))
                except Exception:  # noqa: BLE001 - fall back to the sweep on any load fault
                    model = None
                if model is not None:
                    from pipeline.agent.edit_cost import beat_ids_for_scope, shows_entity

                    frame_records = dirty_targets(model, "frame")
                    # Resolved to beat ids so everything below stays beat-keyed
                    # (tests/test_scene_beat_compatibility_allowlist.py). A beat
                    # id passes through; a real scene id expands to its beats.
                    allowed_beats = beat_ids_for_scope(model, str(scene_id or ""))
                    # scene_id filters on the owning beat, matching the legacy
                    # sweep's beat-keyed scope contract. state_tag filters on
                    # the frame's state binding for this entity (mirroring the
                    # sweep's per-frame state semantics; locations bind no
                    # states and correctly match nothing).
                    scene_only = str(scene_id or "").strip()
                    matched = [
                        frame.frame_id
                        for frame in model.frames
                        # Stale AND shows them. Provenance decides who dirtied a
                        # frame; visibility decides whether THIS edit changes it,
                        # and only the second is sound here.
                        #
                        # `shows_entity` came first, because provenance alone
                        # over-selected: mark_dirty writes the full
                        # entity->scene->beat->act->frame cascade, stamping
                        # source_id on frames the entity is not even in, so a
                        # dry_run quoted 4 frames and the run edited 6 — the user
                        # approving one scope and paying for another.
                        #
                        # But `source_id == target` also UNDER-selects, because
                        # merge_dirty keys records by (kind, target_id): one
                        # record per frame, last writer wins. Live on Phycho
                        # Cheer after editing three characters, Julie was visible
                        # in 50 frames and owned the provenance of 25 — the rest
                        # relabelled by the later edits. Half her frames would
                        # have kept the old hair, silently, and the sweep
                        # fallback never runs because the ledger is not empty.
                        # Dalin showed the same fault inverted: visible in 9,
                        # attributed 10.
                        if frame.frame_id in frame_records
                        and shows_entity(frame, target)
                        and (not scene_only or frame.beat_id in allowed_beats)
                        and (
                            not wanted
                            or any(
                                binding.entity_id == target
                                and wanted in str(binding.state_id).strip().lower()
                                for binding in frame.bound_states
                            )
                        )
                    ]
            if matched:
                return matched, "graph_dirty_records", model
            if model is not None:
                # Ledger empty for this entity — the normal state when previewing
                # an edit that has not happened yet. Walk the graph instead of
                # dropping to the sweep below, which reads the legacy GraphStore
                # a direct-v5 project does not have (it raised "narrative graph
                # not found" and took the whole preview with it). Targeted mode
                # matches what step 4 edits: frames showing the entity.
                from pipeline.agent.edit_cost import resolve_edit_scope

                scope = resolve_edit_scope(
                    model,
                    kind="entity",
                    target_id=target,
                    mode="targeted",
                    state_tag=str(state_tag or ""),
                    scene_id=str(scene_id or ""),
                )
                if scope.frame_ids:
                    return list(scope.frame_ids), "graph_dag_scope", model
                return [], "graph_dag_scope", model
            frames_payload = json.loads(
                _find_frames_with_entity(kind, target, scene_id=scene_id)
            )
            frames = list(frames_payload.get("frames") or [])
            if wanted:
                frames = [
                    f for f in frames
                    if wanted in str(f.get("detail") or "").strip().lower()
                ]
            return (
                [str(f.get("frame_id")) for f in frames if f.get("frame_id")],
                "entity_sweep_fallback",
                model,
            )

        # 0. Dry run returns before anything is touched.
        #
        # The dry_run check used to sit just above the per-frame sweep, four
        # steps down. By then the node patch had already landed, the ledger had
        # already been marked dirty, and — worst — the reference edit had
        # already run a paid /internal/edit-image call and repointed the entity
        # at its output. So "dry_run=true, returns the matched frames without
        # changing anything" both mutated the graph and spent money, which is
        # precisely the promise a preview exists to keep.
        #
        # Scope resolution is unchanged and unconditionally read-only, so the
        # preview reports exactly the frames the real run would sweep. Only the
        # costing is new, and it degrades to absent on legacy manifests rather
        # than blocking the preview those projects always had.
        if dry_run:
            matched_ids, scope_source, graph_model = _resolve_frame_scope()
            scoped_ids = matched_ids[: max(0, int(max_frames))]
            report.update(
                {
                    "dry_run": True,
                    "mutated": False,
                    "propagated": False,
                    "frame_scope_source": scope_source,
                    "frames_matched": matched_ids,
                    "frames_planned": scoped_ids,
                    "frames_beyond_max": matched_ids[len(scoped_ids):],
                }
            )
            cost_form: dict[str, Any] | None = None
            if graph_model is not None:
                from pipeline.agent.edit_cost import EditScope, estimate_edit_cost

                # Price exactly the ids the sweep resolved rather than
                # re-deriving them, so preview cost and preview scope cannot
                # disagree. Clips and pages ride the surviving frames.
                frame_set = set(scoped_ids)
                scope = EditScope(
                    kind="entity",
                    target_id=target,
                    mode="targeted",
                    state_tag=str(state_tag or ""),
                    scene_id=str(scene_id or ""),
                    entity_ids=(target,),
                    frame_ids=tuple(scoped_ids),
                    clip_beat_ids=tuple(
                        dict.fromkeys(
                            clip.beat_id
                            for clip in graph_model.video_clips
                            if clip.hero_frame_id in frame_set
                        )
                    ),
                    page_ids=tuple(
                        page.page_id
                        for page in graph_model.pages
                        if any(fid in frame_set for fid in page.frame_ids)
                    ),
                    deferred_frame_ids=tuple(matched_ids[len(scoped_ids):]),
                    narrowed_by_state=bool(str(state_tag or "").strip()),
                )
                estimate = estimate_edit_cost(
                    graph_model,
                    scope,
                    project_dir=project_root,
                    stages=["references"] if not propagate else None,
                )
                cost_form = estimate.to_form()
                report["cost"] = cost_form
            report["summary"] = (
                f"Preview only — nothing changed. {len(scoped_ids)} frame(s) would be "
                f"re-edited for {target}"
                + (f" in state '{state_tag}'" if state_tag else "")
                + (
                    f", about {cost_form['credits_billed']} credit(s)."
                    if cost_form
                    else " (cost estimate unavailable on this project)."
                )
            )
            return json.dumps(report, ensure_ascii=False, indent=2)

        # 1. Node property updates (description, state variant text, name...).
        # Northstar edit tree: graph dirty is the single cascade authority.
        node_before = get_graph_node(project_root, kind, target) or {}
        if updates:
            # Clothes/condition live on the state_ named in state_tag, not on
            # the cast. Writing wardrobe onto cast_wren is how the coat never
            # moved. Route those fields to the owning node.
            state_id = str(state_tag or "").strip()
            state_keys = set(updates) & {"wardrobe", "condition", "carried", "dress_source"}
            if state_id.startswith("state_") and state_keys:
                _update_graph_node("state", state_id, {key: updates[key] for key in state_keys})
                leftover = {key: value for key, value in updates.items() if key not in state_keys}
                report["steps"].append(
                    {
                        "step": "update_node",
                        "ok": True,
                        "fields": sorted(state_keys),
                        "applied_to": state_id,
                        "reason": "clothes/condition live on state_",
                    }
                )
                if leftover:
                    _update_graph_node(kind, target, leftover)
                    report["steps"].append(
                        {"step": "update_node", "ok": True, "fields": sorted(leftover), "applied_to": target}
                    )
            else:
                # Through the same door as the single-node edit, so the tool that
                # manages the MEDIA cannot quietly bypass the inject layer that the
                # text edit respects.
                _update_graph_node(kind, target, dict(updates))
                report["steps"].append({"step": "update_node", "ok": True, "fields": sorted(updates)})
            try:
                from pipeline.graph.v5.invalidation import mark_dirty

                if is_direct_graph(load_graph_v5(project_root)):
                    mark_dirty(
                        project_root,
                        kind="entity",
                        target_id=target,
                        reason="morpheus_entity_edit",
                        source="update_entity_reference_and_propagate",
                    )
                    report["steps"].append({"step": "mark_dirty", "ok": True, "target_id": target})
            except Exception as dirty_exc:  # noqa: BLE001
                report["steps"].append(
                    {
                        "step": "mark_dirty",
                        "ok": False,
                        "error": f"{type(dirty_exc).__name__}: {dirty_exc}"[:200],
                    }
                )

        # 2. Reference image refresh.
        new_ref_rel = ""
        if str(reference_edit_prompt or "").strip():
            node = get_graph_node(project_root, kind, target) or {}
            current_rel = str(node.get(pointer_field) or "").strip()
            state_id = str(state_tag or "").strip()
            # Clothes live on the state plate. Editing the cast base here is
            # how Wren's coat change redrew the identity still and left
            # state_wren_on_backward_route wearing the old courier coat.
            if kind == "cast" and state_id.startswith("state_"):
                from media.paths import cast_state_variant_rel

                age_id = ""
                try:
                    from pipeline.llm.agent_local import open_project

                    state_row = open_project(project_root).node(state_id) or {}
                    age_id = str(state_row.get("age_id") or "")
                except Exception:  # noqa: BLE001 - fall back to convention
                    age_id = ""
                variant = cast_state_variant_rel(target, state_id=state_id, age_id=age_id)
                if variant:
                    current_rel = variant
            if not current_rel and kind == "cast":
                current_rel = cast_composite_path(target)
            if not current_rel:
                raise FileNotFoundError(
                    f"{kind} {target} has no {pointer_field}; regenerate_reference=true instead"
                )
            input_abs = _resolve_read_path(current_rel)
            if not Path(input_abs).exists():
                # "Not on this disk" is not "does not exist". A runtime
                # container holds only what it generated itself; every other
                # asset lives in Supabase Storage and is pulled on demand.
                # Every other media path already does this before reading —
                # edit_media, regenerate_media, extend_clip, add_frame,
                # transition_clips, mass_edit, and frame_compose's ref
                # resolver. This one read straight from disk, so the normal
                # appearance-change path died with "reference image missing on
                # disk: cast/composites/cast_julie_ref.png" on a deployed
                # project while the Studio was rendering that exact file from
                # storage two panes away.
                try:
                    input_abs = ensure_media_head_local_sync(project_root, current_rel)
                except Exception as hydrate_exc:  # noqa: BLE001 - reported below
                    raise FileNotFoundError(
                        f"reference image {current_rel} is not on local disk and could not "
                        f"be hydrated from storage: {type(hydrate_exc).__name__}: {hydrate_exc}"
                    ) from hydrate_exc
                if not Path(input_abs).exists():
                    raise FileNotFoundError(
                        f"reference image missing on disk and in storage: {current_rel}"
                    )
            stem, _dot, ext = current_rel.rpartition(".")
            out_rel = f"{stem or current_rel}_edit_{int(datetime.now(timezone.utc).timestamp())}.{ext or 'png'}"
            output_abs = _resolve_write_path(out_rel)
            edit_response = json.loads(
                _post_internal_api(
                    "/internal/edit-image",
                    {
                        "input_path": str(input_abs),
                        "prompt": str(reference_edit_prompt),
                        "size": "portrait_9_16" if kind == "cast" else "landscape_16_9",
                        "output_path": str(output_abs),
                        "output_format": (ext or "png"),
                        "reference_images": [],
                    },
                    timeout=1800.0,
                )
            )
            # `_post_internal_api` swallows connect/timeout/5xx as
            # {"ok": false} instead of raising. regenerate_cast_composite
            # already checks that (a failed render used to blank the
            # upload). This path did not: live on Wren it attached
            # cast_wren_ref_edit_<ts>.png after a 500, marked the step
            # ok, and the stitch said the coat was longer. The file
            # never existed.
            if (
                edit_response.get("ok") is False
                or edit_response.get("success") is False
                or not Path(output_abs).exists()
            ):
                report["ok"] = False
                report["steps"].append(
                    {
                        "step": "edit_reference",
                        "ok": False,
                        "error": str(
                            edit_response.get("error")
                            or edit_response.get("detail")
                            or "edit-image produced no output"
                        )[:400],
                    }
                )
                report["detail"] = (
                    f"{kind} {target}: reference edit did not produce an image. "
                    "Graph field updates (if any) were kept; the plate and "
                    "downstream frames were not changed."
                )
                report["propagated"] = False
                return json.dumps(report, ensure_ascii=False, indent=2)
            new_ref_rel = _project_relative(output_abs)
            if kind == "location":
                # The per-frame resolver reads the CONVENTION grid primary
                # (locations/primary/{id}.png), never the pointer — a
                # timestamped edit file leaves every frame on the pre-edit
                # cells. Publish the edit onto the convention path and re-cut.
                convention_abs = project_root / "locations" / "primary" / f"{target}.png"
                convention_abs.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(output_abs, convention_abs)
                new_ref_rel = _project_relative(convention_abs)
            # attach_entity_image, not patch_graph_node: the pointer fields
            # this used to write by hand (composite_path / primary_image_path /
            # image_path) exist only on the LEGACY node model. On a graph-v5
            # project patch_graph_node rejects them —
            #     ValueError: No field in this update is writable on the
            #     graph-v5 cast model: composite_path, composite_status
            # — which lands AFTER the image edit has already been paid for and
            # takes the whole call down with it, so the new reference is never
            # recorded and no frame is ever propagated to. attach_entity_image
            # is the same door the Studio's own upload uses: it routes v5
            # through attach_direct_entity_image, keeps the legacy write for
            # legacy projects, and records the review-change and invalidation
            # bookkeeping a hand-rolled patch skipped.
            attach_entity_image(
                project_root,
                kind,
                target,
                project_root / new_ref_rel,
                modified_by="morpheus_apply_mode",
            )
            mark_project_file_change(project_root, new_ref_rel, source="morpheus_entity_reference_edit")
            report["steps"].append(
                {
                    "step": "edit_reference",
                    "ok": True,
                    "reference_path": new_ref_rel,
                    "prediction_id": edit_response.get("prediction_id"),
                }
            )
            if kind == "location":
                refresh = _refresh_location_view_cells(target)
                # The refresh reports every failure mode as a `note` instead of
                # raising -- missing grid primary, failed cell re-cut, or an
                # incomplete variant/pointer refresh. Hard-coding ok=True here
                # claimed the propagation had succeeded while frames were left
                # resolving against stale cells, which is exactly the silent
                # half-done state this step exists to prevent.
                refresh_note = str(refresh.get("note") or "").strip()
                report["steps"].append(
                    {
                        "step": "refresh_location_cells",
                        **refresh,
                        "ok": not refresh_note,
                    }
                )
                if refresh_note:
                    report["ok"] = False
        elif regenerate_reference:
            state_id = str(state_tag or "").strip()
            if kind == "cast" and state_id.startswith("state_"):
                from pipeline.agent.render_v5 import render_cast_state

                regen_payload = render_cast_state(
                    project_root, state_id, force=True, spend_grant=None
                )
                new_ref_rel = str(regen_payload.get("graph_image_path") or "")
                report["steps"].append(
                    {
                        "step": "regenerate_state_reference",
                        "ok": bool(new_ref_rel),
                        "state_id": state_id,
                        "reference_path": new_ref_rel,
                    }
                )
                if not new_ref_rel:
                    report["ok"] = False
                    report["detail"] = (
                        f"cast {target} state {state_id}: regeneration produced no image. "
                        "Nothing downstream was propagated."
                    )
                    return json.dumps(report, ensure_ascii=False, indent=2)
            else:
                regen = {
                    "cast": _regenerate_cast_composite,
                    "location": _regenerate_location_reference,
                    "prop": _regenerate_prop_reference,
                }[kind]
                regen_payload = json.loads(regen(target, force=True))
                new_ref_rel = str(regen_payload.get("graph_image_path") or "")
                regen_ok = bool(new_ref_rel)
                report["steps"].append(
                    {"step": "regenerate_reference", "ok": regen_ok, "reference_path": new_ref_rel}
                )
            if not new_ref_rel:
                # The step recorded its own failure and the report still said
                # ok: true, because nothing carried a failed step up. Observed
                # live: both models rejected Julie's identity plate with
                # SAFETY_FILTER, the only requested step reported ok: false, and
                # the tool returned ok: true — which an agent reads as done. A
                # media operation that produced no image is not a success, and
                # the receipt gate can only see what the tool admits to.
                report["ok"] = False
                report["detail"] = (
                    f"{kind} {target}: reference regeneration produced no image. "
                    "Nothing downstream was propagated."
                )
        else:
            node = get_graph_node(project_root, kind, target) or {}
            new_ref_rel = str(node.get(pointer_field) or "").strip()
        report["reference_path"] = new_ref_rel

        # 3. Scope: the same read-only resolver the dry_run preview used, so a
        # preview and the run it previews can never disagree about which frames
        # are in scope. Re-read here rather than hoisted above the mutations
        # because the node patch in step 1 plans fresh dirty records this must
        # see.
        matched_ids, scope_source, direct_graph_model = _resolve_frame_scope()
        report["frame_scope_source"] = scope_source
        report["frames_matched"] = matched_ids
        scoped_ids = matched_ids[: max(0, int(max_frames))]
        report["frames_beyond_max"] = matched_ids[len(scoped_ids):]

        if not propagate:
            # dry_run already returned at step 0; reaching here means the caller
            # wanted the reference refreshed for real but the frames left alone.
            report["frames_planned"] = scoped_ids
            report["propagated"] = False
            return json.dumps(report, ensure_ascii=False, indent=2)

        # 4. Per-frame edit with the refreshed reference attached.
        edit_handler = tool_map.get("edit_frame")
        if edit_handler is None:
            raise RuntimeError("edit_frame media tool is unavailable in this executor")
        prompt = str(frame_edit_prompt or "").strip()
        if not prompt:
            prompt = _default_propagation_prompt(
                kind,
                target,
                node_before=node_before,
                updates=updates,
                reference_changed=bool(new_ref_rel)
                and (bool(str(reference_edit_prompt or "").strip()) or regenerate_reference),
            )
        edited: list[dict[str, Any]] = []
        failed: list[dict[str, Any]] = []
        for fid in scoped_ids:
            try:
                result = edit_handler(
                    frame_id=fid,
                    user_prompt=prompt,
                    reference_paths=[new_ref_rel] if new_ref_rel else [],
                )
                entry = {"frame_id": fid}
                if isinstance(result, dict):
                    entry["committed"] = bool(result.get("committed"))
                    if result.get("failure"):
                        entry["failure"] = str(result["failure"])
                    if result.get("error"):
                        entry["failure"] = str(result["error"])
                (edited if entry.get("committed") else failed).append(entry)
                if entry.get("committed") and direct_graph_model is not None:
                    # Converged consumer: a committed frame edit resolves that
                    # frame's dirty record so a later dirty-scoped render does
                    # not edit the same frame twice. The clip/page downstream
                    # records stay for the video/pages lane.
                    from pipeline.graph.v5.invalidation import clear_resolved_records

                    clear_resolved_records(project_root, [("frame", fid)])
            except Exception as exc:  # noqa: BLE001 — keep sweeping, report at the end
                failed.append({"frame_id": fid, "failure": f"{type(exc).__name__}: {exc}"})
        report["frames_edited"] = edited
        report["frames_failed"] = failed
        report["propagated"] = True
        report["ok"] = not failed
        report["summary"] = (
            f"Reference for {target} {'updated' if new_ref_rel else 'unchanged'}; "
            f"{len(edited)}/{len(scoped_ids)} frame(s) re-edited"
            + (f", {len(failed)} failed" if failed else "")
            + (f", {len(report['frames_beyond_max'])} beyond max_frames — re-run scoped to them" if report["frames_beyond_max"] else "")
            + "."
        )
        return json.dumps(report, ensure_ascii=False, indent=2)

    tool_map["update_entity_reference_and_propagate"] = (
        lambda **kwargs: _update_entity_reference_and_propagate(
            kwargs["entity_kind"],
            kwargs["entity_id"],
            updates=kwargs.get("updates"),
            reference_edit_prompt=str(kwargs.get("reference_edit_prompt") or ""),
            regenerate_reference=bool(kwargs.get("regenerate_reference", False)),
            state_tag=str(kwargs.get("state_tag") or ""),
            propagate=bool(kwargs.get("propagate", True)),
            frame_edit_prompt=str(kwargs.get("frame_edit_prompt") or ""),
            scene_id=kwargs.get("scene_id"),
            max_frames=int(kwargs.get("max_frames", 24)),
            dry_run=bool(kwargs.get("dry_run", False)),
        )
    )

    def _execute(name: str, arguments_json: str) -> str:
        if name in blocked_tools:
            # Named, not silently ignored: the model needs to know the tool is
            # unavailable for THIS turn and what to use instead, or it retries
            # the same call and burns the turn.
            raise ValueError(
                f"{name} is not available for this request. Apply a graph edit "
                "directly with update_graph_node (or update_graph_nodes); the "
                "preview/commit tools are for costed render work."
            )
        if name not in tool_map:
            raise ValueError(f"unknown tool: {name}")
        try:
            arguments = json.loads(arguments_json) if arguments_json else {}
        except json.JSONDecodeError as exc:
            raise ValueError(f"invalid tool arguments: {exc}") from exc
        # Per-call structured log so operators can confirm via Railway/dev
        # logs that the agent actually invoked a tool when the user asked
        # for a change. Without this, "the agent didn't do anything" was
        # indistinguishable from "the agent called a silent no-op".
        logging.getLogger("pipeline.llm.project_tools").info(
            "morpheus_tool_call name=%s project_root=%s arg_keys=%s",
            name,
            project_root.name,
            sorted(arguments.keys()),
        )
        result = tool_map[name](**arguments)
        if isinstance(result, str):
            return result
        return json.dumps(result, ensure_ascii=False)

    return _execute


def _brief_field_value(value: Any) -> str:
    if isinstance(value, (dict, list)):
        try:
            text = json.dumps(value, ensure_ascii=False, sort_keys=True)
        except (TypeError, ValueError):
            text = str(value)
    else:
        text = str(value if value is not None else "")
    text = " ".join(text.split())
    return (text[:157] + "...") if len(text) > 160 else (text or "unset")


def _default_propagation_prompt(
    kind: str,
    entity_id: str,
    *,
    node_before: dict[str, Any],
    updates: dict[str, Any] | None,
    reference_changed: bool,
) -> str:
    """Canned per-frame edit prompt from the northstar preset catalogue.

    replace_entity when the reference image changed; edit_textual_difference
    when only node fields changed. Any preset fault falls back to the legacy
    hardcoded prompt so the sweep never dies on prompt assembly.
    """
    from pipeline.ensemble.edit_presets import render_preset

    entity_name = str(
        node_before.get("name") or node_before.get("display_name") or entity_id
    )
    try:
        if reference_changed:
            prior = str(
                node_before.get("description")
                or node_before.get("appearance")
                or entity_name
            )
            return render_preset(
                "replace_entity",
                prior_description=_brief_field_value(prior),
                entity_name=entity_name,
            )
        if updates:
            difference = "; ".join(
                f"{field}: {_brief_field_value(node_before.get(field))} -> "
                f"{_brief_field_value(value)}"
                for field, value in sorted(updates.items())
            )
            return render_preset(
                "edit_textual_difference", textual_difference=difference
            )
    except (KeyError, ValueError, OSError):
        pass
    del kind
    return (
        f"Update {entity_id} in this frame to exactly match the attached reference image "
        f"(the entity's current canonical look). Change nothing else about the composition."
    )


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _extract_pdf_text(path: Path, *, start_page: int, end_page: int | None) -> tuple[str, int]:
    page_count = _pdf_page_count(path)
    last_page = min(end_page or page_count, page_count)
    first_page = max(start_page, 1)
    if last_page < first_page:
        raise ValueError("end_page must be >= start_page")

    pdftotext = shutil_which("pdftotext")
    if pdftotext:
        proc = subprocess.run(
            [
                pdftotext,
                "-f",
                str(first_page),
                "-l",
                str(last_page),
                "-layout",
                "-nopgbrk",
                str(path),
                "-",
            ],
            text=True,
            capture_output=True,
            timeout=60,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout, page_count

    try:
        import fitz  # type: ignore
    except Exception as exc:  # pragma: no cover - environment-dependent
        raise RuntimeError("No PDF extraction backend available") from exc

    doc = fitz.open(path)
    try:
        chunks: list[str] = []
        for page_num in range(first_page - 1, last_page):
            chunks.append(doc.load_page(page_num).get_text("text"))
        return "\n".join(chunks), page_count
    finally:
        doc.close()


def _pdf_page_count(path: Path) -> int:
    try:
        import fitz  # type: ignore
    except Exception:
        return 1
    doc = fitz.open(path)
    try:
        return len(doc)
    finally:
        doc.close()


def shutil_which(name: str) -> str | None:
    """Local wrapper to avoid importing shutil at module import time."""
    import shutil

    return shutil.which(name)
