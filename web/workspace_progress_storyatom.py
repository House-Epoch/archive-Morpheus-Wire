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


def derive_storyatom_status(
    project_dir: Path | str,
    approvals: dict[str, Any] | None = None,
    *,
    graph: StoryAtomGraph | None = None,
) -> tuple[str, int] | None:
    """Return the authoritative active-project checkpoint, or ``None``.

    Partial media is intentionally forward evidence. Rendered clips move a film
    beyond timeline review into active video generation, while the final review
    gate requires every canonical Story Atom clip. Completion requires a final
    export and therefore never follows merely from one or two clips.
    """
    root = Path(project_dir)
    sa = graph or open_story_atom_graph(root)
    if not sa.ready:
        return None
    approvals = approvals or {}
    facts = sa.gate_facts()
    config = read_onboarding_config(root)
    scopes = set(project_scopes_from_config(config))
    renders_comic = "comic" in scopes
    renders_video = bool(scopes & {"film", "short_story", "trailer"})
    # One primary Story Atom scope owns the authored wave plan even for
    # retained multi-scope selections. Secondary deliverables must not require
    # a second set of Stage-4 authored nodes that Story Atom never produces.
    try:
        primary_authors_pages = storyatom_authors_pages(root, config)
    except Exception as exc:  # noqa: BLE001 - damaged scope config is unavailable
        LOGGER.warning(
            "Could not derive Story Atom primary scope for %s: %s",
            root,
            exc,
        )
        return None
    primary_package_ready = (
        facts["stage4_packaged"] if primary_authors_pages else facts["frames_rendered"]
    )

    if facts["exports_done"]:
        status = "complete"
    elif _approved(approvals, "video"):
        status = "generating_export"
    elif (renders_video and facts["clips_complete"]) or (
        renders_comic and facts["pages_rendered"]
    ):
        status = "video_review"
    elif renders_video and facts["clips_started"]:
        status = "generating_video"
    elif _approved(approvals, "timeline"):
        status = "generating_video"
    # Stage 4 packaging can finish inside the same worker attempt that authors
    # Stage 3.  It is durable forward evidence, but it is not the operator's
    # Script approval.  Without this approval guard a freshly authored comic
    # jumps straight from Script Review to Timeline Review merely because its
    # panel prompt package already exists (live canary, 2026-08-12).
    elif (
        (renders_video or renders_comic)
        and primary_package_ready
        and _approved(approvals, "script")
    ):
        status = "timeline_review"
    elif _approved(approvals, "script"):
        status = "generating_frames"
    # Stage 3 can already look authored after atom_outline. Short-film /
    # short_story outline waves write scenes plus chr_ chrono bullets, and
    # stage3_authored treats that pair as script-ready. Without this guard
    # the workspace jumps to Script Review before Outline / Entity /
    # References were approved, Studio sends gate=script, and the sidecar
    # 409s approval_gate_out_of_sequence (The Orchids Gambit, 2026-08-14).
    elif facts["stage3_authored"] and _approved(approvals, "references"):
        status = "script_review"
    elif _approved(approvals, "references"):
        status = "generating_script"
    elif facts["references_complete"]:
        status = "reference_review"
    elif _approved(approvals, "entity"):
        status = "generating_references"
    elif _approved(approvals, "outline"):
        status = "entity_review"
    elif facts["has_story"]:
        status = "skeleton_review"
    else:
        status = "onboarding"
    return status, STATUS_PROGRESS[status]


__all__ = ["STATUS_PROGRESS", "derive_storyatom_status"]
