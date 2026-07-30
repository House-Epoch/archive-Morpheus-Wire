"""Normalize provider invoice/usage exports without inventing precision.

The normalized records are intentionally provider-neutral. Request-level
lines may reconcile a token_usage row; aggregate invoice lines remain control
totals and are never spread across customer projects.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Iterable


@dataclass(frozen=True, slots=True)
class BillingLine:
    external_line_id: str
    amount_usd: float
    provider_request_id: str | None = None
    model: str | None = None
    occurred_at: str | None = None
    quantity: float | None = None
    unit: str | None = None
    match_status: str = "unmatched"
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class BillingDocument:
    provider: str
    external_document_id: str
    document_kind: str
    total_usd: float
    source_sha256: str
    lines: tuple[BillingLine, ...]
    status: str | None = None
    currency: str = "USD"
    period_start: str | None = None
    period_end: str | None = None
    subtotal_usd: float | None = None
    tax_usd: float | None = None
    raw_payload: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)


def source_sha256(payload: Any) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _number(value: Any) -> float | None:
    if isinstance(value, dict):
        value = value.get("val")
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _usd(value: Any, *, cents: bool = False) -> float:
    parsed = _number(value) or 0.0
    return round(parsed / 100.0 if cents else parsed, 10)


def _month_bounds(year: Any, month: Any) -> tuple[str | None, str | None]:
    try:
        start = datetime(int(year), int(month), 1, tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None, None
    if start.month == 12:
        end = datetime(start.year + 1, 1, 1, tzinfo=timezone.utc)
    else:
        end = datetime(start.year, start.month + 1, 1, tzinfo=timezone.utc)
    return start.isoformat(), end.isoformat()


def parse_xai_invoice(invoice: dict[str, Any]) -> BillingDocument:
    """Normalize one xAI Management API invoice.

    Invoice monetary fields are USD cents. The invoice's own itemized lines
    are aggregate (model/unit), so they are control totals, not request matches.
    """
    invoice_id = str(
        invoice.get("invoiceId") or invoice.get("invoiceNumber") or source_sha256(invoice)
    )
    monthly = invoice.get("monthly") if isinstance(invoice.get("monthly"), dict) else {}
    cycle = (
        monthly.get("billingCycle")
        if isinstance(monthly.get("billingCycle"), dict)
        else invoice.get("billingCycle") or {}
    )
    period_start, period_end = _month_bounds(cycle.get("year"), cycle.get("month"))
    lines: list[BillingLine] = []
    for index, raw in enumerate(invoice.get("lines") or []):
        if not isinstance(raw, dict):
            continue
        line_key = "|".join(
            [
                str(raw.get("description") or ""),
                str(raw.get("unitType") or ""),
                str(raw.get("clusterName") or ""),
                str(index),
            ]
        )
        lines.append(
            BillingLine(
                external_line_id=hashlib.sha256(line_key.encode("utf-8")).hexdigest(),
                amount_usd=_usd(raw.get("amount"), cents=True),
                model=str(raw.get("description") or "") or None,
                quantity=_number(raw.get("numUnits")),
                unit=str(raw.get("unitType") or "") or None,
                match_status="aggregate_control",
                metadata={
                    "cluster_name": raw.get("clusterName"),
                    "unit_price_raw": raw.get("unitPrice"),
                },
            )
        )
    return BillingDocument(
        provider="xai",
        external_document_id=invoice_id,
        document_kind="invoice",
        status=str(invoice.get("invoiceStatus") or "") or None,
        currency="USD",
        period_start=period_start,
        period_end=period_end,
        subtotal_usd=_usd(invoice.get("subtotal"), cents=True),
        tax_usd=_usd(invoice.get("tax"), cents=True),
        total_usd=_usd(invoice.get("total"), cents=True),
        source_sha256=source_sha256(invoice),
        lines=tuple(lines),
        raw_payload=invoice,
        metadata={"invoice_number": invoice.get("invoiceNumber")},
    )


def parse_xai_invoices(payload: dict[str, Any]) -> list[BillingDocument]:
    return [
        parse_xai_invoice(invoice)
        for invoice in payload.get("invoices") or []
        if isinstance(invoice, dict)
    ]


def _first(container: dict[str, Any], keys: Iterable[str]) -> Any:
    for key in keys:
        value = container.get(key)
        if value is not None:
            return value
    return None


def parse_usage_export(
    payload: Any,
    *,
    provider: str,
    external_document_id: str | None = None,
) -> BillingDocument:
    """Normalize a request-level JSON usage export.

    Supported row containers are ``rows``, ``items``, ``usage``, and
    ``predictions`` (or a top-level list). A row is invoice truth only when it
    has an explicit USD field: cost_usd, amount_usd, or total_usd. Ambiguous
    ``cost``/``amount`` fields are deliberately rejected.
    """
    if isinstance(payload, list):
        wrapper: dict[str, Any] = {"rows": payload}
    elif isinstance(payload, dict):
        wrapper = payload
    else:
        raise ValueError("usage export must be a JSON object or array")
    rows: list[Any] = []
    for key in ("rows", "items", "usage", "predictions"):
        candidate = wrapper.get(key)
        if isinstance(candidate, list):
            rows = candidate
            break
    lines: list[BillingLine] = []
    for index, raw in enumerate(rows):
        if not isinstance(raw, dict):
            continue
        amount_raw = _first(raw, ("cost_usd", "amount_usd", "total_usd"))
        amount = _number(amount_raw)
        if amount is None:
            continue
        request_id = _first(raw, ("prediction_id", "request_id", "id"))
        line_id = _first(raw, ("line_id", "prediction_id", "request_id", "id"))
        line_id = str(line_id or f"row-{index}")
        lines.append(
            BillingLine(
                external_line_id=line_id,
                amount_usd=round(max(0.0, amount), 10),
                provider_request_id=str(request_id) if request_id else None,
                model=str(_first(raw, ("model", "model_id", "version")) or "") or None,
                occurred_at=str(_first(raw, ("created_at", "occurred_at", "timestamp")) or "") or None,
                quantity=_number(_first(raw, ("quantity", "units", "duration"))),
                unit=str(_first(raw, ("unit", "unit_type")) or "") or None,
                metadata={"source_row": index},
            )
        )
    digest = source_sha256(wrapper)
    total = _number(_first(wrapper, ("total_usd", "invoice_total_usd")))
    if total is None:
        total = sum(line.amount_usd for line in lines)
    doc_id = external_document_id or str(
        _first(wrapper, ("invoice_id", "document_id", "period")) or digest
    )
    document_kind = str(wrapper.get("document_kind") or "usage_export").strip().lower()
    if document_kind not in {"invoice", "invoice_preview", "usage_export", "manual_invoice"}:
        raise ValueError(f"unsupported document_kind: {document_kind}")
    return BillingDocument(
        provider=provider.strip().lower(),
        external_document_id=doc_id,
        document_kind=document_kind,
        status=str(wrapper.get("status") or "imported"),
        currency=str(wrapper.get("currency") or "USD").upper(),
        period_start=str(wrapper.get("period_start") or "") or None,
        period_end=str(wrapper.get("period_end") or "") or None,
        subtotal_usd=round(total, 10),
        tax_usd=_number(wrapper.get("tax_usd")),
        total_usd=round(total, 10),
        source_sha256=digest,
        lines=tuple(lines),
        raw_payload=wrapper,
    )


__all__ = [
    "BillingDocument",
    "BillingLine",
    "parse_usage_export",
    "parse_xai_invoice",
    "parse_xai_invoices",
    "source_sha256",
]
