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
from typing import Any, Callable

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
MODE_NOOP = "noop"          # target already owns the current project heads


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

    Morpheus production state is authoritative because it is what native media
    renders read; onboarding is the seed before production exists.
    """
    from pipeline.storyatom.production_state import load_production_state

    production = load_production_state(Path(project_dir))
    slug = str(production.get("media_style") or "").strip()
    prefix = str(production.get("media_style_prefix") or "").strip()
    if slug or prefix:
        return slug, resolve_media_style_prefix(prefix, slug)
    onboarding = _read_json(_onboarding_path(project_dir))
    slug = str(onboarding.get("mediaStyle") or "").strip()
    prefix = str(onboarding.get("mediaStylePrefix") or "").strip()
    return slug, resolve_media_style_prefix(prefix, slug)


def _style_heads_match(project_dir: Path, slug: str) -> bool:
    """True only when every render authority already names ``slug``.

    Production is the runtime authority once it exists, but a claimed style
    mutation is not committed until onboarding has been durably synchronized
    too.  Treating a half-applied mutation as a no-op would strand that split
    authority and let the route return success without a worker replay.
    """
    from pipeline.storyatom.production_state import load_production_state

    production = load_production_state(Path(project_dir))
    production_slug = str(production.get("media_style") or "").strip()
    production_prefix = str(production.get("media_style_prefix") or "").strip()
    onboarding = _read_json(_onboarding_path(project_dir))
    onboarding_slug = str(onboarding.get("mediaStyle") or "").strip()
    if production_slug or production_prefix:
        return production_slug == slug and onboarding_slug == slug
    return onboarding_slug == slug


def rendered_media_counts(project_dir: Path) -> tuple[int, int]:
    """(stills, clips) currently rendered in the project."""
    from pipeline.storyatom.graph_handle import open_story_atom_graph

    story_atom = open_story_atom_graph(project_dir)
    if story_atom.ready:
        still_paths: set[str] = set()
        clip_paths: set[str] = set()
        for row in (story_atom.production.get("artifacts") or {}).values():
            if not isinstance(row, dict):
                continue
            image = str(row.get("image_artifact_id") or "").strip()
            video = str(row.get("video_artifact_id") or "").strip()
            if image:
                still_paths.add(image)
            if video:
                clip_paths.add(video)
        return len(still_paths), len(clip_paths)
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

    if current_slug and slug == current_slug and _style_heads_match(project_dir, slug):
        mode = MODE_NOOP
    elif stills == 0 and clips == 0:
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


def _write_production_style(
    project_dir: Path,
    slug: str,
    prefix: str,
    *,
    stale_video: bool = False,
) -> int:
    """Set the style on Morpheus production state. Returns its saved revision.

    Verified by re-reading: the canonical object and its mirror have disagreed
    before on this project shape, and a style change that only lands in the
    file nobody loads is worse than one that fails — the operator pays for a
    restyle into a style the renderer never adopts.
    """
    from pipeline.storyatom.production_state import load_production_state, save_production_state

    state = load_production_state(project_dir)
    state["media_style"] = slug
    state["media_style_prefix"] = prefix
    if stale_video:
        artifacts = state.get("artifacts")
        if isinstance(artifacts, dict):
            for cid, original in list(artifacts.items()):
                if not isinstance(original, dict):
                    continue
                status = str(original.get("status") or "").strip().lower()
                package_kind = str(
                    original.get("package_kind") or original.get("kind") or ""
                ).strip().lower()
                has_video = bool(
                    str(original.get("video_artifact_id") or "").strip()
                )
                current_clip_package = (
                    package_kind in {"clip", "video_clip"}
                    and status in {"complete", "success", "succeeded"}
                )
                if not has_video and not current_clip_package:
                    continue
                row = dict(original)
                row["status"] = "stale"
                row["stale_reason"] = "media_style_changed"
                artifacts[str(cid)] = row
    save_production_state(project_dir, state)
    return int(state.get("revision") or 0)


def apply_style_change(
    project_dir: Path,
    media_style: str,
    *,
    checkpoint: Callable[[], None] | None = None,
    replay: bool = False,
) -> StyleChangeResult:
    """Change the project's media style, archiving/restoring media as needed.

    Order matters: the outgoing media is archived BEFORE the style is written,
    so a branch is always labelled with the style its pictures were made in.
    ``checkpoint`` is a backward-compatible lease/cancellation seam. Any
    exception it raises is propagated unchanged before the next mutation.
    ``replay`` is for a claimed durable job recovering after a partial local
    mutation: when both style files already name the target it reconstructs the
    original free/restore/restyle action from media + branch state instead of
    treating the half-finished operation as a user no-op.
    """
    def _checkpoint() -> None:
        if checkpoint is not None:
            checkpoint()

    project_dir = Path(project_dir)
    _checkpoint()
    quote = quote_style_change(project_dir, media_style)
    if replay and quote.mode == MODE_NOOP:
        stills, clips = rendered_media_counts(project_dir)
        branch = read_branch(project_dir, quote.media_style)
        quote.mode = (
            MODE_FREE
            if stills == 0 and clips == 0
            else MODE_RESTORE
            if branch is not None
            else MODE_RESTYLE
        )
        quote.image_count = stills if quote.mode == MODE_RESTYLE else 0
        quote.restyle_credits = (
            restyle_credits(stills) if quote.mode == MODE_RESTYLE else 0
        )
        quote.clip_count = clips if quote.mode == MODE_RESTYLE else 0
        quote.branch_available = branch is not None
    _checkpoint()
    current_slug, current_prefix = current_media_style(project_dir)
    result = StyleChangeResult(quote=quote)
    if quote.mode == MODE_NOOP:
        _checkpoint()
        return result

    if quote.mode != MODE_FREE and current_slug and current_slug != quote.media_style:
        _checkpoint()
        manifest = archive_branch(
            project_dir,
            current_slug,
            media_style_prefix=current_prefix,
            checkpoint=checkpoint,
        )
        _checkpoint()
        result.archived_branch = manifest.media_style

    _checkpoint()
    _write_onboarding_style(project_dir, quote.media_style, quote.media_style_prefix)
    _checkpoint()
    # The style stamp and clip invalidation are one production-state commit.
    # Keeping the old video pointer preserves branch restore, while STALE makes
    # the standard package/spend planner authorize the required re-render.
    _write_production_style(
        project_dir,
        quote.media_style,
        quote.media_style_prefix,
        stale_video=quote.mode == MODE_RESTYLE,
    )
    _checkpoint()

    if quote.mode == MODE_RESTORE:
        restored = restore_branch(
            project_dir,
            quote.media_style,
            checkpoint=checkpoint,
        )
        _checkpoint()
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
    "MODE_NOOP",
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
