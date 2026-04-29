from __future__ import annotations

import json
from pathlib import Path

from graph.scene_pack_builder import build_scene_packs


SKELETON = """\
///CAST: id=cast_mei | name=Mei Tan
///LOCATION: id=loc_library | name=Old Library | type=interior
///PROP: id=prop_letter | name=Sealed Letter
///SCENE: id=scene_01 | title=The Letter | location=loc_library | time_of_day=night | cast=cast_mei | props=prop_letter | mood=tense | pacing=slow
Mei finds the letter between two ledgers.
///SCENE_STAGING: id=scene_01 | start: cast_mei=frame_left,prop_letter,profile_right,downward | prop_letter=frame_center | mid: cast_mei=frame_center,camera,toward_camera,forward | end: cast_mei=frame_right,distance,profile_left,upward
///DLG: speaker=cast_mei | gist=This seal should have been destroyed.
///SCENE: id=scene_02 | title=The Door | location=loc_library | time_of_day=night | cast=cast_mei | props=prop_letter | mood=urgent | pacing=fast
The east door opens by itself.
///SCENE_STAGING: id=scene_02 | start: cast_mei=frame_center,distance,toward_camera,forward | mid: cast_mei=frame_right,distance,profile_left,glancing_left | end: cast_mei=frame_left,camera,toward_camera,forward
///DLG: speaker=cast_mei | gist=Who is there?
"""


def test_build_scene_packs_writes_per_scene_contracts(tmp_path: Path) -> None:
    project_dir = tmp_path
    creative_dir = project_dir / "creative_output"
    source_dir = project_dir / "source_files"
    creative_dir.mkdir()
    source_dir.mkdir()
    (creative_dir / "outline_skeleton.md").write_text(SKELETON, encoding="utf-8")
    (source_dir / "onboarding_config.json").write_text(json.dumps({"frameBudget": 10}), encoding="utf-8")
    (source_dir / "scene_map.json").write_text(
        json.dumps({"scenes": [{"scene_number": 1, "frame_budget": 6}, {"scene_number": 2, "frame_budget": 4}]}),
        encoding="utf-8",
    )

    written = build_scene_packs(project_dir)

    assert written == {"scene_01": "scene_packs/scene_01", "scene_02": "scene_packs/scene_02"}
    contract = json.loads((project_dir / "scene_packs" / "scene_01" / "scene_contract.json").read_text(encoding="utf-8"))
    staging = json.loads((project_dir / "scene_packs" / "scene_01" / "staging_sequence.json").read_text(encoding="utf-8"))
    dialogue = json.loads((project_dir / "scene_packs" / "scene_01" / "dialogue_by_speaker.json").read_text(encoding="utf-8"))
    manifest = json.loads((project_dir / "scene_packs" / "manifest.json").read_text(encoding="utf-8"))

    assert contract["frame_budget"] == 6
    assert contract["framing_tiers"] == {"beginning": "start", "mid": "mid", "end": "end"}
    assert contract["position_block_plan"]["cast_position_block"]["required_fields"] == [
        "cast_id",
        "active_state_tag",
        "screen_position",
        "facing_direction",
        "head_direction",
        "looking_at",
        "action",
    ]
    assert staging["beats"]["start"]["cast_positions"]["cast_mei"] == "frame_left"
    assert dialogue["cast_mei"] == ["This seal should have been destroyed."]
    assert manifest["scene_count"] == 2
