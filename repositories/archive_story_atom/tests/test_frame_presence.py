"""Extras and crowds, from the events they apply to as far as the moving picture.

The defect this covers was an architectural drop rather than a prompt omission.
`presence_agent` mints `xtr_` and `crd_` and routes each onto the story events it
occupies with `applies: [chr_…]`; `frame_agent`'s role prompt has named both
namespaces in `subjects[]` since it was written. In between, wave-6 context
assembly bounds the segment-9 working set by `AgentSpec.load_bearing`, and
neither prefix was on the list — so every extra and every crowd in the piece was
filtered out before the one call that composes the picture they stand in.

Adding two prefixes to a tuple is necessary and is not sufficient, which is the
half worth testing hardest. Presence is `NAMED` and owned by nothing, so the
reverse hop cannot see it; and the relation is written on the presence node
pointing *at* the events, so the forward hop cannot either. It needs the third
hop, and the third hop needs three properties that are quiet when they break: it
must reach the crowd standing in this scene, it must not reach the crowd standing
in the next one, and it must not use the crowd it reached as a way of reaching
forty events on the far side of the piece.

What is deliberately **not** tested here is anything that reads visibility off a
composition. There is no assertion that a close-up drops a crowd or that a wide
carries one, because there is no such rule to assert: `applies` is factual
presence and what the camera reveals of it is `frame_agent`'s decision. A test
that pinned it would be the mechanical layer taking the authority the whole
change exists to hand over.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from storyatom.agents.roles import default_prompts, example_document
from storyatom.context import working_set
from storyatom.graph.derive import APPLIES_OVER, POINTERS, applies_fields
from storyatom.store.db import Store
from storyatom.waves.spec import AGENTS, PICTURE_NAMESPACES
from tests.test_wave_runner import RunnerTestCase, answer

PRESENCE = ("xtr_", "crd_")


# --------------------------------------------------------------------------- #
# 1 · The relation, read off the table rather than hard-coded
# --------------------------------------------------------------------------- #

class TestAppliesFields(unittest.TestCase):
    """`applies_over` is the declared relation, and the table is the policy.

    The correction that matters here is the one about ownership: presence is
    written twice. A source-established body roster declares the extras and
    crowds the text puts on the page, and `presence_agent` maps those onto events
    after chrono while minting whatever the source only implied. Both write the
    same field on the same namespace, so a reader that asks *which fields declare
    this relation* never has to know which of them ran — and a reader that named
    `presence_agent` would have to be edited the day the roster lands.
    """

    def test_both_presence_namespaces_declare_the_relation(self) -> None:
        self.assertEqual(applies_fields("xtr_", into="chr_"), ("applies",))
        self.assertEqual(applies_fields("crd_", into="chr_"), ("applies",))

    def test_state_cause_prose_is_not_an_applicability_field(self) -> None:
        self.assertEqual(applies_fields("state_", into="chr_"), ("applies",))

    def test_a_namespace_that_declares_no_such_field_gets_nothing(self) -> None:
        for prefix in ("frame_", "beat_", "mov_", "loc_", "dlg_"):
            with self.subTest(prefix=prefix):
                self.assertEqual(applies_fields(prefix, into="chr_"), ())

    def test_the_reader_names_no_agent_and_no_prefix(self) -> None:
        """It answers from `POINTERS`, so a new declarer joins without an edit."""
        declared = {
            pointer.prefix
            for pointer in POINTERS
            if pointer.type == APPLIES_OVER and "chr_" in pointer.targets
        }
        self.assertEqual(
            declared, {prefix for prefix in declared if applies_fields(prefix, into="chr_")}
        )
        # And presence is in it, beside the wardrobe that reaches events the same way.
        self.assertLessEqual(set(PRESENCE), declared)

    def test_a_target_that_is_not_the_event_index_does_not_match(self) -> None:
        self.assertEqual(applies_fields("crd_", into="cast_"), ())


# --------------------------------------------------------------------------- #
# 2 · The hop itself, where it can be seen apart from the payload
# --------------------------------------------------------------------------- #

class TestApplicableHop(unittest.TestCase):
    """One scene, and a piece with more in it than the scene.

    `crd_quay` stands in this scene and in one far away — one mass, many
    `applies`, which is what the role prompt asks for. `crd_ballroom` and
    `xtr_ferryman` stand only in the event next door. The first must arrive, the
    second and third must not, and the forty-fourth event must not arrive either,
    on the back of the crowd that legitimately did.
    """

    def setUp(self) -> None:
        self.store = Store(Path(":memory:"), "harbour")
        self.addCleanup(self.store.close)
        write = self.store.write_node
        write(cid="spc_human", type="spc", wave="1", authored_by="species_agent",
              run="run1", fields={"name": "human"})
        write(cid="cast_ren", type="cast", wave="2", authored_by="cast_agent",
              run="run1", fields={"name": "Ren"})
        write(cid="chr_0001", type="chr", wave="3", authored_by="chrono_agent",
              run="run1", fields={"lane": "lane_1"}, body="cast_ren on the quay")
        write(cid="chr_0044", type="chr", wave="3", authored_by="chrono_agent",
              run="run1", fields={"lane": "lane_1"}, body="the ball, much later")
        # One mass, two events, and only one of them is this chunk's.
        write(cid="crd_quay", type="crd", wave="3.5", authored_by="presence_agent",
              run="run1",
              fields={"applies": ["chr_0001", "chr_0044"], "genotype": "spc_human",
                      "how_many": "about eighty, thinning at the edges"})
        write(cid="crd_ballroom", type="crd", wave="3.5",
              authored_by="presence_agent", run="run1",
              fields={"applies": ["chr_0044"], "genotype": "spc_human",
                      "how_many": "a hundred under the chandeliers"})
        write(cid="xtr_clerk", type="xtr", wave="3.5", authored_by="presence_agent",
              run="run1",
              fields={"applies": ["chr_0001"], "genotype": "spc_human",
                      "from_crowd": "crd_quay", "description": "the clerk"})
        write(cid="xtr_ferryman", type="xtr", wave="3.5",
              authored_by="presence_agent", run="run1",
              fields={"applies": ["chr_0044"], "genotype": "spc_human",
                      "description": "the ferryman"})
        write(cid="scene_0001", type="scene", wave="4", authored_by="scene_agent",
              run="run1", fields={"events": ["chr_0001"],
                                  "cast_present": ["cast_ren"]})

    def resolve(self, *prefixes: str, applicable: bool = True):
        return working_set.resolve(
            self.store, [self.store.node("scene_0001")],
            prefixes=prefixes, scope=None, applicable_hop=applicable,
        )

    def cids(self, *prefixes: str, applicable: bool = True) -> list[str]:
        return [node.cid for node in self.resolve(*prefixes, applicable=applicable).nodes]

    def test_presence_applying_to_this_chunk_arrives(self) -> None:
        found = self.cids(*PRESENCE)
        self.assertIn("crd_quay", found)
        self.assertIn("xtr_clerk", found)

    def test_presence_applying_only_elsewhere_does_not(self) -> None:
        found = self.cids(*PRESENCE)
        self.assertNotIn("crd_ballroom", found)
        self.assertNotIn("xtr_ferryman", found)

    def test_neither_hop_that_existed_could_reach_presence_at_all(self) -> None:
        """The finding, stated as a test: this is why two prefixes were not enough.

        `xtr_` and `crd_` are NAMED and owned by nothing, so there is no
        ownership to read backwards, and no field on the chunk names them, so
        there is nothing to read forwards. With the third hop off they are on the
        load-bearing list and still absent — which is exactly the state wave 6
        was in.
        """
        self.assertEqual(self.cids(*PRESENCE, applicable=False), [])

    def test_the_routing_field_is_read_to_arrive_and_never_to_travel(self) -> None:
        """`crd_quay` applies to `chr_0044`, and `chr_0044` is not this scene's.

        This is the boundedness property and it is the one that fails quietly. A
        crowd is deliberately piece-wide — one quay mass across forty events — so
        following `applies` outward turns a join into the manuscript arriving by
        way of a crowd nobody in this scene is looking at.
        """
        found = self.resolve(*PRESENCE, "chr_")
        cids = [node.cid for node in found.nodes]
        self.assertIn("crd_quay", cids)
        self.assertIn("chr_0001", cids)
        self.assertNotIn("chr_0044", cids)
        # Nor is the withheld id reported as one nothing declares — it resolves.
        self.assertNotIn("chr_0044", found.unresolved)

    def test_everything_else_the_presence_node_names_still_travels(self) -> None:
        """Only the routing field is withheld. The genotype and the mass are not.

        `xtr_clerk` stepped out of `crd_quay` and inherits `spc_human`; both are
        statements about what the body IS rather than about where it stands, and
        an extra that arrived without its species is a body with no kind.
        """
        cids = self.cids(*PRESENCE, "spc_")
        self.assertIn("spc_human", cids)
        self.assertIn("crd_quay", cids)

    def test_an_event_reached_by_prose_is_not_an_event_presence_anchors_on(self) -> None:
        """Generic citations stay navigable but do not become applicability.

        A `state_` may mention a `chr_` in cause prose. The working-set reader
        can still show that cited node, but only structural `applies[]` creates
        the `applies_over` relation used by surface/package binding.
        """
        self.store.write_node(
            cid="state_ren_oilskin", type="state", wave="3.5",
            authored_by="states_agent", run="run1",
            fields={"cast_id": "cast_ren", "cause": "she went out at chr_0044"},
        )
        found = self.resolve("state_", "chr_", *PRESENCE)
        cids = [node.cid for node in found.nodes]
        self.assertIn("state_ren_oilskin", cids)   # owned by a cast_ this scene has
        self.assertIn("chr_0044", cids)            # generic citation remains readable
        self.assertNotIn("crd_ballroom", cids)     # but never stood in by this scene
        self.assertNotIn("xtr_ferryman", cids)

    def test_the_hop_does_not_care_which_agent_minted_the_presence(self) -> None:
        """Early-declared and later-inferred presence join on the same terms.

        The intended wave-2 body roster declares what the source establishes;
        `presence_agent` maps those and mints what the source only implied. The
        join reads the field, so the `authored_by` and the wave are not its
        business — and a join that had hard-coded the minting agent would drop
        every body the roster declared.
        """
        self.store.write_node(
            cid="xtr_dockhand", type="xtr", wave="2", authored_by="cast_agent",
            run="run1",
            fields={"applies": ["chr_0001"], "genotype": "spc_human",
                    "description": "the dockhand named on page one"},
        )
        self.assertIn("xtr_dockhand", self.cids(*PRESENCE))

    def test_the_load_bearing_list_is_still_the_bound(self) -> None:
        """A namespace off the list is not resolved, however applicable it is."""
        self.assertEqual(self.cids("crd_"), ["crd_quay"])
        self.assertNotIn("xtr_clerk", self.cids("crd_"))

    def test_the_order_is_the_roster_s_then_the_registry_s(self) -> None:
        """Same rule as the other two hops: the list's order, not a sort."""
        self.assertEqual(self.cids("xtr_", "crd_"), ["xtr_clerk", "crd_quay"])
        self.assertEqual(self.cids("crd_", "xtr_"), ["crd_quay", "xtr_clerk"])

    def test_scope_is_honoured(self) -> None:
        """A crowd another medium declared is not this run's crowd.

        Waves 0-3.5 write `scope=None` and every medium reads them, so the test
        that matters is that a scoped node from the *other* medium is dropped
        while the shared one is kept.
        """
        self.store.write_node(
            cid="crd_comic_only", type="crd", wave="3.5",
            authored_by="presence_agent", run="run1", scope="comic",
            fields={"applies": ["chr_0001"], "genotype": "spc_human",
                    "how_many": "a dozen"},
        )
        found = working_set.resolve(
            self.store, [self.store.node("scene_0001")],
            prefixes=PRESENCE, scope="full-feature",
        )
        cids = [node.cid for node in found.nodes]
        self.assertIn("crd_quay", cids)            # scope-independent, shared
        self.assertNotIn("crd_comic_only", cids)   # another medium's


# --------------------------------------------------------------------------- #
# 3 · The contract, transcribed in three places that must agree
# --------------------------------------------------------------------------- #

class TestLoadBearingContract(unittest.TestCase):
    """Context Assembly §2's row 6, the spec table, and the role prompt.

    The failure mode is a promise in one of them that the other two do not keep,
    which is exactly what this change was fixing: the role prompt named `xtr_`
    and `crd_` in `subjects[]` and neither the design row nor the spec column
    did, so the promise was made on every call and kept on none.
    """

    ROOT = Path(__file__).resolve().parents[1]

    def test_frame_agent_is_load_bearing_on_both_presence_namespaces(self) -> None:
        for prefix in PRESENCE:
            with self.subTest(prefix=prefix):
                self.assertIn(prefix, AGENTS["frame_agent"].load_bearing)

    def test_the_design_row_names_them_too(self) -> None:
        text = (self.ROOT / "agent_prompts" / "design"
                / "Context_Assembly_v1.5.md").read_text(encoding="utf-8")
        row = next(
            line for line in text.splitlines()
            if line.startswith("| 6 |") and "frame_agent" in line
        )
        for prefix in PRESENCE:
            with self.subTest(prefix=prefix):
                self.assertIn(f"`{prefix}`", row)

    def test_the_role_prompt_states_the_presence_contract(self) -> None:
        text = default_prompts().role_text("frame_agent") or ""
        # The three questions, the relation they arrive by, and the line that
        # keeps applicability from being read as an instruction to render.
        self.assertIn("applies", text)
        self.assertIn("Applicability is factual presence", text)
        self.assertIn("mass", text)

    def test_the_working_set_promise_names_what_the_join_delivers(self) -> None:
        """Row 6's prompt lists what arrives at segment 9; it now lists presence."""
        text = default_prompts().role_text("frame_agent") or ""
        promise = text.split("## YOUR WORKING SET", 1)[1].split("##", 1)[0]
        for prefix in PRESENCE:
            with self.subTest(prefix=prefix):
                self.assertIn(prefix, promise)


# --------------------------------------------------------------------------- #
# 4 · Who resolves presence, and who inherits it
# --------------------------------------------------------------------------- #

class TestComicBranch(unittest.TestCase):
    """`panel_` is the comic picture, so the comic branch of the chain ends there.

    The same join, the same authority line, one namespace over. What is worth
    testing separately is the thing that would be easy to get wrong: putting the
    intake on `page_agent` because a page is what the fan-out is over. A page is
    a layout unit — it arranges rectangles — and asking it to choose who is in a
    drawing would put an artistic decision in the agent least equipped to make it.
    """

    def setUp(self) -> None:
        self.store = Store(Path(":memory:"), "harbour")
        self.addCleanup(self.store.close)
        write = self.store.write_node
        write(cid="spc_human", type="spc", wave="1", authored_by="species_agent",
              run="run1", fields={"name": "human"})
        write(cid="cast_mei", type="cast", wave="2", authored_by="cast_agent",
              run="run1", fields={"name": "Mei"})
        for ordinal in (7, 60):
            write(cid=f"chr_{ordinal:04d}", type="chr", wave="3",
                  authored_by="chrono_agent", run="run1",
                  fields={"lane": "lane_1"}, body="an event")
        write(cid="crd_market", type="crd", wave="3.5", authored_by="presence_agent",
              run="run1",
              fields={"applies": ["chr_0007"], "genotype": "spc_human",
                      "how_many": "a morning market, forty or so"})
        write(cid="xtr_clerk", type="xtr", wave="2", authored_by="cast_agent",
              run="run1",
              fields={"applies": ["chr_0007"], "genotype": "spc_human",
                      "description": "the clerk at the second desk"})
        write(cid="crd_elsewhere", type="crd", wave="3.5",
              authored_by="presence_agent", run="run1",
              fields={"applies": ["chr_0060"], "genotype": "spc_human",
                      "how_many": "a different room entirely"})
        write(cid="page_0021", type="page", wave="4", authored_by="page_agent",
              run="run1", scope="comic",
              fields={"events": ["chr_0007"], "cast_present": ["cast_mei"]})

    def test_the_comic_picture_agent_is_load_bearing_on_presence(self) -> None:
        for prefix in PRESENCE:
            with self.subTest(prefix=prefix):
                self.assertIn(prefix, AGENTS["panel_agent"].load_bearing)

    def test_the_panel_resolves_presence_and_the_page_does_not(self) -> None:
        """A page arranges rectangles. It does not decide who is in a drawing."""
        self.assertTrue(AGENTS["panel_agent"].composes_pictures)
        self.assertFalse(AGENTS["page_agent"].composes_pictures)
        for prefix in PRESENCE:
            with self.subTest(prefix=prefix):
                self.assertNotIn(prefix, AGENTS["page_agent"].load_bearing)

    def test_applicable_presence_reaches_the_panel_chunk(self) -> None:
        found = working_set.resolve(
            self.store, [self.store.node("page_0021", scope="comic")],
            prefixes=PRESENCE, scope="comic",
        )
        cids = [node.cid for node in found.nodes]
        self.assertIn("crd_market", cids)
        self.assertIn("xtr_clerk", cids)

    def test_presence_from_another_page_does_not_leak_in(self) -> None:
        found = working_set.resolve(
            self.store, [self.store.node("page_0021", scope="comic")],
            prefixes=PRESENCE, scope="comic",
        )
        self.assertNotIn("crd_elsewhere", [node.cid for node in found.nodes])

    def test_the_join_is_the_same_one_whichever_agent_minted_the_body(self) -> None:
        """`xtr_clerk` is roster-declared at wave 2 and `crd_market` inferred at
        3.5. Both arrive on the same terms — the comic branch inherits the
        producer-agnostic property rather than reimplementing it."""
        found = working_set.resolve(
            self.store, [self.store.node("page_0021", scope="comic")],
            prefixes=PRESENCE, scope="comic",
        )
        by_cid = {node.cid: node for node in found.nodes}
        self.assertEqual(by_cid["xtr_clerk"].wave, "2")
        self.assertEqual(by_cid["crd_market"].wave, "3.5")

    def test_the_panel_records_what_it_drew_for_the_package_to_bind(self) -> None:
        """The page package unions final panel manifestations, so a body drawn
        and not recorded is a body no reference can be bound for."""
        text = default_prompts().authored_pack("panel_agent")
        self.assertIn("presence[]", text)
        self.assertIn("union", text)
        example = json.loads(example_document("panel_agent") or "{}")
        drawn = [n for n in example["nodes"] if n.get("presence")]
        self.assertTrue(drawn)
        for node in drawn:
            with self.subTest(cid=node["cid"]):
                for row in node["presence"]:
                    if isinstance(row, str):
                        self.fail("presence[] is a bare id; extras need band")
                    cid = row.get("xtr_id") or row.get("crd_id")
                    self.assertTrue(cid.startswith(("xtr_", "crd_")))
                    if cid.startswith("xtr_"):
                        self.assertIn("band", row)
                        self.assertNotIn("state", row)

    def test_the_panel_prompt_carries_the_same_authority_line(self) -> None:
        text = default_prompts().authored_pack("panel_agent")
        self.assertIn("Applicability is what is in the space", text)
        self.assertIn("mass", text)
        # And no size-based visibility rule, which is the comic form of the
        # shot-scale heuristic this whole change refuses.
        self.assertIn("no rule that reads off panel size", text)

    ROOT = Path(__file__).resolve().parents[1]


class TestCompositionAuthority(unittest.TestCase):
    """`applies` says a body is in the event. It does not say the camera sees it.

    Which makes the hop a property of the agent rather than of the wave: the call
    that composes the picture is the one party in a position to decide what the
    composition reveals, and every call after it is handed the answer already
    written on the frames. A downstream lens that walked the relation again would
    be restaging a scene wave 6 has staged — and would disagree with it exactly
    where a decision had been made.
    """

    def test_the_agents_that_author_pictures_resolve_presence(self) -> None:
        self.assertTrue(AGENTS["frame_agent"].composes_pictures)
        self.assertTrue(AGENTS["panel_agent"].composes_pictures)

    def test_every_agent_handed_pictures_inherits_instead(self) -> None:
        for name in ("blocking_agent", "atmosphere_agent", "sfx_agent"):
            with self.subTest(agent=name):
                self.assertFalse(AGENTS[name].composes_pictures)

    def test_the_property_is_derived_from_what_the_agent_mints(self) -> None:
        for spec in AGENTS.values():
            with self.subTest(agent=spec.name):
                self.assertEqual(
                    spec.composes_pictures,
                    bool(set(spec.namespaces) & set(PICTURE_NAMESPACES)),
                )

    def test_both_picture_agents_resolve_presence_and_nobody_else_does(self) -> None:
        """Film and comic, and the two of them only."""
        resolving = {
            spec.name for spec in AGENTS.values() if spec.composes_pictures
        }
        self.assertEqual(resolving, {"frame_agent", "panel_agent"})

    def test_the_video_planner_carries_presence_so_a_clip_can_hold_identity(self) -> None:
        """Forward hop only: the extras a frame put in shot, as objects.

        A clip has to keep an extra's identity across a cut and a crowd's density
        across a primary-to-extension handoff, and neither is knowable from a
        bare id in `subjects[]`.
        """
        for prefix in PRESENCE:
            with self.subTest(prefix=prefix):
                self.assertIn(prefix, AGENTS["clip_planner_agent"].load_bearing)


# --------------------------------------------------------------------------- #
# 5 · End to end: the payload, the prefix, and the moving picture
# --------------------------------------------------------------------------- #

class TestPresenceReachesTheCall(RunnerTestCase):
    """Segment 9 of a real wave-6 call, and of the wave-9 call that follows it."""

    def seed(self) -> None:
        scope = self.policy.scope.name
        self.seed_cast("ren")
        write = self.store.write_node
        write(cid="spc_human", type="spc", wave="1", authored_by="species_agent",
              run="run1", fields={"name": "human"})
        write(cid="scene_0001", type="scene", wave="4", authored_by="scene_agent",
              run="run1", scope=scope,
              fields={"number": 1, "events": ["chr_0001"],
                      "cast_present": ["cast_ren"], "location": "loc_quay"})
        write(cid="chr_0001", type="chr", wave="3", authored_by="chrono_agent",
              run="run1", fields={"lane": "lane_1"},
              body="cast_ren pushes through to the water")
        write(cid="chr_0044", type="chr", wave="3", authored_by="chrono_agent",
              run="run1", fields={"lane": "lane_1"}, body="the ball, much later")
        write(cid="loc_quay", type="loc", wave="2", authored_by="location_agent",
              run="run1", fields={"name": "The quay", "scale": "open ground"})
        write(cid="crd_quay", type="crd", wave="3.5", authored_by="presence_agent",
              run="run1",
              fields={"applies": ["chr_0001", "chr_0044"], "genotype": "spc_human",
                      "how_many": "about eighty, thinning at the edges"})
        write(cid="crd_ballroom", type="crd", wave="3.5",
              authored_by="presence_agent", run="run1",
              fields={"applies": ["chr_0044"], "genotype": "spc_human",
                      "how_many": "a hundred under the chandeliers"})
        write(cid="xtr_clerk", type="xtr", wave="3.5", authored_by="presence_agent",
              run="run1",
              fields={"applies": ["chr_0001"], "genotype": "spc_human",
                      "description": "a clerk with an armful of dockets"})

    @staticmethod
    def slice_of(user: str) -> str:
        return user.split("# YOUR SLICE\n", 1)[-1].split("\n# THE ASK", 1)[0]

    @staticmethod
    def prefix_of(user: str) -> str:
        """Segments 2..8 — everything the fan-out hash is taken over."""
        return user.split("# YOUR SLICE\n", 1)[0]

    def frame_slice(self) -> str:
        self.seed()
        runner = self.runner(
            lambda n, user: answer([{"cid": "frame_scene_0001_0001"}])
        )
        self.run_async(runner.run_agent(AGENTS["frame_agent"]))
        return self.slice_of(self.client.prompts[0][1])

    def test_the_crowd_and_the_extra_reach_the_call_that_composes_them(self) -> None:
        first = self.frame_slice()
        self.assertIn("## YOUR WORKING SET", first)
        self.assertIn("crd_quay", first)
        self.assertIn("about eighty", first)
        self.assertIn("xtr_clerk", first)
        self.assertIn("armful of dockets", first)

    def test_the_crowd_standing_in_another_scene_does_not(self) -> None:
        first = self.frame_slice()
        self.assertNotIn("crd_ballroom", first)
        self.assertNotIn("under the chandeliers", first)

    def test_presence_rides_at_segment_nine_and_the_prefix_still_hashes_once(self) -> None:
        """The property that fails silently — a payload that grew above the slice.

        Presence is in the wave-3.5 registries at segment 5 already, byte for
        byte. The working set is duplication on purpose, and it is only free
        while it stays below the cache boundary.
        """
        self.seed()
        self.store.write_node(
            cid="scene_0002", type="scene", wave="4", authored_by="scene_agent",
            run="run1", scope=self.policy.scope.name,
            fields={"number": 2, "events": ["chr_0044"]},
        )
        runner = self.runner(
            lambda n, user: answer([{"cid": f"frame_scene_000{n}_0001"}])
        )

        report = self.run_async(runner.run_agent(AGENTS["frame_agent"]))

        first, second = (user for _, user in self.client.prompts)
        # The crowd is in the prefix, at segment 5, and that is correct — the
        # registries carry every declared node and always did. What must not move
        # is the prefix itself: the working set is the same objects again, below
        # the cache boundary, so both calls hash one prefix and each slice
        # resolves its own presence underneath it.
        self.assertIn("crd_quay", self.prefix_of(first))
        self.assertNotIn("## YOUR WORKING SET", self.prefix_of(first))
        self.assertEqual(self.prefix_of(first), self.prefix_of(second))
        self.assertEqual(len({call.prefix_hash for call in report.calls}), 1)
        # And the two slices genuinely differ — each scene got its own crowd.
        self.assertIn("crd_quay", self.slice_of(first))
        self.assertNotIn("crd_ballroom", self.slice_of(first))
        self.assertIn("crd_ballroom", self.slice_of(second))
        self.assertNotEqual(self.slice_of(first), self.slice_of(second))

    def test_the_video_planner_is_handed_the_presence_the_frame_manifested(self) -> None:
        """Inherited through `subjects[]`, never re-resolved from `applies`.

        `crd_quay` applies to this scene's event, so a planner that walked the
        relation would carry it whether or not any frame put it in shot. This
        frame puts the clerk in and leaves the mass out, and what reaches wave 9
        is the composition's answer rather than the graph's.
        """
        self.seed()
        self.store.write_node(cid='lane_1', type='lane', wave='3', authored_by='chrono_agent',
            run='run1', scope=self.policy.scope.name, fields={})
        self.store.write_node(
            cid="frame_scene_0001_0001", type="frame", wave="6",
            authored_by="frame_agent", run="run1", scope=self.policy.scope.name,
            fields={"container_id": "scene_0001", "delivery_order": 1,
                    "evt_id": "chr_0001", "shot": "close", "view": "rad_180",
                    "subjects": ["cast_ren", "xtr_clerk"],
                    "composition": "the clerk half out of frame at her shoulder"},
        )
        self.store.write_node(
            cid="video_frame_scene_0001_0001", type="video", wave="8",
            authored_by="assemble", run="run1", scope=self.policy.scope.name,
            fields={},
        )
        runner = self.runner(
            lambda n, user: json.dumps({"patches": [], "has_more": False})
        )

        self.run_async(runner.run_agent(AGENTS["clip_planner_agent"]))

        user = self.client.prompts[0][1]
        context = (
            user.split("# VIDEO V2 CONTAINER CONTEXT", 1)[-1]
            if "# VIDEO V2 CONTAINER CONTEXT" in user
            else self.slice_of(user)
        )
        self.assertIn("xtr_clerk", context)
        self.assertNotIn("about eighty", context)     # the mass this frame left out


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
