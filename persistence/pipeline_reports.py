from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote
from typing import Any

from core.logging import configure_logging
from persistence.pipeline_events import PipelineEvents

MORPHEUSWIRE_PIPELINE_REPORTS_TABLE = "morpheuswire_pipeline_reports"
LOGGER = configure_logging("morpheuswire-runtime")


def _storage_safe_component(value: str) -> str:
    safe = "".join(ch if ch.isalnum() or ch in {"-", "_", "."} else "_" for ch in str(value or "").strip())
    return safe.strip("._") or "item"


def _storage_safe_object_path(value: str | Path) -> str:
    normalized = str(value).replace("\\", "/").strip().lstrip("/")
    return "/".join(_storage_safe_component(part) for part in normalized.split("/") if part)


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
        local_pdf_path: str | Path | None = None,
        storage_bucket: str | None = None,
        storage_object_path: str | None = None,
        pdf_size_bytes: int | None = None,
    ) -> dict[str, Any] | None:
        storage: dict[str, Any] = {}
        if local_pdf_path and not storage_object_path:
            storage = await self.upload_pipeline_report_pdf(
                project_id=project_id,
                report_path=report_path,
                local_pdf_path=local_pdf_path,
            ) or {}

        row: dict[str, Any] = {
            "project_id": project_id,
            "job_key": job_key,
            "report_path": report_path,
            "report_kind": report_kind,
            "findings_summary": findings_summary or {},
        }
        if phase_completed is not None:
            row["phase_completed"] = phase_completed
        storage_bucket = storage_bucket or storage.get("storage_bucket")
        storage_object_path = storage_object_path or storage.get("storage_object_path")
        pdf_size_bytes = pdf_size_bytes if pdf_size_bytes is not None else storage.get("pdf_size_bytes")
        uploaded_at = storage.get("uploaded_at")
        if storage_bucket:
            row["storage_bucket"] = storage_bucket
        if storage_object_path:
            row["storage_object_path"] = storage_object_path
        if pdf_size_bytes is not None:
            row["pdf_size_bytes"] = int(pdf_size_bytes)
        if uploaded_at:
            row["uploaded_at"] = uploaded_at
        try:
            rows = await self.upsert_rows(
                MORPHEUSWIRE_PIPELINE_REPORTS_TABLE,
                row,
                on_conflict="project_id,job_key,report_kind",
            )
            return rows[0] if rows else row
        except Exception as exc:  # noqa: bare-except-ok
            if "project_id,job_key,report_kind" in str(exc) or "unique" in str(exc).lower():
                try:
                    rows = await self.upsert_rows(
                        MORPHEUSWIRE_PIPELINE_REPORTS_TABLE,
                        row,
                        on_conflict="project_id,job_key",
                    )
                    return rows[0] if rows else row
                except Exception:
                    return None
            return None

    async def upload_pipeline_report_pdf(
        self,
        *,
        project_id: str,
        report_path: str,
        local_pdf_path: str | Path,
    ) -> dict[str, Any] | None:
        pdf_path = Path(local_pdf_path)
        if not pdf_path.exists() or not pdf_path.is_file():
            return None
        content = pdf_path.read_bytes()
        if not content:
            return None
        bucket = self.settings.asset_bucket
        object_path = _storage_safe_object_path(f"{project_id}/{report_path}")
        encoded = quote(object_path, safe="/")
        try:
            await self._request(
                "PUT",
                f"/storage/v1/object/{bucket}/{encoded}",
                headers=self._headers(
                    {
                        "x-upsert": "true",
                        "content-type": "application/pdf",
                        "cache-control": "3600",
                    }
                ),
                content=content,
            )
        except Exception as exc:  # noqa: bare-except-ok
            LOGGER.warning(
                "pipeline_report_storage_upload_failed project_id=%s report_path=%s error=%s",
                project_id,
                report_path,
                str(exc)[:300],
            )
            return None
        return {
            "storage_bucket": bucket,
            "storage_object_path": object_path,
            "pdf_size_bytes": len(content),
            "uploaded_at": datetime.now(timezone.utc).isoformat(),
        }


__all__ = ["PipelineReports", "MORPHEUSWIRE_PIPELINE_REPORTS_TABLE"]
