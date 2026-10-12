"""The test session must not inherit provider credentials or use the network."""
from __future__ import annotations

import os
from pathlib import Path

import httpx
import pytest

_PROVIDER_CREDENTIALS = (
    "REPLICATE_API_TOKEN",
    "XAI_API_KEY",
    "OPENAI_API_KEY",
    "GEMINI_API_KEY",
    "ANTHROPIC_API_KEY",
)


def test_conftest_exists_and_strips_provider_credentials() -> None:
    conftest = Path(__file__).with_name("conftest.py")
    assert conftest.is_file(), "tests/conftest.py is missing; provider credentials could reach tests"
    text = conftest.read_text(encoding="utf-8")
    assert "MORPHEUSWIRE_ALLOW_NETWORK_TESTS" in text
    assert "REPLICATE_API_TOKEN" in text


def test_no_provider_credentials_in_test_environment() -> None:
    if os.getenv("MORPHEUSWIRE_ALLOW_NETWORK_TESTS") == "1":
        pytest.skip("opted-in live run")
    leaked = [name for name in _PROVIDER_CREDENTIALS if os.getenv(name)]
    assert leaked == [], f"credentials visible to tests: {leaked}"


def test_outbound_http_is_refused() -> None:
    if os.getenv("MORPHEUSWIRE_ALLOW_NETWORK_TESTS") == "1":
        pytest.skip("opted-in live run")
    with pytest.raises(Exception):
        httpx.get("https://external.invalid/", timeout=2.0)
