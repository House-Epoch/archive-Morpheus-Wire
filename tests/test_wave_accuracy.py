"""Every pipeline wave is scored for protocol accuracy, and drift is caught.

The unit tests prove the modules work. Diagnose records how a finished run
deviated from its contracts. This file is the third claim: each wave has a
scorecard, a clean contract output scores 1.0, and the failures that have
already happened in live runs — a wrong namespace, a dangling pointer, an
index that coarsens as it walks the source — move the number and trip
`compare_scores`.

Content is out of scope. A poorly drawn character and a well drawn one
produce the same score if they both parse, mint into the right space, and
point at ids that exist. That is the same rule diagnose.checks already
enforces; this file makes it per-wave and comparable.
"""

from __future__ import annotations

import asyncio
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from storyatom import canon
from storyatom.diagnose.checks import AgentRun, Call, Prompts, Run, default_prompts
from storyatom.eval.wave import (
    CONTRACT_CHECKS,
    compare_scores,
    grain_of,
    load_scores,
    save_scores,
    score_run,
    score_sandbox,
    score_wave,
)
from storyatom.intake.normalize import normalize
from storyatom.llm.client import LlmResult, RetryPolicy
from storyatom.policy import resolve_policy
from storyatom.sandbox import paths as P
from storyatom.store.db import Store
from storyatom.waves.runner import WaveRunner
from storyatom.waves.spec import AGENTS, WAVE_ORDER, agents_at

REPO_PROMPTS = default_prompts()
SAMPLE = Path(__file__).resolve().parents[1] / "samples" / "short_story.txt"


# --------------------------------------------------------------------------- #
# Building a run
# --------------------------------------------------------------------------- #

def call(document: dict | list | None, *, label: str = "", path: str = "") -> Call:
    return Call(
        path=path or f"wave/{label or 'one'}.output.json",
        label=label,
        raw=document,
        text="" if document is None else json.dumps(document),
    )


def run_of(*pairs, known=(), rows: int = 0, prompts: Prompts | None = None) -> Run:
    return Run(
        agents=tuple(AgentRun(agent=name, calls=tuple(calls)) for name, calls in pairs),
        known=frozenset(known),
        total_rows=rows,
        prompts=prompts,
    )


def envelope(*nodes: dict) -> dict:
    return {"nodes": list(nodes)}


def examples_run() -> Run:
    """Every worked example, with every cited id seeded as known.

    The examples are twenty-nine views of one imagined piece. Seeding the
    universe keeps this about SHAPE rather than about an example not being
    a finished run — the same move `test_the_worked_examples_are_quiet`
    already makes.
    """
    agents = []
    universe: set[str] = set()
    for name in AGENTS:
        document = REPO_PROMPTS.example(name)
        if not isinstance(document, dict):
            continue
        agents.append((name, [call(document, path=f"examples/{name}.json")]))
        universe.update(cid for _, _, cid in canon.find_cids(json.dumps(document)))
    return run_of(*agents, known=universe, prompts=REPO_PROMPTS)


# --------------------------------------------------------------------------- #
# Every wave is on the scorecard
# --------------------------------------------------------------------------- #

class EveryWaveIsScored(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.scores = score_run(examples_run(), checks=CONTRACT_CHECKS)

    def test_every_pipeline_wave_has_a_scorecard(self) -> None:
        self.assertEqual(tuple(self.scores), WAVE_ORDER)
        for wave in WAVE_ORDER:
            score = self.scores[wave]
            self.assertEqual(score.wave, wave)
            self.assertEqual(
                score.agents, tuple(spec.name for spec in agents_at(wave))
            )

    def test_a_wave_with_a_worked_example_is_not_skipped(self) -> None:
        scored = [wave for wave, score in self.scores.items() if score.calls]
        self.assertTrue(scored, "no wave had a worked example to score")
        for wave in scored:
            with self.subTest(wave=wave):
                self.assertGreater(self.scores[wave].parsed, 0)

    def test_worked_examples_score_full_contract_accuracy(self) -> None:
        """The same silence `test_the_worked_examples_are_quiet` requires.

        A wave whose example trips a contract check is either a broken
        example or a scorer that fires wrongly. Either one stops a prompt
        edit from being measurable.
        """
        for wave, score in self.scores.items():
            if score.calls == 0:
                continue
            with self.subTest(wave=wave):
                self.assertEqual(score.unparsed, 0, score.finding_keys)
                self.assertEqual(score.first_causes, 0, score.finding_keys)
                self.assertEqual(score.accuracy, 1.0, score.finding_keys)


# --------------------------------------------------------------------------- #
# Drift that has already happened in live runs
# --------------------------------------------------------------------------- #

class DriftIsCaught(unittest.TestCase):
    def test_a_wrong_namespace_drops_accuracy(self) -> None:
        clean = run_of(("cast_agent", [call(envelope(
            {"cid": "cast_lila", "name": "Lila", "evidence": "(r0003-r0004)"}
        ))]))
        drifted = run_of(("cast_agent", [call(envelope(
            {"cid": "loc_lila", "name": "Lila", "evidence": "(r0003-r0004)"}
        ))]))
        before = score_wave(clean, "2")
        after = score_wave(drifted, "2")
        self.assertEqual(before.accuracy, 1.0)
        self.assertLess(after.accuracy, 1.0)
        self.assertTrue(any(name.startswith("identity") for name in after.by_check))
        delta = compare_scores(before, after)
        self.assertTrue(delta.drifted)
        self.assertTrue(delta.new_keys)

    def test_a_dangling_pointer_is_scored(self) -> None:
        run = run_of(
            ("chrono_agent", [call(envelope({
                "cid": "chr_0001",
                "lane": "lane_0001",
                "extent": "(r0003-r0005)",
                "edges": [{"to": "cast_nobody", "type": "cites"}],
            }))]),
            known=("lane_0001",),
            rows=20,
        )
        score = score_wave(run, "3", checks=None)
        self.assertGreater(score.findings, 0)
        self.assertTrue(any(name.startswith("pointer") for name in score.by_check))
        self.assertLess(score.accuracy, 1.0)

    def test_an_index_that_coarsens_is_grain_drift(self) -> None:
        """The InterKnotted slope, planted: 2 rows/event → ~20.

        `grain_check` used to be prose the agent wrote about its own
        arithmetic. This is the arithmetic, computed from extents.
        """
        tight = run_of(("chrono_agent", [call(envelope(
            {"cid": "chr_0001", "extent": "(r0001-r0008)"},
            {"cid": "chr_0002", "extent": "(r0009-r0016)"},
            {"cid": "chr_0003", "extent": "(r0017-r0024)"},
        ))]))
        coarse = run_of(("chrono_agent", [call(envelope(
            {"cid": "chr_0001", "extent": "(r0001-r0002)"},
            {"cid": "chr_0002", "extent": "(r0003-r0008)"},
            {"cid": "chr_0003", "extent": "(r0009-r0040)"},
        ))]))
        before = score_wave(tight, "3")
        after = score_wave(coarse, "3")
        self.assertIsNotNone(before.grain)
        self.assertIsNotNone(after.grain)
        assert before.grain is not None and after.grain is not None
        self.assertAlmostEqual(before.grain.slope, 0.0, places=2)
        self.assertGreater(after.grain.slope, 1.0)
        delta = compare_scores(before, after)
        self.assertTrue(delta.drifted)
        self.assertTrue(any("grain slope" in reason for reason in delta.reasons))

    def test_the_same_score_twice_is_not_drift(self) -> None:
        run = run_of(("cast_agent", [call(envelope(
            {"cid": "cast_lila", "name": "Lila", "evidence": "(r0003-r0004)"}
        ))]))
        score = score_wave(run, "2")
        delta = compare_scores(score, score)
        self.assertFalse(delta.drifted)
        self.assertEqual(delta.new_keys, ())
        self.assertEqual(delta.accuracy_delta, 0.0)

    def test_a_prompt_hash_change_is_visible_and_is_not_itself_drift(self) -> None:
        run = run_of(("cast_agent", [call(envelope(
            {"cid": "cast_lila", "name": "Lila"}
        ))]))
        before = score_wave(run, "2", prompt_hash="aaaa")
        after = score_wave(run, "2", prompt_hash="bbbb")
        delta = compare_scores(before, after)
        self.assertFalse(delta.like_for_like)
        self.assertFalse(delta.drifted)
        self.assertTrue(any("not like for like" in reason for reason in delta.reasons))


class GrainProfileTests(unittest.TestCase):
    def test_extents_are_read_in_source_order(self) -> None:
        agent = AgentRun(
            agent="chrono_agent",
            calls=(call(envelope(
                {"cid": "chr_0002", "extent": "(r0010-r0012)"},
                {"cid": "chr_0001", "extent": "(r0001-r0003)"},
            )),),
        )
        profile = grain_of(agent, "chr_")
        assert profile is not None
        self.assertEqual(profile.nodes, 2)
        self.assertEqual(profile.rows_covered, 6)
        self.assertEqual(profile.rows_per_event[0], 3.0)


# --------------------------------------------------------------------------- #
# The runner writes a scorecard after the wave
# --------------------------------------------------------------------------- #

class StubPrompts:
    MARKER = "AGENT:"

    def role_prompt(self, agent: str, policy, *, source_rows: int = 0) -> str:
        return f"# {self.MARKER}{agent}\nYou are {agent}."

    def output_mandate(self, agent: str) -> str:
        return f"# OUTPUT\n{agent} returns one JSON object."


class ScriptedClient:
    def __init__(self) -> None:
        self.calls: list[str] = []

    async def chat_json(self, system, user, *, temperature=0.65, max_tokens=8192, images=None):
        await asyncio.sleep(0)
        agent = "unknown"
        for name in AGENTS:
            if f"# {StubPrompts.MARKER}{name}\n" in user:
                agent = name
                break
        spec = AGENTS.get(agent)
        prefix = spec.namespaces[0] if spec and spec.namespaces else "unk_"
        cid = f"{prefix}eval_{len(self.calls)}"
        self.calls.append(agent)
        return LlmResult(
            content=json.dumps({
                "nodes": [{"cid": cid, "name": agent.replace("_", " "), "evidence": "(r0003-r0003)"}],
            }),
            model="fake-model",
            finish_reason="stop",
            input_tokens=10,
            output_tokens=10,
            provider="fake",
            usage_raw={},
        )


class ScriptedPool:
    def __init__(self, client: ScriptedClient) -> None:
        self.client = client
        self.config = SimpleNamespace(max_concurrency=4, gate_waves=())
        self.retry = RetryPolicy(attempts=1, base_delay=0.0, max_delay=0.0)

    def for_agent(self, spec):
        return self.for_model(spec.model)

    def for_model(self, model: str) -> ScriptedClient:
        return self.client


class RunnerWritesAScorecard(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="storyatom-eval-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.sandbox = self.tmp / "sandboxes" / "eval-run"
        self.sandbox.mkdir(parents=True)
        self.grid = normalize([SAMPLE])
        source = self.sandbox / "source"
        source.mkdir(parents=True, exist_ok=True)
        (source / "grid.json").write_text(
            json.dumps(self.grid.to_dict(), ensure_ascii=False), encoding="utf-8"
        )
        self.store = Store.open(self.sandbox, "eval-run")
        self.addCleanup(self.store.close)
        self.policy = resolve_policy(
            "balanced", "full-feature", project="eval-run", run="run1"
        )
        self.client = ScriptedClient()
        self.runner = WaveRunner(
            store=self.store,
            grid=self.grid,
            policy=self.policy,
            client_pool=ScriptedPool(self.client),
            prompts=StubPrompts(),
            sandbox=self.sandbox,
            gate_waves=(),
        )

    def test_wave_one_leaves_a_scorecard_on_disk(self) -> None:
        asyncio.run(self.runner.run(("1",)))
        path = self.sandbox / P.wave_eval("1")
        self.assertTrue(path.is_file(), path)
        score = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(score["wave"], "1")
        self.assertGreater(score["calls"], 0)
        self.assertEqual(score["unparsed"], 0)
        self.assertIsNotNone(score["accuracy"])

    def test_every_wave_that_ran_can_be_rescored_from_the_sandbox(self) -> None:
        asyncio.run(self.runner.run(("1", "2")))
        scores = score_sandbox(self.sandbox)
        self.assertIn("1", scores)
        self.assertIn("2", scores)
        self.assertGreater(scores["1"].calls, 0)
        self.assertGreater(scores["2"].calls, 0)
        self.assertEqual(scores["1"].unparsed, 0)
        self.assertGreaterEqual(scores["2"].calls, 1)


class RollupCompare(unittest.TestCase):
    def test_a_saved_rollup_is_what_the_next_compare_reads(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="storyatom-eval-roll-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        clean = score_wave(run_of(("cast_agent", [call(envelope(
            {"cid": "cast_lila", "name": "Lila"}
        ))])), "2")
        save_scores({"2": clean}, tmp)
        loaded = load_scores(tmp)
        self.assertEqual(loaded["2"].accuracy, 1.0)
        dirty = score_wave(run_of(("cast_agent", [call(envelope(
            {"cid": "loc_lila", "name": "Lila"}
        ))])), "2")
        self.assertTrue(compare_scores(loaded["2"], dirty).drifted)


if __name__ == "__main__":
    unittest.main()
