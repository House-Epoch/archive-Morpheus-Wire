"""Structural health aggregation for Admin Console observability."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


def _as_int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _parse_datetime(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed


def _is_phase_boundary_report(row: dict[str, Any]) -> bool:
    report_kind = str(row.get("report_kind") or "").lower()
    report_path = str(row.get("report_path") or "").lower()
    return (
        report_kind == "phase_boundary_validation"
        or "phase_boundary" in report_kind
        or "_validation_" in report_path
    )


def _certificate_summary(row: dict[str, Any]) -> dict[str, Any]:
    summary = row.get("findings_summary")
    return summary if isinstance(summary, dict) else {}


def _certificate_status(row: dict[str, Any]) -> str:
    summary = _certificate_summary(row)
    status = str(summary.get("overall_status") or summary.get("status") or "").strip().lower()
    if status in {"pass", "warning", "fail"}:
        return status
    if _as_int(summary.get("blocking_issues")) > 0:
        return "fail"
    return "unknown"


def _missing_field_count(summary: dict[str, Any]) -> int:
    report = summary.get("missing_field_report")
    if not isinstance(report, dict):
        return 0
    total = 0
    for value in report.values():
        if isinstance(value, list):
            total += len(value)
        elif value:
            total += 1
    return total


def _is_silent_failure_event(event: dict[str, Any]) -> bool:
    name = str(event.get("event") or "").lower()
    details = event.get("details") if isinstance(event.get("details"), dict) else {}
    return (
        "silent_failure" in name
        or bool(details.get("silent_failure"))
        or _as_int(details.get("silent_failure_count")) > 0
    )


def _claim_to_spawn_latencies_ms(jobs: list[dict[str, Any]]) -> list[float]:
    latencies: list[float] = []
    for job in jobs:
        created_at = _parse_datetime(job.get("created_at"))
        started_at = _parse_datetime(job.get("started_at"))
        if not created_at or not started_at:
            continue
        latency_ms = (started_at - created_at).total_seconds() * 1000.0
        if latency_ms >= 0:
            latencies.append(latency_ms)
    return latencies


def summarize_structural_health(
    reports: list[dict[str, Any]],
    events: list[dict[str, Any]],
    jobs: list[dict[str, Any]],
    *,
    window_days: int = 7,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Return the Admin Console structural health payload.

    The validator writes inspection certificates as report artifacts. This
    summary is deliberately tolerant of partial rollout: it can read completed
    jobs before certificates exist and will mark that as a missing brace rather
    than failing the health endpoint.
    """
    generated_at = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat()
    certificates = [row for row in reports if _is_phase_boundary_report(row)]
    certificate_rows = sorted(
        certificates,
        key=lambda row: str(row.get("created_at") or ""),
        reverse=True,
    )

    pass_count = 0
    warning_count = 0
    fail_count = 0
    unknown_count = 0
    report_drift_count = 0
    blocking_issue_count = 0
    missing_field_total = 0

    for row in certificate_rows:
        summary = _certificate_summary(row)
        status = _certificate_status(row)
        blocking = _as_int(summary.get("blocking_issues"))
        missing_fields = _missing_field_count(summary)
        blocking_issue_count += blocking
        missing_field_total += missing_fields
        if status == "pass":
            pass_count += 1
        elif status == "warning":
            warning_count += 1
            report_drift_count += 1
        elif status == "fail":
            fail_count += 1
            report_drift_count += 1
        else:
            unknown_count += 1
            if blocking or missing_fields:
                report_drift_count += 1

    validation_failed_events = [
        event
        for event in events
        if str(event.get("event") or "").lower() == "phase_boundary_validation_failed"
    ]
    silent_failure_count = sum(1 for event in events if _is_silent_failure_event(event))
    total_events = len(events)
    completed_jobs = [
        job
        for job in jobs
        if str(job.get("status") or "").lower() in {"complete", "completed", "succeeded", "success"}
    ]
    latencies = _claim_to_spawn_latencies_ms(jobs)
    avg_latency_ms = round(sum(latencies) / len(latencies), 2) if latencies else None

    total_certificates = len(certificate_rows)
    pass_rate = round(pass_count / total_certificates, 4) if total_certificates else None
    ledger_drift_count = report_drift_count + len(validation_failed_events)

    if completed_jobs and total_certificates == 0:
        status = "degraded"
        building_status = "missing_brace"
    elif fail_count > 0 or blocking_issue_count > 0:
        status = "degraded"
        building_status = "missing_brace"
    elif warning_count > 0 or ledger_drift_count > 0 or unknown_count > 0:
        status = "warning"
        building_status = "minor_drift"
    elif total_certificates > 0:
        status = "healthy"
        building_status = "rigid_frame"
    else:
        status = "unknown"
        building_status = "no_certificates"

    latest_certificate: dict[str, Any] | None = None
    recommendations: list[str] = []
    if certificate_rows:
        latest = certificate_rows[0]
        latest_summary = _certificate_summary(latest)
        latest_recommendations = latest_summary.get("recommendations")
        if isinstance(latest_recommendations, list):
            recommendations = [str(item) for item in latest_recommendations[:5] if str(item).strip()]
        latest_certificate = {
            "id": latest.get("id"),
            "project_id": latest.get("project_id"),
            "job_key": latest.get("job_key"),
            "phase": latest.get("phase_completed") or latest_summary.get("phase"),
            "status": _certificate_status(latest),
            "report_path": latest.get("report_path"),
            "created_at": latest.get("created_at"),
            "blocking_issues": _as_int(latest_summary.get("blocking_issues")),
        }

    return {
        "window_days": int(window_days),
        "status": status,
        "building_status": building_status,
        "generated_at": generated_at,
        "latest_certificate": latest_certificate,
        "recommendations": recommendations,
        "metrics": {
            "silent_failure_rate": round(silent_failure_count / max(total_events, 1), 4),
            "silent_failure_events": silent_failure_count,
            "ledger_drift_count": ledger_drift_count,
            "avg_claim_to_spawn_latency_ms": avg_latency_ms,
            "cross_brace_pass_rate": pass_rate,
            "validation_report_count": total_certificates,
            "validation_pass_count": pass_count,
            "validation_warning_count": warning_count,
            "validation_fail_count": fail_count,
            "validation_unknown_count": unknown_count,
            "validation_failed_event_count": len(validation_failed_events),
            "blocking_issue_count": blocking_issue_count,
            "missing_field_count": missing_field_total,
            "completed_job_count": len(completed_jobs),
        },
    }


__all__ = ["summarize_structural_health"]
