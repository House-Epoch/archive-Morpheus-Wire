from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from web.sidecar_video_preflight import (
    VideoPreflightRepairJobDependencies,
    repair_video_preflight_blockers,
    spawn_video_preflight_repair_job,
    video_generation_preflight_error,
)


class FakeGraphStore:
    def __init__(self, graph: Any, *, exists: bool = True, load_error: Exception | None = None) -> None:
        self.graph = graph
        self._exists = exists
        self.load_error = load_error

    def exists(self) -> bool:
        return self._exists

    def load(self) -> Any:
        if self.load_error is not None:
            raise self.load_error
        return self.graph


def _write_direct_v5_graph(project_dir: Path) -> None:
    import json

    graph_path = project_dir / "graph" / "narrative_graph.v5.json"
    graph_path.parent.mkdir(parents=True, exist_ok=True)
    graph_path.write_text(
        json.dumps(
            {
                "schema_version": 5,
                "project": {"pipeline_engine": "ensemble_v0_2_1", "gates": []},
                "scenes": [{"scene_id": "scene_1", "ordinal": 1}],
            }
        ),
        encoding="utf-8",
    )


def _write_story_atom_graph(project_dir: Path) -> None:
    graph = project_dir / "story_atom" / "sa" / "graph" / "project_graph.json"
    graph.parent.mkdir(parents=True, exist_ok=True)
    graph.write_text('{"nodes":[{"cid":"frame_0001","fields":{"composition":"A"}}]}', encoding="utf-8")


def test_video_generation_preflight_skips_direct_v5_projects(tmp_path: Path) -> None:
    """Ensemble projects have no legacy narrative_graph.json; the legacy
    preflight must not fail them (it would spawn a doomed repair job)."""
    _write_direct_v5_graph(tmp_path)

    error = video_generation_preflight_error(
        tmp_path,
        graph_store_factory=lambda _project_dir: FakeGraphStore(None, load_error=RuntimeError("missing graph")),
    )

    assert error is None


def test_video_generation_preflight_skips_story_atom_without_v5(tmp_path: Path) -> None:
    _write_story_atom_graph(tmp_path)

    error = video_generation_preflight_error(
        tmp_path,
        graph_store_factory=lambda _project_dir: FakeGraphStore(
            None, load_error=AssertionError("legacy reader used")
        ),
    )

    assert error is None


def test_video_generation_preflight_skips_hollow_story_atom_sandbox(tmp_path: Path) -> None:
    graph = tmp_path / "story_atom" / "sa_hollow" / "graph" / "project_graph.json"
    graph.parent.mkdir(parents=True)
    graph.write_text('{"nodes":[]}', encoding="utf-8")

    error = video_generation_preflight_error(
        tmp_path,
        graph_store_factory=lambda _project_dir: FakeGraphStore(
            None, load_error=AssertionError("legacy GraphStore must not open")
        ),
    )

    assert error is None


def test_repair_video_preflight_blockers_noops_for_direct_v5_projects(tmp_path: Path) -> None:
    _write_direct_v5_graph(tmp_path)
    calls: list[str] = []

    async def run_project_script(*args: Any, **kwargs: Any) -> None:
        calls.append(str(args[0]))

    asyncio.run(
        repair_video_preflight_blockers(
            tmp_path,
            skills_dir=tmp_path / "skills",
            app_dir=tmp_path / "app",
            run_project_script=run_project_script,
            video_generation_preflight_error=lambda: None,
            graph_store_factory=lambda _project_dir: FakeGraphStore(None, exists=False),
        )
    )

    assert calls == []


def test_video_generation_preflight_error_reports_graph_load_failure(tmp_path: Path) -> None:
    error = video_generation_preflight_error(
        tmp_path,
        graph_store_factory=lambda _project_dir: FakeGraphStore(None, load_error=RuntimeError("missing graph")),
        frame_payload_fn=lambda _graph, _frame_id: SimpleNamespace(shot_description="ok"),
    )

    assert error == "Video generation preflight failed while loading graph state: missing graph"


def test_video_generation_preflight_error_reports_missing_frame_shot_description(tmp_path: Path) -> None:
    graph = SimpleNamespace(frame_order=["f_001"], frames={"f_001": object()})

    error = video_generation_preflight_error(
        tmp_path,
        graph_store_factory=lambda _project_dir: FakeGraphStore(graph),
        frame_payload_fn=lambda _graph, _frame_id: SimpleNamespace(shot_description=""),
    )

    assert error == "f_001: incomplete FrameNode for video prompt assembly; missing shot_description"


def test_video_generation_preflight_error_returns_none_when_frames_are_complete(tmp_path: Path) -> None:
    graph = SimpleNamespace(frame_order=["f_001"], frames={"f_001": object()})

    assert video_generation_preflight_error(
        tmp_path,
        graph_store_factory=lambda _project_dir: FakeGraphStore(graph),
        frame_payload_fn=lambda _graph, _frame_id: SimpleNamespace(shot_description="A shot."),
    ) is None


@pytest.mark.asyncio
async def test_repair_video_preflight_blockers_runs_repair_scripts(tmp_path: Path) -> None:
    graph = SimpleNamespace(
        frame_order=["f_001", "f_002"],
        frames={
            "f_001": SimpleNamespace(shot_description=""),
            "f_002": SimpleNamespace(shot_description="Ready"),
        },
    )
    calls: list[tuple[tuple[str, ...], str, dict[str, Any] | None]] = []

    async def run_project_script(*args: str, label: str, job: dict[str, Any] | None = None) -> None:
        calls.append((args, label, job))

    job = {"progress": 0, "message": ""}

    await repair_video_preflight_blockers(
        tmp_path / "project",
        skills_dir=tmp_path / "skills",
        app_dir=tmp_path / "app",
        run_project_script=run_project_script,
        video_generation_preflight_error=lambda: None,
        job=job,
        graph_store_factory=lambda _project_dir: FakeGraphStore(graph),
    )

    labels = [label for _args, label, _job in calls]
    assert labels == [
        "video_preflight_graph_validate_video_direction",
        "video_preflight_graph_assemble_prompts",
        "video_preflight_graph_validate_dialogue",
        "video_preflight_prompt_pair_validator",
        "video_preflight_graph_materialize",
    ]
    assert calls[0][0][-1] == "--fix"
    assert job["progress"] == 68
    assert job["message"] == "Rebuilding prompts and materialized timeline output..."


@pytest.mark.asyncio
async def test_repair_video_preflight_blockers_raises_final_preflight_error(tmp_path: Path) -> None:
    graph = SimpleNamespace(frame_order=["f_001"], frames={"f_001": SimpleNamespace(shot_description="")})

    async def run_project_script(*_args: str, label: str, job: dict[str, Any] | None = None) -> None:
        return None

    with pytest.raises(RuntimeError, match="still invalid"):
        await repair_video_preflight_blockers(
            tmp_path / "project",
            skills_dir=tmp_path / "skills",
            app_dir=tmp_path / "app",
            run_project_script=run_project_script,
            video_generation_preflight_error=lambda: "still invalid",
            graph_store_factory=lambda _project_dir: FakeGraphStore(graph),
        )


@pytest.mark.asyncio
async def test_spawn_video_preflight_repair_job_completes_and_clears_cooldown() -> None:
    ui_jobs: dict[str, dict[str, Any]] = {}
    task_set: set[asyncio.Task[Any]] = set()
    cooldown = {"project_1": 12.5}
    scheduled: list[dict[str, Any]] = []
    catchups: list[str] = []

    async def repair(job: dict[str, Any] | None) -> None:
        assert job is not None
        job["progress"] = 68

    async def ensure_catchup(project_id: str) -> None:
        catchups.append(project_id)

    job = await spawn_video_preflight_repair_job(
        ui_jobs,
        task_set=task_set,
        cooldown=cooldown,
        deps=VideoPreflightRepairJobDependencies(
            current_project_id=lambda: "project_1",
            repair_video_preflight_blockers=repair,
            clear_invalid_video_generation_state=lambda *_args, **_kwargs: None,
            ensure_pipeline_catchup=ensure_catchup,
            schedule_job_sync=lambda item: scheduled.append(dict(item)),
            now_iso=lambda: "2026-05-14T12:00:00+00:00",
        ),
    )

    assert ui_jobs["video_preflight_repair"] is job
    assert scheduled[0]["status"] == "running"
    assert job["task"] in task_set
    await job["task"]
    await asyncio.sleep(0)

    assert job["status"] == "complete"
    assert job["progress"] == 100
    assert job["message"] == "Video prep repaired. Resuming clip generation..."
    assert cooldown == {}
    assert catchups == ["project_1"]
    assert scheduled[-1]["status"] == "complete"
    assert task_set == set()


@pytest.mark.asyncio
async def test_spawn_video_preflight_repair_job_records_failure_and_preserves_approval() -> None:
    ui_jobs: dict[str, dict[str, Any]] = {}
    task_set: set[asyncio.Task[Any]] = set()
    cooldown: dict[str, float] = {}
    scheduled: list[dict[str, Any]] = []
    clears: list[tuple[tuple[Any, ...], dict[str, Any]]] = []

    async def repair(_job: dict[str, Any] | None) -> None:
        raise RuntimeError("still invalid")

    async def clear_invalid(*args: Any, **kwargs: Any) -> None:
        clears.append((args, kwargs))

    job = await spawn_video_preflight_repair_job(
        ui_jobs,
        task_set=task_set,
        cooldown=cooldown,
        deps=VideoPreflightRepairJobDependencies(
            current_project_id=lambda: "project_1",
            repair_video_preflight_blockers=repair,
            clear_invalid_video_generation_state=clear_invalid,
            ensure_pipeline_catchup=lambda _project_id: None,
            schedule_job_sync=lambda item: scheduled.append(dict(item)),
            now_iso=lambda: "2026-05-14T12:00:00+00:00",
            monotonic=lambda: 42.0,
        ),
    )

    await job["task"]
    await asyncio.sleep(0)

    assert job["status"] == "error"
    assert job["message"] == "Video Prep Repair failed: still invalid"
    assert cooldown == {"project_1": 42.0}
    assert clears == [
        (
            ("still invalid",),
            {"source": "video_preflight_repair", "preserve_approval": True},
        )
    ]
    assert scheduled[-1]["status"] == "error"
    assert task_set == set()


@pytest.mark.asyncio
async def test_spawn_video_preflight_repair_job_reuses_running_job() -> None:
    existing = {"id": "video_preflight_repair", "status": "running"}
    ui_jobs = {"video_preflight_repair": existing}

    result = await spawn_video_preflight_repair_job(
        ui_jobs,
        task_set=set(),
        cooldown={},
        deps=VideoPreflightRepairJobDependencies(
            current_project_id=lambda: "project_1",
            repair_video_preflight_blockers=lambda _job: None,
            clear_invalid_video_generation_state=lambda *_args, **_kwargs: None,
            ensure_pipeline_catchup=lambda _project_id: None,
            schedule_job_sync=lambda _job: None,
        ),
    )

    assert result is existing
