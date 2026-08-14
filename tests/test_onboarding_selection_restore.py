"""Hydration puts the wizard's scope back when Storage lost it.

`user_projects.concept` is the only transactional record of the onboarding
selection: POST /concept patches that row in the same request that writes
onboarding_config.json to disk and syncs it, but only the row write is atomic
with the call. Live on 2026-08-05 a project whose row read `comic` hydrated a
`film` config on every pod -- that is the shape `scripts/create_project.py`
scaffolds, because the Studio deliberately sends no scope until the wizard runs.

Both readers of that file then run the wrong project: the workspace snapshot
gives the Studio a film scope (Frames + Video tabs a comic renders nothing into,
and no Pages tab at all), and the worker picks the film phase plan, so stage 3
authors `beats` instead of `pages`.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from persistence.assets.core import Assets


SCAFFOLD = {
    "projectName": "Comic Test",
    "projectScope": "film",
    "projectScopes": ["film"],
    "beatBudget": "auto",
}
SUBMITTED_COMIC = {
    **SCAFFOLD,
    "projectScope": "comic",
    "projectScopes": ["comic"],
    "conceptSubmittedAt": "2026-08-05T10:03:17+00:00",
}


class _StubAssets(Assets):
    """An Assets that answers row reads from memory and touches no network."""

    def __init__(self, rows: list[dict] | Exception) -> None:  # noqa: D107
        self._rows = rows
        self.queries: list[tuple] = []

    async def select_rows(self, table, *, filters=None, columns=None):  # type: ignore[override]
        self.queries.append((table, filters, columns))
        if isinstance(self._rows, Exception):
            raise self._rows
        return self._rows


def _write_config(project_dir: Path, config: dict) -> Path:
    source = project_dir / "source_files"
    source.mkdir(parents=True, exist_ok=True)
    path = source / "onboarding_config.json"
    path.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    return path


def _read_config(project_dir: Path) -> dict:
    return json.loads(
        (project_dir / "source_files" / "onboarding_config.json").read_text(encoding="utf-8")
    )


@pytest.mark.asyncio
async def test_restores_the_row_scope_onto_a_scaffold_config(tmp_path: Path) -> None:
    _write_config(tmp_path, SCAFFOLD)
    assets = _StubAssets([{"id": "proj", "concept": dict(SUBMITTED_COMIC)}])

    assert await assets._restore_onboarding_selection("proj", tmp_path) is True

    restored = _read_config(tmp_path)
    assert restored["projectScope"] == "comic"
    assert restored["projectScopes"] == ["comic"]
    # Only user_projects is consulted, and only for the concept column.
    assert assets.queries == [("user_projects", {"id": "eq.proj", "limit": "1"}, "id,concept")]


@pytest.mark.asyncio
async def test_leaves_a_submitted_config_alone_without_reading_the_row(tmp_path: Path) -> None:
    _write_config(tmp_path, SUBMITTED_COMIC)
    assets = _StubAssets([{"id": "proj", "concept": dict(SCAFFOLD)}])

    assert await assets._restore_onboarding_selection("proj", tmp_path) is False

    assert _read_config(tmp_path)["projectScope"] == "comic"
    # A config that has been through the wizard is authoritative, so the row
    # read is skipped entirely rather than fetched and discarded.
    assert assets.queries == []


@pytest.mark.asyncio
async def test_no_write_when_the_row_records_no_submission_either(tmp_path: Path) -> None:
    _write_config(tmp_path, SCAFFOLD)
    assets = _StubAssets([{"id": "proj", "concept": dict(SCAFFOLD)}])

    assert await assets._restore_onboarding_selection("proj", tmp_path) is False
    assert _read_config(tmp_path) == SCAFFOLD


@pytest.mark.asyncio
async def test_a_failed_row_read_leaves_disk_untouched(tmp_path: Path) -> None:
    # Restore is advisory: hydrate's callers depend on it returning, so a
    # Supabase blip must not fail the project open.
    _write_config(tmp_path, SCAFFOLD)
    assets = _StubAssets(RuntimeError("supabase 503"))

    assert await assets._restore_onboarding_selection("proj", tmp_path) is False
    assert _read_config(tmp_path) == SCAFFOLD


@pytest.mark.asyncio
async def test_missing_config_is_not_an_error(tmp_path: Path) -> None:
    # hydrate already logs `worker_hydrate_incomplete` for this case; the
    # restore pass must not raise on top of it.
    assets = _StubAssets([{"id": "proj", "concept": dict(SUBMITTED_COMIC)}])
    assert await assets._restore_onboarding_selection("proj", tmp_path) is False
