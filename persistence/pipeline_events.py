from __future__ import annotations

import asyncio
import importlib
import json
import logging
import time
from typing import Any

from persistence.pipeline_jobs import PipelineJobs
from core.logging import configure_logging

LOGGER = configure_logging("morpheuswire-runtime")

MORPHEUSWIRE_PIPELINE_EVENTS_TABLE = "morpheuswire_pipeline_events"

_PIPELINE_EVENTS_DISABLED_UNTIL: float = 0.0
_PIPELINE_EVENTS_COOLDOWN_SECONDS = 300
_PIPELINE_EVENTS_MAX_DETAILS_LEN = 4000


def _enrich_event_details_with_trace(details: dict[str, Any]) -> dict[str, Any]:
    enriched = dict(details)
    try:
        bundle = importlib.import_module("pipeline.graph.api").trace_fields()
    except Exception:
        bundle = {}
    if any(bundle.get(key) for key in ("correlation_id", "traceparent")):
        for key, value in bundle.items():
            if value and not enriched.get(key):
                enriched[key] = value

    try:
        from observability.otel_setup import current_trace_and_span_ids

        trace_id, span_id = current_trace_and_span_ids()
    except Exception:
        trace_id, span_id = "", ""
    if trace_id and not enriched.get("trace_id"):
        enriched["trace_id"] = trace_id
    if span_id and not enriched.get("span_id"):
        enriched["span_id"] = span_id
    try:
        from observability.agent_telemetry import current_agent_context

        agent_context = current_agent_context()
    except Exception:
        agent_context = {}
    if agent_context and not enriched.get("agent_context"):
        enriched["agent_context"] = dict(agent_context)
    return enriched


class PipelineEvents(PipelineJobs):
    _EVENT_BUFFER: list[dict[str, Any]] = []
    _EVENT_BUFFER_MAX = 20
    _EVENT_FLUSH_INTERVAL = 2.0
    _EVENT_FLUSH_TASK: asyncio.Task[None] | None = None
    _EVENTS_DROPPED = 0

    async def _flush_event_buffer(self) -> None:
        cls = PipelineEvents
        if not cls._EVENT_BUFFER:
            return
        batch = cls._EVENT_BUFFER[:cls._EVENT_BUFFER_MAX]
        del cls._EVENT_BUFFER[:cls._EVENT_BUFFER_MAX]
        try:
            await self._request(
                "POST",
                f"/rest/v1/{MORPHEUSWIRE_PIPELINE_EVENTS_TABLE}",
                headers=self._headers({"Prefer": "return=minimal"}),
                json=batch,
            )
        except RuntimeError as exc:
            text = str(exc)
            if "relation" in text and MORPHEUSWIRE_PIPELINE_EVENTS_TABLE in text:
                global _PIPELINE_EVENTS_DISABLED_UNTIL
                _PIPELINE_EVENTS_DISABLED_UNTIL = time.monotonic() + _PIPELINE_EVENTS_COOLDOWN_SECONDS
                LOGGER.warning(
                    "morpheuswire_pipeline_events table missing; pausing event "
                    "log writes for %ds (self-heals after migration).",
                    _PIPELINE_EVENTS_COOLDOWN_SECONDS,
                )
                cls._EVENTS_DROPPED += len(batch) + len(cls._EVENT_BUFFER)
                cls._EVENT_BUFFER.clear()
                return
            if "agent_context" in text and ("column" in text or "schema cache" in text.lower()):
                downgraded = [dict(row) for row in batch]
                for row in downgraded:
                    row.pop("agent_context", None)
                try:
                    await self._request(
                        "POST",
                        f"/rest/v1/{MORPHEUSWIRE_PIPELINE_EVENTS_TABLE}",
                        headers=self._headers({"Prefer": "return=minimal"}),
                        json=downgraded,
                    )
                    return
                except Exception as retry_exc:  # noqa: BLE001
                    LOGGER.warning("flush_pipeline_events_agent_context_retry_failed: %s", retry_exc)
            cls._EVENTS_DROPPED += len(batch)
            LOGGER.warning("flush_pipeline_events_failed: %s", text)
        except Exception as exc:  # noqa: bare-except-ok
            cls._EVENTS_DROPPED += len(batch)
            LOGGER.warning("flush_pipeline_events_exception: %s", exc)

    async def _schedule_event_flush(self) -> None:
        await asyncio.sleep(self._EVENT_FLUSH_INTERVAL)
        await self._flush_event_buffer()
        PipelineEvents._EVENT_FLUSH_TASK = None

    def _ensure_flush_scheduled(self) -> None:
        cls = PipelineEvents
        if cls._EVENT_FLUSH_TASK is not None and not cls._EVENT_FLUSH_TASK.done():
            return
        try:
            loop = asyncio.get_running_loop()
            cls._EVENT_FLUSH_TASK = loop.create_task(self._schedule_event_flush())
        except RuntimeError:
            pass

    async def append_pipeline_event(
        self,
        *,
        project_id: str,
        event: str,
        level: str = "info",
        job_key: str | None = None,
        run_id: str | None = None,
        phase: str | None = None,
        stage: str | None = None,
        kind: str | None = None,
        item_id: str | None = None,
        message: str | None = None,
        error_type: str | None = None,
        details: dict[str, Any] | None = None,
        agent_context: dict[str, Any] | None = None,
        owner_user_id: str | None = None,
        owner_email: str | None = None,
        repeat_count: int | None = None,
        last_seen_at: str | None = None,
        dedup_key: str | None = None,
    ) -> None:
        global _PIPELINE_EVENTS_DISABLED_UNTIL
        now_monotonic = time.monotonic()
        if now_monotonic < _PIPELINE_EVENTS_DISABLED_UNTIL:
            return
        if not project_id or not event:
            return
        level_norm = (level or "info").lower()
        if level_norm not in {"debug", "info", "warning", "error", "critical"}:
            level_norm = "info"
        safe_details = _enrich_event_details_with_trace(details if isinstance(details, dict) else {})
        if agent_context is None:
            try:
                from observability.agent_telemetry import current_agent_context

                agent_context = current_agent_context()
            except Exception:
                agent_context = {}
        safe_agent_context = dict(agent_context or {})
        from observability.pii_redactor import redact_payload

        redacted = redact_payload(
            {
                "details": safe_details,
                "agent_context": safe_agent_context,
                "message": message or "",
                "owner_email": owner_email or "",
            }
        )
        safe_details = dict(redacted.get("details") or {})
        safe_agent_context = dict(redacted.get("agent_context") or {})
        safe_message = str(redacted.get("message") or "")
        safe_owner_email = str(redacted.get("owner_email") or "")
        try:
            serialised = json.dumps(safe_details, default=str)
        except Exception:  # noqa: bare-except-ok
            serialised = "{}"
        if len(serialised) > _PIPELINE_EVENTS_MAX_DETAILS_LEN:
            safe_details = {
                "_truncated": True,
                "_original_len": len(serialised),
                "preview": serialised[:_PIPELINE_EVENTS_MAX_DETAILS_LEN],
            }
        owner_user_id_clean = (owner_user_id or "").strip() or None
        owner_email_clean = safe_owner_email.strip() or None
        repeat_count_value = 1
        if repeat_count is not None:
            repeat_count_value = max(1, int(repeat_count))
        row = {
            "project_id": project_id,
            "job_key": job_key,
            "run_id": run_id,
            "phase": phase,
            "stage": stage,
            "event": event[:200],
            "level": level_norm,
            "kind": kind,
            "item_id": item_id,
            "message": safe_message[:2000] or None,
            "error_type": error_type,
            "details": safe_details,
            "agent_context": safe_agent_context,
            "owner_user_id": owner_user_id_clean,
            "owner_email": owner_email_clean,
            "repeat_count": repeat_count_value,
            "last_seen_at": str(last_seen_at) if last_seen_at else None,
            "dedup_key": str(dedup_key)[:200] if dedup_key else None,
        }

        PipelineEvents._EVENT_BUFFER.append(row)
        if len(PipelineEvents._EVENT_BUFFER) >= PipelineEvents._EVENT_BUFFER_MAX:
            await self._flush_event_buffer()
        else:
            self._ensure_flush_scheduled()

    async def list_pipeline_events(
        self,
        project_id: str,
        *,
        level: str | None = None,
        event: str | None = None,
        since: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        if not project_id:
            return []
        if time.monotonic() < _PIPELINE_EVENTS_DISABLED_UNTIL:
            return []
        filters: dict[str, str] = {
            "project_id": f"eq.{project_id}",
            "order": "created_at.desc",
            "limit": str(max(1, min(int(limit or 50), 500))),
        }
        if level:
            lvl = level.lower()
            if lvl in {"debug", "info", "warning", "error", "critical"}:
                filters["level"] = f"eq.{lvl}"
        if event:
            filters["event"] = f"eq.{event}"
        if since:
            filters["created_at"] = f"gte.{since}"
        try:
            return await self.select_rows(
                MORPHEUSWIRE_PIPELINE_EVENTS_TABLE,
                filters=filters,
            )
        except RuntimeError as exc:
            if "relation" in str(exc) and MORPHEUSWIRE_PIPELINE_EVENTS_TABLE in str(exc):
                globals()["_PIPELINE_EVENTS_DISABLED_UNTIL"] = (
                    time.monotonic() + _PIPELINE_EVENTS_COOLDOWN_SECONDS
                )
            return []
        except Exception:  # noqa: bare-except-ok
            return []

    @classmethod
    def events_dropped_count(cls) -> int:
        return cls._EVENTS_DROPPED


__all__ = [
    "PipelineEvents",
    "MORPHEUSWIRE_PIPELINE_EVENTS_TABLE",
]
