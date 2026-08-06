"""Prompt-cache boundary audit — does it find the break where the break is?

The whole value of the audit is one number: how many stable bytes sit *behind*
the first byte that varies. Getting that wrong in either direction is worse than
not measuring — an overstatement invites a refactor that pays for nothing, and an
understatement hides the refactor that pays for itself. So the cases below build
sandboxes whose answer is known by construction.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from audit_prompt_cache import (  # noqa: E402
    ROLES,
    Bundle,
    audit_wires,
    blocks,
    common_prefix,
    load_bundles,
    offline_agent,
    role_system,
    shared_stack,
)


def write_bundle(root: Path, phase: str, slug: str, system: str, user: str) -> None:
    path = root / "agents" / phase
    path.mkdir(parents=True, exist_ok=True)
    (path / f"prompt_bundle.{slug}.md").write_text(
        f"# {slug.upper()}\n\n- freedom: balanced · scope: full-feature\n\n"
        f"## SYSTEM\n\n{system}\n\n## USER\n\n{user}",
        encoding="utf-8",
    )


class CommonPrefixTests(unittest.TestCase):
    def test_identical_strings_share_everything(self):
        self.assertEqual(common_prefix(["abcdef", "abcdef"]), 6)

    def test_break_is_the_first_differing_byte(self):
        self.assertEqual(common_prefix(["abcdef", "abcXef"]), 3)

    def test_shortest_string_bounds_the_prefix(self):
        self.assertEqual(common_prefix(["abc", "abcdef", "abcxy"]), 3)

    def test_a_single_call_shares_its_whole_self(self):
        # One call has nothing to match against; the report says so rather than
        # claiming a full-length cacheable prefix.
        self.assertEqual(common_prefix(["abcdef"]), 6)

    def test_no_calls_is_zero_not_a_crash(self):
        self.assertEqual(common_prefix([]), 0)


class BlockSplitTests(unittest.TestCase):
    def test_sections_split_on_h2_and_keep_order(self):
        text = "lead in\n## ONE\nbody one\n## TWO\nbody two\n"
        got = [h for h, _ in blocks(text)]
        self.assertEqual(got, ["(preamble)", "## ONE", "## TWO"])

    def test_text_with_no_headers_is_one_block(self):
        self.assertEqual([h for h, _ in blocks("flat text")], ["(unsectioned)"])

    def test_bodies_reassemble_into_the_original(self):
        text = "lead\n## A\naaa\n## B\nbbb"
        self.assertEqual("".join(b for _, b in blocks(text)), text)


class BundleLoadTests(unittest.TestCase):
    def test_system_and_user_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_bundle(root, "phase_06_frames", "frame_evt_001", "SYS BODY", "## SOURCE GRID\nrows")
            loaded = load_bundles(root)
            self.assertEqual(len(loaded), 1)
            self.assertEqual(loaded[0].phase, "phase_06_frames")
            self.assertEqual(loaded[0].system, "SYS BODY")
            self.assertTrue(loaded[0].user.startswith("## SOURCE GRID"))
            self.assertEqual(loaded[0].truncated, 0)

    def test_a_clipped_artifact_reports_what_it_dropped(self):
        # BUNDLE_CHARS clips a large prompt and states the omission in the file.
        # Counting that notice as prompt text would inflate every figure that
        # follows it, so it is stripped and recorded instead.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_bundle(
                root,
                "phase_05_pages",
                "pages_p0",
                "SYS",
                "## SOURCE GRID\nkept\n\n[... 12,345 of 400,000 characters omitted from this "
                "artifact — the model received all 400,000 ...]\n",
            )
            loaded = load_bundles(root)
            self.assertEqual(loaded[0].truncated, 12_345)
            self.assertNotIn("omitted", loaded[0].user)

    def test_wire_order_is_system_then_user(self):
        b = Bundle("p", "r", "S", "U", 0)
        self.assertEqual(b.wire, "S\nU")


class RecoverableBytesTests(unittest.TestCase):
    """The finding the script exists to produce, on a sandbox built to have it.

    These call `audit_wires` rather than restating what it does. The earlier
    version of this class reimplemented the aggregation inline, which made it
    agree with the implementation by construction — including where the
    implementation was wrong.
    """

    def test_a_stable_block_behind_a_varying_one_is_recoverable(self):
        # Two calls. The per-event target differs; the 400-char world dossier
        # after it does not. Because the dossier sits behind the break, the
        # second call pays full rate for it — that is the recoverable count.
        stable = "## WORLD\n" + ("w" * 400)
        wires = [
            f"SYS\n## TARGET\nevt_001\n{stable}",
            f"SYS\n## TARGET\nevt_002\n{stable}",
        ]
        audit = audit_wires(wires)
        self.assertLess(audit.prefix, len(wires[0]))
        self.assertEqual(audit.broke_in, "## TARGET")
        self.assertEqual(audit.stable_behind, len(stable))

    def test_a_block_only_some_calls_send_is_not_recoverable(self):
        """One distinct body is not the same claim as *sent every time*.

        Several blocks in this pipeline are conditional — `## NARRATIVES FOR
        THIS EVENT` is emitted only for events that have them, `## BEAT STAGING`
        only when the beat staged anyone. A block present in one call of three
        has exactly one body, so the old test `len(values) == 1` called it
        stable and then multiplied it by every *other* call in the phase. It
        cannot be a cache hit on a call that never sends it, and inflating the
        recoverable count is the one number this whole audit exists to report.
        """
        optional = "## NARRATIVES FOR THIS EVENT\n" + ("n" * 400)
        wires = [
            f"SYS\n## TARGET\nevt_001\n{optional}",
            "SYS\n## TARGET\nevt_002\n",
            "SYS\n## TARGET\nevt_003\n",
        ]
        audit = audit_wires(wires)
        self.assertEqual(audit.broke_in, "## TARGET")
        self.assertEqual(
            audit.stable_behind,
            0,
            "a block one call in three carries was priced as if every call could hit it",
        )
        # and it is reported as varying rather than silently dropped
        row = next(r for r in audit.rows if r[0].startswith("## NARRATIVES"))
        self.assertFalse(row[3], "the conditional block is still marked recoverable")

    def test_the_same_blocks_reordered_recover_nothing(self):
        # Identical content, stable block moved in front of the variance. There
        # is now nothing stable behind the break, which is the outcome the
        # reordering is supposed to produce.
        stable = "## WORLD\n" + ("w" * 400)
        wires = [
            f"SYS\n{stable}\n## TARGET\nevt_001",
            f"SYS\n{stable}\n## TARGET\nevt_002",
        ]
        audit = audit_wires(wires)
        self.assertEqual(audit.stable_behind, 0)
        self.assertGreater(audit.prefix, len(stable))

    def test_the_call_that_warms_the_cache_is_not_counted_as_savings(self):
        # A cache is written by the first request that misses it. No ordering
        # makes call 1 a hit, so recoverable scales with N-1, not N — the same
        # rule the staged frames dispatch is built on. Counting the warming call
        # inflated every byte and dollar this script reported.
        stable = "## WORLD\n" + ("w" * 100)
        for n in (2, 3, 8):
            wires = [f"SYS\n## TARGET\nevt_{i}\n{stable}" for i in range(n)]
            self.assertEqual(audit_wires(wires).stable_behind, len(stable) * (n - 1))

    def test_a_single_call_recovers_nothing(self):
        # One call is all warming and no hit; claiming savings on it would be
        # claiming a cache read that never happened.
        stable = "## WORLD\n" + ("w" * 100)
        self.assertEqual(audit_wires([f"SYS\n## TARGET\nevt_1\n{stable}"]).stable_behind, 0)

    def test_a_repeated_heading_is_two_blocks_not_one(self):
        # Markdown lets a heading repeat, and the source excerpts this pipeline
        # embeds carry their own `##` lines. Keyed by header alone, a stable
        # occurrence and a varying one merge: the stable one is reported
        # variable and its bytes vanish from the recoverable total.
        stable = "## NOTE\n" + ("s" * 200)
        wires = [
            f"SYS\n## TARGET\nevt_001\n{stable}\n## NOTE\nvaries_001",
            f"SYS\n## TARGET\nevt_002\n{stable}\n## NOTE\nvaries_002",
        ]
        audit = audit_wires(wires)
        labels = {label: distinct for label, distinct, _, _ in audit.rows}
        self.assertEqual(labels["## NOTE"], 1)  # first occurrence never varied
        self.assertEqual(labels["## NOTE  (#2)"], 2)  # second always did
        # +1: a block runs to the start of the next `##`, so it owns the newline
        # that separates them.
        self.assertEqual(audit.stable_behind, len(stable) + 1)

    def test_repeated_headings_with_different_bodies_stay_separate(self):
        # Both occurrences stable, different bodies. Merged, they would read as
        # one variable block and recover nothing.
        wires = [
            "SYS\n## TARGET\nevt_001\n## R\n" + ("a" * 50) + "\n## R\n" + ("b" * 70),
            "SYS\n## TARGET\nevt_002\n## R\n" + ("a" * 50) + "\n## R\n" + ("b" * 70),
        ]
        audit = audit_wires(wires)
        self.assertEqual(audit.stable_behind, len("## R\n" + "a" * 50 + "\n") + len("## R\n" + "b" * 70))


class SharedStackTests(unittest.TestCase):
    def test_the_shared_stack_is_the_same_bytes_for_every_role(self):
        # If this ever fails, per-call text has leaked into the stack that every
        # call is supposed to share, and the cache prefix has moved with it.
        agent = offline_agent()
        one = shared_stack(agent, "balanced", "full-feature")
        two = shared_stack(agent, "balanced", "full-feature")
        self.assertEqual(one, two)
        self.assertGreater(len(one), 1_000)

    def test_scope_changes_the_stack(self):
        agent = offline_agent()
        feature = shared_stack(agent, "balanced", "full-feature")
        comic = shared_stack(agent, "balanced", "comic")
        self.assertNotEqual(feature, comic)


class NestedBundleDiscoveryTests(unittest.TestCase):
    """Enrichment writes a level deeper than every other phase."""

    def test_enrichment_bundles_under_a_role_subdirectory_are_found(self):
        # `agents/phase_03_enrich/{cast,locations,props}/`. A one-level glob
        # matched none of them, so the audit silently dropped a whole phase —
        # the call count, the prompt total and the recoverable figure all
        # reported less than the run actually spent, with nothing saying so.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_bundle(root, "phase_03_enrich/cast", "cast_enrich_cast_1", "S", "U")
            write_bundle(root, "phase_03_enrich/props", "prop_enrich_prop_1", "S", "U")
            write_bundle(root, "phase_06_frames", "frame_evt_001", "S", "U")
            loaded = load_bundles(root)
            self.assertEqual(len(loaded), 3)
            self.assertEqual(
                sorted({b.phase for b in loaded}),
                ["phase_03_enrich/cast", "phase_03_enrich/props", "phase_06_frames"],
            )

    def test_the_role_directory_keeps_its_phase_prefix(self):
        # Grouping on the bare directory name would file cast and prop calls
        # under `cast` and `props`, losing which phase issued them — and two
        # phases with a like-named subdirectory would merge into one prefix
        # group that never shared a prefix.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_bundle(root, "phase_03_enrich/cast", "cast_enrich_cast_1", "S", "U")
            self.assertEqual(load_bundles(root)[0].phase, "phase_03_enrich/cast")


class StaticRoleTableTests(unittest.TestCase):
    """Static mode must price the prompt the pipeline actually builds."""

    def test_frames_is_audited_with_the_response_schema_it_now_sends(self):
        # The frames call site sends `frames_response_example.json`. While this
        # table still named the graph example, static mode reported a frames
        # system message the pipeline had stopped building — and overstated it
        # by the difference between the two schemas.
        frames = [r for r in ROLES if r[0] == "frames"]
        self.assertEqual(len(frames), 1)
        self.assertEqual(frames[0][2], "frames_response_example.json")

    def test_the_reconstructed_frames_system_carries_that_example(self):
        agent = offline_agent()
        _name, role_file, example, _provider = next(r for r in ROLES if r[0] == "frames")
        system = role_system(agent, role_file, example, "balanced", "full-feature")
        self.assertIn("## SCHEMA EXAMPLE (frames_response_example.json)", system)
        self.assertIn("shot_description", system)
        # And it is the smaller of the two, which is the whole point: auditing
        # the graph example reported a system message larger than the one the
        # pipeline builds.
        with_graph = role_system(
            agent, role_file, "frames_graph_example.json", "balanced", "full-feature"
        )
        self.assertLess(len(system), len(with_graph))

    def test_every_role_names_a_schema_file_that_exists(self):
        for name, role_file, example, _provider in ROLES:
            with self.subTest(role=name):
                self.assertTrue(
                    (ROOT / "schemas" / example).is_file(),
                    f"{name} names {example}, which is not in schemas/",
                )
                self.assertTrue((ROOT / "agent_prompts" / role_file).is_file())


if __name__ == "__main__":
    unittest.main()
