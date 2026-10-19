"""
DAL unit tests.

All Supabase I/O and StorageService calls are mocked so no real network
connections are made.
"""

import pytest
from unittest.mock import MagicMock, patch, call

from tests.conftest import (
    make_supabase_client,
    make_query_chain,
    PROJECT_ID,
    USER_ID,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_dal(table_data=None, storage_files=None):
    """
    Create a DAL instance with fully mocked Supabase client and storage.

    table_data  – dict of table_name → list[row] for query results
    storage_files – list of filenames returned by StorageService.list_files
    """
    from greenlight.core.dal import DAL

    mock_client = make_supabase_client(table_data or {})

    with patch("greenlight.core.dal.StorageService") as MockStorage:
        dal = DAL(mock_client)

    # Replace both storage attributes with fresh, controllable mocks
    dal.storage = MagicMock()
    dal._admin_storage = MagicMock()
    dal.storage.list_files.return_value = storage_files or []
    dal._admin_storage.list_files.return_value = storage_files or []
    dal._admin_storage.get_signed_url.return_value = "https://example.com/signed"

    return dal


# ---------------------------------------------------------------------------
# list_projects
# ---------------------------------------------------------------------------


class TestListProjects:
    def test_returns_empty_list_when_no_projects(self):
        dal = _make_dal({"projects": []})
        result = dal.list_projects(USER_ID)
        assert result == []

    def test_returns_project_with_all_status_flags(self, sample_project):
        table_data = {
            "projects": [sample_project],
            "pitches": [{"project_id": PROJECT_ID}],
            "world_configs": [{"project_id": PROJECT_ID}],
            "visual_scripts": [],
            "storyboard_prompts": [],
        }
        dal = _make_dal(table_data)
        projects = dal.list_projects(USER_ID)

        assert len(projects) == 1
        p = projects[0]
        assert p["has_pitch"] is True
        assert p["has_world_config"] is True
        assert p["has_script"] is True        # mirrors has_world_config
        assert p["has_visual_script"] is False
        assert p["has_storyboard"] is False

    def test_status_flags_false_when_tables_empty(self, sample_project):
        table_data = {
            "projects": [sample_project],
            "pitches": [],
            "world_configs": [],
            "visual_scripts": [],
            "storyboard_prompts": [],
        }
        dal = _make_dal(table_data)
        projects = dal.list_projects(USER_ID)

        p = projects[0]
        assert p["has_pitch"] is False
        assert p["has_world_config"] is False
        assert p["has_visual_script"] is False
        assert p["has_storyboard"] is False

    def test_multiple_projects_get_correct_flags(self):
        other_id = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
        projects = [
            {"id": PROJECT_ID, "user_id": USER_ID, "name": "P1",
             "created_at": "2026-01-01", "last_modified": "2026-01-01"},
            {"id": other_id, "user_id": USER_ID, "name": "P2",
             "created_at": "2026-01-02", "last_modified": "2026-01-02"},
        ]
        table_data = {
            "projects": projects,
            "pitches": [{"project_id": PROJECT_ID}],   # Only P1 has a pitch
            "world_configs": [],
            "visual_scripts": [],
            "storyboard_prompts": [],
        }
        dal = _make_dal(table_data)
        result = dal.list_projects(USER_ID)

        p1 = next(p for p in result if p["id"] == PROJECT_ID)
        p2 = next(p for p in result if p["id"] == other_id)

        assert p1["has_pitch"] is True
        assert p2["has_pitch"] is False


# ---------------------------------------------------------------------------
# get_project
# ---------------------------------------------------------------------------


class TestGetProject:
    def test_returns_project_dict(self, sample_project):
        dal = _make_dal({"projects": [sample_project]})
        result = dal.get_project(PROJECT_ID)

        assert result is not None
        assert result["id"] == PROJECT_ID
        assert result["name"] == "Test Project"

    def test_returns_none_when_not_found(self):
        dal = _make_dal({"projects": []})
        result = dal.get_project("nonexistent-id")
        assert result is None


# ---------------------------------------------------------------------------
# get_project_status
# ---------------------------------------------------------------------------


class TestGetProjectStatus:
    def _status_dal(self, pitches=False, world=False, visual=False, prompts=False):
        table_data = {
            "pitches": [{"id": "x"}] if pitches else [],
            "world_configs": [{"id": "x"}] if world else [],
            "visual_scripts": [{"id": "x"}] if visual else [],
            "storyboard_prompts": [{"id": "x"}] if prompts else [],
        }
        dal = _make_dal(table_data)
        return dal

    def test_all_false_when_tables_empty(self):
        dal = self._status_dal()
        status = dal.get_project_status(PROJECT_ID)

        assert status == {
            "has_pitch": False,
            "has_world_config": False,
            "has_script": False,
            "has_visual_script": False,
            "has_storyboard": False,
        }

    def test_has_pitch_when_row_exists(self):
        dal = self._status_dal(pitches=True)
        status = dal.get_project_status(PROJECT_ID)
        assert status["has_pitch"] is True

    def test_has_world_config_and_script_together(self):
        dal = self._status_dal(world=True)
        status = dal.get_project_status(PROJECT_ID)
        assert status["has_world_config"] is True
        assert status["has_script"] is True  # mirrors has_world_config

    def test_has_storyboard_requires_prompts_and_storage_files(self):
        dal = self._status_dal(prompts=True)
        dal.storage.list_files.return_value = ["frame_001.png"]
        status = dal.get_project_status(PROJECT_ID)
        assert status["has_storyboard"] is True

    def test_has_storyboard_false_when_no_storage_files(self):
        dal = self._status_dal(prompts=True)
        dal.storage.list_files.return_value = []
        status = dal.get_project_status(PROJECT_ID)
        assert status["has_storyboard"] is False


# ---------------------------------------------------------------------------
# create_project
# ---------------------------------------------------------------------------


class TestCreateProject:
    def test_creates_project_row_and_returns_dict(self):
        inserted_row = {
            "id": PROJECT_ID,
            "user_id": USER_ID,
            "name": "New Project",
            "visual_style": "live_action",
            "media_type": "standard",
            "template": "feature_film",
            "logline": "",
            "genre": "Drama",
            "created_at": "2026-01-01T00:00:00",
            "last_modified": "2026-01-01T00:00:00",
        }

        # insert() returns inserted_row; status tables are empty
        from greenlight.core.dal import DAL
        from unittest.mock import MagicMock

        mock_client = MagicMock()

        # Track table calls and return appropriate data
        insert_chain, insert_result = make_query_chain([inserted_row])
        insert_result.data = [inserted_row]

        status_chain, status_result = make_query_chain([])

        def _table(name):
            if name == "projects":
                return insert_chain
            chain, _ = make_query_chain([])
            return chain

        mock_client.table.side_effect = _table

        with patch("greenlight.core.dal.StorageService"):
            dal = DAL(mock_client)
        dal.storage = MagicMock()
        dal._admin_storage = MagicMock()
        dal._admin_storage.list_files.return_value = []

        project = dal.create_project(user_id=USER_ID, name="New Project")

        assert project["id"] == PROJECT_ID
        assert project["name"] == "New Project"
        # Status keys are present
        for key in ("has_pitch", "has_world_config", "has_script",
                    "has_visual_script", "has_storyboard"):
            assert key in project

    def test_create_project_saves_pitch_when_provided(self):
        inserted_row = {
            "id": PROJECT_ID,
            "user_id": USER_ID,
            "name": "Film",
            "created_at": "2026-01-01",
            "last_modified": "2026-01-01",
        }

        from greenlight.core.dal import DAL

        mock_client = MagicMock()

        def _table(name):
            chain, result = make_query_chain([inserted_row] if name == "projects" else [])
            result.data = [inserted_row] if name == "projects" else []
            return chain

        mock_client.table.side_effect = _table

        with patch("greenlight.core.dal.StorageService"):
            dal = DAL(mock_client)
        dal.storage = MagicMock()
        dal._admin_storage = MagicMock()
        dal._admin_storage.list_files.return_value = []

        # Spy on save_pitch
        dal.save_pitch = MagicMock(return_value=True)
        dal.get_project_status = MagicMock(return_value={
            "has_pitch": True, "has_world_config": False,
            "has_script": False, "has_visual_script": False,
            "has_storyboard": False,
        })

        dal.create_project(user_id=USER_ID, name="Film", pitch="A story about...")

        dal.save_pitch.assert_called_once_with(PROJECT_ID, "A story about...")


# ---------------------------------------------------------------------------
# delete_project
# ---------------------------------------------------------------------------


class TestDeleteProject:
    def test_delete_calls_storage_and_db(self):
        dal = _make_dal({"projects": []})

        result = dal.delete_project(PROJECT_ID)

        assert result is True
        dal.storage.delete_project_files.assert_called_once_with(PROJECT_ID)


# ---------------------------------------------------------------------------
# update_entity
# ---------------------------------------------------------------------------


class TestUpdateEntity:
    def _dal_with_world_config(self, characters=None, locations=None, props=None):
        world_config = {
            "characters": characters or [],
            "locations": locations or [],
            "props": props or [],
        }
        dal = _make_dal()
        # Patch get_world_config and save_world_config
        dal.get_world_config = MagicMock(return_value=world_config)
        dal.save_world_config = MagicMock(return_value=True)
        return dal

    def test_updates_existing_character(self):
        characters = [{"tag": "CHAR_ALICE", "name": "Alice", "appearance": "old"}]
        dal = self._dal_with_world_config(characters=characters)

        result = dal.update_entity(PROJECT_ID, "CHAR_ALICE", {"appearance": "new look"})

        assert result is True
        # save_world_config should have been called
        dal.save_world_config.assert_called_once()
        saved_config = dal.save_world_config.call_args[0][1]
        alice = saved_config["characters"][0]
        assert alice["appearance"] == "new look"

    def test_updates_location(self):
        locations = [{"tag": "LOC_CASTLE", "name": "Castle", "description": "old"}]
        dal = self._dal_with_world_config(locations=locations)

        result = dal.update_entity(PROJECT_ID, "LOC_CASTLE", {"description": "dark fortress"})

        assert result is True
        saved_config = dal.save_world_config.call_args[0][1]
        castle = saved_config["locations"][0]
        assert castle["description"] == "dark fortress"

    def test_returns_false_for_nonexistent_tag(self):
        dal = self._dal_with_world_config(characters=[{"tag": "CHAR_X", "name": "X"}])

        result = dal.update_entity(PROJECT_ID, "CHAR_MISSING", {"name": "Ghost"})

        assert result is False
        dal.save_world_config.assert_not_called()

    def test_strips_image_path_before_save(self):
        characters = [
            {"tag": "CHAR_ALICE", "name": "Alice", "imagePath": "https://old.url"}
        ]
        dal = self._dal_with_world_config(characters=characters)

        dal.update_entity(PROJECT_ID, "CHAR_ALICE", {"name": "Alicia"})

        saved_config = dal.save_world_config.call_args[0][1]
        alice = saved_config["characters"][0]
        assert "imagePath" not in alice
