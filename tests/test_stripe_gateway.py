from __future__ import annotations

from scripts import reconcile_provider_billing as reconciliation


def test_settlement_truth_uses_actual_balance_transaction_for_one_time_payment() -> None:
    session = {
        "mode": "payment",
        "payment_intent": {
            "latest_charge": {
                "balance_transaction": {
                    "id": "txn_actual",
                    "fee": 102,
                    "net": 2397,
                }
            }
        },
    }

    result = reconciliation._stripe_settlement(session)
    assert result is not None
    result.pop("fee_reconciled_at")
    assert result == {
        "provider_fee_usd": 1.02,
        "net_revenue_usd": 23.97,
        "provider_balance_transaction_id": "txn_actual",
        "provider_invoice_id": None,
    }


def test_settlement_truth_uses_subscription_invoice_payment() -> None:
    session = {
        "mode": "subscription",
        "subscription": {
            "latest_invoice": {
                "id": "in_actual",
                "payment_intent": {
                    "latest_charge": {
                        "balance_transaction": {
                            "id": "txn_subscription",
                            "fee": 201,
                            "net": 5699,
                        }
                    }
                },
            }
        },
    }

    result = reconciliation._stripe_settlement(session)
    assert result is not None
    assert result["provider_fee_usd"] == 2.01
    assert result["net_revenue_usd"] == 56.99
    assert result["provider_invoice_id"] == "in_actual"


def test_subscription_reconciliation_traverses_with_valid_expansion_depth(
    monkeypatch,
) -> None:
    calls: list[tuple[str, tuple[str, ...]]] = []

    def fake_get(key: str, path: str, *, expansions: tuple[str, ...] = ()):
        calls.append((path, expansions))
        if path.startswith("checkout/sessions/"):
            return {
                "mode": "subscription",
                "subscription": {
                    "latest_invoice": {
                        "id": "in_actual",
                        "payment_intent": "pi_actual",
                    }
                },
            }
        if path == "payment_intents/pi_actual":
            return {
                "latest_charge": {
                    "balance_transaction": {
                        "id": "txn_actual",
                        "fee": 201,
                        "net": 5699,
                    }
                }
            }
        raise AssertionError(path)

    monkeypatch.setattr(reconciliation, "_stripe_get", fake_get)
    result = reconciliation._stripe_session_settlement("secret", "cs_actual")

    assert result is not None
    assert result["provider_fee_usd"] == 2.01
    assert result["provider_invoice_id"] == "in_actual"
    assert all(len(expansion.split(".")) <= 4 for _, expansions in calls for expansion in expansions)
