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
    apply_staging_to_visible,
    axis_flags,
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
        # And invents none: the contract must not teach a direction the enum
        # rejects, because a rejected facing resolves to no geometry at all.
        for word in ("northeast", "northwest", "southeast", "southwest", "north", "south"):
            if word in CONTRACT:
                self.assertIn(word, DIRECTION_ENUM)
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
