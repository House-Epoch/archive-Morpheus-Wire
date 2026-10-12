"""The wave-3.5 outline packet serializes authored strings and prefers `dlgx_`.

Compile never summarizes, never invents, and never mutates the store. A
`dlgx_` that names a `dlg_` in `rewords` replaces that extract in the packet.
The source node stays where it is.
"""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from storyatom.package.outline import FORMAT, compile_outline, write_outline
from storyatom.sandbox import paths as P
from storyatom.store.db import Store

RUN = "t"


class OutlineCase(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.store = Store(self.dir / "store.db", "proj")
        self.addCleanup(self.store.close)

    def node(self, cid: str, type: str, wave: str = "3", **fields) -> None:
        self.store.write_node(
            cid=cid, type=type, wave=wave, authored_by="test", run=RUN, fields=fields,
        )

    def edge(self, src: str, kind: str, dst: str) -> None:
        self.store.write_edge(
            from_cid=src, to_cid=dst, type=kind, authored_by="test", run=RUN,
        )

    def _seed(self) -> None:
        self.node(
            "syn_main", "synopsis", wave="1",
            premise="Ren keeps the harbour ledger locked.",
            turns_on="Sett puts a hand on the cover.",
            grain_check="withheld",
        )
        self.node(
            "arc_ren", "arc", wave="3.5",
            cast_id="cast_ren", shape="the key leaves the string",
            **{"from": "guarded", "to": "exposed"},
        )
        self.node(
            "chr_0031", "chrono",
            lane="harbour", line="Ren refuses the reading.",
            grain="quoted",
            dialogue=["dlg_0044", "dlg_0045"],
            participants=["cast_ren", "prop_ledger", "subloc_office"],
        )
        self.node(
            "chr_0032", "chrono",
            lane="harbour", line="Sett does not move.",
            grain="narrated",
            dialogue=[],
            participants=["cast_sett"],
        )
        self.node(
            "dlg_0044", "dialogue",
            speaker="cast_ren", line="You cannot read it.",
            mode="quoted", delivery="flat",
        )
        self.node(
            "dlg_0045", "dialogue",
            speaker="cast_ren", line="Nobody can.",
            mode="quoted", delivery="quiet",
        )
        self.node(
            "dlgx_chr_0031_0001", "dialogue", wave="3.5",
            speaker="cast_ren",
            text="You will not read it.",
            mode="spoken", delivery="clipped",
            rewords="dlg_0044", chr_id="chr_0031",
            exchange=1, seq=1,
        )
        self.node(
            "dlgx_chr_0031_0002", "dialogue", wave="3.5",
            speaker="cast_ren",
            text="The drawer stays shut.",
            mode="spoken", delivery="final",
            chr_id="chr_0031",
            exchange=1, seq=2,
        )
        self.node(
            "mov_ren_step", "motion", wave="3.5",
            kind="step", description="Ren sets the key on the string.",
            performance="small", **{"from": "pocket", "to": "string"},
        )
        self.node(
            "cast_ren", "cast", wave="2",
            name="Ren", description="Keeps the ledger.", station="clerk",
        )
        self.node(
            "cast_sett", "cast", wave="2",
            name="Sett", description="Does not move.",
        )
        self.node(
            "age_ren_adult", "age", wave="2",
            band="adult", build="wiry", height="short",
        )
        self.node(
            "state_ren_oilskin", "state", wave="3.5",
            name="oilskin", kind="wardrobe",
            cast_id="cast_ren", age_id="age_ren_adult",
            wardrobe={"coat": "oilskin"},
            applies=["chr_0031"],
        )
        self.node(
            "prop_ledger", "prop", wave="2",
            name="ledger", description="Harbour book.", function="record",
        )
        self.node(
            "loc_harbour", "location", wave="2",
            name="harbour", description="The working quay.", scale="district",
        )
        self.node(
            "subloc_office", "location", wave="2",
            name="office", description="Locked drawer room.", scale="room",
        )

        self.edge("chr_0031", "delivers", "dlg_0044")
        self.edge("chr_0031", "delivers", "dlg_0045")
        self.edge("chr_0031", "participates_in", "cast_ren")
        self.edge("chr_0031", "participates_in", "prop_ledger")
        self.edge("chr_0031", "participates_in", "subloc_office")
        self.edge("chr_0031", "participates_in", "prop_missing")
        self.edge("chr_0032", "participates_in", "cast_sett")
        self.edge("dlgx_chr_0031_0001", "belongs_to", "chr_0031")
        self.edge("dlgx_chr_0031_0002", "belongs_to", "chr_0031")
        self.edge("mov_ren_step", "performs_on", "chr_0031")
        self.edge("state_ren_oilskin", "applies_over", "chr_0031")

    def test_packet_order_is_synopsis_then_arcs_then_events(self) -> None:
        self._seed()
        payload = compile_outline(self.store)
        self.assertEqual(payload["format"], FORMAT)
        self.assertEqual([row["cid"] for row in payload["synopsis"]], ["syn_main"])
        self.assertEqual([row["cid"] for row in payload["arcs"]], ["arc_ren"])
        self.assertEqual([row["cid"] for row in payload["events"]], ["chr_0031", "chr_0032"])
        text = payload["text"]
        self.assertLess(text.index("#synopsis"), text.index("#arc"))
        self.assertLess(text.index("#arc"), text.index("#event\tchr_0031"))
        self.assertLess(text.index("#event\tchr_0031"), text.index("#event\tchr_0032"))

    def test_each_event_lists_edged_details_in_fixed_order(self) -> None:
        self._seed()
        event = compile_outline(self.store)["events"][0]
        self.assertEqual(event["chr"]["cid"], "chr_0031")
        self.assertEqual(event["chr"]["strings"]["line"], "Ren refuses the reading.")
        kinds = (
            [row["kind"] for row in event["dialogue"]]
            + [row["kind"] for row in event["motion"]]
            + [row["kind"] for row in event["bodies"]]
            + [row["kind"] for row in event["props"]]
            + [row["kind"] for row in event["places"]]
        )
        self.assertEqual(
            kinds,
            ["dlgx", "dlgx", "dlg", "motion", "cast", "age", "state", "prop", "prop", "place"],
        )
        text = compile_outline(self.store)["text"]
        start = text.index("#event\tchr_0031")
        chunk = text[start:text.index("#event\tchr_0032")]
        markers = [
            chunk.index("#chr"),
            chunk.index("#dialogue\tdlgx_chr_0031_0001"),
            chunk.index("#motion"),
            chunk.index("#body\tcast_ren"),
            chunk.index("#prop\tprop_ledger"),
            chunk.index("#place\tsubloc_office"),
        ]
        self.assertEqual(markers, sorted(markers))

    def test_dlgx_overwrites_the_dlg_it_rewords(self) -> None:
        self._seed()
        event = compile_outline(self.store)["events"][0]
        dialogue = event["dialogue"]
        self.assertEqual(
            [row["cid"] for row in dialogue],
            ["dlgx_chr_0031_0001", "dlgx_chr_0031_0002", "dlg_0045"],
        )
        self.assertEqual(dialogue[0]["replaces"], "dlg_0044")
        self.assertEqual(dialogue[0]["strings"]["text"], "You will not read it.")
        self.assertNotIn("dlg_0044", [row["cid"] for row in dialogue])
        self.assertEqual(dialogue[2]["strings"]["line"], "Nobody can.")
        self.assertIsNone(self.store.node("dlg_0044").fields.get("replaced"))
        self.assertEqual(
            self.store.node("dlg_0044").fields["line"], "You cannot read it.",
        )

    def test_without_dlgx_the_extracted_line_is_the_packet_line(self) -> None:
        self.node("chr_0001", "chrono", dialogue=["dlg_0001"])
        self.node("dlg_0001", "dialogue", speaker="cast_ren", line="Hold.")
        self.edge("chr_0001", "delivers", "dlg_0001")
        event = compile_outline(self.store)["events"][0]
        self.assertEqual([row["cid"] for row in event["dialogue"]], ["dlg_0001"])
        self.assertEqual(event["dialogue"][0]["kind"], "dlg")

    def test_missing_edge_target_is_a_gap_and_the_id_stays(self) -> None:
        self._seed()
        event = compile_outline(self.store)["events"][0]
        missing = [row for row in event["props"] if row["cid"] == "prop_missing"]
        self.assertEqual(missing, [{"cid": "prop_missing", "kind": "prop", "missing": True}])
        self.assertEqual(event["gaps"][0]["cid"], "prop_missing")
        self.assertIn("#gap\tprop_missing", compile_outline(self.store)["text"])

    def test_verbatim_strings_and_withheld_audit(self) -> None:
        self._seed()
        payload = compile_outline(self.store)
        syn = payload["synopsis"][0]["strings"]
        self.assertEqual(syn["premise"], "Ren keeps the harbour ledger locked.")
        self.assertNotIn("grain_check", syn)
        event = payload["events"][0]
        self.assertEqual(event["bodies"][1]["strings"]["band"], "adult")
        self.assertEqual(event["bodies"][2]["strings"]["wardrobe.coat"], "oilskin")
        self.assertNotIn("summary", payload)
        self.assertNotIn("synopsis_text", payload)

    def test_write_does_not_mutate_the_store(self) -> None:
        self._seed()
        before = {(n.cid, n.guid) for n in self.store.nodes()}
        path = write_outline(self.store, self.dir)
        after = {(n.cid, n.guid) for n in self.store.nodes()}
        self.assertEqual(before, after)
        self.assertEqual(path, self.dir / P.OUTLINE_PACKAGE)
        stored = path.read_text(encoding="utf-8")
        self.assertIn("You will not read it.", stored)
        self.assertNotIn('"cid": "dlg_0044"', stored)

    def test_field_fallback_still_prefers_dlgx(self) -> None:
        self.node(
            "chr_0001", "chrono",
            dialogue=["dlg_0001"],
        )
        self.node("dlg_0001", "dialogue", speaker="cast_ren", line="Hold the line.")
        self.node(
            "dlgx_chr_0001_0001", "dialogue", wave="3.5",
            speaker="cast_ren", text="Hold.",
            rewords="dlg_0001", chr_id="chr_0001",
            exchange=1, seq=1,
        )
        event = compile_outline(self.store)["events"][0]
        self.assertEqual([row["cid"] for row in event["dialogue"]], ["dlgx_chr_0001_0001"])
        self.assertEqual(event["dialogue"][0]["replaces"], "dlg_0001")


if __name__ == "__main__":
    unittest.main()
