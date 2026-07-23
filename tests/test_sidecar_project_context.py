from __future__ import annotations

import contextvars
import os
from pathlib import Path

import pytest
from fastapi import HTTPException

from web.sidecar_project_context import (
    ProjectDirProxy,
    current_project_dir,
    default_project_dir,
    extract_project_id_from_path,
    iter_local_project_dirs,
    optional_current_project_dir,
    sanitize_project_id,
    set_project_context,
)


def test_sanitize_project_id_rejects_path_values() -> None:
    assert sanitize_project_id(" project_1 ") == "project_1"
    with pytest.raises(HTTPException):
        sanitize_project_id("../project")


def test_default_project_dir_prefers_single_then_default_then_newest(tmp_path: Path) -> None:
    single = tmp_path / "single"
    single.mkdir()
    assert default_project_dir(single, tmp_path, "") == single

    selected = tmp_path / "selected"
    selected.mkdir()
    assert default_project_dir(None, tmp_path, "selected") == selected

    older = tmp_path / "older"
    newer = tmp_path / "newer"
    older.mkdir()
    newer.mkdir()
    os.utime(single, (50, 50))
    os.utime(selected, (100, 100))
    os.utime(older, (200, 200))
    os.utime(newer, (300, 300))
    assert iter_local_project_dirs(None, tmp_path)[0] == newer
    assert default_project_dir(None, tmp_path, "") == newer


def test_current_project_dir_and_proxy_use_bound_context(tmp_path: Path) -> None:
    project_dir_var: contextvars.ContextVar[Path | None] = contextvars.ContextVar("project_dir", default=None)
    fallback = tmp_path / "fallback"
    bound = tmp_path / "bound"
    fallback.mkdir()
    bound.mkdir()

    assert current_project_dir(project_dir_var, lambda: fallback) == fallback.resolve()
    token = set_project_context(project_dir_var, bound, owner_user_id="owner-1")
    try:
        proxy = ProjectDirProxy(lambda: current_project_dir(project_dir_var, lambda: fallback))
        assert os.fspath(proxy) == str(bound.resolve())
        assert proxy / "project_manifest.json" == bound.resolve() / "project_manifest.json"
    finally:
        project_dir_var.reset(token)


def test_optional_current_project_dir_allows_missing_context(tmp_path: Path) -> None:
    project_dir_var: contextvars.ContextVar[Path | None] = contextvars.ContextVar("project_dir", default=None)

    assert optional_current_project_dir(project_dir_var, lambda: None) is None

    fallback = tmp_path / "fallback"
    assert optional_current_project_dir(project_dir_var, lambda: fallback) == fallback.resolve()


def test_extract_project_id_from_path() -> None:
    assert extract_project_id_from_path("/api/projects/project_1/workspace") == "project_1"
    assert extract_project_id_from_path("/api/project/current") is None
