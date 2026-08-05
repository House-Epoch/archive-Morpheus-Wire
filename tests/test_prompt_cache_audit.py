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
    Bundle,
    blocks,
    common_prefix,
    load_bundles,
    offline_agent,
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
    """The finding the script exists to produce, on a sandbox built to have it."""

    def test_a_stable_block_behind_a_varying_one_is_recoverable(self):
        # Two calls. The per-event target differs; the 400-char world dossier
        # after it does not. Because the dossier sits behind the break, both
        # calls pay full rate for it — that is the recoverable byte count.
        stable = "## WORLD\n" + ("w" * 400)
        wires = [
            f"SYS\n## TARGET\nevt_001\n{stable}",
            f"SYS\n## TARGET\nevt_002\n{stable}",
        ]
        pre = common_prefix(wires)
        self.assertLess(pre, len(wires[0]))
        self.assertIn("## TARGET", wires[0][pre - 20 : pre + 20])

        position, size, seen = {}, {}, {}
        for wire in wires:
            at = 0
            for header, body in blocks(wire):
                seen.setdefault(header, set()).add(body)
                size[header] = max(size.get(header, 0), len(body))
                position.setdefault(header, at)
                at += len(body)

        recoverable = sum(
            size[h] * len(wires)
            for h, values in seen.items()
            if len(values) == 1 and position[h] >= pre
        )
        self.assertEqual(recoverable, len(stable) * 2)

    def test_the_same_blocks_reordered_recover_nothing(self):
        # Identical content, stable block moved in front of the variance. There
        # is now nothing stable behind the break, which is the outcome the
        # reordering is supposed to produce.
        stable = "## WORLD\n" + ("w" * 400)
        wires = [
            f"SYS\n{stable}\n## TARGET\nevt_001",
            f"SYS\n{stable}\n## TARGET\nevt_002",
        ]
        pre = common_prefix(wires)
        position, size, seen = {}, {}, {}
        for wire in wires:
            at = 0
            for header, body in blocks(wire):
                seen.setdefault(header, set()).add(body)
                size[header] = max(size.get(header, 0), len(body))
                position.setdefault(header, at)
                at += len(body)
        recoverable = sum(
            size[h] * len(wires)
            for h, values in seen.items()
            if len(values) == 1 and position[h] >= pre
        )
        self.assertEqual(recoverable, 0)
        self.assertGreater(pre, len(stable))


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


if __name__ == "__main__":
    unittest.main()
