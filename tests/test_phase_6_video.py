from __future__ import annotations

from pathlib import Path
from typing import Any

from pipeline.phases.phase_6_video import Phase6VideoContext, run_phase_6_video


class FakeTimer:
    def elapsed_str(self) -> str:
        return "0.6s"


class FakeGraph:
    def __init__(self, frame_order: list[str], frames: dict[str, object]) -> None:
        self.frame_order = frame_order
        self.frames = frames


class FakeStore:
    def __init__(self, graph: FakeGraph) -> None:
        self._graph = graph

    def load(self) -> FakeGraph:
        return self._graph


def _context(
    tmp_path: Path,
    calls: list[Any],
    *,
    graph: FakeGraph | None = None,
    graph_missing: bool = False,
) -> Phase6VideoContext:
    def graph_store_factory(*_args: Any, **_kwargs: Any) -> FakeStore:
        if graph_missing:
            raise FileNotFoundError
        return FakeStore(graph or FakeGraph([], {}))

    return Phase6VideoContext(
        project_dir=tmp_path,
        manifest_path=tmp_path / "project_manifest.json",
        phase_timers={},
        run_legacy_video_generation=lambda dry_run, timers: calls.append(("legacy_video", dry_run, timers)),
        timer_factory=FakeTimer,
        graph_store_factory=graph_store_factory,
        advance_phase=lambda completed, next_phase, dry_run: calls.append(("advance", completed, next_phase, dry_run)),
        emit_substage=lambda **kwargs: calls.append(("substage", kwargs)),
        log_header=lambda message: calls.append(("header", message)),
        log_warn=lambda message: calls.append(("warn", message)),
    )


def test_run_phase_6_video_delegates_when_graph_has_frames(tmp_path: Path) -> None:
    calls: list[Any] = []
    context = _context(tmp_path, calls, graph=FakeGraph(["f_001"], {"f_001": object()}))

    run_phase_6_video(context, dry_run=False)

    assert calls == [("legacy_video", False, context.phase_timers)]


def test_run_phase_6_video_advances_empty_graph_without_legacy(tmp_path: Path) -> None:
    calls: list[Any] = []
    context = _context(tmp_path, calls, graph=FakeGraph([], {}))

    run_phase_6_video(context, dry_run=True)

    assert ("advance", 6, 7, True) in calls
    assert "phase_6" in context.phase_timers
    assert not any(call[0] == "legacy_video" for call in calls)


def test_run_phase_6_video_delegates_when_manifest_has_frames(tmp_path: Path) -> None:
    calls: list[Any] = []
    context = _context(tmp_path, calls, graph_missing=True)
    context.manifest_path.write_text(
        '{"frames": [{"frameId": "f_001"}, {"frameId": ""}, {"frameId": "f_002"}]}'
    )

    run_phase_6_video(context, dry_run=False)

    assert calls == [("legacy_video", False, context.phase_timers)]
