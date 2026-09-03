"""Fresh-project proof: Morpheus media consumes Story Atom's packaged stamp."""

from __future__ import annotations

import asyncio
from pathlib import Path

from pipeline.ensemble import worker_bridge
from pipeline.storyatom.adapter import run_stage1, run_stage3, run_stage4
from pipeline.storyatom.consumption import resolve_presentation_revision
from pipeline.storyatom.readiness import inspect_sandbox
from pipeline.storyatom.testing import FixtureStoryAtomEngine
from tests.test_ensemble_worker_bridge import _args, _flag_value
from tests.test_storyatom_adapter import _make_project


def _revision(project: Path) -> str:
    packaged, _source, _available = resolve_presentation_revision(project)
    return str(packaged or "")


def test_fresh_fixture_project_authors_pictures_then_frames_are_consume_only(
    tmp_path: Path,
    monkeypatch,
) -> None:
    project = _make_project(tmp_path, scope="short_story")
    engine = FixtureStoryAtomEngine()

    from pipeline.project_runtime_config import read_onboarding_config
    from pipeline.storyatom.adapter import sandbox_root, storyatom_project_id

    sandbox = sandbox_root(project) / storyatom_project_id(
        project, read_onboarding_config(project)
    )

    assert run_stage1(project, engine).ok
    assert run_stage3(project, engine).ok
    after_beats = inspect_sandbox(sandbox, "short_story")
    assert after_beats.script.complete is True
    revision_after_beats = _revision(project)

    assert run_stage4(project, engine).ok
    after_pictures = inspect_sandbox(sandbox, "short_story")
    assert after_pictures.pictures.complete is True
    revision_after_pictures = _revision(project)
    assert revision_after_pictures
    assert revision_after_pictures != revision_after_beats

    frame_plan = worker_bridge.build_command_plan(
        _args("frame_generation", project_dir=project, media_only=True)
    )
    assert [label for label, _ in frame_plan] == ["Native_media_render_frames"]
    assert all("pipeline.storyatom" not in command for _label, command in frame_plan)

    children: list[list[str]] = []

    async def run_child(command, _active):
        children.append(command)
        return 0

    monkeypatch.setattr(worker_bridge, "_run_child", run_child)
    result = asyncio.run(
        worker_bridge._main_async(
            _args(
                "frame_generation",
                project_dir=project,
                expected_revision=revision_after_pictures,
                media_only=True,
            )
        )
    )
    assert result == 0
    assert children and children[0][1:3] == ["-m", "pipeline.media.cli"]
    assert _revision(project) == revision_after_pictures


def test_fresh_fixture_video_replans_then_consumes_the_packaged_stamp(
    tmp_path: Path,
    monkeypatch,
) -> None:
    project = _make_project(tmp_path, scope="short_story")
    engine = FixtureStoryAtomEngine()
    assert run_stage1(project, engine).ok
    assert run_stage3(project, engine).ok
    assert run_stage4(project, engine).ok
    pictures_revision = _revision(project)
    assert pictures_revision

    from pipeline.storyatom.adapter import run_stage_video

    assert run_stage_video(project, engine).ok
    video_revision = _revision(project)
    assert video_revision
    assert video_revision != pictures_revision

    monkeypatch.setattr(
        "pipeline.storyatom.consumption.resolve_presentation_revision",
        lambda *_args, **_kwargs: (video_revision, "package", True),
    )
    children: list[list[str]] = []

    async def run_child(command, _active):
        children.append(command)
        return 0

    monkeypatch.setattr(worker_bridge, "_run_child", run_child)
    first_result = asyncio.run(
        worker_bridge._main_async(
            _args(
                "video_generation",
                target_phase=6,
                project_dir=project,
                expected_revision=pictures_revision,
            )
        )
    )
    assert first_result == 75
    assert [command[1:3] for command in children] == [["-m", "pipeline.storyatom"]]

    second_result = asyncio.run(
        worker_bridge._main_async(
            _args(
                "video_generation",
                target_phase=6,
                project_dir=project,
                expected_revision=video_revision,
                media_only=True,
            )
        )
    )
    assert second_result == 0
    assert [command[1:3] for command in children] == [
        ["-m", "pipeline.storyatom"],
        ["-m", "pipeline.media.cli"],
    ]
    assert _flag_value(children[1], "--expected-authoring-revision") == video_revision
