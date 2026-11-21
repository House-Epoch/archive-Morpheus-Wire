"""Executable northstar for the post-#50 handoff alignment pass."""
from __future__ import annotations

import json
from pathlib import Path

from storyatom import canon
from storyatom.waves.spec import AGENTS, NODES, PATCHES, WAVE_ORDER, owner_of_namespace


def test_final_wave_order_is_causal_not_row_order() -> None:
    assert WAVE_ORDER.index("2") < WAVE_ORDER.index("2.2") < WAVE_ORDER.index("2.5")
    assert WAVE_ORDER.index("2.5") < WAVE_ORDER.index("2.7") < WAVE_ORDER.index("3")
    assert WAVE_ORDER.index("3") < WAVE_ORDER.index("3.4") < WAVE_ORDER.index("3.5")


def test_body_roster_is_the_sole_noncast_identity_owner() -> None:
    body = AGENTS["body_roster_agent"]
    assert body.wave == "2.2"
    assert "cast_" in body.load_bearing
    assert set(body.namespaces) == {"xtr_", "crd_"}
    assert body.emits == NODES
    assert owner_of_namespace("xtr_") == owner_of_namespace("crd_") == "body_roster_agent"
    assert canon.NAMESPACES["xtr_"].agent == canon.NAMESPACES["crd_"].agent == "body_roster_agent"
    assert canon.NAMESPACES["xtr_"].wave == canon.NAMESPACES["crd_"].wave == "2.2"


def test_presence_maps_existing_bodies_and_mints_nothing() -> None:
    presence = AGENTS["presence_agent"]
    assert presence.wave == "3.5"
    assert presence.namespaces == ()
    assert presence.emits == PATCHES
    assert presence.patch_fields == ("applies",)
    assert {"chr_", "xtr_", "crd_"}.issubset(presence.load_bearing)


def test_choreography_is_prechrono_and_can_see_established_bodies() -> None:
    choreography = AGENTS["choreography_agent"]
    assert choreography.wave == "2.7"
    assert {"cast_", "xtr_", "crd_", "loc_", "subloc_", "spk_"}.issubset(choreography.load_bearing)
    assert "dlg_" not in choreography.load_bearing
    assert "chr_" not in choreography.load_bearing


def test_thematic_and_choreography_are_independent_siblings() -> None:
    thematic = AGENTS["thematic_agent"]; choreography = AGENTS["choreography_agent"]
    assert thematic.wave == choreography.wave == "2.7"
    assert "cho_" not in thematic.load_bearing
    assert not {"nar_", "ke_", "cfl_", "thm_"} & set(choreography.load_bearing)
    assert "chr_" not in thematic.load_bearing and "chr_" not in choreography.load_bearing


def test_chrono_consumes_both_preindex_maps_and_owns_chr() -> None:
    chrono = AGENTS["chrono_agent"]
    assert {"nar_", "ke_", "cfl_", "thm_", "cho_", "xtr_", "crd_"}.issubset(chrono.load_bearing)
    assert set(chrono.namespaces) == {"chr_", "lane_"}
    assert owner_of_namespace("chr_") == "chrono_agent"


def test_arc_canon_metadata_matches_execution_wave() -> None:
    arc = canon.NAMESPACES["arc_"]
    assert arc.wave == AGENTS["arc_agent"].wave == "3.4"
    assert {"2.2", "3.4"}.issubset(canon.TAG_VOCABULARY["wave"])


def test_movement_performs_indexed_events_without_raw_choreography() -> None:
    movement = AGENTS["movement_action_agent"]
    assert movement.wave == "3.5"
    assert "cho_" in movement.load_bearing
    assert {"chr_", "arc_", "cast_", "xtr_", "crd_", "loc_", "subloc_", "prop_", "spk_"}.issubset(movement.load_bearing)


def test_picture_agents_receive_concrete_downstream_truth() -> None:
    panel = AGENTS["panel_agent"]; frame = AGENTS["frame_agent"]
    assert {"chr_", "arc_", "mov_", "xtr_", "crd_"}.issubset(panel.load_bearing)
    assert {"chr_", "arc_", "mov_", "state_", "xtr_", "crd_"}.issubset(frame.load_bearing)
    for spec in (panel, frame):
        assert "cho_" not in spec.load_bearing and "thm_" not in spec.load_bearing


def test_video_is_terminal_and_grounded_in_authored_truth() -> None:
    video = AGENTS["clip_planner_agent"]
    assert video.wave == "9"
    assert {"frame_", "mov_", "arc_", "spk_", "cast_", "age_", "xtr_", "crd_"}.issubset(video.load_bearing)
    assert "cho_" not in video.load_bearing and "thm_" not in video.load_bearing
    assert video.namespaces == () and video.emits == PATCHES


def test_semantic_namespace_ownership_is_singular() -> None:
    expected = {
        "cast_": "cast_agent", "age_": "cast_agent", "xtr_": "body_roster_agent", "crd_": "body_roster_agent",
        "nar_": "thematic_agent", "ke_": "thematic_agent", "cfl_": "thematic_agent", "thm_": "thematic_agent",
        "cho_": "choreography_agent", "chr_": "chrono_agent", "arc_": "arc_agent", "mov_": "movement_action_agent",
        "panel_": "panel_agent", "frame_": "frame_agent",
    }
    for prefix, owner in expected.items():
        assert owner_of_namespace(prefix) == owner
        assert canon.NAMESPACES[prefix].agent == owner


def test_page_schema_uses_current_agent_envelope() -> None:
    root = Path(__file__).resolve().parents[1]
    schema = json.loads((root / "schemas" / "pages.schema.json").read_text(encoding="utf-8"))
    assert "nodes" in schema["required"]
    assert "has_more" not in schema["required"]
    assert "has_more" not in schema["properties"]
    page = schema["properties"]["nodes"]["items"]
    assert {"cid", "number", "tiling", "panel_budget"}.issubset(page["required"])


def test_alignment_roles_exist_for_every_new_or_changed_agent() -> None:
    root = Path(__file__).resolve().parents[1]
    for name in ("body_roster_agent", "presence_agent", "choreography_agent", "movement_action_agent"):
        folder = root / "agent_prompts" / "agents" / name
        for filename in ("1_role.md", "2_emit.md", "3_thinking.md"):
            assert (folder / filename).is_file()
