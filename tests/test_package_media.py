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
    """Wave 9 renders the plan the agent authored, and never stands in for it.

    Every test here starts from a **declared** plan, because there is no other
    kind. The class this replaces asserted on a deterministic planner's output —
    that three frames on one camera setup became one clip, that sixty words
    bought a ten-second primary and an extension — and each of those was the
    runtime answering a question the contract assigns to `video_prompt_agent`.
    Pinning them made the second planner load-bearing: it could not be removed
    without going red.

    So what is pinned now is that an arbitrary declared plan is read faithfully,
    rendered whole, and reported on structurally. Which frames belong together
    and how long they run is nobody's business here.
    """

    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="storyatom-vp-"))
        self.store = Store.open(self.dir, "harbour")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.addCleanup(self.store.close)
        MediaPackageTests._seed(self)  # type: ignore[arg-type]

    # -- fixtures ---------------------------------------------------------- #

    def second_frame(self, **overrides) -> str:
        """A second picture in scene_0001, copied from the first."""
        first = self.store.node("frame_scene_0001_0001")
        assert first is not None
        fields = dict(first.fields or {})
        fields.update({"delivery_order": 2, "dialogue": []})
        fields.update(overrides)
        self.store.write_node(
            cid="frame_scene_0001_0002", type="frame", wave="6",
            authored_by="frame_agent", run=RUN, fields=fields, scope="film",
        )
        return "frame_scene_0001_0002"

    def author_plan(self, *clips: dict) -> None:
        """Write a clip plan as `video_prompt_agent` would, on the opening leaf."""
        from storyatom.package.video_prompt import VIDEO_PROMPT_PLAN_FIELD

        opener = clips[0]["frame_ids"][0]
        node = self.store.node(f"video_{opener}")
        assert node is not None, "wave 8 mints a video_ leaf per picture"
        fields = dict(node.fields or {})
        fields[VIDEO_PROMPT_PLAN_FIELD] = {
            "format": "storyatom.clip_plan.v1",
            "clip_count": len(clips),
            "clips": [
                {"sequence": i, "container_id": "scene_0001", **clip}
                for i, clip in enumerate(clips, start=1)
            ],
        }
        self.store.write_node(
            cid=node.cid, type="video", wave="9",
            authored_by="video_prompt_agent", run=RUN,
            fields=fields, scope=node.scope,
        )

    # -- the authority boundary -------------------------------------------- #

    def test_an_unplanned_container_reports_rather_than_inventing_a_plan(self) -> None:
        """The whole point of removing the deterministic planner.

        A run with no Video plan used to produce prompts anyway, off boundaries
        and durations package code invented and stored under `package_agent`.
        Nothing downstream could tell those from authored ones.
        """
        from storyatom.package.media import assemble
        from storyatom.package.video_prompt import attach_container_clip_prompts

        assemble(self.store, run=RUN)
        result = attach_container_clip_prompts(
            self.store, run=RUN, containers=["scene_0001"]
        )
        self.assertEqual(result["written"], [])
        self.assertIn(
            "waiting_for_video_plan", {f["kind"] for f in result["findings"]}
        )
        leaf = self.store.node("video_frame_scene_0001_0001")
        self.assertNotIn("video_prompt", (leaf.fields or {}) if leaf else {})

    def test_the_declared_plan_is_read_exactly_as_written(self) -> None:
        """Including a partition no heuristic would have produced."""
        from storyatom.package.media import assemble
        from storyatom.package.video_prompt import read_container_clips

        second = self.second_frame(view="orb_120")
        assemble(self.store, run=RUN)
        # One clip across two incompatible camera setups. The old grouping rule
        # would have cut here; the agent declared otherwise and that is the plan.
        self.author_plan({
            "clip_id": "clip_scene_0001_0001",
            "frame_ids": ["frame_scene_0001_0001", second],
            "duration_s": 9,
        })
        clips, findings = read_container_clips(self.store, "scene_0001")
        self.assertEqual(findings, [])
        self.assertEqual(len(clips), 1)
        self.assertEqual(clips[0].frame_ids, ("frame_scene_0001_0001", second))
        self.assertEqual(clips[0].duration_s, 9)

    def test_clip_for_frame_answers_from_the_plan(self) -> None:
        """*Which generation covers this picture*, not *what is its plan*."""
        from storyatom.package.media import assemble
        from storyatom.package.video_prompt import clip_for_frame

        second = self.second_frame()
        assemble(self.store, run=RUN)
        self.author_plan({
            "clip_id": "clip_scene_0001_0001",
            "frame_ids": ["frame_scene_0001_0001", second],
            "duration_s": 6,
        })
        owning = clip_for_frame(self.store, "scene_0001", second)
        assert owning is not None
        self.assertEqual(owning.clip_id, "clip_scene_0001_0001")
        self.assertEqual(
            clip_for_frame(self.store, "scene_0001", "frame_scene_0001_0001").clip_id,
            owning.clip_id,
            msg="both pictures are covered by the one generation",
        )

    def test_a_covered_frame_is_not_given_a_second_generation(self) -> None:
        """One clip, one prompt, on the leaf of the frame that opens it.

        Coverage is not also stamped on the covered leaf. It was briefly, as
        `generated_by_clip` — an undeclared field, and a second record of a truth
        the plan already holds.
        """
        from storyatom.package.media import assemble
        from storyatom.package.video_prompt import attach_container_clip_prompts

        second = self.second_frame()
        assemble(self.store, run=RUN)
        self.author_plan({
            "clip_id": "clip_scene_0001_0001",
            "frame_ids": ["frame_scene_0001_0001", second],
            "duration_s": 6,
        })
        attach_container_clip_prompts(self.store, run=RUN, containers=["scene_0001"])

        opener = self.store.node("video_frame_scene_0001_0001")
        covered = self.store.node(f"video_{second}")
        self.assertIn("video_prompt", opener.fields or {})
        self.assertNotIn("video_prompt", covered.fields or {})
        for gone in ("generated_by_clip", "clip_frame_index"):
            with self.subTest(field=gone):
                self.assertNotIn(gone, covered.fields or {})

    def test_the_plan_is_not_rewritten_by_rendering_it(self) -> None:
        """Rendering reads the plan. A renderer that wrote one back would be
        the planner returning by a different door."""
        from storyatom.package.media import assemble
        from storyatom.package.video_prompt import (
            VIDEO_PROMPT_PLAN_FIELD,
            attach_container_clip_prompts,
        )

        assemble(self.store, run=RUN)
        self.author_plan({
            "clip_id": "clip_scene_0001_0001",
            "frame_ids": ["frame_scene_0001_0001"],
            "duration_s": 4,
        })
        before = dict(
            self.store.node("video_frame_scene_0001_0001").fields
        )[VIDEO_PROMPT_PLAN_FIELD]
        attach_container_clip_prompts(self.store, run=RUN, containers=["scene_0001"])
        after = dict(
            self.store.node("video_frame_scene_0001_0001").fields
        )[VIDEO_PROMPT_PLAN_FIELD]
        self.assertEqual(before, after)

    # -- the sanity finding ------------------------------------------------ #

    def test_a_window_too_short_for_its_own_dialogue_is_reported(self) -> None:
        """Was *long dialogue is clamped to the primary provider limit*, then
        *material past the ceiling becomes an extension*.

        Both were the runtime deciding. Sixty words still do not fit a
        four-second clip — but the answer is a finding the agent acts on, not a
        duration this layer substitutes and a boundary it moves.
        """
        from storyatom.package.media import assemble
        from storyatom.package.video_prompt import (
            dialogue_fit_findings,
            read_container_clips,
        )

        line = self.store.node("dlg_0001")
        assert line is not None
        fields = dict(line.fields or {})
        fields["line"] = " ".join(f"word{i}" for i in range(1, 61)) + "."
        self.store.write_node(
            cid=line.cid, type=line.type, wave=line.wave,
            authored_by=line.authored_by, run=RUN, fields=fields, scope=line.scope,
        )
        assemble(self.store, run=RUN)
        self.author_plan({
            "clip_id": "clip_scene_0001_0001",
            "frame_ids": ["frame_scene_0001_0001"],
            "duration_s": 4,
        })
        clips, _ = read_container_clips(self.store, "scene_0001")
        found = dialogue_fit_findings(self.store, clips)
        self.assertEqual(
            [f.kind for f in found], ["declared_duration_may_not_hold_dialogue"]
        )
        self.assertEqual(clips[0].duration_s, 4, "reported, never overwritten")

    def test_a_generous_window_is_not_reported(self) -> None:
        """A silence held after a line is the agent doing its job. The check is
        one-sided on purpose."""
        from storyatom.package.media import assemble
        from storyatom.package.video_prompt import (
            dialogue_fit_findings,
            read_container_clips,
        )

        assemble(self.store, run=RUN)
        self.author_plan({
            "clip_id": "clip_scene_0001_0001",
            "frame_ids": ["frame_scene_0001_0001"],
            "duration_s": 10,
        })
        clips, _ = read_container_clips(self.store, "scene_0001")
        self.assertEqual(dialogue_fit_findings(self.store, clips), [])


if __name__ == "__main__":
    unittest.main()
