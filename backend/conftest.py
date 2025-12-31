"""
Pytest configuration and fixtures for Morpheus Backend testing.
"""
import asyncio
import os
from typing import AsyncGenerator, Generator
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient

# Set testing environment before importing app
os.environ["TESTING"] = "1"
os.environ["MORPHEUS_DEBUG"] = "1"


@pytest.fixture(scope="session")
def event_loop() -> Generator[asyncio.AbstractEventLoop, None, None]:
    """Create an event loop for the test session."""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


@pytest.fixture
def app():
    """Create a FastAPI test application."""
    from main import app as fastapi_app
    return fastapi_app


@pytest.fixture
def client(app) -> Generator[TestClient, None, None]:
    """Create a synchronous test client."""
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
async def async_client(app) -> AsyncGenerator[AsyncClient, None]:
    """Create an async test client for testing async endpoints."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest.fixture
def mock_supabase():
    """Mock Supabase client for unit tests."""
    mock = MagicMock()
    mock.table.return_value.select.return_value.execute.return_value = MagicMock(data=[])
    mock.table.return_value.insert.return_value.execute.return_value = MagicMock(data=[{}])
    mock.table.return_value.update.return_value.eq.return_value.execute.return_value = MagicMock(data=[{}])
    mock.table.return_value.delete.return_value.eq.return_value.execute.return_value = MagicMock(data=[])
    return mock


@pytest.fixture
def mock_llm_client():
    """Mock LLM client for unit tests."""
    mock = AsyncMock()
    mock.generate.return_value = "Mocked LLM response"
    return mock


@pytest.fixture
def mock_anthropic():
    """Mock Anthropic client for unit tests."""
    mock = AsyncMock()
    mock.messages.create.return_value = MagicMock(
        content=[MagicMock(text="Mocked Anthropic response")]
    )
    return mock


@pytest.fixture
def sample_story():
    """Sample story data for testing."""
    return {
        "id": "test-story-id",
        "title": "Test Story",
        "genre": "Fantasy",
        "premise": "A test premise for the story",
        "user_id": "test-user-id",
        "created_at": "2024-01-01T00:00:00Z",
        "updated_at": "2024-01-01T00:00:00Z",
    }


@pytest.fixture
def sample_scene():
    """Sample scene data for testing."""
    return {
        "id": "test-scene-id",
        "story_id": "test-story-id",
        "act_id": "test-act-id",
        "title": "Test Scene",
        "content": "This is test scene content.",
        "scene_number": 1,
        "created_at": "2024-01-01T00:00:00Z",
    }


@pytest.fixture
def sample_entity():
    """Sample entity profile data for testing."""
    return {
        "id": "test-entity-id",
        "story_id": "test-story-id",
        "name": "Test Character",
        "entity_type": "character",
        "description": "A test character for unit tests",
        "traits": ["brave", "smart"],
        "created_at": "2024-01-01T00:00:00Z",
    }


@pytest.fixture
def auth_headers():
    """Mock authentication headers."""
    return {
        "Authorization": "Bearer test-token-12345",
        "Content-Type": "application/json",
    }


@pytest.fixture(autouse=True)
def reset_singletons():
    """Reset any singleton instances between tests."""
    yield
    # Add cleanup for any singletons if needed


@pytest.fixture
def capture_logs(caplog):
    """Capture and return logs for assertions."""
    import logging
    caplog.set_level(logging.DEBUG)
    return caplog


# Test markers
def pytest_configure(config):
    """Configure custom pytest markers."""
    config.addinivalue_line("markers", "slow: marks tests as slow")
    config.addinivalue_line("markers", "integration: marks tests as integration tests")
    config.addinivalue_line("markers", "e2e: marks tests as end-to-end tests")
    config.addinivalue_line("markers", "unit: marks tests as unit tests")
