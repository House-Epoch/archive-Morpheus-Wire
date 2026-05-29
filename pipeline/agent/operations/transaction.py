"""Reusable all-or-nothing file transaction for project-scoped edits.

Generalizes the snapshot/rollback pattern that ``add_frame`` uses so any
multi-step edit (touching the manifest, graph, and/or media pointers) can be
made atomic without re-implementing the bookkeeping. Snapshot the listed
project files on entry, yield, and on any exception restore every file to its
pre-edit bytes (or delete files that did not exist before), so a partial
failure never leaves the project half-edited.
"""

from __future__ import annotations

import logging
import os
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

logger = logging.getLogger("agent.operations.transaction")


@contextmanager
def edited_project(project_dir: Path, paths: list[str | Path]) -> Iterator[None]:
    """Snapshot ``paths`` under ``project_dir``, yield, restore on exception.

    Files absent at entry are recorded as absent and removed on rollback.
    Restoration is best-effort but every failure is logged; the original
    exception is always re-raised so the caller never believes a failed edit
    succeeded.
    """
    snapshots: list[tuple[Path, bytes | None]] = []
    for raw in paths:
        target = Path(raw)
        if not target.is_absolute():
            target = project_dir / target
        snapshots.append((target, target.read_bytes() if target.exists() else None))

    try:
        yield
    except Exception:
        for target, content in snapshots:
            try:
                if content is None:
                    if target.exists():
                        target.unlink()
                else:
                    tmp = target.with_suffix(target.suffix + ".rollback.tmp")
                    target.parent.mkdir(parents=True, exist_ok=True)
                    tmp.write_bytes(content)
                    os.replace(tmp, target)
            except OSError:
                logger.exception("edited_project: rollback failed for %s", target)
        raise
