"""Comic pages: authored whole, projected onto the graph contract.

A page is composed as a unit — panel count, panel size and the page turn are one
decision. Deciding them per panel, in parallel, made 49% of a live issue
undrawable: 22 of 45 pages claimed a full-page panel beside other panels, one
claiming three splashes across three panels. A splash *is* the page.
"""

import json
import unittest
from itertools import pairwise
from pathlib import Path

from storyatom.graph.pages import (
    MAX_PANELS,
    PAGE_TEMPLATES,
    TEMPLATE_SPAN,
    geometry_flags,
    synthesise_containers,
)


def panel(image="a hand on a rail", **kw):
    node = {"image": image, "cast": [], "props": []}
    node.update(kw)
    return node


def page(number, *panels, scene_id="scene_001", layout=None, **kw):
    slots = {1: "splash", 2: "two_stack", 3: "three_tier", 4: "four_grid",
             5: "five_beat", 6: "six_grid", 7: "seven_beat"}
    node = {
        "page": number,
        "layout": layout or slots.get(len(panels), "four_grid"),
        "scene_id": scene_id,
        "panels": list(panels),
    }
    node.update(kw)
    return node


def codes(flags):
    return [f["code"] for f in flags]


class GeometryTests(unittest.TestCase):
    """A page that does not tile is rejected, not merely discouraged.

    Free-form panel sizes were the first attempt and did not hold: three live
    runs returned pages summing to 1.33, 1.50 and 2.00 of a page even with the
    fractions written into the prompt. A template makes the overflow impossible
    to express.
    """

    def test_the_live_failure_cannot_be_expressed(self):
        """Real output: page 41 carried three splashes across three panels.

        A splash template has exactly one slot, so three panels do not tile.
        """
        flags = geometry_flags({"layout": "splash", "panels": [panel()] * 3}, 41)
        self.assertEqual(codes(flags), ["page_panel_count_mismatch"])
        self.assertEqual(flags[0]["severity"], "error")

    def test_a_splash_alone_is_the_page(self):
        self.assertEqual(codes(geometry_flags({"layout": "splash", "panels": [panel()]}, 1)), [])

    def test_every_template_tiles_at_its_own_slot_count(self):
        for name, slots in PAGE_TEMPLATES.items():
            flags = geometry_flags({"layout": name, "panels": [panel()] * len(slots)}, 2)
            self.assertEqual(codes(flags), [], name)

    def test_too_few_panels_does_not_tile(self):
        flags = geometry_flags({"layout": "seven_beat", "panels": [panel()] * 4}, 3)
        self.assertEqual(codes(flags), ["page_panel_count_mismatch"])

    def test_seven_panels_is_the_ceiling(self):
        self.assertEqual(max(len(v) for v in PAGE_TEMPLATES.values()), MAX_PANELS)
        flags = geometry_flags({"layout": "seven_beat", "panels": [panel()] * 8}, 4)
        self.assertIn("page_overcrowded", codes(flags))

    def test_an_unknown_template_is_an_error(self):
        flags = geometry_flags({"layout": "six halves", "panels": [panel()]}, 4)
        self.assertEqual(codes(flags), ["page_template_unknown"])
        self.assertEqual(flags[0]["severity"], "error")

    def test_a_missing_template_is_an_error(self):
        self.assertEqual(codes(geometry_flags({"panels": [panel()]}, 5)), ["page_template_unknown"])

    def test_an_empty_page_is_an_error(self):
        flags = geometry_flags({"layout": "four_grid", "panels": []}, 9)
        self.assertEqual(codes(flags), ["page_empty"])
        self.assertEqual(flags[0]["severity"], "error")

    def test_panel_area_comes_from_the_template_not_the_panel(self):
        """A panel cannot claim room the page does not have."""
        _, _, frames, _ = synthesise_containers(
            {"pages": [page(1, panel(), panel(), panel(), layout="feature_pair")]}, {}
        )
        self.assertEqual([f["panel"]["size"] for f in frames["frames"]], ["half", "quarter", "quarter"])


class ProjectionTests(unittest.TestCase):
    """Everything downstream reads scene → beat → event → frame."""

    ISSUE = {
        "pages": [
            page(1, panel(image="the lighthouse against slate"), time_of_day="dusk"),
            page(
                2,
                panel(image="she climbs the stair"),
                panel(image="a hand on the rail"),
                panel(image="the logbook open"),
                carries_turn=True,
            ),
            page(
                3,
                panel(image="the door ajar"),
                panel(image="the lens turning"),
                scene_id="scene_002",
            ),
        ],
        "assumptions": ["the storm is stated; the year is not"],
    }

    def setUp(self):
        self.scenes, self.beats, self.frames, self.remarks = synthesise_containers(self.ISSUE, {})

    def test_one_beat_per_page(self):
        beats = [b for v in self.beats["by_scene"].values() for b in v["beats"]]
        self.assertEqual([b["layout"]["page"] for b in beats], [1, 2, 3])

    def test_one_event_and_one_frame_per_panel(self):
        beats = [b for v in self.beats["by_scene"].values() for b in v["beats"]]
        self.assertEqual([len(b["events"]) for b in beats], [1, 3, 2])
        self.assertEqual(len(self.frames["frames"]), 6)

    def test_the_panel_is_the_shot_because_no_frame_pass_follows(self):
        frame = self.frames["frames"][0]
        self.assertEqual(frame["shot_description"], "the lighthouse against slate")
        self.assertEqual(frame["panel"]["size"], "splash")
        self.assertEqual(frame["panel"]["of"], 1)

    def test_page_side_and_spread_are_known_not_measured(self):
        beats = {b["layout"]["page"]: b["layout"] for v in self.beats["by_scene"].values() for b in v["beats"]}
        self.assertEqual(beats[1]["side"], "recto")
        self.assertIsNone(beats[1]["spread"])
        self.assertEqual(beats[2]["side"], "verso")
        self.assertEqual(beats[2]["spread"], [2, 3])

    def test_a_turn_on_a_verso_is_protected(self):
        beats = {b["layout"]["page"]: b["layout"] for v in self.beats["by_scene"].values() for b in v["beats"]}
        self.assertTrue(beats[2]["carries_turn"])
        self.assertTrue(beats[2]["turn_protected"])

    def test_scene_id_groups_pages_into_sequences(self):
        self.assertEqual([s["id"] for s in self.scenes["scenes"]], ["scene_001", "scene_002"])
        self.assertEqual(len(self.beats["by_scene"]["scene_001"]["beats"]), 2)
        self.assertEqual(len(self.beats["by_scene"]["scene_002"]["beats"]), 1)

    def test_scene_titles_survive_when_the_scene_phase_ran(self):
        scenes, _, _, _ = synthesise_containers(
            self.ISSUE, {"scenes": [{"id": "scene_001", "number": 1, "title": "The lamp goes out"}]}
        )
        self.assertEqual(scenes["scenes"][0]["title"], "The lamp goes out")

    def test_assumptions_carry_through(self):
        self.assertEqual(self.scenes["assumptions"], ["the storm is stated; the year is not"])

    def test_an_empty_issue_is_an_error_not_a_crash(self):
        scenes, _beats, frames, remarks = synthesise_containers({"pages": []}, {})
        self.assertEqual(scenes["scenes"], [])
        self.assertEqual(frames["frames"], [])
        self.assertEqual(remarks[0]["code"], "issue_empty")


class CastDeclarationTests(unittest.TestCase):
    """The page declares who is on it; panels draw from that roster.

    A comic beat used to carry `placements: []` and no `state_changes`, so
    `continuity._declared_state_change` returned "" for every beat in an issue.
    The comic was the one format with no way to say a change was intended — every
    state flip between panels read as an undeclared break.
    """

    ROSTER = [{"cast_id": "cast_1", "age_id": "age_1", "state_id": "state_dry"}]

    def issue(self, *pages):
        return {"pages": list(pages)}

    def beats(self, issue, scenes=None):
        _, beats, _, remarks = synthesise_containers(issue, scenes or {})
        return [b for v in beats["by_scene"].values() for b in v["beats"]], remarks

    def test_the_roster_reaches_beat_staging(self):
        beats, remarks = self.beats(
            self.issue(page(1, panel(cast=self.ROSTER), cast=self.ROSTER))
        )
        placement = beats[0]["staging"]["placements"][0]
        self.assertEqual(placement["cast_id"], "cast_1")
        self.assertEqual(placement["state_id"], "state_dry")
        self.assertNotIn("cast_roster_missing", codes(remarks))

    def test_a_declared_change_names_the_panel_it_lands_on(self):
        # The whole point: a comic can now say "she comes in out of the rain",
        # and say which panel it happens in.
        soaked = [{"cast_id": "cast_1", "age_id": "age_1", "state_id": "state_soaked"}]
        beats, _ = self.beats(
            self.issue(
                page(
                    1,
                    panel(cast=self.ROSTER),
                    panel(cast=soaked),
                    cast=self.ROSTER,
                    state_changes=[
                        {
                            "cast_id": "cast_1",
                            "from_state_id": "state_dry",
                            "to_state_id": "state_soaked",
                            "during_panel": 2,
                            "reason": "she comes in out of the rain",
                        }
                    ],
                )
            )
        )
        change = beats[0]["state_changes"][0]
        self.assertEqual(change["during_event_id"], "evt_beat_scene_001_001_002")

        from storyatom.graph.continuity import _declared_state_change

        beat = beats[0]
        self.assertEqual(_declared_state_change(beat, "cast_1", change["during_event_id"]), "event")
        self.assertEqual(_declared_state_change(beat, "cast_1", "evt_beat_scene_001_001_001"), "elsewhere")

    def test_an_out_of_range_panel_index_is_dropped_not_projected(self):
        beats, _ = self.beats(
            self.issue(
                page(
                    1,
                    panel(cast=self.ROSTER),
                    cast=self.ROSTER,
                    state_changes=[
                        {"cast_id": "cast_1", "to_state_id": "state_soaked", "during_panel": 9}
                    ],
                )
            )
        )
        self.assertNotIn("during_event_id", beats[0]["state_changes"][0])

    def test_a_panel_cannot_draw_somebody_the_page_never_declared(self):
        _, remarks = self.beats(
            self.issue(
                page(
                    1,
                    panel(cast=[{"cast_id": "cast_2", "age_id": "age_1", "state_id": "state_dry"}]),
                    cast=self.ROSTER,
                )
            )
        )
        flag = next(f for f in remarks if f["code"] == "cast_undeclared_on_page")
        self.assertEqual(flag["severity"], "error")

    def test_a_panel_restating_a_state_the_page_did_not_change_is_flagged(self):
        _, remarks = self.beats(
            self.issue(
                page(
                    1,
                    panel(cast=[{"cast_id": "cast_1", "age_id": "age_1", "state_id": "state_soaked"}]),
                    cast=self.ROSTER,
                )
            )
        )
        self.assertIn("cast_state_undeclared_on_page", codes(remarks))

    def test_a_declared_empty_roster_is_not_recovered_from_the_panels(self):
        # A landscape splash means nobody, and must keep meaning nobody.
        beats, remarks = self.beats(self.issue(page(1, panel(), cast=[])))
        self.assertEqual(beats[0]["staging"]["placements"], [])
        self.assertNotIn("cast_roster_missing", codes(remarks))

    def test_an_issue_authored_before_the_roster_still_projects(self):
        beats, remarks = self.beats(self.issue(page(1, panel(cast=self.ROSTER))))
        self.assertEqual(
            [p["cast_id"] for p in beats[0]["staging"]["placements"]], ["cast_1"]
        )
        self.assertIn("cast_roster_missing", codes(remarks))

    def test_a_page_cannot_smuggle_in_cast_the_sequence_never_had(self):
        _, remarks = self.beats(
            self.issue(page(1, panel(cast=self.ROSTER), cast=self.ROSTER)),
            {"scenes": [{"id": "scene_001", "entities": {"cast_age_state": [{"cast_id": "cast_9"}]}}]},
        )
        self.assertIn("cast_absent_from_sequence", codes(remarks))


class SubLocationViewTests(unittest.TestCase):
    """A panel points at the geography enrich authored, or it cannot reach it.

    A film frame gets this from `camera_facing_direction`, resolved by the frames
    phase. A comic runs no frames phase, so its panels carried neither a
    sub_location nor a view — three live issues had `camera_facing_direction` on
    0 of 62, 0 of 62 and 0 of 53 frames. The page phase is handed the six
    directional views in its own context and had nowhere to point back with.
    """

    ENRICH = {
        "loc_1": {
            "location_id": "loc_1",
            "interior": {
                "sub_locations": [
                    {
                        "id": "subloc_5",
                        "name": "stair",
                        "north_view": "A lacquered screen stands against the north wall.",
                        "south_view": "The mahogany back wall, and the door to the rear room.",
                    }
                ]
            },
        }
    }

    def issue(self, *panels):
        return {
            "pages": [
                {
                    "page": 1,
                    "scene_id": "scene_001",
                    "main_location_id": "loc_1",
                    "layout": "two_stack" if len(panels) == 2 else "splash",
                    "cast": [],
                    "panels": list(panels),
                }
            ]
        }

    def frames(self, issue):
        _, _, frames, remarks = synthesise_containers(issue, {}, {}, self.ENRICH)
        return frames["frames"], remarks

    def stair(self, **kw):
        return panel(sub_location={"id": "subloc_5", "name": "stair"}, **kw)

    def test_the_view_text_reaches_the_panel(self):
        frames, remarks = self.frames(self.issue(self.stair(view="north"), self.stair(view="south")))
        edges = [f["camera_facing_direction"] for f in frames]
        self.assertEqual([e["view"] for e in edges], ["north_view", "south_view"])
        self.assertIn("lacquered screen", edges[0]["description"])
        self.assertIn("mahogany", edges[1]["description"])
        self.assertEqual(codes(remarks), [])

    def test_the_sub_location_lands_on_the_frame_not_only_the_event(self):
        frames, _ = self.frames(self.issue(self.stair(view="north")))
        self.assertEqual(frames[0]["interior"]["sub_location"]["id"], "subloc_5")

    def test_a_placed_panel_that_does_not_say_which_way_it_looks_is_flagged(self):
        _, remarks = self.frames(self.issue(self.stair()))
        self.assertIn("panel_view_unset", codes(remarks))

    def test_a_direction_outside_the_six_is_flagged(self):
        _, remarks = self.frames(self.issue(self.stair(view="up")))
        self.assertIn("panel_view_unknown", codes(remarks))

    def test_a_panel_in_no_particular_space_needs_no_view(self):
        # A close-up of a hand against nothing. Forcing a direction here would
        # invent geography rather than point at it.
        _, remarks = self.frames(self.issue(panel()))
        self.assertEqual(codes(remarks), [])

    def test_a_missing_enrichment_still_projects_the_direction(self):
        _, _, frames, _ = synthesise_containers(self.issue(self.stair(view="north")), {}, {}, {})
        edge = frames["frames"][0]["camera_facing_direction"]
        self.assertEqual(edge["direction"], "north")
        self.assertEqual(edge["description"], "")


class ShotVarianceTests(unittest.TestCase):
    """Who is in frame is the axis that goes flat first.

    Requiring the cast to be declared invites the roster to be read as a
    checklist — everybody listed, so everybody drawn, in every panel. Measured on
    live issues that is the weak axis: one run drew 53 panels without a single
    one that cut away, and runs of five and six identical framings are common.
    """

    PAIR = [
        {"cast_id": "cast_1", "age_id": "age_1", "state_id": "state_dry"},
        {"cast_id": "cast_2", "age_id": "age_1", "state_id": "state_dry"},
    ]

    def remarks_for(self, *pages):
        _, _, _, remarks = synthesise_containers({"pages": list(pages)}, {})
        return codes(remarks)

    def test_four_panels_on_the_same_faces_is_one_setup(self):
        codes_ = self.remarks_for(
            page(1, *[panel(cast=self.PAIR)] * 2, cast=self.PAIR, layout="two_stack"),
            page(2, *[panel(cast=self.PAIR)] * 2, cast=self.PAIR, layout="two_stack"),
        )
        self.assertIn("panel_framing_flat", codes_)

    def test_three_is_ordinary_and_not_flagged(self):
        # A two-shot, a reverse and a return is normal coverage, not a stuck camera.
        codes_ = self.remarks_for(
            page(1, *[panel(cast=self.PAIR)] * 3, cast=self.PAIR, layout="three_tier"),
            page(2, panel(cast=[self.PAIR[0]]), cast=[self.PAIR[0]], layout="splash"),
        )
        self.assertNotIn("panel_framing_flat", codes_)

    def test_a_run_of_cutaways_is_a_device_not_a_locked_camera(self):
        # Objects and details in sequence carry time and dread. Grouping empty
        # framings as "flat" would flag the strongest thing a comic does.
        codes_ = self.remarks_for(
            page(1, *[panel()] * 4, cast=[], layout="four_grid"),
            page(2, *[panel()] * 2, cast=[], layout="two_stack"),
        )
        self.assertNotIn("panel_framing_flat", codes_)

    def test_narrowing_between_panels_clears_the_run(self):
        codes_ = self.remarks_for(
            page(
                1,
                panel(cast=self.PAIR),
                panel(cast=[self.PAIR[0]]),
                panel(),
                panel(cast=self.PAIR),
                cast=self.PAIR,
                layout="four_grid",
            )
        )
        self.assertNotIn("panel_framing_flat", codes_)

    def test_a_roster_name_no_panel_draws_is_the_checklist_creeping_back(self):
        codes_ = self.remarks_for(
            page(1, panel(cast=[self.PAIR[0]]), cast=self.PAIR, layout="splash")
        )
        self.assertIn("cast_declared_but_unseen", codes_)


class LetteringTests(unittest.TestCase):
    def issue(self, *dialogue):
        return {
            "pages": [
                page(
                    1,
                    panel(dialogue=list(dialogue)),
                    panel(),
                    panel(),
                )
            ]
        }

    def test_dialogue_reaches_beat_and_event_with_its_style(self):
        _, beats, _, _ = synthesise_containers(
            self.issue(
                {"speaker_id": "cast_1", "speaker_name": "Aud", "line": "Dad?", "style": "whisper"}
            ),
            {},
        )
        beat = beats["by_scene"]["scene_001"]["beats"][0]
        self.assertTrue(beat["dialogue_present"])
        self.assertEqual(beat["dialogue_block"][0]["style"], "whisper")
        self.assertEqual(beat["events"][0]["dialogue_block"][0]["line"], "Dad?")

    def test_an_unknown_style_falls_back_to_a_balloon(self):
        _, beats, _, _ = synthesise_containers(
            self.issue({"speaker_id": "cast_1", "line": "Dad?", "style": "skywriting"}), {}
        )
        self.assertEqual(
            beats["by_scene"]["scene_001"]["beats"][0]["dialogue_block"][0]["style"], "balloon"
        )

    def test_a_silent_panel_is_marked_on_its_frame(self):
        _, _, frames, _ = synthesise_containers(self.issue(), {})
        self.assertTrue(all(f["panel"]["silent"] for f in frames["frames"]))

    def test_casing_is_not_meaning(self):
        _, beats, _, remarks = synthesise_containers(
            self.issue({"speaker_id": "cast_2", "line": "Aud?", "style": "OFF_PANEL"}), {}
        )
        block = beats["by_scene"]["scene_001"]["beats"][0]["dialogue_block"]
        self.assertEqual(block[0]["style"], "off_panel")
        self.assertNotIn("lettering_style_unknown", codes(remarks))

    def test_a_near_miss_is_reported_not_repaired(self):
        """`off-panel` is not `off_panel`, and nothing rewrites it into one.

        The set of ways a token can be misspelled is open, so a repair table can
        only chase the variants already seen — and each entry it does cover hides
        an authoring fault instead of surfacing it. The prompt names the six
        tokens; the agent is responsible for using one.
        """
        for written in ("off-panel", "off panel"):
            with self.subTest(written=written):
                _, beats, _, remarks = synthesise_containers(
                    self.issue({"speaker_id": "cast_2", "line": "Aud?", "style": written}), {}
                )
                block = beats["by_scene"]["scene_001"]["beats"][0]["dialogue_block"]
                self.assertEqual(block[0]["style"], "balloon")
                self.assertIn("lettering_style_unknown", codes(remarks))

    def test_a_style_that_is_not_a_style_is_reported_not_swallowed(self):
        _, beats, _, remarks = synthesise_containers(
            self.issue({"speaker_id": "cast_1", "line": "Dad?", "style": "skywriting"}), {}
        )
        self.assertEqual(
            beats["by_scene"]["scene_001"]["beats"][0]["dialogue_block"][0]["style"], "balloon"
        )
        self.assertIn("lettering_style_unknown", codes(remarks))

    def test_a_quoted_line_keeps_the_coordinate_it_was_lifted_from(self):
        """The scene phase edges every spoken line to a `dg` coordinate.

        A live comic issue carried none — 0 of 30 lines — not because the agent
        refused but because `_dialogue` emitted a fixed shape with nowhere to put
        one. Film managed 392 of 392 on the same source.
        """
        excerpt = {"in": [14, 0], "out": [14, 48], "cat": "dg"}
        _, beats, _, _ = synthesise_containers(
            self.issue(
                {"speaker_id": "cast_1", "line": "Dad?", "style": "balloon", "excerpt": excerpt}
            ),
            {},
        )
        line = beats["by_scene"]["scene_001"]["beats"][0]["dialogue_block"][0]
        self.assertEqual(line["excerpt"], excerpt)

    def test_an_invented_line_gains_no_empty_coordinate(self):
        _, beats, _, _ = synthesise_containers(
            self.issue({"speaker_id": "cast_1", "line": "Dad?", "style": "balloon"}), {}
        )
        self.assertNotIn(
            "excerpt", beats["by_scene"]["scene_001"]["beats"][0]["dialogue_block"][0]
        )

    def test_a_comic_frame_carries_its_own_lines_like_a_film_frame(self):
        """`normalize_frame` gives a film frame `dialogue_block`; a comic frame
        had none, so every check reading dialogue off a frame saw a silent issue.
        """
        _, _, frames, _ = synthesise_containers(
            self.issue(
                {"speaker_id": "cast_1", "speaker_name": "Aud", "line": "Dad?", "style": "whisper"}
            ),
            {},
        )
        first = frames["frames"][0]
        self.assertEqual(first["dialogue_block"][0]["line"], "Dad?")
        self.assertEqual(first["dialogue_block"][0]["style"], "whisper")


class ViewMonotonyTests(unittest.TestCase):
    """The camera is held to the same standard as the tiling and the framing.

    A view was checked for existing and for being one of the six, never for
    varying, so an issue could face one direction from first page to last and
    pass cleanly. A live issue did: 72 panels, `north` on every one, while its
    predecessor from the same source turned the camera five ways.
    """

    def _issue(self, views):
        pages = []
        for i in range(0, len(views), 3):
            chunk = views[i:i + 3]
            pages.append(page(1 + i // 3, *[panel(view=v) for v in chunk]))
        return {"pages": pages}

    def test_one_direction_across_a_whole_issue_is_reported(self):
        _, _, _, remarks = synthesise_containers(self._issue(["north"] * 12), {})
        self.assertIn("issue_view_monotone", codes(remarks))

    def test_a_turning_camera_is_not_reported(self):
        views = ["north", "south", "northeast", "west"] * 3
        _, _, _, remarks = synthesise_containers(self._issue(views), {})
        self.assertNotIn("issue_view_monotone", codes(remarks))

    def test_a_camera_that_barely_turns_is_still_reported(self):
        """Checking for a *single* direction let 93% through.

        A live issue used three directions and still faced north on 62 of its 66
        panels, so the uniqueness test reported clean on a camera that had
        effectively stopped moving. The issue that varied honestly ran 35% on its
        most-used direction.
        """
        views = ["north"] * 14 + ["south", "northeast"]
        _, _, _, remarks = synthesise_containers(self._issue(views), {})
        self.assertIn("issue_view_monotone", codes(remarks))

    def test_a_dominant_but_reasonable_direction_is_not_reported(self):
        # 8 of 16 north — a scene weighted toward one wall, still composed.
        views = ["north"] * 8 + ["south"] * 4 + ["east"] * 2 + ["west"] * 2
        _, _, _, remarks = synthesise_containers(self._issue(views), {})
        self.assertNotIn("issue_view_monotone", codes(remarks))

    def test_a_short_sequence_may_honestly_hold_one_angle(self):
        _, _, _, remarks = synthesise_containers(self._issue(["north"] * 3), {})
        self.assertNotIn("issue_view_monotone", codes(remarks))


class ComicContinuitySweepTests(unittest.TestCase):
    """The pictorial sweep lives in `phase_frames`, which a comic never runs.

    Until it was wired in here, an issue was checked for geometry, roster and
    view and for nothing else — a live run drew one character in another's
    wardrobe state across three panels and said nothing.
    """

    def issue(self, **panel_kwargs):
        return {"pages": [page(1, panel(**panel_kwargs), panel(), panel())]}

    def test_a_state_that_is_not_on_the_sheet_is_caught(self):
        enrich = {"cast": {"cast_1": {"ages": [{"age_id": "age_now", "states": [{"id": "state_a"}]}]}}}
        _, _, _, remarks = synthesise_containers(
            self.issue(cast=[{"cast_id": "cast_1", "age_id": "age_now", "state_id": "state_borrowed"}]),
            {},
            None,
            None,
            enrich,
        )
        self.assertIn("appearance_state_unknown", codes(remarks))

    def test_the_sweep_is_silent_without_enrichments(self):
        # No sheet means nothing to check against, not everything is wrong.
        _, _, _, remarks = synthesise_containers(self.issue(), {})
        self.assertNotIn("appearance_state_unknown", codes(remarks))


class ShippedExampleTests(unittest.TestCase):
    """The example is the shape contract, so it must not model the wrong thing."""

    def setUp(self):
        raw = json.loads(
            (Path(__file__).resolve().parents[1] / "schemas" / "pages_graph_example.json").read_text()
        )
        self.example = {k: v for k, v in raw.items() if k != "_note"}

    def test_the_example_is_geometrically_drawable(self):
        _, _, _, remarks = synthesise_containers(self.example, {})
        self.assertEqual(codes(remarks), [])

    def test_the_example_puts_its_reveal_after_the_turn(self):
        _, beats, _, _ = synthesise_containers(self.example, {})
        turns = [
            b["layout"]
            for v in beats["by_scene"].values()
            for b in v["beats"]
            if b["layout"]["carries_turn"]
        ]
        self.assertTrue(turns)
        self.assertTrue(all(t["turn_protected"] for t in turns))

    def test_the_example_varies_panel_count_page_to_page(self):
        _, beats, _, _ = synthesise_containers(self.example, {})
        counts = [
            b["layout"]["panels"]
            for v in beats["by_scene"].values()
            for b in sorted(v["beats"], key=lambda x: x["layout"]["page"])
        ]
        self.assertFalse(any(a == b for a, b in pairwise(counts)), counts)

    def test_the_example_speaks(self):
        """The example used to model the failure it is supposed to prevent.

        Live issues came back with 2 lines across 43 panels, 3 across 73, all of
        them captions. The example was teaching exactly that: two lines in seven
        panels, neither of them speech.
        """
        panels = [p for page in self.example["pages"] for p in page["panels"]]
        lines = [line for p in panels for line in (p.get("dialogue") or [])]
        self.assertGreaterEqual(len(lines), len(panels) / 2)
        styles = {line["style"] for line in lines}
        self.assertIn("balloon", styles, "a caption is not a substitute for speech")
        self.assertGreaterEqual(len(styles), 4, f"only {styles} demonstrated")

    def test_the_example_uses_every_template_it_asks_for(self):
        # The spread is the instrument live runs never reach for — zero uses
        # across eleven issues — so the contract has to show one.
        layouts = {page["layout"] for page in self.example["pages"]}
        self.assertIn("spread", layouts)
        self.assertTrue(layouts <= set(PAGE_TEMPLATES), layouts - set(PAGE_TEMPLATES))

    def test_a_voice_from_off_panel_is_not_on_the_roster(self):
        # Heard, not seen. The roster is who is drawn, so an off_panel speaker
        # belongs to the lettering and not to the page's cast.
        _, beats, _, remarks = synthesise_containers(self.example, {})
        placed = {
            r["cast_id"]
            for v in beats["by_scene"].values()
            for b in v["beats"]
            for r in b["staging"]["placements"]
        }
        speakers = {
            line["speaker_id"]
            for page in self.example["pages"]
            for p in page["panels"]
            for line in (p.get("dialogue") or [])
        }
        self.assertTrue(speakers - placed, "no off-panel voice demonstrated")
        self.assertEqual(codes(remarks), [])


class ComicPipelineShapeTests(unittest.TestCase):
    def test_comic_runs_pages_instead_of_beats_and_frames(self):
        from storyatom.policy import resolve_policy

        plan = resolve_policy("balanced", "comic").scope.phase_plan
        self.assertIn("pages", plan)
        self.assertNotIn("beats", plan)
        self.assertNotIn("frames", plan)
        self.assertNotIn("layout", plan)
        self.assertEqual(plan.index("pages"), plan.index("scenes") + 1)

    def test_no_other_scope_runs_pages(self):
        from storyatom.policy import SCOPE_KEYS, resolve_policy

        for scope in SCOPE_KEYS:
            plan = resolve_policy("balanced", scope).scope.phase_plan
            self.assertEqual("pages" in plan, scope == "comic", scope)


class SequenceOrderTests(unittest.TestCase):
    """An issue runs each sequence once, in order, and ends where the story ends.

    Live output covered every sequence across pages 1-13, reached the ending,
    then restarted at sequence 6 for pages 14-18 — padding to reach the page
    floor by replaying the middle after the ending.
    """

    def issue(self, scene_ids):
        return {
            "pages": [
                page(n, panel(), scene_id=sid, layout="splash")
                for n, sid in enumerate(scene_ids, start=1)
            ]
        }

    def test_a_replayed_sequence_is_dropped_not_shipped(self):
        """Padding is removed and the issue runs short, visibly, as with a cut."""
        _, beats, frames, remarks = synthesise_containers(
            self.issue(["scene_001", "scene_002", "scene_003", "scene_002"]), {}
        )
        replays = [r for r in remarks if r["code"] == "page_sequence_replayed"]
        self.assertEqual(len(replays), 1)
        self.assertIn("scene_002", replays[0]["path"])
        order = [
            b["parent_scene_id"]
            for b in sorted(
                (b for v in beats["by_scene"].values() for b in v["beats"]),
                key=lambda x: x["layout"]["page"],
            )
        ]
        self.assertEqual(order, ["scene_001", "scene_002", "scene_003"])
        self.assertEqual(len(frames["frames"]), 3)

    def test_pages_are_renumbered_contiguously_after_a_drop(self):
        """Dropping leaves gaps, and every turn decision depends on the parity."""
        _, beats, _, _ = synthesise_containers(
            self.issue(["scene_001", "scene_002", "scene_001", "scene_003"]), {}
        )
        pages = sorted(b["layout"]["page"] for v in beats["by_scene"].values() for b in v["beats"])
        self.assertEqual(pages, [1, 2, 3])
        sides = {
            b["layout"]["page"]: b["layout"]["side"]
            for v in beats["by_scene"].values()
            for b in v["beats"]
        }
        self.assertEqual(sides, {1: "recto", 2: "verso", 3: "recto"})

    def test_consecutive_pages_in_one_sequence_are_fine(self):
        _, _, _, remarks = synthesise_containers(
            self.issue(["scene_001", "scene_001", "scene_001", "scene_002"]), {}
        )
        self.assertNotIn("page_sequence_replayed", codes(remarks))

    def test_sequences_running_once_in_order_are_clean(self):
        _, _, _, remarks = synthesise_containers(
            self.issue(["scene_001", "scene_002", "scene_003"]), {}
        )
        self.assertNotIn("page_sequence_replayed", codes(remarks))


class SpreadTests(unittest.TestCase):
    """One image across two facing pages — the apex instrument.

    The two pages a reader sees at once are a verso and the recto after it, so a
    spread that opens on a recto is two half-pictures with a fold through it.
    """

    def test_a_spread_consumes_two_pages(self):
        self.assertEqual(TEMPLATE_SPAN["spread"], 2)
        _, beats, _, _ = synthesise_containers(
            {
                "pages": [
                    page(1, panel(), layout="splash"),
                    page(2, panel(), layout="spread"),
                    page(4, panel(), panel(), panel(), layout="three_tier"),
                ]
            },
            {},
        )
        pages = sorted(b["layout"]["page"] for v in beats["by_scene"].values() for b in v["beats"])
        self.assertEqual(pages, [1, 2, 4])

    def test_a_spread_covers_the_pair_it_opens(self):
        _, beats, _, _ = synthesise_containers(
            {"pages": [page(1, panel(), layout="splash"), page(2, panel(), layout="spread")]}, {}
        )
        spread = next(
            b["layout"]
            for v in beats["by_scene"].values()
            for b in v["beats"]
            if b["layout"]["template"] == "spread"
        )
        self.assertEqual(spread["spread"], [2, 3])
        self.assertEqual(spread["spans"], 2)

    def test_a_spread_opening_on_a_recto_is_an_error(self):
        flags = geometry_flags({"layout": "spread", "panels": [panel()]}, 3)
        self.assertEqual(codes(flags), ["page_spread_off_fold"])
        self.assertEqual(flags[0]["severity"], "error")

    def test_a_spread_opening_on_a_verso_is_clean(self):
        self.assertEqual(codes(geometry_flags({"layout": "spread", "panels": [panel()]}, 4)), [])

    def test_a_dropped_page_that_moves_a_spread_across_the_fold_is_reported(self):
        # `geometry_flags` checked the fold before the replayed page was
        # dropped. Dropping it moves the spread from page 4 to page 3, and a
        # spread on a recto is the one thing this whole arithmetic exists for.
        _, beats, _, remarks = synthesise_containers(
            {
                "pages": [
                    page(1, panel(), scene_id="scene_001", layout="splash"),
                    page(2, panel(), scene_id="scene_002", layout="splash"),
                    page(3, panel(), scene_id="scene_001", layout="splash"),
                    page(4, panel(), scene_id="scene_003", layout="spread"),
                ]
            },
            {},
        )
        spread = next(
            b["layout"]
            for v in beats["by_scene"].values()
            for b in v["beats"]
            if b["layout"]["template"] == "spread"
        )
        self.assertEqual(spread["page"], 3)
        self.assertIn("page_spread_off_fold", codes(remarks))

    def test_an_empty_page_still_consumes_its_spread(self):
        # A spread that carries no panels is already an error, but if it does not
        # consume both its pages every page after it flips recto to verso.
        _, beats, _, remarks = synthesise_containers(
            {
                "pages": [
                    page(1, panel(), layout="splash"),
                    {"page": 2, "layout": "spread", "scene_id": "scene_001", "panels": []},
                    page(4, panel(), layout="splash"),
                ]
            },
            {},
        )
        pages = sorted(b["layout"]["page"] for v in beats["by_scene"].values() for b in v["beats"])
        self.assertEqual(pages, [1, 4])
        self.assertIn("page_empty", codes(remarks))

    def test_a_flat_run_names_the_pages_it_means(self):
        # Positions and page numbers diverge the moment a spread exists, and the
        # remark names pages, so it has to be read back through the layout.
        _, _, _, remarks = synthesise_containers(
            {
                "pages": [
                    page(1, panel(), panel(), layout="two_stack"),
                    page(2, panel(), layout="spread"),
                    page(4, panel(), panel(), layout="two_stack"),
                    page(5, panel(), panel(), layout="two_stack"),
                    page(6, panel(), panel(), layout="two_stack"),
                ]
            },
            {},
        )
        flat = [r for r in remarks if r["code"] == "page_rhythm_flat"]
        self.assertEqual([r["path"] for r in flat], ["pages 4-6"])


class AnIssueHasNoPageBandTests(unittest.TestCase):
    """A page budget is the wrong instrument for this form, in both directions.

    There was one — `page_band`, built from a declared 22-page count and running
    18-33 around it. A 52-line pitch was held to the 18-page floor, told a
    complete story in 13, and reached 18 by replaying five pages of its own
    middle. A 479-line script was held to the 33-page ceiling and dropped 356 of
    its lines to stay inside it: 356 errors, re-asked four times, unfixable,
    because 479 lines do not go into 33 pages at any believable balloon density.
    Padding and dropping were both the *compliant* answer rather than a lapse.

    Both are one fault — a number taken from the format deciding a question only
    the story can answer — so the band is gone rather than retuned. A short film
    is the format that should be bounded, and it still is, by its scene and beat
    bands.
    """

    def policy(self, scope="comic"):
        from storyatom.policy import resolve_policy

        return resolve_policy("balanced", scope)

    def test_the_band_is_gone_rather_than_set_to_zero(self):
        """A band that always evaluates to nothing is a trap, not a removal."""
        self.assertFalse(hasattr(self.policy(), "page_band"))

    def test_no_scope_declares_a_page_count(self):
        from storyatom.policy import SCOPE_KEYS

        for scope in SCOPE_KEYS:
            with self.subTest(scope=scope):
                self.assertFalse(hasattr(self.policy(scope).scope, "page_count"))

    def test_the_short_film_keeps_the_bands_that_bound_it(self):
        short = self.policy("short-film")
        self.assertGreater(short.scene_target(), 0)
        self.assertGreaterEqual(short.scene_ceiling(), short.scene_target())
        self.assertGreater(short.beat_ceiling(), 0)

    def test_a_page_count_is_reported_but_is_never_drift(self):
        from storyatom.graph.adherence import scope_adherence

        adherence = scope_adherence(
            {"stats": {"scenes": 4, "beats": 97, "events": 300, "frames": 300}}, self.policy()
        )
        pages = next(m for m in adherence["measures"] if m["measure"] == "pages")
        self.assertEqual(pages["value"], 97)
        self.assertEqual(pages["state"], "unbanded")
        self.assertNotIn("pages", " ".join(adherence["drift"]))

    def test_a_ninety_seven_page_issue_is_in_scope(self):
        """The old band called anything over 33 pages drift."""
        from storyatom.graph.adherence import scope_adherence

        adherence = scope_adherence(
            {"stats": {"scenes": 4, "beats": 97, "events": 300, "frames": 300}}, self.policy()
        )
        self.assertTrue(adherence["in_scope"])


class FrameAtmosphereTests(unittest.TestCase):
    """Synthesised frames still need the atmosphere cascade run over them.

    Comic frames are built here rather than written by a frame phase, and the
    first version of this module skipped the resolution entirely — a live issue
    came back with 58 frames carrying no register at all, so the `life` a page
    authored never reached its own panels.
    """

    WORLD = {
        "genre": "drama",
        "tone": "noir",
        "light_signature": "lantern and shadow",
        "population": "no room in this quarter is ever private",
    }
    SCENES = {"scenes": [{"id": "scene_001", "atmosphere": {"palette": "lantern gold"}}]}

    def frame(self, page_atmosphere, **kw):
        issue = {
            "pages": [
                page(1, panel(), panel(), layout="two_stack",
                     atmosphere=page_atmosphere, **kw)
            ]
        }
        _, _, frames, _ = synthesise_containers(issue, self.SCENES, self.WORLD)
        return frames["frames"][0]["atmosphere"]

    def test_a_comic_frame_carries_a_resolved_register(self):
        a = self.frame({"mood": "held breath"})
        self.assertEqual(a["genre"], "drama")
        self.assertEqual(a["palette"], "lantern gold")
        self.assertEqual(a["light"], "lantern and shadow")

    def test_the_life_a_page_authored_reaches_its_panels(self):
        a = self.frame({"life": "thirty guests, a quartet, servers with trays"})
        self.assertEqual(a["life"], "thirty guests, a quartet, servers with trays")
        self.assertEqual(a["inherited_from"]["life"], "beat")

    def test_a_page_that_says_nothing_inherits_the_world_population(self):
        a = self.frame({"mood": "quiet"})
        self.assertIn("ever private", a["life"])
        self.assertEqual(a["inherited_from"]["life"], "world")

    def test_time_of_day_comes_from_the_page(self):
        a = self.frame({"mood": "quiet"}, time_of_day="night")
        self.assertEqual(a["time_of_day"], "night")


if __name__ == "__main__":
    unittest.main()
