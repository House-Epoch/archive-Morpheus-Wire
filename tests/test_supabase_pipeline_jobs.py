import asyncio

from supabase_persistence import SupabasePersistence, SupabaseSettings


def _client_with_captured_upserts():
    client = SupabasePersistence(
        SupabaseSettings(
            url="https://example.supabase.co",
            service_role_key="service-role",
            asset_bucket="assets",
            export_bucket="exports",
            signed_url_ttl_seconds=3600,
        )
    )
    captured = []

    async def fake_upsert(table, row, on_conflict=None):
        captured.append(row)
        return [row]

    async def fake_owner(project_id):
        return {}

    client.upsert_rows = fake_upsert
    client._project_owner_fallback = fake_owner
    return client, captured


def test_running_job_update_does_not_clear_existing_cancel_request():
    client, captured = _client_with_captured_upserts()

    asyncio.run(
        client.update_pipeline_job(
            project_id="project_1",
            job_key="preproduction_build",
            status="running",
            progress=31,
            message="Building narrative graph...",
            active_phase=3,
            target_phase=3,
            worker_name="worker",
        )
    )

    assert "cancel_requested" not in captured[0]


def test_terminal_job_update_writes_explicit_cancel_state():
    client, captured = _client_with_captured_upserts()

    asyncio.run(
        client.update_pipeline_job(
            project_id="project_1",
            job_key="preproduction_build",
            status="error",
            progress=100,
            message="Stopped by user",
            active_phase=3,
            target_phase=3,
            cancel_requested=True,
            worker_name="worker",
        )
    )

    assert captured[0]["cancel_requested"] is True

