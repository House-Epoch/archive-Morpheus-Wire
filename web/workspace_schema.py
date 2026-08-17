from __future__ import annotations

from pathlib import Path
from typing import Any


def detect_schema_staleness(project_dir: Path) -> dict[str, Any]:
    """Return the one operator-facing project update, if any.

    The legacy world-schema lift no longer applies to Story Atom projects, but
    the Studio already has an explicit opt-in Update banner wired to this read
    model. Reuse that mature affordance for the one-time clip-local video-plan
    migration instead of creating a second upgrade framework.
    """
    try:
        from pipeline.storyatom.video_plan_migration import video_plan_update_status

        status = video_plan_update_status(project_dir)
    except Exception:  # noqa: BLE001 - workspace reads must remain available
        return {"stale": False}

    if status.get("available"):
        return {
            **status,
            # These are the workspace/UI contract, not producer-controlled
            # fields. Keep them after the spread so a future status key cannot
            # silently turn a destructive paid update into a benign banner.
            "stale": True,
            "kind": "video_plan_update",
            "title": "Video generation update available",
            "summary": status.get("summary") or (
                "A newer clip-local video planner is available. Updating will "
                "re-author the video plan and regenerate every existing clip."
            ),
            "destructiveMediaRegeneration": True,
            "rebill": True,
        }
    # Keep the historical no-op shape exact for old clients/tests. Migration
    # lifecycle is durable server state; clients only need extra fields while
    # there is actually an update to act on.
    return {"stale": False}


def refresh_schema(project_dir: Path) -> dict[str, Any]:
    """Apply the currently advertised opt-in project update.

    Existing rendered-video Story Atom projects are migrated to the clip-local
    Wave-9 contract. The migration validates the new handoff before invalidating
    media, then intentionally makes every old clip/export stale so normal paid
    video generation regenerates the full set.
    """
    try:
        from pipeline.storyatom.video_plan_migration import (
            apply_video_plan_update,
            ensure_native_video_planning_contract,
            video_plan_update_status,
        )

        ensure_native_video_planning_contract(project_dir)
        status = video_plan_update_status(project_dir)
        if status.get("available"):
            return apply_video_plan_update(project_dir)
    except Exception as exc:  # noqa: BLE001 - return an actionable update failure
        return {
            "applied": False,
            "kind": "video_plan_update",
            "reason": "video_plan_update_failed",
            "error": f"{type(exc).__name__}: {exc}",
        }

    # Compatibility response for clients that still call this endpoint when no
    # project update is advertised.
    return {"applied": False, "reason": "simplified_manifest_schema"}
