from __future__ import annotations

from datetime import datetime, timezone

from web.admin_console.structural_health import summarize_structural_health


def test_structural_health_reports_missing_brace_when_jobs_complete_without_certificates() -> None:
    payload = summarize_structural_health(
        reports=[],
        events=[],
        jobs=[
            {
                "status": "complete",
                "created_at": "2026-05-27T12:00:00Z",
                "started_at": "2026-05-27T12:00:03Z",
            }
        ],
        now=datetime(2026, 5, 27, 12, 5, tzinfo=timezone.utc),
    )

    assert payload["status"] == "degraded"
    assert payload["building_status"] == "missing_brace"
    assert payload["metrics"]["validation_report_count"] == 0
    assert payload["metrics"]["completed_job_count"] == 1
    assert payload["metrics"]["avg_claim_to_spawn_latency_ms"] == 3000.0


def test_structural_health_summarizes_phase_boundary_certificates() -> None:
    payload = summarize_structural_health(
        reports=[
            {
                "id": "report-a",
                "project_id": "project-a",
                "job_key": "job-a",
                "phase_completed": 3,
                "report_kind": "phase_boundary_validation",
                "report_path": "reports/phase_3_validation_job-a.json",
                "findings_summary": {
                    "overall_status": "pass",
                    "blocking_issues": 0,
                    "missing_field_report": {},
                    "recommendations": ["Keep certificate coverage at 100%."],
                },
                "created_at": "2026-05-27T12:00:00Z",
            },
            {
                "id": "report-b",
                "project_id": "project-a",
                "job_key": "job-b",
                "phase_completed": 4,
                "report_kind": "phase_boundary_validation",
                "report_path": "reports/phase_4_validation_job-b.json",
                "findings_summary": {
                    "overall_status": "warning",
                    "blocking_issues": 0,
                    "missing_field_report": {"frames": ["shot_description"]},
                },
                "created_at": "2026-05-27T12:05:00Z",
            },
        ],
        events=[
            {"event": "worker_pdf_report_failed", "details": {"silent_failure": True}},
            {"event": "worker_job_completed", "details": {}},
        ],
        jobs=[],
        now=datetime(2026, 5, 27, 12, 10, tzinfo=timezone.utc),
    )

    assert payload["status"] == "warning"
    assert payload["building_status"] == "minor_drift"
    assert payload["latest_certificate"]["id"] == "report-b"
    assert payload["metrics"]["cross_brace_pass_rate"] == 0.5
    assert payload["metrics"]["ledger_drift_count"] == 1
    assert payload["metrics"]["missing_field_count"] == 1
    assert payload["metrics"]["silent_failure_rate"] == 0.5
