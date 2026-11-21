"""Lane-aware state applies routing and gates."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from storyatom.assistant.gate_report import (
    STATE_APPLIES_OVERLAP,
    gate_report,
)
from storyatom.package.surface import surface_for_chr, surface_for_roots
from storyatom.store.db import Store
from storyatom.store.query import (
    chr_ids_in_applies,
    state_applies_overlaps,
    states_for_chr,
    states_missing_applies,
)
from storyatom.waves.spec import AGENTS


class StatesSurfaceCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="storyatom-states-"))
        self.store = Store.open(self.tmp, "states-test")
        self.addCleanup(self.store.close)

    def _chr(self, cid: str, lane: str = "lane_1", seq: int = 1) -> None:
        self.store.write_node(
            cid=cid,
            type="chr",
            wave="3",
            authored_by="chrono_agent",
            run="r1",
            scope="short-film",
            fields={"lane": lane, "lane_seq": seq, "line": cid, "extent": [1, 2]},
        )

    def _state(
        self,
        cid: str,
        *,
        cast_id: str,
        applies: list[str],
        lane: str = "lane_1",
        kind: str = "wardrobe",
        name: str = "kit",
    ) -> None:
        self.store.write_node(
            cid=cid,
            type="state",
            wave="3.5",
            authored_by="states_agent",
            run="r1",
            scope="short-film",
            fields={
                "cast_id": cast_id,
                "age_id": f"age_{cast_id.removeprefix('cast_')}_adult",
                "kind": kind,
                "name": name,
                "lane": lane,
                "applies": applies,
                "cause": f"because {' '.join(applies)}",
                "wardrobe": {"top": "coat"} if kind == "wardrobe" else None,
            },
        )

    def test_chr_ids_come_only_from_explicit_applies(self) -> None:
        self.assertEqual(
            chr_ids_in_applies({"applies": ["chr_0001", "chr_0002"]}),
            ["chr_0001", "chr_0002"],
        )
        self.assertEqual(
            chr_ids_in_applies({"cause": "rain on chr_0003 and chr_0004"}),
            [],
        )

    def test_cause_prose_cannot_make_a_state_apply(self) -> None:
        self._chr("chr_0001")
        self.store.write_node(
            cid="state_prose_only",
            type="state",
            wave="3.5",
            authored_by="states_agent",
            run="r1",
            scope="short-film",
            fields={
                "cast_id": "cast_lila",
                "kind": "wardrobe",
                "cause": "rain begins at chr_0001",
                "wardrobe": {"top": "coat"},
            },
        )
        self.assertEqual(states_for_chr(self.store, "chr_0001"), [])
        self.assertIn("state_prose_only", states_missing_applies(self.store))

    def test_picture_prose_cannot_create_surface_membership(self) -> None:
        self._chr("chr_0001")
        self._state(
            "state_explicit",
            cast_id="cast_lila",
            applies=["chr_0001"],
        )
        self.store.write_node(
            cid="frame_scene_0001_0001",
            type="frame",
            wave="6",
            authored_by="frame_agent",
            run="r1",
            scope="short-film",
            fields={"composition": "A sign happens to read chr_0001."},
        )
        surface = surface_for_roots(self.store, ["frame_scene_0001_0001"])
        picture = surface["by_picture"]["frame_scene_0001_0001"]
        self.assertEqual(picture["chr_ids"], [])
        self.assertEqual(picture["wardrobe"], [])

    def test_identifier_owner_cannot_create_surface_membership(self) -> None:
        """An evt cid spelling a beat is identity, not an authored pointer."""
        self._chr("chr_0001")
        self._state("state_explicit", cast_id="cast_lila", applies=["chr_0001"])
        self.store.write_node(
            cid="beat_scene_0001_0001",
            type="beat",
            wave="5",
            authored_by="beat_agent",
            run="r1",
            scope="short-film",
            fields={"source_events": ["chr_0001"]},
        )
        self.store.write_node(
            cid="evt_beat_scene_0001_0001_0001",
            type="evt",
            wave="5",
            authored_by="beat_agent",
            run="r1",
            scope="short-film",
            fields={"description": "the authored instant"},
        )
        self.store.write_node(
            cid="frame_scene_0001_0001",
            type="frame",
            wave="6",
            authored_by="frame_agent",
            run="r1",
            scope="short-film",
            fields={"evt_id": "evt_beat_scene_0001_0001_0001"},
        )
        surface = surface_for_roots(self.store, ["frame_scene_0001_0001"])
        picture = surface["by_picture"]["frame_scene_0001_0001"]
        self.assertEqual(picture["chr_ids"], [])
        self.assertEqual(picture["wardrobe"], [])

    def test_explicit_event_pointer_routes_surface(self) -> None:
        self._chr("chr_0001")
        self._state("state_explicit", cast_id="cast_lila", applies=["chr_0001"])
        self.store.write_node(
            cid="evt_0001",
            type="evt",
            wave="5",
            authored_by="beat_agent",
            run="r1",
            scope="short-film",
            fields={"source_events": ["chr_0001"]},
        )
        self.store.write_node(
            cid="frame_scene_0001_0001",
            type="frame",
            wave="6",
            authored_by="frame_agent",
            run="r1",
            scope="short-film",
            fields={"evt_id": "evt_0001"},
        )
        surface = surface_for_roots(self.store, ["frame_scene_0001_0001"])
        picture = surface["by_picture"]["frame_scene_0001_0001"]
        self.assertEqual(picture["chr_ids"], ["chr_0001"])
        self.assertEqual([row["cid"] for row in picture["wardrobe"]], ["state_explicit"])

    def test_states_for_chr_respects_lane(self) -> None:
        self._chr("chr_0001", "lane_1", 1)
        self._chr("chr_0002", "lane_2", 1)
        self._state(
            "state_lila_present",
            cast_id="cast_lila",
            applies=["chr_0001"],
            lane="lane_1",
        )
        self._state(
            "state_lila_flashback",
            cast_id="cast_lila",
            applies=["chr_0002"],
            lane="lane_2",
            name="field kit",
        )
        present = states_for_chr(self.store, "chr_0001", cast_id="cast_lila")
        flash = states_for_chr(self.store, "chr_0002", cast_id="cast_lila")
        self.assertEqual([n.cid for n in present], ["state_lila_present"])
        self.assertEqual([n.cid for n in flash], ["state_lila_flashback"])
        # flashback kit must not cover present chr
        self.assertEqual(
            [n.cid for n in states_for_chr(self.store, "chr_0001") if n.cid == "state_lila_flashback"],
            [],
        )

    def test_overlap_detected(self) -> None:
        self._chr("chr_0001")
        self._state(
            "state_a",
            cast_id="cast_lila",
            applies=["chr_0001"],
            name="dry",
        )
        self._state(
            "state_b",
            cast_id="cast_lila",
            applies=["chr_0001"],
            name="wet base",
        )
        rows = state_applies_overlaps(self.store)
        self.assertTrue(rows)
        self.assertEqual(rows[0][0], "cast_lila")
        self.assertEqual(rows[0][2], "chr_0001")

    def test_condition_can_stack_on_wardrobe(self) -> None:
        self._chr("chr_0001")
        self._state(
            "state_base",
            cast_id="cast_lila",
            applies=["chr_0001"],
            kind="wardrobe",
            name="to the pier",
        )
        self._state(
            "state_soaked",
            cast_id="cast_lila",
            applies=["chr_0001"],
            kind="condition",
            name="soaked",
        )
        self.assertEqual(state_applies_overlaps(self.store), [])
        surface = surface_for_chr(self.store, "chr_0001", cast_id="cast_lila")
        self.assertEqual(len(surface["wardrobe"]), 1)
        self.assertEqual(len(surface["conditions"]), 1)

    def test_missing_applies(self) -> None:
        self.store.write_node(
            cid="state_empty",
            type="state",
            wave="3.5",
            authored_by="states_agent",
            run="r1",
            scope="short-film",
            fields={"cast_id": "cast_lila", "name": "mystery", "cause": "the weather"},
        )
        self.assertEqual(states_missing_applies(self.store), ["state_empty"])

    def test_states_agent_mints_state_and_trigger(self) -> None:
        spec = AGENTS["states_agent"]
        self.assertIn("state_", spec.namespaces)
        self.assertIn("state_trigger_", spec.namespaces)
        self.assertIn("lane_", spec.load_bearing)
        self.assertIn("chr_", spec.load_bearing)

    def test_surface_for_roots_slices_chr_and_scene_bags(self) -> None:
        self._chr("chr_0001", "lane_1", 1)
        self._chr("chr_0002", "lane_1", 2)
        self._state(
            "state_lila_a",
            cast_id="cast_lila",
            applies=["chr_0001", "chr_0002"],
            name="to the pier",
        )
        self.store.write_node(
            cid="scene_0001",
            type="scene",
            wave="4",
            authored_by="scene_agent",
            run="r1",
            scope="short-film",
            fields={"events": ["chr_0001", "chr_0002"], "title": "to the door"},
        )
        pack = surface_for_roots(self.store, ["scene_0001", "chr_0001"])
        self.assertIn("chr_0001", pack["by_chr"])
        self.assertIn("chr_0002", pack["by_chr"])
        self.assertEqual(len(pack["by_chr"]["chr_0001"]["wardrobe"]), 1)

    def test_gate_finds_overlap(self) -> None:
        import tempfile
        from pathlib import Path

        from storyatom.intake.normalize import normalize
        from storyatom.policy import resolve_policy

        self._chr("chr_0001")
        self._state("state_a", cast_id="cast_lila", applies=["chr_0001"], name="a")
        self._state("state_b", cast_id="cast_lila", applies=["chr_0001"], name="b")
        src = Path(tempfile.mkdtemp()) / "src.txt"
        src.write_text("A short line of source for the grid.\n", encoding="utf-8")
        grid = normalize([str(src)])
        policy = resolve_policy("balanced", "short-film", project="states-test")
        report = gate_report(self.store, grid, policy=policy)
        kinds = {f.kind for f in report.findings}
        self.assertIn(STATE_APPLIES_OVERLAP, kinds)


if __name__ == "__main__":
    unittest.main()
