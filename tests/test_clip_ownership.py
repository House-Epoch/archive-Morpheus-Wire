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
# 8 · The scaffold, and the intakes a terminal layer cannot infer
# --------------------------------------------------------------------------- #

class TestScaffoldAndIntakes(unittest.TestCase):
    """The deterministic partition, and what wave 9 is now declared to read.

    The scaffold exists so an offline run produces something honest instead of
    nothing — a path that silently disappears is how a run reports success having
    generated no video at all. Every number it picks is a floor the agent
    supersedes, so what is tested is the *shape*: that consecutive frames on one
    camera setup become one clip rather than three generations.
    """

    def store(self):
        from pathlib import Path

        from storyatom.store.db import Store

        store = Store(Path(":memory:"), "harbour")
        self.addCleanup(store.close)
        store.write_node(cid="scene_0003", type="scene", wave="4",
                         authored_by="scene_agent", run="r",
                         fields={"number": 3, "events": ["chr_0031"]})
        for n in range(1, 4):
            store.write_node(
                cid=f"frame_scene_0003_{n:04d}", type="frame", wave="6",
                authored_by="frame_agent", run="r",
                fields={"delivery_order": n, "evt_id": "chr_0031", "shot": "medium",
                        "angle": "level", "view": "rad_180",
                        "subjects": ["cast_lyra"], "composition": "she is at the rail"},
            )
        return store

    def test_consecutive_frames_on_one_setup_become_one_clip(self) -> None:
        """The model change, end to end. The per-picture path gave three
        unrelated generations for three frames of one continuous shot."""
        from storyatom.package.video_prompt import build_container_clips

        clips = build_container_clips(self.store(), "scene_0003")
        self.assertEqual(len(clips), 1)
        self.assertEqual(len(clips[0].frame_ids), 3)

    def test_the_scaffold_partition_is_valid_by_its_own_checks(self) -> None:
        from storyatom.package.video_prompt import (
            build_container_clips,
            frames_for_container,
        )

        store = self.store()
        clips = build_container_clips(store, "scene_0003")
        delivered = [f.cid for f in frames_for_container(store, "scene_0003")]
        self.assertEqual(validate_plan(clips, delivered), [])

    def test_the_scaffold_picks_whole_seconds_inside_the_window(self) -> None:
        from storyatom.package.video_prompt import build_container_clips

        for one in build_container_clips(self.store(), "scene_0003"):
            with self.subTest(clip=one.clip_id):
                self.assertIsInstance(one.duration_s, int)
                self.assertGreaterEqual(one.duration_s, PRIMARY_MIN_SECONDS)
                self.assertLessEqual(one.duration_s, PRIMARY_MAX_SECONDS)

    def test_a_covered_frame_records_which_clip_generates_it(self) -> None:
        """A frame inside a multi-frame clip must not be indistinguishable from
        a frame nothing generates."""
        from storyatom.package.video_prompt import attach_container_clip_prompts

        store = self.store()
        for n in range(1, 4):
            store.write_node(cid=f"video_frame_scene_0003_{n:04d}", type="video",
                             wave="8", authored_by="package_agent", run="r", fields={})
        attach_container_clip_prompts(store, containers=["scene_0003"])

        opener = store.node("video_frame_scene_0003_0001").fields
        covered = store.node("video_frame_scene_0003_0002").fields
        self.assertIn("video_prompt", opener)
        self.assertNotIn("video_prompt", covered)
        self.assertEqual(covered["generated_by_clip"], "clip_scene_0003_0001")
        self.assertEqual(covered["clip_frame_index"], 2)

    def test_the_prompt_header_names_the_clip_and_what_it_owns(self) -> None:
        from storyatom.package.video_prompt import (
            build_container_clips,
            render_clip_prompts,
        )

        store = self.store()
        one = build_container_clips(store, "scene_0003")[0]
        primary, _ = render_clip_prompts(store, one)
        self.assertIn(f"clip={one.clip_id}", primary)
        self.assertIn("owns=3", primary)

    def test_wave_nine_declares_the_voice_and_arc_intakes(self) -> None:
        """A terminal layer with no voice input infers one from line text and
        scene mood, which is a different character in the same body."""
        from storyatom.waves.spec import AGENTS

        load = AGENTS["video_prompt_agent"].load_bearing
        for prefix in ("cast_", "age_", "arc_", "mov_", "frame_", "xtr_", "crd_"):
            with self.subTest(prefix=prefix):
                self.assertIn(prefix, load)

    def test_wave_nine_does_not_compose_pictures(self) -> None:
        """Adding xtr_/crd_ to load-bearing must not open an applies[] hop.

        The hop is reserved for the agent that authors the picture. This agent
        mints no picture namespace, so presence arrives as objects for ids the
        frames already manifested.
        """
        from storyatom.waves.spec import AGENTS

        spec = AGENTS["video_prompt_agent"]
        self.assertEqual(spec.namespaces, ())

    def test_the_voice_baseline_is_four_declared_fields_on_cast(self) -> None:
        """Structured, so nothing here parses prose for a voice."""
        import json
        from pathlib import Path

        root = Path(__file__).resolve().parents[1]
        example = json.loads(
            (root / "agent_prompts" / "examples" / "cast_agent.json").read_text(
                encoding="utf-8"
            )
        )
        person = next(n for n in example["nodes"] if n["cid"].startswith("cast_"))
        for field in ("pitch", "timbre", "tone", "delivery"):
            with self.subTest(field=field):
                self.assertIn(field, person)

    def test_the_stored_plan_validates_against_its_schema(self) -> None:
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
        plan = clip_plan_field([
            clip("clip_a", FRAMES[:2], duration=8, tail_visible_cast=("cast_lyra",),
                 extension=ClipExtension(required=True, duration_s=11,
                                         required_visible_cast=("cast_lyra",))),
            clip("clip_b", FRAMES[2:]),
        ])
        jsonschema.validate(plan, schema)

    def test_the_schema_pins_both_provider_windows(self) -> None:
        """A schema that allowed a one-second clip would let the old contract
        back in through the store."""
        import json
        from pathlib import Path

        root = Path(__file__).resolve().parents[1]
        schema = json.loads(
            (root / "schemas" / "clip_plan.schema.json").read_text(encoding="utf-8")
        )
        item = schema["properties"]["clips"]["items"]["properties"]
        primary = item["duration_s"]
        extension = item["extension"]["oneOf"][1]["properties"]["duration_s"]
        self.assertEqual((primary["minimum"], primary["maximum"]), (2, 10))
        self.assertEqual((extension["minimum"], extension["maximum"]), (2, 15))

    def test_the_scaffold_measures_the_material_unclamped(self) -> None:
        """The bug the ported test caught.

        `beat.clip_s` is already capped at the primary ceiling — right for a
        per-picture prompt, wrong for deciding whether an extension is owed.
        Clamped, the overflow is always zero and long dialogue is silently
        truncated to ten seconds instead of earning its continuation.
        """
        from storyatom.package.video_prompt import (
            _clip_seconds_for_dialogue,
            _unclamped_seconds_for_dialogue,
        )

        long_line = {"dialogue": [{"id": "dlg_0001",
                                   "line": " ".join(f"w{i}" for i in range(90)) + "."}]}
        clamped = _clip_seconds_for_dialogue(long_line, {}, default_seconds=2.0)
        raw = _unclamped_seconds_for_dialogue(long_line, {}, default_seconds=2.0)
        self.assertLessEqual(clamped, PRIMARY_MAX_SECONDS)
        self.assertGreater(raw, PRIMARY_MAX_SECONDS)

    def test_the_superseded_per_picture_model_is_gone(self) -> None:
        """Not deprecated — removed. A superseded planner that still imports is
        one somebody re-adopts, and it was the second answer to *what is one
        generation*."""
        import storyatom.package.video_prompt as module

        for name in ("FrameVideoPromptPlan", "build_container_video_prompt_plans",
                     "build_frame_video_prompt_plan", "attach_container_video_prompts"):
            with self.subTest(name=name):
                self.assertFalse(hasattr(module, name))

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
        # Voice may be modulated, never redefined.
        self.assertIn("modulate delivery", text)
        self.assertIn("the authored node is what happens", text)
        self.assertIn("Do not restage the room from raw `applies[]`", text)
        self.assertNotIn("for **every picture**", text)
        self.assertNotIn("at most **10.00 seconds**", text)
        self.assertNotIn("from 1 through 10", text)


class TestResolvedIntakes(unittest.TestCase):
    """Voice, Arc, and Presence are copied from the graph, never invented.

    These are the two regressions the last review asked for, plus the voice
    overlay the contract already named: Presence is inherited from the frame,
    not rebuilt from `applies[]`; Arc attaches by declared `cast_id` / `chr_`
    range, not by scanning prose.
    """

    def store(self, *, subjects=None, evt="chr_0031"):
        from pathlib import Path

        from storyatom.store.db import Store

        store = Store(Path(":memory:"), "harbour")
        self.addCleanup(store.close)
        store.write_node(cid="scene_0003", type="scene", wave="4",
                         authored_by="scene_agent", run="r",
                         fields={"number": 3, "events": [evt]})
        store.write_node(
            cid="cast_lyra", type="cast", wave="2",
            authored_by="cast_agent", run="r",
            fields={
                "name": "Lyra",
                "pitch": "mid, and it holds",
                "timbre": "clear",
                "tone": "even",
                "delivery": "finishes the thought",
                "ages": ["age_lyra_adult"],
            },
        )
        store.write_node(
            cid="age_lyra_adult", type="age", wave="2",
            authored_by="cast_agent", run="r",
            fields={
                "band": "adult",
                "pitch": "lower than it used to be",
                "delivery": "leaves a beat before the last word",
            },
        )
        store.write_node(
            cid="xtr_dockhand", type="xtr", wave="3.5",
            authored_by="presence_agent", run="r",
            fields={"applies": [evt], "name": "a dockhand at the rail"},
        )
        store.write_node(
            cid="crd_quay", type="crd", wave="3.5",
            authored_by="presence_agent", run="r",
            fields={"applies": [evt], "how_many": "a working quay"},
        )
        store.write_node(
            cid="xtr_unseen", type="xtr", wave="3.5",
            authored_by="presence_agent", run="r",
            fields={"applies": [evt], "name": "someone in the warehouse"},
        )
        store.write_node(
            cid="arc_lyra", type="arc", wave="3.5",
            authored_by="arc_agent", run="r",
            fields={
                "cast_id": "cast_lyra",
                "from": "still trying to look unshaken",
                "to": "defensive about looking inexperienced",
                "progression": [{
                    "chr_start": "chr_0020",
                    "chr_end": "chr_0040",
                    "text": "Space is affecting her more than she expected.",
                }],
            },
        )
        store.write_node(
            cid="arc_other", type="arc", wave="3.5",
            authored_by="arc_agent", run="r",
            fields={
                "cast_id": "cast_lyra",
                "progression": [{
                    "chr_start": "chr_0001",
                    "chr_end": "chr_0010",
                    "text": "An earlier phase that does not cover this clip.",
                }],
            },
        )
        if subjects is None:
            subjects = ["cast_lyra at age_lyra_adult", "xtr_dockhand", "crd_quay"]
        for n in range(1, 4):
            store.write_node(
                cid=f"frame_scene_0003_{n:04d}", type="frame", wave="6",
                authored_by="frame_agent", run="r",
                fields={"delivery_order": n, "evt_id": evt, "shot": "medium",
                        "angle": "level", "view": "rad_180",
                        "subjects": subjects, "composition": "she is at the rail"},
            )
        return store

    def test_voice_is_copied_from_cast_and_overlaid_by_age(self) -> None:
        """Stage variation replaces only the fields the age actually declared."""
        from storyatom.package.video_prompt import build_container_clips

        one = build_container_clips(self.store(), "scene_0003")[0]
        self.assertEqual(len(one.voices), 1)
        voice = one.voices[0]
        self.assertEqual(voice.cast_id, "cast_lyra")
        self.assertEqual(voice.age_id, "age_lyra_adult")
        self.assertEqual(voice.pitch, "lower than it used to be")
        self.assertEqual(voice.timbre, "clear")  # age left this empty
        self.assertEqual(voice.tone, "even")
        self.assertEqual(voice.delivery, "leaves a beat before the last word")
        self.assertEqual(VOICE_FIELDS, ("pitch", "timbre", "tone", "delivery"))

    def test_voice_without_an_age_stays_on_the_cast_baseline(self) -> None:
        from storyatom.package.video_prompt import build_container_clips

        one = build_container_clips(
            self.store(subjects=["cast_lyra"]), "scene_0003",
        )[0]
        voice = one.voices[0]
        self.assertEqual(voice.age_id, "")
        self.assertEqual(voice.pitch, "mid, and it holds")
        self.assertEqual(voice.delivery, "finishes the thought")

    def test_arc_attaches_by_cast_and_declared_chr_range(self) -> None:
        """chr_0031 sits inside 0020..0040. The earlier phase does not attach."""
        from storyatom.package.video_prompt import build_container_clips

        one = build_container_clips(self.store(), "scene_0003")[0]
        self.assertIn("arc_lyra", one.active_arc)
        self.assertNotIn("arc_other", one.active_arc)

    def test_arc_does_not_attach_from_prose(self) -> None:
        """from/to are character positions. Scanning them for ids is restaging."""
        from storyatom.package.video_prompt import build_container_clips

        store = self.store()
        store.write_node(
            cid="arc_prose", type="arc", wave="3.5",
            authored_by="arc_agent", run="r",
            fields={
                "cast_id": "cast_nobody",
                "from": "mentions chr_0031 and cast_lyra in passing and must not count",
                "to": "still mentioning chr_0031",
            },
        )
        one = build_container_clips(store, "scene_0003")[0]
        self.assertNotIn("arc_prose", one.active_arc)

    def test_presence_is_inherited_from_the_frame(self) -> None:
        from storyatom.package.video_prompt import build_container_clips

        one = build_container_clips(self.store(), "scene_0003")[0]
        self.assertIn("xtr_dockhand", one.manifested_presence)
        self.assertIn("crd_quay", one.manifested_presence)

    def test_presence_is_not_rebuilt_from_applies(self) -> None:
        """xtr_unseen applies to the same chr_ but the frame did not put it
        in shot. Restaging from applies[] would walk it back into the clip."""
        from storyatom.package.video_prompt import build_container_clips

        one = build_container_clips(self.store(), "scene_0003")[0]
        self.assertNotIn("xtr_unseen", one.manifested_presence)

    def test_the_prompt_carries_the_resolved_intakes(self) -> None:
        from storyatom.package.video_prompt import (
            build_container_clips,
            render_clip_prompts,
        )

        store = self.store()
        one = build_container_clips(store, "scene_0003")[0]
        primary, _ = render_clip_prompts(store, one)
        self.assertIn("voice=cast_lyra", primary)
        self.assertIn("pitch=lower than it used to be", primary)
        self.assertIn("age=age_lyra_adult", primary)
        self.assertIn("active_arc=arc_lyra", primary)
        self.assertIn("manifested_presence=", primary)
        self.assertIn("xtr_dockhand", primary)
        self.assertIn("crd_quay", primary)
        self.assertNotIn("xtr_unseen", primary)

    def test_malformed_intake_ids_are_reported(self) -> None:
        one = clip(
            "clip_a", FRAMES,
            voices=(VoiceBaseline(cast_id="lyra", pitch="mid"),),
            active_arc=("not_an_arc",),
            manifested_presence=("cast_lyra",),
        )
        found = kinds(validate_plan([one], FRAMES))
        self.assertIn("voice_cast_unknown", found)
        self.assertIn("arc_ref_unknown", found)
        self.assertIn("presence_ref_unknown", found)

    def test_the_stored_plan_carries_the_intakes(self) -> None:
        one = clip(
            "clip_a", FRAMES[:2],
            voices=(VoiceBaseline(cast_id="cast_lyra", pitch="mid",
                                  timbre="clear", tone="even",
                                  delivery="steady", age_id="age_lyra_adult"),),
            active_arc=("arc_lyra",),
            manifested_presence=("xtr_dockhand", "crd_quay"),
        )
        stored = clip_plan_field([one])["clips"][0]
        self.assertEqual(stored["voices"][0]["cast_id"], "cast_lyra")
        self.assertEqual(stored["voices"][0]["age_id"], "age_lyra_adult")
        self.assertEqual(stored["active_arc"], ["arc_lyra"])
        self.assertEqual(stored["manifested_presence"], ["xtr_dockhand", "crd_quay"])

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
# 10 · The clip prompt describes the whole clip
# --------------------------------------------------------------------------- #

class TestClipPromptCoversWhatItOwns(unittest.TestCase):
    """A clip owning three anchors must not be rendered as one of them.

    This is the failure that survived the move to clip ownership: the partition
    was right, the duration was computed from all three pictures' material, and
    the prompt still grounded only the opener. The provider was handed a
    nine-second window and three seconds of description — the second and third
    anchors' composition, movement and lines paid for in clock and never said.
    """

    #: Short on purpose. Three anchors that together fit one primary window is
    #: the case under test; a fixture whose dialogue overflows would split into
    #: two clips and never exercise a multi-frame prompt at all.
    LINES = ("Look up.", "I stayed.", "Say it.")

    def store(self):
        from pathlib import Path

        from storyatom.store.db import Store

        store = Store(Path(":memory:"), "harbour")
        self.addCleanup(store.close)
        store.write_node(cid="scene_0003", type="scene", wave="4",
                         authored_by="scene_agent", run="r",
                         fields={"number": 3, "events": ["chr_0031"]})
        store.write_node(cid="cast_lyra", type="cast", wave="2",
                         authored_by="cast_agent", run="r",
                         fields={"name": "Lyra", "pitch": "mid", "timbre": "clear",
                                 "tone": "even", "delivery": "unhurried"})
        for n in range(1, 4):
            store.write_node(cid=f"chr_003{n}", type="chr", wave="5",
                             authored_by="chrono_agent", run="r",
                             fields={"event": f"she turns at the rail, moment {n}",
                                     "dialogue": [f"dlg_010{n}"]})
            store.write_node(cid=f"dlg_010{n}", type="dlg", wave="3",
                             authored_by="dialogue_agent", run="r",
                             fields={"speaker": "cast_lyra", "text": self.LINES[n - 1]})
            store.write_node(cid=f"mov_010{n}", type="mov", wave="5",
                             authored_by="movement_agent", run="r",
                             fields={"of": f"chr_003{n}", "actors": ["cast_lyra"],
                                     "description": f"movement detail {n}"})
            store.write_node(
                cid=f"frame_scene_0003_{n:04d}", type="frame", wave="6",
                authored_by="frame_agent", run="r",
                fields={"delivery_order": n, "evt_id": f"chr_003{n}", "shot": "medium",
                        "angle": "level", "view": "rad_180", "subjects": ["cast_lyra"],
                        "composition": f"composition detail {n}"},
            )
            store.write_node(cid=f"video_frame_scene_0003_{n:04d}", type="video",
                             wave="8", authored_by="package_agent", run="r", fields={})
        return store

    def rendered(self):
        from storyatom.package.video_prompt import (
            build_container_clips,
            render_clip_prompts,
        )

        store = self.store()
        clips = build_container_clips(store, "scene_0003")
        self.assertEqual(len(clips), 1, "one continuous camera setup is one clip")
        self.assertEqual(len(clips[0].frame_ids), 3)
        primary, extensions = render_clip_prompts(store, clips[0])
        return clips[0], primary, extensions

    def test_every_owned_anchor_is_grounded(self) -> None:
        _, primary, _ = self.rendered()
        for n in (1, 2, 3):
            with self.subTest(anchor=n):
                self.assertIn(f"frame_scene_0003_{n:04d}", primary)
                self.assertIn(f"composition detail {n}", primary)
                self.assertIn(f"movement detail {n}", primary)

    def test_every_authored_line_reaches_the_prompt(self) -> None:
        """Clock was already being spent on these words."""
        _, primary, _ = self.rendered()
        for line in self.LINES:
            with self.subTest(line=line):
                self.assertIn(line, primary)

    def test_a_dialogue_row_names_its_line_and_speaker(self) -> None:
        _, primary, _ = self.rendered()
        rows = [r for r in primary.splitlines() if "dialogue_t=" in r]
        self.assertEqual(len(rows), 3)
        for row in rows:
            with self.subTest(row=row):
                self.assertIn("dlg=dlg_010", row)
                self.assertIn("speaker=cast_lyra", row)

    def test_the_prompt_says_which_anchor_it_is_on(self) -> None:
        """Frames are temporal anchors, not static blocks — and a prompt that
        does not say leaves the provider to infer it from ordering."""
        _, primary, _ = self.rendered()
        self.assertIn("frame_timeline", primary)
        rows = [r for r in primary.splitlines() if "frame_t=" in r]
        for kind in ("frame_hold", "frame_transition", "frame_reached"):
            with self.subTest(kind=kind):
                self.assertTrue(any(f"kind={kind}" in r for r in rows))

    def test_moving_between_owned_anchors_is_never_a_cut(self) -> None:
        """A cut is precisely what would have made them two clips."""
        _, primary, _ = self.rendered()
        rows = [r for r in primary.splitlines() if "frame_t=" in r]
        self.assertFalse([r for r in rows if "kind=cut" in r])

    def test_the_scope_contract_no_longer_says_this_frame_only(self) -> None:
        """The renderer kept instructing the provider to generate one picture
        while the header named three."""
        _, primary, _ = self.rendered()
        self.assertNotIn("generate only this frame/shot", primary)
        self.assertIn("ONE continuous generation", primary)

    def test_the_stored_plan_carries_the_timeline(self) -> None:
        """Recovering it by parsing the rendered prompt is the round-trip that
        quietly stops working."""
        one, _, _ = self.rendered()
        stored = clip_plan_field([one])["clips"][0]
        self.assertTrue(stored["timeline"])
        spoken = [e for e in stored["timeline"] if e["kind"] == "dialogue"]
        self.assertEqual(len(spoken), 3)
        for entry in spoken:
            with self.subTest(entry=entry["dialogue_id"]):
                self.assertTrue(entry["dialogue_id"].startswith("dlg_"))
                self.assertEqual(entry["speaker"], "cast_lyra")
                self.assertLessEqual(entry["end"], one.duration_s)

    def test_the_production_path_measures_dialogue_completeness(self) -> None:
        """A check that was only ever opt-in is a check no real run performed."""
        from storyatom.package.video_prompt import attach_container_clip_prompts

        store = self.store()
        result = attach_container_clip_prompts(store, containers=["scene_0003"])
        self.assertEqual(result["findings"], [])


class TestExtensionContinuesOnePerformance(unittest.TestCase):
    """An extension continues the movement; it does not play it again.

    The failure this pins is a prompt arguing with itself. The continuity
    contract told the provider not to restart anticipation/execution/aftermath
    and the action timeline immediately below it restarted them, because the
    phases were being recomputed against each window instead of laid on the clip
    family's clock and projected into it. Given both, the provider is free to
    believe either half.
    """

    LINE = ("Every word of it was true when I said it and it is true now, "
            "whatever you think you saw on that quay that night.")

    def clip_and_prompts(self):
        from pathlib import Path

        from storyatom.store.db import Store
        from storyatom.package.video_prompt import (
            build_container_clips,
            render_clip_prompts,
        )

        store = Store(Path(":memory:"), "harbour")
        self.addCleanup(store.close)
        store.write_node(cid="scene_0005", type="scene", wave="4",
                         authored_by="scene_agent", run="r",
                         fields={"number": 5, "events": ["chr_0051"]})
        store.write_node(cid="cast_lyra", type="cast", wave="2",
                         authored_by="cast_agent", run="r",
                         fields={"name": "Lyra", "pitch": "low", "timbre": "smoke",
                                 "tone": "dry", "delivery": "clipped"})
        store.write_node(cid="chr_0051", type="chr", wave="5",
                         authored_by="chrono_agent", run="r",
                         fields={"event": "she holds the rail", "dialogue": ["dlg_0201"]})
        store.write_node(cid="dlg_0201", type="dlg", wave="3",
                         authored_by="dialogue_agent", run="r",
                         fields={"speaker": "cast_lyra", "text": self.LINE})
        store.write_node(cid="mov_0201", type="mov", wave="5",
                         authored_by="movement_agent", run="r",
                         fields={"of": "chr_0051", "actors": ["cast_lyra"],
                                 "phases": {"anticipation": "she draws breath",
                                            "execution": "she says it",
                                            "aftermath": "she does not look away"}})
        store.write_node(cid="frame_scene_0005_0001", type="frame", wave="6",
                         authored_by="frame_agent", run="r",
                         fields={"delivery_order": 1, "evt_id": "chr_0051",
                                 "shot": "medium", "angle": "level",
                                 "view": "rad_180", "subjects": ["cast_lyra"]})
        one = build_container_clips(store, "scene_0005")[0]
        self.assertIsNotNone(one.extension, "a line this long earns a continuation")
        primary, extensions = render_clip_prompts(store, one)
        self.assertEqual(len(extensions), 1)
        return one, primary, extensions[0]

    def phases(self, prompt: str) -> list[str]:
        return [
            row.split("phase=", 1)[1].split(" ", 1)[0]
            for row in prompt.splitlines()
            if "action_t=" in row and "phase=" in row
        ]

    def test_the_primary_opens_the_performance(self) -> None:
        _, primary, _ = self.clip_and_prompts()
        self.assertEqual(self.phases(primary)[0], "anticipation")

    def test_the_extension_does_not_restart_the_performance(self) -> None:
        _, _, extension = self.clip_and_prompts()
        self.assertNotIn("anticipation", self.phases(extension))

    def test_the_extension_carries_what_is_left_of_it(self) -> None:
        """Projected rather than recomputed: the primary ends mid-performance and
        the extension is handed the rest of the same one.

        The two invocations' phases are one ordered run through
        anticipation → execution → aftermath, split at the tail — so the
        extension's phases are the suffix that the primary's did not finish, and
        the phase the boundary falls inside appears on both sides of it.
        """
        _, primary, extension = self.clip_and_prompts()
        order = ["anticipation", "execution", "aftermath"]
        before, after = self.phases(primary), self.phases(extension)
        self.assertTrue(after, "the extension has a performance to carry")
        self.assertEqual(after, order[order.index(after[0]):])
        self.assertEqual(before[-1], after[0], "split inside one phase, not between")

    def test_the_extension_declares_its_own_wider_ceiling(self) -> None:
        """The extension's window is 2..15; printing the primary's 10 told the
        provider its own plan was over the limit."""
        one, primary, extension = self.clip_and_prompts()
        self.assertIn(f"max_duration_s={PRIMARY_MAX_SECONDS}", primary)
        self.assertIn(f"max_duration_s={EXTENSION_MAX_SECONDS}", extension)
        self.assertIn(f"extension_duration_s={one.extension.duration_s}", extension)

    def test_the_extension_names_the_cast_the_tail_established(self) -> None:
        one, primary, extension = self.clip_and_prompts()
        self.assertIn("tail_visibility_contract", primary)
        self.assertIn("tail_visibility_contract", extension)
        for cid in one.extension.required_visible_cast:
            with self.subTest(cast=cid):
                self.assertIn(cid, primary)
                self.assertIn(cid, extension)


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


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
