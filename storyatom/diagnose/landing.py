"""What was asked against what was made. The budget's landing, after the fact.

One integer was submitted with the job and it bought beats at wave 5. This module
reads the finished store and says where the run actually came down: the budget,
the beats it bought, the scenes wave 4 cut, the `chr_` / unit / `beat_` /
`frame_` counts, and the four realised rates the chain is made of.

**It reports against the chain the budget actually derives, one link at a time.**
`frame_budget x 0.75` bought a total of beats; wave 4 cut some number of scenes;
the division of one by the other was the per-scene allowance and the only cap on
the run; and wave 6 drew one picture per unit plus the second a moment earned.
Each of those is a number this file sets beside what happened, because a budget
that only reports its frame total cannot say WHICH link bent.

**It reports the miss and it never corrects it.** Nothing here writes to the
store, marks a node, fails a run or returns a status. A run that came in a third
over its budget is a run with a number to read, exactly like a run that came in
under. That is not leniency: the budget is a target and the design says so — the
band is deliberately biased toward a rich index because a rich index is the
recoverable error, and a layer that "fixed" an overshoot would be deleting the
error the bias was chosen to produce.

**The two derived figures are the point of the file.** The counts are
countable by hand; these are not, and they are what says whether the arithmetic
the budget assumes is the arithmetic the pipeline performs:

    units per story event   how many `evt_` one `chr_` actually expanded into.
                            The budget is built on about four. The live run
                            before the budget existed sat at 4.7.

    beats per scene         what one scene's call actually spent, against the
                            allowance it was handed. The allowance is the only
                            cap in the system, so this is the only number that
                            says whether a cap this system issued was held.

    frames per beat         what wave 6 drew per beat. The budget's arithmetic
                            assumes 1 + EMPHASIS_SHARE, which is about 1.33.

    emphasis rate           frames per unit, minus one — how often a moment was
                            judged worth a second picture. The live run's is
                            **0.0**: not one moment in a whole piece, under a
                            band that permitted three. The emphasis frame is a
                            mechanism that has never been switched on, and this
                            is the number that says whether it has been — and
                            the number `budget.EMPHASIS_SHARE` is guessing at,
                            since nothing has ever measured it above zero.

**Frames per beat and the emphasis rate are two readings of one wave, and they
are both printed because they do not agree.** The budget's model is a picture per
BEAT; the pipeline draws a picture per `frame_unit`, which under the film scopes
is `evt_` and there are several of those inside a beat. Until a live run measures
both, nothing can settle which tier a frame really hangs off, so this file reports
each against its own denominator and lets the two figures be read side by side.

**The unit is the scope's own.** `evt_` under the film scopes, `panel_` under
comic, `cut_` under trailer — `ScopePolicy.frame_unit` is the authority and this
reads it rather than assuming `evt_`, because a comic that indexed perfectly
would otherwise report zero events and a units-per-story-event of nought.

It runs with no budget too, and then it prints the counts and the two rates and
says plainly that nothing was asked. A run nobody budgeted still has a realised
emphasis rate, and that figure is worth reading whether or not a number was set.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from storyatom.budget import EMPHASIS_SHARE as _EMPHASIS_SHARE
from storyatom.budget import Budget
from storyatom.store.query import registry

__all__ = [
    "ABOVE",
    "BELOW",
    "INSIDE",
    "UNBANDED",
    "UNCAPPED",
    "UNMEASURED",
    "Landing",
    "read",
]

#: Where one count fell relative to the band that was asked for. `UNMEASURED` is
#: a fourth answer and not a missing one: no budget was set, so there is no band
#: to have fallen inside or outside of, and reporting that as "inside" would be
#: this module inventing a contract nobody wrote.
BELOW = "below the floor"
INSIDE = "inside the band"
ABOVE = "above the ceiling"
UNMEASURED = "not measured — no budget was submitted"
#: A fifth answer, and it is not the fourth in different words. A budget WAS
#: submitted and it bought nothing at this tier, because the arithmetic buys
#: beats and this scope authors none — the comic's wave-5 unit is the drawn image
#: and the trailer has no wave 5. "No budget was submitted" would be false.
UNCAPPED = "not capped — this budget buys no beats on this scope"
#: A sixth, for the two tiers nothing bands at all. `chr_` is aimed by the
#: prompt when a budget is submitted, but no band states a floor or ceiling
#: on it, and no band states a whole-piece `evt_` count, so neither has a
#: side to have fallen on — and printing "no budget was submitted" beside a
#: run that submitted four hundred frames is simply a false sentence in an
#: artifact somebody reads afterwards.
UNBANDED = "not banded — nothing caps this tier"


def _placed(value: int, floor: int, ceiling: int) -> str:
    if floor <= 0 and ceiling <= 0:
        return UNMEASURED
    if value < floor:
        return BELOW
    if value > ceiling:
        return ABOVE
    return INSIDE


def _ratio(numerator: int, denominator: int) -> float | None:
    """`None` where the denominator is zero, and never zero standing in for it.

    A realised emphasis rate of 0.0 is the live run's actual finding and the most
    quotable number this module produces. A piece with no units at all would
    compute the same 0.0 out of nothing, and the two must not print the same.
    """
    if denominator <= 0:
        return None
    return numerator / denominator


@dataclass(frozen=True)
class Landing:
    """One run's budget, and where the run came down against it."""

    scope: str = ""
    unit_prefix: str = "evt_"
    #: The wave-4 container this scope authors — `scene_`, `page_` or `cut_`. Its
    #: count is the divisor the allowance was derived against, so it is read out
    #: of the store rather than taken from a band.
    wave4_prefix: str = "scene_"
    #: The wave-5 container, or "" where the scope has none. Empty for trailer,
    #: which goes from the cut straight to frames.
    wave5_prefix: str = "beat_"
    source_rows: int = 0

    frame_budget: int = 0
    # Zero on every run, budgeted or not, and that is the finding rather than a
    # gap. The hard cap sits at wave 5. Chrono is *aimed* at the piece by the
    # prompt when a budget exists, but it has no banded floor or ceiling, so a
    # band printed here would be a contract nobody was given. `_placed` reads
    # 0/0 as UNMEASURED, which is the true answer to "which side of the band
    # did it fall".
    chr_floor: int = 0
    chr_ceiling: int = 0
    evt_floor: int = 0
    evt_ceiling: int = 0
    events_per_story_event: int = 0
    #: Beats the budget bought for the whole piece. The per-scene allowance is
    #: this over the scenes wave 4 made, and it is the only cap the budget set.
    beats_expected: int = 0
    #: That allowance itself, divided by the scenes wave 4 ACTUALLY cut — the
    #: number one wave-5 call was handed. Zero where nothing was capped: no
    #: budget, no scenes, or a scope whose wave 5 this arithmetic does not buy.
    beats_allowed_per_scene: float = 0.0

    chr_actual: int = 0
    unit_actual: int = 0
    frame_actual: int = 0
    #: The scenes, pages or shots wave 4 came back with. The allowance's divisor.
    wave4_actual: int = 0
    #: The beats wave 5 came back with, across the whole piece. Zero on a scope
    #: with no wave 5, which is a fact about the scope and not a miss.
    beat_actual: int = 0

    @property
    def budgeted(self) -> bool:
        return self.frame_budget > 0

    # ---- where each count fell -----------------------------------------

    @property
    def chr_placement(self) -> str:
        return self._unbounded(
            _placed(self.chr_actual, self.chr_floor, self.chr_ceiling)
        )

    @property
    def unit_placement(self) -> str:
        return self._unbounded(
            _placed(self.unit_actual, self.evt_floor, self.evt_ceiling)
        )

    def _unbounded(self, placement: str) -> str:
        """Say WHY a tier has no side to have fallen on, and say it truthfully.

        `_placed` answers UNMEASURED for a floor and ceiling of nought, and on an
        unbudgeted run that is the whole answer. On a budgeted one it is not: a
        number was submitted, it simply does not band this tier and never will.
        """
        if placement is UNMEASURED and self.budgeted:
            return UNBANDED
        return placement

    @property
    def frame_placement(self) -> str:
        """Frames against the budget itself, which is a target and not a band.

        The budget is one number rather than a floor and a ceiling, so this is
        the one placement that is a comparison against a point. It is stated as
        the distance, in `frame_delta`, and the word here only says which side.
        """
        if not self.budgeted:
            return UNMEASURED
        if self.frame_actual < self.frame_budget:
            return "under the budget"
        if self.frame_actual > self.frame_budget:
            return "over the budget"
        return "on the budget"

    @property
    def frame_delta(self) -> int:
        """Frames made minus frames asked for. Negative is under."""
        return self.frame_actual - self.frame_budget if self.budgeted else 0

    @property
    def beat_placement(self) -> str:
        """Beats made against the beats the budget bought, for the whole piece.

        A point rather than a band, exactly like the frame total, because the
        allowance was one figure and not a floor and a ceiling. `UNMEASURED`
        where nothing bought beats — no budget, or a scope with no wave 5.
        """
        if not self.beats_expected:
            return UNMEASURED if not self.budgeted else UNCAPPED
        if self.beat_actual < self.beats_expected:
            return "under the allowance"
        if self.beat_actual > self.beats_expected:
            return "over the allowance"
        return "on the allowance"

    @property
    def beat_delta(self) -> int:
        """Beats made minus beats bought. Negative is under."""
        return self.beat_actual - self.beats_expected if self.beats_expected else 0

    # ---- the two derived figures ----------------------------------------

    @property
    def units_per_story_event(self) -> float | None:
        """Realised decomposition: how many units one `chr_` became. Was it ~4?"""
        return _ratio(self.unit_actual, self.chr_actual)

    @property
    def emphasis_rate(self) -> float | None:
        """Frames per unit minus one — how often a second picture was earned.

        Zero means the emphasis frame did not fire once. That is not a fault the
        machine can fix: choosing which moment deserves a second picture is
        `frame_agent`'s judgement and belongs to it. It is a fault that can be
        *seen*, and until this it could not be.
        """
        per_unit = _ratio(self.frame_actual, self.unit_actual)
        return None if per_unit is None else per_unit - 1.0

    @property
    def beats_per_scene(self) -> float | None:
        """What one wave-5 call actually spent, against what it was allowed.

        The one realised figure in this file that answers a cap rather than an
        expectation. Everything else the budget states is shape; this is the
        number an agent was handed and told to hold itself to.
        """
        return _ratio(self.beat_actual, self.wave4_actual)

    @property
    def frames_per_beat(self) -> float | None:
        """Pictures per beat — what `budget.py` models at 1 + EMPHASIS_SHARE.

        Not the same reading as `emphasis_rate`, and deliberately printed beside
        it. The budget's arithmetic hangs a frame off a BEAT; the pipeline hangs
        one off the `frame_unit`, which under the film scopes is `evt_`. Both are
        realised figures over the same run and they will not match while those two
        tiers are different objects.
        """
        return _ratio(self.frame_actual, self.beat_actual)

    @property
    def rows_per_story_event(self) -> float | None:
        """The grain the index actually held, against the grain it was asked for."""
        return _ratio(self.source_rows, self.chr_actual)

    # ---- rendering -------------------------------------------------------

    def to_dict(self) -> dict[str, Any]:
        return {
            "scope": self.scope,
            "unit_prefix": self.unit_prefix,
            "wave4_prefix": self.wave4_prefix,
            "wave5_prefix": self.wave5_prefix,
            "source_rows": self.source_rows,
            "budgeted": self.budgeted,
            "asked": {
                "frame_budget": self.frame_budget,
                "chr_floor": self.chr_floor,
                "chr_ceiling": self.chr_ceiling,
                "evt_floor": self.evt_floor,
                "evt_ceiling": self.evt_ceiling,
                "events_per_story_event": self.events_per_story_event,
                "beats_expected": self.beats_expected,
                "beats_allowed_per_scene": self.beats_allowed_per_scene,
            },
            "made": {
                "chr": self.chr_actual,
                "wave4": self.wave4_actual,
                "beat": self.beat_actual,
                "unit": self.unit_actual,
                "frame": self.frame_actual,
            },
            "placement": {
                "chr": self.chr_placement,
                "unit": self.unit_placement,
                "beat": self.beat_placement,
                "beat_delta": self.beat_delta,
                "frame": self.frame_placement,
                "frame_delta": self.frame_delta,
            },
            "realised": {
                "units_per_story_event": self.units_per_story_event,
                "beats_per_scene": self.beats_per_scene,
                "frames_per_beat": self.frames_per_beat,
                "emphasis_rate": self.emphasis_rate,
                "rows_per_story_event": self.rows_per_story_event,
            },
        }

    def lines(self) -> list[str]:
        """The landing as markdown, for `REPORT.md` and for a terminal.

        Markdown that reads as plain text on purpose: this is printed straight to
        a console after a run and embedded in the wave-8 report, and one
        rendering that serves both is one rendering that cannot disagree with
        itself.
        """
        unit = self.unit_prefix.rstrip("_")
        container = self.wave4_prefix.rstrip("_")
        beat = (self.wave5_prefix or "").rstrip("_")
        out = ["## The frame budget — what was asked, and what was made", ""]
        if not self.budgeted:
            out += [
                "- No frame budget was submitted with this run, so nothing was asked "
                "and nothing is measured against it. The counts and the realised "
                "rates below are still what this run produced.",
                "",
            ]
        else:
            out += [
                f"- Budget: **{self.frame_budget} frames**",
                f"- What it bought: **{self.beats_expected} beats** for the whole "
                f"piece, divided by the scenes wave 4 made and spent one scene at a "
                f"time. That per-scene share was the only cap on this run — nothing "
                f"banded `chr_` and nothing banded `{unit}_` for the piece.",
            ]
            out.append(self._allowance_line(container, beat))
            out.append("")
        out += [
            "| | asked | made | |",
            "|---|---|---|---|",
            f"| `chr_` | {self._asked(self.chr_floor, self.chr_ceiling)} | "
            f"{self.chr_actual} | {self.chr_placement} |",
            f"| `{container}_` | — | {self.wave4_actual} | "
            f"the divisor, never a target |",
        ]
        if beat:
            out.append(
                f"| `{beat}_` | {self.beats_expected or '—'} | {self.beat_actual} | "
                f"{self.beat_placement}"
                + (f" by {abs(self.beat_delta)}" if self.beat_delta else "")
                + " |"
            )
        out += [
            f"| `{unit}_` | {self._asked(self.evt_floor, self.evt_ceiling)} | "
            f"{self.unit_actual} | {self.unit_placement} |",
            f"| `frame_` | {self.frame_budget or '—'} | {self.frame_actual} | "
            f"{self.frame_placement}"
            + (f" by {abs(self.frame_delta)}" if self.frame_delta else "")
            + " |",
            "",
            "### What the run actually did",
            "",
            _rate_line(
                "Units per story event",
                self.units_per_story_event,
                f"one `chr_` became this many `{unit}_`. The arithmetic the budget "
                f"is built on assumes about {self.events_per_story_event or 4}.",
                f"no `chr_` was written, so there is nothing to have expanded into "
                f"`{unit}_`.",
            ),
        ]
        if beat:
            out += [
                _rate_line(
                    f"{beat.capitalize()}s per {container}",
                    self.beats_per_scene,
                    self._beats_per_scene_gloss(beat, container),
                    f"no `{container}_` was written, so there is nothing the "
                    f"`{beat}_` were a share of.",
                ),
                _rate_line(
                    f"Frames per {beat}",
                    self.frames_per_beat,
                    f"pictures per `{beat}_`. The budget's own arithmetic models "
                    f"this at about {1.0 + _EMPHASIS_SHARE:.2f} — one picture per "
                    f"`{beat}_` plus the share expected to earn a second. Read it "
                    f"beside the emphasis rate below rather than instead of it: "
                    f"this hangs a frame off a `{beat}_`, that one hangs a frame off "
                    f"a single `{unit}_`, and the two tiers are not the same object.",
                    f"no `{beat}_` was written, so nothing was drawn per `{beat}_`.",
                ),
            ]
        out += [
            _rate_line(
                "Emphasis rate",
                self.emphasis_rate,
                f"frames per `{unit}_` beyond the first, and the number "
                f"`EMPHASIS_SHARE` is a guess at. Zero is the finding, not a blank: "
                f"it says no moment in this piece was judged worth a second picture. "
                f"The constant assumes {_EMPHASIS_SHARE:.2f}; nothing has yet "
                f"measured it above nought, so this figure is what would correct it.",
                f"no `{unit}_` was written, so no moment could have earned a second "
                f"picture or failed to.",
            ),
            _rate_line(
                "Grain",
                self.rows_per_story_event,
                f"source rows per `chr_`, over {self.source_rows:,} rows.",
                "the source length or the index is missing here, so the grain this "
                "run actually held is not measured.",
            ),
            "",
            "_Nothing above was corrected. A count outside its band is reported and "
            "left exactly as the agents wrote it; no list was trimmed, no node merged "
            "and nothing renumbered to make a total come out._",
        ]
        return out

    def _allowance_line(self, container: str, beat: str) -> str:
        """The per-scene cap, restated with the divisor the run actually produced.

        Where the scope has no wave 5, or the budget bought no beats on it, the
        line says that rather than printing a share of nothing. A zero allowance
        rendered as a number reads as a cap of nothing rather than as no cap.
        """
        if not beat or not self.beats_expected:
            return (
                "- **This budget capped nothing on this scope.** Its arithmetic buys "
                "beats at wave 5 and this medium has none to buy, so no agent on this "
                "run was handed a number by it."
            )
        if self.wave4_actual <= 0 or self.beats_allowed_per_scene <= 0:
            return (
                f"- **The cap has no divisor on this run.** The budget bought "
                f"{self.beats_expected} {beat}s and wave 4 came back with no "
                f"`{container}_` to divide them by, so no wave-5 call was handed an "
                f"allowance and there is no per-`{container}_` figure to read."
            )
        return (
            f"- **The cap, with the divisor the run actually produced.** Wave 4 cut "
            f"**{self.wave4_actual} {container}s**, so the allowance each wave-5 call "
            f"was handed was **{self.beats_allowed_per_scene:.1f} {beat}s**. That is "
            f"the only number any agent on this run was told to hold itself to."
        )

    def _beats_per_scene_gloss(self, beat: str, container: str) -> str:
        """The realised spend, said against the allowance where there was one."""
        base = (
            f"`{beat}_` per `{container}_`, realised. This is the one figure in this "
            f"report that answers a cap rather than an expectation"
        )
        if self.beats_allowed_per_scene > 0:
            return (
                f"{base} — the allowance was "
                f"{self.beats_allowed_per_scene:.1f}, and this is what was spent."
            )
        return f"{base}, and on this run there was no cap for it to answer."

    @staticmethod
    def _asked(floor: int, ceiling: int) -> str:
        return f"{floor}–{ceiling}" if (floor or ceiling) else "—"


def _figure(value: float | None) -> str:
    """One derived rate, or the reason there is not one.

    "not computable" rather than a dash, because the reader of this line is
    checking a number against an expectation and an empty cell reads as a zero.
    """
    return "not computable" if value is None else f"{value:.2f}"


def _rate_line(label: str, value: float | None, gloss: str, absent: str) -> str:
    """One derived rate with the sentence that belongs to the case it is in.

    Two glosses rather than one, because the sentence that explains a figure is
    the wrong sentence when there is no figure. "0.00 — zero is the finding" is
    exactly right and "not computable — zero is the finding" says two opposite
    things in one line, which is how a reader ends up recording a rate of zero
    for a run that produced nothing to rate.
    """
    if value is None:
        return f"- {label}: not computable — {absent}"
    # A rate that rounds to nothing prints as `0.00` and never as `-0.00`. The
    # live run's emphasis rate is 377/378 - 1, which is a hair below zero and
    # renders with a minus sign that reads as a defect in this report rather
    # than as the fact it describes. The stored property keeps its sign; only
    # this line rounds, and it rounds to two places either way.
    shown = 0.0 if round(value, 2) == 0 else value
    return f"- {label}: **{shown:.2f}** — {gloss}"


def read(
    store: Any,
    *,
    policy: Any,
    source_rows: int = 0,
    scope: str | None = None,
) -> Landing:
    """Count what the run made and set it beside what the budget asked for.

    `store` is anything with the `nodes()` reading — a `Store` or the scoped view
    wave 8 packages through. `scope` filters the count; passing `None` counts
    every medium in the project, which is right for an unscoped package and wrong
    for a per-medium one, so the caller says which it is.

    Nothing here raises. It is a report about a finished run and a report that
    can itself fail is the defect it was written to find, so a store that cannot
    be read counts as nothing and says so through the zeroes rather than through
    an exception nobody catches.
    """
    budget: Budget | None = getattr(policy, "budget", None)
    scope_policy = getattr(policy, "scope", None)
    unit = getattr(scope_policy, "frame_unit", "evt") or "evt"
    unit_prefix = f"{unit}_"
    wave4 = getattr(scope_policy, "wave4_container", "scene") or "scene"
    wave5 = getattr(scope_policy, "wave5_container", None)

    def count(prefix: str) -> int:
        try:
            return len(registry(store, prefix, scope=scope))
        except Exception:  # noqa: BLE001 - a diagnostic never raises
            return 0

    wave4_actual = count(f"{wave4}_")
    # The allowance is derived against the scenes wave 4 ACTUALLY cut, which is
    # the same divisor the wave-5 call was handed at run time. Deriving it here
    # from a band or a prediction would report an allowance nobody was given.
    try:
        allowed = float(policy.beat_allowance(wave4_actual))
    except Exception:  # noqa: BLE001 - a diagnostic never raises
        allowed = 0.0
    # Beats bought is a figure about this scope's wave 5, so it is zero where the
    # budget buys none there. `budget.beats_total` is non-zero on every budgeted
    # run regardless of medium, and reporting "300 beats bought" against a comic
    # that authors panels would be a number nothing on the run was ever told.
    #
    # It is gated on the SCOPE and never on the scene count. A budgeted feature
    # that came back with no scenes at all still bought its beats — what it lacks
    # is a divisor, which is a different failure and is reported as one.
    try:
        buys_beats = bool(policy.allows_beat_budget())
    except Exception:  # noqa: BLE001 - a diagnostic never raises
        buys_beats = budget is not None and wave5 == "beat"
    beats_expected = budget.beats_total if (budget is not None and buys_beats) else 0

    return Landing(
        scope=getattr(scope_policy, "name", "") or "",
        unit_prefix=unit_prefix,
        wave4_prefix=f"{wave4}_",
        wave5_prefix=f"{wave5}_" if wave5 else "",
        source_rows=max(0, int(source_rows or 0)),
        frame_budget=budget.frame_budget if budget is not None else 0,
        # No band is passed at either tier, on purpose. See the field comments:
        # the budget caps one thing and it caps it per scene.
        events_per_story_event=(
            budget.events_per_story_event if budget is not None else 0
        ),
        beats_expected=beats_expected,
        beats_allowed_per_scene=allowed,
        chr_actual=count("chr_"),
        unit_actual=count(unit_prefix),
        frame_actual=count("frame_"),
        wave4_actual=wave4_actual,
        beat_actual=count(f"{wave5}_") if wave5 else 0,
    )
