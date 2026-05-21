from __future__ import annotations

from pathlib import Path
from typing import Any, NoReturn

import pytest

from pipeline.graph.dsl.schema import (
    BeatSensitivityPack,
    BeatWriterSection,
    FrameSensitivityPack,
    ShotDescriptionSection,
)
from pipeline.morpheus_pipeline.execution import (
    MorpheusPhaseResult,
    _merge_beat_output,
    _merge_frame_output,
    _parse_bundle,
)
from pipeline.phases.phase_3_graph import Phase3GraphContext, run_phase_3_graph


class FakeTimer:
    def elapsed_str(self) -> str:
        return "0.3s"


def _fail(message: str) -> NoReturn:
    raise RuntimeError(message)


def _context(tmp_path: Path, calls: list[Any]) -> Phase3GraphContext:
    return Phase3GraphContext(
        project_dir=tmp_path,
        phase_timers={},
        rebuild_graph=False,
        run_legacy_graphing=lambda dry_run, timers: calls.append(("legacy_graphing", dry_run, timers)),
        timer_factory=FakeTimer,
        graph_store_factory=lambda base: None,
        text_sources_newer_than_graph=lambda base: (False, base / "source_files/source.txt", 0.0, 0.0),
        simplified_contract_gaps=lambda base, graph: [],
        ensure_project_cover_art=lambda base, **kwargs: calls.append(("ensure_cover", base, kwargs)),
        advance_phase=lambda completed, next_phase, dry_run: calls.append(("advance_phase", completed, next_phase, dry_run)),
        emit_substage=lambda **kwargs: calls.append(("emit_substage", kwargs)),
        log=lambda *args: calls.append(("log", *args)),
        log_header=lambda message: calls.append(("log_header", message)),
        log_ok=lambda message: calls.append(("log_ok", message)),
        log_warn=lambda message: calls.append(("log_warn", message)),
        save_phase_report=lambda phase, timer, agent, result, files: calls.append(
            ("save_phase_report", phase, agent, len(files))
        ),
        block_phase=lambda phase, reason, details, dry_run: calls.append(("block_phase", phase, reason, details, dry_run)),
        fail=_fail,
    )


def test_run_phase_3_graph_dry_run_advances_without_agent(tmp_path: Path) -> None:
    calls: list[Any] = []
    context = _context(tmp_path, calls)

    run_phase_3_graph(context, dry_run=True)

    assert context.phase_timers["phase_3"].elapsed_str() == "0.3s"
    assert ("advance_phase", 3, 4, True) in calls
    assert not any(call[0] == "legacy_graphing" for call in calls)


def test_run_phase_3_graph_runs_morpheus_and_advances(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[Any] = []

    def fake_run(base: Path) -> MorpheusPhaseResult:
        calls.append(("morpheus_phase_3", base))
        return MorpheusPhaseResult(3, "morpheus_agent_graph", [base / "graph/narrative_graph.json"], "graph ok")

    monkeypatch.setattr("pipeline.morpheus_pipeline.execution.run_phase_3_graph", fake_run)

    run_phase_3_graph(_context(tmp_path, calls), dry_run=False)

    assert ("morpheus_phase_3", tmp_path) in calls
    assert ("save_phase_report", 3, "morpheus_agent_graph", 1) in calls
    assert ("advance_phase", 3, 4, False) in calls
    assert not any(call[0] == "legacy_graphing" for call in calls)


def test_run_phase_3_graph_blocks_on_morpheus_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[Any] = []

    def fake_run(_base: Path) -> MorpheusPhaseResult:
        raise ValueError("bad graph")

    monkeypatch.setattr("pipeline.morpheus_pipeline.execution.run_phase_3_graph", fake_run)

    with pytest.raises(RuntimeError, match="Morpheus Phase 3 failed"):
        run_phase_3_graph(_context(tmp_path, calls), dry_run=False)

    assert any(call[0] == "block_phase" and call[2] == "morpheus_agent_graph_failed" for call in calls)


def test_parse_bundle_normalizes_duplicate_beat_ids_across_scenes() -> None:
    bundle = _parse_bundle(
        story_dsl="""///SCENE_1
/:scene_id_SCENE_1
//:BEAT_1
/:event_first discovery
///
///SCENE_2
/:scene_id_SCENE_2
//:BEAT_1
/:event_second discovery
///
"""
    )

    assert [beat.beat_id for beat in bundle.scenes["SCENE_1"].beats] == ["SCENE_1_BEAT_1"]
    assert [beat.beat_id for beat in bundle.scenes["SCENE_2"].beats] == ["SCENE_2_BEAT_1"]


def test_merge_beat_output_accepts_nested_pack_sections() -> None:
    pack, _prose = _merge_beat_output(
        text="""///BEAT_SENSITIVITY_PACK
//:SCENE_1
/::LOCATION_TRACKER
/:sub_location_main_room
/:cast_facing_end_east
/:visible_direction_east
/:spatial_relation_1_cartographer_at_table
/:to_prev_beat_none
///
""",
        beat_id="BEAT_1",
        pack=BeatSensitivityPack(),
        required_agent="location_tracker",
    )

    assert pack.beat_id == "BEAT_1"
    assert pack.location_tracker.final_sub_location == "main_room"
    assert pack.location_tracker.final_facing == "east"
    assert pack.location_tracker.visible_direction_chosen == "east"
    assert pack.location_tracker.spatial_relations == ["cartographer_at_table"]


def test_merge_frame_output_accepts_nested_pack_sections() -> None:
    pack, _blocking, shot_description = _merge_frame_output(
        text="""///FRAME_SENSITIVITY_PACK
//:BEAT_1
/::SHOT_DESCRIPTION
/:camera_intent_close on glowing map
/:delta_summary_establishes the discovery
/:to_prev_frame_none
///
""",
        frame_id="f_001",
        pack=FrameSensitivityPack(),
        required_agent="shot_description",
    )

    assert pack.frame_id == "f_001"
    assert pack.shot_description.camera_intent == "close on glowing map"
    assert pack.shot_description.delta_summary == "establishes the discovery"
    assert shot_description == ""


def test_merge_frame_output_accepts_single_colon_pack_update_header() -> None:
    pack, blocking, _shot_description = _merge_frame_output(
        text=""":FRAME_SENSITIVITY_PACK_UPDATE
//:SHOT_DESCRIPTION
/:camera_intent_cartographer faces the glowing map
/:delta_summary_none
/::BLOCKING
/:frame_position_center
/:distance_medium
/:action_stands facing east
/:facing_east
/:pose_standing
/:general_base wardrobe
///
:PREV_FRAME_DIRECTIVE
/:to_prev_frame_none
///
""",
        frame_id="f_001",
        pack=FrameSensitivityPack(),
        required_agent="blocking_agent",
    )

    assert pack.frame_id == "f_001"
    assert pack.shot_description.camera_intent == "cartographer faces the glowing map"
    assert pack.blocking.to_prev_frame_directive_kind == "none"
    assert blocking == {}


def test_merge_beat_output_accepts_direct_level_three_pack_section() -> None:
    pack, _prose = _merge_beat_output(
        text="""///BEAT_SENSITIVITY_PACK
/::STATE_MANAGER
/:final_states_summary_cartographer realizes the map changed
/:state_transitions_base_to_realization
/:to_prev_beat_none
///
""",
        beat_id="BEAT_1",
        pack=BeatSensitivityPack(),
        required_agent="state_manager",
    )

    assert pack.state_manager.final_states_summary == "cartographer realizes the map changed"
    assert pack.state_manager.state_transitions == "base_to_realization"


def test_merge_beat_output_accepts_top_level_agent_section_with_l2_fields() -> None:
    pack, _prose = _merge_beat_output(
        text="""///LOCATION_TRACKER
//:final_sub_location_main_room
//:final_facing_start_east
//:visible_direction_chosen_east
//:transition_during_beat_none
/:spatial_relation_cartographer_at_table
/:to_prev_beat_set_final_sub_location_to_main_room
/:to_prev_beat_directive_kind_alignment
///
""",
        beat_id="BEAT_2",
        pack=BeatSensitivityPack(),
        required_agent="location_tracker",
    )

    assert pack.location_tracker.final_sub_location == "main_room"
    assert pack.location_tracker.final_facing == "east"
    assert pack.location_tracker.visible_direction_chosen == "east"
    assert pack.location_tracker.spatial_relations == ["cartographer_at_table"]
    assert pack.location_tracker.to_prev_beat_directive_kind == "alignment"


def test_merge_beat_output_accepts_agent_section_nested_under_delta_wrapper() -> None:
    pack, _prose = _merge_beat_output(
        text="""///STATE_DELTA_CARTOGRAPHER
//:STATE_REALIZATION
/:condition_stunned
/:to_prev_beat_none
///
//::STATE_MANAGER
/:final_states_summary_cartographer_realization
/:state_transitions_base_to_realization
/:to_next_beat_none
/:to_prev_beat_directive_kind_none
///
""",
        beat_id="BEAT_2",
        pack=BeatSensitivityPack(),
        required_agent="state_manager",
    )

    assert pack.state_manager.final_states_summary == "cartographer_realization"
    assert pack.state_manager.state_transitions == "base_to_realization"


def test_merge_beat_output_accepts_bare_double_colon_agent_header() -> None:
    pack, _prose = _merge_beat_output(
        text="""///STATE_DELTA_CARTOGRAPHER
//:STATE_REALIZATION
/:condition_stunned
///
::STATE_MANAGER
/:final_states_summary_cartographer_realization
/:state_transitions_base_to_realization
/:to_prev_beat_none
/:to_prev_beat_directive_kind_none
///
""",
        beat_id="BEAT_2",
        pack=BeatSensitivityPack(),
        required_agent="state_manager",
    )

    assert pack.state_manager.final_states_summary == "cartographer_realization"
    assert pack.state_manager.state_transitions == "base_to_realization"


def test_merge_beat_output_accepts_unchanged_required_section() -> None:
    existing = BeatSensitivityPack(
        beat_id="BEAT_2",
        beat_writer=BeatWriterSection(
            summary_of_action="cartographer finds glowing map",
            unresolved_threads="city shifted overnight",
            mood_at_end="stunned",
            to_next_beat_kind="none",
            to_prev_beat_directive_kind="executed",
            to_self_next_pass_kind="none",
            to_frame_agents_kind="confirmation",
        ),
    )

    pack, _prose = _merge_beat_output(
        text="""///BEAT_SENSITIVITY_PACK
/::BEAT_WRITER
/:summary_of_action_cartographer finds glowing map
/:unresolved_threads_city shifted overnight
/:mood_at_end_stunned
/:to_next_beat_kind_none
/:to_prev_beat_directive_kind_executed
/:to_self_next_pass_kind_none
/:to_frame_agents_kind_confirmation
///
""",
        beat_id="BEAT_2",
        pack=existing,
        required_agent="beat_writer",
    )

    assert pack.beat_writer.summary_of_action == "cartographer finds glowing map"


def test_merge_frame_output_accepts_unchanged_required_section() -> None:
    existing = FrameSensitivityPack(
        frame_id="f_001",
        shot_description=ShotDescriptionSection(
            camera_intent="close on glowing map",
            delta_summary="establishes the discovery",
            to_next_frame_kind="none",
            to_prev_frame_directive_kind="none",
            to_self_next_pass_kind="none",
        ),
    )

    pack, _blocking, _shot_description = _merge_frame_output(
        text="""///FRAME_SENSITIVITY_PACK
/::SHOT_DESCRIPTION
/:camera_intent_close on glowing map
/:delta_summary_establishes the discovery
/:to_next_frame_kind_none
/:to_prev_frame_directive_kind_none
/:to_self_next_pass_kind_none
///
""",
        frame_id="f_001",
        pack=existing,
        required_agent="shot_description",
    )

    assert pack.shot_description.delta_summary == "establishes the discovery"
