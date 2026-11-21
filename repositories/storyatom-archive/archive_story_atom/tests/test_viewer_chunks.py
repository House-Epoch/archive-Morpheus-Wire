"""Deterministic Viewer intervals: exact coverage without has_more."""
from __future__ import annotations

import json
import re
import unittest

from storyatom.waves.spec import AGENTS, viewer_assigned_cids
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
    block = user.split("## COMPLETE VIEWER EVENT SET")[-1]
    return list(dict.fromkeys(re.findall(r"\bchr_\d+\b", block)))


def _prior_holds_from_prompt(user: str) -> list[str]:
    block = re.search(r"prior_holds:\n((?:  - .+\n)*)", user)
    if not block:
        return []
    return re.findall(r"^  - (.+)$", block.group(1), flags=re.M)


class ViewerWholeGraphTests(unittest.TestCase):
    def test_global_subject_owns_every_event(self):
        events = [f"chr_{n:04d}" for n in range(1, 101)]
        self.assertEqual(viewer_assigned_cids(events, None), events)


class ViewerChunkRunnerTests(RunnerTestCase):
    def seed_events(self, count: int) -> list[str]:
        ids = [f"chr_{index:04d}" for index in range(1, count + 1)]
        for cid in ids:
            self.store.write_node(
                cid=cid, type="chr", wave="3", authored_by="chrono_agent",
                run="run1", scope="full-feature", fields={"cid": cid},
            )
        return ids

    def test_all_events_are_authored_in_one_call(self) -> None:
        self.seed_events(3)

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
        self.assertEqual(self.client.attempts, 1)
        self.assertEqual(
            [node.cid for node in self.store.nodes(prefix="vw_")],
            ["vw_0001", "vw_0002", "vw_0003"],
        )
        self.assertEqual(report.problems, [])
        user = self.client.prompts[0][1]
        self.assertIn("COMPLETE VIEWER EVENT SET", user)
        self.assertIn("chr_0001", user)
        self.assertIn("chr_0003", user)

    def test_failed_interval_does_not_purchase_the_next_one(self) -> None:
        self.seed_events(3)

        def responder(_n, user):
            return json.dumps({"nodes": [], "edges": []})

        report = self.run_async(self.runner(responder).run_agent(AGENTS["viewer_agent"]))
        self.assertEqual(self.client.attempts, 1)
        self.assertEqual(self.store.nodes(prefix="vw_"), [])
        joined = " ".join(report.problems)
        self.assertIn("union omits assigned events", joined)
