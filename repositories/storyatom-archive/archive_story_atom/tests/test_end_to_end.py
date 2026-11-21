"""The whole pipeline, once, with a fake model: intake -> waves -> gate -> edit -> package.

This is the acceptance test for the v1.5 rebuild, and it exists because every
module in the system passes its own suite while the seams between them are where
a rebuild actually fails. Six agents wrote these modules in parallel against one
contract; this file is the first thing that makes all of them run in the same
process, in the order the pipeline runs them, over one real source file.

No network, no API key. The client is a fake that answers from a table keyed by
agent name, and the prompt set is a stub — a rewrite of `agent_prompts/roles/`
must not be able to turn this red, because what is under test is the plumbing.

The assertion that matters most is :meth:`TestEndToEnd.test_a_human_edit_survives_a_rerun`.
Everything else here can hold while that one fails, and if it fails the
architecture has not delivered the one thing it was rebuilt to deliver: a
document that remembers what a person told it. Locking a field, re-running the
wave that wrote it, and finding the person's words still there is the whole
argument for a store with versions and a `locked[]` column.

The rest of the file asserts the properties that are **silent when they break**:
the grid is fixed-width and addressable, a fan-out shares one `prefix_hash`, the
gate carries a real report rather than a registry dump, and wave 8 writes the
three artifacts a person actually opens.
"""

from __future__ import annotations

import asyncio
import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from storyatom.assistant.gate_report import GATED, GateReport  # noqa: E402
from storyatom.assistant.sdk import AssistantSDK  # noqa: E402
from storyatom.intake.grid import ROW_WIDTH  # noqa: E402
from storyatom.intake.normalize import normalize  # noqa: E402
from storyatom.intake.span import Span  # noqa: E402
from storyatom.llm.client import LlmResult, RetryPolicy  # noqa: E402
from storyatom.package.render import (  # noqa: E402
    GRAPH_JSON,
    MAP_DIR,
    REPORT_MD,
    write_graph,
    write_map,
    write_report,
)
from storyatom.policy import resolve_policy  # noqa: E402
from storyatom.store.db import Store  # noqa: E402
from storyatom.store.query import gated_namespace_rows  # noqa: E402
from storyatom.waves import gates  # noqa: E402
from storyatom.waves.runner import WaveRunner  # noqa: E402

SAMPLE = ROOT / "samples" / "short_story.txt"

# The waves above the default gate, and the waves below it. Split here because
# that split is the reason the gate sits at 3.5 at all: roughly twenty calls
# stand above it and hundreds to thousands stand below.
FRONT_WAVES = ("1", "2", "2.5", "3", "3.2", "3.5")
BACK_WAVES = ("4", "5", "6", "7")


# --------------------------------------------------------------------------- #
# The fakes
# --------------------------------------------------------------------------- #

class StubPrompts:
    """Segments 7 and 8, without touching `agent_prompts/`.

    The agent's name is written into segment 7 in a shape the fake client can
    read back, which is how one responder answers for twenty-two different
    agents without the runner having to tell it who is calling.
    """

    MARKER = "AGENT:"

    def role_prompt(self, agent: str, policy, *, source_rows: int = 0) -> str:
        return (
            f"# {self.MARKER}{agent}\n"
            f"You are {agent}, at {policy.scope.name} on {policy.freedom.tier}."
        )

    def output_mandate(self, agent: str) -> str:
        return f"# OUTPUT\n{agent} returns one JSON object."


_AGENT = re.compile(re.escape(StubPrompts.MARKER) + r"(\w+)")
# Not `\S+`: a fan-out target is usually a cid and cannot contain a space, but
# `dlgx_agent` fans out over exchanges and an exchange is deliberately labelled
# `exchange 3` — with a space, because `exchange_03` has the shape of an ordinal
# id and nothing may go looking for the node behind it.
_TARGET = re.compile(r"Your subject for this call is (.+?), in the slice above")


class ScriptedClient:
    """A model that answers from a table. No network, no key, no sampling.

    It records every prompt so the fan-out assertions can be made against what
    was actually sent rather than against what the runner reports about itself.
    """

    def __init__(self, script) -> None:
        self.script = script
        self.calls: list[dict] = []

    async def chat_json(self, system, user, *, temperature=0.65, max_tokens=8192, images=None):
        # Yield, so calls that are allowed to overlap do overlap and the
        # concurrency in the runner is exercised rather than serialised by luck.
        await asyncio.sleep(0)
        agent_match = _AGENT.search(user)
        agent = agent_match.group(1) if agent_match else ""
        target_match = _TARGET.search(user)
        target = target_match.group(1) if target_match else None
        self.calls.append(
            {"agent": agent, "target": target,
             "images": list(images or []), "system": system, "user": user}
        )
        return LlmResult(
            content=self.script(agent, target),
            model="fake-model",
            finish_reason="stop",
            input_tokens=100,
            output_tokens=20,
            provider="fake",
            usage_raw={"prompt_tokens": 100, "completion_tokens": 20},
        )

    def agents_called(self) -> list[str]:
        return [call["agent"] for call in self.calls]


class ScriptedPool:
    """`ClientPool`'s two-method surface plus the config the runner reads."""

    def __init__(self, client: ScriptedClient, *, gate_waves=("3.5",)) -> None:
        self.client = client
        self.config = SimpleNamespace(max_concurrency=6, gate_waves=tuple(gate_waves))
        self.retry = RetryPolicy(attempts=2, base_delay=0.0, max_delay=0.0)
        self.tiers: list[str] = []

    def for_agent(self, spec):
        return self.for_model(spec.model)

    def for_model(self, model: str) -> ScriptedClient:
        self.tiers.append(model)
        return self.client


def envelope(nodes=(), *, has_more=False, **extra) -> str:
    payload = {"nodes": list(nodes), "has_more": has_more}
    payload.update(extra)
    return json.dumps(payload, ensure_ascii=False)


def patches(rows, *, has_more=False) -> str:
    return json.dumps({"patches": list(rows), "has_more": has_more}, ensure_ascii=False)


# --------------------------------------------------------------------------- #
# The script — one plausible answer per agent
# --------------------------------------------------------------------------- #

class Script:
    """What each agent hands back. Plausible, small, and deliberately imperfect.

    `chr_0002` cites `cast_nobody`, whom nobody declared, because a gate with
    nothing in it proves nothing about whether the gate works. The extents cover
    the first third of the source and no more, so the coverage read has something
    to report as well.

    `station` is what the human edit lands on later, so `cast_agent` is written to
    answer differently on a re-run — an edit that survives a re-run that would
    not have changed anything is not evidence of anything.
    """

    def __init__(self) -> None:
        self.runs = 0            # how many times cast_agent has been asked

    def __call__(self, agent: str, target: str | None) -> str:
        handler = getattr(self, agent, None)
        if handler is None:
            raise AssertionError(f"the script has no answer for {agent!r}")
        return handler(target)

    # ---- wave 1 ---------------------------------------------------------

    def synopsis_agent(self, target):
        # One node, no coordinate and no id in any field. Both absences are the
        # contract rather than a shortcut in the fixture: a synopsis that could be
        # resolved onto chrono's index would be a second account of one story.
        return envelope([{
            "cid": "syn_main",
            "premise": "A woman who maps a harbour is asked to hand over the one "
                       "page of it she has never shown anyone.",
            "follows": "Lila, who draws the bay, and Marco, who polices it.",
            "turns_on": "What is owed to a place by the person who knows it best.",
            "changes": "She stops being the only one who knows.",
            "costs": "The privacy that was the whole of her authority.",
            "ends_on": "The door is open and nobody has walked through it.",
            "not_this": "Not a theft, and not a mystery about the door — "
                        "everyone knows what is behind it.",
        }])

    def aesthetic_agent(self, target):
        return envelope([{
            "cid": "aes_rain_slick",
            "name": "rain-slick",
            "register": "wet stone, sodium light, fog that holds shape",
            "restraint": "no warm gold anywhere; the town is never cosy",
            "evidence": "(r0003-r0004)",
        }])

    def visuals_agent(self, target):
        return envelope([{
            "cid": "vis_bay_palette",
            "name": "Marrow Bay palette",
            "palette": "slate, brass, the one blue of the door",
            "evidence": "(r0003-r0005)",
        }])

    def cultures_agent(self, target):
        return envelope([{
            "cid": "cul_marrow_bay",
            "name": "Marrow Bay",
            "custom": "the pier keeps its own hours and its own dead",
            "evidence": "(r0003-r0003)",
        }])

    def species_agent(self, target):
        return envelope([{"cid": "spc_human", "name": "human", "evidence": "(r0003-r0003)"}])

    # ---- wave 2 ---------------------------------------------------------

    def cast_agent(self, target):
        self.runs += 1
        return envelope([
            {
                "cid": "cast_lila",
                "name": "Lila Chen",
                # Re-answered on every run, which is what makes the lock test mean
                # something: without the lock this field moves.
                "station": f"cartographer, reading {self.runs}",
                "note": f"pass {self.runs}",
                "evidence": "(r0003-r0004)",
                "tags": {"tier": "cast"},
            },
            {
                "cid": "cast_marco",
                "name": "Officer Marco Ruiz",
                "station": "harbour police",
                "evidence": "(r0006-r0006)",
                "tags": {"tier": "cast"},
            },
            {
                "cid": "xtr_fishermen",
                "label": "three fishermen",
                "evidence": "(r0006-r0006)",
                "tags": {"tier": "extra"},
            },
        ])

    def location_agent(self, target):
        if target is None:
            return envelope([
                {"cid": "loc_marrow_bay", "name": "Marrow Bay"},
                {"cid": "loc_pier", "name": "the pier"},
            ])
        return envelope([{
            "cid": target,
            "name": "Marrow Bay" if target == "loc_marrow_bay" else "the pier",
            "wrap": "written out in full on its own call",
            "evidence": "(r0009-r0009)",
        }])

    def prop_agent(self, target):
        return envelope([{
            "cid": "prop_compass",
            "name": "the brass compass",
            "function": "points toward secrets rather than north",
            "evidence": "(r0004-r0004)",
        }])

    # ---- wave 2.5 -------------------------------------------------------

    def dialogue_agent(self, target):
        # Every line in one answer. This is the agent that used to split itself
        # across passes, and the whole of the change is that it does not any
        # more: one call, the whole source, `has_more` false.
        return envelope([
            {"cid": "dlg_0001", "speaker": "cast_marco",
             "line": "The pier lights failed at 6:12.", "extent": "(r0007-r0007)"},
            {"cid": "dlg_0002", "speaker": "cast_marco",
             "line": "Same minute your compass spun.", "extent": "(r0007-r0008)"},
            {"cid": "dlg_0003", "speaker": "cast_lila",
             "line": "It wants the lighthouse.", "extent": "(r0015-r0015)"},
        ])

    # ---- wave 3 ---------------------------------------------------------

    def chrono_agent(self, target):
        # The index, whole, in one call. Its three continuation passes are what
        # broke `lane_seq` monotonicity in the live run: the third one restarted
        # mid-source, and an index that loses its place looks exactly like one
        # that did not.
        return envelope([
            {"cid": "lane_0001", "name": "the bay, present tense"},
            {"cid": "chr_0001", "lane": "lane_0001", "extent": "(r0003-r0005)",
             "body": "cast_lila finds the blue door that is on no map",
             "edges": [{"to": "cast_lila", "type": "cites", "span": [3, 5]}]},
            {"cid": "chr_0002", "lane": "lane_0001", "extent": "(r0006-r0008)",
             "body": "cast_marco brings word; cast_nobody is not named in any registry",
             "edges": [
                 {"to": "cast_marco", "type": "cites", "span": [6, 8]},
                 # An edge at an id nobody declared. Not refused, because it is
                 # the most informative thing an agent produces.
                 {"to": "cast_nobody", "type": "cites", "span": [6, 8]},
             ]},
            {"cid": "chr_0003", "lane": "lane_0001", "extent": "(r0009-r0011)",
             "body": "they follow the fog to loc_pier and open the door",
             "edges": [{"to": "cast_lila", "type": "cites", "span": [9, 11]}]},
        ])

    def relation_agent(self, target):
        return envelope([{
            "cid": "rel_0001", "from": "cast_lila", "to": "cast_marco",
            "kind": "neighbours who work the same night",
            "evidence": "(r0006-r0007)",
        }])

    def faction_agent(self, target):
        return envelope([{
            "cid": "fac_harbour_watch", "name": "the harbour watch",
            "evidence": "(r0006-r0006)",
        }])

    def narrative_agent(self, target):
        return envelope([
            {"cid": "nar_main", "name": "the main thread",
             "events": ["(r0003-r0005)", "(r0006-r0008)", "(r0009-r0011)"]},
            {"cid": "cfl_the_door", "name": "what the door costs to open"},
            {"cid": "ke_the_compass", "name": "the compass warms"},
        ])

    def thematic_agent(self, target):
        return envelope([{
            "cid": "thm_maps_and_missing", "name": "what a map leaves out",
            "evidence": "(r0003-r0003)",
        }])

    def lore_agent(self, target):
        return envelope([{
            "cid": "lore_blue_door", "name": "the blue door",
            "evidence": "(r0009-r0010)",
        }])

    # ---- wave 3.2 — the gated wave --------------------------------------

    def dlgx_agent(self, target):
        """One roster call, then one call per exchange.

        The roster call answers under `roster` and leaves `nodes` empty, because
        an exchange is a fan-out unit and not a node: nothing in the graph points
        at one, so nothing mints an id for one. Its number is an integer for the
        same reason — `ex_0001` has the shape of an ordinal id and would send
        the rehydrator after a node that must never exist.
        """
        if target is None:
            return envelope([], roster=[{
                "exchange": 1,
                "chr_ids": ["chr_0003"],
                "cast_ids": ["cast_lila"],
                "source_state": "quotes",
                "rule": "BALANCED — the source quotes here, so reword only",
                "evidence": ["(r0009-r0010)"],
            }])
        return envelope([{
            # Owned by the `chr_` the line is spoken inside. A bare `dlgx_0001`
            # is a number every exchange's call counts to on its own.
            "cid": "dlgx_chr_0003_0001",
            "speaker": "cast_lila",
            # dlgx_agent writes the words under `text`; dialogue_agent uses `line`.
            "text": "Then we map it, and we bring them home.",
            "rewords": "dlg_0003",
            "chr_id": "chr_0003",
            "exchange": 1,
            "tags": {"freedom": "balanced"},
        }])

    # ---- wave 3.5 -------------------------------------------------------

    def arc_agent(self, target):
        slug = (target or "cast_unknown").split("_", 1)[1]
        return envelope([{
            "cid": f"arc_{slug}", "subject": target,
            "shape": "from reading the world to walking into it",
            "edges": [{"to": target, "type": "belongs_to"}],
        }])

    def viewer_agent(self, target):
        from storyatom.waves.spec import viewer_assigned_cids

        assigned = viewer_assigned_cids(["chr_0001", "chr_0002", "chr_0003"], target)
        holds: list[str] = []
        nodes = []
        for cid in assigned:
            holds = [*holds, f"the audience has {cid}"]
            nodes.append({
                "cid": "vw_" + cid.removeprefix("chr_"),
                "chr_id": cid,
                "holds": list(holds),
                "disclosed": [],
                "withheld": [],
                "asymmetry": [],
                "tension": "waiting",
                "delivery": "restatement",
            })
        return envelope(nodes)

    def movement_action_agent(self, target):
        return envelope([{
            # Owned by the `chr_` this call was handed, which is the only id
            # space a call blind to its siblings can mint safely in.
            "cid": f"mov_{target or 'chr_0000'}_0001",
            "of": target,
            "action": "she goes down the piling hand over hand",
            "extent": "(r0009-r0010)",
        }])

    def states_agent(self, target):
        return envelope([{
            "cid": "state_lila_coat", "of": "cast_lila",
            "wearing": "a wet wool coat with the compass in the pocket",
            "edges": [{"to": "cast_lila", "type": "belongs_to"}],
        }])

    # ---- wave 4 ---------------------------------------------------------

    def scene_agent(self, target):
        return envelope([
            {"cid": "scene_0001", "heading": "INT. FLAT ABOVE THE CHANDLER'S — DUSK",
             "covers": ["chr_0001", "chr_0002"]},
            {"cid": "scene_0002", "heading": "EXT. THE PIER — NIGHT",
             "covers": ["chr_0003"]},
        ])

    # ---- wave 5 ---------------------------------------------------------

    def beat_agent(self, target):
        scene = target or "scene_0000"
        beat = f"beat_{scene}_0001"
        return envelope([
            {"cid": beat, "of": scene, "delivery_order": 1, "pace": "measured"},
            {"cid": f"evt_{beat}_0001", "of": beat, "delivery_order": 1,
             "what": "the compass turns"},
        ])

    # ---- wave 6 ---------------------------------------------------------

    def frame_agent(self, target):
        """One call per chunk, authoring every frame in it.

        The target is a `scene_`, the same chunk wave 7 lenses over, and each
        frame is `of` an `evt_` — but not one frame per event. `evt_` is the unit
        of happening and `frame_` is the unit of rendering; under a film scope an
        event may be covered by one, two or three frames. One is the low end of
        that band, and it is what this fixture writes: each scene gets one event
        on the scene's own ordinal, covered in a single picture. The multi-frame
        case is exercised where the coverage rule is, not here — this test is
        about the wave walk.
        """
        scene = target or "scene_0000"
        return envelope([{
            "cid": f"frame_{scene}_0001",
            "of": f"evt_beat_{scene}_0001_0001",
            "delivery_order": 1,
            "shot": "medium, the compass face filling the lower third",
            "delivers": ["dlg_0003", "dlgx_chr_0003_0001"],
            "edges": [{"to": "state_lila_coat", "type": "cites"}],
        }])

    # ---- wave 7 — three lenses, three disjoint fields --------------------

    def blocking_agent(self, target):
        return patches(self._frames(target, "position", "she is downstage of the piling"))

    def atmosphere_agent(self, target):
        rows = self._frames(target, "light", "sodium wash off the water")
        rows += self._frames(target, "weather", "fog, thickening")
        return patches(rows)

    def sfx_agent(self, target):
        return patches(self._frames(target, "sound", "the radio's static under everything"))


    @staticmethod
    def _frames(target, field, value):
        """One patch per frame in this chunk.

        The chunk is a `scene_` and a frame is owned by it, so the id of the
        frame to patch is derivable from the target rather than looked up.
        """
        return [{"cid": f"frame_{target or 'scene_0000'}_0001",
                 "field": field, "value": value}]


# --------------------------------------------------------------------------- #
# The run
# --------------------------------------------------------------------------- #

class EndToEndCase(unittest.TestCase):
    """One sandbox, one store, one grid, one policy — built once per test.

    Windows keeps a lock on an open SQLite file, so the close is registered
    before the rmtree; a leaked connection then fails in teardown rather than in
    the assertion that mattered.
    """

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="storyatom-e2e-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.sandbox = self.tmp / "sandboxes" / "blue-door"
        self.sandbox.mkdir(parents=True)

        self.grid = normalize([SAMPLE])
        source = self.sandbox / "source"
        source.mkdir(parents=True, exist_ok=True)
        (source / "grid.json").write_text(
            json.dumps(self.grid.to_dict(), ensure_ascii=False), encoding="utf-8"
        )

        self.store = Store.open(self.sandbox, "blue-door")
        self.addCleanup(self.store.close)
        self.policy = resolve_policy(
            "balanced", "full-feature", project="blue-door", run="run1"
        )
        self.script = Script()
        self.client = ScriptedClient(self.script)
        self.pool = ScriptedPool(self.client)
        self.prompts = StubPrompts()

    def runner(self, **kwargs) -> WaveRunner:
        return WaveRunner(
            store=self.store,
            grid=self.grid,
            policy=self.policy,
            client_pool=self.pool,
            prompts=self.prompts,
            sandbox=self.sandbox,
            **kwargs,
        )

    def run_front(self):
        return asyncio.run(self.runner().run(FRONT_WAVES))

    def run_all(self):
        """The front half, the gate, the release, then the back half."""
        front = self.run_front()
        gates.resume(self.store, "3.5", sandbox=self.sandbox)
        back = asyncio.run(self.runner().run(BACK_WAVES))
        return front, back

    # ---- helpers ---------------------------------------------------------

    def cids(self, prefix: str) -> list[str]:
        return [node.cid for node in self.store.nodes(prefix=prefix)]


class TestIntake(EndToEndCase):
    """Wave 0. Constraint 2 — fixed width, and every claim points in and out."""

    def test_the_grid_is_fixed_width_and_coordinate_addressable(self) -> None:
        self.assertGreater(len(self.grid.rows), 10)
        for row in self.grid.rows:
            self.assertEqual(len(row.text), ROW_WIDTH, f"r{row.r:04d} is not {ROW_WIDTH} wide")

        # Coordinates are 1-based, contiguous and arithmetic, not a search.
        self.assertEqual([row.r for row in self.grid.rows],
                         list(range(1, len(self.grid.rows) + 1)))

        # And a coordinate resolves back to the same characters every time, which
        # is the whole reason the width is fixed: a column position only means
        # something if two readers can count to it the same way.
        row = self.grid.row(3)
        assert row is not None
        span = Span(3, 4, 3, 12)
        self.assertEqual(self.grid.text_at(span), row.text[3:12].rstrip())
        self.assertEqual(span.render(), "(r0003c04-r0003c12)")

        # The payload form carries the coordinate on every line.
        rendered = self.grid.render()
        self.assertIn("r0003| ", rendered)


class TestWaves(EndToEndCase):
    """Waves 1 through 7, over one fake model, in one process."""

    def test_the_front_half_runs_and_stops_at_the_3_5_gate(self) -> None:
        report = self.run_front()

        self.assertEqual(report.stopped_at, "3.5")
        self.assertEqual([wave.wave for wave in report.waves], list(FRONT_WAVES))
        self.assertEqual(report.all_problems, [], "\n".join(report.all_problems))

        called = set(self.client.agents_called())
        self.assertIn("cast_agent", called)
        self.assertIn("dialogue_agent", called)
        self.assertIn("dlgx_agent", called)      # balanced, so the gated wave runs
        self.assertIn("states_agent", called)
        # And nothing below the gate was called.
        self.assertNotIn("scene_agent", called)
        self.assertNotIn("frame_agent", called)

    def test_under_strict_the_gated_wave_is_never_called(self) -> None:
        """Not a call that emits nothing — no call at all.

        The emptiness of `dlgx_` is the only way a STRICT run can be checked, and
        an agent that ran and chose to emit nothing is indistinguishable from one
        that ran and drifted.
        """
        self.policy = resolve_policy(
            "strict", "full-feature", project="blue-door", run="run1"
        )
        report = self.run_front()

        self.assertNotIn("dlgx_agent", self.client.agents_called())
        self.assertEqual(self.store.nodes(prefix="dlgx_"), [])
        wave = next(w for w in report.waves if w.wave == "3.2")
        self.assertEqual(wave.agents, [])
        self.assertEqual(wave.all_problems, [])
        self.assertEqual(gated_namespace_rows(self.store, self.policy), [])

    def test_the_gated_wave_tags_its_nodes_with_the_runs_tier(self) -> None:
        """`freedom/` is stamped only where code can know the answer.

        A gated agent's wave exists *because* the tier permitted it, so the tag is
        a fact about the run. Whether some other node was invented rather than
        attested is the agent's claim to make, and inferring it here would be code
        judging content — so nothing else carries the tag.
        """
        self.policy = resolve_policy(
            "creative", "full-feature", project="blue-door", run="run1"
        )
        self.run_front()

        authored = self.store.nodes(prefix="dlgx_")
        self.assertTrue(authored, "creative should have authored dialogue to tag")
        for node in authored:
            self.assertIn("freedom", dict(self.store.tags_for(node.cid)))

        # The run's tier is the default; the agent's own value refines it, and
        # refining is right rather than a disagreement to report. The one line
        # rewords a line the source quoted, which is the BALANCED rule — so it is
        # `balanced` even on a CREATIVE run, because the tier a line was
        # authorised under is a property of the line, not of the run.
        self.assertEqual(
            dict(self.store.tags_for("dlgx_chr_0003_0001")).get("freedom"), "balanced"
        )

        # Every other namespace is untagged, including the one that also writes
        # dialogue. `dlg_` is what the source said; no tier permitted it.
        for node in self.store.nodes(prefix="dlg_") + self.store.nodes(prefix="cast_"):
            self.assertNotIn("freedom", dict(self.store.tags_for(node.cid)))

    def test_the_freedom_tag_never_says_strict(self) -> None:
        # Under STRICT the wave is not called, so there are no nodes to carry a
        # tag. The record of a STRICT run is the emptiness, not a tag value.
        self.policy = resolve_policy(
            "strict", "full-feature", project="blue-door", run="run1"
        )
        self.run_front()
        for node in self.store.nodes():
            self.assertNotEqual(dict(self.store.tags_for(node.cid)).get("freedom"), "strict")

    def test_nodes_land_in_the_right_namespaces_at_the_right_waves(self) -> None:
        self.run_all()

        expected = {
            "syn_": "1", "aes_": "1", "vis_": "1", "cul_": "1", "spc_": "1",
            "cast_": "2", "xtr_": "2", "loc_": "2", "prop_": "2",
            "dlg_": "2.5",
            "chr_": "3", "lane_": "3", "rel_": "3", "fac_": "3",
            "nar_": "3", "cfl_": "3", "ke_": "3", "thm_": "3", "lore_": "3",
            "dlgx_": "3.2",
            "arc_": "3.5", "vw_": "3.5", "mov_": "3.5", "state_": "3.5",
            "scene_": "4",
            "beat_": "5", "evt_": "5",
            "frame_": "6",
        }
        for prefix, wave in expected.items():
            nodes = self.store.nodes(prefix=prefix)
            self.assertTrue(nodes, f"nothing landed in {prefix}")
            for node in nodes:
                self.assertEqual(node.wave, wave, f"{node.cid} is at wave {node.wave}")
                self.assertEqual(node.type, prefix.rstrip("_"))

        # The two dialogue namespaces are separate rows and stay that way. Flatten
        # them and a STRICT run can no longer be checked by reading whether a
        # namespace that should be empty is empty.
        self.assertEqual(self.cids("dlg_"), ["dlg_0001", "dlg_0002", "dlg_0003"])
        self.assertEqual(self.cids("dlgx_"), ["dlgx_chr_0003_0001"])

    def test_wave_7_patches_three_disjoint_fields_on_one_frame(self) -> None:
        self.run_all()

        frame = self.store.node("frame_scene_0001_0001")
        assert frame is not None
        for field in ("position", "light", "weather", "sound"):
            self.assertIn(field, frame.fields, f"{field} was never patched on")
        # state is no longer a wave-7 patch field (P10).
        self.assertNotIn("state", frame.fields)
        # frame_agent's own field is untouched by the three lenses.
        self.assertEqual(frame.fields["of"], "evt_beat_scene_0001_0001_0001")

    def test_a_fanout_shares_one_prefix_hash(self) -> None:
        """Segments 1..8 byte-identical across the fan-out; only 9 and 10 vary.

        The failure is invisible in the output — the answers still come back and
        they are still right — and shows up only on the invoice, forever.
        """
        front, back = self.run_all()

        fanned = 0
        for report in [r for wave in front.waves + back.waves for r in wave.agents]:
            if len(report.calls) < 2:
                continue
            fanned += 1
            hashes = {call.prefix_hash for call in report.calls}
            self.assertEqual(
                len(hashes), 1,
                f"{report.agent} assembled {len(hashes)} prefixes across "
                f"{len(report.calls)} calls",
            )
            # ...and the calls really were different calls. Every one of an
            # agent's calls is a different target now, because a target is asked
            # exactly once — a repeated target here would be a loop nobody wrote.
            self.assertEqual(
                len({call.target for call in report.calls}), len(report.calls)
            )
        self.assertGreaterEqual(fanned, 4, "no fan-out ran, so nothing was asserted")

    def test_nothing_after_wave_2_ever_receives_an_image(self) -> None:
        self.run_all()
        for call in self.client.calls:
            self.assertEqual(
                call["images"], [],
                f"{call['agent']} was handed {len(call['images'])} image(s)",
            )
        # And the routing rule that guarantees it, stated where it is decided.
        from storyatom.waves.spec import AGENTS

        for spec in AGENTS.values():
            if spec.reads_images:
                self.assertIn(spec.wave, ("1", "2"))

    def test_what_the_agent_wrote_is_what_the_store_holds(self) -> None:
        """Verbatim: every key, in the order written, including ones nothing reads."""
        self.run_front()
        node = self.store.node("chr_0002")
        assert node is not None
        # Key order preserved, and nothing removed. `cid`, `body` and `edges` are
        # *read* out of the object to fill the store's own columns and rows; they
        # stay in `fields` too, because a field the agent wrote and the store then
        # dropped is the one difference nobody can see afterwards.
        self.assertEqual(
            list(node.fields), ["cid", "lane", "extent", "body", "edges"]
        )
        self.assertEqual(len(self.store.edges_from("chr_0002")), 2)
        # The undeclared id is stored exactly as written, not repaired away.
        self.assertIn("cast_nobody", node.fields["body"])
        self.assertIsNone(self.store.node("cast_nobody"))


class TestGate(EndToEndCase):
    """The 3.5 gate — one rendered view of where the registries disagree."""

    def test_the_gate_payload_carries_the_report(self) -> None:
        report = self.run_front()
        payload = report.waves[-1].gate

        self.assertIsNotNone(payload, "the run did not stop at the 3.5 gate")
        assert payload is not None
        self.assertEqual(payload.wave, "3.5")
        self.assertEqual(payload.report_error, "")
        self.assertIsInstance(payload.report, GateReport)
        self.assertEqual(payload.report.scope, "full-feature")
        self.assertEqual(payload.report.freedom, "balanced")

        # A gate that shows six registries and a good intention is not a gate:
        # the dangling pointer and the uncovered source are both in front of the
        # person before the expensive half of the run starts.
        self.assertTrue(any(d.cid == "cast_nobody" for d in payload.dangling))
        self.assertTrue(payload.unclaimed)
        self.assertTrue(payload.new_nodes)

        rendered = payload.render()
        self.assertIn("# GATE — wave 3.5", rendered)
        self.assertIn("cast_nobody", rendered)

        # And it is on disk, where a person who walks away can still find it.
        stored = json.loads(
            gates.gate_path(self.sandbox, "3.5").read_text(encoding="utf-8")
        )
        self.assertFalse(stored["resumed"])
        self.assertIn("cast_nobody", json.dumps(stored["report"]))

    def test_an_unreleased_gate_stops_the_run_again(self) -> None:
        self.run_front()
        again = asyncio.run(self.runner().run(FRONT_WAVES))
        self.assertEqual(again.stopped_at, "3.5")

        gates.resume(self.store, "3.5", sandbox=self.sandbox)
        after = asyncio.run(self.runner().run(("3.5", "4")))
        self.assertEqual(after.stopped_at, "")

    def test_the_gated_namespace_count_is_read_on_every_run(self) -> None:
        """§10. Under balanced nothing is gated; under strict `dlgx_` is."""
        self.run_front()

        self.assertEqual(gated_namespace_rows(self.store, self.policy), [])

        strict = resolve_policy("strict", "full-feature", project="blue-door", run="run1")
        gated = gated_namespace_rows(self.store, strict)
        self.assertEqual([node.cid for node in gated], ["dlgx_chr_0003_0001"])
        # It counts rows. It does not read a line, delete anything or mark
        # anything stale.
        self.assertFalse(gated[0].stale)
        self.assertEqual(gated[0].fields["text"], "Then we map it, and we bring them home.")

        report = GateReport  # noqa: F841 - imported above for the isinstance check
        from storyatom.assistant.gate_report import gate_report

        strict_report = gate_report(self.store, self.grid, policy=strict)
        found = [f for f in strict_report.findings if f.kind == GATED]
        self.assertEqual(len(found), 1)
        self.assertIn("dlgx_chr_0003_0001", found[0].cids)


class TestHumanEdit(EndToEndCase):
    """The behaviour the whole architecture exists to provide.

    Everything else in this file can hold while this fails, and if it fails then
    nothing else matters: conversational editing is theatre unless a person's
    words survive the agent that is about to re-derive the same field.
    """

    def test_a_human_edit_survives_a_rerun(self) -> None:
        self.run_front()

        first = self.store.node("cast_lila")
        assert first is not None
        self.assertEqual(first.fields["station"], "cartographer, reading 1")

        # The edit goes through the SDK, the way a person makes one: propose,
        # look at what it would touch, approve.
        sdk = AssistantSDK(self.store, grid=self.grid, run="run1")
        proposal = sdk.propose(
            "cast_lila is the harbour's cartographer, not the town's",
            field="station",
            after="the harbour's cartographer",
        )
        self.assertEqual([(p.cid, p.field) for p in proposal.patches],
                         [("cast_lila", "station")])
        self.assertEqual(proposal.patches[0].before, "cartographer, reading 1")

        written = sdk.apply(proposal, approved_by="nik")
        self.assertTrue(written)
        self.assertEqual(self.store.node("cast_lila").fields["station"],
                         "the harbour's cartographer")
        # apply locks what it writes, because a re-running agent must read a
        # human decision as given and write around it.
        self.assertIn("station", self.store.locked_fields("cast_lila"))

        # Now re-run the wave that wrote it. cast_agent answers differently every
        # time, so an unlocked field would move.
        rerun = asyncio.run(self.runner().run_wave("2"))
        self.assertEqual(rerun.all_problems, [], "\n".join(rerun.all_problems))
        self.assertEqual(self.script.runs, 2, "cast_agent did not actually re-run")

        after = self.store.node("cast_lila")
        assert after is not None
        # THE ASSERTION. The person's words are still there.
        self.assertEqual(after.fields["station"], "the harbour's cartographer")
        # The agent was not blocked, it was informed: everything else it wrote on
        # the re-run did land, and the node is a new version rather than a
        # rewrite of the old one.
        self.assertEqual(after.fields["note"], "pass 2")
        self.assertEqual(after.version, 2)
        self.assertIn("station", after.locked)

        # The audit trail survived with it: the human's row is still readable
        # underneath the agent's later writes, and the lock it took is its own
        # reversible row beside it rather than folded into the edit.
        rows = [p for p in self.store.patches_for("cast_lila")
                if p.author.startswith("human:") and p.field == "station"]
        self.assertEqual([p.kind for p in rows], ["edit", "lock"])
        self.assertEqual(rows[0].before, "cartographer, reading 1")
        self.assertEqual(rows[0].after, "the harbour's cartographer")

    def test_an_edit_marks_its_dependents_and_re_runs_nothing(self) -> None:
        """Marked, never cascaded — one adjective must not become two thousand calls."""
        self.run_front()
        before = len(self.client.calls)

        sdk = AssistantSDK(self.store, grid=self.grid, run="run1")
        proposal = sdk.propose(
            "cast_lila should read younger", field="name", after="Lila Chen, 26"
        )
        sdk.apply(proposal, approved_by="nik")

        self.assertEqual(len(self.client.calls), before, "an edit made a model call")
        touched = [node for node in self.store.nodes() if node.stale]
        self.assertTrue(touched, "nothing downstream was marked")
        for node in touched:
            self.assertIn("cast_lila", node.stale_reason)


class TestPackage(EndToEndCase):
    """Wave 8 — the three artifacts a person actually opens."""

    def test_package_writes_the_graph_the_map_and_the_report(self) -> None:
        self.run_all()

        graph_path = write_graph(self.store, self.sandbox)
        pages = write_map(self.store, self.sandbox)
        report_path = write_report(
            self.store, self.sandbox, gate=None, policy=self.policy
        )

        self.assertEqual(graph_path, self.sandbox / Path(GRAPH_JSON))
        self.assertTrue(graph_path.is_file())
        self.assertEqual(report_path, self.sandbox / REPORT_MD)
        self.assertTrue(report_path.is_file())
        self.assertGreater(pages, 20)
        self.assertTrue((self.sandbox / MAP_DIR / "cast" / "cast_lila.md").is_file())

        graph = json.loads(graph_path.read_text(encoding="utf-8"))
        self.assertEqual(graph["project"], "blue-door")
        self.assertEqual(graph["counts"]["nodes"], len(self.store.nodes()))
        # Read full, write pointer: the store keeps ids and the view resolves them.
        bullet = next(n for n in graph["nodes"] if n["cid"] == "chr_0001")
        self.assertIn("cast_lila", bullet["fields"]["body"])
        self.assertIn("Lila Chen", bullet["rehydrated"]["fields"]["body"])
        # An id nothing declares stays visible, and is reported.
        missing = next(n for n in graph["nodes"] if n["cid"] == "chr_0002")
        self.assertIn("cast_nobody", missing["rehydrated"]["fields"]["body"])
        self.assertIn("cast_nobody", graph["unresolved"])

        # An authored line stays legible as authored in every rendered view.
        frame = next(n for n in graph["nodes"] if n["cid"] == "frame_scene_0001_0001")
        delivered = json.dumps(frame["rehydrated"]["fields"], ensure_ascii=False)
        self.assertIn("It wants the lighthouse.", delivered)          # dlg_
        self.assertIn("†Then we map it", delivered)                   # dlgx_

        text = report_path.read_text(encoding="utf-8")
        self.assertIn("# Story Atom Report — blue-door", text)
        self.assertIn("## Gated namespaces", text)
        self.assertIn("`cast_nobody`", text)
        self.assertIn("rows claimed by an extent-emitting node", text)

    def test_the_package_layer_does_not_mutate_the_store(self) -> None:
        self.run_all()
        before = json.dumps(
            [[n.guid, n.cid, n.version, n.fields, n.body] for n in self.store.nodes()],
            ensure_ascii=False, sort_keys=True,
        )
        write_graph(self.store, self.sandbox)
        write_map(self.store, self.sandbox)
        write_report(self.store, self.sandbox, gate=None, policy=self.policy)
        after = json.dumps(
            [[n.guid, n.cid, n.version, n.fields, n.body] for n in self.store.nodes()],
            ensure_ascii=False, sort_keys=True,
        )
        self.assertEqual(before, after)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
