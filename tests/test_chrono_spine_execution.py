"""Canonical chr_ order, temporal grounding, truncation, and Viewer recovery."""
from __future__ import annotations

import dataclasses
import json
import unittest

from storyatom.context.assembly import Payload
from storyatom.graph.chrono import (
    AmbiguousChronoOrder,
    compress_chr_ids,
    coverage_matrix,
    ordered_chrono_events,
    temporal_grounding_problems,
)
from storyatom.waves.receipt import work_receipt_hash
from storyatom.waves.runner import WaveRunner
from storyatom.waves.spec import AGENTS, viewer_split_targets
from tests.test_viewer_chunks import (
    _assigned_from_prompt,
    _prior_holds_from_prompt,
    _viewer_entry,
)
from tests.test_wave_runner import FakeClient, FakePool, RunnerTestCase, answer


class ChronoOrderTests(RunnerTestCase):
    def test_walks_cid_ordinal_not_insertion_order(self) -> None:
        self.store.write_node(
            cid="chr_0002", type="chr", wave="3", authored_by="chrono_agent",
            run="run1", scope="full-feature", fields={"cid": "chr_0002"},
        )
        self.store.write_node(
            cid="chr_0001", type="chr", wave="3", authored_by="chrono_agent",
            run="run1", scope="full-feature", fields={"cid": "chr_0001"},
        )
        ordered = ordered_chrono_events(self.store, scope="full-feature")
        self.assertEqual([node.cid for node in ordered], ["chr_0001", "chr_0002"])

    def test_matching_story_seq_is_redundant_validation(self) -> None:
        self.store.write_node(
            cid="chr_0002", type="chr", wave="3", authored_by="chrono_agent",
            run="run1", scope="full-feature",
            fields={"cid": "chr_0002", "story_seq": 2},
        )
        self.store.write_node(
            cid="chr_0001", type="chr", wave="3", authored_by="chrono_agent",
            run="run1", scope="full-feature",
            fields={"cid": "chr_0001", "story_seq": 1},
        )
        ordered = ordered_chrono_events(self.store, scope="full-feature")
        self.assertEqual([node.cid for node in ordered], ["chr_0001", "chr_0002"])

    def test_story_seq_disagreeing_with_cid_fails_closed(self) -> None:
        self.store.write_node(
            cid="chr_0002", type="chr", wave="3", authored_by="chrono_agent",
            run="run1", scope="full-feature",
            fields={"cid": "chr_0002", "story_seq": 1},
        )
        with self.assertRaises(AmbiguousChronoOrder):
            ordered_chrono_events(self.store, scope="full-feature")

    def test_compress_and_coverage_and_grounding(self) -> None:
        for index in range(1, 4):
            cid = f"chr_{index:04d}"
            self.store.write_node(
                cid=cid, type="chr", wave="3", authored_by="chrono_agent",
                run="run1", scope="full-feature", fields={"cid": cid},
            )
        self.store.write_node(
            cid="vw_0001", type="vw", wave="3.5", authored_by="viewer_agent",
            run="run1", scope="full-feature",
            fields={"cid": "vw_0001", "chr_id": "chr_0001"},
        )
        self.store.write_node(
            cid="mov_chr_0002_0001", type="mov", wave="3.5",
            authored_by="movement_action_agent", run="run1", scope="full-feature",
            fields={"cid": "mov_chr_0002_0001", "chr_events": ["chr_0002"]},
        )
        self.store.write_node(
            cid="state_ren_wet", type="state", wave="3.5", authored_by="states_agent",
            run="run1", scope="full-feature",
            fields={"cid": "state_ren_wet", "applies": []},
        )
        matrix = coverage_matrix(self.store, scope="full-feature")
        self.assertEqual(matrix["chrono"], {"chr_0001", "chr_0002", "chr_0003"})
        self.assertEqual(matrix["viewer"], {"chr_0001"})
        self.assertEqual(matrix["motion"], {"chr_0002"})
        ordered = [node.cid for node in ordered_chrono_events(self.store, scope="full-feature")]
        self.assertEqual(
            compress_chr_ids(["chr_0001", "chr_0002", "chr_0003"], ordered=ordered),
            [("chr_0001", "chr_0003")],
        )
        faults = temporal_grounding_problems(self.store, scope="full-feature")
        self.assertTrue(any(item.cid == "state_ren_wet" for item in faults))


class TruncationCommitTests(RunnerTestCase):
    def test_truncated_parseable_json_writes_nothing(self) -> None:
        class Truncating(FakeClient):
            async def chat_json(self, system, user, **kwargs):
                result = await super().chat_json(system, user, **kwargs)
                return dataclasses.replace(result, finish_reason="length")

        self.client = Truncating(lambda n, user: answer([{"cid": f"chr_{n:04d}"}]))
        self.pool = FakePool(self.client)
        runner = WaveRunner(
            store=self.store, grid=self.grid, policy=self.policy,
            client_pool=self.pool, prompts=self.prompts,
        )
        report = self.run_async(runner.run_agent(AGENTS["chrono_agent"]))
        self.assertEqual(self.store.nodes(prefix="chr_"), [])
        self.assertEqual(report.cid_writes, [])
        joined = " ".join(report.problems)
        self.assertIn("DELIVERY_INCOMPLETE", joined)


class ViewerAdaptiveSplitTests(RunnerTestCase):
    def seed_events(self, count: int) -> list[str]:
        ids = [f"chr_{index:04d}" for index in range(1, count + 1)]
        for cid in ids:
            self.store.write_node(
                cid=cid, type="chr", wave="3", authored_by="chrono_agent",
                run="run1", scope="full-feature", fields={"cid": cid},
            )
        return ids
    def test_truncated_interval_splits_and_commits_children(self) -> None:
        from storyatom.waves import spec as spec_mod

        self.seed_events(2)
        spec_mod.VIEWER_EVENTS_PER_CHUNK = 24
        self.addCleanup(lambda: setattr(spec_mod, "VIEWER_EVENTS_PER_CHUNK", 24))

        class TruncateLarge(FakeClient):
            async def chat_json(self, system, user, **kwargs):
                assigned = _assigned_from_prompt(user)
                result = await super().chat_json(system, user, **kwargs)
                if len(assigned) > 1:
                    return dataclasses.replace(result, finish_reason="length")
                return result

        def responder_inherit(_n, user):
            ids = _assigned_from_prompt(user)
            nodes = []
            inherited: list[str] = ["knows chr_0001"] if ids and ids[0] != "chr_0001" else []
            for cid in ids:
                holds = list(inherited) + [f"knows {cid}"]
                inherited = list(holds)
                nodes.append(_viewer_entry(cid, holds=holds))
            return json.dumps({"nodes": nodes, "edges": []})

        self.client = TruncateLarge(responder_inherit)
        self.pool = FakePool(self.client)
        runner = WaveRunner(
            store=self.store, grid=self.grid, policy=self.policy,
            client_pool=self.pool, prompts=self.prompts,
        )
        report = self.run_async(runner.run_agent(AGENTS["viewer_agent"]))
        self.assertGreaterEqual(self.client.attempts, 3)
        self.assertEqual(
            [node.cid for node in self.store.nodes(prefix="vw_")],
            ["vw_0001", "vw_0002"],
        )
        self.assertTrue(any(call.superseded and call.truncated for call in report.calls))
        self.assertEqual(self.store.unfinished_authoring_calls(), [])

    def test_split_math_halves_an_interval(self) -> None:
        events = ["chr_0001", "chr_0002", "chr_0003", "chr_0004"]
        self.assertEqual(
            viewer_split_targets(events, "chr_0001__chr_0004"),
            ["chr_0001__chr_0002", "chr_0003__chr_0004"],
        )


class ViewerPriorHoldsTests(unittest.TestCase):
    def test_missing_inheritance_is_refused(self) -> None:
        from storyatom.agents.runner import _viewer_emit_problems

        nodes = [
            {
                "cid": "vw_0002",
                "chr_id": "chr_0002",
                "holds": ["new fact"],
                "disclosed": [{"what": "door", "how": "shown"}],
                "withheld": [],
                "asymmetry": [],
                "tension": "waiting",
                "delivery": "restatement",
            }
        ]
        problems = _viewer_emit_problems(
            nodes, {"chr_0002"}, prior_holds=["knows chr_0001"], first_event="chr_0002"
        )
        self.assertTrue(any("prior_holds" in item for item in problems))


def _inherit_viewer(_n, user):
    ids = _assigned_from_prompt(user)
    inherited = _prior_holds_from_prompt(user)
    nodes = []
    for cid in ids:
        holds = list(inherited) + [f"knows {cid}"]
        inherited = list(holds)
        nodes.append(_viewer_entry(cid, holds=holds))
    return json.dumps({"nodes": nodes, "edges": []})


def _receipt_payload(user: str, *, prefix: str = "prefix") -> Payload:
    return Payload(
        system="system",
        user=user,
        segments=[],
        prefix_hash=prefix,
        images=[],
    )


class ViewerReceiptReuseTests(RunnerTestCase):
    def seed_events(self, count: int) -> list[str]:
        ids = [f"chr_{index:04d}" for index in range(1, count + 1)]
        for cid in ids:
            self.store.write_node(
                cid=cid, type="chr", wave="3", authored_by="chrono_agent",
                run="run1", scope="full-feature", fields={"cid": cid},
            )
        return ids

    def test_user_turn_is_inside_the_receipt(self) -> None:
        spec = AGENTS["viewer_agent"]
        same_prefix = work_receipt_hash(
            spec=spec,
            payload=_receipt_payload("prior_holds: old"),
            scope="full-feature",
            target="chr_0002__chr_0002",
        )
        changed_handoff = work_receipt_hash(
            spec=spec,
            payload=_receipt_payload("prior_holds: new"),
            scope="full-feature",
            target="chr_0002__chr_0002",
        )
        self.assertNotEqual(same_prefix, changed_handoff)
        self.assertEqual(
            same_prefix,
            work_receipt_hash(
                spec=spec,
                payload=_receipt_payload("prior_holds: old"),
                scope="full-feature",
                target="chr_0002__chr_0002",
            ),
        )

    def test_identical_input_performs_zero_provider_calls(self) -> None:
        from storyatom.waves import spec as spec_mod

        self.seed_events(2)
        spec_mod.VIEWER_EVENTS_PER_CHUNK = 1
        self.addCleanup(lambda: setattr(spec_mod, "VIEWER_EVENTS_PER_CHUNK", 24))

        first = self.runner(_inherit_viewer)
        first_report = self.run_async(first.run_agent(AGENTS["viewer_agent"]))
        self.assertEqual(self.client.attempts, 2)
        self.assertEqual(first_report.problems, [])

        second = WaveRunner(
            store=self.store, grid=self.grid, policy=self.policy,
            client_pool=self.pool, prompts=self.prompts,
        )
        report = self.run_async(second.run_agent(AGENTS["viewer_agent"]))
        self.assertEqual(self.client.attempts, 2)
        self.assertTrue(any("receipt_reuse" in note for note in report.notes))

    def test_changed_prior_holds_invalidates_later_reuse(self) -> None:
        from storyatom.waves import spec as spec_mod

        self.seed_events(2)
        spec_mod.VIEWER_EVENTS_PER_CHUNK = 1
        self.addCleanup(lambda: setattr(spec_mod, "VIEWER_EVENTS_PER_CHUNK", 24))

        first = self.runner(_inherit_viewer)
        self.run_async(first.run_agent(AGENTS["viewer_agent"]))
        self.assertEqual(self.client.attempts, 2)

        node = self.store.node("vw_0001", scope="full-feature")
        fields = dict(node.fields)
        fields["holds"] = list(fields.get("holds") or []) + ["mutated fact"]
        self.store.write_node(
            cid=node.cid, type=node.type, wave=node.wave,
            authored_by="viewer_agent", run="run1", scope="full-feature",
            fields=fields,
        )

        second = WaveRunner(
            store=self.store, grid=self.grid, policy=self.policy,
            client_pool=self.pool, prompts=self.prompts,
        )
        report = self.run_async(second.run_agent(AGENTS["viewer_agent"]))
        self.assertEqual(self.client.attempts, 3)
        self.assertTrue(any("chr_0001__chr_0001" in note and "receipt_reuse" in note for note in report.notes))
        self.assertFalse(any("chr_0002__chr_0002" in note and "receipt_reuse" in note for note in report.notes))
