"""Daily provider-cost reconciliation.

Truth precedence in ``morpheuswire_token_usage``:
invoice line > provider-reported request cost > versioned rate-card estimate.

xAI invoices are fetched from the Management API. Replicate does not expose a
public billing API, so its Billing -> Monthly usage -> Download JSON export is
read from ``MORPHEUSWIRE_REPLICATE_BILLING_EXPORT_DIR``.

Required:
  SUPABASE_URL
  SUPABASE_SERVICE_ROLE_KEY

Optional xAI:
  XAI_MANAGEMENT_API_KEY
  XAI_TEAM_ID

Optional file imports:
  MORPHEUSWIRE_REPLICATE_BILLING_EXPORT_DIR
  MORPHEUSWIRE_PROVIDER_INVOICE_EXPORT_DIR

Optional actual payment fees:
  STRIPE_SECRET_KEY
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx

from core.provider_billing import BillingDocument, BillingLine, parse_usage_export, parse_xai_invoices


class ReconciliationError(RuntimeError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class SupabaseRest:
    def __init__(self, url: str, service_key: str) -> None:
        self.url = url.rstrip("/")
        self.headers = {
            "apikey": service_key,
            "Authorization": f"Bearer {service_key}",
            "Content-Type": "application/json",
        }
        self.client = httpx.Client(timeout=60)

    def close(self) -> None:
        self.client.close()

    def upsert(
        self,
        table: str,
        row: dict[str, Any],
        *,
        on_conflict: str,
    ) -> dict[str, Any]:
        response = self.client.post(
            f"{self.url}/rest/v1/{table}",
            params={"on_conflict": on_conflict},
            headers={
                **self.headers,
                "Prefer": "resolution=merge-duplicates,return=representation",
            },
            json=row,
        )
        response.raise_for_status()
        rows = response.json() or []
        if not rows:
            raise ReconciliationError(f"{table} upsert returned no row")
        return rows[0]

    def insert(self, table: str, row: dict[str, Any]) -> dict[str, Any]:
        response = self.client.post(
            f"{self.url}/rest/v1/{table}",
            headers={**self.headers, "Prefer": "return=representation"},
            json=row,
        )
        response.raise_for_status()
        rows = response.json() or []
        if not rows:
            raise ReconciliationError(f"{table} insert returned no row")
        return rows[0]

    def select(self, table: str, params: dict[str, str]) -> list[dict[str, Any]]:
        response = self.client.get(
            f"{self.url}/rest/v1/{table}",
            headers=self.headers,
            params=params,
        )
        response.raise_for_status()
        return response.json() or []

    def patch(self, table: str, filters: dict[str, str], row: dict[str, Any]) -> None:
        response = self.client.patch(
            f"{self.url}/rest/v1/{table}",
            headers={**self.headers, "Prefer": "return=minimal"},
            params=filters,
            json=row,
        )
        response.raise_for_status()


def _document_row(doc: BillingDocument) -> dict[str, Any]:
    return {
        "provider": doc.provider,
        "external_document_id": doc.external_document_id,
        "document_kind": doc.document_kind,
        "status": doc.status,
        "currency": doc.currency,
        "period_start": doc.period_start,
        "period_end": doc.period_end,
        "subtotal_usd": doc.subtotal_usd,
        "tax_usd": doc.tax_usd,
        "total_usd": doc.total_usd,
        "source_sha256": doc.source_sha256,
        "raw_payload": doc.raw_payload,
        "metadata": doc.metadata,
    }


def _line_row(document_id: str, line: BillingLine) -> dict[str, Any]:
    row = asdict(line)
    row["document_id"] = document_id
    return row


def _match_request_line(
    db: SupabaseRest,
    *,
    provider: str,
    line_id: str,
    line: BillingLine,
) -> bool:
    if not line.provider_request_id:
        return False
    rows = db.select(
        "morpheuswire_token_usage",
        {
            "provider": f"eq.{provider}",
            "request_id": f"eq.{line.provider_request_id}",
            "select": "id",
            "limit": "2",
        },
    )
    if len(rows) != 1:
        return False
    usage_id = str(rows[0]["id"])
    db.patch(
        "morpheuswire_token_usage",
        {"id": f"eq.{usage_id}"},
        {
            "invoice_reconciled_cost_usd": line.amount_usd,
            "billing_line_id": line_id,
            "reconciled_at": _now(),
        },
    )
    db.patch(
        "morpheuswire_provider_billing_lines",
        {"id": f"eq.{line_id}"},
        {
            "matched_token_usage_id": usage_id,
            "match_status": "matched",
        },
    )
    return True


def _usage_totals(db: SupabaseRest, doc: BillingDocument) -> tuple[float, float]:
    if not doc.period_start or not doc.period_end:
        return 0.0, 0.0
    rows = db.select(
        "morpheuswire_token_usage",
        {
            "provider": f"eq.{doc.provider}",
            "created_at": f"gte.{doc.period_start}",
            "and": f"(created_at.lt.{doc.period_end})",
            "select": "rate_card_estimate_usd,provider_reported_cost_usd",
        },
    )
    estimate = sum(float(row.get("rate_card_estimate_usd") or 0) for row in rows)
    reported = sum(float(row.get("provider_reported_cost_usd") or 0) for row in rows)
    return estimate, reported


def import_document(db: SupabaseRest, doc: BillingDocument) -> dict[str, float | int]:
    saved = db.upsert(
        "morpheuswire_provider_billing_documents",
        _document_row(doc),
        on_conflict="provider,external_document_id",
    )
    document_id = str(saved["id"])
    matched = 0
    for line in doc.lines:
        saved_line = db.upsert(
            "morpheuswire_provider_billing_lines",
            _line_row(document_id, line),
            on_conflict="document_id,external_line_id",
        )
        if _match_request_line(
            db,
            provider=doc.provider,
            line_id=str(saved_line["id"]),
            line=line,
        ):
            matched += 1
    db.patch(
        "morpheuswire_provider_billing_documents",
        {"id": f"eq.{document_id}"},
        {"reconciled_at": _now()},
    )
    estimated, reported = _usage_totals(db, doc)
    return {
        "documents": 1,
        "lines": len(doc.lines),
        "matched": matched,
        "estimated": estimated,
        "reported": reported,
        "invoice": doc.total_usd,
    }


def fetch_xai_invoices() -> list[BillingDocument]:
    key = str(os.getenv("XAI_MANAGEMENT_API_KEY") or "").strip()
    team_id = str(os.getenv("XAI_TEAM_ID") or "").strip()
    if not key and not team_id:
        return []
    if not key or not team_id:
        raise ReconciliationError(
            "XAI_MANAGEMENT_API_KEY and XAI_TEAM_ID must be configured together"
        )
    response = httpx.get(
        f"https://management-api.x.ai/v1/billing/teams/{team_id}/invoices",
        headers={"Authorization": f"Bearer {key}"},
        timeout=60,
    )
    response.raise_for_status()
    return parse_xai_invoices(response.json())


def _json_documents(directory: str, *, provider: str | None) -> list[BillingDocument]:
    root = Path(directory).expanduser().resolve()
    if not root.is_dir():
        raise ReconciliationError(f"billing export directory does not exist: {root}")
    documents: list[BillingDocument] = []
    for path in sorted(root.glob("*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        resolved_provider = provider
        if resolved_provider is None and isinstance(payload, dict):
            resolved_provider = str(payload.get("provider") or "").strip().lower()
        if not resolved_provider:
            raise ReconciliationError(f"{path.name}: provider is required")
        documents.append(
            parse_usage_export(
                payload,
                provider=resolved_provider,
                external_document_id=None,
            )
        )
    return documents


def load_export_documents() -> list[BillingDocument]:
    documents: list[BillingDocument] = []
    replicate_dir = str(os.getenv("MORPHEUSWIRE_REPLICATE_BILLING_EXPORT_DIR") or "").strip()
    if replicate_dir:
        documents.extend(_json_documents(replicate_dir, provider="replicate"))
    provider_dir = str(os.getenv("MORPHEUSWIRE_PROVIDER_INVOICE_EXPORT_DIR") or "").strip()
    if provider_dir:
        documents.extend(_json_documents(provider_dir, provider=None))
    return documents


def _stripe_settlement(session: dict[str, Any]) -> dict[str, Any] | None:
    mode = str(session.get("mode") or "")
    invoice: dict[str, Any] | None = None
    if mode == "subscription":
        subscription = session.get("subscription")
        if not isinstance(subscription, dict):
            return None
        raw_invoice = subscription.get("latest_invoice")
        invoice = raw_invoice if isinstance(raw_invoice, dict) else None
        if invoice is None:
            return None
        payment_intent = invoice.get("payment_intent")
        charge = (
            payment_intent.get("latest_charge")
            if isinstance(payment_intent, dict)
            else None
        ) or invoice.get("charge")
    else:
        payment_intent = session.get("payment_intent")
        charge = (
            payment_intent.get("latest_charge")
            if isinstance(payment_intent, dict)
            else None
        )
    if not isinstance(charge, dict):
        return None
    balance = charge.get("balance_transaction")
    if not isinstance(balance, dict):
        return None
    fee = balance.get("fee")
    net = balance.get("net")
    if fee is None or net is None:
        return None
    return {
        "provider_fee_usd": round(float(fee) / 100.0, 6),
        "net_revenue_usd": round(float(net) / 100.0, 6),
        "provider_balance_transaction_id": str(balance.get("id") or "") or None,
        "provider_invoice_id": (
            str(invoice.get("id") or "") or None if invoice is not None else None
        ),
        "fee_reconciled_at": _now(),
    }


def _stripe_get(
    key: str,
    path: str,
    *,
    expansions: tuple[str, ...] = (),
) -> dict[str, Any]:
    response = httpx.get(
        f"https://api.stripe.com/v1/{path}",
        auth=(key, ""),
        params=[("expand[]", value) for value in expansions],
        timeout=60,
    )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict):
        raise ReconciliationError(f"Stripe {path} returned a non-object response")
    return payload


def _stripe_session_settlement(key: str, session_id: str) -> dict[str, Any] | None:
    """Resolve a Checkout Session to its actual balance transaction.

    Stripe expansion depth is capped, so subscription sessions are traversed
    explicitly rather than using an invalid five-level expansion.
    """
    session = _stripe_get(
        key,
        f"checkout/sessions/{quote(session_id, safe='')}",
        expansions=(
            "payment_intent.latest_charge.balance_transaction",
            "subscription.latest_invoice",
        ),
    )
    direct = _stripe_settlement(session)
    if direct is not None:
        return direct

    mode = str(session.get("mode") or "")
    invoice: dict[str, Any] | None = None
    if mode == "subscription":
        subscription = session.get("subscription")
        if isinstance(subscription, dict):
            raw_invoice = subscription.get("latest_invoice")
            if isinstance(raw_invoice, dict):
                invoice = raw_invoice
            elif raw_invoice:
                invoice = _stripe_get(
                    key,
                    f"invoices/{quote(str(raw_invoice), safe='')}",
                )
        elif subscription:
            hydrated_subscription = _stripe_get(
                key,
                f"subscriptions/{quote(str(subscription), safe='')}",
                expansions=("latest_invoice",),
            )
            raw_invoice = hydrated_subscription.get("latest_invoice")
            if isinstance(raw_invoice, dict):
                invoice = raw_invoice
            elif raw_invoice:
                invoice = _stripe_get(
                    key,
                    f"invoices/{quote(str(raw_invoice), safe='')}",
                )
        payment_intent = (invoice or {}).get("payment_intent")
    else:
        payment_intent = session.get("payment_intent")

    payment_intent_id = (
        payment_intent.get("id")
        if isinstance(payment_intent, dict)
        else payment_intent
    )
    charge: dict[str, Any] | None = None
    if payment_intent_id:
        hydrated_intent = _stripe_get(
            key,
            f"payment_intents/{quote(str(payment_intent_id), safe='')}",
            expansions=("latest_charge.balance_transaction",),
        )
        raw_charge = hydrated_intent.get("latest_charge")
        charge = raw_charge if isinstance(raw_charge, dict) else None
    if charge is None and invoice is not None:
        raw_charge = invoice.get("charge")
        if isinstance(raw_charge, dict):
            charge = raw_charge
        elif raw_charge:
            charge = _stripe_get(
                key,
                f"charges/{quote(str(raw_charge), safe='')}",
                expansions=("balance_transaction",),
            )
    if charge is None:
        return None

    resolved_session: dict[str, Any] = {"mode": mode}
    if mode == "subscription":
        resolved_session["subscription"] = {
            "latest_invoice": {
                **(invoice or {}),
                "payment_intent": {"latest_charge": charge},
            }
        }
    else:
        resolved_session["payment_intent"] = {"latest_charge": charge}
    return _stripe_settlement(resolved_session)


def reconcile_stripe_fees(db: SupabaseRest) -> tuple[int, float]:
    """Fill actual processor fee/net for webhook-fulfilled Stripe orders."""
    key = str(os.getenv("STRIPE_SECRET_KEY") or "").strip()
    if not key:
        return 0, 0.0
    orders = db.select(
        "morpheuswire_payment_orders",
        {
            "provider": "eq.stripe",
            "status": "eq.succeeded",
            "fee_reconciled_at": "is.null",
            "select": "id,provider_session_id",
            "limit": "1000",
        },
    )
    reconciled = 0
    fees = 0.0
    for order in orders:
        session_id = str(order.get("provider_session_id") or "").strip()
        if not session_id:
            continue
        settlement = _stripe_session_settlement(key, session_id)
        if settlement is None:
            continue
        db.patch(
            "morpheuswire_payment_orders",
            {"id": f"eq.{order['id']}"},
            settlement,
        )
        reconciled += 1
        fees += float(settlement["provider_fee_usd"])
    return reconciled, fees


def reconcile(*, allow_empty: bool = False) -> int:
    url = str(
        os.getenv("SUPABASE_URL") or os.getenv("MORPHEUSWIRE_SUPABASE_URL") or ""
    ).strip()
    service_key = str(
        os.getenv("SUPABASE_SERVICE_ROLE_KEY")
        or os.getenv("MORPHEUSWIRE_SUPABASE_SERVICE_ROLE_KEY")
        or ""
    ).strip()
    if not url or not service_key:
        raise ReconciliationError("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are required")

    db = SupabaseRest(url, service_key)
    run = db.insert("morpheuswire_provider_reconciliation_runs", {"status": "running"})
    run_id = str(run["id"])
    totals: dict[str, float] = {
        "documents": 0,
        "lines": 0,
        "matched": 0,
        "estimated": 0.0,
        "reported": 0.0,
        "invoice": 0.0,
        "stripe_orders": 0,
        "stripe_fees": 0.0,
    }
    providers: set[str] = set()
    errors: list[str] = []
    try:
        documents: list[BillingDocument] = []
        try:
            documents.extend(fetch_xai_invoices())
        except Exception as exc:  # continue with file providers
            errors.append(f"xai: {type(exc).__name__}: {exc}")
        try:
            documents.extend(load_export_documents())
        except Exception as exc:
            errors.append(f"exports: {type(exc).__name__}: {exc}")
        try:
            stripe_orders, stripe_fees = reconcile_stripe_fees(db)
            totals["stripe_orders"] = stripe_orders
            totals["stripe_fees"] = stripe_fees
            if stripe_orders:
                providers.add("stripe")
        except Exception as exc:
            errors.append(f"stripe: {type(exc).__name__}: {exc}")
        if not documents and not allow_empty:
            errors.append("no billing source produced a document")
        for doc in documents:
            try:
                result = import_document(db, doc)
            except Exception as exc:
                errors.append(f"{doc.provider}/{doc.external_document_id}: {type(exc).__name__}: {exc}")
                continue
            providers.add(doc.provider)
            for key, value in result.items():
                totals[key] += float(value)
        status = "succeeded" if not errors else ("partial" if totals["documents"] else "failed")
        variance = totals["invoice"] - (
            totals["reported"] if totals["reported"] > 0 else totals["estimated"]
        )
        db.patch(
            "morpheuswire_provider_reconciliation_runs",
            {"id": f"eq.{run_id}"},
            {
                "completed_at": _now(),
                "status": status,
                "providers": sorted(providers),
                "documents_imported": int(totals["documents"]),
                "lines_imported": int(totals["lines"]),
                "usage_rows_reconciled": int(totals["matched"]),
                "payment_orders_reconciled": int(totals["stripe_orders"]),
                "estimated_total_usd": round(totals["estimated"], 6),
                "provider_reported_total_usd": round(totals["reported"], 6),
                "invoice_total_usd": round(totals["invoice"], 6),
                "variance_usd": round(variance, 6),
                "error_summary": "\n".join(errors)[:4000] or None,
                "metadata": {
                    "stripe_actual_fees_usd": round(totals["stripe_fees"], 6),
                },
            },
        )
        print(
            json.dumps(
                {
                    "status": status,
                    "providers": sorted(providers),
                    "documents": int(totals["documents"]),
                    "lines": int(totals["lines"]),
                    "usage_rows_reconciled": int(totals["matched"]),
                    "payment_orders_reconciled": int(totals["stripe_orders"]),
                    "variance_usd": round(variance, 6),
                    "errors": errors,
                },
                sort_keys=True,
            )
        )
        return 0 if status in {"succeeded", "partial"} else 1
    finally:
        db.close()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--allow-empty",
        action="store_true",
        help="Record a successful no-op when no billing source has data.",
    )
    args = parser.parse_args()
    try:
        return reconcile(allow_empty=args.allow_empty)
    except Exception as exc:
        print(f"billing reconciliation failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
