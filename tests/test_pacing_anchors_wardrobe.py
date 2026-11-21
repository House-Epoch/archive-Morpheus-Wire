"""Speech pace band, the mechanical speech floor, two anchors, carried ids, wardrobe slots."""
import tempfile
import unittest
from pathlib import Path

from storyatom.agents.runner import _wardrobe_state_problems
from storyatom.package.video_contract import (
    acting_pace_problems,
    apply_speech_floor,
    unwrapped_chrono_ids_in_span,
)
from storyatom.store.db import Store


class PaceBandTests(unittest.TestCase):
    def test_a_stretched_line_is_refused_and_a_natural_one_is_not(self) -> None:
        texts = {"spk_a": "Are we taking the scenic route again or are you avoiding your homework", "spk_b": "Not in this fog."}
        acting = {"dialogue_ownership": [
            {"dialogue_id": "spk_a", "start_s": 1.5, "end_s": 9.0},   # 13 words / 7.5 s = 1.7 w/s
            {"dialogue_id": "spk_b", "start_s": 0.5, "end_s": 2.0},   # 4 words / 1.5 s = 2.7 w/s
        ]}
        problems = acting_pace_problems(acting, texts)
        self.assertEqual(len(problems), 1)
        self.assertIn("spk_a", problems[0])
        self.assertIn("1.7 w/s", problems[0])

    def test_short_shouts_are_exempt(self) -> None:
        self.assertEqual(acting_pace_problems({"dialogue_ownership": [{"dialogue_id": "x", "start_s": 0, "end_s": 2.0}]}, {"x": "TURN!"}), [])


class SpeechFloorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.store = Store(Path(self.tmp.name) / "s.sqlite", "floor"); self.addCleanup(self.store.close)
        for i, text in enumerate(("They say the ferry turned back at the point", "It always comes around", "Not in this fog", "The fog is why I brought the lantern"), start=1):
            self.store.write_node(cid=f"spk_{i}", type="speech_tag", wave="2.5", authored_by="t", run="r", fields={"text": text, "speaker": "cast_x"})

    def test_a_short_clip_grows_to_its_floor_primary_first(self) -> None:
        rows = [{"clip_id": "c1", "primary_duration_s": 4, "extension_budget_s": 0,
                 "speech": [{"dialogue_id": f"spk_{i}", "segment": "primary"} for i in (1, 2, 3, 4)]}]
        out = apply_speech_floor(self.store, rows)
        # 9+4+4+8 = 25 words / 2.5 = 10.0 s + 4 x 0.6 = 12.4 -> floor 13
        self.assertEqual(out[0]["speech_floor_s"], 13)
        self.assertEqual(out[0]["primary_duration_s"], 10)
        self.assertEqual(out[0]["extension_budget_s"], 3)

    def test_a_clip_at_or_above_its_floor_is_returned_as_is(self) -> None:
        rows = [{"clip_id": "c1", "primary_duration_s": 6, "extension_budget_s": 0, "speech": [{"dialogue_id": "spk_3", "segment": "primary"}]}]
        self.assertIs(apply_speech_floor(self.store, rows), rows)


class CarriedIdsTests(unittest.TestCase):
    def test_the_authored_list_leads_and_the_walk_adds_the_rest(self) -> None:
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        store = Store(Path(tmp.name) / "s.sqlite", "carry"); self.addCleanup(store.close)
        for n in range(1, 7):
            store.write_node(cid=f"chr_{n:04d}", type="chrono", wave="3", authored_by="t", run="r", fields={"lane": "lane_1", "lane_seq": n})
        store.write_node(cid="chr_0101", type="chrono", wave="3", authored_by="t", run="r", fields={"lane": "lane_2", "lane_seq": 1})
        store.write_node(cid="scene_0001", type="scene", wave="4", authored_by="t", run="r",
                         fields={"events": ["chr_0002", "chr_0005"], "carried_chr_ids": ["chr_0101"]})
        fields = dict(store.node("scene_0001").fields)
        carried = unwrapped_chrono_ids_in_span(store, fields)
        self.assertEqual(carried[0], "chr_0101")
        self.assertEqual(set(carried), {"chr_0101", "chr_0001", "chr_0003", "chr_0004", "chr_0006"})


class WardrobeSlotTests(unittest.TestCase):
    def test_every_slot_needs_a_garment_or_a_stated_absence(self) -> None:
        good = {"kind": "wardrobe", "wardrobe": {"headware": "bare head", "top": "loose cardigan over school blouse", "bottoms": "pleated skirt to the knee", "footware": "simple white sneakers"}}
        self.assertEqual(_wardrobe_state_problems("state_mina_river", good), [])
        bad = {"kind": "wardrobe", "wardrobe": {"headware": "none", "top": "cardigan", "bottoms": "straight-leg trousers to the knee", "footware": ""}}
        problems = _wardrobe_state_problems("state_riko_river", bad)
        self.assertEqual(len(problems), 4)
        self.assertTrue(any("headware" in p for p in problems))
        self.assertTrue(any("footware" in p for p in problems))
        self.assertTrue(any("contradicts" in p for p in problems))

    def test_conditions_and_triggers_are_not_checked(self) -> None:
        self.assertEqual(_wardrobe_state_problems("state_x_wet", {"kind": "condition"}), [])
        self.assertEqual(_wardrobe_state_problems("state_trigger_x", {"kind": "wardrobe"}), [])

    def test_bare_upper_and_lower_are_unusable_wardrobe_slots(self) -> None:
        state = {"kind": "wardrobe", "wardrobe": {
            "headware": "bare head", "top": "bare", "bottoms": "bare",
            "footware": "bare feet",
        }}
        problems = _wardrobe_state_problems("state_mara_dawn", state)
        self.assertTrue(any("wardrobe.top leaves the body uncovered" in p for p in problems))
        self.assertTrue(any("wardrobe.bottoms leaves the body uncovered" in p for p in problems))


if __name__ == "__main__":
    unittest.main()
