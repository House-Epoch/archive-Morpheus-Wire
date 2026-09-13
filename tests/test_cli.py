"""The CLI and the sandbox layout, exercised end to end without a network.

The wave run is the test worth having here: everything else in this file is one
command doing one thing, but `run` is where nine modules written separately have
to actually meet — assembly, the roster, the runner, the store, the gate, the
invoice and the sandbox layout. So `_FakePool` stands in for the provider and
nothing else is stubbed. A test that mocked the store or the runner would prove
only that this file agrees with itself.
"""

from __future__ import annotations

import contextlib
import io
import json
import re
import shutil
import tempfile
import unittest
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from storyatom import cli
from storyatom.config import Config
from storyatom.llm.client import LlmError, LlmResult, RetryPolicy
from storyatom.sandbox import paths as P
from storyatom.sandbox.project import SandboxProject
from storyatom.store.db import Store

SOURCE = """Title: The Blue Door

Ren kept the harbour ledger in a locked drawer and the key on a string.

"You cannot read it," Ren said. "Nobody can."

Sett put a hand flat on the cover and did not move it.
"""


# --------------------------------------------------------------------------- #
# A provider that never leaves the machine
# --------------------------------------------------------------------------- #

def _fixture_document(user, number):
    agent = _agent_named_in(user)
    from storyatom import canon
    from storyatom.waves.spec import AGENTS, PATCHES
    spec = AGENTS[agent]
    prefix = _prefix_for(agent)
    ns = canon.NAMESPACES.get(prefix)
    cid = prefix + (f'fixture_{number}' if ns and ns.form == canon.NAMED else f'{number:04d}')
    document = {'patches': []} if spec.emits == PATCHES else {'nodes': []}
    if spec.namespaces and ns.form in (canon.NAMED, canon.ORDINAL):
        document['nodes'] = [{'cid':cid,'name':cid,'body':'Fixture authored text.'}]
    return document


@dataclass
class _FakeClient:
    """Answers every call with one node in the agent's own first namespace.

    The reply is keyed off the *ask* only in that it always closes — `has_more`
    is false, so nothing is reported against the run for an unfinished job. The
    point is not what the agent says; it is that whatever it says lands in the
    store unaltered.
    """

    tier: str
    calls: list[tuple[str, str]]

    async def chat_json(
        self,
        system: str,
        user: str,
        *,
        temperature: float = 0.65,
        max_tokens: int = 8192,
        images: Any = None,
        reasoning_effort: str | None = None,
    ) -> LlmResult:
        self.calls.append((system, user))
        document = _fixture_document(user, len(self.calls))
        body = json.dumps(document)
        return LlmResult(
            content=body,
            model=f"fake-{self.tier}",
            finish_reason="stop",
            input_tokens=1000,
            output_tokens=100,
            provider="fake",
            usage_raw={"prompt_tokens": 1000, "completion_tokens": 100},
        )


class _FakePool:
    def __init__(self, config: Config) -> None:
        self.config = config
        self.retry = RetryPolicy(attempts=1)
        self.clients: dict[str, _FakeClient] = {}
        self.calls: list[tuple[str, str]] = []

    def for_agent(self, spec):
        return self.for_model(spec.model)

    def for_model(self, model: str) -> _FakeClient:
        if model not in self.clients:
            self.clients[model] = _FakeClient(tier=model, calls=self.calls)
        return self.clients[model]


#: Segment 7's own heading. Every role file opens `# <agent_name>` on its own
#: line, and no other segment writes that shape.
_ROLE_HEADING = re.compile(r"^# (\w+_agent)\r?$", re.MULTILINE)


def _agent_named_in(user: str) -> str:
    """Which agent's role prompt is in this payload.

    Read out of the assembled text rather than passed in, because the fake has
    exactly the information a provider has: the bytes on the wire.

    Matching a bare agent name anywhere in the payload does not work and the way
    it fails is worth recording: every wave-1 role prompt names its three
    siblings in a table, so a naive search returns `aesthetic_agent` for all four
    lenses, all four write into `aes_`, and each supersedes the last. Four calls,
    one node, and a test looking only at the write count sees nothing wrong.
    """
    found = _ROLE_HEADING.search(user) or re.search(r"Agent: `(\w+_agent)`", user)
    return found.group(1) if found else ""


def _prefix_for(agent: str) -> str:
    from storyatom.waves.spec import AGENTS

    spec = AGENTS.get(agent)
    return spec.namespaces[0] if spec and spec.namespaces else "unknown_"


# --------------------------------------------------------------------------- #

class _SandboxCase(unittest.TestCase):
    """A temp sandbox root, and a Config pointed at it."""

    def setUp(self) -> None:
        # Every command in this file prints for a person, and twenty-eight tests
        # printing for a person is a suite nobody can read the failures in. The
        # captured text is kept rather than discarded: what a command says is
        # part of what it does.
        self.out = io.StringIO()
        redirect = contextlib.redirect_stdout(self.out)
        redirect.__enter__()
        self.addCleanup(redirect.__exit__, None, None, None)

        self.tmp = Path(tempfile.mkdtemp(prefix="storyatom-cli-"))
        self.source = self.tmp / "source.txt"
        self.source.write_text(SOURCE, encoding="utf-8")
        root = Path(__file__).resolve().parent.parent
        self.cfg = Config(
            openai_api="test-key",
            xai_api_key="test-key",
            xai_base_url="https://example.invalid/v1",
            xai_model="grok-4.3",
            xai_service_tier="standard",
            deepseek_api="test-key",
            deepseek_base_url="https://example.invalid",
            deepseek_model="deepseek-v4-flash",
            host="127.0.0.1",
            port=8787,
            sandbox_root=self.tmp / "sandboxes",
            creative_freedom="balanced",
            scope="full-feature",
            max_concurrency=2,
            max_upload_mb=25,
            prompts_dir=root / "agent_prompts",
            workspace_root=root,
            gate_waves=("3.5",),
        )

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def intake(self, project_id: str = "proj") -> SandboxProject:
        cli.cmd_intake(
            self.cfg,
            _Args(files=[self.source], name=project_id, freedom=None, scope=None,
                  project_id=project_id),
        )
        return SandboxProject.open(self.cfg.sandbox_root, project_id)


class _Args:
    """argparse's namespace, without argparse."""

    def __init__(self, **kwargs: Any) -> None:
        self.__dict__.update(kwargs)

    def __getattr__(self, name: str) -> Any:  # unset flags read as unset
        return None


# --------------------------------------------------------------------------- #
# The layout
# --------------------------------------------------------------------------- #

class PathsTest(unittest.TestCase):
    def test_contract_section_11(self) -> None:
        self.assertEqual(P.STORE_DB, "store.db")
        self.assertEqual(P.SOURCE_GRID_JSON, "source/grid.json")
        self.assertEqual(P.SOURCE_GRID_TXT, "source/grid.txt")
        self.assertEqual(P.PROJECT_GRAPH, "graph/project_graph.json")
        self.assertEqual(P.PROJECT_WIKI_PDF, "wiki/project_wiki.pdf")
        self.assertEqual(P.map_page("cast", "cast_ren"), "map/cast/cast_ren.md")
        self.assertEqual(P.agent_dir("3.5", "arc_agent"), "agents/wave_3.5/arc_agent")
        self.assertEqual(
            P.agent_dir("3.5", "arc_agent", "comic"),
            "agents/wave_3.5/arc_agent/comic",
        )
        self.assertEqual(P.gate("3.5"), "gates/3.5.json")
        self.assertEqual(P.wave_eval("3"), "eval/wave_3.json")
        self.assertEqual(P.EVAL_DIR, "eval")
        self.assertEqual(P.OUTLINE_PACKAGE, "graph/outline_package.json")
        self.assertEqual(P.SCRIPTS_PACKAGE, "graph/scripts_package.json")
        self.assertIn(P.EVAL_DIR, P.SANDBOX_DIRS)

    def test_a_scope_is_a_level_below_the_agent_and_only_when_there_is_one(self) -> None:
        """One project holds four cuts, so a call's medium is part of its address.

        Below the agent rather than above the wave: `agents/<scope>/wave_<w>/`
        would put scope directories and wave directories side by side as children
        of `agents/`, breaking the one axis that is always present, and it would
        make "what did this agent get for each medium" a diff across four trees
        instead of between two siblings.

        And absent where nothing declared one, in every falsy form — a run with no
        scope keeps the paths it has always written, byte for byte.
        """
        for empty in (None, ""):
            self.assertEqual(
                P.agent_dir("3.5", "arc_agent", empty), "agents/wave_3.5/arc_agent"
            )
        self.assertEqual(
            P.agent_output("3", "chrono_agent", "trailer"),
            "agents/wave_3/chrono_agent/trailer/output.json",
        )
        self.assertEqual(
            P.agent_usage("3", "chrono_agent", "trailer"),
            "agents/wave_3/chrono_agent/trailer/usage.json",
        )
        self.assertEqual(
            P.agent_prompt_bundle("3", "chrono_agent", "trailer"),
            "agents/wave_3/chrono_agent/trailer/prompt_bundle.md",
        )
        self.assertTrue(P.is_under_sandbox(P.agent_dir("3", "chrono_agent", "comic")))

    def test_the_phase_map_is_gone(self) -> None:
        """v1 addressed artifacts by cascade position. There is no cascade."""
        for name in ("PHASE_DIRS", "phase_output", "phase_usage", "phase_prompt_bundle"):
            self.assertFalse(hasattr(P, name), f"{name} survived the rewrite")

    def test_traversal_is_still_rejected(self) -> None:
        self.assertTrue(P.is_under_sandbox("map/cast/cast_ren.md"))
        self.assertFalse(P.is_under_sandbox("../secrets"))
        self.assertFalse(P.is_under_sandbox("/etc/passwd"))
        self.assertFalse(P.is_under_sandbox("map\\..\\..\\x"))


# --------------------------------------------------------------------------- #
# Wave 0
# --------------------------------------------------------------------------- #

class IntakeTest(_SandboxCase):
    def test_intake_writes_the_grid_where_section_11_says(self) -> None:
        project = self.intake()
        self.assertTrue(project.exists(P.SOURCE_GRID_JSON))
        self.assertTrue(project.exists(P.SOURCE_GRID_TXT))
        self.assertTrue(project.exists(P.INTAKE_MANIFEST))
        manifest = project.read_json(P.INTAKE_MANIFEST)
        self.assertEqual(manifest["file_count"], 1)
        self.assertGreater(manifest["row_count"], 0)

    def test_the_raw_copy_is_kept(self) -> None:
        project = self.intake()
        raw = list(project.resolve(P.INTAKE_RAW).iterdir())
        self.assertEqual([p.name for p in raw], ["source.txt"])

    def test_status_records_the_waves_not_a_phase_plan(self) -> None:
        project = self.intake()
        status = project.read_json(P.STATUS)
        self.assertIn("waves", status)
        self.assertNotIn("ordered_phases", status)
        self.assertIn("3.5", status["waves"])


# --------------------------------------------------------------------------- #
# The run
# --------------------------------------------------------------------------- #

class RunTest(_SandboxCase):
    def setUp(self) -> None:
        super().setUp()
        self.pool: _FakePool | None = None

    def _run(
        self, waves: list[str], gates: tuple[str, ...] = (), scope: str | None = None
    ) -> Any:
        """`cli.run_waves` with the provider replaced and nothing else."""
        import asyncio

        import storyatom.llm.client as client_module

        original = client_module.ClientPool
        made: list[_FakePool] = []

        def factory(config: Config, **kwargs: Any) -> _FakePool:
            pool = _FakePool(config)
            made.append(pool)
            return pool

        client_module.ClientPool = factory  # type: ignore[assignment]
        try:
            report = asyncio.run(
                cli.run_waves(
                    self.cfg,
                    self.project,
                    waves=waves,
                    gate_waves=gates,
                    scope=scope,
                )
            )
        finally:
            client_module.ClientPool = original  # type: ignore[assignment]
        self.pool = made[0] if made else None
        return report

    def test_a_wave_writes_what_the_agent_said(self) -> None:
        self.project = self.intake()
        report = self._run(["1"])

        self.assertEqual([w.wave for w in report.waves], ["1"])
        agents = {a.agent for a in report.waves[0].agents}
        self.assertEqual(
            agents,
            {
                "synopsis_agent",
                "aesthetic_agent",
                "visuals_agent",
                "cultures_agent",
                "species_agent",
            },
        )
        store = Store.open(self.project.root, self.project.project_id)
        try:
            nodes = store.nodes(wave="1")
            authors = {node.authored_by for node in nodes}
            prefixes = {node.cid.split("_")[0] + "_" for node in nodes}
        finally:
            store.close()

        # One lens, one namespace. This is what makes a fully parallel wave safe
        # and what replaced v1's id normalisation: there is nothing to reconcile.
        self.assertEqual(authors, agents)
        self.assertEqual(prefixes, {"syn_", "aes_", "vis_", "cul_", "spc_"})

    def test_the_node_records_the_agent_and_the_wave_that_wrote_it(self) -> None:
        self.project = self.intake()
        self._run(["1"])
        store = Store.open(self.project.root, self.project.project_id)
        try:
            node = next(n for n in store.nodes(prefix="cul_"))
            self.assertEqual(node.authored_by, "cultures_agent")
            self.assertEqual(node.wave, "1")
            self.assertEqual(node.fields["body"], "Fixture authored text.")
        finally:
            store.close()

    def test_every_call_of_a_wave_shares_one_prefix(self) -> None:
        """The whole reason a wave is the unit: segments 1..8 are byte-identical."""
        self.project = self.intake()
        report = self._run(["1"])
        hashes = {a.prefix_hash for a in report.waves[0].agents}
        # Five agents, five different role prompts at segment 7 — so five
        # per-agent hashes, and each agent's own calls agree with themselves.
        self.assertEqual(len(hashes), 5)
        for agent in report.waves[0].agents:
            self.assertTrue(all(c.prefix_hash == agent.prefix_hash for c in agent.calls))

    def test_the_run_stops_at_a_gate_and_writes_it(self) -> None:
        self.project = self.intake()
        report = self._run(["1", "2"], gates=("1",))

        self.assertEqual(report.stopped_at, "1")
        self.assertEqual([w.wave for w in report.waves], ["1"])
        self.assertTrue(self.project.exists(P.gate("1")))
        stored = self.project.read_json(P.gate("1"))
        self.assertFalse(stored["resumed"])
        self.assertEqual(stored["wave"], "1")
        self.assertEqual(self.project.read_json(P.STATUS)["stopped_at"], "1")

    def test_a_released_gate_does_not_stop_the_next_run(self) -> None:
        self.project = self.intake()
        self._run(["1", "2"], gates=("1",))
        cli.cmd_gate(
            self.cfg,
            _Args(project_id=self.project.project_id, wave="1", resume=True,
                  refresh=False, json=False),
        )
        self.assertTrue(self.project.read_json(P.gate("1"))["resumed"])

        report = self._run(["1", "2"], gates=("1",))
        self.assertEqual(report.stopped_at, "")
        self.assertEqual([w.wave for w in report.waves], ["1", "2"])

    def test_the_run_records_its_own_invoice(self) -> None:
        self.project = self.intake()
        report = self._run(["1"])
        usage = self.project.read_json(P.USAGE)
        self.assertEqual(usage["totals"]["calls"], len(report.waves[0].agents))
        self.assertEqual(usage["totals"]["input_tokens"], 1000 * 5)
        self.assertIn("aesthetic_agent", usage["by_role"])

    def test_running_the_same_wave_twice_does_not_double_count_the_ledger(self) -> None:
        """A resumed run reruns the whole wave it stopped in — not a top-up.

        `run --waves 7 8 9` after a wave-6 failure reruns every agent in the
        waves it is given, including any that already reached the ledger during
        the failed attempt. `_record_usage` keys each call by the artifact path
        `_write_artifacts` filed it under, so a second run of wave "1" against
        the same project must land on the same five keys and add nothing.
        """
        self.project = self.intake()
        self._run(["1"])
        first = self.project.read_json(P.USAGE)

        self._run(["1"])
        second = self.project.read_json(P.USAGE)

        self.assertEqual(second["totals"]["calls"], first["totals"]["calls"])
        self.assertEqual(
            second["totals"]["total_cost_usd"], first["totals"]["total_cost_usd"]
        )
        self.assertEqual(len(second["calls"]), len(first["calls"]))

    def test_cmd_usage_rebuilds_from_artifacts_when_the_ledger_has_no_calls(self) -> None:
        """The defect this suite exists to catch: a real run, an empty ledger.

        Every call this run made wrote its own `agents/wave_*/**/*.usage.json`
        (`_write_artifacts`) whether or not `usage.json` ever recorded it —
        that per-call file is the audit trail `cmd_usage` falls back to. The
        empty ledger written over the real one here stands in for what a run
        that raised before `run_waves`' `finally` fix used to leave behind.
        """
        from storyatom.usage.calculator import build_usage_report

        self.project = self.intake()
        self._run(["1"])
        original = self.project.read_json(P.USAGE)
        self.project.write_json(P.USAGE, build_usage_report([]))
        self.assertEqual(self.project.read_json(P.USAGE)["totals"]["calls"], 0)

        self.out.truncate(0)
        self.out.seek(0)
        exit_code = cli.cmd_usage(
            self.cfg,
            _Args(
                project_id=self.project.project_id,
                recompute=False,
                by_wave=False,
                json=False,
            ),
        )
        self.assertEqual(exit_code, 0)
        printed = self.out.getvalue()
        self.assertIn("rebuilt from 5 per-call artifacts", printed)
        self.assertIn("agents/wave_*/**/*.usage.json", printed)

        usage = self.project.read_json(P.USAGE)
        self.assertEqual(usage["totals"]["calls"], 5)
        self.assertEqual(
            usage["totals"]["total_cost_usd"], original["totals"]["total_cost_usd"]
        )

    def test_the_run_leaves_a_prompt_and_an_output_per_call(self) -> None:
        self.project = self.intake()
        self._run(["1"])
        directory = self.project.resolve(P.agent_dir("1", "aesthetic_agent"))
        self.assertTrue((directory / "prefix.md").is_file())
        self.assertTrue(list(directory.glob("*.output.json")))

    def test_a_declared_scope_reaches_the_artifacts_from_the_command_line(self) -> None:
        """`--scope` all the way down to where the files land.

        Wave 1 is shared and stays where it is; wave 3 branches by medium and
        gets a directory of its own. Both halves matter — the scoped half is what
        stopped four media sharing one `prefix.md`, and the shared half is what
        keeps a single pass over the spine from looking like four.
        """
        self.project = self.intake()
        self._run(["1", "3"], scope="comic")

        shared = self.project.resolve(P.agent_dir("1", "aesthetic_agent"))
        self.assertTrue((shared / "prefix.md").is_file())
        self.assertEqual([p for p in shared.iterdir() if p.is_dir()], [])

        branched = self.project.resolve(P.agent_dir("3", "chrono_agent", "comic"))
        self.assertTrue((branched / "prefix.md").is_file())
        self.assertTrue(list(branched.glob("*.output.json")))
        self.assertFalse(
            (self.project.resolve(P.agent_dir("3", "chrono_agent")) / "prefix.md").exists()
        )

    def test_an_unknown_wave_is_reported_not_guessed(self) -> None:
        self.project = self.intake()
        with self.assertRaises(ValueError) as caught:
            self._run(["99"])
        self.assertIn("not waves: 99", str(caught.exception))

    def test_a_missing_key_stops_the_run_before_the_first_call(self) -> None:
        import dataclasses

        self.project = self.intake()
        self.cfg = dataclasses.replace(self.cfg, xai_api_key="")
        with self.assertRaises(ValueError) as caught:
            self._run(["1"])
        self.assertIn("XAI_API_KEY", str(caught.exception))
        self.assertIsNone(self.pool)


# --------------------------------------------------------------------------- #
# What a crashed run leaves behind
# --------------------------------------------------------------------------- #

@dataclass
class _NamelessClient:
    """Answers with a stored naming diagnostic, or a refused nameless node.

    Each gives one real problem per call. Refused writes now stop a wave, so
    later-wave failure tests use the advisory variant. `fail_for` turns one
    agent into a 400 — not retryable, so it comes
    out of the wave as a raise, which is the shape the live `PrefixMismatch` had.
    """

    tier: str
    calls: list[tuple[str, str]]
    fail_for: str = ""
    reject_writes: bool = False

    async def chat_json(
        self,
        system: str,
        user: str,
        *,
        temperature: float = 0.65,
        max_tokens: int = 8192,
        images: Any = None,
        reasoning_effort: str | None = None,
    ) -> LlmResult:
        self.calls.append((system, user))
        if self.fail_for and _agent_named_in(user) == self.fail_for:
            raise LlmError("that request was malformed", status_code=400, provider="fake")
        return LlmResult(
            content=json.dumps(
                {"nodes": [{"note": "declared without an id"}]} if self.reject_writes
                else _fixture_document(user, len(self.calls))
            ),
            model=f"fake-{self.tier}",
            finish_reason="stop",
            input_tokens=10,
            output_tokens=5,
            provider="fake",
            usage_raw={"prompt_tokens": 10, "completion_tokens": 5},
        )


class _NamelessPool(_FakePool):
    def __init__(self, config: Config, fail_for: str = "", reject_writes: bool = False) -> None:
        super().__init__(config)
        self.fail_for = fail_for
        self.reject_writes = reject_writes

    def for_model(self, model: str) -> Any:
        if model not in self.clients:
            self.clients[model] = _NamelessClient(
                tier=model, calls=self.calls, fail_for=self.fail_for, reject_writes=self.reject_writes
            )
        return self.clients[model]


class RunDiagnosticsTest(_SandboxCase):
    """Defect 4 — a crashed run must not take its diagnostics with it.

    The live run recorded ninety-one problems across waves 3.2 to 6, raised at
    wave 7, and left `status.json` holding `"problems": 2` — a count, stale,
    from the run before, with no way at all to reach the sentences behind it.
    Diagnosing the three defects underneath meant paying for the pipeline again.
    """

    def setUp(self) -> None:
        super().setUp()
        self.project = self.intake()
        from unittest.mock import patch
        advisory = patch("storyatom.agents.runner.speech_emit_problems", return_value=["Fixture quality observation."])
        advisory.start()
        self.addCleanup(advisory.stop)

    def _run(self, waves: list[str], *, fail_for: str = "") -> Any:
        import asyncio

        import storyatom.llm.client as client_module

        original = client_module.ClientPool
        client_module.ClientPool = lambda config, **kwargs: _NamelessPool(
            config, fail_for
        )
        try:
            return asyncio.run(
                cli.run_waves(self.cfg, self.project, waves=waves, gate_waves=())
            )
        finally:
            client_module.ClientPool = original

    def _detail(self) -> dict:
        return self.project.read_json(P.RUN_REPORT)

    def test_retry_clears_the_prior_error_from_running_status(self) -> None:
        self.project.update_status(status="failed", error="old failure")

        self._run(["1"])

        status = self.project.read_json(P.STATUS)
        self.assertEqual(status.get("error"), "")

    def test_retry_running_status_names_current_wave_instead_of_previous_completion(self) -> None:
        self.project.update_status(status='completed', phase='8', progress_pct=100,
                                   stopped_at='8', problems=17)
        original = self.project.update_status
        running = []

        def capture(**values):
            result = original(**values)
            if values.get('status') == 'running':
                running.append(self.project.read_json(P.STATUS))
            return result

        self.project.update_status = capture
        self._run(['1'])
        self.assertTrue(running)
        self.assertTrue(all(row['phase']=='1' and row['progress_pct']<100 for row in running))
        self.assertTrue(all(row.get('stopped_at')=='' and row.get('problems')==0 for row in running))

    def test_success_terminal_write_clears_error_restored_mid_run(self) -> None:
        original = self.project.update_status

        def restore_error_after_running(**values):
            result = original(**values)
            if values.get("status") == "running":
                result = original(error="rehydrated old failure")
            return result

        self.project.update_status = restore_error_after_running
        self._run(["1"])

        status = self.project.read_json(P.STATUS)
        self.assertEqual(status["status"], "completed")
        self.assertEqual(status.get("error"), "")

    def test_the_status_count_agrees_with_the_detail_it_points_at(self) -> None:
        self._run(["1"])

        status = self.project.read_json(P.STATUS)
        document = self._detail()
        listed = sum(
            len(wave["problems"]) + sum(len(a["problems"]) for a in wave["agents"])
            for wave in document["waves"]
        )
        self.assertEqual(status["problems"], 5)             # one per wave-1 lens
        self.assertEqual(status["problems"], listed)
        self.assertEqual(status["problems"], document["problem_count"])
        # The count keeps its meaning and gains an address.
        self.assertEqual(status["problems_detail"], P.RUN_REPORT)
        self.assertTrue(self.project.exists(P.RUN_REPORT))

    def test_a_run_that_raises_still_leaves_the_waves_before_it(self) -> None:
        with self.assertRaises(LlmError):
            self._run(["1", "2"], fail_for="cast_agent")

        document = self._detail()
        wave_one = next(w for w in document["waves"] if w["wave"] == "1")
        recorded = [p for agent in wave_one["agents"] for p in agent["problems"]]
        self.assertEqual(len(recorded), 5)
        self.assertTrue(all("Fixture quality observation." in problem for problem in recorded))

        # The siblings of the call that raised kept theirs too. `_parallel` stops
        # the run on the first exception, and everything the other wave-2 agents
        # had already recorded used to go with it.
        wave_two = next(w for w in document["waves"] if w["wave"] == "2")
        self.assertTrue([p for agent in wave_two["agents"] for p in agent["problems"]])

        status = self.project.read_json(P.STATUS)
        self.assertEqual(status["status"], "failed")
        self.assertIn("LlmError", status["error"])
        # Not the count from the run before — which is exactly what the live
        # failure left behind — and not a count with nowhere to read it.
        self.assertEqual(status["problems"], document["problem_count"])
        self.assertGreaterEqual(status["problems"], 4)
        self.assertEqual(status["problems_detail"], P.RUN_REPORT)

    def test_a_run_that_raises_still_leaves_its_calls_on_the_ledger(self) -> None:
        """Defect: a run that dies mid-wave used to leave `usage.json` untouched.

        `_record_usage` used to run only on `run_waves`' success path, so a
        wave-2 failure here left wave 1's five calls — priced, on disk in their
        own `agents/wave_1/**/*.usage.json`, and in `run_report.json` — nowhere
        in the invoice. It is recorded from a `finally` now, keyed by the
        artifact path each call wrote so the retry this failure demands does
        not double-bill them on top.
        """
        with self.assertRaises(LlmError):
            self._run(["1", "2"], fail_for="cast_agent")

        usage = self.project.read_json(P.USAGE)
        self.assertGreaterEqual(usage["totals"]["calls"], 5)
        self.assertEqual(usage["by_wave"]["1"]["calls"], 5)

    def test_every_call_leaves_its_own_problems_beside_its_output(self) -> None:
        self._run(["1"])

        directory = self.project.resolve(P.agent_dir("1", "aesthetic_agent"))
        stored = json.loads(
            (directory / "main.problems.json").read_text(encoding="utf-8")
        )
        self.assertEqual(stored["agent"], "aesthetic_agent")
        self.assertEqual(stored["output"], "main.output.json")
        self.assertEqual(len(stored["problems"]), 1)
        self.assertIn("Fixture quality observation.", stored["problems"][0])
        # And it is the same sentence the run report carries for that call.
        agent = next(
            a
            for wave in self._detail()["waves"]
            for a in wave["agents"]
            if a["agent"] == "aesthetic_agent"
        )
        self.assertEqual(agent["by_call"][0]["problems"], stored["problems"])

    def test_the_command_prints_what_the_dead_run_recorded(self) -> None:
        """One command, and the ninety-one sentences are on the terminal."""
        import asyncio

        import storyatom.llm.client as client_module

        original = client_module.ClientPool
        client_module.ClientPool = lambda config, **kwargs: _NamelessPool(
            config, "cast_agent"
        )
        errors = io.StringIO()
        try:
            with contextlib.redirect_stderr(errors), self.assertRaises(LlmError):
                cli.cmd_run(
                    self.cfg,
                    _Args(project_id=self.project.project_id, waves=["1", "2"],
                          gate=["none"], freedom=None, scope=None, verbose=False),
                )
        finally:
            client_module.ClientPool = original
            asyncio.set_event_loop_policy(None)

        printed = errors.getvalue()
        count = self._detail()["problem_count"]
        self.assertIn(
            f"{count} problems were recorded before the run stopped", printed
        )
        self.assertIn(P.RUN_REPORT, printed)
        self.assertIn("Fixture quality observation.", printed)
        self.assertIn("aesthetic_agent", printed)

    def test_refused_writes_exit_two_preserve_usage_and_never_report_success(self) -> None:
        from unittest.mock import patch
        with patch('storyatom.llm.client.ClientPool',
                   side_effect=lambda config, **kwargs: _NamelessPool(config, reject_writes=True)):
            code = cli.cmd_run(self.cfg, _Args(project_id=self.project.project_id, waves=['1', '2'],
                gate=['none'], freedom=None, scope=None, verbose=False))
        self.assertEqual(code, 2)
        self.assertEqual(self.project.read_json(P.STATUS)['status'], 'failed')
        self.assertEqual([wave['wave'] for wave in self._detail()['waves']], ['1'])
        self.assertEqual(self.project.read_json(P.USAGE)['totals']['calls'], 5)
        self.assertTrue(all(call['blocking_problems'] for agent in self._detail()['waves'][0]['agents']
                            for call in agent['by_call']))


# --------------------------------------------------------------------------- #
# Conversational editing
# --------------------------------------------------------------------------- #

class AskApplyTest(_SandboxCase):
    def setUp(self) -> None:
        super().setUp()
        self.project = self.intake()
        store = Store.open(self.project.root, self.project.project_id)
        try:
            store.write_node(
                cid="cast_ren", type="cast", wave="2", authored_by="cast_agent",
                run="seed", fields={"name": "Ren", "build": "wiry"},
                body="Keeps the ledger.",
            )
        finally:
            store.close()

    def _ask(self, request: str, **kwargs: Any) -> int:
        return cli.cmd_ask(
            self.cfg,
            _Args(project_id=self.project.project_id, request=request, hops=4, **kwargs),
        )

    def test_ask_writes_a_patch_set_and_touches_no_node(self) -> None:
        self.assertEqual(self._ask("cast_ren build", field="build", value="stocky"), 0)

        stored = self.project.read_json(P.ask("ask_0001"))
        self.assertEqual(stored["patches"][0]["cid"], "cast_ren")
        self.assertEqual(stored["patches"][0]["after"], "stocky")

        store = Store.open(self.project.root, self.project.project_id)
        try:
            self.assertEqual(store.node("cast_ren").fields["build"], "wiry")
        finally:
            store.close()

    def test_apply_writes_the_field_and_locks_it(self) -> None:
        self._ask("cast_ren build", field="build", value="stocky")
        code = cli.cmd_apply(
            self.cfg,
            _Args(project_id=self.project.project_id, patchset="ask_0001", by="nik"),
        )
        self.assertEqual(code, 0)

        store = Store.open(self.project.root, self.project.project_id)
        try:
            node = store.node("cast_ren")
            self.assertEqual(node.fields["build"], "stocky")
            self.assertIn("build", node.locked)
        finally:
            store.close()

    def test_ask_round_trip_preserves_scoped_identity(self) -> None:
        store = Store.open(self.project.root, self.project.project_id)
        try:
            store.write_node(
                cid="scene_0001", type="scene", wave="5", authored_by="scene_agent",
                run="seed", scope="feature-length", fields={"name": "Feature scene"},
            )
        finally:
            store.close()

        self._ask("scene_0001 name", field="name", value="Revised feature scene")
        stored = self.project.read_json(P.ask("ask_0001"))
        self.assertEqual(stored["patches"][0]["scope"], "feature-length")

        code = cli.cmd_apply(
            self.cfg,
            _Args(project_id=self.project.project_id, patchset="ask_0001", by="nik"),
        )
        self.assertEqual(code, 0)
        store = Store.open(self.project.root, self.project.project_id)
        try:
            self.assertEqual(
                store.node("scene_0001", scope="feature-length").fields["name"],
                "Revised feature scene",
            )
        finally:
            store.close()

    def test_a_human_edit_survives_the_agent_rewriting_the_node(self) -> None:
        """The whole point of locking. Without it, editing is theatre."""
        self._ask("cast_ren build", field="build", value="stocky")
        cli.cmd_apply(
            self.cfg,
            _Args(project_id=self.project.project_id, patchset="ask_0001", by="nik"),
        )
        store = Store.open(self.project.root, self.project.project_id)
        try:
            store.write_node(
                cid="cast_ren", type="cast", wave="2", authored_by="cast_agent",
                run="rerun", fields={"name": "Ren", "build": "wiry"},
            )
            self.assertEqual(store.node("cast_ren").fields["build"], "stocky")
        finally:
            store.close()

    def test_a_proposal_with_no_value_is_refused_rather_than_guessed(self) -> None:
        self._ask("make cast_ren feel colder")
        stored = self.project.read_json(P.ask("ask_0001"))
        self.assertTrue(all(p.get("after_unresolved") for p in stored["patches"]))
        code = cli.cmd_apply(
            self.cfg,
            _Args(project_id=self.project.project_id, patchset="ask_0001", by="nik"),
        )
        self.assertEqual(code, 2)

    def test_alternatives_are_written_down_not_dropped(self) -> None:
        store = Store.open(self.project.root, self.project.project_id)
        try:
            store.write_node(
                cid="cast_sett", type="cast", wave="2", authored_by="cast_agent",
                run="seed", fields={"name": "Sett", "build": "heavy"},
            )
        finally:
            store.close()
        self._ask("build", field="build", value="stocky")
        stored = self.project.read_json(P.ask("ask_0001"))
        named = {p["cid"] for p in stored["patches"]} | {
            p["cid"] for p in stored["alternatives"]
        }
        self.assertEqual(named, {"cast_ren", "cast_sett"})

    def test_ask_numbers_its_proposals_without_reusing_one(self) -> None:
        self._ask("cast_ren build", field="build", value="a")
        self._ask("cast_ren build", field="build", value="b")
        self.assertTrue(self.project.exists(P.ask("ask_0001")))
        self.assertTrue(self.project.exists(P.ask("ask_0002")))
        self.assertEqual(self.project.read_json(P.ask("ask_0002"))["patches"][0]["after"], "b")

    def test_an_unknown_patch_set_is_reported(self) -> None:
        code = cli.cmd_apply(
            self.cfg,
            _Args(project_id=self.project.project_id, patchset="ask_0099", by="nik"),
        )
        self.assertEqual(code, 1)

    def test_ask_says_it_wrote_nothing(self) -> None:
        """The sentence is the feature. A proposal read as applied is worse than none."""
        self._ask("cast_ren build", field="build", value="stocky")
        self.assertIn("nothing was written", self.out.getvalue())


# --------------------------------------------------------------------------- #
# The projections
# --------------------------------------------------------------------------- #

class ProjectionTest(_SandboxCase):
    def setUp(self) -> None:
        super().setUp()
        self.project = self.intake()
        store = Store.open(self.project.root, self.project.project_id)
        try:
            store.write_node(
                cid="cast_ren", type="cast", wave="2", authored_by="cast_agent",
                run="seed", fields={"name": "Ren"}, body="Keeps loc_harbour's ledger.",
            )
            store.write_node(
                cid="loc_harbour", type="loc", wave="2", authored_by="location_agent",
                run="seed", fields={"name": "The Harbour"}, body="Salt and rope.",
            )
            store.write_edge(
                from_cid="cast_ren", to_cid="loc_harbour", type="belongs_to",
                authored_by="cast_agent", run="seed",
            )
        finally:
            store.close()

    def test_map_renders_one_page_per_node(self) -> None:
        code = cli.cmd_map(self.cfg, _Args(project_id=self.project.project_id))
        self.assertEqual(code, 0)
        self.assertTrue(self.project.exists(P.map_page("cast", "cast_ren")))
        self.assertTrue(self.project.exists(P.map_page("loc", "loc_harbour")))
        page = self.project.read_text(P.map_page("cast", "cast_ren"))
        self.assertIn("loc_harbour", page)

    def test_package_writes_the_four_views_and_makes_no_calls(self) -> None:
        code = cli.cmd_package(self.cfg, _Args(project_id=self.project.project_id))
        self.assertEqual(code, 0)
        for rel in (P.PROJECT_GRAPH, P.PROJECT_WIKI_PDF, P.REPORT, P.WIKI_MODEL):
            self.assertTrue(self.project.exists(rel), rel)
        self.assertTrue(self.project.exists(P.map_page("cast", "cast_ren")))
        self.assertEqual(self.project.read_json(P.STATUS)["status"], "completed")

    def test_the_report_carries_the_cross_reading(self) -> None:
        cli.cmd_package(self.cfg, _Args(project_id=self.project.project_id))
        report = self.project.read_text(P.REPORT)
        self.assertIn("Gate report", report)
        self.assertIn("unclaimed source", report.lower())

    def test_status_runs_against_a_real_store(self) -> None:
        self.assertEqual(
            cli.cmd_status(self.cfg, _Args(project_id=self.project.project_id)), 0
        )

    def test_revision_prints_a_read_only_machine_package_fingerprint(self) -> None:
        store = Store.open(self.project.root, self.project.project_id)
        try:
            before = json.dumps(
                [[n.guid, n.cid, n.scope, n.version, n.fields] for n in store.nodes()],
                ensure_ascii=False,
                sort_keys=True,
            )
        finally:
            store.close()
        self.out.seek(0); self.out.truncate(0)
        code = cli.cmd_revision(
            self.cfg,
            _Args(project_id=self.project.project_id, scope="short-film", json=True),
        )
        self.assertEqual(code, 0)
        payload = json.loads(self.out.getvalue().splitlines()[-1])
        self.assertEqual(payload["format"], "storyatom.package_fingerprint.v1")
        self.assertEqual(payload["scope"], "short-film")
        self.assertRegex(payload["package_fingerprint"], r"^sha256:[0-9a-f]{64}$")
        store = Store.open(self.project.root, self.project.project_id)
        try:
            after = json.dumps(
                [[n.guid, n.cid, n.scope, n.version, n.fields] for n in store.nodes()],
                ensure_ascii=False,
                sort_keys=True,
            )
        finally:
            store.close()
        self.assertEqual(before, after)


# --------------------------------------------------------------------------- #
# The parser
# --------------------------------------------------------------------------- #

class ParserTest(unittest.TestCase):
    def test_the_commands_are_the_v1_5_surface(self) -> None:
        parser = cli._parser()
        actions = [
            a for a in parser._actions if getattr(a, "choices", None) and a.dest == "cmd"
        ]
        self.assertEqual(
            set(actions[0].choices),
            {"start", "intake", "run", "check", "eval", "outline", "scripts",
             "gate", "ask", "apply", "map", "package", "revision", "status",
             "usage", "serve"},
        )

    def test_run_takes_waves_not_phases(self) -> None:
        parser = cli._parser()
        args = parser.parse_args(["run", "--project", "p", "--waves", "3.5", "4"])
        self.assertEqual(args.waves, ["3.5", "4"])
        with self.assertRaises(SystemExit):
            parser.parse_args(["run", "--project", "p", "--from-phase", "beats"])

    def test_gate_none_means_no_gates(self) -> None:
        cfg = _MinimalConfig(gate_waves=("3.5",))
        self.assertEqual(cli._gate_waves(cfg, None), ("3.5",))
        self.assertEqual(cli._gate_waves(cfg, ["none"]), ())
        self.assertEqual(cli._gate_waves(cfg, ["1", "4"]), ("1", "4"))


class _MinimalConfig:
    def __init__(self, *, gate_waves: tuple[str, ...]) -> None:
        self.gate_waves = gate_waves


if __name__ == "__main__":
    unittest.main()
