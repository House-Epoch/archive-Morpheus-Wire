"""comic_page_ leaf: page-claimed dialogue delivered onto panel slots."""

from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from storyatom.agents.roles import default_prompts
from storyatom.package.comic_page import LETTERING_CAP, assemble_comic_pages, package_comic_page
from storyatom.package.media import assemble
from storyatom.store import Store

RUN = "r_comic_page_001"


class ComicPagePackageTests(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="storyatom-comic-page-"))
        self.store = Store.open(self.dir, "issue")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.addCleanup(self.store.close)
        self._seed()

    def _seed(self) -> None:
        s = self.store
        s.write_node(
            cid="cast_kirya",
            type="cast",
            wave="2",
            authored_by="cast_agent",
            run=RUN,
            fields={"name": "Kirya"},
        )
        s.write_node(
            cid="cast_lyra",
            type="cast",
            wave="2",
            authored_by="cast_agent",
            run=RUN,
            fields={"name": "Lyra"},
        )
        s.write_node(
            cid="dlg_0001",
            type="dlg",
            wave="2.5",
            authored_by="dialogue_agent",
            run=RUN,
            fields={"speaker": "cast_kirya", "line": "I told you the High Forest throws the best parties!"},
        )
        s.write_node(
            cid="dlg_0002",
            type="dlg",
            wave="2.5",
            authored_by="dialogue_agent",
            run=RUN,
            fields={"speaker": "cast_lyra", "line": "Yeah!"},
        )
        s.write_node(
            cid="chr_0001",
            type="chr",
            wave="3",
            authored_by="chrono_agent",
            run=RUN,
            fields={"dialogue": ["dlg_0001", "dlg_0002"]},
        )
        s.write_node(
            cid="page_0001",
            type="page",
            wave="4",
            authored_by="page_agent",
            run=RUN,
            scope="comic",
            fields={
                "number": 1,
                "events": ["chr_0001"],
                "dialogue": ["dlg_0001", "dlg_0002"],
                "balloon_budget": 200,
                "lettering_chars": 56,
                "recto_verso": "recto",
            },
        )
        s.write_node(
            cid="panel_page_0001_0001",
            type="panel",
            wave="5",
            authored_by="panel_agent",
            run=RUN,
            scope="comic",
            fields={
                "page_id": "page_0001",
                "delivery_order": 1,
                "description": "Kirya leans in over the drums.",
                "size": "half",
                "dialogue": [{"id": "dlg_0001", "lettering": "balloon"}],
            },
        )
        s.write_node(
            cid="panel_page_0001_0002",
            type="panel",
            wave="5",
            authored_by="panel_agent",
            run=RUN,
            scope="comic",
            fields={
                "page_id": "page_0001",
                "delivery_order": 2,
                "description": "Lyra spins on the floor.",
                "size": "half",
                "dialogue": [],
            },
        )

    def test_package_reports_unplaced_line_without_injecting_or_defaulting(self) -> None:
        pack = package_comic_page(self.store, "page_0001")
        leaf = pack["comic_page"]["fields"]
        self.assertEqual(leaf["balloon_budget"], LETTERING_CAP)
        self.assertEqual(leaf["dialogue"], ["dlg_0001", "dlg_0002"])
        self.assertEqual(len(leaf["panels"]), 2)
        first = leaf["panels"][0]["dialogue"]
        self.assertEqual(first[0]["id"], "dlg_0001")
        self.assertIn("High Forest", first[0]["text"])
        self.assertEqual(leaf["panels"][1]["dialogue"], [])
        self.assertEqual(leaf["unplaced_dialogue_ids"], ["dlg_0002"])
        self.assertFalse(leaf["provider_ready"])
        self.assertIsNone(leaf["prompt"])
        self.assertIn(
            "comic_dialogue_unplaced",
            {row["kind"] for row in leaf["blocking_findings"]},
        )

    def test_exact_panel_placement_and_lettering_compile_without_repair(self) -> None:
        panel = self.store.node("panel_page_0001_0002", scope="comic")
        assert panel is not None
        self.store.write_node(
            cid=panel.cid,
            type=panel.type,
            wave=panel.wave,
            authored_by=panel.authored_by,
            run=RUN,
            scope=panel.scope,
            fields={
                **dict(panel.fields or {}),
                "dialogue": [{"id": "dlg_0002", "lettering": "shout"}],
            },
        )
        leaf = package_comic_page(self.store, "page_0001")["comic_page"]["fields"]
        self.assertTrue(leaf["provider_ready"])
        self.assertEqual(leaf["panels"][1]["dialogue"][0]["lettering"], "shout")
        self.assertEqual(leaf["unplaced_dialogue_ids"], [])
        self.assertIn("Panel 2 —", leaf["prompt"])

    def test_bare_dialogue_id_does_not_receive_balloon_default(self) -> None:
        panel = self.store.node("panel_page_0001_0001", scope="comic")
        assert panel is not None
        self.store.write_node(
            cid=panel.cid,
            type=panel.type,
            wave=panel.wave,
            authored_by=panel.authored_by,
            run=RUN,
            scope=panel.scope,
            fields={**dict(panel.fields or {}), "dialogue": ["dlg_0001"]},
        )
        leaf = package_comic_page(self.store, "page_0001")["comic_page"]["fields"]
        self.assertEqual(leaf["panels"][0]["dialogue"], [])
        self.assertIn(
            "comic_dialogue_structure_missing",
            {row["kind"] for row in leaf["blocking_findings"]},
        )

    def test_dlgx_replacement_overwrites_source_balloon(self) -> None:
        self.store.write_node(
            cid="dlgx_chr_0001_0001",
            type="dlg",
            wave="3.2",
            authored_by="dlgx_agent",
            run=RUN,
            fields={
                "speaker": "cast_kirya",
                "line": "The High Forest throws the best parties.",
                "rewords": "dlg_0001",
            },
        )
        page = self.store.node("page_0001", scope="comic")
        panel = self.store.node("panel_page_0001_0001", scope="comic")
        assert page is not None
        assert panel is not None
        self.store.write_node(
            cid=page.cid,
            type=page.type,
            wave=page.wave,
            authored_by=page.authored_by,
            run=RUN,
            scope=page.scope,
            fields={
                **dict(page.fields or {}),
                "dialogue": ["dlg_0001", "dlgx_chr_0001_0001", "dlg_0002"],
            },
        )
        self.store.write_node(
            cid=panel.cid,
            type=panel.type,
            wave=panel.wave,
            authored_by=panel.authored_by,
            run=RUN,
            scope=panel.scope,
            fields={
                **dict(panel.fields or {}),
                "dialogue": [
                    {"id": "dlg_0001", "lettering": "caption"},
                    {"id": "dlgx_chr_0001_0001", "lettering": "balloon"},
                ],
            },
        )

        leaf = package_comic_page(self.store, "page_0001")["comic_page"]["fields"]

        self.assertEqual(
            leaf["dialogue"],
            ["dlgx_chr_0001_0001", "dlg_0002"],
        )
        first_panel = leaf["panels"][0]["dialogue"]
        self.assertEqual(len(first_panel), 1)
        self.assertEqual(first_panel[0]["id"], "dlgx_chr_0001_0001")
        self.assertEqual(first_panel[0]["lettering"], "balloon")
        self.assertNotIn("dlg_0001", leaf["unplaced_dialogue_ids"])

    def test_comic_prompts_prefer_dlgx_replacements(self) -> None:
        prompts = default_prompts()
        page = prompts.role_text("page_agent") or ""
        panel = prompts.role_text("panel_agent") or ""
        self.assertIn("claim only the `dlgx_`", page)
        self.assertIn("never claim or count both as separate balloons", page)
        self.assertIn("Never place both forms", panel)
        self.assertIn("source is provenance, not a second lettering slot", panel)

    def test_assemble_mints_comic_page_node(self) -> None:
        result = assemble_comic_pages(self.store, run=RUN)
        self.assertTrue(result["assembled"])
        node = self.store.node("comic_page_page_0001")
        self.assertIsNotNone(node)
        assert node is not None
        self.assertEqual(node.authored_by, "package_agent")
        self.assertEqual(node.wave, "8")
        self.assertEqual((node.fields or {}).get("of"), "page_0001")
        self.assertIn("prompt", node.fields or {})
        self.assertLessEqual(int((node.fields or {}).get("lettering_chars") or 0), 200)

    def test_full_assemble_includes_comic_page_count(self) -> None:
        result = assemble(self.store, run=RUN)
        self.assertGreaterEqual(result["counts"]["comic_page"], 1)
        self.assertIn("page_0001", result.get("by_page") or {})
