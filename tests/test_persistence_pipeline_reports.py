import asyncio

from persistence.pipeline_reports import PipelineReports, MORPHEUSWIRE_PIPELINE_REPORTS_TABLE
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
    assert table == MORPHEUSWIRE_PIPELINE_REPORTS_TABLE
    assert on_conflict == "project_id,job_key,report_kind"
    assert payload["phase_completed"] == 2
    assert payload["findings_summary"] == {"errors": 0}
    assert result == payload


def test_insert_pipeline_report_uploads_pdf_to_storage(tmp_path):
    client = _client()
    pdf_path = tmp_path / "report.pdf"
    pdf_path.write_bytes(b"%PDF-1.4\nreport")
    captured_requests = []
    captured_upserts = []

    class FakeResponse:
        def json(self):
            return [{"ok": True}]

    async def fake_request(method, path, **kwargs):
        captured_requests.append((method, path, kwargs))
        return FakeResponse()

    async def fake_upsert(table, payload, *, on_conflict):
        captured_upserts.append((table, payload, on_conflict))
        return [payload]

    client._request = fake_request
    client.upsert_rows = fake_upsert

    result = asyncio.run(
        client.insert_pipeline_report(
            project_id="project 123",
            job_key="phase:2",
            phase_completed=2,
            report_path="reports/phase report.pdf",
            local_pdf_path=pdf_path,
        )
    )

    assert captured_requests[0][0] == "PUT"
    assert captured_requests[0][1] == "/storage/v1/object/assets/project_123/reports/phase_report.pdf"
    assert captured_requests[0][2]["headers"]["content-type"] == "application/pdf"
    assert captured_requests[0][2]["content"] == b"%PDF-1.4\nreport"
    payload = captured_upserts[0][1]
    assert payload["storage_bucket"] == "assets"
    assert payload["storage_object_path"] == "project_123/reports/phase_report.pdf"
    assert payload["pdf_size_bytes"] == len(b"%PDF-1.4\nreport")
    assert payload["uploaded_at"]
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
