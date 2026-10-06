"""Send one agent call, store exactly what it authored, and report structural faults.

Semantic output is never repaired. Structurally unsafe writes are refused and
reported. Presence applicability is the one representation transform here: a
scope-sensitive `applies` patch is stored under `applies_by_scope[scope]` so
shared body identity cannot lose or conflate another medium's Chrono mapping.

Layered Video v2 has one narrow late-wave media exception: Clip Planner and
Motion may inspect current Morpheus-rendered canonical pictures. Those files are
read-only realization context, must match the exact scope/container/picture id,
and must resolve inside the owning project. Acting remains graph-only.
"""
from __future__ import annotations

import json
import re
import os
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from storyatom import canon
from storyatom.agents.roles import (
    BODY_KEY,
    CID_KEY,
    EDGES_KEY,
    HAS_MORE_KEY,
    NODES_KEY,
    PATCHES_KEY,
    ROSTER_KEY,
    TAGS_KEY,
)
from storyatom.context.assembly import Payload
from storyatom.llm.client import (
    DEFAULT_RETRY,
    ClientPool,
    RetryPolicy,
    chat_json_sol_tier,
    chat_json_with_retry,
)
from storyatom.package.speech_emit import speech_emit_problems
from storyatom.package.video_contract import (
    VIDEO_LAYER_FORMATS,
    apply_speech_floor,
    canonical_video_context,
    complete_clip_speech,
    effective_dialogue_rows,
    effective_speech_tags,
    ensure_video_plan_mailbox,
    video_agent_emit_notes,
    video_agent_emit_problems,
)
from storyatom.store.db import LockedFieldError, Store
from storyatom.waves.spec import GLOBAL_SEMANTIC_AGENTS, PATCH_TARGETS, PATCHES, ROSTER_PLAN, VIDEO_AGENT_NAMES, AgentSpec

__all__ = [
    "AgentResult",
    "MAX_TOKENS",
    "MintLedger",
    "TEMPERATURE",
    "TRUNCATED_FINISH_REASON",
    "call_agent",
]

TRUNCATED_FINISH_REASON = "length"
TEMPERATURE = 0.65
MAX_TOKENS = 32_768


def _sampling_temperature(requested: float) -> float:
    """Use ``STORYATOM_TEMPERATURE`` when set; otherwise the caller's value."""
    raw = os.environ.get("STORYATOM_TEMPERATURE", "").strip()
    if not raw:
        return requested
    try:
        value = float(raw)
    except ValueError:
        return requested
    if value < 0 or value > 2:
        return requested
    return value
_WAVE_TAG = "wave"
_KIND_TAG = "kind"
_AUTHOR_TAG = "authored_by"
_SCOPE_TAG = "scope"
_FREEDOM_TAG = "freedom"
_VIDEO_PATCH_FIELDS: dict[str, tuple[str, ...]] = {
    "clip_planner_agent": ("video_clip_plan_v2",),
    # One performance call authors the spoken ledger and the timestamped
    # direction together; the two value formats are unchanged for the consumer.
    "video_performance_agent": ("video_acting_plan_v2", "video_motion_plan_v2"),
}
_VIDEO_IMAGE_AGENT_NAMES = frozenset(VIDEO_AGENT_NAMES)
_VIDEO_CONTEXT_REL = Path("video_context") / "rendered_frames.json"
_VIDEO_CONTEXT_FORMAT = "morpheus.storyatom_video_context.v1"


class MintLedger:
    """Record which fan-out call first claimed each authored cid."""

    def __init__(self) -> None:
        self._by_cid: dict[str, str] = {}

    def claim(self, cid: str, call: str) -> str | None:
        holder = self._by_cid.get(cid)
        if holder is None:
            self._by_cid[cid] = call
            return None
        return None if holder == call else holder


def _may_supersede(cid: str, subject: str | None) -> bool:
    return bool(subject and isinstance(cid, str) and (cid == subject or canon.is_owned_by(cid, subject)))


@dataclass
class AgentResult:
    cid_writes: list[str]
    raw: dict
    usage: dict
    prefix_hash: str
    has_more: bool
    text: str = ""
    parsed: bool = True
    problems: list[str] = field(default_factory=list)
    edge_writes: int = 0
    patch_writes: list[str] = field(default_factory=list)
    roster: list = field(default_factory=list)
    truncated: bool = False
    # Advisory findings: recorded beside the call, never a reason to refuse a
    # write or to mark the call unreadable.
    notes: list[str] = field(default_factory=list)
    # Refused writes or an invalid completion envelope. These are execution
    # failures, distinct from advisory checks on content that was stored.
    blocking_problems: list[str] = field(default_factory=list)


def _planner_ordered_pictures(
    pictures: list[Any],
    opener: Any | None,
) -> list[Any]:
    """Project canonical pictures through Planner clip/frame order when available."""
    if opener is None:
        return pictures
    opener_fields = dict(opener.fields or {})
    clip_plan = opener_fields.get("video_clip_plan_v2")
    clips = clip_plan.get("clips") if isinstance(clip_plan, dict) else None
    if not isinstance(clips, list):
        return pictures

    by_id = {picture.cid: picture for picture in pictures}
    ordered: list[Any] = []
    seen: set[str] = set()
    indexed_clips = [
        (index, clip) for index, clip in enumerate(clips) if isinstance(clip, dict)
    ]
    indexed_clips.sort(
        key=lambda item: (
            item[1].get("sequence")
            if isinstance(item[1].get("sequence"), int)
            else len(indexed_clips) + item[0],
            item[0],
        )
    )
    for _clip_index, clip in indexed_clips:
        rows = clip.get("frames")
        if not isinstance(rows, list):
            continue
        indexed_rows = [
            (index, row) for index, row in enumerate(rows) if isinstance(row, dict)
        ]
        indexed_rows.sort(
            key=lambda item: (
                item[1].get("order")
                if isinstance(item[1].get("order"), int)
                else len(indexed_rows) + item[0],
                item[0],
            )
        )
        for _row_index, row in indexed_rows:
            frame_id = str(row.get("frame_id") or "").strip()
            if frame_id in by_id and frame_id not in seen:
                ordered.append(by_id[frame_id])
                seen.add(frame_id)

    # Intake validation requires complete ownership. Retaining any canonical
    # remainder here keeps diagnostic context useful if a malformed predecessor
    # was manually injected or the helper is called outside the paid path.
    ordered.extend(picture for picture in pictures if picture.cid not in seen)
    return ordered


def _video_execution_ledger(
    view: Any,
    pictures: list[Any],
    opener: Any | None,
    subject: str,
    agent_name: str,
) -> list[str]:
    """Build the small, closed Video contract placed immediately before output."""
    dialogue_rows = effective_dialogue_rows(view, subject, pictures)

    opener_fields = dict(opener.fields or {}) if opener is not None else {}
    clip_plan = opener_fields.get("video_clip_plan_v2")
    clip_rows = (
        [row for row in clip_plan.get("clips", []) if isinstance(row, dict)]
        if isinstance(clip_plan, dict)
        else []
    )
    clip_rows = [
        row
        for _index, row in sorted(
            enumerate(clip_rows),
            key=lambda item: (
                item[1].get("sequence")
                if isinstance(item[1].get("sequence"), int)
                else len(clip_rows) + item[0],
                item[0],
            ),
        )
    ]
    # Lines carried in from unwrapped events reached effective_dialogue but no
    # picture named them, so Clip Planner speech[] left them out and Acting
    # then honoured that ledger. Place them mechanically before either actor
    # reads the budgets, so ownership and effective_dialogue can agree.
    clip_rows = complete_clip_speech(view, subject, pictures, clip_rows)
    clip_budgets = [
        {
            "clip_id": row.get("clip_id"),
            "sequence": row.get("sequence"),
            "frames": [
                {
                    key: frame.get(key)
                    for key in ("frame_id", "role", "order")
                    if key in frame
                }
                for _index, frame in sorted(
                    (
                        (index, frame)
                        for index, frame in enumerate(row.get("frames", []))
                        if isinstance(frame, dict)
                    ),
                    key=lambda item: (
                        item[1].get("order")
                        if isinstance(item[1].get("order"), int)
                        else len(row.get("frames", [])) + item[0],
                        item[0],
                    ),
                )
            ],
            "primary_duration_s": row.get("primary_duration_s"),
            "extension_budget_s": row.get("extension_budget_s"),
            **(
                {"speech": row.get("speech")}
                if isinstance(row.get("speech"), list)
                else {}
            ),
        }
        for row in clip_rows
    ]

    acting = opener_fields.get("video_acting_plan_v2")
    acting_rows = (
        [row for row in acting.get("dialogue_ownership", []) if isinstance(row, dict)]
        if isinstance(acting, dict)
        else []
    )
    acting_ownership = [
        {
            key: row.get(key)
            for key in (
                "dialogue_id",
                "clip_id",
                "segment",
                "speaker_id",
                "start_s",
                "end_s",
                "reaction_after_s",
                "overlap_with",
            )
            if key in row
        }
        for row in acting_rows
    ]

    lines = [
        "# FINAL VIDEO V2 EXECUTION LEDGER — closed input, immediately before your answer",
        f"agent: {agent_name}",
        f"container_id: {subject}",
        "Use these exact rows for ids, membership, and budgets. The larger registry is "
        "provenance, not an additional execution list.",
        "effective_dialogue:",
        json.dumps(dialogue_rows, ensure_ascii=False, sort_keys=False),
    ]
    if agent_name == "video_performance_agent":
        lines.extend(
            [
                "clip_budgets:",
                json.dumps(clip_budgets, ensure_ascii=False, sort_keys=False),
            ]
        )
    if agent_name == "clip_planner_agent":
        lines.append(
            "Planner invariant: author exactly one clip for each approved frame in "
            "the same order. Size primary_duration_s from 2 through 10 seconds; "
            "prefer 2 seconds for quick visual beats. Place spk_/dlgx_ tags evenly "
            "in speech[] and use extension only for speech/performance overflow."
        )
    elif agent_name == "video_performance_agent":
        lines.append(
            "Performance invariant, spoken ledger: dialogue_ownership ids must equal "
            "effective_dialogue ids exactly once. Spoken end_s may run past the planner "
            "duration. Every effective_dialogue id already sits in exactly one "
            "clip_budgets[].speech[]; a speech row marked carried_from is a line spoken "
            "during that clip although no picture depicts its moment (its event was not "
            "selected for a frame). Own it in that clip, in order, as off-screen or "
            "reaction-covered speech; never omit it."
        )
        lines.append(
            "Performance invariant, direction: emit every listed clip exactly once and "
            "stage its performance around the spoken spans you scheduled, inside the "
            "corresponding local budget. Duration is already on "
            "clip_budgets[].primary_duration_s; fill that clock from 0.00. Do not "
            "lengthen it."
        )
    return lines


def _video_graph_context(
    store: Store,
    subject: str | None,
    scope: str | None,
    user_text: str,
    agent_name: str,
) -> str:
    """Append the complete canonical picture/package working set for Video v2."""
    if not subject:
        return user_text
    try:
        ensure_video_plan_mailbox(store, subject, scope)
        view, pictures, opener = canonical_video_context(store, subject, scope)
    except Exception as exc:
        return user_text + (
            "\n\n# VIDEO V2 CONTAINER CONTEXT\n"
            f"Could not resolve container pictures: {type(exc).__name__}: {exc}"
        )
    if agent_name == "video_performance_agent":
        pictures = _planner_ordered_pictures(pictures, opener)
    lines = [
        "# VIDEO V2 CONTAINER CONTEXT — complete, "
        + (
            "clip-planner ordered"
            if agent_name == "video_performance_agent"
            else "delivery ordered"
        ),
        f"Container: `{subject}`. These are the approved pictures and package leaves "
        "the layered video agents share. Later layers also see prior v2 plan fields "
        "on the canonical opening video leaf.",
        "",
        "## EXACT FRAME CLOSURE LEDGER — copy, do not reinterpret",
        "These rows expose the edges packaging will gather mechanically after "
        "you choose frame ownership. Do not duplicate event_ids or movement_ids "
        "in the authored clip plan.",
    ]
    closure_rows: list[str] = []
    for picture in pictures:
        fields = dict(picture.fields or {})
        movement_ids: list[str] = []

        def collect_movement_ids(value: Any) -> None:
            if isinstance(value, str):
                for _start, _end, cid in canon.find_cids(value):
                    if cid.startswith("mov_") and cid not in movement_ids:
                        movement_ids.append(cid)
            elif isinstance(value, dict):
                for child in value.values():
                    collect_movement_ids(child)
            elif isinstance(value, (list, tuple)):
                for child in value:
                    collect_movement_ids(child)

        collect_movement_ids(
            [
                fields.get("motion_phase"),
                fields.get("movement"),
                fields.get("movements"),
            ]
        )
        closure_rows.append(
            json.dumps(
                {
                    "frame_id": picture.cid,
                    "delivery_order": fields.get("delivery_order"),
                    "event_ids": [fields["evt_id"]] if isinstance(fields.get("evt_id"), str) and fields["evt_id"].strip() else [],
                    "movement_ids": movement_ids,
                },
                ensure_ascii=False,
                sort_keys=False,
            )
        )
    lines.extend(closure_rows)
    for order, picture in enumerate(pictures, start=1):
        lines.extend(
            [
                "",
                f"## PICTURE {order}: {picture.cid}",
                json.dumps(
                    dict(picture.fields or {}),
                    ensure_ascii=False,
                    sort_keys=False,
                    default=str,
                ),
            ]
        )
        for prefix in ("image_", "video_", "sound_"):
            leaf = view.node(f"{prefix}{picture.cid}")
            if leaf is None:
                continue
            fields = dict(leaf.fields or {})
            if prefix == "video_":
                for stale in ("video_prompt", "video_extension_prompts", "video_prompt_plan", "prompt"):
                    fields.pop(stale, None)
            lines.extend(
                [
                    f"### {leaf.cid}",
                    json.dumps(fields, ensure_ascii=False, sort_keys=False, default=str),
                ]
            )
    if not pictures:
        lines.append(
            "No approved frame/panel resolves under this container. "
            "Author no v2 plan and report the absence."
        )
    elif closure_rows:
        lines.extend(
            [
                "",
                "# FINAL EXACT OUTPUT LEDGER — immediately before your answer",
                "These are observability rows that package code gathers from exact owned "
                "frames. Do not emit event_ids or movement_ids. Every frames[].order "
                "restarts at 1. Every clip owns its opening frame and may also own the "
                "next frame as terminal_anchor when that frame continues the same "
                "picture (position.reuse) and the same continuous exchange; "
                "primary_duration_s is an integer from 2 through 10.",
                *closure_rows,
            ]
        )
    if pictures and subject:
        lines.extend(
            [
                "",
                *_video_execution_ledger(view, pictures, opener, subject, agent_name),
            ]
        )
    return user_text + "\n\n" + "\n".join(lines)


def _anchor_roles(opener: Any | None) -> dict[str, str]:
    """Read Planner-authored picture roles from the canonical opener, if present."""
    if opener is None:
        return {}
    fields = dict(opener.fields or {})
    plan = fields.get("video_clip_plan_v2")
    if not isinstance(plan, dict):
        return {}
    clips = plan.get("clips")
    if not isinstance(clips, list):
        return {}
    roles: dict[str, str] = {}
    for clip in clips:
        if not isinstance(clip, dict):
            continue
        rows = clip.get("frames")
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            frame_id = str(row.get("frame_id") or "").strip()
            role = str(row.get("role") or "").strip()
            if frame_id and role:
                roles[frame_id] = role
    return roles


def _trusted_project_root(store: Store) -> Path:
    """Derive the owning Morpheus project root from the Story Atom sandbox."""
    sandbox = Path(store.path).parent.resolve()
    if sandbox.parent.name == "story_atom":
        return sandbox.parent.parent.resolve()
    # Standalone Story Atom/tests have no Morpheus project shell; only sibling
    # files next to the store are eligible in that shape.
    return sandbox


def _scene_grid_attachment(
    payload: dict[str, Any],
    subject: str | None,
    allowed_root: Path,
) -> tuple[list[str], list[tuple[Path, str]]]:
    """Return the numbered scene grid for this container when Morpheus published one."""
    raw_grids = payload.get("grids")
    grids = [row for row in raw_grids if isinstance(row, dict)] if isinstance(raw_grids, list) else []
    wanted = str(subject or "").strip()
    chosen = None
    for row in grids:
        if str(row.get("container_id") or "").strip() == wanted:
            chosen = row
            break
    if chosen is None:
        return [], []
    raw_path = str(chosen.get("artifact_path") or "").strip()
    if not raw_path:
        return [], []
    candidate = Path(raw_path)
    artifact = (
        candidate.resolve()
        if candidate.is_absolute()
        else (Path(allowed_root) / candidate).resolve()
    )
    inside_project = artifact != allowed_root and allowed_root in artifact.parents
    if not inside_project or not artifact.is_file():
        return [], []
    mime = str(chosen.get("mime") or "image/jpeg")
    cells = chosen.get("cells") if isinstance(chosen.get("cells"), list) else []
    lines = [
        "# STORYBOARD PDF PAGE — read-only Morpheus realization context",
        "This attached numbered page is the rasterized visual page from the "
        "deterministic project storyboard PDF. Cells are numbered in delivery "
        "order. Those numbers are control points, not on-screen text. Graph truth "
        "wins on conflict.",
    ]
    storyboard = payload.get("storyboard_pdf")
    if isinstance(storyboard, dict):
        count = storyboard.get("frame_count")
        lines.append(
            f"The complete deterministic storyboard PDF contains {count} rendered "
            "frames; this call receives the owning container page as pixels."
        )
    for cell in cells:
        if not isinstance(cell, dict):
            continue
        number = cell.get("n")
        frame_id = str(cell.get("frame_id") or "").strip()
        if number is None or not frame_id:
            continue
        lines.append(f"- cell {number}: frame `{frame_id}`")
    return lines, [(artifact, mime)]


def _rendered_video_context(
    store: Store,
    subject: str | None,
    scope: str | None,
    user_text: str,
    *,
    prefer_scene_grid: bool = False,
) -> tuple[str, list[tuple[Path, str]]]:
    """Attach only current project-local Morpheus renders for canonical pictures."""
    try:
        _view, pictures, opener = canonical_video_context(store, subject, scope)
    except Exception as exc:
        return user_text + (
            f"\n\n# RENDERED VIDEO ANCHORS\nCanonical picture lookup failed: "
            f"{type(exc).__name__}: {exc}. Use graph metadata only."
        ), []
    pictures = _planner_ordered_pictures(pictures, opener)

    manifest_path = Path(store.path).parent / _VIDEO_CONTEXT_REL
    if not manifest_path.is_file():
        return user_text + (
            "\n\n# RENDERED VIDEO ANCHORS\nNo Morpheus rendered-frame manifest is present. "
            "Use graph/frame metadata only; do not infer unseen pixels."
        ), []
    try:
        payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        return user_text + (
            f"\n\n# RENDERED VIDEO ANCHORS\nManifest unreadable: {type(exc).__name__}. "
            "Use graph/frame metadata only."
        ), []
    if not isinstance(payload, dict) or str(payload.get("format") or "") != _VIDEO_CONTEXT_FORMAT:
        return user_text + (
            "\n\n# RENDERED VIDEO ANCHORS\nManifest format is not the Morpheus "
            "Video v2 context contract; use graph metadata only."
        ), []

    manifest_scope = str(payload.get("scope") or "").strip()
    expected_scope = str(scope or "").strip()
    if manifest_scope != expected_scope:
        return user_text + (
            f"\n\n# RENDERED VIDEO ANCHORS\nManifest scope {manifest_scope!r} does not match "
            f"this call's scope {expected_scope!r}; no pixels attached."
        ), []

    raw_rows = payload.get("frames")
    rows = [row for row in raw_rows if isinstance(row, dict)] if isinstance(raw_rows, list) else []
    by_frame: dict[str, dict[str, Any]] = {}
    for row in rows:
        frame_id = str(row.get("frame_id") or "").strip()
        if frame_id and frame_id not in by_frame:
            by_frame[frame_id] = row

    allowed_root = _trusted_project_root(store)
    roles = _anchor_roles(opener)
    if prefer_scene_grid:
        grid_lines, grid_parts = _scene_grid_attachment(payload, subject, allowed_root)
        if grid_parts:
            annotated = []
            for line in grid_lines:
                prefix = "- cell "
                if line.startswith(prefix) and "frame `" in line:
                    frame_id = line.split("frame `", 1)[1].split("`", 1)[0]
                    role = roles.get(frame_id)
                    if role:
                        line = f"{line} role `{role}`"
                annotated.append(line)
            return user_text + "\n\n" + "\n".join(annotated), grid_parts

    parts: list[tuple[Path, str]] = []
    lines = [
        "# RENDERED VIDEO ANCHORS — read-only Morpheus realization context",
        "Attachment identity/order below follows Planner clip sequence and clip-local "
        "frame order when a clip plan exists; otherwise it follows Story Atom's "
        "canonical picture list. "
        "The Morpheus manifest supplies only the current file for that exact id. "
        "Graph truth wins on conflict.",
    ]
    for order, picture in enumerate(pictures, start=1):
        frame_id = picture.cid
        role = roles.get(frame_id) or "approved_anchor"
        row = by_frame.get(frame_id)
        if row is None:
            lines.append(
                f"- order {order}: `{frame_id}` role `{role}` — no manifest row; use graph metadata"
            )
            continue
        manifest_container = str(row.get("container_id") or "").strip()
        if subject and manifest_container and manifest_container != subject:
            lines.append(
                f"- order {order}: `{frame_id}` role `{role}` — manifest names container "
                f"`{manifest_container}` instead of `{subject}`; pixel withheld"
            )
            continue
        mime = str(row.get("mime") or "image/png")
        raw_path = str(row.get("artifact_path") or "").strip()
        if not raw_path:
            lines.append(
                f"- order {order}: `{frame_id}` role `{role}` — current render unavailable; "
                "use graph metadata"
            )
            continue
        candidate = Path(raw_path)
        artifact = (
            candidate.resolve()
            if candidate.is_absolute()
            else (Path(store.path).parent / candidate).resolve()
        )
        inside_project = artifact != allowed_root and allowed_root in artifact.parents
        if not inside_project or not artifact.is_file():
            lines.append(
                f"- order {order}: `{frame_id}` role `{role}` — render path is unavailable "
                "or outside this project; pixel withheld"
            )
            continue
        parts.append((artifact, mime))
        lines.append(
            f"- attachment {len(parts)}: order {order}, frame `{frame_id}`, "
            f"role `{role}`, mime `{mime}`"
        )

    canonical_ids = {picture.cid for picture in pictures}
    extras = sorted(frame_id for frame_id in by_frame if frame_id not in canonical_ids)
    if extras:
        lines.append("Manifest rows outside this canonical container were ignored: " + ", ".join(extras))
    if not parts:
        lines.append("No matching current rendered image file is available; this is a graph-only video call.")
    return user_text + "\n\n" + "\n".join(lines), parts


from storyatom.llm.submissions import journaled


@journaled
async def call_agent(
    *,
    spec: AgentSpec,
    payload: Payload,
    client: Any,
    store: Store,
    run: str,
    scope: str | None = None,
    freedom: str | None = None,
    temperature: float = TEMPERATURE,
    max_tokens: int | None = None,
    retry: RetryPolicy = DEFAULT_RETRY,
    ledger: MintLedger | None = None,
    call: str = "",
    subject: str | None = None,
    client_pool: Any = None,
    authoring_sequence: int | None = None,
) -> AgentResult:
    """Send one call and persist only structurally valid authored writes."""
    temperature = _sampling_temperature(temperature)
    user_text = payload.user
    images = payload.images or None
    repair_diagnostic = ""
    if spec.name == "chrono_agent":
        from storyatom.store.query import registry
        from storyatom.waves.chrono_contract import previous_chrono_response, replacement_diagnostic
        # This diagnostic cannot reset the dependency-based retry budget or
        # invalidate accepted work. Preserve it separately with the paid input.
        repair_diagnostic = replacement_diagnostic(
            previous_chrono_response(store, scope), len(registry(store, "spk_", scope=scope))
        )
        user_text += repair_diagnostic
    elif spec.name == "viewer_agent":
        from storyatom.waves.viewer_contract import replacement_diagnostic
        repair_diagnostic = replacement_diagnostic(store, authoring_sequence)
        user_text += repair_diagnostic
    if spec.name in VIDEO_AGENT_NAMES:
        user_text = _video_graph_context(
            store, subject, scope, user_text, spec.name
        )
        # Generic intake/source pixels never leak into late Video. Every Video
        # layer receives the same deterministic storyboard realization page so
        # planning, acting, and motion share visual grounding.
        images = None
        if spec.name in _VIDEO_IMAGE_AGENT_NAMES:
            user_text, video_images = _rendered_video_context(
                store,
                subject,
                scope,
                user_text,
                prefer_scene_grid=True,
            )
            images = video_images or None

    if spec.name in GLOBAL_SEMANTIC_AGENTS:
        # A semantic attempt is exactly one provider submission. Any replacement
        # must return through the durable recovery budget, never a hidden lane.
        result = await chat_json_with_retry(
            client, payload.system, user_text, temperature=temperature,
            max_tokens=max_tokens, images=images,
            reasoning_effort=spec.reasoning_effort,
            retry=replace(retry, attempts=1),
        )
    elif spec.model == "openai-sol" and callable(
        getattr(client_pool, "explicit_client", None)
    ):
        # The Sol tier is one long reasoning answer per call, like Chrono:
        # one continuous bounded attempt, then a recorded Grok lane. Running
        # it through the plain tier client used to cut three attempts at
        # 180 s each and end the outline job on a bare TimeoutError.
        result = await chat_json_sol_tier(
            client_pool,
            payload.system,
            user_text,
            reasoning_effort=spec.reasoning_effort,
            temperature=temperature,
            max_tokens=max_tokens,
            images=images,
            retry=retry,
            lane=spec.name,
        )
    else:
        result = await chat_json_with_retry(
            client,
            payload.system,
            user_text,
            temperature=temperature,
            max_tokens=max_tokens,
            images=images,
            reasoning_effort=spec.reasoning_effort,
            retry=retry,
        )
    raw = dict(result.usage_raw or {})
    usage = {
        "agent": spec.name,
        "wave": spec.wave,
        "tier": spec.model,
        "model": result.model,
        "provider": result.provider,
        "finish_reason": result.finish_reason,
        "input_tokens": result.input_tokens,
        "output_tokens": result.output_tokens,
        "prefix_hash": payload.prefix_hash,
        "raw": raw,
    }
    if repair_diagnostic:
        import hashlib
        usage["repair_diagnostic"] = repair_diagnostic
        usage["effective_user_sha256"] = hashlib.sha256(user_text.encode("utf-8")).hexdigest()
    if raw.get("fallback_from"):
        usage["fallback"] = True
        usage["fallback_from"] = raw.get("fallback_from")
        usage["fallback_reason"] = raw.get("fallback_reason")
        usage["fallback_model"] = raw.get("fallback_model")
        usage["fallback_effort"] = raw.get("fallback_effort")
    if spec.name in VIDEO_AGENT_NAMES:
        # Persist the actual post-augmentation provider input, not the shorter
        # Payload that existed before canonical Video context was appended.
        usage["effective_user_text"] = user_text
        usage["effective_images"] = [
            {"path": str(path), "mime": mime} for path, mime in (images or [])
        ]

    if authoring_sequence is not None:
        store.record_authoring_delivery(authoring_sequence, response_text=result.content, usage=usage)
    truncated = result.finish_reason == TRUNCATED_FINISH_REASON
    problems: list[str] = []
    notes: list[str] = []
    try:
        raw = json.loads(result.content)
    except json.JSONDecodeError as exc:
        problems.append(
            f"{spec.name}: "
            + (
                "provider stopped at the output token ceiling; text recorded verbatim and nothing salvaged"
                if truncated
                else f"response is not JSON ({exc}); text recorded verbatim and nothing written"
            )
        )
        return AgentResult(
            [], {}, usage, payload.prefix_hash, truncated, result.content,
            False, problems, truncated=truncated, blocking_problems=list(problems),
        )
    if not isinstance(raw, dict):
        problems.append(f"{spec.name}: top-level JSON must be an object; nothing was written")
        return AgentResult(
            [], {}, usage, payload.prefix_hash, truncated, result.content,
            False, problems, truncated=truncated, blocking_problems=list(problems),
        )
    if truncated:
        delivery = (
            f"{spec.name}: DELIVERY_INCOMPLETE: finish_reason=length; "
            "canonical writes refused"
        )
        return AgentResult(
            [], raw, usage, payload.prefix_hash, True, result.content,
            True, [delivery], truncated=True, blocking_problems=[delivery],
        )

    blocking_problems: list[str] = []
    if HAS_MORE_KEY in raw:
        _has_more(spec, raw, blocking_problems)
        return AgentResult(
            [], raw, usage, payload.prefix_hash, True, result.content,
            True, blocking_problems, blocking_problems=list(blocking_problems),
        )
    if spec.name == "chrono_agent" and raw.get(EDGES_KEY) not in (None, []):
        blocking_problems.append("chrono_agent: relationship edges are derived by the runtime; envelope edges must be empty")
        return AgentResult([], raw, usage, payload.prefix_hash, False, result.content,
            True, blocking_problems, blocking_problems=list(blocking_problems))
    if spec.name == 'viewer_agent' and raw.get(EDGES_KEY) not in (None, []):
        blocking_problems.append('viewer_agent: disclosure evidence belongs in the compact text; envelope edges must be empty')
        return AgentResult([], raw, usage, payload.prefix_hash, False, result.content,
            True, blocking_problems, blocking_problems=list(blocking_problems))
    if spec.name == "presence_agent" and raw.get("missing_upstream"):
        blocking_problems.append(
            "presence_agent: missing_upstream; declared source bodies require upstream repair"
        )
        return AgentResult(
            [], raw, usage, payload.prefix_hash, False, result.content,
            True, blocking_problems, blocking_problems=list(blocking_problems),
        )
    roster = _read_roster(spec, raw, problems=blocking_problems)
    cid_writes: list[str] = []
    patch_writes: list[str] = []
    edge_writes = 0
    if spec.emits == PATCHES:
        patch_writes.extend(
            _write_patches(
                spec,
                raw,
                store=store,
                run=run,
                scope=scope,
                problems=blocking_problems,
                subject=subject,
                notes=notes,
            )
        )
    else:
        cid_writes, edge_writes = _write_nodes(
            spec,
            raw,
            store=store,
            run=run,
            scope=scope,
            freedom=freedom,
            problems=blocking_problems,
            advisories=problems,
            nodes_optional=roster is not None,
            ledger=ledger,
            call=call or spec.name,
            subject=subject,
            expected_source_grid_digest=getattr(payload, "source_grid_digest", ""),
            source_anchor_contract=getattr(payload, "source_anchor_contract", ""),
        )
    edge_writes += _write_edges(
        spec,
        raw.get(EDGES_KEY),
        store=store,
        run=run,
        owner=None,
        problems=blocking_problems,
    )
    if spec.emits != PATCHES:
        # Speech ownership is structural completeness, not a creative verifier.
        # Preserve the paid answer and its nodes, but never publish an accepted
        # chronology that silently loses, duplicates, or combines speech units.
        if spec.name == "chrono_agent":
            from storyatom.package.speech_emit import chrono_speech_problems
            counts: dict[str, int] = {}
            speech_problems = chrono_speech_problems(raw, store, scope=scope, counts=counts)
            usage["chrono_speech_ownership"] = counts
            # A repaired answer can be valid while retained current nodes from
            # an earlier attempt still double-claim speech. Check the effective
            # graph too; never silently delete or reassign those authored nodes.
            from storyatom.store.query import registry
            current = {"nodes": [{**node.fields, "cid": node.cid}
                                  for node in registry(store, "chr_", scope=scope)]}
            persisted_counts: dict[str, int] = {}
            persisted = chrono_speech_problems(current, store, scope=scope, counts=persisted_counts)
            usage["chrono_persisted_speech_ownership"] = persisted_counts
            speech_problems = list(dict.fromkeys(speech_problems + persisted))
            blocking_problems.extend(speech_problems)
        else:
            problems.extend(speech_emit_problems(spec.name, raw, store=store, scope=scope, call=call))
    has_more = _has_more(spec, raw, blocking_problems, truncated=truncated)
    problems = blocking_problems + problems
    return AgentResult(
        cid_writes,
        raw,
        usage,
        payload.prefix_hash,
        has_more,
        result.content,
        not problems if spec.name in VIDEO_AGENT_NAMES else True,
        problems,
        edge_writes,
        patch_writes,
        list(roster or []),
        truncated,
        notes,
        blocking_problems,
    )


def _write_nodes(
    spec: AgentSpec,
    raw: dict,
    *,
    store: Store,
    run: str,
    scope: str | None,
    freedom: str | None,
    problems: list[str],
    advisories: list[str],
    nodes_optional: bool = False,
    ledger: MintLedger | None = None,
    call: str = "",
    subject: str | None = None,
    expected_source_grid_digest: str = "",
    source_anchor_contract: str = "",
) -> tuple[list[str], int]:
    nodes = raw.get(NODES_KEY)
    if nodes is None:
        if nodes_optional:
            return [], 0
        problems.append(f"{spec.name}: response has no `{NODES_KEY}` key")
        return [], 0
    if not isinstance(nodes, list):
        problems.append(f"{spec.name}: `{NODES_KEY}` is not a list")
        return [], 0

    written: list[str] = []
    seen: set[str] = set()
    edges = 0
    if spec.name == "viewer_agent":
        from storyatom.graph.chrono import ordered_chrono_events
        from storyatom.waves.spec import viewer_assigned_cids

        events = [node.cid for node in ordered_chrono_events(store, scope=scope)]
        assigned = viewer_assigned_cids(events, subject)
        if 'format' in raw or 'text' in raw:
            from storyatom.agents.viewer_delta import decode
            try:
                nodes = decode(raw, assigned)
            except (ValueError, TypeError) as exc:
                problems.append(f'viewer_agent: {exc}')
                return [], 0
        prior_holds: list[str] = []
        if assigned and assigned[0] in events:
            start_index = events.index(assigned[0])
            if start_index > 0:
                prior_cid = events[start_index - 1]
                prior = store.node("vw_" + prior_cid.removeprefix("chr_"), scope=scope)
                holds = (getattr(prior, "fields", None) or {}).get("holds")
                if isinstance(holds, list) and all(isinstance(item, str) for item in holds):
                    prior_holds = list(holds)
        faults = _viewer_emit_problems(
            nodes, set(assigned), retrace=False, prior_holds=prior_holds,
            first_event=assigned[0] if assigned else None,
        )
        if faults:
            problems.extend(f"viewer_agent: {fault}" for fault in faults)
            return [], 0
    wrap_problems = _required_wrap_problems(spec, nodes)
    dialogue_cursor: tuple[int, int] | None = None
    for index, item in enumerate(nodes):
        if not isinstance(item, dict):
            problems.append(f"{spec.name}: nodes[{index}] is not an object")
            continue
        item = dict(item)
        cid = item.get(CID_KEY)
        if spec.name == "chrono_agent" and isinstance(cid, str) and cid.startswith("chr_"):
            forbidden = set(item) & {"grain", "sweep_close", "edges"}
            if forbidden:
                problems.append(f"chrono_agent: {cid} emits runtime-owned fields {sorted(forbidden)}; node refused")
                continue
            participants = item.get("participants", [])
            dialogue = item.get("dialogue", [])
            if not isinstance(participants, list) or any(not isinstance(x, str) for x in participants):
                problems.append(f"chrono_agent: {cid} participants must be an id list; node refused")
                continue
            if not isinstance(dialogue, list) or any(not isinstance(x, str) for x in dialogue):
                problems.append(f"chrono_agent: {cid} dialogue must be an id list; node refused")
                continue
            item["edges"] = [
                {"to": ref, "type": "delivers"} for ref in dialogue
            ] + [
                {"to": ref, "type": "participates_in"}
                for ref in participants if not ref.startswith("mode_")
            ]
        if not isinstance(cid, str) or not cid.strip():
            problems.append(f"{spec.name}: nodes[{index}] has no usable cid")
            continue
        if cid in seen:
            problems.append(f"{spec.name}: duplicate node {cid} in one response; later write refused")
            continue
        seen.add(cid)
        if spec.name == "choreography_agent" and source_anchor_contract:
            from storyatom.intake.source_anchor import FORMAT
            if source_anchor_contract != FORMAT:
                problems.append(f"{spec.name}: {cid} — SOURCE_ANCHOR_CONTRACT: unsupported request contract; node refused")
                continue
            attested = item.get("attested")
            if not isinstance(attested, str) or attested not in {"stated", "implied", "required", "authored"}:
                problems.append(f"{spec.name}: {cid} — SOURCE_ANCHOR_INVALID: valid choreography attestation required; node refused")
                continue
            if "source_anchor_receipt" in item or "extent" in item:
                problems.append(f"{spec.name}: {cid} — SOURCE_ANCHOR_CONFLICT: runtime source coordinates cannot be authored; node refused")
                continue
            if attested in {"stated", "implied"} and "source_quote" not in item:
                problems.append(f"{spec.name}: {cid} — SOURCE_ANCHOR_REQUIRED: source-backed journey requires its verbatim source quote; node refused")
                continue
        if "source_quote" in item:
            try:
                from storyatom.intake.source_anchor import resolve_source_quote, resolve_source_quote_in_order
                if spec.name not in {"choreography_agent", "dialogue_agent"}:
                    raise ValueError("SOURCE_ANCHOR_OWNER: source quote requires a source-backed choreography or dialogue owner")
                if spec.name == "choreography_agent" and item.get("attested") not in {"stated", "implied"}:
                    raise ValueError("SOURCE_ANCHOR_OWNER: source quote requires a source-backed choreography owner")
                sandbox = Path(store.path).parent
                paths = [path for path in (sandbox / "source/grid.json", sandbox / "source/source_grid.json") if path.is_file()]
                if len(paths) != 1:
                    raise ValueError("SOURCE_ANCHOR_GRID_INVALID: one original source grid is required")
                grid_data = json.loads(paths[0].read_text(encoding="utf-8"))
                if spec.name == "dialogue_agent":
                    # `dlg_` records are minted in source order, so a repeated
                    # short line ("Yes.") resolves to its next occurrence after
                    # the previous record's anchor instead of being refused.
                    item, dialogue_cursor = resolve_source_quote_in_order(
                        item, grid_data, expected_grid_digest=expected_source_grid_digest,
                        after=dialogue_cursor,
                    )
                else:
                    item = resolve_source_quote(item, grid_data,
                                                expected_grid_digest=expected_source_grid_digest)
            except (ValueError, KeyError, TypeError, OSError) as exc:
                problems.append(f"{spec.name}: {cid} — {exc}; node refused")
                continue
        source_problem = _dialogue_source_problem(spec, item, store=store)
        if source_problem:
            problems.append(f"{spec.name}: {cid} — {source_problem}; node refused")
            continue
        identity_problems = _body_reference_problems(spec, item, store=store, scope=scope)
        if identity_problems:
            problems.extend(
                f"{spec.name}: {cid} — {problem}; node refused"
                for problem in identity_problems
            )
            continue
        if spec.name == "page_agent":
            from storyatom.package.contracts import TILINGS

            tiling = item.get("tiling")
            if not isinstance(tiling, str) or tiling not in TILINGS:
                problems.append(
                    f"page_agent: {cid} — PAGE_TILING_UNKNOWN: tiling must be one of "
                    f"{', '.join(TILINGS)}; node refused"
                )
                continue
            budget = item.get("panel_budget")
            if type(budget) is not int or budget != TILINGS[tiling]:
                problems.append(
                    f"page_agent: {cid} — PAGE_BUDGET_INVALID: {tiling} requires "
                    f"panel_budget={TILINGS[tiling]}; node refused"
                )
                continue
            number = item.get("number")
            side = item.get("recto_verso")
            spread = item.get("spread")
            if type(number) is not int or number <= 0 or side not in {"recto", "verso"} or type(spread) is not bool:
                problems.append(
                    f"page_agent: {cid} — PAGE_LAYOUT_INVALID: number, recto_verso, "
                    "and spread must match the page output contract; node refused"
                )
                continue
        edge_problem = _required_node_edge_problem(spec, item)
        if edge_problem:
            problems.append(f"{spec.name}: {cid} — {edge_problem}; node refused")
            continue
        wrap_problem = wrap_problems.get(cid)
        if wrap_problem:
            problems.append(f"{spec.name}: {cid} — {wrap_problem}; node refused")
            continue
        holder = None if ledger is None else ledger.claim(cid, call)
        if holder is not None and _may_supersede(cid, subject):
            holder = None
        if holder is not None:
            problems.append(
                f"{spec.name}: {cid} already written by {holder}; refused rather than renamed or merged"
            )
            continue
        if spec.name == "states_agent" and str(item.get("kind") or "").strip().lower() == "wardrobe":
            from storyatom.wardrobe_contract import uncovered_body_slots

            uncovered = uncovered_body_slots(item.get("wardrobe"))
            if uncovered:
                problems.append(
                    f"states_agent: {cid} — wardrobe {', '.join(uncovered)} explicitly leaves the "
                    "body uncovered; author source-supported clothing or mark the "
                    "explicit exposure for a non-provider-ready handoff; node refused"
                )
                continue
        body = item.get(BODY_KEY)
        store.write_node(
            cid=cid,
            type=_type_of(cid),
            wave=spec.wave,
            authored_by=spec.name,
            run=run,
            fields=item,
            body=body if isinstance(body, str) else "",
            scope=scope,
            tags=_tags(spec, item, scope, freedom),
        )
        written.append(cid)
        for problem in canon.validate(cid):
            advisories.append(f"{spec.name}: {cid} — {problem}")
        for problem in _wardrobe_state_problems(cid, item):
            advisories.append(f"{spec.name}: {cid} — {problem}")
        edges += _write_edges(
            spec,
            item.get(EDGES_KEY),
            store=store,
            run=run,
            owner=cid,
            problems=problems,
        )
    return written, edges


def _viewer_emit_problems(
    nodes: list,
    event_ids: set[str],
    *,
    retrace: bool = False,
    prior_holds: list[str] | None = None,
    first_event: str | None = None,
) -> list[str]:
    """Refuse incomplete or malformed traces, without inventing authored content.

    Ordinary story-order calls cover every assigned chrono event exactly once,
    mint matching ``vw_`` ordinals, and must not carry ``retrace_of``. The
    runner assigns a contiguous event interval per call; coverage is that
    interval, not the whole chronology. A separately invoked post-cut mode
    covers an explicit reordered event list, mints new ``vw_`` ids, and
    requires ``retrace_of`` on every entry.
    """
    problems: list[str] = []
    covered: list[str] = []
    seen_cids: list[str] = []
    deliveries = {"reveal", "confirmation", "escalation", "relief", "restatement", "misdirection"}
    for index, item in enumerate(nodes):
        label = f"nodes[{index}]"
        if not isinstance(item, dict):
            problems.append(f"{label} must be an object")
            continue
        cid = item.get("cid")
        if isinstance(cid, str) and cid.strip():
            seen_cids.append(cid)
        event = item.get("chr_id")
        usable_event = isinstance(event, str) and event in event_ids
        if not usable_event:
            problems.append(f"{label}.chr_id must reference an assigned chrono event")
        if retrace:
            origin = item.get("retrace_of")
            if not isinstance(origin, str) or not origin.startswith("vw_"):
                problems.append(f"{label}.retrace_of must name the story-order vw_ being re-read")
            if usable_event:
                covered.append(event)
                expected = "vw_" + event.removeprefix("chr_")
                if cid == expected:
                    problems.append(f"{label}.cid must mint a new vw_ ordinal, not reuse the story-order id")
        else:
            if "retrace_of" in item:
                problems.append(
                    f"{label}: post-cut retraces are not part of the ordinary story-order call"
                )
            elif usable_event:
                covered.append(event)
                if cid != "vw_" + event.removeprefix("chr_"):
                    problems.append(f"{label}.cid must match its chr_id ordinal")
        for key in ("holds", "withheld", "asymmetry"):
            value = item.get(key)
            if not isinstance(value, list) or any(not isinstance(entry, str) for entry in value):
                problems.append(f"{label}.{key} must be an array of strings")
        disclosed = item.get("disclosed")
        if not isinstance(disclosed, list) or any(
            not isinstance(entry, dict) or not isinstance(entry.get("what"), str)
            or entry.get("how") not in ("shown", "stated", "implied")
            for entry in disclosed
        ):
            problems.append(f"{label}.disclosed must contain what/how disclosure objects")
        if not isinstance(item.get("tension"), str):
            problems.append(f"{label}.tension must be prose")
        if not isinstance(item.get("delivery"), str) or item["delivery"] not in deliveries:
            problems.append(f"{label}.delivery is not an allowed value")
    inherited = list(prior_holds or [])
    if inherited and first_event and not retrace:
        opening = next(
            (
                item for item in nodes
                if isinstance(item, dict) and item.get("chr_id") == first_event
            ),
            None,
        )
        holds = opening.get("holds") if isinstance(opening, dict) else None
        if not isinstance(holds, list) or not set(inherited) <= {
            item for item in holds if isinstance(item, str)
        }:
            problems.append("first holds[] must inherit prior_holds from the preceding vw_")
    missing = sorted(event_ids - set(covered))
    if missing:
        problems.append("trace omits assigned events: " + ", ".join(missing))
    if len(covered) != len(set(covered)):
        problems.append("trace covers an event more than once")
    if len(seen_cids) != len(set(seen_cids)):
        problems.append("trace repeats a vw_ id")
    if len(nodes) != len(event_ids) and not problems:
        problems.append(
            f"trace count {len(nodes)} does not match assigned event count {len(event_ids)}"
        )
    return problems


def _dialogue_source_problem(spec: AgentSpec, item: dict[str, Any], *, store: Store) -> str:
    """Validate source coordinates before they become a committed graph claim."""
    performable = spec.name == "dialogue_agent" and item.get("mode") in {"quoted", "thought", "written", "sung"}
    if item.get("extent") is None:
        return "performable dialogue requires its exact source extent" if performable else ""
    from types import SimpleNamespace
    from storyatom.contracts.production_authoring import _check_source

    sandbox = Path(store.path).parent
    paths = [path for path in (sandbox / "source/grid.json", sandbox / "source/source_grid.json") if path.is_file()]
    if len(paths) != 1:
        return "one original source grid is required to validate source coordinates"
    try:
        grid = json.loads(paths[0].read_text(encoding="utf-8"))
        text = "\n".join(row["text"] for row in grid["rows"])
        _check_source([SimpleNamespace(cid=item["cid"], fields=item)], text, grid)
        if spec.name == "dialogue_agent" and isinstance(item.get("line"), str):
            from storyatom.intake.grid import Grid
            from storyatom.intake.span import Span, parse_spans
            extent = item["extent"]
            spans = ([Span(extent[0], None, extent[1], None)]
                     if isinstance(extent, list) and len(extent) == 2 and all(type(v) is int for v in extent)
                     else [span for value in extent for span in parse_spans(value)] if isinstance(extent, list)
                     else parse_spans(extent))
            source = " ".join(Grid.from_dict(grid).text_at(span) for span in spans)
            # Attribution may interrupt a quote. Preserve lexical order across
            # those interruptions; never manufacture words absent from the span.
            # Case is not a word: a reported line may capitalise its first word
            # after dropping "He says", which invents nothing.
            source_words = re.findall(r"\w+|[,.;:!?]", source.casefold())
            position = 0
            for word in re.findall(r"\w+|[,.;:!?]", item["line"].casefold()):
                try:
                    position = source_words.index(word, position) + 1
                except ValueError:
                    return f"SOURCE_DIALOGUE_MISMATCH at /nodes/{item['cid']}/line: extracted words are absent or reordered in the cited source"
    except Exception as ext:
        return f"{ext}; copy the original words from the cited span; do not invent or clamp coordinates"
    return ""


def _body_reference_problems(
    spec: AgentSpec, item: dict[str, Any], *, store: Store, scope: str | None,
) -> list[str]:
    """Validate authored identity slots at their owner, without guessing aliases.

    Raw paid responses remain in the call journal. Invalid pointers must not
    become canonical speech tags or faction members consumed by later waves.
    """
    refs: list[tuple[str, Any]] = []
    prefixes = ("cast_", "xtr_", "crd_")
    if spec.name == "dialogue_agent":
        if "speaker" in item:
            refs.append(("speaker", item["speaker"]))
        addressees = item.get("addressee", [])
        if not isinstance(addressees, list):
            return ["addressee must be an array of canonical body IDs"]
        refs.extend((f"addressee[{index}]", value) for index, value in enumerate(addressees))
    elif spec.name == "faction_agent":
        members = item.get("members", [])
        if not isinstance(members, list):
            return ["members must be an array of canonical body references"]
        refs.extend((f"members[{index}].id", value.get("id") if isinstance(value, dict) else None)
                    for index, value in enumerate(members))
    elif spec.name == "states_agent":
        carried = item.get("carried", [])
        if not isinstance(carried, list):
            return ["carried must be an array of declared prop IDs"]
        prefixes = ("prop_",)
        refs.extend((f"carried[{index}]", value) for index, value in enumerate(carried))
    problems = []
    for path, cid in refs:
        if (not isinstance(cid, str) or not cid.startswith(prefixes)
                or store.node(cid, scope=scope) is None):
            problems.append(f"{path}: unresolved canonical body ID {cid!r}; "
                            "the author must use an exact declared identity")
    return problems


def _required_node_edge_problem(spec: AgentSpec, item: dict[str, Any]) -> str:
    """Return a structural omission that must refuse an authored node."""
    cid = str(item.get(CID_KEY) or "").strip()
    if spec.name != "location_agent" or not cid.startswith("subloc_"):
        return ""
    edges = item.get(EDGES_KEY)
    if not isinstance(edges, list):
        return "requires edges[] with exactly one belongs_to edge to its parent loc_ or subloc_ cid"
    parents = [
        str(edge.get("to") or "").strip()
        for edge in edges
        if isinstance(edge, dict)
        and str(edge.get("type") or "").strip() == "belongs_to"
        and (
            str(edge.get("to") or "").strip().startswith("loc_")
            or str(edge.get("to") or "").strip().startswith("subloc_")
        )
    ]
    if len(parents) != 1:
        return "requires exactly one belongs_to edge to its parent loc_ or subloc_ cid"
    return ""


_WRAP_BEARINGS: tuple[str, ...] = ("000", "060", "120", "180", "240", "300")


def _wrap_bag_complete(value: Any) -> bool:
    if not isinstance(value, dict):
        return False
    return all(str(value.get(bearing) or "").strip() for bearing in _WRAP_BEARINGS)


def _required_wrap_problems(spec: AgentSpec, nodes: Any) -> dict[str, str]:
    """Refuse a location flag that never paid its wrap bag.

    Roster rows omit the flags and are not checked. A per-place emit that
    claims `has_interior` + `entered` with no rooms and no `radial{}` is
    the 0824 film fault: the booth exists in prose and nowhere a camera
    can stand.
    """
    if spec.name != "location_agent" or not isinstance(nodes, list):
        return {}
    by_cid: dict[str, dict[str, Any]] = {}
    rooms_for: dict[str, bool] = {}
    for item in nodes:
        if not isinstance(item, dict):
            continue
        cid = str(item.get(CID_KEY) or "").strip()
        if not cid:
            continue
        by_cid[cid] = item
        for child_id in item.get("sub_locations") or []:
            if isinstance(child_id, str) and child_id.startswith("subloc_"):
                rooms_for[cid] = True
        for edge in item.get(EDGES_KEY) or []:
            if not isinstance(edge, dict):
                continue
            if str(edge.get("type") or "").strip() != "belongs_to":
                continue
            parent = str(edge.get("to") or "").strip()
            if (parent.startswith("loc_") or parent.startswith("subloc_")) and cid.startswith("subloc_"):
                rooms_for[parent] = True

    problems: dict[str, str] = {}
    for cid, item in by_cid.items():
        if not (cid.startswith("loc_") or cid.startswith("subloc_")):
            continue
        if item.get("has_exterior") is True and not _wrap_bag_complete(item.get("orbital")):
            problems[cid] = (
                "has_exterior true requires orbital{} with six bearings 000..300"
            )
        interior_owed = item.get("has_interior") is True and item.get("entered") is True
        if interior_owed and not _wrap_bag_complete(item.get("radial")) and not rooms_for.get(cid):
            problems[cid] = (
                "has_interior and entered require radial{} with six bearings "
                "000..300, or entered rooms that carry that wrap"
            )
    return problems


def _write_edges(
    spec: AgentSpec,
    edges: Any,
    *,
    store: Store,
    run: str,
    owner: str | None,
    problems: list[str],
) -> int:
    if edges is None:
        return 0
    if not isinstance(edges, list):
        problems.append(f"{spec.name}: edges is not a list")
        return 0
    written = 0
    for index, item in enumerate(edges):
        if not isinstance(item, dict):
            problems.append(f"{spec.name}: edges[{index}] is not an object")
            continue
        from_cid = item.get("from", owner)
        to_cid = item.get("to")
        edge_type = item.get("type")
        if any(not isinstance(value, str) or not value.strip() for value in (from_cid, to_cid, edge_type)):
            problems.append(f"{spec.name}: edges[{index}] is missing from/to/type")
            continue
        span, span_problem = _span(item.get("span"))
        if span_problem:
            problems.append(f"{spec.name}: edges[{index}] {span_problem}")
        evidence = item.get("evidence")
        store.write_edge(
            from_cid=from_cid,
            to_cid=to_cid,
            type=edge_type,
            authored_by=spec.name,
            run=run,
            evidence=evidence if isinstance(evidence, str) else "",
            span=span,
        )
        written += 1
    return written


def _patch_targets(spec: AgentSpec) -> tuple[str, ...]:
    return spec.patch_targets


def _presence_patch(
    store: Store,
    cid: str,
    value: Any,
    scope: str | None,
) -> tuple[str, Any]:
    if scope is None:
        return "applies", value
    current = store.node(cid, scope=scope)
    fields = {} if current is None else dict(current.fields or {})
    by_scope = (
        dict(fields.get("applies_by_scope") or {})
        if isinstance(fields.get("applies_by_scope"), dict)
        else {}
    )
    by_scope[scope] = value
    return "applies_by_scope", by_scope


def _validate_v2_patch_batch(
    spec: AgentSpec,
    patches: list[Any],
    *,
    store: Store,
    scope: str | None,
    subject: str | None,
    expected_fields: tuple[str, ...],
    problems: list[str],
    notes: list[str] | None = None,
) -> bool:
    """Validate one layered Video emit atomically before any patch is stored.

    An agent that owns several fields (the performance agent owns the spoken
    ledger and the direction) patches each exactly once on the same opener; a
    fault in any of them refuses the whole emit, so the store never holds half
    a layer.
    """
    if not subject:
        problems.append(
            f"{spec.name}: {', '.join(expected_fields)} cannot be written without a container subject"
        )
        return False
    try:
        _view, pictures, _opener = canonical_video_context(store, subject, scope)
    except Exception as exc:
        problems.append(f"{spec.name}: could not resolve canonical opener for {subject}: {exc}")
        return False
    expected_cid = f"video_{pictures[0].cid}" if pictures else ""
    valid = True
    accepted: list[tuple[str, dict]] = []
    for expected_field in expected_fields:
        candidates = [
            item
            for item in patches
            if isinstance(item, dict) and item.get("field") == expected_field
        ]
        if len(candidates) != 1:
            problems.append(
                f"{spec.name}: expected exactly one {expected_field} patch for "
                f"{subject}; got {len(candidates)}"
            )
            valid = False
            continue
        item = candidates[0]
        cid = item.get(CID_KEY)
        if not isinstance(cid, str) or cid != expected_cid:
            problems.append(
                f"{spec.name}: {expected_field} must live on canonical opener "
                f"{expected_cid or '(missing)'}, got {cid!r}"
            )
            valid = False
            continue
        value = item.get("value")
        if not isinstance(value, dict):
            problems.append(f"{spec.name}: {cid}.{expected_field} must be an object; patch refused")
            valid = False
            continue
        expected_format = VIDEO_LAYER_FORMATS.get(expected_field)
        actual_format = str(value.get("format") or "").strip()
        if expected_format and actual_format != expected_format:
            problems.append(
                f"{spec.name}: {cid}.{expected_field} format {actual_format!r} != "
                f"{expected_format!r}; patch refused"
            )
            valid = False
            continue
        authored_container = str(value.get("container_id") or "").strip()
        if authored_container != subject:
            problems.append(
                f"{spec.name}: {cid}.{expected_field} container "
                f"{authored_container or '(none)'} != {subject}; patch refused"
            )
            valid = False
            continue
        emit_problems = video_agent_emit_problems(
            store, spec.name, subject, value, scope, field=expected_field
        )
        if emit_problems:
            problems.extend(emit_problems)
            valid = False
            continue
        accepted.append((expected_field, value))
    if not valid:
        return False
    if notes is not None:
        for expected_field, value in accepted:
            notes.extend(
                video_agent_emit_notes(store, spec.name, subject, value, scope, field=expected_field)
            )
    return True


def _write_patches(
    spec: AgentSpec,
    raw: dict,
    *,
    store: Store,
    run: str,
    scope: str | None,
    problems: list[str],
    subject: str | None = None,
    notes: list[str] | None = None,
) -> list[str]:
    patches = raw.get(PATCHES_KEY)
    if patches is None:
        problems.append(f"{spec.name}: response has no `{PATCHES_KEY}` key")
        return []
    if not isinstance(patches, list):
        problems.append(f"{spec.name}: `{PATCHES_KEY}` is not a list")
        return []

    owned = spec.patch_fields
    allowed = _patch_targets(spec)
    written: list[str] = []
    v2_expected_fields = _VIDEO_PATCH_FIELDS.get(spec.name, ())
    v2_batch_valid = True
    if v2_expected_fields:
        v2_batch_valid = _validate_v2_patch_batch(
            spec,
            patches,
            store=store,
            scope=scope,
            subject=subject,
            expected_fields=v2_expected_fields,
            problems=problems,
            notes=notes,
        )

    for index, item in enumerate(patches):
        if not isinstance(item, dict):
            problems.append(f"{spec.name}: patches[{index}] is not an object")
            continue
        cid = item.get(CID_KEY)
        name = item.get("field")
        if not isinstance(cid, str) or not isinstance(name, str) or not name:
            problems.append(f"{spec.name}: patches[{index}] needs cid and field")
            continue
        if owned and name not in owned:
            problems.append(
                f"{spec.name}: patch to {cid}.{name} refused; owns {', '.join(owned)}"
            )
            continue
        if allowed and not cid.startswith(allowed):
            problems.append(
                f"{spec.name}: patch to {cid}.{name} refused; targets {', '.join(allowed)} only"
            )
            continue
        if "value" not in item:
            problems.append(f"{spec.name}: patch to {cid}.{name} has no value")
            continue
        if name in v2_expected_fields and not v2_batch_valid:
            continue

        stored_name = name
        stored_value = item["value"]
        if spec.name == "presence_agent" and name == "applies":
            stored_name, stored_value = _presence_patch(store, cid, item["value"], scope)
        elif spec.name == "clip_planner_agent" and name == "video_clip_plan_v2":
            stored_value = _complete_stored_clip_plan(store, scope, subject, stored_value)
        try:
            store.patch_field(
                cid,
                stored_name,
                stored_value,
                author=spec.name,
                run=run,
                kind="write",
                scope=scope,
            )
        except KeyError:
            problems.append(f"{spec.name}: patch target {cid}.{name} has no declared node")
            continue
        except (LockedFieldError, TypeError) as exc:
            problems.append(f"{spec.name}: {cid}.{name} — {exc}")
            continue
        written.append(f"{cid}.{name}")
    return written


_WARDROBE_SLOTS = ("headware", "top", "bottoms", "footware")
_WARDROBE_EMPTY_WORDS = frozenset({"none", "n/a", "na", "-", "unknown", "tbd", ""})


def _wardrobe_state_problems(cid: str, item: dict[str, Any]) -> list[str]:
    """A wardrobe-base state must dress every slot with a garment or a concrete absence.

    Live 2026-09-02 a state read "straight-leg trousers to the knee" and a
    plate lost its footwear; the slots were present but hollow. Each slot is
    a made garment (cut, material, fastening, wear) or a stated absence
    ("bare head", "bare feet"), never a bare "none" and never empty.
    """
    if not cid.startswith("state_") or cid.startswith("state_trigger_"):
        return []
    if str(item.get("kind") or "").strip().lower() != "wardrobe":
        return []
    wardrobe = item.get("wardrobe")
    if not isinstance(wardrobe, dict):
        return ["wardrobe must be an object with headware, top, bottoms and footware"]
    problems: list[str] = []
    from storyatom.wardrobe_contract import uncovered_body_slots

    for slot in uncovered_body_slots(wardrobe):
        problems.append(f"wardrobe.{slot} leaves the body uncovered and is not provider-ready")
    for slot in _WARDROBE_SLOTS:
        value = str(wardrobe.get(slot) or "").strip()
        if value.lower() in _WARDROBE_EMPTY_WORDS:
            problems.append(
                f"wardrobe.{slot} is missing; name the garment (cut, material, fastening, wear) "
                "or a concrete absence such as 'bare feet'"
            )
        elif len(value.split()) < 2 and value.lower() not in {"barefoot", "bareheaded"}:
            problems.append(
                f"wardrobe.{slot} '{value}' is a tag, not a garment; name cut, material or wear"
            )
    lowered = " ".join(str(wardrobe.get(slot) or "") for slot in _WARDROBE_SLOTS).lower()
    if "trousers" in lowered and "to the knee" in lowered:
        problems.append("wardrobe contradicts itself: trousers that end at the knee are shorts or breeches; say which")
    return problems


def _complete_stored_clip_plan(
    store: Store,
    scope: str | None,
    subject: str | None,
    plan: Any,
) -> Any:
    """Store Clip Planner's plan with every effective line placed and timed.

    Clip Planner reads the pictures, so its ``speech[]`` names only the lines
    a picture delivers; lines carried in from unwrapped chronicle events
    (``unwrapped_chrono_ids_in_span``) reach ``effective_dialogue`` but no
    clip. Completing the plan here, once, before Acting and Motion run, means
    every later reader (the agents' ledger, the package compiler, Morpheus)
    sees the same rows and the same clock: carried lines ride the extension
    and ``extension_budget_s`` grows to fit them, so Motion authors that
    extension and Acting owns those lines in the clip that carries them.
    """
    if not subject or not isinstance(plan, dict):
        return plan
    clips = plan.get("clips")
    if not isinstance(clips, list):
        return plan
    view, pictures, _opener = canonical_video_context(store, subject, scope)
    rows = [row for row in clips if isinstance(row, dict)]
    completed = complete_clip_speech(view, subject, pictures, rows)
    completed = apply_speech_floor(view, completed)
    if completed is rows:
        return plan
    by_id = {id(row): new for row, new in zip(rows, completed)}
    return dict(plan, clips=[by_id.get(id(row), row) for row in clips])


def _read_roster(spec: AgentSpec, raw: dict, *, problems: list[str]) -> list | None:
    given = raw.get(ROSTER_KEY)
    if spec.roster_emits != ROSTER_PLAN:
        if given is not None:
            problems.append(f"{spec.name}: unexpected roster key")
        return None
    if given is None:
        return None
    if not isinstance(given, list):
        problems.append(f"{spec.name}: roster is not a list")
        return None
    unit = spec.roster_unit or "unit"
    for index, row in enumerate(given):
        if not isinstance(row, dict):
            problems.append(f"{spec.name}: roster[{index}] is not an object")
            continue
        if CID_KEY in row:
            problems.append(f"{spec.name}: roster[{index}] carries cid; {unit} is not a graph node")
        number = row.get(unit)
        if not isinstance(number, int) or isinstance(number, bool):
            problems.append(f"{spec.name}: roster[{index}] has invalid {unit}")
    return given


def _has_more(
    spec: AgentSpec,
    raw: dict,
    problems: list[str],
    *,
    truncated: bool = False,
) -> bool:
    # Retain the internal result flag for historical receipt readers; new
    # authored envelopes never contain a model-controlled completion flag.
    if HAS_MORE_KEY in raw:
        problems.append(f"{spec.name}: return one complete response")
        return True
    return truncated


def _tags(
    spec: AgentSpec,
    item: dict,
    scope: str | None,
    freedom: str | None,
) -> dict[str, str]:
    tags: dict[str, str] = {
        _WAVE_TAG: spec.wave,
        _KIND_TAG: spec.kind,
        _AUTHOR_TAG: spec.name,
    }
    if scope:
        tags[_SCOPE_TAG] = scope
    given = item.get(TAGS_KEY)
    if isinstance(given, dict):
        for key, value in given.items():
            if key in {_WAVE_TAG, _KIND_TAG, _AUTHOR_TAG, _SCOPE_TAG, _FREEDOM_TAG}:
                continue
            tags[str(key)] = (
                value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
            )
    if freedom:
        tags[_FREEDOM_TAG] = freedom
    return tags


def _span(value: Any) -> tuple[tuple[int, int] | None, str]:
    if value is None:
        return None, ""
    if isinstance(value, (list, tuple)) and len(value) == 2:
        # A source grid displays row 1 as r0001. Older paid answers sometimes
        # copied that exact label into an edge endpoint instead of the integer
        # demanded by emit.md. Both spell the same row; parse this one bounded
        # representation without guessing, shifting, or inventing a citation.
        def row(endpoint: Any) -> int | None:
            if type(endpoint) is int:
                return endpoint
            if isinstance(endpoint, str) and re.fullmatch(r"(?:r[0-9]{4,}|[0-9]+)", endpoint):
                return int(endpoint.lstrip("r"))
            return None

        start, end = row(value[0]), row(value[1])
        if start is not None and end is not None and 1 <= start <= end:
            return (start, end), ""
    return None, f"carries invalid span {value!r}; edge written without span"


def _type_of(cid: str) -> str:
    namespace = canon.namespace_for(cid)
    if namespace is not None:
        return namespace.prefix.rstrip("_")
    head, sep, _rest = cid.partition("_")
    return head if sep else cid
