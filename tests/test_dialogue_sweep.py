"""A dialogue extract that stops early cannot look finished.

The live Interknotted comic wrote ten `dlg_` nodes whose last extent was r0101
of a 1,413-row source, then set `has_more: false`. The file was not truncated.
This suite is the mechanical catch for that shape.
"""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from storyatom.dialogue_sweep import (
    AUTHOR,
    last_extent,
    quoted_spans,
    sweep_abandoned,
    harvest_quoted_lines,
    complete_dialogue_sweep,
)
from storyatom.agents.runner import AgentResult
from storyatom.intake.grid import Grid
from storyatom.intake.normalize import reflow
from storyatom.store.db import Store
from storyatom.waves.spec import AGENTS


PARTY = (
    "STORY PAGE 01\n"
    "ACT ONE - THE PARTY\n"
    'Kirya leaned in. "I told you the High Forest throws the best parties!"\n'
    '"Yeah!" Lyra shouted. "You got me!"\n'
    '"Lyra - wait!"\n'
    "She did not wait.\n"
    '"This place is great!" Lyra cried.\n'
    'Kirya laughed. "You say that about anywhere with food and drums."\n'
    '"Then more places should have food and drums!"\n'
)


def _grid(text: str) -> Grid:
    return Grid(rows=reflow(text, "pitch.md"), files=["pitch.md"])


def _result(nodes, *, has_more=False) -> AgentResult:
    return AgentResult(
        cid_writes=[str(item.get("cid")) for item in nodes if item.get("cid")],
        raw={"nodes": list(nodes), "has_more": has_more, "coverage": {
            "last_row_examined": "r1413",
            "source_last_row": "r1413",
            "silent": [],
        }},
        usage={},
        prefix_hash="x",
        has_more=has_more,
        text="{}",
    )


class SweepMath(unittest.TestCase):

    def test_last_extent_reads_the_highest_end_row(self) -> None:
        raw = {"nodes": [
            {"cid": "dlg_0001", "extent": [23, 24]},
            {"cid": "dlg_0010", "extent": [100, 101]},
        ]}
        self.assertEqual(last_extent(raw), 101)

    def test_a_ten_line_extract_on_a_1413_row_source_is_abandoned(self) -> None:
        self.assertTrue(sweep_abandoned(101, 1413))

    def test_an_extract_that_reaches_the_end_is_not_abandoned(self) -> None:
        self.assertFalse(sweep_abandoned(1400, 1413))

    def test_an_empty_extract_on_a_short_source_is_not_abandoned(self) -> None:
        # Four-row unit fixtures must not grow harvest nodes.
        self.assertFalse(sweep_abandoned(0, 4))

    def test_an_empty_extract_on_a_long_source_is_abandoned(self) -> None:
        self.assertTrue(sweep_abandoned(0, 1413))


class QuoteScan(unittest.TestCase):

    def test_wrapped_quotes_are_one_span(self) -> None:
        grid = _grid(
            'Kirya leaned into her shoulder, triumphant. '
            '"I told you the High Forest throws the best parties!"\n'
        )
        spans = quoted_spans(grid)
        self.assertEqual(len(spans), 1)
        self.assertEqual(spans[0][2], "I told you the High Forest throws the best parties!")

    def test_two_quotes_on_one_row_are_two_spans(self) -> None:
        grid = _grid('"Yeah!" Lyra shouted. "You got me!"\n')
        texts = [text for *_, text in quoted_spans(grid)]
        self.assertEqual(texts, ["Yeah!", "You got me!"])

    def test_title_page_quotes_are_skipped(self) -> None:
        grid = _grid('# file\nEPISODE ONE\n"The Last Fall"\nA NOVELIZED TELEPLAY\n')
        self.assertEqual(quoted_spans(grid), [])


class Harvest(unittest.TestCase):

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="storyatom-sweep-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.store = Store(self.tmp / "store.db", "interk")
        self.addCleanup(self.store.close)
        # Pad the source so the slack of 50 rows cannot hide an early stop.
        padding = "\n".join(f"They walked the branch path in silence number {n}." for n in range(80))
        self.grid = _grid(PARTY + padding)

    def test_harvest_mints_quotes_the_extract_missed(self) -> None:
        self.store.write_node(
            cid="dlg_0001", type="dlg", wave="2.5", authored_by="dialogue_agent",
            run="run1",
            fields={"cid": "dlg_0001", "line": "I told you the High Forest throws the best parties!", "extent": [3, 3]},
        )
        minted = harvest_quoted_lines(self.store, self.grid, run="run1")
        self.assertGreaterEqual(len(minted), 5)
        self.assertTrue(all(cid.startswith("dlg_") for cid in minted))
        self.assertNotIn("dlg_0001", minted)
        held = {
            node.fields.get("line")
            for node in self.store.nodes(prefix="dlg_")
        }
        self.assertIn("You got me!", held)
        self.assertIn("This place is great!", held)
        harvested = self.store.node(minted[0])
        self.assertEqual(harvested.authored_by, AUTHOR)

    def test_complete_sweep_marks_has_more_and_harvests(self) -> None:
        nodes = [{
            "cid": "dlg_0001",
            "line": "I told you the High Forest throws the best parties!",
            "extent": [3, 3],
        }]
        self.store.write_node(
            cid="dlg_0001", type="dlg", wave="2.5", authored_by="dialogue_agent",
            run="run1", fields=nodes[0],
        )
        result = complete_dialogue_sweep(
            store=self.store,
            grid=self.grid,
            result=_result(nodes),
            run="run1",
            spec=AGENTS["dialogue_agent"],
        )
        self.assertTrue(result.has_more)
        self.assertGreater(len(result.cid_writes), 1)
        self.assertIn("harvested", " ".join(result.problems))
        self.assertIn("r0003", " ".join(result.problems))


if __name__ == "__main__":
    unittest.main()
