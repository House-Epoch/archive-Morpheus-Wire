"""Local per-media revision stack — file-backed, 3 deep, additive.

Each head artifact (e.g. ``frames/composed/f_003_gen.png``) can be displaced
by an edit. The displaced bytes are archived to a sibling revisions
directory so a later revert can restore them:

    frames/composed/.revisions/{frame_id}/
        {frame_id}_rev_0.png   ← most recently displaced
        {frame_id}_rev_1.png
        {frame_id}_rev_2.png   ← oldest retained; older are pruned

We keep this file-only for now — there is no Supabase ``media_revisions``
row tied to a revision yet. A cloud-side audit trail is a follow-up.
"""

from __future__ import annotations

import logging
import os
import shutil
from pathlib import Path


logger = logging.getLogger("persistence.media_revisions")


REVISIONS_DIRNAME = ".revisions"
MAX_REVISIONS = 3


def _revisions_dir(project_dir: Path, head_rel_path: str) -> Path:
    head_path = Path(head_rel_path)
    return project_dir / head_path.parent / REVISIONS_DIRNAME / head_path.stem


def _revision_filename(stem: str, suffix: str, index: int) -> str:
    base = stem.removesuffix("_gen")
    return f"{base}_rev_{index}{suffix}"


def revision_paths(project_dir: Path, head_rel_path: str) -> list[Path]:
    """Return existing revision file paths for ``head_rel_path``, newest first."""

    head_path = Path(head_rel_path)
    rev_dir = _revisions_dir(project_dir, head_rel_path)
    if not rev_dir.exists():
        return []
    out: list[Path] = []
    for i in range(MAX_REVISIONS):
        candidate = rev_dir / _revision_filename(head_path.stem, head_path.suffix, i)
        if candidate.exists():
            out.append(candidate)
    return out


def archive_head(project_dir: Path, head_rel_path: str) -> Path | None:
    """Push the current head file onto the revision stack.

    Shifts existing rev_0 → rev_1, rev_1 → rev_2, drops rev_2 if present.
    Then copies the current head bytes into rev_0. Returns the path of the
    new rev_0 file, or ``None`` when there is no head file to archive.

    Idempotent in the sense that a missing head is a no-op. Never raises
    if the revisions directory needs to be created.
    """

    abs_head = project_dir / head_rel_path
    if not abs_head.exists():
        return None

    head_path = Path(head_rel_path)
    rev_dir = _revisions_dir(project_dir, head_rel_path)
    rev_dir.mkdir(parents=True, exist_ok=True)

    # Shift rev_{N-1} → rev_N from oldest to newest so we don't overwrite.
    for i in range(MAX_REVISIONS - 1, 0, -1):
        src = rev_dir / _revision_filename(head_path.stem, head_path.suffix, i - 1)
        dst = rev_dir / _revision_filename(head_path.stem, head_path.suffix, i)
        if src.exists():
            os.replace(src, dst)
    # Drop anything beyond the cap (defensive — older naming schemes etc.)
    over = rev_dir / _revision_filename(head_path.stem, head_path.suffix, MAX_REVISIONS)
    if over.exists():
        over.unlink()

    rev0 = rev_dir / _revision_filename(head_path.stem, head_path.suffix, 0)
    shutil.copy2(abs_head, rev0)
    return rev0


def promote_artifact_to_head(
    project_dir: Path,
    new_artifact_rel_path: str,
    head_rel_path: str,
) -> Path:
    """Replace the head with ``new_artifact_rel_path``.

    Caller is responsible for calling ``archive_head`` first if they want
    the prior head retained on the revision stack. The new artifact file
    is moved into place via ``os.replace`` so the swap is atomic on POSIX.
    """

    abs_new = project_dir / new_artifact_rel_path
    abs_head = project_dir / head_rel_path
    abs_head.parent.mkdir(parents=True, exist_ok=True)
    os.replace(abs_new, abs_head)
    return abs_head


def restore_revision_at_index(
    project_dir: Path,
    head_rel_path: str,
    index: int,
) -> Path | None:
    """Rotate rev_{index} into the head slot, preserving prior stack content.

    Used by the RevertHistoryMenu when the user picks a specific prior
    revision instead of the implicit one-step undo (pop_revision_to_head).

    Semantics (rotation, not swap):
        Before: head=X,  rev_0=A,  rev_1=B,  rev_2=C
        After restore index=2: head=C,  rev_0=X,  rev_1=A,  rev_2=B

    Each call moves rev_{index} to the head and pushes the displaced
    head onto rev_0, shifting the intermediate revisions. Nothing is
    dropped unless the stack was already full before the rotation —
    which is fine, the slot was already capped at MAX_REVISIONS.

    Returns the new head path, or None when rev_{index} is empty.
    """

    if index < 0 or index >= MAX_REVISIONS:
        raise ValueError(f"index must be in 0..{MAX_REVISIONS - 1}, got {index}")

    head_path = Path(head_rel_path)
    rev_dir = _revisions_dir(project_dir, head_rel_path)
    abs_head = project_dir / head_rel_path

    rev_files = [
        rev_dir / _revision_filename(head_path.stem, head_path.suffix, i)
        for i in range(MAX_REVISIONS)
    ]
    if not rev_files[index].exists():
        return None

    # Read all relevant bytes into memory (revisions are small images).
    head_bytes = abs_head.read_bytes() if abs_head.exists() else None
    rev_bytes = [p.read_bytes() if p.exists() else None for p in rev_files]

    # Build new arrangement: new_head = rev[index]; new_rev_0 = head;
    # then prior rev_0..rev_{index-1} shift to rev_1..rev_index; rev_{index+1}..
    # rev_2 stay in place.
    new_head = rev_bytes[index]
    new_revs: list[bytes | None] = [None] * MAX_REVISIONS
    new_revs[0] = head_bytes
    for i in range(index):
        new_revs[i + 1] = rev_bytes[i]
    for i in range(index + 1, MAX_REVISIONS):
        new_revs[i] = rev_bytes[i]

    abs_head.parent.mkdir(parents=True, exist_ok=True)
    rev_dir.mkdir(parents=True, exist_ok=True)
    if new_head is not None:
        abs_head.write_bytes(new_head)
    elif abs_head.exists():
        abs_head.unlink()
    for path, content in zip(rev_files, new_revs):
        if content is None:
            if path.exists():
                path.unlink()
        else:
            path.write_bytes(content)
    return abs_head


def pop_revision_to_head(project_dir: Path, head_rel_path: str) -> Path | None:
    """Swap rev_0 with the current head.

    Spec-correct semantics from the working-tree plan ("revert = swap
    pointer + push current to top of stack"). rev_1 and rev_2 are left
    untouched so they remain available for inspection or for a future
    restore-to-revision-N primitive. Calling pop twice in a row returns
    you to the original state.

    Returns the new head path, or ``None`` if there is no rev_0 to swap.
    """

    head_path = Path(head_rel_path)
    rev_dir = _revisions_dir(project_dir, head_rel_path)
    rev0 = rev_dir / _revision_filename(head_path.stem, head_path.suffix, 0)
    if not rev0.exists():
        return None
    abs_head = project_dir / head_rel_path
    if abs_head.exists():
        tmp = rev0.with_suffix(rev0.suffix + ".swap.tmp")
        os.replace(rev0, tmp)
        os.replace(abs_head, rev0)
        os.replace(tmp, abs_head)
    else:
        abs_head.parent.mkdir(parents=True, exist_ok=True)
        os.replace(rev0, abs_head)
    return abs_head
