"""Deterministic Viewer intervals: exact coverage without has_more."""
from __future__ import annotations

import json
import re
import unittest

from storyatom.waves.spec import AGENTS, viewer_assigned_cids, viewer_chunk_targets
from tests.test_wave_runner import RunnerTestCase


def _viewer_entry(chr_id: str, holds: list[str] | None = None) -> dict:
    return {
        "cid": "vw_" + chr_id.removeprefix("chr_"),
        "chr_id": chr_id,
        "holds": holds or [f"knows {chr_id}"],
        "disclosed": [],
        "withheld": [],
        "asymmetry": [],
        "tension": "waiting",
        "delivery": "restatement",
    }


def _assigned_from_prompt(user: str) -> list[str]:
    ids = re.findall(r"^  - (chr_\d+)$", user, flags=re.M)
    return ids


def _prior_holds_from_prompt(user: str) -> list[str]:
    block = re.search(r"prior_holds:\n((?:  - .+\n)*)", user)
    if not block:
        return []
    return re.findall(r"^  - (.+)$", block.group(1), flags=re.M)


class ViewerChunkMathTests(unittest.TestCase):
    def test_intervals_cover_the_vector_without_overlap(self) -> None:
        events = [f"chr_{n:04d}" for n in range(1, 6)]
        labels = viewer_chunk_targets(events, size=2)
        self.assertEqual(labels, ["chr_0001__chr_0002", "chr_0003__chr_0004", "chr_0005__chr_0005"])
        covered: list[str] = []
        for label in labels:
            batch = viewer_assigned_cids(events, label)
            self.assertTrue(batch)
            self.assertEqual(set(batch) & set(covered), set())
            covered.extend(batch)
        self.assertEqual(covered, events)


class ViewerChunkRunnerTests(RunnerTestCase):
    def seed_events(self, count: int) -> list[str]:
        ids = [f"chr_{index:04d}" for index in range(1, count + 1)]
        for cid in ids:
            self.store.write_node(
                cid=cid, type="chr", wave="3", authored_by="chrono_agent",
                run="run1", scope="full-feature", fields={"cid": cid},
            )
        return ids

    def test_three_events_split_into_two_sequential_calls(self) -> None:
        from storyatom.waves import spec as spec_mod

        self.seed_events(3)
        spec_mod.VIEWER_EVENTS_PER_CHUNK = 2
        self.addCleanup(lambda: setattr(spec_mod, "VIEWER_EVENTS_PER_CHUNK", 24))

        def responder(_n, user):
            ids = _assigned_from_prompt(user)
            inherited = _prior_holds_from_prompt(user)
            nodes = []
            for cid in ids:
                holds = list(inherited) + [f"knows {cid}"]
                inherited = list(holds)
                nodes.append(_viewer_entry(cid, holds=holds))
            return json.dumps({"nodes": nodes, "edges": []})

        report = self.run_async(self.runner(responder).run_agent(AGENTS["viewer_agent"]))
        self.assertEqual(self.client.attempts, 2)
        self.assertEqual(
            [node.cid for node in self.store.nodes(prefix="vw_")],
            ["vw_0001", "vw_0002", "vw_0003"],
        )
        self.assertEqual(report.problems, [])
        first, second = (user for _system, user in self.client.prompts)
        self.assertIn("assigned_start: chr_0001", first)
        self.assertIn("assigned_end: chr_0002", first)
        self.assertIn("prior_event: (none; first interval)", first)
        self.assertIn("assigned_start: chr_0003", second)
        self.assertIn("prior_event: chr_0002", second)
        self.assertIn("knows chr_0002", second)

    def test_failed_interval_does_not_purchase_the_next_one(self) -> None:
        from storyatom.waves import spec as spec_mod

        self.seed_events(3)
        spec_mod.VIEWER_EVENTS_PER_CHUNK = 2
        self.addCleanup(lambda: setattr(spec_mod, "VIEWER_EVENTS_PER_CHUNK", 24))

        def responder(_n, user):
            return json.dumps({"nodes": [], "edges": []})

        report = self.run_async(self.runner(responder).run_agent(AGENTS["viewer_agent"]))
        self.assertEqual(self.client.attempts, 1)
        self.assertEqual(self.store.nodes(prefix="vw_"), [])
        joined = " ".join(report.problems)
        self.assertIn("later assigned intervals were not purchased", joined)
        self.assertIn("union omits assigned events", joined)
