"""The cut → scene/beat projection.

The trailer scope generates a cut instead of scenes and beats. Everything
downstream still reads the story-graph contract, so `synthesise_containers`
has to produce containers that are indistinguishable, structurally, from the
ones the scene and beat agents would have written.
"""

import unittest

from storyatom.graph.adherence import scope_adherence
from storyatom.graph.cut import (
    chronology_flags,
    chronology_profile,
    dedupe_shots,
    order_movements,
    synthesise_containers,
)
from storyatom.policy import resolve_policy


def policy():
    return resolve_policy("balanced", "trailer", line_count=400, key_event_count=8)


def shot(image, **kw):
    base = {
        "image": image,
        "pace": "measured",
        "montage_run": False,
        "main_location_id": "loc_001",
        "sub_location": {"id": "subloc_001", "name": "pier"},
        "time_of_day": "night",
        "cast": [
            {
                "cast_id": "cast_001",
                "age_id": "age_001",
                "state_id": "state_001",
                "sector": "north",
                "depth_ring": "mid",
                "facing": "south",
                "pose": "standing",
            }
        ],
        "props": [{"prop_id": "prop_001", "state_id": "state_p1"}],
    }
    base.update(kw)
    return base


CUT = {
    "movements": [
        {
            "movement": "hook",
            "title": "The blue door under the pier",
            "atmosphere": {"mood": "dread", "light": "sodium", "sound": "surf"},
            "shots": [shot("A blue door stands where no wall is.", pace="still", source_event_id="ke_5")],
        },
        {
            "movement": "escalation",
            "title": "Everything the water took",
            "atmosphere": {"mood": "panic"},
            "shots": [
                shot("She runs the length of the pier.", pace="quick", montage_run=True, source_event_id="ke_2"),
                shot("A hand closes on a railing.", pace="urgent", montage_run=True, source_event_id="ke_6"),
                shot("The door swings inward.", pace="breakneck", montage_run=True, source_event_id="ke_3"),
                shot(
                    "She stops.",
                    pace="still",
                    source_event_id="ke_4",
                    line={"speaker_id": "cast_001", "speaker_name": "Lila", "line": "Don't."},
                ),
            ],
        },
    ],
    "assumptions": ["the pier is coastal"],
}


class CutSynthesisTests(unittest.TestCase):
    def test_one_scene_per_movement(self):
        scenes_doc, _, remarks = synthesise_containers(CUT, policy())
        scenes = scenes_doc["scenes"]
        self.assertEqual([s["id"] for s in scenes], ["scene_001", "scene_002"])
        self.assertEqual([s["number"] for s in scenes], [1, 2])
        self.assertEqual(scenes[0]["title"], "The blue door under the pier")
        self.assertEqual(scenes[0]["movement"], "hook")
        self.assertEqual(scenes[0]["atmosphere"]["mood"], "dread")
        self.assertEqual(scenes_doc["assumptions"], ["the pier is coastal"])
        self.assertEqual(remarks, [])

    def test_montage_run_collapses_by_tempo(self):
        """A montage is one moment made of several images — but only at one tempo.

        The sample escalation runs quick/urgent/breakneck, so it must not become
        a single beat labelled `quick`: that would delete the acceleration.
        """
        _, beats_doc, _ = synthesise_containers(CUT, policy())
        beats = beats_doc["by_scene"]["scene_002"]["beats"]
        self.assertEqual([b["tension"]["pace"] for b in beats], ["quick", "urgent", "breakneck", "still"])
        self.assertEqual([len(b["events"]) for b in beats], [1, 1, 1, 1])
        self.assertEqual([b["order"] for b in beats], [1, 2, 3, 4])

    def test_same_tempo_montage_shots_share_a_beat(self):
        cut = {
            "movements": [
                {
                    "movement": "escalation",
                    "title": "Everything the water took",
                    "shots": [
                        shot("a", pace="quick", montage_run=True),
                        shot("b", pace="quick", montage_run=True),
                        shot("c", pace="urgent", montage_run=True),
                    ],
                }
            ]
        }
        _, beats_doc, _ = synthesise_containers(cut, policy())
        beats = beats_doc["by_scene"]["scene_001"]["beats"]
        self.assertEqual([len(b["events"]) for b in beats], [2, 1])
        self.assertEqual([b["tension"]["pace"] for b in beats], ["quick", "urgent"])

    def test_non_montage_shots_are_one_beat_each(self):
        _, beats_doc, _ = synthesise_containers(CUT, policy())
        beats = beats_doc["by_scene"]["scene_001"]["beats"]
        self.assertEqual(len(beats), 1)
        self.assertEqual(len(beats[0]["events"]), 1)
        self.assertEqual(beats[0]["parent_scene_id"], "scene_001")

    def test_staging_carries_authored_placements(self):
        """Frames inherit blocking from a beat, so the cut's placements have to land."""
        _, beats_doc, _ = synthesise_containers(CUT, policy())
        staging = beats_doc["by_scene"]["scene_001"]["beats"][0]["staging"]
        self.assertEqual(staging["sub_location_id"], "subloc_001")
        placement = staging["placements"][0]
        self.assertEqual(placement["cast_id"], "cast_001")
        self.assertEqual(placement["sector"], "north")
        self.assertEqual(placement["facing"], "south")
        self.assertTrue(placement["in_room"])

    def test_dialogue_reaches_beat_and_event(self):
        _, beats_doc, _ = synthesise_containers(CUT, policy())
        beat = beats_doc["by_scene"]["scene_002"]["beats"][-1]
        self.assertTrue(beat["dialogue_present"])
        self.assertEqual(beat["dialogue_block"][0]["line"], "Don't.")
        self.assertEqual(beat["dialogue_block"][0]["order"], 1)
        self.assertEqual(beat["events"][0]["dialogue_block"][0]["speaker_id"], "cast_001")

    def test_silent_shots_carry_no_dialogue(self):
        _, beats_doc, _ = synthesise_containers(CUT, policy())
        beat = beats_doc["by_scene"]["scene_001"]["beats"][0]
        self.assertFalse(beat["dialogue_present"])
        self.assertEqual(beat["dialogue_block"], [])

    def test_title_naming_its_own_function_is_flagged(self):
        cut = {"movements": [{"movement": "hook", "title": "cold hook", "shots": [shot("x")]}]}
        _, _, remarks = synthesise_containers(cut, policy())
        self.assertIn("cut_title_is_function", [r["code"] for r in remarks])

    def test_unknown_movement_is_flagged_but_kept(self):
        cut = {"movements": [{"movement": "epilogue", "title": "A red sky", "shots": [shot("x")]}]}
        scenes_doc, _, remarks = synthesise_containers(cut, policy())
        self.assertIn("cut_unknown_movement", [r["code"] for r in remarks])
        self.assertEqual(len(scenes_doc["scenes"]), 1)

    def test_empty_cut_is_an_error_not_a_crash(self):
        scenes_doc, beats_doc, remarks = synthesise_containers({"movements": []}, policy())
        self.assertEqual(scenes_doc["scenes"], [])
        self.assertEqual(beats_doc["by_scene"], {})
        self.assertEqual(remarks[0]["code"], "cut_empty")
        self.assertEqual(remarks[0]["severity"], "error")

    def test_a_shot_without_an_image_is_an_error(self):
        cut = {"movements": [{"movement": "hook", "title": "A red sky", "shots": [shot("")]}]}
        _, _, remarks = synthesise_containers(cut, policy())
        self.assertIn("cut_shot_without_image", [r["code"] for r in remarks])

    def test_an_untraced_shot_is_reported(self):
        cut = {"movements": [{"movement": "hook", "title": "A red sky", "shots": [shot("x")]}]}
        _, _, remarks = synthesise_containers(cut, policy())
        self.assertIn("cut_shot_untraced", [r["code"] for r in remarks])

    def test_a_pace_off_the_scale_is_reported(self):
        cut = {
            "movements": [
                {"movement": "hook", "title": "A red sky", "shots": [shot("x", pace="frantic-ish")]}
            ]
        }
        _, _, remarks = synthesise_containers(cut, policy())
        self.assertIn("cut_pace_unreadable", [r["code"] for r in remarks])

    def test_a_held_image_marked_fast_is_reported(self):
        """Pace is a claim about the image, so the image has to support it.

        Real output: 'crystalline formations catch starlight' at `breakneck`.
        The label accelerated; nothing on screen did.
        """
        cut = {
            "movements": [
                {
                    "movement": "escalation",
                    "title": "Everything the water took",
                    "shots": [
                        shot(
                            "Crystalline formations catch starlight and scatter rainbows.",
                            pace="breakneck",
                            source_event_id="ke_2",
                        )
                    ],
                }
            ]
        }
        _, _, remarks = synthesise_containers(cut, policy())
        self.assertIn("cut_static_image_at_speed", [r["code"] for r in remarks])

    def test_a_moving_image_marked_fast_is_clean(self):
        cut = {
            "movements": [
                {
                    "movement": "escalation",
                    "title": "Everything the water took",
                    "shots": [
                        shot(
                            "A boy rolls under a wheel truck, gravel spraying from his shoulders.",
                            pace="breakneck",
                            source_event_id="ke_2",
                        )
                    ],
                }
            ]
        }
        _, _, remarks = synthesise_containers(cut, policy())
        self.assertNotIn("cut_static_image_at_speed", [r["code"] for r in remarks])

    def test_a_held_image_marked_still_is_not_a_problem(self):
        """A hook is *supposed* to be a held image — only the label/content clash is."""
        cut = {
            "movements": [
                {
                    "movement": "hook",
                    "title": "Wheat standing still",
                    "shots": [
                        shot("A field of wheat stands motionless.", pace="still", source_event_id="ke_2")
                    ],
                }
            ]
        }
        _, _, remarks = synthesise_containers(cut, policy())
        self.assertNotIn("cut_static_image_at_speed", [r["code"] for r in remarks])

    def test_malformed_shots_do_not_kill_the_run(self):
        cut = {
            "movements": [
                "a bare string",
                {"movement": "hook", "title": "A red sky", "shots": ["bare", shot("real")]},
            ]
        }
        scenes_doc, beats_doc, _ = synthesise_containers(cut, policy())
        self.assertEqual(len(scenes_doc["scenes"]), 1)
        self.assertEqual(len(beats_doc["by_scene"]["scene_001"]["beats"]), 1)

    def test_trailer_phase_plan_replaces_scenes_and_beats(self):
        plan = policy().scope.phase_plan
        self.assertIn("cut", plan)
        self.assertNotIn("scenes", plan)
        self.assertNotIn("beats", plan)
        self.assertEqual(plan.index("cut"), plan.index("frames") - 1)


class RevisionTests(unittest.TestCase):
    """The cut gets a second pass, as the scene phase it replaces does.

    It is a revision rather than a continuation: scenes continue because there
    is always more source to cover, but a cut is a selection, so "give me more"
    has nothing to point at and the agent pads. Live proof — the first attempt
    at a continuation returned the whole escalation again in reworded form and
    hit the shot band by duplication.
    """

    def test_a_reworded_restatement_is_dropped(self):
        """Different strings, one shot. This is verbatim from a live run."""
        cut = {
            "movements": [
                {
                    "movement": "escalation",
                    "title": "Under the third piling",
                    "shots": [
                        shot("Lila's hand turns the corroded brass handle; the blue door swings inward without resistance."),
                        shot("Lila's hand turns the corroded brass handle; the door swings inward on dry stone."),
                    ],
                }
            ]
        }
        deduped, dropped = dedupe_shots(cut)
        self.assertEqual(dropped, 1)
        self.assertEqual(len(deduped["movements"][0]["shots"]), 1)

    def test_distinct_images_survive(self):
        cut = {
            "movements": [
                {
                    "movement": "escalation",
                    "title": "Under the third piling",
                    "shots": [
                        shot("A boy rolls under a wheel truck, gravel spraying from his shoulders."),
                        shot("The couplings snap taut down the whole line, one after another."),
                    ],
                }
            ]
        }
        deduped, dropped = dedupe_shots(cut)
        self.assertEqual(dropped, 0)
        self.assertEqual(len(deduped["movements"][0]["shots"]), 2)

    def test_duplication_is_caught_across_movements(self):
        """The live padding restated the hook inside a later movement."""
        cut = {
            "movements": [
                {
                    "movement": "hook",
                    "title": "Needle spinning under rain",
                    "shots": [shot("A brass compass lies open on a rain-streaked windowsill, its needle spinning in tight circles.")],
                },
                {
                    "movement": "promise",
                    "title": "Three names on a tide chart",
                    "shots": [shot("A brass compass lies open on a rain-streaked windowsill, its needle spinning wildly.")],
                },
            ]
        }
        deduped, dropped = dedupe_shots(cut)
        self.assertEqual(dropped, 1)
        self.assertEqual(len(deduped["movements"]), 1)

    def test_a_movement_emptied_by_dedup_is_removed(self):
        cut = {
            "movements": [
                {"movement": "hook", "title": "A red sky", "shots": [shot("A red sky over the water.")]},
                {"movement": "button", "title": "A red sky again", "shots": [shot("A red sky over the water.")]},
            ]
        }
        deduped, _ = dedupe_shots(cut)
        self.assertEqual([m["title"] for m in deduped["movements"]], ["A red sky"])

    def test_dedup_leaves_a_clean_cut_untouched(self):
        deduped, dropped = dedupe_shots(CUT)
        self.assertEqual(dropped, 0)
        self.assertEqual(
            [len(m["shots"]) for m in deduped["movements"]],
            [len(m["shots"]) for m in CUT["movements"]],
        )

    def test_continuation_shots_do_not_end_up_after_the_button(self):
        """The act shape is the form — a late escalation still precedes the button."""
        movements = [
            {"movement": "hook", "title": "A red sky", "shots": [shot("a")]},
            {"movement": "button", "title": "An empty rail", "shots": [shot("z")]},
            {"movement": "escalation", "title": "The water", "shots": [shot("m")]},
        ]
        self.assertEqual(
            [m["movement"] for m in order_movements(movements)],
            ["hook", "escalation", "button"],
        )

    def test_ordering_is_stable_within_a_movement(self):
        movements = [
            {"movement": "escalation", "title": "One", "shots": [shot("a")]},
            {"movement": "escalation", "title": "Two", "shots": [shot("b")]},
            {"movement": "hook", "title": "Three", "shots": [shot("c")]},
        ]
        self.assertEqual(
            [m["title"] for m in order_movements(movements)], ["Three", "One", "Two"]
        )

    def test_an_off_shape_movement_stays_where_it_arrived(self):
        movements = [
            {"movement": "hook", "title": "One", "shots": [shot("a")]},
            {"movement": "epilogue", "title": "Two", "shots": [shot("b")]},
            {"movement": "button", "title": "Three", "shots": [shot("c")]},
        ]
        self.assertEqual(
            [m["title"] for m in order_movements(movements)], ["One", "Two", "Three"]
        )


class ChronologyTests(unittest.TestCase):
    """A cut that walks the story in order is a synopsis wearing trailer words.

    It passes every other check — act shape, acceleration, montage — so it needs
    a measure of its own.
    """

    STORY = ["ke_1", "ke_2", "ke_3", "ke_4", "ke_5", "ke_6"]

    def test_story_order_scores_fully_forward(self):
        profile = chronology_profile(["ke_1", "ke_2", "ke_3", "ke_4"], self.STORY)
        self.assertEqual(profile["forward_ratio"], 1.0)
        self.assertEqual(profile["backward_jumps"], 0)
        self.assertEqual(profile["hook_position"], 0.0)
        codes = [f["code"] for f in chronology_flags(profile)]
        self.assertIn("cut_follows_chronology", codes)
        self.assertIn("cut_hook_from_opening", codes)

    def test_reordered_cut_is_clean(self):
        profile = chronology_profile(["ke_5", "ke_2", "ke_6", "ke_3", "ke_4"], self.STORY)
        self.assertLess(profile["forward_ratio"], 0.9)
        self.assertGreater(profile["hook_position"], 0.15)
        self.assertEqual(chronology_flags(profile), [])

    def test_untraced_shots_report_that_rather_than_a_verdict(self):
        profile = chronology_profile(["ke_1", "", "", "", ""], self.STORY)
        self.assertEqual(profile["shots_traced"], 1)
        self.assertEqual(profile["shots_total"], 5)
        self.assertEqual([f["code"] for f in chronology_flags(profile)], ["cut_untraced_shots"])

    def test_single_shot_has_no_ratio_and_no_verdict(self):
        profile = chronology_profile(["ke_3"], self.STORY)
        self.assertIsNone(profile["forward_ratio"])
        self.assertEqual(chronology_flags(profile), [])

    def test_profile_rides_along_on_the_scenes_doc(self):
        scenes_doc, _, _ = synthesise_containers(CUT, policy(), self.STORY)
        self.assertIn("chronology", scenes_doc)

    def test_flags_only_raised_when_story_order_is_known(self):
        _, _, remarks = synthesise_containers(CUT, policy())
        self.assertEqual(remarks, [])

    def test_source_event_id_reaches_the_event(self):
        cut = {
            "movements": [
                {"movement": "hook", "title": "A red sky", "shots": [shot("x", source_event_id="ke_4")]}
            ]
        }
        _, beats_doc, _ = synthesise_containers(cut, policy(), self.STORY)
        event = beats_doc["by_scene"]["scene_001"]["beats"][0]["events"][0]
        self.assertEqual(event["source_event_id"], "ke_4")


class CutAdherenceTests(unittest.TestCase):
    """Cut-mode containers are synthesised, so cascade measures misread them."""

    def graph(self, scenes, beats, events, frames):
        return {"stats": {"scenes": scenes, "beats": beats, "events": events, "frames": frames}}

    def test_montage_grouping_is_not_reported_as_drift(self):
        """4 movements and 1.5 beats-per-scene are the projection, not a choice."""
        adherence = scope_adherence(self.graph(4, 6, 24, 24), policy())
        names = [m["measure"] for m in adherence["measures"]]
        self.assertEqual(names[:2], ["movements", "shots"])
        self.assertNotIn("beats_per_scene", names)
        self.assertNotIn("events_per_beat", names)
        self.assertTrue(adherence["in_scope"], adherence["drift"])

    def test_a_thin_cut_is_still_caught(self):
        adherence = scope_adherence(self.graph(4, 6, 10, 10), policy())
        shots = next(m for m in adherence["measures"] if m["measure"] == "shots")
        self.assertEqual(shots["state"], "under")

    def test_chronological_cut_reads_as_drift(self):
        adherence = scope_adherence(
            self.graph(4, 6, 24, 24), policy(), chronology={"forward_ratio": 1.0}
        )
        self.assertFalse(adherence["in_scope"])
        self.assertIn("forward_ratio", " ".join(adherence["drift"]))

    def test_cascade_scopes_keep_the_cascade_measures(self):
        pol = resolve_policy("balanced", "short-film", line_count=400)
        names = [m["measure"] for m in scope_adherence(self.graph(7, 31, 74, 74), pol)["measures"]]
        self.assertIn("beats_per_scene", names)
        self.assertNotIn("shots", names)


if __name__ == "__main__":
    unittest.main()
