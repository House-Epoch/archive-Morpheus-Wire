"""The test session must never see production credentials.

On 2026-09-03 a bulk edit deleted ``tests/conftest.py``; the suite then ran with
``.env.local`` loaded and wrote rows to production Supabase. These checks make
that failure mode loud: they fail the moment credentials are visible to a test
or the conftest guard is missing, instead of letting the run proceed.
"""
from __future__ import annotations

import os
from pathlib import Path

import httpx
import pytest

_CREDENTIALS = (
    "SUPABASE_URL",
    "SUPABASE_SERVICE_ROLE_KEY",
    "SUPABASE_ANON_KEY",
    "REPLICATE_API_TOKEN",
    "XAI_API_KEY",
    "STRIPE_SECRET_KEY",
    "STRIPE_WEBHOOK_SECRET",
)


def test_conftest_exists_and_strips_credentials() -> None:
    conftest = Path(__file__).with_name("conftest.py")
    assert conftest.is_file(), "tests/conftest.py is missing; pytest would run against production"
    text = conftest.read_text(encoding="utf-8")
    assert "MORPHEUSWIRE_DOTENV_LOADED" in text
    assert "SUPABASE_SERVICE_ROLE_KEY" in text


def test_no_production_credentials_in_test_environment() -> None:
    if os.getenv("MORPHEUSWIRE_ALLOW_NETWORK_TESTS") == "1":
        pytest.skip("opted-in live run")
    leaked = [name for name in _CREDENTIALS if os.getenv(name)]
    assert leaked == [], f"credentials visible to tests: {leaked}"


def test_outbound_http_is_refused() -> None:
    if os.getenv("MORPHEUSWIRE_ALLOW_NETWORK_TESTS") == "1":
        pytest.skip("opted-in live run")
    with pytest.raises(Exception):
        httpx.get("https://example.invalid.supabase.co/rest/v1/", timeout=2.0)
