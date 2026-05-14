from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from web.sidecar_video_preflight import (
    repair_video_preflight_blockers,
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


def test_video_generation_preflight_error_reports_graph_load_failure(tmp_path: Path) -> None:
    error = video_generation_preflight_error(
        tmp_path,
        graph_store_factory=lambda _project_dir: FakeGraphStore(None, load_error=RuntimeError("missing graph")),
        build_shot_packet_fn=lambda _graph, _frame_id: SimpleNamespace(shot_description="ok"),
    )

    assert error == "Video generation preflight failed while loading graph state: missing graph"


def test_video_generation_preflight_error_reports_missing_shot_description(tmp_path: Path) -> None:
    graph = SimpleNamespace(frame_order=["f_001"], frames={"f_001": object()})

    error = video_generation_preflight_error(
        tmp_path,
        graph_store_factory=lambda _project_dir: FakeGraphStore(graph),
        build_shot_packet_fn=lambda _graph, _frame_id: SimpleNamespace(shot_description=""),
    )

    assert error == "f_001: incomplete shot packet for video prompt assembly; missing shot_description"


def test_video_generation_preflight_error_returns_none_when_packets_are_complete(tmp_path: Path) -> None:
    graph = SimpleNamespace(frame_order=["f_001"], frames={"f_001": object()})

    assert video_generation_preflight_error(
        tmp_path,
        graph_store_factory=lambda _project_dir: FakeGraphStore(graph),
        build_shot_packet_fn=lambda _graph, _frame_id: SimpleNamespace(shot_description="A shot."),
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
