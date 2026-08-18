"""Per-media-style snapshots of a project's rendered media.

Changing a project's media style after it has rendered is destructive by
nature: every plate, frame and page has to become a different picture. A
*branch* is the escape hatch — the whole rendered set is copied aside under the
style it was rendered in, so switching back later is a file copy instead of
another paid render.

    media_branches/<style_slug>/
        branch.json                     manifest: style, prefix, graph revision,
                                        created_at, one row per archived file
        cast/composites/cast_mei_ref.png
        frames/composed/f_001_gen.png
        video/clips/clip_f_001.mp4
        ...                             the head bytes, at their project paths

Deliberately NOT built on ``persistence.media_revisions``. That is a 3-deep
per-asset LIFO stack for single-image edits: pushing a whole project onto it
would evict the operator's real edit history on every style change, and it
restores one asset at a time with no way to move a set back together.

File-only, like media_revisions — the branch lives inside the project tree and
rides the normal asset sync. There is no Supabase table for branches.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import shutil
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable


logger = logging.getLogger("persistence.media_branches")


Checkpoint = Callable[[], None]


def _checkpoint(callback: Checkpoint | None) -> None:
    if callback is not None:
        callback()


MEDIA_BRANCHES_DIRNAME = "media_branches"
BRANCH_MANIFEST_NAME = "branch.json"

# Rendered media, by project-relative prefix, split by what a style change can
# do to it. Stills are convertible in place (prunaai/p-image-edit); video is
# not convertible at all and has to be re-rendered from the restyled frames.
#
# An explicit table rather than persistence.assets.guess_asset_kind: that
# function answers "which storage bucket", and it has no branch for
# ``comic/pages/`` (a page reads as a generic project_file), which would have
# left the one image a comic reader actually looks at out of every branch.
# Age plates share cast/composites/ with the base (cast_age_identity_path), and
# a state variant is cast/variants/ or the older cast/states/ — both are live in
# the wild, so both are here.
STILL_MEDIA_PREFIXES: tuple[str, ...] = (
    "cast/composites/",
    "cast/variants/",
    "cast/states/",
    "props/generated/",
    "props/variants/",
    "locations/primary/",
    "locations/variants/",
    "locations/grids/",
    "frames/composed/",
    "comic/pages/",
    "storyboard/",
)
VIDEO_MEDIA_PREFIXES: tuple[str, ...] = (
    "video/clips/",
    "video/export/",
)
# The cover is one file rather than a directory, and it is a rendered image
# like any other — a live-action cover on a project that turned anime is the
# first thing anyone sees on the project card.
STILL_MEDIA_FILES: tuple[str, ...] = ("reports/project_cover.png",)

STILL_SUFFIXES = frozenset({".png", ".jpg", ".jpeg", ".webp"})
VIDEO_SUFFIXES = frozenset({".mp4", ".mov", ".webm"})

# Never branch these, even under a prefix above: derived conditioning copies the
# next render rebuilds, and the revision stacks / other branches themselves.
EXCLUDED_PATH_PARTS: tuple[str, ...] = (
    f"/{MEDIA_BRANCHES_DIRNAME}/",
    "/.revisions/",
    "/_video_input/",
    "/composites_video_input/",
    "/composed_video_input/",
    "/ref_packs/",
)


@dataclass(frozen=True)
class BranchEntry:
    """One archived file."""

    rel_path: str
    sha256: str
    bytes: int
    media: str  # "still" | "video"


@dataclass
class BranchManifest:
    """What a branch holds, and what it was rendered from."""

    media_style: str
    media_style_prefix: str = ""
    graph_revision: int = 0
    created_at: str = ""
    entries: list[BranchEntry] = field(default_factory=list)

    @property
    def still_count(self) -> int:
        return sum(1 for entry in self.entries if entry.media == "still")

    @property
    def video_count(self) -> int:
        return sum(1 for entry in self.entries if entry.media == "video")

    def to_json(self) -> dict:
        return {
            "mediaStyle": self.media_style,
            "mediaStylePrefix": self.media_style_prefix,
            "graphRevision": self.graph_revision,
            "createdAt": self.created_at,
            "entries": [asdict(entry) for entry in self.entries],
        }

    @classmethod
    def from_json(cls, payload: dict) -> "BranchManifest":
        entries: list[BranchEntry] = []
        for row in payload.get("entries") or []:
            if not isinstance(row, dict):
                continue
            rel = str(row.get("rel_path") or "").strip()
            if not rel:
                continue
            entries.append(
                BranchEntry(
                    rel_path=rel,
                    sha256=str(row.get("sha256") or ""),
                    bytes=int(row.get("bytes") or 0),
                    media=str(row.get("media") or "still"),
                )
            )
        return cls(
            media_style=str(payload.get("mediaStyle") or ""),
            media_style_prefix=str(payload.get("mediaStylePrefix") or ""),
            graph_revision=int(payload.get("graphRevision") or 0),
            created_at=str(payload.get("createdAt") or ""),
            entries=entries,
        )


def branch_slug(media_style: str) -> str:
    """Filesystem-safe directory name for a style slug.

    Styles are already lower_snake_case table keys, but a project can carry a
    hand-written one from onboarding, and that string reaches a path here.
    """
    text = str(media_style or "").strip().lower()
    safe = re.sub(r"[^a-z0-9_.-]+", "_", text).strip("._-")
    return safe or "unknown_style"


def branches_root(project_dir: Path | str) -> Path:
    return Path(project_dir) / MEDIA_BRANCHES_DIRNAME


def branch_dir(project_dir: Path | str, media_style: str) -> Path:
    return branches_root(project_dir) / branch_slug(media_style)


def classify_media_rel_path(rel_path: str) -> str:
    """``"still"``, ``"video"`` or ``""`` for a project-relative path."""
    rel = str(rel_path or "").strip().replace("\\", "/").lstrip("/")
    if not rel:
        return ""
    probe = f"/{rel}"
    if any(part in probe for part in EXCLUDED_PATH_PARTS):
        return ""
    suffix = Path(rel).suffix.lower()
    if rel in STILL_MEDIA_FILES and suffix in STILL_SUFFIXES:
        return "still"
    if rel.startswith(STILL_MEDIA_PREFIXES) and suffix in STILL_SUFFIXES:
        return "still"
    if rel.startswith(VIDEO_MEDIA_PREFIXES) and suffix in VIDEO_SUFFIXES:
        return "video"
    return ""


def iter_media_rel_paths(project_dir: Path | str) -> list[str]:
    """Every rendered media file in the project, sorted, branch dirs excluded."""
    root = Path(project_dir)
    found: list[str] = []
    for candidate in root.rglob("*"):
        if not candidate.is_file():
            continue
        try:
            rel = candidate.relative_to(root).as_posix()
        except ValueError:  # pragma: no cover - rglob yields children only
            continue
        if classify_media_rel_path(rel):
            found.append(rel)
    return sorted(found)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def manifest_path(project_dir: Path | str, media_style: str) -> Path:
    return branch_dir(project_dir, media_style) / BRANCH_MANIFEST_NAME


def read_branch(project_dir: Path | str, media_style: str) -> BranchManifest | None:
    """The branch manifest for ``media_style``, or None when there is no branch."""
    path = manifest_path(project_dir, media_style)
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        logger.warning("unreadable branch manifest: %s", path, exc_info=True)
        return None
    if not isinstance(payload, dict):
        return None
    return BranchManifest.from_json(payload)


def has_branch(project_dir: Path | str, media_style: str) -> bool:
    return read_branch(project_dir, media_style) is not None


def list_branches(project_dir: Path | str) -> list[BranchManifest]:
    """Every branch this project holds, newest first."""
    root = branches_root(project_dir)
    if not root.is_dir():
        return []
    manifests: list[BranchManifest] = []
    for child in sorted(root.iterdir()):
        if not child.is_dir():
            continue
        manifest = read_branch(project_dir, child.name)
        if manifest is not None:
            manifests.append(manifest)
    manifests.sort(key=lambda item: item.created_at, reverse=True)
    return manifests


def archive_branch(
    project_dir: Path | str,
    media_style: str,
    *,
    media_style_prefix: str = "",
    graph_revision: int = 0,
    rel_paths: list[str] | None = None,
    now: datetime | None = None,
    checkpoint: Checkpoint | None = None,
) -> BranchManifest:
    """Copy the project's rendered media into the branch for ``media_style``.

    Copies, never moves: the heads stay in place because the restyle that
    follows reads them as its source, and a failed style change must leave the
    project exactly as it was.

    Re-archiving an existing branch REPLACES it. The branch means "what this
    project looked like in this style", and the newest render in that style is
    that, by definition — keeping the older copy would restore a project to a
    state its own graph no longer describes.
    """
    root = Path(project_dir)
    target = branch_dir(root, media_style)
    paths = list(rel_paths) if rel_paths is not None else iter_media_rel_paths(root)

    # The caller may couple this to a durable project lease. Check immediately
    # before every filesystem mutation and after each potentially long copy so
    # a lost owner cannot continue into the next branch entry.
    _checkpoint(checkpoint)
    if target.exists():
        shutil.rmtree(target, ignore_errors=True)
        _checkpoint(checkpoint)
    _checkpoint(checkpoint)
    target.mkdir(parents=True, exist_ok=True)
    _checkpoint(checkpoint)

    entries: list[BranchEntry] = []
    for rel in paths:
        media = classify_media_rel_path(rel)
        if not media:
            continue
        source = root / rel
        if not source.is_file():
            continue
        destination = target / rel
        _checkpoint(checkpoint)
        destination.parent.mkdir(parents=True, exist_ok=True)
        _checkpoint(checkpoint)
        shutil.copy2(source, destination)
        _checkpoint(checkpoint)
        entries.append(
            BranchEntry(
                rel_path=rel,
                sha256=_sha256(source),
                bytes=source.stat().st_size,
                media=media,
            )
        )

    stamp = (now or datetime.now(timezone.utc)).isoformat()
    manifest = BranchManifest(
        media_style=str(media_style or ""),
        media_style_prefix=str(media_style_prefix or ""),
        graph_revision=int(graph_revision or 0),
        created_at=stamp,
        entries=entries,
    )
    _checkpoint(checkpoint)
    (target / BRANCH_MANIFEST_NAME).write_text(
        json.dumps(manifest.to_json(), indent=2) + "\n", encoding="utf-8"
    )
    _checkpoint(checkpoint)
    logger.info(
        "archived media branch style=%s stills=%d clips=%d",
        manifest.media_style,
        manifest.still_count,
        manifest.video_count,
    )
    return manifest


@dataclass
class RestoreResult:
    """What a restore put back, and what it could not."""

    manifest: BranchManifest
    restored: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.missing


def restore_branch(
    project_dir: Path | str,
    media_style: str,
    *,
    checkpoint: Checkpoint | None = None,
) -> RestoreResult | None:
    """Copy a branch's files back over the project heads.

    Returns None when no branch exists for ``media_style`` — the caller then
    knows this style has to be rendered (or restyled) rather than restored.

    The caller is responsible for archiving the CURRENT media first if it wants
    to keep it, and for re-stamping the graph from ``manifest.entries``: a
    restored file that no graph node points at is invisible to the studio, and
    is deleted by the next unlink-after-sync.
    """
    root = Path(project_dir)
    manifest = read_branch(root, media_style)
    if manifest is None:
        return None
    _checkpoint(checkpoint)
    source_root = branch_dir(root, media_style)
    result = RestoreResult(manifest=manifest)
    for entry in manifest.entries:
        source = source_root / entry.rel_path
        if not source.is_file():
            # An entry the branch promised and cannot produce. Reported rather
            # than raised: restoring 40 of 41 plates and naming the missing one
            # beats refusing the whole switch.
            result.missing.append(entry.rel_path)
            continue
        destination = root / entry.rel_path
        _checkpoint(checkpoint)
        destination.parent.mkdir(parents=True, exist_ok=True)
        _checkpoint(checkpoint)
        shutil.copy2(source, destination)
        _checkpoint(checkpoint)
        result.restored.append(entry.rel_path)
    logger.info(
        "restored media branch style=%s restored=%d missing=%d",
        manifest.media_style,
        len(result.restored),
        len(result.missing),
    )
    return result


__all__ = [
    "BRANCH_MANIFEST_NAME",
    "MEDIA_BRANCHES_DIRNAME",
    "STILL_MEDIA_FILES",
    "STILL_MEDIA_PREFIXES",
    "VIDEO_MEDIA_PREFIXES",
    "BranchEntry",
    "BranchManifest",
    "RestoreResult",
    "archive_branch",
    "branch_dir",
    "branch_slug",
    "branches_root",
    "classify_media_rel_path",
    "has_branch",
    "iter_media_rel_paths",
    "list_branches",
    "manifest_path",
    "read_branch",
    "restore_branch",
]
