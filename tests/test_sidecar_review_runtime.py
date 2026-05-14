from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

import web.sidecar_review_runtime as review_runtime_module
from web.sidecar_review_runtime import SidecarReviewRuntime


def _runtime(tmp_path: Path) -> SidecarReviewRuntime:
    return SidecarReviewRuntime(
        project_dir=lambda: tmp_path / "project_1",
        skills_dir=tmp_path / "skills",
        app_dir=tmp_path / "app",
        load_review_entity_changes=lambda _project_dir: [],
        load_pipeline_invalidations=lambda _project_dir: {},
        graph_collection_name=lambda node_type: node_type,
        current_run_id=lambda: "run_1",
        clear_review_entity_changes=lambda _project_dir: None,
        xai_api_key=lambda: "test-key",
        xai_client_factory=lambda _api_key: object(),
        current_project_id=lambda: "project_1",
        current_request_id=lambda: "request_1",
        tail_text=lambda value: str(value or ""),
        log=lambda *_args, **_kwargs: None,
        log_event=lambda *_args, **_kwargs: None,
    )


@pytest.mark.asyncio
async def test_review_runtime_runs_project_script_with_sidecar_dependencies(tmp_path: Path, monkeypatch) -> None:
    calls: list[dict[str, Any]] = []

    async def fake_run_project_script(*args: str, **kwargs: Any) -> None:
        calls.append({"args": args, **kwargs})

    monkeypatch.setattr(review_runtime_module._project_scripts, "run_project_script", fake_run_project_script)

    await _runtime(tmp_path).run_project_script("script.py", "--flag", label="script_label", job={"id": "job_1"})

    assert calls[0]["args"] == ("script.py", "--flag")
    assert calls[0]["label"] == "script_label"
    assert calls[0]["app_dir"] == tmp_path / "app"
    assert calls[0]["current_project_id"]() == "project_1"
    assert calls[0]["current_request_id"]() == "request_1"
    assert calls[0]["job"] == {"id": "job_1"}


def test_review_runtime_builds_review_finalization_dependencies(tmp_path: Path) -> None:
    deps = _runtime(tmp_path).review_finalization_deps()

    assert deps.project_dir == tmp_path / "project_1"
    assert deps.skills_dir == tmp_path / "skills"
    assert deps.app_dir == tmp_path / "app"
    assert deps.xai_api_key() == "test-key"
    assert deps.current_run_id() == "run_1"


@pytest.mark.asyncio
async def test_review_runtime_delegates_phase_finalizers(tmp_path: Path, monkeypatch) -> None:
    calls: list[dict[str, Any]] = []

    async def fake_phase4(job: dict[str, Any] | None = None, *, deps: Any) -> None:
        calls.append({"phase": 4, "job": job, "project_dir": deps.project_dir})

    async def fake_phase5(job: dict[str, Any] | None = None, *, deps: Any) -> None:
        calls.append({"phase": 5, "job": job, "project_dir": deps.project_dir})

    monkeypatch.setattr(review_runtime_module._review_finalization, "finalize_review_and_resume_phase4", fake_phase4)
    monkeypatch.setattr(review_runtime_module._review_finalization, "finalize_entity_edits_before_phase5", fake_phase5)

    runtime = _runtime(tmp_path)
    await runtime.finalize_review_and_resume_phase4({"id": "phase4"})
    await runtime.finalize_entity_edits_before_phase5({"id": "phase5"})

    assert calls == [
        {"phase": 4, "job": {"id": "phase4"}, "project_dir": tmp_path / "project_1"},
        {"phase": 5, "job": {"id": "phase5"}, "project_dir": tmp_path / "project_1"},
    ]
