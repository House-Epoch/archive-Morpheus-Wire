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
from pipeline.graph.v5.models import DirtyRecord, NarrativeGraphV5, stamp_content_hash
from pipeline.project_runtime_config import (
    STORY_ENGINE_ENSEMBLE,
    STORY_ENGINE_STORYATOM,
    read_story_engine,
    story_engine_from_config,
)
from pipeline.spatial.spatiallang.registry import load_registry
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


def _reload(project: Path) -> NarrativeGraphV5:
    return NarrativeGraphV5.model_validate_json(
        (project / "graph" / "narrative_graph.v5.json").read_text(encoding="utf-8")
    )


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
        raise StoryAtomError("package exploded")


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
    registry_hash = pipeline.graph.project.spatial_registry_hash
    prompt_stack_hash = pipeline.graph.project.prompt_stack_hash
    assert registry_hash and prompt_stack_hash

    graph = pipeline.phase1_outline()

    # Fixture sandbox shape proves the story-atom path authored the outline.
    assert len(graph.scenes) == 2
    assert len(graph.cast) == 2
    assert graph.beats == [] and graph.frames == []
    # Phase-0 project node survives translation: engine id stays the ensemble
    # id the Studio read models branch on, and the stamped hashes persist.
    assert graph.project.pipeline_engine == PIPELINE_ENGINE
    assert graph.project.spatial_registry_hash == registry_hash
    assert graph.project.prompt_stack_hash == prompt_stack_hash
    assert graph.project.project_id == "blue_door_switch"
    # Wire-frozen sources are preserved over sandbox intake references.
    assert [item.name for item in graph.sources] == ["pitch.md"]
    assert pipeline.completed_phases == [0, 1]
    # Story Atom usage is harvested into the ensemble agent ledger.
    assert len(pipeline.agent_calls) >= 4
    assert any(call.schema.startswith("storyatom.") for call in pipeline.agent_calls)
    assert (project / "reports" / "storyatom_usage_stage1.json").is_file()
    assert list((project / "reports" / "agent_outputs").glob("storyatom_stage1_*.json"))
    # Canonical writer discipline: the on-disk checkpoint revalidates and its
    # stamped content hash is reproducible.
    reloaded = _reload(project)
    assert reloaded.content_hash == graph.content_hash
    assert stamp_content_hash(reloaded).content_hash == graph.content_hash

    # Seed the dirty ledger to prove phase-3 kind-filtered carry-over.
    pipeline.graph = pipeline.graph.model_copy(
        update={
            "dirty": [
                DirtyRecord(kind="entity", target_id="cast_1", reason="user_edit"),
                DirtyRecord(kind="beat", target_id="beat_stale", reason="user_edit"),
            ]
        }
    )

    graph = pipeline.phase3_beats_and_acts()

    assert [beat.beat_id for beat in graph.beats] == [
        "beat_scene_1_01",
        "beat_scene_2_01",
    ]
    assert all(beat.act.status == "failed" for beat in graph.beats)
    # Stage 3 is the beat/dialogue review. Story Atom frame-authoring calls
    # remain deferred to stage 4.
    assert graph.frames == []
    # No Phase-2 BUILD in this fixture path → degraded spatial handoff.
    assert graph.spatial_world.status == "failed"
    assert graph.spatial_world.registry_hash == load_registry().sha256
    assert graph.spatial_world.registry_hash
    report = json.loads(
        (project / "reports" / "spatial_degraded.json").read_text(encoding="utf-8")
    )
    assert report["mode"] == "description_fallback"
    assert report["failedAt"] == "storyatom_stage3"
    # Kind-filtered carry-over: beat records cleared, entity records survive.
    assert [(item.kind, item.target_id) for item in graph.dirty] == [
        ("entity", "cast_1")
    ]
    assert all(not beat.timeline_slot.frame_ids for beat in graph.beats)
    # Wiki harvest is part of a successful story-atom phase 3.
    wiki = project / "reports" / f"{project_wiki_slug('Blue Door Switch')}_wiki.pdf"
    assert wiki.is_file()
    assert pipeline.completed_phases == [0, 1, 3]
    # Stage-3 harvest appends beats/frames rows without double-counting stage-1.
    assert (project / "reports" / "storyatom_usage_stage3.json").is_file()
    stage3_roles = {
        call.schema for call in pipeline.agent_calls if "beat" in call.schema or "frame" in call.schema
    }
    assert stage3_roles
    pipeline._write_report()
    report = json.loads((project / "reports" / "ensemble_run.json").read_text(encoding="utf-8"))
    assert report["storyEngine"] == STORY_ENGINE_STORYATOM
    assert report["usage"]["costUsd"] > 0
    assert len(report["agentCalls"]) == len(pipeline.agent_calls)
    assert report.get("storyAtomObservability")

    graph = pipeline.phase4_frames()
    assert len(graph.frames) == 3
    assert all(frame.camera is None for frame in graph.frames)
    assert all(frame.camera_ordinal is None for frame in graph.frames)
    assert all(frame.image_prompt for frame in graph.frames)
    assert (project / "reports" / "storyatom_usage_stage4.json").is_file()
    reloaded = _reload(project)
    assert reloaded.content_hash == graph.content_hash
    assert stamp_content_hash(reloaded).content_hash == graph.content_hash


def test_env_override_selects_storyatom_without_config_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Explicit ensemble on disk; env forces Story Atom for the run.
    project = _project(tmp_path, story_engine=STORY_ENGINE_ENSEMBLE)
    monkeypatch.setenv("MORPHEUSWIRE_STORY_ENGINE", "storyatom")
    pipeline = EnsemblePipeline(project, storyatom_engine=FixtureStoryAtomEngine())
    pipeline.phase0_freeze_sources()
    graph = pipeline.phase1_outline()
    assert len(graph.scenes) == 2
    assert len(graph.cast) == 2


def test_stage1_engine_failure_raises_without_partial_checkpoint(tmp_path: Path) -> None:
    project = _project(tmp_path)
    pipeline = EnsemblePipeline(project, storyatom_engine=_Stage1FailingEngine())
    pipeline.phase0_freeze_sources()

    with pytest.raises(StoryAtomError, match=r"stage 1 .*failed"):
        pipeline.phase1_outline()

    # No silent ensemble fallback and no partial phase-1 save.
    assert _reload(project).scenes == []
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

    reloaded = _reload(project)
    assert reloaded.beats == []
    assert reloaded.spatial_world.status == "pending"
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
    graph = pipeline.phase1_outline()
    assert len(graph.scenes) == 2
    graph = pipeline.phase3_beats_and_acts()
    assert len(graph.beats) == 2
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
