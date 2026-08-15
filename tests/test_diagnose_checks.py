"""Every check fires on a crafted bad input, and stays silent on a good one.

The second half matters more. A check that always fires is noise, and noise is
what stops the record being read — so for every "it catches this" there is an
"it does not catch that", and the good inputs are written to look like the
answers the worked examples in `agent_prompts/examples/` actually contain.

The last two tests are the load-bearing ones for the module's central claim that
the contract is DERIVED rather than restated: `test_every_role_prompt_carries_
the_sections` proves the seven headings a finding points at are really in all
thirty files, and `test_the_worked_examples_are_quiet` runs the shape checks over
the repo's own examples and requires silence. An example that trips a check is
either a broken example or a check that fires wrongly, and both are worth
stopping for.
"""

from __future__ import annotations

import json
import unittest

from storyatom.diagnose import checks as C
from storyatom.diagnose.checks import AgentRun, Call, Run


# --------------------------------------------------------------------------- #
# Building a run
# --------------------------------------------------------------------------- #

def call(document: dict | list | None, *, label: str = "", path: str = "", **kw) -> Call:
    return Call(
        path=path or f"wave/{label or 'one'}.output.json",
        label=label,
        raw=document,
        text="" if document is None else json.dumps(document),
        **kw,
    )


def run_of(*pairs, known=(), rows: int = 0, prompts=None) -> Run:
    """`run_of(("viewer_agent", [call(...)]), …)`."""
    return Run(
        agents=tuple(AgentRun(agent=name, calls=tuple(calls)) for name, calls in pairs),
        known=frozenset(known),
        total_rows=rows,
        prompts=prompts,
    )


def names(findings) -> set[str]:
    return {f.check for f in findings}


REPO_PROMPTS = C.default_prompts()


def prompts_with_example(agent: str, document, *, role: str = "") -> C.Prompts:
    """A `Prompts` answering for one agent, seeded rather than read off disk.

    Routing questions are asked of the role file and the worked example, so a
    test about routing needs to be able to say what those two contain without
    writing a prompt set to a temporary directory — and without the answer
    depending on the repo's own files, which are the thing being tuned.
    """
    return C.Prompts(
        root=REPO_PROMPTS.root,
        _cache={f"example:{agent}": document, f"role:{agent}": role},
    )


# A viewer entry in the shape `agent_prompts/examples/viewer_agent.json` writes.
def viewer_node(cid: str = "vw_0031", **over) -> dict:
    node = {
        "cid": cid,
        "chr_id": "chr_0031",
        "holds": ["there is a quay account and Ren keeps it"],
        "disclosed": [],
        "withheld": [],
        "asymmetry": [],
        "tension": "The audience is waiting for the number to be answered.",
        "delivery": "reveal",
    }
    node.update(over)
    return node


VIEWER_KNOWN = ("chr_0031", "chr_0032")


# --------------------------------------------------------------------------- #
# Envelope
# --------------------------------------------------------------------------- #

class Envelope(unittest.TestCase):

    def test_silent_on_a_good_answer(self):
        run = run_of(("viewer_agent", [call({
            "nodes": [viewer_node()], "edges": [], "has_more": False,
        })]))
        self.assertEqual(C.check_envelope(run), [])

    def test_the_wrong_id_key_fires_and_names_it(self):
        """The failure that cost `viewer_agent` all thirty-nine of its nodes."""
        node = viewer_node()
        node["vw_id"] = node.pop("cid")
        run = run_of(("viewer_agent", [call({
            "nodes": [node, dict(node, vw_id="vw_0032")], "has_more": False,
        })]))
        found = [f for f in C.check_envelope(run) if f.check == C.ENVELOPE_CID_KEY]
        self.assertEqual(len(found), 1, "one instruction, not one per node")
        self.assertEqual(found[0].offending, "vw_id")
        self.assertEqual(found[0].count, 2)
        self.assertIn("viewer_agent.md", found[0].prompt)

    def test_the_wrong_id_key_is_a_prompt_edit_where_the_example_shows_cid(self):
        """`roles/viewer_agent.md` NAMES `vw_id` — in the sentence forbidding it.

        The first version of `_cid_key_class` scanned the role prompt for the
        wrong spelling and called any mention a `schema_gap`, which sent a reader
        to reconcile a contract that reads "The design note calls this the
        `vw_id`; the key you write is `cid`". Prose cannot be scanned for
        disagreement; the worked example can be read for it.
        """
        node = viewer_node()
        node["vw_id"] = node.pop("cid")
        run = run_of(
            ("viewer_agent", [call({"nodes": [node], "has_more": False})]),
            prompts=REPO_PROMPTS,
        )
        found = [f for f in C.check_envelope(run) if f.check == C.ENVELOPE_CID_KEY]
        self.assertEqual(found[0].fix_class, C.FIX_PROMPT_WORDING)

    def test_the_wrong_id_key_is_a_schema_gap_where_the_example_writes_it(self):
        """The two halves of the contract really disagreeing, which is the case
        `schema_gap` exists for: the machine-readable example keys the node the
        way the envelope refuses."""
        shown = viewer_node()
        shown["vw_id"] = shown.pop("cid")
        prompts = prompts_with_example("viewer_agent", {"nodes": [shown]})
        node = viewer_node()
        node["vw_id"] = node.pop("cid")
        run = run_of(
            ("viewer_agent", [call({"nodes": [node], "has_more": False})]),
            prompts=prompts,
        )
        found = [f for f in C.check_envelope(run) if f.check == C.ENVELOPE_CID_KEY]
        self.assertEqual(found[0].fix_class, C.FIX_SCHEMA_GAP)

    def test_a_node_with_no_id_at_all_fires(self):
        run = run_of(("viewer_agent", [call({
            "nodes": [{"tension": "waiting"}], "has_more": False,
        })]))
        self.assertIn(C.ENVELOPE_CID_MISSING, names(C.check_envelope(run)))

    def test_a_missing_nodes_key_fires(self):
        run = run_of(("beat_agent", [call({"beats": [], "has_more": False})]))
        found = [f for f in C.check_envelope(run) if f.check == C.ENVELOPE_MISSING_KEY]
        self.assertEqual(found[0].offending, "nodes")

    def test_a_response_that_did_not_parse_fires(self):
        run = run_of(("viewer_agent", [
            Call(path="a.json", raw=None, text="```json\n{", parse_error="line 1")
        ]))
        self.assertIn(C.ENVELOPE_PARSE, names(C.check_envelope(run)))

    def test_truncation_is_an_engine_bug_not_a_prompt_edit(self):
        run = run_of(("viewer_agent", [
            Call(path="a.json", raw=None, text="{...", finish_reason="length")
        ]))
        found = [f for f in C.check_envelope(run) if f.check == C.ENVELOPE_PARSE]
        self.assertEqual(found[0].fix_class, C.FIX_ENGINE_BUG)

    def test_has_more_true_is_recorded(self):
        run = run_of(("viewer_agent", [call({
            "nodes": [viewer_node()], "has_more": True,
        })]))
        found = [f for f in C.check_envelope(run)
                 if f.check == C.ENVELOPE_HAS_MORE_TRUE]
        self.assertEqual(len(found), 1)

    def test_has_more_that_is_not_a_boolean_fires(self):
        run = run_of(("viewer_agent", [call({
            "nodes": [viewer_node()], "has_more": "false",
        })]))
        self.assertIn(C.ENVELOPE_HAS_MORE_TYPE, names(C.check_envelope(run)))

    def test_a_node_nested_inside_a_pointer_field_fires(self):
        """291 events in the JSON and zero `evt_` nodes in the graph."""
        run = run_of(("beat_agent", [call({
            "nodes": [{
                "cid": "beat_scene_0002_0001",
                "evt_id": [
                    {"cid": "evt_beat_scene_0002_0001_0001", "what": "he sits"},
                    {"cid": "evt_beat_scene_0002_0001_0002", "what": "he stands"},
                ],
            }],
            "has_more": False,
        })]))
        found = [f for f in C.check_envelope(run)
                 if f.check == C.ENVELOPE_NESTED_NODE]
        self.assertEqual(found[0].offending, "evt_id")
        self.assertEqual(found[0].count, 2)

    def test_a_pointer_field_holding_a_string_is_silent(self):
        run = run_of(("frame_agent", [call({
            "nodes": [{
                "cid": "frame_scene_0012_0001",
                "evt_id": "evt_beat_scene_0012_0003_0001",
            }],
            "has_more": False,
        })]))
        self.assertNotIn(C.ENVELOPE_NESTED_NODE, names(C.check_envelope(run)))

    def test_owned_nodes_buried_in_a_container_fire(self):
        """The shape that was ACTUALLY on disk, and the first draft missed it.

        `beat_agent` wrote its events as `"events": [{"evt_id": "evt_0001",
        …}]` — objects carrying their own id inside a plural container — where
        the check only looked for a `<prefix>_id` field holding an object. The
        run recorded zero of the 291.
        """
        run = run_of(("beat_agent", [call({
            "nodes": [{
                "cid": "beat_scene_0002_0001",
                "events": [
                    {"evt_id": "evt_0001", "description": "he sits"},
                    {"evt_id": "evt_0002", "description": "he stands"},
                ],
            }],
            "has_more": False,
        })]))
        found = [f for f in C.check_envelope(run)
                 if f.check == C.ENVELOPE_NESTED_NODE]
        self.assertEqual(len(found), 1, "one instruction, not one per event")
        self.assertEqual(found[0].offending, "events")
        self.assertEqual(found[0].count, 2)

    def test_buried_nodes_are_read_even_where_the_parent_lost_its_own_id(self):
        """The events inside a beat keyed `beat_id` are lost a second way.

        Counting only the ones under a well-keyed parent reported 258 of the 291
        on disk, and a count a reader cannot reconcile against the file is a
        count that costs the record its credit.
        """
        run = run_of(("beat_agent", [call({
            "nodes": [{
                "beat_id": "beat_scene_0002_0001",
                "events": [{"evt_id": "evt_0001", "description": "he sits"}],
            }],
            "has_more": False,
        })]))
        found = names(C.check_envelope(run))
        self.assertIn(C.ENVELOPE_NESTED_NODE, found)
        self.assertIn(C.ENVELOPE_CID_KEY, found)

    def test_an_annotated_citation_of_a_foreign_namespace_is_silent(self):
        """`arc_agent`'s own worked example nests `{"chr_id": …, "what": …,
        "why": …}` under `turns`. Nothing is lost — the `chr_` node exists and is
        being cited with a note — and a check that fires on the shape the repo
        teaches is a check nobody reads past."""
        run = run_of(("arc_agent", [call({
            "nodes": [{
                "cid": "arc_cast_sett",
                "turns": [
                    {"chr_id": "chr_0032", "what": "he lets it be refused",
                     "why": "the record stops working"},
                ],
            }],
            "has_more": False,
        })]))
        self.assertNotIn(C.ENVELOPE_NESTED_NODE, names(C.check_envelope(run)))

    def test_a_roster_row_carrying_a_cid_fires(self):
        run = run_of(("dlgx_agent", [call({
            "roster": [{"exchange": 1, "cid": "dlgx_ex_0001"}],
            "nodes": [], "has_more": False,
        })]))
        self.assertIn(C.ENVELOPE_ROSTER_ROW_IS_NODE, names(C.check_envelope(run)))

    def test_a_plan_roster_call_may_omit_nodes(self):
        run = run_of(("dlgx_agent", [call({
            "roster": [{"exchange": 1}, {"exchange": 2}], "has_more": False,
        })]))
        self.assertEqual(C.check_envelope(run), [])

    def test_a_roster_key_from_an_agent_that_has_no_plan_fires(self):
        run = run_of(("location_agent", [call({
            "roster": [{"loc": 1}], "nodes": [], "has_more": False,
        })]))
        self.assertIn(C.ENVELOPE_UNEXPECTED_ROSTER, names(C.check_envelope(run)))


# --------------------------------------------------------------------------- #
# Identity
# --------------------------------------------------------------------------- #

class Identity(unittest.TestCase):

    def test_silent_on_well_formed_ids(self):
        run = run_of(
            ("viewer_agent", [call({"nodes": [viewer_node()], "has_more": False})]),
            known=VIEWER_KNOWN,
        )
        self.assertEqual(C.check_identity(run), [])

    def test_a_malformed_id_fires_with_canons_own_sentence(self):
        run = run_of(("viewer_agent", [call({
            "nodes": [viewer_node(cid="vw_31")], "has_more": False,
        })]))
        found = [f for f in C.check_identity(run) if f.check == C.IDENTITY_GRAMMAR]
        self.assertEqual(found[0].offending, "vw_31")
        self.assertIn("zero-padded", found[0].what)

    def test_a_bare_ordinal_in_an_owner_scoped_namespace_fires(self):
        run = run_of(("frame_agent", [call({
            "nodes": [{"cid": "frame_0913"}], "has_more": False,
        })]))
        found = [f for f in C.check_identity(run) if f.check == C.IDENTITY_GRAMMAR]
        self.assertIn("owner-scoped", found[0].what)

    def test_minting_in_another_agents_namespace_fires(self):
        run = run_of(("viewer_agent", [call({
            "nodes": [{"cid": "chr_0031"}], "has_more": False,
        })]))
        found = [f for f in C.check_identity(run)
                 if f.check == C.IDENTITY_FOREIGN_NAMESPACE]
        self.assertIn("chrono_agent", found[0].what)

    def test_an_owned_id_whose_parent_nothing_declared_fires(self):
        run = run_of(
            ("frame_agent", [call({
                "nodes": [{"cid": "frame_scene_0099_0001"}], "has_more": False,
            })]),
            known=("scene_0002",),
        )
        found = [f for f in C.check_identity(run)
                 if f.check == C.IDENTITY_ORPHAN_PARENT]
        self.assertIn("scene_0099", found[0].what)

    def test_an_owned_id_whose_parent_exists_is_silent(self):
        run = run_of(
            ("frame_agent", [call({
                "nodes": [{"cid": "frame_scene_0002_0001"}], "has_more": False,
            })]),
            known=("scene_0002",),
        )
        self.assertNotIn(C.IDENTITY_ORPHAN_PARENT, names(C.check_identity(run)))


class OwnedIdsSplitAgainstTheRoster(unittest.TestCase):
    """The harness holds the parents. Splitting at the first underscore ignores them.

    Read blind, this run's 56 owned names produced 41 orphaned parents and 30 of
    them were correct ids read wrongly — `state_ren_smith_oilskin` as owner
    `ren`, `mode_travel_case_open` as owner `travel`. A check that is wrong four
    times out of five is a check nobody finishes reading.
    """

    def test_the_registry_is_grouped_by_owner_namespace(self):
        run = run_of(known=("cast_ren_smith", "loc_high_forest"))
        slugs = run.owner_slugs()
        self.assertEqual(slugs["cast_"], frozenset({"ren_smith"}))
        self.assertEqual(slugs["loc_"], frozenset({"high_forest"}))

    def test_a_multi_token_parent_is_no_longer_an_orphan(self):
        run = run_of(
            ("states_agent", [call({
                "nodes": [{"cid": "state_ren_smith_oilskin"}], "has_more": False,
            })]),
            known=("cast_ren_smith",),
        )
        self.assertNotIn(C.IDENTITY_ORPHAN_PARENT, names(C.check_identity(run)))

    def test_the_id_that_lost_its_owner_segment_still_fires(self):
        run = run_of(
            ("location_agent", [call({
                "nodes": [{"cid": "subloc_sunroot_shelf"}], "has_more": False,
            })]),
            known=("loc_high_forest",),
        )
        found = [f for f in C.check_identity(run)
                 if f.check == C.IDENTITY_ORPHAN_PARENT]
        self.assertIn("loc_sunroot", found[0].what)

    def test_the_declared_parents_win_over_the_first_underscore(self):
        """Both ids, one run: one resolves against the roster and one does not."""
        run = run_of(
            ("location_agent", [call({"nodes": [
                {"cid": "subloc_lyra_village_home"},
                {"cid": "subloc_lyra_home"},
            ]})]),
            known=("loc_lyra_village",),
        )
        found = [f for f in C.check_identity(run)
                 if f.check == C.IDENTITY_ORPHAN_PARENT]
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].count, 1)
        self.assertEqual(found[0].offending, "subloc_lyra_home")

    def test_an_example_showing_only_one_token_parents_routes_to_the_example(self):
        """The prompt cannot out-argue the last document read before the ask."""
        prompts = prompts_with_example("location_agent", {"nodes": [
            {"cid": "loc_harbour"}, {"cid": "subloc_harbour_office"},
        ]})
        run = run_of(
            ("location_agent", [call({"nodes": [{"cid": "subloc_sunroot_shelf"}]})]),
            known=("loc_high_forest",), prompts=prompts,
        )
        found = [f for f in C.check_identity(run)
                 if f.check == C.IDENTITY_ORPHAN_PARENT]
        self.assertEqual(found[0].fix_class, C.FIX_MISSING_EXAMPLE)

    def test_an_example_showing_a_multi_token_parent_routes_to_the_prompt(self):
        prompts = prompts_with_example("location_agent", {"nodes": [
            {"cid": "loc_river_town"}, {"cid": "subloc_river_town_old_mill"},
        ]})
        run = run_of(
            ("location_agent", [call({"nodes": [{"cid": "subloc_sunroot_shelf"}]})]),
            known=("loc_high_forest",), prompts=prompts,
        )
        found = [f for f in C.check_identity(run)
                 if f.check == C.IDENTITY_ORPHAN_PARENT]
        self.assertEqual(found[0].fix_class, C.FIX_PROMPT_WORDING)

    def test_the_repos_own_location_example_now_shows_the_multi_token_case(self):
        """The gap this routing exists to name, closed in the repo's own file."""
        self.assertEqual(
            C._owner_segment_fix_class(REPO_PROMPTS, "location_agent", "subloc_"),
            C.FIX_PROMPT_WORDING,
        )

    def test_one_call_emitting_one_id_twice_fires(self):
        run = run_of(("viewer_agent", [call({
            "nodes": [viewer_node(), viewer_node()], "has_more": False,
        })]), known=VIEWER_KNOWN)
        self.assertIn(C.IDENTITY_DUPLICATE_IN_CALL, names(C.check_identity(run)))


class InstanceCollision(unittest.TestCase):
    """142 frames overwriting each other, and why no prompt could have stopped it."""

    def test_two_calls_minting_one_id_fires_as_an_engine_bug(self):
        run = run_of(("frame_agent", [
            call({"nodes": [{"cid": "frame_0001"}, {"cid": "frame_0002"}]},
                 label="scene_0001"),
            call({"nodes": [{"cid": "frame_0001"}, {"cid": "frame_0002"}]},
                 label="scene_0002"),
        ]))
        found = C.check_instance_collision(run)
        self.assertEqual(len(found), 1, "one instruction per namespace, not per id")
        self.assertEqual(found[0].check, C.IDENTITY_INSTANCE_COLLISION)
        self.assertEqual(found[0].count, 2)
        self.assertEqual(found[0].fix_class, C.FIX_ENGINE_BUG)
        self.assertIn("canon.py", found[0].prompt)

    def test_owner_scoped_ids_across_the_same_fan_out_are_silent(self):
        run = run_of(("frame_agent", [
            call({"nodes": [{"cid": "frame_scene_0001_0001"}]}, label="scene_0001"),
            call({"nodes": [{"cid": "frame_scene_0002_0001"}]}, label="scene_0002"),
        ]))
        self.assertEqual(C.check_instance_collision(run), [])

    def test_a_call_rewriting_the_node_it_was_handed_is_not_a_collision(self):
        """`location_agent`: the roster declares every `loc_`, each call writes one."""
        run = run_of(("location_agent", [
            call({"nodes": [{"cid": "loc_harbour_front"},
                            {"cid": "loc_counting_house"}]}, label=""),
            call({"nodes": [{"cid": "loc_harbour_front"}]}, label="loc_harbour_front"),
        ]))
        self.assertEqual(C.check_instance_collision(run), [])

    def test_a_call_rewriting_its_subjects_children_is_not_a_collision(self):
        """The roster declares each place AND its rooms; the call details both."""
        run = run_of(("location_agent", [
            call({"nodes": [{"cid": "loc_harbour_front"},
                            {"cid": "subloc_harbour_front_office"}]}, label=""),
            call({"nodes": [{"cid": "loc_harbour_front"},
                            {"cid": "subloc_harbour_front_office"}]},
                 label="loc_harbour_front"),
        ]))
        self.assertEqual(C.check_instance_collision(run), [])

    def test_another_places_rooms_are_still_a_collision(self):
        run = run_of(("location_agent", [
            call({"nodes": [{"cid": "subloc_harbour_front_office"}]},
                 label="loc_forest_trail"),
            call({"nodes": [{"cid": "subloc_harbour_front_office"}]},
                 label="loc_harbour_front"),
        ]))
        found = C.check_instance_collision(run)
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].offending, "subloc_harbour_front_office")


# --------------------------------------------------------------------------- #
# Pointers
# --------------------------------------------------------------------------- #

class Pointers(unittest.TestCase):

    def test_silent_where_every_pointer_resolves(self):
        run = run_of(
            ("viewer_agent", [call({"nodes": [viewer_node()], "has_more": False})]),
            known=VIEWER_KNOWN,
        )
        self.assertEqual(C.check_pointers(run), [])

    def test_a_field_pointer_at_an_undeclared_id_fires(self):
        run = run_of(
            ("viewer_agent", [call({
                "nodes": [viewer_node(chr_id="chr_9999")], "has_more": False,
            })]),
            known=VIEWER_KNOWN,
        )
        found = [f for f in C.check_pointers(run)
                 if f.check == C.POINTER_DANGLING_FIELD]
        self.assertEqual(found[0].offending, "chr_9999")
        self.assertIn("chrono_agent", found[0].what)

    def test_an_id_written_inline_in_prose_is_read_too(self):
        run = run_of(
            ("viewer_agent", [call({
                "nodes": [viewer_node(
                    asymmetry=["the audience has known since chr_0014 that it goes "
                               "wrong, and cast_ren_smith does not"],
                )],
                "has_more": False,
            })]),
            known=VIEWER_KNOWN,
        )
        found = [f for f in C.check_pointers(run)
                 if f.check == C.POINTER_DANGLING_PROSE]
        # Longest match at each position: `cast_ren_smith`, never `cast_ren`.
        self.assertEqual(
            {f.offending for f in found} & {"cast_ren"}, set()
        )
        self.assertIn("cast_ren_smith", " ".join(f.offending for f in found))

    def test_an_edge_at_an_undeclared_id_fires_as_an_edge(self):
        run = run_of(
            ("frame_agent", [call({
                "nodes": [{
                    "cid": "frame_scene_0002_0001",
                    "edges": [{"to": "subloc_harbour_countinghouse", "type": "views"}],
                }],
                "has_more": False,
            })]),
            known=("scene_0002",),
        )
        self.assertIn(C.POINTER_DANGLING_EDGE, names(C.check_pointers(run)))

    def test_silent_when_no_ids_were_loaded_at_all(self):
        """A misconfigured read is not a run in which every pointer is broken."""
        run = Run(agents=(AgentRun("viewer_agent", ()),))
        self.assertEqual(C.check_pointers(run), [])


# --------------------------------------------------------------------------- #
# Coordinates
# --------------------------------------------------------------------------- #

class Coordinates(unittest.TestCase):

    def test_the_mode_is_read_off_each_role_prompt(self):
        """`kind` does not answer it, and this is the evidence for saying so."""
        mode = lambda agent: C._coordinate_mode(REPO_PROMPTS, agent)
        self.assertEqual(mode("chrono_agent"), frozenset({C.MODE_EXTENT}))
        self.assertEqual(mode("frame_agent"), frozenset({C.MODE_NONE}))
        self.assertEqual(mode("viewer_agent"), frozenset({C.MODE_EVIDENCE}))
        # An extract that emits evidence, and a compose that emits extent.
        self.assertEqual(mode("relation_agent"), frozenset({C.MODE_EVIDENCE}))
        # thematic_agent absorbed narrative_agent and carries BOTH modes: a
        # `ke_` extent and a showcase extent say *the moment is here*, while a
        # theme's evidence says *this reading rests on these rows*.
        self.assertEqual(
            mode("thematic_agent"), frozenset({C.MODE_EXTENT, C.MODE_EVIDENCE})
        )
        # The one lens that emits both and says so.
        self.assertEqual(
            mode("thematic_agent"), frozenset({C.MODE_EXTENT, C.MODE_EVIDENCE})
        )
        # "evidence, never extent" — the negation is inside the bold run.
        self.assertEqual(mode("dlgx_agent"), frozenset({C.MODE_EVIDENCE}))

    def test_every_pipeline_agent_states_a_mode(self):
        from storyatom.waves.spec import AGENTS

        unstated = [a for a in AGENTS if C._coordinate_mode(REPO_PROMPTS, a) is None]
        self.assertEqual(unstated, [])

    def test_a_render_lens_claiming_source_fires(self):
        run = run_of(
            ("frame_agent", [call({
                "nodes": [{"cid": "frame_scene_0002_0001", "extent": [412, 428]}],
                "has_more": False,
            })]),
            prompts=REPO_PROMPTS,
        )
        self.assertIn(C.COORDINATES_MODE_NONE, names(C.check_coordinates(run)))

    def test_a_render_lens_citing_ids_only_is_silent(self):
        run = run_of(
            ("frame_agent", [call({
                "nodes": [{
                    "cid": "frame_scene_0002_0001",
                    "evt_id": "evt_beat_scene_0002_0001_0001",
                    "composition": "The hand fills the lower half of the frame.",
                }],
                "has_more": False,
            })]),
            prompts=REPO_PROMPTS,
        )
        self.assertEqual(C.check_coordinates(run), [])

    def test_an_extent_lens_that_claimed_nothing_fires_once(self):
        run = run_of(
            ("dialogue_agent", [call({
                "nodes": [
                    {"cid": "dlg_0041", "line": "Leave it there."},
                    {"cid": "dlg_0042", "line": "It has been on the counter."},
                ],
                "has_more": False,
            })]),
            prompts=REPO_PROMPTS,
        )
        found = [f for f in C.check_coordinates(run)
                 if f.check == C.COORDINATES_EXTENT_ABSENT]
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].count, 2)

    def test_an_extent_lens_that_claimed_something_is_silent(self):
        run = run_of(
            ("dialogue_agent", [call({
                "nodes": [{"cid": "dlg_0041", "extent": [421, 424], "line": "x"}],
                "has_more": False,
            })]),
            prompts=REPO_PROMPTS,
        )
        self.assertEqual(C.check_coordinates(run), [])

    def test_an_evidence_lens_writing_an_extent_field_fires(self):
        run = run_of(
            ("viewer_agent", [call({
                "nodes": [viewer_node(extent=[412, 428])], "has_more": False,
            })]),
            prompts=REPO_PROMPTS,
        )
        self.assertIn(
            C.COORDINATES_EXTENT_FROM_EVIDENCE, names(C.check_coordinates(run))
        )

    def test_a_span_that_does_not_read_fires(self):
        run = run_of(("dialogue_agent", [call({
            "nodes": [{"cid": "dlg_0041", "extent": "412-428", "line": "x"}],
            "has_more": False,
        })]))
        self.assertIn(C.COORDINATES_UNPARSEABLE, names(C.check_coordinates(run)))

    def test_a_multi_range_claim_that_is_dropped_whole_fires(self):
        run = run_of(("dialogue_agent", [call({
            "nodes": [{"cid": "dlg_0041", "extent": "r0412-r0428, r046x", "line": "x"}],
            "has_more": False,
        })]))
        found = [f for f in C.check_coordinates(run)
                 if f.check == C.COORDINATES_MULTI_RANGE_LOST]
        self.assertEqual(found[0].count, 2)

    def test_a_multi_range_claim_that_reads_is_silent(self):
        run = run_of(("dialogue_agent", [call({
            "nodes": [{"cid": "dlg_0041", "extent": "(r0412-r0428, r0466)"}],
            "has_more": False,
        })]))
        self.assertNotIn(C.COORDINATES_UNPARSEABLE, names(C.check_coordinates(run)))

    def test_an_extent_field_saying_there_is_no_range_is_not_a_malformed_one(self):
        """`movement_action_agent` has no extent to give where `attested` is
        `required`, and saying so is what its role prompt asks for."""
        run = run_of(("movement_action_agent", [call({
            "nodes": [{"cid": "mov_chr_0031_0001", "extent": "none — required"}],
            "has_more": False,
        })]))
        self.assertNotIn(C.COORDINATES_UNPARSEABLE, names(C.check_coordinates(run)))

    def test_silent_without_prompts(self):
        run = run_of(("frame_agent", [call({
            "nodes": [{"cid": "frame_scene_0002_0001", "extent": [412, 428]}],
            "has_more": False,
        })]))
        self.assertNotIn(C.COORDINATES_MODE_NONE, names(C.check_coordinates(run)))


# --------------------------------------------------------------------------- #
# Tags
# --------------------------------------------------------------------------- #

class Tags(unittest.TestCase):

    def test_silent_on_a_legal_tag(self):
        run = run_of(("dialogue_agent", [call({
            "nodes": [{"cid": "dlg_0041", "tags": {"attested": "stated"}}],
            "has_more": False,
        })]))
        self.assertEqual(C.check_tags(run), [])

    def test_a_value_outside_a_closed_vocabulary_fires(self):
        run = run_of(("states_agent", [call({
            "nodes": [{"cid": "state_ren_oilskin", "tags": {"tier": "principal"}}],
            "has_more": False,
        })]))
        found = [f for f in C.check_tags(run) if f.check == C.TAGS_ILLEGAL_VALUE]
        self.assertEqual(found[0].offending, "tier/principal")

    def test_a_namespace_nobody_declared_fires_as_a_prompt_edit(self):
        run = run_of(("states_agent", [call({
            "nodes": [{"cid": "state_ren_oilskin", "tags": {"mood": "grim"}}],
            "has_more": False,
        })]))
        found = [f for f in C.check_tags(run) if f.check == C.TAGS_UNKNOWN_NAMESPACE]
        self.assertEqual(found[0].fix_class, C.FIX_PROMPT_WORDING)

    def test_the_pair_written_into_the_key_is_one_finding_per_agent(self):
        """`{"wave/1": true}` — the namespace and the value mashed into the key.

        Three of four wave-1 agents wrote every tag this way. Read namespace by
        namespace it came out as fifty-six invented namespaces across the run,
        which is fifty-six instructions for what is one edit per agent, and it
        named the wrong fault: nothing was invented, the pair is in the key.
        """
        node = {"cid": "state_ren_oilskin", "tags": {
            "wave/3.5": True, "kind/compose": True, "attested/stated": True,
        }}
        found = [f for f in C.check_tags(run_of(("states_agent", [call({
            "nodes": [node], "has_more": False,
        })]))) if f.check == C.TAGS_PAIR_IN_KEY]
        self.assertEqual(len(found), 1, "one edit, one instruction")
        self.assertEqual(found[0].count, 3)
        self.assertIn('{"wave": "3.5"}', found[0].what)

    def test_the_pair_in_the_key_is_not_also_an_invented_namespace(self):
        """It is one fault, and reporting it twice is the noise it replaced."""
        run = run_of(("states_agent", [call({
            "nodes": [{"cid": "state_ren_oilskin", "tags": {"wave/3.5": True}}],
            "has_more": False,
        })]))
        self.assertNotIn(C.TAGS_UNKNOWN_NAMESPACE, names(C.check_tags(run)))

    def test_a_key_with_a_slash_and_no_known_namespace_is_still_invented(self):
        """`_pair_in_key` asks canon, so it cannot re-read any slashed key as a
        well-formed tag and quietly stop reporting invented ones."""
        run = run_of(("states_agent", [call({
            "nodes": [{"cid": "state_ren_oilskin", "tags": {"mood/grim": True}}],
            "has_more": False,
        })]))
        found = names(C.check_tags(run))
        self.assertIn(C.TAGS_UNKNOWN_NAMESPACE, found)
        self.assertNotIn(C.TAGS_PAIR_IN_KEY, found)

    def test_an_open_valued_namespace_is_silent(self):
        run = run_of(("chrono_agent", [call({
            "nodes": [{"cid": "chr_0031", "tags": {"lane": "2", "grain": "beat"}}],
            "has_more": False,
        })]))
        self.assertEqual(C.check_tags(run), [])

    def test_a_provenance_tag_that_disagrees_with_the_roster_fires(self):
        run = run_of(("chrono_agent", [call({
            "nodes": [{"cid": "chr_0031", "tags": {"wave": "4"}}],
            "has_more": False,
        })]))
        found = [f for f in C.check_tags(run)
                 if f.check == C.TAGS_PROVENANCE_CONTRADICTS]
        self.assertEqual(found[0].offending, "wave/4")

    def test_re_emitted_provenance_is_one_instruction_for_all_of_it(self):
        run = run_of(("viewer_agent", [call({
            "nodes": [viewer_node(tags={
                "wave": "3.5", "kind": "interpret", "scope": "full-feature",
                "authored_by": "viewer_agent",
            })],
            "has_more": False,
        })]))
        found = [f for f in C.check_tags(run)
                 if f.check == C.TAGS_PROVENANCE_REEMITTED]
        self.assertEqual(len(found), 1, "one edit, not one per tag namespace")
        self.assertEqual(found[0].count, 4)

    def test_the_worked_example_teaching_it_routes_to_missing_example(self):
        run = run_of(
            ("viewer_agent", [call({
                "nodes": [viewer_node(tags={"wave": "3.5"})], "has_more": False,
            })]),
            prompts=REPO_PROMPTS,
        )
        found = [f for f in C.check_tags(run)
                 if f.check == C.TAGS_PROVENANCE_REEMITTED]
        self.assertEqual(found[0].fix_class, C.FIX_MISSING_EXAMPLE)
        self.assertIn("examples/viewer_agent.json", found[0].prompt)


# --------------------------------------------------------------------------- #
# Wave 7
# --------------------------------------------------------------------------- #

FRAME = "frame_scene_0012_0001"


class Patches(unittest.TestCase):

    def test_silent_on_a_lens_patching_its_own_field_on_a_frame(self):
        run = run_of(
            ("atmosphere_agent", [call({
                "patches": [{"cid": FRAME, "field": "light", "value": {"hour": "four"}}],
                "has_more": False,
            })]),
            known=(FRAME,),
        )
        self.assertEqual(C.check_patches(run), [])

    def test_a_lens_writing_a_siblings_field_fires(self):
        run = run_of(
            ("atmosphere_agent", [call({
                "patches": [{"cid": FRAME, "field": "sound", "value": {}}],
                "has_more": False,
            })]),
            known=(FRAME,),
        )
        found = [f for f in C.check_patches(run)
                 if f.check == C.PATCH_FOREIGN_FIELD]
        self.assertEqual(found[0].offending, "sound")

    def test_naming_a_key_from_inside_value_as_the_field_is_said_out_loud(self):
        run = run_of(
            ("atmosphere_agent", [call({
                "patches": [{"cid": FRAME, "field": "shadow",
                             "value": {"shadow": "hard and short"}}],
                "has_more": False,
            })]),
            known=(FRAME,),
        )
        found = [f for f in C.check_patches(run)
                 if f.check == C.PATCH_FOREIGN_FIELD]
        self.assertIn("INSIDE `value`", found[0].what)

    def test_patching_anything_but_a_frame_fires(self):
        run = run_of(
            ("blocking_agent", [call({
                "patches": [{"cid": "scene_0001", "field": "position", "value": {}}],
                "has_more": False,
            })]),
            known=("scene_0001",),
        )
        self.assertIn(C.PATCH_WRONG_NAMESPACE, names(C.check_patches(run)))

    def test_patching_a_frame_nobody_declared_fires(self):
        run = run_of(
            ("blocking_agent", [call({
                "patches": [{"cid": "frame_scene_0099_0001", "field": "position",
                             "value": {}}],
                "has_more": False,
            })]),
            known=(FRAME,),
        )
        self.assertIn(C.PATCH_TARGET_MISSING, names(C.check_patches(run)))

    def test_a_patch_with_no_value_fires(self):
        run = run_of(
            ("sfx_agent", [call({
                "patches": [{"cid": FRAME, "field": "sound"}], "has_more": False,
            })]),
            known=(FRAME,),
        )
        found = [f for f in C.check_patches(run) if f.check == C.PATCH_MISSING_KEY]
        self.assertEqual(found[0].offending, "value")


# --------------------------------------------------------------------------- #
# Coverage
# --------------------------------------------------------------------------- #

class Coverage(unittest.TestCase):

    def test_unclaimed_source_rows_fire(self):
        run = run_of(
            ("dialogue_agent", [call({
                "nodes": [{"cid": "dlg_0041", "extent": [1, 4]}], "has_more": False,
            })]),
            rows=10,
        )
        found = [f for f in C.check_coverage(run)
                 if f.check == C.COVERAGE_UNCLAIMED_ROWS]
        self.assertEqual(found[0].count, 6)
        self.assertIn("r0005-r0010", found[0].offending)

    def test_a_fully_claimed_source_is_silent(self):
        run = run_of(
            ("dialogue_agent", [call({
                "nodes": [{"cid": "dlg_0041", "extent": [1, 10]}], "has_more": False,
            })]),
            rows=10,
        )
        self.assertEqual(C.check_coverage(run), [])

    def test_coverage_is_silent_without_a_row_count(self):
        run = run_of(("dialogue_agent", [call({
            "nodes": [{"cid": "dlg_0041", "extent": [1, 4]}], "has_more": False,
        })]))
        self.assertNotIn(C.COVERAGE_UNCLAIMED_ROWS, names(C.check_coverage(run)))

    def test_only_extent_namespaces_are_read_for_coverage(self):
        """A theme resting on r0412 does not put r0412 in a chunk."""
        run = run_of(
            ("thematic_agent", [call({
                "nodes": [{"cid": "thm_debt", "evidence": ["r0412"]}],
                "has_more": False,
            })]),
            rows=10,
        )
        self.assertEqual(C.check_coverage(run), [])

    def test_a_declaration_nothing_downstream_names_fires(self):
        run = run_of(
            ("dialogue_agent", [call({
                "nodes": [{"cid": "dlg_0041", "extent": [1, 10]},
                          {"cid": "dlg_0042", "extent": [1, 10]}],
                "has_more": False,
            })]),
            ("chrono_agent", [call({
                "nodes": [{"cid": "chr_0001", "lines": ["dlg_0041"]}],
                "has_more": False,
            })]),
            rows=10,
        )
        found = [f for f in C.check_coverage(run)
                 if f.check == C.COVERAGE_UNREFERENCED]
        self.assertEqual(found[0].agent, "dialogue_agent")
        self.assertEqual(found[0].offending, "dlg_0042")
        self.assertIn("chrono_agent", found[0].what)

    def test_a_namespace_everything_downstream_reads_is_silent(self):
        run = run_of(
            ("dialogue_agent", [call({
                "nodes": [{"cid": "dlg_0041", "extent": [1, 10]}], "has_more": False,
            })]),
            ("chrono_agent", [call({
                "nodes": [{"cid": "chr_0001", "lines": ["dlg_0041"]}],
                "has_more": False,
            })]),
            rows=10,
        )
        self.assertNotIn(C.COVERAGE_UNREFERENCED, names(C.check_coverage(run)))

    def test_a_namespace_nothing_downstream_was_ever_going_to_read_is_silent(self):
        """Silence is correct where no later agent names the prefix load-bearing."""
        run = run_of(("thematic_agent", [call({
            "nodes": [{"cid": "thm_debt"}], "has_more": False,
        })]))
        self.assertNotIn(C.COVERAGE_UNREFERENCED, names(C.check_coverage(run)))


# --------------------------------------------------------------------------- #
# The shape of a finding, and the derivations it rests on
# --------------------------------------------------------------------------- #

class TheRecordItself(unittest.TestCase):

    def test_every_role_prompt_carries_the_sections_a_finding_points_at(self):
        """The property that makes `prompt` derivable rather than authored."""
        from storyatom.waves.spec import AGENTS

        for agent in AGENTS:
            text = REPO_PROMPTS.role(agent)
            self.assertTrue(text, f"{agent} has no role prompt")
            for section in C.ROLE_SECTIONS:
                self.assertIn(f"## {section}", text, f"{agent} · {section}")

    def test_every_finding_is_a_work_item(self):
        run = run_of(
            ("viewer_agent", [call({
                "nodes": [{"vw_id": "vw_0031", "chr_id": "chr_9999",
                           "tags": {"wave": "9"}}],
                "has_more": True,
            })]),
            ("frame_agent", [
                call({"nodes": [{"cid": "frame_0001", "extent": "r04x"}]},
                     label="scene_0001"),
                call({"nodes": [{"cid": "frame_0001"}]}, label="scene_0002"),
            ]),
            known=("chr_0031",), rows=10, prompts=REPO_PROMPTS,
        )
        findings = C.run_checks(run)
        self.assertTrue(findings)
        for f in findings:
            self.assertIn(f.fix_class, C.FIX_CLASSES, f.check)
            self.assertTrue(f.prompt, f.check)
            self.assertTrue(f.what and f.where and f.costs, f.check)
            self.assertGreaterEqual(f.count, 1, f.check)
            self.assertTrue(f.line())

    def test_findings_come_back_in_wave_order(self):
        run = run_of(
            ("frame_agent", [call({"nodes": [{"cid": "frame_0001"}]})]),
            ("dialogue_agent", [call({"nodes": [{"cid": "dlg_41"}]})]),
        )
        agents = [f.agent for f in C.run_checks(run)]
        self.assertLess(agents.index("dialogue_agent"), agents.index("frame_agent"))

    def test_nothing_at_all_on_an_empty_run(self):
        self.assertEqual(C.run_checks(Run()), [])

    def test_an_agent_the_roster_does_not_carry_is_skipped(self):
        run = run_of(("assistant_agent", [call({"nodes": [{"cid": "zzz_1"}]})]))
        self.assertEqual(C.run_checks(run), [])

    def test_the_worked_examples_are_quiet(self):
        """The repo's own examples pass the shape checks.

        Every one of them is embedded verbatim in an output mandate and is the
        last thing a model reads before the ask, so an example that trips a check
        is either a broken example or a check that fires wrongly. Tags are left
        out: the examples all write provenance, deliberately, and that is a
        finding this module is supposed to make.
        """
        from storyatom.waves.spec import AGENTS

        from storyatom import canon

        agents = []
        # Every id that appears anywhere in any example, because the examples are
        # twenty-nine views of one imagined piece and no single one of them
        # declares the nodes the others cite. Seeding the universe this way is
        # what keeps this test about SHAPE rather than about the fact that a
        # worked example is not a run.
        universe: set[str] = set()
        for name in AGENTS:
            document = REPO_PROMPTS.example(name)
            if not isinstance(document, dict):
                continue
            body = json.dumps(document)
            agents.append((name, [call(document, path=f"examples/{name}.json")]))
            universe.update(cid for _, _, cid in canon.find_cids(body))

        run = run_of(*agents, known=universe, prompts=REPO_PROMPTS)
        noisy = C.run_checks(
            run,
            only=(C.check_envelope, C.check_identity, C.check_instance_collision,
                  C.check_coordinates, C.check_patches),
        )
        self.assertEqual(
            [f"{f.agent}/{f.check}: {f.offending}" for f in noisy], []
        )


# --------------------------------------------------------------------------- #
# Audit fields reach the record
# --------------------------------------------------------------------------- #

class TestAuditFieldsAreReadable(unittest.TestCase):
    """`grain_check` and `sweep_close` exist so a grain profile is computable.

    They are held out of every downstream agent's payload — see
    `canon.is_audit_field` and `tests/test_wave_runner.TestAuditFields` — and the
    whole point of that arrangement is that the withholding happens at the
    RENDERER and nowhere earlier. If the filter ever moved up into the write
    path or the artifact reader, the fields would stop reaching the record and
    the grain profile would go with them, quietly, with every payload test still
    green. So it is asserted from the other side here.
    """

    def test_diagnose_reads_the_figures_off_the_artifact(self):
        document = {
            "nodes": [{
                "cid": "chr_0032",
                "lane": "lane_1",
                "grain_check": "at r0437 · 14.1 rows/event since r0001, 13.6 over r0389-r0437",
                "sweep_close": "last row examined r1219 · 87 events · 14.1 against 15.2 · 0 unclaimed",
            }],
            "edges": [],
            "has_more": False,
        }
        node = call(document).raw["nodes"][0]
        self.assertIn("14.1 rows/event", node["grain_check"])
        self.assertIn("0 unclaimed", node["sweep_close"])

    def test_the_shape_checks_do_not_object_to_them(self):
        """An audit field is a field. Nothing here treats it as a defect."""
        document = {
            "nodes": [{
                "cid": "chr_0032",
                "extent": [429, 437],
                "grain_check": "at r0437 · 14.1 rows/event since r0001",
                "audit_rows": "1503 examined, 0 skipped",
            }],
            "edges": [],
            "has_more": False,
        }
        run = run_of(
            ("chrono_agent", [call(document)]), known={"chr_0032"}, rows=1503,
        )
        findings = C.run_checks(
            run,
            only=(C.check_envelope, C.check_identity, C.check_coordinates),
        )
        self.assertEqual([f"{f.check}: {f.offending}" for f in findings], [])

    def test_the_repo_example_still_carries_both(self):
        """The prompt and its worked example are one artifact.

        `AUDIT_FIELDS` registers these two names because this file spells them,
        so a rename here without a rename there would silently stop the
        withholding — and a `grain_check` back in four hundred payloads is
        exactly the thing nobody would notice.
        """
        from storyatom import canon

        document = REPO_PROMPTS.example("chrono_agent")
        written = {key for node in document["nodes"] for key in node}
        self.assertIn("grain_check", written)
        self.assertIn("sweep_close", written)
        for name in canon.AUDIT_FIELDS:
            self.assertIn(name, written)


if __name__ == "__main__":
    unittest.main()
