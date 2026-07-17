from __future__ import annotations

from pathlib import Path

from core.project_paths import (
    coalesce_owner_user_id,
    env_owner_user_id_missing,
    looks_like_auth_user_id,
    owner_user_id_from_project_layout,
    resolve_owner_user_id,
    stamp_owner_user_id,
)


OWNER = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"


def test_looks_like_auth_user_id() -> None:
    assert looks_like_auth_user_id(OWNER)
    assert not looks_like_auth_user_id("projects")
    assert not looks_like_auth_user_id("not-a-uuid")
    assert not looks_like_auth_user_id("")


def test_owner_from_global_root_layout(tmp_path: Path) -> None:
    root = tmp_path / "projects"
    project_dir = root / OWNER / "film_demo"
    project_dir.mkdir(parents=True)

    assert owner_user_id_from_project_layout(project_dir, root) == OWNER


def test_owner_from_owner_scoped_root(tmp_path: Path) -> None:
    owner_root = tmp_path / OWNER
    project_dir = owner_root / "film_demo"
    project_dir.mkdir(parents=True)

    assert owner_user_id_from_project_layout(project_dir, owner_root) == OWNER


def test_flat_layout_returns_empty(tmp_path: Path) -> None:
    root = tmp_path / "projects"
    project_dir = root / "film_demo"
    project_dir.mkdir(parents=True)

    assert owner_user_id_from_project_layout(project_dir, root) == ""


def test_coalesce_and_resolve_prefer_explicit(tmp_path: Path) -> None:
    root = tmp_path / "projects"
    project_dir = root / OWNER / "film_demo"
    project_dir.mkdir(parents=True)

    assert coalesce_owner_user_id("", "  explicit  ", OWNER) == "explicit"
    assert (
        resolve_owner_user_id(
            "",
            project_dir=project_dir,
            projects_root=root,
        )
        == OWNER
    )
    assert (
        resolve_owner_user_id(
            "caller-owner",
            project_dir=project_dir,
            projects_root=root,
        )
        == "caller-owner"
    )


def test_stamp_owner_treats_empty_string_as_missing() -> None:
    env = {"MORPHEUSWIRE_OWNER_USER_ID": ""}
    assert env_owner_user_id_missing(env) is True
    assert stamp_owner_user_id(env, OWNER) is True
    assert env["MORPHEUSWIRE_OWNER_USER_ID"] == OWNER
    # Non-empty existing value must not be overwritten.
    assert stamp_owner_user_id(env, "other") is False
    assert env["MORPHEUSWIRE_OWNER_USER_ID"] == OWNER
