import asyncio

from persistence.pipeline_reports import PipelineReports, SCREENWIRE_PIPELINE_REPORTS_TABLE
from supabase_persistence import SupabasePersistence, SupabaseSettings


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


def test_insert_pipeline_report_upserts_report_row():
    client = _client()
    captured = []

    async def fake_upsert(table, payload, *, on_conflict):
        captured.append((table, payload, on_conflict))
        return [payload]

    client.upsert_rows = fake_upsert

    result = asyncio.run(
        client.insert_pipeline_report(
            project_id="project_123",
            job_key="phase_2",
            phase_completed=2,
            report_path="reports/phase_2.json",
            findings_summary={"errors": 0},
        )
    )

    assert isinstance(client, PipelineReports)
    table, payload, on_conflict = captured[0]
    assert table == SCREENWIRE_PIPELINE_REPORTS_TABLE
    assert on_conflict == "project_id,job_key"
    assert payload["phase_completed"] == 2
    assert payload["findings_summary"] == {"errors": 0}
    assert result == payload


def test_insert_pipeline_report_is_best_effort():
    client = _client()

    async def fake_upsert(*args, **kwargs):
        raise RuntimeError("table unavailable")

    client.upsert_rows = fake_upsert

    result = asyncio.run(
        client.insert_pipeline_report(
            project_id="project_123",
            job_key="phase_2",
            phase_completed=None,
            report_path="reports/phase_2.json",
        )
    )

    assert result is None
