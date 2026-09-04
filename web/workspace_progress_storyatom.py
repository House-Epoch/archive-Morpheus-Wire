"""Workflow status derived from Story Atom plus Morpheus production state.

This is the active-project ladder. Jobs and manifests describe attempts; the
authored graph, approvals, and durable cid-keyed artifacts describe what the
project actually has now.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from pipeline.project_runtime_config import project_scopes_from_config, read_onboarding_config
from pipeline.storyatom.adapter import storyatom_authors_pages
from pipeline.storyatom.graph_handle import StoryAtomGraph, open_story_atom_graph
from pipeline.storyatom.recovery import reconcile_storyatom_production

LOGGER = logging.getLogger(__name__)


STATUS_PROGRESS = {
    "onboarding": 2,
    "skeleton_review": 20,
    "generating_assets": 30,
    "entity_review": 42,
    "generating_references": 50,
    "reference_review": 58,
    "generating_script": 62,
    "script_review": 66,
    "generating_frames": 70,
    "timeline_review": 75,
    "generating_video": 85,
    "video_review": 92,
    "generating_export": 96,
    "complete": 100,
}

_APPROVAL_KEYS = {
    "outline": "skeletonApprovedAt",
    "entity": "preAssetsApprovedAt",
    "references": "referencesApprovedAt",
    "script": "scriptApprovedAt",
    "timeline": "timelineApprovedAt",
    "video": "videoApprovedAt",
}
_GATE_ORDER = tuple(_APPROVAL_KEYS)


def _approved(approvals: dict[str, Any], gate: str) -> bool:
    """Higher durable approvals imply every earlier approval."""
    start = _GATE_ORDER.index(gate)
    return any(
        str(approvals.get(_APPROVAL_KEYS[name]) or "").strip()
        for name in _GATE_ORDER[start:]
    )


def _lane_ready(recovery: dict[str, dict[str, Any]], lane: str) -> bool:
    return bool((recovery.get(lane) or {}).get("ready"))


def _lane_started(recovery: dict[str, dict[str, Any]], lane: str) -> bool:
    row = recovery.get(lane) or {}
    return int(row.get("complete") or 0) > 0


def derive_storyatom_status(
    project_dir: Path | str,
    approvals: dict[str, Any] | None = None,
    *,
    graph: StoryAtomGraph | None = None,
) -> tuple[str, int] | None:
    """Return the authoritative active-project checkpoint, or ``None``.

    One composite read: gate facts, production reconciliation, handoff
    consumption and progression all walk the same packaged graph, so the
    whole derivation runs under one ``story_atom_graph_read_scope``. Without
    it the live gateway reopened the handle 87 times per project card
    (2026-09-04, Strangers in the Night: 8.0 s → 1 open).
    """
    from pipeline.storyatom.v15_graph import story_atom_graph_read_scope

    with story_atom_graph_read_scope():
        return _derive_storyatom_status(project_dir, approvals, graph=graph)


def _derive_storyatom_status(
    project_dir: Path | str,
    approvals: dict[str, Any] | None = None,
    *,
    graph: StoryAtomGraph | None = None,
) -> tuple[str, int] | None:
    """Return the authoritative active-project checkpoint, or ``None``.

    The gate never treats a queue attempt as production truth.  Expected media
    ids come from Story Atom; completion comes from durable Morpheus production
    state.  A failed 56-frame attempt with 55 durable frames therefore remains
    ``generating_frames`` with one exact retry target instead of collapsing the
    whole stage into a generic error.
    """
    root = Path(project_dir)
    sa = graph or open_story_atom_graph(root)
    if not sa.ready:
        return None
    approvals = approvals or {}
    facts = sa.gate_facts()
    recovery = reconcile_storyatom_production(root, graph=sa)
    config = read_onboarding_config(root)
    try:
        primary_authors_pages = storyatom_authors_pages(root, config)
    except Exception as exc:  # noqa: BLE001 - damaged scope config is unavailable
        LOGGER.warning(
            "Could not derive Story Atom primary scope for %s: %s",
            root,
            exc,
        )
        return None
    try:
        from pipeline.storyatom.consumption import consume_handoff
        from pipeline.storyatom.progression import evaluate

        scopes = set(project_scopes_from_config(config))
        renders_comic = "comic" in scopes
        renders_video = bool(scopes & {"film", "short_story", "trailer"})
        consumed = consume_handoff(root)
        snapshot = evaluate(
            authoring_revision=consumed.authoring_revision,
            revision_source=consumed.revision_source,
            package_native=consumed.package_native,
            approvals=approvals or {},
            facts=facts,
            recovery=recovery,
            renders_comic=renders_comic,
            renders_video=renders_video,
            primary_authors_pages=primary_authors_pages,
            consumed=consumed,
        )
        return snapshot.workspace_status, snapshot.progress
    except Exception:
        LOGGER.warning("derive_storyatom_status_progression_failed dir=%s", root, exc_info=True)
    scopes = set(project_scopes_from_config(config))
    renders_comic = "comic" in scopes
    renders_video = bool(scopes & {"film", "short_story", "trailer"})

    try:
        primary_authors_pages = storyatom_authors_pages(root, config)
    except Exception as exc:  # noqa: BLE001 - damaged scope config is unavailable
        LOGGER.warning(
            "Could not derive Story Atom primary scope for %s: %s",
            root,
            exc,
        )
        return None

    # The authored package may exist before the paid render.  Review readiness
    # is about the durable output set, not merely Stage-4 authoring.
    primary_media_ready = (
        _lane_ready(recovery, "pages") if primary_authors_pages else _lane_ready(recovery, "frames")
    )
    script_ready = _lane_ready(recovery, "script")
    references_ready = _lane_ready(recovery, "references")
    clips_ready = _lane_ready(recovery, "clips")
    pages_ready = _lane_ready(recovery, "pages")
    exports_ready = _lane_ready(recovery, "exports")

    if exports_ready or facts["exports_done"]:
        status = "complete"
    elif _approved(approvals, "video"):
        status = "generating_export"
    elif (renders_video and clips_ready) or (renders_comic and pages_ready):
        status = "video_review"
    elif renders_video and _lane_started(recovery, "clips"):
        status = "generating_video"
    elif _approved(approvals, "timeline"):
        status = "generating_video"
    elif (
        (renders_video or renders_comic)
        and primary_media_ready
        and _approved(approvals, "script")
    ):
        status = "timeline_review"
    elif _approved(approvals, "script"):
        # Reconciliation keeps this here until every expected frame/page is
        # durable.  Missing/stale ids are exposed to Studio as retryTargets.
        status = "generating_frames"
    # Script Review is content-backed. Stage 3 alone is not enough: the exact
    # canonical script surface that Studio will show must be substantive and
    # scope-complete as well.
    elif script_ready and _approved(approvals, "references"):
        status = "script_review"
    elif _approved(approvals, "references"):
        status = "generating_script"
    elif references_ready or facts["references_complete"]:
        status = "reference_review"
    elif _approved(approvals, "entity"):
        status = "generating_references"
    elif _approved(approvals, "outline"):
        status = "entity_review"
    elif facts.get("outline_authored"):
        status = "skeleton_review"
    else:
        status = "onboarding"
    return status, STATUS_PROGRESS[status]


__all__ = ["STATUS_PROGRESS", "derive_storyatom_status"]
