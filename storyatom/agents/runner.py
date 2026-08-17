"""Agent-call facade adding the narrow rendered-frame Video-v2 boundary.

Generic store/write machinery remains in the private
:mod:`storyatom.agents._runner_base`. This public module is the only supported
call path and hardens the late-wave pixel boundary: exact scope, canonical
picture identity, project-local files only, and an audit of the exact augmented
prompt/images submitted to the provider.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from storyatom.context.assembly import Payload
from storyatom.llm.client import DEFAULT_RETRY, RetryPolicy
from storyatom.package.video_contract import canonical_video_context, video_agent_intake_problems
from storyatom.store.db import Store
from storyatom.waves.spec import PATCHES, VIDEO_AGENT_NAMES, AgentSpec

from . import _runner_base as _core
from ._runner_base import *  # noqa: F401,F403 - preserve the established public API

_VIDEO_IMAGE_AGENT_NAMES = frozenset({"clip_planner_agent", "video_motion_agent"})
_VIDEO_CONTEXT_REL = Path("video_context") / "rendered_frames.json"
_VIDEO_CONTEXT_FORMAT = "morpheus.storyatom_video_context.v1"


def __getattr__(name: str) -> Any:
    """Keep focused tests/internal callers compatible with runner private helpers."""
    return getattr(_core, name)


def _anchor_roles(opener: Any | None) -> dict[str, str]:
    if opener is None:
        return {}
    fields = dict(opener.fields or {})
    plan = fields.get("video_clip_plan_v2")
    if not isinstance(plan, dict):
        return {}
    roles: dict[str, str] = {}
    clips = plan.get("clips")
    if not isinstance(clips, list):
        return roles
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


def _video_graph_context(store: Store, subject: str | None, scope: str | None, user_text: str) -> str:
    """Append the complete canonical picture/package working set for Video v2."""
    if not subject:
        return user_text
    try:
        view, pictures, _opener = canonical_video_context(store, subject, scope)
    except Exception as exc:
        return user_text + f"\n\n# VIDEO V2 CONTAINER CONTEXT\nCould not resolve container pictures: {type(exc).__name__}: {exc}"
    lines = [
        "# VIDEO V2 CONTAINER CONTEXT — complete, delivery ordered",
        f"Container: `{subject}`. These are the approved pictures and package leaves "
        "the layered video agents share. Later layers also see prior v2 plan fields "
        "on the canonical opening video leaf.",
    ]
    for order, picture in enumerate(pictures, start=1):
        lines.extend([
            "",
            f"## PICTURE {order}: {picture.cid}",
            json.dumps(dict(picture.fields or {}), ensure_ascii=False, sort_keys=False, default=str),
        ])
        for prefix in ("image_", "video_", "sound_"):
            leaf = view.node(f"{prefix}{picture.cid}")
            if leaf is None:
                continue
            fields = dict(leaf.fields or {})
            if prefix == "video_":
                for stale in ("video_prompt", "video_extension_prompts", "video_prompt_plan", "prompt"):
                    fields.pop(stale, None)
            lines.extend([
                f"### {leaf.cid}",
                json.dumps(fields, ensure_ascii=False, sort_keys=False, default=str),
            ])
    if not pictures:
        lines.append("No approved frame/panel resolves under this container. Author no v2 plan and report the absence.")
    return user_text + "\n\n" + "\n".join(lines)


def _trusted_project_root(store: Store) -> Path:
    """Derive the Morpheus project root from the Story Atom sandbox location."""
    sandbox = Path(store.path).parent.resolve()
    if sandbox.parent.name == "story_atom":
        return sandbox.parent.parent.resolve()
    # Unit tests and standalone Story Atom runs have no Morpheus project shell;
    # in that shape only files beside the store are eligible.
    return sandbox


def _rendered_video_context(
    store: Store,
    subject: str | None,
    scope: str | None,
    user_text: str,
) -> tuple[str, list[tuple[Path, str]]]:
    """Attach only current project-local Morpheus renders for canonical pictures."""
    try:
        _view, pictures, opener = canonical_video_context(store, subject, scope)
    except Exception as exc:
        return user_text + (
            f"\n\n# RENDERED VIDEO ANCHORS\nCanonical picture lookup failed: "
            f"{type(exc).__name__}: {exc}. Use graph metadata only."
        ), []
    manifest_path = Path(store.path).parent / _VIDEO_CONTEXT_REL
    if not manifest_path.is_file():
        return user_text + (
            "\n\n# RENDERED VIDEO ANCHORS\nNo Morpheus rendered-frame manifest is present. "
            "Use graph/frame metadata only; do not infer unseen pixels."
        ), []
    try:
        payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        return user_text + f"\n\n# RENDERED VIDEO ANCHORS\nManifest unreadable: {type(exc).__name__}. Use graph/frame metadata only.", []
    if not isinstance(payload, dict) or str(payload.get("format") or "") != _VIDEO_CONTEXT_FORMAT:
        return user_text + "\n\n# RENDERED VIDEO ANCHORS\nManifest format is not the Morpheus Video v2 context contract; use graph metadata only.", []

    manifest_scope = str(payload.get("scope") or "").strip()
    expected_scope = str(scope or "").strip()
    if manifest_scope != expected_scope:
        return user_text + (
            f"\n\n# RENDERED VIDEO ANCHORS\nManifest scope {manifest_scope!r} does not match "
            f"this call's scope {expected_scope!r}; no pixels attached."
        ), []

    raw = payload.get("frames")
    rows = [row for row in raw if isinstance(row, dict)] if isinstance(raw, list) else []
    by_frame: dict[str, dict[str, Any]] = {}
    for row in rows:
        frame_id = str(row.get("frame_id") or "").strip()
        if not frame_id or frame_id in by_frame:
            continue
        by_frame[frame_id] = row

    roles = _anchor_roles(opener)
    parts: list[tuple[Path, str]] = []
    lines = [
        "# RENDERED VIDEO ANCHORS — read-only Morpheus realization context",
        "Attachment identity/order below comes from Story Atom's canonical picture list. "
        "The Morpheus manifest supplies only the current file for that exact id. "
        "Graph truth wins on conflict.",
    ]
    allowed_root = _trusted_project_root(store)
    for order, picture in enumerate(pictures, start=1):
        frame_id = picture.cid
        role = roles.get(frame_id) or "approved_anchor"
        row = by_frame.get(frame_id)
        if row is None:
            lines.append(f"- order {order}: `{frame_id}` role `{role}` — no manifest row; use graph metadata")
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
            lines.append(f"- order {order}: `{frame_id}` role `{role}` — current render unavailable; use graph metadata")
            continue
        candidate = Path(raw_path)
        artifact = candidate.resolve() if candidate.is_absolute() else (Path(store.path).parent / candidate).resolve()
        inside_project = artifact != allowed_root and allowed_root in artifact.parents
        if not inside_project or not artifact.is_file():
            lines.append(f"- order {order}: `{frame_id}` role `{role}` — render path is unavailable or outside this project; pixel withheld")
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


async def call_agent(
    *, spec: AgentSpec, payload: Payload, client: Any, store: Store, run: str,
    scope: str | None = None, freedom: str | None = None,
    temperature: float = _core.TEMPERATURE, max_tokens: int | None = None,
    retry: RetryPolicy = DEFAULT_RETRY, ledger: _core.MintLedger | None = None,
    call: str = "", subject: str | None = None,
) -> _core.AgentResult:
    """Send one agent call; Video v2 adds only validated context and audit data."""
    user_text = payload.user
    images = payload.images or None
    if spec.name in VIDEO_AGENT_NAMES:
        intake_problems = video_agent_intake_problems(store, spec.name, subject, scope)
        if intake_problems:
            return _core.AgentResult(
                [], {}, _core._preflight_usage(spec, payload), payload.prefix_hash, False,
                parsed=False, problems=intake_problems,
            )
        user_text = _video_graph_context(store, subject, scope, user_text)
        images = None
        if spec.name in _VIDEO_IMAGE_AGENT_NAMES:
            user_text, video_images = _rendered_video_context(store, subject, scope, user_text)
            images = video_images or None

    result = await _core.chat_json_with_retry(
        client, payload.system, user_text, temperature=temperature,
        max_tokens=max_tokens, images=images, retry=retry,
    )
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
        "raw": dict(result.usage_raw or {}),
    }
    if spec.name in VIDEO_AGENT_NAMES:
        # This is the exact user message/images submitted after the late Video
        # context append. WaveRunner persists usage verbatim beside output.json,
        # so a directing decision is reproducible rather than audited against the
        # shorter pre-augmentation Payload.
        usage["effective_user_text"] = user_text
        usage["effective_images"] = [
            {"path": str(path), "mime": mime} for path, mime in (images or [])
        ]

    truncated = result.finish_reason == _core.TRUNCATED_FINISH_REASON
    problems: list[str] = []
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
        return _core.AgentResult([], {}, usage, payload.prefix_hash, truncated, result.content, False, problems, truncated=truncated)
    if not isinstance(raw, dict):
        problems.append(f"{spec.name}: top-level JSON must be an object; nothing was written")
        return _core.AgentResult([], {}, usage, payload.prefix_hash, truncated, result.content, False, problems, truncated=truncated)

    roster = _core._read_roster(spec, raw, problems=problems)
    cid_writes: list[str] = []
    patch_writes: list[str] = []
    edge_writes = 0
    if spec.emits == PATCHES:
        patch_writes.extend(
            _core._write_patches(
                spec, raw, store=store, run=run, scope=scope,
                problems=problems, subject=subject,
            )
        )
    else:
        cid_writes, edge_writes = _core._write_nodes(
            spec, raw, store=store, run=run, scope=scope, freedom=freedom,
            problems=problems, nodes_optional=roster is not None,
            ledger=ledger, call=call or spec.name, subject=subject,
        )
    edge_writes += _core._write_edges(
        spec, raw.get(_core.EDGES_KEY), store=store, run=run, owner=None,
        problems=problems,
    )
    return _core.AgentResult(
        cid_writes,
        raw,
        usage,
        payload.prefix_hash,
        _core._has_more(spec, raw, problems, truncated=truncated),
        result.content,
        True,
        problems,
        edge_writes,
        patch_writes,
        list(roster or []),
        truncated,
    )


# Any internal reference that retains the private base after this facade loads
# still gets the hardened Video path. The private module exists only to avoid a
# risky whole-file rewrite of generic store/write code; it is not a second
# runtime contract.
_core.call_agent = call_agent
_core._video_graph_context = _video_graph_context
_core._rendered_video_context = _rendered_video_context

# Focused tests historically import these private helpers from this module.
_write_patches = _core._write_patches
_preflight_usage = _core._preflight_usage
