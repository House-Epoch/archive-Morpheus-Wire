"""Frame → media packaging plus Video-plan boundary integration."""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from storyatom.package.media import assemble, package_all_media, package_frame
from storyatom.package.render import write_graph
from storyatom.package.video_prompt import validate_agent_clip_plan
from storyatom.store import Store

RUN = "r_media_001"


class MediaPackageTests(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="storyatom-media-"))
        self.store = Store.open(self.dir, "harbour")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.addCleanup(self.store.close)
        self._seed()

    def _seed(self) -> None:
        s = self.store
        s.write_node(
            cid="cast_ren", type="cast", wave="2", authored_by="cast_agent", run=RUN,
            fields={
                "name": "Ren",
                "pitch": "low",
                "timbre": "gravelled",
                "tone": "flat",
                "delivery": "finishes every sentence",
            },
        )
        s.write_node(
            cid="dlg_0001", type="dlg", wave="2.5", authored_by="dialogue_agent", run=RUN,
            fields={"speaker": "cast_ren", "line": "Close the ledger.", "mode": "quoted"},
        )
        s.write_node(
            cid="age_ren_adult", type="age", wave="2", authored_by="cast_agent", run=RUN,
            fields={"band": "adult", "build": "heavy through the shoulders"},
        )
        s.write_node(
            cid="scene_0001", type="scene", wave="4", authored_by="scene_agent", run=RUN,
            scope="short-film", fields={"title": "the dock", "delivery_order": 1},
        )
        s.write_node(
            cid="chr_0001", type="chr", wave="3", authored_by="chrono_agent", run=RUN,
            fields={"summary": "Ren at the dock ledger"},
        )
        s.write_node(
            cid="mov_chr_0001_0001", type="mov", wave="3.5",
            authored_by="movement_action_agent", run=RUN,
            fields={
                "cid": "mov_chr_0001_0001",
                "chr_events": ["chr_0001"],
                "kind": "action",
                "actors": ["cast_ren"],
                "description": "Ren sets a hand on the ledger cover.",
                "performance": "Slow, final, no flourish.",
                "phases": {
                    "anticipation": "Hand lifts above the cover.",
                    "execution": "Palm settles on the leather.",
                    "aftermath": "Fingers still; weight on the book.",
                },
            },
        )
        s.write_node(
            cid="beat_scene_0001_0001", type="beat", wave="5", authored_by="beat_agent",
            run=RUN, scope="short-film",
            fields={
                "scene_id": "scene_0001",
                "delivery_order": 1,
                "source_events": ["chr_0001"],
                "movements": ["mov_chr_0001_0001"],
                "events": ["evt_beat_scene_0001_0001_0001"],
            },
        )
        s.write_node(
            cid="evt_beat_scene_0001_0001_0001", type="evt", wave="5",
            authored_by="beat_agent", run=RUN, scope="short-film",
            fields={"description": "Ren sets a hand on the ledger.", "delivery_order": 1},
        )
        s.write_node(
            cid="frame_scene_0001_0001", type="frame", wave="6", authored_by="frame_agent",
            run=RUN, scope="short-film",
            fields={
                "container_id": "scene_0001",
                "evt_id": "evt_beat_scene_0001_0001_0001",
                "composition": "Ren over the counter.",
                "position": {"positions": ["cast_ren frame-left"]},
                "shot": "medium",
                "angle": "level",
                "view": "orb_060",
                "subjects": ["cast_ren at age_ren_adult"],
                "extras": [{"xtr_id": "xtr_second_clerk"}],
                "crowds": ["crd_harbour_customers"],
                "presence": ["xtr_second_clerk", "crd_harbour_customers"],
                "living_world": {
                    "world_condition": "The counting house continues operating around Ren.",
                    "social_context": "Ordinary harbour trade during a private dispute.",
                    "population_density": "busy",
                    "background_activity": [{
                        "subjects": ["xtr_second_clerk", "crd_harbour_customers"],
                        "activity": "The clerk serves the waiting customers.",
                        "depth": "middle_background",
                        "area": "subloc_counting_house",
                        "attention": "the open ledger queue",
                        "event_relation": "work continues around the dispute",
                        "continuity": "continues",
                        "prominence": "readable",
                    }],
                },
                "dialogue": ["dlg_0001"],
                "sound": {"ambience": "harbour rain"},
                "motion_phase": "hand settles on the cover",
                "light": {"mood": "cold"},
                "weather": {"weather": "fine rain on the glass"},
                "delivery_order": 1,
            },
        )

    def test_media_tree_has_image_sound_video(self) -> None:
        pack = package_frame(self.store, "frame_scene_0001_0001")
        self.assertFalse(pack["missing"])
        media = pack["media"]
        self.assertEqual(media["cid"], "media_frame_scene_0001_0001")
        self.assertEqual(media["image"]["kind"], "image")
        self.assertEqual(media["sound"]["kind"], "sound")
        self.assertEqual(media["video"]["kind"], "video")

        image = media["image"]["fields"]
        self.assertIn("prompt", image)
        self.assertIn("Ren over the counter", image.get("composition") or "")
        self.assertEqual(image.get("extras"), ["xtr_second_clerk"])
        self.assertEqual(image.get("crowds"), ["crd_harbour_customers"])
        self.assertIn("living environment", image["prompt"])
        self.assertIn("The clerk serves the waiting customers", image["prompt"])

        sound = media["sound"]["fields"]
        self.assertEqual(sound.get("dialogue_ids"), ["dlg_0001"])
        self.assertTrue(sound.get("lines"))

        video = media["video"]["fields"]
        self.assertEqual(video.get("motion"), "hand settles on the cover")
        self.assertEqual(video.get("extras"), ["xtr_second_clerk"])
        self.assertEqual(video.get("crowds"), ["crd_harbour_customers"])
        self.assertIn("living environment", video["prompt"])
        movements = video.get("movements") or []
        # The event cid happens to contain the beat cid, but packaging cannot
        # use that spelling to manufacture event→beat ownership and inherit the
        # beat's movement bag. The authored frame motion remains exact.
        self.assertEqual(movements, [])

    def test_package_all_media_does_not_write_the_store(self) -> None:
        before = len(list(self.store.nodes()))
        package_all_media(self.store)
        self.assertEqual(len(list(self.store.nodes())), before)

    def test_assemble_preserves_authored_video_v2_plans(self) -> None:
        assemble(self.store, run=RUN)
        video = self.store.node("video_frame_scene_0001_0001")
        assert video is not None
        plan = {
            "format": "storyatom.video_clip_plan.v2",
            "container_id": "scene_0001",
            "clip_count": 1,
            "clips": [{"clip_id": "clip_scene_0001_0001", "sequence": 1}],
        }
        acting = {
            "format": "storyatom.video_acting_plan.v2",
            "container_id": "scene_0001",
            "dialogue_ownership": [],
            "findings": [],
        }
        motion = {
            "format": "storyatom.video_motion_plan.v2",
            "container_id": "scene_0001",
            "clips": [],
        }
        self.store.write_node(
            cid=video.cid,
            type=video.type,
            wave="9",
            authored_by="clip_planner_agent",
            run=RUN,
            scope=video.scope,
            fields={
                **dict(video.fields or {}),
                "video_clip_plan_v2": plan,
                "video_acting_plan_v2": acting,
                "video_motion_plan_v2": motion,
            },
        )

        assemble(self.store, run=f"{RUN}_repackage")
        current = self.store.node("video_frame_scene_0001_0001")
        assert current is not None
        fields = dict(current.fields or {})
        self.assertEqual(fields.get("video_clip_plan_v2"), plan)
        self.assertEqual(fields.get("video_acting_plan_v2"), acting)
        self.assertEqual(fields.get("video_motion_plan_v2"), motion)

    def test_assemble_mints_media_image_sound_video_nodes(self) -> None:
        result = assemble(self.store, run=RUN)
        self.assertTrue(result.get("assembled"))
        for cid in (
            "media_frame_scene_0001_0001",
            "image_frame_scene_0001_0001",
            "sound_frame_scene_0001_0001",
            "video_frame_scene_0001_0001",
        ):
            self.assertIsNotNone(self.store.node(cid))

    def test_write_graph_emits_media_index_without_inventing_video_plan(self) -> None:
        before = json.dumps(
            [[n.guid, n.cid, n.scope, n.version, n.fields] for n in self.store.nodes()],
            ensure_ascii=False,
            sort_keys=True,
        )
        write_graph(self.store, self.dir, scope="short-film")
        path = self.dir / "graph" / "media_by_frame.short-film.json"
        self.assertTrue(path.is_file())
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertIn("frame_scene_0001_0001", data["by_picture"])
        after = json.dumps(
            [[n.guid, n.cid, n.scope, n.version, n.fields] for n in self.store.nodes()],
            ensure_ascii=False,
            sort_keys=True,
        )
        self.assertEqual(before, after)
        self.assertIsNone(self.store.node("video_frame_scene_0001_0001", scope="short-film"))

    def test_agent_authored_plan_is_validated_not_replanned(self) -> None:
        assemble(self.store, run=RUN)
        video = self.store.node("video_frame_scene_0001_0001")
        assert video is not None
        plan = {
            "format": "storyatom.clip_plan.v1",
            "clip_count": 1,
            "clips": [
                {
                    "sequence": 1,
                    "clip_id": "clip_scene_0001_0001",
                    "container_id": "scene_0001",
                    "frame_ids": ["frame_scene_0001_0001"],
                    "represented_chr": ["chr_0001"],
                    "duration_s": 4,
                    "timeline": [
                        {
                            "kind": "dialogue",
                            "start": 0.5,
                            "end": 2.5,
                            "frame_ids": ["frame_scene_0001_0001"],
                            "dialogue_id": "dlg_0001",
                            "speaker": "cast_ren",
                            "text": "Close the ledger.",
                        }
                    ],
                    "extension": None,
                    "tail_visible_cast": ["cast_ren"],
                    "voices": [
                        {
                            "cast_id": "cast_ren",
                            "pitch": "low",
                            "timbre": "gravelled",
                            "tone": "flat",
                            "delivery": "finishes every sentence",
                        }
                    ],
                    "active_arc": [],
                    "manifested_presence": [],
                }
            ],
        }
        self.store.write_node(
            cid=video.cid,
            type=video.type,
            wave="9",
            authored_by="video_prompt_agent",
            run=RUN,
            scope=video.scope,
            fields={
                **dict(video.fields or {}),
                "video_prompt": "agent authored provider prompt",
                "video_extension_prompts": [],
                "video_prompt_plan": plan,
            },
        )
        self.assertEqual(validate_agent_clip_plan(self.store, "scene_0001"), [])


if __name__ == "__main__":
    unittest.main()
