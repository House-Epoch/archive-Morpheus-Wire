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
On any per-pair failure, partial commits already applied are kept (the
chunk's earlier successful renames stand) and the commit_id reflects
only what landed; the caller decides whether to halt the operation.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from pathlib import Path

from media.paths import frame_id_from_frame_image_path
from persistence.media_revisions import (
    archive_head,
    promote_artifact_to_head,
)
from pipeline.graph.store import GraphStore
from pipeline.graph.runtime_state import mark_frame_composed, save_graph_projection


logger = logging.getLogger("agent.operations.mass_edit.commit")


def _refresh_graph_after_frame_edits(
    project_dir: Path,
    committed_pairs: list["EditPair"],
) -> None:
    if not committed_pairs:
        return
    store = GraphStore(project_dir)
    if not store.exists():
        return
    graph = store.load()
    touched = False
    for pair in committed_pairs:
        frame_id = frame_id_from_frame_image_path(pair.head_rel_path)
        mark_frame_composed(
            graph,
            frame_id,
            pair.head_rel_path,
            actor="media_tools",
            phase="media_tools",
        )
        touched = True
    if touched:
        save_graph_projection(graph, project_dir, store=store)


@dataclass(frozen=True)
class EditPair:
    head_rel_path: str           # e.g. frames/composed/f_003_gen.png
    new_artifact_rel_path: str   # e.g. frames/composed/f_003_gen_edit_<ts>.png


@dataclass(frozen=True)
class CommitOutcome:
    commit_id: str
    committed_pairs: list[EditPair]
    failed_pairs: list[tuple[EditPair, str]]


def commit_chunk_edits(
    project_dir: Path,
    edit_pairs: list[EditPair],
) -> CommitOutcome:
    commit_id = uuid.uuid4().hex
    committed: list[EditPair] = []
    failed: list[tuple[EditPair, str]] = []

    for pair in edit_pairs:
        try:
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
        _refresh_graph_after_frame_edits(project_dir, committed)
    except Exception:
        logger.exception("commit_chunk_edits: failed refreshing graph projection")

    return CommitOutcome(
        commit_id=commit_id,
        committed_pairs=committed,
        failed_pairs=failed,
    )
