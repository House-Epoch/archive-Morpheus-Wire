import sys
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parents[1]

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


@pytest.fixture(autouse=True)
def isolate_tests_from_local_dotenv(monkeypatch):
    """Unit tests must not load a developer's real .env.local.

    The local parity stack can point at production Supabase credentials, but
    tests should remain hermetic unless a test explicitly opts into external
    services. Setting MORPHEUSWIRE_DOTENV_LOADED makes server.py/web_gateway.py
    skip their override=True dotenv load on import.
    """
    if str(__import__("os").environ.get("MORPHEUSWIRE_TEST_ALLOW_DOTENV") or "").lower() in {
        "1",
        "true",
        "yes",
        "on",
    }:
        return
    monkeypatch.setenv("MORPHEUSWIRE_DOTENV_LOADED", "1")
    for name in (
        "SUPABASE_URL",
        "VITE_SUPABASE_URL",
        "SUPABASE_ANON_KEY",
        "VITE_SUPABASE_ANON_KEY",
        "SUPABASE_SERVICE_ROLE_KEY",
        "REPLICATE_API_TOKEN",
        "XAI_API_KEY",
        "GROK_API_KEY",
    ):
        monkeypatch.delenv(name, raising=False)
