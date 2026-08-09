"""Run policy: creative freedom x scope, resolved once for a run.

Two knobs, and neither of them is a token budget. Freedom says how far the
pipeline may travel from the source; scope says what medium is being made and
what one unit of it is. Both resolve to text an agent can act on while it is
writing, plus a floor and a ceiling on the containers a human authored.

What changed at v1.5, and why each change is load-bearing:

* **A band is never placed on a lens.** In v1 every phase had a floor and a
  ceiling. A ceiling on an index is a licence to drop — tell an indexer "at most
  three hundred events" and it stops at three hundred with the last third of the
  source unindexed and nothing able to tell, because a truncated index looks
  exactly like a finished one. Bands now govern **authored containers only**:
  scenes, beats, events, frames, pages, panels, movements, shots.
  :meth:`RunPolicy.band` raises on a lens namespace so this cannot be done by
  accident.
* **A unit of happening is not a unit of rendering, and the `frame` band is
  where that separation is stated as a number.** How much *happens* and how many
  *pictures it takes* are two different questions, and while `evt_` was both
  units at once only one of them was ever asked. Under the film scopes an event
  may take one to three frames — the wide that establishes it, the detail that
  carries it, the reaction that lands it — so the event count sets the floor on
  the frame count and three times the event count sets the ceiling. Under comic
  and trailer the unit and the frame are the same object rather than two things
  that happen to correspond: a `panel_` is one drawn image and a `cut_` is one
  shot, so those scopes band frames at 1–1 and mean it.
* **Scope reaches the index as a logic, not a limit.** `event_grain_directive`
  defines what one event *is* for this medium. Same source, different unit,
  complete coverage either way, and the count is a consequence rather than a
  target. There is deliberately no number anywhere in that text.
* **Scope decides which agents run at waves 4 and 5.** The trailer skipping wave
  5 is the point of the trailer: running a cut through beats would rebuild the
  chronology the cut exists to break.
* **Whether a narrated moment may be spoken is a vocabulary, not a flag.** It
  was a boolean — true for BALANCED and CREATIVE — and a boolean can only say
  *the source is quiet here*, which on a novelised source is true almost
  everywhere. A live BALANCED run read it that way and authored **568 lines
  against a source holding 413**. There are three answers, not two:
  :data:`AUTHOR_NARRATED` — never, where the story turns on it, freely — and
  BALANCED sits in the middle, which is the only place a boolean could not
  reach.
* **Nothing here measures adherence.** v1's scope scoring is deleted. A ceiling
  is held by prompting; code never trims a returned list and never scores one. An
  over-long list ships as written, which is the only version anybody can debug —
  `waves.runner` counts it once, to say in a note that it went past its ceiling,
  and that note changes nothing about what was stored.

Deliberately **not** here: sampling temperature. Freedom is an instruction, and
these agents follow instructions; turning it into randomness would blur the
directive rather than sharpen it.
"""

from __future__ import annotations

from dataclasses import dataclass, field

FREEDOM_KEYS = ("strict", "balanced", "creative")
SCOPE_KEYS = ("full-feature", "feature-length", "short-film", "comic", "trailer")

# May lines be written for a moment the source only narrated — and if so, which
# narrated moments? Three answers, because the middle one is a real position and
# not a softening of either end:
#
#   never                  nothing may be minted in `dlgx_`; stage the moment
#   where_the_story_turns  only where the story turns on something that has to
#                          be said — a refusal, a bargain, a confession, an
#                          order, a name spoken aloud for the first time
#   freely                 any narrated stretch that earns a scene, plus
#                          reactions nobody is described as giving
#
# The value is the rule, spelled out, so a call site cannot read it as a flag.
AUTHOR_NARRATED = ("never", "where_the_story_turns", "freely")

DEFAULT_FREEDOM = "balanced"
DEFAULT_SCOPE = "full-feature"

# Controlled vocabulary for a container's pace. Free prose cannot be compared
# beat to beat, and rhythm is the one thing that only reads as a comparison.
PACE_VOCABULARY = (
    "still",
    "suspended",
    "slow",
    "measured",
    "deliberate",
    "building",
    "quick",
    "urgent",
    "breakneck",
)

# Every namespace minted by a lens — waves 1, 2, 2.5, 3 and 3.5. None of these
# may carry a band, ever. A lens answers "what is in the source", and the honest
# size of that answer is however much is in the source.
LENS_NAMESPACES: frozenset[str] = frozenset(
    {
        # wave 1 — the ground
        "aes",
        "vis",
        "cul",
        "spc",
        # wave 2 — entities
        "cast",
        "age",
        "xtr",
        "crd",
        "loc",
        "subloc",
        "prop",
        "mode",
        # wave 2.5 — the dialogue vocabulary
        "dlg",
        "dlgx",
        # wave 3 — the six blind readings
        "chr",
        "lane",
        "rel",
        "fac",
        "nar",
        "ke",
        "cfl",
        "thm",
        "lore",
        # wave 3.5 — the cross-reading
        "arc",
        "vw",
        "mov",
        "state",
    }
)

# Callers say "scenes", "shots" or "evt_" for the same container. Folding those
# to one lookup key is normalising a key, not deciding anything about content —
# and a band asked for under a name the scope does not know must still raise
# rather than quietly resolve to something else.
_CONTAINER_ALIASES: dict[str, str] = {
    "scenes": "scene",
    "beats": "beat",
    "event": "evt",
    "events": "evt",
    "pages": "page",
    "panels": "panel",
    "cuts": "cut",
    "shot": "cut",
    "shots": "cut",
    "movements": "movement",
    "frames": "frame",
}

# How each banded container reads in a prompt.
#
# `frame` is deliberately absent. A frame is a picture *of* something, and the
# something changes with the medium, so a fixed label would be right for one
# scope and quietly wrong for two. `_band_label` builds it from the scope.
_BAND_LABELS: dict[str, str] = {
    "scene": "Scenes for the whole piece",
    "beat": "Beats in one scene",
    "evt": "Events on one beat",
    "panel": "Panels on one page",
    "movement": "Movements in the cut",
    "cut": "Shots in the whole cut",
}

# What one unit of each `frame_unit` is called in prose, for the frame band.
_FRAME_UNIT_NOUNS: dict[str, str] = {
    "evt": "event",
    "panel": "panel",
    "cut": "shot",
}


def _band_label(name: str, scope: "ScopePolicy") -> str:
    """How one band reads in the directive block."""
    if name == "frame":
        noun = _FRAME_UNIT_NOUNS.get(scope.frame_unit, scope.frame_unit)
        return f"Frames on one {noun}"
    return _BAND_LABELS.get(name, name)


# Which container each branch agent authors. Derived rather than declared so the
# agent name and the band key cannot drift apart.
_CONTAINER_FOR_AGENT: dict[str, str] = {
    "scene_agent": "scene",
    "page_agent": "page",
    "cuts_agent": "cut",
    "beat_agent": "beat",
    "panel_agent": "panel",
}

# Appended to every `event_grain_directive`. The grain failure that is hardest to
# see drops nothing: the agent fine-grains the exciting stretches and coarse-grains
# the quiet ones, coverage stays complete, and the piece is silently reweighted so
# every downstream selection treats the quiet third as minor.
_GRAIN_RULE = (
    " Apply this one unit to the whole source, end to end. A quiet stretch indexed "
    "coarsely and a loud one indexed finely is not compression, it is a distortion "
    "of what the story spends its time on. There is no ceiling on how many events "
    "result; the total is a consequence of the unit, never a target, and nothing "
    "downstream compares it to anything."
)


@dataclass(frozen=True)
class Band:
    """A floor and a ceiling on one authored container.

    The ceiling is held by prompting, and by prompting alone. It used to be held
    partly by the wave runner's continuation loop declining to ask for more, and
    that loop is gone — every agent now gets one call per target, so there is no
    second ask to withhold. What the runner does instead is *record* a container
    that came back over its band. **Nothing truncates output.** Trimming would
    produce a graph nobody authored and nobody can debug.
    """

    floor: int
    ceiling: int


# The second half of `directive()`, one entry per `AUTHOR_NARRATED` value.
#
# One judgment read from two directions, and a tier taught either end alone
# produces the other's failure:
#
#   FLOOR    a narrated source is not a silent film; a story's turns must be
#            speakable — the omission that produced a 43-panel comic with two
#            lines in it, both captions
#   CEILING  narration is not by itself a gap; most of a story is not turns —
#            the omission that produced 568 authored lines against a source of
#            413, under a tier meant to texture a source rather than replace it
#
# `where_the_story_turns` states both, in the same breath, and neither half may
# be deleted from it. `freely` states the floor and deliberately carries no
# ceiling: reaching that volume is what CREATIVE is for, and it is the only tier
# that may. Do not "fix" it by adding one.
_NARRATED_DIRECTIVES: dict[str, str] = {
    "never": (
        "Writing the dialogue that moment implies: **forbidden** — leave the "
        "moment unspoken and stage it. Nothing may be minted in `dlgx_` on this "
        "tier, and a run of this tier is read for violations by checking that "
        "namespace is empty."
    ),
    "where_the_story_turns": (
        "Writing the dialogue that moment implies: **allowed where the story "
        "turns on it, and there only.** The trigger is story necessity, never "
        "the form the source happens to be written in — ask of every narrated "
        "stretch *does the story turn on something that has to be SAID here?* "
        "Where it does — a refusal, a bargain, a confession, an order, a name "
        "spoken aloud for the first time — the piece loses the beat if nobody "
        "speaks, and a scene the source narrates in prose is a scene whose "
        "dialogue has not been written down yet, not a scene that is silent: "
        "write it. Where it does not — travel, company, work, weather, two "
        "people simply being somewhere together — narration is not by itself a "
        "gap and **silence is a legitimate finished state**: write nothing. "
        "Most of a story is not turns, so expect to author a small fraction of "
        "what `dlg_` already holds; authoring more lines than the source "
        "contains is reading narration as absence. This is not covered by the "
        "rule above — there is no exchange to add to, so nothing here is an "
        "addition. A line you author is a new id in the `dlgx_` namespace, "
        "never an edit to a `dlg_`."
    ),
    "freely": (
        "Writing the dialogue that moment implies: **allowed, and not only "
        "where the story turns on it.** Where the story does turn on something "
        "that has to be said, write it — a scene the source narrates in prose "
        "is a scene whose dialogue has not been written down yet, not a scene "
        "that is silent. Beyond that, this tier may give any other narrated "
        "stretch its exchange where the exchange earns a scene, and may author "
        "a reaction nobody is described as giving. This is the tier that "
        "reaches that volume, deliberately, and it is the only one that does. "
        "This is not covered by the rule above — there is no exchange to add "
        "to, so nothing here is an addition. A line you author is a new id in "
        "the `dlgx_` namespace, never an edit to a `dlg_`."
    ),
}


@dataclass(frozen=True)
class DialoguePolicy:
    """Five answers to two questions, because neither is a single flag.

    Four of them — `add`, `reword`, `add_reactions`, `fidelity` — are columns of
    one question: given an exchange the source already wrote down, what may be
    done to it. BALANCED may reword a line for delivery and must not invent one,
    and collapsing those into a single flag loses the distinction that matters
    most.

    The fifth answers a different question about a different situation, so it is
    a field beside that matrix rather than a column inside it: given a moment the
    source only *narrated*, may lines be written for it, and for which moments.
    That one is a vocabulary and not a flag either — see `AUTHOR_NARRATED`.
    """

    add: bool
    reword: bool
    add_reactions: bool
    fidelity: str
    # The second situation entirely: the source narrates a moment and supplies no
    # lines for it. Not covered by `add`, because there is no exchange to add to.
    #
    # This was `author_when_source_is_silent: bool`, and the boolean is what went
    # wrong. True said *the source is quiet here, so write* — and on a novelised
    # teleplay the source is quiet almost everywhere, so BALANCED authored 568
    # lines against a source holding 413. BALANCED does not sit at either end: it
    # writes where the STORY requires the words and nowhere else, and that is a
    # third value rather than a softer reading of the second.
    author_narrated: str = "where_the_story_turns"

    def __post_init__(self) -> None:
        # A typo here would silently fall through to a directive nobody wrote,
        # which is the one failure this vocabulary exists to make impossible.
        if self.author_narrated not in _NARRATED_DIRECTIVES:
            raise ValueError(
                f"unknown author_narrated {self.author_narrated!r}; expected one "
                f"of {', '.join(AUTHOR_NARRATED)}"
            )

    def matrix(self) -> str:
        """The four permissions as one readable line."""

        def yn(flag: bool) -> str:
            return "yes" if flag else "**no**"

        return (
            f"add new lines: {yn(self.add)} · "
            f"reword existing lines: {yn(self.reword)} · "
            f"add reaction lines: {yn(self.add_reactions)} · "
            f"fidelity: {self.fidelity}"
        )

    def directive(self) -> str:
        """Both permissions, each with the case it governs attached.

        These used to be printed as bare absolutes two sections apart: "add new
        lines: **no**" under dialogue and "authoring dialogue: allowed" under
        invention. On a source that is pure prose that reads as a flat
        contradiction, and a model resolving a contradiction takes the bolded
        prohibition — which is how a forty-three panel comic came back with two
        lines in it, both of them captions. Naming the case is the whole fix.

        The second half then had to name its case too, and for a while it did
        not: *allowed* with nothing but *the source supplies no lines* in front
        of it is a permission over almost the whole of a narrated source, which
        is how BALANCED came back with 568 authored lines against 413 real ones.
        So the case attached to each value now says which narrated moments, and
        the middle value says *only the ones the story turns on*.
        """
        return "\n".join(
            [
                "**Where the source supplies the lines** — an exchange already "
                "written, quoted or transcribed, and now carried as `dlg_` ids:",
                f"- {self.matrix()}",
                "",
                "**Where the source supplies no lines at all** — a moment given as "
                "narration, summary or synopsis:",
                f"- {_NARRATED_DIRECTIVES[self.author_narrated]}",
            ]
        )


@dataclass(frozen=True)
class FreedomPolicy:
    """How far this run may travel from the source.

    Every tier's prose sounds reasonable *while it is going wrong*, so each one
    declares its own characteristic drift and how to block it. Describing the
    way this will fail is a stronger guardrail than a list of what is permitted,
    and it is the single most transferable idea the system produced.
    """

    tier: str
    density_multiplier: float
    may_invent_entities: bool
    dialogue: DialoguePolicy
    source_authority: str
    failure_mode: str
    prevention: str
    directive: str
    # Atmosphere is a separate permission from entities: a strict run may not
    # invent a lantern, and may not invent the weather either. `atmosphere_agent`
    # at wave 7 is the consumer.
    may_invent_atmosphere: bool = True

    @property
    def label(self) -> str:
        return self.tier.upper()


@dataclass(frozen=True)
class ScopePolicy:
    """What medium is being made, and what one unit of it is.

    Structural, never a token count — a token count is not a decision an agent
    can make while writing one page.
    """

    name: str
    act_shape: tuple[str, ...]
    # The wave-3 input to chrono_agent. A LOGIC, NEVER A LIMIT: it defines what
    # one event is and says nothing about how many there may be.
    event_grain_directive: str
    # What has_more means here. "Prefer over-segmentation" is right for a feature
    # and contradicts a trailer, which selects rather than covers.
    segmentation_directive: str
    # "Block every spoken line" is right for a feature and wrong for a trailer,
    # where a line is a stinger.
    dialogue_directive: str
    # Rhythm, which density alone does not produce. Uniform pacing is the
    # characteristic failure of every scope.
    pacing_rule: str
    # The rule whose whole job is to stop compression becoming truncation.
    coverage_rule: str
    wave4_agent: str
    # None for the trailer, and deliberately: running a cut through beats would
    # rebuild the chronology the cut exists to break.
    wave5_agent: str | None
    # The container one frame is a picture *of* — what wave 6 fans out over.
    #
    # It is not "the container that becomes exactly one rendered frame", which is
    # what this said while `evt_` was both units at once. Under the film scopes an
    # `evt_` may take up to three frames and the `frame` band says so; under comic
    # and trailer the unit and the picture are the same object and the band is
    # 1–1. Read the two together: this names the unit, `bands["frame"]` says how
    # many pictures one of them gets.
    frame_unit: str
    # Authored containers only. A lens never appears here.
    bands: dict[str, Band]

    # --- everything below is additive to the contract and carries a default, so
    # --- a construction written from the contract alone still works.

    medium: str = ""
    structure_directive: str = ""
    coverage_mode: str = ""
    pacing_shape: str = ""
    # Floor lifted by source size, per hundred fixed-width rows, per container.
    # Only the wave-4 container of a film scope takes one: a long manuscript needs
    # more scenes, and nothing else in the shape answers to length.
    floor_per_100_rows: dict[str, float] = field(default_factory=dict)
    # Role prompt overlays live in agent_prompts/scope/<key>/<role_file>.
    prompt_overlay_dir: str = ""

    @property
    def label(self) -> str:
        return self.name.upper()

    @property
    def wave4_container(self) -> str:
        """The container name the wave-4 agent authors."""
        return _CONTAINER_FOR_AGENT[self.wave4_agent]

    @property
    def wave5_container(self) -> str | None:
        """The container name the wave-5 agent authors, or None where it is skipped."""
        if self.wave5_agent is None:
            return None
        return _CONTAINER_FOR_AGENT[self.wave5_agent]

    def overlay_dir(self) -> str:
        """Directory under `agent_prompts/scope/` holding this scope's overlays."""
        return self.prompt_overlay_dir or self.name


@dataclass(frozen=True)
class RunPolicy:
    """Resolved freedom x scope for one run."""

    freedom: FreedomPolicy
    scope: ScopePolicy
    project: str = ""
    run: str = ""

    # ---- the one gate the tier holds -----------------------------------

    def runs_freedom_gated(self) -> bool:
        """Whether a freedom-gated wave is called at all on this run.

        False under STRICT, True otherwise. **A freedom-gated wave is not
        called** — not called and returning nothing. Wave 3.2 (`dlgx_agent`) is
        the only gated wave in the system, and the emptiness of `dlgx_` is how a
        STRICT run is checked: an agent that ran and chose to emit nothing is
        indistinguishable from one that ran and drifted, so the check only works
        if no call was made.

        This is the only place in the codebase where the tier decides whether a
        **call** happens. Everywhere else the tier is a directive in segment 7
        and the agent decides what to do with it — including which narrated
        stretches an authored line is owed to, which `dlgx_agent` decides per
        stretch of source rather than per run. `DialoguePolicy.author_narrated`
        states the tier's answer to *which ones*; it does not sort the stretches,
        and nothing in this module reads a source.
        """
        return self.freedom.tier != "strict"

    # ---- bands ---------------------------------------------------------

    def band(self, container: str, *, source_rows: int) -> Band:
        """The floor and ceiling on one authored container.

        Raises ValueError for a lens namespace. That is the whole reason this is
        a method and not a dict lookup: a band on `chr_` or `dlg_` or `rel_` is a
        licence to drop, and the failure is invisible afterwards because a
        truncated index is well-formed. It has to be impossible to ask for.

        Raises ValueError for a container this scope does not band, too. Filling
        in a default band would be code deciding how big a thing should be.
        """
        key = _container_key(container)
        if key in LENS_NAMESPACES:
            raise ValueError(
                f"no band may be placed on {container!r}: `{key}_` is a lens "
                "namespace. Bands govern authored containers only — a ceiling on "
                "an index is a licence to drop, and a truncated index looks "
                "exactly like a finished one."
            )
        base = self.scope.bands.get(key)
        if base is None:
            declared = ", ".join(sorted(self.scope.bands)) or "nothing"
            raise ValueError(
                f"scope {self.scope.name!r} declares no band for {container!r}; "
                f"it bands {declared}. Nothing here invents one."
            )
        if key == "movement":
            # The act shape names every movement the piece needs, so its length is
            # the floor — a cut missing one has skipped a job — and the headroom is
            # for a movement that repeats because two consecutive runs share it.
            # Freedom does not scale this: the act shape is the form, not the
            # density.
            return base

        if key == "frame":
            # Freedom does not scale this one either, and for a different reason.
            # Three is not a density setting, it is where a threshold in the craft
            # sits: past three pictures of one moment the agent has stopped
            # choosing which picture the moment needs and started sampling it,
            # which is `frame_agent`'s already-named characteristic failure. A
            # CREATIVE run is licensed to make more happen, never to sample; a
            # ceiling of four under CREATIVE would let the band and the failure
            # mode contradict each other, and they are supposed to say the same
            # thing from two directions.
            #
            # It also has to hold the 1–1 scopes exactly. A `panel_` is one drawn
            # image and a `cut_` is one shot — an identity, not a range — and no
            # multiplier should be in a position to turn either into two.
            return base

        mult = self.freedom.density_multiplier
        ceiling = max(1, round(base.ceiling * mult))
        rate = self.scope.floor_per_100_rows.get(key, 0.0)
        by_source = round(max(0, source_rows) * rate / 100.0) if rate else 0
        floor = max(1, round(max(base.floor, by_source) * mult))
        # Source size raises the floor, never the ceiling. A trailer cut from a
        # nine-hundred-page novel is still a trailer, so the floor is clamped to
        # the ceiling and never the reverse.
        return Band(floor=min(floor, ceiling), ceiling=ceiling)

    def bands(self, *, source_rows: int) -> dict[str, Band]:
        """Every band this scope declares, resolved, in declaration order."""
        return {
            name: self.band(name, source_rows=source_rows) for name in self.scope.bands
        }

    # ---- positional pacing ---------------------------------------------

    def position_brief(self, index: int, total: int) -> str:
        """The pacing contract for one item of a wave-5 fan-out.

        Wave 5 runs one call per container, in parallel, so a call has no idea
        whether it is writing the hook or the button unless it is told. Without
        this every container independently runs the same small arc and the piece
        as a whole never accelerates — which is not a band failure, because a run
        can sit perfectly inside every band and still be a flat line.
        """
        shape = self.scope.act_shape
        briefs = _MOVEMENT_BRIEFS.get(self.scope.name)
        if not shape or total <= 0 or not briefs:
            return ""
        slot = min(len(shape) - 1, int(index * len(shape) / max(1, total)))
        pace, doing, per_unit = briefs[min(slot, len(briefs) - 1)]
        unit = self.scope.wave4_container
        atom = self.scope.wave5_container or self.scope.frame_unit
        return (
            "## POSITION IN THE PIECE (binding — this is what makes the whole thing move)\n"
            f"This is {unit} {index + 1} of {total}: the **{shape[slot]}** movement of "
            f"{' → '.join(shape)}.\n"
            f"- What this movement does: {doing}\n"
            f"- Pace here: **{pace}** — relative to the rest of the piece, not to "
            f"this {unit} alone.\n"
            f"- Rough density here: **~{per_unit}** per {atom}.\n"
            f"Do not run a self-contained arc inside this {unit}. Your output is a "
            "segment of one larger rhythm; a segment that starts slow and ends fast "
            "regardless of where it sits flattens the piece, because every other "
            "segment is doing the same thing.\n"
        )

    # ---- prompt surface ------------------------------------------------

    def _frame_cost_line(self, frames: Band | None) -> str:
        """Where cost is decided, said in the terms this medium actually uses.

        This line used to read *each one becomes exactly one rendered frame*, and
        under film that is now false. What survives the correction is the part
        that was doing the work: the `frame_unit` is still the lever, because
        every one of them buys pictures. It is no longer the count of them.
        """
        unit = f"`{self.scope.frame_unit}_`"
        if frames is None or frames.ceiling <= 1:
            return (
                f"- The {unit} is the expensive unit: each one is exactly one "
                "rendered picture, so counting them counts the pictures. Spend them "
                "on moments that earn one."
            )
        return (
            f"- The {unit} is the expensive unit, and it is not the same thing as a "
            f"frame. Each one buys **at least one** rendered frame downstream and at "
            f"most {frames.ceiling}, because a single moment can genuinely need the "
            "wide that establishes it, the detail that carries it and the reaction "
            "that lands it. Your count is the floor on the picture count, never the "
            "picture count itself. Spend them on moments that earn a picture."
        )

    def directive_block(self, *, source_rows: int = 0) -> str:
        """The RESOLVED RUN POLICY text, injected as part of segment 7.

        The agent sees the numbers it is being held to rather than a token budget
        it cannot reason about mid-scene. `source_rows` defaults to zero so the
        contract's no-argument call resolves the freedom-scaled bands; passing the
        real row count also applies the source-size lift on the floor.
        """
        freedom = self.freedom
        scope = self.scope
        resolved = self.bands(source_rows=source_rows)

        lines: list[str] = [
            "# RESOLVED RUN POLICY (binding)",
            "",
            f"- Creative freedom: **{freedom.label}** — {freedom.directive}",
            f"- Scope: **{scope.label}**"
            + (f" ({scope.medium})" if scope.medium else "")
            + (f" — {scope.structure_directive}" if scope.structure_directive else ""),
            f"- Act shape: {' → '.join(scope.act_shape)}",
        ]
        if scope.coverage_mode:
            lines.append(f"- Coverage mode: {scope.coverage_mode}")
        lines += [
            f"- Source authority: {freedom.source_authority}",
            "",
            "## Density band (a contract you hold yourself to, not a token budget)",
        ]
        for name, band in resolved.items():
            lines.append(
                f"- {_band_label(name, scope)}: **{band.floor}–{band.ceiling}**"
            )
        lines += [
            "- Below the floor the piece is under-built; above the ceiling it stops "
            "being this scope and becomes a different medium.",
            "- **Count before you close the JSON.** If a list is over its ceiling, "
            "merge or cut until it fits — do not hand back an over-long list "
            "expecting it to be trimmed for you. Nothing downstream deletes your "
            "work and nothing counts it for you; an over-long list ships exactly as "
            "you wrote it, with your name on it.",
            self._frame_cost_line(resolved.get("frame")),
            "- The band is the density contract. Do not trade it for brevity, and do "
            "not exceed it to seem thorough.",
            "",
            "## The band governs authored containers only",
            "- Nothing above is a band on a reading. If your output is an index, an "
            "extract or a registry of what the source contains, **you have no "
            "ceiling**: continue until the source is covered and then say you are "
            "done. A ceiling on an index is a licence to drop, and a truncated index "
            "looks exactly like a finished one.",
            "",
            "## The unit of the index (chrono_agent's grain — a logic, never a limit)",
            f"- {scope.event_grain_directive}",
            "",
            "## Coverage vs density (do not confuse them)",
            f"- {scope.coverage_rule}",
            "",
            "## Segmentation — what has_more means here",
            f"- {scope.segmentation_directive}",
            "",
            "## Pacing (rhythm is not produced by density)",
        ]
        if scope.pacing_shape:
            lines.append(f"- Shape: **{scope.pacing_shape}**")
        lines += [
            f"- {scope.pacing_rule}",
            f"- Use this vocabulary for pace: {', '.join(PACE_VOCABULARY)}. One term, "
            "optionally with a short qualifier.",
            "- **The characteristic failure is uniformity.** A run can sit perfectly "
            "inside every band and still be a flat line. If everything you write "
            "carries the same pace and the same density, vary both on purpose.",
            "",
            "## How this freedom tier goes wrong",
            f"- Failure mode: {freedom.failure_mode}",
            f"- Prevention: {freedom.prevention}",
            "",
            "## Dialogue policy for this tier",
            freedom.dialogue.directive(),
            "",
            "## Dialogue coverage for this scope",
            f"- {scope.dialogue_directive}",
            "",
            "## Invention permissions",
            "- New cast / locations / props / factions: "
            f"**{'allowed' if freedom.may_invent_entities else 'forbidden'}**",
            "- Authoring atmosphere not evidenced in source: "
            + (
                "**allowed**"
                if freedom.may_invent_atmosphere
                else "**forbidden — infer only from source evidence**"
            ),
        ]
        return "\n".join(lines)


# Pace, job and rough density for each movement of the act shape, slowest term
# first. Only the scopes whose whole point is a rhythm carry one — a feature's
# rhythm is a property of its acts, not of one scene's position in them.
_MOVEMENT_BRIEFS: dict[str, tuple[tuple[str, str, int], ...]] = {
    "trailer": (
        ("still / slow", "hold one arresting image and let it sit — do not cut yet", 1),
        ("measured / deliberate", "state the world and the want; still mostly single images", 1),
        (
            "building / quick / urgent",
            "COMPRESS: stack images, more than one per moment, cut faster each time",
            3,
        ),
        ("suspended / still", "hard stop — one final image in the silence after the fastest run", 1),
    ),
    "short-film": (
        ("still / slow", "establish the center and let it breathe", 2),
        ("measured / building", "apply pressure without releasing it", 3),
        (
            "quick / urgent",
            "THE TURN — this is where the rhythm breaks; run faster than anything around it",
            4,
        ),
        ("suspended / still", "residue: hold, do not tidy up", 2),
    ),
    "comic": (
        ("measured", "cold open — establish the page rhythm", 3),
        ("building", "rising sequence; vary panel counts page to page", 5),
        ("quick / urgent", "the page-turn reveal lands here", 7),
        ("suspended", "cliffhanger — end on the held panel", 3),
    ),
}


FREEDOMS: dict[str, FreedomPolicy] = {
    "strict": FreedomPolicy(
        tier="strict",
        density_multiplier=0.8,
        may_invent_entities=False,
        may_invent_atmosphere=False,
        source_authority="source is law — the graph extends it, never replaces it",
        directive=(
            "map the source completely and invent nothing beyond the staging detail "
            "a shot physically requires"
        ),
        failure_mode=(
            "drift through 'helpful' additions — connective tissue, paraphrase and "
            "interpretive rewrite that each look like an improvement"
        ),
        prevention=(
            "block any new beat, new entity or reworded line; if it is not in the "
            "source, the only thing you may add is the staging a shot physically needs"
        ),
        dialogue=DialoguePolicy(
            add=False,
            reword=False,
            add_reactions=False,
            fidelity="word-for-word; zero improvisation",
            author_narrated="never",
        ),
    ),
    "balanced": FreedomPolicy(
        tier="balanced",
        density_multiplier=1.0,
        may_invent_entities=True,
        may_invent_atmosphere=True,
        source_authority="source is scaffolding — expand around it without contradicting it",
        directive=(
            "enlarge the source into a fully stageable piece: connective tissue, "
            "motivation, environmental business, and the emotional turns the source implies"
        ),
        failure_mode=(
            "dialogue and incident start drifting under the excuse of making it feel "
            "natural, until the piece is quietly a different story told in the same order"
        ),
        prevention=(
            "expansion may add texture around the source's spine — motivation, business, "
            "transitions — but never a new plot turn, and rewording must preserve exact "
            "meaning and character voice"
        ),
        dialogue=DialoguePolicy(
            add=False,
            reword=True,
            add_reactions=False,
            fidelity="light rewording for delivery only; exact meaning must hold",
            author_narrated="where_the_story_turns",
        ),
    ),
    "creative": FreedomPolicy(
        tier="creative",
        density_multiplier=1.3,
        may_invent_entities=True,
        may_invent_atmosphere=True,
        source_authority="source is a seed — you own the resulting work",
        directive=(
            "construct the complete work from the seed: premise, conflict, escalation, "
            "climax, resolution, and the set-pieces that carry them"
        ),
        failure_mode=(
            "the piece balloons into a different arc and a different ending; invented "
            "subplots pull focus off the spine the seed actually carries"
        ),
        prevention=(
            "lock the core emotional arc and the final outcome first, then let everything "
            "else expand around them; every addition must reinforce that arc, not extend it"
        ),
        dialogue=DialoguePolicy(
            add=True,
            reword=True,
            add_reactions=True,
            fidelity="free to author, but voice and the ending stay fixed",
            author_narrated="freely",
        ),
    ),
}


SCOPES: dict[str, ScopePolicy] = {
    "full-feature": ScopePolicy(
        name="full-feature",
        medium="feature film, exhaustive coverage",
        act_shape=("setup", "confrontation", "escalation", "climax", "resolution"),
        event_grain_directive=(
            "One event is any discrete change of state. If two things could be shown "
            "in different shots, they are two events — prefer the finer reading."
            + _GRAIN_RULE
        ),
        segmentation_directive=(
            "Prefer over-segmentation: every distinct movement gets its own container. "
            "Set has_more=true while source material remains unsegmented."
        ),
        dialogue_directive=(
            "Every spoken line is placed, by speaker, on the container that delivers it. "
            "Cite `dlg_` ids; never reproduce the line."
        ),
        pacing_rule=(
            "Pace varies within every scene and across acts. A run of beats that all "
            "carry the same pace is a failed sequence, not a steady one."
        ),
        coverage_rule=(
            "The band compresses density, never chronology. Cover the source from its "
            "beginning to its ending regardless of how tight the band is."
        ),
        wave4_agent="scene_agent",
        wave5_agent="beat_agent",
        frame_unit="evt",
        bands={
            "scene": Band(floor=16, ceiling=120),
            "beat": Band(floor=5, ceiling=20),
            "evt": Band(floor=2, ceiling=6),
            # An event is what happens; a frame is a picture of it. Exhaustive
            # coverage is the whole point of this scope, so the moments that want
            # a wide, a detail and a reaction should get all three.
            "frame": Band(floor=1, ceiling=3),
        },
        floor_per_100_rows={"scene": 2.0},
        coverage_mode="exhaustive — atomize every movement the source contains",
        structure_directive=(
            "every movement of the source becomes its own container; chapters never "
            "collapse into a single scene"
        ),
        pacing_shape="wave — each act builds and releases, with the largest build before the climax",
    ),
    "feature-length": ScopePolicy(
        name="feature-length",
        medium="feature film, shooting-schedule discipline",
        act_shape=("setup", "confrontation", "escalation", "climax", "resolution"),
        event_grain_directive=(
            "One event is a change that advances a thread or discloses something. "
            "Incidental business folds into the event it accompanies." + _GRAIN_RULE
        ),
        segmentation_directive=(
            "Segment by what carries the arc, not by everything the source contains. "
            "Fold a movement into a neighbour when it would not earn its own scene. "
            "Set has_more=true only while arc-bearing scenes are still missing."
        ),
        dialogue_directive=(
            "Every spoken line is placed, by speaker, on the container that delivers it. "
            "Cite `dlg_` ids; never reproduce the line."
        ),
        pacing_rule=(
            "Contrast is what makes a feature readable: quiet before the set-piece, "
            "stillness after it. Uniform pace across a scene is a flat scene."
        ),
        coverage_rule=(
            "The band compresses density, never chronology. Every act still reaches the "
            "screen; you choose what earns a scene, not whether the story finishes."
        ),
        wave4_agent="scene_agent",
        wave5_agent="beat_agent",
        frame_unit="evt",
        bands={
            "scene": Band(floor=24, ceiling=70),
            "beat": Band(floor=5, ceiling=14),
            "evt": Band(floor=2, ceiling=5),
            # Schedulable discipline reaches coverage rather than the number: a
            # unit still shoots the master, the insert and the reaction on the
            # moment that needs them, and most moments need one picture.
            "frame": Band(floor=1, ceiling=3),
        },
        floor_per_100_rows={"scene": 1.4},
        coverage_mode="structured — full arc at a schedulable size",
        structure_directive=(
            "a complete three-act feature that a unit could actually schedule: full "
            "arcs, supporting cast, set-pieces, and no summary-only scenes"
        ),
        pacing_shape="wave — three acts, each with its own build and release",
    ),
    "short-film": ScopePolicy(
        name="short-film",
        medium="short film, radical concentration",
        act_shape=("center established", "pressure", "turn", "residue"),
        event_grain_directive=(
            "One event is a change that bears on the centre. Everything else folds up "
            "into the event it serves." + _GRAIN_RULE
        ),
        segmentation_directive=(
            "Prefer fewer containers with more inside them. Do not build connective scenes; "
            "cut the bridge and trust the audience across the gap. "
            "Set has_more=true only while the center is not yet fully realised."
        ),
        dialogue_directive=(
            "Every spoken line is placed, by speaker, on the container that delivers it. "
            "Cite `dlg_` ids; never reproduce the line."
        ),
        pacing_rule=(
            "A short earns its turn by holding still and then breaking. Spend at least one "
            "beat on genuine stillness and let one moment run faster than the rest. If "
            "every beat moves at the same speed, the turn has nothing to land against."
        ),
        coverage_rule=(
            "The band compresses density, never the arc. The short still begins, turns "
            "and ends — compression is achieved by cutting bridges, never by stopping early."
        ),
        wave4_agent="scene_agent",
        wave5_agent="beat_agent",
        frame_unit="evt",
        bands={
            "scene": Band(floor=6, ceiling=18),
            "beat": Band(floor=4, ceiling=10),
            "evt": Band(floor=2, ceiling=4),
            # A short has fewer events than any other film scope and leans hardest
            # on how each one is shown, so the headroom matters most here. It is
            # still headroom: the economy is in what happens, not in refusing a
            # moment its second picture.
            "frame": Band(floor=1, ceiling=3),
        },
        floor_per_100_rows={"scene": 0.6},
        coverage_mode="concentrated — one potent center, realised fully",
        structure_directive=(
            "take a single potent center — an idea, a relationship, an image — and "
            "realise it through extreme economy; every beat serves that center or is cut"
        ),
        pacing_shape=(
            "contrast — held stillness against sudden compression; the turn is where the "
            "rhythm breaks"
        ),
    ),
    "comic": ScopePolicy(
        name="comic",
        medium="comic book — the page is the unit of composition, the panel is the moment",
        act_shape=("cold open", "rising sequence", "page-turn reveal", "cliffhanger"),
        event_grain_directive=(
            "One event is a moment a single panel could hold. Prefer moments with a "
            "legible picture." + _GRAIN_RULE
        ),
        segmentation_directive=(
            "Segment into pages. Each page is composed as a whole and ends on a turn. "
            "Set has_more=true while the issue still has pages to run."
        ),
        dialogue_directive=(
            "Place every spoken line by speaker, with a lettering style on each "
            "(balloon | caption | thought | whisper | burst | off_panel). Cite `dlg_` ids; "
            "never reproduce the line. Respect the balloon budget of a page: if the lines "
            "will not fit, that is another page."
        ),
        pacing_rule=(
            "Vary panels per page deliberately: a splash is one, a grid is nine. Pages of "
            "identical panel count read as a storyboard, not a comic."
        ),
        coverage_rule=(
            "The band compresses density, never chronology. The issue runs from its cold "
            "open to its cliffhanger, and it is as long as what it has to say."
        ),
        wave4_agent="page_agent",
        wave5_agent="panel_agent",
        frame_unit="panel",
        # There is deliberately no `page` band.
        #
        # One existed, built around a declared page count of twenty-two — what gets
        # printed and bound — running eighteen to thirty-three around it. Two live
        # runs show why a page budget is the wrong instrument, and they fail in
        # opposite directions. A fifty-two line pitch was held to the floor, told a
        # complete story well under it, and reached the floor by replaying five pages
        # of its own middle. A four-hundred-and-seventy-nine line script was held to
        # the ceiling and dropped three hundred and fifty-six of its lines to stay
        # inside it — reported, re-asked four times, and unfixable, because those
        # lines do not go into that many pages at any believable balloon density.
        # Padding and dropping were both the *compliant* answer rather than a lapse.
        #
        # Both are one fault: a number taken from the format deciding a question only
        # the story can answer. An issue is as long as what it has to say. What is
        # banded is the panel, which is the density decision a page actually makes.
        #
        # The frame band is 1–1 and that is an identity rather than a budget. A
        # panel *is* the drawn image; there is no gap between the moment and the
        # picture for a second frame to sit in. Where a comic wants the wide, the
        # detail and the reaction it draws three panels, and the panel band is
        # already the place that decision is made.
        bands={
            "panel": Band(floor=3, ceiling=7),
            "frame": Band(floor=1, ceiling=1),
        },
        coverage_mode="paged — panel-legible moments with deliberate page turns",
        structure_directive=(
            "compose in pages: a page is authored whole — panel count, panel size and "
            "the turn are one decision — ending on a turn worth turning the page for"
        ),
        pacing_shape="page rhythm — panel count per page varies; the turn lands on the page break",
    ),
    "trailer": ScopePolicy(
        name="trailer",
        medium="trailer cut — impact per shot, no resolution",
        act_shape=("hook", "promise", "escalation", "button"),
        event_grain_directive=(
            "One event is an image worth showing out of context. Read the whole source "
            "at this unit and index what could be a shot; a moment that could not be a "
            "shot simply does not form an event here, and selection proper happens later, "
            "in the cut." + _GRAIN_RULE
        ),
        segmentation_directive=(
            "SELECT, do not cover. Segment by the movements of the cut — hook, promise, "
            "escalation, button — never by the source's chapters, and never to represent "
            "material just because it exists. has_more=true means another trailer movement "
            "is needed, NOT that source material remains unrepresented. Do not resolve the story."
        ),
        dialogue_directive=(
            "Dialogue is a stinger, not coverage. Most shots carry no spoken line at all; "
            "at most one line per shot, and more only when the exchange itself is the hook. "
            "Cite `dlg_` ids for whatever lines you do use."
        ),
        pacing_rule=(
            "RHYTHM IS THE STRUCTURE HERE. The cut must measurably accelerate: later "
            "movements carry quicker pace and more images than early ones. Then stop dead "
            "before the final image — the button lands in the silence after the fastest "
            "run. A trailer whose shots are all 'measured' or 'slow' is not a trailer, it "
            "is a mood reel. At least one movement MUST stack images faster than the rest; "
            "that run IS the montage, and a cut without it has no build."
        ),
        coverage_rule=(
            "A trailer selects rather than covers — but it still runs a complete shape from "
            "hook to button. Compression is achieved by cutting material, never by trailing off."
        ),
        wave4_agent="cuts_agent",
        # The branch ends at wave 4. Running a cut through beats would rebuild the
        # chronology the cut exists to break, so the cut goes straight to frames.
        wave5_agent=None,
        frame_unit="cut",
        # The act shape names every movement the cut needs, so its length is the
        # floor and the headroom is for a movement that repeats. A trailer is then
        # measured in shots rather than containers: under twenty and the cut has no
        # montage to compress; past forty it has stopped selecting.
        # Frames are banded 1–1 for the same reason as the comic's panel, arrived
        # at from the other end: a shot is one picture. There is no wave 5 here,
        # so no `evt_` exists to be shown from three angles — the cut names the
        # images directly, and a moment that wants a second image is a second
        # shot, which the cut band already counts.
        bands={
            "movement": Band(floor=4, ceiling=8),
            "cut": Band(floor=20, ceiling=40),
            "frame": Band(floor=1, ceiling=1),
        },
        coverage_mode="distilled — only the most magnetic images, lines and turns",
        structure_directive=(
            "arrest attention in the first shot, state tone and stakes without "
            "resolving them, and end on an image that leaves a residue"
        ),
        pacing_shape=(
            "accelerating — slow arresting hook, then progressively shorter cuts through the "
            "escalation, a hard stop, then the button"
        ),
    ),
}


def _container_key(container: str) -> str:
    """Fold a container name to its band key. Normalising a key, not a judgment."""
    key = (container or "").strip().lower().rstrip("_")
    return _CONTAINER_ALIASES.get(key, key)


def resolve_freedom(key: str | None) -> FreedomPolicy:
    """Look up a freedom tier.

    An empty key means the knob was never set, and the default answers that. A
    key that was set and is not a tier is a mistake somebody made, and it is
    reported rather than quietly replaced — a run labelled `creativ` that silently
    executes as balanced is a run whose output nobody can account for.
    """
    normalized = (key or "").strip().lower()
    if not normalized:
        return FREEDOMS[DEFAULT_FREEDOM]
    if normalized not in FREEDOMS:
        raise ValueError(
            f"unknown creative freedom {key!r}; expected one of {', '.join(FREEDOM_KEYS)}"
        )
    return FREEDOMS[normalized]


def resolve_scope(key: str | None) -> ScopePolicy:
    """Look up a scope, tolerating underscores for hyphens. See `resolve_freedom`."""
    normalized = (key or "").strip().lower().replace("_", "-")
    if not normalized:
        return SCOPES[DEFAULT_SCOPE]
    if normalized not in SCOPES:
        raise ValueError(
            f"unknown scope {key!r}; expected one of {', '.join(SCOPE_KEYS)}"
        )
    return SCOPES[normalized]


def resolve_policy(
    freedom: str | None,
    scope: str | None,
    *,
    project: str = "",
    run: str = "",
) -> RunPolicy:
    """Resolve one run's freedom x scope.

    Source size is not resolved here. It reaches a band through
    `RunPolicy.band(..., source_rows=...)`, because the row count belongs to the
    grid and a policy that carried a copy of it would be a second answer to the
    same question.
    """
    return RunPolicy(
        freedom=resolve_freedom(freedom),
        scope=resolve_scope(scope),
        project=project,
        run=run,
    )
