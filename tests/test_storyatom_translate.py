"""Fixture-sandbox translation tests: story-atom shapes -> strict graph-v5."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeline.ensemble.spec import PIPELINE_ENGINE
from pipeline.graph.v5.models import NarrativeGraphV5, stamp_content_hash
from pipeline.storyatom.translate import (
    translate_stage1,
    translate_stage3,
    translate_stage4,
    write_graph,
    write_spatial_degraded_report,
)
from pipeline.testbed.evidence import validate_phase


FIXTURE_SANDBOX = (
    Path(__file__).resolve().parent / "fixtures" / "storyatom_sandbox" / "blue-door-fixture"
)


@pytest.fixture(autouse=True)
def _no_vendor_root_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MORPHEUSWIRE_VENDORS_ROOT", raising=False)


def _stage1(existing: NarrativeGraphV5 | None = None) -> NarrativeGraphV5:
    return translate_stage1(
        FIXTURE_SANDBOX,
        project_name="Blue Door Fixture",
        project_id="blue_door_fixture",
        scope="film",
        creative_freedom="balanced",
        media_style="live_clear",
        media_style_prefix="cinematic live action",
        existing_graph=existing,
    )


def test_stage1_translates_fixture_counts_exactly() -> None:
    graph = _stage1()

    assert graph.project.project_id == "blue_door_fixture"
    assert graph.project.pipeline_engine == PIPELINE_ENGINE
    assert graph.project.scope == "film"
    assert graph.project.creativity == "balanced"
    assert [gate.status for gate in graph.project.gates] == ["pending"] * 6

    assert len(graph.sources) == 1
    assert graph.sources[0].name == "short_story.txt"
    assert len(graph.cast) == 2
    assert len(graph.locations) == 1
    assert len(graph.props) == 1
    assert len(graph.scenes) == 2
    assert len(graph.events) == 2
    assert len(graph.dialogue) == 3
    assert len(graph.story.narratives) == 2

    scene_1, scene_2 = graph.scenes
    assert scene_1.scene_id == "scene_1" and scene_1.ordinal == 1
    assert scene_1.event_ids == ["evt_1"]
    assert scene_2.event_ids == ["evt_2"]
    assert scene_1.cast_ids == ["cast_1", "cast_2"]
    assert scene_1.location_ids == ["loc_1"]
    assert scene_1.prop_ids == ["prop_1"]
    assert scene_1.narrative_id == "nar_1"
    assert scene_1.dialogue_ids == ["dlg_001"]
    assert scene_2.dialogue_ids == ["dlg_002", "dlg_003"]

    marco_line = graph.dialogue[0]
    assert marco_line.speaker_id == "cast_2"
    assert "pier lights failed" in marco_line.text

    lila = next(item for item in graph.cast if item.cast_id == "cast_1")
    assert lila.name == "Lila Chen"
    assert lila.age  # display summary of primary age
    # Identity on cast; ages are first-class nodes edged via cast_id.
    assert lila.age_ids
    assert graph.ages
    lila_ages = [age for age in graph.ages if age.cast_id == "cast_1"]
    assert lila_ages
    assert lila_ages[0].source_age_id == "age_1"
    assert lila_ages[0].states and lila_ages[0].states[0].state_id == "state_1"
    assert lila_ages[0].states[0].label == "everyday cartographer"
    assert lila_ages[0].states[0].wardrobe["top"].startswith("olive green")
    # Compatibility mirror still flattens states onto cast for older render paths.
    assert lila.states and lila.states[0].state_id == "state_1"
    assert lila.states[0].age_id == "age_1"

    compass = graph.props[0]
    assert compass.prop_id == "prop_1"
    assert [state.state_id for state in compass.states] == ["state_1", "state_2"]
    assert [state.label for state in compass.states] == ["normal", "active"]

    assert graph.beats == [] and graph.frames == []
    assert graph.content_hash and graph.authoring_hash


def test_stage1_translation_is_idempotent() -> None:
    first = _stage1()
    second = _stage1()
    assert first.content_hash == second.content_hash
    assert first.model_dump(mode="json") == second.model_dump(mode="json")


def test_stage1_preserves_gates_and_sources_from_existing_graph() -> None:
    baseline = _stage1()
    gates = [
        gate.model_copy(update={"status": "approved", "approved_by": "tester"})
        if gate.name == "outline"
        else gate
        for gate in baseline.project.gates
    ]
    existing = baseline.model_copy(
        update={
            "project": baseline.project.model_copy(
                update={"gates": gates, "current_gate": "entity"}
            )
        }
    )

    retranslated = _stage1(existing=existing)

    outline = next(gate for gate in retranslated.project.gates if gate.name == "outline")
    assert outline.status == "approved"
    assert outline.approved_by == "tester"
    assert retranslated.project.current_gate == "entity"
    assert retranslated.sources == baseline.sources
    assert len(retranslated.scenes) == 2


def test_stage3_beats_take_the_degraded_spatial_path() -> None:
    graph = translate_stage3(FIXTURE_SANDBOX, _stage1())

    assert [beat.beat_id for beat in graph.beats] == [
        "beat_scene_1_01",
        "beat_scene_2_01",
    ]
    assert all(beat.act.status == "failed" for beat in graph.beats)
    assert all(not beat.act.lines for beat in graph.beats)
    assert graph.spatial_world.status == "failed"
    assert set(graph.spatial_world.construct_ref_map) == {"loc_1"}
    assert graph.spatial_world.construct_ref_map["loc_1"].status == "failed"
    assert all(location.camera_views for location in graph.locations)

    assert graph.frames == []
    assert all(not beat.timeline_slot.frame_ids for beat in graph.beats)

    beat_1, beat_2 = graph.beats
    assert beat_1.time_of_day == "dusk"
    assert "harbor horns" in beat_1.atmosphere
    assert "gulls" in beat_2.atmosphere.lower()
    assert beat_1.dialogue_ids == ["dlg_001"]
    assert beat_2.dialogue_ids == ["dlg_002", "dlg_003"]
    assert {binding.entity_id for binding in beat_1.cast_states} == {"cast_1", "cast_2"}
    cast_bindings = {binding.entity_id: binding for binding in beat_1.cast_states}
    assert cast_bindings["cast_1"].state_id == "state_1"
    assert cast_bindings["cast_1"].age_id == "age_1"
    assert cast_bindings["cast_2"].state_id == "state_1"
    assert cast_bindings["cast_2"].age_id == "age_2"
    assert [binding.state_id for binding in beat_2.prop_states] == ["state_2"]
    assert all(not beat.timeline_slot.frame_ids for beat in graph.beats)
    assert beat_1.initial_action.startswith("Marco knocks")
    assert beat_1.resolving_action.startswith("Marco links")


def test_stage3_translation_is_idempotent() -> None:
    first = translate_stage3(FIXTURE_SANDBOX, _stage1())
    second = translate_stage3(FIXTURE_SANDBOX, _stage1())
    assert first.content_hash == second.content_hash


def test_write_graph_output_revalidates(tmp_path: Path) -> None:
    project_dir = tmp_path / "proj"
    graph = translate_stage3(FIXTURE_SANDBOX, _stage1())

    graph_path = write_graph(project_dir, graph)

    assert graph_path == project_dir / "graph" / "narrative_graph.v5.json"
    reloaded = NarrativeGraphV5.model_validate_json(
        graph_path.read_text(encoding="utf-8")
    )
    assert reloaded.content_hash == graph.content_hash
    assert stamp_content_hash(reloaded).content_hash == graph.content_hash
    assert not list(graph_path.parent.glob("*.tmp"))


def test_translated_graph_passes_evidence_phase_checks(tmp_path: Path) -> None:
    project_dir = tmp_path / "proj"
    source_dir = project_dir / "source_files"
    source_dir.mkdir(parents=True)

    stage1 = _stage1()
    (source_dir / "source_freeze.v1.json").write_text(
        json.dumps(
            {
                "schemaVersion": 1,
                "frozenAt": "2026-07-18T16:00:00+00:00",
                "sources": [
                    {
                        "sourcePath": "source_files/short_story.txt",
                        "document_id": stage1.sources[0].document_id,
                        "original_sha256": stage1.sources[0].original_sha256,
                        "normalized_sha256": stage1.sources[0].normalized_sha256,
                    }
                ],
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    write_graph(project_dir, stage1)
    # Pure translate fixtures do not run SA LLMs; stub usage so phase-1
    # observability evidence still has an artifact to inspect.
    usage_dir = project_dir / "story_atom" / "blue_door_fixture"
    usage_dir.mkdir(parents=True, exist_ok=True)
    (usage_dir / "usage.json").write_text(
        json.dumps({"calls": [], "source": "fixture_stub"}), encoding="utf-8"
    )
    for phase in (0, 1):
        checks = validate_phase(project_dir, phase)
        failed = [item for item in checks if item["status"] != "passed"]
        assert not failed, failed

    stage3 = translate_stage3(FIXTURE_SANDBOX, stage1)
    write_graph(project_dir, stage3)
    report_path = write_spatial_degraded_report(project_dir, stage3)
    assert report_path.is_file()
    payload = json.loads(report_path.read_text(encoding="utf-8"))
    assert payload["mode"] == "description_fallback"
    assert payload["locationIds"] == ["loc_1"]

    for phase in (0, 1, 2, 3):
        checks = validate_phase(project_dir, phase)
        failed = [item for item in checks if item["status"] != "passed"]
        assert not failed, (phase, failed)

    stage4 = translate_stage4(FIXTURE_SANDBOX, stage3)
    assert len(stage4.frames) == 3
    # Single SA event frames — never synthesize six-camera mechanical slots.
    assert all(frame.camera is None for frame in stage4.frames)
    assert all(frame.camera_ordinal is None for frame in stage4.frames)
    assert all(frame.image_prompt for frame in stage4.frames)
    assert any(frame.authored_camera.angle for frame in stage4.frames)
    assert any(frame.cast_blocking for frame in stage4.frames)
    first = stage4.frames[0]
    assert first.cast_blocking
    assert first.cast_blocking[0].cast_id.startswith("cast_")
    assert first.cast_blocking[0].ground_depth or first.cast_blocking[0].action
    assert first.time_of_day_note
    # Atmosphere is beat-authored; frames inherit when the shot omits it.
    beat_for_first = next(b for b in stage4.beats if b.beat_id == first.beat_id)
    assert beat_for_first.atmosphere
    assert first.atmosphere == beat_for_first.atmosphere
    assert "harbor" in first.atmosphere.lower() or "rain" in first.atmosphere.lower()
    write_graph(project_dir, stage4)
    checks = validate_phase(project_dir, 4)
    failed = [item for item in checks if item["status"] != "passed"]
    assert not failed, (4, failed)
