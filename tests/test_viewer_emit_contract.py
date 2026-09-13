import copy
import json
import unittest
import tempfile
from pathlib import Path

from storyatom.agents.roles import example_document
from storyatom.agents.runner import _has_more, _viewer_emit_problems, _write_nodes
from storyatom.store.db import Store
from storyatom.waves.spec import AGENTS


class ViewerEmitContractTests(unittest.TestCase):
    def setUp(self):
        from storyatom.agents.viewer_delta import decode
        self.nodes = decode(json.loads(example_document("viewer_agent")), ["chr_0031", "chr_0032"])
        self.events = {"chr_0031", "chr_0032"}

    def test_prompt_example_satisfies_runtime_contract(self):
        self.assertEqual(_viewer_emit_problems(self.nodes, self.events), [])

    def test_assigned_interval_is_the_coverage_set(self):
        self.assertEqual(
            _viewer_emit_problems(self.nodes[:1], {"chr_0031"}),
            [],
        )
        self.assertTrue(_viewer_emit_problems(self.nodes, {"chr_0031"}))
        self.assertTrue(_viewer_emit_problems(self.nodes[:1], self.events))

    def test_empty_output_is_not_complete(self):
        self.assertTrue(_viewer_emit_problems([], self.events))

    def test_duplicate_event_is_refused(self):
        self.assertTrue(_viewer_emit_problems(self.nodes + self.nodes[:1], self.events))

    def test_wrong_identity_is_refused(self):
        self.nodes[0]["cid"] = "vw_9999"
        self.assertTrue(_viewer_emit_problems(self.nodes, self.events))

    def test_unknown_event_is_refused(self):
        self.nodes[0]["chr_id"] = "chr_9999"
        self.assertTrue(_viewer_emit_problems(self.nodes, self.events))

    def test_required_fields_and_enums_are_enforced(self):
        for key, invalid in [("holds", None), ("withheld", "text"),
                             ("asymmetry", [None]), ("disclosed", [{}]),
                             ("tension", None), ("delivery", []),
                             ("delivery", "invented")]:
            with self.subTest(key=key, value=invalid):
                nodes = copy.deepcopy(self.nodes)
                nodes[0][key] = invalid
                self.assertTrue(_viewer_emit_problems(nodes, self.events))

    def test_mixed_trace_modes_are_refused(self):
        self.nodes[0]["retrace_of"] = "vw_0031"
        self.assertTrue(_viewer_emit_problems(self.nodes, self.events))

    def test_retrace_mode_requires_new_ids_and_retrace_of(self):
        retrace = copy.deepcopy(self.nodes)
        retrace[0]["cid"] = "vw_0148"
        retrace[0]["retrace_of"] = "vw_0031"
        retrace[1]["cid"] = "vw_0149"
        retrace[1]["retrace_of"] = "vw_0032"
        self.assertEqual(
            _viewer_emit_problems(retrace, self.events, retrace=True),
            [],
        )
        reused = copy.deepcopy(self.nodes)
        reused[0]["retrace_of"] = "vw_0031"
        reused[1]["retrace_of"] = "vw_0032"
        self.assertTrue(_viewer_emit_problems(reused, self.events, retrace=True))
        missing_link = copy.deepcopy(retrace)
        del missing_link[0]["retrace_of"]
        self.assertTrue(_viewer_emit_problems(missing_link, self.events, retrace=True))

    def test_missing_has_more_is_not_an_unfinished_viewer_call(self):
        problems = []
        self.assertFalse(_has_more(AGENTS["viewer_agent"], {"nodes": self.nodes}, problems))
        self.assertEqual(problems, [])

    def test_has_more_true_still_fails_the_viewer_call(self):
        problems = []
        self.assertTrue(
            _has_more(AGENTS["viewer_agent"], {"nodes": self.nodes, "has_more": True}, problems)
        )
        self.assertTrue(problems)

    def test_writer_refuses_incomplete_trace_without_partial_writes(self):
        with tempfile.TemporaryDirectory() as directory:
            with Store.open(Path(directory), "viewer-test") as store:
                for event in self.events:
                    store.write_node(cid=event, type="chr", wave="3", authored_by="chrono_agent",
                                     run="test", fields={"cid": event})
                problems = []
                written, _ = _write_nodes(
                    AGENTS["viewer_agent"], {"nodes": self.nodes[:1]}, store=store,
                    run="test", scope=None, freedom=None, problems=problems, advisories=[])
                self.assertEqual(written, [])
                self.assertTrue(problems)
                self.assertEqual(store.nodes(prefix="vw_"), [])
                problems.clear()
                written, _ = _write_nodes(
                    AGENTS["viewer_agent"], {"nodes": self.nodes}, store=store,
                    run="test", scope=None, freedom=None, problems=problems, advisories=[])
                self.assertEqual(set(written), {"vw_0031", "vw_0032"})
                self.assertEqual(problems, [])
