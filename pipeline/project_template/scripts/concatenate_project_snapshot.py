#!/usr/bin/env python3
"""Per-project wrapper for the shared project report generator."""

from __future__ import annotations

import sys
import os
from pathlib import Path


# Walk up until we find the repo root (the directory that contains
# pipeline/project_report.py). This must be robust across two on-disk layouts:
#   legacy flat:   projects/{project_id}/scripts/            → parents[3]
#   per-user:      projects/{owner_user_id}/{project_id}/scripts/ → parents[4]
# Rather than hardcoding a parent index that breaks when the layout
# shifts, walk the parent chain until the marker module is found.
def _find_repo_root(start: Path) -> Path:
    env_root = os.getenv("MORPHEUSWIRE_REPO_ROOT", "").strip()
    if env_root:
        candidate = Path(env_root)
        if (candidate / "pipeline" / "project_report.py").is_file():
            return candidate
    for parent in start.resolve().parents:
        if (parent / "pipeline" / "project_report.py").is_file():
            return parent
    raise RuntimeError(
        "Could not locate repo root containing pipeline/project_report.py from "
        f"{start} — expected it somewhere up the parent chain."
    )


REPO_ROOT = _find_repo_root(Path(__file__))
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pipeline.project_report import main


if __name__ == "__main__":
    main()
