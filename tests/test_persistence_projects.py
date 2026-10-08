import asyncio
import json

import pytest

from persistence.projects import Projects, MORPHEUSWIRE_PROJECTS_TABLE, USER_PROJECTS_TABLE
from persistence import SupabasePersistence, SupabaseSettings


def _client() -> SupabasePersistence:
    return SupabasePersistence(
        SupabaseSettings(
            url="https://example.supabase.co",
            service_role_key="service-role",
            asset_bucket="assets",
            export_bucket="exports",
            signed_url_ttl_seconds=3600,
        )
    )


def test_fetch_project_reads_durable_job_state_each_time():
    client = _client()
    job_status = 'running'
    async def select(table, *, filters, columns='*'):
        if table == MORPHEUSWIRE_PROJECTS_TABLE:
            return [{'id': 'orchid', 'status': 'ready', 'metadata': {'sourceFiles': ['pitch.md']}}]
        assert table == 'morpheuswire_pipeline_jobs'
        assert filters['project_id'] == 'eq.orchid'
        return [{'job_key': 'atom_outline', 'status': job_status}]
    client.select_rows = select
    first = asyncio.run(client.fetch_project('orchid'))
    assert first['status'] == 'authoring'
    job_status = 'error'
    second = asyncio.run(client.fetch_project('orchid'))
    assert second['status'] == 'needs_repair'
    assert second['metadata']['inputFileInventoryAuthority'] == 'historical_inventory_only'


def test_runtime_persistence_inherits_projects_domain(tmp_path):
    project_dir = tmp_path / "project_123"
    project_dir.mkdir()
    (project_dir / "source_files").mkdir()
    (project_dir / "project_manifest.json").write_text(
        json.dumps(
            {
                "projectName": "Manifest Name",
                "slug": "manifest-slug",
                "projectId": "manifest-id",
                "phases": {"phase_0": {"status": "complete"}},
            }
        ),
        encoding="utf-8",
    )
    (project_dir / "source_files" / "onboarding_config.json").write_text(
        json.dumps({"frameBudget": 8, "mediaStyle": "noir"}),
        encoding="utf-8",
    )
    client = _client()
    captured: list[dict] = []

    async def fake_select(table, *, filters, columns="*"):
        assert table == MORPHEUSWIRE_PROJECTS_TABLE
        return []

    async def fake_upsert(table, payload, *, on_conflict):
        assert table == MORPHEUSWIRE_PROJECTS_TABLE
        assert on_conflict == "id"
        captured.append(payload)
        return [payload]

    client.select_rows = fake_select
    client.upsert_rows = fake_upsert

    result = asyncio.run(client.ensure_project(project_dir))

    assert isinstance(client, Projects)
    assert result["id"] == "project_123"
    assert captured[0]["name"] == "Manifest Name"
    assert captured[0]["metadata"]["frameBudget"] == 8


def test_update_user_project_checkpoint_state_patches_user_project_row():
    client = _client()
    calls = []

    async def fake_request(method, path, **kwargs):
        calls.append((method, path, kwargs))

    client._request = fake_request

    asyncio.run(
        client.update_user_project_checkpoint_state(
            "project_123",
            {
                "skeletonApprovedAt": "2026-01-02T03:04:05Z",
                "scriptApprovedAt": "2026-01-02T04:05:06Z",
            },
            current_gate="script",
        )
    )

    method, path, kwargs = calls[0]
    assert method == "PATCH"
    assert path == f"/rest/v1/{USER_PROJECTS_TABLE}"
    assert kwargs["params"] == {"id": "eq.project_123"}
    assert kwargs["json"]["skeleton_approved_at"] == "2026-01-02T03:04:05Z"
    assert kwargs["json"]["script_approved_at"] == "2026-01-02T04:05:06Z"
    assert kwargs["json"]["current_gate"] == "script"


def test_update_project_listing_fields_patches_project_and_user_rows():
    client = _client()
    calls = []

    async def fake_request(method, path, **kwargs):
        calls.append((method, path, kwargs))

    client._request = fake_request

    asyncio.run(client.update_project_listing_fields("project_123", {"cover_image_url": "https://fixture.invalid/cover.png"}))

    assert [call[1] for call in calls] == [
        f"/rest/v1/{MORPHEUSWIRE_PROJECTS_TABLE}",
        f"/rest/v1/{USER_PROJECTS_TABLE}",
    ]
    for method, _path, kwargs in calls:
        assert method == "PATCH"
        assert kwargs["params"] == {"id": "eq.project_123"}
        assert kwargs["json"]["cover_image_url"] == "https://fixture.invalid/cover.png"
        assert "updated_at" in kwargs["json"]


def test_update_user_project_listing_fields_only_patches_user_row():
    client = _client()
    calls = []

    async def fake_request(method, path, **kwargs):
        calls.append((method, path, kwargs))

    client._request = fake_request

    asyncio.run(
        client.update_user_project_listing_fields(
            "project_123",
            {"status": "entity_review", "progress": 42},
        )
    )

    assert len(calls) == 1
    method, path, kwargs = calls[0]
    assert method == "PATCH"
    assert path == f"/rest/v1/{USER_PROJECTS_TABLE}"
    assert kwargs["params"] == {"id": "eq.project_123"}
    assert kwargs["json"]["status"] == "entity_review"
    assert kwargs["json"]["progress"] == 42
    assert "updated_at" in kwargs["json"]

def test_ensure_project_preserves_current_display_name_slug_and_source_bytes(tmp_path):
    project_dir = tmp_path / "project_123"
    (project_dir / "source_files").mkdir(parents=True)
    manifest = project_dir / "project_manifest.json"
    onboarding = project_dir / "source_files" / "onboarding_config.json"
    manifest.write_bytes(b'{"projectName":"Original launch name","slug":"stale-slug","projectId":"sw_lg_project_123"}\n')
    onboarding.write_bytes(b'{"projectName":"Original launch name","frameBudget":8}\n')
    before = (manifest.read_bytes(), onboarding.read_bytes())
    client = _client()
    captured = []

    async def current_project(project_id):
        assert project_id == "project_123"
        return {"id": project_id, "name": "Renamed display title", "slug": "current-stable-slug", "metadata_revision": 7}

    async def upsert(table, payload, *, on_conflict):
        assert table == MORPHEUSWIRE_PROJECTS_TABLE and on_conflict == "id"
        captured.append(dict(payload))
        return [dict(payload)]

    client.fetch_project = current_project
    client.upsert_rows = upsert
    result = asyncio.run(client.ensure_project(project_dir))
    assert result["name"] == "Renamed display title"
    assert result["slug"] == "current-stable-slug"
    assert captured[0]["manifest_project_id"] == "sw_lg_project_123"
    assert captured[0]["metadata"]["frameBudget"] == 8
    assert "metadata_revision" not in captured[0]
    assert (manifest.read_bytes(), onboarding.read_bytes()) == before


@pytest.mark.parametrize("method", ["update_project_listing_fields", "update_user_project_listing_fields"])
@pytest.mark.parametrize("forbidden", [{"name": "Rename without a command"}, {"metadata_revision": 8}])
def test_listing_projection_writers_reject_metadata_commands_before_any_patch(method, forbidden):
    client = _client()
    calls = []

    async def request(*args, **kwargs):
        calls.append((args, kwargs))

    client._request = request
    patch = {"progress": 42, **forbidden}
    with pytest.raises(ValueError, match="shared metadata command"):
        asyncio.run(getattr(client, method)("project_123", patch))
    assert calls == []
    assert patch == {"progress": 42, **forbidden}
