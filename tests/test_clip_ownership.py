"""One clip may own several consecutive frames, and the runtime may not choose.

The layer this replaces planned per picture: one plan per `frame_`, with grouping
only ever a stitching window *inside* one picture's plan. So *what is one
generation* had two answers and the per-frame one was the one the store carried.

Two properties are worth testing hardest, because both fail quietly.

**The partition.** A frame owned twice is generated twice; a frame owned by
nobody is an authored composition the finished piece never shows — and nothing
downstream can tell, because the clips are the only account of what gets
generated.

**The authority line.** Every check here is structural. There is deliberately no
test asserting that a particular set of frames *should* be one clip, that a beat
*should* run seven seconds, or that a moment *should* earn an extension — those
are the agent's, and a test pinning one would be the runtime taking authority
this whole model exists to hand over. What is pinned is that the declared answer
is well-formed.
"""

from __future__ import annotations

import unittest

from storyatom.package.clip import (
    EXTENSION_MAX_SECONDS,
    EXTENSION_MIN_SECONDS,
    PRIMARY_MAX_SECONDS,
    PRIMARY_MIN_SECONDS,
    TAIL_VISIBILITY_WINDOW_S,
    TIMELINE_KINDS,
    VOICE_FIELDS,
    Clip,
    ClipExtension,
    TimelineEntry,
    VoiceBaseline,
    clip_plan_field,
    validate_partition,
    validate_plan,
)

FRAMES = [f"frame_scene_0003_{n:04d}" for n in range(1, 6)]


def clip(cid: str, frames, duration=6, **kw) -> Clip:
    return Clip(clip_id=cid, frame_ids=tuple(frames), duration_s=duration,
                container_id="scene_0003", **kw)


def kinds(findings) -> set[str]:
    return {f.kind for f in findings}


# --------------------------------------------------------------------------- #
# 1 · The distinction the model exists for
# --------------------------------------------------------------------------- #

class TestClipOwnership(unittest.TestCase):

    def test_one_clip_may_own_several_consecutive_frames(self) -> None:
        """The whole point. A new frame does not by itself mean a new clip."""
        found = validate_partition([clip("clip_a", FRAMES)], FRAMES)
        self.assertEqual(found, [])

    def test_one_frame_per_clip_is_also_valid(self) -> None:
        """An editorial cut per frame is a legitimate answer, not a regression to
        the old model — what changed is that it is now a decision rather than the
        only shape available."""
        clips = [clip(f"clip_{n}", [cid]) for n, cid in enumerate(FRAMES, 1)]
        self.assertEqual(validate_partition(clips, FRAMES), [])

    def test_the_total_is_derived_and_never_stored_alone(self) -> None:
        """Primary and extension are two provider invocations with two windows.
        Storing only a total is how a timeline crosses a boundary the provider
        will not cross."""
        one = clip("clip_a", FRAMES[:2], duration=8,
                   extension=ClipExtension(required=True, duration_s=11))
        self.assertEqual(one.total_duration_s, 19)
        stored = clip_plan_field([one])["clips"][0]
        self.assertEqual(stored["duration_s"], 8)
        self.assertEqual(stored["extension"]["duration_s"], 11)


# --------------------------------------------------------------------------- #
# 2 · The partition, whose failures are all silent
# --------------------------------------------------------------------------- #

class TestPartition(unittest.TestCase):

    def test_a_frame_owned_twice_is_reported(self) -> None:
        clips = [clip("clip_a", FRAMES[:3]), clip("clip_b", FRAMES[2:])]
        self.assertIn("frame_owned_twice", kinds(validate_partition(clips, FRAMES)))

    def test_a_frame_owned_by_nobody_is_reported(self) -> None:
        """An authored composition the finished piece never shows."""
        clips = [clip("clip_a", FRAMES[:2]), clip("clip_b", FRAMES[3:])]
        self.assertIn("frames_unowned", kinds(validate_partition(clips, FRAMES)))

    def test_a_clip_spanning_a_gap_is_reported(self) -> None:
        """One continuous generation cannot cross a hole the provider must invent
        its way over."""
        clips = [clip("clip_a", [FRAMES[0], FRAMES[2]]), clip("clip_b", [FRAMES[1]]),
                 clip("clip_c", FRAMES[3:])]
        self.assertIn("frames_not_consecutive", kinds(validate_partition(clips, FRAMES)))

    def test_frames_out_of_delivery_order_inside_a_clip_are_reported(self) -> None:
        clips = [clip("clip_a", [FRAMES[1], FRAMES[0]]), clip("clip_b", FRAMES[2:])]
        self.assertIn("frames_out_of_order", kinds(validate_partition(clips, FRAMES)))

    def test_clips_out_of_delivery_order_are_reported(self) -> None:
        clips = [clip("clip_b", FRAMES[3:]), clip("clip_a", FRAMES[:3])]
        self.assertIn("clips_out_of_order", kinds(validate_partition(clips, FRAMES)))

    def test_a_clip_owning_nothing_is_reported(self) -> None:
        clips = [clip("clip_a", FRAMES), clip("clip_empty", [])]
        self.assertIn("clip_owns_nothing", kinds(validate_partition(clips, FRAMES)))

    def test_a_frame_this_container_does_not_deliver_is_reported(self) -> None:
        clips = [clip("clip_a", FRAMES), clip("clip_b", ["frame_scene_0009_0001"])]
        self.assertIn("frame_not_delivered", kinds(validate_partition(clips, FRAMES)))

    def test_nothing_is_repaired(self) -> None:
        """There is no correct fix for two clips claiming one frame: picking
        either is choosing what the viewer sees."""
        clips = [clip("clip_a", FRAMES[:3]), clip("clip_b", FRAMES[2:])]
        before = [c.frame_ids for c in clips]
        validate_partition(clips, FRAMES)
        self.assertEqual([c.frame_ids for c in clips], before)


# --------------------------------------------------------------------------- #
# 3 · Durations — checked, never computed
# --------------------------------------------------------------------------- #

class TestDurations(unittest.TestCase):

    def plan(self, **kw):
        return validate_plan([clip("clip_a", FRAMES, **kw)], FRAMES)

    def test_the_primary_window_is_two_to_ten(self) -> None:
        self.assertEqual((PRIMARY_MIN_SECONDS, PRIMARY_MAX_SECONDS), (2, 10))
        for seconds in (2, 6, 10):
            with self.subTest(seconds=seconds):
                self.assertNotIn("duration_out_of_range", kinds(self.plan(duration=seconds)))
        for seconds in (1, 0, 11):
            with self.subTest(seconds=seconds):
                self.assertIn("duration_out_of_range", kinds(self.plan(duration=seconds)))

    def test_the_extension_window_is_two_to_fifteen(self) -> None:
        self.assertEqual((EXTENSION_MIN_SECONDS, EXTENSION_MAX_SECONDS), (2, 15))
        for seconds in (2, 15):
            with self.subTest(seconds=seconds):
                found = self.plan(extension=ClipExtension(required=True, duration_s=seconds))
                self.assertNotIn("duration_out_of_range", kinds(found))
        for seconds in (1, 16):
            with self.subTest(seconds=seconds):
                found = self.plan(extension=ClipExtension(required=True, duration_s=seconds))
                self.assertIn("duration_out_of_range", kinds(found))

    def test_a_fractional_duration_is_refused(self) -> None:
        """Provider windows are whole seconds."""
        self.assertIn("duration_not_integer", kinds(self.plan(duration=7.5)))

    def test_a_boolean_is_refused_explicitly(self) -> None:
        """`True` is an `int` in Python and would otherwise pass as a 1s clip."""
        self.assertIn("duration_not_integer", kinds(self.plan(duration=True)))

    def test_the_ceiling_is_not_a_target(self) -> None:
        """A primary need not reach ten before an extension is used."""
        found = self.plan(duration=3, extension=ClipExtension(required=True, duration_s=12))
        self.assertNotIn("duration_out_of_range", kinds(found))


# --------------------------------------------------------------------------- #
# 4 · One timeline per provider invocation
# --------------------------------------------------------------------------- #

class TestTimeline(unittest.TestCase):

    def test_a_moment_past_the_declared_duration_is_reported(self) -> None:
        """Invisible until a provider truncates: the prompt reads complete and
        the generation stops mid-line."""
        one = clip("clip_a", FRAMES, duration=7, timeline=(
            TimelineEntry("action", 0.0, 8.5, frame_ids=(FRAMES[0],)),
        ))
        self.assertIn("timeline_outside_duration", kinds(validate_plan([one], FRAMES)))

    def test_the_extension_has_its_own_local_clock(self) -> None:
        """A separate invocation, not the back half of one long one — so an
        extension entry at t=0 is correct rather than an overlap."""
        one = clip("clip_a", FRAMES, duration=7, extension=ClipExtension(
            required=False, duration_s=6,
            timeline=(TimelineEntry("action", 0.0, 5.0, frame_ids=(FRAMES[0],)),),
        ))
        self.assertNotIn("timeline_outside_duration", kinds(validate_plan([one], FRAMES)))

    def test_all_eight_frame_relationships_survive(self) -> None:
        """The distinctions between holding an anchor, travelling toward one,
        arriving at one and cutting are what a clip timeline exists to express."""
        for kind in ("frame_hold", "frame_transition", "frame_reached", "cut",
                     "action", "dialogue", "reaction", "camera_motion"):
            with self.subTest(kind=kind):
                self.assertIn(kind, TIMELINE_KINDS)

    def test_an_unknown_kind_is_reported(self) -> None:
        one = clip("clip_a", FRAMES, timeline=(TimelineEntry("vibes", 0.0, 1.0),))
        self.assertIn("timeline_kind_unknown", kinds(validate_plan([one], FRAMES)))

    def test_a_moment_tagging_a_frame_another_clip_owns_is_reported(self) -> None:
        clips = [
            clip("clip_a", FRAMES[:2], timeline=(
                TimelineEntry("frame_hold", 0.0, 2.0, frame_ids=(FRAMES[4],)),
            )),
            clip("clip_b", FRAMES[2:]),
        ]
        self.assertIn("timeline_frame_not_owned", kinds(validate_plan(clips, FRAMES)))

    def test_a_backwards_moment_is_reported(self) -> None:
        one = clip("clip_a", FRAMES, timeline=(TimelineEntry("action", 4.0, 1.0),))
        self.assertIn("timeline_runs_backwards", kinds(validate_plan([one], FRAMES)))


# --------------------------------------------------------------------------- #
# 5 · The tail an extension continues from
# --------------------------------------------------------------------------- #

class TestTailVisibility(unittest.TestCase):

    def test_the_window_is_three_seconds(self) -> None:
        self.assertEqual(TAIL_VISIBILITY_WINDOW_S, 3)

    def test_required_cast_must_be_established_in_the_tail(self) -> None:
        """A continuation is grounded on the tail frame; a body that is not in it
        is a body the provider has to invent."""
        one = clip("clip_a", FRAMES, tail_visible_cast=("cast_lyra",),
                   extension=ClipExtension(
                       required=True, duration_s=8,
                       required_visible_cast=("cast_lyra", "cast_lyron")))
        found = validate_plan([one], FRAMES)
        self.assertIn("extension_cast_not_in_tail", kinds(found))
        self.assertIn("cast_lyron", " ".join(f.detail for f in found))

    def test_a_satisfied_requirement_reports_nothing(self) -> None:
        one = clip("clip_a", FRAMES, tail_visible_cast=("cast_lyra", "cast_lyron"),
                   extension=ClipExtension(
                       required=True, duration_s=8,
                       required_visible_cast=("cast_lyra", "cast_lyron")))
        self.assertEqual(validate_plan([one], FRAMES), [])

    def test_the_runtime_does_not_stage_the_tail(self) -> None:
        """It checks a subset and nothing more. Deciding who the camera can see
        at second seven is staging, and a missing body is a planning finding whose
        fix — a different boundary, or different staging — is the agent's."""
        one = clip("clip_a", FRAMES, tail_visible_cast=(),
                   extension=ClipExtension(required=True, duration_s=8,
                                           required_visible_cast=("cast_lyra",)))
        validate_plan([one], FRAMES)
        self.assertEqual(one.tail_visible_cast, ())

    def test_an_unrequired_extension_is_not_held_to_it(self) -> None:
        one = clip("clip_a", FRAMES, extension=ClipExtension(required=False, duration_s=5))
        self.assertNotIn("extension_cast_not_in_tail", kinds(validate_plan([one], FRAMES)))


# --------------------------------------------------------------------------- #
# 6 · Authored dialogue survives whole
# --------------------------------------------------------------------------- #

class TestDialogue(unittest.TestCase):

    AUTHORED = {"dlg_0042": "Get off my dock.", "dlg_0043": "It was never yours."}

    def spoken(self, *entries) -> list:
        return validate_plan(
            [clip("clip_a", FRAMES, timeline=tuple(entries))],
            FRAMES, authored_dialogue=self.AUTHORED,
        )

    def line(self, cid: str, text: str | None = None, start: float = 0.0) -> TimelineEntry:
        return TimelineEntry("dialogue", start, start + 2.0, dialogue_id=cid,
                             text=self.AUTHORED[cid] if text is None else text)

    def test_every_authored_line_placed_once_reports_nothing(self) -> None:
        self.assertEqual(self.spoken(self.line("dlg_0042"), self.line("dlg_0043", start=2.0)), [])

    def test_a_dropped_line_is_reported(self) -> None:
        """A word the piece spends time on and never says."""
        self.assertIn("dialogue_dropped", kinds(self.spoken(self.line("dlg_0042"))))

    def test_a_line_placed_twice_is_reported(self) -> None:
        found = self.spoken(self.line("dlg_0042"), self.line("dlg_0042", start=2.0),
                            self.line("dlg_0043", start=4.0))
        self.assertIn("dialogue_placed_twice", kinds(found))

    def test_rewritten_text_is_reported(self) -> None:
        """The failure nothing downstream can see: it still reads fluently, still
        has a speaker and a timestamp, and is no longer what the source said."""
        found = self.spoken(self.line("dlg_0042", "Get off of my dock!"),
                            self.line("dlg_0043", start=2.0))
        self.assertIn("dialogue_text_changed", kinds(found))

    def test_a_line_nothing_declares_is_reported(self) -> None:
        entry = TimelineEntry("dialogue", 0.0, 2.0, dialogue_id="dlg_9999", text="?")
        self.assertIn("dialogue_not_authored", kinds(self.spoken(entry)))

    def test_a_line_may_be_spoken_in_an_extension(self) -> None:
        one = clip("clip_a", FRAMES, timeline=(self.line("dlg_0042"),),
                   extension=ClipExtension(
                       required=False, duration_s=5,
                       timeline=(self.line("dlg_0043"),)))
        self.assertEqual(
            validate_plan([one], FRAMES, authored_dialogue=self.AUTHORED), [])

    def test_the_check_is_opt_in(self) -> None:
        """Without the authored map there is nothing to measure completeness
        against, and inventing a denominator would be worse than not checking."""
        self.assertNotIn(
            "dialogue_dropped",
            kinds(validate_plan([clip("clip_a", FRAMES)], FRAMES)),
        )


# --------------------------------------------------------------------------- #
# 7 · Serialization
# --------------------------------------------------------------------------- #

class TestSerialization(unittest.TestCase):

    def test_two_runs_of_one_plan_serialize_identically(self) -> None:
        clips = [clip("clip_a", FRAMES[:2]), clip("clip_b", FRAMES[2:])]
        self.assertEqual(clip_plan_field(clips), clip_plan_field(clips))

    def test_the_sequence_is_global_and_starts_at_one(self) -> None:
        clips = [clip("clip_a", FRAMES[:2]), clip("clip_b", FRAMES[2:])]
        self.assertEqual([c["sequence"] for c in clip_plan_field(clips)["clips"]], [1, 2])

    def test_canonical_relations_are_retained_beside_the_sequence(self) -> None:
        one = clip("clip_a", FRAMES[:2], represented_chr=("chr_0031",))
        stored = clip_plan_field([one])["clips"][0]
        self.assertEqual(stored["clip_id"], "clip_a")
        self.assertEqual(stored["container_id"], "scene_0003")
        self.assertEqual(stored["frame_ids"], FRAMES[:2])
        self.assertEqual(stored["represented_chr"], ["chr_0031"])

    def test_a_clip_with_no_extension_says_so_rather_than_omitting_it(self) -> None:
        self.assertIsNone(clip_plan_field([clip("clip_a", FRAMES)])["clips"][0]["extension"])


# --------------------------------------------------------------------------- #
# 8 · The authority boundary
# --------------------------------------------------------------------------- #

class PlannedContainer(unittest.TestCase):
    """A container whose clips the agent declares, rather than a heuristic.

    Every fixture here authors its plan explicitly, because that is the only
    way a plan comes to exist. Nothing in the package layer will produce one.
    """

    LINES = {1: "Look up.", 2: "I stayed.", 3: "Say it."}
    MOVES = {1: "she lifts her chin", 2: "she takes the rail", 3: "she lets go"}

    def store(self, *, subjects=None, frames=3):
        from pathlib import Path

        from storyatom.store.db import Store

        store = Store(Path(":memory:"), "harbour")
        self.addCleanup(store.close)
        store.write_node(cid="scene_0003", type="scene", wave="4",
                         authored_by="scene_agent", run="r",
                         fields={"number": 3, "events": ["chr_0031"]})
        store.write_node(
            cid="cast_lyra", type="cast", wave="2",
            authored_by="cast_agent", run="r",
            fields={"name": "Lyra", "pitch": "mid, and it holds", "timbre": "clear",
                    "tone": "even", "delivery": "finishes the thought",
                    "ages": ["age_lyra_adult"]},
        )
        store.write_node(
            cid="age_lyra_adult", type="age", wave="2",
            authored_by="cast_agent", run="r",
            fields={"band": "adult", "pitch": "lower than it used to be",
                    "delivery": "leaves a beat before the last word"},
        )
        for cid, fields in (
            ("xtr_dockhand", {"applies": ["chr_0031"], "name": "a dockhand"}),
            ("crd_quay", {"applies": ["chr_0031"], "how_many": "a working quay"}),
            ("xtr_unseen", {"applies": ["chr_0031"], "name": "someone inside"}),
        ):
            store.write_node(cid=cid, type=cid.split("_")[0], wave="3.5",
                             authored_by="presence_agent", run="r", fields=fields)
        store.write_node(
            cid="arc_lyra", type="arc", wave="3.5",
            authored_by="arc_agent", run="r",
            fields={"cast_id": "cast_lyra",
                    "from": "still trying to look unshaken",
                    "to": "defensive about looking inexperienced",
                    "progression": [{"from_chr": "chr_0031", "to_chr": "chr_0033",
                                     "text": "Space is affecting her."}]},
        )
        if subjects is None:
            subjects = ["cast_lyra at age_lyra_adult", "xtr_dockhand", "crd_quay"]
        for n in range(1, frames + 1):
            store.write_node(cid=f"chr_003{n}", type="chr", wave="5",
                             authored_by="chrono_agent", run="r",
                             fields={"event": f"moment {n} at the rail",
                                     "dialogue": [f"dlg_010{n}"]})
            store.write_node(cid=f"dlg_010{n}", type="dlg", wave="3",
                             authored_by="dialogue_agent", run="r",
                             fields={"speaker": "cast_lyra", "text": self.LINES[n]})
            store.write_node(cid=f"mov_010{n}", type="mov", wave="5",
                             authored_by="movement_agent", run="r",
                             fields={"of": f"chr_003{n}", "actors": ["cast_lyra"],
                                     "description": self.MOVES[n]})
            store.write_node(
                cid=f"frame_scene_0003_{n:04d}", type="frame", wave="6",
                authored_by="frame_agent", run="r",
                fields={"delivery_order": n, "evt_id": f"chr_003{n}",
                        "shot": "medium", "angle": "level", "view": "rad_180",
                        "subjects": subjects, "composition": f"composition {n}"},
            )
            store.write_node(cid=f"video_frame_scene_0003_{n:04d}", type="video",
                             wave="8", authored_by="package_agent", run="r", fields={})
        return store

    def author(self, store, *clips: dict) -> None:
        from storyatom.package.video_prompt import VIDEO_PROMPT_PLAN_FIELD

        opener = clips[0]["frame_ids"][0]
        node = store.node(f"video_{opener}")
        fields = dict(node.fields or {})
        fields[VIDEO_PROMPT_PLAN_FIELD] = {
            "format": "storyatom.clip_plan.v1",
            "clip_count": len(clips),
            "clips": [
                {"sequence": i, "container_id": "scene_0003", **clip}
                for i, clip in enumerate(clips, start=1)
            ],
        }
        store.write_node(cid=node.cid, type="video", wave="9",
                         authored_by="video_prompt_agent", run="r", fields=fields)

    def three_frame_plan(self, **overrides) -> dict:
        """One clip owning all three anchors, with a declared timeline."""
        plan = {
            "clip_id": "clip_scene_0003_0001",
            "frame_ids": [f"frame_scene_0003_{n:04d}" for n in (1, 2, 3)],
            "duration_s": 8,
            "tail_visible_cast": ["cast_lyra"],
            "timeline": [
                {"kind": "frame_hold", "start": 0.0, "end": 2.0,
                 "frame_ids": ["frame_scene_0003_0001"]},
                {"kind": "dialogue", "start": 0.4, "end": 1.6,
                 "dialogue_id": "dlg_0101", "speaker": "cast_lyra",
                 "text": self.LINES[1]},
                {"kind": "frame_transition", "start": 2.0, "end": 2.6,
                 "frame_ids": ["frame_scene_0003_0001", "frame_scene_0003_0002"]},
                {"kind": "frame_reached", "start": 2.6, "end": 2.6,
                 "frame_ids": ["frame_scene_0003_0002"]},
                {"kind": "dialogue", "start": 2.9, "end": 4.3,
                 "dialogue_id": "dlg_0102", "speaker": "cast_lyra",
                 "text": self.LINES[2]},
                {"kind": "frame_transition", "start": 4.8, "end": 5.3,
                 "frame_ids": ["frame_scene_0003_0002", "frame_scene_0003_0003"]},
                {"kind": "frame_reached", "start": 5.3, "end": 5.3,
                 "frame_ids": ["frame_scene_0003_0003"]},
                {"kind": "action", "start": 5.3, "end": 8.0,
                 "frame_ids": ["frame_scene_0003_0003"], "text": "she lets go"},
                {"kind": "dialogue", "start": 5.6, "end": 6.8,
                 "dialogue_id": "dlg_0103", "speaker": "cast_lyra",
                 "text": self.LINES[3]},
            ],
        }
        plan.update(overrides)
        return plan

    def rendered(self, store, clip_plan=None):
        from storyatom.package.video_prompt import (
            read_container_clips,
            render_clip_prompts,
            resolved_context,
        )

        self.author(store, clip_plan or self.three_frame_plan())
        clips, problems = read_container_clips(store, "scene_0003")
        self.assertEqual(problems, [])
        resolved, _ = resolved_context(store, clips[0])
        primary, extensions = render_clip_prompts(store, resolved)
        return resolved, primary, extensions


class TestNoSecondPlanner(PlannedContainer):
    """The deterministic planner is removed, not softened.

    It chose grouping, durations, extensions and staging, and `render.py`
    attached its output as the baseline package path — so those choices became
    stored production truth authored as `package_agent`. Calling it a scaffold
    did not change what it was: a second answer to every question the contract
    assigns to `video_prompt_agent`, and the one a run without an LLM key
    actually used.
    """

    def test_the_planner_and_its_grouping_are_gone(self) -> None:
        """Names that still import are names somebody re-adopts."""
        import storyatom.package.video_prompt as module

        for name in ("build_container_clips", "group_continuous_segments",
                     "ContinuousGroup", "_whole_seconds", "_clip_family",
                     "_invocation_timeline", "_anchor_entries",
                     "_same_camera_shot", "_clip_timeline", "_mark_covered"):
            with self.subTest(name=name):
                self.assertFalse(hasattr(module, name))

    def test_the_local_arc_range_reading_is_gone(self) -> None:
        """Range containment belongs to the Arc layer that declares it."""
        import storyatom.package.video_prompt as module

        for name in ("_declared_chr_ids", "_chr_ordinal"):
            with self.subTest(name=name):
                self.assertFalse(hasattr(module, name))

    def test_an_unplanned_container_waits_rather_than_inventing(self) -> None:
        from storyatom.package.video_prompt import read_container_clips

        clips, findings = read_container_clips(self.store(), "scene_0003")
        self.assertEqual(clips, [])
        self.assertEqual([f.kind for f in findings], ["waiting_for_video_plan"])

    def test_nothing_is_written_without_a_plan(self) -> None:
        from storyatom.package.video_prompt import attach_container_clip_prompts

        store = self.store()
        result = attach_container_clip_prompts(store, containers=["scene_0003"])
        self.assertEqual(result["written"], [])
        for n in (1, 2, 3):
            leaf = store.node(f"video_frame_scene_0003_{n:04d}")
            with self.subTest(frame=n):
                self.assertNotIn("video_prompt", leaf.fields or {})

    def test_a_declared_partition_no_heuristic_would_pick_is_honoured(self) -> None:
        """Three anchors on one camera setup, declared as three clips.

        The removed grouping rule would have made them one. Whether that reading
        is better is not this layer's call — the agent saw the material.
        """
        from storyatom.package.video_prompt import read_container_clips

        store = self.store()
        self.author(store, *[
            {"clip_id": f"clip_scene_0003_{n:04d}",
             "frame_ids": [f"frame_scene_0003_{n:04d}"], "duration_s": 2 + n}
            for n in (1, 2, 3)
        ])
        clips, findings = read_container_clips(store, "scene_0003")
        self.assertEqual(findings, [])
        self.assertEqual([c.duration_s for c in clips], [3, 4, 5])
        self.assertEqual([len(c.frame_ids) for c in clips], [1, 1, 1])

    def test_a_plan_survives_being_written_and_read_back(self) -> None:
        """`clip_plan_field` and the reader are one pair, and must stay one.

        The serializer is the shape the agent's patch mirrors, so a field the
        writer emits and the reader drops is a field that silently stops
        existing the moment a plan makes a round trip through the store.
        """
        from storyatom.package.video_prompt import read_container_clips

        store = self.store()
        original = Clip(
            clip_id="clip_scene_0003_0001",
            frame_ids=tuple(f"frame_scene_0003_{n:04d}" for n in (1, 2, 3)),
            duration_s=8,
            container_id="scene_0003",
            represented_chr=("chr_0031", "chr_0032"),
            tail_visible_cast=("cast_lyra",),
            voices=(VoiceBaseline("cast_lyra", "mid", "clear", "even", "unhurried",
                                  "age_lyra_adult"),),
            active_arc=("arc_lyra",),
            manifested_presence=("xtr_dockhand", "crd_quay"),
            timeline=(
                TimelineEntry("frame_hold", 0.0, 4.0,
                              frame_ids=("frame_scene_0003_0001",)),
                TimelineEntry("dialogue", 0.4, 1.6, dialogue_id="dlg_0101",
                              speaker="cast_lyra", text=self.LINES[1]),
            ),
            extension=ClipExtension(
                required=True, duration_s=6, required_visible_cast=("cast_lyra",),
                timeline=(TimelineEntry("action", 0.0, 6.0,
                                        frame_ids=("frame_scene_0003_0003",),
                                        text="she stays"),),
            ),
        )
        payload = clip_plan_field([original])
        node = store.node("video_frame_scene_0003_0001")
        fields = dict(node.fields or {})
        fields["video_prompt_plan"] = payload
        store.write_node(cid=node.cid, type="video", wave="9",
                         authored_by="video_prompt_agent", run="r", fields=fields)

        clips, findings = read_container_clips(store, "scene_0003")
        self.assertEqual(findings, [])
        self.assertEqual(clips, [original])

    def test_a_malformed_plan_is_reported_not_repaired(self) -> None:
        from storyatom.package.video_prompt import read_container_clips

        store = self.store()
        self.author(store, {"frame_ids": ["frame_scene_0003_0001"], "duration_s": 4})
        _, findings = read_container_clips(store, "scene_0003")
        self.assertIn("clip_plan_malformed", kinds(findings))

    def test_a_declared_duration_out_of_range_is_reported_not_clamped(self) -> None:
        """The clamp was the runtime picking a number it was told not to pick."""
        from storyatom.package.video_prompt import read_container_clips

        store = self.store()
        self.author(store, self.three_frame_plan(duration_s=44))
        clips, _ = read_container_clips(store, "scene_0003")
        self.assertEqual(clips[0].duration_s, 44)
        self.assertIn(
            "duration_out_of_range",
            kinds(validate_plan(clips, [c for c in clips[0].frame_ids])),
        )


class TestTheRenderedClipIsTheDeclaredOne(PlannedContainer):
    """The prompt is the plan projected, and it covers every frame the clip owns.

    Two defects met here. The renderer grounded on the opening frame alone, so a
    clip owning three anchors declared a window sized for all three and described
    one. And it *recomputed* timing rather than reading the declared timeline,
    which is the planner returning by a different door.
    """

    def test_every_owned_anchor_is_grounded(self) -> None:
        _, primary, _ = self.rendered(self.store())
        for n in (1, 2, 3):
            with self.subTest(anchor=n):
                self.assertIn(f"frame_scene_0003_{n:04d}", primary)
                self.assertIn(f"composition {n}", primary)

    def test_movement_on_a_later_owned_frame_is_not_lost(self) -> None:
        """Event-local performance changes across the anchors a clip owns."""
        _, primary, _ = self.rendered(self.store())
        for n in (1, 2, 3):
            with self.subTest(anchor=n):
                self.assertIn(self.MOVES[n], primary)

    def test_dialogue_on_a_later_owned_frame_is_spoken_exactly_once(self) -> None:
        """The regression the review asked for by name.

        Cues came from `owned[0]`, so a line attached to the second or third
        frame of a clip was dropped from the prompt while its seconds were still
        spent on the window.
        """
        _, primary, _ = self.rendered(self.store())
        rows = [r for r in primary.splitlines() if "dialogue_t=" in r]
        self.assertEqual(len(rows), 3)
        for n, cid in ((1, "dlg_0101"), (2, "dlg_0102"), (3, "dlg_0103")):
            with self.subTest(line=cid):
                spoken = [r for r in rows if f"dlg={cid}" in r]
                self.assertEqual(len(spoken), 1)
                self.assertIn(self.LINES[n], spoken[0])

    def test_the_frame_timeline_is_the_declared_one(self) -> None:
        _, primary, _ = self.rendered(self.store())
        rows = [r for r in primary.splitlines() if "frame_t=" in r]
        self.assertEqual(len(rows), 5)
        self.assertIn("frame_t=2.60-2.60s kind=frame_reached", " ".join(rows))
        self.assertNotIn("kind=cut", " ".join(rows))

    def test_the_renderer_invents_no_timing_of_its_own(self) -> None:
        """A declared plan with no timeline gets no substituted one — the block
        says so rather than showing a runtime default as though it were
        authored."""
        store = self.store()
        _, primary, _ = self.rendered(store, self.three_frame_plan(timeline=[]))
        self.assertIn("declared=false", primary)
        self.assertNotIn("dialogue_t=", primary)

    def test_the_declared_windows_reach_the_provider(self) -> None:
        store = self.store()
        clip, primary, extensions = self.rendered(store, self.three_frame_plan(
            duration_s=6,
            extension={"required": True, "duration_s": 12, "source": "primary_tail",
                       "tail_visibility_window_s": 3,
                       "required_visible_cast": ["cast_lyra"],
                       "timeline": [{"kind": "action", "start": 0.0, "end": 12.0,
                                     "frame_ids": ["frame_scene_0003_0003"],
                                     "text": "she stays where she is"}]},
        ))
        self.assertEqual(len(extensions), 1)
        self.assertIn("primary_duration_s=6", primary)
        self.assertIn(f"max_duration_s={PRIMARY_MAX_SECONDS}", primary)
        self.assertIn("extension_duration_s=12", extensions[0])
        self.assertIn(f"max_duration_s={EXTENSION_MAX_SECONDS}", extensions[0])
        self.assertIn("she stays where she is", extensions[0])

    def test_the_tail_visibility_plan_reaches_both_invocations(self) -> None:
        _, primary, extensions = self.rendered(self.store(), self.three_frame_plan(
            extension={"required": True, "duration_s": 5, "source": "primary_tail",
                       "tail_visibility_window_s": 3,
                       "required_visible_cast": ["cast_lyra"]},
        ))
        self.assertIn("tail_visibility_contract", primary)
        self.assertIn("cast_lyra", primary)
        self.assertIn("tail_visibility_contract", extensions[0])

    def test_the_extension_does_not_replay_the_primary(self) -> None:
        """Its rows are its own declared timeline, not the primary's rerun."""
        _, primary, extensions = self.rendered(self.store(), self.three_frame_plan(
            extension={"required": False, "duration_s": 4,
                       "timeline": [{"kind": "action", "start": 0.0, "end": 4.0,
                                     "frame_ids": ["frame_scene_0003_0003"],
                                     "text": "the aftermath only"}]},
        ))
        self.assertIn("the aftermath only", extensions[0])
        for line in self.LINES.values():
            with self.subTest(line=line):
                self.assertNotIn(line, extensions[0].split("dialogue_timeline")[-1])


class TestResolvedIntakes(PlannedContainer):
    """Voice, Arc and Presence are consumed from upstream, never re-derived."""

    def test_voice_comes_from_the_canonical_card_and_the_declared_age(self) -> None:
        """Stage variation replaces only the fields the `age_` actually declares."""
        clip, _, _ = self.rendered(self.store())
        self.assertEqual(len(clip.voices), 1)
        voice = clip.voices[0]
        self.assertEqual(voice.cast_id, "cast_lyra")
        self.assertEqual(voice.age_id, "age_lyra_adult")
        self.assertEqual(voice.pitch, "lower than it used to be")
        self.assertEqual(voice.delivery, "leaves a beat before the last word")
        self.assertEqual(voice.timbre, "clear", "the age declared none")
        self.assertEqual(voice.tone, "even")

    def test_the_age_binding_is_the_declared_one_not_list_adjacency(self) -> None:
        """A bare `age_` sitting beside two cast members used to be read as the
        second one's stage, because pairing was by encounter order."""
        store = self.store(subjects=["cast_lyra at age_lyra_adult", "cast_other"])
        store.write_node(cid="cast_other", type="cast", wave="2",
                         authored_by="cast_agent", run="r",
                         fields={"name": "Other", "pitch": "high"})
        clip, _, _ = self.rendered(store)
        by_cast = {v.cast_id: v for v in clip.voices}
        self.assertEqual(by_cast["cast_lyra"].age_id, "age_lyra_adult")
        self.assertEqual(by_cast["cast_other"].age_id, "")

    def test_presence_is_inherited_from_the_frame(self) -> None:
        clip, _, _ = self.rendered(self.store())
        self.assertEqual(
            set(clip.manifested_presence), {"xtr_dockhand", "crd_quay"}
        )

    def test_presence_is_not_rebuilt_from_applies(self) -> None:
        """`xtr_unseen` applies to the same `chr_` and was not put in shot."""
        clip, _, _ = self.rendered(self.store())
        self.assertNotIn("xtr_unseen", clip.manifested_presence)

    def test_arc_needs_the_canonical_range_api_and_says_so(self) -> None:
        """Reported rather than approximated.

        The local reading this replaces looked for `chr_start` / `chr_end` where
        the Arc contract declares `from_chr` / `to_chr`, and compared ids by
        stripping their digits rather than by the padded-ordinal rule. Against
        real Arc data it attached nothing; against compound ids it would have
        widened silently. A second interpretation that disagrees with upstream is
        worse than an honest gap.
        """
        from storyatom.package.video_prompt import resolved_context, read_container_clips

        store = self.store()
        self.author(store, self.three_frame_plan())
        clips, _ = read_container_clips(store, "scene_0003")
        resolved, gaps = resolved_context(store, clips[0])
        try:
            from storyatom.graph.navigate import active_progression  # noqa: F401
        except ImportError:
            self.assertEqual([g.kind for g in gaps], ["arc_resolution_unavailable"])
            self.assertEqual(resolved.active_arc, ())
        else:
            self.assertEqual(gaps, [])
            self.assertIn("arc_lyra", resolved.active_arc)

    def test_a_declared_arc_is_not_second_guessed(self) -> None:
        """Where the agent declared the context, the declaration stands."""
        from storyatom.package.video_prompt import read_container_clips, resolved_context

        store = self.store()
        self.author(store, self.three_frame_plan(active_arc=["arc_lyra"]))
        clips, _ = read_container_clips(store, "scene_0003")
        resolved, gaps = resolved_context(store, clips[0])
        self.assertEqual(resolved.active_arc, ("arc_lyra",))
        self.assertEqual(gaps, [])

    def test_the_resolved_context_reaches_the_prompt(self) -> None:
        _, primary, _ = self.rendered(self.store())
        self.assertIn("voice=cast_lyra", primary)
        self.assertIn("manifested_presence=", primary)


class TestDeclaredContracts(unittest.TestCase):
    """Schema, spec and prompt say the same thing as the code."""

    def test_wave_nine_declares_the_voice_and_arc_intakes(self) -> None:
        from storyatom.waves.spec import AGENTS

        load = AGENTS["video_prompt_agent"].load_bearing
        for prefix in ("cast_", "age_", "arc_", "mov_", "frame_", "xtr_", "crd_"):
            with self.subTest(prefix=prefix):
                self.assertIn(prefix, load)

    def test_wave_nine_does_not_compose_pictures(self) -> None:
        """Adding xtr_/crd_ to load-bearing must not open an applies[] hop."""
        from storyatom.waves.spec import AGENTS

        self.assertEqual(AGENTS["video_prompt_agent"].namespaces, ())

    def test_the_voice_baseline_is_four_declared_fields_on_cast(self) -> None:
        """Structured, so nothing parses prose for a voice."""
        import json
        from pathlib import Path

        root = Path(__file__).resolve().parents[1]
        example = json.loads(
            (root / "agent_prompts" / "examples" / "cast_agent.json").read_text(
                encoding="utf-8"
            )
        )
        blob = json.dumps(example)
        for field in VOICE_FIELDS:
            with self.subTest(field=field):
                self.assertIn(f'"{field}"', blob)

    def test_the_stored_plan_validates_against_its_schema(self) -> None:
        import json
        from pathlib import Path

        root = Path(__file__).resolve().parents[1]
        schema = json.loads(
            (root / "schemas" / "clip_plan.schema.json").read_text(encoding="utf-8")
        )
        one = Clip(
            clip_id="clip_scene_0003_0001",
            frame_ids=("frame_scene_0003_0001", "frame_scene_0003_0002"),
            duration_s=8, container_id="scene_0003",
            timeline=(TimelineEntry("frame_hold", 0.0, 8.0,
                                    frame_ids=("frame_scene_0003_0001",)),),
            extension=ClipExtension(required=True, duration_s=11,
                                    required_visible_cast=("cast_lyra",)),
        )
        payload = clip_plan_field([one])
        self.assertEqual(payload["format"], schema["properties"]["format"]["const"])
        entry = payload["clips"][0]
        for key in schema["properties"]["clips"]["items"]["required"]:
            with self.subTest(key=key):
                self.assertIn(key, entry)
        kinds_allowed = schema["definitions"]["timeline"]["items"]["properties"]["kind"]["enum"]
        self.assertEqual(tuple(kinds_allowed), TIMELINE_KINDS)

    def test_the_schema_pins_both_provider_windows(self) -> None:
        import json
        from pathlib import Path

        root = Path(__file__).resolve().parents[1]
        schema = json.loads(
            (root / "schemas" / "clip_plan.schema.json").read_text(encoding="utf-8")
        )
        clip = schema["properties"]["clips"]["items"]["properties"]
        self.assertEqual(clip["duration_s"]["minimum"], PRIMARY_MIN_SECONDS)
        self.assertEqual(clip["duration_s"]["maximum"], PRIMARY_MAX_SECONDS)
        extension = clip["extension"]["oneOf"][1]["properties"]
        self.assertEqual(extension["duration_s"]["minimum"], EXTENSION_MIN_SECONDS)
        self.assertEqual(extension["duration_s"]["maximum"], EXTENSION_MAX_SECONDS)

    def test_the_role_prompt_states_the_clip_and_authority_contracts(self) -> None:
        from pathlib import Path

        root = Path(__file__).resolve().parents[1]
        text = (root / "agent_prompts" / "roles" / "video_prompt_agent.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("A new frame does not mean a new clip", text)
        self.assertIn("`2..10`", text)
        self.assertIn("`2..15`", text)
        self.assertIn("final three seconds", text)
        self.assertIn("modulate delivery", text)
        self.assertIn("the authored node is what happens", text)
        self.assertIn("Do not restage the room from raw `applies[]`", text)
        self.assertNotIn("for **every picture**", text)
        self.assertNotIn("at most **10.00 seconds**", text)
        self.assertNotIn("from 1 through 10", text)

    def test_the_role_prompt_says_the_plan_is_never_manufactured(self) -> None:
        """The agent has to know nothing downstream will fill a gap it leaves."""
        from pathlib import Path

        root = Path(__file__).resolve().parents[1]
        text = (root / "agent_prompts" / "roles" / "video_prompt_agent.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("waiting_for_video_plan", text)

    def test_the_design_note_no_longer_says_one_second(self) -> None:
        from pathlib import Path

        text = (Path(__file__).resolve().parents[1]
                / "docs" / "video_clip_ownership_plan.md").read_text(encoding="utf-8")
        self.assertNotIn("from 1 through 10", text)
        self.assertNotIn("1 through 15", text)
        self.assertIn("from 2 through 10", text)
        self.assertIn("2 through 15", text)
        self.assertIn("Resolve active `arc_`", text)
        self.assertIn("does not return to raw `applies[]`", text)


# --------------------------------------------------------------------------- #
# 9 · Dialogue continued across one clip's two invocations
# 9 · Dialogue continued across one clip's two invocations
# --------------------------------------------------------------------------- #

class TestContinuedDialogue(unittest.TestCase):
    """A line continued into its own extension is not a duplicate.

    The extension is a provider continuation of the same performance, so a line
    too long for the primary is split at a word boundary rather than compressed
    to fit — which is the behaviour the two-window duration contract exists to
    make possible.
    """

    AUTHORED = {"dlg_0042": "Get off my dock before I stop asking."}

    def split(self, head: str, tail: str) -> list:
        one = Clip(
            clip_id="clip_a", frame_ids=tuple(FRAMES), duration_s=6,
            container_id="scene_0003",
            timeline=(TimelineEntry("dialogue", 1.0, 6.0,
                                    dialogue_id="dlg_0042", text=head),),
            extension=ClipExtension(
                required=False, duration_s=5,
                timeline=(TimelineEntry("dialogue", 0.0, 3.0,
                                        dialogue_id="dlg_0042", text=tail),)),
        )
        return validate_plan([one], FRAMES, authored_dialogue=self.AUTHORED)

    def test_halves_that_rejoin_are_one_complete_line(self) -> None:
        self.assertEqual(self.split("Get off my dock", "before I stop asking."), [])

    def test_a_lost_tail_is_reported_as_truncation_not_rewriting(self) -> None:
        """The two read identically in a diff and want opposite fixes: a rewrite
        is the agent paraphrasing, a truncation is a boundary that must move."""
        found = kinds(self.split("Get off my dock", "before I stop"))
        self.assertIn("dialogue_truncated", found)
        self.assertNotIn("dialogue_text_changed", found)

    def test_a_paraphrase_is_still_reported_as_rewriting(self) -> None:
        found = kinds(self.split("Get off of my dock", "before I stop asking."))
        self.assertIn("dialogue_text_changed", found)
        self.assertNotIn("dialogue_truncated", found)

    def test_the_same_line_twice_in_one_invocation_is_duplication(self) -> None:
        one = Clip(
            clip_id="clip_a", frame_ids=tuple(FRAMES), duration_s=6,
            container_id="scene_0003",
            timeline=(
                TimelineEntry("dialogue", 0.0, 3.0, dialogue_id="dlg_0042",
                              text=self.AUTHORED["dlg_0042"]),
                TimelineEntry("dialogue", 3.0, 6.0, dialogue_id="dlg_0042",
                              text=self.AUTHORED["dlg_0042"]),
            ),
        )
        found = kinds(validate_plan([one], FRAMES, authored_dialogue=self.AUTHORED))
        self.assertIn("dialogue_placed_twice", found)

    def test_two_clips_speaking_one_line_is_duplication(self) -> None:
        entry = TimelineEntry("dialogue", 0.0, 3.0, dialogue_id="dlg_0042",
                              text=self.AUTHORED["dlg_0042"])
        found = kinds(validate_plan(
            [clip("clip_a", FRAMES[:2], timeline=(entry,)),
             clip("clip_b", FRAMES[2:], timeline=(entry,))],
            FRAMES, authored_dialogue=self.AUTHORED,
        ))
        self.assertIn("dialogue_placed_twice", found)
# 10 · The worked example
# --------------------------------------------------------------------------- #

class TestTheWorkedExampleTeachesTheClipModel(unittest.TestCase):
    """The example is the only part of the prompt an agent copies verbatim.

    It survived the model change untouched: the role prompt, the schema and the
    code all moved to clip ownership while `agent_prompts/examples/` still held
    `storyatom.video_prompt_plan.v2` — a plan keyed `frame_id` with one entry per
    picture, `index`/`source` clips and float seconds. An agent handed a
    contradiction between the contract and the worked example has no way to know
    the example is the stale half, and imitation is the cheaper of the two.

    Nothing checked it, either. `test_the_stored_plan_validates_against_its
    _schema` builds a plan in code and validates *that*, which passes happily
    while the shipped example does not parse. So the checks here read the file.
    """

    def example(self) -> dict:
        import json
        from pathlib import Path

        root = Path(__file__).resolve().parents[1]
        raw = (root / "agent_prompts" / "examples" / "video_prompt_agent.json")
        return json.loads(raw.read_text(encoding="utf-8"))

    def plan(self) -> dict:
        for patch in self.example()["patches"]:
            if patch["field"] == "video_prompt_plan":
                return patch["value"]
        self.fail("the example emits no video_prompt_plan")

    def test_the_example_plan_validates_against_the_schema(self) -> None:
        """The defect, stated as the thing that would have caught it."""
        import json
        from pathlib import Path

        try:
            import jsonschema
        except ImportError:
            self.skipTest("jsonschema is not installed")

        root = Path(__file__).resolve().parents[1]
        schema = json.loads(
            (root / "schemas" / "clip_plan.schema.json").read_text(encoding="utf-8")
        )
        jsonschema.validate(self.plan(), schema)

    def test_the_example_declares_the_clip_plan_format(self) -> None:
        self.assertEqual(self.plan()["format"], "storyatom.clip_plan.v1")

    def test_the_example_owns_more_than_one_frame(self) -> None:
        """A one-frame example teaches the per-picture model by omission — the
        agent never sees the case the whole change exists for."""
        widest = max(len(one["frame_ids"]) for one in self.plan()["clips"])
        self.assertGreater(widest, 1)

    def test_the_example_durations_are_whole_seconds(self) -> None:
        for one in self.plan()["clips"]:
            with self.subTest(clip=one["clip_id"]):
                self.assertIsInstance(one["duration_s"], int)
                extension = one.get("extension")
                if extension is not None:
                    self.assertIsInstance(extension["duration_s"], int)

    def test_the_example_extension_declares_its_own_ceiling(self) -> None:
        """A ceiling of 10 on an invocation whose window is `2..15` tells the
        provider the plan is already over the limit.

        The key is `max_duration_s` and the value is a whole second — `max_clip_s`
        printed as `10.00` was the float-seconds grammar the integer-only duration
        contract replaced.
        """
        primary, extensions = self.rendered()
        self.assertIn(f"max_duration_s={PRIMARY_MAX_SECONDS}", primary)
        for text in extensions:
            with self.subTest(prompt=text[:40]):
                self.assertIn(f"max_duration_s={EXTENSION_MAX_SECONDS}", text)

    def rendered(self) -> tuple[str, list[str]]:
        primary = ""
        extensions: list[str] = []
        for patch in self.example()["patches"]:
            if patch["field"] == "video_prompt":
                primary = patch["value"]
            elif patch["field"] == "video_extension_prompts":
                extensions = list(patch["value"])
        return primary, extensions

    def test_the_example_prompts_are_headed_by_the_clip(self) -> None:
        """The header is the whole difference a reader of the output sees."""
        primary, extensions = self.rendered()
        for text in [primary, *extensions]:
            with self.subTest(prompt=text[:40]):
                self.assertTrue(text.startswith("clip="), text[:80])
                self.assertIn("frames=", text.splitlines()[0])
                self.assertIn("owns=", text.splitlines()[0])

    def test_the_example_scope_contract_is_not_per_picture(self) -> None:
        """The one line the provider actually obeys. `generate only this
        frame/shot` is the deleted model surviving where it does the most
        damage — and it contradicts a header naming two frames directly above."""
        primary, extensions = self.rendered()
        for text in [primary, *extensions]:
            with self.subTest(prompt=text[:40]):
                self.assertNotIn("generate only this frame/shot", text)

    def test_the_example_split_line_rejoins_to_one_authored_line(self) -> None:
        """A line continued into its own extension is not two lines. If the
        halves do not rejoin, the example is teaching paraphrase.

        `text=` is the authored words alone. The speaker rides beside it as its
        own `speaker=` token rather than a `"Name: "` prefix, because a speaker
        label is a record of who is talking and not something anybody says out
        loud — the estimator used to count it as speech.
        """
        primary, extensions = self.rendered()
        spoken = [
            line.split("text=", 1)[1]
            for text in [primary, *extensions]
            for line in text.splitlines()
            if line.strip().startswith("dialogue_t=") and "text=" in line
        ]
        self.assertEqual(len(spoken), 2, spoken)
        self.assertEqual(
            " ".join(spoken),
            "Three crates short on the manifest, and the harbour master signed "
            "it anyway, which is the part I would like explained.",
        )

    def test_every_plan_key_the_example_uses_is_named_in_the_emit_table(self) -> None:
        """The narrow failure that surfaced all of this — kept here so the
        contract table and the worked example stay one document."""
        from pathlib import Path

        root = Path(__file__).resolve().parents[1]
        text = (root / "agent_prompts" / "roles" / "video_prompt_agent.md").read_text(
            encoding="utf-8"
        )
        plan = self.plan()
        keys = set(plan) | {k for one in plan["clips"] for k in one}
        for key in sorted(keys):
            with self.subTest(key=key):
                self.assertIn(f"`{key}`", text)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
