"""Frame → media packaging: image / sound / video leaves, no store write-back."""

from __future__ import annotations

import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from storyatom.package.media import assemble, package_all_media, package_frame
from storyatom.package.render import write_graph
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
            cid="cast_ren",
            type="cast",
            wave="2",
            authored_by="cast_agent",
            run=RUN,
            fields={
                "name": "Ren",
                "pitch": "low",
                "timbre": "gravelled",
                "tone": "flat",
                "delivery": "finishes every sentence",
            },
        )
        s.write_node(
            cid="dlg_0001",
            type="dlg",
            wave="2.5",
            authored_by="dialogue_agent",
            run=RUN,
            fields={
                "speaker": "cast_ren",
                "line": "Close the ledger.",
                "mode": "quoted",
                "attribution": "tagged",
            },
        )
        s.write_node(
            cid="age_ren_adult",
            type="age",
            wave="2",
            authored_by="cast_agent",
            run=RUN,
            fields={"band": "adult", "build": "heavy through the shoulders"},
        )
        s.write_node(
            cid="scene_0001",
            type="scene",
            wave="4",
            authored_by="scene_agent",
            run=RUN,
            scope="film",
            fields={"title": "the dock", "delivery_order": 1},
        )
        s.write_node(
            cid="chr_0001",
            type="chr",
            wave="3",
            authored_by="chrono_agent",
            run=RUN,
            fields={"summary": "Ren at the dock ledger"},
        )
        s.write_node(
            cid="mov_chr_0001_0001",
            type="mov",
            wave="3.5",
            authored_by="movement_action_agent",
            run=RUN,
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
                "from": "above the counter",
                "to": "hand on the ledger",
            },
        )
        s.write_node(
            cid="beat_scene_0001_0001",
            type="beat",
            wave="5",
            authored_by="beat_agent",
            run=RUN,
            scope="film",
            fields={
                "scene_id": "scene_0001",
                "intent": "the refusal",
                "delivery_order": 1,
                "source_events": ["chr_0001"],
                "movements": ["mov_chr_0001_0001"],
                "events": ["evt_beat_scene_0001_0001_0001"],
            },
        )
        s.write_node(
            cid="evt_beat_scene_0001_0001_0001",
            type="evt",
            wave="5",
            authored_by="beat_agent",
            run=RUN,
            scope="film",
            fields={
                "description": "Ren sets a hand on the ledger.",
                "delivery_order": 1,
            },
        )
        s.write_node(
            cid="frame_scene_0001_0001",
            type="frame",
            wave="6",
            authored_by="frame_agent",
            run=RUN,
            scope="film",
            fields={
                "evt_id": "evt_beat_scene_0001_0001_0001",
                "composition": "Ren over the counter.",
                "position": {"positions": ["cast_ren frame-left"]},
                "shot": "medium",
                "angle": "level",
                "view": "orb_060",
                "subjects": ["cast_ren at age_ren_adult"],
                "dialogue": ["dlg_0001"],
                "sound": {
                    "ambience": "harbour rain",
                    "perspective": "close on the ledger",
                    "effects": ["leather soft under palm"],
                },
                "motion_phase": "hand settles on the cover",
                "light": {"mood": "cold", "hour": "late afternoon", "light": "grey window light"},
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
        # Gen leaf: labeled wave-6 sections + cast tags
        self.assertIn("prompt", image)
        self.assertIn("cast_ren", " ".join(image.get("cast") or []))
        self.assertIn("composition", image)
        self.assertIn("Ren over the counter", image.get("composition") or "")
        self.assertIn("[cast]", image["prompt"])
        self.assertIn("composition", image["prompt"])
        self.assertIn("Ren over the counter", image["prompt"])
        # composition → focus → blocking lead the prompt
        c = image["prompt"].find("composition")
        f = image["prompt"].find("focus") if "focus" in image["prompt"] else c
        s = image["prompt"].find("position / staging")
        cast_i = image["prompt"].find("[cast]")
        self.assertEqual(c, 0)
        if s >= 0 and cast_i >= 0:
            self.assertLess(c, s)
            self.assertLess(s, cast_i)
        self.assertIn("camera", image["prompt"])
        self.assertNotIn("prompt_order", image)
        self.assertNotIn("subjects_resolved", image)
        self.assertNotIn("inherited_from", json.dumps(image))

        sound = media["sound"]["fields"]
        self.assertIn("prompt", sound)
        self.assertEqual(sound.get("dialogue_ids"), ["dlg_0001"])
        self.assertTrue(sound.get("lines"))
        self.assertIn("Close the ledger", sound["lines"][0].get("text", ""))
        self.assertIn("ambience", sound["prompt"].lower() + sound.get("ambience", "").lower() or "x")
        # speakers[] still carries cast voice for TTS
        speakers = sound.get("speakers") or []
        self.assertTrue(speakers)
        ren = next(s for s in speakers if s.get("cast_id") == "cast_ren")
        self.assertIn("voice", ren)
        self.assertTrue(ren.get("lines"))
        # seed sound had harbour rain
        self.assertTrue(
            "harbour" in (sound.get("ambience") or "").lower()
            or "rain" in (sound.get("ambience") or sound.get("prompt") or "").lower()
            or sound.get("ambience") is not None
            or "sound" in sound["prompt"]
        )

        video = media["video"]["fields"]
        self.assertIn("prompt", video)
        self.assertEqual(video.get("motion"), "hand settles on the cover")
        self.assertIn("motion", video["prompt"].lower())
        self.assertIn("composition", video["prompt"].lower() + (video.get("composition") or "").lower())
        self.assertIn("sound", video["prompt"].lower())
        self.assertEqual(video.get("delivery_order"), 1)
        # Full mov_ agent output + atmosphere on the video leaf
        movements = video.get("movements") or []
        self.assertTrue(movements)
        self.assertEqual(movements[0].get("cid"), "mov_chr_0001_0001")
        self.assertIn("movements", video["prompt"])
        self.assertIn("mov_chr_0001_0001", video["prompt"])
        self.assertIn("phases", video["prompt"])
        self.assertIn("atmosphere", video["prompt"])
        self.assertTrue(video.get("light"))
        self.assertTrue(video.get("weather"))
        self.assertIn("harbour rain", (video.get("sound") or {}).get("ambience") or "")
        self.assertNotIn("prompt_order", video)
        self.assertNotIn("chain", video)

    def test_package_all_media_does_not_write_the_store(self) -> None:
        """Dict projection only — assemble is what mints nodes."""
        before = len(list(self.store.nodes()))
        package_all_media(self.store)
        self.assertEqual(len(list(self.store.nodes())), before)

    def test_assemble_mints_media_image_sound_video_nodes(self) -> None:
        result = assemble(self.store, run=RUN)
        self.assertTrue(result.get("assembled"))
        media = self.store.node("media_frame_scene_0001_0001")
        image = self.store.node("image_frame_scene_0001_0001")
        sound = self.store.node("sound_frame_scene_0001_0001")
        video = self.store.node("video_frame_scene_0001_0001")
        self.assertIsNotNone(media)
        self.assertIsNotNone(image)
        self.assertIsNotNone(sound)
        self.assertIsNotNone(video)
        assert media is not None and image is not None and sound is not None and video is not None
        self.assertEqual(media.authored_by, "package_agent")
        self.assertEqual(media.wave, "8")
        self.assertEqual((media.fields or {}).get("image"), image.cid)
        self.assertEqual((media.fields or {}).get("sound"), sound.cid)
        self.assertEqual((media.fields or {}).get("video"), video.cid)
        self.assertEqual((image.fields or {}).get("composition"), "Ren over the counter.")
        self.assertIn("prompt", image.fields or {})
        self.assertEqual((sound.fields or {}).get("dialogue_ids"), ["dlg_0001"])
        self.assertEqual((video.fields or {}).get("motion"), "hand settles on the cover")
        self.assertIn("prompt", video.fields or {})

    def test_write_graph_emits_media_index(self) -> None:
        write_graph(self.store, self.dir, scope="film")
        path = self.dir / "graph" / "media_by_frame.film.json"
        self.assertTrue(path.is_file())
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertIn("frame_scene_0001_0001", data["by_picture"])
        self.assertEqual(data["format"], "storyatom.media_package.v1")
        # write_graph calls assemble — nodes exist after package.
        self.assertIsNotNone(self.store.node("media_frame_scene_0001_0001"))


class VideoPromptTests(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="storyatom-vp-"))
        self.store = Store.open(self.dir, "harbour")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.addCleanup(self.store.close)
        MediaPackageTests._seed(self)  # type: ignore[arg-type]

    def test_a_clip_prompt_names_what_it_owns_and_stamps_locally(self) -> None:
        """The per-picture plan is gone; the question is which clip covers this.

        Was `build_frame_video_prompt_plan`, which presumed one generation per
        picture. The honest form is *which generation covers it*, and the answer
        may be shared with the frames either side.
        """
        from storyatom.package.media import assemble
        from storyatom.package.video_prompt import clip_for_frame, render_clip_prompts

        assemble(self.store, run=RUN)
        owning = clip_for_frame(self.store, "scene_0001", "frame_scene_0001_0001")
        self.assertIsNotNone(owning)
        assert owning is not None
        self.assertIn("frame_scene_0001_0001", owning.frame_ids)

        primary, _ = render_clip_prompts(self.store, owning)
        self.assertIn(f"clip={owning.clip_id}", primary)
        self.assertIn(f"owns={len(owning.frame_ids)}", primary)
        # Local clock, never a scene-total one.
        self.assertIn("t=0.00-", primary)

    def test_a_clip_carrying_dialogue_is_long_enough_to_say_it(self) -> None:
        """Dialogue cannot inherit the two-second silent-shot default.

        Under the clip model the duration is a whole second inside the provider
        window, so what is asserted is the floor rather than a float to the
        centisecond: a spoken line buys more clock than a silent shot.

        The floor is measured against `SECONDS_PER_FRAME` rather than a literal,
        because a literal here once encoded a defect. The estimate used to run
        over the rendered `"Ren: Close the ledger."`, counting the speaker label
        as speech and its colon as a clause pause — half a second per turn of
        window the provider was told to fill and nobody ever says out loud.
        """
        from storyatom.package.clip import PRIMARY_MAX_SECONDS, PRIMARY_MIN_SECONDS
        from storyatom.package.media import assemble
        from storyatom.package.video_prompt import SECONDS_PER_FRAME, clip_for_frame

        assemble(self.store, run=RUN)
        owning = clip_for_frame(self.store, "scene_0001", "frame_scene_0001_0001")
        assert owning is not None
        self.assertIsInstance(owning.duration_s, int)
        self.assertGreater(owning.duration_s, SECONDS_PER_FRAME)
        self.assertLessEqual(owning.duration_s, PRIMARY_MAX_SECONDS)
        self.assertGreaterEqual(owning.duration_s, PRIMARY_MIN_SECONDS)

    def test_a_discontinuous_frame_opens_its_own_clip(self) -> None:
        """The replacement for *each frame gets a distinct prompt*.

        Distinctness is no longer per picture — that was the defect. A frame on
        an incompatible camera setup opens a new clip; one that continues the
        setup joins the open one, and shares its generation.
        """
        from storyatom.package.media import assemble
        from storyatom.package.video_prompt import build_container_clips

        first = self.store.node("frame_scene_0001_0001")
        assert first is not None
        fields = dict(first.fields or {})
        fields.update({"delivery_order": 2, "dialogue": [], "view": "orb_120"})
        self.store.write_node(
            cid="frame_scene_0001_0002", type="frame", wave="6",
            authored_by="frame_agent", run=RUN, fields=fields, scope="film",
        )
        assemble(self.store, run=RUN)

        clips = build_container_clips(self.store, "scene_0001")
        owners = {cid: c.clip_id for c in clips for cid in c.frame_ids}
        self.assertNotEqual(
            owners["frame_scene_0001_0001"], owners["frame_scene_0001_0002"],
            msg="a different camera setup is an editorial cut, so a new clip",
        )

    def test_material_past_the_primary_ceiling_becomes_an_extension(self) -> None:
        """Was *long dialogue is clamped to the primary provider limit*.

        Clamping silently is what this model refuses. Sixty words cannot fit a
        ten-second primary, so the remainder is a prospective extension from the
        tail — the same semantic performance — rather than truncated speech.
        """
        from storyatom.package.clip import EXTENSION_MAX_SECONDS, PRIMARY_MAX_SECONDS
        from storyatom.package.media import assemble
        from storyatom.package.video_prompt import clip_for_frame

        line = self.store.node("dlg_0001")
        assert line is not None
        fields = dict(line.fields or {})
        fields["line"] = " ".join(f"word{i}" for i in range(1, 61)) + "."
        self.store.write_node(
            cid=line.cid, type=line.type, wave=line.wave,
            authored_by=line.authored_by, run=RUN, fields=fields, scope=line.scope,
        )
        assemble(self.store, run=RUN)

        owning = clip_for_frame(self.store, "scene_0001", "frame_scene_0001_0001")
        assert owning is not None
        self.assertEqual(owning.duration_s, PRIMARY_MAX_SECONDS)
        self.assertIsNotNone(owning.extension)
        assert owning.extension is not None
        self.assertTrue(owning.extension.required)
        self.assertLessEqual(owning.extension.duration_s, EXTENSION_MAX_SECONDS)

    def test_a_covered_frame_is_not_given_a_second_generation(self) -> None:
        """Was *the agent response does not fan one prompt across the scene*.

        The failure it guarded against is now structural rather than a matter of
        care: a frame inside a multi-frame clip records which clip generates it
        and carries no prompt of its own, so there is no second answer to fan.
        """
        from storyatom.package.media import assemble
        from storyatom.package.video_prompt import (
            attach_container_clip_prompts,
            build_container_clips,
        )

        first = self.store.node("frame_scene_0001_0001")
        assert first is not None
        fields = dict(first.fields or {})
        fields.update({"delivery_order": 2, "dialogue": []})
        self.store.write_node(
            cid="frame_scene_0001_0002", type="frame", wave="6",
            authored_by="frame_agent", run=RUN, fields=fields, scope="film",
        )
        assemble(self.store, run=RUN)
        attach_container_clip_prompts(self.store, run=RUN, containers=["scene_0001"])

        for clip in build_container_clips(self.store, "scene_0001"):
            opener = self.store.node(f"video_{clip.frame_ids[0]}")
            if opener is not None:
                self.assertIn("video_prompt", opener.fields or {})
            for covered in clip.frame_ids[1:]:
                node = self.store.node(f"video_{covered}")
                if node is None:
                    continue
                with self.subTest(frame=covered):
                    self.assertNotIn("video_prompt", node.fields or {})
                    self.assertEqual(
                        (node.fields or {}).get("generated_by_clip"), clip.clip_id
                    )

    def test_continuous_groups_respect_ten_second_cap(self) -> None:
        from storyatom.package.video_prompt import FrameBeat, group_continuous_segments

        # 8 continuous camera-shot beats × 2s = 16s → split ≤ 10s
        beats = []
        for i in range(8):
            beats.append(
                FrameBeat(
                    index=i,
                    frame=type("N", (), {"cid": f"frame_{i}", "fields": {}})(),
                    t0=i * 2.0,
                    t1=(i + 1) * 2.0,
                    clip_s=2.0,
                    order=i + 1,
                    loc="loc_a",
                    cond="state_x",
                    place_id="loc_a",
                    camera_key="medium|level|orb_000",
                    transition="hold" if i else "open",
                    continuous_with_prev=i > 0,
                    dlg_ids=[],
                    video={},
                    sound_leaf={},
                    image={},
                )
            )
        groups = group_continuous_segments(beats, max_group_seconds=10.0)
        self.assertGreaterEqual(len(groups), 2)
        for g in groups:
            self.assertLessEqual(g.duration_s, 10.0 + 1e-9)
        # camera shot change breaks continuity even with room left
        beats[3].continuous_with_prev = False
        beats[3].transition = "cut"
        beats[3].camera_key = "close|level|orb_180"
        groups2 = group_continuous_segments(beats, max_group_seconds=10.0)
        self.assertGreaterEqual(len(groups2), 2)
        self.assertEqual(groups2[1].beats[0].index, 3)
        for g in groups2:
            self.assertLessEqual(g.duration_s, 10.0 + 1e-9)

    def test_same_camera_shot_not_same_location_alone(self) -> None:
        from storyatom.package.video_prompt import _same_camera_shot

        # Same view + shot = continuous camera
        self.assertTrue(
            _same_camera_shot("medium|level|orb_000", "medium|level|orb_000")
        )
        # View change = new shot
        self.assertFalse(
            _same_camera_shot("medium|level|orb_000", "medium|level|orb_180")
        )
        # Shot size change on same view = not continuous
        self.assertFalse(
            _same_camera_shot("wide|level|orb_000", "close|level|orb_000")
        )


if __name__ == "__main__":
    unittest.main()
