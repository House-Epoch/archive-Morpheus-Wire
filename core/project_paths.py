"""Shared project-root path defaults.

Runtime project artifacts should not land in the repository checkout unless a
caller explicitly points ``SCREENWIRE_PROJECTS_ROOT`` there.
"""

from __future__ import annotations

import os
from pathlib import Path


def default_projects_root() -> Path:
    """Return the local/default project artifact root."""
    if Path("/data").exists():
        return Path("/data/projects")
    data_home = Path(os.getenv("XDG_DATA_HOME") or (Path.home() / ".local" / "share"))
    return data_home / "morpheus-wire" / "projects"


def project_template_root(app_dir: Path) -> Path:
    """Return the checked-in project scaffold template."""
    return app_dir / "pipeline" / "project_template"
