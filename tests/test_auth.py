"""
Auth unit tests.

Covers:
- get_current_user dependency (valid token, invalid token, Supabase error)
- _require_project helper (correct owner, wrong owner, not found)
"""

import pytest
from unittest.mock import MagicMock, patch, AsyncMock
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from tests.conftest import PROJECT_ID, USER_ID, TEST_TOKEN


# ---------------------------------------------------------------------------
# get_current_user
# ---------------------------------------------------------------------------


class TestGetCurrentUser:
    """Tests for the get_current_user FastAPI dependency."""

    def _make_credentials(self, token=TEST_TOKEN):
        return HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)

    def _mock_supabase_user(self, user_id=USER_ID, email="test@example.com"):
        mock_user = MagicMock()
        mock_user.id = user_id
        mock_user.email = email
        mock_response = MagicMock()
        mock_response.user = mock_user
        return mock_response

    @pytest.mark.asyncio
    async def test_valid_token_returns_user_context(self):
        from greenlight.core.auth import get_current_user

        creds = self._make_credentials()
        mock_response = self._mock_supabase_user()

        with patch("greenlight.core.auth.get_admin_client") as mock_admin:
            mock_client = MagicMock()
            mock_client.auth.get_user.return_value = mock_response
            mock_admin.return_value = mock_client

            result = await get_current_user(creds)

        assert result.user_id == USER_ID
        assert result.email == "test@example.com"
        assert result.access_token == TEST_TOKEN

    @pytest.mark.asyncio
    async def test_valid_token_passes_token_to_supabase(self):
        from greenlight.core.auth import get_current_user

        creds = self._make_credentials(token="my-jwt-token")
        mock_response = self._mock_supabase_user()

        with patch("greenlight.core.auth.get_admin_client") as mock_admin:
            mock_client = MagicMock()
            mock_client.auth.get_user.return_value = mock_response
            mock_admin.return_value = mock_client

            await get_current_user(creds)

            mock_client.auth.get_user.assert_called_once_with("my-jwt-token")

    @pytest.mark.asyncio
    async def test_none_user_response_raises_401(self):
        from greenlight.core.auth import get_current_user

        creds = self._make_credentials()

        with patch("greenlight.core.auth.get_admin_client") as mock_admin:
            mock_client = MagicMock()
            mock_client.auth.get_user.return_value = None
            mock_admin.return_value = mock_client

            with pytest.raises(HTTPException) as exc_info:
                await get_current_user(creds)

        assert exc_info.value.status_code == 401

    @pytest.mark.asyncio
    async def test_response_with_no_user_raises_401(self):
        from greenlight.core.auth import get_current_user

        creds = self._make_credentials()
        mock_response = MagicMock()
        mock_response.user = None

        with patch("greenlight.core.auth.get_admin_client") as mock_admin:
            mock_client = MagicMock()
            mock_client.auth.get_user.return_value = mock_response
            mock_admin.return_value = mock_client

            with pytest.raises(HTTPException) as exc_info:
                await get_current_user(creds)

        assert exc_info.value.status_code == 401

    @pytest.mark.asyncio
    async def test_supabase_exception_raises_401(self):
        from greenlight.core.auth import get_current_user

        creds = self._make_credentials()

        with patch("greenlight.core.auth.get_admin_client") as mock_admin:
            mock_client = MagicMock()
            mock_client.auth.get_user.side_effect = Exception("JWT expired")
            mock_admin.return_value = mock_client

            with pytest.raises(HTTPException) as exc_info:
                await get_current_user(creds)

        assert exc_info.value.status_code == 401
        assert "Authentication failed" in exc_info.value.detail

    @pytest.mark.asyncio
    async def test_email_defaults_to_empty_string_when_none(self):
        from greenlight.core.auth import get_current_user

        creds = self._make_credentials()
        mock_user = MagicMock()
        mock_user.id = USER_ID
        mock_user.email = None  # edge case: user has no email
        mock_response = MagicMock()
        mock_response.user = mock_user

        with patch("greenlight.core.auth.get_admin_client") as mock_admin:
            mock_client = MagicMock()
            mock_client.auth.get_user.return_value = mock_response
            mock_admin.return_value = mock_client

            result = await get_current_user(creds)

        assert result.email == ""


# ---------------------------------------------------------------------------
# _require_project
# ---------------------------------------------------------------------------


class TestRequireProject:
    """Tests for the _require_project helper in projects.py."""

    def _make_mock_dal(self, project=None):
        from unittest.mock import AsyncMock
        mock_dal = MagicMock()
        mock_dal.get_project = AsyncMock(return_value=project)
        return mock_dal

    @pytest.mark.asyncio
    async def test_returns_project_for_correct_owner(self, sample_project):
        from greenlight.api.projects import _require_project

        mock_dal = self._make_mock_dal(project=sample_project)

        result = await _require_project(mock_dal, PROJECT_ID, USER_ID)

        assert result["id"] == PROJECT_ID
        assert result["user_id"] == USER_ID

    @pytest.mark.asyncio
    async def test_raises_404_when_project_not_found(self):
        from greenlight.api.projects import _require_project

        mock_dal = self._make_mock_dal(project=None)

        with pytest.raises(HTTPException) as exc_info:
            await _require_project(mock_dal, "missing-id", USER_ID)

        assert exc_info.value.status_code == 404
        assert "Project not found" in exc_info.value.detail

    @pytest.mark.asyncio
    async def test_raises_404_for_wrong_user(self, sample_project):
        """Ownership check returns 404 (not 403) for a different user."""
        from greenlight.api.projects import _require_project

        # Project exists but belongs to a different user
        project_owned_by_other = {**sample_project, "user_id": "other-user-id"}
        mock_dal = self._make_mock_dal(project=project_owned_by_other)

        with pytest.raises(HTTPException) as exc_info:
            await _require_project(mock_dal, PROJECT_ID, USER_ID)

        # Must be 404, NOT 403 — avoids leaking existence of the project
        assert exc_info.value.status_code == 404

    @pytest.mark.asyncio
    async def test_calls_dal_get_project_with_correct_id(self, sample_project):
        from greenlight.api.projects import _require_project

        mock_dal = self._make_mock_dal(project=sample_project)

        await _require_project(mock_dal, PROJECT_ID, USER_ID)

        mock_dal.get_project.assert_called_once_with(PROJECT_ID)
