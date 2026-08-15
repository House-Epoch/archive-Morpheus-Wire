"""The payload, assembled most-stable-first.

One rule governs the whole module: **nothing variable may appear before anything
stable.** Segments are emitted in index order 1, 2, 2.5, 3, 4, 4.5, 5, 6, 7, 8,
9, 9.5, 10 and `build` raises rather than emit them any other way, because a
single segment out of order silently un-caches every call behind it and nothing
downstream can tell — the answers still come back, they just cost ten times as
much.

Four consequences worth stating on their own, because each of them is a thing
somebody will otherwise "improve":

**The role prompt is segment 7, in the user turn.** Not a per-agent system
message. A system message sits in front of the source, so six lenses over one
wave become six different prefixes and each of them pays for the whole
manuscript. Segment 1 is `GENERIC_SYSTEM` and it is the same string for every
agent in the system.

**The run policy is segment 2.5, and the role anchor is segment 9.5.** Both are
about where a sentence lands rather than what it says, and both used to be
wrong in the same place.

The resolved run policy — the bands, the tier, the grain, the invention
permissions — is a per-*run* constant: it is byte-identical for every agent in
the system, because it is composed from the policy and the source size and from
nothing about the agent. It used to be appended to segment 7, per agent,
uncached, twenty-nine times over. Worse than the cost: it sat **after** the role
prompt's failure-mode section, in the recency slot, and it contradicts about
eleven role prompts outright — it tells `lore_agent` that invention is allowed
where the role says leave the gap, tells `chrono_agent` to merge until it fits
where the role says an index has no ceiling, and tells `location_agent` to write
cardinal views and unevidenced atmosphere, which are that agent's two most
emphasised prohibitions. Whatever a reader thinks of those tensions, the
last-word position is the worst place to resolve them, and it was resolving them
by accident. At 2.5 the block is read once as run framing, before the registries,
and it is inside the shared cacheable region where a byte-identical string
belongs.

That leaves the recency slot empty, and a 78k–150k token payload with the
agent's actual job at segment 7 needs something in it. Segment 9.5 is the **role
anchor**: two hundred to three hundred tokens carrying this agent's one-sentence
job, its single strongest failure mode and its one namespace, immediately before
the ask. It is derived mechanically from the role prompt's own opening line and
its first named failure — see `agents.roles.role_anchor` — so it cannot drift
from the prompt it summarises, and it is free in cache terms because everything
from segment 9 down is per-call already.

**`prefix_hash` covers segments 1..8.** That is the fan-out assertion: every call
of one agent's fan-out varies segments 9 and 10 only, so a differing hash is a
bug in this module and the runner stops the run over it. It is deliberately not
the cross-agent property — segment 7 differs between two agents by definition.
The part every agent in a wave shares is segments 1..6, and `shared_prefix_hash`
is that, so both properties can be asserted rather than argued about.

**Images ride at waves 1 and 2 only.** By 2.5 an image has become nodes, and
nothing downstream sees pixels — one of the two DeepSeek waves would reject them
outright anyway. Passing images for a later wave raises here rather than being
quietly dropped, because a dropped image is a source file that silently never got
read.

Slicing is not ranking. Segment 9 carries whatever the caller was told to carry;
this module never chooses what is relevant, never trims to fit and never pads.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from storyatom.context.standing import GENERIC_SYSTEM

if TYPE_CHECKING:  # every one of these is an annotation only
    from storyatom.intake.grid import Grid
    from storyatom.policy import RunPolicy
    from storyatom.store.db import Store
    from storyatom.waves.spec import AgentSpec

__all__ = [
    "IMAGE_WAVES",
    "SEGMENT_ORDER",
    "SEG_ANCHOR",
    "SEG_ASK",
    "SEG_CUT",
    "SEG_CHOREOGRAPHY",
    "SEG_DIALOGUE",
    "SEG_LENSES",
    "SEG_MANDATE",
    "SEG_POLICY",
    "SEG_ROLE",
    "SEG_SLICE",
    "SEG_SOURCE",
    "SEG_SYSTEM",
    "SEG_WAVE1",
    "SEG_WAVE2",
    "SHARED_THROUGH",
    "PREFIX_THROUGH",
    "Payload",
    "Segment",
    "build",
    "wave_number",
]

SEG_SYSTEM = 1.0      # the generic framing — identical for every agent
SEG_SOURCE = 2.0      # the normalized source
SEG_POLICY = 2.5      # the resolved run policy — identical for every agent
SEG_WAVE1 = 3.0       # wave-1 registries
SEG_WAVE2 = 4.0       # wave-2 registries
SEG_DIALOGUE = 4.5    # the dialogue extract — "4b" in Context Assembly §1
SEG_CHOREOGRAPHY = 4.75  # story-space continuity — "4c" in Context Assembly §1
SEG_LENSES = 5.0      # wave-3 registries
SEG_CUT = 6.0         # the cut so far
SEG_ROLE = 7.0        # the role prompt — in the USER turn, never the system one
SEG_MANDATE = 8.0     # output mandate and shape
SEG_SLICE = 9.0       # the per-item slice
SEG_ANCHOR = 9.5      # the role anchor — the job, restated, in the recency slot
SEG_ASK = 10.0        # the ask, one line

SEGMENT_ORDER: tuple[float, ...] = (
    SEG_SYSTEM, SEG_SOURCE, SEG_POLICY, SEG_WAVE1, SEG_WAVE2, SEG_DIALOGUE,
    SEG_CHOREOGRAPHY, SEG_LENSES, SEG_CUT, SEG_ROLE, SEG_MANDATE, SEG_SLICE,
    SEG_ANCHOR, SEG_ASK,
)

# Hashed over 1..8: the fan-out assertion the wave runner makes.
PREFIX_THROUGH = SEG_MANDATE
# Hashed over 1..6: the part two different agents in one wave hold in common,
# which is the part the provider's cache is actually being asked to match.
SHARED_THROUGH = SEG_CUT

# Waves that read pixels. Everything after 2 reads the nodes an image became.
IMAGE_WAVES: tuple[str, ...] = ("1", "2")

# Segments are joined with a blank line between them. A separator wide enough to
# be visible costs tokens on every call in the system and tells a model nothing
# the headers do not.
_JOIN = "\n\n"


@dataclass(frozen=True)
class Segment:
    """One piece of the payload, with the thing that makes it change.

    `varies_by` is documentation that the runner can assert on: a segment marked
    `never` that differs between two calls is a bug with a name.
    """

    index: float     # 1, 2, 3, 4, 4.5, 5, 6, 7, 8, 9, 10
    name: str
    text: str
    varies_by: str   # "never" | "project" | "wave" | "agent" | "call"


@dataclass(frozen=True)
class Payload:
    """One assembled call: a system message, a user turn, and the proof.

    `segments` is kept beside the joined `user` string so a gate, a bundle dump
    or a failing assertion can point at which segment moved, rather than at a
    forty-thousand-character diff.
    """

    system: str                      # segment 1 ONLY — the generic framing
    user: str                        # segments 2..10, joined in index order
    segments: list[Segment]
    prefix_hash: str                 # sha256 of segments 1..8
    images: list[tuple[Path, str]]   # waves 1 and 2 only; empty everywhere else
    # Additive to contract §4. sha256 of segments 1..6 — the cross-agent property
    # `prefix_hash` cannot express, since segment 7 is per-agent by construction.
    shared_prefix_hash: str = ""

    def segment(self, index: float) -> Segment | None:
        """The segment at this index, or None where the wave does not carry one."""
        for seg in self.segments:
            if seg.index == index:
                return seg
        return None


def wave_number(wave: str) -> float:
    """A wave label as the number it is — "2.5" -> 2.5.

    Read as a number rather than looked up in a table, because `WAVE_ORDER` lives
    in `waves/spec.py` and two copies of an ordering are two orderings. Every
    label in the system is a decimal by construction, and one that is not is
    reported rather than guessed at.
    """
    try:
        return float(str(wave).strip())
    except (TypeError, ValueError) as exc:
        raise ValueError(
            f"{wave!r} is not a wave label; waves are numbered 1, 2, 2.5, 3, "
            f"3.2, 3.5, 4, 5, 6, 7, 8"
        ) from exc


def build(
    *,
    store: "Store",
    grid: "Grid",
    agent: "AgentSpec",
    policy: "RunPolicy",
    slice_text: str = "",
    ask: str = "",
    images: list[tuple[Path, str]] | None = None,
    role_prompt: str | None = None,
    output_mandate: str | None = None,
    role_anchor: str | None = None,
    registries: list[Segment] | None = None,
) -> Payload:
    """Assemble one call.

    `role_prompt` and `output_mandate` are additive to contract §4 and default to
    None, in which case they are resolved from `agents/roles.py` (contract §7).
    The runner already carries a `prompts` object, so handing the text straight in
    saves a second lookup — and it is what lets this module be tested without
    depending on a prompt set being on disk.

    `role_anchor` defaults to being **derived from segment 7 itself** rather than
    read from anywhere: it restates the role prompt's opening line and its first
    named failure, so deriving it from the same string that is about to be sent is
    the only arrangement in which it cannot describe a prompt this call is not
    carrying. Pass `""` to omit segment 9.5 entirely.

    `registries` hands in segments 3..6 already assembled, so one fan-out can
    build them **once** and give every call in it the same bytes. Default None
    keeps the old behaviour of reading them from the store here.

    That option exists because reading them per call is not safe for any agent
    that writes into its own registries. Segments 1..8 are hashed as the shared
    prefix and the wave runner stops the run when two calls of one fan-out
    disagree — but `the cut so far` (segment 6) serializes `_minted_at("4") +
    _minted_at("5")`, and `blocking_agent` at wave 7 fans out per chunk while
    patching `position,bearing` onto the very `frame_`/`panel_` nodes that
    registry prints. So its first call changed the prefix its second call
    assembled, and the run stopped on a comic that had authored everything it
    owed (live 2026-08-11: `page_0002` assembled `237ffd95`, the priming call
    `36a2a853`). The mismatch was real; what was wrong was rebuilding the
    frozen part of the payload from a store the fan-out is still writing to.
    """
    wave = str(agent.wave).strip()
    now = wave_number(wave)
    carried = list(images or [])
    if carried and now not in {wave_number(w) for w in IMAGE_WAVES}:
        raise ValueError(
            f"{agent.name} runs at wave {wave}, and images ride at waves 1 and 2 "
            f"only: by 2.5 an image has become nodes and nothing downstream sees "
            f"pixels. {len(carried)} image(s) were passed. Dropping them here "
            f"would be a source file that silently never got read, so this raises."
        )

    role, mandate = _role_and_mandate(agent, policy, role_prompt, output_mandate)

    anchor = role_anchor if role_anchor is not None else _role_anchor(agent, role)

    segments: list[Segment] = [
        Segment(SEG_SYSTEM, "generic system framing", GENERIC_SYSTEM, "never"),
        Segment(SEG_SOURCE, "normalized source", _source_text(grid), "project"),
        Segment(SEG_POLICY, "resolved run policy", _policy_text(policy, grid), "project"),
    ]
    segments.extend(
        list(registries)
        if registries is not None
        else _wave_registries(store, wave, scope=_scope_of(policy))
    )
    segments.append(Segment(SEG_ROLE, "role prompt", role, "agent"))
    segments.append(Segment(SEG_MANDATE, "output mandate", mandate, "agent"))
    # 9, 9.5 and 10 are omitted when they are empty rather than emitted as a bare
    # heading. A call with nothing in its slice is a call about the whole payload,
    # and "# YOUR SLICE" with nothing under it reads as material that went missing.
    if slice_text:
        segments.append(
            Segment(SEG_SLICE, "the slice", _titled("YOUR SLICE", slice_text), "call")
        )
    if anchor:
        # After the slice and before the ask, which is the whole point of it. The
        # payload is 78k-150k tokens with the agent's job in the middle at
        # segment 7; this is the last thing read before the question.
        segments.append(
            Segment(SEG_ANCHOR, "role anchor", _titled("YOUR JOB, RESTATED", anchor), "agent")
        )
    if ask:
        segments.append(Segment(SEG_ASK, "the ask", _titled("THE ASK", ask), "call"))

    _assert_order(segments, agent)

    return Payload(
        system=GENERIC_SYSTEM,
        user=_JOIN.join(seg.text for seg in segments if seg.index != SEG_SYSTEM),
        segments=segments,
        prefix_hash=_hash(segments, PREFIX_THROUGH),
        images=carried,
        shared_prefix_hash=_hash(segments, SHARED_THROUGH),
    )


# --------------------------------------------------------------------------- #
# Pieces
# --------------------------------------------------------------------------- #

def _source_text(grid: "Grid") -> str:
    """Segment 2 — the coordinate substrate, rendered whole.

    Whole, at every wave, for every agent. This is the expensive segment and it is
    also the one the cache is being built around: an agent that got a trimmed
    source would be an agent with its own prefix, paying full price for the
    privilege of seeing less.
    """
    rows = len(grid.rows)
    header = (
        f"# SOURCE — normalized, fixed-width, {rows} rows\n"
        "Every row is addressable: r0412 is a row, r0412c04-r0412c37 a span inside "
        "one. Cite what you claim."
    )
    return header + "\n\n" + grid.render()


def _policy_text(policy: "RunPolicy", grid: "Grid") -> str:
    """Segment 2.5 — the resolved run policy, once, in the shared region.

    This block is composed from the freedom tier, the scope and the source size
    and from nothing about the agent, so it is byte-identical for all twenty-nine
    of them. It used to be appended to segment 7, where being per-agent made it
    twenty-nine uncached copies of one string — and where being *last* put a
    generic directive in the recency slot, ahead of the role prompt's own
    prohibitions, on about eleven agents whose role prompts it contradicts.

    `source_rows` comes off the grid here rather than being threaded through the
    prompt set. It is the row count of the run's own source, which is a per-run
    constant, so it cannot move under a fan-out — and the module that holds the
    grid is the one that should be answering how long the source is.
    """
    return policy.directive_block(source_rows=len(grid.rows))


def _role_anchor(agent: "AgentSpec", role: str) -> str:
    """Segment 9.5, derived from segment 7. See `agents.roles.role_anchor`.

    Imported inside the function for the same reason segments 7 and 8 are: this
    module must stay importable without the prompt package, and a caller may pass
    its own anchor. A prompt set that cannot produce one is not a reason to refuse
    to run — the anchor restates what segment 7 already said, so its absence costs
    emphasis and never content.
    """
    try:
        from storyatom.agents import roles
    except ImportError:  # pragma: no cover - depends on sibling module
        return ""
    return roles.role_anchor(agent.name, role)


def _titled(title: str, body: str) -> str:
    return f"# {title}\n{body}"


def _scope_of(policy: "RunPolicy") -> str | None:
    """The scope a registry read is filtered by.

    `registry` reads a name as "this scope plus every scope-independent node", so
    waves 0-3.5 are unaffected and a comic run stops reading a film run's chrono.
    """
    return policy.scope.name or None


def _wave_registries(store: "Store", wave: str, *, scope: str | None) -> list[Segment]:
    """Segments 3, 4, 4.5, 5 and 6, per Context Assembly §1.

    Imported here rather than at the top of the module because `registries` needs
    `Segment`, which is defined above — importing it at module scope is a cycle.
    The import is a dict lookup after the first call.
    """
    from storyatom.context import registries

    return registries.wave_registries(store, wave, scope=scope)


def registry_segments(
    store: "Store", wave: str, *, policy: "RunPolicy"
) -> list[Segment]:
    """Segments 3..6 for one wave, assembled once so a fan-out can share them.

    A fan-out's calls must hash identically through segment 8. Any agent that
    writes into a namespace its own registries print will otherwise move that
    prefix under itself — build these once, before the first call, and hand the
    same list to every call of that fan-out via `build(registries=...)`.
    """
    return _wave_registries(store, str(wave).strip(), scope=_scope_of(policy))


def _role_and_mandate(
    agent: "AgentSpec",
    policy: "RunPolicy",
    role_prompt: str | None,
    output_mandate: str | None,
) -> tuple[str, str]:
    """Segments 7 and 8, from the caller or from `agents/roles.py`.

    A missing role prompt raises. It is the segment that says what the agent is
    for, so substituting an empty one would produce a well-formed call that asks
    a strong model to do nothing in particular, at full price, and hand back
    something plausible.
    """
    if role_prompt is not None and output_mandate is not None:
        return role_prompt, output_mandate
    try:
        from storyatom.agents import roles
    except ImportError as exc:  # pragma: no cover - depends on sibling module
        raise RuntimeError(
            "segments 7 and 8 come from storyatom.agents.roles (contract §7); pass "
            "role_prompt= and output_mandate= to build() while that module is not "
            f"importable: {exc}"
        ) from exc
    role = role_prompt if role_prompt is not None else roles.role_prompt(agent.name, policy)
    mandate = (
        output_mandate if output_mandate is not None else roles.output_mandate(agent.name)
    )
    return role, mandate


# --------------------------------------------------------------------------- #
# The two invariants
# --------------------------------------------------------------------------- #

def _assert_order(segments: list[Segment], agent: "AgentSpec") -> None:
    """Indices strictly increasing, and every one of them a known index.

    A raise rather than an `assert` statement: `python -O` strips assertions, and
    an invariant that stops being checked in the configuration you actually ship
    is not an invariant. This is the check that the payload is still
    most-stable-first, and its failure mode is invisible — the run works and the
    cache silently stops matching.
    """
    previous: float | None = None
    for seg in segments:
        if seg.index not in SEGMENT_ORDER:
            raise RuntimeError(
                f"{agent.name}: segment {seg.index} ({seg.name}) is not one of "
                f"{SEGMENT_ORDER}"
            )
        if previous is not None and seg.index <= previous:
            raise RuntimeError(
                f"{agent.name}: segment {seg.index} ({seg.name}) follows {previous}; "
                "the payload is assembled most-stable-first and nothing variable "
                "may appear before anything stable"
            )
        previous = seg.index


def _hash(segments: list[Segment], through: float) -> str:
    """sha256 over every segment up to and including `through`.

    Index and name are hashed beside the text, so moving a paragraph from the
    source into the role prompt changes the hash. Hashing the concatenation alone
    would call that rearrangement identical, and it is the exact rearrangement
    that breaks a shared prefix.
    """
    digest = hashlib.sha256()
    for seg in segments:
        # Skipped rather than stopped at: a list that arrived out of order would
        # otherwise hash a *prefix of the prefix* and report it as a match.
        if seg.index > through:
            continue
        digest.update(f"{seg.index:g}\x1f{seg.name}\x1f".encode("utf-8"))
        digest.update(seg.text.encode("utf-8"))
        digest.update(b"\x1e")
    return digest.hexdigest()
