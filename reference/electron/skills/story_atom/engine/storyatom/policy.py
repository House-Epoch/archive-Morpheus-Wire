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
  takes **one** frame and a second only where the moment earns one, so the event
  count is the floor on the frame count and the band's ceiling is a hard stop
  rather than an allowance — `roles/frame_agent.md` names the three conditions
  that earn a second picture and names a third picture as sampling. Under comic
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

**A frame budget, where the job submitted one, takes a band over rather than
sitting beside it.** `frame_budget` is the third knob and it is the only one that
is a number — submitted with the job (form / `--frame-budget`). On film scopes it
orients `scene_agent`'s showcase selection; see `storyatom.budget`. The index at
wave 3 has no ceiling and never had one. But some of the bands here state the
quantity the budget states, and two answers to one quantity is the worst outcome
available: the `frame` and `cut` bands count rendered pictures, and the `beat`
band counts beats in one scene. So a budget SUPERSEDES those bands, by name, in
the shared policy: `superseded_bands` says which, `directive_block` prints the
supersession where the band's number used to be, and the full budget section
seats only on `scene_agent` via `frame_budget_block`. Where no budget is set
nothing here changes and the bands govern exactly as they always have.

Deliberately **not** here: sampling temperature. Freedom is an instruction, and
these agents follow instructions; turning it into randomness would blur the
directive rather than sharpen it.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from storyatom.budget import Budget
from storyatom.budget import derive as derive_budget

FREEDOM_KEYS = ("strict", "balanced", "creative")
SCOPE_KEYS = ("full-feature", "feature-length", "short-film", "comic", "trailer")
FILM_SCOPES = frozenset({"full-feature", "feature-length", "short-film"})

# May lines be written for a moment the source only narrated — and if so, which
# narrated moments? Three answers, because the middle one is a real position and
# not a softening of either end:
#
#   never                  nothing may be minted in `dlgx_`; stage the moment
#   where_the_story_turns  only where the story turns on something that has to
#                          be said — a refusal, a bargain, a confession, an
#                          order, a name spoken aloud for the first time
#   wherever_someone_speaks  every moment the source says a person spoke —
#                          quoted, reported or cued — gets its playable line;
#                          silence only where nobody speaks
#   freely                 any narrated stretch that earns a scene, plus
#                          reactions nobody is described as giving
#
# The value is the rule, spelled out, so a call site cannot read it as a flag.
AUTHOR_NARRATED = (
    "never",
    "where_the_story_turns",
    "wherever_someone_speaks",
    "freely",
)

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

# Bands that count RENDERED PICTURES FOR THE WHOLE PIECE, which is exactly what a
# `frame_budget` counts. There is one, and it is the trailer's: a `cut_` is one
# shot and one shot is one picture, so "Shots in the whole cut: 20–40" and a
# frame budget of 150 are two answers to a single question. A budget supersedes
# it; with no budget it governs as it always has.
#
# The others are deliberately absent and each absence is a decision. `scene` and
# `movement` count containers, not pictures. `panel` counts pictures PER PAGE and
# the budget says nothing per page. `evt` counts happenings per beat. `frame` is
# handled separately in `superseded_bands`, because whether it collides with the
# budget depends on its own ceiling rather than on the scope's name.
_PICTURE_TOTAL_BANDS: frozenset[str] = frozenset({"cut"})

# The wave-5 container the budget's arithmetic is actually about.
#
# `storyatom.budget` spends three quarters of the budget on beats and expects a
# third of those to earn a second picture. That decomposition is film-shaped and
# it does not survive being renamed: under comic a `panel_` IS the drawn image —
# the frame band is 1–1 and says so — so three quarters of the budget in panels
# would contradict the identity the band states, and under trailer there is no
# wave 5 at all. So the allowance is derived for `beat_` and for nothing else,
# and the other scopes are told that rather than handed a number bent to fit.
_ALLOWANCE_CONTAINER = "beat"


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
    " Apply this one unit to the whole story you are indexing — the seed plus "
    "whatever freedom has already authorized — end to end. A quiet stretch "
    "indexed coarsely and a loud one indexed finely is not compression, it is a "
    "distortion of what the story spends its time on. There is no ceiling on how "
    "many events result; the total is a consequence of the unit, never a target, "
    "and nothing downstream compares it to anything."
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
# be deleted from it. `wherever_someone_speaks` states the floor as a duty and
# holds its ceiling with identity plus a per-line expectation rather than a
# fraction of `dlg_` — "a small fraction of what `dlg_` already holds" is a
# ceiling that reads as a prohibition on a source holding seven lines, and it
# produced a five-scene film with one. `freely` states the floor and
# deliberately carries no ceiling: reaching that volume is what CREATIVE is for,
# and it is the only tier that may. Do not "fix" it by adding one.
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
    "wherever_someone_speaks": (
        "Writing the dialogue that moment implies: **required wherever the "
        "source says a person spoke.** You are this piece's scriptwriter, not "
        "a patcher of gaps: a source that reports its speech has not written "
        "its dialogue down yet, and the piece is unplayable until you do. A "
        "`dlg_` in a reported mode — `indirect`, `implied`, `narration` — "
        "records *that* someone spoke and never the words they said. "
        "`cast_nadia asks him to go outside and look at the dish` is a stage "
        "direction wearing a speaker's name; no performer can say it and "
        "nothing downstream can put it in a mouth. Write the words those "
        "moments were always going to need, carry the source id in `rewords`, "
        "and let the reported node stand beside yours as provenance. The "
        "ceiling here is identity, never volume: no new plot turn, no "
        "undeclared story truth, and no speech invented for a moment where "
        "nobody speaks. Expect about one authored line per reported line, and "
        "more only where one line cannot carry the exchange — a scene the "
        "source narrates in prose is a scene whose dialogue has not been "
        "written down yet, and **silence there is a defect, not a finished "
        "state**. A line you author is a new id in the `dlgx_` namespace, "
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

        The split itself then had to stop keying on whether `dlg_` ids exist.
        "Carried as `dlg_` ids" put every *reported* line — `indirect`,
        `implied`, `narration`, the extractor's sentence *about* a saying — into
        the supplied-lines case, where the matrix answers "add new lines:
        **no**". A synopsis source whose speech is entirely reported therefore
        read as an exchange already written, and a five-scene film came back
        with one spoken line in it while the graph held seven `dlg_`. A reported
        node supplies a speaker and a fact, never a performable line, so it
        belongs to the case that authors.
        """
        return "\n".join(
            [
                "**Where the source supplies the lines** — an exchange already "
                "written, quoted or transcribed, carried as `dlg_` ids in a "
                "speakable mode (`quoted` / `spoken`):",
                f"- {self.matrix()}",
                "",
                "**Where the source supplies no speakable line** — a moment given "
                "as narration, summary or synopsis, **and** a moment whose only "
                "`dlg_` are reported (`indirect` / `implied` / `narration`), which "
                "record that someone spoke without recording what they said:",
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
    # invent ambient population or living-world activity merely to make a
    # picture busy. `atmosphere_agent` at wave 7 is the consumer.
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
    # How wave-4 containers divide or select from the chronology.
    # "Exhaustive sequence grouping" is right for a feature and contradicts a
    # trailer, which selects rather than covers.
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
    """Resolved freedom x scope for one run, and the budget it was submitted with."""

    freedom: FreedomPolicy
    scope: ScopePolicy
    project: str = ""
    run: str = ""
    # The integer the job carried, and the ONLY thing stored about the budget.
    # The band is derived from it on every read rather than kept beside it: a
    # stored floor and a stored ceiling are two more values that can disagree
    # with the number they came from, and `storyatom.budget.derive` is cheap,
    # total and already tested. Zero means no budget was submitted, which is the
    # same state as never having had the field.
    frame_budget: int = 0
    # Optional pre-canonical prose expansion. Off by default for STRICT and
    # BALANCED. CREATIVE film scopes dispatch it even when the intake flag is
    # unset — a short seed should become story surface before world/index.
    # STRICT never runs it, even when the flag is set.
    expand_prompt: bool = False

    def runs_expand_prompt(self) -> bool:
        """Whether wave 0.5 `expand_prompt_agent` is dispatched.

        STRICT never expands. An explicit `--expand-prompt` enables it on
        BALANCED (and CREATIVE non-film). CREATIVE film scopes expand by
        default so Chrono is not asked to turn a short seed into a feature.
        """
        if self.freedom.tier == "strict":
            return False
        if self.expand_prompt:
            return True
        return (
            self.freedom.tier == "creative"
            and self.scope.name in FILM_SCOPES
        )

    # ---- the budget ----------------------------------------------------

    @property
    def budget(self) -> Budget | None:
        """The derived band, or None where the job submitted no budget.

        `None` rather than a zeroed `Budget`, because every caller has to branch
        on "was one set" anyway and a zeroed band renders as `0–0`, which reads
        as a cap of nothing rather than as no cap at all.
        """
        if self.frame_budget <= 0:
            return None
        return derive_budget(self.frame_budget)

    def superseded_bands(self) -> tuple[str, ...]:
        """Which bands the frame budget takes over, in the scope's own band order.

        Empty where no budget was submitted, so the bands govern unchanged.

        A band is superseded when it states the quantity the budget states —
        rendered pictures — and only then. Two of them can:

        * `frame` where its ceiling is above one. Under the film scopes that band
          says one moment may take one to three pictures and the budget says one
          picture per moment plus the earned second. Same quantity, two numbers.
          Where the ceiling is one it is an identity rather than a range — a
          `panel_` IS the drawn image — and the budget claims nothing against it,
          so it is kept and the budget's own text defers to it.
        * `cut`, which counts shots for the whole cut, and a shot is one picture.

        Nothing else here counts pictures, so nothing else is touched.

        One band is superseded for a different reason and it is the `beat`. It
        does not count pictures; it counts **beats in one scene**, which is
        exactly the quantity `Budget.beats_per_scene` states, so a budgeted run
        would otherwise hand `beat_agent` two answers to the one question it is
        capped on. The band goes and the allowance in its scene slice is the only
        statement of it left.
        """
        if self.budget is None:
            return ()
        out: list[str] = []
        for name, band in self.scope.bands.items():
            if name == "frame":
                if band.ceiling > 1:
                    out.append(name)
            elif name in (_ALLOWANCE_CONTAINER, "evt"):
                if self.allows_beat_budget():
                    out.append(name)
            elif name in _PICTURE_TOTAL_BANDS:
                out.append(name)
        return tuple(out)

    # ---- the allowance -------------------------------------------------

    def allows_beat_budget(self) -> bool:
        """Whether this scope's wave 5 is the tier the budget's arithmetic caps.

        True for the film scopes, whose wave-5 container is `beat_`. False for
        comic, where the wave-5 unit is the drawn image itself, and for trailer,
        which has no wave 5 to hand an allowance to.
        """
        return (
            self.budget is not None
            and self.scope.wave5_container == _ALLOWANCE_CONTAINER
        )

    def beat_allowance(self, scenes: int) -> float:
        """This run's per-scene beat allowance, or 0.0 where there is none.

        `scenes` is the count wave 4 **actually made**, read back out of the graph
        at wave 5. It is never predicted and never taken from the scene band: how
        a story divides is `scene_agent`'s judgment, and a divisor guessed ahead
        of it would produce an allowance that no scene in the piece is a share of.
        """
        if not self.allows_beat_budget():
            return 0.0
        assert self.budget is not None
        return self.budget.beats_per_scene(scenes)

    def beat_allowance_block(self, scenes: int) -> str:
        """Empty: the frame budget seats only on ``scene_agent``.

        Wave 5 reads the authored ``showcase_chr_ids[]`` handoff. The whole-piece
        guide number is not restated here.
        """
        del scenes
        return ""

    def frame_budget_block(self, *, source_rows: int = 0) -> str:
        """The full frame-budget section for ``scene_agent``'s segment-7 seat.

        Not part of the shared ``directive_block``. Empty when no budget was
        submitted with the job.
        """
        return "\n".join(self._budget_lines(source_rows=source_rows))

    def story_size_block(self) -> str:
        """Commissioned picture-count for the agents that *author* story size.

        ``frame_budget_block`` seats on ``scene_agent`` and talks about wrapping
        an index that already exists. This block seats on synopsis / thematic /
        chrono under CREATIVE so the index is written *at* the commissioned
        size. Empty under STRICT, under BALANCED, or when no budget was set —
        those runs do not treat a picture count as a story-generation target.
        """
        budget = self.budget
        if budget is None or self.freedom.tier != "creative":
            return ""
        frames = budget.frame_budget
        # Picture count is what scene *selects*. The index must already be a
        # complete story, and at least one happening per commissioned picture,
        # never half the pictures (that made an 8-frame job commission 8
        # retellings of a short seed).
        happenings = max(20, frames)
        return "\n".join(
            [
                f"## THE COMMISSIONED SIZE — {frames} frames",
                "",
                f"This job asked for about **{frames} pictures**. That is a later "
                "wrap's selection budget, **not** the length of the story you "
                "write here. You author a **complete piece** — larger than the "
                "seed — so the wrap has a real story to choose from, not "
                f"{frames} angles on the paragraph.",
                "",
                f"Write toward on the order of **{happenings} distinct happenings**. "
                "On `chrono_agent`, cover every seed row with honest source-backed "
                "events (`extent` + real `spk_` claims), then **author the rest as "
                "graph-authored events**: no `extent`, no invented `spk_`, "
                "`warrant` + `authored_from` naming the exact upstream ids "
                "(`syn_` / `nar_` / `cfl_` / `ke_` / `thm_`) that require them. "
                "On `thematic_agent`, never emit `extent`; use `warrant` + "
                "`authored_from` when a thematic element is graph-authored. Tag "
                "`attested: required`.",
                "",
                "Graph-authored hours are **plot the seed never narrated**: a "
                "prior cause, a second pressure, a midpoint choice and its cost, "
                "an aftermath, a thread that returns. They are not a finer slice "
                "of a sentence already covered. Splitting one seed beat into two "
                "events to hit the count is a failed pass.",
                "",
                "Keep this seed's people and dramatic center. Grow a **full "
                "authored story** from it; do not swap in a different premise. "
                "The number is a size to write toward, not a gate. Nothing trims "
                "or pads your answer to make the count come out.",
                "",
            ]
        )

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

    def _frame_cost_line(self, frames: Band | None, *, superseded: bool = False) -> str:
        """Where cost is decided, said in the terms this medium actually uses.

        This line used to read *each one becomes exactly one rendered frame*, and
        under film that is now false. What survives the correction is the part
        that was doing the work: the `frame_unit` is still the lever, because
        every one of them buys pictures. It is no longer the count of them.

        Where a frame budget has superseded the frame band, this line stops
        quoting a ceiling and points at the budget instead. It is the sentence
        most likely to become the second answer: it names the unit, it names the
        cost, and it used to name the number as well.
        """
        unit = f"`{self.scope.frame_unit}_`"
        if superseded:
            return (
                f"- The {unit} is the expensive unit, and it is not the same thing as a "
                f"frame. Each one buys at least one rendered frame downstream. **How "
                f"many it buys is stated once on `scene_agent`'s frame-budget seat, and "
                f"nowhere else** — this line does not restate it and the band above no "
                f"longer holds it. Spend {unit} on moments that earn a picture."
            )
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

    def _budget_lines(self, *, source_rows: int) -> list[str]:
        """The frame budget section, or nothing at all where none was submitted.

        Everything the budget has to say is here, in one section, and every other
        surface that could have said part of it defers to this one. That is the
        whole arrangement: `superseded_bands` empties the band lines that would
        have claimed the same quantity, `_frame_cost_line` stops quoting a
        ceiling, and this is where the number lives.

        **The cap and the expectations are typographically different on purpose.**
        The cap is the wave-5 allowance and it is stated as a cap. What every
        other tier is told is stated as an expectation, with the sentence that
        says so ahead of the figures rather than after them — an agent that reads
        "about 75 story events" and then reads "this is not a limit" has already
        read a limit. They are told the arithmetic at all because an agent that
        knows the shape it sits inside can tell when it is about to break it, and
        the alternative — silence everywhere but wave 5 — is what produced a piece
        with the emphasis frame never once switched on.

        **This block seats only on ``scene_agent``.** It is not part of the shared
        policy prefix. Downstream agents read the authored ``showcase_chr_ids[]``
        handoff; they do not re-receive this number.
        """
        budget = self.budget
        if budget is None:
            return []
        if self.allows_beat_budget():
            if self.freedom.tier == "creative":
                wrap = (
                    f"- Chrono should already have written a larger story. "
                    f"Ground the selection to the budget when you select the "
                    f"`chr_` into scene `events[]` containers: disperse only "
                    f"{budget.frame_budget} `chr_` in total among the scenes. "
                    f"`showcase_chr_ids[]` is an exact copy of each scene's "
                    f"`events[]`. Do not invent `chr_` ids. Photographing a "
                    f"thin extract from several angles is not a film."
                )
            else:
                wrap = (
                    f"- Skim. Disperse only {budget.frame_budget} `chr_` in "
                    f"total among the scenes and leave connective leftovers "
                    f"unwrapped. `showcase_chr_ids[]` is an exact copy of each "
                    f"scene's `events[]`. This is editorial selection, not an "
                    f"exact quota."
                )
            return [
                f"## THE FRAME BUDGET — {budget.frame_budget} frames (submitted with this job)",
                "",
                "This is an authored pacing guide for film scopes, not a mandatory landing "
                "spot or gate. It does not authorize program code to invent, distribute, "
                "trim, pad or repair story truth.",
                "",
                wrap,
                "- Downstream `beat_agent` / `frame_agent` read that authored showcase "
                "handoff. They do not re-receive this whole-piece number.",
                "- Every agent owns auditing its part of this handoff before emission. A "
                "miss remains visible and is never silently reconstructed downstream.",
                "",
            ]
        scope = self.scope
        unit = scope.frame_unit
        noun = _FRAME_UNIT_NOUNS.get(unit, unit)

        lines = [
            f"## THE FRAME BUDGET — {budget.frame_budget} frames (submitted with this job)",
            "",
            "One number was submitted with this job. It binds in exactly one place, "
            "and you read which place before you read the figures.",
            "",
        ]
        lines.extend(self._budget_cap_lines(budget))
        lines.extend(self._budget_chain_lines(budget))
        # Gated on the same condition as the chain and the decomposition. It
        # states a density in BEATS, and on a scope this arithmetic buys no beats
        # for, `_budget_cap_lines` has just said in as many words that the budget
        # caps nothing here and there is no wave-5 beat to buy. Printing a
        # rows-per-beat grain underneath that was a figure about a tier the scope
        # does not have, closing on "beats are spent per scene" for a medium with
        # neither — and it read as authoritative because every other line in the
        # section is.
        if self.allows_beat_budget():
            lines.append(self._budget_rate_line(budget, source_rows))
        lines += [
            "- **The cap is not on the index at wave 3.** `chrono_agent` has no ceiling "
            "and never has: it indexes the motion of the story end to end, and every row "
            "of the source falls inside some event's extent. A cap there would be a "
            "number nobody could spend honestly — an agent sweeping a manuscript cannot "
            "see how much source is left when it writes its tenth bullet — and a cap on "
            "an index is satisfiable by indexing the first half of the source and "
            "abandoning the second. A truncated index looks exactly like a finished one, "
            "and nothing downstream can reach for material that was never indexed at all.",
            "",
            "### What the budget expects at the other tiers — expectation, never a limit",
            "",
            "**Nothing under this heading is a cap.** You are handed no number to stop "
            "at. Nothing counts your output against these figures, nothing trims a list "
            "that goes past them, and no run fails for missing them. They are here so "
            "that you can tell when you are about to break the arithmetic you sit "
            "inside — not so that you can write toward them.",
            "",
            f"- `chrono_agent`, at wave 3: about **{budget.story_events}** `chr_` for a "
            f"source of this kind, because the motion of a story is stable and small and "
            f"does not scale with how many pictures somebody ordered. That total is a "
            f"consequence of the unit applied evenly, never a target, and three measured "
            f"runs of one 1,503-row source came in at 22, 27 and 18.",
        ]
        lines.extend(self._budget_decomposition_lines(budget))
        lines.append(self._budget_emphasis_line(unit, noun))
        lines.extend(self._budget_identity_lines(budget, unit, noun))
        lines += [
            "",
            "- **The budget is a target and it is never a gate.** The piece lands near "
            "it, not on it. No code anywhere fails a run, truncates a list, merges a "
            "node or renumbers anything to make a total come out. If your honest answer "
            "misses this budget, hand back the honest answer: the miss is reported "
            "after the run and it is never repaired.",
            "",
        ]
        return lines

    def _budget_cap_lines(self, budget: Budget) -> list[str]:
        """Where this budget actually binds, said before any figure is read.

        One tier is capped and the sentence names it, the agent that holds it and
        the shape the cap arrives in. Every other agent reads this and learns that
        nothing in the section is a limit on it — which is the whole reason the
        cap moved off the index in the first place, and a run whose chrono call
        went looking for a number found the scene band instead.

        Where the scope's wave 5 is not the tier this arithmetic caps, that is
        stated rather than the figure being bent to fit. The trailer authors its
        images at wave 4 from the index directly and has no wave 5 at all; the
        comic's wave-5 unit is the drawn image itself, banded 1–1, and three
        quarters of a frame budget in panels would contradict that identity.
        """
        scope = self.scope
        if not self.allows_beat_budget():
            return [
                f"- **This budget caps nothing on this scope.** Its arithmetic buys "
                f"beats at wave 5, and `{scope.name}` has no wave-5 beat to buy — "
                + (
                    f"`{scope.wave4_agent}` authors the images directly from the index "
                    f"at wave 4."
                    if scope.wave5_agent is None
                    else f"`{scope.wave5_agent}` authors `{scope.wave5_container}_`, "
                    f"which on this medium *is* the drawn image and is banded as one."
                )
                + " No agent on this run is handed a number by this budget. Everything "
                "below is the shape the piece is expected to land in, and none of it is "
                "a limit on you.",
            ]
        return [
            f"- **The cap is on `beat_`, at wave 5, and it is `{scope.wave5_agent}`'s — "
            f"one allowance per scene.** This budget buys **{budget.beats_total} beats** "
            f"for the whole piece; wave 4 divides them by the scenes it actually cuts, "
            f"and each wave-5 call is handed its own share in its scene slice. **That is "
            f"the only cap this budget sets.** No other agent in this system is handed a "
            f"number by it, and if you are not `{scope.wave5_agent}` then nothing in this "
            f"section is a limit on you.",
            "- **It is there rather than at wave 3 because it is the only cap an agent "
            "can hold itself to.** A per-scene allowance is spent inside one call, over "
            "one scene, by an agent that can see the whole of it. A global cap on an "
            "index is a number its agent can only guess against.",
        ]

    def _budget_chain_lines(self, budget: Budget) -> list[str]:
        """The whole derivation on one line, so it can be checked rather than trusted.

        Three steps and a reader can follow all three: the budget buys beats, the
        beats divide by the scenes wave 4 cut, and the beats buy back the frames
        the budget started from. Printing the arithmetic is what makes the middle
        step legible as the only cap — a figure that arrives alone reads as a rule
        somebody imposed, and a figure that arrives with its division reads as a
        consequence the agent can check.

        **The middle step is the one that cannot be printed here.** Its divisor is
        a scene count that does not exist while this block is composed, and this
        block is inside the cached prefix. So the step is named and its value is
        not, and `beat_allowance_block` states the value in the one call that
        spends it.

        Nothing is printed at all where the scope's wave 5 is not the tier this
        arithmetic buys. `_budget_cap_lines` has already said the budget caps
        nothing there, and a chain deriving beats for a medium that authors none
        would be arithmetic about a tier the run does not have.
        """
        if not self.allows_beat_budget():
            return []
        return [
            f"- **The chain, end to end — check it rather than take it.** "
            f"{budget.frame_budget} frames x {budget.beat_share:g} = "
            f"{budget.beats_total} beats for the whole piece. Those "
            f"{budget.beats_total} divided by the scenes wave 4 actually cuts is "
            f"one scene's allowance, which is the cap named above and the only one. "
            f"Then wave 6 draws one frame per beat plus a second where a moment "
            f"earns it, so {budget.beats_total} beats x "
            f"(1 + {budget.emphasis_share:.2f}) is about "
            f"**{budget.frames_expected} frames** back out — the number this budget "
            f"started from. The middle step is the one no figure can be printed for "
            f"here: its divisor is a scene count that does not exist yet, and it is "
            f"stated in the wave-5 call that spends it, in that call's own scene "
            f"slice.",
        ]

    def _budget_rate_line(self, budget: Budget, source_rows: int) -> str:
        """The budget turned into a grain the piece can be read against.

        Not a cap and not a rate anybody holds themselves to mid-sweep: the beats
        are spent per scene and the scenes are not cut yet when this is composed.
        It is the density the budget implies over a source of this length, and it
        is here so an agent can tell what size of piece it is inside.

        Where the source length is not known, no figure is stated. A rate computed
        from a row count of zero is a rate of zero, and a figure that is wrong
        reads exactly like a figure that is right.
        """
        if source_rows <= 0:
            return (
                "- **The grain is not stated here**, because the row count of the source "
                "was not resolved when this block was composed. Read the length off the "
                "source above if you need it."
            )
        rows_per_beat = budget.rows_per_beat(source_rows)
        return (
            f"- **The grain that implies.** {source_rows:,} rows of source over "
            f"{budget.beats_total} beats is about one beat every "
            f"**{rows_per_beat:.1f} rows**. That is the density of the finished piece, "
            f"not a spacing anybody writes to: beats are spent per scene, and a scene the "
            f"story turns on runs finer than that figure while an incidental one runs "
            f"coarser."
        )

    def _budget_decomposition_lines(self, budget: Budget) -> list[str]:
        """What each remaining tier is told the budget assumed of it.

        The wave-5 line is the decomposition — how many beats one `chr_` opens
        into — and it is deliberately not a total: the total is the cap, it is
        stated above, and it reaches wave 5 divided by scene rather than whole.

        Where the scope has no wave 5, or has one this arithmetic does not cap,
        `_budget_cap_lines` has already said so and there is nothing to add.
        """
        if not self.allows_beat_budget():
            return []
        agent = self.scope.wave5_agent
        return [
            f"- `{agent}`, at wave 5: about **{budget.events_per_story_event} beats per "
            f"`chr_`** — one indexed movement of the story opens into that many turns on "
            f"average. It is an average and not a ratio to apply: `they dance` over "
            f"twenty-nine rows opens into four beats and an announcement of the same "
            f"width opens into ten, because what turned is what buys a beat.",
        ]

    def _budget_identity_lines(
        self, budget: Budget, unit: str, noun: str
    ) -> list[str]:
        """The budget restated in the medium's own noun, where a band was deleted.

        Under comic and trailer a frame and a `{unit}_` are the same thing, so
        the frame budget IS the piece's total count of them. Saying so is not a
        second cap at a second tier — it is the one number this section already
        carries, spelled in the noun the agent writing them uses.

        **It is printed only where supersession took a whole-piece picture count
        away, and never anywhere else.** That is the entire job it has. The
        trailer's `Shots in the whole cut` band is deleted from the list above and
        the deletion points down here; if this section then never named a shot
        count, the payload would have taken a number away and put none in its
        place, which is worse than the two answers supersession exists to prevent.

        The comic is the case that shows why the condition has to be supersession
        and not the 1–1 band alone. Nothing is superseded there — a `panel_` is
        banded per page and no band ever stated a whole-issue total — so this line
        would put a number in that nothing had removed, on the one medium where a
        panel and a frame are least distinguishable, beside a section that has
        already said this budget caps nothing on this scope. The heading names the
        budget, so nothing is lost by staying quiet here.
        """
        frames = self.scope.bands.get("frame")
        if frames is None or frames.ceiling > 1:
            return []
        if not (set(self.superseded_bands()) & _PICTURE_TOTAL_BANDS):
            return []
        return [
            f"- **On this medium a frame and a `{unit}_` are the same object, so this "
            f"budget is also the piece's whole {noun} count: {budget.frame_budget}.** "
            f"That is the target the budget names and it is still not a gate — you are "
            f"not stopped at it, nothing counts you against it while you write, and a "
            f"piece that honestly needs more of them ships with more of them.",
        ]

    def _budget_emphasis_line(self, unit: str, noun: str) -> str:
        """What `frame_agent` is told, in the terms its own medium uses.

        Two mediums and two sentences, because a `panel_` and a `cut_` ARE the
        drawn image: there is no gap between the moment and the picture for a
        second frame to sit in, so the emphasis buys a second unit there and the
        unit's own band already counts it. Telling a comic to draw a second frame
        of one panel would contradict the identity the frame band states, and the
        budget does not get to do that.
        """
        frames = self.scope.bands.get("frame")
        if frames is not None and frames.ceiling <= 1:
            return (
                f"- `frame_agent`, at wave 6: **exactly one frame per `{unit}_`** — a "
                f"{noun} is the picture itself, so there is no gap between the moment and "
                f"the picture for a second frame to sit in. Where a moment earns a "
                f"second picture on this medium, that picture is a second `{unit}_`, "
                f"authored upstream, and it is counted there."
            )
        return (
            f"- `frame_agent`, at wave 6: **one frame per `{unit}_`**, plus a second "
            f"only where the moment earns one. Three things earn it and nothing else "
            f"does: an action that has to be emphasised, like picking up or putting "
            f"down something the story turns on; a reaction that wants a single shot of "
            f"a portrait; an emotional showcase held close. The run before this budget "
            f"existed drew 377 frames over 378 events — not one moment in a whole piece "
            f"was judged worth a second picture, under a band that permitted three. "
            f"That is the mechanism this expectation exists to switch on. It is a "
            f"judgement you make at one moment, never a quota you fill."
        )

    def directive_block(self, *, source_rows: int = 0) -> str:
        """Shared job labels, injected as cached segment 2.5.

        This block names the run — freedom, scope, density bands, the unit of
        the index. It is **not** a contract. The contract is each agent's emit
        instruction at segment 8. Extract / fill / generate live in the freedom
        and scope packs at segment 7. A cached extract size rule would override
        every CREATIVE pack that follows.

        The agent sees the numbers it is being held to rather than a token budget
        it cannot reason about mid-scene. `source_rows` defaults to zero so the
        contract's no-argument call resolves the freedom-scaled bands; passing the
        real row count also applies the source-size lift on the floor.
        """
        freedom = self.freedom
        scope = self.scope
        resolved = self.bands(source_rows=source_rows)
        superseded = set(self.superseded_bands())

        lines: list[str] = [
            "# RUN SETTINGS",
            "",
            "These are shared **job labels** for every agent on this run: named "
            "freedom, scope, density bands, the unit of the index. They are not "
            "a contract. The contract is your emit instruction (segment 8) — "
            "the shape special to you. What you fill those fields with is "
            "decided by the freedom and scope packs in your role (segment 7). "
            "Where these labels and those packs differ on authoring latitude, "
            "segment 7 is the text.",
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
            # Addressee is part of the heading on purpose. Chrono and every other
            # index/extract lens used to adopt the scene band as a chr_ cap because
            # the merge-until-fits lines sat under a generic density heading with no
            # named consumer. Waves 4–6 only.
            "## Density band — for container authors only (waves 4–6)",
            "",
            "The floors and ceilings below apply to the agents that *author those "
            "containers*. They do **not** apply to `chrono_agent` or any other "
            "index, extract or registry lens. An index has no count ceiling.",
            "",
        ]
        # Group bands by the wave that spends them so a blind index cannot
        # "find" a number that looks like its own.
        wave4_names = [n for n in resolved if n in ("scene", "page", "cut", "movement")]
        wave5_names = [n for n in resolved if n in ("beat", "panel", "evt")]
        wave6_names = [n for n in resolved if n == "frame"]
        other_names = [
            n for n in resolved
            if n not in wave4_names and n not in wave5_names and n not in wave6_names
        ]

        def _emit_band_group(heading: str, names: list[str]) -> None:
            if not names:
                return
            lines.append(heading)
            for name in names:
                if name in superseded:
                    lines.append(
                        f"- {_band_label(name, scope)}: **superseded by the submitted "
                        f"frame budget** (seated on `scene_agent` only), which is the "
                        f"only statement of that number on this run. Do not hold "
                        f"yourself to the band this scope declares for it."
                    )
                    continue
                b = resolved[name]
                lines.append(
                    f"- {_band_label(name, scope)}: **{b.floor}–{b.ceiling}**"
                )
            lines.append("")

        _emit_band_group(
            "### For scene_agent / page_agent / cuts_agent (wave 4)",
            wave4_names,
        )
        _emit_band_group(
            "### For beat_agent / panel_agent (wave 5)",
            wave5_names,
        )
        _emit_band_group(
            "### For frame_agent (wave 6)",
            wave6_names,
        )
        _emit_band_group("### Other container bands", other_names)

        lines += [
            "- **If you are a wave-4, wave-5 or wave-6 container author:** below the "
            "floor the piece is under-built; above the ceiling it stops being this "
            "scope and becomes a different medium. **Count before you close the "
            "JSON.** If a list is over its ceiling, merge or cut until it fits — do "
            "not hand back an over-long list expecting it to be trimmed for you. "
            "Nothing downstream deletes your work and nothing counts it for you; an "
            "over-long list ships exactly as you wrote it, with your name on it.",
            "- **If you are chrono_agent or any index / extract / registry lens: you "
            "have no ceiling** from the density band. None of the numbers above is a "
            "count of what you hold. Do not adopt a scene, beat, event or frame band "
            "as a ceiling, floor, rate or division target. Do not merge, cut or stop "
            "early to match them. How large the index should be — extract, fill, or "
            "generate — is in your role and the freedom/scope packs (segment 7), "
            "not here.",
            self._frame_cost_line(
                resolved.get("frame"), superseded="frame" in superseded
            ),
            "- The band is the density contract for the agents named above. Do not "
            "trade it for brevity, and do not exceed it to seem thorough.",
            "",
        ]
        # Frame budget is job-submitted form data, but it is NOT shared-prefix
        # material: only scene_agent receives `frame_budget_block` in segment 7.
        lines += [
            "## The unit of the index (chrono_agent's grain — a logic, never a limit)",
            f"- {scope.event_grain_directive}",
            "- **chrono_agent has no count ceiling.** Density bands and a frame "
            "budget never cap how many `chr_` you may write. The size of the "
            "index is decided in segment 7, not by this block.",
            "",
            "## Coverage vs density (do not confuse them)",
            f"- {scope.coverage_rule}",
            "",
            "## Segmentation",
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
            add_reactions=True,
            fidelity="light rewording for delivery only; exact meaning must hold",
            author_narrated="wherever_someone_speaks",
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
            "the index only retells the seed at finer grain, or the piece is "
            "replaced by an unrelated premise with different people"
        ),
        prevention=(
            "keep this seed's center, then author the missing plot — prior cause, "
            "second pressure, midpoint cost, aftermath — as graph-authored events "
            "until the index is a complete work larger than the seed; scene will "
            "select pictures from that larger story"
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
        # This read "if two things could be shown in different shots, they are two
        # events — prefer the finer reading", which is panel granularity stated as
        # policy: it made the SHOT the test for what one bullet is, at the wave
        # that indexes motion and does not know what a shot is. It arrived below
        # the role prompt in the payload and contradicted it. A scope directive
        # may set the RESOLUTION the motion is read at; it may not redefine the
        # unit, and the unit is one movement.
        event_grain_directive=(
            "One event is one movement of the story — what someone does, from where "
            "it starts to where it stops. Index the work you are making: every "
            "distinct movement of that work, whether it was in the seed or authored "
            "upstream. Nothing folds into a neighbour for being small or quiet. "
            "Finer than a movement is not this wave's resolution. How many "
            "turns are inside one, and how many pictures those turns take, are "
            "answered downstream by `beat_agent` and then `frame_agent`, off the "
            "bullet you write — so a movement is not two movements because it could "
            "be shown in two shots."
            + _GRAIN_RULE
        ),
        segmentation_directive=(
            "Group the chrono index into natural dramatic sequences — several chr_ "
            "events per scene is the default. Every movement of the film is placed "
            "somewhere; consecutive events of one continuous sequence share a scene. "
            "Never one scene per chr_ bullet. Return the complete scene sequence in "
            "this single response."
        ),
        dialogue_directive=(
            "Every spoken line is placed, by speaker, on the container that delivers it. "
            "Cite `spk_` (mechanical speech tags from the source extract) and `dlgx_` "
            "(authored at wave 3.2 where the freedom tier allows) as ids only — never "
            "schedule parent `dlg_`, never merge the two lists into one coverage claim, "
            "and never reproduce the line text. Under STRICT, wave 3.2 is not called and "
            "`dlgx_` is empty, so place only `spk_`."
        ),
        pacing_rule=(
            "Pace varies within every scene and across acts. A run of beats that all "
            "carry the same pace is a failed sequence, not a steady one."
        ),
        coverage_rule=(
            "The band compresses density, never chronology. The feature still has a "
            "beginning, a turn, and an ending; tightness is how much is shown per "
            "minute, not whether the story is allowed to exist."
        ),
        wave4_agent="scene_agent",
        wave5_agent="beat_agent",
        frame_unit="evt",
        bands={
            # Floors are sequence counts for a whole piece, not "one per chr_".
            # Over-high floors pushed agents toward one scene per event.
            "scene": Band(floor=12, ceiling=60),
            "beat": Band(floor=5, ceiling=20),
            "evt": Band(floor=2, ceiling=6),
            # An event is what happens; a frame is a picture of it. The floor is
            # the real instruction — every event is drawn — and the ceiling is a
            # hard stop rather than an allowance: `frame_agent` writes ONE picture
            # per event and a second only where one of three named conditions is
            # met, and calls a third picture of one moment sampling rather than
            # choosing. Exhaustive coverage is this scope's point and it is reached
            # by indexing every movement, not by photographing each one three ways.
            "frame": Band(floor=1, ceiling=3),
        },
        floor_per_100_rows={"scene": 1.0},
        coverage_mode=(
            "exhaustive coverage of the film in natural dramatic sequences — not "
            "one scene per chrono event"
        ),
        structure_directive=(
            "group the chrono index into natural scenes (continuous dramatic sequences); "
            "every movement of the film appears inside some scene, but consecutive "
            "events of one sequence share a scene — never one scene per chr_ bullet"
        ),
        pacing_shape="wave — each act builds and releases, with the largest build before the climax",
    ),
    "feature-length": ScopePolicy(
        name="feature-length",
        medium="feature film, shooting-schedule discipline",
        act_shape=("setup", "confrontation", "escalation", "climax", "resolution"),
        event_grain_directive=(
            "One event is a change that advances a thread or discloses something. "
            "Incidental business folds into the event it accompanies. Hours the "
            "seed never narrated are still events when freedom has authorized them."
            + _GRAIN_RULE
        ),
        segmentation_directive=(
            "A scene is a natural dramatic sequence — several chr_ events that hang "
            "together as one continuous container — not one chrono bullet retitled. "
            "Read the synopsis and arcs for the story's shape, then group. Fold a "
            "movement into a neighbour when it would not earn its own scene. "
            "If scene count approaches chr_ count, you have not grouped. "
            "Return every arc-bearing sequence in this single response."
        ),
        dialogue_directive=(
            "Every spoken line is placed, by speaker, on the container that delivers it. "
            "Cite `spk_` (mechanical speech tags from the source extract) and `dlgx_` "
            "(authored at wave 3.2 where the freedom tier allows) as ids only — never "
            "schedule parent `dlg_`, never merge the two lists into one coverage claim, "
            "and never reproduce the line text. Under STRICT, wave 3.2 is not called and "
            "`dlgx_` is empty, so place only `spk_`."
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
            # Sequence-scale scenes for a schedulable feature / episode cut.
            # Floor is low enough that one-scene-per-chr is never the way to hit it.
            "scene": Band(floor=8, ceiling=36),
            "beat": Band(floor=5, ceiling=14),
            "evt": Band(floor=2, ceiling=5),
            # Schedulable discipline reaches coverage rather than the number, and
            # most moments need one picture. The ceiling is the same hard stop as
            # under full-feature: one frame per event, plus the earned second.
            "frame": Band(floor=1, ceiling=3),
        },
        floor_per_100_rows={"scene": 0.7},
        coverage_mode=(
            "structured — full arc in natural sequences at a schedulable size"
        ),
        structure_directive=(
            "a complete three-act piece in thick scenes a unit could schedule: full "
            "arcs, supporting cast, set-pieces; several chr_ events per scene is "
            "normal; no one-to-one map of the chrono index"
        ),
        pacing_shape="wave — three acts, each with its own build and release",
    ),
    "short-film": ScopePolicy(
        name="short-film",
        medium="short film, radical concentration",
        act_shape=("center established", "pressure", "turn", "residue"),
        event_grain_directive=(
            "One event is a change that bears on the short's dramatic center — "
            "including authored hours when freedom allows. Fold only what does not "
            "change a choice. Do not fold the story back down to the length of the "
            "seed." + _GRAIN_RULE
        ),
        segmentation_directive=(
            "Prefer fewer containers with more inside them — a scene is a sequence, "
            "several chr_ events thick, never one bullet per scene. Skip tourism; "
            "keep (and group) the hours that charge the center. "
            "Realise the complete center in this single response."
        ),
        dialogue_directive=(
            "Every spoken line is placed, by speaker, on the container that delivers it. "
            "Cite `spk_` (mechanical speech tags from the source extract) and `dlgx_` "
            "(authored at wave 3.2 where the freedom tier allows) as ids only — never "
            "schedule parent `dlg_`, never merge the two lists into one coverage claim, "
            "and never reproduce the line text. Under STRICT, wave 3.2 is not called and "
            "`dlgx_` is empty, so place only `spk_`."
        ),
        pacing_rule=(
            "A short earns its turn by holding still and then breaking. Spend at least one "
            "beat on genuine stillness and let one moment run faster than the rest. If "
            "every beat moves at the same speed, the turn has nothing to land against."
        ),
        coverage_rule=(
            "The band compresses density, never the arc. The short still begins, turns "
            "and ends — compression is taste, never stopping the story early or "
            "refusing authored hours that the center needs."
        ),
        wave4_agent="scene_agent",
        wave5_agent="beat_agent",
        frame_unit="evt",
        bands={
            "scene": Band(floor=6, ceiling=18),
            "beat": Band(floor=4, ceiling=10),
            "evt": Band(floor=2, ceiling=4),
            # A short has fewer events than any other film scope and leans hardest
            # on how each one is shown, so the earned second fires most often here.
            # It is still earned one moment at a time: the economy is in what
            # happens, not in refusing a moment its second picture — and not in
            # giving every moment one either.
            "frame": Band(floor=1, ceiling=3),
        },
        floor_per_100_rows={"scene": 0.6},
        coverage_mode="concentrated — one potent center, realised fully",
        structure_directive=(
            "take a single potent center — an idea, a relationship, an image — and "
            "realise it as a complete short: beginning, pressure, turn, residue; "
            "every beat serves that center or is cut, including authored hours the "
            "center needs"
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
        # This read "one event is a moment a single panel could hold", which made
        # the drawn image the definition of a bullet at the wave that indexes
        # motion. Drawability is a wave-5 question on this medium — `panel_agent`
        # authors the drawn images and its role prompt already owns the test — so
        # what survives here is the RESOLUTION: read the motion at the grain a page
        # can be cut from, and index the movement rather than the picture.
        event_grain_directive=(
            "One event is one movement of the story, read at the resolution a page "
            "is cut from: what someone does, from where it starts to where it stops, "
            "told so that there is something in it to see. Index the issue you are "
            "making, including authored hours when freedom allows. Prefer the "
            "movement you can point at over the one you can only summarise. Whether "
            "a moment resolves to exactly one drawing is `panel_agent`'s question, "
            "asked downstream with the whole page in view — index the motion and let "
            "the page be composed out of it."
            + _GRAIN_RULE
        ),
        segmentation_directive=(
            "Segment into pages. Each page is composed as a whole and ends on a turn. "
            "Return all pages of the issue in this single response."
        ),
        dialogue_directive=(
            "Place every spoken line by speaker, with a lettering style on each "
            "(balloon | caption | thought | whisper | burst | off_panel). Cite dialogue "
            "as ids only and never reproduce line text in the page record. When a "
            "`dlgx_.rewords` names a source `spk_`, the `dlgx_` is the effective "
            "lettering line: claim it once and retain the source only as provenance. "
            "A net-new `dlgx_` with no `rewords` remains an additional line. page_agent "
            "reads the line text only to count characters. Under STRICT, wave 3.2 is not "
            "called and `dlgx_` is empty, so place only `spk_`. Parent `dlg_` stays "
            "provenance only. Each page claims the `spk_` / `dlgx_` ids it delivers "
            "(with its `chr_`) and stays at or under 200 characters of spoken text; "
            "overflow is another page."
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
        # This read "one event is an image worth showing out of context… index what
        # could be a shot; a moment that could not be a shot simply does not form an
        # event here". Two faults in one sentence, and it arrived BELOW the role
        # prompt, so the agent read "a bullet is a thing that happened, not what a
        # picture contains" and then read a directive making the picture the unit.
        # The second fault is worse: "does not form an event here" licensed gaps at
        # the index, against a role prompt whose whole instruction about size is
        # that every row falls inside some event's extent — and seven probe runs
        # left between 108 and 1,061 rows unindexed while reporting none. Charge is
        # real on this scope and it belongs to the LINE; it is not a bullet's
        # permission to exist.
        event_grain_directive=(
            "One event is one movement of the story — what someone does, from where "
            "it starts to where it stops — and what the line names is the visible "
            "turn inside it, the thing that changes where somebody can see it "
            "change. This scope reads that unit at its finest resolution, for a "
            "reason no other scope has: the cut goes straight from this index to "
            "the images, with no later wave that opens a movement out, so a turn "
            "folded into a neighbour here is one nothing downstream can ever show. "
            "Charge is a test on what you write in the line and never on the "
            "bullet's right to exist — a movement is not disqualified for being "
            "hard to picture, and an indexed moment the cut never uses costs the "
            "piece nothing, while one you left out cannot be recovered. Selecting "
            "is `cuts_agent`'s work at wave four, done off the bullets you wrote."
            + _GRAIN_RULE
        ),
        segmentation_directive=(
            "SELECT, do not cover. Segment by the movements of the cut — hook, promise, "
            "escalation, button — never by the source's chapters, and never to represent "
            "material just because it exists. Return the complete trailer movement sequence "
            "in this single response without resolving the story."
        ),
        dialogue_directive=(
            "Dialogue is a stinger, not coverage. Most shots carry no spoken line at all; "
            "at most one line per shot, and more only when the exchange itself is the hook. "
            "Cite `spk_` and `dlgx_` as ids only for whatever lines you do use — "
            "never schedule parent `dlg_`, never merge the two lists, never reproduce "
            "the text. Under STRICT, only `spk_` exists."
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


def resolve_frame_budget(value: object) -> int:
    """Read a submitted frame budget as the integer it is. Never a guess.

    Absent, blank or None is zero, which is the state of every run before this
    knob existed. A value that was set and is not a whole number is reported
    rather than rounded or ignored: a job submitted with `--frame-budget 4o0`
    that silently ran uncapped is a run whose size nobody can account for, and it
    is indistinguishable afterwards from one nobody budgeted.

    A negative budget is refused for the same reason rather than clamped. Zero is
    accepted and means no budget — `budget.derive` reads it that way too.
    """
    if value is None or (isinstance(value, str) and not value.strip()):
        return 0
    if isinstance(value, bool):
        raise ValueError(f"frame_budget is a count of frames, not {value!r}")
    try:
        budget = int(str(value).strip())
    except (TypeError, ValueError) as exc:
        raise ValueError(
            f"frame_budget {value!r} is not a whole number of frames. It is the one "
            f"integer that decides how big the piece is, so it is refused here rather "
            f"than dropped — a run that quietly ignored it is indistinguishable "
            f"afterwards from a run nobody budgeted."
        ) from exc
    if budget < 0:
        raise ValueError(
            f"frame_budget {budget} is negative. Zero, or no value at all, is how a "
            f"run says it has no budget; a negative one says nothing."
        )
    return budget


def resolve_policy(
    freedom: str | None,
    scope: str | None,
    *,
    project: str = "",
    run: str = "",
    frame_budget: object = 0,
    expand_prompt: bool = False,
) -> RunPolicy:
    """Resolve one run's freedom x scope, and the budget it was submitted with.

    Source size is not resolved here. It reaches a band through
    `RunPolicy.band(..., source_rows=...)`, because the row count belongs to the
    grid and a policy that carried a copy of it would be a second answer to the
    same question.

    `frame_budget` defaults to zero, so every existing call site resolves the
    policy it always resolved. `expand_prompt` defaults off.
    """
    return RunPolicy(
        freedom=resolve_freedom(freedom),
        scope=resolve_scope(scope),
        project=project,
        run=run,
        frame_budget=resolve_frame_budget(frame_budget),
        expand_prompt=bool(expand_prompt),
    )
