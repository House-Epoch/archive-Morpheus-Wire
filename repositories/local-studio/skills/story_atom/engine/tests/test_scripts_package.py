"""The wave-7 scripts packet is scene then frames. Beats are not a unit.

Compile never summarizes, never invents, and never mutates the store. A
`dlgx_` that names a `dlg_` in `rewords` replaces that extract in the packet.
"""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from storyatom.package.scripts import FORMAT, compile_scripts, write_scripts
from storyatom.sandbox import paths as P
from storyatom.store.db import Store

RUN = "t"


class ScriptsCase(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.store = Store(self.dir / "store.db", "proj")
        self.addCleanup(self.store.close)

    def node(self, cid: str, type: str, wave: str = "6", **fields) -> None:
        self.store.write_node(
            cid=cid, type=type, wave=wave, authored_by="test", run=RUN, fields=fields,
        )

    def edge(self, src: str, kind: str, dst: str) -> None:
        self.store.write_edge(
            from_cid=src, to_cid=dst, type=kind, authored_by="test", run=RUN,
        )

    def _seed_film(self) -> None:
        self.node(
            "syn_main", "synopsis", wave="1",
            premise="Ren keeps the harbour ledger locked.",
        )
        self.node(
            "arc_ren", "arc", wave="3.5",
            cast_id="cast_ren", shape="the key leaves the string",
        )
        self.node(
            "scene_0012", "scene", wave="4",
            number=12, title="counting-house", act_position="confrontation",
        )
        self.node(
            "scene_0013", "scene", wave="4",
            number=13, title="empty quay",
        )
        self.node(
            "beat_scene_0012_0003", "beat", wave="5",
            intent="must not appear in the packet",
            delivery_order=3,
        )
        self.node(
            "evt_beat_scene_0012_0003_0001", "event", wave="5",
            description="must not appear as a heading",
        )
        self.node(
            "dlg_0044", "dialogue", wave="2.5",
            speaker="cast_ren", line="You cannot read it.", mode="quoted",
        )
        self.node(
            "dlgx_chr_0031_0001", "dialogue", wave="3.2",
            speaker="cast_ren", text="You will not read it.",
            mode="spoken", rewords="dlg_0044",
        )
        self.node(
            "mov_chr_0031_0001", "motion", wave="3.5",
            kind="set-down", description="Ren sets the ledger on the counter.",
        )
        self.node("cast_ren", "cast", wave="2", name="Ren", description="Keeps the ledger.")
        self.node("age_ren_grown", "age", wave="2", band="adult", build="wiry")
        self.node(
            "state_ren_walked_the_sea_wall", "state", wave="3.5",
            name="walked the sea wall", kind="wardrobe",
            wardrobe={"coat": "oilskin"},
        )
        self.node("prop_ledger", "prop", wave="2", name="ledger", function="record")
        self.node("mode_ledger_shut", "mode", wave="2", name="shut")
        self.node(
            "subloc_harbour_countinghouse", "location", wave="2",
            name="countinghouse", scale="room",
        )
        self.node(
            "frame_scene_0012_0002", "frame",
            container_id="scene_0012", delivery_order=2,
            evt_id="evt_beat_scene_0012_0003_0001",
            location="subloc_harbour_countinghouse",
            view="rad_000", shot="close", angle="level",
            composition="Sett alone after the ledger lands.",
            focus="Sett's face",
            dialogue=[],
            motion_phase="mov_chr_0031_0001 aftermath",
            cast_age_state=[],
            prop_state=[],
            presence=[{
                "xtr_id": "xtr_second_clerk",
                "band": "adult",
                "state": "Short dark wool coat fastened high at the throat.",
            }],
        )
        self.node(
            "xtr_second_clerk", "xtr", wave="2.2",
            label="the second clerk",
            band="adult",
            dress="Short dark wool coat fastened high at the throat.",
        )
        self.node(
            "frame_scene_0012_0001", "frame",
            container_id="scene_0012", delivery_order=1,
            evt_id="evt_beat_scene_0012_0003_0001",
            location="subloc_harbour_countinghouse",
            view="rad_180", shot="detail", angle="level",
            composition="Hand fills the lower half on the cover.",
            focus="the knuckles that have not moved",
            palette_roles=["vis_tarnished_brass on the clasp"],
            dialogue=["dlg_0044", "dlgx_chr_0031_0001"],
            motion_phase="mov_chr_0031_0001 execution",
            cast_age_state=[{
                "cast_id": "cast_ren",
                "age_id": "age_ren_grown",
                "state_id": "state_ren_walked_the_sea_wall",
                "condition_state_ids": [],
            }],
            prop_state=[{"prop_id": "prop_ledger", "mode_id": "mode_ledger_shut"}],
            presence=[],
            position={
                "staging": "Faces rad_180 -- the counter.",
                "mark": [{
                    "subject": "cast_ren",
                    "placement": "near side of counter, hand flat on ledger",
                    "facing": "partial",
                    "looking": "down at prop_ledger",
                    "mark": "attested",
                    "from": "mov_chr_0031_0001",
                }],
            },
            light={"hour": "about four in the afternoon", "mood": "Interrogative"},
            weather={"weather": "Squall felt not seen."},
            sound={"ambience": "Stone room; rain on the high pane."},
        )
        self.edge("frame_scene_0012_0001", "belongs_to", "scene_0012")
        self.edge("frame_scene_0012_0001", "depicts", "evt_beat_scene_0012_0003_0001")
        self.edge("frame_scene_0012_0001", "delivers", "dlgx_chr_0031_0001")
        self.edge("frame_scene_0012_0001", "delivers", "dlg_0044")
        self.edge("frame_scene_0012_0001", "cites", "mov_chr_0031_0001")
        self.edge("frame_scene_0012_0001", "views", "subloc_harbour_countinghouse")
        self.edge("frame_scene_0012_0002", "belongs_to", "scene_0012")
        self.edge("frame_scene_0012_0002", "depicts", "evt_beat_scene_0012_0003_0001")
        self.edge("frame_scene_0012_0002", "cites", "mov_chr_0031_0001")
        self.edge("frame_scene_0012_0002", "views", "subloc_harbour_countinghouse")

    def test_scene_then_frames_in_delivery_order(self) -> None:
        self._seed_film()
        payload = compile_scripts(self.store)
        self.assertEqual(payload["format"], FORMAT)
        self.assertEqual(payload["wave"], "7")
        self.assertEqual([row["cid"] for row in payload["containers"]], ["scene_0012", "scene_0013"])
        frames = [row["cid"] for row in payload["containers"][0]["frames"]]
        self.assertEqual(frames, ["frame_scene_0012_0001", "frame_scene_0012_0002"])
        text = payload["text"]
        self.assertLess(text.index("#scene\tscene_0012"), text.index("#frame\tframe_scene_0012_0001"))
        self.assertLess(
            text.index("#frame\tframe_scene_0012_0001"),
            text.index("#frame\tframe_scene_0012_0002"),
        )
        self.assertLess(text.index("#frame\tframe_scene_0012_0002"), text.index("#scene\tscene_0013"))

    def test_beats_and_events_are_not_script_units(self) -> None:
        self._seed_film()
        payload = compile_scripts(self.store)
        dumped = str(payload["text"]) + str(payload)
        self.assertNotIn("#beat", payload["text"])
        self.assertNotIn("#evt", payload["text"])
        self.assertNotIn("must not appear in the packet", dumped)
        self.assertNotIn("must not appear as a heading", dumped)

    def test_dlgx_overwrites_the_dlg_it_rewords(self) -> None:
        self._seed_film()
        frame = compile_scripts(self.store)["containers"][0]["frames"][0]
        self.assertEqual(
            [row["cid"] for row in frame["dialogue"]],
            ["dlgx_chr_0031_0001"],
        )
        self.assertEqual(frame["dialogue"][0]["replaces"], "dlg_0044")
        self.assertEqual(frame["dialogue"][0]["strings"]["text"], "You will not read it.")

    def test_frame_carries_composition_motion_marks_bodies_props_place(self) -> None:
        self._seed_film()
        frame = compile_scripts(self.store)["containers"][0]["frames"][0]
        self.assertEqual(
            frame["picture"]["strings"]["composition"],
            "Hand fills the lower half on the cover.",
        )
        self.assertEqual(frame["motion"][0]["cid"], "mov_chr_0031_0001")
        self.assertIn("execution", frame["motion"][0]["strings"]["phase"])
        self.assertEqual(frame["staging"], "Faces rad_180 -- the counter.")
        self.assertEqual(frame["marks"][0]["strings"]["subject"], "cast_ren")
        self.assertEqual(frame["marks"][0]["strings"]["placement"], "near side of counter, hand flat on ledger")
        kinds = [row["kind"] for row in frame["bodies"]]
        self.assertEqual(kinds, ["cast", "age", "state"])
        self.assertEqual(frame["bodies"][0]["strings"]["name"], "Ren")
        self.assertEqual(frame["props"][0]["cid"], "prop_ledger")
        self.assertEqual(frame["places"][0]["cid"], "subloc_harbour_countinghouse")
        self.assertEqual(frame["light"]["hour"], "about four in the afternoon")
        self.assertEqual(frame["sound"]["ambience"], "Stone room; rain on the high pane.")
        text = compile_scripts(self.store)["text"]
        start = text.index("#frame\tframe_scene_0012_0001")
        chunk = text[start:text.index("#frame\tframe_scene_0012_0002")]
        markers = [
            chunk.index("composition\t"),
            chunk.index("#dialogue\tdlgx_chr_0031_0001"),
            chunk.index("#motion\tmov_chr_0031_0001"),
            chunk.index("#mark\tcast_ren"),
            chunk.index("#body\tcast_ren"),
            chunk.index("#prop\tprop_ledger"),
            chunk.index("#place\tsubloc_harbour_countinghouse"),
        ]
        self.assertEqual(markers, sorted(markers))

    def test_structured_presence_binds_the_extra_body(self) -> None:
        self._seed_film()
        frame = compile_scripts(self.store)["containers"][0]["frames"][1]
        self.assertEqual(frame["extras"][0]["cid"], "xtr_second_clerk")
        self.assertEqual(frame["extras"][0]["strings"]["band"], "adult")
        self.assertEqual(
            frame["extras"][0]["strings"]["dress"],
            "Short dark wool coat fastened high at the throat.",
        )

    def test_empty_scene_is_a_gap(self) -> None:
        self._seed_film()
        empty = compile_scripts(self.store)["containers"][1]
        self.assertEqual(empty["frames"], [])
        self.assertEqual(empty["gaps"][0]["what"], "container has no pictures")
        self.assertIn("#gap\tscene_0013", compile_scripts(self.store)["text"])

    def test_field_fallback_still_prefers_dlgx(self) -> None:
        self.node("scene_0001", "scene", wave="4", number=1, title="door")
        self.node("dlg_0001", "dialogue", wave="2.5", speaker="cast_ren", line="Hold the line.")
        self.node(
            "dlgx_chr_0001_0001", "dialogue", wave="3.2",
            speaker="cast_ren", text="Hold.", rewords="dlg_0001",
        )
        self.node(
            "frame_scene_0001_0001", "frame",
            container_id="scene_0001", delivery_order=1,
            composition="A hand on the latch.",
            dialogue=["dlg_0001", "dlgx_chr_0001_0001"],
            motion_phase="mov_chr_0001_0001 execution",
            location="loc_harbour",
            cast_age_state=[{"cast_id": "cast_ghost"}],
        )
        payload = compile_scripts(self.store)
        frame = payload["containers"][0]["frames"][0]
        self.assertEqual([row["cid"] for row in frame["dialogue"]], ["dlgx_chr_0001_0001"])
        self.assertEqual(frame["dialogue"][0]["replaces"], "dlg_0001")
        self.assertTrue(frame["bodies"][0]["missing"])
        self.assertEqual(
            {gap["cid"] for gap in frame["gaps"]},
            {"cast_ghost", "mov_chr_0001_0001", "loc_harbour"},
        )

    def test_comic_page_then_panels(self) -> None:
        self.node("page_0021", "page", wave="4", number=21, tiling="three_tier")
        self.node(
            "panel_page_0021_0001", "panel", wave="5",
            page_id="page_0021", delivery_order=1,
            description="Both men small against the counter.",
            size="the top third",
            dialogue=[{"id": "dlgx_chr_0031_0001", "lettering": "balloon"}],
            motion_phase="mov_chr_0031_0001 anticipation",
            location="subloc_harbour_countinghouse",
            cast_age_state=[{"cast_id": "cast_ren"}],
        )
        self.node(
            "dlgx_chr_0031_0001", "dialogue", wave="3.2",
            speaker="cast_ren", text="You will not read it.",
        )
        self.node("cast_ren", "cast", wave="2", name="Ren")
        self.node("subloc_harbour_countinghouse", "location", wave="2", name="countinghouse")
        self.edge("panel_page_0021_0001", "belongs_to", "page_0021")
        payload = compile_scripts(self.store)
        self.assertEqual(payload["containers"][0]["kind"], "page")
        panel = payload["containers"][0]["frames"][0]
        self.assertEqual(panel["kind"], "panel")
        self.assertEqual(panel["dialogue"][0]["cid"], "dlgx_chr_0031_0001")
        self.assertIn("#page\tpage_0021", payload["text"])
        self.assertIn("#panel\tpanel_page_0021_0001", payload["text"])
        self.assertNotIn("#beat", payload["text"])

    def test_write_does_not_mutate_the_store(self) -> None:
        self._seed_film()
        before = {(n.cid, n.guid) for n in self.store.nodes()}
        path = write_scripts(self.store, self.dir)
        after = {(n.cid, n.guid) for n in self.store.nodes()}
        self.assertEqual(before, after)
        self.assertEqual(path, self.dir / P.SCRIPTS_PACKAGE)
        stored = path.read_text(encoding="utf-8")
        self.assertIn("You will not read it.", stored)
        self.assertNotIn("#beat", stored)


if __name__ == "__main__":
    unittest.main()
