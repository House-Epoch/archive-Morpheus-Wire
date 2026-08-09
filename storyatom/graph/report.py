"""Naming and order, reported and never repaired.

A container with no title, a title that is a line of dialogue rather than a
description of what happens, a gap or a duplicate in the delivery sequence. Every
one of them is reported here and none of them is fixed here.

**A code-invented scene title is the mechanical layer judging content.** It would
also be the more expensive mistake: it would hide the prompt fault that produced
the gap. The live run makes the argument for itself — the short film named its
four scenes *the offer lands*, *the last day begins*, *the confession at the
falls*, *into the void*, and the feature-length cut named nineteen scenes with
lines lifted out of them. The naming is achievable and one branch was not held to
it. A helper that quietly filled in twenty titles would have left that invisible,
and the ten comic pages with no title at all would have looked like a solved
problem rather than a prompt that never asked.

**"The title is a line of dialogue" is a fact here, not an opinion.** It is not
a judgment about whether the words are good: it is the observation that the
title's text is, word for word, a line the container itself delivers, and the
line's cid is returned beside it so a person can read both. Nineteen of the
twenty feature-length titles land on one; none of the four short-film titles
does. Nothing is scored, ranked or thresholded, and no finding carries a severity
— the harness and the wiki decide what to do about a fact, and this decides
nothing.

The API is deliberately flat: one `Finding` record, one `review` that returns all
of them, and three functions returning the parts, so a caller that wants only
naming asks for only naming. `Finding.as_dict` is JSON-ready for the harness.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field as dataclass_field
from typing import Any

from storyatom import canon
from storyatom.graph.resolve import NodeIndex, strings_in
from storyatom.graph.spine import BY_DELIVERY_ORDER, BY_ID, Spine, Unit, spine
from storyatom.store.db import Node, Store

__all__ = [
    "DUPLICATE_POSITION",
    "DUPLICATE_TITLE",
    "KINDS",
    "LINE_FIELDS",
    "ORDER_DISAGREES",
    "SEQUENCE_GAP",
    "SEQUENCE_START",
    "TITLE_FIELDS",
    "TITLE_IS_A_LINE",
    "UNATTACHED",
    "UNTITLED",
    "Finding",
    "attachment",
    "naming",
    "ordering",
    "review",
]

#: A container carries no title in any field that could hold one.
UNTITLED = "untitled"
#: A container's title is, word for word, a line the container itself delivers.
TITLE_IS_A_LINE = "title_is_a_line"
#: Two containers in one cut carry the same title.
DUPLICATE_TITLE = "duplicate_title"
#: A position missing from a run of siblings.
SEQUENCE_GAP = "sequence_gap"
#: A sibling run that does not open at 1.
SEQUENCE_START = "sequence_start"
#: Two siblings at one position.
DUPLICATE_POSITION = "duplicate_position"
#: The id and `delivery_order` say different things about where a node sits.
ORDER_DISAGREES = "order_disagrees"
#: A unit under nothing. From the spine, restated as a finding.
UNATTACHED = "unattached"

KINDS: tuple[str, ...] = (
    UNTITLED,
    TITLE_IS_A_LINE,
    DUPLICATE_TITLE,
    SEQUENCE_GAP,
    SEQUENCE_START,
    DUPLICATE_POSITION,
    ORDER_DISAGREES,
    UNATTACHED,
)

#: Where a container's title might be written, in the order the keys are trusted.
#: `title` is what the wave-4 agents are asked for; `name` is read after it
#: because a container that named itself under the other key has still named
#: itself, and reporting it as untitled would be a false finding.
TITLE_FIELDS: tuple[str, ...] = ("title", "name")

#: Where the words of a line live. `dialogue_agent` emits `line` and `dlgx_agent`
#: emits `text` — the same split the package layer's `LINE_FIELDS` carries, and
#: for the same reason: a reader that knew only one key would find half the
#: dialogue in the piece and report the other half as absent.
LINE_FIELDS: tuple[str, ...] = ("line", "text")


@dataclass(frozen=True)
class Finding:
    """One fact about naming or order. Carries no severity and no remedy.

    `evidence` holds the cids a person would open to check it — the line a title
    was lifted from, the sibling that shares a position. `detail` is the sentence.
    """

    kind: str
    cid: str
    scope: str | None
    detail: str
    evidence: tuple[str, ...] = ()
    #: Anything the kind needs that is not a cid: the missing position, the
    #: duplicated title, the two orders that disagree. Kept apart from `detail`
    #: so a caller can act on the value without parsing the sentence.
    data: dict[str, Any] = dataclass_field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "cid": self.cid,
            "scope": self.scope,
            "detail": self.detail,
            "evidence": list(self.evidence),
            "data": dict(self.data),
        }


def review(
    store: Store,
    *,
    scope: str | None = None,
    built: Spine | None = None,
    index: NodeIndex | None = None,
) -> list[Finding]:
    """Every naming, ordering and attachment finding for one medium.

    The single entry point the harness and the wiki both call. Sorted by kind
    and then by cid, so two runs of one project produce the same list and it can
    be diffed.
    """
    idx = index if index is not None else NodeIndex(store, scope=scope)
    piece = built if built is not None else spine(store, scope=scope, index=idx)
    found = [
        *naming(store, scope=scope, built=piece, index=idx),
        *ordering(store, scope=scope, built=piece),
        *attachment(store, scope=scope, built=piece),
    ]
    return sorted(found, key=lambda f: (KINDS.index(f.kind) if f.kind in KINDS else len(KINDS), f.cid))


# --------------------------------------------------------------------------- #
# Naming
# --------------------------------------------------------------------------- #

def naming(
    store: Store,
    *,
    scope: str | None = None,
    built: Spine | None = None,
    index: NodeIndex | None = None,
) -> list[Finding]:
    """Containers with no title, titles lifted from dialogue, and repeated titles.

    Only containers. A beat, an event and a frame are positions inside a
    container and are not asked to carry a name — the canon says so, in the
    difference between an owned name and an owned sequence — so reporting them
    as untitled would be reporting the shape of the design as a fault.
    """
    idx = index if index is not None else NodeIndex(store, scope=scope)
    piece = built if built is not None else spine(store, scope=scope, index=idx)
    found: list[Finding] = []
    seen_titles: dict[str, list[Unit]] = {}

    for container in piece.containers:
        title = container.title
        if not title:
            found.append(
                Finding(
                    UNTITLED,
                    container.cid,
                    container.node.scope,
                    (
                        f"{container.cid} carries no {' or '.join(TITLE_FIELDS)}, so the cut "
                        f"presents it as a number. Nothing was named for it: the fix is the "
                        f"prompt that did not ask, and a title invented here would hide that."
                    ),
                )
            )
            continue
        seen_titles.setdefault(_fold(title), []).append(container)
        spoken = _title_in_dialogue(container, idx)
        if spoken is not None:
            line_cid, line_text = spoken
            found.append(
                Finding(
                    TITLE_IS_A_LINE,
                    container.cid,
                    container.node.scope,
                    (
                        f"{container.cid} is titled {title!r}, which is the text of {line_cid} — "
                        f"a line delivered inside it. The title names a moment of speech rather "
                        f"than what happens; it is reported and left exactly as written."
                    ),
                    (line_cid,),
                    {"title": title, "line": line_text},
                )
            )

    for folded, units in seen_titles.items():
        if len(units) < 2:
            continue
        cids = [unit.cid for unit in units]
        for unit in units:
            found.append(
                Finding(
                    DUPLICATE_TITLE,
                    unit.cid,
                    unit.node.scope,
                    (
                        f"{unit.cid} shares its title with {', '.join(c for c in cids if c != unit.cid)}. "
                        f"Two containers under one name are two places a reader cannot tell apart."
                    ),
                    tuple(c for c in cids if c != unit.cid),
                    {"title": unit.title},
                )
            )
    return found


_WORDS = re.compile(r"[a-z0-9]+")


def _fold(text: str) -> str:
    """The comparison form: lowercase words, one space between, nothing else.

    Punctuation and case are dropped because *Don't eat all the smoked river
    fish!* and *don't eat all the smoked river fish* are one sentence written
    twice, and a comparison that missed on the exclamation mark would report
    nothing on the run that produced this rule. Folding is for comparison only —
    nothing folded here is ever written back.
    """
    return " ".join(_WORDS.findall(str(text).lower()))


def _title_in_dialogue(container: Unit, index: NodeIndex) -> tuple[str, str] | None:
    """The line whose words are this container's title, or None.

    Whole-word containment, not a similarity score. The title has to appear in
    the line as a run of complete words — so *six years* matches *Lyra is leaving
    for six years.* and does not match a line that merely shares vocabulary with
    it. Nothing is thresholded and nothing is ranked; the first line in delivery
    order that contains the title is the one returned, and the caller prints the
    cid so a person reads both and decides.

    Read across the whole container — its own `dialogue` list and every unit
    under it — because a feature scene lists its lines and a comic page's lines
    hang off its panels.
    """
    wanted = _fold(container.title)
    if not wanted:
        return None
    for cid in _dialogue_cids(container):
        node = index.node(cid)
        if node is None:
            continue
        text = _line_text(node)
        if not text:
            continue
        if _contains_words(_fold(text), wanted):
            return (cid, text)
    return None


def _contains_words(haystack: str, needle: str) -> bool:
    """`needle` appears in `haystack` as a run of whole words."""
    if not needle:
        return False
    if haystack == needle:
        return True
    return f" {needle} " in f" {haystack} "


def _dialogue_cids(container: Unit) -> list[str]:
    """Every `dlg_`/`dlgx_` id this container or anything under it names, in order."""
    found: list[str] = []
    for unit in container.walk():
        for value in unit.node.fields.values():
            for text in strings_in(value):
                for _, _, cid in canon.find_cids(text):
                    namespace = canon.namespace_for(cid)
                    if namespace is not None and namespace.prefix in ("dlg_", "dlgx_"):
                        if cid not in found:
                            found.append(cid)
    return found


def _line_text(node: Node) -> str:
    for key in LINE_FIELDS:
        value = node.fields.get(key)
        if isinstance(value, str) and value.strip():
            return value
    return ""


# --------------------------------------------------------------------------- #
# Order
# --------------------------------------------------------------------------- #

def ordering(
    store: Store,
    *,
    scope: str | None = None,
    built: Spine | None = None,
) -> list[Finding]:
    """Gaps, duplicates, a sequence that does not open at 1, and the two orders disagreeing.

    **Grouped by what the numbering counts inside, not by where the tree hung
    the node.** `frame_scene_0005_0002` is the second frame of `scene_0005`, and
    the fan-out call that minted it counted inside that scene; the tree hangs it
    under the event it depicts, which is three positions further in. Grouping by
    the tree parent would report every frame after the first in each event as a
    sequence that fails to open at 1 — 357 findings on the live run, every one of
    them the design working correctly. So the group is the id's own owner, which
    is the only thing that ever numbered it.

    A gap is a position no sibling holds between the lowest and the highest that
    one does — the twelve missing frame positions on the live run are exactly
    this — and it is reported without any claim about what happened to the node
    that would have filled it.
    """
    piece = built if built is not None else spine(store, scope=scope)
    found: list[Finding] = []

    groups: dict[tuple[str, str], list[Unit]] = {}
    for unit in piece.walk():
        groups.setdefault((unit.prefix, _numbering_owner(unit)), []).append(unit)

    for (_, owner), siblings in sorted(groups.items()):
        found.extend(_sequence(owner, tuple(sorted(siblings, key=lambda u: u.cid))))
    for unit in piece.walk():
        found.extend(_disagreement(unit))
    return found


def _numbering_owner(unit: Unit) -> str:
    """What this unit's position counts inside — the id's owner, or the cut.

    An ordinal container numbers across the whole cut and has no owner; an owned
    sequence carries its owner whole inside its id and numbers from 1 within it.
    Read off the id in both cases, because the id is what the minting call
    actually counted against.
    """
    parsed = canon.parse(unit.cid)
    if parsed is not None and parsed.owner_cid is not None:
        return parsed.owner_cid
    return ""


def _sequence(owner: str, siblings: tuple[Unit, ...]) -> list[Finding]:
    where = f" inside {owner}" if owner else " in this cut"
    positions: dict[int, list[Unit]] = {}
    for unit in siblings:
        if unit.position is not None:
            positions.setdefault(unit.position, []).append(unit)
    if not positions:
        return []

    found: list[Finding] = []
    lowest, highest = min(positions), max(positions)

    for number in range(lowest, highest + 1):
        if number in positions:
            continue
        after = max((n for n in positions if n < number), default=lowest)
        found.append(
            Finding(
                SEQUENCE_GAP,
                siblings[0].cid,
                siblings[0].node.scope,
                (
                    f"position {number}{where} is held by nothing; the sequence runs "
                    f"{lowest} to {highest} with {number} absent. Reported as a hole, not "
                    f"closed up — renumbering the survivors would make a lost node "
                    f"unfindable by the id everything else still points at."
                ),
                (siblings[0].cid,),
                {"owner": owner, "position": number, "after": after,
                 "lowest": lowest, "highest": highest},
            )
        )

    if lowest != 1:
        found.append(
            Finding(
                SEQUENCE_START,
                siblings[0].cid,
                siblings[0].node.scope,
                (
                    f"the sequence{where} opens at {lowest} rather than at 1, so the first "
                    f"unit a reader meets is numbered {lowest}. For a container that is one "
                    f"ordinal counter shared across the media in this project; for a unit it "
                    f"is a position nothing was minted at. Neither is renumbered here."
                ),
                (siblings[0].cid,),
                {"owner": owner, "lowest": lowest},
            )
        )

    for number, held in sorted(positions.items()):
        if len(held) < 2:
            continue
        cids = [unit.cid for unit in held]
        for unit in held:
            found.append(
                Finding(
                    DUPLICATE_POSITION,
                    unit.cid,
                    unit.node.scope,
                    (
                        f"{unit.cid} and {', '.join(c for c in cids if c != unit.cid)} both sit "
                        f"at position {number}{where}. Which comes first is not decided here; "
                        f"the tree holds them in cid order and says so."
                    ),
                    tuple(c for c in cids if c != unit.cid),
                    {"owner": owner, "position": number},
                )
            )
    return found


def _disagreement(unit: Unit) -> list[Finding]:
    """The id and `delivery_order` naming two different positions for one node.

    Only where the id answered — where it did not, `delivery_order` *is* the
    order and there is nothing to disagree with. The id wins in the tree, because
    a fan-out call can mint its own id correctly and cannot know the piece-wide
    number; this says the field disagrees so the disagreement is visible rather
    than silently resolved.
    """
    if unit.ordered_by != BY_ID:
        return []
    declared = unit.node.fields.get(canon.DELIVERY_ORDER_FIELD)
    if isinstance(declared, bool) or not isinstance(declared, int):
        return []
    if declared == unit.position:
        return []
    return [
        Finding(
            ORDER_DISAGREES,
            unit.cid,
            unit.node.scope,
            (
                f"{unit.cid} sits at position {unit.position} by its id and declares "
                f"{canon.DELIVERY_ORDER_FIELD} {declared}. The id is what the tree is "
                f"ordered by and the field is left exactly as written; both are reported "
                f"so the one that is wrong can be found."
            ),
            (unit.cid,),
            {"by_id": unit.position, BY_DELIVERY_ORDER: declared},
        )
    ]


# --------------------------------------------------------------------------- #
# Attachment
# --------------------------------------------------------------------------- #

def attachment(
    store: Store,
    *,
    scope: str | None = None,
    built: Spine | None = None,
) -> list[Finding]:
    """Every unit the spine could not place, restated as a finding.

    The same records `spine` returns, in the shape the harness reads the rest of
    this module in. An event under no container is the single most useful thing
    this package surfaces and it should not require a caller to know two record
    types to see it.
    """
    piece = built if built is not None else spine(store, scope=scope)
    return [
        Finding(
            UNATTACHED,
            item.cid,
            item.scope,
            item.why,
            item.named,
            {"prefix": item.prefix},
        )
        for item in piece.unattached
    ]
