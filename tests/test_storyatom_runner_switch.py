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

from pipeline.ensemble.runner import EnsemblePipeline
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


def _v5_path(project: Path) -> Path:
    return project / "graph" / "narrative_graph.v5.json"


def _authored_cids(project: Path, prefix: str) -> list[str]:
    from pipeline.storyatom.authored import load_authored

    return [str(row.get("cid") or "") for row in load_authored(project).get(prefix) or [] if row.get("cid")]


def _package_kinds(project: Path) -> set[str]:
    from pipeline.storyatom.packages import PackageRegistry, packages_available

    if not packages_available(project):
        return set()
    return {record.kind for record in PackageRegistry.load(project).iter_records()}


class _Stage1FailingEngine(FixtureStoryAtomEngine):
    def run_waves(self, *, sandbox_root, project_id, waves, frame_budget=None):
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
        )


class _Stage3FailingEngine(FixtureStoryAtomEngine):
    def run_waves(self, *, sandbox_root, project_id, waves, frame_budget=None):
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
        )


class _WikiFailingEngine(FixtureStoryAtomEngine):
    def package(self, *, sandbox_root, project_id):
        calls = getattr(self, "_package_calls", 0) + 1
        object.__setattr__(self, "_package_calls", calls)
        # Stage 1 now harvests packages so the outline can complete. Fail the
        # later canonical package/wiki step that phase 3 still requires.
        if calls > 1:
            raise StoryAtomError("package exploded")
        return super().package(sandbox_root=sandbox_root, project_id=project_id)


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


def test_pipeline_defaults_to_the_storyatom_engine(tmp_path: Path) -> None:
    project = _project(tmp_path, story_engine=None)
    pipeline = EnsemblePipeline(project, storyatom_engine=FixtureStoryAtomEngine())
    pipeline.phase0_freeze_sources()
    assert pipeline._story_engine() == STORY_ENGINE_STORYATOM
    assert not _v5_path(project).exists()


def test_pipeline_explicit_ensemble_engine_skips_storyatom(tmp_path: Path) -> None:
    project = _project(tmp_path, story_engine=STORY_ENGINE_ENSEMBLE)
    pipeline = EnsemblePipeline(project, storyatom_engine=FixtureStoryAtomEngine())
    pipeline.phase0_freeze_sources()
    assert pipeline._story_engine() == STORY_ENGINE_ENSEMBLE


# ---------------------------------------------------------------------------
# End-to-end delegation through EnsemblePipeline
# ---------------------------------------------------------------------------


def test_phase1_and_phase3_delegate_to_storyatom_end_to_end(tmp_path: Path) -> None:
    project = _project(tmp_path)
    pipeline = EnsemblePipeline(project, storyatom_engine=FixtureStoryAtomEngine())
    pipeline.phase0_freeze_sources()
    assert pipeline.graph is not None
    assert not _v5_path(project).exists()
    registry_hash = pipeline.graph.project.spatial_registry_hash
    prompt_stack_hash = pipeline.graph.project.prompt_stack_hash
    assert registry_hash and prompt_stack_hash

    graph = pipeline.phase1_outline()

    # Authored Story Atom graph is the outline authority. The runner no longer
    # copies it into NarrativeGraphV5.
    assert len(_authored_cids(project, "cast_")) == 2
    # The outline declares the world and stops. Scenes are cut in stage 3, once
    # the reference images are approved, so a scene here would mean phase 1 had
    # spent the cut before the operator saw the story it was cut from.
    assert _authored_cids(project, "scene_") == []
    assert "cast_base" in _package_kinds(project)
    assert graph.project.pipeline_engine == PIPELINE_ENGINE
    assert graph.project.spatial_registry_hash == registry_hash
    assert graph.project.prompt_stack_hash == prompt_stack_hash
    assert graph.project.project_id == "blue_door_switch"
    assert [item.name for item in graph.sources] == ["pitch.md"]
    assert pipeline.completed_phases == [0, 1]
    assert len(pipeline.agent_calls) >= 4
    assert any(call.schema.startswith("storyatom.") for call in pipeline.agent_calls)
    assert (project / "reports" / "storyatom_usage_stage1.json").is_file()
    assert list((project / "reports" / "agent_outputs").glob("storyatom_stage1_*.json"))

    graph = pipeline.phase3_beats_and_acts()

    # Stage 3 cuts the scenes and then fills them with beats, in one pass.
    assert len(_authored_cids(project, "scene_")) == 2
    assert len(_authored_cids(project, "beat_")) == 2
    wiki = project / "reports" / f"{project_wiki_slug('Blue Door Switch')}_wiki.pdf"
    assert wiki.is_file()
    assert pipeline.completed_phases == [0, 1, 3]
    assert (project / "reports" / "storyatom_usage_stage3.json").is_file()
    pipeline._write_report()
    report = json.loads((project / "reports" / "ensemble_run.json").read_text(encoding="utf-8"))
    assert report["storyEngine"] == STORY_ENGINE_STORYATOM
    assert report["usage"]["costUsd"] > 0
    assert len(report["agentCalls"]) == len(pipeline.agent_calls)
    assert report.get("storyAtomObservability")

    graph = pipeline.phase4_frames()
    assert _authored_cids(project, "frame_")
    assert "frame" in _package_kinds(project)
    assert (project / "reports" / "storyatom_usage_stage4.json").is_file()
    assert pipeline.completed_phases == [0, 1, 3, 4]


def test_env_override_selects_storyatom_without_config_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Explicit ensemble on disk; env forces Story Atom for the run.
    project = _project(tmp_path, story_engine=STORY_ENGINE_ENSEMBLE)
    monkeypatch.setenv("MORPHEUSWIRE_STORY_ENGINE", "storyatom")
    pipeline = EnsemblePipeline(project, storyatom_engine=FixtureStoryAtomEngine())
    pipeline.phase0_freeze_sources()
    pipeline.phase1_outline()
    # The world, not the cut: wave 4 runs in stage 3 now.
    assert len(_authored_cids(project, "cast_")) == 2
    assert _authored_cids(project, "scene_") == []


def test_stage1_engine_failure_raises_without_partial_checkpoint(tmp_path: Path) -> None:
    project = _project(tmp_path)
    pipeline = EnsemblePipeline(project, storyatom_engine=_Stage1FailingEngine())
    pipeline.phase0_freeze_sources()

    with pytest.raises(StoryAtomError, match=r"stage 1 .*failed"):
        pipeline.phase1_outline()

    # No silent ensemble fallback, no v5 scaffold, and no partial phase-1 save.
    assert not _v5_path(project).exists()
    assert pipeline.completed_phases == [0]


def test_stage3_engine_failure_is_not_degraded_into_spatial_fallback(
    tmp_path: Path,
) -> None:
    project = _project(tmp_path)
    pipeline = EnsemblePipeline(project, storyatom_engine=_Stage3FailingEngine())
    pipeline.phase0_freeze_sources()
    pipeline.phase1_outline()

    with pytest.raises(StoryAtomError, match="stage 3 failed"):
        pipeline.phase3_beats_and_acts()

    assert not _v5_path(project).exists()
    assert not (project / "reports" / "spatial_degraded.json").is_file()
    assert pipeline.completed_phases == [0, 1]


def test_canonical_packaging_failure_fails_phase3_closed(tmp_path: Path) -> None:
    project = _project(tmp_path)
    pipeline = EnsemblePipeline(project, storyatom_engine=_WikiFailingEngine())
    pipeline.phase0_freeze_sources()
    pipeline.phase1_outline()

    with pytest.raises(StoryAtomError, match="canonical package"):
        pipeline.phase3_beats_and_acts()

    assert pipeline.completed_phases == [0, 1]
    assert not list((project / "reports").glob("*_wiki.pdf"))


def test_recorded_pipeline_wraps_delegated_storyatom_phases(tmp_path: Path) -> None:
    """Delegation lives inside the phase methods, so the testbed evidence
    wrapper in pipeline/testbed/cli.py records story-atom runs unchanged."""
    from pipeline.testbed.cli import RecordedEnsemblePipeline

    class _StubRecorder:
        mode = "live"

        def __init__(self) -> None:
            self.events: list[tuple[str, int]] = []

        def start_stage(self, phase: int) -> int:
            self.events.append(("start", phase))
            return phase

        def fail_stage(self, context: int, exc: BaseException) -> None:
            self.events.append(("fail", context))

        def finish_stage(self, context: int) -> None:
            self.events.append(("finish", context))

    project = _project(tmp_path)
    recorder = _StubRecorder()
    pipeline = RecordedEnsemblePipeline(
        project, recorder=recorder, storyatom_engine=FixtureStoryAtomEngine()
    )
    pipeline.phase0_freeze_sources()
    pipeline.phase1_outline()
    assert _authored_cids(project, "scene_") == []
    pipeline.phase3_beats_and_acts()
    assert len(_authored_cids(project, "scene_")) == 2
    assert len(_authored_cids(project, "beat_")) == 2
    assert recorder.events == [
        ("start", 0),
        ("finish", 0),
        ("start", 1),
        ("finish", 1),
        ("start", 3),
        ("finish", 3),
    ]

    failing = _StubRecorder()
    broken = RecordedEnsemblePipeline(
        _project(tmp_path / "fail"), recorder=failing, storyatom_engine=_Stage1FailingEngine()
    )
    broken.phase0_freeze_sources()
    with pytest.raises(StoryAtomError):
        broken.phase1_outline()
    assert failing.events[-1] == ("fail", 1)


def test_storyatom_resume_does_not_require_a_v5_checkpoint(tmp_path: Path) -> None:
    project = _project(tmp_path)
    pipeline = EnsemblePipeline(project, storyatom_engine=FixtureStoryAtomEngine())
    pipeline.phase0_freeze_sources()
    pipeline.phase1_outline()
    assert not _v5_path(project).exists()

    resumed = EnsemblePipeline(project, storyatom_engine=FixtureStoryAtomEngine())
    graph = resumed.load_existing()
    assert graph.project.project_id == "blue_door_switch"
    assert 0 in resumed.completed_phases
    assert 1 in resumed.completed_phases
    assert not _v5_path(project).exists()


def test_storyatom_resume_ignores_valid_leftover_v5(tmp_path: Path) -> None:
    project = _project(tmp_path)
    pipeline = EnsemblePipeline(project, storyatom_engine=FixtureStoryAtomEngine())
    pipeline.phase0_freeze_sources()
    pipeline.phase1_outline()

    leftover = {
        "schema_version": 5,
        "project": {
            "project_id": "stale_v5_title",
            "title": "Leftover V5",
            "pipeline_engine": PIPELINE_ENGINE,
            "pipeline_spec_version": "0.2.1",
            "scope": "film",
        },
        "spatial_world": {"status": "built", "construct_ref_map": {"room": "x"}},
        "scenes": [{"scene_id": "scene_stale", "ordinal": 1, "title": "Stale"}],
    }
    _v5_path(project).parent.mkdir(parents=True, exist_ok=True)
    _v5_path(project).write_text(json.dumps(leftover), encoding="utf-8")

    resumed = EnsemblePipeline(project, storyatom_engine=FixtureStoryAtomEngine())
    graph = resumed.load_existing()
    assert graph.project.project_id == "blue_door_switch"
    assert graph.project.title != "Leftover V5"
    assert graph.spatial_world.status != "built"
    assert 2 not in resumed.completed_phases
