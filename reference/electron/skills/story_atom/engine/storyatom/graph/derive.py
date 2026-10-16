"""Pointers the agents already wrote, moved into the table that indexes pointers.

The `edges` table is thinner than the graph really is, and not because anything
went wrong: an agent writes `evt_id` on a frame, `events[]` on a beat, `speaker`
on a line and `cast_present` on a scene, and every one of those is a pointer. Only
the handful an agent also chose to spell as an edge is findable from the other
end. So *who speaks this line* is one lookup and *which lines does Lyra speak* is
a scan of the whole store.

This pass reads the declared pointers and writes the rows that make them
findable. **It is mechanical and it is not inference.** It moves a pointer the
agent made, in a field the agent named, into the table whose job is indexing
pointers. It invents no relationship, it reads no prose for intent, and it never
decides that two things are related because they look related.

Four properties hold it inside constraint 1.

**Additive, always.** Nothing is deleted and nothing is altered. An edge an agent
wrote is left exactly as written, and a derived edge that would duplicate one is
not written at all — so a re-run adds nothing the second time and the pass is
idempotent by construction rather than by a flag.

**Every derived row says so.** `authored_by` reads `derive:<field>`, so the table
distinguishes what an agent asserted from what this pass indexed, and it names
the field it was read from. Nothing downstream has to guess, and a caller can
drop every derived row and get the original table back.

**A pointer at nothing is reported, not closed.** `declared_edges` returns the
unresolved pointers beside the resolvable ones and `materialise` writes neither
end of them. Reaching for the nearest plausible node is the id normalisation
v1.5 deleted, arriving one field at a time.

**The table is the whole of the policy.** `POINTERS` says which field on which
namespace declares which relation, pointing into which namespaces. A field that
is not in it is not derived from — which is a limit, said out loud, rather than a
scan that decides for itself what a field meant.

**Direction.** An edge reads as a sentence: `from type to`. Most pointers run
from the node that declared them, which is the convention the agents already
follow — *`frame_scene_0012_0003` cites `state_ren_oilskin`*. A few run the other
way, and `Pointer.reverse` marks them: `cast_present` on a scene declares that
*`cast_lyra` appears_in `scene_0005`*, not that the scene appears in Lyra. The
declaring node is recorded in `evidence` either way, so nothing about where the
claim was written is lost.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from storyatom import canon
from storyatom.graph.resolve import NodeIndex, field_ids
from storyatom.store.db import Edge, Node, Store

__all__ = [
    "APPLIES_OVER",
    "DERIVED",
    "POINTERS",
    "Declared",
    "DeriveResult",
    "Pointer",
    "applies_fields",
    "applies_pointers",
    "declared_edges",
    "derived_by",
    "is_derived",
    "materialise",
    "pointers_for",
]

#: What `authored_by` opens with on every row this module writes. The full value
#: is `derive:<field>` — the mark and the provenance in one column, because a
#: column that only said "derived" would leave a reader unable to tell an edge
#: read from `speaker` from one read from `addressee`.
DERIVED = "derive"


def is_derived(edge: Edge) -> bool:
    """Whether this row was written by this pass rather than by an agent."""
    return edge.authored_by.startswith(DERIVED + ":")


def derived_by(edge: Edge) -> str:
    """The field a derived row was read from, or `""` for an agent's own edge."""
    return edge.authored_by[len(DERIVED) + 1:] if is_derived(edge) else ""


@dataclass(frozen=True)
class Pointer:
    """One field that declares one relation into one set of namespaces."""

    prefix: str                  # the namespace the field is written on
    field: str                   # the field name, as the agent writes it
    type: str                    # the edge type the field declares
    targets: tuple[str, ...]     # the namespaces a value here points into
    reverse: bool = False        # the edge runs target -> declaring node
    note: str = ""               # why the direction or the type is what it is
    # The two keys inside each item of a list-of-objects field that bound a
    # closed range over the target's ordinal, rather than enumerating it.
    #
    # `applies` lists the events a crowd stands in; `progression` bounds the
    # stretch of the timeline one phase of a person covers, and the difference is
    # not cosmetic. A crowd is at forty particular events and the list is the
    # claim. A phase runs from one event to another and everything between them
    # is inside it — enumerating that would make the agent subdivide the `chr_`
    # index it is explicitly forbidden to subdivide, and would put a number on
    # the claim ("this phase is 31 events long") the reading never made.
    bounds: tuple[str, str] | None = None


# The vocabulary is the one the schema names — participates_in, cites,
# belongs_to, depicts, owns, delivers, appears_in — and nothing here adds to it.
# Where a field's meaning did not land exactly on one of them the nearest
# **staleness** reading wins, because that is what the type is read for
# downstream: `query.VERDICT_BY_EDGE` turns it into what a change to one end does
# to the other, and a type chosen for elegance over that would make
# `blast_radius` wrong.
_CAST = ("cast_", "xtr_", "crd_")
_PLACE = ("loc_", "subloc_")
_LINE = ("spk_", "dlgx_")

POINTERS: tuple[Pointer, ...] = (
    # ---- the spine -------------------------------------------------------
    Pointer("beat_", "scene_id", "belongs_to", ("scene_",)),
    Pointer("panel_", "page_id", "belongs_to", ("page_",)),
    Pointer(
        "beat_", "events", "owns", ("evt_",),
        note="the beat's own events, which it mints in the same call",
    ),
    Pointer(
        "frame_", "evt_id", "depicts", ("evt_", "panel_", "cut_"),
        note="three targets because a frame's unit is a property of the medium — an "
             "event under film, a panel under comic, a shot under trailer — and the "
             "field is the same field in all three",
    ),
    # Wave 8 assemble: picture → media hub → image / sound / video leaves.
    Pointer(
        "media_", "of", "packages", ("frame_", "panel_"),
        note="media hub points at the picture it was assembled from",
    ),
    Pointer("media_", "image", "owns", ("image_",)),
    Pointer("media_", "sound", "owns", ("sound_",)),
    Pointer("media_", "video", "owns", ("video_",)),
    Pointer(
        "image_", "of", "belongs_to", ("media_",),
        note="composition / staging / blocking / surface package",
    ),
    Pointer(
        "sound_", "of", "belongs_to", ("media_",),
        note="dialogue + non-visual audio package",
    ),
    Pointer(
        "video_", "of", "belongs_to", ("media_",),
        note="motion + happening chain package",
    ),
    # ---- ownership the canon already states, made findable both ways ------
    Pointer("dlgx_", "chr_id", "belongs_to", ("chr_",)),
    Pointer("vw_", "chr_id", "belongs_to", ("chr_",)),
    Pointer("mov_", "chr_events", "belongs_to", ("chr_",)),
    Pointer("state_", "cast_id", "belongs_to", _CAST),
    Pointer("state_", "age_id", "belongs_to", ("age_",)),
    Pointer("arc_", "cast_id", "belongs_to", _CAST),
    Pointer("cast_", "ages", "owns", ("age_",)),
    Pointer("loc_", "sub_locations", "owns", ("subloc_",)),
    Pointer("prop_", "modes", "owns", ("mode_",)),
    # ---- what a container claims of the source index ---------------------
    Pointer("scene_", "events", "cites", ("chr_",)),
    Pointer("page_", "events", "cites", ("chr_",)),
    Pointer("cut_", "events", "cites", ("chr_",)),
    Pointer("beat_", "source_events", "cites", ("chr_",)),
    Pointer("chr_", "dialogue", "delivers", ("spk_", "dlg_")),
    # ---- who says what ---------------------------------------------------
    Pointer(
        "dlg_", "speaker", "belongs_to", _CAST,
        note="the line belongs to whoever says it, so changing the person makes "
             "their lines possibly wrong — which `delivers` would have read as "
             "stale, and a person's age moving does not restate their words",
    ),
    Pointer("dlgx_", "speaker", "belongs_to", _CAST),
    Pointer(
        "dlg_", "addressee", "participates_in", _CAST, reverse=True,
        note="the addressee takes part in the line; presence does not depend on "
             "either one's fields, which is what participates_in reads as",
    ),
    Pointer("dlgx_", "addressee", "participates_in", _CAST, reverse=True),
    Pointer(
        "dlgx_", "rewords", "cites", ("spk_", "dlg_"),
        note="an authored line pointing at the speech tag (or leftover parent dlg_) "
             "it rewrites. The source survives beside it, unedited, so the two can "
             "be read against each other",
    ),
    # ---- what a unit delivers -------------------------------------------
    # Wave-4 hubs (scene/page/cut) do **not** re-claim speech. Mode A: chrono
    # lists spk_ on chr_.dialogue[]; beat/evt/panel/frame place those claims.
    # Legacy scene.dialogue fields on old sandboxes are ignored by derive.
    Pointer("beat_", "dialogue", "delivers", _LINE),
    Pointer("evt_", "dialogue", "delivers", _LINE),
    Pointer("panel_", "dialogue", "delivers", _LINE),
    Pointer("frame_", "dialogue", "delivers", _LINE),
    # ---- who and what is present ----------------------------------------
    Pointer(
        "scene_", "cast_present", "appears_in", _CAST, reverse=True,
        note="reversed: the scene declares it, and the sentence is Lyra appears in "
             "the scene. `xtr_` and `crd_` are targets beside `cast_` because an "
             "extra who speaks is a person in the scene, not furniture",
    ),
    Pointer("beat_", "cast_present", "appears_in", _CAST, reverse=True),
    Pointer("evt_", "cast_age_state", "appears_in", _CAST, reverse=True),
    Pointer("panel_", "cast_age_state", "appears_in", _CAST, reverse=True),
    Pointer(
        "frame_", "subjects", "appears_in", _CAST, reverse=True,
        note="the value reads `cast_kirya at age_kirya_adult`, so the ids are "
             "scanned out of running text and the age is left to its own pointer",
    ),
    Pointer("scene_", "props_present", "appears_in", ("prop_",), reverse=True),
    Pointer("frame_", "props", "appears_in", ("prop_",), reverse=True),
    Pointer("state_", "carried", "appears_in", ("prop_",), reverse=True),
    # Appearance covers progress points. `applies` is the sole routing field;
    # `cause` remains prose/trace and never manufactures a graph relationship.
    # Continuity is per lane (lane_seq), not global source order.
    Pointer(
        "state_", "applies", "applies_over", ("chr_",),
        note="routing key: chr_ coverage on one timeline lane",
    ),
    Pointer("state_trigger_", "on", "cites", ("chr_",)),
    Pointer("state_trigger_", "from", "cites", ("state_",)),
    Pointer("state_trigger_", "to", "cites", ("state_",)),
    # Presence after chrono: extras and crowds map onto story events the same
    # way wardrobe does — `applies[]` is the routing key onto `chr_`.
    Pointer(
        "crd_", "applies", "applies_over", ("chr_",),
        note="which story events this crowd fills; free-prose how_many is not an edge",
    ),
    Pointer(
        "xtr_", "applies", "applies_over", ("chr_",),
        note="which story events this extra is present in",
    ),
    Pointer(
        "xtr_", "from_crowd", "belongs_to", ("crd_",),
        note="face that stepped out of a mass; the crowd stays one object",
    ),
    Pointer(
        "xtr_", "genotype", "belongs_to", ("spc_",),
        note="species inheritance; value may carry a variation phrase after the id",
    ),
    Pointer(
        "crd_", "genotype", "belongs_to", ("spc_",),
        note="primary kind for the mass; mixed crowds still name one primary spc_",
    ),
    Pointer(
        "cast_", "genotype", "belongs_to", ("spc_",),
        note="person or animal principal; same pointer shape as extras",
    ),
    Pointer("chr_", "participants", "participates_in", (*_CAST, *_PLACE, "prop_"), reverse=True),
    Pointer("mov_", "actors", "participates_in", _CAST, reverse=True),
    Pointer("mov_", "objects", "participates_in", ("prop_", *_PLACE), reverse=True),
    Pointer("rel_", "from", "participates_in", _CAST, reverse=True),
    Pointer("rel_", "to", "participates_in", (*_CAST, "cul_"), reverse=True),
    Pointer("cfl_", "between", "participates_in", (*_CAST, *_PLACE, "fac_"), reverse=True),
    # ---- where -----------------------------------------------------------
    Pointer("scene_", "location", "cites", _PLACE),
    Pointer("evt_", "location", "cites", _PLACE),
    Pointer("panel_", "location", "cites", _PLACE),
    Pointer("frame_", "location", "cites", _PLACE),
    Pointer("mov_", "from", "cites", _PLACE),
    Pointer("mov_", "to", "cites", _PLACE),
    # ---- what a container reads to build itself --------------------------
    Pointer("scene_", "movements", "cites", ("mov_",)),
    Pointer("page_", "movements", "cites", ("mov_",)),
    Pointer("cut_", "movements", "cites", ("mov_",)),
    Pointer("beat_", "movements", "cites", ("mov_",)),
    Pointer("scene_", "disclosure", "cites", ("vw_",)),
    Pointer("page_", "disclosure", "cites", ("vw_",)),
    # ---- story-space, before the index ------------------------------------
    # `actors` and `co_present` are both presence and both reversed, on the same
    # reading `cast_present` gets: the entry declares it, and the sentence is
    # *Lyra appears in this position*, not the position appears in Lyra.
    Pointer(
        "cho_", "actors", "appears_in", _CAST, reverse=True,
        note="who this position is about; xtr_ and crd_ are in story-space too "
             "and are the first thing a continuity walk drops",
    ),
    Pointer("cho_", "co_present", "appears_in", _CAST, reverse=True),
    # `cites`, the same type `mov_.from` and `mov_.to` already carry for a
    # place. The vocabulary is closed and this adds nothing to it: a position
    # naming the room it is in has reproduced something from that room's wrap,
    # which is what `cites` reads as downstream — move the room and the position
    # is stale.
    Pointer("cho_", "place", "cites", _PLACE),
    Pointer(
        "cho_", "from", "cites", _PLACE,
        note="a traversal runs between two places and names both; the pair is "
             "what lets chrono index an exit with a destination",
    ),
    Pointer("cho_", "to", "cites", _PLACE),
    Pointer("scene_", "lanes", "cites", ("lane_",)),
    Pointer("chr_", "lane", "belongs_to", ("lane_",)),
    Pointer("scene_", "narratives", "cites", ("nar_",)),
    Pointer("arc_", "states_crossed", "cites", ("state_",)),
    Pointer("arc_", "relations_moved", "cites", ("rel_",)),
    # An arc is laid over the timeline rather than sitting at a point on it. Each
    # progression bullet bounds itself to the stretch of `chr_` it covers, and
    # the pair is inclusive — so the relation is a range, and `bounds` is what
    # says so. `turns[]` beside it stays a citation of the particular events
    # where something moved; the two answer different questions and both are
    # true at once. *Where did it turn* is a list of events. *Who was this person
    # through here* is an interval.
    Pointer(
        "arc_", "progression", "applies_over", ("chr_",),
        bounds=("from_chr", "to_chr"),
        note="the stretch of the timeline one phase of a person covers; the "
             "pair is first and last inclusive and everything between them is "
             "inside the phase, which is why it is a range and not a list",
    ),
)


def pointers_for(prefix: str) -> tuple[Pointer, ...]:
    """Every declared pointer written on one namespace."""
    return tuple(p for p in POINTERS if p.prefix == prefix)


#: The one relation in the vocabulary that routes a node onto events it is not
#: owned by. `belongs_to` and `owns` say where a node sits in the naming tree;
#: `cites` and `delivers` say what it points at. `applies_over` says something
#: neither of those can: *this object is present across these events*, written
#: on the object and pointing at the events. Wardrobe reaches an event that way
#: and so does presence — one crowd, many `applies` — which is why the table has
#: four rows of it and why they are the four a working set has to read backwards.
APPLIES_OVER = "applies_over"


def applies_pointers(prefix: str, *, into: str) -> tuple[Pointer, ...]:
    """The `applies_over` rows on `prefix` that route it onto `into`, in table order.

    Whole pointers rather than field names, because the two rows this returns for
    presence and the one it returns for arc are read differently and only the
    pointer says which: `applies` enumerates the events a body stands in, and
    `progression` bounds the stretch a phase covers. A caller handed two bare
    field names would have to know that difference from somewhere else.
    """
    return tuple(
        pointer
        for pointer in POINTERS
        if pointer.prefix == prefix
        and pointer.type == APPLIES_OVER
        and into in pointer.targets
    )


def applies_fields(prefix: str, *, into: str) -> tuple[str, ...]:
    """The fields on `prefix` that route it onto nodes in `into`, in table order.

    The table is the whole of the policy here, exactly as it is for `materialise`.
    A join that hard-coded `xtr_.applies` and `crd_.applies` would be a join that
    knows which agent mints presence, and presence is minted twice: a wave-2 body
    roster declares the extras and crowds the source establishes, and
    `presence_agent` maps them onto events after chrono while minting whatever
    the source left implied. Both write the same field on the same namespace, and
    a reader that asked *which fields declare this relation* never has to know
    which of them ran.

    Empty for a namespace that declares no such field, which is the answer for
    nearly all of them.
    """
    return tuple(pointer.field for pointer in applies_pointers(prefix, into=into))


@dataclass(frozen=True)
class Declared:
    """One pointer, read. `resolves` False means nothing declares the other end."""

    from_cid: str
    to_cid: str
    type: str
    source_cid: str      # the node the pointer was written on
    field: str
    resolves: bool

    @property
    def authored_by(self) -> str:
        return f"{DERIVED}:{self.field}"

    @property
    def evidence(self) -> str:
        return f"declared on {self.source_cid} in `{self.field}`"

    @property
    def key(self) -> tuple[str, str, str]:
        return (self.from_cid, self.to_cid, self.type)


@dataclass(frozen=True)
class DeriveResult:
    """What one run of the pass did, and what it refused to do."""

    written: tuple[Declared, ...] = ()
    #: Already in the table — an agent wrote it, or an earlier run of this pass
    #: did. Not rewritten either way.
    already_present: tuple[Declared, ...] = ()
    #: A pointer whose other end no node declares. Neither written nor closed;
    #: the same fact `query.dangling` reports, seen from the field it sits in.
    unresolved: tuple[Declared, ...] = ()

    def __bool__(self) -> bool:
        return bool(self.written)


def declared_edges(
    store: Store,
    *,
    scope: str | None = None,
    index: NodeIndex | None = None,
    only: Sequence[str] = (),
) -> list[Declared]:
    """Every pointer the tables name, read off the nodes. Reads only; writes nothing.

    `only` restricts to named fields, for a caller that wants one relation —
    `only=("speaker",)` is *who says what* and nothing else.

    The order is the order a reader would find them in: by the node the pointer
    sits on, then by the table's own order of fields on that namespace, then by
    the order the agent wrote the ids inside the field. Two runs produce the same
    list, so a derive can be diffed.
    """
    idx = index if index is not None else NodeIndex(store, scope=scope)
    wanted = set(only)
    by_prefix: dict[str, list[Pointer]] = {}
    for pointer in POINTERS:
        if wanted and pointer.field not in wanted:
            continue
        by_prefix.setdefault(pointer.prefix, []).append(pointer)

    found: list[Declared] = []
    for prefix, pointers in by_prefix.items():
        for node in idx.by_prefix(prefix):
            for pointer in pointers:
                found.extend(_read(node, pointer, idx))
    found.sort(key=lambda d: (d.source_cid, d.field, d.to_cid, d.from_cid))
    return found


def _read(node: Node, pointer: Pointer, index: NodeIndex) -> list[Declared]:
    """One field on one node, as pointers. A self-pointer is skipped, not reported.

    Nearly every node in the live store carries `cid: <its own id>`, and an edge
    from a node to itself is an artefact of that convention rather than a
    relation anybody declared.
    """
    out: list[Declared] = []
    reader = (
        _bounds_ids(node, pointer, index)
        if pointer.bounds is not None
        else field_ids(node, pointer.field, index=index, targets=pointer.targets)
    )
    for cid, resolves in reader:
        if cid == node.cid:
            continue
        from_cid, to_cid = (cid, node.cid) if pointer.reverse else (node.cid, cid)
        out.append(
            Declared(from_cid, to_cid, pointer.type, node.cid, pointer.field, resolves)
        )
    return out


def _bounds_ids(
    node: Node, pointer: Pointer, index: NodeIndex
) -> list[tuple[str, bool]]:
    """The two endpoints of every range in a bounded field, in the order written.

    Read out of the two declared keys and out of nothing else, which is the whole
    difference from the ordinary scan. A progression bullet is a paragraph of
    prose about a person beside a pair of bounds, and prose in this system names
    ids freely — canon §3 expects it. Scanning the bullet whole would turn every
    event the writing happens to mention into an `applies_over` edge, which reads
    as *this phase covers that event* and is a claim the bullet did not make.

    The endpoints, and not the events between them. An arc phase running
    `chr_0001`..`chr_0031` covers thirty-one events and materialising thirty-one
    edges would be this layer expanding a range into an enumeration — the store
    would carry hundreds of rows per arc saying what two already say, and the
    range would no longer be recoverable from them. Containment is a question
    asked at read time, by `canon.in_ordinal_span`; see `graph.spine.arcs_over`.

    A bullet missing either bound yields nothing for that bullet. It is a
    malformed range rather than an open-ended one, and inventing the other end
    from the neighbouring bullet is the id normalisation v1.5 deleted.
    """
    first_key, last_key = pointer.bounds or ()
    out: list[tuple[str, bool]] = []
    seen: set[str] = set()
    value = node.fields.get(pointer.field)
    for item in value if isinstance(value, list) else ():
        if not isinstance(item, dict):
            continue
        pair = (item.get(first_key), item.get(last_key))
        if not all(isinstance(end, str) and end for end in pair):
            continue
        for cid in pair:
            namespace = canon.namespace_for(cid)
            if namespace is None or namespace.prefix not in pointer.targets:
                continue
            if cid in seen:
                continue
            seen.add(cid)
            out.append((cid, index.known(cid)))
    return out


def materialise(
    store: Store,
    *,
    run: str,
    scope: str | None = None,
    index: NodeIndex | None = None,
    only: Sequence[str] = (),
    declared: Iterable[Declared] | None = None,
) -> DeriveResult:
    """Write the derived edges that are not already in the table. Idempotent.

    **Nothing is deleted and nothing is altered.** The existing table is read
    first and indexed on `(from, to, type)`; a derived edge matching a row that
    is already there — whoever wrote it — is counted as present and not written
    again. So an agent's own edge always wins, a second run of this pass writes
    nothing, and the count in `DeriveResult.written` on the second run is zero.

    An unresolved pointer is not written. Materialising an edge at an id nobody
    declares would put the derived rows and `query.dangling` in disagreement
    about the same fact, and the field the pointer sits in is where a person can
    actually act on it.

    One `Store.write_edge` per row, so one transaction per row: on the live run
    that is 11,918 of them. It is a batch pass run once at the end of a wave, not
    a hot path, and the alternative is reaching past the store's public surface
    into its cursor — which would put a second writer inside the module that owns
    the write lock, to save seconds on a job nothing is waiting for.
    """
    reading = (
        list(declared)
        if declared is not None
        else declared_edges(store, scope=scope, index=index, only=only)
    )

    present = {(edge.from_cid, edge.to_cid, edge.type) for edge in store.edges()}
    written: list[Declared] = []
    already: list[Declared] = []
    unresolved: list[Declared] = []

    for item in reading:
        if not item.resolves:
            unresolved.append(item)
            continue
        if item.key in present:
            already.append(item)
            continue
        store.write_edge(
            from_cid=item.from_cid,
            to_cid=item.to_cid,
            type=item.type,
            authored_by=item.authored_by,
            run=run,
            evidence=item.evidence,
        )
        # Added to the seen set immediately, so two fields declaring the same
        # relation on one node produce one row rather than two.
        present.add(item.key)
        written.append(item)

    return DeriveResult(tuple(written), tuple(already), tuple(unresolved))
