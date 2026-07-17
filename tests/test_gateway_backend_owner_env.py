from __future__ import annotations

from pathlib import Path

import web.gateway_app as gateway


OWNER = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"


def test_backend_env_stamps_explicit_owner(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(gateway, "PROJECTS_ROOT", tmp_path)
    monkeypatch.setattr(gateway, "APP_DIR", tmp_path)
    monkeypatch.setattr(gateway, "TEMPLATE_ROOT", tmp_path / "template")
    manager = gateway.RuntimeManager()
    project_dir = tmp_path / OWNER / "film_demo"
    project_dir.mkdir(parents=True)

    env = manager.backend_env(project_dir, 8123, owner_user_id=OWNER)

    assert env["MORPHEUSWIRE_OWNER_USER_ID"] == OWNER
    assert env["PROJECT_DIR"] == str(project_dir)
    assert env["SW_PORT"] == "8123"


def test_backend_env_recovers_owner_from_layout_when_env_blank(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setattr(gateway, "PROJECTS_ROOT", tmp_path)
    monkeypatch.setattr(gateway, "APP_DIR", tmp_path)
    monkeypatch.setattr(gateway, "TEMPLATE_ROOT", tmp_path / "template")
    monkeypatch.setenv("MORPHEUSWIRE_OWNER_USER_ID", "")
    manager = gateway.RuntimeManager()
    project_dir = tmp_path / OWNER / "film_demo"
    project_dir.mkdir(parents=True)

    env = manager.backend_env(project_dir, 8123)

    assert env["MORPHEUSWIRE_OWNER_USER_ID"] == OWNER


def test_backend_env_prefers_explicit_over_layout(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(gateway, "PROJECTS_ROOT", tmp_path)
    monkeypatch.setattr(gateway, "APP_DIR", tmp_path)
    monkeypatch.setattr(gateway, "TEMPLATE_ROOT", tmp_path / "template")
    manager = gateway.RuntimeManager()
    project_dir = tmp_path / OWNER / "film_demo"
    project_dir.mkdir(parents=True)

    env = manager.backend_env(project_dir, 8123, owner_user_id="caller-owner")

    assert env["MORPHEUSWIRE_OWNER_USER_ID"] == "caller-owner"
