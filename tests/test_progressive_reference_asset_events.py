from __future__ import annotations

import asyncio
import hashlib
from pathlib import Path
from typing import Any

import pytest

from persistence import SupabasePersistence, SupabaseSettings


def _client(tmp_path: Path) -> tuple[SupabasePersistence, list[tuple[str, Any]], dict[str, Any]]:
    project_dir = tmp_path / "project-1"
    target = project_dir / "cast" / "composites" / "cast_ren_ref.png"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"reference image bytes")
    events: list[tuple[str, Any]] = []
    current_row: dict[str, Any] = {}
    client = SupabasePersistence(
        SupabaseSettings(
            url="https://example.supabase.co",
            service_role_key="test-service-role",
            asset_bucket="project-assets",
            export_bucket="project-exports",
            signed_url_ttl_seconds=3600,
        )
    )

    async def ensure_project(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        return {}

    async def get_asset(_project_id: str, _rel_path: str) -> dict[str, Any] | None:
        return current_row or None

    async def upload(_bucket: str, _object_path: str, _content: bytes, **_kwargs: Any) -> None:
        events.append(("storage", None))

    async def verify(*_args: Any, **_kwargs: Any) -> None:
        return None

    async def upsert(_table: str, payload: dict[str, Any], *, on_conflict: str) -> list[dict[str, Any]]:
        current_row.update(payload)
        current_row["id"] = "asset-1"
        events.append(("metadata", dict(current_row)))
        return [dict(current_row)]

    async def select_rows(table: str, *, filters: dict[str, str], columns: str = "*") -> list[dict[str, Any]]:
        assert table == "user_projects"
        assert filters.get("id") == "eq.project-1"
        return [{"id": "project-1", "owner_user_id": "owner-1"}]

    async def rpc(name: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        assert name == "morpheuswire_append_progressive_project_event"
        events.append(("event", dict(payload or {})))
        return {"sequence": 1}

    client.ensure_project = ensure_project
    client.get_asset_by_rel_path = get_asset
    client._upload_storage_object = upload
    client._verify_upload_cache_control = verify
    client.upsert_rows = upsert
    client.select_rows = select_rows
    client.rpc = rpc
    return client, events, current_row


def test_reference_event_follows_storage_and_metadata_commit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_SERVICE_ROLE", "testbed")
    monkeypatch.setenv("MORPHEUSWIRE_REQUIRE_CLOUD_STORAGE", "0")
    client, events, _row = _client(tmp_path)

    asyncio.run(client.ensure_asset_synced(tmp_path / "project-1", "cast/composites/cast_ren_ref.png"))

    assert [kind for kind, _ in events] == ["storage", "metadata", "event"]
    event = events[-1][1]
    assert event["p_owner_user_id"] == "owner-1"
    assert event["p_kind"] == "reference_asset"
    assert event["p_artifact_id"] == "cast/composites/cast_ren_ref.png"
    assert event["p_event_id"] == (
        "reference_asset:cast/composites/cast_ren_ref.png:"
        + hashlib.sha256(b"reference image bytes").hexdigest()
    )
    assert event["p_artifact_reference"]["objectPath"] == _row["storage_object_path"]
    assert event["p_metadata"] == {
        "assetKind": "cast_asset",
        "entityId": "cast_ren",
        "logicalPath": "cast/composites/cast_ren_ref.png",
    }


def test_reference_event_retry_reuses_deterministic_identity(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_SERVICE_ROLE", "testbed")
    monkeypatch.setenv("MORPHEUSWIRE_REQUIRE_CLOUD_STORAGE", "0")
    client, events, _row = _client(tmp_path)
    project_dir = tmp_path / "project-1"
    rel = "cast/composites/cast_ren_ref.png"

    asyncio.run(client.ensure_asset_synced(project_dir, rel))
    asyncio.run(client.ensure_asset_synced(project_dir, rel))

    event_payloads = [payload for kind, payload in events if kind == "event"]
    assert len(event_payloads) == 2
    assert event_payloads[0] == event_payloads[1]
    assert [kind for kind, _ in events].count("storage") == 1
    assert [kind for kind, _ in events].count("metadata") == 1


def test_failed_project_asset_metadata_write_emits_no_reference_event(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_SERVICE_ROLE", "testbed")
    monkeypatch.setenv("MORPHEUSWIRE_REQUIRE_CLOUD_STORAGE", "0")
    client, events, _row = _client(tmp_path)

    async def fail_upsert(*_args: Any, **_kwargs: Any) -> list[dict[str, Any]]:
        raise RuntimeError("metadata write failed")

    client.upsert_rows = fail_upsert
    with pytest.raises(RuntimeError, match="metadata write failed"):
        asyncio.run(client.ensure_asset_synced(tmp_path / "project-1", "cast/composites/cast_ren_ref.png"))

    assert [kind for kind, _ in events] == ["storage"]
