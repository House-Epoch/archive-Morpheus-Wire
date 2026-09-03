"""Per-chunk manifest commit for mass_edit.

Takes the list of ``(source_head_rel_path, new_artifact_rel_path)`` pairs
produced by the chunk's edit_media skills and:

1. Archives each current head onto the local revision stack (cap 3 deep)
2. Atomically promotes the new artifact to the head path

The studio reads ``frame_image_path(frame_id)`` (= ``frames/composed/
{frame_id}_gen.png``) for each frame's display image, so swapping the
file at that conventional path is what makes the edit visible. Supabase
Storage re-mirroring is a follow-up.

Returns a stable commit_id (uuid hex) so the ChunkResult can record it.
On any per-pair failure, the chunk is restored to its pre-commit state and
no pairs are reported as committed.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from pathlib import Path

from media.paths import frame_id_from_frame_image_path, frame_id_from_frame_video_path
from persistence.media_revisions import (
    MAX_REVISIONS,
    REVISIONS_DIRNAME,
    archive_head,
    promote_artifact_to_head,
)
from pipeline.storyatom.graph_handle import open_story_atom_graph
from pipeline.storyatom.production_state import production_state_path
from web.workspace_state import invalidate_workspace_snapshot_cache


logger = logging.getLogger("agent.operations.mass_edit.commit")


def _refresh_graph_after_media_edits(
    project_dir: Path,
    committed_pairs: list["EditPair"],
) -> None:
    """Stamp every committed image or clip head into production state.

    Story Atom authors the frames; Morpheus records what was drawn for them
    in ``graph/production_state.json`` keyed by the picture cid. Stamping here
    is what makes the Studio show the edited image and what keeps a later
    render from redrawing a frame the user just fixed.
    """
    if not committed_pairs:
        return
    sa = open_story_atom_graph(project_dir)
    touched = False
    for pair in committed_pairs:
        normalized = Path(pair.head_rel_path).as_posix().lstrip("./")
        if normalized.startswith("video/clips/"):
            frame_id = frame_id_from_frame_video_path(normalized)
            if not frame_id:
                continue
            artifact_id = (
                frame_id
                if frame_id.startswith(("clip_", "video_"))
                else f"video_{frame_id}"
            )
            sa.stamp_video(
                artifact_id,
                video_artifact_id=pair.head_rel_path,
                status="complete",
                frame_ids=[] if frame_id.startswith("clip_") else [frame_id],
                source="media_tools",
            )
            touched = True
            continue
        frame_id = frame_id_from_frame_image_path(pair.head_rel_path)
        if not frame_id:
            raise ValueError(
                f"committed media head is not a canonical Story Atom image or clip: "
                f"{pair.head_rel_path}"
            )
        sa.stamp_image(frame_id, image_artifact_id=pair.head_rel_path, status="complete", source="media_tools")
        touched = True
    if touched:
        sa.save_production()


@dataclass(frozen=True)
class EditPair:
    head_rel_path: str           # e.g. frames/composed/f_003_gen.png
    new_artifact_rel_path: str   # e.g. frames/composed/f_003_gen_edit_<ts>.png


@dataclass(frozen=True)
class CommitOutcome:
    commit_id: str
    committed_pairs: list[EditPair]
    failed_pairs: list[tuple[EditPair, str]]


@dataclass(frozen=True)
class _PathSnapshot:
    path: Path
    existed: bool
    content: bytes | None


def _revision_slot_paths(project_dir: Path, head_rel_path: str) -> list[Path]:
    head_path = Path(head_rel_path)
    rev_dir = project_dir / head_path.parent / REVISIONS_DIRNAME / head_path.stem
    base = head_path.stem.removesuffix("_gen")
    return [
        rev_dir / f"{base}_rev_{index}{head_path.suffix}"
        for index in range(MAX_REVISIONS)
    ]


def _capture_path(path: Path) -> _PathSnapshot:
    if not path.exists():
        return _PathSnapshot(path=path, existed=False, content=None)
    return _PathSnapshot(path=path, existed=True, content=path.read_bytes())


def _restore_path(snapshot: _PathSnapshot) -> None:
    if snapshot.existed:
        snapshot.path.parent.mkdir(parents=True, exist_ok=True)
        if snapshot.content is not None:
            snapshot.path.write_bytes(snapshot.content)
        return
    if snapshot.path.exists():
        snapshot.path.unlink()


def _capture_commit_state(project_dir: Path, edit_pairs: list[EditPair]) -> list[_PathSnapshot]:
    paths: list[Path] = []
    seen: set[Path] = set()
    for pair in edit_pairs:
        for path in [
            project_dir / pair.head_rel_path,
            project_dir / pair.new_artifact_rel_path,
            *_revision_slot_paths(project_dir, pair.head_rel_path),
        ]:
            if path not in seen:
                seen.add(path)
                paths.append(path)
    state_path = production_state_path(project_dir)
    if state_path not in seen:
        paths.append(state_path)
    return [_capture_path(path) for path in paths]


def _restore_commit_state(snapshots: list[_PathSnapshot]) -> None:
    for snapshot in snapshots:
        _restore_path(snapshot)


def _preflight_edit_pairs(
    project_dir: Path,
    edit_pairs: list[EditPair],
) -> list[tuple[EditPair, str]]:
    failures: list[tuple[EditPair, str]] = []
    for pair in edit_pairs:
        abs_new = project_dir / pair.new_artifact_rel_path
        if not abs_new.exists():
            failures.append(
                (pair, f"FileNotFoundError: {pair.new_artifact_rel_path}")
            )
    return failures


def commit_chunk_edits(
    project_dir: Path,
    edit_pairs: list[EditPair],
) -> CommitOutcome:
    commit_id = uuid.uuid4().hex
    committed: list[EditPair] = []
    failed = _preflight_edit_pairs(project_dir, edit_pairs)
    if failed:
        return CommitOutcome(
            commit_id=commit_id,
            committed_pairs=[],
            failed_pairs=failed,
        )

    snapshots = _capture_commit_state(project_dir, edit_pairs)
    try:
        for pair in edit_pairs:
            archive_head(project_dir, pair.head_rel_path)
            promote_artifact_to_head(
                project_dir,
                pair.new_artifact_rel_path,
                pair.head_rel_path,
            )
            committed.append(pair)
    except Exception as exc:
        logger.exception(
            "commit_chunk_edits: failed promoting %s → %s",
            pair.new_artifact_rel_path,
            pair.head_rel_path,
        )
        failed.append((pair, f"{type(exc).__name__}: {exc}"))
        try:
            _restore_commit_state(snapshots)
        except Exception:
            logger.exception("commit_chunk_edits: failed restoring chunk state")
        return CommitOutcome(
            commit_id=commit_id,
            committed_pairs=[],
            failed_pairs=failed,
        )

    try:
        _refresh_graph_after_media_edits(project_dir, committed)
    except Exception as exc:
        logger.exception("commit_chunk_edits: failed refreshing graph projection")
        failed.append((committed[-1], f"{type(exc).__name__}: {exc}"))
        try:
            _restore_commit_state(snapshots)
        except Exception:
            logger.exception("commit_chunk_edits: failed restoring graph-stamp state")
        return CommitOutcome(
            commit_id=commit_id,
            committed_pairs=[],
            failed_pairs=failed,
        )

    # Workspace snapshot cache holds the timeline + media URLs for the
    # studio. Mutating routes that flow through commit_chunk_edits
    # (edit, regenerate, extend, mass_edit per-chunk) all need this so
    # the next /api/projects/{id}/workspace call re-materializes with
    # the new heads rather than serving stale URLs.
    try:
        invalidate_workspace_snapshot_cache(project_dir)
    except Exception:
        logger.warning("commit_chunk_edits: workspace cache invalidation failed; UI may need a manual refresh")

    return CommitOutcome(
        commit_id=commit_id,
        committed_pairs=committed,
        failed_pairs=failed,
    )
