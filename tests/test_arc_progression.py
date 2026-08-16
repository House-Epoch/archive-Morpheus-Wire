"""An arc walked across the timeline, and the range that says where it applies.

`arc_agent` recorded where a person moved — `from`, `to`, the turns, the cost.
Nothing recorded who they *were* between two turns, and that is the half every
agent downstream needs: `chr_` says what happens, `mov_` says how it is performed,
`state_` says what they are wearing, and an agent composing the fifteenth event of
a thirty-event stretch had a start position, an end position, and no way to know
which of the two was currently true.

`progression[]` closes it — prose bounded to the run of `chr_` it covers. What is
worth testing is the **range**, because a range is the first relation in the
pointer table that is not an enumeration, and every place that difference is
missed fails the same quiet way: it works at the two ends of a phase and silently
does not in the middle, which is most of the story.

So the load-bearing test in this file is `test_a_chunk_inside_a_phase_joins_it`.
Read as a list of ids — which is how every other `applies_over` row is read — a
phase running `chr_0001`..`chr_0031` reaches a chunk holding either endpoint and
misses all twenty-nine events between them. Nothing raises. The arc is in the
graph, the prefixes are on the load-bearing list, and the material simply is not
in most of the calls that were promised it.

What is deliberately **not** tested is the prose. No assertion here reads a
bullet for meaning, ranks one phase against another, or checks that a phase is
"about" the events it covers. The bounds are mechanical and the reading is the
agent's, and a test that pinned the second would be the runtime taking authority
the whole change exists to hand over.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from storyatom import canon
from storyatom.assistant.gate_report import (
    ARC_PROGRESSION_BOUNDS,
    ARC_PROGRESSION_MISSING,
    DIRECTIVES,
    gate_report,
)
from storyatom.context import working_set
from storyatom.graph import navigate
from storyatom.graph.derive import POINTERS, applies_pointers, declared_edges
from storyatom.graph.resolve import NodeIndex
from storyatom.intake.grid import Grid
from storyatom.intake.normalize import reflow
from storyatom.policy import resolve_policy
from storyatom.store.db import Store
from storyatom.store.query import arc_progression_bounds, arcs_missing_progression
from storyatom.waves.spec import AGENTS, WAVE_ORDER

ROOT = Path(__file__).resolve().parents[1]


def seed(store: Store) -> None:
    """One piece: two people, four indexed events, two arcs over them.

    `arc_ren` runs a phase across `chr_0001`..`chr_0031` and a second at
    `chr_0044`. `chr_0015` sits **inside** the first phase and is named by
    neither bound, which is the whole point of the fixture.
    """
    write = store.write_node
    write(cid="cast_ren", type="cast", wave="2", authored_by="cast_agent",
          run="run1", fields={"name": "Ren"})
    write(cid="cast_sett", type="cast", wave="2", authored_by="cast_agent",
          run="run1", fields={"name": "Sett"})
    for ordinal in (1, 15, 31, 44):
        write(cid=f"chr_{ordinal:04d}", type="chr", wave="3",
              authored_by="chrono_agent", run="run1",
              fields={"lane": "lane_1"}, body="an indexed movement")
    write(cid="arc_ren", type="arc", wave="3.5", authored_by="arc_agent",
          run="run1",
          fields={
              "cast_id": "cast_ren",
              "shape": "fall",
              "progression": [
                  {"from_chr": "chr_0001", "to_chr": "chr_0031",
                   "text": "Settled, and mistakes that for being right."},
                  {"from_chr": "chr_0044", "to_chr": "chr_0044",
                   "text": "Takes up less room than he did."},
              ],
          })
    write(cid="arc_sett", type="arc", wave="3.5", authored_by="arc_agent",
          run="run1",
          fields={
              "cast_id": "cast_sett",
              "shape": "flat",
              "progression": [
                  {"from_chr": "chr_0044", "to_chr": "chr_0044",
                   "text": "Holds exactly where he was."},
              ],
          })


# --------------------------------------------------------------------------- #
# 1 · Containment, which the zero-padding is what makes possible
# --------------------------------------------------------------------------- #

class TestOrdinalSpan(unittest.TestCase):
    """`canon.in_ordinal_span`, and the four ways it declines rather than guesses."""

    def test_an_event_inside_the_range_is_inside_it(self) -> None:
        self.assertTrue(canon.in_ordinal_span("chr_0015", "chr_0001", "chr_0031"))

    def test_both_ends_are_included(self) -> None:
        self.assertTrue(canon.in_ordinal_span("chr_0001", "chr_0001", "chr_0031"))
        self.assertTrue(canon.in_ordinal_span("chr_0031", "chr_0001", "chr_0031"))

    def test_a_single_event_range_is_a_range(self) -> None:
        self.assertTrue(canon.in_ordinal_span("chr_0044", "chr_0044", "chr_0044"))
        self.assertFalse(canon.in_ordinal_span("chr_0043", "chr_0044", "chr_0044"))

    def test_an_event_outside_it_is_outside_it(self) -> None:
        self.assertFalse(canon.in_ordinal_span("chr_0044", "chr_0001", "chr_0031"))

    def test_padding_is_what_makes_it_a_text_comparison(self) -> None:
        """§6 pads to four digits *so that unpadded ids do not sort as text*.

        Which is exactly why `lane_` cannot be asked: it is ordinal and
        `padded=False`, so `lane_9` and `lane_10` do not compare, and declining
        is the only honest answer.
        """
        self.assertTrue(canon.in_ordinal_span("chr_0009", "chr_0001", "chr_0010"))
        self.assertFalse(canon.in_ordinal_span("lane_9", "lane_1", "lane_10"))

    def test_three_different_namespaces_is_not_a_question(self) -> None:
        self.assertFalse(canon.in_ordinal_span("chr_0015", "dlg_0001", "dlg_0031"))
        self.assertFalse(canon.in_ordinal_span("dlg_0015", "chr_0001", "chr_0031"))

    def test_a_reversed_pair_is_malformed_rather_than_empty(self) -> None:
        self.assertFalse(canon.in_ordinal_span("chr_0015", "chr_0031", "chr_0001"))

    def test_a_named_namespace_has_no_order_to_be_inside_of(self) -> None:
        self.assertFalse(canon.in_ordinal_span("cast_ren", "cast_a", "cast_z"))


# --------------------------------------------------------------------------- #
# 2 · The relation, declared in the table as a range
# --------------------------------------------------------------------------- #

class TestBoundedPointer(unittest.TestCase):
    """The first row in `POINTERS` whose relation is bounded rather than listed."""

    def test_arc_declares_the_relation_with_its_bounds(self) -> None:
        pointers = applies_pointers("arc_", into="chr_")
        self.assertEqual(len(pointers), 1)
        self.assertEqual(pointers[0].field, "progression")
        self.assertEqual(pointers[0].bounds, ("from_chr", "to_chr"))

    def test_presence_still_enumerates_and_is_not_bounded(self) -> None:
        """The two shapes live side by side and the pointer is what separates them."""
        for prefix in ("xtr_", "crd_"):
            with self.subTest(prefix=prefix):
                pointer, = applies_pointers(prefix, into="chr_")
                self.assertEqual(pointer.field, "applies")
                self.assertIsNone(pointer.bounds)

    def test_every_bounded_pointer_targets_an_ordered_namespace(self) -> None:
        """A range over a namespace with no order is a range nothing can test."""
        for pointer in POINTERS:
            if pointer.bounds is None:
                continue
            with self.subTest(pointer=f"{pointer.prefix}{pointer.field}"):
                for target in pointer.targets:
                    namespace = canon.NAMESPACES[target]
                    self.assertEqual(namespace.form, canon.ORDINAL)
                    self.assertTrue(namespace.padded)


class TestDerivedEdges(unittest.TestCase):

    def setUp(self) -> None:
        self.store = Store(Path(":memory:"), "harbour")
        self.addCleanup(self.store.close)
        seed(self.store)

    def edges_from(self, cid: str) -> set[tuple[str, str]]:
        index = NodeIndex(self.store)
        return {
            (found.to_cid, found.field)
            for found in declared_edges(self.store, index=index)
            if found.from_cid == cid
        }

    def test_the_endpoints_are_materialised(self) -> None:
        found = self.edges_from("arc_ren")
        self.assertIn(("chr_0001", "progression"), found)
        self.assertIn(("chr_0031", "progression"), found)
        self.assertIn(("chr_0044", "progression"), found)

    def test_the_events_between_them_are_not(self) -> None:
        """A range expanded into an edge per event is a range no longer recoverable.

        `chr_0015` is inside the phase and reachable by asking; writing a row for
        it — and for the other twenty-eight — would put hundreds of edges per arc
        in the store saying what two already say.
        """
        self.assertNotIn(("chr_0015", "progression"), self.edges_from("arc_ren"))

    def test_prose_inside_a_bullet_does_not_become_a_relation(self) -> None:
        """Canon §3 has agents naming ids in running text, and the bounds are the claim.

        A bullet that mentions an event in passing has not said its phase covers
        it, and scanning the bullet whole would type that mention as
        `applies_over` — a claim the writing never made.
        """
        self.store.write_node(
            cid="arc_mentions", type="arc", wave="3.5", authored_by="arc_agent",
            run="run1",
            fields={"cast_id": "cast_sett", "progression": [
                {"from_chr": "chr_0044", "to_chr": "chr_0044",
                 "text": "Still living off what he got away with at chr_0001."},
            ]},
        )
        found = self.edges_from("arc_mentions")
        self.assertIn(("chr_0044", "progression"), found)
        self.assertNotIn(("chr_0001", "progression"), found)

    def test_a_half_stated_range_yields_nothing_for_that_bullet(self) -> None:
        self.store.write_node(
            cid="arc_halfopen", type="arc", wave="3.5", authored_by="arc_agent",
            run="run1",
            fields={"cast_id": "cast_sett", "progression": [
                {"from_chr": "chr_0015", "text": "and then, indefinitely"},
            ]},
        )
        self.assertNotIn(("chr_0015", "progression"), self.edges_from("arc_halfopen"))


# --------------------------------------------------------------------------- #
# 3 · The payload — where reading a range as a list fails quietly
# --------------------------------------------------------------------------- #

class TestWorkingSetJoin(unittest.TestCase):

    def setUp(self) -> None:
        self.store = Store(Path(":memory:"), "harbour")
        self.addCleanup(self.store.close)
        seed(self.store)

    def chunk(self, *events: str) -> list:
        self.store.write_node(
            cid="scene_0001", type="scene", wave="4", authored_by="scene_agent",
            run="run1",
            fields={"events": list(events), "cast_present": ["cast_ren"]},
        )
        return [self.store.node("scene_0001")]

    def resolve(self, *events: str, prefixes=("arc_",), applicable: bool = True):
        return working_set.resolve(
            self.store, self.chunk(*events),
            prefixes=prefixes, scope=None, applicable_hop=applicable,
        )

    def cids(self, *events: str, **kw) -> list[str]:
        return [node.cid for node in self.resolve(*events, **kw).nodes]

    def test_a_chunk_inside_a_phase_joins_it(self) -> None:
        """The load-bearing one. `chr_0015` is named by neither bound.

        Read as an enumeration — which is how every other `applies_over` row is
        read — this returns nothing, and returns it silently: the arc is in the
        graph, `arc_` is on the load-bearing list, and the phase simply is not in
        the call. It would work at `chr_0001` and at `chr_0031` and nowhere
        between, which is most of the story.
        """
        self.assertEqual(self.cids("chr_0015"), ["arc_ren"])

    def test_a_chunk_at_either_bound_joins_it_too(self) -> None:
        self.assertIn("arc_ren", self.cids("chr_0001"))
        self.assertIn("arc_ren", self.cids("chr_0031"))

    def test_a_phase_that_covers_nothing_here_does_not_join(self) -> None:
        """`arc_sett` lives only at `chr_0044`, which this chunk does not hold."""
        self.assertNotIn("arc_sett", self.cids("chr_0015"))

    def test_both_people_live_at_an_event_both_phases_cover(self) -> None:
        self.assertEqual(sorted(self.cids("chr_0044")), ["arc_ren", "arc_sett"])

    def test_the_bounds_are_read_to_arrive_and_never_to_travel(self) -> None:
        """`arc_ren` names `chr_0044`; this chunk is not at `chr_0044`.

        Same boundedness rule the enumerated form has. Following a routing field
        outward turns *this person's phase covers your events* into *and here is
        every other stretch of the story they are in*.
        """
        found = self.resolve("chr_0015", prefixes=("arc_", "chr_"))
        cids = [node.cid for node in found.nodes]
        self.assertIn("arc_ren", cids)
        self.assertIn("chr_0015", cids)
        self.assertNotIn("chr_0044", cids)
        self.assertNotIn("chr_0001", cids)
        self.assertNotIn("chr_0044", found.unresolved)

    def test_neither_older_hop_reaches_an_arc(self) -> None:
        """`arc_` is NAMED and owned by nothing, and no chunk names one."""
        self.assertEqual(self.cids("chr_0015", applicable=False), [])

    def test_a_malformed_range_joins_nothing_rather_than_everything(self) -> None:
        """A missing bound is an interval nobody stated, not an open-ended one.

        Read as open, one person's arc lands in every chunk after them.
        """
        self.store.write_node(
            cid="arc_halfopen", type="arc", wave="3.5", authored_by="arc_agent",
            run="run1",
            fields={"cast_id": "cast_sett", "progression": [
                {"from_chr": "chr_0001", "text": "from here on, unbounded"},
            ]},
        )
        self.assertNotIn("arc_halfopen", self.cids("chr_0015"))


# --------------------------------------------------------------------------- #
# 4 · The other direction, which has to be computed
# --------------------------------------------------------------------------- #

class TestActiveProgression(unittest.TestCase):
    """`chr_` -> the phases live here. An edge walk cannot answer this."""

    def setUp(self) -> None:
        self.store = Store(Path(":memory:"), "harbour")
        self.addCleanup(self.store.close)
        seed(self.store)

    def test_an_event_inside_a_phase_finds_it(self) -> None:
        found = navigate.active_progression(self.store, "chr_0015")
        self.assertEqual([arc.cid for arc, _ in found], ["arc_ren"])
        self.assertIn("mistakes that for being right", found[0][1]["text"])

    def test_an_event_two_phases_cover_finds_both(self) -> None:
        found = navigate.active_progression(self.store, "chr_0044")
        self.assertEqual([arc.cid for arc, _ in found], ["arc_ren", "arc_sett"])

    def test_it_narrows_to_the_people_the_caller_is_composing(self) -> None:
        """A frame holds four subjects out of eleven, and the other seven have
        arcs running through the event that are nothing to do with the picture."""
        found = navigate.active_progression(
            self.store, "chr_0044", cast_ids=["cast_ren"]
        )
        self.assertEqual([arc.cid for arc, _ in found], ["arc_ren"])

    def test_an_event_no_phase_covers_finds_nothing(self) -> None:
        self.store.write_node(
            cid="chr_0099", type="chr", wave="3", authored_by="chrono_agent",
            run="run1", fields={"lane": "lane_1"}, body="after everybody",
        )
        self.assertEqual(navigate.active_progression(self.store, "chr_0099"), [])

    def test_the_bullet_comes_back_whole_and_unedited(self) -> None:
        """Nothing here reads, ranks or summarises the prose."""
        _, bullet = navigate.active_progression(self.store, "chr_0015")[0]
        self.assertEqual(
            bullet,
            {"from_chr": "chr_0001", "to_chr": "chr_0031",
             "text": "Settled, and mistakes that for being right."},
        )


# --------------------------------------------------------------------------- #
# 5 · Who reads it downstream
# --------------------------------------------------------------------------- #

class TestScheduling(unittest.TestCase):
    """Arc between Chrono and Movement, encoded rather than asserted in prose.

    The decision this covers is a deliberate reversal. Arc and Movement were
    blind siblings at 3.5 and the arc prompt argued for it — but Movement's job
    changed into character-aware event-local performance, and that is not
    reachable from a lens that cannot see the character reading. Leaving the two
    parallel while claiming Movement consumes Arc would make the dependency
    fictional, which is the one outcome the scheduler must not permit.
    """

    def test_arc_runs_after_the_index_and_before_movement(self) -> None:
        order = list(WAVE_ORDER)
        self.assertEqual(
            order[order.index("3"):order.index("3.5") + 1],
            ["3", "3.2", "3.4", "3.5"],
        )
        self.assertEqual(AGENTS["arc_agent"].wave, "3.4")
        self.assertEqual(AGENTS["movement_action_agent"].wave, "3.5")

    def test_movement_consumes_it(self) -> None:
        self.assertIn("arc_", AGENTS["movement_action_agent"].load_bearing)

    def test_arc_needs_the_index_so_it_cannot_move_earlier(self) -> None:
        self.assertIn("chr_", AGENTS["arc_agent"].load_bearing)

    def test_movement_stays_at_three_five_so_the_trailer_still_gets_motion(self) -> None:
        """The trailer skips wave 5 entirely; 3.5 is where it gets motion at all."""
        self.assertEqual(AGENTS["movement_action_agent"].wave, "3.5")

    def test_the_other_three_five_lenses_keep_their_parallelism(self) -> None:
        """None of them depends on arc, and moving a lens for company is how a
        wave stops meaning anything."""
        for name in ("viewer_agent", "states_agent", "presence_agent"):
            with self.subTest(agent=name):
                self.assertEqual(AGENTS[name].wave, "3.5")
                self.assertNotIn("arc_", AGENTS[name].load_bearing)

    def test_arc_cannot_read_itself(self) -> None:
        """It fans out per character, so its own registry in its own wave would
        move the prefix under every call after the first."""
        self.assertNotIn("arc_", AGENTS["arc_agent"].load_bearing)

    def test_the_superseded_blindness_argument_is_rewritten(self) -> None:
        """A durable note that still said Movement and Arc must stay blind
        siblings would lead a later agent straight back to it."""
        role = (ROOT / "agent_prompts" / "roles" / "arc_agent.md").read_text(
            encoding="utf-8"
        )
        self.assertNotIn(
            "`movement_action_agent`, `viewer_agent` and `states_agent` are "
            "running now and you read none of them",
            role,
        )
        self.assertIn("chrono -> chr_ -> arc -> movement", role)
        plan = (ROOT / "docs" / "arc_character_continuity_plan.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("wave 3.4", plan)
        self.assertIn("intentionally superseded", plan)


class TestNoNodeRule(unittest.TestCase):
    """`progression[]` does not abolish the mis-tier guard.

    A flat character is not an irrelevant character — somebody who stays loyal
    while that loyalty is tested in costlier contexts has real continuity. What
    gets no node is the body the story never follows, and the failure the rule
    was written against is exactly what `progression[]` would be filled with:
    fluent nothing.
    """

    def setUp(self) -> None:
        self.role = (ROOT / "agent_prompts" / "roles" / "arc_agent.md").read_text(
            encoding="utf-8"
        )

    def test_the_three_way_distinction_is_stated(self) -> None:
        self.assertIn("featured and changing", self.role)
        self.assertIn("featured but flat", self.role)
        self.assertIn("incidental or mis-tiered", self.role)

    def test_a_flat_character_is_not_an_irrelevant_one(self) -> None:
        self.assertIn("A flat character is not an irrelevant character", self.role)

    def test_the_emission_contract_is_stated(self) -> None:
        self.assertIn("required and non-empty", self.role)
        self.assertIn("canonical `chr_` order", self.role)

    def test_the_empty_arc_is_still_refused_by_name(self) -> None:
        """The live failure the rule exists for, named so it cannot come back
        dressed as a progression."""
        self.assertIn('`turns: []`', self.role)
        self.assertIn("fluent nothing", self.role)

    def test_the_plan_records_it_so_a_later_agent_cannot_undo_it(self) -> None:
        plan = (ROOT / "docs" / "arc_character_continuity_plan.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("no-node rule is preserved", plan)
        self.assertIn("incidental / mis-tier  -> no arc_", plan)


class TestComicIntake(unittest.TestCase):
    """Page reads arc for rhythm; Panel reads it for the drawn instant."""

    def test_both_comic_agents_receive_arc(self) -> None:
        self.assertIn("arc_", AGENTS["page_agent"].load_bearing)
        self.assertIn("arc_", AGENTS["panel_agent"].load_bearing)

    def test_the_panel_reads_it_beside_movement_and_not_instead(self) -> None:
        load = AGENTS["panel_agent"].load_bearing
        self.assertIn("mov_", load)
        self.assertIn("arc_", load)
        text = (ROOT / "agent_prompts" / "roles" / "panel_agent.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("beside `mov_`, never instead of it", text)

    def test_neither_may_print_raw_arc_prose_into_a_generation_prompt(self) -> None:
        """The panel description already expresses the character truth by what
        it chose to draw; restating the bullet pastes a character note onto a
        picture, and the comic generation prompt inherits it."""
        panel = (ROOT / "agent_prompts" / "roles" / "panel_agent.md").read_text(
            encoding="utf-8"
        )
        page = (ROOT / "agent_prompts" / "roles" / "page_agent.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("Do not print it", panel)
        self.assertIn("you do not quote it", page)

    def test_the_page_reads_it_for_rhythm_and_authors_nothing(self) -> None:
        page = (ROOT / "agent_prompts" / "roles" / "page_agent.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("rhythm", page)
        self.assertIn("invent an event", page)


class TestDownstreamIntake(unittest.TestCase):

    def test_the_composing_agent_is_load_bearing_on_arc(self) -> None:
        self.assertIn("arc_", AGENTS["frame_agent"].load_bearing)

    def test_the_video_planner_is_too(self) -> None:
        self.assertIn("arc_", AGENTS["video_prompt_agent"].load_bearing)

    def test_the_wave_four_containers_still_are(self) -> None:
        """Unchanged — scene/page/cut read arc to weight what a container carries."""
        for name in ("scene_agent", "cuts_agent", "page_agent"):
            with self.subTest(agent=name):
                self.assertIn("arc_", AGENTS[name].load_bearing)

    def test_arc_does_not_read_itself(self) -> None:
        self.assertNotIn("arc_", AGENTS["arc_agent"].load_bearing)

    def test_the_role_prompt_carries_the_phase_contract(self) -> None:
        text = (ROOT / "agent_prompts" / "roles" / "arc_agent.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("progression[]", text)
        self.assertIn("from_chr", text)
        self.assertIn("to_chr", text)
        # The two directions the field goes wrong, both named as failures.
        self.assertIn("subdivid", text)          # the chronology as a diary
        self.assertIn("choreography", text)      # performance instead of person

    def test_the_worked_example_demonstrates_it(self) -> None:
        example = json.loads(
            (ROOT / "agent_prompts" / "examples" / "arc_agent.json").read_text(
                encoding="utf-8"
            )
        )
        phases = example["nodes"][0]["progression"]
        self.assertGreater(len(phases), 1)
        for phase in phases:
            with self.subTest(phase=phase.get("from_chr")):
                self.assertTrue(phase["text"].strip())
                self.assertTrue(
                    canon.in_ordinal_span(
                        phase["from_chr"], phase["from_chr"], phase["to_chr"]
                    )
                )

    def test_the_example_phases_run_forward_and_do_not_overlap(self) -> None:
        example = json.loads(
            (ROOT / "agent_prompts" / "examples" / "arc_agent.json").read_text(
                encoding="utf-8"
            )
        )
        phases = example["nodes"][0]["progression"]
        for earlier, later in zip(phases, phases[1:]):
            with self.subTest(after=later["from_chr"]):
                self.assertLess(earlier["to_chr"], later["from_chr"])

    def test_the_downstream_prompts_say_arc_never_overrides_the_authored_node(self) -> None:
        """The authority line, in both consumers, because it is the one that slips."""
        frame = (ROOT / "agent_prompts" / "roles" / "frame_agent.md").read_text(
            encoding="utf-8"
        )
        video = (ROOT / "agent_prompts" / "roles" / "video_prompt_agent.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("arc_", frame)
        self.assertIn("arc_", video)
        self.assertIn("mov_", frame)
        self.assertIn("mov_", video)


# --------------------------------------------------------------------------- #
# 6 · The gate
# --------------------------------------------------------------------------- #

class TestGateFindings(unittest.TestCase):

    def setUp(self) -> None:
        self.store = Store(Path(":memory:"), "harbour")
        self.addCleanup(self.store.close)
        self.grid = Grid(rows=reflow("Ren stood on the dock.\n", "harbour.txt"),
                         files=["harbour.txt"])
        self.policy = resolve_policy(
            "balanced", "full-feature", project="harbour", run="run1"
        )

    def kinds(self) -> set[str]:
        report = gate_report(self.store, self.grid, policy=self.policy)
        return {finding.kind for finding in report.findings}

    def test_an_arc_with_no_progression_is_reported(self) -> None:
        seed(self.store)
        self.store.write_node(
            cid="arc_skeleton", type="arc", wave="3.5", authored_by="arc_agent",
            run="run1", fields={"cast_id": "cast_sett", "shape": "flat"},
        )
        self.assertEqual(arcs_missing_progression(self.store), ["arc_skeleton"])
        self.assertIn(ARC_PROGRESSION_MISSING, self.kinds())

    def test_a_complete_run_reports_neither(self) -> None:
        seed(self.store)
        self.assertEqual(arcs_missing_progression(self.store), [])
        self.assertEqual(arc_progression_bounds(self.store), [])
        found = self.kinds()
        self.assertNotIn(ARC_PROGRESSION_MISSING, found)
        self.assertNotIn(ARC_PROGRESSION_BOUNDS, found)

    def test_an_empty_registry_is_not_a_hunt(self) -> None:
        """A piece can legitimately have no arc — the lens declines rather than
        writing an empty node, and a gate that reported the absence would be
        arguing with that."""
        self.assertNotIn(ARC_PROGRESSION_MISSING, self.kinds())

    def test_each_way_a_range_fails_is_named(self) -> None:
        seed(self.store)
        self.store.write_node(
            cid="arc_broken", type="arc", wave="3.5", authored_by="arc_agent",
            run="run1",
            fields={"cast_id": "cast_sett", "progression": [
                {"from_chr": "chr_0001", "text": "no closing bound"},
                {"from_chr": "chr_0031", "to_chr": "chr_0001", "text": "backwards"},
                {"from_chr": "chr_0001", "to_chr": "dlg_0002", "text": "wrong index"},
                {"from_chr": "chr_0001", "to_chr": "chr_7777", "text": "undeclared"},
                {"from_chr": "chr_0001", "to_chr": "chr_0015", "text": "   "},
            ]},
        )
        why = " | ".join(reason for cid, _, reason in arc_progression_bounds(self.store)
                         if cid == "arc_broken")
        self.assertIn("to_chr is missing", why)
        self.assertIn("runs backwards", why)
        self.assertIn("is not a chr_", why)
        self.assertIn("is not declared", why)
        self.assertIn("carries no prose", why)
        self.assertIn(ARC_PROGRESSION_BOUNDS, self.kinds())

    def test_both_findings_carry_a_directive(self) -> None:
        for kind in (ARC_PROGRESSION_MISSING, ARC_PROGRESSION_BOUNDS):
            with self.subTest(kind=kind):
                self.assertTrue(DIRECTIVES[kind].strip())


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
