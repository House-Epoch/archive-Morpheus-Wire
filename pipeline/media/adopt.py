"""Registering pictures that were drawn before Morpheus kept the register.

A film rendered 34 frames. They are on disk, they are correct, they were paid
for — and Morpheus's production state has no record of a single one of them,
because they were drawn by the older media runtime, which named its output after
its own frame id (``frame_beat_scene_0001_01_frame_scene_0001_0001_gen.png``)
rather than after the Story Atom cid (``frame_scene_0001_0001``) and never
stamped the overlay.

Everything that reads the overlay therefore believes the film has no pictures:
the Frames tab shows `imageUrl: null` on 34 shots, and a recast has no target to
edit. Re-rendering would fix the register by spending the money a second time
for pictures that already exist and are already right.

So they are adopted instead: the file is found by the cid its name contains, and
the overlay is stamped to point at it.

Adopted pictures **are** fingerprinted, with the story as it stands today.

The alternative — leaving the fingerprint off — looks more honest and is worse.
:meth:`StoryAtomGraph.unit_is_current` treats an unstamped artifact as current,
so that "I cannot tell" never silently re-bills the operator. That is right when
nothing has changed, and it is a trap afterwards: an unstamped picture is
current *no matter what happens to the story*, so a user could edit a shot's
lighting through the agent, watch the graph accept it, and never see the frame
redraw. The picture would stay adopted and stale forever.

Stamping today's inputs costs nothing that the absent stamp was buying — neither
one re-bills at adoption, because both read as current — and it restores the
invalidation the absent stamp quietly disabled. It asserts that a picture drawn
from this story matches this story, which is the assumption adoption is already
making by adopting it at all.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

LOGGER = logging.getLogger(__name__)

_IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp")

#: Where composed pictures live, whichever runtime drew them.
PICTURE_DIRS = (Path("frames") / "composed", Path("frames"), Path("pages"))

#: Where rendered clips live.
CLIP_DIRS = (Path("video") / "clips", Path("video"))

_VIDEO_SUFFIXES = (".mp4", ".webm", ".mov")

#: Working files the whisper-extend protocol leaves beside the finished clip.
#: They are stages of one clip, not clips, and adopting one would put a raw
#: tail or a continuation-only fragment on the timeline in place of the cut.
_CLIP_WORKING_MARKERS = (
    "_extended_continuation_only",
    "_extended_raw",
    "_extended_tail",
    "_source",
)


def _candidates(project_dir: Path) -> list[Path]:
    found: list[Path] = []
    for folder in PICTURE_DIRS:
        directory = project_dir / folder
        if not directory.is_dir():
            continue
        for path in sorted(directory.iterdir()):
            if path.is_file() and path.suffix.lower() in _IMAGE_SUFFIXES:
                found.append(path)
    return found


def has_legacy_media_candidates(project_dir: Path | str) -> bool:
    """Return whether a local tree contains media that may need adoption.

    This check deliberately does not open the Story Atom graph. Web workspace
    refreshes run frequently, and parsing a mature graph merely to discover
    that no migration-era files exist can block the sidecar event loop for
    seconds on every poll.
    """
    root = Path(project_dir)
    if _candidates(root):
        return True
    for folder in CLIP_DIRS:
        directory = root / folder
        if not directory.is_dir():
            continue
        if any(
            path.is_file()
            and path.suffix.lower() in _VIDEO_SUFFIXES
            and not any(marker in path.stem for marker in _CLIP_WORKING_MARKERS)
            for path in directory.iterdir()
        ):
            return True
    return False


def _names(cid: str, path: Path) -> bool:
    """Does this filename name this cid?

    Delimited rather than a bare substring: ``frame_scene_0001_0001`` must not
    match ``frame_scene_0001_00010``. Every real name either is the cid or
    carries it followed by a separator (``..._frame_scene_0001_0001_gen``).
    """
    stem = path.stem
    return stem == cid or f"{cid}_" in f"{stem}_"


def adopt_rendered_pictures(sa: Any, *, dry_run: bool = False) -> dict[str, str]:
    """Point the overlay at pictures that are already on disk.

    Returns ``{picture cid: relative path adopted}``. Pictures the overlay
    already knows about are left alone — this only fills gaps, so it can be run
    again safely and will not overwrite a fingerprinted artifact with an
    unfingerprinted one.
    """
    project_dir = Path(sa.project_dir)
    available = _candidates(project_dir)
    if not available:
        return {}

    adopted: dict[str, str] = {}
    artifacts = sa.production.get("artifacts") or {}
    for picture in sa.pictures():
        existing = sa.image_artifact(picture.cid)
        if existing:
            # Registered, but from before fingerprints — or by an earlier run of
            # this function, back when it deliberately left the stamp off. Such
            # a picture reads as current for ever and can never be invalidated
            # by an edit, so the fingerprint is filled in without touching the
            # path it already points at.
            record = artifacts.get(picture.cid)
            if isinstance(record, dict) and not str(record.get("input_hash") or "").strip():
                adopted[picture.cid] = existing
                if not dry_run:
                    sa.stamp_image(
                        picture.cid,
                        image_artifact_id=existing,
                        input_hash=sa.unit_input_hash(picture),
                    )
            continue
        matches = [path for path in available if _names(picture.cid, path)]
        if not matches:
            continue
        if len(matches) > 1:
            # Prefer the most specific name, then the shortest, so a
            # "_gen" original wins over a derived variant of it.
            matches.sort(key=lambda path: (len(path.stem), path.stem))
        chosen = matches[0]
        rel = chosen.relative_to(project_dir).as_posix()
        adopted[picture.cid] = rel
        if not dry_run:
            sa.stamp_image(
                picture.cid,
                image_artifact_id=rel,
                input_hash=sa.unit_input_hash(picture),
            )

    if adopted and not dry_run:
        sa.save_production()
    LOGGER.info(
        "pictures_adopted count=%d dry_run=%s sample=%s",
        len(adopted),
        dry_run,
        next(iter(adopted.items()), ("-", "-"))[1],
    )
    return adopted


def adopt_rendered_clips(sa: Any, *, dry_run: bool = False) -> dict[str, str]:
    """Point the overlay at clips that are already on disk.

    The same mismatch as the pictures, one stage later: the older runtime keyed
    its clip records by its own frame id
    (``video_frame_beat_scene_0001_01_frame_scene_0001_0002``) while the graph
    asks for ``video_`` + the Story Atom cid, so every lookup missed and the
    Video panel showed nothing for clips that had rendered and been paid for.
    """
    project_dir = Path(sa.project_dir)
    available: list[Path] = []
    for folder in CLIP_DIRS:
        directory = project_dir / folder
        if not directory.is_dir():
            continue
        for path in sorted(directory.iterdir()):
            if not path.is_file() or path.suffix.lower() not in _VIDEO_SUFFIXES:
                continue
            if any(marker in path.stem for marker in _CLIP_WORKING_MARKERS):
                continue
            available.append(path)
    if not available:
        return {}

    adopted: dict[str, str] = {}
    for picture in sa.pictures():
        if sa.video_artifact(picture.cid):
            continue
        matches = [path for path in available if _names(picture.cid, path)]
        if not matches:
            continue
        # Shortest stem wins: the finished clip is named for the frame, and a
        # longer name is a stage of it rather than the clip itself.
        matches.sort(key=lambda path: (len(path.stem), path.stem))
        rel = matches[0].relative_to(project_dir).as_posix()
        adopted[picture.cid] = rel
        if not dry_run:
            sa.stamp_video(f"video_{picture.cid}", video_artifact_id=rel, frame_ids=[picture.cid])

    if adopted and not dry_run:
        sa.save_production()
    LOGGER.info("clips_adopted count=%d dry_run=%s", len(adopted), dry_run)
    return adopted


def adopt_legacy_media_once(sa: Any) -> dict[str, dict[str, str]]:
    """One-time migration of paid media created by the retired runtime.

    The asset overlay is the durable migration boundary: it already owns
    production-state writes and runs after scaffold hydration. A marker avoids
    rescanning a large film on every workspace refresh, while a project with no
    legacy media is left unmarked so a later full worker hydrate can still
    expose files that need adopting.
    """
    meta = sa.production.setdefault("meta", {})
    if isinstance(meta, dict) and meta.get("legacy_media_adoption_v1"):
        return {"pictures": {}, "clips": {}}

    picture_candidates = _candidates(Path(sa.project_dir))
    clip_candidates = []
    for folder in CLIP_DIRS:
        directory = Path(sa.project_dir) / folder
        if directory.is_dir():
            clip_candidates.extend(
                path
                for path in directory.iterdir()
                if path.is_file() and path.suffix.lower() in _VIDEO_SUFFIXES
            )
    if not picture_candidates and not clip_candidates:
        return {"pictures": {}, "clips": {}}

    pictures = adopt_rendered_pictures(sa)
    clips = adopt_rendered_clips(sa)
    meta = sa.production.setdefault("meta", {})
    if isinstance(meta, dict):
        meta["legacy_media_adoption_v1"] = {
            "pictures": len(pictures),
            "clips": len(clips),
        }
    sa.save_production()
    return {"pictures": pictures, "clips": clips}


__all__ = [
    "CLIP_DIRS",
    "PICTURE_DIRS",
    "adopt_rendered_clips",
    "adopt_rendered_pictures",
    "adopt_legacy_media_once",
    "has_legacy_media_candidates",
]
