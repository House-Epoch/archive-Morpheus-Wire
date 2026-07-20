"""Shared project-root path defaults.

Runtime project artifacts should not land in the repository checkout unless a
caller explicitly points ``MORPHEUSWIRE_PROJECTS_ROOT`` there.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

# Supabase auth.users ids are UUIDs. Used to distinguish per-user layout
# directories from generic folder names like "projects" / "data".
_AUTH_USER_ID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$",
    re.IGNORECASE,
)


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
    """Return the checked-in project scaffold template.

    Prefer ``MORPHEUSWIRE_TEMPLATE_ROOT`` only when it points at an existing
    directory. A stale/typo path (e.g. an old monorepo checkout) must not win
    over the template shipped with ``app_dir``.
    """
    env_raw = str(os.getenv("MORPHEUSWIRE_TEMPLATE_ROOT") or "").strip()
    if env_raw:
        env_path = Path(env_raw).expanduser()
        try:
            resolved = env_path.resolve()
        except (OSError, RuntimeError):
            resolved = env_path
        if resolved.is_dir():
            return resolved
    return (Path(app_dir) / "pipeline" / "project_template").resolve()


def looks_like_auth_user_id(value: str | None) -> bool:
    """True when *value* looks like a Supabase auth.users UUID."""
    return bool(_AUTH_USER_ID_RE.fullmatch(str(value or "").strip()))


def coalesce_owner_user_id(*candidates: str | None) -> str:
    """Return the first non-empty owner candidate (stripped)."""
    for candidate in candidates:
        cleaned = str(candidate or "").strip()
        if cleaned:
            return cleaned
    return ""


def owner_user_id_from_project_layout(
    project_dir: Path | str | None,
    projects_root: Path | str | None = None,
) -> str:
    """Derive owner id from the on-disk project layout.

    Recognized layouts:
      1. Global root: ``{projects_root}/{owner_user_id}/{project_id}/``
      2. Owner-scoped root: ``projects_root`` already *is* the owner dir
         (``…/{owner_user_id}``) and ``project_dir`` is a direct child.
         This is how local-exec child processes and some spawn paths set
         ``MORPHEUSWIRE_PROJECTS_ROOT`` to the owner subtree.

    Empty string means legacy flat layout (no owner namespace).
    """
    if project_dir is None:
        return ""
    try:
        resolved = Path(project_dir).resolve()
        root = Path(
            projects_root
            if projects_root is not None
            else (os.getenv("MORPHEUSWIRE_PROJECTS_ROOT") or default_projects_root())
        ).resolve()
        parent = resolved.parent
    except (OSError, RuntimeError, TypeError, ValueError):
        return ""

    # Global root: PROJECTS_ROOT/{owner}/{project_id}
    try:
        rel_parent = parent.relative_to(root)
    except ValueError:
        rel_parent = None
    if rel_parent is not None and len(rel_parent.parts) == 1:
        owner = rel_parent.parts[0]
        if owner and owner != "_template":
            return owner

    # Owner-scoped PROJECTS_ROOT already points at …/{owner}
    if parent == root and looks_like_auth_user_id(parent.name):
        return parent.name

    return ""


def resolve_owner_user_id(
    *candidates: str | None,
    project_dir: Path | str | None = None,
    projects_root: Path | str | None = None,
) -> str:
    """Resolve owner id from explicit candidates, then on-disk layout."""
    explicit = coalesce_owner_user_id(*candidates)
    if explicit:
        return explicit
    return owner_user_id_from_project_layout(project_dir, projects_root)


def env_owner_user_id_missing(env: dict[str, str] | None = None) -> bool:
    """True when MORPHEUSWIRE_OWNER_USER_ID is absent or blank.

    Important: an empty-string value (often stamped by path-derivation
    fallbacks) must count as missing so later authoritative sources
    (job row owner, authenticated caller) can still fill it in.
    """
    source = env if env is not None else os.environ
    return not str(source.get("MORPHEUSWIRE_OWNER_USER_ID") or "").strip()


def stamp_owner_user_id(env: dict[str, str], owner_user_id: str | None) -> bool:
    """Write MORPHEUSWIRE_OWNER_USER_ID when *owner* is non-empty and env is blank.

    Returns True when the env was updated.
    """
    cleaned = str(owner_user_id or "").strip()
    if not cleaned or not env_owner_user_id_missing(env):
        return False
    env["MORPHEUSWIRE_OWNER_USER_ID"] = cleaned
    return True
