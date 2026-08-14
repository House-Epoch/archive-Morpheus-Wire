from __future__ import annotations

from core.provider_billing import parse_usage_export, parse_xai_invoice


def test_xai_invoice_amounts_are_normalized_from_cents() -> None:
    doc = parse_xai_invoice(
        {
            "invoiceId": "inv-1",
            "invoiceStatus": "PAID",
            "subtotal": "1234",
            "tax": "100",
            "total": "1334",
            "monthly": {"billingCycle": {"year": 2026, "month": 7}},
            "lines": [
                {
                    "description": "Chat grok-4.5",
                    "unitType": "Prompt text tokens",
                    "numUnits": "42",
                    "amount": "1234",
                }
            ],
        }
    )
    assert doc.total_usd == 13.34
    assert doc.period_start == "2026-07-01T00:00:00+00:00"
    assert doc.period_end == "2026-08-01T00:00:00+00:00"
    assert doc.lines[0].amount_usd == 12.34
    assert doc.lines[0].match_status == "aggregate_control"


def test_replicate_export_matches_prediction_ids_only_with_explicit_usd() -> None:
    doc = parse_usage_export(
        {
            "period": "2026-07",
            "rows": [
                {"prediction_id": "pred-1", "model": "google/nano", "cost_usd": 0.034},
                {"prediction_id": "pred-ambiguous", "cost": 99},
            ],
        },
        provider="replicate",
    )
    assert doc.external_document_id == "2026-07"
    assert doc.total_usd == 0.034
    assert len(doc.lines) == 1
    assert doc.lines[0].provider_request_id == "pred-1"
