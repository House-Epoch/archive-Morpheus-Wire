"""Pytest configuration for Project Greenlight tests."""

import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

# ---------------------------------------------------------------------------
# Bootstrap: inject mock 'supabase' BEFORE any greenlight imports.
#
# The project root contains a supabase/ directory (Supabase CLI config) that
# Python treats as a namespace package, shadowing the real supabase SDK.
# We replace it in sys.modules with a MagicMock so every
#   from supabase import create_client, Client
# receives a usable mock instead of a broken namespace package.
# ---------------------------------------------------------------------------

_mock_supabase = MagicMock()
_mock_supabase.create_client = MagicMock(return_value=MagicMock())
_mock_supabase.Client = MagicMock
sys.modules.setdefault("supabase", _mock_supabase)

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

# ---------------------------------------------------------------------------
# Shared constants
# ---------------------------------------------------------------------------

PROJECT_ID = "11111111-1111-1111-1111-111111111111"
USER_ID = "22222222-2222-2222-2222-222222222222"
TEST_TOKEN = "test-access-token"


# ---------------------------------------------------------------------------
# Existing fixtures (unchanged)
# ---------------------------------------------------------------------------


@pytest.fixture
def test_project_path():
    """Return path to test project directory."""
    return project_root / "test_project"


@pytest.fixture
def projects_path():
    """Return path to projects directory."""
    return project_root / "projects"


# ---------------------------------------------------------------------------
# Shared auth / user fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def user_context():
    """Authenticated user context for unit tests."""
    from greenlight.core.auth import UserContext

    return UserContext(
        user_id=USER_ID,
        access_token=TEST_TOKEN,
        email="test@example.com",
    )


@pytest.fixture
def sample_project():
    """Minimal project row as returned by the DAL."""
    return {
        "id": PROJECT_ID,
        "user_id": USER_ID,
        "name": "Test Project",
        "visual_style": "live_action",
        "media_type": "standard",
        "template": "feature_film",
        "logline": "",
        "genre": "Drama",
        "created_at": "2026-01-01T00:00:00",
        "last_modified": "2026-01-01T00:00:00",
    }


# ---------------------------------------------------------------------------
# Supabase mock helpers (used in multiple test modules)
# ---------------------------------------------------------------------------


def make_query_chain(return_data=None):
    """
    Return (chain, result) where chain is a fully-chainable Supabase
    query mock and result.data equals return_data.
    """
    chain = MagicMock()
    result = MagicMock()
    result.data = return_data if return_data is not None else []

    for method in (
        "select", "eq", "neq", "in_", "not_", "order",
        "limit", "insert", "upsert", "update", "delete",
    ):
        getattr(chain, method).return_value = chain
    chain.execute.return_value = result
    return chain, result


def make_supabase_client(table_data=None):
    """
    Build a mock Supabase client.

    table_data: ``{"table_name": [row, ...], ...}``
    Each call to ``client.table(name)`` returns a fresh chainable mock
    whose ``.execute()`` yields the rows registered for that table name.
    """
    table_data = table_data or {}
    client = MagicMock()

    def _table(name):
        data = table_data.get(name, [])
        chain, _ = make_query_chain(data)
        return chain

    client.table.side_effect = _table
    return client


@pytest.fixture
def mock_supabase_client(sample_project):
    """Mock Supabase client pre-loaded with one project row."""
    return make_supabase_client({"projects": [sample_project]})
