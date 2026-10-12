"""Which paid render lanes a project's scope mix actually runs.

This module used to also hold the graph-v5 phase-5 planner (beat ordering,
clip packing, comic page buckets). Story Atom authors those units itself and
``pipeline.media.items`` enumerates them, so the planner retired with the
legacy graphs (2026-09-03). What remains is the one shared definition of
"does this scope mix render video / frames / comic pages", which pricing,
authorization and the job spawner all read so they cannot disagree.

The scope mix comes from onboarding — the record of what the operator chose,
and the only one that cannot be a stale copy.
"""

from __future__ import annotations

from pathlib import Path

from pipeline.project_runtime_config import active_project_scopes, read_onboarding_config


# Scopes whose deliverable requires rendering video clips. A comic's
# deliverable is the printed page, so comic never joins this set.
VIDEO_RENDER_SCOPES = frozenset({"film", "short_story", "music_video", "trailer"})

# Scopes that render individual frame images. A comic draws each page in one
# call from the page's authored panel prose (Story Atom's `pages` phase
# replaced beats and frames for that scope), so rendering the panels
# separately would pay for images nothing consumes — the page is the render
# unit, not a composite of them.
FRAME_RENDER_SCOPES = frozenset({"film", "short_story", "music_video", "trailer"})


def project_render_scopes(project_dir: Path | str) -> tuple[str, ...]:
    """Active scope passes for one project, primary first.

    Derived exactly as ``pipeline.media.items.provider_stages_for_job`` derives
    them, so a lane that prices work is the same lane that renders it.
    """
    config = read_onboarding_config(Path(project_dir)) or {}
    primary = str(config.get("projectScope") or "").strip().lower() or "film"
    scopes = tuple(
        str(scope).strip().lower()
        for scope in (active_project_scopes(config, primary) or ())
        if str(scope or "").strip()
    )
    # An unreadable scope list must not fail open into every lane.
    return scopes or (primary,)


def video_render_scope_active(project_dir: Path | str) -> bool:
    """Whether the active scope mix renders video clips (and so spends on them).

    Callers must not infer comic-only from an empty clip selection; an active
    video scope with no curated timeline frames is a conflict, not a skip.
    """
    return bool(VIDEO_RENDER_SCOPES & set(project_render_scopes(project_dir)))


def frame_render_scope_active(project_dir: Path | str) -> bool:
    """Whether the active scope mix renders individual frame images.

    False only for a comic-only mix, whose pages are drawn whole. A mix that
    also ships film or a trailer still renders frames for those lanes, and the
    comic pages simply gain the panel artwork as extra references.
    """
    return bool(FRAME_RENDER_SCOPES & set(project_render_scopes(project_dir)))


def comic_render_scope_active(project_dir: Path | str) -> bool:
    """Whether the active scope mix ships the comic deliverable (pages zip + PDF)."""
    return "comic" in set(project_render_scopes(project_dir))


__all__ = [
    "FRAME_RENDER_SCOPES",
    "VIDEO_RENDER_SCOPES",
    "comic_render_scope_active",
    "frame_render_scope_active",
    "project_render_scopes",
    "video_render_scope_active",
]
