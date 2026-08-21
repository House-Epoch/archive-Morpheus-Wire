from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from persistence.teams import Teams

MORPHEUSWIRE_USAGE_JOBS_TABLE = "morpheuswire_usage_jobs"
MORPHEUSWIRE_TOKEN_USAGE_TABLE = "morpheuswire_token_usage"
MORPHEUSWIRE_USAGE_ALERTS_TABLE = "morpheuswire_usage_alerts"
MORPHEUSWIRE_USAGE_QUOTAS_TABLE = "morpheuswire_usage_quotas"
MORPHEUSWIRE_MODEL_PRICING_TABLE = "morpheuswire_model_pricing"

MORPHEUSWIRE_RESOLVE_TEAM_QUOTA_RPC = "resolve_morpheuswire_team_quota"
MORPHEUSWIRE_TEAM_USAGE_MTD_RPC = "morpheuswire_team_usage_mtd"

# ``interrupted`` = graceful shutdown / transient requeue (not user-billable).
# Allowed at the app layer even if an older DB check constraint only lists the
# original five statuses — complete_job writes via PATCH and will log+drop if
# the constraint rejects; callers still stamp cost_class=platform_loss.
USAGE_JOB_STATUSES = frozenset({
    "queued",
    "running",
    "succeeded",
    "failed",
    "canceled",
    "interrupted",
})

# Settlement / admin cost accounting: only succeeded attempts are charged.
BILLABLE_USAGE_JOB_STATUSES = frozenset({"succeeded"})
PLATFORM_LOSS_USAGE_JOB_STATUSES = frozenset({
    "failed",
    "error",
    "interrupted",
    "canceled",
})


def usage_job_cost_class(status: str | None) -> str:
    """Classify a usage_job status for billing vs platform-loss accounting.

    Returns ``billable``, ``platform_loss``, ``in_flight``, or ``unknown``.
    """
    value = str(status or "").strip().lower()
    if value in BILLABLE_USAGE_JOB_STATUSES:
        return "billable"
    if value in PLATFORM_LOSS_USAGE_JOB_STATUSES:
        return "platform_loss"
    if value in {"running", "queued"}:
        return "in_flight"
    return "unknown"
TOKEN_REQUEST_KINDS = frozenset({
    "chat",
    "responses",
    "completion",
    "image",
    "video",
    "embedding",
    "audio",
    "rerank",
    "other",
})
USAGE_ALERT_SEVERITIES = frozenset({"info", "warning", "critical"})

USAGE_JOB_COLUMNS = (
    "id,project_id,team_id,user_id,pipeline_job_id,parent_job_id,run_id,"
    "job_type,phase,frame_id,asset_id,handler,status,started_at,completed_at,"
    "duration_ms,estimated_cost_usd,metadata,created_at,updated_at"
)
TOKEN_USAGE_COLUMNS = (
    "id,usage_job_id,billing_item_id,project_id,team_id,user_id,tier,provider,model,request_kind,"
    "input_tokens,output_tokens,reasoning_tokens,cached_input_tokens,total_tokens,"
    "input_cost_usd,output_cost_usd,reasoning_cost_usd,cached_input_cost_usd,"
    "per_call_cost_usd,estimated_cost_usd,rate_card_estimate_usd,"
    "provider_reported_cost_usd,invoice_reconciled_cost_usd,canonical_cost_usd,"
    "canonical_cost_source,pricing_id,billing_line_id,reconciled_at,"
    "request_id,prompt_cache_key,metadata,created_at"
)
USAGE_ALERT_COLUMNS = (
    "id,team_id,project_id,alert_kind,severity,percent_used,message,details,"
    "acknowledged_at,acknowledged_by,created_at"
)
MODEL_PRICING_COLUMNS = (
    "provider,model,input_per_1m_usd,output_per_1m_usd,reasoning_per_1m_usd,"
    "cached_input_per_1m_usd,per_call_usd,unit,notes,effective_at"
)
USAGE_QUOTA_COLUMNS = (
    "team_id,jobs_limit_monthly,tokens_limit_monthly,cost_limit_monthly_usd,"
    "alert_threshold_percent,feature_flags,updated_at"
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _clean_int(value: int | None) -> int:
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def _clean_float(value: float | int | None) -> float:
    try:
        return max(0.0, float(value or 0.0))
    except (TypeError, ValueError):
        return 0.0


def _clean_limit(value: int, *, default: int = 100, maximum: int = 500) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        parsed = default
    return min(max(1, parsed), maximum)


def _clean_offset(value: int) -> int:
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def normalize_usage_job_status(value: str | None, *, default: str = "running") -> str:
    status = str(value or default).strip().lower()
    return status if status in USAGE_JOB_STATUSES else default


def normalize_token_request_kind(value: str | None) -> str:
    kind = str(value or "other").strip().lower()
    return kind if kind in TOKEN_REQUEST_KINDS else "other"


def normalize_usage_alert_severity(value: str | None) -> str:
    severity = str(value or "warning").strip().lower()
    return severity if severity in USAGE_ALERT_SEVERITIES else "warning"


class Usage(Teams):
    async def upsert_usage_job(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        if not payload:
            return None
        row = dict(payload)
        row["status"] = normalize_usage_job_status(str(row.get("status") or "running"))
        row["job_type"] = str(row.get("job_type") or "other").strip() or "other"
        row["metadata"] = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
        rows = await self.upsert_rows(
            MORPHEUSWIRE_USAGE_JOBS_TABLE,
            row,
            on_conflict="id",
        )
        return rows[0] if rows else row

    async def list_usage_jobs(
        self,
        team_id: str,
        *,
        limit: int = 50,
        offset: int = 0,
        status: str | None = None,
        project_id: str | None = None,
        job_type: str | None = None,
    ) -> list[dict[str, Any]]:
        team_id_clean = str(team_id or "").strip()
        if not team_id_clean:
            return []
        filters: dict[str, str] = {
            "team_id": f"eq.{team_id_clean}",
            "order": "created_at.desc",
            "limit": str(_clean_limit(limit)),
            "offset": str(_clean_offset(offset)),
        }
        if status:
            filters["status"] = f"eq.{normalize_usage_job_status(status)}"
        if project_id:
            filters["project_id"] = f"eq.{str(project_id).strip()}"
        if job_type:
            filters["job_type"] = f"eq.{str(job_type).strip()}"
        return await self.select_rows(
            MORPHEUSWIRE_USAGE_JOBS_TABLE,
            filters=filters,
            columns=USAGE_JOB_COLUMNS,
        )

    async def complete_usage_job(
        self,
        usage_job_id: str,
        *,
        status: str = "succeeded",
        completed_at: str | None = None,
        duration_ms: int | None = None,
        estimated_cost_usd: float | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        usage_job_id_clean = str(usage_job_id or "").strip()
        if not usage_job_id_clean:
            return None
        patch: dict[str, Any] = {
            "status": normalize_usage_job_status(status, default="succeeded"),
            "completed_at": completed_at or _utc_now(),
        }
        if duration_ms is not None:
            patch["duration_ms"] = _clean_int(duration_ms)
        if estimated_cost_usd is not None:
            patch["estimated_cost_usd"] = round(_clean_float(estimated_cost_usd), 6)
        if metadata is not None:
            patch["metadata"] = metadata if isinstance(metadata, dict) else {}
        response = await self._request(
            "PATCH",
            f"/rest/v1/{MORPHEUSWIRE_USAGE_JOBS_TABLE}",
            params={"id": f"eq.{usage_job_id_clean}"},
            headers=self._headers({"Prefer": "return=representation"}),
            json=patch,
        )
        data = response.json()
        return data[0] if isinstance(data, list) and data else None

    async def record_token_usage_row(
        self,
        *,
        provider: str,
        model: str,
        request_kind: str = "chat",
        usage_job_id: str | None = None,
        project_id: str | None = None,
        team_id: str | None = None,
        user_id: str | None = None,
        tier: str | None = None,
        input_tokens: int = 0,
        output_tokens: int = 0,
        reasoning_tokens: int = 0,
        cached_input_tokens: int = 0,
        estimated_cost_usd: float | None = None,
        per_call_cost_usd: float | None = None,
        request_id: str | None = None,
        prompt_cache_key: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        provider_clean = str(provider or "").strip()
        model_clean = str(model or "").strip()
        if not provider_clean or not model_clean:
            return None
        tier_clean = str(tier or "").strip().lower() or None
        metadata_out = metadata if isinstance(metadata, dict) else {}
        if tier_clean:
            metadata_out = {**metadata_out, "tier": metadata_out.get("tier", tier_clean)}
        row: dict[str, Any] = {
            "usage_job_id": str(usage_job_id).strip() if usage_job_id else None,
            "billing_item_id": (
                str(metadata_out.get("billing_item_id") or "").strip() or None
            ),
            "project_id": str(project_id).strip() if project_id else None,
            "team_id": str(team_id).strip() if team_id else None,
            "user_id": str(user_id).strip() if user_id else None,
            "tier": tier_clean,
            "provider": provider_clean,
            "model": model_clean,
            "request_kind": normalize_token_request_kind(request_kind),
            "input_tokens": _clean_int(input_tokens),
            "output_tokens": _clean_int(output_tokens),
            "reasoning_tokens": _clean_int(reasoning_tokens),
            "cached_input_tokens": _clean_int(cached_input_tokens),
            "estimated_cost_usd": round(_clean_float(estimated_cost_usd), 6),
            "request_id": str(request_id).strip() if request_id else None,
            "prompt_cache_key": str(prompt_cache_key).strip() if prompt_cache_key else None,
            "metadata": metadata_out,
        }
        if per_call_cost_usd is not None:
            row["per_call_cost_usd"] = round(_clean_float(per_call_cost_usd), 6)
        rows = await self.upsert_rows(
            MORPHEUSWIRE_TOKEN_USAGE_TABLE,
            row,
            on_conflict="id",
        )
        return rows[0] if rows else row

    async def list_token_usage(
        self,
        team_id: str,
        *,
        limit: int = 100,
        project_id: str | None = None,
        provider: str | None = None,
        model: str | None = None,
    ) -> list[dict[str, Any]]:
        team_id_clean = str(team_id or "").strip()
        if not team_id_clean:
            return []
        filters: dict[str, str] = {
            "team_id": f"eq.{team_id_clean}",
            "order": "created_at.desc",
            "limit": str(_clean_limit(limit)),
        }
        if project_id:
            filters["project_id"] = f"eq.{str(project_id).strip()}"
        if provider:
            filters["provider"] = f"eq.{str(provider).strip()}"
        if model:
            filters["model"] = f"eq.{str(model).strip()}"
        return await self.select_rows(
            MORPHEUSWIRE_TOKEN_USAGE_TABLE,
            filters=filters,
            columns=TOKEN_USAGE_COLUMNS,
        )

    async def emit_usage_alert(
        self,
        *,
        team_id: str,
        alert_kind: str,
        message: str,
        severity: str = "warning",
        percent_used: float | None = None,
        project_id: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        team_id_clean = str(team_id or "").strip()
        alert_kind_clean = str(alert_kind or "").strip()
        message_clean = str(message or "").strip()
        if not team_id_clean or not alert_kind_clean or not message_clean:
            return None
        row = {
            "team_id": team_id_clean,
            "project_id": str(project_id).strip() if project_id else None,
            "alert_kind": alert_kind_clean,
            "severity": normalize_usage_alert_severity(severity),
            "percent_used": round(_clean_float(percent_used), 2) if percent_used is not None else None,
            "message": message_clean[:1000],
            "details": details if isinstance(details, dict) else {},
        }
        rows = await self.upsert_rows(
            MORPHEUSWIRE_USAGE_ALERTS_TABLE,
            row,
            on_conflict="id",
        )
        return rows[0] if rows else row

    async def list_usage_alerts(
        self,
        team_id: str,
        *,
        include_acknowledged: bool = False,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        team_id_clean = str(team_id or "").strip()
        if not team_id_clean:
            return []
        filters: dict[str, str] = {
            "team_id": f"eq.{team_id_clean}",
            "order": "created_at.desc",
            "limit": str(_clean_limit(limit)),
        }
        if not include_acknowledged:
            filters["acknowledged_at"] = "is.null"
        return await self.select_rows(
            MORPHEUSWIRE_USAGE_ALERTS_TABLE,
            filters=filters,
            columns=USAGE_ALERT_COLUMNS,
        )

    async def acknowledge_usage_alert(
        self,
        *,
        team_id: str,
        alert_id: str,
        acknowledged_by: str | None = None,
        acknowledged_at: str | None = None,
    ) -> dict[str, Any] | None:
        team_id_clean = str(team_id or "").strip()
        alert_id_clean = str(alert_id or "").strip()
        if not team_id_clean or not alert_id_clean:
            return None
        patch = {
            "acknowledged_at": acknowledged_at or _utc_now(),
            "acknowledged_by": str(acknowledged_by).strip() if acknowledged_by else None,
        }
        response = await self._request(
            "PATCH",
            f"/rest/v1/{MORPHEUSWIRE_USAGE_ALERTS_TABLE}",
            params={"id": f"eq.{alert_id_clean}", "team_id": f"eq.{team_id_clean}"},
            headers=self._headers({"Prefer": "return=representation"}),
            json=patch,
        )
        data = response.json()
        return data[0] if isinstance(data, list) and data else None

    async def resolve_team_quota(self, team_id: str) -> dict[str, Any]:
        team_id_clean = str(team_id or "").strip()
        if not team_id_clean:
            return {}
        rows = await self.rpc(
            MORPHEUSWIRE_RESOLVE_TEAM_QUOTA_RPC,
            payload={"target_team_id": team_id_clean},
        )
        if isinstance(rows, list):
            return rows[0] if rows else {}
        return rows if isinstance(rows, dict) else {}

    async def team_usage_mtd(self, team_id: str) -> dict[str, Any]:
        team_id_clean = str(team_id or "").strip()
        if not team_id_clean:
            return {}
        rows = await self.rpc(
            MORPHEUSWIRE_TEAM_USAGE_MTD_RPC,
            payload={"target_team_id": team_id_clean},
        )
        if isinstance(rows, list):
            return rows[0] if rows else {}
        return rows if isinstance(rows, dict) else {}

    async def fetch_usage_quota(self, team_id: str) -> dict[str, Any] | None:
        team_id_clean = str(team_id or "").strip()
        if not team_id_clean:
            return None
        rows = await self.select_rows(
            MORPHEUSWIRE_USAGE_QUOTAS_TABLE,
            filters={"team_id": f"eq.{team_id_clean}", "limit": "1"},
            columns=USAGE_QUOTA_COLUMNS,
        )
        return rows[0] if rows else None

    async def upsert_usage_quota(self, team_id: str, patch: dict[str, Any]) -> dict[str, Any] | None:
        team_id_clean = str(team_id or "").strip()
        if not team_id_clean or not patch:
            return None
        row = dict(patch)
        row["team_id"] = team_id_clean
        if not isinstance(row.get("feature_flags"), dict):
            row.pop("feature_flags", None)
        rows = await self.upsert_rows(
            MORPHEUSWIRE_USAGE_QUOTAS_TABLE,
            row,
            on_conflict="team_id",
        )
        return rows[0] if rows else row

    async def list_model_pricing(self, *, latest_only: bool = True) -> list[dict[str, Any]]:
        rows = await self.select_rows(
            MORPHEUSWIRE_MODEL_PRICING_TABLE,
            filters={"order": "provider.asc,model.asc,effective_at.desc"},
            columns=MODEL_PRICING_COLUMNS,
        )
        if not latest_only:
            return rows
        latest: dict[tuple[str, str], dict[str, Any]] = {}
        for row in rows:
            key = (str(row.get("provider") or ""), str(row.get("model") or ""))
            if key not in latest:
                latest[key] = row
        return list(latest.values())


__all__ = [
    "MODEL_PRICING_COLUMNS",
    "MORPHEUSWIRE_MODEL_PRICING_TABLE",
    "MORPHEUSWIRE_RESOLVE_TEAM_QUOTA_RPC",
    "MORPHEUSWIRE_TEAM_USAGE_MTD_RPC",
    "MORPHEUSWIRE_TOKEN_USAGE_TABLE",
    "MORPHEUSWIRE_USAGE_ALERTS_TABLE",
    "MORPHEUSWIRE_USAGE_JOBS_TABLE",
    "MORPHEUSWIRE_USAGE_QUOTAS_TABLE",
    "TOKEN_REQUEST_KINDS",
    "TOKEN_USAGE_COLUMNS",
    "USAGE_ALERT_COLUMNS",
    "USAGE_ALERT_SEVERITIES",
    "USAGE_JOB_COLUMNS",
    "USAGE_JOB_STATUSES",
    "USAGE_QUOTA_COLUMNS",
    "Usage",
    "normalize_token_request_kind",
    "normalize_usage_alert_severity",
    "normalize_usage_job_status",
]
