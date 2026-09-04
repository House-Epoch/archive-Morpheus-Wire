"""A scene's authored light is printed on every frame prompt that has none of its own."""
import tempfile
import unittest
from pathlib import Path

from storyatom.package.compiler import compile_packages
from storyatom.store.db import Store


class SceneAtmosphereTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.store = Store(Path(self.tmp.name) / "store.sqlite", "atmo"); self.addCleanup(self.store.close)

    def write(self, cid, type_, wave, author, fields):
        self.store.write_node(cid=cid, type=type_, wave=wave, authored_by=author, run="t", fields=fields, scope="short-film")

    def test_frame_inherits_the_scene_light(self) -> None:
        self.write("scene_0003", "scene", "4", "scene_agent", {
            "number": 3, "events": ["chr_0019"],
            "atmosphere": {
                "time_of_day": "storm night", "weather": "rain driven sideways",
                "key_light": "a lantern held at chest height, warm, from below",
                "fill": "cold blue from the glass wall", "visibility": "dark beyond the lamp",
            },
        })
        self.write("frame_scene_0003_0003", "frame", "6", "frame_agent", {
            "container_id": "scene_0003", "delivery_order": 1, "shot": "medium", "angle": "over-shoulder",
            "composition": "cast_pim looks up at cast_dana.", "focus": "the child's upturned face",
            "cast_age_state": [], "presence": [], "prop_state": [], "dialogue": [], "edges": [],
        })
        self.write("frame_scene_0003_0004", "frame", "6", "frame_agent", {
            "container_id": "scene_0003", "delivery_order": 2, "shot": "wide", "angle": "level",
            "composition": "The beam swings south.", "light": {"hour": "dawn", "light": "grey first light"},
            "cast_age_state": [], "presence": [], "prop_state": [], "dialogue": [], "edges": [],
        })
        result = compile_packages(self.store, scope="short-film", families={"frame"})
        by_id = {p["frame_id"]: p for p in result["packages"] if p.get("package_kind") == "frame"}
        inherited = by_id["frame_scene_0003_0003"]["prompt"]
        self.assertIn("Hour: storm night", inherited)
        self.assertIn("Light: a lantern held at chest height, warm, from below; fill: cold blue from the glass wall", inherited)
        self.assertIn("Air: dark beyond the lamp", inherited)
        self.assertIn("Weather:\nrain driven sideways", inherited)
        own = by_id["frame_scene_0003_0004"]["prompt"]
        self.assertIn("Hour: dawn", own)
        self.assertNotIn("storm night", own)


if __name__ == "__main__":
    unittest.main()
