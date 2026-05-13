from __future__ import annotations

import sys
from types import SimpleNamespace

from pipeline import orchestrator


def test_orchestrator_path_points_to_package_entrypoint() -> None:
    assert orchestrator.ORCHESTRATOR_PATH.name == "orchestrator.py"
    assert orchestrator.ORCHESTRATOR_PATH.parent.name == "pipeline"


def test_orchestrator_delegates_explicit_argv(monkeypatch) -> None:
    calls: list[list[str]] = []

    def fake_main() -> None:
        calls.append(sys.argv[:])

    monkeypatch.setitem(sys.modules, orchestrator.LEGACY_RUNNER_MODULE, SimpleNamespace(main=fake_main))
    original_argv = sys.argv[:]

    orchestrator.main(["--project", "project-test", "--phase", "3"])

    assert calls == [[str(orchestrator.ORCHESTRATOR_PATH), "--project", "project-test", "--phase", "3"]]
    assert sys.argv == original_argv
