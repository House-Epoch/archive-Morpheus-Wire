from __future__ import annotations

from typing import Any

from persistence.pipeline_events import PipelineEvents

MORPHEUSWIRE_PIPELINE_REPORTS_TABLE = "morpheuswire_pipeline_reports"


class PipelineReports(PipelineEvents):
    async def insert_pipeline_report(
        self,
        *,
        project_id: str,
        job_key: str,
        phase_completed: int | None,
        report_path: str,
        report_kind: str = "phase_translation_audit",
        findings_summary: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        row: dict[str, Any] = {
            "project_id": project_id,
            "job_key": job_key,
            "report_path": report_path,
            "report_kind": report_kind,
            "findings_summary": findings_summary or {},
        }
        if phase_completed is not None:
            row["phase_completed"] = phase_completed
        try:
            rows = await self.upsert_rows(
                MORPHEUSWIRE_PIPELINE_REPORTS_TABLE,
                row,
                on_conflict="project_id,job_key",
            )
            return rows[0] if rows else row
        except Exception:  # noqa: bare-except-ok
            return None


__all__ = ["PipelineReports", "MORPHEUSWIRE_PIPELINE_REPORTS_TABLE"]
