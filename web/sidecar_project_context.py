from __future__ import annotations

import contextvars
import logging
import os
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fastapi import HTTPException


def sanitize_project_id(project_id: str) -> str:
    normalized = str(project_id or "").strip()
    if not normalized or not re.fullmatch(r"[A-Za-z0-9._-]+", normalized):
        raise HTTPException(status_code=400, detail="Invalid project id")
    return normalized


def iter_local_project_dirs(single_project_dir: Path | None, projects_root: Path) -> list[Path]:
    if single_project_dir is not None:
        return [single_project_dir]
    if not projects_root.exists():
        return []
    return sorted(
        [path for path in projects_root.iterdir() if path.is_dir() and path.name != "_template"],
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )


def default_project_dir(
    single_project_dir: Path | None,
    projects_root: Path,
    default_project_id: str,
) -> Path | None:
    if single_project_dir is not None:
        return single_project_dir
    if default_project_id:
        return projects_root / sanitize_project_id(default_project_id)
    local_projects = iter_local_project_dirs(single_project_dir, projects_root)
    return local_projects[0] if local_projects else None


def current_project_dir(
    project_dir_var: contextvars.ContextVar[Path | None],
    default_project_dir_func: Callable[[], Path | None],
) -> Path:
    project_dir = optional_current_project_dir(project_dir_var, default_project_dir_func)
    if project_dir is None:
        raise HTTPException(status_code=503, detail="No active project is available for this backend session")
    return project_dir


def optional_current_project_dir(
    project_dir_var: contextvars.ContextVar[Path | None],
    default_project_dir_func: Callable[[], Path | None],
) -> Path | None:
    project_dir = project_dir_var.get() or default_project_dir_func()
    return project_dir.resolve() if project_dir is not None else None


def set_project_context(
    project_dir_var: contextvars.ContextVar[Path | None],
    project_dir: Path,
    *,
    owner_user_id: str | None = None,
    logger: logging.Logger | None = None,
) -> contextvars.Token[Path | None]:
    resolved = project_dir.resolve()
    try:
        from core.usage_tracking import set_current_context

        set_current_context(
            project_id=resolved.name,
            user_id=owner_user_id or None,
        )
    except Exception as exc:
        (logger or logging.getLogger(__name__)).debug("Usage context setup failed: %s", exc, exc_info=True)
    return project_dir_var.set(resolved)


class ProjectDirProxy:
    def __init__(self, current_project_dir_func: Callable[[], Path]) -> None:
        self._current_project_dir_func = current_project_dir_func

    def _path(self) -> Path:
        return self._current_project_dir_func()

    def __fspath__(self) -> str:
        return os.fspath(self._path())

    def __str__(self) -> str:
        return str(self._path())

    def __repr__(self) -> str:
        return repr(self._path())

    def __truediv__(self, other: Any) -> Path:
        return self._path() / other

    def __rtruediv__(self, other: Any) -> Path:
        return Path(other) / self._path()

    def __getattr__(self, name: str) -> Any:
        return getattr(self._path(), name)


def extract_project_id_from_path(path: str) -> str | None:
    match = re.match(r"^/api/projects/([^/]+)(?:/|$)", str(path or ""))
    return match.group(1) if match else None
