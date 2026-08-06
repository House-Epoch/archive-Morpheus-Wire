"""A name in the source has to reach an id in the graph, or the line loses its speaker.

Measured on a live run of a 1,128-line teleplay: a world phase that minted
`Lyra Alsire` against a script cueing `LYRA:` cost 176 of 468 spoken lines their
attribution, 130 of them the protagonist's. `Kirya`, `Bok` and `Obe` survived
only because those characters happen to have single-word names — so the join
worked by luck of the casting, not by design.

These fix the resolution order and, more importantly, the refusals: being
forgiving about spelling is only safe if being wrong is impossible.
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from storyatom.graph.dialogue_coverage import route_unassigned_dialogue  # noqa: E402
from storyatom.graph.naming import (  # noqa: E402
    canonical_report,
    id_suffix,
    name_tokens,
    resolve_entity,
    resolve_speaker,
    slug,
)

# The real cast the run produced, which is what broke.
CAST = [
    {"id": "cast_lyra", "name": "Lyra Alsire"},
    {"id": "cast_kirya", "name": "Kirya"},
    {"id": "cast_bok", "name": "Bok"},
    {"id": "cast_lyron", "name": "Commander Lyron Alsire"},
    {"id": "cast_obe", "name": "Obe"},
]


class TokenTests(unittest.TestCase):
    def test_slug_is_lowercase_underscored(self):
        self.assertEqual(slug("Commander Lyron Alsire"), "commander_lyron_alsire")
        self.assertEqual(slug("  Twin-Moon Falls! "), "twin_moon_falls")

    def test_titles_are_dropped_from_name_tokens(self):
        # A script cues LYRON:, never COMMANDER LYRON ALSIRE:.
        self.assertEqual(name_tokens("Commander Lyron Alsire"), ["lyron", "alsire"])
        self.assertEqual(name_tokens("Dr. Kirya"), ["kirya"])
        self.assertEqual(name_tokens("Lyra Alsire"), ["lyra", "alsire"])

    def test_id_handle_is_the_suffix(self):
        self.assertEqual(id_suffix("cast_lyra", "cast_"), "lyra")
        self.assertEqual(id_suffix("cast_lyron", "cast_"), "lyron")


class ResolutionTests(unittest.TestCase):
    def test_every_speaker_cue_in_the_failing_run_now_resolves(self):
        for cue, want in (
            ("LYRA", "cast_lyra"),
            ("LYRON", "cast_lyron"),
            ("KIRYA", "cast_kirya"),
            ("BOK", "cast_bok"),
            ("OBE", "cast_obe"),
        ):
            with self.subTest(cue=cue):
                got = resolve_speaker(cue, CAST)
                self.assertTrue(got.ok, f"{cue} did not resolve")
                self.assertEqual(got.entity_id, want)

    def test_the_full_name_still_resolves(self):
        self.assertEqual(resolve_speaker("Lyra Alsire", CAST).entity_id, "cast_lyra")
        self.assertEqual(resolve_speaker("Commander Lyron Alsire", CAST).entity_id, "cast_lyron")

    def test_the_id_itself_resolves(self):
        self.assertEqual(resolve_speaker("cast_lyra", CAST).entity_id, "cast_lyra")

    def test_a_shared_surname_resolves_to_nobody(self):
        # Two Alsires. Picking either is a wrong attribution that nothing
        # downstream can see; refusing is a warning that something can.
        got = resolve_speaker("Alsire", CAST)
        self.assertFalse(got.ok)
        self.assertTrue(got.ambiguous)
        self.assertEqual(sorted(got.candidates), ["cast_lyra", "cast_lyron"])

    def test_a_declared_alias_wins_over_guessing(self):
        cast = [
            {"id": "cast_a", "name": "Commander Lyron Alsire", "aliases": ["The Commander"]},
            {"id": "cast_b", "name": "Someone Else"},
        ]
        self.assertEqual(resolve_speaker("The Commander", cast).entity_id, "cast_a")

    def test_an_alias_disambiguates_a_shared_surname(self):
        cast = [
            {"id": "cast_lyra", "name": "Lyra Alsire", "aliases": ["Alsire"]},
            {"id": "cast_lyron", "name": "Commander Lyron Alsire"},
        ]
        self.assertEqual(resolve_speaker("Alsire", cast).entity_id, "cast_lyra")

    def test_exact_id_is_never_overruled_by_a_loose_name_match(self):
        # Order matters: a lenient pass may only add resolutions, never change one.
        cast = [
            {"id": "cast_lyra", "name": "Someone Entirely Different"},
            {"id": "cast_other", "name": "Lyra"},
        ]
        self.assertEqual(resolve_speaker("cast_lyra", cast).entity_id, "cast_lyra")

    def test_an_unknown_name_resolves_to_nothing_rather_than_the_nearest(self):
        got = resolve_speaker("Bridge Worker", CAST)
        self.assertFalse(got.ok)
        self.assertFalse(got.ambiguous)

    def test_it_works_for_locations_and_props_too(self):
        locs = [{"id": "loc_twin_moon_falls", "name": "Twin Moon Falls"}]
        self.assertEqual(
            resolve_entity("twin_moon_falls", locs, prefix="loc_").entity_id,
            "loc_twin_moon_falls",
        )
        self.assertEqual(resolve_entity("Twin Moon Falls", locs, prefix="loc_").entity_id,
                         "loc_twin_moon_falls")

    def test_empty_input_is_not_a_match(self):
        self.assertFalse(resolve_speaker("", CAST).ok)
        self.assertFalse(resolve_speaker("LYRA", []).ok)


class RouterTests(unittest.TestCase):
    """The measured failure, reproduced and then fixed end to end."""

    def scenes(self):
        return [{"id": "scene_001", "excerpts": {"scene": {"in": [1, 0], "out": [100, 0]}}}]

    def candidates(self):
        return [
            {"line": 10, "speaker": "LYRA", "said": "You got me!", "excerpt": {"in": [10, 0], "out": [10, 9]}},
            {"line": 11, "speaker": "LYRON", "said": "Six years.", "excerpt": {"in": [11, 0], "out": [11, 9]}},
            {"line": 12, "speaker": "KIRYA", "said": "I told you.", "excerpt": {"in": [12, 0], "out": [12, 9]}},
        ]

    def test_the_compound_names_are_attributed_now(self):
        scenes = self.scenes()
        by_name = {c["name"]: c["id"] for c in CAST}
        routed, _ = route_unassigned_dialogue(scenes, self.candidates(), by_name, cast_nodes=CAST)
        self.assertEqual(routed, 3)
        got = {d["line"]: (d.get("cast_age_state") or {}).get("cast_id") for d in scenes[0]["dialogue"]}
        self.assertEqual(got["You got me!"], "cast_lyra")
        self.assertEqual(got["Six years."], "cast_lyron")
        self.assertEqual(got["I told you."], "cast_kirya")

    def test_an_unresolvable_cue_keeps_the_name_it_could_not_resolve(self):
        # The source said who spoke. Dropping that made the line unrecoverable
        # by anything downstream, including a human reading the graph.
        scenes = self.scenes()
        cands = [{"line": 10, "speaker": "BRIDGE WORKER", "said": "Mind the rope.",
                  "excerpt": {"in": [10, 0], "out": [10, 9]}}]
        _, remarks = route_unassigned_dialogue(scenes, cands, {}, cast_nodes=CAST)
        entry = scenes[0]["dialogue"][0]
        self.assertNotIn("cast_age_state", entry)
        self.assertEqual(entry["speaker_name"], "BRIDGE WORKER")
        warn = next(r for r in remarks if r["code"] == "dialogue_auto_routed_without_speaker")
        self.assertIn("BRIDGE WORKER", warn["message"])
        self.assertEqual(warn["unresolved"]["BRIDGE WORKER"], 1)

    def test_an_ambiguous_cue_is_reported_not_guessed(self):
        scenes = self.scenes()
        cands = [{"line": 10, "speaker": "Alsire", "said": "Enough.",
                  "excerpt": {"in": [10, 0], "out": [10, 9]}}]
        _, remarks = route_unassigned_dialogue(scenes, cands, {}, cast_nodes=CAST)
        self.assertNotIn("cast_age_state", scenes[0]["dialogue"][0])
        amb = next(r for r in remarks if r["code"] == "dialogue_speaker_ambiguous")
        self.assertEqual(sorted(amb["ambiguous"]["Alsire"]), ["cast_lyra", "cast_lyron"])

    def test_an_agent_authored_line_is_never_overwritten(self):
        scenes = [{
            "id": "scene_001",
            "excerpts": {"scene": {"in": [1, 0], "out": [100, 0]}},
            "dialogue": [{"excerpt": {"in": [10, 0], "out": [10, 9]},
                          "cast_age_state": {"cast_id": "cast_kirya"}}],
        }]
        route_unassigned_dialogue(scenes, self.candidates(), {}, cast_nodes=CAST)
        first = scenes[0]["dialogue"][0]
        self.assertEqual(first["cast_age_state"]["cast_id"], "cast_kirya")
        self.assertNotIn("auto_routed", first)


class CanonicalReportTests(unittest.TestCase):
    def test_it_lists_the_handles_each_entity_answers_to(self):
        rows = {r["id"]: r for r in canonical_report(CAST, prefix="cast_")}
        self.assertIn("lyra", rows["cast_lyra"]["handles"])
        self.assertIn("lyron", rows["cast_lyron"]["handles"])

    def test_it_names_the_clash_before_a_run_hits_it(self):
        cast = [
            {"id": "cast_lyra", "name": "Lyra Alsire", "aliases": ["Alsire"]},
            {"id": "cast_lyron", "name": "Lyron Alsire", "aliases": ["Alsire"]},
        ]
        rows = {r["id"]: r for r in canonical_report(cast, prefix="cast_")}
        self.assertIn("alsire", rows["cast_lyra"]["shared"])
        self.assertIn("alsire", rows["cast_lyron"]["shared"])


class ContractIsStatedTests(unittest.TestCase):
    """The resolver is forgiving; the contract is what makes it unnecessary."""

    def test_the_output_mandate_states_the_canonical_rule(self):
        text = (ROOT / "agent_prompts" / "output_mandate.md").read_text(encoding="utf-8")
        self.assertIn("CANONICAL NAMING", text)
        self.assertIn("cast_lyron", text)
        self.assertIn("aliases", text)

    def test_the_schema_carries_the_alias_channel(self):
        schema = json.loads((ROOT / "schemas" / "world.schema.json").read_text(encoding="utf-8"))
        for family in ("cast", "locations", "props"):
            with self.subTest(family=family):
                self.assertIn("aliases", schema["properties"][family]["items"]["properties"])


class ExamplesTeachTheContractTests(unittest.TestCase):
    """A rule the schema example contradicts is a rule the model will not follow.

    The examples ride in the same system message as the mandate, and this repo
    has already established that a model shown a shape returns it. They taught
    `cast_1` — a number that answers to no cue a script would ever use — while
    the mandate above them asked for a canonical handle.
    """

    EXAMPLES = sorted((ROOT / "schemas").glob("*_example.json"))

    def _world(self) -> dict:
        d = json.loads((ROOT / "schemas" / "world_graph_example.json").read_text(encoding="utf-8"))
        return d.get("world") if "cast" in (d.get("world") or {}) else d

    def test_no_example_demonstrates_a_numbered_entity_id(self):
        import re

        for path in self.EXAMPLES:
            with self.subTest(example=path.name):
                found = re.findall(r'"(cast_\d+|loc_\d+|prop_\d+|fac_\d+)"', path.read_text(encoding="utf-8"))
                self.assertEqual(found, [], f"{path.name} teaches numbered ids: {sorted(set(found))}")

    def test_the_world_example_demonstrates_the_alias_channel(self):
        world = self._world()
        for family in ("cast", "locations", "props"):
            entities = world.get(family) or []
            self.assertTrue(entities, f"{family} missing from the world example")
            with self.subTest(family=family):
                self.assertTrue(
                    any(e.get("aliases") for e in entities),
                    f"no {family} entity declares aliases, so the channel is never shown",
                )

    def test_every_cue_the_examples_use_resolves_to_exactly_one_cast(self):
        cast = self._world()["cast"]
        for cue in ("LILA", "Lila", "Lila Chen", "Chen", "Detective Chen",
                    "MARCO", "Marco", "Marco Alvarez", "Alvarez", "the harbourmaster"):
            with self.subTest(cue=cue):
                got = resolve_speaker(cue, cast)
                self.assertTrue(got.ok, f"{cue!r} does not resolve against the example world")

    def test_the_example_cast_share_no_handle(self):
        # If the teaching material contained an ambiguity, it would be teaching
        # agents to build one.
        for row in canonical_report(self._world()["cast"], prefix="cast_"):
            self.assertEqual(row["shared"], [], f"{row['id']} shares a handle: {row['shared']}")

    def test_one_character_carries_one_name_across_every_example(self):
        # `cast_2` was "Marco" in beat/frames/scene prose and "Ruth" in the cut
        # example's speaker_name — the same drift the contract exists to stop,
        # sitting inside the material agents learn from.
        for path in self.EXAMPLES:
            with self.subTest(example=path.name):
                self.assertNotIn("Ruth", path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
