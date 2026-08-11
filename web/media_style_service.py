"""Changing a project's media style after onboarding.

The style is picked once in the wizard and then decides how every image in the
project is drawn. Before anything has rendered, changing it is free — nothing
exists yet to disagree with the new choice. After that it is a conversion job:
the rendered set is archived as a *branch* under the style it was made in, the
stills are converted to the new style, and the clips those frames feed are
re-rendered at the normal video price (video cannot be converted).

Switching BACK to a style the project already rendered restores that branch and
costs nothing — the pictures still exist.

This module owns the decision and the state change. It does not run the
conversion: that is the ``media_restyle`` pipeline operation, enqueued by the
caller once the operator has accepted the quote.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from core.financials import RESTYLE_CREDITS_PER_IMAGE, restyle_credits
from persistence.media_branches import (
    archive_branch,
    classify_media_rel_path,
    iter_media_rel_paths,
    list_branches,
    read_branch,
    restore_branch,
)
from pipeline.media_style import (
    MEDIA_STYLE_PREFIX,
    resolve_media_style_prefix,
)


logger = logging.getLogger("web.media_style_service")


ONBOARDING_REL = "source_files/onboarding_config.json"

# What a style change costs, decided from what the project has rendered.
MODE_FREE = "free"          # nothing rendered yet — just change it
MODE_RESTORE = "restore"    # this style already has a branch — copy it back
MODE_RESTYLE = "restyle"    # convert the stills, re-render the clips


class MediaStyleError(RuntimeError):
    """A style change that cannot be performed as asked."""


@dataclass
class StyleQuote:
    """What changing to ``media_style`` would do, and what it would cost."""

    media_style: str
    media_style_prefix: str
    mode: str
    image_count: int = 0
    restyle_credits: int = 0
    clip_count: int = 0
    branch_available: bool = False
    current_media_style: str = ""

    def to_json(self) -> dict[str, Any]:
        return {
            "mediaStyle": self.media_style,
            "mediaStylePrefix": self.media_style_prefix,
            "mode": self.mode,
            "imageCount": self.image_count,
            "restyleCredits": self.restyle_credits,
            "clipCount": self.clip_count,
            "branchAvailable": self.branch_available,
            "currentMediaStyle": self.current_media_style,
            "creditsPerImage": RESTYLE_CREDITS_PER_IMAGE,
        }


@dataclass
class StyleChangeResult:
    """What actually happened, and whether the caller must enqueue a job."""

    quote: StyleQuote
    archived_branch: str = ""
    restored_branch: str = ""
    restored_paths: list[str] = field(default_factory=list)
    missing_paths: list[str] = field(default_factory=list)
    needs_restyle_job: bool = False

    def to_json(self) -> dict[str, Any]:
        payload = self.quote.to_json()
        payload.update(
            {
                "archivedBranch": self.archived_branch,
                "restoredBranch": self.restored_branch,
                "restoredCount": len(self.restored_paths),
                "missingCount": len(self.missing_paths),
                "needsRestyleJob": self.needs_restyle_job,
            }
        )
        return payload


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _onboarding_path(project_dir: Path) -> Path:
    return Path(project_dir) / ONBOARDING_REL


def current_media_style(project_dir: Path) -> tuple[str, str]:
    """(slug, resolved prefix) as the project renders TODAY.

    The graph is authoritative because it is what the render reads; onboarding
    is the fallback for a project whose graph has not been built yet.
    """
    from web.workspace_graph_v5 import is_direct_graph, load_graph_v5_authored

    graph = load_graph_v5_authored(Path(project_dir))
    if is_direct_graph(graph):
        project = graph.get("project") if isinstance(graph.get("project"), dict) else {}
        slug = str(project.get("media_style") or "").strip()
        prefix = str(project.get("media_style_prefix") or "").strip()
        if slug or prefix:
            return slug, resolve_media_style_prefix(prefix, slug)
    onboarding = _read_json(_onboarding_path(project_dir))
    slug = str(onboarding.get("mediaStyle") or "").strip()
    prefix = str(onboarding.get("mediaStylePrefix") or "").strip()
    return slug, resolve_media_style_prefix(prefix, slug)


def rendered_media_counts(project_dir: Path) -> tuple[int, int]:
    """(stills, clips) currently rendered in the project."""
    stills = 0
    clips = 0
    for rel in iter_media_rel_paths(Path(project_dir)):
        kind = classify_media_rel_path(rel)
        if kind == "still":
            stills += 1
        elif kind == "video":
            clips += 1
    return stills, clips


def quote_style_change(project_dir: Path, media_style: str) -> StyleQuote:
    """What switching to ``media_style`` would do. Reads only."""
    project_dir = Path(project_dir)
    slug = str(media_style or "").strip()
    if slug not in MEDIA_STYLE_PREFIX:
        raise MediaStyleError(f"unknown media style: {media_style!r}")
    current_slug, _ = current_media_style(project_dir)
    prefix = resolve_media_style_prefix(None, slug)
    stills, clips = rendered_media_counts(project_dir)
    branch = read_branch(project_dir, slug)

    if stills == 0 and clips == 0:
        mode = MODE_FREE
    elif branch is not None:
        mode = MODE_RESTORE
    else:
        mode = MODE_RESTYLE

    return StyleQuote(
        media_style=slug,
        media_style_prefix=prefix,
        mode=mode,
        # A restore or a free swap converts nothing, so it quotes nothing —
        # showing "40 images" beside a zero price reads as a bug.
        image_count=stills if mode == MODE_RESTYLE else 0,
        restyle_credits=restyle_credits(stills) if mode == MODE_RESTYLE else 0,
        clip_count=clips if mode == MODE_RESTYLE else 0,
        branch_available=branch is not None,
        current_media_style=current_slug,
    )


def _write_onboarding_style(project_dir: Path, slug: str, prefix: str) -> None:
    path = _onboarding_path(project_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    onboarding = _read_json(path)
    onboarding["mediaStyle"] = slug
    onboarding["mediaStylePrefix"] = prefix
    path.write_text(json.dumps(onboarding, indent=2) + "\n", encoding="utf-8")


def _write_graph_style(project_dir: Path, slug: str, prefix: str) -> int:
    """Set the style on the v5 ProjectNode. Returns the saved revision.

    Verified by re-reading: the canonical object and its mirror have disagreed
    before on this project shape, and a style change that only lands in the
    file nobody loads is worse than one that fails — the operator pays for a
    restyle into a style the renderer never adopts.
    """
    from pipeline.graph.v5.models import NarrativeGraphV5
    from web.workspace_graph_v5 import (
        _write_graph_v5,
        is_direct_graph,
        load_graph_v5_authored,
    )

    payload = load_graph_v5_authored(Path(project_dir))
    if not is_direct_graph(payload):
        # No graph yet: onboarding alone is correct, because graph creation
        # seeds the project node from it.
        return 0
    graph = NarrativeGraphV5.model_validate(payload)
    graph.project.media_style = slug
    graph.project.media_style_prefix = prefix
    graph.revision = int(getattr(graph, "revision", 1) or 1) + 1
    saved = _write_graph_v5(Path(project_dir), graph)

    verify = load_graph_v5_authored(Path(project_dir))
    verify_project = verify.get("project") if isinstance(verify.get("project"), dict) else {}
    if str(verify_project.get("media_style") or "") != slug:
        raise MediaStyleError(
            "media style did not persist: the graph re-read as "
            f"{verify_project.get('media_style')!r} after saving {slug!r}"
        )
    return int(getattr(saved, "revision", 0) or 0)


def apply_style_change(project_dir: Path, media_style: str) -> StyleChangeResult:
    """Change the project's media style, archiving/restoring media as needed.

    Order matters: the outgoing media is archived BEFORE the style is written,
    so a branch is always labelled with the style its pictures were made in.
    """
    project_dir = Path(project_dir)
    quote = quote_style_change(project_dir, media_style)
    current_slug, current_prefix = current_media_style(project_dir)
    result = StyleChangeResult(quote=quote)

    if quote.mode != MODE_FREE and current_slug and current_slug != quote.media_style:
        manifest = archive_branch(
            project_dir,
            current_slug,
            media_style_prefix=current_prefix,
        )
        result.archived_branch = manifest.media_style

    _write_onboarding_style(project_dir, quote.media_style, quote.media_style_prefix)
    _write_graph_style(project_dir, quote.media_style, quote.media_style_prefix)

    if quote.mode == MODE_RESTORE:
        restored = restore_branch(project_dir, quote.media_style)
        if restored is not None:
            result.restored_branch = quote.media_style
            result.restored_paths = list(restored.restored)
            result.missing_paths = list(restored.missing)
    elif quote.mode == MODE_RESTYLE:
        result.needs_restyle_job = True

    logger.info(
        "media style changed project=%s %s -> %s mode=%s archived=%s restored=%d",
        project_dir.name,
        current_slug or "(unset)",
        quote.media_style,
        quote.mode,
        result.archived_branch or "-",
        len(result.restored_paths),
    )
    return result


def media_style_state(project_dir: Path) -> dict[str, Any]:
    """Everything the Outline panel needs to render the style control."""
    project_dir = Path(project_dir)
    slug, prefix = current_media_style(project_dir)
    stills, clips = rendered_media_counts(project_dir)
    return {
        "mediaStyle": slug,
        "mediaStylePrefix": prefix,
        "renderedStills": stills,
        "renderedClips": clips,
        # No media yet → every style is a free swap. The UI uses this to decide
        # whether picking a style needs a confirmation at all.
        "changeIsFree": stills == 0 and clips == 0,
        "branches": [
            {
                "mediaStyle": item.media_style,
                "createdAt": item.created_at,
                "stillCount": item.still_count,
                "clipCount": item.video_count,
            }
            for item in list_branches(project_dir)
        ],
    }


__all__ = [
    "MODE_FREE",
    "MODE_RESTORE",
    "MODE_RESTYLE",
    "MediaStyleError",
    "StyleChangeResult",
    "StyleQuote",
    "apply_style_change",
    "current_media_style",
    "media_style_state",
    "quote_style_change",
    "rendered_media_counts",
]
