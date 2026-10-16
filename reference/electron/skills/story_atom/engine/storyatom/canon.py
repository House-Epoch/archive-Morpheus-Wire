"""The id grammar — the protocol every other module in v1.5 speaks.

Two identities per node, because the two jobs conflict. The store needs an
identity that survives a person being renamed from Ren to Wren and that cannot
collide across projects: that is the `guid`. An agent needs a short readable
handle it can write forty times in a payload without paying for it: that is the
`cid`. A frame citing `cast_ren prop_ledger dlg_0042` is compact, legible and
cache-friendly; a frame citing three UUIDs is none of those things.

Everything here is a pure function over strings. There is no I/O and no store
access, which is deliberate — if this module could look a cid up it would be
tempted to fix one, and constraint 1 says the mechanical layer may move and
never judge. So:

- `validate` returns a list of problems and never a corrected id. Callers report.
- `rehydrate` leaves an id it cannot resolve exactly as written — not guessed
  at, not removed, not bracketed. An unresolved handle staying visible is how a
  reader finds out something was dropped.
- `parse` reads structure and returns None where there is none. It does not
  repair a malformed id into a well-formed one.

The one place where being wrong is silent and total is `find_cids`. `cast_ren`
is a prefix of `cast_ren_smith`, so a scanner that stops at the first plausible
id rehydrates every mention of Ren Smith into Ren plus the stray word `smith`,
in every document the system ever renders, with nothing to report the damage.
Longest match at each position is not an optimisation.

**A global ordinal cannot be minted by blind parallel calls, and pretending
otherwise cost 142 of 212 frames on a live run.** One agent NAME owns a
namespace, and that is what the rule "one lens owns one namespace, so a parallel
wave is safe" was ever about. It says nothing about the dozens of blind
INSTANCES of that one agent that a fan-out puts in flight at once. Fourteen
`frame_agent` calls each minted `frame_0001, frame_0002…` off its own local
counter, because none of them could see its siblings; `store.write_node`
correctly read each re-used cid as a NEW VERSION of that node, so every call's
frames superseded the last call's. 212 nodes emitted, 70 survived, `frame_0001`
written eleven times, and every one of those calls reported `problems: []`.

So identity and order are separated here. Anything minted inside a fan-out is
**owner-scoped** — `frame_scene_0002_0001`, minted by the call that was handed
`scene_0002` and mintable by nothing else — and where it is delivered is a field
on the node, `delivery_order`, rather than the number in its id. See `OWNED`
below and §2 of Canon and Naming v1.5.
"""

from __future__ import annotations

import re
import secrets
import threading
import time
import unicodedata
from collections.abc import Callable, Iterable
from dataclasses import dataclass

__all__ = [
    "NAMED",
    "ORDINAL",
    "OWNED",
    "SOURCE",
    "EVENT",
    "DELIVERY",
    "DELIVERY_ORDER_FIELD",
    "SLUG_MAX",
    "Namespace",
    "NAMESPACES",
    "ParsedCid",
    "TAG_VOCABULARY",
    "AUDIT_FIELDS",
    "AUDIT_MARKER",
    "is_audit_field",
    "namespace_for",
    "in_ordinal_span",
    "is_owned_by",
    "owner_of",
    "owner_slug_of",
    "slugify",
    "mint_named",
    "mint_ordinal",
    "mint_owned",
    "mint_owned_ordinal",
    "parse",
    "validate",
    "new_guid",
    "find_cids",
    "rehydrate",
]

NAMED = "named"      # <prefix>_<slug>
ORDINAL = "ordinal"  # <prefix>_<NNNN>
OWNED = "owned"      # <prefix>_<owner>_<slug>

# Sequences number in one of three orders, and which one is a property of what
# the sequence is. `dlg_`, `chr_`, `rel_` and `mov_` are read out of the source
# and number in source order; everything the cut authors numbers in delivery
# order, which for a trailer is deliberately not the source's order.
#
# EVENT is the third and there is exactly one namespace in it. `dlgx_` is
# authored at wave 3.2, where containers do not exist yet — there is nothing to
# be delivered in — so it numbers in the order of the `chr_` ids its lines
# attach to, which at wave 3 is source order. It is not SOURCE because the lines
# are not in the source at all; the order is inherited from the index, not read
# off the grid. See agent_prompts/notes/dlgx_agent.md.
#
# `order` is set on ORDINAL namespaces and on the OWNED ones that are sequences
# inside a parent. It is left None on an owned namespace that names a thing
# rather than a position — `state_ren_after_the_wall` is a moment, not the
# fourth of anything.
SOURCE = "source"
EVENT = "event"
DELIVERY = "delivery"

#: The field a delivery-ordered node carries its place in, now that its id no
#: longer carries it. Identity answers *which authored object is this*; this
#: answers *where is it delivered*. They were the same datum until a fan-out
#: proved they cannot be: a call handed one scene can number inside that scene
#: and cannot know the piece-wide position, so an id that encoded the piece-wide
#: position was an id no call in the fan-out could mint correctly.
DELIVERY_ORDER_FIELD = "delivery_order"

SLUG_MAX = 40


@dataclass(frozen=True)
class Namespace:
    prefix: str                # "cast_" — always carries its trailing underscore
    form: str                  # NAMED | ORDINAL | OWNED
    # OWNED only. The namespace this id's parent lives in: "cast_" for state_,
    # "scene_" for beat_. None means the parent's namespace is a property of the
    # run rather than of the table — `frame_` hangs off the scope's wave-4
    # container, which is a `scene_` under film, a `page_` under comic and a
    # `cut_` under trailer, so writing one of the three here would be a table
    # that is right for one medium and silently wrong for two.
    owner_prefix: str | None
    agent: str                 # "cast_agent" — the sole minting owner
    wave: str                  # "1" "2" "2.5" "3" "3.2" "3.5" "4" "5" "6" "7"
    order: str | None          # SOURCE | EVENT | DELIVERY, on sequences only
    # Sequences only. Zero-padding exists so ids sort correctly as text, which is
    # what lets a registry be read in order without parsing. `lane_` is the one
    # ordinal that does not need it and does not want it: a piece has two or
    # three lanes, so there is no sort to protect, and a lane is only ever
    # legible through the name declared beside it — "lanes are named, never
    # numbered", because `[2]` is uninterpretable three waves downstream. Every
    # worked example in the design writes `lane_1` and `lane_2`, and
    # `chrono_agent`'s canon block gives its form as *ordinal, declared with a
    # name* against `chr_`'s *ordinal · source — zero-padded to four*. That
    # difference was pointed and this field is what makes it executable.
    padded: bool = True

    @property
    def owned_sequence(self) -> bool:
        """Is this an owned id whose own slug is a position rather than a name?

        The two kinds of owned id read the same and mean different things.
        `state_ren_after_the_wall` names a moment; `frame_scene_0002_0001` names
        the first picture of `scene_0002`. Only the second is a sequence, and
        only the second exists because a fan-out call has to mint an id nothing
        it cannot see is also minting.
        """
        return self.form == OWNED and self.order is not None

    @property
    def order_field(self) -> str | None:
        """The field carrying this node's place in the delivered piece, or None.

        Set for exactly the owned sequences that are delivered — the containers
        the cut authors. A source-ordered owned sequence has no second answer to
        record: `mov_chr_0114_0002` is the second motion of the hundred-and-
        fourteenth indexed event, and `chr_` is already source-ordered, so the
        id sorts into source order on its own.
        """
        return DELIVERY_ORDER_FIELD if self.owned_sequence and self.order == DELIVERY else None


# Canon and Naming v1.5 §6, transcribed whole.
#
# No two agents mint the same prefix. That is necessary for a parallel wave and
# it is not sufficient, which is the correction this table carries: one agent
# NAME owns a namespace, and a fan-out puts dozens of blind INSTANCES of that
# one agent into it at once. So every namespace minted inside a fan-out is
# OWNED by the target of the call that mints it — `frame_scene_0002_0001` —
# and a global ordinal is left only to the namespaces a single call mints over
# the whole piece: `dlg_`, `chr_`, `lane_`, `rel_`, `vw_`, and the wave-4
# containers, every one of which is written by an agent whose fan-out is `none`.
_TABLE: tuple[Namespace, ...] = (
    # The one node in the graph with nowhere to point, and that is what it is
    # for. Every other namespace here holds claims about what the story
    # CONTAINS, and every one of those claims sits at a location — an extent, a
    # piece of evidence, or an id that carries one. `syn_` holds one claim about
    # what the story IS, and it carries no coordinate and no id at all.
    #
    # That absence is the safety mechanism rather than an omission. Coordinates
    # are the universal join key in this system, so a node with none cannot be
    # resolved against, cannot be joined to and cannot be cited — which is what
    # stops a whole-piece reading becoming a second `chr_` index that every agent
    # downstream would then hold beside the real one, with nothing to say which
    # to believe. Wave 1 is what makes that structural rather than a request: at
    # wave 1 no registry exists, so there is no `cast_`, no `loc_`, no `chr_` and
    # no `dlg_` for it to name even if it tried.
    #
    # First in the wave-1 group because it is read for orientation before the
    # four world-register lenses below it are read for their content.
    #
    # Exactly one node, `syn_main`, and the table has no way to say so — NAMED
    # can express "not a sequence" and cannot express "exactly one". `vis_` has
    # the same gap today ("one visual file, one per piece") and it has not bitten,
    # because the prompt says one and the ask says one. A count belongs in
    # `diagnose` reading the namespace's rows, not in a form here: `aes_`
    # deliberately PERMITS a second register, so a SINGLETON form would need a
    # per-namespace flag that exactly one row would ever set.
    # Exactly one node, `exp_main` — the expanded user prompt as free prose.
    # NAMED, not ordinal: a bare `exp_0001` is a sequence slot, not the single
    # expansion this optional wave exists to write.
    Namespace("exp_", NAMED, None, "expand_prompt_agent", "0.5", None),
    Namespace("syn_", NAMED, None, "synopsis_agent", "1", None),
    Namespace("aes_", NAMED, None, "aesthetic_agent", "1", None),
    Namespace("vis_", NAMED, None, "visuals_agent", "1", None),
    Namespace("cul_", NAMED, None, "cultures_agent", "1", None),
    Namespace("spc_", NAMED, None, "species_agent", "1", None),
    Namespace("cast_", NAMED, None, "cast_agent", "2", None),
    Namespace("age_", OWNED, "cast_", "cast_agent", "2", None),
    # Extras and crowds after chrono — mapped onto chr_ by presence_agent, not
    # invented at wave 2 while the room is still empty of story events.
    Namespace("xtr_", NAMED, None, "presence_agent", "3.5", None),
    Namespace("crd_", NAMED, None, "presence_agent", "3.5", None),
    Namespace("loc_", NAMED, None, "location_agent", "2", None),
    Namespace("subloc_", OWNED, "loc_", "location_agent", "2", None),
    Namespace("prop_", NAMED, None, "prop_agent", "2", None),
    Namespace("mode_", OWNED, "prop_", "prop_agent", "2", None),
    Namespace("dlg_", ORDINAL, None, "dialogue_agent", "2.5", SOURCE),
    # Where everybody is, and what physical continuity connects one position to
    # the next. Minted BEFORE chrono and that is the whole of the row: macro
    # whereabouts arriving after the event index is fixed is a reconstruction,
    # and a reconstruction cannot change the index it is reconstructing against.
    # Source-ordered, and a global ordinal because choreography_agent's fan-out
    # is `none` — one call, the whole source, nothing to collide with.
    Namespace("cho_", ORDINAL, None, "choreography_agent", "2.7", SOURCE),
    Namespace("chr_", ORDINAL, None, "chrono_agent", "3", SOURCE),
    Namespace("lane_", ORDINAL, None, "chrono_agent", "3", SOURCE, padded=False),
    Namespace("rel_", ORDINAL, None, "relation_agent", "3", SOURCE),
    Namespace("fac_", NAMED, None, "faction_agent", "3", None),
    # The semantic map, and it is one reading rather than two. `narrative_agent`
    # and `thematic_agent` were blind siblings at wave 3 answering overlapping
    # questions over the same moments — what the story turns on, and what it is
    # arguing through those turns — and the second cannot be answered honestly
    # without the first. One agent owns all four now.
    #
    # Four namespaces and not one, because a thread, a turn, a pressure and an
    # argument are four different graph facts and merging the lenses is not a
    # reason to merge what they say. `scene_agent` wants `nar_` and `ke_`;
    # `dlgx_agent` wants `cfl_`; `viewer_agent` wants `nar_`. Flattening them
    # would make every one of those reads a filter over an undifferentiated bag.
    Namespace("nar_", NAMED, None, "thematic_agent", "2.7", None),
    Namespace("ke_", NAMED, None, "thematic_agent", "2.7", None),
    Namespace("cfl_", NAMED, None, "thematic_agent", "2.7", None),
    Namespace("thm_", NAMED, None, "thematic_agent", "2.7", None),
    Namespace("lore_", NAMED, None, "lore_agent", "3", None),
    Namespace("arc_", NAMED, None, "arc_agent", "3.5", None),
    # §6 gives vw_ as "ordinal · keyed to chr_" rather than naming an order.
    # chr_ is source-ordered and a vw_ carries its number, so it inherits it.
    # It stays a global ordinal because viewer_agent's fan-out is `none`: one
    # call, the whole piece, nothing to collide with.
    Namespace("vw_", ORDINAL, None, "viewer_agent", "3.5", SOURCE),
    # Owned by the `chr_` the call was handed. movement_action_agent fans out one
    # call per indexed event, so a global `mov_0114` was a number every one of
    # those calls counted to on its own; 104 nodes emitted, 57 survived, and
    # `mov_0001` was written fifteen times over one run. The owner is the call's
    # own target, which is the one thing a blind call always knows.
    Namespace("mov_", OWNED, "chr_", "movement_action_agent", "3.5", SOURCE),
    Namespace("state_", OWNED, "cast_", "states_agent", "3.5", None),
    # Mid-progress surface flip (jacket off / becomes wet inside one chr_).
    # Owned by the host chr_ so fan-out cannot collide on a global counter.
    Namespace("state_trigger_", OWNED, "chr_", "states_agent", "3.5", None),
    Namespace("scene_", ORDINAL, None, "scene_agent", "4", DELIVERY),
    Namespace("cut_", ORDINAL, None, "cuts_agent", "4", DELIVERY),
    Namespace("page_", ORDINAL, None, "page_agent", "4", DELIVERY),
    # The wave-5 and wave-6 containers, all four owned by the unit the call that
    # mints them was handed. `beat_` hangs off the scene, `evt_` off the beat
    # its own call just minted, `panel_` off the page, `frame_` off whichever
    # wave-4 container the scope named — which is why `frame_`'s owner_prefix is
    # None and the other three carry theirs.
    Namespace("beat_", OWNED, "scene_", "beat_agent", "5", DELIVERY),
    Namespace("evt_", OWNED, "beat_", "beat_agent", "5", DELIVERY),
    Namespace("panel_", OWNED, "page_", "panel_agent", "5", DELIVERY),
    Namespace("frame_", OWNED, None, "frame_agent", "6", DELIVERY),
    # Wave 8 assemble: picture leaves to a media hub, then image / sound / video
    # leaves. Mechanical package only — no LLM. Ids are `media_{picture}`,
    # `image_{picture}`, etc. so ownership is by picture without a second ordinal.
    Namespace("media_", NAMED, None, "assemble", "8", DELIVERY),
    Namespace("image_", NAMED, None, "assemble", "8", DELIVERY),
    Namespace("sound_", NAMED, None, "assemble", "8", DELIVERY),
    Namespace("video_", NAMED, None, "assemble", "8", DELIVERY),
    # One ready-to-read comic sheet: page claim + panels + delivered lines.
    # Mechanical assemble, same wave as image_/video_. Id is comic_page_{page}.
    Namespace("comic_page_", NAMED, None, "assemble", "8", DELIVERY),
    # spk_ — mechanical speech chunks minted after wave 2.5 for performable dlg_.
    # Authored dlgx_ lines stay native (≤15 words each) and are not spk_-chunked.
    Namespace("spk_", OWNED, None, "speech_tags", "2.5", None),
    # dlgx_ — dialogue authored under BALANCED or CREATIVE that the source never
    # contained, minted by dlgx_agent at wave 3.2 and by nobody else. The
    # separate namespace is what lets a STRICT run be checked by reading whether
    # a namespace that should be empty is empty: under STRICT wave 3.2 is not
    # called at all, so the emptiness is by construction rather than restraint.
    #
    # This row deliberately revises Canon and Naming §6, which listed the prefix
    # as ordinal · delivery with owner "unassigned" — written when it had no
    # owner and no wave. Delivery order cannot be assigned at 3.2 because
    # containers do not exist until wave 4.
    #
    # It is owned rather than ordinal for the same reason the four containers
    # are: dlgx_agent fans out one call per exchange and every one of those
    # calls counted `dlgx_0001` upward on its own. The owner is the `chr_` the
    # line is spoken inside, which every authored line already names, so EVENT
    # order stopped being a number an agent had to arrive at and became the
    # structure of the id.
    Namespace("dlgx_", OWNED, "chr_", "dlgx_agent", "3.2", EVENT),
)

NAMESPACES: dict[str, Namespace] = {ns.prefix: ns for ns in _TABLE}

# Longest first, so a prefix that is itself the start of another prefix can
# never win. Nothing in §6 collides today; the sort is what keeps that true
# when a prefix is added.
_PREFIXES_BY_LENGTH: tuple[str, ...] = tuple(
    sorted(NAMESPACES, key=len, reverse=True)
)


TAG_VOCABULARY: dict[str, tuple[str, ...]] = {
    "wave":         ("0.5", "1", "2", "2.2", "2.5", "2.7", "3", "3.2", "3.4", "3.5", "4", "5", "6", "7", "8", "9"),
    "kind":         ("declare", "extract", "index", "interpret", "compose", "judge", "render", "edit"),
    "scope":        ("full-feature", "feature-length", "short-film", "comic", "trailer"),
    "attested":     ("stated", "implied", "required", "authored"),
    "dress_source": ("stated", "cultural", "factional"),
    "tier":         ("cast", "extra", "crowd"),
    "freedom":      ("balanced", "creative"),
    # open-valued: grain/, lane/, authored_by/, locked/
}
# `freedom/` marks any node that exists because a freedom tier permitted an
# addition the source did not supply — an authored line, an entity invented under
# CREATIVE. It is what makes "show me every word and every thing the source did
# not supply, and which tier let it in" one query instead of a walk across every
# namespace, and that question is the whole reason `dlgx_` is its own namespace.
#
# It is separate from `tier/` because `tier/` was already closed over cast ·
# extra · crowd. One namespace holding two vocabularies means `tier/extra` and
# `tier/creative` read the same index, so a query for every extra in the piece
# comes back holding authored dialogue — silently, with nothing erroring.
#
# There is no `freedom/strict`: STRICT grants no additions, so it has nothing to
# sit on, and a value that can never appear would read as though the tier were
# recorded somewhere it is not. Under STRICT the record is the emptiness of the
# gated namespace, which `store.query.gated_namespace_rows` reads on every run.
# A tag records how a claim was reached. Nothing in this codebase may score,
# rank, threshold or drop on one.


# --------------------------------------------------------------------------- #
# Audit fields — what an agent computed about its own work
# --------------------------------------------------------------------------- #
#
# Two kinds of field arrive on a node and only one of them is about the story.
# A **content** field is something the agent found in the source: `line`,
# `extent`, `participants`, `dialogue`. An **audit** field is arithmetic the
# agent did about its own sweep — `chrono_agent`'s `grain_check` states rows per
# event so far against rows per event since the last check, and `sweep_close`
# states the last row examined, the events indexed, the opening figure against
# the closing one, and the rows left unclaimed.
#
# Making the agent STATE the number is the mechanism, not a nicety: a live run
# drifted from 9.4 to 36.9 rows per event under a prompt that already warned
# against drifting, because nothing forced it to compute. So the fields are
# emitted, stored verbatim, projected to the document map and read by
# `diagnose`. What they must not do is ride into another agent's payload.
# `chr_` nodes render field by field into every downstream prefix, so a dozen
# `grain_check` strings would be paid for on every call in the system, read by
# nobody, diluting the index the payload exists to carry.
#
# The rule is here rather than in a filter beside the renderer for the same
# reason `TAG_VOCABULARY` is here: this module is the protocol every other one
# speaks, and audit-versus-content is a fact about a field NAME, which is what
# this module is made of — pure functions over strings, no store, no I/O. Every
# renderer in the system already imports canon, so asking it costs nothing and
# there is exactly one answer. A filter living in `context/registries.py` would
# have to be found and edited a second time by whoever wrote `waves/runner.py`,
# and a third time by the next surface, which is how one of them ends up
# disagreeing with the others in silence.
#
# **Declared, never inferred.** A field nobody declared as audit renders, always.
# The predicate is a whitelist of withholding rather than a pattern over names,
# because the failure it must not have is swallowing content: a suffix rule on
# `_check` or `_close` would quietly eat a `continuity_check` an agent wrote
# about the story, and the loss would look exactly like an agent that never
# emitted the field.
#
# There are two ways to be declared, and the second one is the one that scales.

#: A field name that opens with this marker declares itself. A new agent adding
#: a self-check — `blocking_agent` naming which frame edge each subject sits on
#: before it closes a patch, say — writes `audit_edges` and is withheld from
#: every payload without editing this file or any other. That is the whole point
#: of the marker: the alternative is a register somebody has to remember, and a
#: self-check nobody remembered to register is a self-check that costs every
#: downstream call in the system and buys nothing.
AUDIT_MARKER = "audit_"

#: The named audit fields that predate the marker. Both are `chrono_agent`'s and
#: both are spelled this way in `agent_prompts/roles/chrono_agent.md` and in its
#: worked example, so they are registered rather than renamed — a prompt and its
#: example are one artifact, and renaming a field to satisfy a code convention
#: would edit the contract to fit the mechanism. The set is closed and small on
#: purpose; anything new should carry the marker instead.
AUDIT_FIELDS: frozenset[str] = frozenset({"grain_check", "sweep_close"})


def is_audit_field(name: object) -> bool:
    """Is this field name declared as an agent's arithmetic about its own work?

    True for a name in :data:`AUDIT_FIELDS` and for any name opening with
    :data:`AUDIT_MARKER`. False for everything else, including anything that is
    not a string — an undeclared field renders, and a predicate that guessed
    would be code deciding an agent's field is uninteresting, which is exactly
    what constraint 1 forbids.

    Answers about a **top-level field name** and nothing else. A key nested
    inside a field's value is part of a structure the agent authored, and
    reaching into it would be this rule editing content rather than declining to
    forward an audit line.
    """
    if not isinstance(name, str) or not name:
        return False
    return name in AUDIT_FIELDS or name.startswith(AUDIT_MARKER)


# --------------------------------------------------------------------------- #
# Namespaces
# --------------------------------------------------------------------------- #

def namespace_for(cid: str) -> Namespace | None:
    """The namespace this id belongs to, by longest matching prefix."""
    if not isinstance(cid, str) or not cid:
        return None
    for prefix in _PREFIXES_BY_LENGTH:
        if cid.startswith(prefix):
            return NAMESPACES[prefix]
    return None


def in_ordinal_span(cid: str, first: str, last: str) -> bool:
    """Does this id fall inside the closed range `first`..`last`?

    Zero-padding is what makes this a text comparison rather than an arithmetic
    one, and the padding rule exists for exactly this reason — §6 pads ordinals
    to four digits *so that unpadded ids do not sort as text*, and `_ordinal_
    problems` refuses one that is not. So `chr_0001 <= chr_0015 <= chr_0031`
    reads off the strings, and any id that got past minting sorts correctly.

    Three things make it False rather than an approximation, because a range
    test that guesses is a range test that silently widens:

    - **All three must be the same namespace.** A `chr_` inside a span of `dlg_`
      is not a question with an answer.
    - **The namespace must be an unpadded-refusing ordinal.** `lane_` is ordinal
      and `padded=False`, so `lane_9` and `lane_10` do not compare as text and
      this declines rather than reporting `lane_10 < lane_9`.
    - **The bounds must be the right way round.** A reversed pair is a malformed
      claim, not an empty range to be quietly accepted.
    """
    ns = namespace_for(cid)
    if ns is None or ns.form != ORDINAL or not ns.padded:
        return False
    if namespace_for(first) is not ns or namespace_for(last) is not ns:
        return False
    if first > last:
        return False
    return first <= cid <= last


def _lookup(prefix: str) -> Namespace | None:
    """Table lookup that also answers to the store's bare `type` spelling.

    `nodes.type` holds the prefix without its underscore — `cast`, not `cast_` —
    so a caller holding a node's type would otherwise have to re-attach the
    underscore before it could ask anything about the namespace. Resolving a
    table key is not correcting a cid; nothing here rewrites an id.
    """
    if not isinstance(prefix, str) or not prefix:
        return None
    found = NAMESPACES.get(prefix)
    if found is not None:
        return found
    return NAMESPACES.get(prefix + "_")


def owner_of(prefix: str) -> str:
    """The single agent that mints in this namespace.

    Raises KeyError for a prefix §6 does not list, because the alternative is
    returning an empty string that a caller would print into a report as though
    some agent owned it.
    """
    ns = _lookup(prefix)
    if ns is None:
        raise KeyError(f"no namespace {prefix!r} in Canon and Naming v1.5 §6")
    return ns.agent


def _require(prefix: str, form: str) -> Namespace:
    ns = _lookup(prefix)
    if ns is None:
        raise ValueError(f"no namespace {prefix!r} in Canon and Naming v1.5 §6")
    if ns.form != form:
        raise ValueError(
            f"{ns.prefix} is a {ns.form} namespace, not {form}; "
            f"the form is a property of the namespace, not a choice"
        )
    return ns


# --------------------------------------------------------------------------- #
# Slugs
# --------------------------------------------------------------------------- #

# Characters that NFKD will not decompose into an ASCII letter plus a mark, so
# they would otherwise be dropped and silently shorten a name.
_TRANSLITERATE = str.maketrans({
    "ß": "ss", "ẞ": "ss",
    "æ": "ae", "Æ": "ae",
    "œ": "oe", "Œ": "oe",
    "ø": "o", "Ø": "o",
    "đ": "d", "Đ": "d", "ð": "d", "Ð": "d",
    "ł": "l", "Ł": "l",
    "þ": "th", "Þ": "th",
    "ı": "i", "İ": "i",
    "№": "no", "&": " and ",
})

# Apostrophes join rather than separate, which is why they are handled apart
# from every other punctuation mark: "Sally's Party" is `crd_sallys_party` in
# §6, not `crd_sally_s_party`.
_APOSTROPHES = str.maketrans({"'": "", "’": "", "‘": "", "ʼ": "", "`": "", "´": ""})

_ARTICLES = frozenset({"the", "a", "an"})

# Titles and honorifics are not part of a name — "the Harbour Office" is
# `loc_harbour_office` — and dropping them is also what makes two Rens
# disambiguate by meaning: `cast_ren_harbourmaster` keeps the word that
# distinguishes and loses the word that does not.
_TITLES = frozenset({
    "mr", "mrs", "ms", "mx", "miss", "sir", "dame", "lord", "lady",
    "madam", "madame", "mme", "mlle", "monsieur", "herr", "frau", "senor",
    "senora", "senorita", "signor", "signora",
    "dr", "doctor", "prof", "professor", "rev", "reverend", "hon",
    "capt", "captain", "cmdr", "commander", "sgt", "sergeant", "lt",
    "lieutenant", "col", "colonel", "gen", "general", "maj", "major",
    "adm", "admiral", "cpl", "corporal", "det", "detective", "insp",
    "inspector", "ofc", "officer", "chief",
})

_WORD_SPLIT = re.compile(r"[^a-z0-9]+")


def _fold(name: str) -> str:
    """ASCII-fold, so a non-ASCII name transliterates rather than crashing."""
    text = str(name).translate(_APOSTROPHES).translate(_TRANSLITERATE)
    decomposed = unicodedata.normalize("NFKD", text)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return stripped.encode("ascii", "ignore").decode("ascii").lower()


def _truncate(slug: str, limit: int = SLUG_MAX) -> str:
    """Cut at a word boundary, so a truncated slug still reads as words."""
    if len(slug) <= limit:
        return slug
    if slug[limit] == "_":
        return slug[:limit]
    head = slug[:limit]
    boundary = head.rfind("_")
    # A single word longer than the ceiling has no boundary to cut at, so it
    # takes the hard cut. Better a clipped word than a slug nobody can read.
    return head[:boundary] if boundary > 0 else head


def slugify(name: str) -> str:
    """A name in the source, turned into the handle an agent writes.

    lowercase ASCII `[a-z0-9_]`, words joined by underscores, articles and
    honorifics and titles dropped, truncated at a word boundary at forty
    characters.

    Digits survive: §6's own example for an extra is `xtr_news_reporter_1`,
    because an anonymous walk-on's name genuinely is "News Reporter 1". The
    canon's ban on a bare number is a ban on *disambiguating* with one —
    `cast_ren_1` and `cast_ren_2` where the meanings differ — and that is a
    judgment about intent, which code cannot see and must not make. `validate`
    reports a slug that is nothing but digits; nothing strips one.
    """
    if name is None:
        return ""
    words = [w for w in _WORD_SPLIT.split(_fold(name)) if w]
    if not words:
        return ""
    kept = [w for w in words if w not in _ARTICLES]
    while kept and kept[0] in _TITLES:
        kept = kept[1:]
    # A name made of nothing but furniture still needs a handle, and an empty
    # slug is not one. "The The" keeps its words.
    return _truncate("_".join(kept or words))


# --------------------------------------------------------------------------- #
# Minting
# --------------------------------------------------------------------------- #

def mint_named(prefix: str, name: str) -> str:
    """`mint_named("cast_", "the Ren")` -> `cast_ren`."""
    ns = _require(prefix, NAMED)
    slug = slugify(name)
    if not slug:
        raise ValueError(f"{ns.prefix}: {name!r} slugifies to nothing, so there is no id to mint")
    return ns.prefix + slug


def mint_ordinal(prefix: str, n: int) -> str:
    """Zero-padded to four digits, and to five past 9,999.

    The padding is not cosmetic: it makes ids sort correctly as text, which is
    what lets a registry be read in order without anyone parsing it.
    """
    ns = _require(prefix, ORDINAL)
    if not isinstance(n, int) or isinstance(n, bool):
        raise ValueError(f"{ns.prefix}: an ordinal is an int, got {n!r}")
    if n < 0:
        raise ValueError(f"{ns.prefix}: {n} is negative; ordinals count from the start of a sequence")
    if not ns.padded:
        return f"{ns.prefix}{n}"
    return f"{ns.prefix}{n:04d}"


def mint_owned(prefix: str, owner_cid: str, name: str) -> str:
    """`mint_owned("state_", "cast_ren", "oilskin")` -> `state_ren_oilskin`.

    The owner segment is the parent's slug **without** its prefix. That is what
    makes assigning `state_ren_oilskin` to `cast_sett` self-evidently wrong on
    sight — a failure class v1 had to warn about repeatedly, killed here by a
    naming rule instead of a validator.

    **An owned sequence keeps the parent's prefix**, so
    `mint_owned("frame_", "scene_0002", "0001")` is `frame_scene_0002_0001` and
    not `frame_0002_0001`. Dropping the prefix works for a named parent because
    `ren` is a word that identifies its owner on sight; an ordinal parent's slug
    is a bare number, and `frame_0002_0001` reads as belonging to `frame_0002`
    while `mov_0002_0001` and `beat_0002_0001` would be three different owners
    wearing one segment. The whole safety property of owner-scoping is that the
    owner is obvious in the string, and a bare number is not an owner.
    """
    ns = _require(prefix, OWNED)
    owner_ns = namespace_for(owner_cid)
    if owner_ns is None:
        raise ValueError(f"{ns.prefix}: {owner_cid!r} is not an id in any namespace, so it cannot own one")
    if ns.owner_prefix is not None and owner_ns.prefix != ns.owner_prefix:
        raise ValueError(
            f"{ns.prefix} belongs to a {ns.owner_prefix} node; {owner_cid} is a {owner_ns.prefix} node"
        )
    if not owner_cid[len(owner_ns.prefix):]:
        raise ValueError(f"{ns.prefix}: {owner_cid!r} is a bare prefix with no slug to own by")
    if ns.owned_sequence:
        owner_segment = owner_cid
        if validate(owner_cid):
            raise ValueError(
                f"{ns.prefix}: {owner_cid!r} is carried whole into the id it owns, so it "
                f"has to be a well-formed one — {'; '.join(validate(owner_cid))}"
            )
    else:
        owner_segment = owner_cid[len(owner_ns.prefix):]
    slug = slugify(name)
    if not slug:
        raise ValueError(f"{ns.prefix}: {name!r} slugifies to nothing, so there is no id to mint")
    return f"{ns.prefix}{owner_segment}_{slug}"


def mint_owned_ordinal(prefix: str, owner_cid: str, n: int) -> str:
    """`mint_owned_ordinal("frame_", "scene_0002", 1)` -> `frame_scene_0002_0001`.

    The mint a fan-out call actually performs. `n` counts from 1 **inside this
    owner**, not across the piece, and that restart is the point rather than a
    concession: a call handed one scene can count inside that scene and cannot
    know how many frames the fourteen scenes running beside it have written. The
    piece-wide position it cannot know is `delivery_order`, which the node
    carries as a field.
    """
    ns = _require(prefix, OWNED)
    if not ns.owned_sequence:
        raise ValueError(
            f"{ns.prefix} is an owned name, not an owned sequence — its slug names a "
            f"thing rather than a position, so there is no number to mint. Use mint_owned."
        )
    if not isinstance(n, int) or isinstance(n, bool):
        raise ValueError(f"{ns.prefix}: a position is an int, got {n!r}")
    if n < 0:
        raise ValueError(f"{ns.prefix}: {n} is negative; positions count from the start of a sequence")
    return mint_owned(prefix, owner_cid, f"{n:04d}" if ns.padded else str(n))


# --------------------------------------------------------------------------- #
# Reading an id
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class ParsedCid:
    cid: str
    prefix: str
    form: str
    owner_slug: str | None
    slug: str
    ordinal: int | None
    # Additive to the contract's shape. The owner segment read back as a whole
    # id, so a caller does not have to know which of the two owned forms it is
    # holding to name the parent. None where the parent cannot be named: a
    # non-sequence owned id whose namespace declares no `owner_prefix` carries
    # a slug and no prefix, and inventing the prefix would be a guess.
    owner_cid: str | None = None


# A well-formed body: words of [a-z0-9] joined by single underscores. Anything
# with a doubled, leading or trailing underscore is not one, and is reported by
# `validate` rather than tidied up here.
_BODY = re.compile(r"[a-z0-9]+(?:_[a-z0-9]+)*")

# A position inside an owner, ending at an underscore or at the end of the id.
# Anchored so `frame_scene_00020001` does not read as position 20001 of a scene
# nobody declared: the digits have to end where a segment ends.
_POSITION = re.compile(r"[0-9]+(?=_|$)")


def _read_owner_cid(body: str) -> tuple[str, str] | None:
    """Read a whole owner id off the front of an owned-sequence body.

    Returns `(owner_cid, remainder)`, or None where the front of the body is not
    an id this table can read to its end. None is the honest answer and nothing
    is guessed at: the boundary is found structurally, by walking the owner's own
    form, so `evt_beat_scene_0002_0001_0001` resolves to `beat_scene_0002_0001`
    plus `0001` and not to whichever underscore came first.

    A NAMED owner is not readable this way and returns None, because a name has
    no fixed end — that is the same ambiguity §2 warns about for
    `state_ren_smith_after_the_wall`, and no owned sequence in the table has a
    named parent.
    """
    ns = namespace_for(body)
    if ns is None:
        return None
    inner = body[len(ns.prefix):]
    if ns.form == ORDINAL:
        match = _POSITION.match(inner)
        if match is None:
            return None
        digits = match.group(0)
        return (ns.prefix + digits, inner[len(digits):].lstrip("_"))
    if ns.owned_sequence:
        nested = _read_owner_cid(inner)
        if nested is None:
            return None
        owner_cid, rest = nested
        match = _POSITION.match(rest)
        if match is None:
            return None
        digits = match.group(0)
        return (f"{ns.prefix}{owner_cid}_{digits}", rest[len(digits):].lstrip("_"))
    return None


def _split_owner(body: str, owner_slugs: Iterable[str] | None) -> tuple[str, str]:
    """Split an owned body into owner and slug. Longest known owner wins.

    Without `owner_slugs` the split is at the first underscore, which is right
    for `state_ren_oilskin` and wrong for a two-word owner like `cast_ren_smith`
    — `state_ren_smith_oilskin` reads as owner `ren`, slug `smith_oilskin`. The
    cid itself is untouched either way; only this structural reading of it is
    uncertain, and a caller that holds the cast registry can hand the real slugs
    in and remove the guess.
    """
    if owner_slugs:
        for candidate in sorted(set(owner_slugs), key=len, reverse=True):
            if candidate and body.startswith(candidate + "_"):
                return candidate, body[len(candidate) + 1:]
    owner, sep, slug = body.partition("_")
    return owner, slug if sep else ""


def parse(cid: str, *, owner_slugs: Iterable[str] | None = None) -> ParsedCid | None:
    """Read an id's structure, or None where there is none to read.

    `owner_slugs` is optional and additive to the contract's signature: it is
    the set of parent slugs a caller already holds, used only to split an owned
    id at the right underscore. It never changes the cid and never invents one.
    """
    if not isinstance(cid, str) or not cid:
        return None
    ns = namespace_for(cid)
    if ns is None:
        return None
    body = cid[len(ns.prefix):]
    if not body or not _BODY.fullmatch(body):
        return None
    if ns.form == ORDINAL:
        if not body.isdigit():
            return None
        # The digit string is kept verbatim so a caller can see the padding it
        # was written with; the int is the number it means.
        return ParsedCid(cid, ns.prefix, ORDINAL, None, body, int(body))
    if ns.owned_sequence:
        read = _read_owner_cid(body)
        if read is None:
            return None
        owner_cid, slug = read
        if not slug or not slug.isdigit():
            return None
        # `owner_slug` holds the owner segment exactly as it is written in the
        # id, which for a sequence is the whole parent cid. `ordinal` is the
        # position inside that parent — not a place in the piece, which is what
        # `delivery_order` on the node is for.
        return ParsedCid(cid, ns.prefix, OWNED, owner_cid, slug, int(slug), owner_cid)
    if ns.form == OWNED:
        owner_slug, slug = _split_owner(body, owner_slugs)
        if not owner_slug or not slug:
            return None
        owner_cid = None if ns.owner_prefix is None else ns.owner_prefix + owner_slug
        return ParsedCid(cid, ns.prefix, OWNED, owner_slug, slug, None, owner_cid)
    return ParsedCid(cid, ns.prefix, NAMED, None, body, None)


def owner_slug_of(cid: str) -> str:
    """The segment an id contributes to the ids it owns — its slug, no prefix.

    `owner_slug_of("loc_high_forest")` is `high_forest`, which is what
    `subloc_high_forest_sunroot_shelf` carries. `""` where there is no slug to
    give, which is the honest answer for a bare prefix or a string in no
    namespace, and is the value that makes every comparison below fail rather
    than match everything.

    An owned SEQUENCE carries its parent whole rather than by slug — see
    `mint_owned` — so this is not the segment to look for there. `is_owned_by`
    is the question worth asking either way, and it knows which of the two it is
    holding.
    """
    ns = namespace_for(cid)
    if ns is None:
        return ""
    return cid[len(ns.prefix):]


def is_owned_by(cid: str, owner_cid: str) -> bool:
    """Does this id declare `owner_cid` as its parent?

    A structural reading of two strings and nothing else. No store is consulted,
    nothing is minted, and neither string is changed — this answers the one
    question a caller holding a parent has about a node: *is this one of mine?*

    **The parent is handed in rather than guessed at, and that is the whole
    reason this exists.** An owned name splits at the first underscore where
    nothing supplies the real owner slugs, so `subloc_high_forest_sunroot_shelf`
    reads as owner `high` — and a caller comparing that against
    `loc_high_forest` would read every room of a two-word place as somebody
    else's. Passing the candidate parent's own slug as the only candidate
    removes the guess: the split either lands on that parent or the id is not
    that parent's.

    An owned sequence — `frame_scene_0002_0001` — carries its parent whole and
    is read structurally, so the same call answers for both owned forms.

    False for an id that is not owned, for one that names no parent its
    namespace can spell, and for anything malformed enough that `parse` cannot
    read it. A malformed id is `validate`'s to report; refusing to claim a
    parent for it here is not a second opinion about it.
    """
    if not isinstance(cid, str) or not isinstance(owner_cid, str):
        return False
    slug = owner_slug_of(owner_cid)
    if not slug:
        return False
    parsed = parse(cid, owner_slugs=[slug])
    return parsed is not None and parsed.owner_cid == owner_cid


_ALLOWED_CHAR = re.compile(r"[a-z0-9_]")


def validate(cid: str, *, expect_prefix: str | None = None) -> list[str]:
    """Every problem with this id, in plain language. `[]` when it is clean.

    Never raises, whatever it is handed, and never returns a corrected id. A
    caller that wanted the corrected id would apply it, and code correcting an
    agent's id is the thing constraint 1 exists to forbid — a wrong id that gets
    silently fixed is a dropped claim nobody ever sees.
    """
    problems: list[str] = []
    if not isinstance(cid, str):
        return [f"{cid!r} is not a string, so it is not an id"]
    if not cid:
        return ["the id is empty"]

    bad = sorted({ch for ch in cid if not _ALLOWED_CHAR.fullmatch(ch)})
    if bad:
        rendered = " ".join(repr(ch) for ch in bad)
        problems.append(f"{cid}: contains {rendered}; an id is lowercase ASCII [a-z0-9_] only")

    ns = namespace_for(cid)

    if expect_prefix is not None:
        expected = _lookup(expect_prefix)
        wanted = expected.prefix if expected is not None else expect_prefix
        if expected is None:
            problems.append(f"expected prefix {expect_prefix!r} is not a namespace in Canon and Naming v1.5 §6")
        if not cid.startswith(wanted):
            owner = f" ({expected.agent} mints those)" if expected is not None else ""
            problems.append(f"{cid}: expected an id in {wanted}{owner}")

    if ns is None:
        problems.append(f"{cid}: no namespace in Canon and Naming v1.5 §6 owns this prefix")
        return problems

    body = cid[len(ns.prefix):]
    if not body:
        problems.append(f"{cid}: nothing follows the {ns.prefix} prefix")
        return problems
    if body.startswith("_") or body.endswith("_") or "__" in body:
        problems.append(f"{cid}: underscores separate words, one at a time")

    if ns.form == ORDINAL:
        problems.extend(_ordinal_problems(cid, ns, body))
    elif ns.form == OWNED:
        problems.extend(_owned_problems(cid, ns, body))
    else:
        problems.extend(_named_problems(cid, ns, body))
    return problems


def _ordinal_problems(cid: str, ns: Namespace, body: str) -> list[str]:
    if not body.isdigit():
        return [f"{cid}: {ns.prefix} is an ordinal namespace, so {body!r} should be a number"]
    problems: list[str] = []
    if len(body) < 4 and ns.padded:
        problems.append(
            f"{cid}: ordinals are zero-padded to four digits, and {body!r} is {len(body)}; "
            f"unpadded ids do not sort as text"
        )
    elif len(body) > 4 and int(body) < 10 ** (len(body) - 1):
        problems.append(
            f"{cid}: padded to {len(body)} digits, but {int(body)} needs {max(4, len(str(int(body))))}; "
            f"padding extends past four only once a project exceeds 9,999"
        )
    return problems


def _named_problems(cid: str, ns: Namespace, body: str) -> list[str]:
    problems: list[str] = []
    if body.isdigit():
        problems.append(
            f"{cid}: {body!r} is a bare number; named ids disambiguate by meaning, "
            f"so two Rens are {ns.prefix}ren_harbourmaster and {ns.prefix}ren_smith"
        )
    if len(body) > SLUG_MAX:
        problems.append(f"{cid}: the slug is {len(body)} characters; the canon truncates at {SLUG_MAX}")
    return problems


def _owned_sequence_problems(cid: str, ns: Namespace, body: str) -> list[str]:
    """An owned sequence: `<prefix><owner cid>_<NNNN>`, and why it is not an ordinal.

    The refusal that matters here is the bare ordinal. `frame_0913` is not a
    frame with a formatting problem — it is an id that fourteen parallel calls
    can all mint, and on the run that produced this rule they did: 212 frames
    emitted, 70 in the graph, `frame_0001` written eleven times, no call
    reporting anything. So the message says what the id cannot do rather than
    what it looks like.

    Reported, never renamed. An id that arrives in the old shape is stored in the
    old shape and this sentence is what says so.
    """
    owner = ns.owner_prefix or "the unit this call was handed"
    if "_" not in body.strip("_"):
        return [
            f"{cid}: {ns.prefix} is owner-scoped, so it reads {ns.prefix}<owner>_<NNNN> "
            f"— {owner} in full, then this node's place inside it, from 0001. "
            f"{cid} is a bare ordinal, and a bare ordinal is a number every call of "
            f"this fan-out counts to on its own: none of them can see the others, so "
            f"they all mint it and the last write wins."
        ]
    problems: list[str] = []
    read = _read_owner_cid(body)
    if read is None:
        return [
            f"{cid}: the segment after {ns.prefix} has to be a whole id for "
            f"{owner}, written with its prefix — {ns.prefix}{ns.owner_prefix or 'scene_'}0002_0001 "
            f"— and {body!r} does not read as one."
        ]
    owner_cid, slug = read
    owner_ns = namespace_for(owner_cid)
    if ns.owner_prefix is not None and (owner_ns is None or owner_ns.prefix != ns.owner_prefix):
        problems.append(
            f"{cid}: {ns.prefix} hangs off a {ns.owner_prefix} node, and {owner_cid} is not one"
        )
    if not slug:
        problems.append(f"{cid}: nothing follows the owner, so it names no position inside it")
        return problems
    if not slug.isdigit():
        problems.append(
            f"{cid}: {slug!r} is this node's place inside {owner_cid}, so it is a number"
        )
        return problems
    if len(slug) < 4 and ns.padded:
        problems.append(
            f"{cid}: positions are zero-padded to four digits, and {slug!r} is "
            f"{len(slug)}; unpadded ids do not sort as text"
        )
    elif len(slug) > 4 and int(slug) < 10 ** (len(slug) - 1):
        # The same rule the ordinals carry: over-padding breaks the text sort in
        # the other direction, and it is what a caller reaches for when it means
        # to widen a namespace it has not filled.
        problems.append(
            f"{cid}: padded to {len(slug)} digits, but {int(slug)} needs "
            f"{max(4, len(str(int(slug))))}; padding extends past four only once "
            f"an owner holds more than 9,999"
        )
    return problems


def _owned_problems(cid: str, ns: Namespace, body: str) -> list[str]:
    if ns.owned_sequence:
        return _owned_sequence_problems(cid, ns, body)
    problems: list[str] = []
    owner = ns.owner_prefix or "parent"
    if "_" not in body.strip("_"):
        problems.append(
            f"{cid}: {ns.prefix} is owner-scoped, so it reads "
            f"{ns.prefix}<owner>_<slug> — the {owner} slug without its prefix"
        )
        return problems
    if ns.owner_prefix is not None and body.startswith(ns.owner_prefix):
        problems.append(
            f"{cid}: the owner segment carries its prefix; {ns.owner_prefix}ren gives "
            f"{ns.prefix}ren_<slug>, not {ns.prefix}{ns.owner_prefix}ren_<slug>"
        )
    _, slug = _split_owner(body, None)
    if len(slug) > SLUG_MAX:
        problems.append(f"{cid}: the slug is {len(slug)} characters; the canon truncates at {SLUG_MAX}")
    return problems


# --------------------------------------------------------------------------- #
# guids
# --------------------------------------------------------------------------- #

_GUID_LOCK = threading.Lock()
_GUID_LAST_MS = -1
_GUID_COUNTER = 0
_GUID_COUNTER_MAX = 0xFFF   # rand_a is twelve bits


def new_guid() -> str:
    """A UUIDv7 — 48-bit millisecond timestamp, version 7, variant 10.

    Time-ordered, so ids sort by creation and a table of nodes read in guid
    order is a table read in the order the run wrote it. The stdlib has no
    uuid7 before 3.14, so this is the RFC 9562 layout written out.

    The twelve `rand_a` bits carry a counter rather than random bits, because
    two nodes written in the same millisecond would otherwise sort by chance —
    and "time-ordered except sometimes" is a property nothing can rely on. The
    counter is seeded low-random per millisecond so ids are not guessable in
    sequence, and a millisecond that exhausts it borrows the next one.
    """
    global _GUID_LAST_MS, _GUID_COUNTER
    with _GUID_LOCK:
        now = time.time_ns() // 1_000_000
        if now > _GUID_LAST_MS:
            _GUID_LAST_MS = now
            _GUID_COUNTER = secrets.randbits(10)
        else:
            # Also the branch a backwards clock lands in: the last stamp we
            # issued wins, so the sequence never goes backwards.
            _GUID_COUNTER += 1
            if _GUID_COUNTER > _GUID_COUNTER_MAX:
                _GUID_LAST_MS += 1
                _GUID_COUNTER = 0
        stamp, counter = _GUID_LAST_MS, _GUID_COUNTER

    tail = secrets.randbits(62)
    raw = bytearray(16)
    raw[0:6] = stamp.to_bytes(6, "big")
    raw[6] = 0x70 | (counter >> 8)          # version 7 in the high nibble
    raw[7] = counter & 0xFF
    raw[8] = 0x80 | (tail >> 56)            # variant 10 in the top two bits
    raw[9:16] = (tail & ((1 << 56) - 1)).to_bytes(7, "big")
    hexed = raw.hex()
    return f"{hexed[0:8]}-{hexed[8:12]}-{hexed[12:16]}-{hexed[16:20]}-{hexed[20:32]}"


# --------------------------------------------------------------------------- #
# Rehydration
# --------------------------------------------------------------------------- #

# Greedy over [a-z0-9_], which is what makes the match longest-first: the body
# runs to the end of the id and cannot stop at `cast_ren` inside
# `cast_ren_smith`. The lookbehind keeps `broadcast_ren` from being read as an
# id, and the lookahead refuses a half-match like `cast_renSmith` — a token
# that is not an id stays visible rather than being partly substituted.
_CID_IN_TEXT = re.compile(
    r"(?<![A-Za-z0-9_])(?:"
    + "|".join(re.escape(p) for p in _PREFIXES_BY_LENGTH)
    + r")[a-z0-9_]+(?![A-Za-z0-9])"
)


def find_cids(text: str) -> list[tuple[int, int, str]]:
    """`(start, end, cid)` for every bare id in running text, longest match first.

    `end` is exclusive, so `text[start:end] == cid`. Ids are written bare in
    prose — no brackets, no backticks — which is why this scans rather than
    parses.
    """
    if not isinstance(text, str) or not text:
        return []
    found: list[tuple[int, int, str]] = []
    for match in _CID_IN_TEXT.finditer(text):
        token = match.group(0)
        ns = namespace_for(token)
        if ns is None:      # unreachable: the pattern is built from the prefixes
            continue
        # A trailing underscore belongs to no id, so it belongs to the prose.
        body = token[len(ns.prefix):].rstrip("_")
        if not body:
            continue        # a bare prefix is not an id
        cid = ns.prefix + body
        found.append((match.start(), match.start() + len(cid), cid))
    return found


def rehydrate(text: str, resolver: Callable[[str], str | None]) -> str:
    """Substitute each id for the resolver's text.

    A resolver returning None leaves the raw token **exactly as written** —
    never guessed at, never removed, never bracketed. That is the whole safety
    property of read-full-write-pointer: an id that resolves to nothing is a
    dropped node, and it has to stay legible in the output for anyone to notice.

    Substituted text is not rescanned, so a display name that happens to contain
    an id is not expanded a second time.
    """
    if not isinstance(text, str) or not text:
        return text
    out: list[str] = []
    cursor = 0
    for start, end, cid in find_cids(text):
        replacement = resolver(cid)
        if replacement is None:
            continue
        out.append(text[cursor:start])
        out.append(replacement)
        cursor = end
    out.append(text[cursor:])
    return "".join(out)
