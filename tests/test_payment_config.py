from __future__ import annotations

from core import payments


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


def test_central_access_library_aliases_are_supported(monkeypatch) -> None:
    monkeypatch.delenv("STRIPE_SECRET_KEY", raising=False)
    monkeypatch.delenv("STRIPE_PUBLISHABLE_KEY", raising=False)
    monkeypatch.setenv("STRIPE_SECRET", "sk_test_central")
    monkeypatch.setenv("STRIPE_PUBLISHABLE", "pk_test_central")

    assert payments.stripe_secret_key() == "sk_test_central"
    assert payments.stripe_publishable_key() == "pk_test_central"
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
