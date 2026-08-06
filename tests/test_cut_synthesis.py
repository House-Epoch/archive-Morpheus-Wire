"""The cut → scene/beat projection.

The trailer scope generates a cut instead of scenes and beats. Everything
downstream still reads the story-graph contract, so `synthesise_containers`
has to produce containers that are indistinguishable, structurally, from the
ones the scene and beat agents would have written.
"""

import tempfile
import unittest
from pathlib import Path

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


class CutOutputSlotsTests(unittest.TestCase):
    """The cut does the beat's job, so its projection must fill the beat's slots.

    Two the beat agent has and the cut had no way to reach: the zone an event
    sits in, and the `state_changes` that license a wardrobe flip. Both are
    silent failures — the graph is well-formed either way, it is just wrong.
    """

    def _frames(self, cut):
        """Project a cut and shape its events the way a frame carries them."""
        _, beats_doc, _ = synthesise_containers(cut, policy())
        by_id, frames = {}, []
        for scene_beats in beats_doc["by_scene"].values():
            for beat in scene_beats["beats"]:
                by_id[beat["id"]] = beat
                for event in beat["events"]:
                    frames.append(
                        {
                            "parent_scene_id": beat["parent_scene_id"],
                            "parent_beat_id": beat["id"],
                            "event_id": event["id"],
                            "visible": {
                                "cast_age_state": event["entities"]["present"]["cast_age_state"]
                            },
                        }
                    )
        return beats_doc, by_id, frames

    @staticmethod
    def _shot(image, state, source, zone=None):
        sub = {"id": "subloc_001", "name": "pier"}
        if zone:
            sub["zone"] = zone
        return {
            "image": image,
            "pace": "quick",
            "source_event_id": source,
            "main_location_id": "loc_001",
            "sub_location": sub,
            "cast": [
                {
                    "cast_id": "cast_001",
                    "age_id": "age_001",
                    "state_id": state,
                    "sector": "north",
                    "depth_ring": "mid",
                    "facing": "south",
                }
            ],
        }

    def _movement(self, *shots):
        return {"movements": [{"movement": "escalation", "title": "Under the pier", "shots": list(shots)}]}

    def test_a_cut_across_key_events_is_not_a_wardrobe_break(self):
        """The trailer's defining move used to report as a continuity failure.

        `appearance_continuity_flags` holds a state across a scene unless the
        beat declares a change, which is right for a continuous scene and wrong
        for a movement — whose two halves are routinely drawn from different
        weeks of the story. The cut had no `state_changes` field to answer with,
        so every reordered movement reported breaks it had not committed.
        """
        from storyatom.graph.continuity import appearance_continuity_flags

        cut = self._movement(
            self._shot("Marco pulls the chain.", "state_workclothes", "ke_2"),
            self._shot("Marco drops the lamp.", "state_bloodied", "ke_7"),
        )
        _, by_id, frames = self._frames(cut)
        self.assertEqual(appearance_continuity_flags(frames, beats_by_id=by_id), [])

    def test_the_licence_names_the_event_it_lands_on(self):
        """A declaration without a boundary licenses the whole beat, not one flip."""
        cut = self._movement(
            self._shot("Marco pulls the chain.", "state_workclothes", "ke_2"),
            self._shot("Marco drops the lamp.", "state_bloodied", "ke_7"),
        )
        beats_doc, _, _ = self._frames(cut)
        beats = beats_doc["by_scene"]["scene_001"]["beats"]
        self.assertEqual(beats[0]["state_changes"], [])
        change = beats[1]["state_changes"][0]
        self.assertEqual(change["cast_id"], "cast_001")
        self.assertEqual(change["from_state_id"], "state_workclothes")
        self.assertEqual(change["to_state_id"], "state_bloodied")
        self.assertEqual(change["during_event_id"], beats[1]["events"][0]["id"])
        self.assertIn("ke_2", change["reason"])

    def test_two_wardrobes_in_one_key_event_still_fires(self):
        """The defect the sweep exists for is not licensed away with the rest.

        One moment of the story with two outfits in it is a real break, and
        `source_event_id` is what tells the two cases apart.
        """
        from storyatom.graph.continuity import appearance_continuity_flags

        cut = self._movement(
            self._shot("Marco pulls the chain.", "state_workclothes", "ke_2"),
            self._shot("Marco drops the lamp.", "state_bloodied", "ke_2"),
        )
        _, by_id, frames = self._frames(cut)
        self.assertEqual(
            [f["code"] for f in appearance_continuity_flags(frames, beats_by_id=by_id)],
            ["appearance_state_jump"],
        )

    def test_an_untraced_shot_does_not_launder_a_wardrobe_break(self):
        """The licence needs positive evidence, not the absence of it.

        A shot with no `source_event_id` establishes no jump, so licensing one
        would let a real inconsistency past the sweep by omitting a field —
        strictly worse than not declaring at all.
        """
        from storyatom.graph.continuity import appearance_continuity_flags

        for label, first, second in (
            ("both untraced", None, None),
            ("second untraced", "ke_2", None),
            ("first untraced", None, "ke_7"),
        ):
            with self.subTest(case=label):
                shots = []
                for state, source in (("state_workclothes", first), ("state_bloodied", second)):
                    shot = self._shot("Marco moves.", state, source or "")
                    if source is None:
                        shot.pop("source_event_id")
                    shots.append(shot)
                beats_doc, by_id, frames = self._frames(self._movement(*shots))
                declared = [
                    c
                    for beat in beats_doc["by_scene"]["scene_001"]["beats"]
                    for c in beat["state_changes"]
                ]
                self.assertEqual(declared, [])
                self.assertEqual(
                    [f["code"] for f in appearance_continuity_flags(frames, beats_by_id=by_id)],
                    ["appearance_state_jump"],
                )

    def test_an_id_naming_no_key_event_is_not_provenance(self):
        """Ids are not validated on the way in, so membership is checked here."""
        from storyatom.graph.continuity import appearance_continuity_flags

        cut = self._movement(
            self._shot("Marco pulls the chain.", "state_workclothes", "ke_invented"),
            self._shot("Marco drops the lamp.", "state_bloodied", "ke_also_invented"),
        )
        _, beats_doc, _ = synthesise_containers(cut, policy(), ["ke_2", "ke_7"])
        by_id, frames = {}, []
        for scene_beats in beats_doc["by_scene"].values():
            for beat in scene_beats["beats"]:
                by_id[beat["id"]] = beat
                self.assertEqual(beat["state_changes"], [])
                for event in beat["events"]:
                    frames.append(
                        {
                            "parent_scene_id": beat["parent_scene_id"],
                            "parent_beat_id": beat["id"],
                            "event_id": event["id"],
                            "visible": {
                                "cast_age_state": event["entities"]["present"]["cast_age_state"]
                            },
                        }
                    )
        self.assertEqual(
            [f["code"] for f in appearance_continuity_flags(frames, beats_by_id=by_id)],
            ["appearance_state_jump"],
        )

    def test_real_key_events_still_license_the_jump(self):
        """The check tightened; the case it exists for still passes."""
        from storyatom.graph.continuity import appearance_continuity_flags

        cut = self._movement(
            self._shot("Marco pulls the chain.", "state_workclothes", "ke_2"),
            self._shot("Marco drops the lamp.", "state_bloodied", "ke_7"),
        )
        _, beats_doc, _ = synthesise_containers(cut, policy(), ["ke_2", "ke_7"])
        by_id, frames = {}, []
        for scene_beats in beats_doc["by_scene"].values():
            for beat in scene_beats["beats"]:
                by_id[beat["id"]] = beat
                for event in beat["events"]:
                    frames.append(
                        {
                            "parent_scene_id": beat["parent_scene_id"],
                            "parent_beat_id": beat["id"],
                            "event_id": event["id"],
                            "visible": {
                                "cast_age_state": event["entities"]["present"]["cast_age_state"]
                            },
                        }
                    )
        self.assertEqual(appearance_continuity_flags(frames, beats_by_id=by_id), [])

    def test_a_state_that_holds_declares_nothing(self):
        cut = self._movement(
            self._shot("Marco pulls the chain.", "state_workclothes", "ke_2"),
            self._shot("Marco drops the lamp.", "state_workclothes", "ke_7"),
        )
        beats_doc, _, _ = self._frames(cut)
        for beat in beats_doc["by_scene"]["scene_001"]["beats"]:
            self.assertEqual(beat["state_changes"], [])

    def test_an_exterior_shot_is_filed_as_one(self):
        """Every shot the cut authored used to arrive in the graph as interior.

        A beat's event sets one or the other and nothing downstream can recover
        the zone from a `subloc_*` id, so a pier at dawn was a room for good.
        """
        cut = self._movement(
            self._shot("Marco pulls the chain.", "state_workclothes", "ke_2", zone="exterior")
        )
        beats_doc, _, _ = self._frames(cut)
        event = beats_doc["by_scene"]["scene_001"]["beats"][0]["events"][0]
        self.assertIsNone(event["interior"])
        self.assertEqual(event["exterior"]["sub_location"]["id"], "subloc_001")

    def test_an_unstated_zone_still_reads_as_interior(self):
        """The default is what the projection did before the field existed."""
        cut = self._movement(self._shot("Marco pulls the chain.", "state_workclothes", "ke_2"))
        beats_doc, _, _ = self._frames(cut)
        event = beats_doc["by_scene"]["scene_001"]["beats"][0]["events"][0]
        self.assertEqual(event["interior"]["sub_location"]["id"], "subloc_001")
        self.assertIsNone(event["exterior"])

    def test_a_shot_with_no_sub_location_sets_neither(self):
        cut = {"movements": [{"movement": "hook", "title": "A red sky", "shots": [
            {"image": "A red sky.", "pace": "still", "source_event_id": "ke_1"}
        ]}]}
        beats_doc, _, _ = self._frames(cut)
        event = beats_doc["by_scene"]["scene_001"]["beats"][0]["events"][0]
        self.assertIsNone(event["interior"])
        self.assertIsNone(event["exterior"])


class PointerOnlyTests(unittest.TestCase):
    """Where a line carries a pointer, the pointer is the line.

    The resolver fills `line` in place, so the cut echoed into a revision pass
    held both the id and the words — the exact pair the prompt tells the agent
    never to send. `fill_dialogue_lines` only fills text that is *missing*, so a
    reworded copy then survived re-resolution and a stinger promised verbatim
    shipped as a paraphrase.
    """

    def _cut(self, line):
        return {
            "movements": [
                {
                    "movement": "escalation",
                    "title": "Under the pier",
                    "shots": [
                        {"image": "The couplings snap taut.", "pace": "breakneck",
                         "source_event_id": "ke_1", "line": line}
                    ],
                }
            ],
            "assumptions": [],
        }

    def _line(self, cut):
        return cut["movements"][0]["shots"][0]["line"]

    def test_text_beside_an_id_is_dropped(self):
        from storyatom.graph.cut import pointer_only

        cut = self._cut(
            {
                "speaker_id": "cast_marco",
                "dlg_id": "dlg_00002",
                "line": "Get him off the tracks.",
                "excerpt": {"in": [2, 0], "out": [2, 0], "cat": "dg"},
            }
        )
        line = self._line(pointer_only(cut))
        self.assertEqual(line, {"speaker_id": "cast_marco", "dlg_id": "dlg_00002"})

    def test_an_authored_line_is_left_alone(self):
        """No pointer means the text is the record, with nothing to re-derive it."""
        from storyatom.graph.cut import pointer_only

        authored = {"speaker_id": "cast_marco", "speaker_name": "Marco", "line": "Don't."}
        self.assertEqual(self._line(pointer_only(self._cut(authored))), authored)

    def test_it_does_not_mutate_the_cut_it_is_given(self):
        from storyatom.graph.cut import pointer_only

        cut = self._cut({"speaker_id": "cast_marco", "dlg_id": "dlg_00002", "line": "Wrong."})
        pointer_only(cut)
        self.assertEqual(self._line(cut)["line"], "Wrong.")

    def test_a_silent_shot_and_a_malformed_movement_survive(self):
        from storyatom.graph.cut import pointer_only

        cut = {"movements": ["a bare string", {"movement": "hook", "title": "A red sky",
               "shots": [{"image": "A red sky.", "pace": "still"}]}]}
        out = pointer_only(cut)
        self.assertEqual(out["movements"][0], "a bare string")
        self.assertNotIn("line", out["movements"][1]["shots"][0])

    def test_a_miscopied_quote_is_corrected_rather_than_kept(self):
        """End to end: the id wins over the text typed beside it."""
        from storyatom.graph.cut import pointer_only
        from storyatom.ingest.excerpts import fill_dialogue_lines
        from storyatom.ingest.grid import SourceGrid

        grid = SourceGrid()
        grid.add_text("story.txt", "The yard was quiet.\nMARCO: Get him off the track.\nNobody moved.\n")

        drifted = self._cut(
            {"speaker_id": "cast_marco", "dlg_id": "dlg_00002", "line": "Get him off the tracks."}
        )
        # What the phase does: reduce to the pointer, then resolve from the grid.
        repaired = pointer_only(drifted)
        fill_dialogue_lines(repaired, grid)
        self.assertEqual(self._line(repaired)["line"], "Get him off the track.")


class CutContextTests(unittest.TestCase):
    """What the cut agent is handed, asserted without a model call.

    The cut replaces the scene *and* beat phases, so it is supposed to receive
    what either of them receives. It did not: the beat agent gets
    `## PARTICIPATING ENTITIES` carrying the enrichment behind its scene's
    entities, and the cut got that map's **keys** — a list of ids with nothing
    under them. It emitted `prop_state` pointers and was shown no prop states,
    and it wrote the one line a viewer hears verbatim with no dialogue index to
    quote from. Each of those is a way for a cut to invent what it was not given.
    """

    WORLD = {
        "cast": [{"id": "cast_marco", "name": "Marco"}],
        "locations": [{"id": "loc_crossing", "name": "Level crossing"}],
        "props": [{"id": "prop_coupling", "name": "Coupling chain"}],
    }
    STORY = {
        "logline": "A freight train stops in open country and nobody gets off.",
        "key_events": [{"id": "ke_the_wheat_stops", "summary": "The wheat stops moving."}],
    }
    ENTITIES = {
        "cast": {
            "cast_marco": {
                "ages": [
                    {
                        "age_id": "age_marco_adult",
                        "states": [
                            {
                                "id": "state_marco_workclothes",
                                "name": "work clothes",
                                "wardrobe": {"torso": "canvas jacket gone pale at the shoulders"},
                            }
                        ],
                    }
                ]
            }
        },
        "props": {
            "prop_coupling": {
                "appearance": {
                    "summary": "a forged steel knuckle the size of a fist",
                    "states": [
                        {"id": "state_coupling_locked", "label": "locked"},
                        {"id": "state_coupling_snapped_taut", "label": "snapped taut"},
                    ],
                },
                "operation": "the knuckle drops shut under load and will not open again",
            }
        },
        "locations": {
            "loc_crossing": {
                "interior": {"sub_locations": [{"id": "subloc_level_crossing", "name": "level crossing"}]}
            }
        },
    }

    def _context(self, root: Path) -> str:
        from storyatom.config import Config
        from storyatom.ingest.grid import SourceGrid
        from storyatom.pipeline import PipelineOrchestrator
        from storyatom.sandbox import paths as P
        from storyatom.sandbox.project import SandboxProject

        project = SandboxProject.create(root / "sandboxes", "cut", project_id="cut")
        cfg = Config(
            xai_api_key="test",
            xai_base_url="https://example.invalid/v1",
            xai_model="grok-latest",
            xai_service_tier="standard",
            deepseek_api="test",
            deepseek_base_url="https://example.invalid/v1",
            deepseek_model="deepseek-v4-flash",
            host="127.0.0.1",
            port=8787,
            sandbox_root=root / "sandboxes",
            creative_freedom="balanced",
            scope="trailer",
            max_concurrency=2,
            max_upload_mb=25,
            prompts_dir=Path(__file__).resolve().parents[1] / "agent_prompts",
            workspace_root=Path(__file__).resolve().parents[1],
        )
        orch = PipelineOrchestrator(cfg, project)
        grid = SourceGrid()
        grid.add_text(
            "story.txt",
            "The train had been there since Tuesday.\n"
            'MARCO: It\'s been there since Tuesday.\n'
            "Nobody walked the length of it.\n",
        )
        project.write_json(P.SOURCE_GRID_JSON, grid.to_dict())
        orch.source_grid = grid
        project.write_json(P.GRAPH_WORLD, self.WORLD)
        project.write_json(P.GRAPH_STORY, self.STORY)
        project.write_json(P.GRAPH_ENTITIES, self.ENTITIES)
        return orch._cut_context(self.WORLD, self.STORY, self.ENTITIES, policy())

    def test_the_enrichment_arrives_as_content_not_as_a_list_of_keys(self):
        """`## ENRICHMENT KEYS` named the ids and carried none of the answers.

        A cut that cannot read what an object is or how it fails writes its
        images from the object's name, which is exactly the invention this
        phase is not supposed to be doing.
        """
        with tempfile.TemporaryDirectory() as td:
            ctx = self._context(Path(td))
        self.assertIn("## PARTICIPATING ENTITIES", ctx)
        self.assertIn("a forged steel knuckle the size of a fist", ctx)
        self.assertIn("the knuckle drops shut under load", ctx)
        self.assertIn("canvas jacket gone pale at the shoulders", ctx)

    def test_prop_state_pointers_reach_the_phase_that_emits_them(self):
        """`prop_state` was required of the cut and its ids were shipped nowhere."""
        with tempfile.TemporaryDirectory() as td:
            ctx = self._context(Path(td))
        self.assertIn("## PROP STATE POINTERS", ctx)
        self.assertIn("state_coupling_snapped_taut", ctx)

    def test_the_cast_state_pointers_are_still_there(self):
        with tempfile.TemporaryDirectory() as td:
            ctx = self._context(Path(td))
        self.assertIn("## CAST AGE / STATE POINTERS", ctx)
        self.assertIn("state_marco_workclothes", ctx)

    def test_the_located_dialogue_reaches_the_cut(self):
        """A trailer's stinger is the one line heard verbatim, so it is quoted.

        The scene phase gets the index and the beat and page phases get their
        container's worklist. The cut replaces the scene phase outright and was
        given neither, so it had nothing to point at and wrote its own lines.
        """
        with tempfile.TemporaryDirectory() as td:
            ctx = self._context(Path(td))
        self.assertIn("DIALOGUE INDEX", ctx)
        self.assertIn("dlg_", ctx)
        self.assertIn("It's been there since Tuesday.", ctx)

    def test_the_geography_and_the_story_are_unchanged(self):
        """The blocks that were already right stay right."""
        with tempfile.TemporaryDirectory() as td:
            ctx = self._context(Path(td))
        self.assertIn("## SUB_LOCATION GEOGRAPHY", ctx)
        self.assertIn("subloc_level_crossing", ctx)
        self.assertIn("## STORY", ctx)
        self.assertIn("ke_the_wheat_stops", ctx)
        self.assertIn("## WORLD", ctx)

    def test_every_block_the_prompt_names_is_a_block_the_pipeline_ships(self):
        """The rule and the heading it points at must not drift apart.

        `cut_agent.md` now tells the agent *where* each answer is, by heading.
        A rule pointing at a block the pipeline stopped sending — or never
        sent — is worse than no rule: it reads as a complete instruction and
        sends the agent to an empty shelf.
        """
        import re

        prompt = (
            Path(__file__).resolve().parents[1] / "agent_prompts" / "cut_agent.md"
        ).read_text(encoding="utf-8")
        named = sorted(set(re.findall(r"`(## [A-Z][A-Z_ /]+)`", prompt)))
        self.assertTrue(named, "the prompt names no context block at all")
        with tempfile.TemporaryDirectory() as td:
            ctx = self._context(Path(td))
        for block in named:
            with self.subTest(block=block):
                self.assertIn(block, ctx)

    def test_locations_are_not_sent_twice(self):
        """PARTICIPATING ENTITIES skips locations for the reason the beat does.

        `## SUB_LOCATION GEOGRAPHY` carries the enriched locations already, and
        one live beat call measured 15,343 characters of the same view prose
        under two headings.
        """
        with tempfile.TemporaryDirectory() as td:
            ctx = self._context(Path(td))
        head, _, geography = ctx.partition("## SUB_LOCATION GEOGRAPHY")
        self.assertNotIn("subloc_level_crossing", head.split("## PARTICIPATING ENTITIES")[-1])
        self.assertIn("subloc_level_crossing", geography)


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
