"""The canonical-cleanup prompt's whitelist must cover the serializer dialect.

The cleanup agent rewrites malformed manifest blocks using "use ONLY these"
marker/field lists. If the serializers emit a marker or field the prompt does
not list, a compliant cleanup pass is being instructed to normalize current-
format data away (the 2026-07 review caught `//:Age`, `//:Species`,
`//:Landmark`, `/:summary`, `/:visuals`, `/:title`, and `/:cast_active_age`
all missing). This test derives the whitelist requirement FROM the serializers
so it tracks them automatically.
"""

from __future__ import annotations

import re
from pathlib import Path

from pipeline.manifest_language import (
    manifest_frame_batch_json_to_marker,
    manifest_skeleton_json_to_marker,
)

ROOT = Path(__file__).resolve().parents[1]
PROMPT = (ROOT / "agent_prompts" / "manifest_canonical_cleanup.md").read_text(encoding="utf-8")

_FULL_SKELETON = {
    "project": {
        "id": "p", "title": "t", "pipeline": "story_upload",
        "creative_freedom": "balanced", "dialogue_policy": "strict",
        "frame_budget": "12", "output_size": "1k", "media_style": "live_clear",
        "aspect_ratio": "16:9",
    },
    "world": {
        "era": "e", "description": "d", "culture": "c",
        "technology_level": "t", "architecture_style": "a", "visuals": "v",
        "principles": [{"id": "pr", "description": "d", "visuals": "v", "capabilities": "c"}],
        "species": [{"id": "sp", "anatomy": "a"}],
    },
    "visual": {"media_style": "live_clear", "style_prefix": "cinematic"},
    "cast": [{
        "id": "cast_a", "name": "A", "species": "human", "age": "30s",
        "gender": "f", "ethnicity": "e", "summary": "s", "description": "d",
        "head": {"eyes": "e", "hair": "h", "face": "f", "skin": "s"},
        "build": {"stature": "s", "upperbody": "u", "lowerbody": "l"},
        "ages": [{
            "parent_cast_id": "cast_a", "id": "default", "summary": "s",
            "owner": "", "height": "h", "build": "b", "hair_length": "l",
            "hair_color": "c",
            "states": [{
                "parent_cast_id": "cast_a", "parent_age_id": "default",
                "id": "base", "name": "n", "summary": "s", "description": "d",
                "clothing": {"top": "t", "bottom": "b", "headwear": "h",
                             "footwear": "f", "accessory": "a", "condition": "c"},
            }],
        }],
    }],
    "locations": [{
        "id": "loc_a", "name": "A", "summary": "s", "description": "d",
        "size": "s", "structures": "st", "appearance": "ap",
        "north_facing": "n", "south_facing": "s", "east_facing": "e",
        "west_facing": "w",
        "sub_locations": [{
            "parent_location_id": "loc_a", "id": "loc_a_sub", "name": "S",
            "summary": "s", "description": "d", "size": "s",
            "structures": "st", "appearance": "ap",
            "north_facing": "n", "south_facing": "s", "east_facing": "e",
            "west_facing": "w",
            "landmarks": [{
                "parent_location_id": "loc_a",
                "parent_sublocation_id": "loc_a_sub", "id": "lm",
                "visual_description": "v", "summary": "s",
                "wall_or_floor": "wall", "fixed_or_movable": "fixed",
            }],
        }],
    }],
    "props": [{
        "id": "prop_a", "name": "A", "summary": "s", "description": "d",
        "appearance": "ap", "use": "u",
        "states": [{"parent_prop_id": "prop_a", "id": "base", "name": "n",
                    "summary": "s", "description": "d", "appearance": "ap"}],
    }],
    "beats": [{
        "id": "beat_1", "title": "T", "time_of_day": "night",
        "cast_present": ["cast_a"], "primary_location": "loc_a_sub",
        "props_present": ["prop_a"], "source_anchor": "anchor text",
    }],
}

_FULL_FRAME_BATCH = {
    "frames": [{
        "id": "frame_001", "location": "loc_a_sub",
        "cast_visible": [{
            "cast_id": "cast_a", "active_age": "default",
            "screen_position": "frame_left_third", "depth": "foreground",
            "head_facing": "toward_camera", "body_facing": "forward",
            "state": "base", "interaction": "reads",
            "frame_role": "subject", "posture": "standing",
            "eye_direction": "at_target", "looking_at": "prop_a",
            "emotion": "focused", "emotion_intensity": 0.7,
            "action": "reads the prop", "movement": "holds still",
            "acting_cue": "keep focus in the eyes",
        }],
        "props": [{"prop_id": "prop_a", "holder_cast_id": "cast_a",
                   "state": "base", "condition_or_action": "held"}],
        "dialogue": [{"cast_id": "cast_a", "delivery": "soft", "text": "hi"}],
        "background_visual_description": "b",
        "sfx_description": "s",
        "atmospheric_sound_description": "a",
        "shot_description": "d",
    }],
}


def _emitted_tokens(marker_text: str) -> tuple[set[str], set[str], set[str]]:
    sections, nodes, fields = set(), set(), set()
    for line in marker_text.splitlines():
        if line.startswith("///"):
            sections.add(line.strip())
        elif line.startswith("//:"):
            nodes.add(line.strip())
        elif line.startswith("/:"):
            name = re.match(r"/:([A-Za-z_]+)", line)
            if name:
                fields.add(name.group(1))
    return sections, nodes, fields


def test_cleanup_prompt_whitelists_every_serializer_token(tmp_path) -> None:
    skeleton_marker = manifest_skeleton_json_to_marker(_FULL_SKELETON, project_dir=tmp_path)
    frame_marker = manifest_frame_batch_json_to_marker(_FULL_FRAME_BATCH)

    for marker_text, label in ((skeleton_marker, "skeleton"), (frame_marker, "frames")):
        sections, nodes, fields = _emitted_tokens(marker_text)
        for section in sections:
            assert section in PROMPT, f"[{label}] serializer section {section} missing from cleanup whitelist"
        for node in nodes:
            assert node in PROMPT, f"[{label}] serializer node {node} missing from cleanup whitelist"
        for field in fields:
            assert f"/:{field}" in PROMPT, f"[{label}] serializer field /:{field} missing from cleanup whitelist"


def test_cleanup_prompt_does_not_whitelist_removed_fields_as_canonical() -> None:
    removed = re.search(r"## Removed Fields.*", PROMPT, re.DOTALL)
    assert removed, "Removed Fields section missing"
    canonical_region = PROMPT[: removed.start()]
    for retired in ("/:entry", "/:exit", "/:emotional_arc", "/:scene_staging",
                    "/:image_path", "/:media_path"):
        assert retired not in canonical_region, f"{retired} listed as canonical"
