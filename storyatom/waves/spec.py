"""The agent specification table — the machine-readable half of the Agent Roster.

`agent_prompts/design/Agent_Roster_v1.5.md` says in prose who runs when and what
they own; `agent_prompts/roles/<agent>.md` says, at length, what each one is for
and how it goes wrong while looking reasonable. This module says the same things
in a shape a runner can dispatch on: thirty rows, one per pipeline agent,
carrying wave, kind, namespaces, model tier, fan-out shape and load-bearing
input. The two halves are meant to be read together — a change to the roster
that is not made here is a change nothing executes, and a change here that is
not made there is a change nobody can read.

The per-agent frontmatter in `agent_prompts/notes/<agent>.md` is the source this
table is transcribed from, and `tests/test_wave_spec.py` reads those files back
to prove the transcription still matches. Where the frontmatter and the roster
tables disagree the frontmatter wins, because it is the thing the role prompt is
generated beside.

The properties of the table that carry real weight:

**No two agents claim the same namespace prefix.** That is what makes a fully
parallel wave safe, and it is what replaced v1's 2,845 lines of id
normalisation: when one lens is the only minter in a namespace there is nothing
to reconcile afterwards, so nothing has to decide which of two agents was right
about an id. The test asserting it is not a formality.

**At wave 7, one lens owns one *field*.** The same rule one level down. Four
lenses patch the same `frame_` nodes in parallel with no merge step, and the
only reason that is safe is that `position`, `light`/`weather`, `sound` and
`state` are disjoint. Encoding the field on the spec rather than leaving it to
the role prompt is what lets a test prove the disjointness instead of a reader
trusting it.

**Field ownership answers WHO MAY WRITE. Data dependency answers WHEN THEY MAY
RUN. They are separate axes, and this table now carries both.** Disjoint fields
stop two calls landing on one value; they say nothing at all about one call
needing another call's answer first. Wave 7 was written as though the first
question had settled the second, and three of its four role prompts then
promised material the runner could not have handed them: `state_tracker_agent`
said its slice held "the previous chunk's `exit_states`" and that each chunk
hands the next one its appearance state, `atmosphere_agent` emitted
`continuity_from`, and `blocking_agent` claimed to check screen direction across
a sequence whose boundaries are chunks it never saw. Every chunk ran in
parallel and the slice builder appended only the current chunk's frames, so all
three contracts were causally impossible — the predecessor's answer did not
exist yet, and nothing was even reading for it.

`chunk_handoff` is the second axis, per lens, and it decides the schedule rather
than describing one:

- `HANDOFF_NONE` — nothing comes from the chunk before. Fully parallel.
  `sfx_agent` and `atmosphere_agent`, and `atmosphere_agent`'s `continuity_from`
  is gone rather than left as a field a lens can never fill honestly.
- `HANDOFF_BOUNDARY_FRAME` — the previous chunk's last frame, **as wave 6
  composed it**. That material is already in the store before wave 7 starts, so
  it costs no ordering at all: `blocking_agent` gets the cut into its own chunk
  and its interior work stays parallel.
- `HANDOFF_EXIT_STATE` — the previous chunk's closing value of *this lens's own
  field*. That is the predecessor **call's** answer, which exists only once the
  predecessor call has returned, so it is the one handoff that forces a chained
  fan-out. `state_tracker_agent` alone, because a wardrobe that resets every
  chunk is the failure its whole existence is about.

`runs_chained` is derived from the handoff rather than declared beside it, so a
lens cannot be given a predecessor's answer and left running in parallel with
the call that produces it.

**A fan-out divides the work into units. It never asks one unit twice.** Every
shape in this table — `roster_then_each`, `per_entity`, `per_chunk` — names the
units a job is split across, and each unit gets exactly one call. There used to
be a fifth shape, `continuations`, and it named no unit at all: it meant *ask
this agent again with the same payload until it says it is finished*.
`dialogue_agent` and `chrono_agent` carried it and both are `none` now.

The run artifacts are why. Neither agent was ever truncated — every pass of both
came back `finish_reason: stop`, and chrono spent three calls producing 8,006
output tokens against a ceiling of 131,072. The loop was not compensating for
size; it was licensing an early stop, because the agent had no cursor, no idea
how much source remained, and a flag that invited it to stop and promise more.
The promise was not kept: chrono restarted mid-source and broke `lane_seq`
monotonicity, and dialogue never reached roughly 40% of the speech in the source
after seven passes whose entire purpose was completeness. One call, the whole
source, and the ask says so.

**Waves 5, 6 and 7 all fan out over one unit: the scope's wave-4 container.** A
`scene_` for film, a `page_` for comic, a `cut_` for trailer. `beat_agent` and
`panel_agent` were always chunked that way and wave 7's four lenses always were;
`frame_agent` was one call per event and is not any more — and one call is not
one frame either. That is the point of the row rather than a coincidence between
three of them. A frame authored alone
is composed blind to the frames either side of it, so a scene comes back as a
sequence of individually defensible pictures that do not cut together — what is
in the previous frame is what decides whether this one repeats it, reverses on
it, or cuts away, and no per-event call can see it. Sharing the unit with wave 7
buys the other half: the lens that checks screen direction across a scene is now
checking work that was authored across that same scene.

One event is **not** one frame, and this is where the two ideas are easiest to
run together. `evt_` is the unit of *happening*; `frame_` is the unit of
*rendering*. Under a film scope one event may take one, two or three frames —
the wide that establishes it, the detail that carries it, the reaction that
lands it — because how much happens and how many pictures it takes are two
questions, and while one atom answered both, one of them was never asked. Under
comic and trailer the ratio is genuinely one, because a `panel_` and a `cut_`
shot are each already a single picture; `ScopePolicy` carries the number per
scope rather than the table asserting one globally. None of that is what the
chunking change was about: chunking changed how many calls carry the frames.

**Model tier tracks decision authority, not cost.** Waves 5 and 6 — beats,
panels and frames — run on `deepseek-v4`, because in each of them the decisions
have already been made and the call is composing inside a specification: the
entities, the geometry, the palette, the motion and the wardrobe are all
supplied, so everything the picture is *of* has been decided elsewhere. What is
left to wave 6 is how to shoot it, coverage included — a real decision, but one
made entirely inside a specification. Everything else is `grok-4.3`, *including
all of wave 7* and *including wave 3.2*: a patch is small, but continuity across
a chunk is judgment and it is the last chance to catch a break; and a `dlgx_`
line is words that will be spoken on screen, invented where the source wrote
none, which is the least constrained decision in the back half of the pipeline
rather than the most.

**A roster call has two possible answers, and the table says which.** Two agents
run `roster_then_each` and their rosters are different artifacts.
`location_agent`'s roster **is** the `loc_` registry — every row is a node, and
the fan-out reads those nodes back out of the store. `dlgx_agent`'s roster
declares **exchanges**, and an exchange is a fan-out unit: nothing in the graph
points at one, it mints nothing, and it exists only to keep one conversation in
a single call. `roster_emits` is the column that says which, because a runner
that answered the question by looking at an agent's name would be holding a fact
about the design that the roster does not state. It is not a formality either: a
live run with nowhere but `nodes[]` to put a roster returned twelve exchanges as
nodes, and twelve ids that cannot exist went into the graph.

**One wave is gated by the freedom tier, and only one.** `agents_for("3.2", …)`
returns an empty list under STRICT — no call is made, exactly the way wave 5
returns nothing for a trailer. Empty is not "a call that emitted nothing", and
the difference is the whole point: the emptiness of `dlgx_` is how a STRICT run
is verified, and an agent that ran and chose to emit nothing is
indistinguishable from one that ran and drifted.

`assistant_agent` is deliberately absent. It sits outside the wave model, mints
nothing, and is invoked by a person rather than dispatched by a wave — putting a
row here for it would make it something a runner could schedule.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # policy imports nothing from waves; this keeps it that way.
    from storyatom.policy import RunPolicy

__all__ = [
    "AgentSpec",
    "AGENTS",
    "WAVE_ORDER",
    "SCOPE_BRANCHING_WAVES",
    "SCOPE_SHARED_WAVES",
    "DEEPSEEK_WAVES",
    "IMAGE_WAVES",
    "FRAME_WAVE",
    "PATCH_WAVE",
    "PATCH_TARGETS",
    "PATCH_FIELDS",
    "GATED_WAVE",
    "NODES",
    "PATCHES",
    "HANDOFF_NONE",
    "HANDOFF_BOUNDARY_FRAME",
    "HANDOFF_EXIT_STATE",
    "CHUNK_HANDOFFS",
    "CHAINED_HANDOFFS",
    "FANOUT_NONE",
    "FANOUT_ROSTER_THEN_EACH",
    "FANOUT_PER_ENTITY",
    "FANOUT_PER_CHUNK",
    "FANOUT_SHAPES",
    "ROSTER_PLAN",
    "ROSTER_SHAPES",
    "SOURCE",
    "SCOPE",
    "agents_for",
    "agents_at",
    "fanout_over_for",
    "owner_of_namespace",
    "patch_targets_for",
    "picture_wave_for",
    "PICTURE_NAMESPACES",
]

# What an agent's output *is*, structurally. Everything mints nodes except the
# four wave-7 lenses, which patch fields on nodes `frame_agent` already wrote.
NODES = "nodes"
PATCHES = "patches"

# The namespaces that ARE a picture. Two, because a comic's atom is already a
# drawn image and a film's is not — `panel_agent` composes at wave 5 what
# `frame_agent` composes at wave 6. Everything at wave 7 and later reads these
# back rather than authoring them, which is what `composes_pictures` is asking.
PICTURE_NAMESPACES: tuple[str, ...] = ("frame_", "panel_")

# The four shapes, and every one of them is a division of the work into units
# that each get one call. There is deliberately no shape here for "ask again":
# `continuations` was deleted rather than left unused, because a dead fan-out
# shape that still exists is one somebody re-adopts.
FANOUT_NONE = "none"
FANOUT_ROSTER_THEN_EACH = "roster_then_each"
FANOUT_PER_ENTITY = "per_entity"
FANOUT_PER_CHUNK = "per_chunk"

FANOUT_SHAPES: tuple[str, ...] = (
    FANOUT_NONE,
    FANOUT_ROSTER_THEN_EACH,
    FANOUT_PER_ENTITY,
    FANOUT_PER_CHUNK,
)

# The second axis. A fan-out shape says how the work is divided; this says what
# one unit is handed from the unit before it, which is a different question and
# was never asked. See the module docstring: ownership answers who may write,
# dependency answers when they may run.
#
# `none` is the default and it is the honest default — a lens that is handed
# nothing must not carry a field claiming it inherited something.
HANDOFF_NONE = "none"
# The previous chunk's last frame, as wave 6 composed it. Already in the store
# before wave 7 opens, so it constrains nothing about when this lens runs.
HANDOFF_BOUNDARY_FRAME = "boundary_frame"
# The previous chunk's closing value of this lens's own field. That is the
# predecessor CALL's answer, so it does not exist until the predecessor returns.
HANDOFF_EXIT_STATE = "exit_state"

CHUNK_HANDOFFS: tuple[str, ...] = (
    HANDOFF_NONE,
    HANDOFF_BOUNDARY_FRAME,
    HANDOFF_EXIT_STATE,
)

# The handoffs that can only be satisfied by a predecessor call's own answer, and
# therefore the ones that force a chained fan-out. Stated as a set rather than as
# a second column so that a new handoff has to declare which side of the line it
# is on, in the one place the runner reads.
CHAINED_HANDOFFS: tuple[str, ...] = (HANDOFF_EXIT_STATE,)

# What a roster call *returns*. Two agents run `roster_then_each` and their
# rosters are not the same artifact, which is the thing the table has to say
# out loud.
#
# `location_agent`'s roster IS the `loc_` registry: every row is a node, minted
# with a real id, and each later call is handed one of them back to write out in
# full. `dlgx_agent`'s roster declares EXCHANGES, and an exchange is a fan-out
# unit that nothing in the graph points at — it exists to divide the work and
# keep one conversation in a single call, and it mints nothing.
#
# Encoded here rather than read off an agent's name in the runner. A runner that
# branched on `spec.name == "dlgx_agent"` would be the mechanical layer holding a
# fact about one agent that the roster does not state, and the next agent with a
# planning roster would silently take the wrong branch.
ROSTER_PLAN = "roster"
ROSTER_SHAPES: tuple[str, ...] = (NODES, ROSTER_PLAN)

# Two entries in Context Assembly §2's load-bearing column are not namespace
# prefixes, and pretending they were would be the more confusing lie. `source`
# is the coordinate-normalized grid at segment 2; `scope` is the resolved
# ScopePolicy, which reaches chrono_agent as an `event_grain_directive` and the
# wave-4 branch as an act shape.
SOURCE = "source"
SCOPE = "scope"

# The DeepSeek waves, and the two that see pixels. Both are stated as facts
# about waves rather than per-agent flags in the roster, so they are stated that
# way here too — a new agent at wave 5 should not be able to arrive on the wrong
# model because someone forgot a column.
#
# 3.2 is deliberately not on the list. Wave 6 composes inside a fully specified
# moment and decides nothing; dlgx_agent writes words that will be spoken on
# screen, invented where the source wrote none. That is the least constrained
# decision in the back half of the pipeline, not the most, and the tier tracks
# decision authority — so authored dialogue is grok however tightly the voice is
# already specified.
DEEPSEEK_WAVES: tuple[str, ...] = ("5", "6")
IMAGE_WAVES: tuple[str, ...] = ("1", "2")

# The two waves whose fan-out container is not in the table, because it is a
# property of the medium rather than of the agent. They are named as a pair
# because they resolve to the *same* container — the scope's wave-4 one — and a
# reader who finds only one of them named will assume the other has its own.
FRAME_WAVE = "6"
PATCH_WAVE = "7"

# The one wave the freedom tier gates. Under STRICT no call is made at all, and
# the emptiness of `dlgx_` is how a STRICT run is checked — an agent that ran and
# chose to emit nothing is indistinguishable from one that ran and drifted.
GATED_WAVE = "3.2"


@dataclass(frozen=True)
class AgentSpec:
    """Everything the runner needs to know about one agent, and nothing else.

    Nothing here describes what the agent should *say* — that is the role
    prompt's job and it lives in `agent_prompts/roles/`. This is dispatch
    information: when it runs, on what model, in what shape, and which of the
    uniform wave payload it cannot do without.
    """

    name: str                      # "cast_agent"
    wave: str                      # "1" "2" "2.5" "3" "3.2" "3.5" "4" "5" "6" "7"
    kind: str                      # declare | extract | index | interpret | compose | judge | render
    namespaces: tuple[str, ...]    # ("cast_", "age_", "xtr_", "crd_"); () at wave 7
    model: str                     # "grok-4.3" | "deepseek-v4"
    fanout: str                    # one of FANOUT_SHAPES
    fanout_over: str | None        # "loc_" | "cast_" | "chr_" | "scene_" | …
    # The two columns that only a `roster_then_each` agent fills in, and they
    # answer the one question a roster call cannot answer for itself: is what
    # comes back a set of nodes, or a plan? NODES for location_agent, whose
    # roster is the loc_ registry; ROSTER_PLAN for dlgx_agent, whose roster
    # declares exchanges and mints nothing. `roster_unit` names the plan's own
    # unit — the key each row numbers itself under — so the fan-out can label a
    # call `exchange 3` in the agent's own vocabulary.
    roster_emits: str | None       # NODES | ROSTER_PLAN | None
    roster_unit: str | None        # "exchange" for a plan; None otherwise
    load_bearing: tuple[str, ...]  # Context Assembly §2, plus SOURCE / SCOPE
    scope_sensitive: bool
    freedom_gated: bool            # True only for dlgx_agent — no call at all under STRICT
    reads_images: bool             # True only at waves 1 and 2
    patches_field: str | None      # wave 7 only: "position" | "light,weather" | "sound" | "state"
    emits: str                     # NODES | PATCHES
    # The second axis: what one fan-out unit is handed from the unit before it.
    # One of CHUNK_HANDOFFS. Only a per-chunk fan-out may declare anything but
    # `none`, because "the unit before it" is only defined where the units are
    # the ordered chunks of one delivered piece.
    chunk_handoff: str = HANDOFF_NONE

    @property
    def runs_chained(self) -> bool:
        """True where this agent's calls must run one after another, in order.

        Derived, never declared: a lens is chained exactly when what it is handed
        is a predecessor **call's** answer rather than material some earlier wave
        already wrote. Declaring the two separately would let somebody give a lens
        the previous chunk's exit state and leave it racing the call that writes
        it — which is the shape of the contract this column exists to close.
        """
        return self.chunk_handoff in CHAINED_HANDOFFS

    @property
    def composes_pictures(self) -> bool:
        """Does this agent author the pictures, or read back pictures somebody else authored?

        Derived, never declared, and it decides one thing: whether a working set
        resolves presence from the graph or inherits it from the compositions.

        `applies[]` says an extra or a crowd is canonically **in the event**. It
        does not say the camera can see them, and nothing upstream of a frame
        knows: that is the composition's decision, made against view, geometry,
        shot scale, staging, depth and occlusion. So the agent minting the
        picture needs the raw relation — it is the party making the call — and
        every agent downstream of it needs the *answer*, which is the presence
        the frames put in shot and is already written on the frames they are
        handed. A wave-9 clip planner that re-read `applies` would be restaging a
        scene wave 6 has already staged, and the two would disagree exactly where
        the composition had decided something: a crowd frame_agent judged
        unrevealable from a close against an isolating wall would walk back into
        the moving picture because the crowd is, factually, still in the room.
        """
        return bool(set(self.namespaces) & set(PICTURE_NAMESPACES))

    @property
    def patch_fields(self) -> tuple[str, ...]:
        """`patches_field` read as the set of field names it actually names.

        The contract types `patches_field` as a single string and
        `atmosphere_agent` owns two fields, so the comma is doing real work.
        Splitting it here rather than storing a tuple keeps the stored value
        verbatim to the contract while still letting the disjointness be
        checked, which is the only reason the field exists.
        """
        if not self.patches_field:
            return ()
        return tuple(part.strip() for part in self.patches_field.split(",") if part.strip())


def _spec(
    name: str,
    wave: str,
    kind: str,
    namespaces: tuple[str, ...],
    load_bearing: tuple[str, ...],
    *,
    fanout: str = FANOUT_NONE,
    fanout_over: str | None = None,
    roster_emits: str | None = None,
    roster_unit: str | None = None,
    scope_sensitive: bool = False,
    patches_field: str | None = None,
    chunk_handoff: str = HANDOFF_NONE,
) -> AgentSpec:
    """Build one row, deriving the columns that are properties of the wave.

    Model tier, image access and `emits` are not free choices per agent — they
    are consequences of where the agent sits. Deriving them means the table
    cannot say something the design does not, and a reviewer reads thirty rows
    of the things that genuinely vary.

    `roster_emits` is the one column that must be written out rather than
    derived, and it raises here when it disagrees with the fan-out shape. There
    is no default to fall back on: a roster whose shape nothing states is a
    roster the runner has to guess about, and the guess that was already in the
    system posted twelve fan-out units into the graph as nodes.
    """
    if (fanout == FANOUT_ROSTER_THEN_EACH) != (roster_emits is not None):
        raise ValueError(
            f"{name}: `roster_emits` says what a roster call returns and is set for "
            f"exactly the agents that make one. This row has fanout={fanout!r} and "
            f"roster_emits={roster_emits!r}."
        )
    if roster_emits is not None and roster_emits not in ROSTER_SHAPES:
        raise ValueError(
            f"{name}: roster_emits={roster_emits!r} is not one of {ROSTER_SHAPES}"
        )
    if (roster_emits == ROSTER_PLAN) != (roster_unit is not None):
        raise ValueError(
            f"{name}: a planning roster declares units in its own vocabulary and has "
            f"to name the key they are numbered under; nothing else has one. This row "
            f"has roster_emits={roster_emits!r} and roster_unit={roster_unit!r}."
        )
    if chunk_handoff not in CHUNK_HANDOFFS:
        raise ValueError(
            f"{name}: chunk_handoff={chunk_handoff!r} is not one of {CHUNK_HANDOFFS}"
        )
    if chunk_handoff != HANDOFF_NONE and fanout != FANOUT_PER_CHUNK:
        raise ValueError(
            f"{name}: a handoff is what one unit is given by *the unit before it*, and "
            f"only a per-chunk fan-out has an ordered predecessor to be given anything "
            f"by. This row has fanout={fanout!r} and chunk_handoff={chunk_handoff!r}."
        )
    return AgentSpec(
        name=name,
        wave=wave,
        kind=kind,
        namespaces=namespaces,
        model="deepseek-v4" if wave in DEEPSEEK_WAVES else "grok-4.3",
        fanout=fanout,
        fanout_over=fanout_over,
        roster_emits=roster_emits,
        roster_unit=roster_unit,
        load_bearing=load_bearing,
        scope_sensitive=scope_sensitive,
        freedom_gated=wave == GATED_WAVE,
        reads_images=wave in IMAGE_WAVES,
        patches_field=patches_field,
        # Wave 7 lenses and wave 9 video_prompt_agent emit patches, not nodes.
        emits=PATCHES if (wave == PATCH_WAVE or patches_field is not None) else NODES,
        chunk_handoff=chunk_handoff,
    )


_TABLE: tuple[AgentSpec, ...] = (
    # ---- Wave 1 · the ground · source only, five in parallel ---------------
    # Written first because everything downstream is described *inside* a
    # declared look, an idiom and a body. Reading images here rather than a
    # paraphrase of them is what resolves the qipao case correctly, and getting
    # it wrong at wave 1 is permanent.
    #
    # `synopsis_agent` is the fifth lens and the only one of the five that is not
    # a world-register lens. The other four answer a question about the WORLD —
    # the register, the spec, the way of living, the body — and three of the four
    # explicitly forbid themselves a reading of the story. Nothing in this system
    # knew what the story was: `chrono_agent` indexed 1,503 rows of a live source
    # into events having never been told what the piece was about, `scene_agent`
    # groups those events into scenes without knowing the shape it is grouping
    # toward, and the three lenses that do produce a reading all run at wave 3 or
    # later.
    #
    # It is here rather than beside them for a reason the other four do not need:
    # at wave 1 no registry exists, so there is no `cast_`, no `loc_`, no `chr_`
    # and no `dlg_` for a whole-piece reading to name. The one wave where such a
    # reading can be written is the one wave where it cannot become a second
    # index competing with `chr_`. See the `syn_` row in `canon._TABLE`.
    #
    # `scope_sensitive=False`, and that is the point rather than a default. Wave
    # 1 is in `SCOPE_SHARED_WAVES`, so this lens is called ONCE for a four-medium
    # project and its node is stored scope-independent — one synopsis reaching
    # the feature tail, the short tail, the comic tail and the trailer tail. A
    # scope-sensitive synopsis would be four readings of one story, which is the
    # failure this lens exists to prevent, arrived at from the other side.
    #
    # `fanout=none`: one call, one node, the whole piece.
    _spec("synopsis_agent", "1", "interpret", ("syn_",), (SOURCE,)),
    _spec("aesthetic_agent", "1", "interpret", ("aes_",), (SOURCE,)),
    _spec("visuals_agent", "1", "interpret", ("vis_",), (SOURCE,)),
    _spec("cultures_agent", "1", "interpret", ("cul_",), (SOURCE,)),
    _spec("species_agent", "1", "declare", ("spc_",), (SOURCE,)),

    # ---- Wave 2 · entities · three in parallel -----------------------------
    # These three are blind to each other and their inputs are wave 1's, which is
    # what makes the wave parallel. It also means **neither of the two lenses that
    # reference each other can hold the other's id**: `cast_agent` says where a
    # fixed extra stands and `location_agent` says whose account a remembered
    # place rests on, and each namespace is being minted in the call the other
    # cannot see. Requiring an id in either field was requiring something the
    # payload cannot contain — so both fields carry a coordinate-backed reference
    # instead, the source's own expression with its first-use coordinate, and
    # `store.refs.resolve_references` joins them once both registries are whole.
    # `load_bearing` is unchanged and that is the point: the reference is what
    # makes wave-1 inputs sufficient, rather than a sequencing step making them
    # unnecessary.
    #
    # One call, and it stays one call. The role prompt used to describe a
    # roster-then-per-cast mode for a large cast and nothing could ever select
    # it: this row is `fanout: none`, the ask for a lens with no fan-out says
    # *this is your only call*, and no shape in this table turns a fan-out on
    # from a count. The live run is the size argument — thirteen nodes, one call,
    # `finish_reason: stop`, 5,302 output tokens against a ceiling of 131,072.
    # The two reasons this lens is one call are both about seeing everything at
    # once: identity resolves whole, and voices are written against each other.
    # A per-cast fan-out would spend twelve calls to lose both.
    # Featured principals only. Extras (`xtr_`) and crowds (`crd_`) are
    # discovered after chrono by `presence_agent`, so they can map onto `chr_`
    # the same way states map wardrobe onto events. A wave-2 roster cannot
    # honestly answer "how many people are in this room" before the rooms of
    # the story exist as events.
    _spec("cast_agent", "2", "declare",
          ("cast_", "age_"),
          (SOURCE, "cul_", "aes_", "spc_")),
    # The roster call comes first because containment and scale need the whole
    # set of places in view before any one of them can be wrapped. Same reason
    # cast resolves identity in one call: aliases only collapse or split
    # correctly when the whole cast is visible at once.
    #
    # Its roster MINTS: every row is a `loc_` node with a real id, and the
    # fan-out reads them back out of the store to decide what to ask about next.
    # That is the opposite of wave 3.2's roster and the difference is stated on
    # both rows rather than inferred from either.
    _spec("location_agent", "2", "declare",
          ("loc_", "subloc_"),
          (SOURCE, "cul_", "aes_", "vis_"),
          fanout=FANOUT_ROSTER_THEN_EACH, fanout_over="loc_",
          roster_emits=NODES),
    _spec("prop_agent", "2", "declare",
          ("prop_", "mode_"),
          (SOURCE, "cul_", "aes_")),

    # ---- Wave 2.5 · dialogue · alone ---------------------------------------
    # Alone between two waves because `dlg_` is a vocabulary everything after it
    # writes in, and a language has to exist before anyone can be asked to speak
    # it. Running here also primes wave 3's cache over the same prefix.
    #
    # One call over the whole source. It used to loop on `has_more`, and seven
    # passes of it reached roughly 60% of the speech in the source: the largest
    # was 23,050 output tokens and the six around it averaged under 3,000, which
    # is not an agent running out of room, it is an agent stopping because
    # stopping was on offer. Nothing asks it again now, and it is told so.
    _spec("dialogue_agent", "2.5", "extract",
          ("dlg_",),
          (SOURCE, "cast_")),

    # ---- Wave 2.7 · story-space · alone, and before the index ---------------
    # Where everybody is, and what physical continuity connects one position to
    # the next. It runs HERE and the position is the whole of the row.
    #
    # `movement_action_agent` used to carry this at 3.5, and carrying it there
    # made it a reconstruction: the event index was already fixed, so a lens
    # discovering that a conversation continued down a hallway, that somebody
    # stormed out into somewhere, or that a character turns up two scenes later
    # in a room nothing walked them to, could record the finding and could not
    # act on it. `chr_` was minted. What the events ARE had been decided by an
    # agent that did not know any of it.
    #
    # So the ordering is the fix rather than a preference. Choreography answers
    # *where are they and how did they physically get here* before chrono decides
    # what happens and where the event boundaries fall, and chrono is
    # load-bearing on it below. There is no loop to check for: `cho_` is minted
    # at 2.7 and `chr_` at 3, and a namespace cannot read a wave later than its
    # own — which is a property of the payload rule, not a promise in a prompt.
    #
    # Alone in its wave for the same reason dialogue is alone in 2.5: one call
    # over the whole source. Continuity is a single walk from the first page to
    # the last, and a fan-out over anything would hand each call a piece of a
    # path and ask it not to notice the joins.
    #
    # Reads `dlg_` because half of story-space continuity is in the speech —
    # whether an exchange keeps going while two people are walking is answerable
    # from the lines and their coordinates and from very little else.
    _spec("choreography_agent", "2.7", "extract",
          ("cho_",),
          (SOURCE, "cast_", "xtr_", "crd_", "loc_", "subloc_", "prop_", "dlg_")),

    # The semantic map, merged and moved up beside story-space. `narrative_agent`
    # and `thematic_agent` ran as blind siblings at wave 3 over the same moments,
    # asking two halves of one question — what the story turns on, and what it is
    # arguing through those turns — and the second cannot be answered honestly
    # without the first in hand. So it was duplicated interpretation, twice
    # billed, with no mechanism to reconcile the two readings when they diverged.
    #
    # Moving it here is the same correction the row above is. At wave 3 it ran
    # BESIDE chrono, so the agent deciding what an event IS could not see which
    # turns were indispensable — and an index that cannot see them swallows a key
    # turn inside an oversized event, or splits one into fragments, with nothing
    # downstream able to tell that it happened.
    #
    # A blind sibling of choreography and that is correct: neither reads the
    # other, one is physical and one is semantic, and they share a cache prefix.
    # The whole of the dependency is that chrono reads both.
    _spec("thematic_agent", "2.7", "interpret",
          ("nar_", "ke_", "cfl_", "thm_"),
          (SOURCE, "cast_", "loc_", "prop_", "dlg_")),

    # ---- Wave 3 · six blind lenses -----------------------------------------
    # chrono is the only scope-sensitive agent in this wave, and the only one in
    # the first half of the pipeline. Scope reaches it as an
    # `event_grain_directive` — a logic that defines what one event *is*, never
    # a cap on how many there may be. Everything reading chr_ branches with it;
    # the other five lenses stay shared across every medium.
    #
    # One call over the whole source, for the same reason dialogue is: its three
    # continuation passes spent 8,006 output tokens between them against a
    # ceiling of 131,072, and the third of them restarted mid-source and broke
    # `lane_seq` monotonicity. An index is the one artifact where a resumption
    # that loses its place is invisible — a truncated index looks exactly like a
    # finished one — so it gets the call that has the whole source in view.
    # `cho_` is load-bearing and it is the point of the whole split. An index
    # that cannot see the physical continuity cannot represent a conversation in
    # motion, an exit with a destination, a traversal, or the bridge a story
    # needs when the prose elides one — it indexes two people talking in a
    # kitchen and then, with nothing in between, one of them at a sink.
    _spec("chrono_agent", "3", "index",
          ("chr_", "lane_"),
          (SOURCE, "cast_", "loc_", "prop_", "dlg_", "cho_",
           "nar_", "ke_", "cfl_", "thm_", SCOPE),
          scope_sensitive=True),
    _spec("relation_agent", "3", "extract",
          ("rel_",),
          (SOURCE, "cast_", "dlg_")),
    _spec("faction_agent", "3", "declare",
          ("fac_",),
          (SOURCE, "cast_", "cul_")),
    _spec("lore_agent", "3", "interpret",
          ("lore_",),
          (SOURCE, "loc_", "prop_", "cul_", "dlg_")),

    # ---- Wave 3.2 · authored dialogue · alone, and the only gated wave ------
    # It writes the lines the source never wrote down, and it is the only agent
    # in the system that writes words a character says. After wave 3 because a
    # line cannot be written by someone who does not know how these people stand
    # to each other — rel_, fac_, nar_, cfl_, chr_ and the whole dlg_ extract are
    # the brief, and they are complete only at the end of 3. Before 3.5 because
    # everything at 3.5 reads dialogue as evidence and would otherwise read half
    # of it.
    #
    # Fan-out is roster-then-each over EXCHANGES rather than per event, and the
    # reason is not cost: a line written blind to the line before it answers
    # nobody. `fanout_over` is None because an exchange is a label inside this
    # agent's own roster file, not a graph namespace anything else can address.
    #
    # Which is exactly why its roster is a PLAN and not nodes. An exchange is a
    # fan-out unit: nothing in the graph points at one, it mints nothing, and it
    # appears in no namespace, so its number is an integer that must not be
    # written in a form that looks like a cid. Left unstated, the envelope only
    # offered `nodes[]`, the roster call had nowhere else to put its rows, and a
    # live run posted twelve `dlgx_ex_0001`-shaped ids into the graph.
    #
    # It is scope-sensitive because it reads chr_, and that is correct rather
    # than a compromise: a trailer's authored stinger and a feature's authored
    # scene are different writing, not the same line at a different length.
    _spec("dlgx_agent", "3.2", "compose",
          ("dlgx_",),
          ("cast_", "dlg_", "chr_", "rel_", "cfl_"),
          fanout=FANOUT_ROSTER_THEN_EACH,
          roster_emits=ROSTER_PLAN, roster_unit="exchange",
          scope_sensitive=True),

    # ---- Wave 3.5 · cross-reading · reads wave 3, nothing reads the source --
    # All four read chr_, so all four branch with chrono. The roster still calls
    # 3.5 "the last scope-independent wave"; Context Assembly §3 revises that
    # when it moves scope up to chrono, and the revision is the later word.
    # The three that read dialogue as evidence all read BOTH namespaces. An
    # agent reading only `dlg_` silently drops every line authored at 3.2, which
    # under CREATIVE could be most of the dialogue in the piece.
    _spec("arc_agent", "3.5", "interpret",
          ("arc_",),
          ("rel_", "chr_", "cast_", "dlg_", "dlgx_", "fac_"),
          fanout=FANOUT_PER_ENTITY, fanout_over="cast_", scope_sensitive=True),
    _spec("viewer_agent", "3.5", "interpret",
          ("vw_",),
          ("chr_", "nar_", "dlg_", "dlgx_", "lore_"),
          scope_sensitive=True),
    # Motion is authored here rather than beside frame_agent because a frame is
    # an instant sampled from a motion. Authoring it early is also what gets the
    # trailer motion at all, since the trailer skips wave 5 entirely.
    # Narrowed, and stronger for it. Macro whereabouts moved to `cho_` at 2.7,
    # where it can still change the index; what is left here is the whole of the
    # event-local layer — how THIS indexed happening is physically performed, by
    # these bodies, in a place choreography has already established them in.
    # Reaches, recoils, handoffs, prop and environment interaction, actor-to-actor
    # contact, the reaction that carries meaning, anticipation → execution →
    # aftermath. It reads `cho_` so it knows where the bodies already are and
    # does not re-derive it, and `xtr_`/`crd_` because an event with a crowd in it
    # is performed by the crowd too.
    _spec("movement_action_agent", "3.5", "compose",
          ("mov_",),
          ("chr_", "cho_", "loc_", "subloc_", "cast_", "xtr_", "crd_", "prop_", "rel_"),
          fanout=FANOUT_PER_ENTITY, fanout_over="chr_", scope_sensitive=True),
    # Discoverer: wardrobe bases + condition overlays after chrono (lane-aware
    # applies). Cast supplies body only — no states[] list to honour. Also mints
    # optional state_trigger_ owned by a chr_ for mid-event flips.
    _spec("states_agent", "3.5", "compose",
          ("state_", "state_trigger_"),
          ("cast_", "age_", "cul_", "fac_", "lane_", "chr_", "prop_", "mov_", SOURCE),
          scope_sensitive=True),
    # Discoverer: extras and crowds after chrono. Cast already named principals;
    # this lens fills every room that would otherwise render empty — patrons,
    # street masses, interchangeable bodies — and routes each onto the `chr_`
    # events they occupy (`applies[]`), with free-prose `how_many` headcounts.
    _spec("presence_agent", "3.5", "compose",
          ("xtr_", "crd_"),
          ("chr_", "lane_", "cast_", "spc_", "loc_", "subloc_", "dlg_", SOURCE),
          scope_sensitive=True),

    # ---- Wave 4 · segmentation · exclusive, never siblings -----------------
    # Three branches, one of which runs. `agents_for` resolves which from the
    # scope; the other two are not "skipped", they are a different medium.
    # Wave 4 hub: pick nar_, bag matching chr_ (which already carry mode-A
    # dialogue[] claims). Dialogue is NOT re-claimed here — beat opens chr
    # excerpts and places claimed dlg_ ids only.
    _spec("scene_agent", "4", "compose",
          ("scene_",),
          ("syn_", "chr_", "nar_", "ke_", "arc_", "vw_", SCOPE),
          scope_sensitive=True),
    _spec("cuts_agent", "4", "compose",
          ("cut_",),
          ("syn_", "chr_", "nar_", "ke_", "arc_", "vw_", SCOPE),
          scope_sensitive=True),
    _spec("page_agent", "4", "compose",
          ("page_",),
          ("syn_", "chr_", "nar_", "ke_", "arc_", "vw_", SCOPE),
          scope_sensitive=True),

    # ---- Wave 5 · atoms · exclusive, then a fan-out ------------------------
    # The trailer has no agent here and that is the point of the trailer:
    # running a cut through beats would rebuild the chronology the cut exists to
    # break. `agents_for("5", trailer)` returns nothing at all.
    _spec("beat_agent", "5", "compose",
          ("beat_", "evt_"),
          # `nar_` is load-bearing: the role uses narrative threads to weight
          # which chr_ open wide vs stay thin. Without it the working set cannot
          # join threads and weight advice is cold-prefix-only (Prompt Fix Pack P7).
          ("scene_", "chr_", "dlg_", "dlgx_", "mov_", "nar_"),
          fanout=FANOUT_PER_ENTITY, fanout_over="scene_", scope_sensitive=True),
    _spec("panel_agent", "5", "compose",
          ("panel_",),
          ("page_", "chr_", "dlg_", "dlgx_", "mov_"),
          fanout=FANOUT_PER_ENTITY, fanout_over="page_", scope_sensitive=True),

    # ---- Wave 6 · frames · one call per chunk, the chunk waves 5 and 7 use --
    # One call per unit of the scope's wave-4 container — a scene_ for film, a
    # page_ for comic, a cut_ for trailer — so `fanout_over` is left unresolved
    # in the table and filled in by `fanout_over_for`. Writing one of the three
    # here would be a table that is right for one medium and silently wrong for
    # two.
    #
    # This used to be one call per unit of the scope's `frame_unit` — evt_,
    # panel_, cut_ — the largest fan-out in the system, and every frame in it was
    # composed blind to the frames either side of it. `frame_unit` still says
    # what one frame is a picture *of*; it says neither how many calls carry them
    # nor how many of them there are.
    #
    # A chunk call authors every frame for its scene, in delivery order. That is
    # NOT one per event: under a film scope an `evt_` may be covered by one, two
    # or three frames — a wide, a detail, a reaction — because `evt_` is the unit
    # of happening and `frame_` is the unit of rendering. `ScopePolicy` carries
    # the per-scope number; under comic and trailer it is one, because a panel and
    # a shot are each already a single picture.
    #
    # `frame_` is ordinal in delivery order across the whole piece, so the frames
    # of one event are consecutive. Wave 7 depends on that: its four lenses read
    # a chunk's frames in order, and an undefined order inside an event does not
    # make them fail, it makes them report clean against an arbitrary sequence.
    #
    # `beat_`, `evt_`, `panel_` and `subloc_` join the list because the role
    # prompt already promised them at segment 9 — "its events in order, and for
    # each one its beat, its `mov_`, its `dlg_` and `dlgx_` ids", and "the `loc_`
    # wrap supplies what is on the side the camera faces". The column is what
    # `runner._working_set_lines` joins on, so a promise missing from it is a
    # promise segment 9 does not keep.
    #
    # All three atom namespaces are named because the scope decides which one
    # this run has: `evt_` under film, `panel_` under comic, and under trailer
    # the shots are fields on the `cut_` that IS the chunk. Naming the two that
    # do not apply costs nothing — a namespace no agent minted resolves to no
    # nodes — and naming only one would be a table right for a single medium.
    # `xtr_` and `crd_` are load-bearing and their absence was the same silent
    # contract failure `subloc_` was, one namespace further out. The role prompt
    # has named them in `subjects[]` since it was written — "`cast_` at an `age_`,
    # plus `xtr_` and `crd_` ids" — and the working set is filtered strictly to
    # this list, so every extra and every crowd in the piece was dropped before
    # the call that composes the picture they stand in. A frame cannot put a body
    # in shot that its payload does not contain, and nothing downstream reports
    # the absence, because a room composed empty is a room that reads as empty.
    #
    # Neither of them arrives the way anything else on this list does, which is
    # why adding the prefixes is necessary and not sufficient. Presence is owned
    # by nothing and named by nothing: it reaches the chunk through `applies[]`,
    # written on the crowd and pointing at the events. `working_set.resolve`
    # walks that relation as a third hop; see the module docstring.
    _spec("frame_agent", "6", "render",
          ("frame_",),
          ("beat_", "evt_", "panel_", "mov_", "loc_", "subloc_", "state_",
           "dlg_", "dlgx_", "xtr_", "crd_", "arc_", "vis_"),
          fanout=FANOUT_PER_CHUNK, scope_sensitive=True),

    # ---- Wave 7 · frame lenses · four in parallel over one chunk -----------
    # These mint nothing. They patch DISJOINT fields on frame_ nodes, and the
    # disjointness is the entire reason four lenses can pass over the same nodes
    # at once with no merge step. It is encoded rather than left to the role
    # prompts so a test can prove it.
    #
    # The chunk is the scope's wave-4 container — one scene_, one page_, one
    # cut_ — resolved by `fanout_over_for`, and it is the same container wave 6
    # composed over. These lenses check across exactly the span the frames were
    # authored across.
    #
    # And these are grok, not deepseek. A patch is small; continuity across a
    # chunk is judgment, and this is the last chance to catch a break.
    #
    # The `chunk_handoff` column is the second axis and it is what makes three of
    # these four role prompts true. Disjoint fields are why they can all write at
    # once; the handoff is why one of them cannot all *run* at once.
    #
    # A chunk boundary is a cut, and the frame either side of it is the one pair
    # a per-chunk lens structurally cannot check. Wave 6 wrote every frame before
    # wave 7 opened, so handing over the previous chunk's last frame costs no
    # ordering whatsoever — this lens checks the cut *into* its chunk and its
    # interior work stays as parallel as it ever was.
    #
    # `subloc_` is load-bearing and its absence was a silent contract failure.
    # A frame's `location` is usually a sub-location — the counting house floor,
    # the food terrace — and `working_set.prefixes_for` filters strictly to the
    # declared list, so a `subloc_` id resolved to nothing and was dropped with no
    # report. The role prompt promised the `loc_` *and* `subloc_` wraps "arrive
    # resolved"; across the live run, 0 of 33 blocking prompts carried one, while
    # 262 frames sit in a sub-location. This lens is the one asked where a body
    # stands relative to what a room contains, and the sub-location is what says
    # a room contains anything.
    #
    # Two fields, and it is the only lens here with two. `position` is the
    # staging — where every body and prop stands, how posed, relative to each
    # other and to the room. `bearing` is where the camera stands for the run,
    # chunk-scoped and qualified by the place, because camera stability is a
    # property of a run of shots and not of one picture.
    #
    # `view` is NOT here and that is the whole ownership decision. frame_agent
    # keeps it: `view` says what is in front of the camera and is one of the four
    # terms of a composition, it is written as an edge as well as a field, and
    # atmosphere_agent structurally needs to read it at the instant blocking
    # would be writing it — `PATCH_FIELDS` is withheld from every wave-7 slice,
    # so making `view` blocking's field would hand atmosphere a superseded value
    # with no way to know it was superseded.
    # load_bearing includes panel_ so comic no-frame working sets join pictures.
    _spec("blocking_agent", "7", "render", (),
          ("frame_", "panel_", "mov_", "loc_", "subloc_", SOURCE),
          fanout=FANOUT_PER_CHUNK, scope_sensitive=True,
          patches_field="position,bearing",
          chunk_handoff=HANDOFF_BOUNDARY_FRAME),
    _spec("atmosphere_agent", "7", "render", (),
          ("frame_", "panel_", "aes_", "vis_", "chr_"),
          fanout=FANOUT_PER_CHUNK, scope_sensitive=True, patches_field="light,weather"),
    _spec("sfx_agent", "7", "render", (),
          ("frame_", "panel_", "mov_", "dlg_", "dlgx_", "aes_"),
          fanout=FANOUT_PER_CHUNK, scope_sensitive=True, patches_field="sound"),
    # state_tracker_agent REMOVED (P10 / Plan §6b). Appearance continuity is a
    # graph walk: frame/panel → unit → chr → state (states_agent edges cause→chr
    # at 3.5). No chained wave-7 wardrobe pass.
    #
    # ---- Wave 8 · package_agent · mechanical assemble, never LLM-dispatched
    # Owns media_ / image_ / sound_ / video_. `agents_for("8")` returns [];
    # `package.media.assemble` mints the tree from picture nodes at package time.
    _spec("package_agent", "8", "render",
          ("media_", "image_", "sound_", "video_"),
          ("frame_", "panel_", "dlg_", "dlgx_", "mov_", "state_", "chr_")),
    # ---- Wave 9 · video_prompt_agent · frame-local clip/extension plans
    # After media assemble: one call per wave-4 container. Patches a distinct
    # primary prompt, ordered continuation prompts, and timing plan onto every
    # video_{frame}. Reads the full container + every picture/edge + complete
    # image/video/sound leaves + mov_ movement/action/performance output.
    # Fan-out unit is the scope's wave-4 container (scene/page/cut).
    #
    # `xtr_` and `crd_` are here so the extras and the crowd a frame put in shot
    # arrive as objects rather than as bare ids in `subjects[]` — the clip has to
    # keep an extra's identity across a cut and a crowd's density and character
    # across a primary-to-extension handoff, and neither is knowable from an id.
    # They arrive through the FORWARD hop only: `composes_pictures` is False
    # here, so the working set reads the presence the frames manifested and never
    # the `applies[]` relation behind it. Inheriting the composition is the whole
    # point — a crowd wave 6 judged unrevealable is not a crowd wave 9 may put
    # back, and re-reading applicability is exactly how it would.
    _spec("video_prompt_agent", "9", "render", (),
          ("video_", "media_", "image_", "sound_", "frame_", "panel_",
           "scene_", "page_", "cut_", "mov_", "dlg_", "dlgx_", "aes_", "cast_",
           "xtr_", "crd_", "arc_"),
          fanout=FANOUT_PER_CHUNK, scope_sensitive=True,
          patches_field="video_prompt,video_extension_prompts,video_prompt_plan"),
)


AGENTS: dict[str, AgentSpec] = {spec.name: spec for spec in _TABLE}

# Default picture namespaces wave 7 may patch. **Scope-sensitive override:**
# under comic, `panel_` is the picture (no frame mint); use `patch_targets_for`.
# Film/trailer still mint `frame_` at wave 6.
PATCH_TARGETS: tuple[str, ...] = ("frame_", "panel_")

# Every field any wave-7 lens writes, in table order. Derived for the same reason
# PATCH_TARGETS is, and read by the slice builder: a frame shown to one lens is
# shown **as wave 6 composed it**, with all of these withheld. Three siblings are
# patching the same nodes right now and which of their writes have landed by the
# time this call is assembled is a fact about scheduling, not about the graph —
# so a slice that carried them would hand an agent told it is blind to its
# siblings a partial, non-reproducible view of exactly their output.
PATCH_FIELDS: tuple[str, ...] = tuple(
    dict.fromkeys(
        field for spec in _TABLE if spec.wave == PATCH_WAVE for field in spec.patch_fields
    )
)

# Wave 0 (intake) and wave 8 (package) are mechanical and have no agents; they
# are in the order because the runner walks it, and a wave with nothing to
# dispatch is not the same thing as a wave that does not exist.
# Wave 9 dispatches video_prompt_agent (after package has minted video_ leaves).
WAVE_ORDER: tuple[str, ...] = (
    "1", "2", "2.5", "2.7", "3", "3.2", "3.5", "4", "5", "6", "7", "8", "9",
)

# The waves where the medium branches — the waves a per-scope run has to file its
# artifacts under, because it makes a *different* call there for every scope.
#
# Derived from the table rather than listed beside it, so that making an agent
# scope-sensitive files its wave's artifacts per medium without a second edit
# somewhere else agreeing to it. Today: 3 (chrono), 3.2, 3.5, 4, 5, 6, 7.
#
# It is a property of the WAVE and not of the agent, and that is the whole of the
# rule. Five of wave 3's six lenses are scope-blind and their payloads are
# byte-identical across four media — and they are still four separate calls,
# billed four times, answered four times by a model that is not deterministic.
# Filing them under one path would leave three of the four answers unreadable,
# which is the fault this exists to stop, just with a smaller blast radius. A
# scope directory here says *this call was made during the comic run*; it does
# not claim the payload differed.
SCOPE_BRANCHING_WAVES: tuple[str, ...] = tuple(
    wave
    for wave in WAVE_ORDER
    if any(spec.scope_sensitive for spec in _TABLE if spec.wave == wave)
)

#: Its complement over the waves that dispatch anything: one call, one artifact,
#: one medium-independent answer every cut is built on. Scoping these would claim
#: four calls happened where one did, and would break the cache story that makes
#: a shared spine worth having.
SCOPE_SHARED_WAVES: tuple[str, ...] = tuple(
    wave
    for wave in WAVE_ORDER
    if wave not in SCOPE_BRANCHING_WAVES
    and any(spec.wave == wave for spec in _TABLE)
)


# --------------------------------------------------------------------------- #
# Resolution
# --------------------------------------------------------------------------- #

def owner_of_namespace(prefix: str) -> str:
    """The single agent that mints in this prefix.

    Raises KeyError for a prefix no agent owns, because returning an empty
    string would let a caller print it into a report as though somebody owned
    it. Every prefix in Canon and Naming §6 now has exactly one owner here,
    including `dlgx_` — `dlgx_agent`, at wave 3.2.
    """
    for spec in _TABLE:
        if prefix in spec.namespaces:
            return spec.name
    raise KeyError(f"no agent in the v1.5 roster mints {prefix!r}")


def fanout_over_for(spec: AgentSpec, policy: "RunPolicy") -> str | None:
    """What this agent fans out over, once the scope has answered.

    Waves 6 and 7 are the two that cannot write their container into the table,
    because it is a property of the medium — and it is the *same* container for
    both: the scope's wave-4 container, a `scene_` or a `page_` or a `cut_`. One
    branch, not two that happen to agree. Everything else already carries its own
    answer and is returned unchanged.

    This resolves; it does not decide. The scope supplied the container.
    """
    if spec.fanout_over is not None:
        return spec.fanout_over
    if spec.fanout == FANOUT_NONE:
        return None
    # Waves 6, 7, and 9 fan out over the medium's wave-4 container
    # (scene_ / page_ / cut_). Wave 9 is video_prompt_agent after package.
    if spec.wave in (FRAME_WAVE, PATCH_WAVE, "9"):
        return _chunk_prefix(policy)
    return None


def _chunk_prefix(policy: "RunPolicy") -> str:
    """The namespace of the scope's wave-4 container: scene_ | page_ | cut_."""
    branch = _wave4_spec(policy)
    return branch.namespaces[0]


def _wave4_spec(policy: "RunPolicy") -> AgentSpec:
    name = policy.scope.wave4_agent
    spec = AGENTS.get(name)
    if spec is None:
        raise ValueError(
            f"scope {policy.scope.name!r} names {name!r} at wave 4, and no agent "
            f"by that name is in the roster"
        )
    return spec


def _resolved(spec: AgentSpec, policy: "RunPolicy") -> AgentSpec:
    """The spec with its scope-dependent fan-out container filled in.

    Returns the table's own object untouched wherever there is nothing to
    resolve, so identity holds for the twenty-three specs that are the same in
    every medium.
    """
    over = fanout_over_for(spec, policy)
    if over == spec.fanout_over:
        return spec
    return replace(spec, fanout_over=over)


def agents_at(wave: str) -> list[AgentSpec]:
    """Every agent declared at this wave, scope-blind, in table order.

    Both wave-4 siblings that will not run and both wave-5 branches appear here.
    This is the roster view; `agents_for` is the dispatch view.
    """
    return [spec for spec in _TABLE if spec.wave == wave]


def agents_for(wave: str, policy: "RunPolicy") -> list[AgentSpec]:
    """The agents this run dispatches at this wave, in order.

    Resolves the three places where the run, rather than the prompt, decides the
    roster:

    - **Wave 3.2 is gated by the freedom tier.** Under STRICT it returns an empty
      list: no call is made. Not a call that emits nothing — the emptiness of
      `dlgx_` is the only way a STRICT run can be checked, and an agent that ran
      and chose to emit nothing is indistinguishable from one that ran and
      drifted. It is the only wave the tier gates; everywhere else the tier is a
      directive in segment 7 and the agent decides.
    - **Wave 4 is exclusive.** scene (film), cuts (trailer) or page (comic) —
      never siblings. One agent, always.
    - **Wave 5 is skipped by the trailer.** An empty list, not a stand-in. A cut
      goes straight to frames, because the scene → beat → frame cascade
      manufactures chronology and a trailer exists to break it.

    It also fills in `fanout_over` for waves 6 and 7, whose fan-out container is
    a property of the scope rather than of the agent. See `fanout_over_for`.
    **Wave 6 is skipped under comic** — panel_ is the picture.

    Waves 1, 2, 2.5, 3 and 3.5 run their full roster in every medium. Wave 8 is
    the mechanical package and has no agents; it returns an empty list rather
    than raising, because a wave that legitimately dispatches nothing is not an
    error. A wave that is not in `WAVE_ORDER` is, and raises — a runner asking
    for wave "3.6" has a bug, and answering it with silence would hide the bug
    behind a wave that ran no agents and reported success.
    """
    if wave not in WAVE_ORDER:
        raise ValueError(
            f"{wave!r} is not a wave; the pipeline runs " + " ".join(WAVE_ORDER)
        )
    if wave == GATED_WAVE and not policy.runs_freedom_gated():
        return []
    if wave == "4":
        return [_resolved(_wave4_spec(policy), policy)]
    if wave == "5":
        name = policy.scope.wave5_agent
        if name is None:
            return []
        spec = AGENTS.get(name)
        if spec is None:
            raise ValueError(
                f"scope {policy.scope.name!r} names {name!r} at wave 5, and no "
                f"agent by that name is in the roster"
            )
        return [_resolved(spec, policy)]
    if wave == FRAME_WAVE and picture_wave_for(policy) == "5":
        # Comic no-frame: panels already minted at wave 5.
        return []
    if wave == "8":
        # Mechanical package: assemble() mints media_/image_/sound_/video_
        # without an LLM call. package_agent owns the namespaces only.
        return []
    # Wave 9: video_prompt_agent — LLM (or mechanical baseline at package time).
    return [_resolved(spec, policy) for spec in _TABLE if spec.wave == wave]


def picture_wave_for(policy: "RunPolicy") -> str:
    """Which wave mints the medium's picture nodes: 6 (frame_) or 5 (panel_)."""
    if policy.scope.wave5_agent == "panel_agent":
        return "5"
    return FRAME_WAVE


def patch_targets_for(policy: "RunPolicy") -> tuple[str, ...]:
    """Namespaces wave 7 may patch under this scope.

    Film/trailer: frame_. Comic: panel_ only (comic no-frame).
    """
    if policy.scope.wave5_agent == "panel_agent":
        return ("panel_",)
    return ("frame_",)
