"""Per-agent emit review under BALANCED and CREATIVE.

Emit syntax is freedom-independent: one ``2_emit.md`` per agent. Quality is
whether that shared contract still teaches extract-only shapes after segment 8
became the last instruction the model sees. BALANCED fills and CREATIVE
generates; both need source-backed *and* graph-authored syntax in the schema.
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

from check_emit_syntax import (  # noqa: E402
    agents_on_disk,
    check_example,
    check_order,
    emit_names,
)
from storyatom.agents.roles import (  # noqa: E402
    default_prompts,
    example_document,
    output_mandate,
    receives_freedom,
    receives_story_size,
)
from storyatom.policy import resolve_policy
from storyatom.waves.spec import AGENTS

PROMPTS = default_prompts()
_FREEDOMS = ("balanced", "creative")


def _policy(freedom: str, scope: str = "short-film", frame_budget: int = 24):
    return resolve_policy(
        freedom,
        scope,
        project="emit_quality",
        run="test",
        frame_budget=frame_budget,
    )


def _example(agent: str) -> dict:
    raw = example_document(agent)
    assert raw is not None, f"{agent} has no worked JSON example"
    return json.loads(raw)


def _nodes(agent: str) -> list[dict]:
    doc = _example(agent)
    return [row for row in doc.get("nodes") or [] if isinstance(row, dict)]


def _freedom_agents() -> list[str]:
    return [name for name in AGENTS if receives_freedom(name)]


class EveryEmitStaysValidSyntax(unittest.TestCase):
    def test_every_emit_file(self) -> None:
        for agent in agents_on_disk():
            spec = AGENTS.get(agent)
            text = PROMPTS.emit_path(agent).read_text(encoding="utf-8")
            faults = check_order(agent, text, spec)
            faults.extend(check_example(agent, spec, emit_names(text)))
            with self.subTest(agent=agent):
                self.assertEqual(faults, [])


class SegmentSplitHoldsForBothTiers(unittest.TestCase):
    def test_freedom_seated_agents_see_the_pack_in_seven_and_the_contract_in_eight(self) -> None:
        for agent in _freedom_agents():
            for freedom in _FREEDOMS:
                with self.subTest(agent=agent, freedom=freedom):
                    policy = _policy(freedom)
                    seven = PROMPTS.role_prompt(agent, policy)
                    eight = PROMPTS.output_mandate(agent)
                    heading = f"CREATIVE FREEDOM = {freedom.upper()}"
                    self.assertIn(heading, seven)
                    self.assertNotIn("## What you emit", seven)
                    self.assertIn("## What you emit", eight)
                    self.assertIn("# OUTPUT — your emit contract", eight)
                    self.assertNotIn("CREATIVE FREEDOM =", eight)
                    self.assertEqual(eight, output_mandate(agent))

    def test_emit_contract_is_byte_identical_across_balanced_and_creative(self) -> None:
        for agent in AGENTS:
            with self.subTest(agent=agent):
                self.assertEqual(
                    PROMPTS.output_mandate(agent),
                    output_mandate(agent),
                )


class WorkedExamplesTeachBothProvenanceKinds(unittest.TestCase):
    def test_chrono_example_has_source_backed_and_graph_authored(self) -> None:
        backed = []
        authored = []
        for node in _nodes("chrono_agent"):
            if not str(node.get("cid", "")).startswith("chr_"):
                continue
            if "extent" in node:
                backed.append(node["cid"])
            if node.get("warrant") and node.get("authored_from"):
                authored.append(node["cid"])
                self.assertNotIn("extent", node)
                self.assertEqual(node.get("dialogue"), [])
        self.assertTrue(backed, "chrono example lost its source-backed shape")
        self.assertTrue(authored, "chrono example never teaches graph-authored syntax")

    def test_thematic_example_has_source_backed_and_graph_authored(self) -> None:
        backed = [n["cid"] for n in _nodes("thematic_agent") if n.get("extent") or n.get("evidence")]
        authored = [
            n["cid"]
            for n in _nodes("thematic_agent")
            if n.get("warrant") and n.get("authored_from") and "extent" not in n
        ]
        self.assertTrue(backed, "thematic example lost its source-backed architecture")
        self.assertTrue(authored, "thematic example never teaches graph-authored architecture")

    def test_relation_example_has_source_backed_and_graph_authored(self) -> None:
        backed = [n["cid"] for n in _nodes("relation_agent") if n.get("evidence")]
        authored = [
            n["cid"]
            for n in _nodes("relation_agent")
            if n.get("warrant") and n.get("authored_from") and not n.get("evidence")
        ]
        self.assertTrue(backed)
        self.assertTrue(authored)

    def test_dlgx_example_teaches_both_freedom_values(self) -> None:
        values = {n.get("freedom") for n in _nodes("dlgx_agent")}
        self.assertIn("balanced", values)
        self.assertIn("creative", values)
        # The worked JSON is the line-call fence; the roster fence is a second
        # block in 2_emit.md and is not what example_document returns.
        emit = PROMPTS.emit_path("dlgx_agent").read_text(encoding="utf-8")
        self.assertIn('"pass": "invent"', emit)
        self.assertIn("CREATIVE --", emit)
        self.assertNotIn("CREATIVE FREEDOM", emit)


class FieldContractsStaySchemaNotExtractBriefs(unittest.TestCase):
    def test_chrono_field_table_names_both_event_kinds(self) -> None:
        text = PROMPTS.emit_path("chrono_agent").read_text(encoding="utf-8")
        self.assertIn("pair of source row bounds for a source-backed happening", text)
        self.assertNotIn("omit `extent`", text)
        self.assertNotIn("omit on graph-authored", text)
        self.assertNotIn("lane in the source's terms", text)
        self.assertNotIn("Index to the last source row", text)

    def test_thematic_field_table_allows_empty_coordinates(self) -> None:
        text = PROMPTS.emit_path("thematic_agent").read_text(encoding="utf-8")
        self.assertNotIn("`extent`", text)
        self.assertNotIn("empty on graph-authored", text)
        self.assertNotIn("Inventing unsupported conflicts/themes", text)

    def test_scene_fail_conditions_distinguish_skim_from_creative_wrap(self) -> None:
        text = PROMPTS.emit_path("scene_agent").read_text(encoding="utf-8")
        self.assertIn("Numeric + STRICT/BALANCED", text)
        self.assertIn("Numeric + CREATIVE", text)
        self.assertNotIn(
            "- Numeric budget but nearly every `chr_` is wrapped with no intentional skim",
            text,
        )

    def test_synopsis_follows_the_story_not_only_the_source(self) -> None:
        text = PROMPTS.emit_path("synopsis_agent").read_text(encoding="utf-8")
        self.assertIn("in the story's words", text)
        self.assertNotIn("in the source's words", text)

    def test_creative_story_size_still_seats_only_on_index_authors(self) -> None:
        policy = _policy("creative", frame_budget=24)
        for agent in ("synopsis_agent", "thematic_agent", "chrono_agent"):
            with self.subTest(agent=agent):
                self.assertTrue(receives_story_size(agent))
                self.assertIn(
                    "## THE COMMISSIONED SIZE — 24 frames",
                    PROMPTS.role_prompt(agent, policy),
                )
        scene = PROMPTS.role_prompt("scene_agent", policy)
        self.assertNotIn("## THE COMMISSIONED SIZE — 24 frames", scene)
        self.assertIn("Ground the selection to the budget", scene)


if __name__ == "__main__":
    unittest.main()
