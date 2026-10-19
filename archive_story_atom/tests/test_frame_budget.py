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
4. **The submitted frame budget seats only on scene_agent**, never in the shared
   policy prefix; downstream agents read showcase_chr_ids[].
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
        self.assertEqual(policy.budget.story_events, 75)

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
#:
#: RE-BASELINED A FIFTH TIME (2026-08-21). The dialogue case split stopped
#: keying on whether `dlg_` ids exist. "Where the source supplies no lines at
#: all" is now "no speakable line", and it claims the reported modes —
#: `indirect` / `implied` / `narration` — which record that somebody spoke
#: without recording the words. That header is shared, so all thirty hashes
#: moved even though STRICT and CREATIVE kept their own directives verbatim.
#: BALANCED additionally answers the narrated case with
#: `wherever_someone_speaks` instead of `where_the_story_turns`: a live
#: five-scene run returned one spoken line against a graph holding seven tagged
#: `dlg_`, six of them reported, because the old directive said silence was a
#: legitimate finished state and to expect "a small fraction of what `dlg_`
#: already holds" — a bound on the wrong quantity, which on a short source reads
#: as a prohibition. The 568-against-413 ceiling is kept, restated per reported
#: line and by identity.
#:
#: RE-BASELINED A SIXTH TIME (2026-08-23), CREATIVE keys only. STRICT and
#: BALANCED hashes are unmoved. CREATIVE stopped telling chrono that "complete
#: coverage of the source" is the only size rule, and prevention now grows the
#: seed to a commissioned size instead of forbidding the arc to extend. Those
#: sentences live in the shared prefix, so the ten CREATIVE hashes moved.
#:
#: RE-BASELINED A SEVENTH TIME (2026-08-23). The shared policy is format, not
#: authoring. Every freedom lost "your only size rule is complete coverage"
#: and the CREATIVE-only generate paragraph; size now lives in segment 7.
#: All thirty hashes moved.
#:
#: RE-BASELINED AN EIGHTH TIME (2026-08-23). The shared block is RUN SETTINGS
#: (job labels, not a contract). The emit instruction is the contract. All
#: thirty hashes moved.
#:
#: RE-BASELINED A TENTH TIME (2026-08-23). Scope grain now indexes the film
#: (seed plus authorized authorship), not a concordance of source rows.
BEFORE_THE_BUDGET: dict[str, str] = {
    "strict|full-feature|0": "62106e195448e3b41ebe13d3386ed9acc8aab9e18b8811573319535cbd2aa03d",
    "strict|full-feature|1503": "3d4b402200f626f206d3b59c067ec3f8a518589bda53df3d57e629503f34fb0a",
    "strict|feature-length|0": "ed78f11a6850539656fa4f964f76ce667b9f548947af2773a924d5ae2f4805c7",
    "strict|feature-length|1503": "65a67151c17ad060350df95dd0b3c22bde97805ea5fb528b9d3cc909e540c8a2",
    "strict|short-film|0": "dc920e2042f6119a8419694d335c6548cd9a0b953c820f60cbeaf83a21fb90f7",
    "strict|short-film|1503": "e3c523560bbb6acd2ffe991ed144a6243841af157b6c936714b7b4143b281c46",
    "strict|comic|0": "ce0578abb5a21eb923c1438bcc4452916254eda0f6717f0065c2aa2132a82f8d",
    "strict|comic|1503": "ce0578abb5a21eb923c1438bcc4452916254eda0f6717f0065c2aa2132a82f8d",
    "strict|trailer|0": "663f56cbac65d32ff3359f0772664ef1cff78368dc4c3118f6acb00cd38230af",
    "strict|trailer|1503": "663f56cbac65d32ff3359f0772664ef1cff78368dc4c3118f6acb00cd38230af",
    "balanced|full-feature|0": "300a44d3569e48f6878fecbe3700f75311a196bbfa830d88814f9eba8d42eecd",
    "balanced|full-feature|1503": "e345e058dc8791bc3e1269d47d20b3e27fdc5400cf5b4b6b1036347cc5031130",
    "balanced|feature-length|0": "aae04fabca8a117cccc5b8061e8daa6fbe06234ae01709a71f9153a588ff43fe",
    "balanced|feature-length|1503": "1a1e58a89ed4b383f1b81fd95b766058691a4c41581a045810e5c66164870b05",
    "balanced|short-film|0": "e9b45bd1ea86b756a3457a0c58ae4e02ec38edf067f5031ccd360a193864bbf8",
    "balanced|short-film|1503": "348009c7be1855b4c7a5cc1bd21f88950d1e0129f7d784f55d77176cb57bccdc",
    "balanced|comic|0": "f64dbcee420825bd95328edcaac79ee1b374aae9b0e93818e17bb9a2ffd315ac",
    "balanced|comic|1503": "f64dbcee420825bd95328edcaac79ee1b374aae9b0e93818e17bb9a2ffd315ac",
    "balanced|trailer|0": "355780f7f7566e1888bc4dc4c2ce91cf98a74dc38b11a141b12d09b012f1e247",
    "balanced|trailer|1503": "355780f7f7566e1888bc4dc4c2ce91cf98a74dc38b11a141b12d09b012f1e247",
    "creative|full-feature|0": "784605e74672ee773c4221dfe1a14b0c060301d96eab4d01e9d5f06bb1ebf1a8",
    "creative|full-feature|1503": "0d7e86275730f5f27b6703df9636693a2014ac7f0ebabd9c7d669fd3041d67e6",
    "creative|feature-length|0": "3d8a04777740fc9c1e5a5198e613b6e8b515333ec7e923f0984db49e5c5b53a4",
    "creative|feature-length|1503": "091d8a51e2a6870c56d7f5a79dc7e239fefdf1404b7a04ff12eb0d5ef0591897",
    "creative|short-film|0": "e6a073c130c113ceb8f76511a4f776d0a034e502f04524307073b8e170ef9a23",
    "creative|short-film|1503": "2a8f9c17cf63d86c7549895819f341ac2480b3cb0cf34f97d550213aeeaf854a",
    "creative|comic|0": "cb1e040dbd43a1cbc5bd24d3f8741df1b8f85e8c5ba4d6b76968a36ffdb86719",
    "creative|comic|1503": "cb1e040dbd43a1cbc5bd24d3f8741df1b8f85e8c5ba4d6b76968a36ffdb86719",
    "creative|trailer|0": "3015e8fe88a35ffb95444151fcdd79ee40e9e62212d6c489b91bc245b8ac45c1",
    "creative|trailer|1503": "3015e8fe88a35ffb95444151fcdd79ee40e9e62212d6c489b91bc245b8ac45c1",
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
    """One quantity, one statement of it — seated on scene_agent only."""

    def test_the_budget_section_is_absent_from_shared_directive(self) -> None:
        for scope in SCOPE_KEYS:
            with self.subTest(scope=scope):
                shared = resolve_policy(
                    "balanced", scope, frame_budget=400
                ).directive_block(source_rows=1503)
                self.assertNotIn("## THE FRAME BUDGET", shared)

    def test_the_budget_section_appears_exactly_once_on_the_seat(self) -> None:
        for scope in SCOPE_KEYS:
            with self.subTest(scope=scope):
                text = resolve_policy(
                    "balanced", scope, frame_budget=400
                ).frame_budget_block(source_rows=1503)
                self.assertEqual(text.count("## THE FRAME BUDGET"), 1)

    def test_film_seat_uses_showcase_form_not_beats_chain(self) -> None:
        for scope in ("full-feature", "feature-length", "short-film"):
            with self.subTest(scope=scope):
                text = resolve_policy(
                    "balanced", scope, frame_budget=400
                ).frame_budget_block(source_rows=1503)
                self.assertIn("showcase_chr_ids", text)
                self.assertNotIn("**300 beats**", text)

    def test_a_superseded_band_keeps_no_number_of_its_own(self) -> None:
        policy = resolve_policy("balanced", "feature-length", frame_budget=400)
        self.assertIn("beat", policy.superseded_bands())
        self.assertIn("frame", policy.superseded_bands())
        text = policy.directive_block(source_rows=1503)
        self.assertIn("Frames on one event: **superseded", text)
        self.assertNotIn("Frames on one event: **1–3**", text)
        self.assertNotIn("at most 3", text)
        self.assertIn("Beats in one scene: **superseded", text)
        self.assertNotIn("Beats in one scene: **5–14**", text)
        self.assertGreaterEqual(
            text.count("superseded by the submitted frame budget"), 2
        )

    def test_the_trailers_shot_total_is_superseded_and_replaced(self) -> None:
        policy = resolve_policy("balanced", "trailer", frame_budget=150)
        self.assertEqual(policy.superseded_bands(), ("cut",))
        shared = policy.directive_block(source_rows=1503)
        seat = policy.frame_budget_block(source_rows=1503)
        self.assertNotIn("**20–40**", shared)
        self.assertIn("whole shot count: 150", seat)

    def test_an_identity_band_is_kept_because_it_claims_nothing(self) -> None:
        policy = resolve_policy("balanced", "comic", frame_budget=150)
        self.assertNotIn("frame", policy.superseded_bands())
        text = policy.directive_block(source_rows=1503)
        self.assertIn("Frames on one panel: **1–1**", text)

    def test_a_total_is_put_back_only_where_one_was_taken_away(self) -> None:
        comic = resolve_policy("balanced", "comic", frame_budget=400)
        shared = comic.directive_block(source_rows=1503)
        seat = comic.frame_budget_block(source_rows=1503)
        self.assertNotIn("whole panel count", seat)
        self.assertNotIn("## THE FRAME BUDGET", shared)
        self.assertIn("## THE FRAME BUDGET — 400 frames", seat)
        trailer = resolve_policy("balanced", "trailer", frame_budget=400)
        self.assertEqual(trailer.superseded_bands(), ("cut",))
        self.assertIn(
            "whole shot count: 400",
            trailer.frame_budget_block(source_rows=1503),
        )

    def test_no_band_label_is_printed_twice(self) -> None:
        from storyatom.policy import _band_label

        for scope in SCOPE_KEYS:
            for budget in (0, 400):
                policy = resolve_policy("balanced", scope, frame_budget=budget)
                text = policy.directive_block(source_rows=1503)
                for name in policy.scope.bands:
                    label = _band_label(name, policy.scope)
                    with self.subTest(scope=scope, budget=budget, band=name):
                        self.assertEqual(text.count(f"- {label}: "), 1)

    def test_chrono_payload_does_not_carry_the_budget(self) -> None:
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
        self.assertNotIn("## THE FRAME BUDGET", payload.user)
        self.assertNotIn("YOUR BEAT ALLOWANCE", payload.user)

    def test_scene_role_prompt_carries_the_budget_once(self) -> None:
        from storyatom.agents.roles import default_prompts

        policy = resolve_policy(
            "balanced", "feature-length", project="harbour", run="r1", frame_budget=400
        )
        prompts = default_prompts()
        scene = prompts.role_prompt("scene_agent", policy)
        chrono = prompts.role_prompt("chrono_agent", policy)
        self.assertEqual(scene.count("## THE FRAME BUDGET"), 1)
        self.assertIn("showcase_chr_ids", scene)
        self.assertNotIn("## THE FRAME BUDGET —", chrono)


class WhoIsToldWhat(unittest.TestCase):
    """Frame budget is job form data; only scene_agent is seated for it."""

    def test_shared_directive_never_carries_the_budget_section(self) -> None:
        for scope in SCOPE_KEYS:
            with self.subTest(scope=scope):
                text = resolve_policy(
                    "balanced", scope, frame_budget=400
                ).directive_block(source_rows=1503)
                self.assertNotIn("## THE FRAME BUDGET", text)

    def test_film_seat_tells_scene_to_author_showcase(self) -> None:
        text = resolve_policy(
            "balanced", "feature-length", frame_budget=400
        ).frame_budget_block(source_rows=1503)
        self.assertIn("showcase_chr_ids", text)
        self.assertIn("not an exact quota", text)
        self.assertIn("Skim.", text)
        self.assertNotIn("Wrap the complete authored", text)

    def test_the_index_is_still_told_it_has_no_ceiling_in_shared_policy(self) -> None:
        text = resolve_policy(
            "balanced", "feature-length", frame_budget=400
        ).directive_block(source_rows=1503)
        self.assertIn("chrono_agent has no count ceiling", text)

    def test_a_scope_with_no_beats_is_shown_caps_nothing_on_the_seat(self) -> None:
        for scope in ("comic", "trailer"):
            with self.subTest(scope=scope):
                text = resolve_policy(
                    "balanced", scope, frame_budget=400
                ).frame_budget_block(source_rows=1503)
                self.assertIn("This budget caps nothing on this scope", text)
                self.assertNotIn("The chain, end to end", text)

    def test_a_scope_with_no_wave_five_says_so_on_the_seat(self) -> None:
        text = resolve_policy(
            "balanced", "trailer", frame_budget=150
        ).frame_budget_block(source_rows=1503)
        self.assertIn("This budget caps nothing on this scope", text)
        self.assertIn("authors the images directly from the index at wave 4", text)

    def test_a_scope_whose_wave_five_unit_is_the_picture_says_so_on_the_seat(self) -> None:
        text = resolve_policy(
            "balanced", "comic", frame_budget=150
        ).frame_budget_block(source_rows=1503)
        self.assertIn("This budget caps nothing on this scope", text)
        self.assertIn("*is* the drawn image and is banded as one", text)

    def test_non_film_seat_still_names_budget_a_target_not_a_gate(self) -> None:
        for scope in ("comic", "trailer"):
            with self.subTest(scope=scope):
                text = resolve_policy(
                    "balanced", scope, frame_budget=400
                ).frame_budget_block(source_rows=1503)
                self.assertIn("it is never a gate", text)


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
        # Showcase seating: no beat total is capped; frames are the guide.
        self.assertEqual(found.beats_expected, 0)
        page = "\n".join(found.lines())
        self.assertIn("400 frames", page)
        self.assertIn("No beat, event, or scene count was capped", page)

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

    def test_it_reports_the_realised_spend_as_observation_not_allowance(self) -> None:
        """Scenes and beats are observed; no per-scene beat quota is issued."""
        found = self._read(
            {"chr_": 80, "scene_": 19, "beat_": 107, "evt_": 378, "frame_": 377}
        )
        self.assertEqual(found.wave4_actual, 19)
        self.assertEqual(found.beat_actual, 107)
        assert found.beats_per_scene is not None
        self.assertAlmostEqual(found.beats_per_scene, 107 / 19, places=6)
        self.assertEqual(found.beats_allowed_per_scene, 0.0)
        self.assertIn("not banded", found.beat_placement)
        page = "\n".join(found.lines())
        self.assertIn("no per-scene beat quota was issued", page)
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

    def test_a_run_with_no_scenes_reports_observation_without_a_divisor(self) -> None:
        """No beat cap is issued; without scenes the per-scene observation is empty."""
        found = self._read({"chr_": 80, "evt_": 378, "frame_": 377})
        self.assertEqual(found.beats_expected, 0)
        self.assertEqual(found.beats_allowed_per_scene, 0.0)
        page = "\n".join(found.lines())
        self.assertIn("no `scene_` was written", page)

    def test_a_scope_the_budget_buys_no_beats_on_says_so(self) -> None:
        """Comic keeps wave-5 observations; nothing is capped by the frame guide."""
        found = self._read(
            {"chr_": 40, "page_": 10, "panel_": 160, "frame_": 160},
            budget=150,
            scope="comic",
        )
        self.assertTrue(found.budgeted)
        self.assertEqual(found.beats_expected, 0)
        self.assertIn("not banded", found.beat_placement)
        page = "\n".join(found.lines())
        self.assertIn("No beat, event, or scene count was capped", page)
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
                ).frame_budget_block(source_rows=1503)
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
