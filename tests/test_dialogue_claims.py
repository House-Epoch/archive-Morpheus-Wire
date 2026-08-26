"""Mode A dialogue binding: chr_.dialogue[] is the only claim path."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from storyatom.assistant.gate_report import UNCLAIMED_DIALOGUE, gate_report
from storyatom.intake.normalize import reflow
from storyatom.intake.grid import Grid
from storyatom.policy import resolve_policy
from storyatom.store.db import Store
from storyatom.package.speech_tags import assemble_speech_tags
from storyatom.store.query import dialogue_claimed_ids, unclaimed_dialogue_ids


SOURCE = (
    "Ren set the ledger down.\n"
    '"Open it," Ren said.\n'
    '"No," Sett said.\n'
)


class DialogueClaimsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.store = Store(self.root / "store.db", project="claim-test")
        self.grid = Grid(rows=reflow(SOURCE, "s.txt"))
        self.grid.files.append("s.txt")

    def tearDown(self) -> None:
        self.store.close()
        self.tmp.cleanup()

    def _node(
        self,
        cid: str,
        type_: str,
        wave: str,
        fields: dict,
        *,
        authored_by: str = "test",
    ) -> None:
        self.store.write_node(
            cid=cid,
            type=type_,
            wave=wave,
            fields={**fields, "cid": cid},
            body="",
            authored_by=authored_by,
            run="r1",
            tags={},
        )

    def test_claimed_ids_read_only_from_chr_dialogue_lists(self) -> None:
        self._node(
            "dlg_0001",
            "dlg",
            "2.5",
            {"extent": [1, 1], "line": "Open it.", "speaker": "cast_a", "mode": "spoken"},
            authored_by="dialogue_agent",
        )
        self._node(
            "dlg_0002",
            "dlg",
            "2.5",
            {"extent": [2, 2], "line": "No.", "speaker": "cast_b", "mode": "spoken"},
            authored_by="dialogue_agent",
        )
        self._node(
            "dlg_0003",
            "dlg",
            "2.5",
            {"extent": [3, 3], "line": "unclaimed by chrono", "speaker": "cast_c", "mode": "spoken"},
            authored_by="dialogue_agent",
        )
        assemble_speech_tags(self.store, parent_prefixes=("dlg_",))
        spk_1 = "spk_dlg_0001_0001"
        spk_2 = "spk_dlg_0002_0001"
        spk_3 = "spk_dlg_0003_0001"
        self._node(
            "chr_0001",
            "chr",
            "3",
            {"extent": [1, 2], "dialogue": [spk_1, spk_2]},
            authored_by="chrono_agent",
        )
        self._node(
            "chr_0002",
            "chr",
            "3",
            {"extent": [3, 3], "dialogue": []},
            authored_by="chrono_agent",
        )
        # Extent would cover speech; mode A ignores that for claims.
        claimed = dialogue_claimed_ids(self.store)
        self.assertEqual(claimed, {spk_1, spk_2})
        self.assertEqual(unclaimed_dialogue_ids(self.store), [spk_3])

    def test_gate_reports_unclaimed_dialogue_without_extent_join(self) -> None:
        self._node(
            "dlg_0001",
            "dlg",
            "2.5",
            {"extent": [1, 1], "line": "claimed", "speaker": "cast_a", "mode": "spoken"},
            authored_by="dialogue_agent",
        )
        self._node(
            "dlg_0002",
            "dlg",
            "2.5",
            {"extent": [2, 2], "line": "sits in extent but not claimed", "speaker": "cast_b", "mode": "spoken"},
            authored_by="dialogue_agent",
        )
        assemble_speech_tags(self.store, parent_prefixes=("dlg_",))
        self._node(
            "chr_0001",
            "chr",
            "3",
            {
                "extent": [1, 3],
                "dialogue": ["spk_dlg_0001_0001"],
                "lane": "lane_1",
            },
            authored_by="chrono_agent",
        )

        report = gate_report(
            self.store, self.grid, policy=resolve_policy("balanced", "short-film")
        )
        kinds = {f.kind for f in report.findings}
        self.assertIn(UNCLAIMED_DIALOGUE, kinds)
        unclaimed = next(f for f in report.findings if f.kind == UNCLAIMED_DIALOGUE)
        self.assertIn("spk_dlg_0002_0001", unclaimed.cids)
        self.assertNotIn("spk_dlg_0001_0001", unclaimed.cids)
        self.assertNotIn("dlg_0002", unclaimed.cids)
        self.assertIn("Mode A", unclaimed.detail)

    def test_no_unclaimed_dialogue_when_all_claimed(self) -> None:
        self._node(
            "dlg_0001",
            "dlg",
            "2.5",
            {"extent": [1, 1], "speaker": "cast_a", "line": "one", "mode": "spoken"},
            authored_by="dialogue_agent",
        )
        self._node(
            "dlg_0002",
            "dlg",
            "2.5",
            {"extent": [2, 2], "speaker": "cast_b", "line": "two", "mode": "spoken"},
            authored_by="dialogue_agent",
        )
        assemble_speech_tags(self.store, parent_prefixes=("dlg_",))
        self._node(
            "chr_0001",
            "chr",
            "3",
            {
                "extent": [1, 3],
                "dialogue": ["spk_dlg_0001_0001", "spk_dlg_0002_0001"],
                "lane": "lane_1",
            },
            authored_by="chrono_agent",
        )
        report = gate_report(
            self.store, self.grid, policy=resolve_policy("balanced", "short-film")
        )
        self.assertFalse(any(f.kind == UNCLAIMED_DIALOGUE for f in report.findings))


if __name__ == "__main__":
    unittest.main()
