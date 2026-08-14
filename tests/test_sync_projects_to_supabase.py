import asyncio
import sys
from pathlib import Path

import pytest

import scripts.sync_projects_to_supabase as sync_script
from scripts.sync_projects_to_supabase import _project_dirs


def test_project_sync_can_be_scoped_to_one_exact_project(tmp_path: Path) -> None:
    wanted = tmp_path / "comic-canary"
    wanted.mkdir()
    (tmp_path / "other-project").mkdir()
    (tmp_path / "_template").mkdir()

    assert _project_dirs(tmp_path, "comic-canary") == [wanted]


def test_project_sync_without_filter_keeps_existing_all_projects_mode(
    tmp_path: Path,
) -> None:
    first = tmp_path / "a"
    second = tmp_path / "b"
    first.mkdir()
    second.mkdir()
    (tmp_path / "_template").mkdir()

    assert _project_dirs(tmp_path, None) == [first, second]


@pytest.mark.parametrize("project_id", ["", "   "])
def test_blank_project_filter_never_expands_to_all_projects(
    tmp_path: Path,
    project_id: str,
) -> None:
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()

    assert _project_dirs(tmp_path, project_id) == []


def test_terminal_recovery_sync_includes_only_the_requested_storyatom_store(
    tmp_path: Path,
    monkeypatch,
) -> None:
    wanted = tmp_path / "comic-canary"
    wanted.mkdir()
    (tmp_path / "other-project").mkdir()
    calls: list[tuple[Path, bool]] = []

    class Persistence:
        async def sync_project_tree(
            self,
            project_dir: Path,
            *,
            include_story_atom_store: bool,
        ) -> dict[str, int]:
            calls.append((project_dir, include_story_atom_store))
            return {"synced": 1, "skipped": 0}

    monkeypatch.setattr(sync_script, "PROJECTS_DIR", tmp_path)
    monkeypatch.setattr(sync_script, "get_assets_persistence", lambda: Persistence())
    monkeypatch.setenv("MORPHEUSWIRE_DOTENV_LOADED", "1")
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "sync_projects_to_supabase.py",
            "--project-id",
            "comic-canary",
            "--include-story-atom-store",
        ],
    )

    asyncio.run(sync_script.main())

    assert calls == [(wanted, True)]


def test_storyatom_store_recovery_requires_one_exact_project(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        sys,
        "argv",
        ["sync_projects_to_supabase.py", "--include-story-atom-store"],
    )

    with pytest.raises(SystemExit) as exc_info:
        sync_script._parse_args()

    assert exc_info.value.code == 2
