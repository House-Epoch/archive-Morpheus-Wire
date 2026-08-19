"""Contract §§6-7 — the wave loop, the call, and the prompt assembly around them.

What is worth testing here is the set of properties that are **silent when they
break**. A run with a cold fan-out, a moving prefix, a truncated index or a
repaired answer still finishes and still hands back a graph that reads well. The
symptoms are a bill nobody reconciles and a last third of the source that was
never indexed, and neither of those appears in any artifact.

So: the priming call runs alone, a prefix mismatch stops the run, one target gets
exactly one call and an agent that says it did not finish is reported rather than
asked again, nothing is trimmed to meet a band, what an agent wrote is what the
store holds byte for byte, and a gate stops the run before the expensive half.

No network. The client is a fake that records what it was asked and answers from
a script; the prompt set is a stub, so a rewrite of `agent_prompts/roles/` cannot
turn a behavioural test red. The one test class that does read prompt files
writes its own into a temp directory.
"""

from __future__ import annotations

import asyncio
import dataclasses
import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from storyatom import canon
from storyatom.agents import roles
from storyatom.agents.roles import MissingRolePrompt, PromptSet
from storyatom.intake.grid import Grid
from storyatom.intake.normalize import reflow
from storyatom.llm.client import LlmError, LlmResult, RetryPolicy
from storyatom.policy import FREEDOMS, SCOPES, Band, RunPolicy, resolve_policy
from storyatom.store.db import AmbiguousScopeError, Store
from storyatom.waves import gates
from storyatom.waves.runner import AuthoringWaveFailed, PrefixMismatch, WaveRunner
from storyatom.waves.spec import AGENTS, SCOPE_BRANCHING_WAVES, SCOPE_SHARED_WAVES

SOURCE = (
    "Ren stood on the dock and watched the lantern gutter out.\n"
    "Sett came up behind her with the ledger under his arm.\n"
    '"Get off my dock," she said.\n'
    "The tide book stayed shut in her coat all evening.\n"
)


# --------------------------------------------------------------------------- #
# The fakes
# --------------------------------------------------------------------------- #

class FakeClient:
    """Answers from a script, and records enough to prove what ran when.

    It yields to the loop several times inside every call, so that a call which
    *could* overlap with another one does. `entry_in_flight` is how many calls
    were already running when this one started, which is the whole of the
    priming assertion: the first entry must be 1.
    """

    def __init__(self, responder) -> None:
        self.responder = responder
        self.attempts = 0                  # every attempt, including retried ones
        self.prompts: list[tuple[str, str]] = []
        self.images: list[list] = []
        self.in_flight = 0
        self.peak = 0
        self.entry_in_flight: list[int] = []
        self.peak_while_priming = 0

    async def chat_json(self, system, user, *, temperature=0.65, max_tokens=8192, images=None):
        self.attempts += 1
        mine = self.attempts
        self.in_flight += 1
        self.entry_in_flight.append(self.in_flight)
        self.peak = max(self.peak, self.in_flight)
        try:
            for _ in range(5):
                # Long enough for every other pending task to reach this point,
                # so an overlap that is allowed to happen does happen.
                await asyncio.sleep(0)
            self.peak = max(self.peak, self.in_flight)
            if mine == 1:
                self.peak_while_priming = self.peak
            self.prompts.append((system, user))
            self.images.append(list(images or []))
            answer = self.responder(mine, user)
            if isinstance(answer, BaseException):
                raise answer
            return LlmResult(
                content=answer,
                model="fake-model",
                finish_reason="stop",
                input_tokens=11,
                output_tokens=7,
                provider="fake",
                usage_raw={"prompt_tokens": 11, "completion_tokens": 7},
            )
        finally:
            self.in_flight -= 1

    # ---- read-back helpers ---------------------------------------------

    def asks(self) -> list[str]:
        """Segment 10 of every call, which is the part a fan-out varies."""
        return [user.split("# THE ASK\n", 1)[-1] for _, user in self.prompts]


class FakePool:
    """`ClientPool`'s two-method surface, plus the config the runner reads."""

    def __init__(self, client: FakeClient, *, max_concurrency: int = 8,
                 gate_waves: tuple[str, ...] = ()) -> None:
        self.client = client
        self.config = SimpleNamespace(
            max_concurrency=max_concurrency, gate_waves=gate_waves
        )
        # Zero delays: the backoff itself is `llm.client`'s to test, and this
        # suite should not live through it.
        self.retry = RetryPolicy(attempts=3, base_delay=0.0, max_delay=0.0)
        self.models: list[str] = []

    def for_model(self, model: str) -> FakeClient:
        self.models.append(model)
        return self.client


class StubPrompts:
    """Segments 7 and 8, without touching `agent_prompts/`.

    `roles.PromptSet` is tested on its own below, against prompt files this suite
    writes. Keeping the behavioural tests off the real ones means an edit to a
    role prompt cannot fail a test about caching.
    """

    def __init__(self) -> None:
        self.source_rows: list[int] = []

    def role_prompt(self, agent: str, policy, *, source_rows: int = 0) -> str:
        self.source_rows.append(source_rows)
        return f"# {agent}\nrole for {agent} at {policy.scope.name}."

    def output_mandate(self, agent: str, policy=None) -> str:
        return f"# OUTPUT\n{agent} returns one JSON object."


def answer(nodes=(), *, has_more=False, **extra) -> str:
    payload = {"nodes": list(nodes), "has_more": has_more}
    payload.update(extra)
    return json.dumps(payload, ensure_ascii=False)


# --------------------------------------------------------------------------- #
# Shared fixture
# --------------------------------------------------------------------------- #

class RunnerTestCase(unittest.TestCase):

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="storyatom-waves-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.store = Store(self.tmp / "store.db", "harbour")
        self.addCleanup(self.store.close)
        self.grid = Grid(rows=reflow(SOURCE, "harbour.txt"), files=["harbour.txt"])
        self.policy = resolve_policy(
            "balanced", "full-feature", project="harbour", run="run1"
        )
        self.prompts = StubPrompts()

    # ---- fixture helpers -------------------------------------------------

    def seed_cast(self, *names: str) -> None:
        for name in names:
            self.store.write_node(
                cid=f"cast_{name}", type="cast", wave="2", authored_by="cast_agent",
                run="run1", fields={"name": name.title()},
            )

    def runner(self, responder, *, policy=None, cls=WaveRunner, **kwargs) -> WaveRunner:
        self.client = FakeClient(responder)
        self.pool = FakePool(
            self.client,
            max_concurrency=kwargs.pop("max_concurrency", 8),
            gate_waves=kwargs.pop("gate_waves", ()),
        )
        return cls(
            store=self.store,
            grid=self.grid,
            policy=policy or self.policy,
            client_pool=self.pool,
            prompts=self.prompts,
            **kwargs,
        )

    def run_async(self, coro):
        return asyncio.run(coro)


# --------------------------------------------------------------------------- #
# Presence's exact near-ask working set
# --------------------------------------------------------------------------- #

class TestPresenceWorkingSet(RunnerTestCase):

    def test_nonempty_roster_and_scoped_events_are_repeated_without_field_loss(self) -> None:
        self.store.write_node(
            cid="xtr_clerk", type="extra", wave="2.2",
            authored_by="body_roster_agent", run="run1",
            fields={"label": "Second clerk", "appearance": "ink on both cuffs"},
        )
        self.store.write_node(
            cid="chr_0001", type="chrono", wave="3",
            authored_by="chrono_agent", run="run1", scope="full-feature",
            fields={"line": "The second clerk carries the ledger.", "participants": ["xtr_clerk"]},
        )
        runner = self.runner(
            lambda _n, _user: json.dumps({"patches": [], "has_more": False})
        )

        self.run_async(runner.run_agent(AGENTS["presence_agent"]))

        prompt = self.client.prompts[0][1]
        slice_text = prompt.split("# YOUR SLICE\n", 1)[1].split(
            "# YOUR JOB, RESTATED", 1
        )[0]
        self.assertIn("EXACT PRESENCE WORKING SET", slice_text)
        self.assertIn("Canonical roster (1)", slice_text)
        self.assertIn("xtr_clerk", slice_text)
        self.assertIn("appearance: ink on both cuffs", slice_text)
        self.assertIn("Scoped chrono index (1)", slice_text)
        self.assertIn("chr_0001", slice_text)
        self.assertIn("The second clerk carries the ledger.", slice_text)


class TestChronoWorkingSet(RunnerTestCase):

    def test_roster_fans_out_and_places_exact_local_dialogue_beside_each_event(self) -> None:
        self.store.write_node(
            cid="chr_0099", type="chrono", wave="3",
            authored_by="chrono_agent", run="older", scope="full-feature",
            fields={"line": "prior run residue", "extent": [1, 4], "dialogue": []},
        )
        self.store.write_node(
            cid="dlg_0001", type="dlg", wave="2.5",
            authored_by="dialogue_agent", run="run1",
            fields={"line": "Wait for me.", "extent": [3, 3]},
        )

        def responder(n, _user):
            if n == 1:
                return answer([
                    {"cid": "lane_1", "name": "present"},
                    {
                        "cid": "chr_0001", "lane": "lane_1", "lane_seq": 1,
                        "line": "cast_ren waits", "extent": [1, 4],
                        "participants": ["cast_ren"], "dialogue": [],
                    },
                ])
            return answer([
                {
                    "cid": "chr_0001", "lane": "lane_1", "lane_seq": 1,
                    "line": "cast_ren waits", "extent": [1, 4],
                    "participants": ["cast_ren"], "dialogue": ["dlg_0001"],
                }
            ])

        runner = self.runner(responder)
        report = self.run_async(runner.run_agent(AGENTS["chrono_agent"]))

        self.assertEqual([call.target for call in report.calls], [None, "chr_0001"])
        self.assertNotIn("chr_0099", [call.target for call in report.calls])
        unit_prompt = self.client.prompts[1][1]
        self.assertIn("EXACT CHRONO UNIT", unit_prompt)
        self.assertIn("Exact source rows r0001-r0004", unit_prompt)
        self.assertIn("dlg_0001", unit_prompt)
        self.assertIn("(1 total)", self.client.asks()[1])
        self.assertIn('return exactly {"nodes":[{"cid":"chr_0001"', self.client.asks()[1])
        self.assertIn("never return the chr_ object bare", self.client.asks()[1])
        self.assertEqual(
            self.store.node("chr_0001", scope="full-feature").fields["dialogue"],
            ["dlg_0001"],
        )

    def test_exact_entity_and_dialogue_vocabularies_are_repeated_without_rewriting(self) -> None:
        for cid, node_type, author, fields in (
            ("cast_lyra", "cast", "cast_agent", {"name": "Lyra"}),
            ("xtr_sister_wan", "extra", "body_roster_agent", {"name": "Sister Wan"}),
            ("crd_festival", "crowd", "body_roster_agent", {"name": "Festival crowd"}),
            ("dlg_0001", "dlg", "dialogue_agent", {"line": "Wait for me.", "extent": [3, 3]}),
        ):
            self.store.write_node(
                cid=cid, type=node_type, wave="2.5" if cid.startswith("dlg_") else "2",
                authored_by=author, run="run1", fields=fields,
            )
        runner = self.runner(lambda _n, _user: answer([]))

        self.run_async(runner.run_agent(AGENTS["chrono_agent"]))

        prompt = self.client.prompts[0][1]
        slice_text = prompt.split("# YOUR SLICE\n", 1)[1].split(
            "# YOUR JOB, RESTATED", 1
        )[0]
        self.assertIn("EXACT CHRONO HANDOFF", slice_text)
        self.assertIn("cast_lyra", slice_text)
        self.assertIn("xtr_sister_wan", slice_text)
        self.assertIn("crd_festival", slice_text)
        self.assertIn("dlg_0001", slice_text)
        self.assertIn("line: Wait for me.", slice_text)
        self.assertIn("Required dialogue claim checklist", slice_text)
        self.assertIn("Exact upstream story architecture", slice_text)
        self.assertIn("dlg_0001 @ [3, 3]", slice_text)
        self.assertIn("every dlg_ id printed above must occur exactly once", slice_text)
        self.assertIn("claims any dlg_ is necessarily source-backed", slice_text)
        self.assertIn("dialogue[] is exactly the checklist ids", slice_text)
        self.assertIn("Set dialogue: [] on every roster chr_", self.client.asks()[0])

    def test_creative_ask_requires_source_events_to_retain_semantic_provenance(self) -> None:
        runner = self.runner(
            lambda _n, _user: answer([]),
            policy=resolve_policy(
                "creative", "short-film", project="harbour", run="run1"
            ),
        )

        self.run_async(runner.run_agent(AGENTS["chrono_agent"]))

        ask = self.client.asks()[0]
        self.assertIn("THIS IS THE CHRONO ROSTER PHASE", ask)
        self.assertIn("same chrono agent receives one focused call per exact chr_", ask)
        self.assertIn("A happening present in the source is source-backed", ask)
        self.assertIn("source-backed chr_ extent contains the exact final source row 4", ask)
        self.assertIn("absent from every source row", ask)
        self.assertIn("Every exact upstream architecture id", ask)
        self.assertIn("Code does not select, split, merge", ask)


class TestCreativeAskDelivery(RunnerTestCase):

    def creative(self):
        return resolve_policy(
            "creative", "short-film", project="harbour", run="run1"
        )

    def test_whole_source_agent_receives_its_creative_recency_ask(self) -> None:
        runner = self.runner(lambda _n, _user: answer([]), policy=self.creative())

        self.run_async(runner.run_agent(AGENTS["thematic_agent"]))

        ask = self.client.asks()[0]
        self.assertIn("CREATIVE STORY ARCHITECTURE IS YOUR PRIMARY TASK", ask)
        self.assertIn("never bare numeric ids", ask)
        self.assertIn("scope as the exact lowercase JSON value `short-film`", ask)

    def test_entity_roster_receives_fixed_roster_creative_boundary(self) -> None:
        runner = self.runner(lambda _n, _user: answer([]), policy=self.creative())

        self.run_async(runner.run_agent(AGENTS["location_agent"]))

        ask = self.client.asks()[0]
        self.assertIn("preserving their exact names and identities", ask)
        self.assertIn("Do not enlarge or replace the entity registry", ask)

    def test_dialogue_slice_receives_complete_mode_and_identity_audit(self) -> None:
        self.seed_cast("ren")
        self.store.write_node(
            cid="xtr_clerk", type="extra", wave="2.2",
            authored_by="body_roster_agent", run="run1",
            fields={"label": "Second clerk"},
        )
        runner = self.runner(lambda _n, _user: answer([]), policy=self.creative())

        self.run_async(runner.run_agent(AGENTS["dialogue_agent"]))

        ask = self.client.asks()[0]
        self.assertIn("all seven modes", ask)
        self.assertIn("Every extent integer must be between 1 and 4", ask)
        self.assertIn("r0001 means 1", ask)
        self.assertIn("dlg_ ordinal range is unrelated to source coordinates", ask)
        self.assertIn("Never promote an xtr_ or crd_", ask)
        self.assertIn("coverage.last_row_examined", ask)
        self.assertIn("cast_ren = Ren", ask)
        self.assertIn("xtr_clerk = Second clerk", ask)

    def test_body_roster_is_told_to_cover_every_source_body_without_invention(self) -> None:
        runner = self.runner(lambda _n, _user: answer([]), policy=self.creative())

        self.run_async(runner.run_agent(AGENTS["body_roster_agent"]))

        ask = self.client.asks()[0]
        self.assertIn("SOURCE BODY IDENTITY COVERAGE IS YOUR PRIMARY TASK", ask)
        self.assertIn("every passing speaker", ask)
        self.assertIn("do not promote, duplicate, rename, or invent identities", ask)

    def test_creative_semantic_agents_receive_the_exact_entity_ledger(self) -> None:
        self.seed_cast("ren")
        self.store.write_node(
            cid="xtr_clerk", type="extra", wave="2.2",
            authored_by="body_roster_agent", run="run1",
            fields={"label": "Second clerk"},
        )
        runner = self.runner(lambda _n, _user: answer([]), policy=self.creative())

        self.run_async(runner.run_agent(AGENTS["faction_agent"]))

        ask = self.client.asks()[0]
        self.assertIn("EXACT PROJECT ENDPOINT LEDGER", ask)
        self.assertIn("- cast_ren", ask)
        self.assertIn("- xtr_clerk", ask)
        self.assertIn("do not mint, rename, promote, or substitute", ask)
        self.assertIn("must mint fac_ nodes", ask)
        self.assertIn("empty nodes list is correct only", ask)


class TestStateAndBeatIdentityWorkingSets(RunnerTestCase):

    def seed_identity(self) -> None:
        self.store.write_node(
            cid="cast_lyra", type="cast", wave="2", authored_by="cast_agent",
            run="run1", fields={"name": "Lyra", "ages": ["age_lyra_adult"]},
        )
        self.store.write_node(
            cid="age_lyra_adult", type="age", wave="2", authored_by="cast_agent",
            run="run1", fields={"band": "adult"},
        )
        self.store.write_node(
            cid="chr_0001", type="chr", wave="3", authored_by="chrono_agent",
            run="run1", scope="full-feature",
            fields={"participants": ["cast_lyra"], "dialogue": []},
        )

    def test_states_receives_exact_cast_age_and_event_coverage_set(self) -> None:
        self.seed_identity()
        runner = self.runner(lambda _n, _user: answer([]))

        self.run_async(runner.run_agent(AGENTS["states_agent"]))

        prompt = self.client.prompts[0][1]
        self.assertIn("EXACT STATE COVERAGE WORKING SET", prompt)
        self.assertIn("cast_lyra", prompt)
        self.assertIn("age_lyra_adult", prompt)
        self.assertIn("chr_0001", prompt)
        self.assertIn("chr_0001 + cast_lyra", prompt)

    def test_beat_receives_exact_production_identity_ledger(self) -> None:
        self.seed_identity()
        self.store.write_node(
            cid="state_lyra_ceremony", type="state", wave="3.5",
            authored_by="states_agent", run="run1", scope="full-feature",
            fields={
                "cast_id": "cast_lyra", "age_id": "age_lyra_adult",
                "applies": ["chr_0001"],
            },
        )
        self.store.write_node(
            cid="scene_0001", type="scene", wave="4", authored_by="scene_agent",
            run="run1", scope="full-feature", fields={"events": ["chr_0001"]},
        )
        runner = self.runner(lambda _n, _user: answer([]))

        self.run_async(runner.run_agent(AGENTS["beat_agent"]))

        prompt = self.client.prompts[0][1]
        self.assertIn("EXACT AUTHORED IDENTITY LEDGER", prompt)
        self.assertIn("state_lyra_ceremony", prompt)
        self.assertIn("applies:", prompt)
        self.assertIn("chr_0001", prompt)
        self.assertIn(
            "chr_0001 + cast_lyra -> state_lyra_ceremony", prompt
        )


# --------------------------------------------------------------------------- #
# 1 · Prime, then open the parallelism
# --------------------------------------------------------------------------- #

class TestPriming(RunnerTestCase):

    def test_the_first_call_of_a_fanout_runs_alone_then_the_rest_open(self) -> None:
        """One priming call, then the parallelism — never a cold fan-out.

        `arc_agent` runs one call per `cast_`. Fired cold, all four miss the
        cache and the source is paid for four times.
        """
        self.seed_cast("ren", "sett", "mar", "voss")
        runner = self.runner(lambda n, user: answer([{"cid": f"arc_{n}"}]))

        report = self.run_async(runner.run_agent(AGENTS["arc_agent"]))

        self.assertEqual(len(report.calls), 4)
        # Nothing else was running when the first call started, and nothing else
        # started while it ran.
        self.assertEqual(self.client.entry_in_flight[0], 1)
        self.assertEqual(self.client.peak_while_priming, 1)
        # And once it landed, the other three went out together.
        self.assertGreater(self.client.peak, 1)
        self.assertTrue(report.calls[0].priming)
        self.assertFalse(any(call.priming for call in report.calls[1:]))

    def test_the_first_call_of_a_wave_runs_alone_across_its_agents(self) -> None:
        """Segments 1..6 are shared by every agent in a wave, so one call writes them.

        Wave 1 is five lenses over the same source. Launch them together and all
        five pay for the manuscript.
        """
        runner = self.runner(lambda n, user: answer([{"cid": f"aes_{n}"}]))

        report = self.run_async(runner.run_wave("1"))

        self.assertEqual(len(report.agents), 5)
        self.assertEqual(self.client.attempts, 5)
        self.assertEqual(self.client.entry_in_flight[0], 1)
        self.assertEqual(self.client.peak_while_priming, 1)
        self.assertGreater(self.client.peak, 1)

    def test_a_fanout_varies_the_ask_and_never_the_payload(self) -> None:
        self.seed_cast("ren", "sett", "mar")
        runner = self.runner(lambda n, user: answer([{"cid": f"arc_{n}"}]))

        report = self.run_async(runner.run_agent(AGENTS["arc_agent"]))

        hashes = {call.prefix_hash for call in report.calls}
        self.assertEqual(len(hashes), 1)
        self.assertEqual(len(set(self.client.asks())), 3)

    def test_concurrency_is_bounded_by_the_configured_maximum(self) -> None:
        self.seed_cast("a", "b", "c", "d", "e", "f", "g")
        runner = self.runner(
            lambda n, user: answer([{"cid": f"arc_{n}"}]), max_concurrency=2
        )

        self.run_async(runner.run_agent(AGENTS["arc_agent"]))

        self.assertEqual(self.client.attempts, 7)
        self.assertLessEqual(self.client.peak, 2)

    def test_a_roster_fanout_describes_what_the_roster_declared(self) -> None:
        """The roster call comes first because containment needs the whole set."""
        def responder(n, user):
            if n == 1:
                return answer([{"cid": "loc_harbour"}, {"cid": "loc_office"}])
            return answer([{"cid": "loc_harbour", "wrap": "written"}])

        runner = self.runner(responder)
        report = self.run_async(runner.run_agent(AGENTS["location_agent"]))

        self.assertEqual(len(report.calls), 3)
        self.assertIsNone(report.calls[0].target)
        self.assertEqual(
            sorted(call.target for call in report.calls[1:]),
            ["loc_harbour", "loc_office"],
        )


# --------------------------------------------------------------------------- #
# 2 · Assert the prefix
# --------------------------------------------------------------------------- #

class TestPrefixAssertion(RunnerTestCase):

    def test_a_prefix_mismatch_stops_the_run(self) -> None:
        """Silent cache breakage is invisible in the output and enormous in cost."""

        class Tampered(WaveRunner):
            calls = 0

            def _payload(self, spec, target, ask):
                payload = super()._payload(spec, target, ask)
                Tampered.calls += 1
                if Tampered.calls > 1:
                    return dataclasses.replace(payload, prefix_hash="deadbeefdeadbeef")
                return payload

        self.seed_cast("ren", "sett")
        runner = self.runner(
            lambda n, user: answer([{"cid": f"arc_{n}"}]), cls=Tampered
        )

        with self.assertRaises(PrefixMismatch) as caught:
            self.run_async(runner.run_agent(AGENTS["arc_agent"]))
        self.assertIn("deadbeefdead", str(caught.exception))
        self.assertIn("9 and 10", str(caught.exception))

    def test_stopping_the_run_stops_the_calls(self) -> None:
        """A raise that leaves the fan-out running has not stopped anything.

        Six targets, one call at a time. The mismatch surfaces on the second and
        the other four are cancelled before they reach the wire — which is the
        difference between stopping a run and reporting one.
        """

        class Tampered(WaveRunner):
            calls = 0

            def _payload(self, spec, target, ask):
                payload = super()._payload(spec, target, ask)
                Tampered.calls += 1
                if Tampered.calls > 1:
                    return dataclasses.replace(payload, prefix_hash="deadbeefdeadbeef")
                return payload

        self.seed_cast("a", "b", "c", "d", "e", "f")
        runner = self.runner(
            lambda n, user: answer([{"cid": f"arc_{n}"}]), cls=Tampered,
            max_concurrency=1,
        )

        with self.assertRaises(PrefixMismatch):
            self.run_async(runner.run_agent(AGENTS["arc_agent"]))
        # The priming call, the call that mismatched, and at most one that was
        # already on the wire when the raise landed. The rest never left.
        self.assertLessEqual(self.client.attempts, 3)

    def test_a_matching_prefix_is_recorded_from_the_priming_call(self) -> None:
        self.seed_cast("ren", "sett")
        runner = self.runner(lambda n, user: answer([{"cid": f"arc_{n}"}]))

        report = self.run_async(runner.run_agent(AGENTS["arc_agent"]))

        self.assertTrue(report.prefix_hash)
        self.assertEqual(report.prefix_hash, report.calls[0].prefix_hash)


# --------------------------------------------------------------------------- #
# 3 · One call per target, and the band that is recorded rather than enforced
# --------------------------------------------------------------------------- #

class TestOneCallPerTarget(RunnerTestCase):
    """The agent is the driver: one call, and it owns its own completeness.

    There was a continuation loop here — `has_more` sent the same payload again
    with an ask naming what had been covered — and the live run it existed for is
    why it is gone. Neither agent that used it was ever truncated: every pass came
    back `finish_reason: stop`, chrono spent three calls on 8,006 output tokens
    against a ceiling of 131,072, and dialogue never reached roughly 40% of the
    speech in the source after seven passes whose whole purpose was completeness.

    So the properties that matter now are: one target is one call, `has_more` is a
    fault on the report rather than a loop, and no band trims anything.
    """

    def test_a_single_target_produces_exactly_one_call(self) -> None:
        runner = self.runner(lambda n, user: answer([{"cid": f"chr_{n:04d}"}]))
        report = self.run_async(runner.run_agent(AGENTS["chrono_agent"]))

        self.assertEqual(len(report.calls), 1)
        self.assertEqual(self.client.attempts, 1)
        self.assertIsNone(report.calls[0].target)

    def test_has_more_raises_no_second_call_and_does_produce_a_problem(self) -> None:
        """The inversion, asserted. It reports a fault; it never asks again."""
        runner = self.runner(
            lambda n, user: answer([{"cid": f"chr_{n:04d}"}], has_more=True)
        )
        report = self.run_async(runner.run_agent(AGENTS["chrono_agent"]))

        self.assertEqual(len(report.calls), 1)
        self.assertEqual(self.client.attempts, 1)
        self.assertTrue(report.calls[0].has_more)
        joined = " ".join(report.problems)
        self.assertIn("chrono_agent", joined)
        self.assertIn("did not finish", joined)
        self.assertIn("no second call", joined)
        # A problem and not a note: an agent that says it did not finish its job
        # has not done its job, and the gate reads `problems`.
        self.assertEqual(report.notes, [])
        # What it did write is still written — the flag reports, it does not undo.
        self.assertEqual(report.cid_writes, ["chr_0001"])

    def test_dialogue_uses_disjoint_agent_authored_source_slices_without_repair(self) -> None:
        self.grid = Grid(
            rows=reflow("\n".join(f"Short source row {n}." for n in range(1, 206)), "pitch.md"),
            files=["pitch.md"],
        )

        def respond(_n, user):
            match = re.search(r"Owned id space: dlg_(\d+) through dlg_(\d+)", user)
            self.assertIsNotNone(match)
            cid = f"dlg_{int(match.group(1)):04d}"
            return answer([{"cid": cid, "line": f"authored in {cid}", "extent": [1, 1]}])

        runner = self.runner(respond)
        report = self.run_async(runner.run_agent(AGENTS["dialogue_agent"]))

        self.assertEqual(len(report.calls), 2)
        self.assertEqual([call.target for call in report.calls], [
            "source_rows_0001_0200_dlg_0001_1000",
            "source_rows_0201_0205_dlg_1001_2000",
        ])
        prompts = [user for _system, user in self.client.prompts]
        self.assertIn("DIALOGUE SOURCE SLICE — r0001-r0200", prompts[0])
        self.assertIn("DIALOGUE SOURCE SLICE — r0201-r0205", prompts[1])
        self.assertEqual(report.cid_writes, ["dlg_0001", "dlg_1001"])
        self.assertEqual(
            {node.fields.get("line") for node in self.store.nodes(prefix="dlg_")},
            {"authored in dlg_0001", "authored in dlg_1001"},
        )
        self.assertFalse(any(node.authored_by == "dialogue_sweep" for node in self.store.nodes(prefix="dlg_")))

    def test_every_target_of_a_fanout_reports_its_own_unfinished_call(self) -> None:
        self.seed_cast("ren", "sett")
        runner = self.runner(lambda n, user: answer([{"cid": f"arc_{n}"}], has_more=True))

        report = self.run_async(runner.run_agent(AGENTS["arc_agent"]))

        self.assertEqual(len(report.calls), 2)
        self.assertEqual(self.client.attempts, 2)
        unfinished = [p for p in report.problems if "did not finish" in p]
        self.assertEqual(len(unfinished), 2)
        joined = " ".join(unfinished)
        self.assertIn("cast_ren", joined)
        self.assertIn("cast_sett", joined)

    def test_a_truncated_answer_is_reported_and_never_continued(self) -> None:
        """`finish_reason: length` is the provider saying the same thing.

        It used to be the one case where continuing was bookkeeping rather than
        judgment. There is nowhere to continue to, so it is reported twice over —
        once by the reader that could not parse it, once as an unfinished call.
        """
        class Truncating(FakeClient):
            async def chat_json(self, system, user, **kwargs):
                result = await super().chat_json(system, user, **kwargs)
                return dataclasses.replace(result, finish_reason="length")

        self.client = Truncating(lambda n, user: '{"nodes": [{"cid": "chr_00')
        self.pool = FakePool(self.client)
        runner = WaveRunner(
            store=self.store, grid=self.grid, policy=self.policy,
            client_pool=self.pool, prompts=self.prompts,
        )
        report = self.run_async(runner.run_agent(AGENTS["chrono_agent"]))

        self.assertEqual(self.client.attempts, 1)
        self.assertEqual(len(report.calls), 1)
        self.assertTrue(report.calls[0].has_more)
        joined = " ".join(report.problems)
        self.assertIn("output token ceiling", joined)
        self.assertIn("did not finish", joined)

    def test_the_ask_tells_the_agent_there_is_no_second_call(self) -> None:
        runner = self.runner(lambda n, user: answer([{"cid": "chr_0001"}]))
        self.run_async(runner.run_agent(AGENTS["chrono_agent"]))

        ask = self.client.asks()[0]
        self.assertIn("only call", ask)
        self.assertIn("no second one", ask)
        self.assertNotIn("Continue where you stopped", ask)
        self.assertNotIn("asked again", ask)

    def test_creative_chrono_final_ask_makes_story_authorship_primary(self) -> None:
        creative = resolve_policy(
            "creative", "feature-length", project="harbour", run="run1"
        )
        runner = self.runner(
            lambda _n, _user: answer([{"cid": "chr_0001"}]),
            policy=creative,
        )
        self.run_async(runner.run_agent(AGENTS["chrono_agent"]))

        ask = self.client.asks()[0]
        self.assertTrue(ask.startswith("CREATIVE STORY AUTHORSHIP IS YOUR PRIMARY TASK"))
        self.assertIn("source is the seed, not the finished event list", ask)
        self.assertIn("Do not stop when the literal source rows are covered", ask)
        self.assertIn("Graph-authored events omit extent", ask)
        self.assertIn("authored_from", ask)

    def test_balanced_chrono_receives_fulfillment_not_creative_coauthorship(self) -> None:
        runner = self.runner(lambda _n, _user: answer([{"cid": "chr_0001"}]))
        self.run_async(runner.run_agent(AGENTS["chrono_agent"]))

        ask = self.client.asks()[0]
        self.assertTrue(ask.startswith("BALANCED FAITHFUL FULFILLMENT IS YOUR PRIMARY TASK"))
        self.assertIn("completing what that same story implies or skips", ask)
        self.assertIn("do not replace the story with a more novel one", ask.lower())
        self.assertNotIn("CREATIVE STORY AUTHORSHIP IS YOUR PRIMARY TASK", ask)

    def test_a_lens_is_measured_against_no_band_at_all(self) -> None:
        """A ceiling on an index is a licence to drop, so an index has none.

        Sixty events on a scope whose largest authored band is far below that. If
        any band reached a lens there would be a number here to write toward, and
        a truncated index looks exactly like a finished one.
        """
        written = [{"cid": f"chr_{i:04d}"} for i in range(1, 61)]
        runner = self.runner(lambda n, user: answer(written))
        report = self.run_async(runner.run_agent(AGENTS["chrono_agent"]))

        self.assertIsNone(runner._ceiling(AGENTS["chrono_agent"]))
        self.assertEqual(len(report.cid_writes), 60)
        self.assertEqual(len(self.store.nodes(prefix="chr_")), 60)
        self.assertEqual(report.notes, [])

    def test_nothing_truncates_a_list_to_meet_a_band(self) -> None:
        """Five scenes against a ceiling of two: all five ship, and it is said.

        This is what replaced the loop stopping at the ceiling. A trimmed
        container is one nobody authored and nobody can debug, and it looks
        exactly like one that came back the right size.
        """
        scope = dataclasses.replace(
            SCOPES["short-film"],
            bands={"scene": Band(floor=1, ceiling=2), "beat": Band(floor=1, ceiling=3)},
            floor_per_100_rows={},
        )
        policy = RunPolicy(
            freedom=FREEDOMS["balanced"], scope=scope, project="harbour", run="run1"
        )
        written = [{"cid": f"scene_{i:04d}"} for i in range(1, 6)]
        runner = self.runner(lambda n, user: answer(written), policy=policy)

        report = self.run_async(runner.run_agent(AGENTS["scene_agent"]))

        self.assertEqual(runner._ceiling(AGENTS["scene_agent"]), 2)
        self.assertEqual(len(report.calls), 1)
        self.assertEqual(len(report.cid_writes), 5)
        self.assertEqual(len(self.store.nodes(prefix="scene_")), 5)
        # The overage is on the record, and the record says nothing was cut.
        self.assertTrue(any("band ceiling of 2" in note for note in report.notes))
        self.assertTrue(any("nothing was trimmed" in note for note in report.notes))
        self.assertEqual(report.problems, [])

    def test_a_container_inside_its_band_is_not_noted(self) -> None:
        scope = dataclasses.replace(
            SCOPES["short-film"],
            bands={"scene": Band(floor=1, ceiling=6), "beat": Band(floor=1, ceiling=3)},
            floor_per_100_rows={},
        )
        policy = RunPolicy(
            freedom=FREEDOMS["balanced"], scope=scope, project="harbour", run="run1"
        )
        written = [{"cid": f"scene_{i:04d}"} for i in range(1, 6)]
        runner = self.runner(lambda n, user: answer(written), policy=policy)

        report = self.run_async(runner.run_agent(AGENTS["scene_agent"]))

        self.assertEqual(report.notes, [])
        self.assertEqual(len(report.cid_writes), 5)

    def test_a_ceilingless_container_the_scope_declines_to_band(self) -> None:
        """The comic bands panels and not pages: an issue is as long as it is."""
        policy = resolve_policy("balanced", "comic", project="harbour", run="run1")
        runner = self.runner(lambda n, user: answer(), policy=policy)
        self.assertIsNone(runner._ceiling(AGENTS["page_agent"]))
        self.assertEqual(runner._ceiling(AGENTS["panel_agent"]), 7)


# --------------------------------------------------------------------------- #
# 4 · Store verbatim, retry transport only
# --------------------------------------------------------------------------- #

class TestVerbatim(RunnerTestCase):

    NODE = {
        "cid": "cast_ren",
        "zebra": 1,
        "aliases": ["the harbourmaster's daughter", None, True],
        "nested": {"b": 2, "a": [3, {"deep": "value"}]},
        "body": "Ren keeps the tide book in her coat.",
        "name": "Ren",
    }

    def test_what_the_agent_wrote_is_what_the_store_holds(self) -> None:
        runner = self.runner(lambda n, user: answer([self.NODE]))
        self.run_async(runner.run_agent(AGENTS["cast_agent"]))

        node = self.store.node("cast_ren")
        self.assertIsNotNone(node)
        self.assertEqual(node.fields, self.NODE)
        # Key order is the agent's own, and it is information about how it read.
        self.assertEqual(list(node.fields), list(self.NODE))
        self.assertEqual(node.body, self.NODE["body"])
        self.assertEqual(node.authored_by, "cast_agent")
        self.assertEqual(node.wave, "2")

    def test_a_malformed_id_is_stored_malformed_and_reported(self) -> None:
        """No slugging, no repair. `query.dangling` is what reports it later."""
        runner = self.runner(lambda n, user: answer([{"cid": "cast_Ren Smith"}]))
        report = self.run_async(runner.run_agent(AGENTS["cast_agent"]))

        node = self.store.node("cast_Ren Smith")
        self.assertIsNotNone(node)
        self.assertEqual(node.cid, "cast_Ren Smith")
        self.assertTrue(any("cast_Ren Smith" in problem for problem in report.problems))

    def test_the_response_bytes_survive_on_disk(self) -> None:
        raw = answer([self.NODE])
        runner = self.runner(lambda n, user: raw)
        self.run_async(runner.run_agent(AGENTS["cast_agent"]))

        written = (
            self.tmp / "agents" / "wave_2" / "cast_agent" / "main.output.json"
        ).read_text(encoding="utf-8")
        self.assertEqual(written, raw)

    def test_a_response_that_does_not_parse_is_recorded_and_never_re_asked(self) -> None:
        runner = self.runner(lambda n, user: "I could not do that, sorry.")
        report = self.run_async(runner.run_agent(AGENTS["cast_agent"]))

        self.assertEqual(self.client.attempts, 1)          # no repair call
        self.assertEqual(len(report.calls), 1)
        self.assertFalse(report.calls[0].parsed)
        self.assertEqual(self.store.all_cids(), set())
        self.assertTrue(any("not JSON" in problem for problem in report.problems))
        recorded = (
            self.tmp / "agents" / "wave_2" / "cast_agent" / "main.output.json"
        ).read_text(encoding="utf-8")
        self.assertEqual(recorded, "I could not do that, sorry.")

    def test_unparsed_wave_stops_before_downstream_authorship(self) -> None:
        """A bad 200 response is durable, but never becomes a partial graph."""
        runner = self.runner(lambda n, user: "{\"nodes\": [{\"cid\":")

        with self.assertRaises(AuthoringWaveFailed) as caught:
            self.run_async(runner.run(["2", "2.2"]))

        self.assertIn("wave 2", str(caught.exception))
        self.assertIn("downstream waves were not started", str(caught.exception))
        self.assertEqual([wave.wave for wave in runner.report.waves], ["2"])
        self.assertGreater(len(runner.report.waves[0].agents), 1)
        self.assertTrue(all(
            not call.parsed
            for agent in runner.report.waves[0].agents
            for call in agent.calls
        ))
        persisted = json.loads((self.tmp / "run_report.json").read_text(encoding="utf-8"))
        self.assertEqual([wave["wave"] for wave in persisted["waves"]], ["2"])
        self.assertGreater(persisted["problem_count"], 0)

    def test_a_transport_failure_is_retried_and_an_answer_is_not(self) -> None:
        def responder(n, user):
            if n == 1:
                return LlmError("upstream is busy", status_code=503, provider="fake")
            return answer([{"cid": "cast_ren"}])

        runner = self.runner(responder)
        report = self.run_async(runner.run_agent(AGENTS["cast_agent"]))

        # Two attempts on the wire, one call in the report: nothing was decided
        # by the 503, so asking again asked the same question.
        self.assertEqual(self.client.attempts, 2)
        self.assertEqual(len(report.calls), 1)
        self.assertEqual(report.cid_writes, ["cast_ren"])

    def test_edges_are_written_wherever_the_agent_pointed_them(self) -> None:
        node = {
            "cid": "rel_0001",
            "edges": [{"to": "cast_nobody", "type": "cites", "span": [1, 2]}],
        }
        runner = self.runner(lambda n, user: answer([node]))
        self.run_async(runner.run_agent(AGENTS["relation_agent"]))

        edges = self.store.edges_from("rel_0001")
        self.assertEqual(len(edges), 1)
        self.assertEqual(edges[0].to_cid, "cast_nobody")
        self.assertEqual(edges[0].span, (1, 2))

    def test_a_wave_seven_lens_patches_only_its_own_field(self) -> None:
        self.store.write_node(
            cid="frame_0001", type="frame", wave="6", authored_by="frame_agent",
            run="run1", fields={"shot": "wide"}, scope="full-feature",
        )
        self.store.write_node(
            cid="scene_0001", type="scene", wave="4", authored_by="scene_agent",
            run="run1", fields={"events": []}, scope="full-feature",
        )
        payload = json.dumps({
            "patches": [
                {"cid": "frame_0001", "field": "position", "value": {"ren": "left"}},
                {"cid": "frame_0001", "field": "sound", "value": "gulls"},
            ],
            "has_more": False,
        })
        runner = self.runner(lambda n, user: payload)
        report = self.run_async(runner.run_agent(AGENTS["blocking_agent"]))

        node = self.store.node("frame_0001")
        self.assertEqual(node.fields["position"], {"ren": "left"})
        self.assertNotIn("sound", node.fields)
        self.assertTrue(any("owns position" in problem for problem in report.problems))


# --------------------------------------------------------------------------- #
# 4b · Wave 7 — the chunk's frames, and where they are allowed to ride
# --------------------------------------------------------------------------- #

class TestWaveSevenSlice(RunnerTestCase):
    """The defect a live run stopped on, and the property that stops it again.

    Wave 7's four lenses fan out per chunk and their load-bearing input is *the
    chunk's frames* — Context Assembly §2, and every one of their role prompts
    promises them at segment 9. Nothing carried them: `frame_` is absent from
    the registries at segments 3..6 on purpose, and the slice held only the
    `scene_` the lens fans out over. So a lens told to patch frames patched the
    scene, `scene_` rides in segment 6, and the next chunk's call assembled a
    prefix that had moved under it.

    Both halves are load-bearing and neither implies the other: the frames have
    to be *in* segment 9, and nothing wave 7 writes may reach segments 1..8.
    """

    def seed_chunks(self) -> None:
        """Two scenes, their beats, and a frame apiece — the wave-6 output.

        `frame_0001` is claimed through its beat (`evt_`, the film join) and
        `frame_0002` straight off the scene's own event list (`chr_`), because
        both are shapes the live store holds and neither may drop a picture.
        """
        scope = self.policy.scope.name
        for number, event in ((1, "chr_0001"), (2, "chr_0002")):
            self.store.write_node(
                cid=f"scene_{number:04d}", type="scene", wave="4",
                authored_by="scene_agent", run="run1", scope=scope,
                fields={"number": number, "events": [event]},
            )
        self.store.write_node(
            cid="beat_0001", type="beat", wave="5", authored_by="beat_agent",
            run="run1", scope=scope,
            fields={"scene_id": "scene_0001", "events": [{"evt_id": "evt_0001"}]},
        )
        self.store.write_node(
            cid="frame_0001", type="frame", wave="6", authored_by="frame_agent",
            run="run1", scope=scope,
            fields={"evt_id": "evt_0001", "shot": "wide", "composition": "the dock"},
        )
        self.store.write_node(
            cid="frame_0002", type="frame", wave="6", authored_by="frame_agent",
            run="run1", scope=scope,
            fields={"evt_id": "chr_0002", "shot": "close", "composition": "the ledger"},
        )

    @staticmethod
    def slice_of(user: str) -> str:
        """Segment 9 alone — the anchor at 9.5 sits between it and the ask."""
        body = user.split("# YOUR SLICE\n", 1)[-1]
        for boundary in ("\n# YOUR JOB, RESTATED", "\n# THE ASK"):
            body = body.split(boundary, 1)[0]
        return body

    @staticmethod
    def prefix_of(user: str) -> str:
        """Segments 2..8 — everything the fan-out hash is taken over."""
        return user.split("# YOUR SLICE\n", 1)[0]

    def patch(self, cid: str, value: str) -> str:
        return json.dumps(
            {"patches": [{"cid": cid, "field": "position", "value": value}],
             "has_more": False}
        )

    def test_two_chunk_calls_of_one_lens_assemble_one_prefix(self) -> None:
        self.seed_chunks()
        order = ["frame_0001", "frame_0002"]
        runner = self.runner(lambda n, user: self.patch(order[n - 1], "left"))

        report = self.run_async(runner.run_agent(AGENTS["blocking_agent"]))

        self.assertEqual([call.target for call in report.calls],
                         ["scene_0001", "scene_0002"])
        self.assertEqual(len({call.prefix_hash for call in report.calls}), 1)

    def test_the_chunks_frames_ride_at_segment_nine_and_never_above_it(self) -> None:
        self.seed_chunks()
        order = ["frame_0001", "frame_0002"]
        runner = self.runner(lambda n, user: self.patch(order[n - 1], "left"))

        self.run_async(runner.run_agent(AGENTS["blocking_agent"]))

        first, second = (user for _, user in self.client.prompts)
        # Each call is handed its own chunk's frame, whole.
        self.assertIn("frame_0001", self.slice_of(first))
        self.assertIn("the dock", self.slice_of(first))
        self.assertIn("frame_0002", self.slice_of(second))
        self.assertIn("the ledger", self.slice_of(second))
        # And only its own **to patch**. `blocking_agent` also gets the previous
        # chunk's boundary frame, under its own heading, and the ownership is
        # spelled out there — see TestChunkHandoff.
        self.assertNotIn("frame_0002", self.slice_of(first))
        self.assertIn("THIS CHUNK'S FRAMES", self.slice_of(second))
        first_tour = self.slice_of(first).split("## SHOT TOUR", 1)[-1]
        first_tour = first_tour.split("frame_0001\n", 1)[0]
        self.assertIn("SHOT TOUR — camera path, read this first", self.slice_of(first))
        self.assertIn("frame_0001", first_tour)
        self.assertIn("wide", first_tour)
        self.assertNotIn("frame_0002", first_tour)
        second_tour = self.slice_of(second).split("## SHOT TOUR", 1)[-1]
        second_tour = second_tour.split("THE CHUNK BEFORE YOURS", 1)[0]
        self.assertIn("frame_0002", second_tour)
        self.assertIn("close", second_tour)
        self.assertNotIn("frame_0001", second_tour)
        self.assertIn(
            "frame_0001", self.slice_of(second).split("THE CHUNK BEFORE YOURS")[-1]
        )
        self.assertNotIn(
            "frame_0001", self.slice_of(second).split("THE CHUNK BEFORE YOURS")[0]
        )
        # Nothing above segment 9 mentions a frame, which is the whole of why
        # the two prefixes above can be equal.
        for user in (first, second):
            self.assertNotIn("frame_0001", self.prefix_of(user))
            self.assertNotIn("frame_0002", self.prefix_of(user))
        self.assertEqual(self.prefix_of(first), self.prefix_of(second))

    def test_shot_tour_grounds_each_view_in_the_place_wrap(self) -> None:
        """The agent has to see the environment the camera faces, not hunt for it."""
        scope = self.policy.scope.name
        self.store.write_node(
            cid="loc_chandlers_shop", type="loc", wave="2",
            authored_by="location_agent", run="run1", scope=scope,
            fields={
                "orbital": {
                    "240": "The alley side, narrow and shadowed, with the external stair."
                }
            },
        )
        self.store.write_node(
            cid="scene_0001", type="scene", wave="4",
            authored_by="scene_agent", run="run1", scope=scope,
            fields={"number": 1, "events": ["chr_0001"]},
        )
        self.store.write_node(
            cid="beat_0001", type="beat", wave="5", authored_by="beat_agent",
            run="run1", scope=scope,
            fields={"scene_id": "scene_0001", "events": [{"evt_id": "evt_0001"}]},
        )
        self.store.write_node(
            cid="frame_0001", type="frame", wave="6", authored_by="frame_agent",
            run="run1", scope=scope,
            fields={
                "evt_id": "evt_0001",
                "location": "loc_chandlers_shop",
                "view": "orb_240",
                "shot": "wide",
                "composition": "the alley stair",
            },
        )
        runner = self.runner(lambda n, user: self.patch("frame_0001", "left"))
        self.run_async(runner.run_agent(AGENTS["blocking_agent"]))
        tour = self.slice_of(self.client.prompts[0][1]).split("## SHOT TOUR", 1)[-1]
        tour = tour.split("frame_0001\n", 1)[0]
        self.assertIn("orb_240", tour)
        self.assertIn("wrap:", tour)
        self.assertIn("external stair", tour)

    def test_a_chunk_wave_six_composed_nothing_for_says_so(self) -> None:
        """An empty join is a sentence, not an absence — see registries.py."""
        self.seed_chunks()
        self.store.write_node(
            cid="scene_0003", type="scene", wave="4", authored_by="scene_agent",
            run="run1", scope=self.policy.scope.name,
            fields={"number": 3, "events": ["chr_0003"]},
        )
        runner = self.runner(lambda n, user: json.dumps({"patches": [], "has_more": False}))

        self.run_async(runner.run_agent(AGENTS["blocking_agent"]))

        third = self.client.prompts[2][1]
        self.assertIn("THIS CHUNK'S FRAMES — none", self.slice_of(third))

    def test_a_lens_may_not_patch_the_chunk_it_fans_out_over(self) -> None:
        """`scene_` rides in segment 6; a patch onto it moves every sibling's prefix."""
        self.seed_chunks()
        runner = self.runner(lambda n, user: self.patch("scene_0001", "left"))

        report = self.run_async(runner.run_agent(AGENTS["blocking_agent"]))

        self.assertNotIn("position", self.store.node("scene_0001").fields)
        self.assertTrue(any("nodes only" in problem for problem in report.problems))
        # The refusal is what keeps this true: nothing wave 7 wrote reached a
        # registry, so both calls still hash the same prefix.
        self.assertEqual(len({call.prefix_hash for call in report.calls}), 1)

    def test_the_assertion_still_fires_when_a_prefix_genuinely_moves(self) -> None:
        """The guard above must not have made behaviour 2 unreachable."""

        class Tampered(WaveRunner):
            calls = 0

            def _payload(self, spec, target, ask):
                payload = super()._payload(spec, target, ask)
                Tampered.calls += 1
                if Tampered.calls > 1:
                    return dataclasses.replace(payload, prefix_hash="deadbeefdeadbeef")
                return payload

        self.seed_chunks()
        runner = self.runner(
            lambda n, user: self.patch("frame_0001", "left"), cls=Tampered
        )

        with self.assertRaises(PrefixMismatch) as caught:
            self.run_async(runner.run_agent(AGENTS["blocking_agent"]))
        self.assertIn("scene_0002", str(caught.exception))


# --------------------------------------------------------------------------- #
# 4c · Wave 7 — the chunk handoff, and which lens waits for which
# --------------------------------------------------------------------------- #

class TestChunkHandoff(RunnerTestCase):
    """Field ownership answers who may write; data dependency answers when.

    Wave 7 patches three disjoint fields (position/bearing, light/weather, sound).
    P10 removed `state_tracker_agent`; appearance continuity is derived via
    `state_.cause` / `applies` → `applies_over` → `chr_`. Blocking still gets a
    boundary-frame handoff; atmosphere and sfx remain pure-parallel.
    """

    def seed(self, chunks: int = 3) -> None:
        """One scene per chunk, one frame apiece, in delivery order."""
        scope = self.policy.scope.name
        for number in range(1, chunks + 1):
            self.store.write_node(
                cid=f"scene_{number:04d}", type="scene", wave="4",
                authored_by="scene_agent", run="run1", scope=scope,
                fields={"number": number, "events": [f"chr_{number:04d}"]},
            )
            self.store.write_node(
                cid=f"frame_{number:04d}", type="frame", wave="6",
                authored_by="frame_agent", run="run1", scope=scope,
                fields={"evt_id": f"chr_{number:04d}", "shot": "wide"},
            )

    @staticmethod
    def slice_of(user: str) -> str:
        body = user.split("# YOUR SLICE\n", 1)[-1]
        for boundary in ("\n# YOUR JOB, RESTATED", "\n# THE ASK"):
            body = body.split(boundary, 1)[0]
        return body

    def patcher(self, field: str, value):
        """A responder that patches this call's own chunk's frame."""
        def responder(n, user):
            body = self.slice_of(user)
            frames = [
                cid for cid in ("frame_0001", "frame_0002", "frame_0003")
                if cid in body.split("THE CHUNK BEFORE YOURS")[0]
            ]
            return json.dumps(
                {"patches": [{"cid": cid, "field": field, "value": value}
                             for cid in frames],
                 "has_more": False}
            )
        return responder

    # ---- P10: state_tracker removed --------------------------------------

    def test_state_tracker_is_no_longer_on_the_roster(self) -> None:
        """Appearance continuity is a graph walk (state → chr), not a chained lens."""
        self.assertNotIn("state_tracker_agent", AGENTS)
        self.assertNotIn("exit_state", {s.chunk_handoff for s in AGENTS.values()})

    # ---- the boundary-frame lens ----------------------------------------

    def test_blocking_gets_the_boundary_frame_and_stays_parallel(self) -> None:
        """Wave 6 wrote every frame before wave 7 opened, so this costs nothing."""
        self.seed()
        runner = self.runner(self.patcher("position", "frame-left"))

        self.run_async(runner.run_agent(AGENTS["blocking_agent"]))

        # Primed, then the rest went out together: the handoff serialises nothing.
        self.assertEqual(self.client.peak_while_priming, 1)
        self.assertGreater(self.client.peak, 1)
        second = self.slice_of(self.client.prompts[1][1])
        self.assertIn("THE CHUNK BEFORE YOURS", second)

    def test_the_boundary_frame_is_shown_as_wave_six_composed_it(self) -> None:
        """Its `position` is being written right now by a call this one cannot see.

        Carrying it would make one chunk's slice depend on which other chunk
        answered first — an agent told it is blind to its siblings, handed a
        partial view of exactly their output.
        """
        self.seed()
        self.store.patch_field(
            "frame_0001", "position", "already patched", author="blocking_agent",
            run="run1", kind="write",
        )
        runner = self.runner(self.patcher("position", "frame-left"))

        self.run_async(runner.run_agent(AGENTS["blocking_agent"]))

        for _, user in self.client.prompts:
            self.assertNotIn("already patched", self.slice_of(user))

    # ---- the two that are handed nothing ---------------------------------

    def test_the_parallel_lenses_are_handed_nothing_and_say_nothing(self) -> None:
        """`continuity_from` is gone rather than left as a field to guess at."""
        for name in ("sfx_agent", "atmosphere_agent"):
            with self.subTest(agent=name):
                self.setUp()
                self.seed()
                field = AGENTS[name].patch_fields[0]
                runner = self.runner(self.patcher(field, "as written"))
                self.run_async(runner.run_agent(AGENTS[name]))
                for _, user in self.client.prompts:
                    self.assertNotIn("THE CHUNK BEFORE YOURS", self.slice_of(user))

    def test_wave_seven_runs_three_parallel_lenses(self) -> None:
        """P10: three patch lenses, all parallel — no chained state_tracker."""
        self.seed()
        runner = self.runner(self.patcher("position", "frame-left"))

        report = self.run_async(runner.run_wave("7"))

        self.assertEqual(len(report.agents), 3)
        self.assertEqual(
            sorted(a.agent for a in report.agents),
            ["atmosphere_agent", "blocking_agent", "sfx_agent"],
        )
        # Nine calls: three lenses, three chunks each, one call per chunk.
        self.assertEqual(sum(len(a.calls) for a in report.agents), 9)
        self.assertGreater(self.client.peak, 1)
        for agent in report.agents:
            with self.subTest(agent=agent.agent):
                self.assertEqual(len({c.prefix_hash for c in agent.calls}), 1)


# --------------------------------------------------------------------------- #
# 4d · The working set — the ids in a slice, resolved into objects
# --------------------------------------------------------------------------- #

class TestWorkingSet(RunnerTestCase):
    """A slice named its material and never resolved it.

    `frame_agent`'s role prompt promised segment 9 held "its events in order,
    and for each one its beat, its `mov_`, its `dlg_` and `dlgx_` ids". The
    segment held the `scene_` record and its id lists; the objects behind those
    ids sat in segments 5 and 6, a hundred and forty thousand characters
    earlier. The agent could reach them and had to go and get them, on every
    call, while composing.

    Three properties, and the third is the one that could silently cost the run:
    the resolved objects are **there**, they are only what the slice **names**,
    and they are at segment 9 — so a fan-out's prefix is still one hash.
    """

    def seed_scene(self) -> None:
        """One scene and the material it names, plus material it does not.

        `chr_0002`, `mov_chr_0002_0001` and `dlg_0009` belong to a scene this
        call was not handed. They are in the store, in the registries, and they
        must not be in this call's working set — a join that reached them would
        be a search.
        """
        scope = self.policy.scope.name
        self.seed_cast("ren", "sett")
        write = self.store.write_node
        write(cid="scene_0001", type="scene", wave="4", authored_by="scene_agent",
              run="run1", scope=scope,
              fields={"number": 1, "events": ["chr_0001"],
                      "cast_present": ["cast_ren"], "dialogue": ["dlg_0001"],
                      "location": "loc_dock"})
        write(cid="scene_0002", type="scene", wave="4", authored_by="scene_agent",
              run="run1", scope=scope,
              fields={"number": 2, "events": ["chr_0002"], "dialogue": ["dlg_0009"]})
        write(cid="chr_0001", type="chr", wave="3", authored_by="chrono_agent",
              run="run1", fields={"lane": "lane_1"},
              body="cast_ren watches the lantern gutter out")
        write(cid="chr_0002", type="chr", wave="3", authored_by="chrono_agent",
              run="run1", fields={"lane": "lane_1"}, body="another scene entirely")
        write(cid="dlg_0001", type="dlg", wave="2.5", authored_by="dialogue_agent",
              run="run1", fields={"speaker": "cast_ren", "line": "Get off my dock"})
        write(cid="dlg_0009", type="dlg", wave="2.5", authored_by="dialogue_agent",
              run="run1", fields={"speaker": "cast_sett", "line": "a later line"})
        # Owned by the chr_ it was authored against — the reverse hop.
        write(cid="mov_chr_0001_0001", type="mov", wave="3.5",
              authored_by="movement_action_agent", run="run1",
              fields={"chr_events": ["chr_0001"], "kind": "traversal",
                      "description": "she turns from the water"})
        write(cid="mov_chr_0002_0001", type="mov", wave="3.5",
              authored_by="movement_action_agent", run="run1",
              fields={"chr_events": ["chr_0002"], "kind": "traversal",
                      "description": "a motion in the scene next door"})
        # Owned by the cast_ it belongs to — the same hop, one namespace over.
        write(cid="state_ren_oilskin", type="state", wave="3.5",
              authored_by="states_agent", run="run1",
              fields={"cast_id": "cast_ren", "wardrobe": {"top": "oilskin"}})
        write(cid="state_sett_dry", type="state", wave="3.5",
              authored_by="states_agent", run="run1",
              fields={"cast_id": "cast_sett", "wardrobe": {"top": "wool"}})
        write(cid="loc_dock", type="loc", wave="2", authored_by="location_agent",
              run="run1", fields={"name": "The dock", "scale": "open ground"})
        # Beats hang off their scene. `beat_0002` is the neighbouring scene's.
        write(cid="beat_0001", type="beat", wave="5", authored_by="beat_agent",
              run="run1", scope=scope,
              fields={"scene_id": "scene_0001", "intent": "she is found out",
                      "events": [{"evt_id": "evt_beat_0001_0001"}]})
        write(cid="beat_0002", type="beat", wave="5", authored_by="beat_agent",
              run="run1", scope=scope,
              fields={"scene_id": "scene_0002", "intent": "elsewhere"})

    @staticmethod
    def slice_of(user: str) -> str:
        return user.split("# YOUR SLICE\n", 1)[-1].split("\n# THE ASK", 1)[0]

    @staticmethod
    def prefix_of(user: str) -> str:
        """Segments 2..8 — everything the fan-out hash is taken over."""
        return user.split("# YOUR SLICE\n", 1)[0]

    def frame_slices(self) -> list[str]:
        self.seed_scene()
        runner = self.runner(lambda n, user: answer([{"cid": f"frame_scene_000{n}_0001"}]))
        self.run_async(runner.run_agent(AGENTS["frame_agent"]))
        return [self.slice_of(user) for _, user in self.client.prompts]

    def test_the_ids_the_slice_names_arrive_resolved_beside_it(self) -> None:
        first = self.frame_slices()[0]
        self.assertIn("## YOUR WORKING SET", first)
        # The beat hanging off this scene, and what it is about — not just its id.
        self.assertIn("she is found out", first)
        # The motion the scene's event samples, reached by the ownership hop.
        self.assertIn("she turns from the water", first)
        # The line the scene delivers, and the wardrobe its cast can be in.
        self.assertIn("Get off my dock", first)
        self.assertIn("oilskin", first)
        # And the place, resolved rather than named.
        self.assertIn("The dock", first)

    def test_a_join_is_not_a_search(self) -> None:
        """Only what this slice names. The scene next door is not in it."""
        first = self.frame_slices()[0]
        self.assertNotIn("elsewhere", first)
        self.assertNotIn("a motion in the scene next door", first)
        self.assertNotIn("a later line", first)
        # `state_sett_dry` belongs to a `cast_` this scene does not carry, and
        # `states_agent` wrote it against nothing else in the working set.
        self.assertNotIn("wool", first)

    def test_the_working_set_rides_at_segment_nine_and_never_above_it(self) -> None:
        """The property that fails silently: a moving prefix costs the bill only."""
        self.seed_scene()
        runner = self.runner(lambda n, user: answer([{"cid": f"frame_scene_000{n}_0001"}]))

        report = self.run_async(runner.run_agent(AGENTS["frame_agent"]))

        first, second = (user for _, user in self.client.prompts)
        self.assertNotEqual(self.slice_of(first), self.slice_of(second))
        self.assertNotIn("## YOUR WORKING SET", self.prefix_of(first))
        self.assertEqual(self.prefix_of(first), self.prefix_of(second))
        self.assertEqual(len({call.prefix_hash for call in report.calls}), 1)

    def test_an_id_no_node_declares_is_reported_and_never_invented(self) -> None:
        """The 291 nested `evt_` objects, and the zero `evt_` nodes beside them."""
        first = self.frame_slices()[0]
        self.assertIn("## NAMED AND NOT DECLARED", first)
        self.assertIn("evt_beat_0001_0001", first)

    def test_the_agent_s_own_load_bearing_column_is_the_bound(self) -> None:
        """Context Assembly §2's column, made operative rather than advisory.

        `blocking_agent` is load-bearing on `frame_`, `mov_`, `loc_` and the
        source. Its chunk names a `cast_` and a `dlg_` as well, and neither is
        on its list, so neither is resolved for it — the registries above still
        carry both.
        """
        self.seed_scene()
        self.store.write_node(
            cid="frame_scene_0001_0001", type="frame", wave="6",
            authored_by="frame_agent", run="run1", scope=self.policy.scope.name,
            fields={"evt_id": "chr_0001", "shot": "wide"},
        )
        runner = self.runner(lambda n, user: json.dumps({"patches": [], "has_more": False}))

        self.run_async(runner.run_agent(AGENTS["blocking_agent"]))

        first = self.slice_of(self.client.prompts[0][1])
        self.assertIn("she turns from the water", first)     # mov_, on the list
        self.assertIn("The dock", first)                     # loc_, on the list
        self.assertNotIn("Get off my dock", first)           # dlg_, not on it
        self.assertNotIn("oilskin", first)                   # state_, not on it

    def test_waves_below_five_are_handed_their_subject_and_nothing_more(self) -> None:
        """`arc_agent`'s prompt promises "one `cast_` id", and that is what arrives."""
        self.seed_scene()
        runner = self.runner(lambda n, user: answer([{"cid": f"arc_{n}"}]))

        self.run_async(runner.run_agent(AGENTS["arc_agent"]))

        for _, user in self.client.prompts:
            self.assertNotIn("## YOUR WORKING SET", self.slice_of(user))


# --------------------------------------------------------------------------- #
# 4b · Audit versus content
# --------------------------------------------------------------------------- #

class TestAuditFields(RunnerTestCase):
    """An agent's arithmetic about its own sweep never reaches another agent.

    `chrono_agent` states `grain_check` and `sweep_close` so its own grain drift
    is computable at the moment it happens — the run that forced the field went
    from 9.4 to 36.9 rows per event under a prompt that already forbade drifting,
    because nothing made it divide. The figures have to be stated. They also have
    to stop there: `chr_` nodes render field by field into segment 5 of every
    call from wave 3.2 on and into segment 9 of every working set, so a dozen
    audit strings would be a dozen inert strings in four hundred and seventy-five
    payloads.

    The property that fails silently is the second half of the rule. Withholding
    too much looks exactly like an agent that never wrote the field, so the last
    two tests are the ones worth having: an undeclared field renders, and the
    values are in the store byte for byte.
    """

    #: Written the way `agent_prompts/examples/chrono_agent.json` writes them.
    GRAIN_CHECK = "at r0002 · 14.1 rows/event since r0001, 13.6 over r0001-r0002; grain held"
    SWEEP_CLOSE = "last row examined r0004 · 2 events · 14.1 against 15.2 · 0 rows unclaimed"

    @property
    def FIELDS(self) -> dict:
        """The `chr_` node's fields exactly as the agent wrote them.

        Held as one object so that the read-back below can compare the whole of
        it, in order, rather than three values a rule could have reordered or
        re-encoded on the way past.
        """
        return {
            "lane": "lane_1",
            "grain_check": self.GRAIN_CHECK,
            "sweep_close": self.SWEEP_CLOSE,
            # Nobody declared this one. It is shaped like a self-check and
            # named like a finding about the story, and it must render.
            "continuity_check": "the lantern is already out here",
            # Declared by its own name, with nothing edited anywhere.
            "audit_rows": "1503 rows examined, 0 skipped",
        }

    def seed(self) -> None:
        """One indexed event, carrying every kind of field the rule sorts.

        `beat_agent` is the reader under test because it meets the node twice:
        `chr_` rides in the wave-3 registries at segment 5 of its prefix, and it
        is on the agent's own load-bearing list, so it is joined into the working
        set at segment 9 as well. A rule applied at one of those and not the
        other is the failure this class exists to catch.
        """
        write = self.store.write_node
        write(cid="scene_0001", type="scene", wave="4", authored_by="scene_agent",
              run="run1", scope=self.policy.scope.name,
              fields={"number": 1, "events": ["chr_0001"]})
        write(
            cid="chr_0001", type="chr", wave="3", authored_by="chrono_agent",
            run="run1", fields=self.FIELDS,
            body="cast_ren watches the lantern gutter out",
        )

    def payloads(self) -> list[str]:
        self.seed()
        runner = self.runner(
            lambda n, user: answer([{"cid": "beat_scene_0001_0001"}])
        )
        self.run_async(runner.run_agent(AGENTS["beat_agent"]))
        return [user for _, user in self.client.prompts]

    @staticmethod
    def rendered(user: str) -> str:
        """The payload with the withheld-names note taken out.

        The note names the fields it withheld, on purpose — that is what makes
        the omission legible rather than silent — so a test for *the field never
        appearing* has to read the payload without it. Its own contents are
        asserted separately below.
        """
        return "\n".join(
            line for line in user.split("\n")
            if "withheld from this payload" not in line
        )

    def test_no_audit_field_reaches_a_downstream_payload(self) -> None:
        """Not the registries at segment 5, not the working set at segment 9."""
        for user in self.payloads():
            body = self.rendered(user)
            self.assertNotIn(self.GRAIN_CHECK, body)
            self.assertNotIn(self.SWEEP_CLOSE, body)
            self.assertNotIn("grain_check", body)
            self.assertNotIn("sweep_close", body)
            self.assertNotIn("1503 rows examined", body)

    def test_the_marker_needs_no_filter_edited_anywhere(self) -> None:
        """`audit_rows` was never registered. It is withheld on its name alone."""
        self.assertTrue(canon.is_audit_field("audit_rows"))
        self.assertNotIn("audit_rows", canon.AUDIT_FIELDS)
        for user in self.payloads():
            self.assertNotIn("audit_rows", self.rendered(user))

    def test_the_node_and_its_content_fields_are_untouched(self) -> None:
        """Withholding a field is not dropping a node or shortening a registry."""
        first = self.payloads()[0]
        self.assertIn("chr_0001", first)
        self.assertIn("lane_1", first)
        self.assertIn("cast_ren watches the lantern gutter out", first)

    def test_a_field_nobody_declared_still_renders(self) -> None:
        """The failure this rule must not have, asserted directly.

        `continuity_check` ends in `_check` and reads like a self-audit. It was
        never declared as one, so it is content, and content renders. A pattern
        over field names would have eaten it and the loss would have looked
        exactly like an agent that never emitted it.
        """
        self.assertFalse(canon.is_audit_field("continuity_check"))
        first = self.payloads()[0]
        self.assertIn("the lantern is already out here", first)

    def test_the_payload_says_what_it_withheld_and_names_it(self) -> None:
        """Legible in the artifact, not a silent omission a reader has to infer."""
        first = self.payloads()[0]
        note = [line for line in first.split("\n") if "withheld from this payload" in line]
        self.assertEqual(len(note), 1)
        self.assertIn("grain_check", note[0])
        self.assertIn("sweep_close", note[0])
        self.assertIn("audit_rows", note[0])
        self.assertNotIn("continuity_check", note[0])

    def test_the_store_holds_them_verbatim(self) -> None:
        """Withheld from a payload is not withheld from the graph.

        Compared as the whole object and in the agent's own key order, and read
        back **after** the downstream payloads have been rendered: the rule lives
        in the renderers, so a filter that ever migrated into the write path
        would delete the grain profile with every payload test still green.
        """
        self.payloads()
        node = self.store.node("chr_0001")
        self.assertEqual(node.fields, self.FIELDS)
        self.assertEqual(list(node.fields), list(self.FIELDS))
        self.assertEqual(node.body, "cast_ren watches the lantern gutter out")

    def test_the_document_map_renders_them(self) -> None:
        """The map is the store rendered for a person, and a person is the reader.

        `store/projection.py` states that it never chooses; the grain profile is
        the whole reason these figures exist, and the map is where somebody sees
        it without opening the database.
        """
        from storyatom.store.projection import project_node

        self.seed()
        page = project_node(self.store.node("chr_0001"), self.store)
        self.assertIn(self.GRAIN_CHECK, page)
        self.assertIn(self.SWEEP_CLOSE, page)


# --------------------------------------------------------------------------- #
# 5 · Gates
# --------------------------------------------------------------------------- #

class TestGates(RunnerTestCase):

    def test_a_gate_halts_the_run_and_writes_its_payload(self) -> None:
        runner = self.runner(
            lambda n, user: answer([{"cid": f"aes_{n}", "note": "declared"}]),
            gate_waves=("1",),
        )

        report = self.run_async(runner.run(["1", "2"]))

        self.assertEqual(report.stopped_at, "1")
        self.assertEqual([wave.wave for wave in report.waves], ["1"])
        self.assertIsNotNone(report.waves[0].gate)
        # Wave 2 never ran, so nothing was asked of the cast agent.
        self.assertFalse(any("cast_agent" in user for _, user in self.client.prompts))

        path = self.tmp / "gates" / "1.json"
        self.assertTrue(path.is_file())
        stored = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(stored["wave"], "1")
        self.assertFalse(stored["resumed"])
        self.assertEqual(len(stored["new_nodes"]), 5)
        self.assertIn("declared", stored["new_nodes"][0])
        # With `assistant.gate_report` not yet importable the gate still opens,
        # and says in one sentence what it could not show.
        self.assertTrue(stored["report"] is not None or stored["report_error"])
        self.assertTrue((self.tmp / "gates" / "1.md").is_file())

    def test_the_gate_shows_unclaimed_source_and_dangling_references(self) -> None:
        node = {"cid": "chr_0001", "extent": "(r0001-r0001)", "who": "cast_nobody"}
        runner = self.runner(lambda n, user: answer([node]), gate_waves=("3",))

        report = self.run_async(runner.run(["3"]))
        gate = report.waves[0].gate

        self.assertTrue(any(item.cid == "cast_nobody" for item in gate.dangling))
        self.assertTrue(gate.unclaimed)
        self.assertNotIn((1, 1), gate.unclaimed)   # row 1 is claimed by the extent
        self.assertIn("Unclaimed source", gate.render())

    def test_the_gate_carries_the_deferred_wave_2_references(self) -> None:
        """The join the two blind siblings could not do for themselves.

        `cast_agent` writes where a crowd stands and `location_agent` writes the
        place, in calls that cannot see each other, so the crowd names the place
        rather than pointing at it. The gate is the first place both registries
        are whole, and this is where the reference becomes an id — in a report,
        never in the node.
        """
        def script(_n: int, user: str) -> str:
            if "# location_agent" in user:
                return answer([{
                    "cid": "loc_harbour",
                    "name": "the harbour",
                    "aliases": [{"expression": "the quay", "first_seen": "r0011"}],
                }])
            if "# cast_agent" in user:
                return answer([{
                    "cid": "crd_quay_morning",
                    "label": "the quay at the morning tide",
                    "place": {"expression": "the quay", "first_seen": "r0011"},
                }])
            return answer([])

        report = self.run_async(self.runner(script, gate_waves=("2",)).run(["2"]))
        gate = report.waves[0].gate

        joined = [ref for ref in gate.references if ref.source_cid == "crd_quay_morning"]
        self.assertEqual([ref.cid for ref in joined], ["loc_harbour"])
        self.assertIn("Deferred references", gate.render())
        self.assertIn("the quay", gate.render())
        # The node keeps what the agent wrote. The join is a reading of the
        # graph, not a repair of it.
        self.assertEqual(
            self.store.node("crd_quay_morning").fields["place"],
            {"expression": "the quay", "first_seen": "r0011"},
        )

    def test_a_resumed_gate_lets_the_next_run_through(self) -> None:
        script = lambda n, user: answer([{"cid": f"aes_{n}"}])
        runner = self.runner(script, gate_waves=("1",))
        self.run_async(runner.run(["1", "2"]))

        gates.resume(self.store, "1")
        self.assertTrue(gates.is_resumed(self.tmp, "1"))

        again = self.runner(script, gate_waves=("1",))
        report = self.run_async(again.run(["1", "2"]))

        self.assertEqual(report.stopped_at, "")
        self.assertEqual([wave.wave for wave in report.waves], ["1", "2"])

    def test_resuming_a_gate_that_never_opened_says_so(self) -> None:
        with self.assertRaises(FileNotFoundError):
            gates.resume(self.store, "3.5")


# --------------------------------------------------------------------------- #
# Artifacts and events
# --------------------------------------------------------------------------- #

class TestArtifactsAndEvents(RunnerTestCase):

    def test_every_call_leaves_a_prompt_an_output_and_a_usage_record(self) -> None:
        self.seed_cast("ren", "sett")
        runner = self.runner(lambda n, user: answer([{"cid": f"arc_{n}"}]))
        self.run_async(runner.run_agent(AGENTS["arc_agent"]))

        directory = self.tmp / "agents" / "wave_3.5" / "arc_agent"
        names = sorted(path.name for path in directory.iterdir())
        self.assertIn("prefix.md", names)
        for target in ("cast_ren", "cast_sett"):
            self.assertIn(f"{target}.prompt.md", names)
            self.assertIn(f"{target}.output.json", names)
            self.assertIn(f"{target}.usage.json", names)

        # Segments 1..8 are written once, because the assertion has just proved
        # they are identical; the per-call file carries what varied.
        prefix = (directory / "prefix.md").read_text(encoding="utf-8")
        call = (directory / "cast_ren.prompt.md").read_text(encoding="utf-8")
        self.assertIn("# SOURCE", prefix)
        self.assertNotIn("# SOURCE", call)
        self.assertIn("cast_ren", call)

    def test_one_target_is_one_set_of_files_and_nothing_overwrites_anything(self) -> None:
        """The slug is the target, because a target is asked exactly once.

        v1 wrote one filename per phase and every pass overwrote the one before
        it, so a reader concluded an agent had never been sent the context it was
        sent. The pass number that fixed that is gone with the loop, and what
        makes that safe is that no target gets a second call.
        """
        self.seed_cast("ren", "sett", "mar")
        runner = self.runner(lambda n, user: answer([{"cid": f"arc_{n}"}]))
        self.run_async(runner.run_agent(AGENTS["arc_agent"]))

        directory = self.tmp / "agents" / "wave_3.5" / "arc_agent"
        names = sorted(path.name for path in directory.iterdir() if path.suffix == ".json")
        self.assertEqual(
            names,
            ["cast_mar.output.json", "cast_mar.problems.json", "cast_mar.usage.json",
             "cast_ren.output.json", "cast_ren.problems.json", "cast_ren.usage.json",
             "cast_sett.output.json", "cast_sett.problems.json", "cast_sett.usage.json"],
        )

    def test_progress_events_report_the_shape_of_the_run(self) -> None:
        seen: list[dict] = []
        self.seed_cast("ren", "sett")
        runner = self.runner(
            lambda n, user: answer([{"cid": f"arc_{n}"}]), on_event=seen.append
        )
        self.run_async(runner.run(["3.5"]))

        kinds = [event["event"] for event in seen]
        self.assertEqual(kinds[0], "run.start")
        self.assertEqual(kinds[-1], "run.done")
        self.assertIn("wave.start", kinds)
        self.assertIn("agent.start", kinds)
        self.assertIn("call.start", kinds)
        self.assertIn("call.done", kinds)
        priming = [e for e in seen if e["event"] == "call.start" and e["priming"]]
        self.assertEqual(len(priming), 1)

    def test_the_roster_decides_whether_an_agent_runs_at_all(self) -> None:
        """`agents_for` is the dispatch view, and `run_agent` asks it by name.

        The roster resolves the exclusive wave-4 branch, the wave a trailer
        skips, and — where it declares one — a wave a freedom tier gates
        outright. A gated wave makes **no call**: an agent that ran and emitted
        nothing is indistinguishable from one that ran and drifted, and the
        emptiness of the namespace is the only way that tier can be checked.
        """
        gated = [spec for spec in AGENTS.values() if getattr(spec, "freedom_gated", False)]
        if not gated:
            self.skipTest("this roster gates no wave on the freedom tier")
        spec = gated[0]
        strict = resolve_policy("strict", "full-feature", project="harbour", run="run1")

        runner = self.runner(lambda n, user: answer([{"cid": "x_0001"}]), policy=strict)
        report = self.run_async(runner.run_agent(spec))

        self.assertEqual(self.client.attempts, 0)
        self.assertEqual(report.calls, [])
        self.assertTrue(report.notes)

    def test_a_scope_that_does_not_run_a_branch_makes_no_call_for_it(self) -> None:
        policy = resolve_policy("balanced", "comic", project="harbour", run="run1")
        runner = self.runner(lambda n, user: answer([{"cid": "scene_0001"}]), policy=policy)

        report = self.run_async(runner.run_agent(AGENTS["scene_agent"]))

        self.assertEqual(self.client.attempts, 0)
        self.assertTrue(any("not dispatched" in note for note in report.notes))

    def test_an_empty_fanout_container_is_reported_rather_than_invented(self) -> None:
        runner = self.runner(lambda n, user: answer())
        report = self.run_async(runner.run_agent(AGENTS["arc_agent"]))

        self.assertEqual(report.calls, [])
        self.assertEqual(self.client.attempts, 0)
        self.assertTrue(any("nothing is declared" in p for p in report.problems))


# --------------------------------------------------------------------------- #
# 6 · Diagnostics outlive the process that produced them
# --------------------------------------------------------------------------- #

class TestDiagnosticsSurvive(RunnerTestCase):
    """The problems a run records have to be readable after it dies.

    A live run over a 1,503-row episode recorded ninety-one problems across four
    agents at waves 3.2 to 6, then raised `PrefixMismatch` at wave 7 before
    anything printed them. `status.json` held `"problems": 2` — a count, and a
    stale one, because the run that would have updated it never returned. The
    per-call `output.json` files held what each agent *returned* and nothing
    about what the runner had said back. So the only copy of ninety-one
    diagnostic sentences was console output on a crashed process, and diagnosing
    the three defects underneath them meant paying for the pipeline twice.

    None of this is new information: every sentence tested here was already
    computed. What is tested is that it reaches disk before the thing that needs
    it happens.
    """

    #: A node object with no `cid`, which `agents.runner` reports and does not
    #: write. One problem per call, and the sentence is the agent's own.
    NAMELESS = {"note": "declared without an id"}

    def test_a_run_that_raises_leaves_the_earlier_waves_problems_on_disk(self) -> None:
        """Wave 1's diagnostics survive wave 2 dying on top of them.

        The wave-2 failure is a 400, which `llm.client` does not retry — so it
        comes out of `_parallel` as a raise, which is the shape a `PrefixMismatch`
        has and the shape that lost ninety-one messages in the live run.
        """
        def responder(n, user):
            if "cast_agent" in user:
                return LlmError("that request was malformed", status_code=400,
                                provider="fake")
            return answer([self.NAMELESS])

        runner = self.runner(responder)

        with self.assertRaises(LlmError):
            self.run_async(runner.run(["1", "2"]))

        document = json.loads(
            (self.tmp / "run_report.json").read_text(encoding="utf-8")
        )
        wave_one = next(w for w in document["waves"] if w["wave"] == "1")
        recorded = [
            problem for agent in wave_one["agents"] for problem in agent["problems"]
        ]
        # Five lenses at wave 1, each told the same thing about the same fault.
        self.assertEqual(len(recorded), 5)
        self.assertTrue(all("no usable `cid`" in problem for problem in recorded))
        self.assertEqual(
            sorted(agent["agent"] for agent in wave_one["agents"]),
            ["aesthetic_agent", "cultures_agent", "species_agent",
             "synopsis_agent", "visuals_agent"],
        )
        # And the wave it died in is in the file too, named, rather than the run
        # ending at the last wave that happened to finish.
        self.assertIn("2", [wave["wave"] for wave in document["waves"]])

    def test_the_run_report_is_written_before_the_run_is_over(self) -> None:
        """Written as the run goes, checked while it is still going.

        A file written only at the end is a file the crashing case never gets,
        which is the whole of this defect. The event hook fires mid-run, so it
        can read what is on disk at that moment.
        """
        seen: list[tuple[str, int, int]] = []

        def watch(event: dict) -> None:
            if event.get("event") != "wave.done":
                return
            path = self.tmp / "run_report.json"
            document = json.loads(path.read_text(encoding="utf-8"))
            seen.append((event["wave"], event["problems"], document["problem_count"]))

        runner = self.runner(lambda n, user: answer([self.NAMELESS]), on_event=watch)
        self.run_async(runner.run(["1", "2"]))

        # At each wave boundary the file already holds every problem the run has
        # recorded so far — the running total, not a total written at the end.
        # Asserted against the wave's own event rather than a literal, so a row
        # added to the roster does not make this test wrong about the mechanism.
        self.assertEqual([wave for wave, _, _ in seen], ["1", "2"])
        running = 0
        for _wave, this_wave, on_disk in seen:
            running += this_wave
            self.assertEqual(on_disk, running)
        self.assertGreater(running, 0)

    def test_the_per_call_problems_file_matches_what_the_report_carried(self) -> None:
        answered = [{"cid": "cast_Ren Smith"}, self.NAMELESS]
        runner = self.runner(lambda n, user: answer(answered))

        report = self.run_async(runner.run_agent(AGENTS["cast_agent"]))

        path = self.tmp / "agents" / "wave_2" / "cast_agent" / "main.problems.json"
        stored = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(stored["problems"], report.calls[0].problems)
        # Two faults in one answer: a malformed id that was stored anyway, and a
        # node with no id that could not be.
        self.assertEqual(len(stored["problems"]), 2)
        # Enough of the call to place the sentences without opening a second file,
        # and a pointer to the bytes they are about.
        self.assertEqual(stored["agent"], "cast_agent")
        self.assertIsNone(stored["target"])
        self.assertEqual(stored["output"], "main.output.json")
        self.assertEqual(stored["writes"], ["cast_Ren Smith"])

    def test_a_clean_call_still_writes_an_empty_problems_file(self) -> None:
        """Absent must not be able to mean either "clean" or "never recorded"."""
        runner = self.runner(lambda n, user: answer([{"cid": "cast_ren"}]))
        self.run_async(runner.run_agent(AGENTS["cast_agent"]))

        path = self.tmp / "agents" / "wave_2" / "cast_agent" / "main.problems.json"
        self.assertTrue(path.is_file())
        self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["problems"], [])

    def test_the_count_agrees_with_the_detail_it_points_at(self) -> None:
        """`problem_count` is what `status.json` records, totalled from the lists."""
        runner = self.runner(lambda n, user: answer([self.NAMELESS]))
        report = self.run_async(runner.run(["1"]))

        document = json.loads(
            (self.tmp / "run_report.json").read_text(encoding="utf-8")
        )
        listed = sum(
            len(wave["problems"]) + sum(len(a["problems"]) for a in wave["agents"])
            for wave in document["waves"]
        )
        self.assertEqual(document["problem_count"], listed)
        self.assertEqual(document["problem_count"], len(report.all_problems))
        self.assertEqual(document["format"], "storyatom.run_report/v1")
        self.assertEqual(document["project"], "harbour")
        self.assertEqual(document["run"], "run1")

    def test_a_call_that_recorded_nothing_is_not_repeated_in_the_run_report(self) -> None:
        """The run-level file is the problems; the per-call files are the whole set.

        Four hundred empty lists in here would bury the sixteen that are not, and
        the agent's `dir` says where the rest live.
        """
        def responder(n, user):
            # The priming call writes a malformed id — stored as written,
            # reported beside the write. The two calls behind it are clean.
            cid = "arc_Bad Id" if n == 1 else f"arc_named_{n}"
            return answer([{"cid": cid}])

        self.seed_cast("ren", "sett", "mar")
        runner = self.runner(responder)
        self.run_async(runner.run_agent(AGENTS["arc_agent"]))

        document = json.loads(
            (self.tmp / "run_report.json").read_text(encoding="utf-8")
        )
        arc = next(
            agent
            for wave in document["waves"]
            for agent in wave["agents"]
            if agent["agent"] == "arc_agent"
        )
        self.assertEqual(arc["calls"], 3)
        self.assertEqual(len(arc["by_call"]), 1)
        self.assertEqual(arc["dir"], "agents/wave_3.5/arc_agent")
        self.assertTrue(
            arc["by_call"][0]["problems_file"].endswith(".problems.json")
        )
        # All three calls still left their own file, clean ones included.
        directory = self.tmp / "agents" / "wave_3.5" / "arc_agent"
        self.assertEqual(len(list(directory.glob("*.problems.json"))), 3)

    def test_the_report_records_the_gate_a_run_stopped_at(self) -> None:
        runner = self.runner(
            lambda n, user: answer([{"cid": f"aes_{n}"}]), gate_waves=("1",)
        )
        self.run_async(runner.run(["1", "2"]))

        document = json.loads(
            (self.tmp / "run_report.json").read_text(encoding="utf-8")
        )
        self.assertEqual(document["stopped_at"], "1")
        self.assertTrue(document["waves"][0]["gate_path"].endswith("1.json"))

    def test_the_live_report_is_readable_after_the_run_raises(self) -> None:
        """`runner.report` is the object `run()` would have returned.

        The caller that catches the exception is the one that has to write the
        status file, and it cannot write a count it was never handed.
        """
        def responder(n, user):
            if "cast_agent" in user:
                return LlmError("that request was malformed", status_code=400,
                                provider="fake")
            return answer([self.NAMELESS])

        runner = self.runner(responder)
        with self.assertRaises(LlmError):
            self.run_async(runner.run(["1", "2"]))

        self.assertEqual(len(runner.report.all_problems), 5)
        self.assertEqual([wave.wave for wave in runner.report.waves], ["1", "2"])


# --------------------------------------------------------------------------- #
# One project, four media — §11's scope directory
# --------------------------------------------------------------------------- #

class TestScopedArtifacts(RunnerTestCase):
    """Where a per-medium run leaves its call artifacts.

    One project holds four cuts. Waves 3..8 run once per medium into it, so at
    those waves an agent is called four times — and until this layout existed all
    four wrote one `prefix.md`, one `main.output.json` and one `main.usage.json`,
    and only the last survived. A live run left wave 3's prompt carrying the
    feature-length grain directive while every `chr_` node in the store was
    comic. Nothing anywhere reported a file being replaced, which is why these
    tests are about paths and not about content.
    """

    def arc_dir(self, scope: str = "") -> Path:
        base = self.tmp / "agents" / "wave_3.5" / "arc_agent"
        return base / scope if scope else base

    def arc_run(self, scope: str | None) -> None:
        """One `arc_agent` fan-out over two `cast_` nodes, under this medium."""
        policy = resolve_policy(
            "balanced", scope or "full-feature", project="harbour", run="run1"
        )
        runner = self.runner(
            lambda n, user: answer([{"cid": f"arc_{n}"}]),
            policy=policy,
            declared_scope=scope,
        )
        self.run_async(runner.run_agent(AGENTS["arc_agent"]))

    def test_a_wave_the_medium_branches_at_writes_under_its_own_scope(self) -> None:
        self.seed_cast("ren", "sett")
        self.arc_run("comic")

        scoped = self.arc_dir("comic")
        self.assertTrue((scoped / "prefix.md").is_file())
        self.assertTrue((scoped / "cast_ren.output.json").is_file())
        # And nothing loose in the agent directory above it: a file there would
        # be a file the next medium overwrites.
        self.assertEqual(
            sorted(p.name for p in self.arc_dir().iterdir()), ["comic"]
        )

    def test_two_media_at_one_wave_do_not_land_on_one_path(self) -> None:
        """The whole fault, reproduced and then not reproduced.

        Two media, one project, one wave, one agent. Both fan-outs run to
        completion and afterwards both sets of artifacts are still readable —
        including the two prefixes, which differ because the resolved policy at
        segment 2.5 names the medium. That difference is exactly what was being
        destroyed: the prompt on disk described a cut other than the one whose
        nodes were in the store.
        """
        self.seed_cast("ren", "sett")
        self.arc_run("comic")
        self.arc_run("feature-length")

        comic = self.arc_dir("comic")
        feature = self.arc_dir("feature-length")
        for directory in (comic, feature):
            self.assertTrue((directory / "prefix.md").is_file())
            self.assertTrue((directory / "cast_ren.output.json").is_file())

        self.assertNotEqual(
            (comic / "prefix.md").read_text(encoding="utf-8"),
            (feature / "prefix.md").read_text(encoding="utf-8"),
        )
        written = {
            directory: {p.name for p in directory.iterdir()}
            for directory in (comic, feature)
        }
        self.assertEqual(written[comic], written[feature])   # same files
        self.assertNotEqual(comic, feature)                  # different places

    #: Every file one call leaves behind, which is what a medium loses when two
    #: media share a directory. `main` because `chrono_agent` has no fan-out: one
    #: call over the whole source, which is exactly the call the live run lost.
    CALL_FILES = (
        "prefix.md",
        "main.prompt.md",
        "main.output.json",
        "main.usage.json",
        "main.problems.json",
    )

    def chrono_dir(self, scope: str = "") -> Path:
        base = self.tmp / "agents" / "wave_3" / "chrono_agent"
        return base / scope if scope else base

    def chrono_run(self, scope: str, responder) -> None:
        """The wave-3 index, for one medium, with the call stubbed."""
        policy = resolve_policy("balanced", scope, project="harbour", run="run1")
        runner = self.runner(responder, policy=policy, declared_scope=scope)
        self.run_async(runner.run_agent(AGENTS["chrono_agent"]))

    def test_two_media_leave_five_whole_artifact_sets_at_the_faulting_wave(self) -> None:
        """The live fault, driven end to end and then absent — for no tokens.

        `agents/wave_3/chrono_agent/` is the directory the run actually lost.
        Four media wrote `prefix.md`, `main.prompt.md`, `main.output.json`,
        `main.usage.json` and `main.problems.json` there and one set survived —
        and because `_write_artifacts` writes `prefix.md` only when none exists,
        the surviving prompt was the *first* medium's while the surviving nodes
        were the *last* medium's. Nothing reported either.

        So: two media, one project, one wave, and afterwards **all ten files**
        are readable and every pair differs. The differences are the ones a
        person tuning a per-scope prompt needs — the grain directive at segment
        2.5, the prefix hash the call asserted, what the agent answered, what the
        call cost, and what the runner said back about it. The comic call is
        clean and the feature-length one names a malformed id, so even the
        diagnostics of one medium cannot be read as the other's.
        """
        self.chrono_run(
            "comic",
            lambda n, user: answer(
                [{"cid": "chr_0001", "grain": "one legible panel moment"}]
            ),
        )
        self.chrono_run(
            "feature-length",
            lambda n, user: answer([
                {"cid": "chr_0001", "grain": "one event that advances a thread"},
                {"cid": "chr_0002 loose", "grain": "one event that discloses"},
            ]),
        )

        comic = self.chrono_dir("comic")
        feature = self.chrono_dir("feature-length")

        # Both complete, both at once.
        for directory in (comic, feature):
            self.assertEqual(
                sorted(path.name for path in directory.iterdir()),
                sorted(self.CALL_FILES),
                f"{directory.name} is missing one of the five files a call leaves",
            )
        # And every one of the five is this medium's own.
        for name in self.CALL_FILES:
            self.assertNotEqual(
                (comic / name).read_text(encoding="utf-8"),
                (feature / name).read_text(encoding="utf-8"),
                f"{name} is identical across two media — one has overwritten the other",
            )

        # The prompt on disk describes the medium whose nodes are in the store,
        # which is the sentence the live run could not say.
        self.assertIn("comic", (comic / "prefix.md").read_text(encoding="utf-8"))
        self.assertIn(
            "feature-length", (feature / "prefix.md").read_text(encoding="utf-8")
        )
        # One medium's problem is not filed against the other's call.
        def problems(directory: Path) -> list[str]:
            document = json.loads(
                (directory / "main.problems.json").read_text(encoding="utf-8")
            )
            return document["problems"]

        self.assertEqual(problems(comic), [])
        self.assertTrue(
            any("chr_0002 loose" in problem for problem in problems(feature))
        )
        # Nothing loose above them: a file there is a file the next medium takes.
        self.assertEqual(
            sorted(path.name for path in self.chrono_dir().iterdir()),
            ["comic", "feature-length"],
        )

    def test_a_shared_wave_stays_unscoped_even_under_a_declared_scope(self) -> None:
        """Waves 1, 2 and 2.5 make one call for every medium, and say so.

        A scope directory here would claim four calls happened where one did,
        and would split the shared spine four ways in the reading — which is the
        thing that makes running the spine once worth doing.
        """
        runner = self.runner(
            lambda n, user: answer([{"cid": f"aes_{n}"}]), declared_scope="comic"
        )
        self.run_async(runner.run_agent(AGENTS["aesthetic_agent"]))

        directory = self.tmp / "agents" / "wave_1" / "aesthetic_agent"
        self.assertTrue((directory / "prefix.md").is_file())
        self.assertEqual([p for p in directory.iterdir() if p.is_dir()], [])

    def shared_tree(self, declared_scope: str | None) -> dict[str, bytes]:
        """Every shared-wave agent, run into a sandbox of its own, as bytes on disk.

        One policy for both runs — `comic` either way — so the only thing that
        differs between the two trees is whether the invocation *declared* the
        medium. Anything that then differs is the path change perturbing a
        payload, which is the thing that must not have happened.

        The responder is keyed on the agent's own mint namespace and on the call
        ordinal rather than on anything the loop schedules, so two runs of the
        same roster produce the same store and therefore the same payloads.
        """
        tmp = Path(tempfile.mkdtemp(prefix="storyatom-shared-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        store = Store(tmp / "store.db", "harbour")
        self.addCleanup(store.close)
        policy = resolve_policy("balanced", "comic", project="harbour", run="run1")

        specs = [
            spec
            for wave in SCOPE_SHARED_WAVES
            for spec in AGENTS.values()
            if spec.wave == wave
        ]
        self.assertTrue(specs)
        for spec in specs:
            def responder(n, user, prefix=spec.namespaces[0]):
                # Call 1 is the roster where there is one, and the only call
                # where there is not. Everything after it declares nothing, so
                # the fan-out is real and the store stays deterministic.
                if n == 1:
                    return answer(
                        [{"cid": f"{prefix}0001"}, {"cid": f"{prefix}0002"}]
                    )
                return answer([])

            runner = WaveRunner(
                store=store,
                grid=self.grid,
                policy=policy,
                client_pool=FakePool(FakeClient(responder)),
                prompts=self.prompts,
                declared_scope=declared_scope,
            )
            self.run_async(runner.run_agent(spec))

        return {
            str(path.relative_to(tmp)).replace("\\", "/"): path.read_bytes()
            for path in sorted((tmp / "agents").rglob("*"))
            if path.is_file()
        }

    def test_the_shared_half_writes_the_same_bytes_to_the_same_paths(self) -> None:
        """Waves 1, 2 and 2.5 did not move, and nothing they send changed.

        The shared spine is run once and every medium is built on it, so the
        payloads at these waves are also what the prompt cache is warmed with.
        A path change that perturbed a single byte here would cost the cache and
        would mean the shared half had quietly become per-medium after all. So
        the whole tree is compared: the same relative paths, and the same bytes
        at each of them, with a scope declared and without one.
        """
        unscoped = self.shared_tree(None)
        scoped = self.shared_tree("comic")

        self.assertTrue(unscoped)
        self.assertEqual(sorted(unscoped), sorted(scoped))
        differing = sorted(
            name for name in unscoped if unscoped[name] != scoped[name]
        )
        self.assertEqual(differing, [], f"the path change moved payload bytes: {differing}")
        # Every path is `agents/wave_<w>/<agent>/<file>` and nothing deeper: a
        # directory level here would claim four calls happened where one did.
        self.assertEqual({name.count("/") for name in scoped}, {3})

    def test_the_shared_prefix_is_one_string_across_the_shared_half(self) -> None:
        """The cache story, read off the artifacts the run leaves.

        Segments 1..6 are the same bytes for every agent **of one wave**, and a
        fan-out's segments 1..8 are the same bytes for every call of that agent
        — the first is what lets four lenses of a wave share one cached prefix,
        the second is what makes the second call of a fan-out a cache read. Both
        are asserted from disk rather than from the payload objects, because disk
        is where a person checks it after a run they are being billed for. (The
        hash moves *between* waves, and must: segment 5 carries the registries,
        and wave 2 reads what wave 1 declared.)
        """
        tree = self.shared_tree("comic")

        by_wave: dict[str, list[str]] = {}
        for name, body in tree.items():
            if not name.endswith("prefix.md"):
                continue
            wave = name.split("/")[1]
            for line in body.decode("utf-8").splitlines():
                if line.startswith("- shared_prefix_hash"):
                    by_wave.setdefault(wave, []).append(line)
        # Wave 1 runs five lenses, so this is a claim about five prefixes and
        # not a set of one that is trivially of size one.
        self.assertGreater(len(by_wave["wave_1"]), 1)
        for wave, lines in by_wave.items():
            self.assertEqual(
                len(set(lines)), 1, f"segments 1..6 differ within {wave}: {set(lines)}"
            )

        fanout = [
            body.decode("utf-8")
            for name, body in tree.items()
            if "location_agent" in name and name.endswith(".prompt.md")
        ]
        self.assertGreater(len(fanout), 1)   # there really is a fan-out here
        asserted = {
            line
            for body in fanout
            for line in body.splitlines()
            if line.startswith("- prefix_hash")
        }
        self.assertEqual(len(asserted), 1, f"the fan-out's prefix moved: {asserted}")

    def test_a_run_that_declared_no_scope_writes_exactly_where_it_always_did(self) -> None:
        """No medium named, no directory level naming one.

        `policy.scope` always resolves to something — the project's, or the
        config's default — so filing by it would give a run nobody scoped a
        directory named after an answer nobody gave.
        """
        self.seed_cast("ren", "sett")
        self.arc_run(None)

        directory = self.arc_dir()
        self.assertTrue((directory / "prefix.md").is_file())
        self.assertTrue((directory / "cast_ren.output.json").is_file())
        self.assertEqual([p for p in directory.iterdir() if p.is_dir()], [])

    def test_the_run_report_cites_the_directory_that_was_written(self) -> None:
        """A citation that opens the wrong medium's prompt is worse than none."""
        self.seed_cast("ren")
        self.arc_run("comic")

        document = json.loads(
            (self.tmp / "run_report.json").read_text(encoding="utf-8")
        )
        arc = next(
            agent
            for wave in document["waves"]
            for agent in wave["agents"]
            if agent["agent"] == "arc_agent"
        )
        self.assertEqual(arc["scope"], "comic")
        self.assertEqual(arc["dir"], "agents/wave_3.5/arc_agent/comic")
        self.assertTrue((self.tmp / arc["dir"]).is_dir())

    def test_the_roster_decides_which_waves_carry_a_scope_directory(self) -> None:
        """Not a list kept beside the layout — a question asked of the table."""
        runner = self.runner(lambda n, user: answer([]), declared_scope="comic")
        for wave in SCOPE_SHARED_WAVES:
            self.assertIsNone(runner.artifact_scope(wave))
        for wave in SCOPE_BRANCHING_WAVES:
            self.assertEqual(runner.artifact_scope(wave), "comic")

        unscoped = self.runner(lambda n, user: answer([]))
        for wave in SCOPE_BRANCHING_WAVES:
            self.assertIsNone(unscoped.artifact_scope(wave))


# --------------------------------------------------------------------------- #
# Contract §7 — the role prompt and the output mandate
# --------------------------------------------------------------------------- #

class TestRolePrompt(unittest.TestCase):

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="storyatom-prompts-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        (self.tmp / "roles").mkdir()
        (self.tmp / "creative").mkdir()
        (self.tmp / "scope" / "full-feature").mkdir(parents=True)
        (self.tmp / "roles" / "cast_agent.md").write_text("ROLE TEXT", encoding="utf-8")
        (self.tmp / "creative" / "balanced.md").write_text("FREEDOM TEXT", encoding="utf-8")
        (self.tmp / "scope" / "full-feature" / "cast_agent.md").write_text(
            "OVERLAY TEXT", encoding="utf-8"
        )
        self.prompts = PromptSet(prompts_dir=self.tmp)
        self.policy = resolve_policy("balanced", "full-feature")

    def test_segment_seven_is_assembled_in_one_order(self) -> None:
        text = self.prompts.role_prompt("cast_agent", self.policy)
        positions = [
            text.index("ROLE TEXT"),
            text.index("OVERLAY TEXT"),
            text.index("FREEDOM TEXT"),
            text.index("How to read your payload"),
        ]
        self.assertEqual(positions, sorted(positions))

    def test_the_run_policy_is_not_in_segment_seven(self) -> None:
        """It is composed from the policy and the source size and from nothing
        about the agent, so it is twenty-nine copies of one string here — and it
        used to sit *after* the failure-mode section, in the recency slot, where
        it contradicts about eleven role prompts. It is segment 2.5 now."""
        text = self.prompts.role_prompt("cast_agent", self.policy)
        self.assertNotIn("RESOLVED RUN POLICY", text)
        self.assertNotIn("Density band", text)

    def test_the_standing_instruction_closes_the_segment(self) -> None:
        """It is identical for every agent, so it is the last word rather than the first."""
        text = self.prompts.role_prompt("cast_agent", self.policy)
        self.assertTrue(text.rstrip().endswith("What you write is what the graph holds."))

    def test_a_missing_role_file_raises_and_names_the_file(self) -> None:
        with self.assertRaises(MissingRolePrompt) as caught:
            self.prompts.role_prompt("chrono_agent", self.policy)
        message = str(caught.exception)
        self.assertIn("chrono_agent.md", message)
        self.assertIn(str(self.tmp), message)

    def test_a_scope_with_no_overlay_simply_has_none(self) -> None:
        policy = resolve_policy("balanced", "trailer")
        text = self.prompts.role_prompt("cast_agent", policy)
        self.assertIn("ROLE TEXT", text)
        self.assertNotIn("OVERLAY TEXT", text)

    def test_the_role_anchor_is_derived_from_the_prompt_it_ships_with(self) -> None:
        """Segment 9.5, restated from segment 7 rather than authored beside it.

        The role file here is `ROLE TEXT` and nothing else, so what the anchor
        can honestly say is the opening line and the namespace — the failure
        clause is absent rather than invented, which is the degradation this is
        checking for.
        """
        text = self.prompts.role_prompt("cast_agent", self.policy)
        anchor = roles.role_anchor("cast_agent", text)
        self.assertIn("ROLE TEXT", anchor)
        self.assertIn("`cast_`", anchor)
        self.assertNotIn("How this goes wrong", anchor)

    def test_an_agent_outside_the_roster_gets_no_namespace_clause(self) -> None:
        # `output_mandate` already refuses it before the call is billed; a
        # restatement is not the place to raise a second time.
        anchor = roles.role_anchor("assistant_agent", "# assistant_agent\n\nYou read.\n")
        self.assertIn("You read.", anchor)
        self.assertNotIn("What is yours", anchor)


class TestOutputMandate(unittest.TestCase):

    def test_a_node_mandate_names_the_agent_s_own_namespaces(self) -> None:
        text = roles.output_mandate("cast_agent")
        for prefix in ("cast_", "age_", "xtr_", "crd_"):
            self.assertIn(prefix, text)
        self.assertIn('"nodes"', text)
        self.assertIn("has_more", text)
        self.assertNotIn('"patches"', text)

    def test_a_wave_seven_mandate_is_a_patch_shape_and_names_its_field(self) -> None:
        text = roles.output_mandate("atmosphere_agent")
        self.assertIn('"patches"', text)
        self.assertIn("light", text)
        self.assertIn("weather", text)
        self.assertNotIn('"nodes"', text)

    def test_an_agent_outside_the_roster_raises(self) -> None:
        with self.assertRaises(ValueError) as caught:
            roles.output_mandate("assistant_agent")
        self.assertIn("assistant_agent", str(caught.exception))

    def test_the_mandate_says_nothing_is_corrected(self) -> None:
        text = roles.output_mandate("chrono_agent")
        self.assertIn("stored exactly as you wrote it", text)


# --------------------------------------------------------------------------- #
# The two rosters
# --------------------------------------------------------------------------- #

class TestRosterShapes(RunnerTestCase):
    """A roster call answers with a registry or with a plan, never with both.

    This is the defect a live run produced. `dlgx_agent`'s roster declares
    *exchanges* — a fan-out unit nothing in the graph points at — and the
    envelope offered it only `nodes[]`, so it made its rows look like nodes and
    minted `dlgx_ex_0001` … `dlgx_ex_0012` for them. Twelve ids that cannot exist
    in an ordinal namespace went into the store, every one of them reported as
    invalid and every one of them written anyway, because the writer writes what
    it is given.

    The fix is upstream and the tests below are about the upstream fix: the
    roster has its own key, the spec says which agent's roster uses it, and
    nothing in the reader recognises a shape and declines to store it.
    """

    ROSTER = [
        {"exchange": 1, "chr_ids": ["chr_0001"], "cast_ids": ["cast_ren"],
         "source_state": "narrates", "rule": "BALANCED — prose, no lines",
         "evidence": ["r0001-r0004"]},
        {"exchange": 2, "chr_ids": ["chr_0002"], "cast_ids": ["cast_sett"],
         "source_state": "quotes", "rule": "BALANCED — reword only",
         "evidence": ["r0005-r0008"]},
    ]

    def creative(self):
        """dlgx_agent is the gated wave, so it needs a tier that dispatches it."""
        return resolve_policy("creative", "full-feature", project="harbour", run="run1")

    # ---- 1 · a plan roster is never written ------------------------------

    def test_a_plan_rosters_rows_are_never_written_as_nodes(self) -> None:
        def responder(n, user):
            if n == 1:
                return answer([], roster=self.ROSTER)
            return answer([{"cid": f"dlgx_chr_{n:04d}_0001", "text": "Say it, then."}])

        runner = self.runner(responder, policy=self.creative())
        report = self.run_async(runner.run_agent(AGENTS["dlgx_agent"]))

        # The roster call wrote nothing at all, and it is not reported as a
        # fault: an empty `nodes` is the shape the mandate asked it for.
        self.assertEqual(report.calls[0].cid_writes, [])
        self.assertEqual(report.calls[0].problems, [])
        # And nothing anywhere in the store is an exchange. The live defect is
        # exactly this assertion failing with twelve `dlgx_ex_*` rows.
        stored = [node.cid for node in self.store.nodes(prefix="dlgx_")]
        self.assertEqual(sorted(stored), ["dlgx_chr_0002_0001", "dlgx_chr_0003_0001"])
        self.assertFalse([cid for cid in stored if "ex_" in cid])

    def test_the_plan_is_carried_on_the_result_and_fanned_out_over(self) -> None:
        """Not stored, not dropped: it is the fan-out and nothing else."""
        def responder(n, user):
            if n == 1:
                return answer([], roster=self.ROSTER)
            return answer([{"cid": f"dlgx_chr_{n:04d}_0001"}])

        runner = self.runner(responder, policy=self.creative())
        report = self.run_async(runner.run_agent(AGENTS["dlgx_agent"]))

        self.assertIsNone(report.calls[0].target)
        self.assertEqual(
            sorted(call.target for call in report.calls[1:]),
            ["exchange 1", "exchange 2"],
        )

    def test_creative_dlgx_final_asks_cover_the_whole_story_and_each_exchange(self) -> None:
        def responder(n, _user):
            if n == 1:
                return answer([], roster=self.ROSTER[:1])
            return answer([{"cid": "dlgx_chr_0001_0001", "text": "Say it."}])

        runner = self.runner(responder, policy=self.creative())
        self.run_async(runner.run_agent(AGENTS["dlgx_agent"]))

        roster_ask, exchange_ask = self.client.asks()
        self.assertTrue(roster_ask.startswith("CREATIVE SCRIPT AUTHORSHIP IS YOUR PRIMARY TASK"))
        self.assertIn("complete canonical chr_ story", roster_ask)
        self.assertNotIn("exchange in the source", roster_ask)
        self.assertTrue(exchange_ask.startswith("CREATIVE SCRIPT AUTHORSHIP IS YOUR PRIMARY TASK"))
        self.assertIn("complete playable dialogue action", exchange_ask)
        self.assertIn("not a ceiling on authored dialogue", exchange_ask)

    def test_balanced_dlgx_final_asks_fulfill_without_creative_coauthorship(self) -> None:
        def responder(n, _user):
            if n == 1:
                return answer([], roster=self.ROSTER[:1])
            return answer([{"cid": "dlgx_chr_0001_0001", "text": "Say it."}])

        balanced = resolve_policy(
            "balanced", "feature-length", project="harbour", run="run1"
        )
        runner = self.runner(responder, policy=balanced)
        self.run_async(runner.run_agent(AGENTS["dlgx_agent"]))

        roster_ask, exchange_ask = self.client.asks()
        self.assertTrue(roster_ask.startswith("BALANCED FAITHFUL FULFILLMENT"))
        self.assertIn("complete canonical chr_ story", roster_ask)
        self.assertIn("needs faithful completion", roster_ask)
        self.assertTrue(exchange_ask.startswith("BALANCED FAITHFUL FULFILLMENT"))
        self.assertIn("deepen rather than replace", exchange_ask)
        self.assertNotIn("CREATIVE SCRIPT AUTHORSHIP", roster_ask + exchange_ask)

    def test_a_fanout_label_is_a_number_and_not_an_id(self) -> None:
        """`exchange 3`, never `exchange_03`.

        The trap the note names: `<prefix>_<NNNN>` is the shape of an ordinal id,
        so a label in that form sends the rehydrator's sweep and the dangling
        check after a node that must never exist. A space cannot appear in an id.
        """
        def responder(n, user):
            if n == 1:
                return answer([], roster=self.ROSTER)
            return answer([{"cid": f"dlgx_chr_{n:04d}_0001"}])

        runner = self.runner(responder, policy=self.creative())
        report = self.run_async(runner.run_agent(AGENTS["dlgx_agent"]))

        for call in report.calls[1:]:
            with self.subTest(target=call.target):
                self.assertIn(" ", call.target)
                self.assertEqual(canon.find_cids(call.target), [])
                self.assertIsNone(canon.parse(call.target))

    def test_the_exchange_call_is_handed_the_roster_and_its_own_row(self) -> None:
        """A unit is bounded by the ones either side of it, so it sees all of them."""
        def responder(n, user):
            if n == 1:
                return answer([], roster=self.ROSTER)
            return answer([{"cid": f"dlgx_chr_{n:04d}_0001"}])

        runner = self.runner(responder, policy=self.creative())
        self.run_async(runner.run_agent(AGENTS["dlgx_agent"]))

        second = self.client.prompts[1][1]
        self.assertIn("exchange 1", second)
        self.assertIn("exchange 2", second)
        self.assertIn("BALANCED — prose, no lines", second)

    def test_a_second_run_is_sent_the_second_rosters_row(self) -> None:
        """A plan label is a number in a roster, not an id, so it does not carry.

        Two runs both declare an `exchange 1` and they are different stretches of
        source. A plan held over from the first would be sent instead of the
        second, and nothing in the prompt would say so.
        """
        first = [{"exchange": 1, "rule": "the first run's exchange"}]
        second = [{"exchange": 1, "rule": "the second run's exchange"}]

        def responder(n, user):
            if n == 1:
                return answer([], roster=first)
            if n == 3:
                return answer([], roster=second)
            return answer([{"cid": f"dlgx_chr_{n:04d}_0001"}])

        runner = self.runner(responder, policy=self.creative())
        self.run_async(runner.run_agent(AGENTS["dlgx_agent"]))
        report = self.run_async(runner.run_agent(AGENTS["dlgx_agent"]))

        self.assertEqual([call.target for call in report.calls], [None, "exchange 1"])
        self.assertEqual(report.problems, [])
        self.assertIn("the second run's exchange", self.client.prompts[3][1])
        self.assertNotIn("the first run's exchange", self.client.prompts[3][1])

    # ---- 2 · a minting roster still mints --------------------------------

    def test_a_roster_that_mints_nodes_still_writes_them(self) -> None:
        """`location_agent`'s roster IS the registry, and that has not changed.

        The two shapes are genuinely different and the spec is what tells them
        apart; a fix that stopped writing every roster would have deleted wave
        2's place registry.
        """
        def responder(n, user):
            if n == 1:
                return answer([{"cid": "loc_harbour"}, {"cid": "loc_office"}])
            return answer([{"cid": "loc_harbour", "wrap": "written"}])

        runner = self.runner(responder)
        report = self.run_async(runner.run_agent(AGENTS["location_agent"]))

        self.assertEqual(sorted(report.calls[0].cid_writes), ["loc_harbour", "loc_office"])
        self.assertEqual(
            sorted(node.cid for node in self.store.nodes(prefix="loc_")),
            ["loc_harbour", "loc_office"],
        )
        self.assertEqual(len(report.calls), 3)

    def test_a_minting_roster_that_returns_a_plan_key_is_reported(self) -> None:
        """Reported, never read. Its roster's rows are nodes and it wrote none."""
        def responder(n, user):
            return answer([], roster=[{"exchange": 1}])

        runner = self.runner(responder)
        report = self.run_async(runner.run_agent(AGENTS["location_agent"]))

        joined = " ".join(report.problems)
        self.assertIn("`roster` key", joined)
        self.assertIn("declares nodes rather than a plan", joined)

    # ---- 3 · the unit is an integer --------------------------------------

    def test_a_cid_shaped_exchange_is_reported(self) -> None:
        """The exact shape the live run emitted, and it must never pass quietly."""
        def responder(n, user):
            if n == 1:
                return answer([], roster=[
                    {"cid": "dlgx_ex_0001", "exchange": "ex_0001",
                     "chr_ids": ["chr_0001"]},
                ])
            return answer([{"cid": "dlgx_chr_0002_0001"}])

        runner = self.runner(responder, policy=self.creative())
        report = self.run_async(runner.run_agent(AGENTS["dlgx_agent"]))

        joined = " ".join(report.problems)
        # Both halves of the malformation are named: a roster row is not a node,
        # and an exchange is a number.
        self.assertIn("dlgx_ex_0001", joined)
        self.assertIn("fan-out unit, not a node", joined)
        self.assertIn("`exchange` is an integer", joined)
        # Reported and not corrected — and still not written.
        self.assertEqual(self.store.node("dlgx_ex_0001"), None)

    def test_an_integer_exchange_is_not_reported(self) -> None:
        def responder(n, user):
            if n == 1:
                return answer([], roster=self.ROSTER)
            return answer([{"cid": f"dlgx_chr_{n:04d}_0001"}])

        runner = self.runner(responder, policy=self.creative())
        report = self.run_async(runner.run_agent(AGENTS["dlgx_agent"]))

        self.assertEqual(report.problems, [])

    def test_a_short_roster_is_reported_and_never_asked_for_again(self) -> None:
        """One roster call, and what it leaves out is never written.

        This is where the loop used to earn its keep: a plan roster writes no
        cids, so the loop had to be taught what a roster had "covered" before it
        could ask for the rest. Nothing asks for the rest now. A roster that
        declares one exchange fans out over one exchange, and the only defence
        against that is the sentence on the report.
        """
        def responder(n, user):
            if n == 1:
                return answer([], roster=[self.ROSTER[0]], has_more=True)
            return answer([{"cid": f"dlgx_chr_{n:04d}_0001"}])

        runner = self.runner(responder, policy=self.creative())
        report = self.run_async(runner.run_agent(AGENTS["dlgx_agent"]))

        # The roster call, and the one exchange it declared. No second roster.
        self.assertEqual([call.target for call in report.calls], [None, "exchange 1"])
        self.assertEqual(self.client.attempts, 2)
        joined = " ".join(report.problems)
        self.assertIn("did not finish", joined)
        self.assertIn("no second call", joined)


class TestRosterMandate(unittest.TestCase):
    """Segment 8 is where the roster was told what shape to come back in."""

    def test_the_plan_mandate_names_the_key_and_forbids_a_cid(self) -> None:
        text = roles.output_mandate("dlgx_agent")
        self.assertIn('"roster"', text)
        self.assertIn("is **not a node**", text)
        self.assertIn("integer", text)
        self.assertNotIn('"exchange_01"', text)

    def test_a_minting_roster_is_told_its_rows_are_nodes(self) -> None:
        text = roles.output_mandate("location_agent")
        self.assertIn("its rows are nodes", text)
        self.assertNotIn('"roster"', text)

    def test_an_agent_with_no_roster_call_is_told_nothing_about_one(self) -> None:
        for name in ("cast_agent", "beat_agent"):
            with self.subTest(agent=name):
                self.assertNotIn("roster call", roles.output_mandate(name))

    def test_chrono_minting_roster_is_followed_by_one_call_per_event(self) -> None:
        text = roles.output_mandate("chrono_agent")
        self.assertIn("first call is the roster call", text)
        self.assertIn("one call per declared `chr_`", text)
        self.assertIn("does not merge missing fields", text)

    def test_the_worked_example_is_a_unit_call_and_carries_no_roster(self) -> None:
        """One example, two shapes — so it is the one that carries the work.

        A document with `roster` and `nodes` both filled in is an answer that is
        legal on neither call, and it is embedded verbatim under a heading that
        says *exactly the shape yours must arrive in*. The roster's envelope is
        written out in the mandate's own section instead.
        """
        document = roles.example_document("dlgx_agent")
        self.assertIsNotNone(document)
        parsed = json.loads(document)
        self.assertNotIn("roster", parsed)
        self.assertTrue(parsed["nodes"])
        for node in parsed["nodes"]:
            with self.subTest(cid=node.get("cid")):
                self.assertTrue(node["cid"].startswith("dlgx_"))
                # The lines point back at the run they belong to by number.
                self.assertIsInstance(node["exchange"], int)
        self.assertIn(
            "the answer to one exchange call", roles.output_mandate("dlgx_agent")
        )

    def test_the_mandate_is_identical_for_every_call_of_the_fanout(self) -> None:
        # It is part of the prefix, so it cannot be swapped per call: it
        # describes both shapes at once and says which ask uses which.
        self.assertEqual(
            roles.output_mandate("dlgx_agent"), roles.output_mandate("dlgx_agent")
        )


class FreedomTagTests(unittest.TestCase):
    """`freedom/` is a run fact, and only a gated agent has one code can know.

    A gated agent's wave exists *because* the tier permitted it, which is why the
    tag can be stamped mechanically here. Whether a `cast_` was invented rather
    than attested is the agent's claim to make, and inferring it would be code
    judging content — so every other agent's nodes go untagged.
    """

    def test_the_runs_tier_is_the_default(self) -> None:
        from storyatom.agents.runner import _tags
        from storyatom.waves.spec import AGENTS

        tags = _tags(AGENTS["dlgx_agent"], {}, "comic", "creative")
        self.assertEqual(tags["freedom"], "creative")

    def test_the_agent_refines_the_default(self) -> None:
        # Not a disagreement to report — a refinement. A line that rewords one the
        # source quoted was authorised by the BALANCED rule even on a CREATIVE
        # run, because the tier a line was authorised under is a property of the
        # line rather than of the run.
        from storyatom.agents.runner import _tags
        from storyatom.waves.spec import AGENTS

        item = {"tags": {"freedom": "balanced"}}
        tags = _tags(AGENTS["dlgx_agent"], item, "comic", "creative")
        self.assertEqual(tags["freedom"], "balanced")

    def test_an_ungated_agent_carries_no_freedom_tag(self) -> None:
        from storyatom.agents.runner import _tags
        from storyatom.waves.spec import AGENTS

        for name in ("cast_agent", "dialogue_agent", "frame_agent"):
            self.assertNotIn("freedom", _tags(AGENTS[name], {}, None, None))

    def test_only_dlgx_agent_is_gated(self) -> None:
        # If a second gated agent is ever added, the tag wiring above is already
        # right for it — but the STRICT emptiness check assumes it knows every
        # gated namespace, so this is the line that should make someone look.
        from storyatom.waves.spec import AGENTS

        gated = sorted(n for n, s in AGENTS.items() if s.freedom_gated)
        self.assertEqual(gated, ["dlgx_agent"])


if __name__ == "__main__":  # pragma: no cover
    unittest.main()


# --------------------------------------------------------------------------- #
# 3b · What one call owns
# --------------------------------------------------------------------------- #

class TestIdSpace(RunnerTestCase):
    """A call blind to its siblings has to be told which ids are its.

    The run this class exists for: fourteen `frame_agent` calls each minted
    `frame_0001, frame_0002...` off its own counter, 212 nodes became 70, and
    every call reported `problems: []`. Two things stop it. The **ask** names the
    id space, and the **ledger** refuses a write onto an id another call in this
    run already made.
    """

    def seed_scenes(self, *ordinals: int) -> None:
        for n in ordinals:
            self.store.write_node(
                cid=f"scene_{n:04d}", type="scene", wave="4",
                authored_by="scene_agent", run="run1", scope="full-feature",
                fields={"heading": f"scene {n}"},
            )

    # ---- the ask ---------------------------------------------------------

    def test_the_ask_names_this_calls_id_space(self) -> None:
        self.seed_scenes(1, 2)
        runner = self.runner(lambda n, user: answer([]))

        self.run_async(runner.run_agent(AGENTS["frame_agent"]))

        asks = sorted(self.client.asks())
        self.assertIn("mint frame_scene_0001_0001 upward", asks[0])
        self.assertIn("mint frame_scene_0002_0001 upward", asks[1])
        # And each call is told only about its own.
        self.assertNotIn("frame_scene_0002", asks[0])
        self.assertNotIn("frame_scene_0001", asks[1])

    def test_a_nested_namespace_is_hung_off_the_one_beside_it(self) -> None:
        """`evt_` belongs to a `beat_` the same call mints, not to the scene."""
        self.seed_scenes(2)
        runner = self.runner(lambda n, user: answer([]))

        self.run_async(runner.run_agent(AGENTS["beat_agent"]))

        ask = self.client.asks()[0]
        self.assertIn("mint beat_scene_0002_0001 upward", ask)
        self.assertIn("mint evt_beat_scene_0002_0001_0001 upward", ask)

    def test_the_delivery_field_is_named_only_where_a_cut_exists(self) -> None:
        """`mov_` is authored at 3.5, before there is anything to deliver in."""
        self.store.write_node(
            cid="chr_0114", type="chr", wave="3", authored_by="chrono_agent",
            run="run1", fields={"what": "she goes down the piling"},
        )
        runner = self.runner(lambda n, user: answer([]))

        self.run_async(runner.run_agent(AGENTS["movement_action_agent"]))

        ask = self.client.asks()[0]
        self.assertIn("mint mov_chr_0114_0001 upward", ask)
        self.assertNotIn("delivery_order", ask)

    def test_dialogue_slice_is_told_its_exclusive_id_space(self) -> None:
        runner = self.runner(lambda n, user: answer([]))

        self.run_async(runner.run_agent(AGENTS["dialogue_agent"]))

        self.assertIn("dlg ordinal space printed in the slice", self.client.asks()[0])

    # ---- the ledger ------------------------------------------------------

    def test_two_calls_that_mint_the_same_id_do_not_overwrite_each_other(self) -> None:
        """The live failure, reproduced: both calls answer with `frame_0001`.

        The first write lands. The second is **refused** — not renamed, not
        suffixed, not merged — and the store still holds the first call's node.
        """
        self.seed_scenes(1, 2)
        runner = self.runner(
            lambda n, user: answer([{"cid": "frame_0001", "shot": f"call {n}"}])
        )

        report = self.run_async(runner.run_agent(AGENTS["frame_agent"]))

        self.assertEqual(len(report.calls), 2)
        # Exactly one of the two calls wrote it.
        self.assertEqual(report.cid_writes, ["frame_0001"])
        self.assertEqual(self.store.node("frame_0001").fields["shot"], "call 1")
        # Nothing was invented to make the second writable.
        self.assertEqual(
            [node.cid for node in self.store.nodes(prefix="frame_")], ["frame_0001"]
        )

    def test_the_refusal_names_both_calls_and_the_id(self) -> None:
        self.seed_scenes(1, 2)
        runner = self.runner(lambda n, user: answer([{"cid": "frame_0001"}]))

        report = self.run_async(runner.run_agent(AGENTS["frame_agent"]))

        refusals = [p for p in report.problems if "already wrote that id" in p]
        self.assertEqual(len(refusals), 1)
        said = refusals[0]
        self.assertIn("frame_0001", said)
        self.assertIn("frame_agent for scene_0001", said)
        self.assertIn("frame_agent for scene_0002", said)
        self.assertIn("Refused", said)

    def test_the_refused_node_survives_verbatim_in_the_recorded_output(self) -> None:
        """Quarantined, not lost: constraint 1 still holds over the content."""
        self.seed_scenes(1, 2)
        runner = self.runner(
            lambda n, user: answer([{"cid": "frame_0001", "shot": f"call {n}"}]),
            sandbox=self.tmp / "sandbox",
        )

        self.run_async(runner.run_agent(AGENTS["frame_agent"]))

        directory = self.tmp / "sandbox" / "agents" / "wave_6" / "frame_agent"
        written = json.loads((directory / "scene_0002.output.json").read_text(encoding="utf-8"))
        self.assertEqual(written["nodes"][0]["cid"], "frame_0001")
        self.assertEqual(written["nodes"][0]["shot"], "call 2")

    def test_a_refused_nodes_edges_are_held_back_with_it(self) -> None:
        """An edge from a refused node would attach to the other call's node."""
        self.seed_scenes(1, 2)
        runner = self.runner(lambda n, user: answer([{
            "cid": "frame_0001",
            "edges": [{"to": f"scene_{n:04d}", "type": "belongs_to"}],
        }]))

        self.run_async(runner.run_agent(AGENTS["frame_agent"]))

        edges = [edge.to_cid for edge in self.store.edges_from("frame_0001")]
        self.assertEqual(edges, ["scene_0001"])

    def test_owner_scoped_ids_from_two_calls_do_not_collide_at_all(self) -> None:
        """The other half: get the ids right and there is nothing to refuse."""
        self.seed_scenes(1, 2)

        def responder(n, user):
            # Read off the ask, which is the only part of the payload that
            # differs: the whole scene registry rides in the shared prefix.
            ask = user.split("# THE ASK\n", 1)[-1]
            scene = "scene_0001" if "scene_0001" in ask else "scene_0002"
            return answer([
                {"cid": f"frame_{scene}_{i:04d}", "delivery_order": i} for i in (1, 2)
            ])

        runner = self.runner(responder)
        report = self.run_async(runner.run_agent(AGENTS["frame_agent"]))

        self.assertEqual(report.problems, [])
        self.assertEqual(
            sorted(report.cid_writes),
            ["frame_scene_0001_0001", "frame_scene_0001_0002",
             "frame_scene_0002_0001", "frame_scene_0002_0002"],
        )

    def test_a_rerun_of_the_same_call_still_supersedes(self) -> None:
        """Versioning is correct and stays. Only a *different* call is refused."""
        self.seed_scenes(1)
        runner = self.runner(lambda n, user: answer([
            {"cid": "frame_scene_0001_0001", "shot": f"pass {n}"}
        ]))

        first = self.run_async(runner.run_agent(AGENTS["frame_agent"]))
        second = self.run_async(runner.run_agent(AGENTS["frame_agent"]))

        self.assertEqual(first.problems, [])
        self.assertEqual(second.problems, [])
        self.assertEqual(second.cid_writes, ["frame_scene_0001_0001"])
        self.assertEqual(
            self.store.node("frame_scene_0001_0001").fields["shot"], "pass 2"
        )

    def test_a_call_writing_out_its_own_subject_is_never_refused(self) -> None:
        """`location_agent`'s roster declares each `loc_`; each call writes one.

        The roster call and the call behind it legitimately write the same id,
        and that is the shape of the agent rather than a collision.
        """
        def responder(n, user):
            if n == 1:
                return answer([{"cid": "loc_harbour", "name": "the harbour"}])
            return answer([{"cid": "loc_harbour", "name": "the harbour",
                            "wrap": "six radial slices"}])

        runner = self.runner(responder)
        report = self.run_async(runner.run_agent(AGENTS["location_agent"]))

        self.assertEqual(report.problems, [])
        self.assertEqual(self.store.node("loc_harbour").fields["wrap"], "six radial slices")

    def test_a_call_writing_out_its_subjects_children_is_never_refused(self) -> None:
        """The other half of the same shape, and the half that was missing.

        `location_agent`'s roster declares each place **and its rooms**; the call
        behind it is the one asked to write them in full. Refusing the rooms made
        the ledger fire on the design's own arrangement — ten sub-locations
        emitted on the live run and five in the graph.
        """
        def responder(n, user):
            if n == 1:
                return answer([
                    {"cid": "loc_high_forest",
                     "sub_locations": ["subloc_high_forest_sunroot_shelf"]},
                    {"cid": "subloc_high_forest_sunroot_shelf", "name": "the sunroot shelf"},
                ])
            return answer([
                {"cid": "loc_high_forest", "wrap": "six orbital slices"},
                {"cid": "subloc_high_forest_sunroot_shelf", "wrap": "six radial slices"},
            ])

        runner = self.runner(responder)
        report = self.run_async(runner.run_agent(AGENTS["location_agent"]))

        self.assertEqual(report.problems, [])
        room = self.store.node("subloc_high_forest_sunroot_shelf")
        self.assertEqual(room.fields["wrap"], "six radial slices")
        self.assertEqual(room.version, 2, "the per-place call superseded the roster")

    def test_another_places_rooms_are_still_refused(self) -> None:
        """The exemption is the subject's own children, not every child there is."""
        def responder(n, user):
            if n == 1:
                return answer([
                    {"cid": "loc_forest_trail"},
                    {"cid": "loc_high_forest"},
                    {"cid": "subloc_high_forest_sunroot_shelf", "name": "the sunroot shelf"},
                ])
            ask = user.split("# THE ASK\n", 1)[-1]
            if "loc_forest_trail" in ask:
                # A call reaching into a unit it was not handed and cannot see.
                return answer([
                    {"cid": "loc_forest_trail"},
                    {"cid": "subloc_high_forest_sunroot_shelf", "wrap": "from the trail"},
                ])
            return answer([{"cid": "loc_high_forest"}])

        runner = self.runner(responder)
        report = self.run_async(runner.run_agent(AGENTS["location_agent"]))

        refusals = [p for p in report.problems if "already wrote that id" in p]
        self.assertEqual(len(refusals), 1)
        self.assertIn("subloc_high_forest_sunroot_shelf", refusals[0])
        self.assertIn("location_agent for loc_forest_trail", refusals[0])
        # The roster's node is what the graph holds; nothing was renamed or merged.
        self.assertEqual(
            self.store.node("subloc_high_forest_sunroot_shelf").fields["name"],
            "the sunroot shelf",
        )

    def test_a_room_that_dropped_its_place_is_refused_and_that_is_the_report(self) -> None:
        """`subloc_sunroot_shelf` claims `loc_sunroot`, which is nobody's subject.

        Two faults land on one id and the exemption cannot rescue it: nothing
        here can know an id that names a place no call was handed was *meant* to
        be this call's child, and guessing would be the mechanical layer judging.
        """
        def responder(n, user):
            if n == 1:
                return answer([
                    {"cid": "loc_high_forest"},
                    {"cid": "subloc_sunroot_shelf", "name": "the sunroot shelf"},
                ])
            return answer([
                {"cid": "loc_high_forest"},
                {"cid": "subloc_sunroot_shelf", "wrap": "six radial slices"},
            ])

        runner = self.runner(responder)
        report = self.run_async(runner.run_agent(AGENTS["location_agent"]))

        refusals = [p for p in report.problems if "already wrote that id" in p]
        self.assertEqual(len(refusals), 1)
        self.assertIn("subloc_sunroot_shelf", refusals[0])


# --------------------------------------------------------------------------- #
# 3c · A node family is a peer node, never an embedded value
# --------------------------------------------------------------------------- #

class TestEventsReachTheGraph(RunnerTestCase):
    """291 `evt_` objects in the JSON and zero `evt_` nodes in the store.

    `beat_agent` writes both halves of one family: a `beat_` and the `evt_`
    atoms hanging off it. The runner walks top-level `nodes[]` and nothing else,
    so where the events are written *inside* their beat they are offered to the
    store at all — and the whole of wave 6 then composes frames against an event
    registry that is empty. The live run did exactly that, on every call, with
    `problems: []` reported every time.

    Both halves are asserted here, at the runner, against the store: the shape
    the role prompt documents, and the shape that cost the run.
    """

    def seed_scene(self) -> None:
        self.store.write_node(
            cid="scene_0001", type="scene", wave="4", authored_by="scene_agent",
            run="run1", scope=self.policy.scope.name,
            fields={"events": ["chr_0001"]},
        )

    @staticmethod
    def slice_of(user: str) -> str:
        """Segment 9 alone — the anchor at 9.5 sits between it and the ask."""
        body = user.split("# YOUR SLICE\n", 1)[-1]
        for boundary in ("\n# YOUR JOB, RESTATED", "\n# THE ASK"):
            body = body.split(boundary, 1)[0]
        return body

    def beats(self, nodes):
        self.seed_scene()
        runner = self.runner(lambda n, user: answer(nodes))
        return self.run_async(runner.run_agent(AGENTS["beat_agent"]))

    def test_the_documented_shape_puts_peer_evt_nodes_in_the_store(self) -> None:
        """`events[]` holds ids; each `evt_` is its own row in `nodes[]`."""
        report = self.beats([
            {"cid": "beat_scene_0001_0001", "scene_id": "scene_0001",
             "delivery_order": 1,
             "events": ["evt_beat_scene_0001_0001_0001",
                        "evt_beat_scene_0001_0001_0002"]},
            {"cid": "evt_beat_scene_0001_0001_0001", "delivery_order": 1,
             "description": "she turns from the water"},
            {"cid": "evt_beat_scene_0001_0001_0002", "delivery_order": 2,
             "description": "he sets the ledger down"},
        ])

        self.assertEqual(report.problems, [])
        self.assertEqual(
            [node.cid for node in self.store.nodes(prefix="evt_")],
            ["evt_beat_scene_0001_0001_0001", "evt_beat_scene_0001_0001_0002"],
        )
        # And every id the beat names has the peer node behind it, which is the
        # half that fails silently one wave downstream.
        beat = self.store.node("beat_scene_0001_0001")
        for cid in beat.fields["events"]:
            self.assertIsNotNone(self.store.node(cid), f"{cid} has no peer node")

    def test_an_event_nested_inside_its_beat_reaches_nothing(self) -> None:
        """The live-run shape, pinned. **This is a known gap, not a passing property.**

        `events: [{"evt_id": ...}]` is written nowhere, and — this is the part
        that cost the run — it is reported nowhere either. Nothing was rejected,
        because nothing was ever offered, so the call comes back clean. The
        assertions below record exactly that, so that closing the gap is a
        deliberate, visible change to this test rather than something a later
        verification pass has to rediscover from a second live run.

        Note where it *is* caught today, and where it is not. `diagnose.checks`
        fires only on a `<prefix>_id` key holding objects — `evt_id: [{...}]` —
        and the live run used `events: [{...}]`, which it does not read. The
        first thing that says anything is `frame_agent`'s slice at wave 6, in
        the prompt text, under `## NAMED AND NOT DECLARED`. Nothing reaches
        `problems`, and nothing reaches `run_report.json`.
        """
        report = self.beats([
            {"cid": "beat_scene_0001_0001", "scene_id": "scene_0001",
             "delivery_order": 1,
             "events": [
                 {"evt_id": "evt_beat_scene_0001_0001_0001",
                  "description": "she turns from the water"},
                 {"evt_id": "evt_beat_scene_0001_0001_0002",
                  "description": "he sets the ledger down"},
             ]},
        ])

        self.assertEqual(report.cid_writes, ["beat_scene_0001_0001"])
        self.assertEqual(self.store.nodes(prefix="evt_"), [])
        self.assertEqual(
            report.problems, [],
            "KNOWN GAP: two events were written nowhere and the call still "
            "reports clean. When the runner learns to report a node family "
            "buried in a field value, this assertion is the one to change.",
        )

    def test_the_gap_is_visible_to_the_wave_that_pays_for_it(self) -> None:
        """The one place it does surface: wave 6's slice, one wave too late."""
        self.seed_scene()
        self.store.write_node(
            cid="beat_scene_0001_0001", type="beat", wave="5",
            authored_by="beat_agent", run="run1", scope=self.policy.scope.name,
            fields={"scene_id": "scene_0001", "events": [
                {"evt_id": "evt_beat_scene_0001_0001_0001", "description": "she turns"},
            ]},
        )
        runner = self.runner(
            lambda n, user: answer([{"cid": "frame_scene_0001_0001"}])
        )

        self.run_async(runner.run_agent(AGENTS["frame_agent"]))

        sliced = self.slice_of(self.client.prompts[0][1])
        self.assertIn("## NAMED AND NOT DECLARED", sliced)
        self.assertIn("evt_beat_scene_0001_0001_0001", sliced)


# --------------------------------------------------------------------------- #
# 12 · Three media over one id space
# --------------------------------------------------------------------------- #

class TestTwoMediaThroughTheRunner(RunnerTestCase):
    """The regression that cost feature-length four scenes, at the runner.

    `test_scope_identity` proves the STORE keeps two media's `scene_0001` apart
    when it is handed two scopes. This proves the RUNNER hands it two — that
    `spec.scope_sensitive` reaches `call_agent(scope=...)` and lands in the
    `scope` column — which is the half of the path the store's own tests cannot
    see and the half that actually ran on the live episode.

    One store, two runners, and a client answering with the SAME four cids both
    times, because that is what really happened: each medium's wave-4 agent
    mints off its own local counter and both counters start at one.
    """

    SCENES = [f"scene_{n:04d}" for n in range(1, 5)]
    PROPS = ["prop_tide_book", "prop_ledger"]

    def runner_for(self, scope: str, label: str, cids: list[str] | None = None):
        """A runner at this scope over the shared store, answering with `label`.

        A fresh `WaveRunner` per scope rather than one re-pointed, because that
        is the shape `scripts/run_scopes.py` runs: the shared spine once, then
        one invocation per medium. Each therefore gets its own `MintLedger`,
        which is right — two media are not two calls of one fan-out, and a
        ledger shared across them would refuse the second medium's entire wave.
        """
        written = self.SCENES if cids is None else cids
        policy = resolve_policy("balanced", scope, project="harbour", run=f"run-{label}")
        return self.runner(
            lambda n, user: answer(
                [{"cid": cid, "name": f"{label} {cid}"} for cid in written]
            ),
            policy=policy,
        )

    def test_two_media_wave_four_nodes_are_both_current(self) -> None:
        """Four scenes per medium, eight nodes, and not one of them retired.

        Under the old identity the second run read every cid as version 2, and
        the feature came out four scenes shorter with every call still
        reporting `problems: []`.
        """
        feature = self.run_async(
            self.runner_for("feature-length", "feature").run_agent(AGENTS["scene_agent"])
        )
        short = self.run_async(
            self.runner_for("short-film", "short").run_agent(AGENTS["scene_agent"])
        )

        self.assertEqual(feature.cid_writes, self.SCENES)
        self.assertEqual(short.cid_writes, self.SCENES)
        self.assertEqual(feature.problems, [])
        self.assertEqual(short.problems, [])

        # THE ASSERTION. Eight current nodes over four cids — two media, not two
        # versions — and every one of them still at version 1.
        stored = self.store.nodes(prefix="scene_")
        self.assertEqual(len(stored), 8)
        self.assertEqual(sorted({node.version for node in stored}), [1])
        self.assertEqual(
            sorted(node.scope for node in stored),
            ["feature-length"] * 4 + ["short-film"] * 4,
        )

        for cid in self.SCENES:
            held = self.store.node(cid, scope="feature-length")
            other = self.store.node(cid, scope="short-film")
            assert held is not None and other is not None
            self.assertNotEqual(held.guid, other.guid)
            self.assertEqual(held.fields["name"], f"feature {cid}")
            self.assertEqual(other.fields["name"], f"short {cid}")

    def test_each_medium_keeps_its_own_version_chain(self) -> None:
        """A re-run of one branch moves that branch and leaves the other at 1."""
        self.run_async(
            self.runner_for("feature-length", "feature").run_agent(AGENTS["scene_agent"])
        )
        self.run_async(
            self.runner_for("short-film", "short").run_agent(AGENTS["scene_agent"])
        )
        # The feature alone runs again — a re-cut of one medium, which is the
        # ordinary thing to do and the thing that must not touch the other.
        self.run_async(
            self.runner_for("feature-length", "feature-v2").run_agent(AGENTS["scene_agent"])
        )

        for cid in self.SCENES:
            feature = self.store.node(cid, scope="feature-length")
            short = self.store.node(cid, scope="short-film")
            assert feature is not None and short is not None
            self.assertEqual(feature.version, 2)
            self.assertEqual(feature.fields["name"], f"feature-v2 {cid}")
            # Untouched: same version, same run, same words it was written with.
            self.assertEqual(short.version, 1)
            self.assertEqual(short.fields["name"], f"short {cid}")
            self.assertEqual(short.run, "run-short")

        self.assertEqual(len(self.store.nodes(prefix="scene_")), 8)

    def test_a_bare_lookup_refuses_rather_than_picking_a_medium(self) -> None:
        """Neither node won, so nothing may quietly answer as though one had.

        This is the property that makes the original loss impossible to repeat
        silently. The failure was never a raise — it was a read that returned
        somebody else's scene and said nothing.
        """
        self.run_async(
            self.runner_for("feature-length", "feature").run_agent(AGENTS["scene_agent"])
        )
        self.run_async(
            self.runner_for("short-film", "short").run_agent(AGENTS["scene_agent"])
        )

        with self.assertRaises(AmbiguousScopeError) as caught:
            self.store.node("scene_0001")
        self.assertIn("feature-length", str(caught.exception))
        self.assertIn("short-film", str(caught.exception))

        # And the plural form answers, because a caller that wants both readings
        # is not the caller this refusal is protecting.
        self.assertEqual(
            sorted(node.scope for node in self.store.nodes_at("scene_0001")),
            ["feature-length", "short-film"],
        )

    def test_a_scope_independent_agent_still_writes_one_node(self) -> None:
        """The control. Wave 2 is shared, so two media running it are two VERSIONS.

        Without this the suite could pass by stamping a scope on everything,
        which would fork the shared spine per medium — one cast, one prop table
        and one set of places per cut — and that is the opposite failure.
        """
        self.assertFalse(AGENTS["prop_agent"].scope_sensitive)
        self.run_async(
            self.runner_for("feature-length", "feature", self.PROPS)
            .run_agent(AGENTS["prop_agent"])
        )
        self.run_async(
            self.runner_for("short-film", "short", self.PROPS)
            .run_agent(AGENTS["prop_agent"])
        )

        stored = self.store.nodes(prefix="prop_")
        self.assertEqual([node.cid for node in stored], sorted(self.PROPS))
        self.assertEqual([node.scope for node in stored], [None, None])
        for node in stored:
            self.assertEqual(node.version, 2)
            self.assertEqual(node.fields["name"], f"short {node.cid}")
