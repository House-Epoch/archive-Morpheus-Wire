"""The composition contract has to agree with the code that grades against it.

`axis_flags` and `eyeline_flags` were checking a 180-degree rule and an eyeline
rule that appeared in no prompt, and `cross_axis` — the field that declares a
deliberate crossing — existed only inside the checker. The contract states those
rules; these tests keep the statement true.

A prompt that describes the code is a second copy of the code, and the failure
mode of a second copy is drift. Every figure the contract quotes is asserted
against the function that produces it, so changing the geometry breaks the doc.
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from audit_prompt_cache import ROLES, offline_agent, role_system, shared_stack  # noqa: E402

from storyatom.graph.normalize import DIRECTION_ENUM, normalize_frame  # noqa: E402
from storyatom.graph.staging import (  # noqa: E402
    _DEPTH_PROSE,
    _FOCAL_LADDER,
    SHOT_ROLES,
    apply_staging_to_visible,
    axis_flags,
    axis_pair,
    beat_coverage_brief,
    camera_side_of_axis,
    coverage_plan,
    field_of_view,
    resolve_placement_in_frame,
    sector_offset,
)

CONTRACT = (ROOT / "agent_prompts" / "composition_contract.md").read_text(encoding="utf-8")
# Prose wraps, so a phrase the contract states can straddle a newline. Search the
# reflowed text rather than making every assertion sensitive to the line width.
CONTRACT_FLAT = " ".join(CONTRACT.split())


class ContractShipsTests(unittest.TestCase):
    def test_it_is_in_the_shared_stack_every_call_sends(self):
        stack = shared_stack(offline_agent(), "balanced", "full-feature")
        self.assertIn("COMPOSITION CONTRACT", stack)

    def test_every_role_receives_it(self):
        # It sits in the shared stack rather than in the roles that "need" it,
        # because the stack being byte-identical across roles is what lets the
        # head cache across phases.
        agent = offline_agent()
        for name, role_file, example, _provider in ROLES:
            with self.subTest(role=name):
                self.assertIn(
                    "COMPOSITION CONTRACT",
                    role_system(agent, role_file, example, "balanced", "full-feature"),
                )


class ContractAgreesWithGeometryTests(unittest.TestCase):
    """Every figure the contract quotes, checked against the code that makes it."""

    def test_it_names_exactly_the_six_directions_the_code_knows(self):
        for direction in DIRECTION_ENUM:
            self.assertIn(direction, CONTRACT, f"{direction} missing from the contract")
        # And invents none. This used to draw its candidates from the enum
        # itself, so every word it found was in the enum by construction and the
        # check could not fail. Read the compass words the contract actually
        # uses out of the text instead, and hold *those* against the enum — a
        # facing the enum rejects resolves to no geometry at all.
        import re

        # Compass words only. "up" and "down" are ordinary English here — the
        # six directions are a plan-view vocabulary with no vertical member.
        COMPASS = {
            "north", "south", "east", "west", "northeast", "northwest",
            "southeast", "southwest", "north-east", "north-west",
            "south-east", "south-west",
        }
        used = {
            word.lower()
            for word in re.findall(r"\b[A-Za-z]+(?:-[A-Za-z]+)?\b", CONTRACT)
            if word.lower() in COMPASS
        }
        invented = sorted(used - set(DIRECTION_ENUM))
        self.assertEqual(
            invented, [], f"the contract teaches directions the enum rejects: {invented}"
        )
        self.assertNotIn("east_view", CONTRACT)  # there are six views, not eight
        self.assertNotIn("west_view", CONTRACT)

    def test_three_steps_really_is_the_opposite_direction(self):
        # The contract's central claim, and the one axis_flags tests.
        for i, direction in enumerate(DIRECTION_ENUM):
            opposite = DIRECTION_ENUM[(i + 3) % len(DIRECTION_ENUM)]
            self.assertEqual(sector_offset(direction, opposite), 3)
        self.assertIn("3", CONTRACT)
        self.assertIn("180°", CONTRACT)

    def test_the_step_table_matches_the_sector_arithmetic(self):
        # 0 -> same, 1/5 -> 60 degrees, 2/4 -> 120, 3 -> 180.
        degrees_per_step = 360 // len(DIRECTION_ENUM)
        self.assertEqual(degrees_per_step, 60)
        for step, expected in ((0, 0), (1, 60), (2, 120), (3, 180)):
            self.assertEqual(step * degrees_per_step, expected)
            self.assertIn(f"{expected}°", CONTRACT)

    def test_the_focal_length_figures_are_the_ones_the_code_computes(self):
        # The contract tells the agent a long lens drops people out of frame.
        # If the FOV table moves, the sentence becomes a lie.
        for mm, fov in ((18, 90), (35, 54), (50, 40), (85, 24)):
            self.assertEqual(field_of_view(f"{mm}mm equivalent"), fov)
            self.assertIn(f"{mm}mm sees {fov}°", CONTRACT_FLAT)


class CrossAxisIsReachableTests(unittest.TestCase):
    """The escape hatch existed only in the checker; it has to be settable."""

    def _schema(self) -> dict:
        return json.loads((ROOT / "schemas" / "frames.schema.json").read_text(encoding="utf-8"))

    def test_the_schema_declares_it(self):
        self.assertIn("cross_axis", self._schema()["properties"])

    def test_the_schema_declares_the_optional_lens_position(self):
        # frame_agent.md documented `position_sector` and resolve_placement_in_frame
        # reads it, but no schema declared it.
        camera = self._schema()["properties"]["camera"]["properties"]
        self.assertIn("position_sector", camera)
        self.assertEqual(camera["position_sector"]["enum"], list(DIRECTION_ENUM))

    def test_the_contract_tells_the_agent_to_set_it(self):
        self.assertIn("cross_axis", CONTRACT)

    def test_it_survives_normalization(self):
        # A declared cross that normalize dropped would be flagged anyway.
        out = normalize_frame(
            {"shot_description": "x", "camera": {"facing_direction": "north"}, "cross_axis": True},
            parent_scene_id="scene_001",
            parent_beat_id="beat_scene_001_001",
            event_id_str="evt_beat_scene_001_001_001",
            remarks=[],
        )
        self.assertIs(out["cross_axis"], True)

    def test_a_declared_cross_is_not_flagged_and_an_undeclared_one_is(self):
        north = {"event_id": "e1", "camera": {"facing_direction": "north"}}
        south_silent = {"event_id": "e2", "camera": {"facing_direction": "south"}}
        south_declared = {"event_id": "e2", "camera": {"facing_direction": "south"}, "cross_axis": True}

        self.assertEqual(sector_offset("north", "south"), 3)  # it is a real cross
        self.assertEqual([f["code"] for f in axis_flags([north, south_silent])], ["axis_crossed"])
        self.assertEqual(axis_flags([north, south_declared]), [])


class ResponseExampleDemonstratesNothingForbiddenTests(unittest.TestCase):
    """The example and the call directive must not disagree in one system message.

    The frames directive says "Do NOT author position" whenever beat staging
    exists — which `beat_agent.md` makes mandatory, so it is the ordinary case.
    The example demonstrated `position` anyway, and a model shown a shape returns
    it. Same defect as the `entities_visible` mirrors, and it survived the trim
    that removed those.
    """

    def _example(self) -> dict:
        return json.loads(
            (ROOT / "schemas" / "frames_response_example.json").read_text(encoding="utf-8")
        )

    def test_it_does_not_demonstrate_staging_owned_position(self):
        for entry in self._example()["visible"]["cast_age_state"]:
            self.assertNotIn(
                "position",
                entry,
                "beat staging owns depth/facing/pose/sector; demonstrating position "
                "teaches the agent to write what apply_staging_to_visible overwrites",
            )

    def test_staging_supplies_every_position_field_the_example_dropped(self):
        # Only safe to drop because staging fills all four. If a placement stops
        # carrying pose, the fallback branch of the directive is the only source.
        placement = {
            "cast_id": "cast_1",
            "sector": "north",
            "depth_ring": "near",
            "facing": "south",
            "pose": "crouched",
        }
        resolved = {"placements": [resolve_placement_in_frame(placement, "south", focal_length="35mm")]}
        merged = apply_staging_to_visible(
            {"visible": {"cast_age_state": [{"cast_id": "cast_1", "action": "x"}]}}, resolved
        )
        position = merged["visible"]["cast_age_state"][0]["position"]
        for field in ("depth", "ground_depth", "facing", "pose", "sector"):
            self.assertIn(field, position)
        self.assertIs(position["inherited_from_beat_staging"], True)

    def test_the_depth_vocabulary_matches_what_staging_writes(self):
        # The example used to teach "midground"; staging writes "mid-ground".
        self.assertEqual(set(_DEPTH_PROSE.values()), {"foreground", "mid-ground", "background"})
        comment = self._example()["_comment"]
        for word in _DEPTH_PROSE.values():
            self.assertIn(word, comment)


class LensPositionIsHonouredTests(unittest.TestCase):
    def test_setting_position_sector_moves_the_lens(self):
        # The contract says an unset position_sector stands the lens opposite its
        # facing. Setting it must actually change the resolved geometry, or the
        # field is decoration.
        placement = {"cast_id": "cast_1", "sector": "north", "depth_ring": "mid", "facing": "south"}
        default = resolve_placement_in_frame(placement, "north", focal_length="35mm")
        placed = resolve_placement_in_frame(
            placement, "north", focal_length="35mm", camera_position_sector="northeast"
        )
        self.assertNotEqual(default.get("offset_degrees"), placed.get("offset_degrees"))


class BeatCoverageBriefTests(unittest.TestCase):
    """Sibling agreement without sibling communication.

    Frames of a beat go out in one wave, so none can see another's choice. The
    axis does not depend on any of those choices — it comes from the staging —
    so resolving it once and handing every sibling the same block buys the
    agreement that sequencing would have, at no wall-clock cost.
    """

    STAGING = {
        "sub_location_id": "subloc_1",
        "placements": [
            {"cast_id": "cast_1", "sector": "north", "depth_ring": "near", "facing": "south"},
            {"cast_id": "cast_2", "sector": "south", "depth_ring": "near", "facing": "north"},
        ],
    }
    ORDER = ["evt_1", "evt_2", "evt_3"]

    def brief(self, **kw):
        return beat_coverage_brief(staging=self.STAGING, event_order=self.ORDER, **kw)

    def test_the_axis_is_the_most_separated_pair(self):
        pair = axis_pair(
            {
                "placements": [
                    {"cast_id": "cast_1", "sector": "north", "depth_ring": "near"},
                    {"cast_id": "cast_2", "sector": "south", "depth_ring": "far"},
                    {"cast_id": "cast_3", "sector": "north", "depth_ring": "near"},
                ]
            }
        )
        self.assertEqual({p["cast_id"] for p in pair}, {"cast_1", "cast_2"})

    def test_it_is_identical_for_every_event_of_the_beat(self):
        # The whole point: byte-identical, so it sits in the cacheable half and
        # every sibling reasons from the same reference.
        one = json.dumps(self.brief(), sort_keys=True)
        two = json.dumps(self.brief(), sort_keys=True)
        self.assertEqual(one, two)

    def test_opposite_facings_land_on_opposite_sides_of_the_line(self):
        pair = axis_pair(self.STAGING)
        # cast_1 north, cast_2 south: the line runs north-south, so an east-ish
        # lens and a west-ish lens are on opposite sides of it.
        east = camera_side_of_axis(pair, "northeast")
        west = camera_side_of_axis(pair, "northwest")
        self.assertIsNotNone(east)
        self.assertIsNotNone(west)
        self.assertNotEqual(east, west)

    def test_crossing_facings_are_the_far_side_only(self):
        # "Different from the established side" is not enough: a lens on the axis
        # is on neither side, and counting it as crossing is what made every
        # usable facing a violation.
        brief = self.brief()
        sides = brief["camera_side_by_facing"]
        established = brief["established_side"]
        expected = sorted(
            d for d, s in sides.items() if s in ("A", "B") and s != established
        )
        self.assertEqual(brief["facings_that_cross"], expected)
        for direction in brief["facings_that_cross"]:
            self.assertIn(sides[direction], ("A", "B"))
            self.assertNotEqual(sides[direction], established)

    def test_shooting_along_the_axis_is_neutral_not_a_crossing(self):
        # Two people facing each other is the commonest staging there is, and it
        # puts the default lens for two of the six facings exactly on the line.
        # Treating those as crossings marked every usable facing a violation and
        # left established_side as "on the line", which is not a side.
        brief = self.brief()
        self.assertIn(brief["established_side"], ("A", "B"))
        self.assertEqual(brief["facings_on_the_line"], ["north", "south"])
        self.assertEqual(brief["facings_that_cross"], ["northeast", "southeast"])
        self.assertFalse(
            set(brief["facings_that_cross"]) & set(brief["facings_on_the_line"]),
            "a facing cannot both cross the line and lie on it",
        )

    def test_every_facing_is_accounted_for_exactly_once(self):
        brief = self.brief()
        established = [
            d for d, s in brief["camera_side_by_facing"].items() if s == brief["established_side"]
        ]
        buckets = set(established) | set(brief["facings_that_cross"]) | set(brief["facings_on_the_line"])
        self.assertEqual(buckets, set(brief["camera_side_by_facing"]))
        self.assertEqual(
            len(established) + len(brief["facings_that_cross"]) + len(brief["facings_on_the_line"]),
            len(brief["camera_side_by_facing"]),
        )

    def test_it_lists_every_event_with_its_placements(self):
        brief = self.brief()
        self.assertEqual([e["event_id"] for e in brief["events_in_this_beat"]], self.ORDER)
        self.assertEqual([e["order"] for e in brief["events_in_this_beat"]], [1, 2, 3])
        for entry in brief["events_in_this_beat"]:
            self.assertEqual({p["cast_id"] for p in entry["placed"]}, {"cast_1", "cast_2"})

    def test_transitions_move_a_neighbour_and_the_brief_shows_it(self):
        staging = dict(self.STAGING)
        staging["transitions"] = [
            {"cast_id": "cast_1", "during_event_id": "evt_3", "to_sector": "southwest"}
        ]
        brief = beat_coverage_brief(staging=staging, event_order=self.ORDER)
        by_event = {e["event_id"]: e for e in brief["events_in_this_beat"]}
        first = next(p for p in by_event["evt_1"]["placed"] if p["cast_id"] == "cast_1")
        last = next(p for p in by_event["evt_3"]["placed"] if p["cast_id"] == "cast_1")
        self.assertEqual(first["sector"], "north")
        self.assertEqual(last["sector"], "southwest")

    def test_a_beat_with_one_placement_has_no_axis(self):
        # One person defines no line, and inventing one would be worse than
        # saying nothing — the block is omitted rather than guessed.
        self.assertIsNone(
            beat_coverage_brief(
                staging={"placements": [{"cast_id": "cast_1", "sector": "north", "depth_ring": "near"}]},
                event_order=self.ORDER,
            )
        )

    def test_no_staging_means_no_brief(self):
        self.assertIsNone(beat_coverage_brief(staging=None, event_order=self.ORDER))
        self.assertIsNone(beat_coverage_brief(staging=self.STAGING, event_order=[]))

    def test_the_contract_documents_every_field_the_brief_emits(self):
        # Handing an agent a block no prompt explains is how BEAT COVERAGE would
        # become another STAGE SPACE.
        brief = self.brief()
        for field in brief:
            if field == "note":
                continue
            self.assertIn(field, CONTRACT, f"{field} is emitted but undocumented")


class CoveragePlanTests(unittest.TestCase):
    """Variance is the other thing one dispatch wave cannot negotiate.

    Every frame of a beat is written at once, so left to themselves they
    converge — the beat drawn once at five sizes. What a shot is *for* is
    readable from the event without a model, so the shape is assigned before
    dispatch and adjacent rows are forced apart.
    """

    EVENTS = [
        {"id": "evt_1", "description": "they arrive"},
        {"id": "evt_2", "description": "she speaks", "dialogue_block": [{"speaker_id": "cast_1"}]},
        {"id": "evt_3", "description": "he listens"},
        {"id": "evt_4", "description": "he crosses"},
        {"id": "evt_5", "description": "it settles"},
    ]
    STAGING = {
        "placements": [
            {"cast_id": "cast_1", "sector": "north", "depth_ring": "near", "facing": "south"},
            {"cast_id": "cast_2", "sector": "south", "depth_ring": "mid", "facing": "north"},
        ],
        "transitions": [{"cast_id": "cast_2", "during_event_id": "evt_4"}],
    }

    def plan(self):
        return coverage_plan(events=self.EVENTS, staging=self.STAGING)

    def test_roles_are_read_off_the_event(self):
        roles = [r["shot_role"] for r in self.plan()]
        self.assertEqual(
            roles, ["establishment", "dialogue", "reaction", "motion", "weight"]
        )

    def test_a_spoken_line_makes_it_a_dialogue_shot(self):
        plan = coverage_plan(
            events=[{"id": "e1", "dialogue_block": [{"speaker_id": "cast_1"}]}], staging=None
        )
        self.assertEqual(plan[0]["shot_role"], "dialogue")

    def test_a_line_spoken_next_door_makes_this_one_a_reaction(self):
        plan = coverage_plan(
            events=[
                {"id": "e1", "dialogue_block": [{"speaker_id": "cast_1"}]},
                {"id": "e2"},
            ],
            staging=None,
        )
        self.assertEqual([r["shot_role"] for r in plan], ["dialogue", "reaction"])

    def test_a_placement_moving_makes_it_motion(self):
        plan = coverage_plan(
            events=[{"id": "e1"}, {"id": "e2"}],
            staging={"transitions": [{"cast_id": "cast_1", "during_event_id": "e2"}]},
        )
        self.assertEqual(plan[1]["shot_role"], "motion")

    def test_adjacent_rows_never_share_a_focal_length(self):
        # The whole point of assigning the shape rather than hoping for it.
        for events in (
            self.EVENTS,
            [{"id": f"e{i}"} for i in range(1, 8)],  # all 'action', worst case
            [{"id": f"e{i}", "dialogue_block": [{}]} for i in range(1, 6)],  # all 'dialogue'
        ):
            focals = [r["suggested_focal_mm"] for r in coverage_plan(events=events, staging=None)]
            with self.subTest(n=len(events)):
                self.assertTrue(
                    all(a != b for a, b in zip(focals, focals[1:])),
                    f"adjacent shots share a lens: {focals}",
                )

    def test_a_repeated_role_steps_to_a_neighbouring_lens_not_the_widest(self):
        # Breaking a tie by walking the ladder from the bottom sent every clash
        # to 24mm — the establishment lens — so a run of dialogue read as a
        # series of wide masters. The change of lens has to stay inside the
        # role's own register to mean what the role says it means.
        focals = [
            row["suggested_focal_mm"]
            for row in coverage_plan(
                events=[{"id": f"e{i}", "dialogue_block": [{}]} for i in range(1, 5)],
                staging=None,
            )
        ]
        self.assertNotIn(24, focals, f"a dialogue run reached the establishment lens: {focals}")
        for a, b in zip(focals, focals[1:]):
            self.assertNotEqual(a, b)
            self.assertLessEqual(
                abs(_FOCAL_LADDER.index(a) - _FOCAL_LADDER.index(b)),
                1,
                f"the lens jumped more than one rung: {focals}",
            )

    def test_the_field_of_view_matches_the_suggested_lens(self):
        for row in self.plan():
            self.assertEqual(
                row["field_of_view_degrees"], field_of_view(f"{row['suggested_focal_mm']}mm")
            )

    def test_every_role_is_one_the_cut_agent_also_uses(self):
        # One vocabulary across the graph, the same argument as the six
        # directions: a term that means one thing in the cut and another in the
        # frames is two terms wearing one name.
        cut_agent = (ROOT / "agent_prompts" / "cut_agent.md").read_text(encoding="utf-8")
        for role in SHOT_ROLES:
            self.assertIn(role, cut_agent, f"{role} is not in the cut agent's role vocabulary")
        for row in self.plan():
            self.assertIn(row["shot_role"], SHOT_ROLES)

    def test_the_plan_survives_a_beat_with_no_axis(self):
        # One person placed defines no line, and still has shots that must not
        # repeat — so the variance half is emitted without the axis half.
        brief = beat_coverage_brief(
            staging={"placements": [{"cast_id": "cast_1", "sector": "north", "depth_ring": "near"}]},
            event_order=[e["id"] for e in self.EVENTS],
            events=self.EVENTS,
        )
        self.assertIsNotNone(brief)
        self.assertIn("coverage_plan", brief)
        self.assertNotIn("axis_between", brief)

    def test_the_brief_carries_both_halves_when_both_exist(self):
        brief = beat_coverage_brief(
            staging=self.STAGING,
            event_order=[e["id"] for e in self.EVENTS],
            events=self.EVENTS,
        )
        self.assertIn("coverage_plan", brief)
        self.assertIn("axis_between", brief)
        self.assertIn("coverage_plan", CONTRACT)

    def test_it_is_still_byte_identical_across_the_beat(self):
        kw = dict(
            staging=self.STAGING, event_order=[e["id"] for e in self.EVENTS], events=self.EVENTS
        )
        self.assertEqual(
            json.dumps(beat_coverage_brief(**kw), sort_keys=True),
            json.dumps(beat_coverage_brief(**kw), sort_keys=True),
        )


class FrameAgentAgreesWithTheDirectiveTests(unittest.TestCase):
    """The role prompt used to argue with the call directive that follows it."""

    def setUp(self) -> None:
        self.text = (ROOT / "agent_prompts" / "frame_agent.md").read_text(encoding="utf-8")

    def test_it_no_longer_demands_the_ids_the_pipeline_stamps(self):
        self.assertNotIn("Echo exact ids", self.text)
        self.assertNotIn("Parent linkage (mandatory)", self.text)

    def test_every_mirror_mention_is_a_prohibition(self):
        # The mirrors may still be named — the agent has to know not to write
        # them — but never as an instruction to emit.
        self.assertNotIn("Also mirror into", self.text)
        # Checked per paragraph, not per line: the prohibition is a sentence and
        # sentences wrap.
        for para in self.text.split("\n\n"):
            flat = " ".join(para.split()).lower()
            if "entities_visible" in flat or "props_visible" in flat:
                self.assertTrue(
                    ("do **not** mirror" in flat)
                    or ("not author" in flat)
                    or ("built by" in flat)
                    or ("pipeline builds" in flat),
                    f"mirror mentioned without prohibition: {flat!r}",
                )

    def test_it_defers_to_the_contract_rather_than_restating_it(self):
        self.assertIn("COMPOSITION CONTRACT", self.text)


if __name__ == "__main__":
    unittest.main()
