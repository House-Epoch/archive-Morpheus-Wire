from __future__ import annotations

from pathlib import Path

from graph.prose_schema_counterwave import (
    _extract_primary_dialogue_lines,
    apply_phase2_schema_counter_repairs,
    collect_phase2_schema_counter_signals,
)


def test_counterwave_requires_visible_cast_contract_bundle(tmp_path: Path) -> None:
    creative_dir = tmp_path / "creative_output"
    creative_dir.mkdir(parents=True)
    (creative_dir / "outline_skeleton.md").write_text(
        "///CAST: id=cast_mei | name=Mei\n"
        "///LOCATION: id=loc_room | name=Room\n",
        encoding="utf-8",
    )
    (creative_dir / "creative_output.md").write_text(
        "///SCENE: id=scene_01 | title=One | location=loc_room | cast=cast_mei\n"
        "/// cast:Mei | cam:north | looking_at:Mei=window | facing_towards:Mei=profile_left | eye_direction:Mei=forward\n"
        "Mei looks toward the window.\n"
        "///FRAME_CONTRACT: scene_id=scene_01 | local_frame=1\n"
        "| action_summary: Mei looks toward the window.\n"
        "| video_optimized_prompt_block: Mei stands in the room looking toward the window.\n"
        "| visual_flow_element: establishment\n"
        "| emotional_arc: static\n"
        "| composition.shot: medium\n"
        "| composition.angle: eye_level\n"
        "| composition.movement: static\n"
        "| composition.focus: character\n"
        "| environment.lighting.direction: ambient\n"
        "| environment.lighting.quality: soft\n"
        "| directing.dramatic_purpose: establish\n"
        "| directing.beat_turn: Mei is established.\n"
        "| directing.pov_owner: audience\n",
        encoding="utf-8",
    )

    signals = collect_phase2_schema_counter_signals(tmp_path)

    assert any(signal.issue_type == "missing_visible_cast_contract" for signal in signals)


def test_counterwave_accepts_complete_visible_cast_contract_bundle(tmp_path: Path) -> None:
    creative_dir = tmp_path / "creative_output"
    creative_dir.mkdir(parents=True)
    (creative_dir / "outline_skeleton.md").write_text(
        "///CAST: id=cast_mei | name=Mei\n"
        "///LOCATION: id=loc_room | name=Room\n",
        encoding="utf-8",
    )
    (creative_dir / "creative_output.md").write_text(
        "///SCENE: id=scene_01 | title=One | location=loc_room | cast=cast_mei\n"
        "/// cast:Mei | cam:north | looking_at:Mei=window | facing_towards:Mei=profile_left | eye_direction:Mei=forward\n"
        "Mei looks toward the window.\n"
        "///FRAME_CONTRACT: scene_id=scene_01 | local_frame=1\n"
        "| action_summary: Mei looks toward the window.\n"
        "| video_optimized_prompt_block: Mei stands in the room looking toward the window.\n"
        "| suggested_duration: 4\n"
        "| visual_flow_element: establishment\n"
        "| emotional_arc: static\n"
        "| composition.shot: medium\n"
        "| composition.angle: eye_level\n"
        "| composition.movement: static\n"
        "| composition.focus: character\n"
        "| environment.lighting.direction: ambient\n"
        "| environment.lighting.quality: soft\n"
        "| environment.atmosphere.ambient_motion: curtain_sway\n"
        "| background.visible_description: window wall behind Mei\n"
        "| background.background_action: curtains shift slightly\n"
        "| background.depth_layers: window, Mei, room\n"
        "| directing.dramatic_purpose: establish\n"
        "| directing.beat_turn: Mei is established.\n"
        "| directing.pov_owner: audience\n"
        "| directing.viewer_knowledge_delta: Mei is alone in the room.\n"
        "| directing.tension_source: quiet uncertainty at the window\n"
        "| directing.camera_motivation: hold on Mei to establish her attention\n"
        "| directing.movement_motivation: stillness emphasizes her focus\n"
        "| dialogue.coverage: none\n"
        "| cast.cast_mei.screen_position: frame_center\n"
        "| cast.cast_mei.looking_at: window\n"
        "| cast.cast_mei.facing_direction: profile_left\n"
        "| cast.cast_mei.eye_direction: forward\n"
        "| cast.cast_mei.emotion: focused\n"
        "| cast.cast_mei.posture: standing\n",
        encoding="utf-8",
    )

    signals = collect_phase2_schema_counter_signals(tmp_path)

    assert signals == []


def test_counterwave_flags_listener_frame_too_short_for_anchored_dialogue(tmp_path: Path) -> None:
    creative_dir = tmp_path / "creative_output"
    creative_dir.mkdir(parents=True)
    (creative_dir / "outline_skeleton.md").write_text(
        "///CAST: id=cast_mei | name=Mei\n"
        "///CAST: id=cast_ren | name=Ren\n"
        "///LOCATION: id=loc_room | name=Room\n",
        encoding="utf-8",
    )
    (creative_dir / "creative_output.md").write_text(
        "///SCENE: id=scene_01 | title=One | location=loc_room | cast=cast_mei,cast_ren | mood=quiet | pacing=slow\n"
        "/// cast:Mei,Ren | cam:north | looking_at:Mei=Ren,Ren=Mei | facing_towards:Mei=profile_right,Ren=profile_left | eye_direction:Mei=forward,Ren=forward\n"
        "Mei waits for Ren to answer.\n"
        "///FRAME_CONTRACT: scene_id=scene_01 | local_frame=1\n"
        "| action_summary: Mei waits for Ren to answer.\n"
        "| video_optimized_prompt_block: Mei and Ren wait in the room.\n"
        "| suggested_duration: 2\n"
        "| visual_flow_element: reaction\n"
        "| emotional_arc: static\n"
        "| composition.shot: medium_two_shot\n"
        "| composition.angle: eye_level\n"
        "| composition.movement: static\n"
        "| composition.focus: relationship\n"
        "| environment.lighting.direction: ambient\n"
        "| environment.lighting.quality: soft\n"
        "| environment.atmosphere.ambient_motion: curtain_sway\n"
        "| background.visible_description: window wall behind them\n"
        "| background.background_action: curtains shift slightly\n"
        "| background.depth_layers: window, Mei and Ren, room\n"
        "| directing.dramatic_purpose: reaction\n"
        "| directing.beat_turn: Mei absorbs Ren's answer.\n"
        "| directing.pov_owner: cast_mei\n"
        "| directing.viewer_knowledge_delta: Mei needs Ren's answer.\n"
        "| directing.tension_source: uncertainty between them\n"
        "| directing.camera_motivation: hold both faces for the answer\n"
        "| directing.movement_motivation: stillness keeps focus on listening\n"
        "| directing.power_dynamic: Ren has the withheld answer while Mei waits.\n"
        "| directing.reaction_target: Ren's answer\n"
        "| dialogue.coverage: listener\n"
        "| dialogue.coverage_anchor: next\n"
        "| cast.cast_mei.screen_position: frame_left\n"
        "| cast.cast_mei.looking_at: cast_ren\n"
        "| cast.cast_mei.facing_direction: profile_right\n"
        "| cast.cast_mei.eye_direction: forward\n"
        "| cast.cast_mei.emotion: focused\n"
        "| cast.cast_mei.posture: standing\n"
        "| cast.cast_ren.screen_position: frame_right\n"
        "| cast.cast_ren.looking_at: cast_mei\n"
        "| cast.cast_ren.facing_direction: profile_left\n"
        "| cast.cast_ren.eye_direction: forward\n"
        "| cast.cast_ren.emotion: tense\n"
        "| cast.cast_ren.posture: standing\n"
        "/// cast:Mei,Ren | cam:south | looking_at:Mei=Ren,Ren=Mei | facing_towards:Mei=profile_right,Ren=profile_left | eye_direction:Mei=forward,Ren=forward | dlg\n"
        "Ren answers carefully.\n\n"
        "REN\n"
        "    I saw the signal cross the window, then vanish behind the old tower before anyone else could move.\n"
        "///FRAME_CONTRACT: scene_id=scene_01 | local_frame=2\n"
        "| action_summary: Ren gives Mei the answer.\n"
        "| video_optimized_prompt_block: Ren answers Mei in the room.\n"
        "| suggested_duration: 10\n"
        "| visual_flow_element: dialogue\n"
        "| emotional_arc: rising\n"
        "| composition.shot: medium_two_shot\n"
        "| composition.angle: eye_level\n"
        "| composition.movement: static\n"
        "| composition.focus: relationship\n"
        "| environment.lighting.direction: ambient\n"
        "| environment.lighting.quality: soft\n"
        "| environment.atmosphere.ambient_motion: curtain_sway\n"
        "| background.visible_description: window wall behind them\n"
        "| background.background_action: curtains shift slightly\n"
        "| background.depth_layers: window, Mei and Ren, room\n"
        "| directing.dramatic_purpose: tension\n"
        "| directing.beat_turn: Ren gives the answer.\n"
        "| directing.pov_owner: cast_mei\n"
        "| directing.viewer_knowledge_delta: Ren saw the signal.\n"
        "| directing.tension_source: the vanished signal\n"
        "| directing.camera_motivation: hold both faces for the answer\n"
        "| directing.movement_motivation: stillness keeps focus on dialogue\n"
        "| directing.power_dynamic: Ren holds attention by revealing the answer.\n"
        "| dialogue.coverage: primary\n"
        "| cast.cast_mei.screen_position: frame_left\n"
        "| cast.cast_mei.looking_at: cast_ren\n"
        "| cast.cast_mei.facing_direction: profile_right\n"
        "| cast.cast_mei.eye_direction: forward\n"
        "| cast.cast_mei.emotion: focused\n"
        "| cast.cast_mei.posture: standing\n"
        "| cast.cast_ren.screen_position: frame_right\n"
        "| cast.cast_ren.looking_at: cast_mei\n"
        "| cast.cast_ren.facing_direction: profile_left\n"
        "| cast.cast_ren.eye_direction: forward\n"
        "| cast.cast_ren.emotion: tense\n"
        "| cast.cast_ren.posture: standing\n",
        encoding="utf-8",
    )

    scenes_dir = creative_dir / "scenes"
    scenes_dir.mkdir()
    (scenes_dir / "scene_01_draft.md").write_text(
        (creative_dir / "creative_output.md").read_text(encoding="utf-8"),
        encoding="utf-8",
    )

    signals = collect_phase2_schema_counter_signals(tmp_path)

    assert any(signal.issue_type == "dialogue_coverage_duration_too_short" for signal in signals)

    repaired = apply_phase2_schema_counter_repairs(tmp_path, signals)
    repaired_text = (creative_dir / "scenes" / "scene_01_draft.md").read_text(encoding="utf-8")
    assert repaired
    assert "| suggested_duration: 10" in repaired_text


def test_counterwave_flags_multiple_primary_dialogue_turns_in_one_frame(tmp_path: Path) -> None:
    creative_dir = tmp_path / "creative_output"
    creative_dir.mkdir(parents=True)
    (creative_dir / "outline_skeleton.md").write_text(
        "///CAST: id=cast_mei | name=Mei\n"
        "///CAST: id=cast_ren | name=Ren\n"
        "///LOCATION: id=loc_room | name=Room\n",
        encoding="utf-8",
    )
    (creative_dir / "creative_output.md").write_text(
        "///SCENE: id=scene_01 | title=One | location=loc_room | cast=cast_mei,cast_ren\n"
        "/// cast:Mei,Ren | cam:north | looking_at:Mei=Ren,Ren=Mei | facing_towards:Mei=profile_right,Ren=profile_left | eye_direction:Mei=forward,Ren=forward | dlg\n"
        "Mei and Ren speak across the room.\n\n"
        "MEI\n"
        "    Did you see the signal?\n\n"
        "REN\n"
        "    I saw it vanish behind the tower.\n"
        "///FRAME_CONTRACT: scene_id=scene_01 | local_frame=1\n"
        "| action_summary: Mei and Ren exchange signal details.\n"
        "| video_optimized_prompt_block: Mei and Ren face each other in the room.\n"
        "| suggested_duration: 8\n"
        "| visual_flow_element: dialogue\n"
        "| emotional_arc: rising\n"
        "| composition.shot: medium_two_shot\n"
        "| composition.angle: eye_level\n"
        "| composition.movement: static\n"
        "| composition.focus: relationship\n"
        "| environment.lighting.direction: ambient\n"
        "| environment.lighting.quality: soft\n"
        "| environment.atmosphere.ambient_motion: curtain_sway\n"
        "| background.visible_description: window wall behind them\n"
        "| background.background_action: curtains shift slightly\n"
        "| background.depth_layers: window, Mei and Ren, room\n"
        "| directing.dramatic_purpose: reveal\n"
        "| directing.beat_turn: Ren confirms the signal.\n"
        "| directing.pov_owner: audience\n"
        "| directing.viewer_knowledge_delta: Ren saw the signal vanish.\n"
        "| directing.tension_source: the vanished signal\n"
        "| directing.camera_motivation: hold both faces during the exchange\n"
        "| directing.movement_motivation: stillness keeps focus on dialogue\n"
        "| directing.power_dynamic: Mei asks while Ren holds the answer.\n"
        "| dialogue.coverage: primary\n"
        "| cast.cast_mei.screen_position: frame_left\n"
        "| cast.cast_mei.looking_at: cast_ren\n"
        "| cast.cast_mei.facing_direction: profile_right\n"
        "| cast.cast_mei.eye_direction: forward\n"
        "| cast.cast_mei.emotion: focused\n"
        "| cast.cast_mei.posture: standing\n"
        "| cast.cast_ren.screen_position: frame_right\n"
        "| cast.cast_ren.looking_at: cast_mei\n"
        "| cast.cast_ren.facing_direction: profile_left\n"
        "| cast.cast_ren.eye_direction: forward\n"
        "| cast.cast_ren.emotion: tense\n"
        "| cast.cast_ren.posture: standing\n",
        encoding="utf-8",
    )

    signals = collect_phase2_schema_counter_signals(tmp_path)

    assert any(signal.issue_type == "multiple_primary_dialogue_turns_in_frame" for signal in signals)


def test_dialogue_extractor_stops_before_unindented_visual_prose() -> None:
    lines = _extract_primary_dialogue_lines(
        "Lyra stops at the hatch.\n\n"
        "LYRON\n"
        "(urgent)\n"
        "    Abort the launch immediately!\n"
        "The pod shudders and starts moving.\n"
    )

    assert lines == ["Abort the launch immediately!"]


def test_counterwave_flags_high_tension_primary_pose_repetition(tmp_path: Path) -> None:
    creative_dir = tmp_path / "creative_output"
    creative_dir.mkdir(parents=True)
    (creative_dir / "outline_skeleton.md").write_text(
        "///CAST: id=cast_mei | name=Mei\n"
        "///LOCATION: id=loc_room | name=Room\n",
        encoding="utf-8",
    )
    (creative_dir / "creative_output.md").write_text(
        "///SCENE: id=scene_01 | title=Confrontation | location=loc_room | cast=cast_mei | mood=tense | pacing=tense\n"
        "/// cast:Mei | cam:north | looking_at:Mei=door | facing_towards:Mei=profile_right | eye_direction:Mei=forward\n"
        "Mei stands by the door.\n"
        "///FRAME_CONTRACT: scene_id=scene_01 | local_frame=1\n"
        "| action_summary: Mei stands by the door.\n"
        "| video_optimized_prompt_block: Mei stands by the door.\n"
        "| suggested_duration: 4\n"
        "| visual_flow_element: establishment\n"
        "| emotional_arc: rising\n"
        "| composition.shot: medium\n"
        "| composition.angle: eye_level\n"
        "| composition.movement: static\n"
        "| composition.focus: character\n"
        "| environment.lighting.direction: ambient\n"
        "| environment.lighting.quality: soft\n"
        "| environment.atmosphere.ambient_motion: curtain_sway\n"
        "| background.visible_description: door behind Mei\n"
        "| background.background_action: curtains shift slightly\n"
        "| background.depth_layers: door, Mei, room\n"
        "| directing.dramatic_purpose: tension\n"
        "| directing.beat_turn: Mei waits.\n"
        "| directing.pov_owner: cast_mei\n"
        "| directing.viewer_knowledge_delta: Mei is waiting.\n"
        "| directing.tension_source: threat outside the door\n"
        "| directing.camera_motivation: hold Mei by the door\n"
        "| directing.movement_motivation: stillness builds dread\n"
        "| dialogue.coverage: none\n"
        "| cast.cast_mei.screen_position: frame_center\n"
        "| cast.cast_mei.looking_at: door\n"
        "| cast.cast_mei.facing_direction: profile_right\n"
        "| cast.cast_mei.eye_direction: forward\n"
        "| cast.cast_mei.emotion: tense\n"
        "| cast.cast_mei.posture: standing\n"
        "/// cast:Mei | cam:south | looking_at:Mei=window | facing_towards:Mei=profile_right | eye_direction:Mei=forward\n"
        "Mei holds the same rigid stance by the window.\n"
        "///FRAME_CONTRACT: scene_id=scene_01 | local_frame=2\n"
        "| action_summary: Mei holds the same rigid stance by the window.\n"
        "| video_optimized_prompt_block: Mei holds the same rigid stance by the window.\n"
        "| suggested_duration: 4\n"
        "| visual_flow_element: reaction\n"
        "| emotional_arc: peak\n"
        "| composition.shot: medium\n"
        "| composition.angle: eye_level\n"
        "| composition.movement: static\n"
        "| composition.focus: character\n"
        "| environment.lighting.direction: ambient\n"
        "| environment.lighting.quality: soft\n"
        "| environment.atmosphere.ambient_motion: curtain_sway\n"
        "| background.visible_description: window behind Mei\n"
        "| background.background_action: curtains shift slightly\n"
        "| background.depth_layers: window, Mei, room\n"
        "| directing.dramatic_purpose: reaction\n"
        "| directing.beat_turn: Mei reacts without moving.\n"
        "| directing.pov_owner: cast_mei\n"
        "| directing.viewer_knowledge_delta: Mei remains trapped.\n"
        "| directing.tension_source: threat outside the room\n"
        "| directing.camera_motivation: repeat the held stance for pressure\n"
        "| directing.movement_motivation: stillness builds dread\n"
        "| directing.reaction_target: threat outside the room\n"
        "| dialogue.coverage: none\n"
        "| cast.cast_mei.screen_position: frame_center\n"
        "| cast.cast_mei.looking_at: window\n"
        "| cast.cast_mei.facing_direction: profile_right\n"
        "| cast.cast_mei.eye_direction: forward\n"
        "| cast.cast_mei.emotion: tense\n"
        "| cast.cast_mei.posture: standing\n",
        encoding="utf-8",
    )

    signals = collect_phase2_schema_counter_signals(tmp_path)

    assert any(signal.issue_type == "high_tension_pose_repetition" for signal in signals)
