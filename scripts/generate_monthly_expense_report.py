"""Generate a monthly itemized expense report PDF and upload it to Supabase.

Runs as a Railway scheduled job on the 1st of each calendar month at
06:00 UTC. Pools the previous month's morpheuswire_token_usage and
morpheuswire_infra_costs rows, rolls them up by canonical model (Grok 4.2,
Grok 4.1 Fast, R2V, Nano-Banana 2/Pro, P-Image) plus Railway compute /
network / storage, renders a one-page PDF, and:

  1. Uploads PDF to Supabase storage `expense-reports/<period>.pdf`
  2. Upserts a row into public.morpheuswire_expense_reports with the
     itemized line_items + totals + storage path

Idempotent - re-running for the same month replaces the previous row
and overwrites the PDF object.

Usage:
  python scripts/generate_monthly_expense_report.py [--period 2026-04] [--team-id <uuid>]

Env required:
  MORPHEUSWIRE_SUPABASE_URL
  MORPHEUSWIRE_SUPABASE_SERVICE_ROLE_KEY
"""

from __future__ import annotations

import argparse
import io
import json
import os
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx
from fpdf import FPDF


# ════════════════════════════════════════════════════════════════════════
# CANONICAL MODEL MATCHING - keep in sync with UsageHub.tsx
# ════════════════════════════════════════════════════════════════════════

@dataclass
class CanonicalModel:
    label: str
    family: str  # "grok" | "replicate"
    unit: str    # "tokens" | "requests"
    matchers: tuple[str, ...]


CANONICAL_MODELS: list[CanonicalModel] = [
    CanonicalModel("Grok latest", "grok", "tokens",
                  ("grok-latest",)),
    CanonicalModel("Grok 4.1 Fast (reasoning)", "grok", "tokens",
                  ("grok-4-1-fast", "grok-4.1-fast", "grok-4-1-fast-reasoning")),
    CanonicalModel("Grok R2V", "replicate", "requests",
                  ("grok-imagine-r2v", "grok-r2v", "xai/grok-imagine")),
    CanonicalModel("Nano-Banana 2", "replicate", "requests",
                  ("google/nano-banana-2", "nano-banana-2")),
    CanonicalModel("Nano-Banana Pro", "replicate", "requests",
                  ("nano-banana-pro", "nano-banana-2-pro")),
    CanonicalModel("P-Image", "replicate", "requests",
                  ("prunaai/p-image", "p-image")),
]


def match_canonical(provider: str, model: str) -> CanonicalModel | None:
    key = f"{provider or ''}/{model or ''}".lower()
    for canonical in CANONICAL_MODELS:
        for matcher in canonical.matchers:
            if matcher in key:
                # Disambiguate: nano-banana-2 must not eat nano-banana-pro
                if matcher == "nano-banana-2" and "pro" in key:
                    continue
                if matcher == "google/nano-banana-2" and "pro" in key:
                    continue
                return canonical
    return None


# ════════════════════════════════════════════════════════════════════════
# DATA POOLING
# ════════════════════════════════════════════════════════════════════════

@dataclass
class LineItem:
    kind: str        # "ai_model" | "infra_compute" | "infra_network" | "infra_storage"
    label: str
    requests: int = 0
    usage: int = 0   # tokens for LLM, request count for per-call models
    cost_usd: float = 0.0
    detail: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "label": self.label,
            "requests": self.requests,
            "usage": self.usage,
            "cost_usd": round(self.cost_usd, 4),
            "detail": self.detail,
        }


@dataclass
class ReportData:
    period_start: datetime
    period_end: datetime
    team_id: str | None = None
    line_items: list[LineItem] = field(default_factory=list)

    @property
    def period_label(self) -> str:
        return self.period_start.strftime("%Y-%m")

    @property
    def ai_cost(self) -> float:
        return sum(
            li.cost_usd
            for li in self.line_items
            if li.kind in {"ai_model", "ai_invoice_adjustment"}
        )

    @property
    def infra_cost(self) -> float:
        return sum(li.cost_usd for li in self.line_items if li.kind.startswith("infra_"))

    @property
    def total_cost(self) -> float:
        return self.ai_cost + self.infra_cost


def _supabase_get(
    *,
    base_url: str,
    service_key: str,
    table: str,
    params: dict[str, str],
) -> list[dict[str, Any]]:
    headers = {
        "apikey": service_key,
        "Authorization": f"Bearer {service_key}",
        "Accept": "application/json",
    }
    with httpx.Client(timeout=60) as client:
        all_rows: list[dict[str, Any]] = []
        offset = 0
        page_size = 1000
        while True:
            page_params = dict(params, limit=str(page_size), offset=str(offset))
            r = client.get(
                f"{base_url}/rest/v1/{table}",
                headers=headers,
                params=page_params,
            )
            r.raise_for_status()
            rows = r.json() or []
            all_rows.extend(rows)
            if len(rows) < page_size:
                break
            offset += page_size
        return all_rows


def pool_period(
    *,
    base_url: str,
    service_key: str,
    period_start: datetime,
    period_end: datetime,
    team_id: str | None = None,
) -> ReportData:
    iso_start = period_start.isoformat()
    iso_end = period_end.isoformat()

    # Pull metadata too — handlers/base.py:_track_replicate_cost stamps
    # `metadata.resolution` (1K/2K/4K) on every Replicate row so we can
    # split per-model spend by resolution tier in the monthly report.
    params = {
        "select": (
            "provider,model,request_kind,input_tokens,output_tokens,"
            "reasoning_tokens,cached_input_tokens,canonical_cost_usd,"
            "canonical_cost_source,estimated_cost_usd,metadata"
        ),
        "and": f"(created_at.gte.{iso_start},created_at.lt.{iso_end})",
    }
    if team_id:
        params["team_id"] = f"eq.{team_id}"

    token_rows = _supabase_get(
        base_url=base_url,
        service_key=service_key,
        table="morpheuswire_token_usage",
        params=params,
    )

    # Roll up token usage by canonical model. For image-gen models we
    # split out a separate LineItem per resolution tier (1K / 2K / 4K)
    # so the monthly report itemises 1K spend separately from any
    # legacy 4K rows. LLM rows have no resolution metadata so they
    # collapse to a single LineItem per model.
    rollup: dict[str, LineItem] = {}
    for canonical in CANONICAL_MODELS:
        rollup[canonical.label] = LineItem(
            kind="ai_model",
            label=canonical.label,
            detail=f"{canonical.family} · {canonical.unit}",
        )
    rollup_by_res: dict[tuple[str, str], LineItem] = {}
    other_models: dict[tuple[str, str], LineItem] = {}
    token_cost_by_provider: dict[str, float] = defaultdict(float)

    for row in token_rows:
        provider = str(row.get("provider") or "")
        model = str(row.get("model") or "")
        canonical = row.get("canonical_cost_usd")
        cost = float(canonical if canonical is not None else row.get("estimated_cost_usd") or 0)
        token_cost_by_provider[provider.strip().lower()] += cost
        in_tok = int(row.get("input_tokens") or 0)
        out_tok = int(row.get("output_tokens") or 0)
        rea_tok = int(row.get("reasoning_tokens") or 0)
        meta = row.get("metadata") or {}
        resolution = ""
        if isinstance(meta, dict):
            resolution = str(meta.get("resolution") or "").upper().strip()

        canonical = match_canonical(provider, model)
        if canonical:
            # Always update the parent rollup so the per-model totals
            # cards stay accurate.
            slot = rollup[canonical.label]
            slot.requests += 1
            slot.usage += (in_tok + out_tok + rea_tok) if canonical.unit == "tokens" else 1
            slot.cost_usd += cost

            # Add a per-(model, resolution) child line item if this row
            # actually carried a resolution tier.
            if resolution and canonical.family == "replicate":
                child_key = (canonical.label, resolution)
                child = rollup_by_res.setdefault(
                    child_key,
                    LineItem(
                        # Detail rows explain the parent model total; they must
                        # not be counted again in ReportData.ai_cost.
                        kind="ai_model_detail",
                        label=f"{canonical.label} — {resolution}",
                        detail=f"{canonical.family} · {resolution}",
                    ),
                )
                child.requests += 1
                child.usage += 1
                child.cost_usd += cost
        else:
            key = (provider, model)
            slot = other_models.setdefault(
                key,
                LineItem(kind="ai_model", label=f"{provider}/{model}", detail="other"),
            )
            slot.requests += 1
            slot.usage += in_tok + out_tok + rea_tok
            slot.cost_usd += cost

    line_items: list[LineItem] = list(rollup.values())
    # Sort per-resolution children by their parent canonical order, then
    # by tier name (1K first, 4K last).
    canonical_order = {c.label: idx for idx, c in enumerate(CANONICAL_MODELS)}
    sorted_children = sorted(
        rollup_by_res.values(),
        key=lambda li: (canonical_order.get(li.label.split(" — ")[0], 999), li.label),
    )
    line_items.extend(sorted_children)
    line_items.extend(other_models.values())

    # Global reports prefer provider invoices. Team reports retain request
    # truth because a provider-level invoice cannot be defensibly allocated
    # to one team.
    invoice_rows: list[dict[str, Any]] = []
    if not team_id:
        invoice_params = {
            "select": (
                "provider,document_kind,total_usd,external_document_id,"
                "status,imported_at"
            ),
            "period_start": f"lt.{iso_end}",
            "period_end": f"gt.{iso_start}",
            "order": "imported_at.desc",
        }
        try:
            invoice_rows = _supabase_get(
                base_url=base_url,
                service_key=service_key,
                table="morpheuswire_provider_billing_documents",
                params=invoice_params,
            )
        except httpx.HTTPError:
            invoice_rows = []
    invoice_by_provider: dict[str, dict[str, Any]] = {}
    truth_rank = {
        "invoice": 4,
        "manual_invoice": 3,
        "usage_export": 2,
        "invoice_preview": 1,
    }
    for row in invoice_rows:
        provider = str(row.get("provider") or "").strip().lower()
        current = invoice_by_provider.get(provider)
        row_rank = truth_rank.get(str(row.get("document_kind") or ""), 0)
        current_rank = truth_rank.get(str((current or {}).get("document_kind") or ""), 0)
        if provider and (current is None or row_rank > current_rank):
            invoice_by_provider[provider] = row

    # Preserve model attribution while forcing the provider total to the real
    # invoice with a visible reconciliation adjustment.
    for provider in ("xai", "replicate"):
        row = invoice_by_provider.get(provider)
        if row is None:
            continue
        invoice_total = float(row.get("total_usd") or 0)
        attributed_total = token_cost_by_provider.get(provider, 0.0)
        adjustment = invoice_total - attributed_total
        if abs(adjustment) >= 0.000001:
            line_items.append(
                LineItem(
                    kind="ai_invoice_adjustment",
                    label=f"{provider.title()} invoice reconciliation",
                    cost_usd=adjustment,
                    detail=(
                        f"invoice {row.get('external_document_id') or ''}; "
                        f"attributed ${attributed_total:.4f}"
                    ),
                )
            )

    for provider in ("railway", "supabase"):
        row = invoice_by_provider.get(provider)
        if row is None:
            continue
        line_items.append(
            LineItem(
                kind="infra_invoice",
                label=f"{provider.title()} invoice",
                cost_usd=float(row.get("total_usd") or 0),
                detail=f"invoice {row.get('external_document_id') or ''}".strip(),
            )
        )

    # Estimated infra costs remain the fallback when no invoice was imported.
    infra_params = {
        "select": "service_kind,compute_cost_usd,network_cost_usd,storage_cost_usd,total_cost_usd,duration_ms",
        "and": f"(started_at.gte.{iso_start},started_at.lt.{iso_end})",
    }
    if team_id:
        infra_params["team_id"] = f"eq.{team_id}"

    try:
        infra_rows = _supabase_get(
            base_url=base_url,
            service_key=service_key,
            table="morpheuswire_infra_costs",
            params=infra_params,
        )
    except httpx.HTTPError:
        infra_rows = []

    compute = LineItem(kind="infra_compute", label="Railway compute (vCPU·hours)", detail="sidecars + workers")
    network = LineItem(kind="infra_network", label="Railway network egress")
    storage = LineItem(kind="infra_storage", label="Storage (Supabase + Railway disk)")
    for row in infra_rows:
        service = str(row.get("service_kind") or "").strip().lower()
        if "railway" not in invoice_by_provider:
            compute.requests += 1
            compute.usage += int(row.get("duration_ms") or 0)
            compute.cost_usd += float(row.get("compute_cost_usd") or 0)
            network.cost_usd += float(row.get("network_cost_usd") or 0)
            if service != "supabase":
                storage.cost_usd += float(row.get("storage_cost_usd") or 0)
        if "supabase" not in invoice_by_provider and service == "supabase":
            storage.cost_usd += float(row.get("storage_cost_usd") or 0)
    line_items.extend([compute, network, storage])

    return ReportData(
        period_start=period_start,
        period_end=period_end,
        team_id=team_id,
        line_items=line_items,
    )


# ════════════════════════════════════════════════════════════════════════
# PDF RENDERING
# ════════════════════════════════════════════════════════════════════════

def render_pdf(report: ReportData) -> bytes:
    pdf = FPDF(orientation="P", unit="mm", format="Letter")
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    # Header
    pdf.set_font("Helvetica", "B", 18)
    pdf.cell(0, 10, "morpheuswire.io - Expense Report", ln=True)
    pdf.set_font("Helvetica", "", 11)
    pdf.set_text_color(96, 96, 96)
    pdf.cell(0, 6,
             f"Period: {report.period_start.strftime('%B %Y')} "
             f"({report.period_start.date()} to {(report.period_end - timedelta(days=1)).date()})",
             ln=True)
    if report.team_id:
        pdf.cell(0, 6, f"Team: {report.team_id}", ln=True)
    else:
        pdf.cell(0, 6, "Scope: Platform-wide", ln=True)
    pdf.cell(0, 6, f"Generated: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}", ln=True)
    pdf.ln(4)

    # Summary block
    pdf.set_text_color(0, 0, 0)
    pdf.set_font("Helvetica", "B", 14)
    pdf.cell(0, 8, f"Total: ${report.total_cost:,.2f}", ln=True)
    pdf.set_font("Helvetica", "", 11)
    pdf.set_text_color(96, 96, 96)
    pdf.cell(0, 6, f"  AI models:        ${report.ai_cost:,.2f}", ln=True)
    pdf.cell(0, 6, f"  Infrastructure:   ${report.infra_cost:,.2f}", ln=True)
    pdf.ln(6)

    # Line items table
    pdf.set_text_color(0, 0, 0)
    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 7, "Itemized line items", ln=True)
    pdf.ln(1)

    # Header row
    pdf.set_font("Helvetica", "B", 10)
    pdf.set_fill_color(240, 240, 240)
    pdf.cell(70, 7, "Item", border=0, fill=True)
    pdf.cell(40, 7, "Detail", border=0, fill=True)
    pdf.cell(20, 7, "Requests", border=0, align="R", fill=True)
    pdf.cell(35, 7, "Usage", border=0, align="R", fill=True)
    pdf.cell(25, 7, "Cost (USD)", border=0, align="R", fill=True, ln=True)

    pdf.set_font("Helvetica", "", 10)
    for li in report.line_items:
        if li.cost_usd == 0 and li.requests == 0 and li.usage == 0:
            continue
        # Truncate label/detail to fit columns
        label = li.label if len(li.label) <= 40 else li.label[:37] + "..."
        detail = li.detail if len(li.detail) <= 22 else li.detail[:19] + "..."
        # Format usage column based on kind
        if li.kind == "ai_model":
            usage_text = f"{li.usage:,}"
        elif li.kind == "infra_compute":
            hours = (li.usage or 0) / (1000 * 60 * 60)
            usage_text = f"{hours:,.2f} hrs"
        else:
            usage_text = f"{li.usage:,}" if li.usage else "-"

        pdf.cell(70, 6, label, border=0)
        pdf.cell(40, 6, detail, border=0)
        pdf.cell(20, 6, f"{li.requests:,}" if li.requests else "-", border=0, align="R")
        pdf.cell(35, 6, usage_text, border=0, align="R")
        pdf.cell(25, 6, f"${li.cost_usd:,.4f}", border=0, align="R", ln=True)

    # Footer
    pdf.ln(8)
    pdf.set_font("Helvetica", "I", 8)
    pdf.set_text_color(128, 128, 128)
    pdf.cell(0, 4, "Provider invoices are total-cost truth when imported; request rows retain attribution detail.", ln=True)
    pdf.cell(0, 4, "AI costs use canonical invoice/provider/rate-card precedence; infrastructure prefers imported invoices.", ln=True)
    pdf.cell(0, 4, "Source data is retained in Supabase for re-generation if pricing tables are updated.", ln=True)

    out = pdf.output(dest="S")
    if isinstance(out, str):
        return out.encode("latin-1")
    if isinstance(out, bytearray):
        return bytes(out)
    return out


# ════════════════════════════════════════════════════════════════════════
# UPLOAD + UPSERT
# ════════════════════════════════════════════════════════════════════════

def upload_pdf(
    *,
    base_url: str,
    service_key: str,
    period_label: str,
    team_id: str | None,
    pdf_bytes: bytes,
) -> str:
    bucket = "expense-reports"
    object_path = (
        f"{team_id}/{period_label}.pdf" if team_id else f"platform/{period_label}.pdf"
    )
    url = f"{base_url}/storage/v1/object/{bucket}/{object_path}"
    headers = {
        "apikey": service_key,
        "Authorization": f"Bearer {service_key}",
        "Content-Type": "application/pdf",
        # Overwrite if the object already exists (idempotent re-runs).
        "x-upsert": "true",
    }
    with httpx.Client(timeout=120) as client:
        r = client.put(url, headers=headers, content=pdf_bytes)
        if r.status_code >= 400:
            raise RuntimeError(f"Upload failed {r.status_code}: {r.text[:300]}")
    return object_path


def upsert_report_row(
    *,
    base_url: str,
    service_key: str,
    report: ReportData,
    pdf_storage_path: str,
    pdf_size_bytes: int,
    generated_by: str,
) -> None:
    payload = {
        "team_id": report.team_id,
        "period_start": report.period_start.isoformat(),
        "period_end": report.period_end.isoformat(),
        "total_usd": round(report.total_cost, 4),
        "ai_cost_usd": round(report.ai_cost, 4),
        "infra_cost_usd": round(report.infra_cost, 4),
        "line_items": [li.to_dict() for li in report.line_items],
        "pdf_storage_path": pdf_storage_path,
        "pdf_size_bytes": pdf_size_bytes,
        "generated_by": generated_by,
        "metadata": {"generator_version": "v1"},
    }
    # The unique index is on (coalesce(team_id::text,'__platform__'), period_start)
    # so we need a custom on-conflict resolution path. PostgREST handles
    # this when we send Prefer: resolution=merge-duplicates with the
    # `on_conflict` query param naming a unique index. The index column
    # is `period_start` and the partial-key requires us to delete-then-insert
    # for the platform vs team distinction. Easier: delete any existing row
    # for the (team, period) tuple, then insert.
    headers = {
        "apikey": service_key,
        "Authorization": f"Bearer {service_key}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    with httpx.Client(timeout=60) as client:
        # Delete existing row for this (team, period_start)
        delete_params: dict[str, str] = {
            "period_start": f"eq.{payload['period_start']}",
        }
        if report.team_id:
            delete_params["team_id"] = f"eq.{report.team_id}"
        else:
            delete_params["team_id"] = "is.null"
        r = client.delete(
            f"{base_url}/rest/v1/morpheuswire_expense_reports",
            headers=headers,
            params=delete_params,
        )
        # Tolerate 404 / 200 / 204
        if r.status_code >= 400 and r.status_code != 404:
            raise RuntimeError(f"Delete-existing failed {r.status_code}: {r.text[:300]}")

        r = client.post(
            f"{base_url}/rest/v1/morpheuswire_expense_reports",
            headers=headers,
            content=json.dumps(payload),
        )
        if r.status_code >= 400:
            raise RuntimeError(f"Insert failed {r.status_code}: {r.text[:300]}")


# ════════════════════════════════════════════════════════════════════════
# CLI
# ════════════════════════════════════════════════════════════════════════

def previous_calendar_month(reference: datetime | None = None) -> tuple[datetime, datetime]:
    now = (reference or datetime.now(timezone.utc)).replace(
        hour=0, minute=0, second=0, microsecond=0,
    )
    first_of_this_month = now.replace(day=1)
    period_end = first_of_this_month
    period_start = (first_of_this_month - timedelta(days=1)).replace(day=1)
    return period_start, period_end


def parse_period(label: str) -> tuple[datetime, datetime]:
    """Parse 'YYYY-MM' into (period_start, period_end)."""
    year_str, month_str = label.split("-")
    year = int(year_str)
    month = int(month_str)
    period_start = datetime(year, month, 1, tzinfo=timezone.utc)
    if month == 12:
        period_end = datetime(year + 1, 1, 1, tzinfo=timezone.utc)
    else:
        period_end = datetime(year, month + 1, 1, tzinfo=timezone.utc)
    return period_start, period_end


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Generate a monthly itemized expense report PDF.",
    )
    parser.add_argument(
        "--period",
        help="Calendar period in YYYY-MM. Default = previous calendar month.",
    )
    parser.add_argument(
        "--team-id",
        help="Team UUID. Omit for platform-wide rollup.",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        help="Local directory to ALSO save the PDF (debug). Optional.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Build the PDF and print summary; skip Supabase upload + insert.",
    )
    args = parser.parse_args()

    base_url = os.environ.get("MORPHEUSWIRE_SUPABASE_URL", "").rstrip("/")
    service_key = os.environ.get("MORPHEUSWIRE_SUPABASE_SERVICE_ROLE_KEY", "")
    if not base_url or not service_key:
        print("ERROR: MORPHEUSWIRE_SUPABASE_URL and MORPHEUSWIRE_SUPABASE_SERVICE_ROLE_KEY required", file=sys.stderr)
        return 2

    if args.period:
        period_start, period_end = parse_period(args.period)
    else:
        period_start, period_end = previous_calendar_month()

    print(f"[expense-report] period={period_start.date()}..{period_end.date()} team={args.team_id or 'platform'}", flush=True)

    report = pool_period(
        base_url=base_url,
        service_key=service_key,
        period_start=period_start,
        period_end=period_end,
        team_id=args.team_id,
    )
    pdf_bytes = render_pdf(report)
    print(f"[expense-report] {len(report.line_items)} line items, total=${report.total_cost:,.2f} (AI=${report.ai_cost:,.2f}, infra=${report.infra_cost:,.2f}), pdf={len(pdf_bytes)}B", flush=True)

    if args.out_dir:
        args.out_dir.mkdir(parents=True, exist_ok=True)
        out_path = args.out_dir / f"{report.period_label}.pdf"
        out_path.write_bytes(pdf_bytes)
        print(f"[expense-report] wrote {out_path}", flush=True)

    if args.dry_run:
        return 0

    storage_path = upload_pdf(
        base_url=base_url,
        service_key=service_key,
        period_label=report.period_label,
        team_id=args.team_id,
        pdf_bytes=pdf_bytes,
    )
    upsert_report_row(
        base_url=base_url,
        service_key=service_key,
        report=report,
        pdf_storage_path=storage_path,
        pdf_size_bytes=len(pdf_bytes),
        generated_by=os.environ.get("USER") or "scheduled",
    )
    print(f"[expense-report] uploaded to expense-reports/{storage_path} and upserted row", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
