"""Canonical chr_ order, temporal grounding, truncation, and historical record tolerance."""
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
from storyatom.waves.spec import AGENTS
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
        self.assertNotIn("viewer", matrix)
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
