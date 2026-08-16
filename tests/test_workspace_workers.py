from __future__ import annotations

import asyncio
from typing import Any

from web.workspace_workers import workspace_queue_workers


class _Jobs:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self.rows = rows

    async def list_pipeline_jobs(self, project_id: str, *, include_terminal: bool = True):
        assert project_id == "orchids_gambit_short"
        assert include_terminal is True
        return self.rows


def test_workspace_queue_workers_maps_error_row(monkeypatch) -> None:
    import persistence

    monkeypatch.setattr(
        persistence,
        "get_pipeline_jobs_persistence",
        lambda: _Jobs(
            [
                {
                    "id": "b96c23b6-097e-45e5-bb02-adfd8cae4b04",
                    "job_key": "frame_generation",
                    "status": "error",
                    "progress": 100,
                    "target_phase": 5,
                    "message": "frame_scene_0004_0011 (frame): provider returned no image",
                    "payload": {},
                }
            ]
        ),
    )

    workers = asyncio.run(workspace_queue_workers("orchids_gambit_short"))
    assert workers[0]["id"] == "frame_generation"
    assert workers[0]["status"] == "error"
    assert workers[0]["targetPhase"] == 5


def test_workspace_queue_workers_empty_without_persistence(monkeypatch) -> None:
    import persistence

    monkeypatch.setattr(persistence, "get_pipeline_jobs_persistence", lambda: None)
    assert asyncio.run(workspace_queue_workers("orchids_gambit_short")) == []
