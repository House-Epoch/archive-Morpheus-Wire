"""Shared project-root path defaults.

Runtime project artifacts should not land in the repository checkout unless a
caller explicitly points ``MORPHEUSWIRE_PROJECTS_ROOT`` there.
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


def demo_overrides_dir() -> Path:
    """Writable directory for admin-uploaded demo override files.

    Sibling of the projects root so override uploads (e.g. the featured-demo
    cover image admins set in the Admin Console) never touch the project's own
    asset tree.
    """
    base = Path(os.getenv("MORPHEUSWIRE_PROJECTS_ROOT", str(default_projects_root()))).resolve()
    return (base.parent / "demo_overrides").resolve()


def project_template_root(app_dir: Path) -> Path:
    """Return the checked-in project scaffold template."""
    return app_dir / "pipeline" / "project_template"
