from __future__ import annotations

import sys
from types import SimpleNamespace

import pytest

from pipeline import orchestrator


def test_orchestrator_path_points_to_package_entrypoint() -> None:
    assert orchestrator.ORCHESTRATOR_PATH.name == "orchestrator.py"
    assert orchestrator.ORCHESTRATOR_PATH.parent.name == "pipeline"


def test_orchestrator_main_is_the_entrypoint() -> None:
    """After B.2 slice 20, orchestrator.main is the real workhorse — the
    pre-slice-20 contract was that orchestrator.main(argv) delegated to
    legacy_runner.main via sys.argv projection. That delegation is now
    inverted (legacy_runner is a re-import shim from orchestrator), so the
    new assertion is just: orchestrator.main is callable and matches the
    one re-exported through legacy_runner."""
    from pipeline import legacy_runner

    assert callable(orchestrator.main)
    assert legacy_runner.main is orchestrator.main


def test_dispatch_phase_zero_uses_verify_signature() -> None:
    calls: list[tuple[str, bool]] = []

    def phase_0_verify(dry_run: bool) -> None:
        calls.append(("phase_0_verify", dry_run))

    runner = SimpleNamespace(phase_0_verify=phase_0_verify)

    assert orchestrator.dispatch_phase(runner, 0, dry_run=True, phase_timers={}) is None
    assert calls == [("phase_0_verify", True)]


def test_dispatch_phase_passes_timers_to_phase_callable() -> None:
    phase_timers = {"phase_6": 12.5}
    calls: list[tuple[str, bool, dict[str, float]]] = []

    def phase_6_video_generation(dry_run: bool, timers: dict[str, float]) -> None:
        calls.append(("phase_6_video_generation", dry_run, timers))

    runner = SimpleNamespace(phase_6_video_generation=phase_6_video_generation)

    assert orchestrator.dispatch_phase(runner, 6, dry_run=False, phase_timers=phase_timers) is None
    assert calls == [("phase_6_video_generation", False, phase_timers)]


def test_dispatch_phase_returns_phase_result() -> None:
    def phase_7_video_export(dry_run: bool, timers: dict[str, object]) -> str:
        assert dry_run is False
        assert timers == {}
        return "exports/final.mp4"

    runner = SimpleNamespace(phase_7_video_export=phase_7_video_export)

    assert orchestrator.dispatch_phase(runner, 7, dry_run=False, phase_timers={}) == "exports/final.mp4"


def test_dispatch_phase_rejects_unknown_phase() -> None:
    with pytest.raises(ValueError, match="Unsupported pipeline phase: 99"):
        orchestrator.dispatch_phase(SimpleNamespace(), 99, dry_run=False, phase_timers={})
