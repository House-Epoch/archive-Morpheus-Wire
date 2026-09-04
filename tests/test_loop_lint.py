"""MW002: no NEW blocking call on the event loop (AGENTS.md rule 7).

`scripts/loop_lint.py` walks every ``async def`` under web/, persistence/,
media/ and core/ for Story Atom opens, file and directory I/O, subprocesses,
sleeps and the advisory lock that are not handed to a thread. Known
violations are allowlisted in ``scripts/loop_lint_allowlist.txt``; this test
fails when a new one appears, which is the regression guard the
2026-09-04 Production Audit asked for (S-2/S-3/S-9, WP-12 Part G).
"""
from __future__ import annotations

import ast
import textwrap
from pathlib import Path

from scripts import loop_lint


def test_tree_has_no_blocking_calls_outside_the_allowlist() -> None:
    found = loop_lint.scan()
    allowed = loop_lint.load_allowlist()
    new = sorted({key for key, _line, _callee in found} - allowed)
    assert new == [], (
        "new blocking call(s) on the event loop; move them into asyncio.to_thread "
        "or a sync helper handed to it:\n" + "\n".join(new)
    )


def _violations(source: str) -> list[str]:
    tree = ast.parse(textwrap.dedent(source))
    walker = loop_lint._AsyncWalker("sample.py")
    walker.visit(tree)
    return [callee for _key, _line, callee in walker.violations]


def test_walker_flags_blocking_calls_only_on_the_loop() -> None:
    assert _violations(
        """
        async def handler(p):
            g = open_story_atom_graph(p)
            time.sleep(1)
            return g
        """
    ) == ["open_story_atom_graph", "time.sleep"]


def test_walker_accepts_thread_handoffs_and_sync_helpers() -> None:
    assert _violations(
        """
        async def handler(p):
            def build():
                return open_story_atom_graph(p)
            a = await asyncio.to_thread(build)
            b = await asyncio.to_thread(open_story_atom_graph, p)
            c = await loop.run_in_executor(None, load_json, p)
            return a, b, c

        def plain(p):
            return open_story_atom_graph(p)
        """
    ) == []


def test_allowlist_file_exists_and_is_documented() -> None:
    text = Path(loop_lint.ALLOWLIST).read_text(encoding="utf-8")
    assert text.startswith("# MW002 allowlist")
