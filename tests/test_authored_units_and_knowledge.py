"""Authored units, knowledge state, and the prompt ordering that pays for them.

Three changes are covered here, and they share one property worth testing
explicitly: every field they add is optional. A project authored before any of
this existed must produce byte-identical structure, because the alternative is
that a schema addition silently reclassifies old output as malformed.
"""

from __future__ import annotations

import asyncio
import dataclasses
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from jsonschema import validate

from storyatom.graph.cut import disclosure_flags, rhythm_flags
from storyatom.graph.knowledge import (
    READER,
    irony_at,
    knowledge_flags,
    knowledge_ledger,
    normalize_scene_knowledge,
)
from storyatom.graph.units import (
    normalize_role,
    normalize_units,
    speaking_runs,
    unit_flags,
    unit_noun,
)
from storyatom.sandbox.project import SandboxProject


def _units(*roles: str) -> list[dict[str, str]]:
    return [{"role": role, "image": f"image for {role} {i}"} for i, role in enumerate(roles)]


class UnitVocabularyTests(unittest.TestCase):
    def test_each_scope_names_its_own_atom(self):
        """A remark has to speak the medium's language to be actionable."""
        self.assertEqual(unit_noun("comic"), "panel")
        self.assertEqual(unit_noun("trailer"), "shot")
        self.assertEqual(unit_noun("full-feature"), "event")
        self.assertEqual(unit_noun("short-film"), "event")
        self.assertEqual(unit_noun("comic", plural=True), "panels")
        # A scope nobody mapped reads oddly rather than wrongly.
        self.assertEqual(unit_noun("music-video"), "unit")
        self.assertEqual(unit_noun(None), "unit")

    def test_synonyms_map_but_inventions_do_not(self):
        self.assertEqual(normalize_role("Establishing"), "establishment")
        self.assertEqual(normalize_role("speech"), "dialogue")
        self.assertEqual(normalize_role("MOTION"), "motion")
        self.assertIsNone(normalize_role("close-up"))
        self.assertIsNone(normalize_role(None))


class UnitNormalizationTests(unittest.TestCase):
    def test_a_unit_without_an_image_is_dropped_with_a_reason(self):
        """A boundary around nothing forces the very re-derivation this removes."""
        remarks: list[dict] = []
        units = normalize_units(
            [
                {"role": "establishment", "image": "Fog on the boards."},
                {"role": "dialogue"},
                {"role": "weight", "image": "   "},
            ],
            remarks=remarks,
        )
        self.assertEqual(len(units), 1)
        self.assertEqual([r["code"] for r in remarks], ["unit_without_image"] * 2)

    def test_order_is_restamped_so_a_drop_leaves_no_hole(self):
        units = normalize_units(
            [
                {"image": "one", "role": "action"},
                {"role": "action"},
                {"image": "three", "role": "weight"},
            ]
        )
        self.assertEqual([u["order"] for u in units], [1, 2])
        self.assertEqual([u["image"] for u in units], ["one", "three"])

    def test_absent_units_are_not_an_error(self):
        """The field is optional; a scene authored before it existed is valid."""
        self.assertEqual(normalize_units(None), [])
        self.assertEqual(normalize_units([]), [])

    def test_pointer_fields_pass_through_untouched(self):
        """This module owns the unit vocabulary, not the cast pointer rules."""
        units = normalize_units(
            [
                {
                    "image": "She lifts the glass.",
                    "role": "action",
                    "cast_age_state": [{"cast_id": "cast_1", "state_id": "state_2"}],
                    "view": "north",
                    "source_span": "She lifted the glass and the wick was dry.",
                }
            ]
        )
        self.assertEqual(units[0]["cast_age_state"][0]["cast_id"], "cast_1")
        self.assertEqual(units[0]["view"], "north")
        self.assertIn("dry", units[0]["source_span"])


class UnitRhythmTests(unittest.TestCase):
    def test_two_speaking_units_running_is_the_talking_head_failure(self):
        runs = speaking_runs(_units("establishment", "dialogue", "dialogue", "reaction"))
        self.assertEqual(len(runs), 1)
        self.assertEqual(runs[0]["length"], 2)

    def test_a_reaction_between_lines_breaks_the_run(self):
        """The listener's face is a different image, so the exchange is readable."""
        self.assertEqual(
            speaking_runs(_units("dialogue", "reaction", "dialogue", "reaction")), []
        )

    def test_a_run_closing_the_container_is_still_a_run(self):
        runs = speaking_runs(_units("action", "dialogue", "dialogue"))
        self.assertEqual(runs[0]["to"], 3)

    def test_flags_speak_the_scope_noun(self):
        flags = unit_flags(
            _units("dialogue", "dialogue", "dialogue"),
            container_id="page_2",
            scope_key="comic",
        )
        codes = {f["code"] for f in flags}
        self.assertIn("consecutive_dialogue_units", codes)
        self.assertIn("no_establishment_unit", codes)
        stacked = next(f for f in flags if f["code"] == "consecutive_dialogue_units")
        self.assertIn("panel", stacked["message"])
        self.assertEqual(stacked["severity"], "warning")

    def test_a_clean_sequence_produces_nothing(self):
        self.assertEqual(
            unit_flags(
                _units("establishment", "dialogue", "reaction", "action", "weight"),
                container_id="scene_001",
                scope_key="short-film",
            ),
            [],
        )

    def test_unroled_units_are_reported_not_defaulted(self):
        """Defaulting a missing role would put an undescribed shot in the analysis."""
        flags = unit_flags(
            normalize_units([{"image": "a"}, {"image": "b"}, {"image": "c"}]),
            container_id="scene_001",
        )
        self.assertIn("units_without_role", {f["code"] for f in flags})


class KnowledgeNormalizationTests(unittest.TestCase):
    def test_three_axes_stay_distinct(self):
        """An empty knows cannot carry unknown, shown-ignorant and believes-wrong."""
        block = normalize_scene_knowledge(
            {
                "entry": [
                    {
                        "cast_id": "cast_1",
                        "knows": ["the door is unlocked"],
                        "ignorant_of": ["the room is watched"],
                        "believes_false": ["the guard left at six"],
                    }
                ]
            }
        )
        held = block["entry"]["cast_1"]
        self.assertEqual(held["knows"], ["the door is unlocked"])
        self.assertEqual(held["ignorant_of"], ["the room is watched"])
        self.assertEqual(held["believes_false"], ["the guard left at six"])

    def test_the_reader_is_a_party(self):
        block = normalize_scene_knowledge(
            {"entry": [{"cast_id": "audience", "knows": ["the wick is dry"]}]}
        )
        self.assertIn(READER, block["entry"])

    def test_knowing_and_not_knowing_one_fact_resolves_toward_knowing(self):
        remarks: list[dict] = []
        block = normalize_scene_knowledge(
            {"entry": [{"cast_id": "cast_1", "knows": ["x"], "ignorant_of": ["x"]}]},
            remarks=remarks,
        )
        self.assertEqual(block["entry"]["cast_1"]["knows"], ["x"])
        self.assertEqual(block["entry"]["cast_1"]["ignorant_of"], [])
        self.assertEqual(remarks[0]["code"], "knowledge_self_contradiction")

    def test_an_undeclared_block_is_empty_not_malformed(self):
        self.assertEqual(normalize_scene_knowledge(None), {})
        self.assertEqual(normalize_scene_knowledge({}), {})


class KnowledgeLedgerTests(unittest.TestCase):
    def _scenes(self) -> list[dict]:
        return [
            {
                "id": "scene_001",
                "knowledge": normalize_scene_knowledge(
                    {
                        "entry": [{"cast_id": "cast_1", "ignorant_of": ["the wick is dry"]}],
                        "reveals": [
                            {"fact": "the wick is dry", "to": ["reader"], "how": "the needle moves"}
                        ],
                    }
                ),
            },
            {
                "id": "scene_002",
                "knowledge": normalize_scene_knowledge(
                    {
                        "reveals": [
                            {"fact": "the wick is dry", "to": ["cast_1"], "how": "he lifts the glass"}
                        ]
                    }
                ),
            },
        ]

    def test_knowledge_carries_forward_without_restating(self):
        """Unlike wardrobe, knowing persists until something removes it."""
        ledger = knowledge_ledger(self._scenes())
        self.assertIn("the wick is dry", ledger[0]["state"][READER]["knows"])
        self.assertIn("the wick is dry", ledger[1]["state"][READER]["knows"])

    def test_a_reveal_clears_the_state_it_displaces(self):
        """Learning is the transition out of ignorance, not an addition beside it."""
        ledger = knowledge_ledger(self._scenes())
        first = ledger[0]["state"]["cast_1"]
        second = ledger[1]["state"]["cast_1"]
        self.assertEqual(first["ignorant_of"], ["the wick is dry"])
        self.assertIn("the wick is dry", second["knows"])
        self.assertEqual(second["ignorant_of"], [])

    def test_irony_is_measured_not_flagged(self):
        """The gap is the point of the scene; reporting it as a fault is wrong."""
        ledger = knowledge_ledger(self._scenes())
        gaps = irony_at(ledger[0])
        self.assertEqual(gaps, [{"cast_id": "cast_1", "unaware_of": ["the wick is dry"]}])
        # And it closes once the character catches up.
        self.assertEqual(irony_at(ledger[1]), [])


class KnowledgeFlagTests(unittest.TestCase):
    def test_knowledge_appearing_with_nothing_to_explain_it(self):
        scenes = [
            {"id": "scene_001", "knowledge": normalize_scene_knowledge({"entry": [{"cast_id": "cast_1"}]})},
            {
                "id": "scene_002",
                "knowledge": normalize_scene_knowledge(
                    {"entry": [{"cast_id": "cast_1", "knows": ["the safe combination"]}]}
                ),
            },
        ]
        codes = {f["code"] for f in knowledge_flags(scenes)}
        self.assertIn("knowledge_gained_off_page", codes)

    def test_the_first_scene_establishes_a_baseline_and_needs_no_reveal(self):
        """Everything is new in scene one; flagging it would flag every story."""
        scenes = [
            {
                "id": "scene_001",
                "knowledge": normalize_scene_knowledge(
                    {"entry": [{"cast_id": "cast_1", "knows": ["her own name"]}]}
                ),
            }
        ]
        codes = {f["code"] for f in knowledge_flags(scenes)}
        self.assertNotIn("knowledge_gained_off_page", codes)

    def test_telling_someone_what_they_already_knew(self):
        scenes = [
            {
                "id": "scene_001",
                "knowledge": normalize_scene_knowledge(
                    {"exit": [{"cast_id": "cast_1", "knows": ["the bridge is out"]}]}
                ),
            },
            {
                "id": "scene_002",
                "knowledge": normalize_scene_knowledge(
                    {"reveals": [{"fact": "the bridge is out", "to": ["cast_1"]}]}
                ),
            },
        ]
        codes = {f["code"] for f in knowledge_flags(scenes)}
        self.assertIn("reveal_to_the_already_informed", codes)

    def test_a_plant_the_reader_never_collects(self):
        scenes = [
            {
                "id": "scene_001",
                "knowledge": normalize_scene_knowledge(
                    {"exit": [{"cast_id": "cast_1", "knows": ["the letter was never sent"]}]}
                ),
            }
        ]
        flag = next(
            f for f in knowledge_flags(scenes) if f["code"] == "fact_never_reaches_the_reader"
        )
        self.assertEqual(flag["severity"], "info")

    def test_holding_and_doubting_one_fact_in_the_same_moment(self):
        scenes = [
            {
                "id": "scene_001",
                "knowledge": normalize_scene_knowledge(
                    {
                        "entry": [
                            {
                                "cast_id": "cast_1",
                                "knows": ["the guard is bribed"],
                                "believes_false": ["the guard is bribed"],
                            }
                        ]
                    }
                ),
            }
        ]
        codes = {f["code"] for f in knowledge_flags(scenes)}
        self.assertIn("believes_what_they_know", codes)

    def test_a_story_that_declares_nothing_reports_nothing(self):
        self.assertEqual(knowledge_flags([{"id": "scene_001"}, {"id": "scene_002"}]), [])


class TrailerDisclosureTests(unittest.TestCase):
    def test_a_fact_cannot_sit_on_both_sides_of_the_decision(self):
        flags = disclosure_flags(
            {"knowledge": {"discloses": ["she is hunting him"], "withholds": ["she is hunting him"]}}
        )
        self.assertEqual(flags[0]["code"], "cut_discloses_what_it_withholds")
        self.assertEqual(flags[0]["severity"], "error")

    def test_showing_everything_and_promising_nothing_are_both_named(self):
        shown = disclosure_flags({"knowledge": {"discloses": ["a"], "withholds": []}})
        self.assertEqual(shown[0]["code"], "cut_withholds_nothing")
        promised = disclosure_flags({"knowledge": {"discloses": [], "withholds": ["b"]}})
        self.assertEqual(promised[0]["code"], "cut_promises_nothing")

    def test_an_undeclared_decision_is_silent(self):
        """The field is optional; a cut authored before it existed is unchanged."""
        self.assertEqual(disclosure_flags({}), [])
        self.assertEqual(disclosure_flags({"knowledge": {}}), [])

    def test_a_cut_gets_the_same_rhythm_check_as_every_other_scope(self):
        flags = rhythm_flags(
            {
                "movements": [
                    {
                        "title": "The blue door",
                        "shots": [
                            {"image": "one", "role": "dialogue"},
                            {"image": "two", "role": "dialogue"},
                        ],
                    }
                ]
            }
        )
        self.assertEqual(flags[0]["code"], "consecutive_dialogue_units")
        self.assertIn("shot", flags[0]["message"])
        self.assertIn("The blue door", flags[0]["message"])

    def test_a_cut_with_no_roles_declared_is_silent(self):
        self.assertEqual(
            rhythm_flags({"movements": [{"title": "x", "shots": [{"image": "one"}]}]}), []
        )


class WorkedExampleTests(unittest.TestCase):
    """The examples ship to the agent as shape contracts, so they must validate.

    An example demonstrating a field wrongly is worse than one omitting it: the
    agent copies the shape it is shown.
    """

    def _check(self, example: str, schema: str) -> dict:
        payload = json.loads((ROOT / "schemas" / example).read_text(encoding="utf-8"))
        validate(payload, json.loads((ROOT / "schemas" / schema).read_text(encoding="utf-8")))
        return payload

    def test_scene_example_validates_and_demonstrates_both_fields(self):
        payload = self._check("scene_graph_example.json", "scenes.schema.json")
        scene = payload["scenes"][0]
        units = normalize_units(scene["units"])
        self.assertEqual(len(units), len(scene["units"]))
        self.assertEqual(units[0]["role"], "establishment")
        # The example must model the rhythm it preaches.
        self.assertEqual(
            unit_flags(units, container_id="scene_001", scope_key="short-film"), []
        )

    def test_scene_example_models_irony_rather_than_a_flat_reveal(self):
        """It reveals to the reader alone, which is the case worth teaching."""
        payload = json.loads(
            (ROOT / "schemas" / "scene_graph_example.json").read_text(encoding="utf-8")
        )
        scene = payload["scenes"][0]
        block = normalize_scene_knowledge(scene["knowledge"])
        ledger = knowledge_ledger([{"id": "scene_001", "knowledge": block}])
        self.assertTrue(irony_at(ledger[0]))
        self.assertEqual(
            [f["code"] for f in knowledge_flags([{"id": "scene_001", "knowledge": block}])
             if f["severity"] != "info"],
            [],
        )

    def test_cut_example_validates_and_its_decision_is_coherent(self):
        payload = self._check("cut_graph_example.json", "cut.schema.json")
        self.assertEqual(disclosure_flags(payload), [])


class StructureHandoffTests(unittest.TestCase):
    """Declared units have to arrive at the structural phase as binding.

    Sending the field without saying it binds is the worst of both: the phase
    re-segments exactly as before, and now pays for the extra payload.
    """

    def _directive(self, scenes: list[dict], scope: str) -> str:
        from storyatom.pipeline import PipelineOrchestrator

        return PipelineOrchestrator._authored_structure_directive(scenes, scope)

    def test_silent_when_nothing_was_declared(self):
        self.assertEqual(self._directive([{"id": "scene_001"}], "comic"), "")

    def test_names_the_scope_noun_and_forbids_re_segmentation(self):
        text = self._directive(
            [{"id": "scene_001", "units": normalize_units(_units("establishment", "action"))}],
            "comic",
        )
        self.assertIn("panel", text)
        self.assertIn("Do not", text)
        self.assertIn("2 across 1 sequences", text)

    def test_undeclared_sequences_are_explicitly_left_to_the_phase(self):
        """Partial coverage must not read as 'these are all the moments'."""
        text = self._directive(
            [
                {"id": "scene_001", "units": normalize_units(_units("action"))},
                {"id": "scene_002"},
            ],
            "short-film",
        )
        self.assertIn("event", text)
        self.assertIn("no `units`", text)

    def test_the_knowledge_note_appears_only_with_knowledge(self):
        without = self._directive(
            [{"id": "scene_001", "units": normalize_units(_units("action"))}], "trailer"
        )
        self.assertNotIn("reader", without)
        with_block = self._directive(
            [
                {
                    "id": "scene_001",
                    "units": normalize_units(_units("action")),
                    "knowledge": normalize_scene_knowledge(
                        {"entry": [{"cast_id": "cast_1", "knows": ["x"]}]}
                    ),
                }
            ],
            "trailer",
        )
        self.assertIn("reader", with_block)


class PromptOrderingTests(unittest.TestCase):
    """The constant block must precede the varying one, for the prompt cache.

    Providers cache on a matching prefix. With the per-call slice in front, the
    first token differed on every call and the source grid — the largest, most
    stable block we send — could never sit in a cached prefix.
    """

    def test_source_grid_precedes_the_graph_slice(self):
        from storyatom.agents.base import AgentBase
        from storyatom.config import load_config

        captured: dict[str, str] = {}

        async def fake_chat_json(self, system, user, **kwargs):
            captured["user"] = user
            captured["system"] = system
            return SimpleNamespace(
                content='{"ok": true}',
                usage_raw={"prompt_tokens": 1, "completion_tokens": 1},
                input_tokens=1,
                output_tokens=1,
                provider="xai",
                model="test-model",
                finish_reason="stop",
            )

        with tempfile.TemporaryDirectory() as td:
            project = SandboxProject.create(Path(td), "prompt-order")
            config = dataclasses.replace(
                load_config(), xai_api_key="test-key", deepseek_api=""
            )
            agent = AgentBase(config, project)
            with mock.patch(
                "storyatom.llm.xai_client.OpenAICompatClient.chat_json", fake_chat_json
            ):
                asyncio.run(
                    agent.run_json(
                        role="ORDERING",
                        provider="xai",
                        role_prompt_file="scene_agent.md",
                        source_grid="THE-CONSTANT-SOURCE-GRID",
                        context_block="THE-VARYING-SLICE",
                    )
                )

        user = captured["user"]
        self.assertLess(
            user.index("THE-CONSTANT-SOURCE-GRID"),
            user.index("THE-VARYING-SLICE"),
            "the constant block must lead so it can occupy a cacheable prefix",
        )
        # Both blocks still labelled, so the instruction below still resolves.
        self.assertIn("## SOURCE GRID", user)
        self.assertIn("## GRAPH / AGENT CONTEXT", user)
        self.assertLess(user.index("## SOURCE GRID"), user.index("## OUTPUT INSTRUCTION"))

    def test_a_call_with_no_slice_still_leads_with_the_grid(self):
        from storyatom.agents.base import AgentBase
        from storyatom.config import load_config

        captured: dict[str, str] = {}

        async def fake_chat_json(self, system, user, **kwargs):
            captured["user"] = user
            return SimpleNamespace(
                content="{}",
                usage_raw={"prompt_tokens": 1, "completion_tokens": 1},
                input_tokens=1,
                output_tokens=1,
                provider="xai",
                model="test-model",
                finish_reason="stop",
            )

        with tempfile.TemporaryDirectory() as td:
            project = SandboxProject.create(Path(td), "prompt-order-2")
            config = dataclasses.replace(
                load_config(), xai_api_key="test-key", deepseek_api=""
            )
            agent = AgentBase(config, project)
            with mock.patch(
                "storyatom.llm.xai_client.OpenAICompatClient.chat_json", fake_chat_json
            ):
                asyncio.run(
                    agent.run_json(
                        role="ORDERING",
                        provider="xai",
                        role_prompt_file="scene_agent.md",
                        source_grid="GRID-ONLY",
                    )
                )

        self.assertTrue(captured["user"].startswith("## SOURCE GRID"))
        self.assertNotIn("## GRAPH / AGENT CONTEXT", captured["user"])


if __name__ == "__main__":
    unittest.main()
