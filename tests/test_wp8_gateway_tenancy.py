from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import HTTPException

import web.gateway_app as gateway


@pytest.mark.asyncio
async def test_foreign_project_is_not_disclosed(monkeypatch: pytest.MonkeyPatch) -> None:
    async def missing(_owner_user_id: str, _project_id: str):
        return None

    monkeypatch.setattr(gateway, "fetch_user_project_row", missing)

    with pytest.raises(HTTPException) as exc_info:
        await gateway.resolve_authorized_project_dir("test_fixture_owner", "foreign")
    assert exc_info.value.status_code == 404


@pytest.mark.asyncio
async def test_archived_v5_project_is_gone(monkeypatch: pytest.MonkeyPatch) -> None:
    async def archived(_owner_user_id: str, _project_id: str):
        return {"id": "old-project", "status": gateway.ARCHIVED_V5_STATUS}

    monkeypatch.setattr(gateway, "fetch_user_project_row", archived)

    with pytest.raises(HTTPException) as exc_info:
        await gateway.resolve_authorized_project_dir("test_fixture_owner", "old-project")
    assert exc_info.value.status_code == 410


@pytest.mark.asyncio
async def test_owned_story_atom_project_resolves_inside_the_owner_namespace(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    async def owned(_owner_user_id: str, _project_id: str):
        return {"id": "current-project", "status": "draft"}

    monkeypatch.setattr(gateway, "PROJECTS_ROOT", tmp_path)
    monkeypatch.setattr(gateway, "fetch_user_project_row", owned)

    resolved = await gateway.resolve_authorized_project_dir(
        "test_fixture_owner", "current-project"
    )
    assert resolved == (tmp_path / "test_fixture_owner" / "current-project").resolve()
