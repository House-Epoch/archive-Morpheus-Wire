"""Reading a per-medium run back, and noticing when one overwrote another.

Two halves, one fault. `sandbox/artifacts.walk_agent_dirs` is the only thing in
the system that knows `agents/` has two shapes — the unscoped directory every run
wrote before scopes reached the path and still writes when no medium was
declared, and the per-scope directory a per-medium run writes at a branching
wave. `scripts/run_scopes.py`'s census is what catches the case where the layout
is right and something wrote over it anyway.

The second half matters more than it looks. The original fault ran to completion
four times, reported success four times, and left one set of files: nothing said
a path had been replaced. A layout that fixes it is worth nothing if the next
overwrite is equally quiet.
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from storyatom.sandbox import paths as P
from storyatom.sandbox.artifacts import walk_agent_dirs

ROOT = Path(__file__).resolve().parents[1]


def _load_run_scopes():
    """`scripts/run_scopes.py` as a module. It is a script, not a package."""
    path = ROOT / "scripts" / "run_scopes.py"
    spec = importlib.util.spec_from_file_location("run_scopes_under_test", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


run_scopes = _load_run_scopes()


class ArtifactTreeTestCase(unittest.TestCase):

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="storyatom-artifacts-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def write_call(self, wave: str, agent: str, scope: str | None, target: str) -> Path:
        """One agent's call, as the runner leaves it: prefix, prompt, output, usage."""
        directory = self.tmp / P.agent_dir(wave, agent, scope)
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "prefix.md").write_text(
            f"# SOURCE\nscope={scope or '(none)'}\n", encoding="utf-8"
        )
        (directory / f"{target}.prompt.md").write_text("# THE ASK\n", encoding="utf-8")
        (directory / f"{target}.output.json").write_text(
            json.dumps({"nodes": [{"cid": "arc_0001"}]}), encoding="utf-8"
        )
        (directory / f"{target}.usage.json").write_text(
            json.dumps({"target": target, "finish_reason": "stop"}), encoding="utf-8"
        )
        return directory


# --------------------------------------------------------------------------- #
# The reader
# --------------------------------------------------------------------------- #

class TestWalkAgentDirs(ArtifactTreeTestCase):

    def test_it_finds_the_layout_a_run_before_scopes_wrote(self) -> None:
        """The old shape is not a legacy case to migrate; it is still written."""
        self.write_call("3.5", "arc_agent", None, "cast_ren")

        found = walk_agent_dirs(self.tmp)

        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].agent, "arc_agent")
        self.assertEqual(found[0].wave, "3.5")
        self.assertEqual(found[0].scope, "")
        self.assertEqual(found[0].rel, "agents/wave_3.5/arc_agent")
        self.assertEqual([p.name for p in found[0].outputs()], ["cast_ren.output.json"])

    def test_it_finds_one_run_per_medium_under_the_scoped_layout(self) -> None:
        for scope in ("comic", "feature-length", "trailer"):
            self.write_call("3.5", "arc_agent", scope, "cast_ren")

        found = walk_agent_dirs(self.tmp)

        self.assertEqual([f.scope for f in found], ["comic", "feature-length", "trailer"])
        self.assertTrue(all(f.agent == "arc_agent" for f in found))
        # Four media are four sets of calls over four different indexes, so they
        # are four entries. Merging them would report one medium's coverage
        # against another's source.
        self.assertEqual(len({f.path for f in found}), 3)

    def test_both_layouts_under_one_agent_are_two_runs_and_not_a_conflict(self) -> None:
        """A project run once unscoped and once as a comic really did both.

        There is nothing to resolve here. The loose files are one call and the
        subdirectory is another, and a reader that picked a winner would be
        hiding half of what was paid for.
        """
        self.write_call("3.5", "arc_agent", None, "cast_ren")
        self.write_call("3.5", "arc_agent", "comic", "cast_ren")

        found = walk_agent_dirs(self.tmp)

        self.assertEqual([f.scope for f in found], ["", "comic"])
        self.assertEqual(
            [f.rel for f in found],
            ["agents/wave_3.5/arc_agent", "agents/wave_3.5/arc_agent/comic"],
        )

    def test_an_agent_with_only_scope_directories_reports_no_unscoped_run(self) -> None:
        """An empty unscoped entry would read the same as a call that never happened."""
        self.write_call("3.5", "arc_agent", "comic", "cast_ren")

        self.assertEqual([f.scope for f in walk_agent_dirs(self.tmp)], ["comic"])

    def test_nothing_falls_back_from_one_medium_to_another(self) -> None:
        """Asking for a medium that has no artifacts is answered with none.

        A silently substituted prefix is the whole failure: what made the live
        run unauditable was that the wrong medium's file was sitting where the
        right one was looked for.
        """
        self.write_call("3.5", "arc_agent", "comic", "cast_ren")

        found = walk_agent_dirs(self.tmp)

        self.assertEqual([f.scope for f in found if f.scope == "trailer"], [])
        self.assertEqual([f.scope for f in found if f.scope == ""], [])

    def test_it_walks_in_wave_order_and_puts_an_unknown_wave_last(self) -> None:
        self.write_call("6", "frame_agent", "comic", "scene_0001")
        self.write_call("2", "cast_agent", None, "main")
        self.write_call("99", "mystery_agent", None, "main")

        self.assertEqual(
            [(f.wave, f.agent) for f in walk_agent_dirs(self.tmp)],
            [("2", "cast_agent"), ("6", "frame_agent"), ("99", "mystery_agent")],
        )

    def test_a_sandbox_with_no_agents_directory_reads_as_empty(self) -> None:
        self.assertEqual(walk_agent_dirs(self.tmp), [])


# --------------------------------------------------------------------------- #
# The harness check
# --------------------------------------------------------------------------- #

class TestOverwriteCensus(ArtifactTreeTestCase):

    def agents_root(self) -> Path:
        return self.tmp / P.AGENTS_DIR

    def test_a_census_attributes_each_write_to_the_scope_that_made_it(self) -> None:
        before = run_scopes.census(self.agents_root())
        self.write_call("3.5", "arc_agent", "comic", "cast_ren")
        after = run_scopes.census(self.agents_root())

        wrote = run_scopes.written_since(before, after)

        self.assertIn("wave_3.5/arc_agent/comic/prefix.md", wrote)
        self.assertEqual(len(wrote), 4)

    def test_two_scopes_writing_their_own_directories_do_not_collide(self) -> None:
        wrote: dict[str, set[str]] = {}
        before = run_scopes.census(self.agents_root())
        for scope in ("comic", "trailer"):
            self.write_call("3.5", "arc_agent", scope, "cast_ren")
            after = run_scopes.census(self.agents_root())
            wrote[scope] = run_scopes.written_since(before, after)
            before = after

        self.assertEqual(run_scopes.collisions(wrote), {})
        self.assertTrue(run_scopes.report_collisions(wrote, self.agents_root()))

    def test_the_old_layout_is_caught_as_a_collision_rather_than_passing(self) -> None:
        """The fault itself, run through the check that would have found it.

        Both media write `agents/wave_3.5/arc_agent/` and the second call
        replaces the first's files. The bytes are the only thing that differs and
        the paths are identical, which is why the check watches paths and mtimes
        rather than reading the layout back.
        """
        wrote: dict[str, set[str]] = {}
        before = run_scopes.census(self.agents_root())
        for scope in ("comic", "trailer"):
            self.write_call("3.5", "arc_agent", None, "cast_ren")
            after = run_scopes.census(self.agents_root())
            wrote[scope] = run_scopes.written_since(before, after)
            before = after

        clashing = run_scopes.collisions(wrote)

        self.assertIn("wave_3.5/arc_agent/prefix.md", clashing)
        self.assertEqual(
            sorted(clashing["wave_3.5/arc_agent/prefix.md"]), ["comic", "trailer"]
        )
        self.assertFalse(run_scopes.report_collisions(wrote, self.agents_root()))

    def test_a_rewrite_of_identical_bytes_is_still_a_collision(self) -> None:
        """The live fault's four prefixes were not all different.

        Five of wave 3's six lenses are scope-blind, so four media send them the
        same payload — and they are still four calls, four bills and four
        answers, three of which the fifth file no longer holds. A check that only
        noticed changed content would call that clean.
        """
        directory = self.tmp / P.agent_dir("3", "relation_agent", None)
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / "prefix.md"

        wrote: dict[str, set[str]] = {}
        before = run_scopes.census(self.agents_root())
        for n, scope in enumerate(("comic", "trailer"), start=1):
            # Byte-identical content, written twice. The clock is stamped rather
            # than read, so the test asserts the rule and not the filesystem's
            # timestamp granularity — two real calls seconds apart are what this
            # stands for.
            path.write_text("# SOURCE\nidentical\n", encoding="utf-8")
            os.utime(path, ns=(n * 10 ** 9, n * 10 ** 9))
            after = run_scopes.census(self.agents_root())
            wrote[scope] = run_scopes.written_since(before, after)
            before = after

        self.assertIn("wave_3/relation_agent/prefix.md", run_scopes.collisions(wrote))

    def test_a_scope_that_wrote_nothing_is_not_reported_as_clean(self) -> None:
        """A collision check over an empty set always passes, and says nothing."""
        wrote = {"comic": set(), "trailer": set()}

        self.assertEqual(run_scopes.collisions(wrote), {})
        self.assertFalse(run_scopes.report_collisions(wrote, self.agents_root()))

    def test_the_harness_plan_and_the_roster_agree_on_which_waves_branch(self) -> None:
        """A wave that branches and is run once serves four media from one call."""
        from storyatom.waves.spec import SCOPE_BRANCHING_WAVES

        self.assertEqual(set(run_scopes.SHARED_WAVES) & set(SCOPE_BRANCHING_WAVES), set())
        self.assertEqual(set(SCOPE_BRANCHING_WAVES) - set(run_scopes.SCOPED_WAVES), set())


if __name__ == "__main__":
    unittest.main()
