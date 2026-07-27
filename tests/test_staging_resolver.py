"""Deterministic frame geometry derived from beat staging."""

from __future__ import annotations

import unittest

from storyatom.graph.normalize import (
    DIRECTION_ENUM,
    normalize_beat_staging,
    normalize_depth_ring,
    placement_at_event,
)
from storyatom.graph.staging import (
    apply_staging_to_visible,
    DEGREES_PER_SECTOR,
    axis_flags,
    direction_index,
    eyeline_flags,
    field_of_view,
    offset_degrees,
    parse_focal_length,
    resolve_frame_staging,
    resolve_placement_in_frame,
    sector_offset,
    staging_preview,
)


class TestDirectionArithmetic(unittest.TestCase):
    def test_enum_is_in_clockwise_angular_order(self):
        """The whole resolver relies on consecutive indices being 60 degrees apart."""
        expected = ("northwest", "north", "northeast", "southeast", "south", "southwest")
        self.assertEqual(DIRECTION_ENUM, expected)
        self.assertEqual(DEGREES_PER_SECTOR, 60)

    def test_sector_offset_wraps(self):
        self.assertEqual(sector_offset("north", "north"), 0)
        self.assertEqual(sector_offset("north", "northeast"), 1)
        self.assertEqual(sector_offset("north", "south"), 3)
        self.assertEqual(sector_offset("north", "northwest"), 5)
        # wrap across the end of the tuple
        self.assertEqual(sector_offset("northwest", "north"), 1)
        self.assertEqual(sector_offset("southwest", "north"), 2)

    def test_offset_degrees_is_signed(self):
        self.assertEqual(offset_degrees(0), 0)
        self.assertEqual(offset_degrees(1), 60)
        self.assertEqual(offset_degrees(3), 180)
        self.assertEqual(offset_degrees(4), -120)
        self.assertEqual(offset_degrees(5), -60)

    def test_unresolvable_direction_returns_none(self):
        self.assertIsNone(direction_index("up"))
        self.assertIsNone(sector_offset("north", "sideways"))


class TestFocalLength(unittest.TestCase):
    def test_parses_prose(self):
        self.assertEqual(parse_focal_length("50mm equivalent"), 50)
        self.assertEqual(parse_focal_length("35 mm"), 35)
        self.assertEqual(parse_focal_length(85), 85)
        self.assertIsNone(parse_focal_length("wide"))

    def test_wider_lens_sees_more(self):
        self.assertGreater(field_of_view("24mm"), field_of_view("50mm"))
        self.assertGreater(field_of_view("50mm"), field_of_view("135mm"))

    def test_unknown_focal_length_falls_back(self):
        self.assertEqual(field_of_view(None), field_of_view("50mm"))


class TestPlacementInFrame(unittest.TestCase):
    def placement(self, **kw):
        base = {
            "cast_id": "cast_1",
            "sector": "north",
            "facing": "south",
            "depth_ring": "mid",
            "in_room": True,
        }
        base.update(kw)
        return base

    def test_subject_ahead_facing_lens(self):
        out = resolve_placement_in_frame(self.placement(), "north", focal_length="50mm")
        self.assertEqual(out["screen_position"], "centre")
        self.assertEqual(out["facing_to_lens"], "front to lens")
        self.assertTrue(out["in_shot"])

    def test_opposite_sectors_share_a_frame(self):
        """The two-shot: a lens facing south sees subjects on both sides of centre.

        Regression for the centre-camera model, which put anyone in the opposite
        sector behind the lens and made shot-reverse-shot impossible.
        """
        near = resolve_placement_in_frame(
            self.placement(sector="north"), "south", focal_length="50mm"
        )
        far = resolve_placement_in_frame(
            self.placement(sector="south"), "south", focal_length="50mm"
        )
        self.assertTrue(near["in_shot"])
        self.assertTrue(far["in_shot"])
        self.assertEqual(near["screen_position"], "centre")
        self.assertEqual(far["screen_position"], "centre")
        # Same bearing, different depth — that is what makes it a two-shot.
        self.assertLess(near["distance_from_lens"], far["distance_from_lens"])

    def test_subject_behind_the_lens_is_out_of_frame(self):
        """Standing behind a placed camera still resolves as behind it."""
        out = resolve_placement_in_frame(
            self.placement(sector="north", ring="near"),
            "south",
            focal_length="50mm",
            camera_position_sector="south",
        )
        self.assertEqual(out["screen_position"], "behind camera")
        self.assertFalse(out["in_shot"])

    def test_subject_facing_same_way_as_lens_shows_back(self):
        out = resolve_placement_in_frame(
            self.placement(facing="north"), "north", focal_length="50mm"
        )
        self.assertEqual(out["facing_to_lens"], "back to lens")

    def test_screen_sides_are_mirrored(self):
        right = resolve_placement_in_frame(
            self.placement(sector="northeast"), "north", focal_length="24mm"
        )
        left = resolve_placement_in_frame(
            self.placement(sector="northwest"), "north", focal_length="24mm"
        )
        self.assertEqual(right["screen_position"], "screen right")
        self.assertEqual(left["screen_position"], "screen left")

    def test_long_lens_crops_out_what_a_normal_lens_keeps(self):
        """Same placement, same camera — only the lens angle decides framing."""
        normal = resolve_placement_in_frame(
            self.placement(sector="northeast"), "north", focal_length="35mm"
        )
        long_lens = resolve_placement_in_frame(
            self.placement(sector="northeast"), "north", focal_length="135mm"
        )
        self.assertTrue(normal["in_shot"])
        self.assertFalse(long_lens["in_shot"])
        self.assertEqual(normal["offset_degrees"], long_lens["offset_degrees"])

    def test_out_of_room_is_never_in_shot(self):
        out = resolve_placement_in_frame(
            self.placement(in_room=False), "north", focal_length="24mm"
        )
        self.assertFalse(out["in_shot"])

    def test_profile_is_representable_once_bearings_are_continuous(self):
        """Sector arithmetic could only ever give 60-degree steps; bearings can hit 90."""
        out = resolve_placement_in_frame(
            self.placement(sector="northeast", facing="southeast"),
            "north",
            focal_length="50mm",
        )
        self.assertEqual(out["facing_to_lens"], "profile")

    def test_facing_is_measured_against_the_line_back_to_the_lens(self):
        out = resolve_placement_in_frame(
            self.placement(sector="north", facing="south"), "north", focal_length="50mm"
        )
        self.assertEqual(out["facing_to_lens"], "front to lens")
        self.assertEqual(out["facing_off_lens_degrees"], 0.0)

    def test_unresolved_sector_degrades_without_raising(self):
        out = resolve_placement_in_frame(
            self.placement(sector=None), "north", focal_length="50mm"
        )
        self.assertFalse(out["in_shot"])
        self.assertIn("undetermined", out)


class TestStagingNormalize(unittest.TestCase):
    def events(self):
        return [
            {"id": "evt_1", "entities": {"cast_age_state": [{"cast_id": "cast_1"}]}},
            {"id": "evt_2", "entities": {"cast_age_state": [{"cast_id": "cast_1"}]}},
            {"id": "evt_3", "entities": {"cast_age_state": [{"cast_id": "cast_1"}]}},
        ]

    def test_depth_ring_aliases(self):
        self.assertEqual(normalize_depth_ring("foreground"), "near")
        self.assertEqual(normalize_depth_ring("mid-ground"), "mid")
        self.assertEqual(normalize_depth_ring("BACKGROUND"), "far")
        self.assertIsNone(normalize_depth_ring("elsewhere"))

    def test_placement_without_cast_id_is_dropped(self):
        remarks = []
        out = normalize_beat_staging(
            {
                "placements": [
                    {"sector": "north"},
                    {"cast_id": "prop_1", "sector": "north"},
                    {"cast_id": "cast_1", "sector": "south"},
                ]
            },
            events=self.events(),
            remarks=remarks,
        )
        self.assertEqual([p["cast_id"] for p in out["placements"]], ["cast_1"])
        self.assertEqual(
            [r["code"] for r in remarks].count("staging_placement_dropped"), 2
        )

    def test_wholly_unusable_staging_returns_none(self):
        remarks = []
        out = normalize_beat_staging(
            {"placements": [{"sector": "north"}]},
            events=[{"id": "evt_1"}],
            remarks=remarks,
        )
        self.assertIsNone(out)
        self.assertIn("staging_placement_dropped", [r["code"] for r in remarks])

    def test_duplicate_placement_keeps_first(self):
        remarks = []
        out = normalize_beat_staging(
            {
                "placements": [
                    {"cast_id": "cast_1", "sector": "north"},
                    {"cast_id": "cast_1", "sector": "south"},
                ]
            },
            events=self.events(),
            remarks=remarks,
        )
        self.assertEqual(len(out["placements"]), 1)
        self.assertEqual(out["placements"][0]["sector"], "north")
        self.assertIn("staging_placement_duplicate", [r["code"] for r in remarks])

    def test_transition_must_anchor_to_an_event_in_this_beat(self):
        remarks = []
        out = normalize_beat_staging(
            {
                "placements": [{"cast_id": "cast_1", "sector": "north"}],
                "transitions": [
                    {"cast_id": "cast_1", "after_event_id": "evt_from_another_beat", "to_sector": "south"}
                ],
            },
            events=self.events(),
            remarks=remarks,
        )
        self.assertEqual(out["transitions"], [])
        self.assertIn("staging_transition_unanchored", [r["code"] for r in remarks])

    def test_transition_that_changes_nothing_is_dropped(self):
        remarks = []
        out = normalize_beat_staging(
            {
                "placements": [{"cast_id": "cast_1", "sector": "north"}],
                "transitions": [{"cast_id": "cast_1", "after_event_id": "evt_1"}],
            },
            events=self.events(),
            remarks=remarks,
        )
        self.assertEqual(out["transitions"], [])
        self.assertIn("staging_transition_empty", [r["code"] for r in remarks])

    def test_cast_present_but_unplaced_is_remarked(self):
        remarks = []
        normalize_beat_staging(
            {"placements": [{"cast_id": "cast_9", "sector": "north"}]},
            events=self.events(),
            remarks=remarks,
        )
        codes = [r["code"] for r in remarks]
        self.assertIn("staging_cast_unplaced", codes)

    def test_sub_location_inferred_from_events(self):
        events = [{"id": "evt_1", "interior": {"sub_location": {"id": "subloc_hall"}}}]
        out = normalize_beat_staging(
            {"placements": [{"cast_id": "cast_1", "sector": "north"}]},
            events=events,
        )
        self.assertEqual(out["sub_location_id"], "subloc_hall")

    def test_empty_staging_returns_none(self):
        self.assertIsNone(normalize_beat_staging(None, events=[]))
        self.assertIsNone(normalize_beat_staging({}, events=[]))


class TestReviewRegressions(unittest.TestCase):
    """Findings from automated review on PR #13."""

    def events(self):
        return [{"id": "evt_1"}, {"id": "evt_2"}, {"id": "evt_3"}]

    def test_transition_anchors_survive_event_id_rewriting(self):
        """normalize rewrites event ids; a transition naming the authored id must still bind."""
        remarks = []
        out = normalize_beat_staging(
            {
                "placements": [{"cast_id": "cast_1", "sector": "north"}],
                "transitions": [
                    {"cast_id": "cast_1", "after_event_id": "beat1_evt_a", "to_sector": "south"}
                ],
            },
            events=self.events(),
            remarks=remarks,
            id_map={"beat1_evt_a": "evt_2"},
        )
        self.assertEqual(len(out["transitions"]), 1)
        self.assertEqual(out["transitions"][0]["after_event_id"], "evt_2")
        self.assertNotIn("staging_transition_unanchored", [r["code"] for r in remarks])

    def test_in_room_false_as_a_string_is_not_true(self):
        out = normalize_beat_staging(
            {"placements": [{"cast_id": "cast_1", "sector": "north", "in_room": "false"}]},
            events=self.events(),
        )
        self.assertFalse(out["placements"][0]["in_room"])

    def test_position_blob_does_not_become_a_bogus_sector(self):
        """normalize_facing_direction substring-matches, so a dict must not reach it."""
        remarks = []
        out = normalize_beat_staging(
            {"placements": [{"cast_id": "cast_1", "position": {"note": "by the north wall"}}]},
            events=self.events(),
            remarks=remarks,
        )
        self.assertNotIn("sector", out["placements"][0])
        self.assertIn("staging_sector_missing", [r["code"] for r in remarks])

    def test_transitions_apply_in_anchor_order_not_authored_order(self):
        staging = {
            "placements": [{"cast_id": "cast_1", "sector": "north", "depth_ring": "mid"}],
            "transitions": [
                {"cast_id": "cast_1", "after_event_id": "evt_2", "to_sector": "south"},
                {"cast_id": "cast_1", "after_event_id": "evt_1", "to_sector": "northeast"},
            ],
        }
        order = ["evt_1", "evt_2", "evt_3"]
        # Written out of order; the evt_2 move must still be the one that lands last.
        final = placement_at_event(staging, "cast_1", "evt_3", event_order=order)
        self.assertEqual(final["sector"], "south")
        mid = placement_at_event(staging, "cast_1", "evt_2", event_order=order)
        self.assertEqual(mid["sector"], "northeast")

    def test_non_dict_position_does_not_raise(self):
        frame = {"visible": {"cast_age_state": [{"cast_id": "cast_1", "position": "mid-ground, facing away"}]}}
        resolved = {
            "placements": [
                {"cast_id": "cast_1", "sector": "north", "facing": "south", "depth_ring": "mid",
                 "screen_position": "centre", "in_shot": True}
            ]
        }
        out = apply_staging_to_visible(frame, resolved)
        pos = out["visible"]["cast_age_state"][0]["position"]
        self.assertEqual(pos["facing"], "south")
        self.assertIn("mid-ground", pos["authored_note"])


class TestPlacementPersistence(unittest.TestCase):
    ORDER = ["evt_1", "evt_2", "evt_3"]

    def staging(self, **transition):
        base = {"cast_id": "cast_1", "to_sector": "south"}
        base.update(transition)
        return {
            "sub_location_id": "subloc_1",
            "placements": [
                {"cast_id": "cast_1", "sector": "north", "facing": "south", "depth_ring": "mid"}
            ],
            "transitions": [base],
        }

    def sector_at(self, staging, event):
        return placement_at_event(staging, "cast_1", event, event_order=self.ORDER)["sector"]

    def test_placement_holds_without_a_transition(self):
        staging = {
            "placements": [{"cast_id": "cast_1", "sector": "north", "depth_ring": "mid"}],
            "transitions": [],
        }
        for event in self.ORDER:
            self.assertEqual(self.sector_at(staging, event), "north")

    def test_during_event_applies_on_that_event(self):
        staging = self.staging(during_event_id="evt_2")
        self.assertEqual(self.sector_at(staging, "evt_1"), "north")
        self.assertEqual(self.sector_at(staging, "evt_2"), "south")
        self.assertEqual(self.sector_at(staging, "evt_3"), "south")

    def test_after_event_applies_only_to_later_events(self):
        staging = self.staging(after_event_id="evt_2")
        self.assertEqual(self.sector_at(staging, "evt_1"), "north")
        self.assertEqual(self.sector_at(staging, "evt_2"), "north")
        self.assertEqual(self.sector_at(staging, "evt_3"), "south")

    def test_unknown_cast_has_no_placement(self):
        staging = self.staging(after_event_id="evt_1")
        self.assertIsNone(
            placement_at_event(staging, "cast_missing", "evt_1", event_order=self.ORDER)
        )


class TestFrameResolution(unittest.TestCase):
    def test_resolves_every_placement_for_the_event(self):
        staging = {
            "sub_location_id": "subloc_1",
            "placements": [
                {"cast_id": "cast_1", "sector": "north", "facing": "south", "depth_ring": "mid"},
                {"cast_id": "cast_2", "sector": "south", "facing": "north", "depth_ring": "near"},
            ],
            "transitions": [],
        }
        out = resolve_frame_staging(
            staging=staging,
            event_id="evt_1",
            event_order=["evt_1"],
            camera_facing="north",
            focal_length="50mm",
        )
        self.assertEqual(out["camera_facing"], "north")
        self.assertEqual(len(out["placements"]), 2)
        by_id = {p["cast_id"]: p for p in out["placements"]}
        # Both are on the camera axis, so both are framed — at different depths.
        self.assertTrue(by_id["cast_1"]["in_shot"])
        self.assertTrue(by_id["cast_2"]["in_shot"])
        self.assertNotEqual(
            by_id["cast_1"]["distance_from_lens"], by_id["cast_2"]["distance_from_lens"]
        )

    def test_no_staging_yields_none(self):
        self.assertIsNone(
            resolve_frame_staging(
                staging=None, event_id="evt_1", event_order=[], camera_facing="north"
            )
        )


class TestStagingPreview(unittest.TestCase):
    STAGING = {
        "sub_location_id": "subloc_1",
        "placements": [
            {"cast_id": "cast_1", "sector": "north", "facing": "south", "depth_ring": "mid"}
        ],
        "transitions": [],
    }

    def preview(self):
        return staging_preview(
            staging=self.STAGING, event_id="evt_1", event_order=["evt_1"]
        )

    def test_covers_every_camera_facing(self):
        out = self.preview()
        self.assertEqual(set(out["if_camera_faces"]), set(DIRECTION_ENUM))

    def test_rows_change_with_camera_facing(self):
        rows = self.preview()["if_camera_faces"]
        self.assertEqual(rows["north"][0]["screen_position"], "centre")
        self.assertEqual(rows["north"][0]["facing_to_lens"], "front to lens")
        # Facing away down the same axis still frames them, from behind.
        self.assertEqual(rows["south"][0]["screen_position"], "centre")
        self.assertEqual(rows["south"][0]["facing_to_lens"], "back to lens")
        # Crossing the axis puts them out to the side.
        self.assertIn("left", rows["northeast"][0]["screen_position"])

    def test_declares_the_lens_it_assumed(self):
        """in_shot depends on focal length, which the model has not chosen yet."""
        out = self.preview()
        self.assertEqual(out["in_shot_assumes_focal_length"], "50mm")
        self.assertIn("wider lens", out["in_shot_caveat"])

    def test_no_staging_yields_none(self):
        self.assertIsNone(
            staging_preview(staging=None, event_id="evt_1", event_order=["evt_1"])
        )


class TestApplyToVisible(unittest.TestCase):
    RESOLVED = {
        "placements": [
            {
                "cast_id": "cast_1",
                "sector": "north",
                "facing": "south",
                "depth_ring": "near",
                "pose": "crouched",
                "screen_position": "centre",
                "facing_to_lens": "front to lens",
                "offset_degrees": 0,
                "in_shot": True,
            }
        ]
    }

    def test_overwrites_authored_position(self):
        frame = {
            "visible": {
                "cast_age_state": [
                    {"cast_id": "cast_1", "position": {"depth": "background", "facing": "north"}}
                ]
            }
        }
        out = apply_staging_to_visible(frame, self.RESOLVED)
        pos = out["visible"]["cast_age_state"][0]["position"]
        self.assertEqual(pos["facing"], "south")
        self.assertEqual(pos["depth"], "foreground")
        self.assertEqual(pos["screen_position"], "centre")
        self.assertTrue(pos["inherited_from_beat_staging"])

    def test_mirrors_into_entities_visible(self):
        frame = {"visible": {"cast_age_state": [{"cast_id": "cast_1"}]}}
        out = apply_staging_to_visible(frame, self.RESOLVED)
        self.assertEqual(out["entities_visible"], out["visible"]["cast_age_state"])

    def test_cast_without_a_placement_is_left_alone(self):
        frame = {
            "visible": {
                "cast_age_state": [{"cast_id": "cast_9", "position": {"depth": "background"}}]
            }
        }
        out = apply_staging_to_visible(frame, self.RESOLVED)
        self.assertEqual(
            out["visible"]["cast_age_state"][0]["position"], {"depth": "background"}
        )

    def test_out_of_shot_cast_is_annotated_not_deleted(self):
        """A defaulted camera facing must not silently empty a frame's cast list."""
        resolved = {
            "placements": [
                {"cast_id": "cast_1", "sector": "south", "in_shot": False, "screen_position": "behind camera"}
            ]
        }
        frame = {"visible": {"cast_age_state": [{"cast_id": "cast_1"}]}}
        out = apply_staging_to_visible(frame, resolved)
        self.assertEqual(len(out["visible"]["cast_age_state"]), 1)
        self.assertFalse(out["visible"]["cast_age_state"][0]["in_shot"])

    def test_no_resolution_is_a_passthrough(self):
        frame = {"visible": {"cast_age_state": [{"cast_id": "cast_1"}]}}
        self.assertEqual(apply_staging_to_visible(frame, None), frame)


class TestContinuityFlags(unittest.TestCase):
    def test_eyeline_same_side_is_flagged(self):
        """Two cast facing each other should not both land on the same screen side."""
        resolved = {
            "placements": [
                {
                    "cast_id": "cast_1",
                    "sector": "north",
                    "facing": "south",
                    "screen_position": "screen right",
                    "in_shot": True,
                },
                {
                    "cast_id": "cast_2",
                    "sector": "south",
                    "facing": "north",
                    "screen_position": "hard screen right",
                    "in_shot": True,
                },
            ]
        }
        flags = eyeline_flags(resolved)
        self.assertEqual([f["code"] for f in flags], ["eyeline_same_side"])

    def test_opposing_sides_are_clean(self):
        resolved = {
            "placements": [
                {
                    "cast_id": "cast_1",
                    "sector": "north",
                    "facing": "south",
                    "screen_position": "screen right",
                    "in_shot": True,
                },
                {
                    "cast_id": "cast_2",
                    "sector": "south",
                    "facing": "north",
                    "screen_position": "screen left",
                    "in_shot": True,
                },
            ]
        }
        self.assertEqual(eyeline_flags(resolved), [])

    def test_axis_crossing_between_consecutive_frames(self):
        frames = [
            {"event_id": "evt_1", "camera": {"facing_direction": "north"}},
            {"event_id": "evt_2", "camera": {"facing_direction": "south"}},
        ]
        flags = axis_flags(frames)
        self.assertEqual([f["code"] for f in flags], ["axis_crossed"])

    def test_declared_cross_axis_is_allowed(self):
        frames = [
            {"event_id": "evt_1", "camera": {"facing_direction": "north"}},
            {"event_id": "evt_2", "camera": {"facing_direction": "south"}, "cross_axis": True},
        ]
        self.assertEqual(axis_flags(frames), [])

    def test_small_camera_moves_are_not_flagged(self):
        frames = [
            {"event_id": "evt_1", "camera": {"facing_direction": "north"}},
            {"event_id": "evt_2", "camera": {"facing_direction": "northeast"}},
        ]
        self.assertEqual(axis_flags(frames), [])


if __name__ == "__main__":
    unittest.main()
