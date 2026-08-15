"""Registries as an agent reads them: complete, in an order that does not move.

Two properties, and both of them are load-bearing.

**Complete.** A registry is never summarised, never truncated, never "the top N",
never relevance-ranked. Standing rule 2 tells an agent that if an entity is not in
the registry it does not exist — so a registry this module shortened would make
that sentence a lie, and the agent would correctly conclude that a person it
cannot see is a person who is not in the story. Slicing may not rank. Focus comes
from the ask at segment 10, not from omission here.

There is exactly one omission, it is at the field layer rather than the node
layer, and it is declared rather than judged. A field `canon.is_audit_field`
recognises is an agent's arithmetic about its own work — `chrono_agent`'s
`grain_check` and `sweep_close`, anything a later agent names `audit_…` — and it
is not forwarded to another agent. Every node still appears, every content field
still appears, the values are held verbatim in the store and rendered to the
document map and the wiki, and `_block` prints the withheld names beside the
namespace they came from so the omission is visible in the payload itself.
Withholding an audit line is not ranking: nothing downstream can select on it,
and the completeness sentence — if an entity is not here, no agent declared it —
is untouched by it.

**Deterministic.** The wave payload is hashed and the runner asserts that every
call in a fan-out reports the same `prefix_hash`. A set iterated in whatever order
it happened to hash in is a payload that differs between two calls a millisecond
apart, and the symptom is not a wrong answer — it is a run that costs ten times
what it should, forever, with nothing to report. `store.query.registry` supplies
the order: ordinal namespaces by ordinal, named and owned ones by cid.

Which segments a wave gets follows one rule, and the whole of Context Assembly §1
falls out of it: **a registry carries only namespaces minted by waves strictly
earlier than this one.** That gives §1's gates exactly — the dialogue extract from
wave 3, the wave-3 registries from wave 3.5, the cut so far from wave 5 — and it
is also what keeps a fan-out's prefix stable, because an agent never reads a
namespace it is in the middle of writing. `arc_agent` fanning out per character
would otherwise see the arcs its own earlier calls had just written, and every
call after the first would miss the cache.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from storyatom import canon
from storyatom.context.assembly import (
    SEG_CUT,
    SEG_CHOREOGRAPHY,
    SEG_DIALOGUE,
    SEG_LENSES,
    SEG_WAVE1,
    SEG_WAVE2,
    Segment,
    wave_number,
)
from storyatom.store.db import Node, Store
from storyatom.store.query import registry

__all__ = [
    "CUT_PREFIXES",
    "DIALOGUE_PREFIXES",
    "PRE_INDEX_PREFIXES",
    "WAVE_1_PREFIXES",
    "WAVE_2_PREFIXES",
    "WAVE_3_5_PREFIXES",
    "WAVE_3_PREFIXES",
    "serialize",
    "wave_registries",
]


def _minted_at(wave: str) -> tuple[str, ...]:
    """Every namespace Canon §6 gives this wave, in the canon's own order.

    Derived rather than transcribed, so a prefix added to `canon.NAMESPACES`
    reaches the payload without anyone remembering to add it here twice.
    """
    return tuple(p for p, ns in canon.NAMESPACES.items() if ns.wave == wave)


# syn_ aes_ vis_ cul_ spc_ — in canon's own order, which puts the synopsis
# first. It is the one wave-1 node with no coordinate and no id in it, so it is
# read for orientation before the four world-register lenses are read for their
# content. Nothing here is transcribed; adding the `syn_` row to `canon._TABLE`
# is the whole of the wiring, which is why this line did not have to change.
WAVE_1_PREFIXES: tuple[str, ...] = _minted_at("1")
WAVE_2_PREFIXES: tuple[str, ...] = _minted_at("2")        # cast_ age_ xtr_ crd_ loc_ …

# Segment 4b carries TWO registries and never merges them. `dlg_` is what the
# source said; `dlgx_` is what dlgx_agent authored at wave 3.2 where the source
# only narrated. They are serialized as separate blocks, in that order, because
# collapsing them is the one thing that would make the second namespace
# pointless: a coverage read over a merged list counts invented lines as source
# coverage, and a STRICT run can no longer be checked by reading whether a
# namespace that should be empty is empty.
#
# `dlgx_` carries wave "3.2", so `_available` admits it from wave 3.5 on and no
# earlier — dlgx_agent does not read its own registry, and every agent from 3.5
# reads dialogue as evidence. Under STRICT the wave is not called, the namespace
# is empty, and 4b is exactly what it was before.
DIALOGUE_PREFIXES: tuple[str, ...] = _minted_at("2.5") + ("dlgx_",)

# The two readings taken before the index, and they are one segment because they
# are one idea: everything here exists so that `chrono_agent` can decide what an
# event IS while holding what the story physically requires and what it turns on.
# `cho_` is the physical half, `nar_`/`ke_`/`cfl_`/`thm_` the semantic one.
#
# It gets a segment of its own rather than riding with the lens registries
# because of where it has to be READABLE: chrono is the first consumer and runs
# at wave 3, so a prefix filed under "wave-3 registries" would reach the agent
# that needs it most one wave after it needed it. The rule that places everything
# else places these too — a registry carries only namespaces minted by waves
# strictly earlier than this one — and 2.7 is strictly earlier than 3.
#
# Derived from the wave rather than listed, so a namespace moved to 2.7 lands
# here without anybody remembering this paragraph.
PRE_INDEX_PREFIXES: tuple[str, ...] = _minted_at("2.7")   # cho_ nar_ ke_ cfl_ thm_

WAVE_3_PREFIXES: tuple[str, ...] = _minted_at("3")        # chr_ lane_ rel_ fac_ nar_ …
WAVE_3_5_PREFIXES: tuple[str, ...] = _minted_at("3.5")    # arc_ vw_ mov_ state_

# The cut so far: the containers waves 4 and 5 author. `frame_` is deliberately
# not here. A frame is the per-chunk subject of waves 6 and 7 and arrives in the
# slice at segment 9; a full frame registry in the shared prefix would be the
# largest object in the system repeated on every call, and Context Assembly §2
# asks wave 7 for *the chunk's* frames, not for all of them.
CUT_PREFIXES: tuple[str, ...] = _minted_at("4") + _minted_at("5")


@dataclass(frozen=True)
class _RegistrySegment:
    index: float
    name: str
    title: str
    after: str                 # the wave this segment first appears past
    prefixes: tuple[str, ...]


# Context Assembly §1, rows 3 through 6.
_SEGMENTS: tuple[_RegistrySegment, ...] = (
    _RegistrySegment(
        SEG_WAVE1, "wave-1 registries", "WAVE-1 REGISTRIES — the ground",
        "1", WAVE_1_PREFIXES,
    ),
    _RegistrySegment(
        SEG_WAVE2, "wave-2 registries", "WAVE-2 REGISTRIES — the entities",
        "2", WAVE_2_PREFIXES,
    ),
    _RegistrySegment(
        SEG_DIALOGUE, "dialogue_extract",
        "DIALOGUE — `dlg_` is what the source said · `dlgx_` is what was "
        "authored at wave 3.2. Two registries, never one list",
        "2.5", DIALOGUE_PREFIXES,
    ),
    # §1 calls this "wave-3 registries". It also carries wave 3.5's four
    # namespaces from wave 4 on, because §1 gives them no segment of their own and
    # `mov_`, `vw_` and `state_` are load-bearing for waves 4, 6 and 7 in §2. The
    # index is unchanged, so nothing that reads a segment by number is affected.
    _RegistrySegment(
        SEG_CHOREOGRAPHY, "before the index",
        "BEFORE THE INDEX — `cho_` is where everybody is and what physical "
        "continuity connects one position to the next; `nar_` `ke_` `cfl_` "
        "`thm_` are what the story turns on and what it argues through those "
        "turns. Both are read before the index and never after it",
        "2.7", PRE_INDEX_PREFIXES,
    ),
    _RegistrySegment(
        SEG_LENSES, "wave-3 registries", "LENS REGISTRIES — the blind readings",
        "3", WAVE_3_PREFIXES + WAVE_3_5_PREFIXES,
    ),
    _RegistrySegment(
        SEG_CUT, "the cut so far", "THE CUT SO FAR", "4", CUT_PREFIXES,
    ),
)

_COMPLETE_NOTE = (
    "These registries are complete. Nothing has been summarised, ranked, "
    "shortened or left out — if an entity is not here, no agent declared it."
)


def wave_registries(store: Store, wave: str, *, scope: str | None) -> list[Segment]:
    """Segments 3, 4, 4b, 5 and 6 for one wave, per Context Assembly §1.

    A segment whose wave has not been reached is absent rather than empty. At wave
    1 nothing has been declared yet, and printing "cast_: nothing declared" to an
    agent that runs before `cast_agent` exists would be telling it the cast is
    empty rather than that it has not been read.
    """
    now = wave_number(wave)
    segments: list[Segment] = []
    for spec in _SEGMENTS:
        if now <= wave_number(spec.after):
            continue
        prefixes = _available(spec.prefixes, now)
        if not prefixes:
            continue
        body = serialize(store, prefixes, scope=scope)
        segments.append(
            Segment(
                index=spec.index,
                name=spec.name,
                text=f"# {spec.title}\n{_COMPLETE_NOTE}\n\n{body}",
                varies_by="wave",
            )
        )
    return segments


def _available(prefixes: Sequence[str], now: float) -> tuple[str, ...]:
    """The prefixes minted strictly before this wave, in the order given.

    A namespace canon leaves waveless cannot be placed by this rule and rides
    with the segment that declares it. Nothing is waveless today — `dlgx_` was
    the last one and it now carries 3.2 — but the branch stays, because a prefix
    added without a wave should reach a payload rather than silently vanish from
    every one.
    """
    kept: list[str] = []
    for prefix in prefixes:
        namespace = canon.NAMESPACES.get(prefix)
        if namespace is None or not namespace.wave:
            kept.append(prefix)
            continue
        if wave_number(namespace.wave) < now:
            kept.append(prefix)
    return tuple(kept)


def serialize(store: Store, prefixes: Sequence[str], *, scope: str | None) -> str:
    """Every current node in these namespaces, in the payload form.

    One block per namespace, in the order the prefixes were given, nodes in the
    order `store.query.registry` puts them. Two calls with the same store produce
    the same bytes.
    """
    return "\n\n".join(_block(store, prefix, scope=scope) for prefix in prefixes)


# --------------------------------------------------------------------------- #
# Rendering one namespace
# --------------------------------------------------------------------------- #

def _block(store: Store, prefix: str, *, scope: str | None) -> str:
    nodes = registry(store, prefix, scope=scope)
    lines = [_heading(prefix, len(nodes))]
    if not nodes:
        # Said out loud, because standing rule 2 makes an empty registry a claim:
        # nobody declared one, as against nobody having been asked yet.
        lines.append("  (nothing declared in this namespace)")
        return "\n".join(lines)
    withheld = _withheld(nodes)
    if withheld:
        # Named where it is true and nowhere else. The completeness note above
        # promises nothing was left out, and one class of field now is, so the
        # omission is stated beside the namespace it happened in rather than
        # added to a sentence every payload carries whether or not it applies.
        # It names the fields, so this line cannot drift from what was withheld.
        lines.append(
            f"  (withheld from this payload: {', '.join(withheld)} — audit "
            f"fields, the agent's arithmetic about its own sweep rather than "
            f"anything it read in the source. They are in the store, in the "
            f"document map and in the wiki. Nothing downstream selects on them.)"
        )
    for node in nodes:
        lines.extend(_node_lines(node))
    return "\n".join(lines)


def _withheld(nodes: Sequence[Node]) -> tuple[str, ...]:
    """The audit field names these nodes carry, sorted, deduplicated."""
    return tuple(sorted({
        str(key)
        for node in nodes
        for key in node.fields
        if canon.is_audit_field(str(key))
    }))


def _heading(prefix: str, count: int) -> str:
    namespace = canon.NAMESPACES.get(prefix)
    if namespace is None:
        # Reported, not repaired. A prefix outside §6 still gets its block so the
        # nodes under it stay visible.
        return (
            f"## {prefix} — {count} declared — "
            f"no namespace in Canon and Naming v1.5 §6 owns this prefix"
        )
    wave = namespace.wave or "unassigned"
    return f"## {prefix} — {namespace.agent}, wave {wave} — {count} declared"


def _node_lines(node: Node) -> list[str]:
    """One node: its id, then the fields exactly as the agent wrote them.

    Field order is the agent's own. Sorting would make two renderings of one node
    differ for no reason a reader could see, and the order an agent chose is
    itself a reading of the source. The guid never appears — canon §1 is explicit
    that it belongs to the store and never to a prompt.

    **An audit field is not forwarded.** `canon.is_audit_field` draws the one
    line this renderer is allowed to draw: a content field is something the agent
    discovered about the story and a downstream lens needs it; an audit field is
    arithmetic the agent did about its own sweep, and a downstream lens can do
    nothing with it but pay for it. `chr_` is the case that forced the rule —
    eighty nodes rendered field by field into segment 5 of every call from wave
    3.2 on, so a dozen `grain_check` strings become a dozen strings in four
    hundred and seventy-five payloads, inert in every one.

    This is not a summary, a ranking or a truncation. The withheld names are
    printed once per namespace by `_block`, the values are in the store verbatim,
    and the rule is declared in canon rather than spelled here, so a new agent's
    self-check is covered by naming it `audit_…` and this function never changes.
    """
    lines: list[str] = [node.cid]
    if node.cid_history:
        # A handle a rename retired still resolves, and prose written against it
        # is still in the graph. An agent that meets the old id in a body needs to
        # know what it now points at.
        lines.append(f"  cid_history: {_json(node.cid_history)}")
    if node.stale:
        # The one mechanical flag in the system, and it moves rather than judges:
        # it says an upstream node changed under this one, not that this one is
        # wrong.
        lines.append(f"  stale: {node.stale_reason or 'an upstream node changed'}")
    for key, value in node.fields.items():
        name = str(key)
        if canon.is_audit_field(name):
            continue
        lines.extend(_field_lines(name, value))
    if node.body:
        lines.extend(_field_lines("body", node.body))
    return lines


def _field_lines(key: str, value: Any) -> list[str]:
    """One field. Strings bare, everything else JSON, prose as a block."""
    if isinstance(value, str):
        if "\n" in value:
            block = [f"  {key}: |-"]
            block.extend("    " + line for line in value.split("\n"))
            return block
        return [f"  {key}: {value}"]
    return [f"  {key}: {_json(value)}"]


def _json(value: Any) -> str:
    """Compact JSON with the key order left exactly as the agent wrote it."""
    return json.dumps(value, ensure_ascii=False, sort_keys=False, default=str)
