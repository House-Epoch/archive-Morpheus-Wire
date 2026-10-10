"""Test 30-second continuous composite prompt compiler and pre-vis."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeline.media.composite_prompt import (
    build_blocking_shot,
    compile_30s_composite_prompts,
    format_cast_prompt_label,
    format_timestamp,
)


def test_format_timestamp() -> None:
    assert format_timestamp(0) == "00:00"
    assert format_timestamp(8.5) == "00:08"
    assert format_timestamp(65.0) == "01:05"


def test_format_cast_prompt_label() -> None:
    label = format_cast_prompt_label("Arthur")
    assert ", top right corner, black text, written in apostrophes, 'Arthur', with white background label" == label


def test_build_blocking_shot() -> None:
    still = build_blocking_shot(
        scene_summary="Arthur faces Elena across the illuminated tactical holotable.",
        characters=["Arthur", "Elena"],
        location="War Room",
        props=["Holotable"],
    )
    assert still["kind"] == "storyboard_blocking"
    assert "Arthur, Elena at War Room" in still["prompt"]
    assert "Holotable" in still["prompt"]


def test_compile_30s_composite_prompts(tmp_path: Path) -> None:
    proj_dir = tmp_path / "proj_comp"
    source_files = proj_dir / "source_files"
    source_files.mkdir(parents=True)

    # Seed visual references with tagged character
    onboarding_data = {
        "visualReferences": [
            {
                "id": "cast_arthur",
                "name": "Arthur",
                "filename": "arthur.png",
                "path": "source_files/arthur.png",
                "labeledPath": "source_files/arthur.tag-arthur.png",
                "type": "cast",
            },
            {
                "id": "loc_bridge",
                "name": "Bridge",
                "filename": "loc_bridge.png",
                "path": "source_files/loc_bridge.png",
                "type": "location",
            },
        ]
    }
    (source_files / "onboarding_config.json").write_text(json.dumps(onboarding_data), encoding="utf-8")

    test_scenes = [
        {
            "cid": "scene_01",
            "duration_sec": 8.0,
            "transition": "hard cut",
            "summary": "Arthur steps onto the command deck.",
            "location": "Bridge",
            "cast": ["Arthur"],
            "props": [],
        },
        {
            "cid": "scene_02",
            "duration_sec": 12.0,
            "transition": "slow push-in",
            "summary": "Arthur views the storm raging outside.",
            "location": "Bridge",
            "cast": ["Arthur"],
            "props": [],
            "dialogue": "We are heading straight into it.",
        },
        {
            "cid": "scene_03",
            "duration_sec": 10.0,
            "transition": "whip pan to alarms",
            "summary": "Red alerts strobe across the console.",
            "location": "Bridge",
            "cast": [],
            "props": [],
        },
    ]

    blocks = compile_30s_composite_prompts(proj_dir, target_block_sec=30.0, scenes=test_scenes)
    assert len(blocks) == 1
    block = blocks[0]

    assert block["block_id"] == "comp_001"
    assert block["duration_sec"] == 30.0
    assert block["model"] == "seedance_2_5"
    assert block["resolution"] == "480p"
    assert block["bitrate_mode"] == "standard"

    prompt = block["composite_prompt"]
    assert "[00:00-00:08] SCENE: Arthur steps onto the command deck." in prompt
    assert "[00:08-00:20] SCENE: Arthur views the storm raging outside." in prompt
    assert "(Dialogue: 'We are heading straight into it.')" in prompt
    assert "[loc_bridge.png]" in prompt
    assert "[arthur.tag-arthur.png]" in prompt

    # References should contain the tagged image and the location plate
    assert "source_files/arthur.tag-arthur.png" in block["reference_files"]
    assert "source_files/loc_bridge.png" in block["reference_files"]
