"""One integer at the start decides how big the piece is.

`frame_budget` is submitted with the job. Everything below it is arithmetic —
no model is asked what the numbers should be, because nothing here is a
judgment. The mechanical layer may move; it may not judge. Deriving a cap from
a budget is moving. Deciding which moment deserves a second picture is judging,
and that stays with `frame_agent` where it belongs.

THE FOUR TIERS, and which of them the budget actually governs:

    chr_    wave 3   the MOTION of the story. Coarse on purpose — "they dance"
                     over twenty-nine rows. It says what happened, not how it
                     played. Loosely budgeted; it tracks the story's shape and
                     the story's shape is not a function of how many pictures
                     were ordered.
    scene_  wave 4   groups the motion. Its count is not derived here — the
                     agent decides how the story divides — but it is the
                     DIVISOR everything below uses, so it is read back at
                     wave 5 rather than predicted.
    beat_   wave 5   the grain, per scene, in parallel. **This is where the
                     budget bites**, and it is the only tier whose cap an agent
                     can actually hold itself to, because a per-scene cap is
                     visible inside the one call that spends it. A global cap on
                     an index the agent cannot see the end of is a number it can
                     only guess against.
    frame_  wave 6   one per beat, plus a second where an emphasis condition is
                     met. Never capped.

    beats_total     =  frame_budget x BEAT_SHARE          (3/4)
    beats_per_scene =  beats_total / <scenes wave 4 made>
    chr_            ~  beats_total / EVENTS_PER_STORY_EVENT
    frames          ~  beats_total x (1 + 1/3)  ==  frame_budget

The three-quarters and the extra third are the same fact stated from both ends:
if three quarters of the budget buys beats and a third of those beats earn a
second picture, the frames land on the budget. Both constants are named so a
single run's measured emphasis rate can correct them.

    frame_budget 150  ->  113 beats, ~28 story events, ~150 frames
    frame_budget 400  ->  300 beats, ~75 story events, ~400 frames

MEASURED, and this is why the cap moved off chrono. Three live runs of the
story-flow grain returned 22, 27 and 18 events on the same 1,503-row source —
a 1.5x spread where the prior panel-granularity prompt had swung 6 to 288. The
motion of a story is stable and small. It does not scale with how many pictures
somebody ordered, so capping it against a frame budget was asking the wrong
tier to absorb the number.

Nothing here fails a run, truncates a list or renumbers anything. A cap is a
number an agent is told; missing it is reported, never repaired.
"""

from __future__ import annotations

from dataclasses import dataclass

__all__ = [
    "BEAT_SHARE",
    "EMPHASIS_SHARE",
    "EVENTS_PER_STORY_EVENT",
    "Budget",
    "derive",
]

#: The share of the frame budget spent on beats. The remaining quarter is what
#: the emphasis frames cost: 3/4 of the budget in beats, a third of those
#: earning a second frame, and the total lands back on the budget.
BEAT_SHARE = 0.75

#: The fraction of beats expected to earn a second frame. **The one constant
#: here with no evidence behind it** — the live run's realised rate is 0.0, 377
#: frames over 378 events, not one moment judged worth a second look under a
#: band that allowed three. It is a named number, not an expression, so one run
#: that actually spends emphasis frames can correct it.
EMPHASIS_SHARE = 1.0 / 3.0

#: How many beats one `chr_` expands into. The author's reading of the run; the
#: run itself measured 4.7 at feature-length.
EVENTS_PER_STORY_EVENT = 4


@dataclass(frozen=True)
class Budget:
    """What one `frame_budget` comes to at each tier that carries a number."""

    frame_budget: int
    beats_total: int
    story_events: int
    frames_expected: int

    beat_share: float = BEAT_SHARE
    emphasis_share: float = EMPHASIS_SHARE
    events_per_story_event: int = EVENTS_PER_STORY_EVENT

    def beats_per_scene(self, scenes: int) -> float:
        """The allowance one scene's beat call gets. Zero scenes, zero allowance.

        Read back at wave 5 from the scenes wave 4 actually made, never
        predicted — how a story divides is the scene agent's judgment and this
        module does not hold opinions about it.

        Divided evenly, which is a deliberate simplification and a known cost:
        a scene the story turns on gets the same allowance as an incidental one.
        The correction for that is the beat prompt's, not arithmetic's — it is
        told the allowance is an average across the piece and not a quota per
        scene.
        """
        if scenes <= 0 or self.beats_total <= 0:
            return 0.0
        return self.beats_total / scenes

    def rows_per_beat(self, source_rows: int) -> float:
        """The grain this budget implies over a source of this length."""
        if self.beats_total <= 0:
            return 0.0
        return source_rows / self.beats_total

    def as_dict(self) -> dict[str, float | int]:
        return {
            "frame_budget": self.frame_budget,
            "beats_total": self.beats_total,
            "story_events": self.story_events,
            "frames_expected": self.frames_expected,
            "beat_share": self.beat_share,
            "emphasis_share": self.emphasis_share,
            "events_per_story_event": self.events_per_story_event,
        }


def derive(
    frame_budget: int,
    *,
    beat_share: float = BEAT_SHARE,
    emphasis_share: float = EMPHASIS_SHARE,
    events_per_story_event: int = EVENTS_PER_STORY_EVENT,
) -> Budget:
    """`frame_budget` -> the number at each tier. Deterministic and total.

    A budget of zero or less returns zeros, which reads downstream as "no budget
    was set" — the same as not passing one at all.
    """
    if frame_budget <= 0:
        return Budget(0, 0, 0, 0, beat_share, emphasis_share, events_per_story_event)
    if not 0 < beat_share <= 1:
        raise ValueError(
            f"beat_share must be greater than 0 and at most 1, got {beat_share!r} "
            f"— beats cannot cost more than the whole budget, and a share of "
            f"zero would buy a piece with no grain in it."
        )
    if emphasis_share < 0:
        raise ValueError(
            f"emphasis_share must not be negative, got {emphasis_share!r} — a "
            f"negative share would ask for more beats than the budget has "
            f"frames to draw them."
        )
    if events_per_story_event < 1:
        raise ValueError(
            f"events_per_story_event must be at least 1, got "
            f"{events_per_story_event!r} — a story event that expands into no "
            f"beats leaves wave 5 nothing to author."
        )

    beats_total = max(1, round(frame_budget * beat_share))
    story_events = max(1, round(beats_total / events_per_story_event))
    frames_expected = round(beats_total * (1.0 + emphasis_share))

    return Budget(
        frame_budget=frame_budget,
        beats_total=beats_total,
        story_events=story_events,
        frames_expected=frames_expected,
        beat_share=beat_share,
        emphasis_share=emphasis_share,
        events_per_story_event=events_per_story_event,
    )
