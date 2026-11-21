"""
API endpoint integration tests.

Uses FastAPI TestClient with:
 - get_current_user dependency overridden (no real JWT validation)
 - AsyncDAL and Supabase client patched (no real database calls)

Endpoints tested:
 - POST /api/projects
 - GET  /api/projects
 - GET  /api/projects/{id}
 - DELETE /api/projects/{id}
 - PATCH /api/projects/{id}/world/entity/{tag}
 - GET  /api/projects/{id}/references/{tag}
 - GET  /api/pipelines/status/{pipeline_id}
 - Authentication guard (no token → 403)
"""

import pytest
from contextlib import contextmanager
from unittest.mock import MagicMock, AsyncMock, patch

from tests.conftest import PROJECT_ID, USER_ID, TEST_TOKEN


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_async_dal(**method_returns):
    """
    Build a MagicMock DAL where each key in method_returns becomes an
    AsyncMock returning that value.
    """
    mock_dal = MagicMock()
    for method, return_val in method_returns.items():
        setattr(mock_dal, method, AsyncMock(return_value=return_val))
    return mock_dal


@contextmanager
def _dal_patch(**dal_kwargs):
    """Patch greenlight.api.projects.AsyncDAL to return a configured async mock."""
    mock_dal = _make_async_dal(**dal_kwargs)
    with patch("greenlight.api.projects.AsyncDAL") as MockAsyncDAL, \
         patch("greenlight.api.projects.get_user_client", return_value=MagicMock()):
        MockAsyncDAL.return_value = mock_dal
        yield mock_dal


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def app():
    """Import the FastAPI app once per test module."""
    from greenlight.api.main import app as _app
    yield _app


@pytest.fixture
def client(app, user_context):
    """
    TestClient with:
     - get_current_user overridden to return user_context
     - Supabase client calls patched at the module level
    """
    from fastapi.testclient import TestClient
    from greenlight.core.auth import get_current_user

    async def _override_auth():
        return user_context

    app.dependency_overrides[get_current_user] = _override_auth

    mock_sb = MagicMock()
    with patch("greenlight.api.pipelines.get_user_client", return_value=mock_sb), \
         patch("greenlight.api.pipelines.get_admin_client", return_value=mock_sb), \
         patch("greenlight.api.pipelines.DAL", return_value=MagicMock()):
        yield TestClient(app, raise_server_exceptions=True)

    app.dependency_overrides.pop(get_current_user, None)


@pytest.fixture
def sample_project_response():
    return {
        "id": PROJECT_ID,
        "user_id": USER_ID,
        "name": "My Film",
        "visual_style": "live_action",
        "media_type": "standard",
        "template": "feature_film",
        "logline": "",
        "genre": "Drama",
        "created_at": "2026-01-01T00:00:00",
        "last_modified": "2026-01-01T00:00:00",
        "has_pitch": False,
        "has_world_config": False,
        "has_script": False,
        "has_visual_script": False,
        "has_storyboard": False,
    }


# ---------------------------------------------------------------------------
# POST /api/projects
# ---------------------------------------------------------------------------


class TestCreateProject:
    def test_creates_project_returns_200(self, client, sample_project_response):
        with _dal_patch(create_project=sample_project_response):
            response = client.post("/api/projects", json={"name": "My Film"})

        assert response.status_code == 200
        data = response.json()
        assert data["id"] == PROJECT_ID
        assert data["name"] == "My Film"

    def test_create_project_includes_status_flags(self, client, sample_project_response):
        with _dal_patch(create_project=sample_project_response):
            response = client.post("/api/projects", json={"name": "My Film"})

        data = response.json()
        for flag in ("has_pitch", "has_world_config", "has_script",
                     "has_visual_script", "has_storyboard"):
            assert flag in data

    def test_create_project_calls_dal_with_user_id(self, client, sample_project_response):
        with _dal_patch() as mock_dal:
            mock_dal.create_project = AsyncMock(return_value=sample_project_response)
            client.post("/api/projects", json={"name": "Film"})
            mock_dal.create_project.assert_called_once()
            kwargs = mock_dal.create_project.call_args[1]
            assert kwargs["user_id"] == USER_ID

    def test_duplicate_name_returns_409(self, client):
        with _dal_patch() as mock_dal:
            mock_dal.create_project = AsyncMock(
                side_effect=Exception(
                    "duplicate key value violates unique constraint (23505)"
                )
            )
            response = client.post("/api/projects", json={"name": "Duplicate"})

        assert response.status_code == 409


# ---------------------------------------------------------------------------
# GET /api/projects
# ---------------------------------------------------------------------------


class TestListProjects:
    def test_lists_projects_for_authenticated_user(self, client, sample_project_response):
        with _dal_patch(list_projects=[sample_project_response]):
            response = client.get("/api/projects")

        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)
        assert len(data) == 1
        assert data[0]["id"] == PROJECT_ID

    def test_returns_empty_list_when_no_projects(self, client):
        with _dal_patch(list_projects=[]):
            response = client.get("/api/projects")

        assert response.status_code == 200
        assert response.json() == []

    def test_calls_list_projects_with_authenticated_user_id(self, client):
        with _dal_patch() as mock_dal:
            mock_dal.list_projects = AsyncMock(return_value=[])
            client.get("/api/projects")
            mock_dal.list_projects.assert_called_once_with(USER_ID)


# ---------------------------------------------------------------------------
# GET /api/projects/{id}
# ---------------------------------------------------------------------------


class TestGetProject:
    def test_returns_project(self, client, sample_project_response):
        with _dal_patch(get_project=sample_project_response):
            response = client.get(f"/api/projects/{PROJECT_ID}")

        assert response.status_code == 200
        assert response.json()["id"] == PROJECT_ID

    def test_returns_404_for_missing_project(self, client):
        with _dal_patch(get_project=None):
            response = client.get(f"/api/projects/{PROJECT_ID}")

        assert response.status_code == 404

    def test_returns_404_for_wrong_user(self, client):
        """Project belonging to another user returns 404 (ownership check)."""
        other_project = {
            "id": PROJECT_ID,
            "user_id": "other-user-uuid",
            "name": "Not Mine",
            "created_at": "2026-01-01",
            "last_modified": "2026-01-01",
        }
        with _dal_patch(get_project=other_project):
            response = client.get(f"/api/projects/{PROJECT_ID}")

        assert response.status_code == 404


# ---------------------------------------------------------------------------
# DELETE /api/projects/{id}
# ---------------------------------------------------------------------------


class TestDeleteProject:
    def test_delete_returns_success(self, client, sample_project_response):
        with _dal_patch(
            get_project=sample_project_response,
            delete_project=True,
        ):
            response = client.delete(f"/api/projects/{PROJECT_ID}")

        assert response.status_code == 200
        assert response.json()["success"] is True

    def test_delete_calls_dal_delete_project(self, client, sample_project_response):
        with _dal_patch() as mock_dal:
            mock_dal.get_project = AsyncMock(return_value=sample_project_response)
            mock_dal.delete_project = AsyncMock(return_value=True)

            client.delete(f"/api/projects/{PROJECT_ID}")

            mock_dal.delete_project.assert_called_once_with(PROJECT_ID)


# ---------------------------------------------------------------------------
# PATCH /api/projects/{id}/world/entity/{tag}
# ---------------------------------------------------------------------------


class TestUpdateEntity:
    def test_update_entity_returns_success(self, client, sample_project_response):
        with _dal_patch(
            get_project=sample_project_response,
            update_entity=True,
        ):
            response = client.patch(
                f"/api/projects/{PROJECT_ID}/world/entity/CHAR_ALICE",
                json={"appearance": "updated look"},
            )

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert "appearance" in data["updated_fields"]

    def test_update_entity_returns_404_when_tag_not_found(self, client, sample_project_response):
        with _dal_patch(
            get_project=sample_project_response,
            update_entity=False,  # tag not found
        ):
            response = client.patch(
                f"/api/projects/{PROJECT_ID}/world/entity/CHAR_MISSING",
                json={"name": "Ghost"},
            )

        assert response.status_code == 404
        assert "CHAR_MISSING" in response.json()["detail"]

    def test_update_entity_calls_dal_with_correct_args(self, client, sample_project_response):
        with _dal_patch() as mock_dal:
            mock_dal.get_project = AsyncMock(return_value=sample_project_response)
            mock_dal.update_entity = AsyncMock(return_value=True)

            client.patch(
                f"/api/projects/{PROJECT_ID}/world/entity/CHAR_ALICE",
                json={"appearance": "tall"},
            )

            mock_dal.update_entity.assert_called_once_with(
                PROJECT_ID, "CHAR_ALICE", {"appearance": "tall"}
            )


# ---------------------------------------------------------------------------
# GET /api/projects/{id}/references/{tag}
# ---------------------------------------------------------------------------


class TestListReferences:
    def test_returns_images_list(self, client, sample_project_response):
        with _dal_patch(get_project=sample_project_response), \
             patch("greenlight.api.projects.StorageService") as MockStorage:

            mock_storage = MockStorage.return_value
            mock_storage.list_files.return_value = [
                "CHAR_ALICE.png",
                "CHAR_ALICE_north.png",
                "CHAR_BOB.png",  # different entity — should be excluded
            ]

            response = client.get(
                f"/api/projects/{PROJECT_ID}/references/CHAR_ALICE"
            )

        assert response.status_code == 200
        data = response.json()
        assert "images" in data

        names = [img["name"] for img in data["images"]]
        assert "CHAR_ALICE.png" in names
        assert "CHAR_ALICE_north.png" in names
        assert "CHAR_BOB.png" not in names  # filtered out

    def test_returns_empty_when_no_matches(self, client, sample_project_response):
        with _dal_patch(get_project=sample_project_response), \
             patch("greenlight.api.projects.StorageService") as MockStorage:

            mock_storage = MockStorage.return_value
            mock_storage.list_files.return_value = []

            response = client.get(
                f"/api/projects/{PROJECT_ID}/references/CHAR_ALICE"
            )

        assert response.status_code == 200
        assert response.json()["images"] == []

    def test_path_format_is_correct(self, client, sample_project_response):
        """Each image's path should be references/{project_id}/{filename}."""
        with _dal_patch(get_project=sample_project_response), \
             patch("greenlight.api.projects.StorageService") as MockStorage:

            mock_storage = MockStorage.return_value
            mock_storage.list_files.return_value = ["CHAR_ALICE.png"]

            response = client.get(
                f"/api/projects/{PROJECT_ID}/references/CHAR_ALICE"
            )

        images = response.json()["images"]
        assert images[0]["path"] == f"references/{PROJECT_ID}/CHAR_ALICE.png"


# ---------------------------------------------------------------------------
# GET /api/pipelines/status/{pipeline_id}
# ---------------------------------------------------------------------------


class TestPipelineStatus:
    """Pipeline status endpoint uses AsyncDAL directly."""

    def test_returns_idle_for_unknown_pipeline(self, client):
        mock_dal = MagicMock()
        mock_dal.get_pipeline_status = AsyncMock(return_value=None)

        with patch("greenlight.api.pipelines.AsyncDAL", return_value=mock_dal), \
             patch("greenlight.api.pipelines.get_user_client", return_value=MagicMock()):
            response = client.get("/api/pipelines/status/nonexistent-run-id")

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "idle"

    def test_returns_run_data_when_found(self, client):
        run_data = {
            "id": "run-abc",
            "status": "running",
            "progress": 0.5,
            "pipeline_type": "references",
            "stages": [],
            "logs": ["Started"],
        }
        mock_dal = MagicMock()
        mock_dal.get_pipeline_status = AsyncMock(return_value=run_data)

        with patch("greenlight.api.pipelines.AsyncDAL", return_value=mock_dal), \
             patch("greenlight.api.pipelines.get_user_client", return_value=MagicMock()):
            response = client.get("/api/pipelines/status/run-abc")

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "running"
        assert data["progress"] == 0.5


# ---------------------------------------------------------------------------
# Authentication guard — no Bearer token → 403
# ---------------------------------------------------------------------------


class TestAuthRequired:
    """
    Endpoints must reject unauthenticated requests.

    FastAPI's HTTPBearer returns 403 when no Authorization header is present
    (auto_error=True, the default). The actual status code may be 401 or 403
    depending on the server configuration; both are valid auth rejections.
    We assert the response is one of those two codes.
    """

    @pytest.fixture
    def unauth_client(self, app):
        """TestClient without any auth override."""
        from fastapi.testclient import TestClient
        from greenlight.core.auth import get_current_user

        # Make sure no override is in place
        app.dependency_overrides.pop(get_current_user, None)

        mock_sb = MagicMock()
        with patch("greenlight.api.projects.get_user_client", return_value=mock_sb), \
             patch("greenlight.api.projects.get_admin_client", return_value=mock_sb):
            yield TestClient(app, raise_server_exceptions=False)

    def _assert_auth_rejected(self, response):
        assert response.status_code in (401, 403), (
            f"Expected 401 or 403, got {response.status_code}"
        )

    def test_list_projects_requires_auth(self, unauth_client):
        self._assert_auth_rejected(unauth_client.get("/api/projects"))

    def test_create_project_requires_auth(self, unauth_client):
        self._assert_auth_rejected(
            unauth_client.post("/api/projects", json={"name": "Test"})
        )

    def test_get_project_requires_auth(self, unauth_client):
        self._assert_auth_rejected(
            unauth_client.get(f"/api/projects/{PROJECT_ID}")
        )

    def test_delete_project_requires_auth(self, unauth_client):
        self._assert_auth_rejected(
            unauth_client.delete(f"/api/projects/{PROJECT_ID}")
        )

    def test_update_entity_requires_auth(self, unauth_client):
        self._assert_auth_rejected(
            unauth_client.patch(
                f"/api/projects/{PROJECT_ID}/world/entity/CHAR_X",
                json={"name": "Ghost"},
            )
        )

    def test_get_references_requires_auth(self, unauth_client):
        self._assert_auth_rejected(
            unauth_client.get(f"/api/projects/{PROJECT_ID}/references/CHAR_X")
        )

    def test_pipeline_status_requires_auth(self, unauth_client):
        self._assert_auth_rejected(
            unauth_client.get("/api/pipelines/status/some-run-id")
        )
