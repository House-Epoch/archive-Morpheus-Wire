from __future__ import annotations

from pathlib import Path
from typing import Any

from pipeline.phases.phase_3_graph import Phase3GraphContext, run_phase_3_graph


class FakeTimer:
    def elapsed_str(self) -> str:
        return "0.3s"


class FakeGraph:
    frames = {"f_001": object()}
    cast = {"cast_1": object()}
    locations = {"loc_1": object()}


class FakeStore:
    def __init__(self, exists: bool = True) -> None:
        self._exists = exists

    def exists(self) -> bool:
        return self._exists

    def load(self) -> FakeGraph:
        return FakeGraph()


def _context(
    tmp_path: Path,
    calls: list[Any],
    *,
    rebuild_graph: bool = False,
    store_exists: bool = True,
    simplified_gaps: list[str] | None = None,
) -> Phase3GraphContext:
    return Phase3GraphContext(
        project_dir=tmp_path,
        phase_timers={},
        rebuild_graph=rebuild_graph,
        run_legacy_graphing=lambda dry_run, timers: calls.append(("legacy_graphing", dry_run, timers)),
        timer_factory=FakeTimer,
        graph_store_factory=lambda base: FakeStore(store_exists),
        text_sources_newer_than_graph=lambda base: (False, base / "creative_output" / "creative_output.md", 0.0, 0.0),
        simplified_contract_gaps=lambda base, graph: list(simplified_gaps or []),
        advance_phase=lambda completed, next_phase, dry_run: calls.append(("advance_phase", completed, next_phase, dry_run)),
        emit_substage=lambda **kwargs: calls.append(("emit_substage", kwargs)),
        log=lambda *args: calls.append(("log", *args)),
        log_header=lambda message: calls.append(("log_header", message)),
        log_ok=lambda message: calls.append(("log_ok", message)),
        log_warn=lambda message: calls.append(("log_warn", message)),
    )


def test_run_phase_3_graph_dry_run_advances_without_legacy(tmp_path: Path) -> None:
    calls: list[Any] = []
    context = _context(tmp_path, calls)

    run_phase_3_graph(context, dry_run=True)

    assert context.phase_timers["phase_3"].elapsed_str() == "0.3s"
    assert ("advance_phase", 3, 4, True) in calls
    assert not any(call[0] == "legacy_graphing" for call in calls)


def test_run_phase_3_graph_fast_path_refreshes_native_before_prompts(
    tmp_path: Path, monkeypatch
) -> None:
    calls: list[Any] = []
    from pipeline.phases import phase_3_graph

    monkeypatch.setattr(
        phase_3_graph,
        "_run_native_spatial_handoff",
        lambda *_a, **_k: calls.append(("native_handoff",)) or {"ok": True},
    )
    monkeypatch.setattr(
        phase_3_graph,
        "_run_phase_3_postprocessing",
        lambda *_a, **_k: calls.append(("prompt_materialization",)),
    )
    monkeypatch.setattr(
        phase_3_graph,
        "_assert_native_prompt_handoff",
        lambda *_a, **_k: calls.append(("handoff_assertion",)) or {},
    )

    run_phase_3_graph(_context(tmp_path, calls), dry_run=False)

    assert ("advance_phase", 3, 4, False) in calls
    assert calls.index(("native_handoff",)) < calls.index(("prompt_materialization",))
    assert calls.index(("prompt_materialization",)) < calls.index(("handoff_assertion",))
    assert not any(call[0] == "ensure_cover" for call in calls)
    assert not any(call[0] == "legacy_graphing" for call in calls)


def test_run_phase_3_graph_delegates_when_rebuild_forced(tmp_path: Path) -> None:
    calls: list[Any] = []
    context = _context(tmp_path, calls, rebuild_graph=True)

    run_phase_3_graph(context, dry_run=False)

    assert calls == [("legacy_graphing", False, context.phase_timers)]
