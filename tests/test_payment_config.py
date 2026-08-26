from __future__ import annotations

from core import payments
from core.payments.gateway import CheckoutRequest
from core.payments.stripe_gateway import checkout_session_params


def test_canonical_live_stripe_keys_enable_payments(monkeypatch) -> None:
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_live_example")
    monkeypatch.setenv("STRIPE_PUBLISHABLE_KEY", "pk_live_example")

    assert payments.stripe_secret_key() == "sk_live_example"
    assert payments.stripe_publishable_key() == "pk_live_example"
    assert payments.payments_enabled() is True


def test_legacy_test_sandbox_keys_remain_supported(monkeypatch) -> None:
    monkeypatch.delenv("STRIPE_SECRET_KEY", raising=False)
    monkeypatch.delenv("STRIPE_PUBLISHABLE_KEY", raising=False)
    monkeypatch.setenv("STRIPE_TEST_SANDBOX_SECRET", "sk_test_example")
    monkeypatch.setenv("STRIPE_TEST_SANDBOX_PUBLISHABLE", "pk_test_example")

    assert payments.stripe_secret_key() == "sk_test_example"
    assert payments.stripe_publishable_key() == "pk_test_example"
    assert payments.payments_enabled() is True


def test_stripe_key_mode_mismatch_disables_payments(monkeypatch) -> None:
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_live_example")
    monkeypatch.setenv("STRIPE_PUBLISHABLE_KEY", "pk_test_example")

    assert payments.payments_enabled() is False


def test_canonical_keys_take_precedence_over_legacy_aliases(monkeypatch) -> None:
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_live_canonical")
    monkeypatch.setenv("STRIPE_PUBLISHABLE_KEY", "pk_live_canonical")
    monkeypatch.setenv("STRIPE_TEST_SANDBOX_SECRET", "sk_test_legacy")
    monkeypatch.setenv("STRIPE_TEST_SANDBOX_PUBLISHABLE", "pk_test_legacy")

    assert payments.stripe_secret_key() == "sk_live_canonical"
    assert payments.stripe_publishable_key() == "pk_live_canonical"
    assert payments.payments_enabled() is True


def test_public_app_url_normalizes_bare_host(monkeypatch) -> None:
    monkeypatch.delenv("MORPHEUSWIRE_PUBLIC_APP_URL", raising=False)
    monkeypatch.delenv("PUBLIC_APP_URL", raising=False)
    monkeypatch.setenv("RAILWAY_PUBLIC_DOMAIN", "app.morpheuswire.io")

    assert payments.public_app_url() == "https://app.morpheuswire.io"


def test_hosted_checkout_is_used_when_public_origin_exists(monkeypatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_PUBLIC_APP_URL", "https://app.morpheuswire.io")
    request = CheckoutRequest(
        order_id="ord-1",
        order_type="pack",
        description="Flame credit pack",
        amount_usd=9.99,
        metadata={"target_id": "flame"},
    )
    params = checkout_session_params(
        request,
        {
            "currency": "usd",
            "product_data": {"name": "Flame credit pack"},
            "unit_amount": 999,
        },
    )

    assert "ui_mode" not in params
    assert params["success_url"] == (
        "https://app.morpheuswire.io/?billing=success"
        "&order_id=ord-1&session_id={CHECKOUT_SESSION_ID}"
    )
    assert params["cancel_url"] == "https://app.morpheuswire.io/?billing=cancelled"
    assert params["client_reference_id"] == "ord-1"


def test_embedded_checkout_remains_for_local_dev_without_public_origin(monkeypatch) -> None:
    monkeypatch.delenv("MORPHEUSWIRE_PUBLIC_APP_URL", raising=False)
    monkeypatch.delenv("PUBLIC_APP_URL", raising=False)
    monkeypatch.delenv("RAILWAY_PUBLIC_DOMAIN", raising=False)
    request = CheckoutRequest(
        order_id="ord-2",
        order_type="pack",
        description="Flame credit pack",
        amount_usd=9.99,
        metadata={"target_id": "flame"},
    )
    params = checkout_session_params(
        request,
        {
            "currency": "usd",
            "product_data": {"name": "Flame credit pack"},
            "unit_amount": 999,
        },
    )

    assert params["ui_mode"] == "embedded"
    assert params["redirect_on_completion"] == "never"
    assert "success_url" not in params
