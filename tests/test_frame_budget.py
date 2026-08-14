"""The frame budget, from the flag to the payload to the landing.

`tests/test_budget.py` proves the arithmetic. This proves the wiring around it,
and it is written around the five properties that are silent when they break:

1. **The band renders once and only once in a payload.** Two numbers for one
   quantity is the defect most likely to come out of this work, and a reader who
   sees both picks one — which one is not a thing this system gets to decide.
2. **A run with no budget is byte-identical to before.** Pinned against hashes
   taken from the commit before the budget existed, per freedom, per scope, at
   two source lengths. A payload that moved by one character un-caches every call
   behind it and nothing in any artifact would say so.
3. **The landing report computes both realised rates correctly**, and says so
   rather than printing a zero where there was nothing to divide by.
4. **The cap reaches wave 5 and the expectation reaches everybody else**, worded
   so the difference between a cap and an expectation is unmistakable.
5. **No code path can fail a run or truncate output because of a budget.** That
   one is the constraint most worth a test and it is the last class here.

The cap moved. It was on `chr_` at wave 3 and it is now the per-scene beat
allowance at wave 5, because a global cap on an index is a number its agent can
only guess against and a per-scene one is spent inside the call that can see the
scene. `tests/test_beat_allowance.py` proves the allowance itself; what is here
is the section of the payload that says where the cap lives and what every other
tier is expected — never told — to land near.
"""

from __future__ import annotations

import hashlib
import unittest
from dataclasses import dataclass
from pathlib import Path

from storyatom.budget import derive
from storyatom.diagnose import landing
from storyatom.intake.grid import Grid
from storyatom.intake.normalize import reflow
from storyatom.policy import (
    FREEDOM_KEYS,
    SCOPE_KEYS,
    resolve_frame_budget,
    resolve_policy,
)
from storyatom.store.db import Store

SOURCE = (
    "Ren stood on the dock and watched the lantern gutter out.\n"
    "Sett came up behind her with the ledger under his arm.\n"
    '"Get off my dock," she said.\n'
)


@dataclass(frozen=True)
class Spec:
    """The two attributes `assembly.build` reads off an AgentSpec."""

    name: str
    wave: str


# --------------------------------------------------------------------------- #
# 1 · reading the number
# --------------------------------------------------------------------------- #

class TheKnob(unittest.TestCase):
    def test_absent_is_no_budget(self) -> None:
        for value in (None, "", "   ", 0, "0"):
            with self.subTest(value=value):
                self.assertEqual(resolve_frame_budget(value), 0)

    def test_a_number_is_read_as_one(self) -> None:
        for value in (400, "400", " 400 "):
            with self.subTest(value=value):
                self.assertEqual(resolve_frame_budget(value), 400)

    def test_nonsense_is_refused_and_never_dropped(self) -> None:
        """A budget quietly ignored is a run nobody can account for afterwards."""
        for value in ("4o0", "four hundred", "4.5", True):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    resolve_frame_budget(value)

    def test_negative_is_refused_rather_than_clamped(self) -> None:
        with self.assertRaises(ValueError):
            resolve_frame_budget(-1)

    def test_a_policy_with_no_budget_has_none(self) -> None:
        policy = resolve_policy("balanced", "feature-length")
        self.assertEqual(policy.frame_budget, 0)
        self.assertIsNone(policy.budget)
        self.assertEqual(policy.superseded_bands(), ())

    def test_a_policy_carries_the_tiers_it_derived(self) -> None:
        policy = resolve_policy("balanced", "feature-length", frame_budget=400)
        self.assertIsNotNone(policy.budget)
        assert policy.budget is not None
        self.assertEqual(policy.budget.beats_total, 300)
        self.assertEqual(policy.budget.story_events, 300)

    def test_the_tiers_are_derived_and_never_stored(self) -> None:
        """One value on the policy, so a tier cannot disagree with its budget."""
        fields = set(resolve_policy("balanced", "comic").__dataclass_fields__)
        self.assertIn("frame_budget", fields)
        self.assertNotIn("beats_total", fields)
        self.assertNotIn("story_events", fields)


# --------------------------------------------------------------------------- #
# 2 · a run with no budget is byte-identical to before
# --------------------------------------------------------------------------- #

#: sha256 of `RunPolicy.directive_block` for every freedom x scope at two source
#: lengths, taken from the commit **before** the frame budget existed. This is
#: the whole of "nothing changed for a run that sets no budget", and it is a
#: hash rather than a stored copy of the text because what matters is that not
#: one character moved: segment 2.5 is inside the cached prefix, and a payload
#: that shifted by a space would silently multiply the cost of every call behind
#: it with nothing in any artifact to say so.
#:
#: To regenerate after a DELIBERATE change to the block, render it and re-hash.
#: Do not regenerate to make a failure go away — a failure here means a run that
#: submitted no budget is no longer the run it was.
#:
#: RE-BASELINED ONCE, deliberately. Three chrono runs submitted with no budget
#: read `Scenes for the whole piece: 24-70` out of the density band, took it as
#: their own cap, divided the source by it and reported it back as a budget they
#: had been given — returning 18, 22 and 27 bullets against that floor. The
#: `## The band governs authored containers only` section now cancels *count
#: before you close* and *merge or cut until it fits* by name rather than only
#: saying the band is not a band on a reading. Every hash below moved for that
#: one edit and for nothing else, and the prefix cache re-warms once.
#:
#: RE-BASELINED A SECOND TIME, and only twelve of the thirty entries moved.
#: `full-feature` and `comic` were the two scopes whose `event_grain_directive`
#: stated PANEL GRANULARITY as policy — *"if two things could be shown in
#: different shots, they are two events"* and *"one event is a moment a single
#: panel could hold"*. Those directives are appended BELOW the role prompt in
#: the payload, so on those two scopes the agent read the new motion unit and
#: then read a directive redefining a bullet as a picture. Both now set the
#: RESOLUTION the motion is read at and leave the unit alone. The other three
#: scopes were checked for the same fault and are clean: their hashes are
#: byte-identical to the previous baseline, which is the evidence that nothing
#: else in the block moved.
#:
#: RE-BASELINED A THIRD TIME, and only the six `trailer` entries moved. The
#: claim recorded above — that the other three scopes "were checked for the same
#: fault and are clean" — was wrong about the trailer, and reading the assembled
#: payload rather than the role prompt is what showed it. Its directive read
#: *"One event is an image worth showing out of context… index what could be a
#: shot; a moment that could not be a shot simply does not form an event here"*,
#: which is the same panel-granularity fault in the same position, plus a worse
#: one: *does not form an event here* licensed GAPS at the index, against a role
#: prompt whose entire instruction about size is that every row of the source
#: falls inside some event's extent. Seven probe runs left between 108 and 1,061
#: rows unindexed and every one of them reported none. The unit is now the same
#: movement every other scope indexes, read at this scope's finest resolution
#: because the cut goes straight from the index to the images with no wave 5 to
#: open a movement out; charge survives as a test on what the LINE names and
#: never on a bullet's right to exist. The twenty-four non-trailer hashes are
#: unmoved, which is the evidence the edit reached one scope and no other.
#:
#: RE-BASELINED A FOURTH TIME (2026-08-09). Density addressee headers (P2) and dialogue_directive cites dlg_ + dlgx_ (P1) changed every scope's directive_block. All thirty hashes re-pinned; no-budget runs are deliberately the new block.
BEFORE_THE_BUDGET: dict[str, str] = {
    "strict|full-feature|0": "2aa0ee4d29c48c38991a1c07dfd749621cdf3b7bc28abf08746854e8d11ca310",
    "strict|full-feature|1503": "17c5eb0dc32d10f9c287641e4ac3ba15146d6d7202036373c1223751149e9870",
    "strict|feature-length|0": "4e083c0320dceeca0f66aa7d4ebca451d8cd458ff17b19f3bdf8cf4c150e17ac",
    "strict|feature-length|1503": "4cd46f3ffdab071c57ecf7171d5a16401f3e409bbb4fe42cbd43ee9ed8299f20",
    "strict|short-film|0": "7749622101d16d05e51f0858e90f9a37df5cdd59317df67e697c45fceb9ec356",
    "strict|short-film|1503": "71408bfaed651d324a9566d671f996bfe163a495626377b0562416e445b12a98",
    "strict|comic|0": "f4e73549e7c92224da6f98253504bf27e48011bbf4a5180dd831bb7bccd9ac1a",
    "strict|comic|1503": "f4e73549e7c92224da6f98253504bf27e48011bbf4a5180dd831bb7bccd9ac1a",
    "strict|trailer|0": "cf0a0df23ca27bfe12089eb603e5daa593aa7d70324aa3aa790849799357556c",
    "strict|trailer|1503": "cf0a0df23ca27bfe12089eb603e5daa593aa7d70324aa3aa790849799357556c",
    "balanced|full-feature|0": "e903b9d3b01d7e1382765a2d9c2c43e27d9c7ea343a3cf974e30c6bb869e26be",
    "balanced|full-feature|1503": "51876f57778461da47814d6c5ddaa72a7046769e7ed2c46499f0a78e51e56b33",
    "balanced|feature-length|0": "11f4aced0a9b5c8c4c7b3cdf7a22046747bc46e51995c756f52f8b321c80c48e",
    "balanced|feature-length|1503": "7df4ece9feb043ad289e71ec18fd6566adf949a060ff3f7f0ef2d02127268ffb",
    "balanced|short-film|0": "9178e55a622cb7db0f2864f02d1e1011558d84e3d066eec0c444084beb74c927",
    "balanced|short-film|1503": "16e3c26c3fe89aa7dc25aeba9064d787c08f63ec7f5d87eda2a02477fdf4f9e4",
    "balanced|comic|0": "d8483dd9ebb1699829ae8e6ad4f3f9a86476db7fa315fd6a6fb48e269c04f38e",
    "balanced|comic|1503": "d8483dd9ebb1699829ae8e6ad4f3f9a86476db7fa315fd6a6fb48e269c04f38e",
    "balanced|trailer|0": "4d09bac356189404c7c7984644149610f87a3ef3c9a4dca07e171ecf1666dea0",
    "balanced|trailer|1503": "4d09bac356189404c7c7984644149610f87a3ef3c9a4dca07e171ecf1666dea0",
    "creative|full-feature|0": "83e0a41b80e12865bb98d0b7d5d39e1a8935bb12b6fb4e30a3f25c76f34ddf9a",
    "creative|full-feature|1503": "b88e4a6844190dd1bd2b5953b27f9361f8e34e5d1048eef9800e4bd6d4d9e954",
    "creative|feature-length|0": "d47920855d237a3386bc301e1e7f914f956d95d65761aed2e9ad76e719a22a57",
    "creative|feature-length|1503": "f3a3d27fb9b8a1b43c668eac8633e05612786743538f065ac4fc5a6788eaa750",
    "creative|short-film|0": "e9b439a55ebee5ef5826bed869660d9c40aa0fc619300566d054c07aef6833cd",
    "creative|short-film|1503": "5eea1c01f042df58f2a4d2b875e7a3ac445faa4b6eaef06a814ba34caf8bf540",
    "creative|comic|0": "a8074ec2507f2de6267e0e3160d2e463ba536333a4988615fa04f960de616cb7",
    "creative|comic|1503": "a8074ec2507f2de6267e0e3160d2e463ba536333a4988615fa04f960de616cb7",
    "creative|trailer|0": "7070e0a86816fdbd5c0923f862cb33da35414ee02ef37be48f3e4f72abb84424",
    "creative|trailer|1503": "7070e0a86816fdbd5c0923f862cb33da35414ee02ef37be48f3e4f72abb84424",
}


class NoBudgetChangesNothing(unittest.TestCase):
    def test_every_block_hashes_to_what_it_did_before(self) -> None:
        for freedom in FREEDOM_KEYS:
            for scope in SCOPE_KEYS:
                for rows in (0, 1503):
                    key = f"{freedom}|{scope}|{rows}"
                    with self.subTest(key=key):
                        text = resolve_policy(freedom, scope).directive_block(
                            source_rows=rows
                        )
                        self.assertEqual(
                            hashlib.sha256(text.encode("utf-8")).hexdigest(),
                            BEFORE_THE_BUDGET[key],
                            f"the no-budget payload moved for {key}",
                        )

    def test_zero_and_absent_are_the_same_run(self) -> None:
        """`--frame-budget 0` is a person saying "no budget", not a tiny one."""
        for scope in SCOPE_KEYS:
            with self.subTest(scope=scope):
                self.assertEqual(
                    resolve_policy("balanced", scope, frame_budget=0).directive_block(
                        source_rows=1503
                    ),
                    resolve_policy("balanced", scope).directive_block(source_rows=1503),
                )

    def test_no_budget_says_nothing_about_a_budget(self) -> None:
        for scope in SCOPE_KEYS:
            with self.subTest(scope=scope):
                text = resolve_policy("balanced", scope).directive_block(
                    source_rows=1503
                )
                self.assertNotIn("FRAME BUDGET", text)
                self.assertNotIn("superseded", text)

    def test_every_band_still_prints_its_numbers(self) -> None:
        for scope in SCOPE_KEYS:
            policy = resolve_policy("balanced", scope)
            text = policy.directive_block(source_rows=1503)
            for name, band in policy.bands(source_rows=1503).items():
                with self.subTest(scope=scope, band=name):
                    self.assertIn(f"**{band.floor}–{band.ceiling}**", text)


# --------------------------------------------------------------------------- #
# 3 · the band renders once and only once
# --------------------------------------------------------------------------- #

class TheBandRendersOnce(unittest.TestCase):
    """One quantity, one statement of it, wherever the payload is read from."""

    def test_the_budget_section_appears_exactly_once(self) -> None:
        for scope in SCOPE_KEYS:
            with self.subTest(scope=scope):
                text = resolve_policy(
                    "balanced", scope, frame_budget=400
                ).directive_block(source_rows=1503)
                self.assertEqual(text.count("## THE FRAME BUDGET"), 1)

    def test_the_beats_total_appears_exactly_once(self) -> None:
        """The one figure the cap is derived from, stated in one place."""
        for scope in ("full-feature", "feature-length", "short-film"):
            with self.subTest(scope=scope):
                text = resolve_policy(
                    "balanced", scope, frame_budget=400
                ).directive_block(source_rows=1503)
                self.assertEqual(text.count("**300 beats**"), 1)

    def test_a_superseded_band_keeps_no_number_of_its_own(self) -> None:
        """A superseded band's range is deleted, not repeated with a caveat.

        Two of them go under a budget on a film scope. The frame band, because a
        budget and a per-moment picture count answer the same question. And the
        beat band, because "Beats in one scene: 5–14" is exactly the quantity the
        allowance states, and the agent it is addressed to is the one agent this
        budget caps.
        """
        policy = resolve_policy("balanced", "feature-length", frame_budget=400)
        self.assertEqual(policy.superseded_bands(), ("beat", "frame"))
        text = policy.directive_block(source_rows=1503)
        self.assertIn("Frames on one event: **superseded", text)
        self.assertNotIn("Frames on one event: **1–3**", text)
        self.assertNotIn("at most 3", text)
        self.assertIn("Beats in one scene: **superseded", text)
        self.assertNotIn("Beats in one scene: **5–14**", text)
        self.assertEqual(text.count("superseded by the frame budget below"), 2)

    def test_the_trailers_shot_total_is_superseded_and_replaced(self) -> None:
        """A number taken away has to be a number put back somewhere else."""
        policy = resolve_policy("balanced", "trailer", frame_budget=150)
        self.assertEqual(policy.superseded_bands(), ("cut",))
        text = policy.directive_block(source_rows=1503)
        self.assertNotIn("**20–40**", text)
        self.assertIn("whole shot count: 150", text)

    def test_an_identity_band_is_kept_because_it_claims_nothing(self) -> None:
        """A `panel_` IS the drawn image. The budget does not get to say otherwise."""
        policy = resolve_policy("balanced", "comic", frame_budget=150)
        self.assertNotIn("frame", policy.superseded_bands())
        text = policy.directive_block(source_rows=1503)
        self.assertIn("Frames on one panel: **1–1**", text)

    def test_a_total_is_put_back_only_where_one_was_taken_away(self) -> None:
        """The comic states no whole-issue total, because nothing removed one.

        A `panel_` and a `frame_` are the same object, so the identity line used
        to fire here too and printed *the piece's whole panel count: 400* two
        bullets below *roughly 400–532* of them — one quantity, two answers, on
        the medium where they are least distinguishable. The range is the honest
        figure: the band's ceiling deliberately runs about a third past what the
        budget draws, and a flat total beside it reads as a correction of it.
        Nothing is lost by silence, because the section's own heading names the
        budget. The trailer keeps its restatement, and must, because supersession
        deleted `Shots in the whole cut` from the list above it.
        """
        comic = resolve_policy("balanced", "comic", frame_budget=400)
        text = comic.directive_block(source_rows=1503)
        self.assertNotIn("whole panel count", text)
        # The budget itself is still named, once, in the heading.
        self.assertIn("## THE FRAME BUDGET — 400 frames", text)
        # And the trailer, where a band really was deleted, still puts one back.
        trailer = resolve_policy("balanced", "trailer", frame_budget=400)
        self.assertEqual(trailer.superseded_bands(), ("cut",))
        self.assertIn("whole shot count: 400", trailer.directive_block(source_rows=1503))

    def test_no_band_label_is_printed_twice(self) -> None:
        """The whole property, mechanically: one line per banded container."""
        from storyatom.policy import _band_label

        for scope in SCOPE_KEYS:
            for budget in (0, 400):
                policy = resolve_policy("balanced", scope, frame_budget=budget)
                text = policy.directive_block(source_rows=1503)
                for name in policy.scope.bands:
                    label = _band_label(name, policy.scope)
                    with self.subTest(scope=scope, budget=budget, band=name):
                        self.assertEqual(text.count(f"- {label}: "), 1)

    def test_it_renders_in_exactly_one_segment_of_a_real_payload(self) -> None:
        """Not just once in the block — once in the assembled call."""
        from storyatom.context import assembly

        grid = Grid(rows=reflow(SOURCE, "harbour.txt"), files=["harbour.txt"])
        store = Store(Path(":memory:"), "harbour")
        self.addCleanup(store.close)
        policy = resolve_policy(
            "balanced", "feature-length", project="harbour", run="r1", frame_budget=400
        )
        payload = assembly.build(
            store=store,
            grid=grid,
            agent=Spec(name="chrono_agent", wave="3"),
            policy=policy,
            role_prompt="# chrono_agent\n\nIndex the source.\n",
            output_mandate="# OUTPUT\n",
            role_anchor="",
            ask="Index it.",
        )
        carrying = [s for s in payload.segments if "## THE FRAME BUDGET" in s.text]
        self.assertEqual([s.index for s in carrying], [assembly.SEG_POLICY])
        self.assertEqual(payload.user.count("## THE FRAME BUDGET"), 1)
        self.assertEqual(payload.user.count("**300 beats**"), 1)
        # And the cap itself is not here at all: it is per-scene data, its
        # divisor does not exist until wave 4 closes, and a chrono call that
        # could read it would be a chrono call with a number to adopt.
        self.assertNotIn("YOUR BEAT ALLOWANCE", payload.user)


# --------------------------------------------------------------------------- #
# 4 · the cap reaches chrono; the expectation reaches beat and frame
# --------------------------------------------------------------------------- #

class WhoIsToldWhat(unittest.TestCase):
    def test_the_cap_is_wave_fives_and_is_named_as_one(self) -> None:
        text = resolve_policy(
            "balanced", "feature-length", frame_budget=400
        ).directive_block(source_rows=1503)
        self.assertIn("The cap is on `beat_`, at wave 5", text)
        self.assertIn("`beat_agent`'s — one allowance per scene", text)
        self.assertIn("That is the only cap this budget sets", text)

    def test_the_index_is_told_to_aim_at_the_frame_budget(self) -> None:
        """Wave 3 matches the piece size; it does not ignore the number."""
        text = resolve_policy(
            "balanced", "feature-length", frame_budget=400
        ).directive_block(source_rows=1503)
        self.assertIn("The index at wave 3 aims at this piece.", text)
        self.assertIn("400-frame", text)
        self.assertIn("Going over is allowed when a spoken turn needs its own bullet.", text)
        self.assertIn("still falls inside some event's extent", text)
        self.assertIn("truncated index looks exactly like a finished one", text)

    def test_the_reason_the_cap_sits_where_it_does_is_stated(self) -> None:
        """A cap an agent cannot spend honestly is the failure this replaces."""
        text = resolve_policy(
            "balanced", "feature-length", frame_budget=400
        ).directive_block(source_rows=1503)
        self.assertIn("spent over one scene", text)
        self.assertIn("a number its agent can only guess against", text)

    def test_the_whole_chain_is_printed_so_it_can_be_checked(self) -> None:
        """Beats total, the division that is the cap, and the frames back out.

        The three links, in one place, in the order they derive. A figure that
        arrives alone reads as a rule somebody imposed; a figure that arrives with
        its arithmetic reads as a consequence the agent can check.
        """
        band = derive(400)
        text = resolve_policy(
            "balanced", "feature-length", frame_budget=400
        ).directive_block(source_rows=1503)
        self.assertIn("The chain, end to end", text)
        self.assertIn(f"400 frames x {band.beat_share:g} = {band.beats_total} beats", text)
        self.assertIn("divided by the scenes wave 4 actually cuts", text)
        self.assertIn(f"**{band.frames_expected} frames** back out", text)

    def test_the_middle_link_is_named_and_never_given_a_figure_here(self) -> None:
        """Its divisor does not exist while the cached prefix is composed."""
        text = resolve_policy(
            "balanced", "feature-length", frame_budget=400
        ).directive_block(source_rows=1503)
        self.assertIn("a scene count that does not exist yet", text)
        self.assertNotIn("YOUR BEAT ALLOWANCE", text)

    def test_a_scope_with_no_beats_is_shown_no_chain(self) -> None:
        """Arithmetic about a tier the run does not have is worse than silence."""
        for scope in ("comic", "trailer"):
            with self.subTest(scope=scope):
                text = resolve_policy(
                    "balanced", scope, frame_budget=400
                ).directive_block(source_rows=1503)
                self.assertNotIn("The chain, end to end", text)
                self.assertIn("This budget caps nothing on this scope", text)

    def test_the_grain_is_the_source_length_over_the_beats(self) -> None:
        band = derive(400)
        text = resolve_policy(
            "balanced", "feature-length", frame_budget=400
        ).directive_block(source_rows=1503)
        self.assertIn(f"**{band.rows_per_beat(1503):.1f} rows**", text)

    def test_no_grain_is_invented_where_the_source_length_is_unknown(self) -> None:
        text = resolve_policy(
            "balanced", "feature-length", frame_budget=400
        ).directive_block(source_rows=0)
        self.assertIn("The grain is not stated here", text)
        self.assertNotIn("every **0.0 rows**", text)

    def test_every_other_tier_is_told_the_shape_and_not_a_limit(self) -> None:
        band = derive(400)
        text = resolve_policy(
            "balanced", "feature-length", frame_budget=400
        ).directive_block(source_rows=1503)
        self.assertIn("aim, never a gate", text)
        self.assertIn("**Nothing under this heading fails a run.**", text)
        self.assertIn(
            f"`chrono_agent`, at wave 3: aim for about **{band.story_events}** `chr_`", text
        )
        self.assertIn("`beat_agent`, at wave 5: **one beat per `chr_`**", text)
        self.assertIn("`frame_agent`, at wave 6: **one image prompt per leaf.**", text)

    def test_the_expectation_disclaimer_comes_before_the_figures(self) -> None:
        """An agent that reads a number first has already read a limit."""
        text = resolve_policy(
            "balanced", "feature-length", frame_budget=400
        ).directive_block(source_rows=1503)
        self.assertLess(
            text.index("**Nothing under this heading fails a run.**"),
            text.index("`chrono_agent`, at wave 3: aim"),
        )

    def test_wave_five_owns_the_second_leaf_and_wave_six_writes_the_prompt(self) -> None:
        text = resolve_policy(
            "balanced", "feature-length", frame_budget=400
        ).directive_block(source_rows=1503)
        self.assertIn("one or two happening-leaves", text)
        self.assertIn("You own the 1-or-2 decision", text)
        self.assertIn("one image prompt per leaf", text)
        self.assertIn("Do not add a second frame on one `evt_`", text)
        self.assertNotIn("Three things earn it and nothing else does", text)

    def test_a_scope_with_no_wave_five_says_so_rather_than_bending_the_figure(
        self,
    ) -> None:
        text = resolve_policy("balanced", "trailer", frame_budget=150).directive_block(
            source_rows=1503
        )
        self.assertIn("**This budget caps nothing on this scope.**", text)
        self.assertIn("authors the images directly from the index at wave 4", text)
        self.assertNotIn("at wave 5: about", text)

    def test_a_scope_whose_wave_five_unit_is_the_picture_says_so_too(self) -> None:
        """Three quarters of a budget in panels would contradict the 1–1 band."""
        text = resolve_policy("balanced", "comic", frame_budget=150).directive_block(
            source_rows=1503
        )
        self.assertIn("**This budget caps nothing on this scope.**", text)
        self.assertIn("*is* the drawn image and is banded as one", text)
        self.assertNotIn("at wave 5: about", text)

    def test_no_beat_grain_is_stated_where_the_budget_buys_no_beats(self) -> None:
        """The rows-per-beat line is about a tier comic and trailer do not have.

        It used to render on every budgeted run, so a trailer payload said
        "This budget caps nothing on this scope… `trailer` has no wave-5 beat to
        buy" and then, one line down, printed a density in beats and closed on
        "beats are spent per scene" — for a medium with neither beats nor scenes.
        It read as authoritative because every other line in that section is.
        """
        for scope in ("comic", "trailer"):
            with self.subTest(scope=scope):
                text = resolve_policy(
                    "balanced", scope, frame_budget=400
                ).directive_block(source_rows=1503)
                self.assertNotIn("The grain that implies", text)
                self.assertNotIn("beats are spent per scene", text)

    def test_the_beat_grain_still_renders_where_there_are_beats(self) -> None:
        """The gate must not have silenced the three scopes that do have them."""
        for scope in ("full-feature", "feature-length", "short-film"):
            with self.subTest(scope=scope):
                text = resolve_policy(
                    "balanced", scope, frame_budget=400
                ).directive_block(source_rows=1503)
                self.assertIn("The grain that implies", text)
                self.assertIn("1,503 rows of source over 300 beats", text)

    def test_the_budget_is_named_a_target_and_never_a_gate(self) -> None:
        for scope in SCOPE_KEYS:
            with self.subTest(scope=scope):
                text = resolve_policy(
                    "balanced", scope, frame_budget=400
                ).directive_block(source_rows=1503)
                self.assertIn("it is never a gate", text)
                self.assertIn("hand back the honest answer", text)


# --------------------------------------------------------------------------- #
# 5 · the landing report
# --------------------------------------------------------------------------- #

class _FakeNode:
    def __init__(self, cid: str) -> None:
        self.cid = cid
        self.scope = None


class _FakeStore:
    """The one reading `landing` performs, and nothing else."""

    def __init__(self, counts: dict[str, int]) -> None:
        self.counts = counts

    def nodes(self, *, prefix: str | None = None, **_: object) -> list[_FakeNode]:
        return [
            _FakeNode(f"{prefix}{n:04d}") for n in range(self.counts.get(prefix or "", 0))
        ]


class TheLanding(unittest.TestCase):
    def _read(self, counts: dict[str, int], *, budget: int = 400, scope: str = "feature-length"):
        return landing.read(
            _FakeStore(counts),
            policy=resolve_policy("balanced", scope, frame_budget=budget),
            source_rows=1503,
        )

    def test_it_computes_the_realised_decomposition(self) -> None:
        """The live run: 80 chr_, 378 evt_ — 4.7 events per story event."""
        found = self._read({"chr_": 80, "evt_": 378, "frame_": 377})
        assert found.units_per_story_event is not None
        self.assertAlmostEqual(found.units_per_story_event, 378 / 80, places=6)

    def test_it_computes_the_realised_emphasis_rate(self) -> None:
        """377 frames over 378 events is 0.0, and 0.0 is the finding."""
        found = self._read({"chr_": 80, "evt_": 378, "frame_": 377})
        assert found.emphasis_rate is not None
        self.assertAlmostEqual(found.emphasis_rate, 377 / 378 - 1, places=6)
        # The property keeps its sign; the page never prints a minus zero, which
        # reads as a defect in the report rather than as the fact it describes.
        self.assertIn("Emphasis rate: **0.00**", "\n".join(found.lines()))

    def test_an_emphasis_that_fired_reads_above_zero(self) -> None:
        found = self._read({"chr_": 100, "evt_": 400, "frame_": 500})
        assert found.emphasis_rate is not None
        self.assertAlmostEqual(found.emphasis_rate, 0.25, places=6)

    def test_nothing_to_divide_by_is_not_reported_as_zero(self) -> None:
        found = self._read({"chr_": 0, "evt_": 0, "frame_": 0})
        self.assertIsNone(found.units_per_story_event)
        self.assertIsNone(found.emphasis_rate)
        self.assertIn("not computable", "\n".join(found.lines()))

    def test_the_index_has_no_band_to_have_fallen_either_side_of(self) -> None:
        """Nothing bands `chr_` any more, and the report says which nothing.

        Reporting an uncapped index as "inside the band" would be this module
        inventing a contract nobody wrote, and reporting it as "below the floor"
        would be worse: a run would carry a miss against a number no agent was
        ever handed. But UNMEASURED reads *no budget was submitted*, and on a
        budgeted run that is a false sentence in an artifact somebody reads
        afterwards — a number WAS submitted, it simply does not band this tier.
        """
        for count in (1, 75, 4000):
            with self.subTest(chr_=count):
                found = self._read({"chr_": count, "evt_": 10, "frame_": 10})
                self.assertEqual(found.chr_placement, landing.UNBANDED)
                self.assertEqual(found.unit_placement, landing.UNBANDED)
                self.assertEqual((found.chr_floor, found.chr_ceiling), (0, 0))

    def test_an_unbudgeted_run_still_says_nothing_was_asked(self) -> None:
        """The two answers are different sentences and both have to stay true."""
        found = self._read({"chr_": 80, "evt_": 378, "frame_": 377}, budget=0)
        self.assertEqual(found.chr_placement, landing.UNMEASURED)
        self.assertEqual(found.frame_placement, landing.UNMEASURED)

    def test_it_reports_what_the_budget_actually_bought(self) -> None:
        found = self._read({"chr_": 75, "evt_": 300, "frame_": 400})
        self.assertEqual(found.beats_expected, derive(400).beats_total)
        page = "\n".join(found.lines())
        self.assertIn("300 beats", page)
        self.assertIn("only cap on this run", page)

    def test_it_reports_the_frame_miss_as_a_distance(self) -> None:
        found = self._read({"chr_": 100, "evt_": 400, "frame_": 431})
        self.assertEqual(found.frame_delta, 31)
        self.assertEqual(found.frame_placement, "over the budget")

    def test_the_unit_is_the_scopes_own(self) -> None:
        """A comic indexed perfectly must not report zero events."""
        found = self._read(
            {"chr_": 40, "panel_": 160, "frame_": 160}, budget=150, scope="comic"
        )
        self.assertEqual(found.unit_prefix, "panel_")
        self.assertEqual(found.unit_actual, 160)

    def test_with_no_budget_it_still_reports_the_rates(self) -> None:
        found = self._read({"chr_": 80, "evt_": 378, "frame_": 377}, budget=0)
        self.assertFalse(found.budgeted)
        self.assertEqual(found.chr_placement, landing.UNMEASURED)
        self.assertEqual(found.beats_expected, 0)
        assert found.emphasis_rate is not None
        page = "\n".join(found.lines())
        self.assertIn("No frame budget was submitted", page)
        self.assertIn("Emphasis rate", page)

    def test_it_never_raises_on_a_store_it_cannot_read(self) -> None:
        class Broken:
            def nodes(self, **_: object):
                raise RuntimeError("the database is gone")

        found = landing.read(
            Broken(), policy=resolve_policy("balanced", "comic", frame_budget=150)
        )
        self.assertEqual(found.chr_actual, 0)
        self.assertTrue(found.lines())

    def test_it_reports_the_realised_spend_against_the_allowance(self) -> None:
        """The one cap this system issues, and whether it was held.

        19 scenes and 107 beats is the live run's own shape. A 400-frame budget
        buys 300 beats, so the allowance was 300/19 and the run spent 107/19.
        """
        found = self._read(
            {"chr_": 80, "scene_": 19, "beat_": 107, "evt_": 378, "frame_": 377}
        )
        self.assertEqual(found.wave4_actual, 19)
        self.assertEqual(found.beat_actual, 107)
        assert found.beats_per_scene is not None
        self.assertAlmostEqual(found.beats_per_scene, 107 / 19, places=6)
        self.assertAlmostEqual(found.beats_allowed_per_scene, 300 / 19, places=6)
        self.assertEqual(found.beat_placement, "under the allowance")
        self.assertEqual(found.beat_delta, 107 - 300)
        page = "\n".join(found.lines())
        self.assertIn("Wave 4 cut **19 scenes**", page)
        self.assertIn("Beats per scene", page)

    def test_frames_per_beat_and_the_emphasis_rate_are_both_reported(self) -> None:
        """Two readings of wave 6 that do not agree, printed side by side.

        The budget models a picture per BEAT at about 1.33; the pipeline draws
        one per `frame_unit`, which is `evt_`. Until a run measures both, nothing
        settles which tier a frame hangs off, so the report carries each against
        its own denominator.
        """
        found = self._read(
            {"chr_": 80, "scene_": 19, "beat_": 107, "evt_": 378, "frame_": 377}
        )
        assert found.frames_per_beat is not None
        self.assertAlmostEqual(found.frames_per_beat, 377 / 107, places=6)
        assert found.emphasis_rate is not None
        self.assertAlmostEqual(found.emphasis_rate, 377 / 378 - 1, places=6)
        page = "\n".join(found.lines())
        self.assertIn("Frames per beat", page)
        self.assertIn("Emphasis rate", page)

    def test_a_run_with_no_scenes_reports_a_cap_with_no_divisor(self) -> None:
        """Beats were still bought; what is missing is the thing to divide by."""
        found = self._read({"chr_": 80, "evt_": 378, "frame_": 377})
        self.assertEqual(found.beats_expected, derive(400).beats_total)
        self.assertEqual(found.beats_allowed_per_scene, 0.0)
        self.assertIn("The cap has no divisor on this run", "\n".join(found.lines()))

    def test_a_scope_the_budget_buys_no_beats_on_says_so(self) -> None:
        """Not the same answer as "no budget was submitted", and not printed as one."""
        found = self._read(
            {"chr_": 40, "page_": 10, "panel_": 160, "frame_": 160},
            budget=150,
            scope="comic",
        )
        self.assertTrue(found.budgeted)
        self.assertEqual(found.beats_expected, 0)
        self.assertEqual(found.beat_placement, landing.UNCAPPED)
        page = "\n".join(found.lines())
        self.assertIn("This budget capped nothing on this scope", page)
        # The comic's wave 5 is still counted and still reported — it is the
        # medium's own tier, and only the CAP is absent.
        self.assertEqual(found.beat_actual, 160)
        self.assertIn("Panels per page", page)

    def test_a_scope_with_no_wave_five_reports_no_such_row(self) -> None:
        found = self._read({"chr_": 40, "cut_": 30, "frame_": 30}, budget=150, scope="trailer")
        self.assertEqual(found.wave5_prefix, "")
        self.assertEqual(found.beat_actual, 0)
        self.assertNotIn("Frames per beat", "\n".join(found.lines()))

    def test_the_page_says_nothing_was_corrected(self) -> None:
        page = "\n".join(self._read({"chr_": 200, "evt_": 800, "frame_": 900}).lines())
        self.assertIn("Nothing above was corrected", page)
        self.assertIn("no list was trimmed", page)


# --------------------------------------------------------------------------- #
# 6 · no code path fails a run or truncates output because of a budget
# --------------------------------------------------------------------------- #

class ABudgetCanRefuseNothing(unittest.TestCase):
    """The constraint most worth a test. A budget moves numbers into prompts and
    numbers into reports, and it must never reach anything that decides."""

    def test_deriving_a_band_never_raises_for_any_budget(self) -> None:
        for value in (1, 2, 7, 150, 400, 800, 100_000):
            with self.subTest(frame_budget=value):
                policy = resolve_policy("balanced", "feature-length", frame_budget=value)
                self.assertTrue(policy.directive_block(source_rows=1503))

    def test_an_absurd_budget_still_renders_rather_than_refusing(self) -> None:
        """Somebody will type 1 and somebody will type a million. Both run."""
        for value in (1, 1_000_000):
            with self.subTest(frame_budget=value):
                text = resolve_policy(
                    "balanced", "trailer", frame_budget=value
                ).directive_block(source_rows=1503)
                self.assertIn("## THE FRAME BUDGET", text)

    def test_the_budget_never_moves_a_band_a_scope_declared(self) -> None:
        """Supersession is a rendering decision. `band()` answers the same."""
        for scope in SCOPE_KEYS:
            plain = resolve_policy("balanced", scope)
            budgeted = resolve_policy("balanced", scope, frame_budget=400)
            with self.subTest(scope=scope):
                self.assertEqual(
                    plain.bands(source_rows=1503), budgeted.bands(source_rows=1503)
                )

    def test_a_budget_is_not_a_ceiling_the_runner_can_count_against(self) -> None:
        """A superseded band stops being a note; it never becomes a truncation.

        Both of these are superseded under a budget — the trailer's shot total
        because it counts pictures for the whole piece, and the feature's beat
        band because the per-scene allowance states the same quantity — so the
        runner has no number to compare a returned list against and notes
        nothing. It still trims nothing, which is the property under test.
        """
        from storyatom.waves import runner as wave_runner

        cases = (
            ("trailer", "cuts_agent", "4"),
            ("feature-length", "beat_agent", "5"),
            ("feature-length", "scene_agent", "4"),
        )
        for scope, agent, wave in cases:
            policy = resolve_policy("balanced", scope, frame_budget=400)
            fake = wave_runner.WaveRunner.__new__(wave_runner.WaveRunner)
            fake.policy = policy
            fake.grid = Grid(rows=reflow(SOURCE, "s.txt"), files=["s.txt"])
            spec = Spec(name=agent, wave=wave)
            with self.subTest(scope=scope, agent=agent):
                ceiling = wave_runner.WaveRunner._ceiling(fake, spec)
                if agent == "scene_agent":
                    # Scenes are not what a frame budget counts, so that band
                    # governs exactly as it always did.
                    self.assertIsNotNone(ceiling)
                else:
                    self.assertIsNone(ceiling, "a superseded band is not a ceiling")

    def test_the_landing_report_only_reads(self) -> None:
        """It is handed the store. It must never reach a write on it."""

        class Loud:
            def __init__(self) -> None:
                self.written = False

            def nodes(self, *, prefix: str | None = None, **_: object) -> list:
                return []

            def __getattr__(self, name: str):
                raise AssertionError(
                    f"diagnose.landing reached {name!r} on the store; it reads"
                )

        store = Loud()
        found = landing.read(
            store,
            policy=resolve_policy("balanced", "comic", frame_budget=150),
            source_rows=1503,
        )
        self.assertEqual(found.frame_actual, 0)
        self.assertFalse(store.written)

    def test_the_landing_report_returns_no_verdict(self) -> None:
        """A report with a pass/fail is a report somebody will branch on."""
        found = self._landing()
        for forbidden in ("ok", "passed", "failed", "exit_code", "status", "verdict"):
            with self.subTest(attribute=forbidden):
                self.assertFalse(hasattr(found, forbidden))
        # And every placement is a sentence rather than a judgement.
        self.assertIn(
            found.chr_placement,
            {
                landing.BELOW,
                landing.INSIDE,
                landing.ABOVE,
                landing.UNMEASURED,
                landing.UNBANDED,
            },
        )

    def _landing(self):
        return landing.read(
            _FakeStore({"chr_": 400, "evt_": 1, "frame_": 1}),
            policy=resolve_policy("balanced", "feature-length", frame_budget=400),
            source_rows=1503,
        )

    def test_a_wild_miss_is_reported_and_left_alone(self) -> None:
        """Ten times the budget still renders, still reports, still corrects nothing."""
        found = landing.read(
            _FakeStore({"chr_": 4000, "evt_": 16000, "frame_": 4000}),
            policy=resolve_policy("balanced", "feature-length", frame_budget=400),
            source_rows=1503,
        )
        self.assertEqual(found.frame_delta, 3600)
        self.assertEqual(found.frame_placement, "over the budget")
        self.assertIn("Nothing above was corrected", "\n".join(found.lines()))


if __name__ == "__main__":
    unittest.main()
