"""Story-atom engine switch inside the ensemble runner (Tranche 1 wiring).

Covers engine selection (onboarding ``storyEngine``, ``MORPHEUSWIRE_STORY_ENGINE``
override, Story Atom product default), end-to-end phase-1/phase-3 delegation
through ``EnsemblePipeline`` with the deterministic
:class:`FixtureStoryAtomEngine`, loud failure semantics (no silent ensemble
fallback, no partial checkpoint), best-effort wiki packaging, and
evidence-recorder wrapping.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from pipeline.ensemble.spec import PIPELINE_ENGINE
from pipeline.project_runtime_config import (
    STORY_ENGINE_ENSEMBLE,
    STORY_ENGINE_STORYATOM,
    read_story_engine,
    story_engine_from_config,
)
from pipeline.storyatom import adapter as sa_adapter
from pipeline.storyatom.adapter import (
    STAGE1_PHASES,
    STAGE3_PHASES,
    STAGE4_PHASES,
    StoryAtomError,
    project_wiki_slug,
)
from pipeline.storyatom.testing import FixtureStoryAtomEngine


@pytest.fixture(autouse=True)
def _clean_engine_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MORPHEUSWIRE_STORY_ENGINE", raising=False)
    monkeypatch.delenv("MORPHEUSWIRE_VENDORS_ROOT", raising=False)


@pytest.fixture(autouse=True)
def _no_subprocess_spawn(monkeypatch: pytest.MonkeyPatch) -> None:
    """The fixture-engine lanes in this module must never spawn the vendor."""

    def _forbidden(*args, **kwargs):  # pragma: no cover - guard only
        raise AssertionError("story-atom fixture lanes must not spawn subprocesses")

    # Guards the vendor spawn specifically. Not ``subprocess.Popen`` at large:
    # these lanes drive the real ensemble runner, which spawns unrelated
    # children of its own, so a blanket Popen ban fails them for the wrong
    # reason. ``_spawn_streaming`` is the seam the live engine actually uses.
    monkeypatch.setattr(subprocess, "run", _forbidden)
    monkeypatch.setattr(sa_adapter, "_spawn_streaming", _forbidden)


def _project(tmp_path: Path, *, story_engine: str | None = STORY_ENGINE_STORYATOM) -> Path:
    project = tmp_path / "project"
    source_dir = project / "source_files"
    source_dir.mkdir(parents=True)
    (source_dir / "pitch.md").write_text(
        "Marco knocks on the blue door at dusk while Lila waits inside.",
        encoding="utf-8",
    )
    config = {
        "projectName": "Blue Door Switch",
        "projectId": "blue_door_switch",
        "creativeFreedom": "balanced",
        "projectScope": "film",
        "frameBudget": "auto",
        "mediaStyle": "live_clear",
        "mediaStylePrefix": "cinematic live action",
        "aspectRatio": "16:9",
        "sourceFiles": ["source_files/pitch.md"],
    }
    if story_engine is not None:
        config["storyEngine"] = story_engine
    (source_dir / "onboarding_config.json").write_text(
        json.dumps(config, indent=2), encoding="utf-8"
    )
    return project


def _authored_cids(project: Path, prefix: str) -> list[str]:
    from pipeline.storyatom.authored import load_authored

    return [str(row.get("cid") or "") for row in load_authored(project).get(prefix) or [] if row.get("cid")]


def _package_kinds(project: Path) -> set[str]:
    from pipeline.storyatom.packages import PackageRegistry, packages_available

    if not packages_available(project):
        return set()
    return {record.kind for record in PackageRegistry.load(project).iter_records()}


class _Stage1FailingEngine(FixtureStoryAtomEngine):
    def run_waves(self, *, sandbox_root, project_id, waves, frame_budget=None, scope=None):
        if set(waves) >= set(STAGE1_PHASES):
            sandbox_dir = Path(sandbox_root).resolve() / project_id
            return self._result(
                sandbox_dir, project_id, phases=tuple(waves), ok=False, stderr="world exploded"
            )
        return super().run_waves(
            sandbox_root=sandbox_root,
            project_id=project_id,
            waves=waves,
            frame_budget=frame_budget,
            scope=scope,
        )


class _Stage3FailingEngine(FixtureStoryAtomEngine):
    def run_waves(self, *, sandbox_root, project_id, waves, frame_budget=None, scope=None):
        if set(waves) >= set(STAGE3_PHASES):
            sandbox_dir = Path(sandbox_root).resolve() / project_id
            return self._result(
                sandbox_dir, project_id, phases=tuple(waves), ok=False, stderr="beats exploded"
            )
        return super().run_waves(
            sandbox_root=sandbox_root,
            project_id=project_id,
            waves=waves,
            frame_budget=frame_budget,
            scope=scope,
        )


class _WikiFailingEngine(FixtureStoryAtomEngine):
    def package(self, *, sandbox_root, project_id, scope=None):
        calls = getattr(self, "_package_calls", 0) + 1
        object.__setattr__(self, "_package_calls", calls)
        # Stage 1 now harvests packages so the outline can complete. Fail the
        # later canonical package/wiki step that phase 3 still requires.
        if calls > 1:
            raise StoryAtomError("package exploded")
        return super().package(sandbox_root=sandbox_root, project_id=project_id, scope=scope)


# ---------------------------------------------------------------------------
# Engine selection
# ---------------------------------------------------------------------------


def test_story_engine_defaults_to_storyatom() -> None:
    assert story_engine_from_config({}) == STORY_ENGINE_STORYATOM
    assert story_engine_from_config({"storyEngine": ""}) == STORY_ENGINE_STORYATOM
    assert story_engine_from_config({"pipelineEngine": "ensemble_v0_2_1"}) == (
        STORY_ENGINE_STORYATOM
    )


def test_story_engine_reads_config_value() -> None:
    assert story_engine_from_config({"storyEngine": "storyatom"}) == STORY_ENGINE_STORYATOM
    assert story_engine_from_config({"storyEngine": "StoryAtom"}) == STORY_ENGINE_STORYATOM
    assert story_engine_from_config({"story_engine": "storyatom"}) == STORY_ENGINE_STORYATOM
    assert story_engine_from_config({"storyEngine": "ensemble"}) == STORY_ENGINE_ENSEMBLE


def test_story_engine_env_override_wins(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_STORY_ENGINE", "storyatom")
    assert story_engine_from_config({}) == STORY_ENGINE_STORYATOM
    assert story_engine_from_config({"storyEngine": "ensemble"}) == STORY_ENGINE_STORYATOM
    monkeypatch.setenv("MORPHEUSWIRE_STORY_ENGINE", "ensemble")
    assert story_engine_from_config({"storyEngine": "storyatom"}) == STORY_ENGINE_ENSEMBLE


def test_story_engine_rejects_unknown_values(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(ValueError, match="onboarding storyEngine"):
        story_engine_from_config({"storyEngine": "banana"})
    monkeypatch.setenv("MORPHEUSWIRE_STORY_ENGINE", "banana")
    with pytest.raises(ValueError, match="MORPHEUSWIRE_STORY_ENGINE"):
        story_engine_from_config({"storyEngine": "storyatom"})


def test_read_story_engine_from_project_config(tmp_path: Path) -> None:
    assert read_story_engine(_project(tmp_path)) == STORY_ENGINE_STORYATOM
    assert (
        read_story_engine(_project(tmp_path / "other", story_engine=None))
        == STORY_ENGINE_STORYATOM
    )
    assert (
        read_story_engine(
            _project(tmp_path / "ensemble", story_engine=STORY_ENGINE_ENSEMBLE)
        )
        == STORY_ENGINE_ENSEMBLE
    )


# ---------------------------------------------------------------------------
# End-to-end delegation through EnsemblePipeline
# ---------------------------------------------------------------------------


