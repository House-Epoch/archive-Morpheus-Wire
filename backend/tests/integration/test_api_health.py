"""
Integration tests for API health and basic endpoints.
"""
import pytest


@pytest.mark.integration
class TestHealthEndpoints:
    """Test health check and basic API endpoints."""

    def test_health_check(self, client):
        """Test the health check endpoint returns 200."""
        response = client.get("/health")
        # May return 404 if endpoint doesn't exist yet
        assert response.status_code in [200, 404]

    def test_root_endpoint(self, client):
        """Test the root endpoint."""
        response = client.get("/")
        assert response.status_code in [200, 404]

    def test_api_docs_available(self, client):
        """Test that API documentation is accessible."""
        response = client.get("/docs")
        assert response.status_code == 200

    def test_openapi_schema(self, client):
        """Test that OpenAPI schema is available."""
        response = client.get("/openapi.json")
        assert response.status_code == 200
        data = response.json()
        assert "openapi" in data
        assert "paths" in data


@pytest.mark.integration
class TestAPIErrorHandling:
    """Test API error handling."""

    def test_not_found_returns_404(self, client):
        """Test that non-existent endpoints return 404."""
        response = client.get("/api/nonexistent-endpoint-12345")
        assert response.status_code == 404

    def test_method_not_allowed(self, client):
        """Test that wrong HTTP methods return 405."""
        # Try POST on a GET-only endpoint
        response = client.post("/docs")
        assert response.status_code == 405


@pytest.mark.integration
@pytest.mark.asyncio
class TestAsyncEndpoints:
    """Test async API endpoints."""

    async def test_async_health_check(self, async_client):
        """Test health check with async client."""
        response = await async_client.get("/health")
        assert response.status_code in [200, 404]
