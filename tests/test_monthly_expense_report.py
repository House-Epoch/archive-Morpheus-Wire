from __future__ import annotations

from datetime import datetime, timezone

from scripts.generate_monthly_expense_report import LineItem, ReportData


def test_report_totals_do_not_double_count_model_detail_rows() -> None:
    report = ReportData(
        period_start=datetime(2026, 7, 1, tzinfo=timezone.utc),
        period_end=datetime(2026, 8, 1, tzinfo=timezone.utc),
        line_items=[
            LineItem(kind="ai_model", label="Nano Banana", cost_usd=10),
            LineItem(kind="ai_model_detail", label="Nano Banana - 1K", cost_usd=10),
            LineItem(kind="ai_invoice_adjustment", label="Replicate invoice", cost_usd=1.25),
            LineItem(kind="infra_invoice", label="Railway invoice", cost_usd=20),
        ],
    )

    assert report.ai_cost == 11.25
    assert report.infra_cost == 20
    assert report.total_cost == 31.25
