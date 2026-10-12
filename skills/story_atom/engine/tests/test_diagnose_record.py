"""The record survives the run, and the comparison is worth believing.

Three claims carry this module and each has a test that would fail loudly if it
stopped being true.

**A fault explains a later fault.** A planted wave-2 id that breaks its own
grammar, and the wave-5 pointer at the id it should have been — the record has to
put the wave-2 one down as FIRST CAUSE and the wave-5 one as CONSEQUENCE of it.
A record that lists them as peers sends a person to fix the symptom.

**The same run twice compares as identical.** Not "roughly the same", identical:
nothing gone, nothing new, nothing moved. Every reading of `compare` after a
prompt edit rests on this, because a comparison with noise in it cannot tell an
improvement from its own jitter.

**A prompt edit is visible in the record.** The whole loop is *edit a prompt, run
again, compare*, and if the record cannot say the prompts moved then every
comparison across an edit is quietly claiming like for like.
"""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from storyatom.diagnose import record as R
from storyatom.diagnose.checks import Prompts


# --------------------------------------------------------------------------- #
# A sandbox on disk, small enough to read
# --------------------------------------------------------------------------- #

def write(path: Path, document: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, indent=2), encoding="utf-8")


def sandbox(root: Path, *, run: str = "run-1") -> Path:
    """A project directory with a status file and nothing else yet."""
    root.mkdir(parents=True, exist_ok=True)
    write(
        root / "status.json",
        {
            "project_id": root.name,
            "run": run,
            "scope": "full-feature",
            "creative_freedom": "balanced",
            "waves": ["1", "2", "5"],
        },
    )
    return root


def call(
    root: Path, wave: str, agent: str, target: str, document: dict,
    *, scope: str | None = None,
) -> None:
    """One call's artifacts, in the shape `waves.runner` leaves behind.

    `scope` writes the per-medium layout a scoped run uses at a branching wave;
    without it, the unscoped layout every run wrote before scopes reached the
    path and still writes when no medium was declared.
    """
    directory = root / "agents" / f"wave_{wave}" / agent
    if scope:
        directory = directory / scope
    write(directory / f"{target}.output.json", document)
    write(
        directory / f"{target}.usage.json",
        {
            "agent": agent,
            "wave": wave,
            "finish_reason": "stop",
            "target": None if target == "main" else target,
            "parsed": True,
            "writes": [
                row["cid"]
                for row in document.get("nodes") or []
                if isinstance(row, dict) and isinstance(row.get("cid"), str)
            ],
            "problems": [],
        },
    )


# The planted fault, and the fault it causes.
#
# `cast_agent` mints a NAMED id and canon spells those lowercase. `cast_Lyra`
# breaks its own grammar, so the node is never the id anybody downstream was
# told to expect.
BAD_CAST = "cast_Lyra"
# ...and `beat_agent` five waves later writes the id it was expecting, in prose,
# which is the form `canon` says ids take in running text and the one nobody
# notices is broken.
WANTED_CAST = "cast_lyra"


def planted(root: Path) -> Path:
    """A run with a wave-2 first cause and its wave-5 consequence."""
    sandbox(root)
    call(root, "2", "cast_agent", "main", {
        "nodes": [{
            "cid": BAD_CAST,
            "name": "Lyra",
            "first_seen": "r0019",
        }],
        "has_more": False,
    })
    call(root, "5", "beat_agent", "scene_0001", {
        "nodes": [{
            "cid": "beat_scene_0001_0001",
            "summary": f"{WANTED_CAST} walks home along the shelf.",
            "extent": "r0019-r0031",
        }],
        "has_more": False,
    })
    return root


class Fixture(unittest.TestCase):
    """A temp directory per test, removed after. No network, no store."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="storyatom-record-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)


# --------------------------------------------------------------------------- #
# First cause and consequence
# --------------------------------------------------------------------------- #

class Attribution(Fixture):

    def setUp(self) -> None:
        super().setUp()
        self.record = R.observe(planted(self.tmp / "project"))

    def _one(self, agent: str, check: str) -> R.Recorded:
        rows = [
            row
            for row in self.record.findings
            if row.finding.agent == agent and row.finding.check == check
        ]
        self.assertEqual(
            len(rows), 1, f"expected exactly one {agent}/{check}, got {len(rows)}"
        )
        return rows[0]

    def test_the_wave_2_fault_is_the_first_cause(self):
        row = self._one("cast_agent", "identity_grammar")
        self.assertEqual(row.cause, R.CAUSE_FIRST)
        self.assertEqual(row.because, ())
        self.assertIn(BAD_CAST, row.finding.offending)

    def test_the_wave_5_fault_is_a_consequence_of_it(self):
        row = self._one("beat_agent", "pointer_dangling_prose")
        self.assertEqual(row.cause, R.CAUSE_CONSEQUENCE)
        self.assertEqual(
            row.because, (R.finding_key(self._one("cast_agent", "identity_grammar").finding),)
        )
        # The reasoning, on the record, so a reader can disagree with it.
        self.assertEqual(row.upstream, ("cast_",))

    def test_the_findings_come_back_in_wave_order(self):
        waves = [R._wave_index(row.finding.wave) for row in self.record.findings]
        self.assertEqual(waves, sorted(waves))

    def test_the_same_fault_without_its_cause_is_a_first_cause(self):
        """The other half of the rule, and the half that keeps it honest.

        Same dangling pointer, but `cast_agent` wrote a well-formed id this time
        and simply never minted that one. Nothing upstream was reported, so the
        wave-5 finding is where the trouble starts.
        """
        root = sandbox(self.tmp / "clean")
        call(root, "2", "cast_agent", "main", {
            "nodes": [{"cid": "cast_kirya", "name": "Kirya", "first_seen": "r0019"}],
            "has_more": False,
        })
        call(root, "5", "beat_agent", "scene_0001", {
            "nodes": [{
                "cid": "beat_scene_0001_0001",
                "summary": f"{WANTED_CAST} walks home along the shelf.",
                "extent": "r0019-r0031",
            }],
            "has_more": False,
        })
        found = [
            row
            for row in R.observe(root).findings
            if row.finding.check == "pointer_dangling_prose"
        ]
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].cause, R.CAUSE_FIRST)

    def test_it_records_what_it_was_observing(self):
        head = self.record.observed
        self.assertEqual(head.run, "run-1")
        self.assertEqual(head.scope, "full-feature")
        self.assertEqual(head.freedom, "balanced")
        self.assertTrue(head.prompt_hash, "the prompt set has to be hashed")
        self.assertIn("cast_agent", head.role_hashes)

    def test_it_counts_what_each_agent_wrote(self):
        by_agent = {row.agent: row for row in self.record.seen}
        self.assertEqual(by_agent["cast_agent"].emitted, 1)
        self.assertEqual(by_agent["cast_agent"].calls, 1)
        self.assertEqual(by_agent["beat_agent"].emitted, 1)

    def test_a_finding_cites_a_path_that_opens(self):
        row = self._one("cast_agent", "identity_grammar")
        self.assertTrue(row.finding.where.startswith("agents/wave_2/cast_agent/"))
        artifact = row.finding.where.split(" ")[0]
        self.assertTrue((self.tmp / "project" / artifact).is_file())


# --------------------------------------------------------------------------- #
# Nothing to read, and nothing that raises over it
# --------------------------------------------------------------------------- #

class Quiet(Fixture):

    def test_an_empty_sandbox_observes_to_an_empty_record(self):
        record = R.observe(sandbox(self.tmp / "empty"))
        self.assertEqual(record.findings, ())
        self.assertTrue(record.notes, "it has to say there was nothing to check")

    def test_a_response_that_did_not_parse_is_read_anyway(self):
        root = sandbox(self.tmp / "broken")
        directory = root / "agents" / "wave_2" / "cast_agent"
        directory.mkdir(parents=True)
        (directory / "main.output.json").write_text("{ nodes: [", encoding="utf-8")
        record = R.observe(root)
        seen = {row.agent: row for row in record.seen}
        self.assertEqual(seen["cast_agent"].unparsed, 1)
        self.assertTrue(
            any(row.finding.check == "envelope_parse" for row in record.findings)
        )

    def test_a_missing_store_is_a_note_and_not_a_failure(self):
        record = R.observe(planted(self.tmp / "nostore"))
        self.assertTrue(record.observed.store_note)
        self.assertIn(record.observed.store_note, record.notes)


# --------------------------------------------------------------------------- #
# Four media in one sandbox
# --------------------------------------------------------------------------- #

class BothLayouts(Fixture):
    """The reader has to find artifacts under the old shape and the new one.

    One project holds every cut, so at a wave the medium branches at the same
    agent has one directory per scope. Before that layout existed all four wrote
    one set of files and only the last survived — the record then described one
    medium and was read as though it described the run.
    """

    def beat(self, cid: str) -> dict:
        return {
            "nodes": [{
                "cid": cid,
                "summary": "Lyra walks home along the shelf.",
                "extent": "r0019-r0031",
            }],
            "has_more": False,
        }

    def test_each_medium_is_its_own_run_and_none_of_them_is_lost(self):
        root = sandbox(self.tmp / "four")
        for scope in ("comic", "feature-length", "trailer"):
            call(root, "5", "beat_agent", "scene_0001",
                 self.beat(f"beat_{scope[:4]}_0001"), scope=scope)

        record = R.observe(root)

        rows = [row for row in record.seen if row.agent == "beat_agent"]
        self.assertEqual(sorted(row.scope for row in rows),
                         ["comic", "feature-length", "trailer"])
        # Three calls in three places, not one row counting three.
        self.assertEqual([row.calls for row in rows], [1, 1, 1])

    def test_an_unscoped_run_beside_a_scoped_one_is_two_runs(self):
        root = sandbox(self.tmp / "mixed")
        call(root, "5", "beat_agent", "scene_0001", self.beat("beat_plain_0001"))
        call(root, "5", "beat_agent", "scene_0001", self.beat("beat_comic_0001"),
             scope="comic")

        record = R.observe(root)

        rows = [row for row in record.seen if row.agent == "beat_agent"]
        self.assertEqual(sorted(row.scope for row in rows), ["", "comic"])

    def test_a_finding_from_a_scoped_run_cites_the_scoped_path(self):
        """A citation that opens another medium's file is worse than none."""
        root = sandbox(self.tmp / "cited")
        call(root, "2", "cast_agent", "main", {
            "nodes": [{"cid": BAD_CAST, "name": "Lyra", "first_seen": "r0019"}],
            "has_more": False,
        }, scope="comic")

        record = R.observe(root)

        cited = [
            row.finding.where for row in record.findings
            if row.finding.agent == "cast_agent"
        ]
        self.assertTrue(cited)
        for where in cited:
            self.assertTrue(where.startswith("agents/wave_2/cast_agent/comic/"))
            self.assertTrue((root / where.split(" ")[0]).is_file())


# --------------------------------------------------------------------------- #
# Persistence
# --------------------------------------------------------------------------- #

class Persistence(Fixture):

    def test_it_lands_under_diagnose_and_rolls_up_latest(self):
        root = planted(self.tmp / "project")
        written = R.save(R.observe(root), root)
        self.assertEqual(written.parent, root / R.DIAGNOSE_DIR)
        self.assertTrue((root / R.DIAGNOSE_DIR / R.LATEST).is_file())
        self.assertIn("run-1", written.name)

    def test_a_second_observation_never_overwrites_the_first(self):
        """The whole requirement. Console output that dies with the terminal is
        what this file exists instead of."""
        root = planted(self.tmp / "project")
        record = R.observe(root)
        first = R.save(record, root)
        second = R.save(record, root)          # same timestamp, same run
        self.assertNotEqual(first, second)
        self.assertTrue(first.is_file())
        self.assertEqual(len(R.history(root)), 2)

    def test_it_round_trips(self):
        root = planted(self.tmp / "project")
        before = R.observe(root)
        after = R.load(R.save(before, root))
        self.assertEqual(after.findings, before.findings)
        self.assertEqual(after.observed, before.observed)
        self.assertEqual(after.seen, before.seen)

    def test_history_is_oldest_first_and_skips_the_roll_up(self):
        root = planted(self.tmp / "project")
        R.save(R.observe(root, at="2026-01-01T00:00:00+00:00"), root)
        R.save(R.observe(root, at="2026-02-01T00:00:00+00:00"), root)
        taken = R.history(root)
        self.assertEqual(
            [r.observed_at for r in taken],
            ["2026-01-01T00:00:00+00:00", "2026-02-01T00:00:00+00:00"],
        )
        self.assertEqual(R.latest(root).observed_at, "2026-02-01T00:00:00+00:00")

    def test_a_corrupt_observation_does_not_lose_the_others(self):
        root = planted(self.tmp / "project")
        R.save(R.observe(root, at="2026-01-01T00:00:00+00:00"), root)
        directory = root / R.DIAGNOSE_DIR
        (directory / "20260301T000000Z-junk.json").write_text(
            "not json", encoding="utf-8"
        )
        # And a well-formed JSON file that is not one of these at all.
        (directory / "20260302T000000Z-notes.json").write_text(
            '{"hello": "world"}', encoding="utf-8"
        )
        self.assertEqual(len(R.history(root)), 1)

    def test_history_of_a_project_never_observed_is_empty(self):
        """It must not go looking for records among `status.json`."""
        root = planted(self.tmp / "fresh")
        self.assertEqual(R.history(root), [])
        self.assertIsNone(R.latest(root))

    def test_it_writes_nowhere_but_diagnose(self):
        root = planted(self.tmp / "project")
        before = sorted(p.relative_to(root).as_posix() for p in root.rglob("*"))
        R.save(R.observe(root), root)
        after = sorted(p.relative_to(root).as_posix() for p in root.rglob("*"))
        added = set(after) - set(before)
        self.assertTrue(added)
        for path in added:
            self.assertTrue(path.startswith(R.DIAGNOSE_DIR), path)


# --------------------------------------------------------------------------- #
# Compare — the tuning loop
# --------------------------------------------------------------------------- #

class Compare(Fixture):

    def test_the_same_sandbox_twice_compares_as_identical(self):
        root = planted(self.tmp / "project")
        delta = R.compare(R.observe(root), R.observe(root))
        self.assertTrue(delta.identical)
        self.assertEqual(delta.gone, ())
        self.assertEqual(delta.new, ())
        self.assertEqual(delta.moved, ())
        self.assertTrue(delta.unchanged)
        self.assertTrue(delta.comparable)
        self.assertFalse(delta.prompt_set_changed)
        self.assertEqual(delta.prompts_changed, ())

    def test_a_fixed_fault_reads_as_gone(self):
        before = R.observe(planted(self.tmp / "before"))

        after_root = sandbox(self.tmp / "after")
        call(after_root, "2", "cast_agent", "main", {
            "nodes": [{"cid": WANTED_CAST, "name": "Lyra", "first_seen": "r0019"}],
            "has_more": False,
        })
        call(after_root, "5", "beat_agent", "scene_0001", {
            "nodes": [{
                "cid": "beat_scene_0001_0001",
                "summary": f"{WANTED_CAST} walks home along the shelf.",
                "extent": "r0019-r0031",
            }],
            "has_more": False,
        })
        delta = R.compare(before, R.observe(after_root))

        gone = {row.check for row in delta.gone}
        self.assertIn("identity_grammar", gone)
        self.assertIn("pointer_dangling_prose", gone, "the consequence goes with it")
        self.assertEqual(delta.new, ())
        self.assertFalse(delta.identical)

    def test_a_count_that_moves_is_one_row_and_not_two(self):
        """`142 collisions -> 0` is the headline. `142 gone, 0 new` is not."""
        root = sandbox(self.tmp / "before")
        call(root, "2", "cast_agent", "main", {
            "nodes": [{"cid": "cast_A"}, {"cid": "cast_B"}, {"cid": "cast_C"}],
            "has_more": False,
        })
        before = R.observe(root)

        after_root = sandbox(self.tmp / "after")
        call(after_root, "2", "cast_agent", "main", {
            "nodes": [{"cid": "cast_A"}, {"cid": "cast_bok"}, {"cid": "cast_lyra"}],
            "has_more": False,
        })
        delta = R.compare(before, R.observe(after_root))

        moved = [row for row in delta.moved if row.check == "identity_grammar"]
        self.assertEqual(len(moved), 1)
        self.assertEqual((moved[0].before, moved[0].after), (3, 1))
        self.assertIn("identity_grammar 3 → 1", delta.headlines())

    def test_a_different_scope_is_not_like_for_like(self):
        left = planted(self.tmp / "left")
        right = planted(self.tmp / "right")
        status = json.loads((right / "status.json").read_text(encoding="utf-8"))
        status["scope"] = "trailer"
        write(right / "status.json", status)
        delta = R.compare(R.observe(left), R.observe(right))
        self.assertFalse(delta.comparable)
        self.assertTrue(any("scope" in reason for reason in delta.reasons))


# --------------------------------------------------------------------------- #
# The prompt hash — what makes tuning measurable
# --------------------------------------------------------------------------- #

class PromptSet(Fixture):

    def prompts(self, name: str, body: str) -> Prompts:
        root = self.tmp / name
        cast = root / "agents" / "cast_agent"
        beat = root / "agents" / "beat_agent"
        cast.mkdir(parents=True, exist_ok=True)
        beat.mkdir(parents=True, exist_ok=True)
        (cast / "1_role.md").write_text(body, encoding="utf-8")
        (cast / "2_emit.md").write_text(
            "## A worked answer — `cast_agent`\n\n```json\n"
            + json.dumps({"nodes": [{"cid": "cast_lyra"}]})
            + "\n```\n",
            encoding="utf-8",
        )
        (beat / "1_role.md").write_text(
            "## What you emit\nnodes\n", encoding="utf-8"
        )
        return Prompts(root=root)

    def test_an_observation_after_a_prompt_change_records_a_different_hash(self):
        root = planted(self.tmp / "project")
        before = R.observe(root, prompts=self.prompts("v1", "## What you emit\nnodes\n"))
        after = R.observe(
            root,
            prompts=self.prompts("v2", "## What you emit\nnodes, lowercase always\n"),
        )
        self.assertNotEqual(
            before.observed.prompt_hash, after.observed.prompt_hash,
            "an edited prompt set has to hash differently",
        )

    def test_the_delta_names_the_agent_whose_prompt_moved(self):
        root = planted(self.tmp / "project")
        before = R.observe(root, prompts=self.prompts("v1", "## What you emit\nnodes\n"))
        after = R.observe(
            root,
            prompts=self.prompts("v2", "## What you emit\nnodes, lowercase always\n"),
        )
        delta = R.compare(before, after)
        self.assertTrue(delta.prompt_set_changed)
        self.assertEqual(delta.prompts_changed, ("cast_agent",))
        # And the findings themselves did not move, which is the point of saying
        # so: the prompts changed and nothing got better.
        self.assertTrue(delta.identical)

    def test_an_unchanged_prompt_set_hashes_the_same(self):
        root = planted(self.tmp / "project")
        one = self.prompts("same", "## What you emit\nnodes\n")
        self.assertEqual(
            R.observe(root, prompts=one).observed.prompt_hash,
            R.observe(root, prompts=one).observed.prompt_hash,
        )

    def test_the_hash_covers_the_overlays_too(self):
        """Not just `agents/`. A scope overlay is in the payload as much as the
        role file is, and an edit to one is an edit to what the agent was told."""
        prompts = self.prompts("overlay", "## What you emit\nnodes\n")
        first, _, _ = R.prompt_hashes(prompts.root)
        dest = prompts.root / "shared_context" / "scope"
        dest.mkdir(parents=True, exist_ok=True)
        (dest / "trailer.md").write_text("short", encoding="utf-8")
        second, _, _ = R.prompt_hashes(prompts.root)
        self.assertNotEqual(first, second)


if __name__ == "__main__":
    unittest.main()
