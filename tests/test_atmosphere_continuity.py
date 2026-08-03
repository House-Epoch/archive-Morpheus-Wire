"""Atmosphere cascade + pictorial continuity across frames."""

from __future__ import annotations

import unittest
from typing import ClassVar

from storyatom.graph.atmosphere import (
    atmosphere_prompt_block,
    resolve_frame_atmosphere,
    world_atmosphere,
)
from storyatom.graph.continuity import visual_continuity_flags

WORLD_DOC = {
    "world": {
        "era": "late industrial",
        "atmosphere": {
            "genre": "industrial noir",
            "tone": "exhausted tenderness",
            "palette": "wet slate, sodium orange",
            "light_signature": "practicals only",
            "sound_signature": "rain on corrugate",
            "weather_baseline": "fine rain",
            "season": "late autumn",
            "sensory_motifs": ["cold metal", "wet wool"],
        },
    }
}

SCENE = {
    "id": "scene_001",
    "atmosphere": {"mood": "held breath", "light": "single overhead"},
}

BEAT = {
    "id": "beat_scene_001_001",
    "time_of_day": "night",
    "atmosphere": {"light_state": "the overhead gutters once", "sound": "chair leg on tile"},
    "tension": {"emotional": "wary", "pace": "slow"},
}


def _frame(
    event_id: str,
    beat_id: str = "b1",
    *,
    scene_id: str = "scene_001",
    cast_state: str = "state_coat_on",
    prop_state: str = "state_phone_closed",
    time_of_day: str = "night",
    weather: str = "fine rain",
) -> dict:
    return {
        "event_id": event_id,
        "parent_beat_id": beat_id,
        "parent_scene_id": scene_id,
        "visible": {
            "cast_age_state": [
                {"cast_id": "cast_lena", "age_id": "age_now", "state_id": cast_state}
            ],
            "prop_state": [{"prop_id": "prop_phone", "state_id": prop_state}],
        },
        "atmosphere": {"time_of_day": time_of_day, "weather": weather},
    }


ENRICH = {
    "cast": {
        "cast_lena": {
            "ages": [
                {
                    "age_id": "age_now",
                    "states": [{"id": "state_coat_on"}, {"id": "state_coat_off"}],
                }
            ]
        }
    }
}


def _codes(flags: dict) -> set[str]:
    return {flag["code"] for rows in flags.values() for flag in rows}


def _change(*, during: str | None = None) -> dict:
    entry = {
        "cast_id": "cast_lena",
        "from_state_id": "state_coat_on",
        "to_state_id": "state_coat_off",
        "reason": "she settles in",
    }
    if during:
        entry["during_event_id"] = during
    return entry


class AtmosphereCascadeTests(unittest.TestCase):
    def test_world_atmosphere_survives_both_nestings(self) -> None:
        nested = world_atmosphere(WORLD_DOC)
        flat = world_atmosphere({"atmosphere": WORLD_DOC["world"]["atmosphere"]})
        self.assertEqual(nested["genre"], "industrial noir")
        self.assertEqual(flat["genre"], "industrial noir")
        # era is aesthetic register too, and used to stop travelling after enrich
        self.assertEqual(nested["era"], "late industrial")

    def test_narrower_layer_wins(self) -> None:
        frame = resolve_frame_atmosphere(
            {"event_id": "e1"}, beat=BEAT, scene=SCENE, world=world_atmosphere(WORLD_DOC)
        )
        atmosphere = frame["atmosphere"]
        self.assertEqual(atmosphere["light"], "the overhead gutters once")  # beat over scene
        self.assertEqual(atmosphere["mood"], "held breath")  # scene over world
        self.assertEqual(atmosphere["palette"], "wet slate, sodium orange")  # world fallback
        self.assertEqual(atmosphere["inherited_from"]["light"], "beat")
        self.assertEqual(atmosphere["inherited_from"]["mood"], "scene")
        self.assertEqual(atmosphere["inherited_from"]["palette"], "world")

    def test_time_of_day_comes_from_the_beat_not_a_silent_default(self) -> None:
        frame = resolve_frame_atmosphere(
            {"event_id": "e1", "time_of_day": "day"},
            beat=BEAT,
            scene=SCENE,
            world=world_atmosphere(WORLD_DOC),
        )
        self.assertEqual(frame["atmosphere"]["time_of_day"], "night")
        self.assertEqual(frame["time_of_day"], "night", "legacy scalar must stay in step")

    def test_placeholder_values_are_dropped_not_inherited(self) -> None:
        beat = {"time_of_day": "night", "atmosphere": {"weather": "none", "sound": "  "}}
        frame = resolve_frame_atmosphere(
            {"event_id": "e1"}, beat=beat, scene={}, world=world_atmosphere(WORLD_DOC)
        )
        # falls through to the world baseline rather than carrying "none"
        self.assertEqual(frame["atmosphere"]["weather"], "fine rain")
        self.assertEqual(frame["atmosphere"]["sound"], "rain on corrugate")

    def test_empty_graph_yields_no_atmosphere_key(self) -> None:
        frame = resolve_frame_atmosphere({"event_id": "e1"}, beat={}, scene={}, world={})
        self.assertNotIn("atmosphere", frame)

    def test_prompt_block_carries_every_layer(self) -> None:
        block = atmosphere_prompt_block(
            world=world_atmosphere(WORLD_DOC), scene=SCENE, beat=BEAT
        )
        self.assertIn("world_baseline", block)
        self.assertIn("scene_overlay", block)
        self.assertIn("beat_overlay", block)
        self.assertIn("neutral base state", block)


class VisualContinuityTests(unittest.TestCase):
    def test_stable_scene_is_clean(self) -> None:
        frames = [_frame("e1"), _frame("e2"), _frame("e3")]
        self.assertEqual(visual_continuity_flags(frames, enrichments=ENRICH), {})

    def test_undeclared_wardrobe_change_is_flagged(self) -> None:
        frames = [_frame("e1", "b1"), _frame("e2", "b2", cast_state="state_coat_off")]
        flags = visual_continuity_flags(
            frames, beats_by_id={"b1": {"id": "b1"}, "b2": {"id": "b2"}}, enrichments=ENRICH
        )
        self.assertIn("appearance_state_jump", _codes(flags))

    def test_declared_wardrobe_change_is_not_flagged(self) -> None:
        frames = [_frame("e1", "b1"), _frame("e2", "b2", cast_state="state_coat_off")]
        beats = {
            "b1": {"id": "b1"},
            "b2": {
                "id": "b2",
                "state_changes": [
                    {
                        "cast_id": "cast_lena",
                        "from_state_id": "state_coat_on",
                        "to_state_id": "state_coat_off",
                        "reason": "she settles in",
                    }
                ],
            },
        }
        flags = visual_continuity_flags(frames, beats_by_id=beats, enrichments=ENRICH)
        self.assertNotIn("appearance_state_jump", _codes(flags))

    def test_a_declared_change_lands_on_the_event_it_names(self) -> None:
        # One beat, three panels, the coat coming off on the second. The
        # declaration alone would license the flip anywhere in the beat.
        frames = [
            _frame("e1", "b1"),
            _frame("e2", "b1", cast_state="state_coat_off"),
            _frame("e3", "b1", cast_state="state_coat_off"),
        ]
        beats = {"b1": {"id": "b1", "state_changes": [_change(during="e2")]}}
        flags = visual_continuity_flags(frames, beats_by_id=beats, enrichments=ENRICH)
        self.assertEqual(_codes(flags), set())

    def test_a_change_on_the_wrong_event_is_flagged_as_misplaced(self) -> None:
        # The beat says the coat comes off on e3; the frames take it off on e2.
        frames = [
            _frame("e1", "b1"),
            _frame("e2", "b1", cast_state="state_coat_off"),
            _frame("e3", "b1", cast_state="state_coat_off"),
        ]
        beats = {"b1": {"id": "b1", "state_changes": [_change(during="e3")]}}
        codes = _codes(visual_continuity_flags(frames, beats_by_id=beats, enrichments=ENRICH))
        self.assertIn("appearance_state_change_misplaced", codes)
        self.assertNotIn("appearance_state_jump", codes)

    def test_a_boundaryless_declaration_still_covers_the_whole_beat(self) -> None:
        # Single-event beats have nowhere else to put the change, so a
        # declaration without a boundary stays a whole-beat licence.
        frames = [_frame("e1", "b1"), _frame("e2", "b1", cast_state="state_coat_off")]
        beats = {"b1": {"id": "b1", "state_changes": [_change()]}}
        self.assertEqual(
            _codes(visual_continuity_flags(frames, beats_by_id=beats, enrichments=ENRICH)),
            set(),
        )

    def test_a_cast_sheet_with_no_states_is_reported_not_skipped(self) -> None:
        # This used to `continue`, deferring to an enrich-side report that does
        # not exist — `state_flags` walks `ages[]`, and an empty list yields
        # nothing — so a shot pointing at ids that resolve to nothing passed.
        frames = [_frame("e1", "b1")]
        codes = _codes(
            visual_continuity_flags(frames, enrichments={"cast": {"cast_lena": {"ages": []}}})
        )
        self.assertIn("appearance_cast_unenriched", codes)

    def test_a_populated_cast_sheet_is_unaffected(self) -> None:
        self.assertNotIn(
            "appearance_cast_unenriched",
            _codes(visual_continuity_flags([_frame("e1", "b1")], enrichments=ENRICH)),
        )

    def test_age_jump_inside_a_scene_is_an_error(self) -> None:
        frames = [_frame("e1"), _frame("e2")]
        frames[1]["visible"]["cast_age_state"][0]["age_id"] = "age_child"
        flags = visual_continuity_flags(frames, enrichments=ENRICH)
        self.assertIn("appearance_age_jump", _codes(flags))
        severities = {f["severity"] for rows in flags.values() for f in rows}
        self.assertIn("error", severities)

    def test_prop_progression_is_allowed_but_flicker_is_not(self) -> None:
        progression = [
            _frame("e1", prop_state="state_phone_closed"),
            _frame("e2", prop_state="state_phone_open"),
        ]
        self.assertNotIn("prop_state_flicker", _codes(visual_continuity_flags(progression)))

        flicker = progression + [_frame("e3", prop_state="state_phone_closed")]
        self.assertIn("prop_state_flicker", _codes(visual_continuity_flags(flicker)))

    def test_undeclared_atmosphere_drift_is_flagged(self) -> None:
        # b2 declares nothing, so the overlay silently lapsed.
        frames = [_frame("e1", "b1"), _frame("e2", "b2", time_of_day="day", weather="clear")]
        codes = _codes(
            visual_continuity_flags(frames, beats_by_id={"b1": {"id": "b1"}, "b2": {"id": "b2"}})
        )
        self.assertIn("atmosphere_time_of_day_jump", codes)
        self.assertIn("atmosphere_weather_jump", codes)

    def test_beat_declared_atmosphere_change_is_not_flagged(self) -> None:
        # The beat prompt asks for an overlay exactly where a moment bends the
        # register — rain starting is intent, not a continuity break.
        frames = [_frame("e1", "b1"), _frame("e2", "b2", time_of_day="dusk", weather="downpour")]
        beats = {
            "b1": {"id": "b1", "time_of_day": "night"},
            "b2": {
                "id": "b2",
                "time_of_day": "dusk",
                "atmosphere": {"weather": "downpour", "light_state": "lamps cut out"},
            },
        }
        self.assertEqual(_codes(visual_continuity_flags(frames, beats_by_id=beats)), set())

    def test_partially_declared_change_flags_only_the_undeclared_channel(self) -> None:
        frames = [_frame("e1", "b1"), _frame("e2", "b2", time_of_day="day", weather="clear")]
        beats = {"b1": {"id": "b1"}, "b2": {"id": "b2", "time_of_day": "day"}}
        codes = _codes(visual_continuity_flags(frames, beats_by_id=beats))
        self.assertNotIn("atmosphere_time_of_day_jump", codes)
        self.assertIn("atmosphere_weather_jump", codes)

    def test_scene_boundary_resets_every_check(self) -> None:
        frames = [
            _frame("e1", "b1"),
            _frame(
                "e2",
                "b2",
                scene_id="scene_002",
                cast_state="state_coat_off",
                time_of_day="day",
                weather="clear",
            ),
        ]
        self.assertEqual(visual_continuity_flags(frames, enrichments=ENRICH), {})

    def test_state_absent_from_the_character_sheet_is_flagged(self) -> None:
        frames = [_frame("e1", cast_state="state_invented")]
        self.assertIn(
            "appearance_state_unknown", _codes(visual_continuity_flags(frames, enrichments=ENRICH))
        )

    def test_no_enrichment_means_no_reference_check(self) -> None:
        frames = [_frame("e1", cast_state="state_invented")]
        self.assertNotIn("appearance_state_unknown", _codes(visual_continuity_flags(frames)))

    def test_a_shot_with_no_state_id_has_no_wardrobe_reference(self) -> None:
        frames = [_frame("e1", cast_state="")]
        self.assertIn(
            "appearance_state_missing", _codes(visual_continuity_flags(frames, enrichments=ENRICH))
        )

    def test_a_character_enrich_never_described_is_flagged(self) -> None:
        frames = [_frame("e1")]
        frames[0]["visible"]["cast_age_state"][0]["cast_id"] = "cast_ghost"
        self.assertIn(
            "appearance_cast_unknown", _codes(visual_continuity_flags(frames, enrichments=ENRICH))
        )

    def test_a_real_state_borrowed_from_another_age_is_flagged(self) -> None:
        enrich = {
            "cast": {
                "cast_lena": {
                    "ages": [
                        {"age_id": "age_child", "states": [{"id": "state_pinafore"}]},
                        {"age_id": "age_now", "states": [{"id": "state_coat_on"}]},
                    ]
                }
            }
        }
        frames = [_frame("e1", cast_state="state_pinafore")]
        codes = _codes(visual_continuity_flags(frames, enrichments=enrich))
        # The state exists, so it is not "unknown" — it is worn at the wrong age.
        self.assertNotIn("appearance_state_unknown", codes)
        self.assertIn("appearance_state_age_mismatch", codes)

    def test_a_state_at_its_own_age_is_clean(self) -> None:
        frames = [_frame("e1", cast_state="state_coat_on")]
        codes = _codes(visual_continuity_flags(frames, enrichments=ENRICH))
        self.assertNotIn("appearance_state_age_mismatch", codes)
        self.assertNotIn("appearance_state_missing", codes)
        self.assertNotIn("appearance_cast_unknown", codes)


class LifeChannelTests(unittest.TestCase):
    """Who else is in the room.

    Atmosphere carried register — genre, tone, light, sound — and none of it was
    population. The graph holds only named cast and story props, so without this
    channel a party renders as two people standing in an empty hall.
    """

    WORLD: ClassVar[dict] = {
        "population": "streets busy at all hours; no room is ever private",
        "tone": "noir",
    }
    SCENE: ClassVar[dict] = {
        "atmosphere": {"life": "the party at full volume — thirty guests, a quartet, servers"}
    }

    def resolved(self, scene, beat):
        return resolve_frame_atmosphere(world=self.WORLD, scene=scene, beat=beat, frame={})["atmosphere"]

    def test_a_beat_can_empty_a_room_the_scene_filled(self):
        a = self.resolved(self.SCENE, {"atmosphere": {"life": "the terrace, empty but for the two of them"}})
        self.assertEqual(a["life"], "the terrace, empty but for the two of them")
        self.assertEqual(a["inherited_from"]["life"], "beat")

    def test_a_silent_beat_inherits_the_scene(self):
        a = self.resolved(self.SCENE, {"atmosphere": {}})
        self.assertIn("thirty guests", a["life"])
        self.assertEqual(a["inherited_from"]["life"], "scene")

    def test_a_silent_scene_falls_back_to_the_world_population(self):
        a = self.resolved({"atmosphere": {}}, {})
        self.assertIn("no room is ever private", a["life"])
        self.assertEqual(a["inherited_from"]["life"], "world")

    def test_life_is_absent_when_no_layer_declares_it(self):
        a = resolve_frame_atmosphere(world={"tone": "noir"}, scene={}, beat={}, frame={})["atmosphere"]
        self.assertNotIn("life", a)

    def test_life_reaches_the_frame_contract(self):
        from storyatom.graph.atmosphere import FRAME_ATMOSPHERE_FIELDS

        self.assertIn("life", FRAME_ATMOSPHERE_FIELDS)


if __name__ == "__main__":
    unittest.main()
