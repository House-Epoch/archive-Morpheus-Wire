"""A real fixture handoff never authorizes an unbound paid media operation."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from pipeline.ensemble import worker_bridge
from pipeline.storyatom.adapter import run_stage1, run_stage3, sandbox_root, storyatom_project_id
from pipeline.storyatom.consumption import resolve_presentation_revision
from pipeline.storyatom.readiness import inspect_sandbox
from pipeline.storyatom.testing import FixtureStoryAtomEngine
from pipeline.project_runtime_config import read_onboarding_config
from tests.test_ensemble_worker_bridge import _args, _flag_value
from tests.test_storyatom_adapter import _make_project


@pytest.mark.parametrize("operation", ["frame_generation", "video_generation"])
def test_authored_story_still_requires_director_binding(tmp_path: Path, monkeypatch, operation):
    project = _make_project(tmp_path, scope="short_story")
    engine = FixtureStoryAtomEngine()
    assert run_stage1(project, engine).ok
    assert run_stage3(project, engine).ok
    sandbox = sandbox_root(project) / storyatom_project_id(project, read_onboarding_config(project))
    assert inspect_sandbox(sandbox, "short_story").script.complete
    revision = resolve_presentation_revision(project)[0]
    assert revision
    children = []

    async def run_child(command, _active):
        children.append(command)
        return 0

    monkeypatch.setattr(worker_bridge, "_run_child", run_child)
    result = asyncio.run(worker_bridge._main_async(_args(
        operation, project_dir=project, expected_revision=revision, media_only=True,
    )))
    assert result == 2
    assert children == []
    assert resolve_presentation_revision(project)[0] == revision


def test_maintenance_export_checks_revision_before_child(tmp_path: Path, monkeypatch):
    project = _make_project(tmp_path, scope="short_story")
    engine = FixtureStoryAtomEngine()
    assert run_stage1(project, engine).ok
    assert run_stage3(project, engine).ok
    revision = resolve_presentation_revision(project)[0]
    assert revision
    children = []

    async def run_child(command, _active):
        children.append(command)
        return 0

    monkeypatch.setattr(worker_bridge, "_run_child", run_child)
    assert asyncio.run(worker_bridge._main_async(_args(
        "export", target_phase=7, project_dir=project, expected_revision="old-revision",
    ))) == 75
    assert children == []
    assert asyncio.run(worker_bridge._main_async(_args(
        "export", target_phase=7, project_dir=project, expected_revision=revision,
    ))) == 0
    assert len(children) == 1
    assert _flag_value(children[0], "--render") == "export"
    assert _flag_value(children[0], "--expected-authoring-revision") == revision
