"""The wiki model — one medium's piece, arranged for a page. No LLM, no clock.

**This is a projection of `storyatom.graph`, not a second set of store queries.**
`spine` says what the piece is and in what order, `report.review` says what is
wrong with it, `navigate.grouped` says what a name touches, `derive.declared_edges`
says which pointers land and which do not, and `resolve.NodeIndex` is the one
scope-aware read underneath all four. Nothing here re-derives any of that from
`store.nodes(prefix=...)`, because the whole point of the remake is that one
module knows how the piece is shaped and everything else asks it.

THE ORGANISING PRINCIPLE IS THE PIECE. Part Two is the spine walked in delivery
order and it is the bulk of the document. Part One is the verdict in front of it;
Parts Three to Six are reference behind it. A registry is no longer a
destination — it is what you reach when a name in a scene needs explaining.

Six things this document does that the one before it could not.

**It says whether the run worked, on one page, before anything else.** The
findings `report.review()` returns are counted at the front and printed *again*
inside the card of the container each one names. Two placements, two questions:
*how bad is it* is answered by a tally and cannot be answered by reading three
hundred pages, and *what do I do about it* is answered by the sentence sitting
beside the scene. `Card.flags` is a field of the record, so a renderer would have
to actively drop a field to omit it rather than merely forget to add one.

**It knows one project holds up to four cuts.** The cover names the medium and
the other cuts beside it; every shared entity carries a band saying how many of
each medium's containers it appears in; and the pointers that land on nodes only
another medium declares are counted and named rather than quietly resolved.

**It never flattens a structure the renderer would have to parse back.** The old
split joined fields with `" | "` and re-split them behind four regexes and a
prefix sniff. Here the model emits typed blocks — `fields`, `prose`, `runs`,
`table`, `lines`, `band`, `note` — and the renderer dispatches on the type. A
value containing a pipe or a middle dot can no longer break a page.

**It chooses what a frame entry contains, by a rule about fields.** Every frame
is a row in its event's table; a frame is expanded into a card when it delivers a
line, opens its unit, or carries a finding. The rule is printed in the part's
lead. Light, sound and weather print the keys *this* frame authored and the word
`inherited` for the rest, because an inherited value is by definition printed on
the unit above.

**It accounts for the fields it does not print.** `_Ledger` records every
top-level field name in the store as printed, folded into a richer block, or
held; Part Six prints the ledger. The old promise was "every key reaches the page
exactly once"; this one is "every key is accounted for", which is the honest form
of the same commitment once one namespace carries 1.1 million characters.

**It renders a partial run.** A store with scenes and no frames, a wave that
never ran, an empty store, a store with one node, a pointer at nothing: each
prints what is there and says plainly what is not. A person runs this
mid-pipeline and that is the common case.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any

from storyatom import canon
from storyatom.graph import (
    CONTAINER_PREFIXES,
    BY_ID,
    Finding,
    Link,
    NodeIndex,
    Spine,
    Unit,
    declared_edges,
    grouped,
    review,
    scopes_with_containers,
    spine,
)
# `graph=` is a public keyword on `around`/`grouped`/`walk` and the only thing it
# accepts is this class. A document that asks fifty entities what they touch,
# three times each, has to build the union once — rebuilding it per call turns
# every band cell into a full scan of the edges table.
from storyatom.graph.navigate import _Graph as LinkGraph
from storyatom.intake.span import find_spans, format_row
from storyatom.package.rehydrate import (
    AUTHORED_MARK,
    AUTHORED_PREFIXES,
    DELIVERED_PREFIXES,
    DELIVERY,
    build_resolver,
    display_text,
)
from storyatom.package.scoped import scoped
from storyatom.store.db import Node, Store, iter_strings
from storyatom.store.query import unclaimed_rows

__all__ = [
    "MODEL_FORMAT",
    "PARTS",
    "Block",
    "Item",
    "Section",
    "WikiDocument",
    "build_wiki_document",
    "build_wiki_model",
]

MODEL_FORMAT = "storyatom.wiki_model/v2"

Resolver = Callable[[str], str | None]


# --------------------------------------------------------------------------- #
# The shape the renderer consumes
# --------------------------------------------------------------------------- #
#
# Typed on the way out. The renderer dispatches on `Block.type` and never parses
# a string it was handed — that is the whole boundary, and it is why a value
# holding a `|` or a `·` cannot break a page any more.

#: A labelled run of key/value rows. `rows` is `[{"label","value","cid","audit"}]`.
FIELDS = "fields"
#: One unabridged paragraph under a label. Composition, a summary, a sentence.
PROSE = "prose"
#: A labelled list of short strings — blocking runs, a wrap's six slices.
RUNS = "runs"
#: Columns and rows, already split. Nothing here is re-parsed into columns.
TABLE = "table"
#: Dialogue set as a script. `rows` is the row shape the authored treatment reads.
LINES = "lines"
#: A strip of small labelled cells — the cut band.
BAND = "band"
#: One sentence set quiet: a section that is empty on purpose and says why.
NOTE = "note"

BLOCK_TYPES: tuple[str, ...] = (FIELDS, PROSE, RUNS, TABLE, LINES, BAND, NOTE)

#: A column alignment code, beside `l` and `r`: the cell holds a cid and the
#: renderer prints the page that cid was laid out on. Declared here rather than
#: in the renderer because it is part of the protocol between the two, and two
#: copies of a protocol constant is how they end up disagreeing.
PAGE_REF = "p"


@dataclass(frozen=True)
class Block:
    """One typed part of an item. Only the keys a type uses are serialised."""

    type: str
    label: str = ""
    text: str = ""
    rows: tuple[Any, ...] = ()
    columns: tuple[str, ...] = ()
    align: tuple[str, ...] = ()
    widths: tuple[float, ...] = ()
    items: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"type": self.type}
        if self.label:
            out["label"] = self.label
        if self.text:
            out["text"] = self.text
        if self.columns:
            out["columns"] = list(self.columns)
        if self.align:
            out["align"] = list(self.align)
        if self.widths:
            out["widths"] = list(self.widths)
        if self.items:
            out["items"] = list(self.items)
        if self.rows:
            out["rows"] = [_plain(row) for row in self.rows]
        return out


def _plain(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    return value


@dataclass(frozen=True)
class Item:
    """One thing on the page: a card, a row, a heading, a deliberate emptiness.

    `kind` is a presentation hint and never a rank. `text` is a one-line summary
    kept for the project page, which reads `items[].text`; the PDF reads `blocks`
    and ignores it. `flags` are `report.review()` findings that name this cid, and
    they are a field of the record rather than something a renderer adds.
    """

    title: str
    text: str = ""
    kind: str = "card"
    cid: str = ""
    number: str = ""
    margin: tuple[str, ...] = ()
    blocks: tuple[Block, ...] = ()
    flags: tuple[dict[str, Any], ...] = ()
    rows: tuple[dict[str, Any], ...] = ()

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"title": self.title, "text": self.text, "kind": self.kind}
        if self.cid:
            out["cid"] = self.cid
        if self.number:
            out["number"] = self.number
        if self.margin:
            out["margin"] = list(self.margin)
        if self.blocks:
            out["blocks"] = [block.to_dict() for block in self.blocks]
        if self.flags:
            out["flags"] = [dict(flag) for flag in self.flags]
        if self.rows:
            # `dialogue_block` is the key the PDF renderer and the project page
            # have always read speaker-blocked rows under.
            out["dialogue_block"] = [dict(row) for row in self.rows]
        return out


@dataclass(frozen=True)
class Section:
    """A titled run of items, with an optional lead above them."""

    id: str
    title: str
    part: str = ""
    lead: tuple[str, ...] = ()
    kind: str = "list"
    entries: tuple[Item, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"id": self.id, "heading": self.title, "kind": self.kind}
        if self.part:
            out["part"] = self.part
        if self.lead:
            out["body"] = list(self.lead)
        if self.entries:
            out["items"] = [entry.to_dict() for entry in self.entries]
        return out


@dataclass(frozen=True)
class WikiDocument:
    """One medium's piece, page-shaped."""

    title: str
    project_id: str
    scope: str | None
    cover: dict[str, Any]
    parts: tuple[str, ...]
    sections: tuple[Section, ...]
    format: str = MODEL_FORMAT

    def to_dict(self) -> dict[str, Any]:
        return {
            "format": self.format,
            "title": self.title,
            "project_id": self.project_id,
            "scope": self.scope,
            "cover": _plain(self.cover),
            "parts": list(self.parts),
            "sections": [section.to_dict() for section in self.sections],
        }


# --------------------------------------------------------------------------- #
# The outline
# --------------------------------------------------------------------------- #

PARTS: tuple[tuple[str, str], ...] = (
    ("stand", "One · Where this run stands"),
    ("piece", "Two · The piece"),
    ("company", "Three · The company and the world"),
    ("dialogue", "Four · The dialogue"),
    ("index", "Five · The index behind it"),
    ("record", "Six · The record"),
    ("packages", "Seven · The package bundles"),
)

#: The words a reader knows a namespace by. A prefix with no entry falls back to
#: its own spelling rather than to a guess.
TITLES: dict[str, str] = {
    "aes_": "Aesthetic", "vis_": "Visuals", "cul_": "Cultures", "spc_": "Species",
    "cast_": "Cast", "age_": "Ages", "xtr_": "Extras", "crd_": "Crowds",
    "state_": "States", "state_trigger_": "State triggers",
    "loc_": "Locations", "subloc_": "Sub-locations",
    "prop_": "Props", "mode_": "Prop modes", "dlg_": "Dialogue",
    "dlgx_": "Authored dialogue", "chr_": "Story index", "lane_": "Lanes",
    "rel_": "Relations", "fac_": "Factions", "nar_": "Narratives",
    "ke_": "Key events", "cfl_": "Conflicts", "thm_": "Themes", "lore_": "Lore",
    "arc_": "Arcs", "vw_": "Historical audience records", "mov_": "Movement",
    "scene_": "Scenes", "cut_": "Cuts", "page_": "Pages", "beat_": "Beats",
    "evt_": "Events", "panel_": "Panels", "frame_": "Frames",
    "media_": "Media hubs", "image_": "Image packs", "sound_": "Sound packs",
    "video_": "Video packs",
}

#: The medium a container namespace belongs to, in words, for the cover line.
MEDIUM_NOUN: dict[str, str] = {"scene_": "scene", "page_": "page", "cut_": "cut"}

# A frame carries exactly one `view`: one of six 60-degree slices, read either
# orbital (from outside, walking around) or radial (from inside, turning on the
# spot). The head of the token says which wrap it is measured against.
WRAP_SENSE: dict[str, str] = {"orbital": "from outside", "radial": "from inside"}
VIEW_WRAP: dict[str, str] = {"orb": "orbital", "rad": "radial"}
SLICES: tuple[str, ...] = ("000", "060", "120", "180", "240", "300")

#: `quoted` is what `spoken` was called before the enum said what it tests for.
#: Both are read, and neither is worth a column of its own on every line.
PLAIN_MODES = frozenset({"quoted", "spoken"})
#: Modes whose `line` is the narrator's sentence about a saying rather than the
#: saying. Never set as speech, and the mode is named beside every one of them.
REPORTED_MODES = frozenset({"indirect", "implied", "narration"})
#: How the speaker was reached. `tagged` is the source naming them; the last two
#: are the agent's own reading and are marked as such rather than flattened.
PLAIN_ATTRIBUTION = frozenset({"tagged", ""})
UNCERTAIN_ATTRIBUTION = frozenset({"inferred", "unnamed"})

#: The tag namespace recording an addition the source did not supply. Written
#: either as `freedom` -> `balanced` or flattened to `freedom/balanced` -> true;
#: both spellings are in stores in the wild and a reader that saw only one would
#: report an empty page as proof of a STRICT run.
FREEDOM_TAG = "freedom"

#: Fields a card renders through a richer block, so the flat run does not repeat
#: them. Recorded in the ledger as folded, never as absent.
CONTAINER_FIELDS: tuple[str, ...] = (
    "summary", "location", "cast_present", "props_present", "act_position",
    "atmosphere_intent", "disclosure", "turn_hook", "turn_payoff", "recto_verso",
    "spread", "panel_budget", "balloon_budget",
)
UNIT_FIELDS: tuple[str, ...] = (
    "intent", "size", "shape", "gutter_jump", "cast_present", "movements",
    "turn", "description", "location", "sfx_lettering", "motion_phase",
)
EVENT_FIELDS: tuple[str, ...] = (
    "description", "cast_age_state", "prop_state", "location", "motion_phase",
    "disclosure",
)
#: The frame keys the card holds back, and the one nested key inside `sound`.
#: `weather` on a live frame is one sentence saying the weather is not visible,
#: plus the chunk's own restatement of the same thing, on every frame in the
#: piece; `sound.effects` is a paragraph per sound naming a movement the unit
#: above already names. Both are in the store and in `graph/project_graph.json`,
#: and Part Six names them.
FRAME_HELD: tuple[str, ...] = ("weather",)
SOUND_HELD: tuple[str, ...] = ("effects",)

#: The store's own provenance, identical on every node of a namespace: which
#: wave wrote it, which agent, under what scope and tier. Held on every card and
#: reported once, properly, in Part Six — the census counts it by namespace and
#: scope, and Provenance groups every freedom-tagged node by the tier that let it
#: in. Printing it a second time on 1,100 cards is a column of noise.
TAGS_FIELD = "tags"


# --------------------------------------------------------------------------- #
# The entry points
# --------------------------------------------------------------------------- #

def build_wiki_model(
    store: Store,
    *,
    scope: str | None = None,
    usage: dict[str, Any] | None = None,
    total_rows: int | None = None,
    policy: Any = None,
    meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """One medium's page-shaped view of the store. Same store, same bytes.

    `scope` names the medium. Left unset it is read off a `ScopedStore` if one
    was handed in, and otherwise the document is the whole project with every
    cut interleaved — right for a single-medium run and said out loud on the
    cover for a project that holds four.

    `usage`, `total_rows`, `policy` and `meta` are the four facts that are not in
    the store: what the run was billed, how long the source is, what budget was
    submitted, and what tier and run id it was made under. Every one of them is
    optional and every one of them is *said out loud* when it is missing rather
    than rendered as a zero — a coverage check that silently measured nothing
    reads exactly like complete coverage.
    """
    return build_wiki_document(
        store, scope=scope, usage=usage, total_rows=total_rows, policy=policy, meta=meta
    ).to_dict()


def build_wiki_document(
    store: Store,
    *,
    scope: str | None = None,
    usage: dict[str, Any] | None = None,
    total_rows: int | None = None,
    policy: Any = None,
    meta: dict[str, Any] | None = None,
) -> WikiDocument:
    """The same view, typed. This is the shape the renderer is written against."""
    doc = _Doc(store, scope=scope, policy=policy, total_rows=total_rows)
    sections: list[Section] = []

    def add(section: Section | None) -> None:
        if section is not None:
            sections.append(section)

    add(_where_this_run_stands(doc))
    add(_shape_of_the_cut(doc))
    add(_story_events_first(doc))
    add(_the_cut(doc))
    add(_not_in_this_cut(doc))
    for section in _the_company(doc):
        add(section)
    for section in _the_dialogue(doc):
        add(section)
    add(_the_index(doc))
    for section in _the_record(doc, usage, total_rows):
        add(section)
    for section in _the_packages(doc):
        add(section)

    present = [part for part, _ in PARTS if any(s.part == part for s in sections)]
    laid: list[Section] = []
    for part, title in PARTS:
        if part not in present:
            continue
        laid.append(Section(id=f"part_{part}", title=title, part=part, kind="part"))
        laid.extend(s for s in sections if s.part == part)

    return WikiDocument(
        title=_document_title(doc, meta),
        project_id=doc.project,
        scope=doc.scope,
        cover=_cover(doc, meta, usage=usage),
        parts=tuple(present),
        sections=tuple(laid),
    )


def _document_title(doc: "_Doc", meta: dict[str, Any] | None) -> str:
    piece = str((meta or {}).get("piece") or doc.project)
    return f"Story Atom — {piece}"


# --------------------------------------------------------------------------- #
# The one read everything else projects from
# --------------------------------------------------------------------------- #

@dataclass
class _Ledger:
    """Which top-level field names reached the page, and how.

    Three dispositions and no fourth. `printed` is a field a reader can read on
    the page under its own name. `folded` is one rendered through a richer block —
    a location's wrap, a frame's view, a container's summary — and it reached the
    page *there instead of* in the flat run, never in neither place. `held` is a
    field this document does not print, and Part Six names every one of them.

    The point is that the third column exists. A document that stopped printing
    everything without saying which everything is a document making a claim.
    """

    printed: dict[str, set[str]] = field(default_factory=dict)
    folded: dict[str, set[str]] = field(default_factory=dict)
    held: dict[str, set[str]] = field(default_factory=dict)
    seen: dict[str, set[str]] = field(default_factory=dict)

    def note(self, prefix: str, keys: Iterable[str], where: dict[str, set[str]]) -> None:
        for key in keys:
            if isinstance(key, str) and key:
                where.setdefault(prefix, set()).add(key)

    def show(self, prefix: str, keys: Iterable[str]) -> None:
        self.note(prefix, keys, self.printed)

    def fold(self, prefix: str, keys: Iterable[str]) -> None:
        self.note(prefix, keys, self.folded)

    def hold(self, prefix: str, keys: Iterable[str]) -> None:
        self.note(prefix, keys, self.held)

    def observe(self, node: Node) -> None:
        namespace = canon.namespace_for(node.cid)
        prefix = namespace.prefix if namespace is not None else _bare_prefix(node.cid)
        self.note(prefix, (node.fields or {}).keys(), self.seen)

    def rows(self) -> list[dict[str, Any]]:
        """One row per namespace, in canon §6 order, with the strays after it."""
        order = [p for p in canon.NAMESPACES if p in self.seen]
        order.extend(sorted(p for p in self.seen if p not in canon.NAMESPACES))
        out: list[dict[str, Any]] = []
        for prefix in order:
            seen = self.seen.get(prefix, set())
            # A key declared held wins over a builder that also printed it
            # somewhere: the honest column is the one that says less.
            declared = seen & self.held.get(prefix, set())
            printed = sorted((seen & self.printed.get(prefix, set())) - declared)
            folded = sorted((seen & self.folded.get(prefix, set())) - declared - set(printed))
            held = sorted(seen - set(printed) - set(folded))
            out.append(
                {
                    "prefix": prefix,
                    "printed": printed,
                    "folded": folded,
                    "held": held,
                }
            )
        return out


#: `medium` left unset means *this document's own medium*, which is a different
#: statement from `medium=None`, and `None` is a real scope: the shared spine.
_THIS_MEDIUM = object()


class _Doc:
    """The graph, read once, and everything the parts ask of it.

    Every expensive read happens here and exactly here: one `NodeIndex`, one
    `spine`, one `review`, one `declared_edges`, one link graph per medium in the
    project, and the two resolvers. A part that re-queried would resolve the top
    of the document against one state of the store and the bottom against
    another, and produce a page that never existed.
    """

    def __init__(
        self,
        store: Store,
        *,
        scope: str | None = None,
        policy: Any = None,
        total_rows: int | None = None,
    ) -> None:
        # The unscoped store, always. `spine` and `report` do their own scoping
        # through `NodeIndex`, and they need to see the *other* media to be able
        # to say "which this medium does not declare and short-film does" — the
        # sentence that names the real cause of six units falling out of the cut.
        self.store = getattr(store, "base", store)
        self.scope = scope if scope is not None else getattr(store, "scope", None)
        self.policy = policy
        self.total_rows = total_rows
        self.project = getattr(self.store, "project", "")

        self.view = scoped(self.store, self.scope)
        self.index = NodeIndex(self.store, scope=self.scope)
        self.spine: Spine = spine(self.store, scope=self.scope, index=self.index)
        self.findings: list[Finding] = review(
            self.store, scope=self.scope, built=self.spine, index=self.index
        )
        self.flags_by_cid: dict[str, list[Finding]] = {}
        for finding in self.findings:
            self.flags_by_cid.setdefault(finding.cid, []).append(finding)

        self.declared = declared_edges(self.store, scope=self.scope, index=self.index)
        self.graph = LinkGraph(
            self.store, scope=self.scope, index=self.index, declared=self.declared
        )
        self.media: list[str | None] = scopes_with_containers(self.store)
        self._graphs: dict[str | None, LinkGraph] = {self.scope: self.graph}
        self._indexes: dict[str | None, NodeIndex] = {self.scope: self.index}

        self.reference: Resolver = build_resolver(self.view)
        self.deliver: Resolver = build_resolver(self.view, mode=DELIVERY)
        self.ledger = _Ledger()
        for node in self.view.nodes():
            self.ledger.observe(node)

        self.placed: dict[str, list[Unit]] = {}
        for unit in self.spine.walk():
            self.placed.setdefault(unit.prefix, []).append(unit)

        #: Every node some part of the document has rendered. The fallback in
        #: Part Six is what is left over, and it is load-bearing: a namespace
        #: canon §6 gains tomorrow, and a node whose prefix §6 does not own at
        #: all, must not silently vanish from the page.
        self.claimed: set[str] = set()

    # ---- reads ----------------------------------------------------------

    def nodes(self, prefix: str) -> list[Node]:
        """One namespace as this medium sees it, in registry order.

        Straight off `NodeIndex`, which is the scope-aware read every other
        module in the graph package shares. Cid order for a zero-padded ordinal
        and for an owned sequence *is* delivery order.
        """
        return self.index.by_prefix(prefix)

    def node(self, cid: str) -> Node | None:
        return self.index.node(cid)

    def text(self, cid: str) -> str:
        """A cid as the words a reader knows it by, or the cid itself.

        Never invented: a node with no display field keeps its handle, because
        title-casing a slug would be this layer authoring the entity's name.
        """
        return self.reference(cid) or cid

    def flags(self, cid: str) -> tuple[dict[str, Any], ...]:
        return tuple(f.as_dict() for f in self.flags_by_cid.get(cid, ()))

    def claim(self, *cids: str) -> None:
        """Note that some part of the document has rendered these nodes."""
        self.claimed.update(cid for cid in cids if cid)

    def unclaimed(self) -> list[Node]:
        """Every node in this medium no part of the document rendered.

        Bookkeeping about the page, never about the node. Two kinds land here: a
        canon namespace this outline has not been taught, and a node whose prefix
        §6 does not own at all — which belongs to no registry, so a document
        assembled out of registries would leave it off the page entirely.
        """
        return [node for node in self.view.nodes() if node.cid not in self.claimed]

    def touches(self, cid: str, *, medium: Any = _THIS_MEDIUM) -> dict[str, tuple[str, ...]]:
        """What this node touches in one medium, one entry per namespace.

        One `navigate.grouped` call and no search: asked of a cast member it
        comes back holding her states, her lines, the frames she appears in and
        the containers those sit in, because every one of those is a pointer
        somebody declared and ownership is resolved structurally off the ids.
        """
        wanted = self.scope if medium is _THIS_MEDIUM else medium
        return grouped(self.store, cid, scope=wanted, graph=self._graph_for(wanted))

    def _graph_for(self, medium: str | None) -> LinkGraph:
        if medium not in self._graphs:
            index = NodeIndex(self.store, scope=medium)
            self._indexes[medium] = index
            self._graphs[medium] = LinkGraph(self.store, scope=medium, index=index)
        return self._graphs[medium]

    def containers_of(self, medium: str | None) -> tuple[str, ...]:
        """Every container cid one medium declares — the band's denominator."""
        if medium == self.scope:
            return tuple(unit.cid for unit in self.spine.containers)
        index = self._indexes.get(medium)
        if index is None:
            self._graph_for(medium)
            index = self._indexes[medium]
        return tuple(
            node.cid
            for prefix in CONTAINER_PREFIXES
            for node in index.by_prefix(prefix)
            if node.scope == medium
        )

    def unresolved_on(self, cid: str) -> tuple[str, ...]:
        """Every id this node names in a declared pointer that nothing declares."""
        return tuple(
            sorted({d.to_cid for d in self.declared if d.source_cid == cid and not d.resolves})
        )

    def cross_scope(self) -> list[Link]:
        """Links **from a node this medium declares** landing outside it.

        Read off this medium's own nodes rather than off the whole link table.
        The edges table carries no scope column and `_Graph` indexes every row in
        it, so walking the table would count another cut's pointers as this one's
        — and a comic that reads nothing across a boundary would report five
        hundred crossings it never made.
        """
        out: list[Link] = []
        for node in self.index:
            out.extend(
                link
                for link in self.graph.out.get(node.cid, ())
                if link.resolves and not link.in_scope
            )
        return out


def _bare_prefix(cid: str) -> str:
    head, sep, _ = str(cid).partition("_")
    return f"{head}_" if sep else str(cid)


# --------------------------------------------------------------------------- #
# Blocks
# --------------------------------------------------------------------------- #

def _fields_block(
    node: Node,
    doc: _Doc,
    *,
    label: str = "",
    skip: Iterable[str] = (),
) -> Block | None:
    """Every field the card did not render richer, in the order the agent wrote it.

    The fallback is load-bearing. A field this module has never been taught still
    reaches the page under the name it arrived with, which is what stops a
    namespace gaining a key tomorrow from silently vanishing.
    """
    omit = set(skip)
    prefix = _prefix_of(node)
    rows: list[dict[str, Any]] = []
    for key, value in (node.fields or {}).items():
        if key in omit or key == "cid" or key == TAGS_FIELD:
            continue
        rows.append(
            {
                "label": key,
                "value": _flatten(value, doc.deliver),
                "audit": canon.is_audit_field(key),
            }
        )
    doc.ledger.show(prefix, (row["label"] for row in rows))
    doc.ledger.fold(prefix, ["cid"])
    doc.ledger.hold(prefix, [TAGS_FIELD])
    doc.ledger.fold(prefix, (key for key in omit if key in (node.fields or {})))
    if not rows:
        return None
    return Block(FIELDS, label=label, rows=tuple(rows))


def _prose(label: str, text: str) -> Block | None:
    body = str(text or "").strip()
    return Block(PROSE, label=label, text=body) if body else None


def _runs(label: str, items: Sequence[str]) -> Block | None:
    kept = [str(item) for item in items if str(item).strip()]
    return Block(RUNS, label=label, items=tuple(kept)) if kept else None


def _table(
    columns: Sequence[str],
    rows: Sequence[Sequence[Any]],
    *,
    label: str = "",
    align: Sequence[str] = (),
    widths: Sequence[float] = (),
) -> Block:
    return Block(
        TABLE,
        label=label,
        columns=tuple(str(c) for c in columns),
        align=tuple(align) or tuple("l" for _ in columns),
        widths=tuple(float(w) for w in widths),
        rows=tuple(tuple(_cell(c) for c in row) for row in rows),
    )


def _cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "yes" if value else "no"
    return str(value)


def _note(text: str) -> Block:
    return Block(NOTE, text=str(text))


def _band(cells: Sequence[dict[str, Any]]) -> Block | None:
    return Block(BAND, rows=tuple(cells)) if cells else None


# --------------------------------------------------------------------------- #
# PART ONE · Where this run stands
# --------------------------------------------------------------------------- #

def _where_this_run_stands(doc: _Doc) -> Section:
    """The verdict page. Everything on it is arithmetic and nothing is scored.

    It is the page that answers *did it work*, and a reader who does not get that
    answer in the first ninety seconds does not read the rest.
    """
    entries: list[Item] = [
        _cut_in_numbers(doc),
        _landing_item(doc),
        _findings_item(doc),
        _coverage_item(doc),
    ]
    return Section(
        id="stand",
        title="Where this run stands",
        part="stand",
        lead=(
            "Counts, the budget's landing, every finding by kind, and four coverage "
            "reads. Nothing here is scored, ranked by severity or called an error — "
            "the tally is sorted by count, which is arithmetic. Each finding is "
            "printed again in Part Two beside the container it names.",
        ),
        entries=tuple(e for e in entries if e is not None),
    )


def _cut_in_numbers(doc: _Doc) -> Item:
    """Placed against in-store, per level. The gap is the story of the page."""
    rows: list[list[Any]] = []
    for prefix in doc.spine.levels:
        placed = len(doc.placed.get(prefix, ()))
        held = len(doc.nodes(prefix))
        rows.append(
            [
                _label_for(prefix),
                placed,
                held,
                "" if placed == held else f"{held - placed} not in the tree",
            ]
        )
    if not rows:
        return Item(
            title="The cut, in numbers",
            kind="empty",
            text="No container in this medium, so there is no tree to count.",
            blocks=(
                _note(
                    "This medium declares no wave-4 container. Either wave 4 has not "
                    "run, or it ran under another scope. Nothing was placed and "
                    "nothing was dropped: there is no piece here yet."
                ),
            ),
        )
    return Item(
        title="The cut, in numbers",
        kind="table",
        text=" · ".join(f"{r[1]} of {r[2]} {r[0].lower()}" for r in rows),
        blocks=(
            _table(
                ("level", "placed", "in store", ""),
                rows,
                align=("l", "r", "r", "l"),
                widths=(150, 60, 60, 200),
            ),
        ),
    )


def _landing_item(doc: _Doc) -> Item:
    """Where the run came down against the budget it was submitted with.

    Printed budget or no budget, for the same reason the gated-namespace count
    is: a section that only appears when there is something to say is a section a
    reader cannot tell apart from a check that never ran. With no budget it
    prints the counts and the two realised rates and says plainly that nothing
    was asked — and a page that printed a zero here would read as a run that came
    in at nothing.
    """
    landing = _read_landing(doc)
    if landing is None:
        return Item(
            title="The frame budget",
            kind="empty",
            text="not measured",
            blocks=(
                _note(
                    "The landing report could not be read for this render, so nothing "
                    "is said about the budget. That is a gap in this document, not a "
                    "run that came in at nothing."
                ),
            ),
        )
    unit = landing.unit_prefix.rstrip("_")
    blocks: list[Block] = []
    if not landing.budgeted:
        blocks.append(
            _note(
                "No frame budget was submitted with this run; the index was uncapped. "
                "Nothing was asked, so nothing below is measured against a band — the "
                "counts and the two realised rates are still what this run produced."
            )
        )
    else:
        blocks.append(
            _note(
                f"Budget: {landing.frame_budget} frames, which derived a band of "
                f"{landing.chr_floor}–{landing.chr_ceiling} chr_ and about "
                f"{landing.evt_floor}–{landing.evt_ceiling} {unit}_."
            )
        )
    blocks.append(
        _table(
            ("", "asked", "made", "where it fell"),
            [
                ["chr_", _asked(landing.chr_floor, landing.chr_ceiling),
                 landing.chr_actual, landing.chr_placement],
                [f"{unit}_", _asked(landing.evt_floor, landing.evt_ceiling),
                 landing.unit_actual, landing.unit_placement],
                ["frame_", landing.frame_budget or "—", landing.frame_actual,
                 landing.frame_placement
                 + (f" by {abs(landing.frame_delta)}" if landing.frame_delta else "")],
            ],
            align=("l", "r", "r", "l"),
            widths=(90, 90, 70, 220),
        )
    )
    blocks.append(
        _table(
            ("what the run actually did", "figure", ""),
            [
                ["units per story event", _figure(landing.units_per_story_event),
                 f"one chr_ became this many {unit}_"],
                ["emphasis rate", _figure(landing.emphasis_rate),
                 f"frames per {unit}_ beyond the first; zero is a finding, not a blank"],
                ["grain", _figure(landing.rows_per_story_event),
                 f"source rows per chr_, over {landing.source_rows:,} rows"],
            ],
            align=("l", "r", "l"),
            widths=(150, 60, 260),
        )
    )
    return Item(
        title="The frame budget — what was asked, and what was made",
        kind="table",
        text=(
            "no frame budget was submitted with this run; the index was uncapped"
            if not landing.budgeted
            else f"{landing.frame_actual} frames against a budget of {landing.frame_budget}"
        ),
        blocks=tuple(blocks),
    )


def _read_landing(doc: _Doc) -> Any:
    """`diagnose.landing.read`, with the medium's own unit prefix.

    `landing` reads `policy.scope.frame_unit` to know whether a unit is an `evt_`
    or a `panel_`. A render with no policy in hand would otherwise report a comic
    as having zero events, so the scope's own row in `policy.SCOPES` stands in —
    the unit is a property of the medium, not of the run's configuration.
    """
    try:
        from storyatom.diagnose import landing as landing_module
    except Exception:  # noqa: BLE001 - the document renders without the diagnostic
        return None
    policy = doc.policy if doc.policy is not None else _scope_shim(doc.scope)
    try:
        return landing_module.read(
            doc.view, policy=policy, source_rows=doc.total_rows or 0, scope=doc.scope
        )
    except Exception:  # noqa: BLE001 - a report that can itself fail is the defect
        return None


def _scope_shim(scope: str | None) -> Any:
    """A policy-shaped object carrying this medium's frame unit and no budget."""

    class _Scope:
        name = scope or ""
        frame_unit = "evt"

    class _Policy:
        budget = None

    try:
        from storyatom.policy import SCOPES

        found = SCOPES.get(scope or "")
        if found is not None:
            _Scope.frame_unit = getattr(found, "frame_unit", "evt") or "evt"
    except Exception:  # noqa: BLE001 - the default is the film unit
        pass
    _Policy.scope = _Scope()  # type: ignore[attr-defined]
    return _Policy()


def _findings_item(doc: _Doc) -> Item:
    """Every finding by kind, with a count, one example and the container's page.

    Sorted by count, which is arithmetic. Nothing is scored, nothing is ranked by
    severity, and no finding is called an error anywhere in this document.
    """
    by_kind: dict[str, list[Finding]] = {}
    for finding in doc.findings:
        by_kind.setdefault(finding.kind, []).append(finding)
    if not by_kind:
        return Item(
            title="Findings",
            kind="empty",
            text="nothing to report",
            blocks=(
                _note(
                    "graph.report found no unnamed container, no title lifted from a "
                    "line, no repeated title, no gap or duplicate in the sequence and "
                    "no unit under nothing. The check ran and had nothing to hold."
                ),
            ),
        )
    rows = []
    for kind, found in sorted(by_kind.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        first = found[0]
        rows.append([kind, len(found), first.cid, _one_line(first.detail), first.cid])
    return Item(
        title=f"Findings ({len(doc.findings)})",
        kind="findings",
        text=" · ".join(f"{row[0]} {row[1]}" for row in rows),
        blocks=(
            _table(
                ("kind", "count", "for example", "", "page"),
                rows,
                # The last column holds a cid and the renderer prints the page
                # that cid was laid out on, so the tally is a table of contents
                # for what is wrong.
                align=("l", "r", "l", "l", PAGE_REF),
                widths=(96, 40, 120, 220, 34),
            ),
        ),
    )


def _coverage_item(doc: _Doc) -> Item:
    """Four reads that exist nowhere in the document this replaces."""
    rows: list[list[Any]] = []

    placed, total = _dialogue_placed(doc)
    rows.append(
        [
            "Dialogue placed",
            f"{placed} of {total}",
            f"{total - placed} of the project's source lines never reach a frame in this cut"
            if total
            else "no source dialogue in this project",
        ]
    )

    frames = doc.nodes("frame_")
    blank = [n for n in frames if not _has_blocking(n)]
    rows.append(
        [
            "Blocking",
            f"{len(frames) - len(blank)} of {len(frames)}",
            "frames carrying a position — where every body and prop stands"
            if frames
            else "no frame in this cut, so nothing could carry blocking",
        ]
    )

    crossed = doc.cross_scope()
    by_field: dict[tuple[str, str], int] = {}
    for link in crossed:
        by_field[(link.field or link.type, link.prefix)] = (
            by_field.get((link.field or link.type, link.prefix), 0) + 1
        )
    rows.append(
        [
            "Reads into another cut",
            f"{len(crossed)}",
            "pointers landing on nodes only another medium declares — named in Part Three"
            if crossed
            else "every pointer in this cut lands inside it",
        ]
    )

    audit = _audit_fields(doc)
    rows.append(
        [
            "Grain audit",
            f"{sum(len(v) for v in audit.values())}",
            "audit fields (grain_check, sweep_close) carried by nodes in this medium; "
            "the wiki is the one surface allowed to see them"
            if audit
            else "not one node in this store carries an audit field. An audit the "
                 "index never wrote is a fact about the run; silence here would read "
                 "as a clean audit",
        ]
    )

    return Item(
        title="Coverage",
        kind="table",
        text=" · ".join(f"{r[0]}: {r[1]}" for r in rows),
        blocks=(
            _table(
                ("", "", ""),
                rows,
                align=("l", "r", "l"),
                widths=(120, 70, 280),
            ),
        ),
    )


def _dialogue_placed(doc: _Doc) -> tuple[int, int]:
    """Source lines this cut draws in a frame, against the project's whole extract."""
    source = {node.cid for node in doc.nodes("dlg_")}
    if not source:
        return (0, 0)
    drawn: set[str] = set()
    for node in doc.nodes("frame_"):
        for cid in _ids_in(node.fields.get("dialogue")):
            if cid in source:
                drawn.add(cid)
    return (len(drawn), len(source))


def _has_blocking(node: Node) -> bool:
    value = (node.fields or {}).get("position")
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, dict):
        return any(bool(item) for item in value.values())
    return bool(value)


def _audit_fields(doc: _Doc) -> dict[str, list[str]]:
    """`cid -> [field]` for every audit field this medium's nodes carry."""
    found: dict[str, list[str]] = {}
    for node in doc.view.nodes():
        names = [key for key in (node.fields or {}) if canon.is_audit_field(key)]
        if names:
            found[node.cid] = names
    return found


# --------------------------------------------------------------------------- #
# PART TWO · The piece
# --------------------------------------------------------------------------- #

def _shape_of_the_cut(doc: _Doc) -> Section | None:
    """The whole piece on one spread. Nothing like it existed before.

    It puts two containers sharing a title in one eyeline, shows a sixty-frame
    scene against an eight-frame one, and shows a sequence that opens at five.
    """
    containers = doc.spine.containers
    if not containers:
        return None
    rows: list[list[Any]] = []
    for unit in containers:
        counts = _level_counts(unit)
        title, _ = _title_of(unit)
        rows.append(
            [
                unit.position if unit.position is not None else "—",
                unit.cid,
                title or "no title",
                doc.text(_first_id(unit.node, ("loc_", "subloc_"))) if _first_id(unit.node, ("loc_", "subloc_")) else "",
                len(_ids_in(unit.node.fields.get("cast_present"))),
                counts.get("unit", 0),
                counts.get("evt_", 0),
                counts.get("frame_", 0),
                len(doc.flags_by_cid.get(unit.cid, ())),
                unit.cid,
            ]
        )
    return Section(
        id="shape",
        title=f"The shape of the cut ({len(containers)})",
        part="piece",
        lead=(
            "Every container in delivery order, with what hangs off it. The number "
            "is read off the id; a container with no title says so in the empty "
            "style rather than being given one here.",
        ),
        entries=(
            Item(
                title="Containers in delivery order",
                kind="table",
                text=f"{len(containers)} containers",
                blocks=(
                    _table(
                        ("#", "cid", "title", "place", "cast", "units", "events",
                         "frames", "findings", "page"),
                        rows,
                        align=("r", "l", "l", "l", "r", "r", "r", "r", "r", PAGE_REF),
                        widths=(22, 92, 130, 90, 30, 34, 40, 38, 44, 28),
                    ),
                ),
            ),
        ),
    )


def _level_counts(unit: Unit) -> dict[str, int]:
    counts: dict[str, int] = {}
    for child in unit.walk():
        if child is unit:
            continue
        key = child.prefix if child.prefix in ("evt_", "frame_") else "unit"
        counts[key] = counts.get(key, 0) + 1
    return counts


def _story_events_first(doc: _Doc) -> Section | None:
    """`chr_` as their own containers, before any scene opens.

    Story events are the spine the cut cites. They land here first as full cards
    so a reader meets what happened before meeting how a scene stages it. Part
    Five still holds the source-order / lane reading of the same ids.
    """
    events = doc.nodes("chr_")
    if not events:
        return None
    lanes = doc.nodes("lane_")
    lane_of = {node.cid: _lane_of(node, doc) for node in events}
    doc.claim(*(node.cid for node in events), *(node.cid for node in lanes))

    entries: list[Item] = []
    number = 0
    for node in events:
        number += 1
        lane = lane_of.get(node.cid)
        blocks: list[Block] = []
        line = _prose(
            "line",
            canon.rehydrate(str((node.fields or {}).get("line") or ""), doc.deliver),
        )
        if line is not None:
            blocks.append(line)
        head: list[dict[str, Any]] = [
            {"label": "order", "value": str(number)},
        ]
        if lane:
            head.append({"label": "lane", "value": doc.text(lane)})
        reach = _reach(node)
        if reach is not None:
            head.append({"label": "source", "value": f"r{reach[0]:04d}–r{reach[1]:04d}"})
        blocks.append(Block(FIELDS, rows=tuple(head)))
        rest = _fields_block(node, doc, skip={"line"})
        if rest is not None:
            blocks.append(rest)
        body = _prose("body", canon.rehydrate(node.body, doc.deliver))
        if body is not None:
            blocks.append(body)
        title_line = _one_line(str((node.fields or {}).get("line") or "")) or node.cid
        entries.append(
            Item(
                title=f"Story event {number} · {title_line}",
                text=title_line,
                kind="story_event",
                cid=node.cid,
                number=str(number),
                margin=((doc.text(lane),) if lane else ()),
                blocks=tuple(blocks),
                flags=doc.flags(node.cid),
            )
        )

    return Section(
        id="events",
        title=f"Story events ({len(events)})",
        part="piece",
        lead=(
            "Every `chr_` as its own card, in the order the index lists them, "
            "before any scene container. These are what the cut cites; scenes "
            "below stage them. The dual source-order / lane reading stays in "
            "Part Five.",
        ),
        entries=tuple(entries),
    )


@dataclass(frozen=True)
class _CutForm:
    """How Part Two's cut is named for this medium branch.

    Film: scene → beat → evt → frame.
    Comic: page → panel → frame.
    Trailer: cut → frame (shots; no wave-5 unit).

    Each container is **legend + graphic** only. A separate "shot list" table
    was dropped: its columns (shot, angle, view, place, subjects) live on each
    frame card in the graphic walk, where a non-technical reader can read them
    next to composition and wave-7 detail.
    """

    form: str
    container_noun: str
    container_plural: str
    walk_label: str
    graphic_title: str
    graphic_note: str
    lead: str
    # Owned mid-levels that may cite source_events / events for the legend.
    mid_prefixes: tuple[str, ...]


def _cut_form(doc: _Doc) -> _CutForm:
    """Pick the cut form from containers present (and scope as a tie-break)."""
    prefixes = {unit.prefix for unit in doc.spine.containers}
    scope = (doc.scope or "").strip().lower()

    if "page_" in prefixes or scope == "comic":
        return _CutForm(
            form="comic",
            container_noun="page",
            container_plural="pages",
            walk_label="panels → frames",
            graphic_title="In order · panels through wave 7",
            graphic_note=(
                "Walk in delivery order: each panel, then every frame under it. "
                "Each frame card holds camera (shot / angle / view), place, "
                "subjects, composition, and wave-7 detail (blocking, state, "
                "light, sound)."
            ),
            lead=(
                "Comic **pages** in delivery order. Each page has a **legend** of "
                "the story events (`chr_`) it stages, then an **in-order walk** — "
                "panel to frame — with camera, subjects, and wave-7 detail on "
                "every frame card."
            ),
            mid_prefixes=("panel_",),
        )
    if "cut_" in prefixes or scope == "trailer":
        return _CutForm(
            form="trailer",
            container_noun="trailer cut",
            container_plural="trailer cuts",
            walk_label="frames in order",
            graphic_title="In order · frames through wave 7",
            graphic_note=(
                "Walk in delivery order: every frame under this trailer cut. "
                "Each frame card holds camera (shot / angle / view), place, "
                "subjects, composition, and wave-7 detail. Trailer has no "
                "wave-5 beat layer — frames hang on the cut."
            ),
            lead=(
                "Trailer **cuts** in delivery order. Each cut has a **legend** of "
                "the story events (`chr_`) it selects, then every **frame** in "
                "order with camera and wave-7 detail. No beat/evt layer."
            ),
            mid_prefixes=(),
        )
    # film: short-film, feature-length, full-feature, and bare "film" test scope
    return _CutForm(
        form="film",
        container_noun="scene",
        container_plural="scenes",
        walk_label="beats → happenings → frames",
        graphic_title="In order · beats through wave 7",
        graphic_note=(
            "Walk in delivery order: each beat, its happenings, then every "
            "frame. Each frame card holds camera (shot / angle / view), place, "
            "subjects, composition, and wave-7 detail (blocking, state, light, "
            "sound)."
        ),
        lead=(
            "Film **scenes** in delivery order. Each scene has a **legend** of "
            "the story events (`chr_`) it stages, then an **in-order walk** — "
            "beat, happening, frame — with camera and wave-7 detail on every "
            "frame card."
        ),
        mid_prefixes=("beat_",),
    )


def _the_cut(doc: _Doc) -> Section | None:
    """Containers for this medium: legend, then in-order graphic through wave 7.

    Film / comic / trailer share the two-block shape; only the nouns and the
    mid-levels differ. Each container opens a page. Frame camera fields live on
    the frame cards — there is no separate shot-list table.
    """
    containers = doc.spine.containers
    if not containers:
        return None
    form = _cut_form(doc)
    entries: list[Item] = []
    for unit in containers:
        entries.append(_container_card(unit, doc))
        legend = _container_chr_legend(unit, doc, form)
        if legend is not None:
            entries.append(legend)
        graphic = _container_graphic(unit, doc, form)
        entries.extend(graphic)
    return Section(
        id="cut",
        title="The cut",
        part="piece",
        lead=(form.lead,),
        entries=tuple(entries),
    )


def _container_chr_legend(
    container: Unit, doc: _Doc, form: _CutForm
) -> Item | None:
    """Legend of `chr_` this container (and its mid-level units) cite."""
    seen: list[str] = []

    def take(value: Any) -> None:
        for cid in _ids_in(value):
            if cid.startswith("chr_") and cid not in seen:
                seen.append(cid)

    fields = container.node.fields or {}
    take(fields.get("events"))
    take(fields.get("source_events"))
    # Film: beat_ source_events; comic: panel_ events/source_events; trailer: none.
    if form.mid_prefixes:
        for child in container.walk():
            if child.prefix not in form.mid_prefixes:
                continue
            child_fields = child.node.fields or {}
            take(child_fields.get("events"))
            take(child_fields.get("source_events"))
    if not seen:
        return None

    rows: list[list[Any]] = []
    for cid in seen:
        node = doc.node(cid)
        if node is None:
            rows.append([cid, "not declared in this cut", "", "", ""])
            continue
        lane = _lane_of(node, doc)
        reach = _reach(node)
        extent = f"r{reach[0]:04d}–r{reach[1]:04d}" if reach else ""
        line = _one_line(str((node.fields or {}).get("line") or ""))
        rows.append(
            [
                cid,
                line or "—",
                doc.text(lane) if lane else "",
                extent,
                _one_line(_flatten((node.fields or {}).get("participants"), doc.deliver)),
            ]
        )
    return Item(
        title=(
            f"Legend · story events in this {form.container_noun} ({len(seen)})"
        ),
        kind="legend",
        text=f"{len(seen)} chr_ cited",
        blocks=(
            _table(
                ("chr_", "line", "lane", "source", "participants"),
                rows,
                align=("l", "l", "l", "l", "l"),
                widths=(88, 160, 70, 70, 112),
            ),
        ),
    )


def _container_graphic(
    container: Unit, doc: _Doc, form: _CutForm
) -> list[Item]:
    """Graphic block: form-specific walk with every frame expanded for wave 7."""
    out: list[Item] = [
        Item(
            title=form.graphic_title,
            kind="group",
            text=form.walk_label,
            blocks=(_note(form.graphic_note),),
        )
    ]
    out.extend(
        _children(
            container,
            doc,
            opener=_first_frame(container),
            expand_all_frames=True,
        )
    )
    return out


def _owner_label(unit: Unit) -> str:
    """The unit a frame was minted inside, read off its own id."""
    parsed = canon.parse(unit.cid)
    return "" if parsed is None or parsed.owner_cid is None else parsed.owner_cid


def _container_card(unit: Unit, doc: _Doc) -> Item:
    doc.claim(unit.cid)
    node = unit.node
    prefix = unit.prefix
    title, source_field = _title_of(unit)
    blocks: list[Block] = []
    folded: set[str] = set()

    place = _first_id(node, ("loc_", "subloc_"))
    ordered = "" if unit.ordered_by == BY_ID else f" (ordered by {unit.ordered_by})"
    head: list[dict[str, Any]] = [
        {"label": "position", "value": f"{unit.position if unit.position is not None else 'not numbered'}{ordered}"},
    ]
    if title:
        head.append({"label": f"title (from `{source_field}`)", "value": title})
    else:
        head.append({"label": "title", "value": "no title is written on this container"})
    if source_field == "turn_hook":
        head.append(
            {
                "label": "note",
                "value": (
                    "this namespace carries no title field, so the hook stands in — "
                    "it is a hook and not a title, and report.naming says so"
                ),
            }
        )
    for key in CONTAINER_FIELDS:
        value = (node.fields or {}).get(key)
        if value is None or (isinstance(value, (str, list, dict)) and not value):
            continue
        folded.add(key)
        head.append({"label": key, "value": _flatten(value, doc.deliver)})
    if place:
        folded.add("location")
    blocks.append(Block(FIELDS, rows=tuple(head)))
    doc.ledger.fold(prefix, folded)

    reach = _reach_rows(unit.cid, doc)
    if reach:
        blocks.append(_table(("touches", "count", "ids"), reach,
                             align=("l", "r", "l"), widths=(80, 34, 336)))

    rest = _fields_block(node, doc, label="everything else this container carries",
                         skip=folded | {"title", "name"})
    if rest is not None:
        blocks.append(rest)
    body = _prose("body", canon.rehydrate(node.body, doc.deliver))
    if body is not None:
        blocks.append(body)

    return Item(
        title=_container_heading(unit, title),
        text=str((node.fields or {}).get("summary") or title or ""),
        kind="container",
        cid=unit.cid,
        number=str(unit.position) if unit.position is not None else "",
        blocks=tuple(blocks),
        flags=doc.flags(unit.cid),
    )


def _container_heading(unit: Unit, title: str) -> str:
    noun = MEDIUM_NOUN.get(unit.prefix, unit.prefix.rstrip("_"))
    number = unit.position if unit.position is not None else "—"
    return f"{noun.title()} {number} · {title}" if title else f"{noun.title()} {number}"


def _children(
    unit: Unit,
    doc: _Doc,
    *,
    opener: str,
    expand_all_frames: bool = False,
) -> list[Item]:
    """Everything under one unit, at whatever levels this medium actually has.

    No tier is assumed. A trailer's `cut_` holds frames directly and the walk
    simply has one fewer level; a comic goes page -> panel -> frame with no `evt_`
    in between, and neither shape is written down here.

    Under a scene **graphic** block, `expand_all_frames` is true so every frame
    carries wave-7 detail rather than only the ones that earn a card.
    """
    out: list[Item] = []
    frames = [child for child in unit.children if child.prefix == "frame_"]
    others = [child for child in unit.children if child.prefix != "frame_"]
    for child in others:
        if child.prefix == "evt_":
            out.append(_event_item(child, doc))
            # An event's frames belong to the beat above it, so the opener does
            # not move: *the first frame of its beat* is one card per beat and
            # not one per event — unless the graphic expands every frame.
            out.extend(
                _children(
                    child,
                    doc,
                    opener=opener,
                    expand_all_frames=expand_all_frames,
                )
            )
            continue
        out.append(_unit_item(child, doc))
        out.extend(
            _children(
                child,
                doc,
                opener=_first_frame(child),
                expand_all_frames=expand_all_frames,
            )
        )
    if frames:
        out.extend(
            _frames(
                frames,
                doc,
                opener=opener,
                expand_all=expand_all_frames,
            )
        )
    return out


def _unit_item(unit: Unit, doc: _Doc) -> Item:
    """A beat or a panel: a short block that never splits from its first event."""
    doc.claim(unit.cid)
    node = unit.node
    prefix = unit.prefix
    rows: list[dict[str, Any]] = []
    folded: set[str] = set()
    for key in UNIT_FIELDS:
        value = (node.fields or {}).get(key)
        if value is None or (isinstance(value, (str, list, dict)) and not value):
            continue
        folded.add(key)
        rows.append({"label": key, "value": _flatten(value, doc.deliver)})
    doc.ledger.fold(prefix, folded)

    blocks: list[Block] = []
    movements = _movement_rows(node, doc)
    if movements:
        blocks.append(_runs("movements", movements))
        folded.add("movements")
        doc.ledger.fold(prefix, ["movements"])
    if rows:
        blocks.insert(0, Block(FIELDS, rows=tuple(rows)))
    rest = _fields_block(node, doc, label="", skip=folded)
    if rest is not None:
        blocks.append(rest)

    label = "Beat" if prefix == "beat_" else prefix.rstrip("_").title()
    number = unit.position if unit.position is not None else "—"
    return Item(
        title=f"{label} {number}",
        text=str((node.fields or {}).get("intent") or (node.fields or {}).get("description") or ""),
        kind="unit",
        cid=unit.cid,
        number=str(number),
        blocks=tuple(b for b in blocks if b is not None),
        flags=doc.flags(unit.cid),
    )


def _event_item(unit: Unit, doc: _Doc) -> Item:
    doc.claim(unit.cid)
    node = unit.node
    rows: list[dict[str, Any]] = []
    folded: set[str] = set()
    for key in EVENT_FIELDS:
        value = (node.fields or {}).get(key)
        if value is None or (isinstance(value, (str, list, dict)) and not value):
            continue
        folded.add(key)
        rows.append({"label": key, "value": _flatten(value, doc.deliver)})
    doc.ledger.fold("evt_", folded)
    blocks: list[Block] = []
    if rows:
        blocks.append(Block(FIELDS, rows=tuple(rows)))
    rest = _fields_block(node, doc, skip=folded)
    if rest is not None:
        blocks.append(rest)
    number = unit.position if unit.position is not None else "—"
    return Item(
        title=f"Event {number}",
        text=str((node.fields or {}).get("description") or ""),
        kind="event",
        cid=unit.cid,
        number=str(number),
        blocks=tuple(blocks),
        flags=doc.flags(unit.cid),
    )


def _frames(
    frames: Sequence[Unit],
    doc: _Doc,
    *,
    opener: str,
    expand_all: bool = False,
) -> list[Item]:
    """Frame cards for the graphic block.

    When `expand_all` is false, only frames that earn a card expand (legacy
    rule). Under a scene graphic walk, every frame expands with camera + wave-7
    detail — that walk is the only place those fields are listed.
    """
    out: list[Item] = []
    for unit in frames:
        if expand_all or _earns_a_card(unit, doc, opener=opener):
            out.append(_frame_card(unit, doc))
    return out


def _first_frame(unit: Unit) -> str:
    for child in unit.walk():
        if child.prefix == "frame_":
            return child.cid
    return ""


def _earns_a_card(unit: Unit, doc: _Doc, *, opener: str) -> bool:
    """The rule, and it is about fields rather than about quality.

    Printed in the part's lead so a reader knows which frames they are not seeing
    expanded, and mechanical so that no frame is expanded because somebody found
    it interesting.
    """
    node = unit.node
    if _ids_in((node.fields or {}).get("dialogue")):
        return True
    if unit.cid == opener:
        return True
    if doc.flags_by_cid.get(unit.cid):
        return True
    if not _has_blocking(node):
        return True
    if doc.unresolved_on(unit.cid):
        return True
    _, readable = _view_line(node, doc)
    return not readable


def _frame_card(unit: Unit, doc: _Doc) -> Item:
    """One frame, in the order a person draws it.

    Composition first because that is what gets drawn. Then the lines, then the
    blocking unpacked into its five labelled runs rather than printed as one
    nine-hundred-character semicolon run, then the state, then light, sound and
    weather — **only the keys this frame authored**, with the word `inherited`
    standing for the rest. An inherited value is by definition printed on the
    unit above, and this is the largest saving in the document.
    """
    doc.claim(unit.cid)
    node = unit.node
    fields = node.fields or {}
    blocks: list[Block] = []
    folded: set[str] = set()

    view, readable = _view_line(node, doc)
    place = _first_id(node, ("loc_", "subloc_"))
    # Camera + subjects used to live only on a separate "shot list" table that
    # readers could not decode. They print on the frame card now — the graphic
    # walk is the one place every picture is fully described.
    head: list[dict[str, Any]] = [
        {
            "label": "camera",
            "value": _camera_line(fields, view, doc),
        },
        {"label": "place", "value": doc.text(place) if place else "no place named"},
    ]
    subjects = fields.get("subjects")
    if subjects is not None and not (
        isinstance(subjects, (str, list, dict)) and not subjects
    ):
        head.append({"label": "subjects", "value": _flatten(subjects, doc.deliver)})
        folded.add("subjects")
    slice_text = _wrap_slice(place, fields.get("view"), doc)
    if slice_text:
        head.append({"label": "wrap slice", "value": slice_text})
    folded.update({"shot", "angle", "view", "location"})
    # Printed through the head fields block (camera / subjects), not the flat run.
    doc.ledger.fold("frame_", ("shot", "angle", "view", "location", "subjects"))
    for key in ("focus", "motion_phase", "props", "palette_roles"):
        value = fields.get(key)
        if value is None or (isinstance(value, (str, list, dict)) and not value):
            continue
        folded.add(key)
        head.append({"label": key, "value": _flatten(value, doc.deliver)})
    blocks.append(Block(FIELDS, rows=tuple(head)))

    composition = _prose("composition", canon.rehydrate(str(fields.get("composition") or ""), doc.deliver))
    if composition is not None:
        blocks.append(composition)
        folded.add("composition")

    rows = _line_rows(_ids_in(fields.get("dialogue")), doc)
    if rows:
        blocks.append(Block(LINES, label="delivers", rows=tuple(rows)))
        folded.add("dialogue")

    blocking = _blocking_blocks(fields.get("position"), doc)
    if blocking:
        blocks.extend(blocking)
        folded.add("position")
    elif "position" in fields:
        blocks.append(_note("this frame carries no blocking: nothing says where a body stands"))
        folded.add("position")

    states = _state_rows(fields.get("state"), doc)
    if states:
        blocks.append(_runs("state", states))
        folded.add("state")
    elif "state" in fields:
        folded.add("state")

    for key in ("light", "sound"):
        if key in FRAME_HELD:
            continue
        authored = _authored_only(fields.get(key), held=SOUND_HELD if key == "sound" else ())
        if authored is None:
            continue
        folded.add(key)
        if authored:
            blocks.append(Block(FIELDS, label=key, rows=tuple(authored)))
        else:
            blocks.append(_note(f"{key} · inherited whole from the unit above"))

    doc.ledger.fold("frame_", folded)
    doc.ledger.hold("frame_", FRAME_HELD)
    doc.ledger.hold("frame_", _held_inside(fields))

    unresolved = doc.unresolved_on(unit.cid)
    if unresolved:
        blocks.append(
            _note(
                "names " + ", ".join(unresolved)
                + " — no node in this project declares "
                + ("them" if len(unresolved) > 1 else "it")
                + ". The pointer stands exactly as written."
            )
        )
    if not readable and fields.get("view"):
        blocks.append(
            _note(
                f"view {fields.get('view')!r} is not one of the six slices this layer "
                f"reads; it is printed as written rather than guessed at"
            )
        )

    rest = _fields_block(node, doc, label="", skip=folded | set(FRAME_HELD) | _held_inside(fields))
    if rest is not None:
        blocks.append(rest)

    number = unit.position if unit.position is not None else "—"
    return Item(
        title=f"Frame {number}",
        text=str(fields.get("composition") or ""),
        kind="frame",
        cid=unit.cid,
        number=str(number),
        blocks=tuple(b for b in blocks if b is not None),
        flags=doc.flags(unit.cid),
    )


def _held_inside(fields: dict[str, Any]) -> set[str]:
    """Top-level frame keys whose whole content is a restatement of the unit above."""
    held: set[str] = set()
    for key in ("light", "sound", "weather"):
        value = fields.get(key)
        if isinstance(value, dict) and not _authored_keys(value):
            held.add(key)
    return held


def _authored_keys(value: dict[str, Any]) -> list[str]:
    """The keys this frame set itself, read off its own `inherited_from` map."""
    inherited = value.get("inherited_from")
    inherited = inherited if isinstance(inherited, dict) else {}
    out: list[str] = []
    for key, item in value.items():
        if key in ("inherited_from", "chunk"):
            continue
        if item is None or (isinstance(item, (str, list, dict)) and not item):
            continue
        source = inherited.get(key)
        if isinstance(source, str) and source.strip() and source.strip() != "the frame":
            continue
        out.append(key)
    return out


def _authored_only(value: Any, *, held: Sequence[str] = ()) -> list[dict[str, Any]] | None:
    """The rows for the keys this frame authored, or `[]` where it authored none.

    `None` means the field is not on the node at all, which is a different fact
    from a field the frame inherited whole and must not print the same.
    """
    if value is None:
        return None
    if not isinstance(value, dict):
        return [{"label": "", "value": str(value)}]
    keys = [key for key in _authored_keys(value) if key not in set(held)]
    return [{"label": key, "value": _short(value.get(key))} for key in keys]


def _blocking_blocks(value: Any, doc: _Doc) -> list[Block]:
    """`position` unpacked into its labelled runs, never printed as a raw dict.

    One block with a run per key, rather than a block per key: the whole of
    blocking is one statement about where the bodies are, and five headings over
    five one-line answers is five headings. An empty run is dropped and a
    `continuity_notes` that says nothing is not printed — but nothing is
    summarised, reordered or cut short.
    """
    if isinstance(value, str) and value.strip():
        block = _prose("blocking", canon.rehydrate(value, doc.deliver))
        return [block] if block is not None else []
    if not isinstance(value, dict):
        return []
    items: list[str] = []
    for key, item in value.items():
        if item is None or (isinstance(item, (str, list, dict)) and not item):
            continue
        if isinstance(item, (list, tuple)):
            for entry in item:
                items.append(f"{key} — {canon.rehydrate(_short(entry), doc.deliver)}")
        else:
            items.append(f"{key} — {canon.rehydrate(_short(item), doc.deliver)}")
    block = _runs("blocking", items)
    return [block] if block is not None else []


def _state_rows(value: Any, doc: _Doc) -> list[str]:
    """`Lyra @ age_lyra_adult -> state_lyra_party_dance`, one line per subject.

    ASCII arrows on purpose. The PDF is set in the base-14 Helvetica, whose
    WinAnsi encoding has no U+2192 — a real arrow renders as a registered-trade
    mark on the page, which reads as a defect in the document rather than as the
    relation it describes.
    """
    if not isinstance(value, dict):
        return []
    out: list[str] = []
    for item in value.get("subject_states") or ():
        if not isinstance(item, dict):
            out.append(canon.rehydrate(str(item), doc.deliver))
            continue
        who = str(item.get("cast_id") or "")
        age = str(item.get("age_id") or "")
        state = str(item.get("state_id") or "")
        line = doc.text(who) if who else "somebody unnamed"
        if age:
            line += f" @ {age}"
        if state:
            line += f" -> {state}"
        out.append(line)
    for key in ("prop_states", "carried"):
        for item in value.get(key) or ():
            out.append(f"{key} · {canon.rehydrate(_flatten(item, doc.deliver), doc.deliver)}")
    return out


def _view_line(node: Node, doc: _Doc) -> tuple[str, bool]:
    """`radial 120° (from inside)`, and whether this layer could read the token."""
    view = (node.fields or {}).get("view")
    if not isinstance(view, str) or not view.strip():
        return ("", True)
    head, _, degrees = view.partition("_")
    wrap = VIEW_WRAP.get(head.lower())
    if wrap is None:
        return (view, False)
    return (f"{wrap} {degrees}° ({WRAP_SENSE.get(wrap, '')})", True)


def _camera_line(fields: dict[str, Any], view: str, doc: _Doc) -> str:
    """One plain line: shot · angle · view — what the old shot-list columns meant."""
    parts: list[str] = []
    shot = _one_line(_flatten(fields.get("shot"), doc.deliver))
    angle = _one_line(_flatten(fields.get("angle"), doc.deliver))
    if shot:
        parts.append(f"shot {shot}")
    if angle:
        parts.append(f"angle {angle}")
    if view:
        parts.append(f"view {view}")
    return " · ".join(parts) if parts else "not declared"


def _wrap_slice(place: str, view: Any, doc: _Doc) -> str:
    """The slice this view resolved against, or the honest failure.

    *subloc_dance_terrace declares no radial wrap* is a real line from a live run
    and it stays: a view that resolved against nothing is a frame that cannot be
    drawn, and smoothing it over would delete the evidence.
    """
    if not isinstance(view, str) or not view.strip():
        return ""
    head, _, degrees = view.partition("_")
    wrap_key = VIEW_WRAP.get(head.lower())
    if wrap_key is None:
        return ""
    if not place:
        return "no place named, so no slice was resolved"
    node = doc.node(place)
    if node is None:
        return f"{place} is not a node this medium declares"
    wrap = (node.fields or {}).get(wrap_key)
    if not isinstance(wrap, dict):
        return f"{place} declares no {wrap_key} wrap"
    if degrees not in wrap:
        return f"{place} {wrap_key} has no {degrees} slice"
    return _short(wrap[degrees])


def _movement_rows(node: Node, doc: _Doc) -> list[str]:
    """`kind · from -> to` for every movement this unit cites."""
    out: list[str] = []
    for cid in _ids_in((node.fields or {}).get("movements")):
        found = doc.node(cid)
        if found is None:
            out.append(f"{cid} — no node in this medium declares this movement")
            continue
        fields = found.fields or {}
        kind = str(fields.get("kind") or "movement")
        line = f"{kind} · {_short(fields.get('from'))} -> {_short(fields.get('to'))}"
        out.append(f"{line}  [{cid}]")
    return out


def _reach_rows(cid: str, doc: _Doc) -> list[list[Any]]:
    """What one container touches, one row per namespace, from `navigate.grouped`."""
    rows: list[list[Any]] = []
    for prefix, cids in doc.touches(cid).items():
        if prefix in ("beat_", "evt_", "panel_", "frame_") or not cids:
            continue
        rows.append([_label_for(prefix), len(cids), ", ".join(cids[:12]) + (" …" if len(cids) > 12 else "")])
    return rows


def _not_in_this_cut(doc: _Doc) -> Section | None:
    """Everything `spine()` could not place, with its sentence printed whole.

    Inside Part Two, immediately after the piece, rather than in an appendix: the
    reader who has just read nineteen scenes is the reader who needs to be told
    the cut is not all of what wave 5 wrote.
    """
    loose = doc.spine.unattached
    if not loose:
        if not doc.spine.containers:
            return None
        return Section(
            id="unattached",
            title="Not in this cut (0)",
            part="piece",
            lead=(
                "Every unit this medium declares hangs off a container it names. "
                "Printed at zero, because a section that only appeared when it had "
                "rows would read exactly like a check that never ran.",
            ),
            entries=(
                Item(
                    title="nothing fell out of the cut",
                    kind="empty",
                    text="every beat, event and frame is placed",
                    blocks=(_note("spine() placed every unit it read."),),
                ),
            ),
        )
    entries: list[Item] = []
    for item in loose:
        doc.claim(item.cid)
        node = doc.node(item.cid)
        blocks: list[Block] = [_note(item.why)]
        if node is not None:
            block = _fields_block(node, doc, label="what it holds")
            if block is not None:
                blocks.append(block)
        entries.append(
            Item(
                title=item.cid,
                text=item.why,
                kind="orphan",
                cid=item.cid,
                blocks=tuple(blocks),
                flags=doc.flags(item.cid),
            )
        )
    return Section(
        id="unattached",
        title=f"Not in this cut ({len(loose)})",
        part="piece",
        lead=(
            "Units this medium declares that hang off nothing in it. Each sentence "
            "below says what the unit named and what answered — nothing was "
            "re-pointed and no field was rewritten. A document that omitted them "
            "would make the cut look complete.",
        ),
        entries=tuple(entries),
    )


# --------------------------------------------------------------------------- #
# PART THREE · The company and the world
# --------------------------------------------------------------------------- #

#: The shared registries, in the order a reader meets them, with the namespaces
#: whose nodes fold into their owner rather than standing alone.
_CAST_PREFIXES = ("cast_", "xtr_", "crd_")
# Legacy `vw_` remains display-only historical evidence; movement is current. A beat
# prints its movements as `kind · from -> to` and a container prints the
# disclosure it cites, so what a reader reaches these for is the detail behind a
# name they have already met — which is what the rest of this part is. They are
# also the two registries that used to open the document: 120 movements and 80
# disclosures, fifty-one pages and sixteen, before a word of the piece.
_WORLD_PREFIXES = ("cul_", "spc_", "fac_", "lore_", "thm_", "cfl_", "ke_", "nar_",
                   "rel_", "arc_", "vw_", "mov_", "aes_", "vis_")


def _the_company(doc: _Doc) -> list[Section]:
    sections: list[Section] = []
    lead = _shared_sentence(doc)

    cast = [node for prefix in _CAST_PREFIXES for node in doc.nodes(prefix)]
    if cast:
        sections.append(
            Section(
                id="cast",
                title=f"Cast ({len(cast)})",
                part="company",
                lead=(
                    lead,
                    "Ages and states fold into the person rather than standing as "
                    "their own registry: a state is owned by somebody and named for "
                    "the moment that caused it, and a separate heading would print "
                    "the owner's name twice.",
                ),
                entries=tuple(_cast_dossier(node, doc) for node in cast),
            )
        )

    places = doc.nodes("loc_")
    if places:
        sections.append(
            Section(
                id="loc",
                title=f"Places ({len(places)})",
                part="company",
                lead=(
                    "Each location carries a wrap: six 60-degree slices measured from "
                    "the anchor named beside them. Orbital reads from outside the "
                    "place, radial from inside it. A frame's view names one of these "
                    "slices, and that is what makes the frame drawable — a slice the "
                    "location never declared is reported as undeclared rather than "
                    "omitted.",
                ),
                entries=tuple(_place_dossier(node, doc) for node in places),
            )
        )

    props = doc.nodes("prop_")
    if props:
        sections.append(
            Section(
                id="prop",
                title=f"Props ({len(props)})",
                part="company",
                lead=("Modes fold into the prop, on the same argument states do.",),
                entries=tuple(_prop_dossier(node, doc) for node in props),
            )
        )

    world: list[Item] = []
    for prefix in _WORLD_PREFIXES:
        nodes = doc.nodes(prefix)
        if not nodes:
            continue
        world.append(Item(title=f"{_label_for(prefix)} ({len(nodes)})", kind="group"))
        world.extend(_plain_entry(node, doc) for node in nodes)
    if world:
        sections.append(
            Section(
                id="world",
                title="The world behind them",
                part="company",
                lead=(
                    "Short registries, and they stay registries: this is reference "
                    "and it reads as reference.",
                ),
                entries=tuple(world),
            )
        )

    sections.append(_cross_scope_section(doc))
    return sections


def _shared_sentence(doc: _Doc) -> str:
    counts = {
        prefix: len(doc.nodes(prefix))
        for prefix in ("cast_", "age_", "loc_", "subloc_", "prop_", "dlg_")
    }
    parts = [
        f"{counts['cast_']} cast", f"{counts['age_']} ages", f"{counts['loc_']} locations",
        f"{counts['subloc_']} sub-locations", f"{counts['prop_']} props",
        f"{counts['dlg_']} source lines",
    ]
    others = [m for m in doc.media if m != doc.scope]
    tail = (
        f" They were written once and serve every cut in this project — this one and "
        f"{', '.join(str(m) for m in others)}."
        if others
        else " They were written once and serve every cut in this project."
    )
    return "Waves 1 to 2.5 are shared: " + ", ".join(parts) + "." + tail


def _band_cells(cid: str, doc: _Doc) -> list[dict[str, Any]]:
    """One cell per medium: how many of that medium's containers hold this entity.

    This is what makes *the comic's cast is not a comic cast* true on the page
    rather than asserted in a lead paragraph, and it costs one call per entity
    per medium against a link graph built once.
    """
    cells: list[dict[str, Any]] = []
    for medium in doc.media:
        containers = set(doc.containers_of(medium))
        if not containers:
            continue
        touched = doc.touches(cid, medium=medium)
        count = sum(
            1
            for prefix in CONTAINER_PREFIXES
            for found in touched.get(prefix, ())
            if found in containers
        )
        cells.append({"label": str(medium or "no medium"), "value": count})
    return cells


def _cast_dossier(node: Node, doc: _Doc) -> Item:
    doc.claim(node.cid)
    blocks: list[Block] = []
    folded: set[str] = set()
    prefix = _prefix_of(node)

    voice = [
        f"{key}: {_short((node.fields or {}).get(key))}"
        for key in ("pitch", "timbre", "tone", "delivery")
        if (node.fields or {}).get(key)
    ]
    if voice:
        blocks.append(Block(RUNS, label="voice", items=tuple(voice)))
        folded.update({"pitch", "timbre", "tone", "delivery"})

    band = _band(_band_cells(node.cid, doc))
    if band is not None:
        blocks.append(band)

    ages = _owned_rows(node.cid, "age_", doc)
    if ages:
        blocks.append(_table(("age", "what it says"), ages, align=("l", "l"), widths=(120, 330)))
    states = _owned_rows(node.cid, "state_", doc)
    if states:
        blocks.append(_table(("state", "what caused it"), states, align=("l", "l"), widths=(140, 310)))

    reach = _reach_rows_entity(node.cid, doc, skip=("age_", "state_"))
    if reach:
        blocks.append(_table(("reaches", "count", "ids"), reach, align=("l", "r", "l"),
                             widths=(80, 34, 336)))

    rest = _fields_block(node, doc, skip=folded | {"name", "label"})
    if rest is not None:
        blocks.append(rest)
    body = _prose("body", canon.rehydrate(node.body, doc.deliver))
    if body is not None:
        blocks.append(body)
    doc.ledger.fold(prefix, folded)
    return Item(
        title=_display(node),
        text=str((node.fields or {}).get("station") or (node.fields or {}).get("role") or ""),
        kind="dossier",
        cid=node.cid,
        blocks=tuple(blocks),
        flags=doc.flags(node.cid),
    )


def _place_dossier(node: Node, doc: _Doc) -> Item:
    doc.claim(node.cid)
    blocks: list[Block] = []
    folded: set[str] = set()
    anchor = (node.fields or {}).get("facing")
    for key, sense in WRAP_SENSE.items():
        wrap = (node.fields or {}).get(key)
        if not isinstance(wrap, dict):
            continue
        folded.add(key)
        label = f"wrap · {key} ({sense})"
        if isinstance(anchor, str) and anchor.strip():
            label += f", measured from {canon.rehydrate(anchor, doc.deliver)}"
            folded.add("facing")
        items = [
            f"{slice_key}° — "
            + (_short(wrap[slice_key]) if slice_key in wrap else "(no slice declared)")
            for slice_key in SLICES
        ]
        items.extend(
            f"{extra}° — {_short(value)}"
            for extra, value in wrap.items()
            if extra not in SLICES
        )
        blocks.append(Block(RUNS, label=label, items=tuple(items)))

    band = _band(_band_cells(node.cid, doc))
    if band is not None:
        blocks.append(band)
    subs = _owned_rows(node.cid, "subloc_", doc)
    if subs:
        blocks.append(_table(("sub-location", "what it is"), subs, align=("l", "l"),
                             widths=(140, 310)))
    reach = _reach_rows_entity(node.cid, doc, skip=("subloc_",))
    if reach:
        blocks.append(_table(("reaches", "count", "ids"), reach, align=("l", "r", "l"),
                             widths=(80, 34, 336)))
    rest = _fields_block(node, doc, skip=folded | {"name"})
    if rest is not None:
        blocks.append(rest)
    doc.ledger.fold("loc_", folded)
    return Item(
        title=_display(node),
        text=str((node.fields or {}).get("description") or ""),
        kind="dossier",
        cid=node.cid,
        blocks=tuple(blocks),
        flags=doc.flags(node.cid),
    )


def _prop_dossier(node: Node, doc: _Doc) -> Item:
    doc.claim(node.cid)
    blocks: list[Block] = []
    band = _band(_band_cells(node.cid, doc))
    if band is not None:
        blocks.append(band)
    modes = _owned_rows(node.cid, "mode_", doc)
    if modes:
        blocks.append(_table(("mode", "what caused it"), modes, align=("l", "l"),
                             widths=(140, 310)))
    reach = _reach_rows_entity(node.cid, doc, skip=("mode_",))
    if reach:
        blocks.append(_table(("reaches", "count", "ids"), reach, align=("l", "r", "l"),
                             widths=(80, 34, 336)))
    rest = _fields_block(node, doc, skip={"name"})
    if rest is not None:
        blocks.append(rest)
    return Item(
        title=_display(node),
        text=str((node.fields or {}).get("description") or ""),
        kind="dossier",
        cid=node.cid,
        blocks=tuple(blocks),
        flags=doc.flags(node.cid),
    )


def _plain_entry(node: Node, doc: _Doc) -> Item:
    doc.claim(node.cid)
    blocks: list[Block] = []
    block = _fields_block(node, doc, skip={"name", "label", "title"})
    if block is not None:
        blocks.append(block)
    body = _prose("body", canon.rehydrate(node.body, doc.deliver))
    if body is not None:
        blocks.append(body)
    return Item(
        title=_display(node),
        text=_one_line(str((node.fields or {}).get("statement") or (node.fields or {}).get("account") or "")),
        kind="card",
        cid=node.cid,
        blocks=tuple(blocks),
        flags=doc.flags(node.cid),
    )


def _owned_rows(owner: str, prefix: str, doc: _Doc) -> list[list[Any]]:
    """The nodes one entity owns, read structurally off the ids by `navigate`."""
    rows: list[list[Any]] = []
    for cid in doc.touches(owner).get(prefix, ()):
        doc.claim(cid)
        node = doc.node(cid)
        if node is None:
            rows.append([cid, "no node in this medium declares it"])
            continue
        fields = node.fields or {}
        summary = (
            fields.get("cause")
            or fields.get("description")
            or fields.get("stage")
            or fields.get("condition")
            or fields.get("name")
            or ""
        )
        rows.append([cid, _one_line(canon.rehydrate(_flatten(summary, doc.deliver), doc.deliver))])
    return rows


def _reach_rows_entity(cid: str, doc: _Doc, *, skip: Sequence[str] = ()) -> list[list[Any]]:
    rows: list[list[Any]] = []
    for prefix, cids in doc.touches(cid).items():
        if prefix in skip or not cids:
            continue
        rows.append([_label_for(prefix), len(cids),
                     ", ".join(cids[:10]) + (" …" if len(cids) > 10 else "")])
    return rows


def _cross_scope_section(doc: _Doc) -> Section:
    """What this cut reads and does not hold. Printed at zero, deliberately."""
    crossed = doc.cross_scope()
    counted: dict[tuple[str, str], int] = {}
    for link in crossed:
        counted[(link.field or f"edge:{link.type}", link.prefix)] = (
            counted.get((link.field or f"edge:{link.type}", link.prefix), 0) + 1
        )
    rows = [
        [field_name, target, count]
        for (field_name, target), count in sorted(counted.items(), key=lambda kv: (-kv[1], kv[0]))
    ]
    if not rows:
        return Section(
            id="cross",
            title="What this cut reads and does not hold (0)",
            part="company",
            lead=(
                "Every declared pointer in this cut lands on a node this medium "
                "declares. Printed at zero rather than omitted.",
            ),
            entries=(
                Item(
                    title="nothing is read across a scope boundary",
                    kind="empty",
                    text="0 pointers",
                    blocks=(_note("No pointer in this cut resolves into another medium's branch."),),
                ),
            ),
        )
    return Section(
        id="cross",
        title=f"What this cut reads and does not hold ({len(crossed)})",
        part="company",
        lead=(
            "One project holds every medium, and a container id is only unambiguous "
            "beside its scope. Every row below is a pointer this cut declared that "
            "lands on a node only another medium declares. It resolves; it is a real "
            "pointer; and this document does not contain what is at the other end.",
        ),
        entries=(
            Item(
                title="Pointers landing in another medium's branch",
                kind="table",
                text=f"{len(crossed)} pointers",
                blocks=(
                    _table(
                        ("field", "lands in", "count"),
                        rows,
                        align=("l", "l", "r"),
                        widths=(180, 180, 90),
                    ),
                    _note(
                        "The cause is one ordinal counter shared across the cuts in a "
                        "project. Nothing was re-pointed and no field was rewritten."
                    ),
                ),
            ),
        ),
    )


# --------------------------------------------------------------------------- #
# PART FOUR · The dialogue
# --------------------------------------------------------------------------- #

def _the_dialogue(doc: _Doc) -> list[Section]:
    source = doc.nodes("dlg_")
    authored = doc.nodes("dlgx_")
    if not source and not authored:
        return []
    doc.claim(*(node.cid for node in source), *(node.cid for node in authored))
    sections: list[Section] = [_distribution(doc, source, authored)]
    speakers = _speaker_sheets(doc, source, authored)
    if speakers is not None:
        sections.append(speakers)
    invented = _authored_section(doc, authored)
    if invented is not None:
        sections.append(invented)
    unused = _unused_lines(doc, source)
    if unused is not None:
        sections.append(unused)
    return sections


def _distribution(doc: _Doc, source: list[Node], authored: list[Node]) -> Section:
    """Mode and attribution counted across the cut.

    Printing perfect uniformity across four hundred lines is the point: that is a
    fact about the extractor rather than about the source, and no reader will
    notice it in a list.
    """
    modes: dict[str, int] = {}
    attribution: dict[str, int] = {}
    for node in source:
        modes[_mode_of(node) or "not recorded"] = modes.get(_mode_of(node) or "not recorded", 0) + 1
        value = str((node.fields or {}).get("attribution") or "not recorded")
        attribution[value] = attribution.get(value, 0) + 1
    rows = [["mode", key, count] for key, count in sorted(modes.items(), key=lambda kv: (-kv[1], kv[0]))]
    rows.extend(
        ["attribution", key, count]
        for key, count in sorted(attribution.items(), key=lambda kv: (-kv[1], kv[0]))
    )
    blocks: list[Block] = [
        _table(("", "value", "lines"), rows, align=("l", "l", "r"), widths=(90, 250, 60))
    ]
    if len(modes) == 1 and len(attribution) == 1 and len(source) > 20:
        blocks.append(
            _note(
                f"Every one of {len(source)} source lines carries the same mode and the "
                f"same attribution. A source that narrates speech at all produces "
                f"indirect and implied entries; uniformity this complete is a fact "
                f"about the extractor, and it is stated here rather than left to be "
                f"noticed in a list."
            )
        )
    return Section(
        id="dlg",
        title="The dialogue",
        part="dialogue",
        lead=(
            f"{len(source)} source lines and {len(authored)} authored lines reach this "
            f"cut. A quoted line prints plain; an indirect, implied or narration line "
            f"prints with its mode named, because its words are the narrator's "
            f"sentence about a saying and not the saying. An uncertain attribution "
            f"prints the speaker with a raised question mark and the value beside it. "
            f"Nothing is flattened.",
        ),
        entries=(
            Item(
                title="Distribution",
                kind="table",
                text=f"{len(source)} source lines, {len(authored)} authored",
                blocks=tuple(blocks),
            ),
        ),
    )


def _speaker_sheets(doc: _Doc, source: list[Node], authored: list[Node]) -> Section | None:
    """One block per speaking entity, every line they speak in this cut, in order.

    `cast_`, `xtr_` and `crd_` alike, because an extra who speaks is a person and
    not furniture.
    """
    by_speaker: dict[str, list[Node]] = {}
    for node in [*source, *authored]:
        speaker = str((node.fields or {}).get("speaker") or "")
        by_speaker.setdefault(speaker, []).append(node)
    if not by_speaker:
        return None
    where = _container_of_line(doc)
    entries: list[Item] = []
    for speaker in sorted(by_speaker, key=lambda s: (s == "", s)):
        lines = sorted(by_speaker[speaker], key=lambda n: n.cid)
        name = doc.text(speaker) if speaker else "no speaker recorded"
        rows = [_line_row(node, doc, container=where.get(node.cid, "")) for node in lines]
        entries.append(
            Item(
                title=f"{name} ({len(lines)})",
                text=f"{len(lines)} lines",
                kind="dialogue",
                cid=speaker,
                rows=tuple(rows),
                blocks=(
                    _table(
                        ("cid", "mode", "attribution", "lands in"),
                        [
                            [row["cid"], row["mode"] or "quoted",
                             row["attribution"] or "—", row["container"] or "not drawn"]
                            for row in rows
                        ],
                        align=("l", "l", "l", "l"),
                        widths=(140, 80, 90, 140),
                    ),
                ),
            )
        )
    return Section(
        id="speakers",
        title=f"Per speaker ({len(by_speaker)})",
        part="dialogue",
        kind="dialogue",
        lead=(
            "Every line each speaking entity carries in this cut, in delivery order, "
            "with the container it lands in beside it.",
        ),
        entries=tuple(entries),
    )


def _container_of_line(doc: _Doc) -> dict[str, str]:
    """`line cid -> container cid` for every line placed anywhere in this cut."""
    where: dict[str, str] = {}
    for container in doc.spine.containers:
        for unit in container.walk():
            for cid in _ids_in((unit.node.fields or {}).get("dialogue")):
                where.setdefault(cid, container.cid)
    return where


def _authored_section(doc: _Doc, authored: list[Node]) -> Section | None:
    """Authored dialogue, marked, beside the line it rewords and its warrant.

    `dlgx_` is a separate namespace for exactly one reason: so an invented line
    can be told from a real one. A document that printed both as plain dialogue
    would throw that away.
    """
    if not authored:
        return None
    project_wide = len(
        [n for n in doc.store.nodes(prefix="dlgx_")]
    )
    source_total = len(doc.nodes("dlg_"))
    entries: list[Item] = []
    for node in authored:
        original = str((node.fields or {}).get("rewords") or "")
        rows: list[dict[str, Any]] = []
        if original:
            found = doc.node(original)
            if found is not None:
                rows.append(_line_row(found, doc))
            else:
                rows.append(
                    {
                        "speaker_id": "", "speaker_name": "", "direction": "reworded",
                        "mode": "", "attribution": "", "uncertain": False,
                        "line": original, "cid": original, "authored": False,
                        "container": "",
                    }
                )
        rows.append(_line_row(node, doc, rewords=original))
        blocks: list[Block] = []
        for key in ("warrant", "evidence"):
            value = (node.fields or {}).get(key)
            if value:
                block = _prose(key, _flatten(value, doc.deliver))
                if block is not None:
                    blocks.append(block)
        entries.append(
            Item(
                title=f"{AUTHORED_MARK} {node.cid}"
                + (f" · rewords {original}" if original else ""),
                text=str((node.fields or {}).get("text") or ""),
                kind="dialogue",
                cid=node.cid,
                rows=tuple(rows),
                blocks=tuple(blocks),
            )
        )
    tiers = sorted({t for node in authored for t in _freedom_tiers(node, doc)})
    return Section(
        id="dlgx",
        title=f"Authored dialogue ({len(authored)})",
        part="dialogue",
        kind="dialogue",
        lead=(
            f"Not in the source. {project_wide} authored lines project-wide against "
            f"{source_total} source lines, {len(authored)} of them in this cut"
            + (f", under {', '.join(tiers)}." if tiers else ".")
            + " Every line below was written by the pipeline under a freedom tier and "
            f"is marked {AUTHORED_MARK}. Where one rewords a source line, the source "
            "line is printed above it and both are verbatim. The warrant is the "
            "agent's own reason for the line existing.",
        ),
        entries=tuple(entries),
    )


def _unused_lines(doc: _Doc, source: list[Node]) -> Section | None:
    """The source lines this cut never draws. New, and a writer will read it."""
    if not source:
        return None
    drawn: set[str] = set()
    for node in doc.nodes("frame_"):
        drawn.update(_ids_in((node.fields or {}).get("dialogue")))
    where = _container_of_line(doc)
    missing = [node for node in source if node.cid not in drawn]
    if not missing:
        return Section(
            id="dlg_unused",
            title="The lines this cut does not use (0)",
            part="dialogue",
            lead=("Every source line the project holds reaches a frame in this cut.",),
            entries=(
                Item(
                    title="every line is drawn",
                    kind="empty",
                    text="0 lines undrawn",
                    blocks=(_note("No source line is assigned and left undrawn."),),
                ),
            ),
        )
    rows = [
        [
            node.cid,
            doc.text(str((node.fields or {}).get("speaker") or "")) or "—",
            _one_line(str((node.fields or {}).get("line") or "")),
            where.get(node.cid, "assigned to nothing"),
        ]
        for node in missing
    ]
    return Section(
        id="dlg_unused",
        title=f"The lines this cut does not use ({len(missing)})",
        part="dialogue",
        lead=(
            "Source lines that reach no frame in this cut. Some were assigned to a "
            "container and never drawn; some were never assigned at all. Neither is "
            "corrected here.",
        ),
        entries=(
            Item(
                title="Undrawn source lines",
                kind="table",
                text=f"{len(missing)} of {len(source)} lines never reach a frame",
                blocks=(
                    _table(
                        ("cid", "speaker", "line", "assigned to"),
                        rows,
                        align=("l", "l", "l", "l"),
                        widths=(70, 76, 250, 90),
                    ),
                ),
            ),
        ),
    )


def _line_row(node: Node, doc: _Doc, *, rewords: str = "", container: str = "") -> dict[str, Any]:
    fields = node.fields or {}
    speaker = str(fields.get("speaker") or "")
    mode = _mode_of(node)
    attribution = str(fields.get("attribution") or "")
    tags = _tags_list(node, doc)
    kind = _kind_from_cid(node.cid)
    row: dict[str, Any] = {
        "speaker_id": speaker,
        "speaker_name": (doc.reference(speaker) or speaker) if speaker else "",
        # `direction` is the key the project page and the renderer have always
        # read a non-default mode under. It is the same fact as `mode`, kept
        # under both names so neither consumer has to change.
        "direction": "" if mode in PLAIN_MODES or not mode else mode,
        "mode": mode,
        "reported": mode in REPORTED_MODES,
        "attribution": "" if attribution in PLAIN_ATTRIBUTION else attribution,
        "uncertain": attribution in UNCERTAIN_ATTRIBUTION,
        "line": display_text(node, mode=DELIVERY) or "",
        "cid": node.cid,
        "kind": kind,
        "origin": "authored" if node.cid.startswith(AUTHORED_PREFIXES) else "source",
        "tags": tags,
        "authored": node.cid.startswith(AUTHORED_PREFIXES),
        "container": container,
        # Coordinates the extract cites — first_seen / extent when present.
        "coords": _extract_coords(fields),
    }
    gap = fields.get("speaker_gap")
    if gap:
        row["speaker_gap"] = _short(gap)
    if rewords:
        row["rewords"] = rewords
    return row


def _line_rows(cids: Sequence[str], doc: _Doc) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for cid in cids:
        node = doc.node(cid)
        if node is None:
            out.append(
                {
                    "speaker_id": "", "speaker_name": "", "direction": "",
                    "mode": "", "reported": False, "attribution": "",
                    "uncertain": False, "line": "", "cid": cid,
                    "kind": _kind_from_cid(cid), "origin": "missing",
                    "tags": [], "authored": False, "container": "",
                    "coords": "", "missing": True,
                }
            )
            continue
        out.append(_line_row(node, doc))
    return out


def _kind_from_cid(cid: str) -> str:
    """Namespace tag for a pull — `dlg`, `dlgx`, `chr`, …"""
    if not cid:
        return "extract"
    head, _, _ = cid.partition("_")
    return head or "extract"


def _tags_list(node: Node, doc: "_Doc | None" = None) -> list[str]:
    """Stable tag strings for the PDF chip — wave/2.5 · kind/extract · …"""
    raw: dict[str, Any] = {}
    store = None
    if doc is not None:
        store = getattr(doc, "store", None) or getattr(doc, "view", None)
    if store is not None and hasattr(store, "tags_for"):
        try:
            for namespace, value in store.tags_for(node.cid):
                raw[str(namespace)] = value
        except Exception:
            pass
    if not raw and isinstance((node.fields or {}).get("tags"), dict):
        raw = dict(node.fields["tags"])  # type: ignore[index]
    out: list[str] = []
    for key in sorted(raw.keys(), key=str):
        value = raw[key]
        if value in (None, "", False):
            continue
        if value is True:
            out.append(str(key))
        else:
            out.append(f"{key}/{value}")
    return out


def _extract_coords(fields: dict[str, Any]) -> str:
    """Coordinate span an extract claims, for the tag line."""
    for key in ("extent", "first_seen", "span", "evidence"):
        value = fields.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
        if isinstance(value, (list, tuple)) and value:
            parts = [str(v).strip() for v in value if str(v).strip()]
            if parts:
                return ", ".join(parts[:4])
    return ""


def _mode_of(node: Node) -> str:
    value = (node.fields or {}).get("mode")
    return value.strip() if isinstance(value, str) else ""


# --------------------------------------------------------------------------- #
# PART FIVE · The index behind it
# --------------------------------------------------------------------------- #

def _the_index(doc: _Doc) -> Section:
    """`chr_` in both of its orders — and the page that says when it is elsewhere.

    Where this medium declares no index the part is one sentence naming which
    medium does and how many pointers from this cut land in it. That page is not
    filler: it is the identity fault, stated where a reader looking for the index
    will look for it.
    """
    events = doc.nodes("chr_")
    lanes = doc.nodes("lane_")
    if not events:
        elsewhere = _index_elsewhere(doc)
        return Section(
            id="chr",
            title="The index behind it",
            part="index",
            lead=("The story index this cut's containers cite.",),
            entries=(
                Item(
                    title="This cut declares no story index",
                    kind="empty",
                    text=elsewhere,
                    blocks=(_note(elsewhere),),
                ),
            ),
        )

    doc.claim(*(node.cid for node in events), *(node.cid for node in lanes))
    entries: list[Item] = []
    lane_of = {node.cid: _lane_of(node, doc) for node in events}
    if lanes:
        entries.append(Item(title=f"Lanes declared ({len(lanes)})", kind="group"))
        for lane in lanes:
            members = [node for node in events if lane_of[node.cid] == lane.cid]
            entries.append(_lane_item(lane, members, doc))
        loose = [node for node in events if lane_of[node.cid] is None]
        if loose:
            entries.append(
                Item(
                    title=f"On no declared lane ({len(loose)})",
                    kind="group",
                    text=", ".join(node.cid for node in loose),
                    blocks=(_runs("events", [node.cid for node in loose]),),
                )
            )
        entries.append(Item(title=f"Source order ({len(events)})", kind="group"))

    reach = {node.cid: _reach(node) for node in events}
    previous: Node | None = None
    number = 0
    for node in events:
        gap = _gap_between(reach.get(previous.cid) if previous else None, reach.get(node.cid))
        if gap:
            entries.append(Item(title=gap, kind="gap", text=gap))
        number += 1
        lane = lane_of[node.cid]
        blocks: list[Block] = []
        block = _fields_block(node, doc, skip={"line"})
        line = _prose("", canon.rehydrate(str((node.fields or {}).get("line") or ""), doc.deliver))
        if line is not None:
            blocks.append(line)
        if block is not None:
            blocks.append(block)
        body = _prose("body", canon.rehydrate(node.body, doc.deliver))
        if body is not None:
            blocks.append(body)
        entries.append(
            Item(
                title=node.cid,
                text=_one_line(str((node.fields or {}).get("line") or "")),
                kind="indexed",
                cid=node.cid,
                number=str(number),
                margin=((doc.text(lane),) if lane else ()),
                blocks=tuple(blocks),
                flags=doc.flags(node.cid),
            )
        )
        previous = node

    return Section(
        id="chr",
        title=f"The index behind it ({len(events)})",
        part="index",
        lead=(
            "Two orders, kept apart on purpose. Full story-event cards already "
            "open Part Two; this page is the dual reading. Events run down here "
            "in source order — the order the source tells them in — while each "
            "lane carries story order, the order they happened in. Where a lane "
            "runs against the page, that is a flashback, and it is named below.",
        ),
        entries=tuple(entries),
    )


def _index_elsewhere(doc: _Doc) -> str:
    holders: dict[str | None, int] = {}
    for node in doc.store.nodes(prefix="chr_"):
        holders[node.scope] = holders.get(node.scope, 0) + 1
    if not holders:
        return (
            "No node in this project declares a story index. Wave 3 either did not "
            "run or wrote nothing, and the containers in this cut cite nothing that "
            "exists. Nothing was substituted for it."
        )
    landing = sum(1 for link in doc.cross_scope() if link.prefix == "chr_")
    where = ", ".join(f"{count} under {scope or 'no medium'}" for scope, count in sorted(
        holders.items(), key=lambda kv: (kv[0] is not None, kv[0] or "")
    ))
    return (
        f"This cut declares no story index. The {sum(holders.values())} chr_ events "
        f"its containers cite are declared elsewhere in this project — {where}. "
        f"{landing} pointers from this cut land in them. They resolve, they are real "
        f"pointers, and this document does not contain what is at the other end."
    )


def _lane_item(lane: Node, members: Sequence[Node], doc: _Doc) -> Item:
    """One lane's events in lane order, and where that disagrees with the page."""
    if not members:
        return Item(
            title=_display(lane),
            text="no events declared on this lane",
            kind="card",
            cid=lane.cid,
            blocks=(_note("No event names this lane."),),
        )
    ordered = sorted(members, key=lambda n: (_lane_seq(n) is None, _lane_seq(n) or 0, n.cid))
    rank = {node.cid: index for index, node in enumerate(members)}
    disagree = [
        f"{node.cid} — story {index + 1}, page {rank[node.cid] + 1}"
        for index, node in enumerate(ordered)
        if rank[node.cid] != index
    ]
    blocks: list[Block] = [
        Block(RUNS, label="story order", items=tuple(node.cid for node in ordered)),
    ]
    if disagree:
        blocks.append(Block(RUNS, label="story order and page order disagree at", items=tuple(disagree)))
    else:
        blocks.append(_note("story order and page order agree along this lane"))
    block = _fields_block(lane, doc, skip={"name"})
    if block is not None:
        blocks.append(block)
    return Item(
        title=f"{_display(lane)} ({len(members)})",
        text=str((lane.fields or {}).get("relation") or ""),
        kind="card",
        cid=lane.cid,
        blocks=tuple(blocks),
    )


def _lane_of(node: Node, doc: _Doc) -> str | None:
    value = (node.fields or {}).get("lane")
    if isinstance(value, str) and value.strip():
        return value
    for namespace, tag in doc.store.tags_for(node.cid):
        if namespace == "lane" and isinstance(tag, str) and tag.strip():
            return tag
        if namespace.startswith("lane/"):
            return namespace[len("lane/"):]
    return None


def _lane_seq(node: Node) -> int | None:
    value = (node.fields or {}).get("lane_seq")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return int(value)


def _reach(node: Node) -> tuple[int, int] | None:
    spans = []
    for _, text in iter_strings(node.fields or {}):
        spans.extend(find_spans(text))
    spans.extend(find_spans(node.body))
    if not spans:
        return None
    rows = [row for span in spans for row in (span.r_from, span.r_to)]
    return (min(rows), max(rows))


def _gap_between(before: tuple[int, int] | None, after: tuple[int, int] | None) -> str:
    if before is None or after is None:
        return ""
    if after[0] <= before[1] + 1:
        return ""
    lo, hi = before[1] + 1, after[0] - 1
    return f"gap · {format_row(lo)}–{format_row(hi)} ({_plural(hi - lo + 1, 'row')} between events)"


# --------------------------------------------------------------------------- #
# PART SIX · The record
# --------------------------------------------------------------------------- #

def _the_record(doc: _Doc, usage: dict[str, Any] | None, total_rows: int | None) -> list[Section]:
    return [
        _provenance(doc),
        _unresolved(doc),
        _flags_section(doc),
        _coverage_section(doc, total_rows),
        _census(doc),
        _invoice(usage),
        _elsewhere(doc),
        _accounting(doc),
    ]


# --------------------------------------------------------------------------- #
# PART SEVEN · The package bundles (generation context)
# --------------------------------------------------------------------------- #


def _the_packages(doc: _Doc) -> list[Section]:
    """Generation packages arranged in three passes (not interleaved per frame).

    Order on the page matches generation workflows:

    1. **IMAGE** — every still, picture by picture  
    2. **VIDEO** — every motion leaf  
    3. **DIALOGUE** — every sound leaf (speakers + lines)

    Built from `package.media` (same tree as wave-8 assemble).
    """
    try:
        from storyatom.package.media import package_all_media
    except Exception:  # pragma: no cover - package always importable in-tree
        return [
            Section(
                id="packages",
                title="The package bundles",
                part="packages",
                lead=("Media packaging unavailable in this build.",),
                entries=(
                    Item(
                        title="No packages",
                        kind="empty",
                        blocks=(_note("package.media could not be imported."),),
                    ),
                ),
            )
        ]

    index = package_all_media(doc.view)
    by_picture = index.get("by_picture") or {}
    counts = index.get("counts") or {}
    pictures = sorted(
        by_picture.items(),
        key=lambda pair: (
            (pair[1] or {}).get("picture_kind") or "",
            pair[0],
        ),
    )

    if not pictures:
        return [
            Section(
                id="packages",
                title="The package bundles",
                part="packages",
                lead=(
                    "Three generation passes — IMAGE, then VIDEO, then DIALOGUE. "
                    "This cut has no frames or panels yet.",
                ),
                entries=(
                    Item(
                        title="No pictures to package",
                        kind="empty",
                        blocks=(
                            _note(
                                "Wave 6/5 pictures are absent. Re-run packaging after "
                                "frames or panels exist."
                            ),
                        ),
                    ),
                ),
            )
        ]

    # Index table — one row per picture for the glossary
    index_rows: list[list[str]] = []
    image_items: list[Item] = []
    video_items: list[Item] = []
    dialogue_items: list[Item] = []

    for pic_id, pack in pictures:
        pack = pack or {}
        media = pack.get("media") or {}
        image_f = ((media.get("image") or {}).get("fields") or {})
        sound_f = ((media.get("sound") or {}).get("fields") or {})
        video_f = ((media.get("video") or {}).get("fields") or {})
        speakers = sound_f.get("speakers") if isinstance(sound_f.get("speakers"), list) else []
        lines = sound_f.get("lines") if isinstance(sound_f.get("lines"), list) else []
        missing_lines = sum(1 for line in lines if isinstance(line, dict) and line.get("missing"))
        cast_tags = image_f.get("cast") if isinstance(image_f.get("cast"), list) else []
        cast_line = ", ".join(str(t) for t in cast_tags[:3]) or "—"
        motion = _one_line(str(video_f.get("motion") or "—"))
        index_rows.append(
            [
                pic_id,
                str(pack.get("picture_kind") or ""),
                cast_line[:48],
                str(len(speakers)),
                str(len(lines)),
                f"{missing_lines} missing" if missing_lines else "ok",
                motion[:40],
            ]
        )
        image_items.append(_package_leaf_item(pic_id, pack, doc, leaf="image"))
        video_items.append(_package_leaf_item(pic_id, pack, doc, leaf="video"))
        dialogue_items.append(_package_leaf_item(pic_id, pack, doc, leaf="sound"))

    n = len(pictures)
    glossary = Item(
        title=f"Package glossary ({n} pictures)",
        kind="package_index",
        text=(
            f"{counts.get('pictures', n)} pictures · "
            f"{counts.get('frames', 0)} frames · {counts.get('panels', 0)} panels · "
            "passes: IMAGE → VIDEO → DIALOGUE"
        ),
        cid="packages_glossary",
        blocks=(
            _note(
                "Three generation passes — not interleaved per frame. "
                "Pass 1 lists every IMAGE leaf, pass 2 every VIDEO leaf, "
                "pass 3 every DIALOGUE (sound) leaf. Click a picture id to jump "
                "to its IMAGE card; each pass has its own color."
            ),
            _table(
                (
                    "picture",
                    "kind",
                    "subjects",
                    "speakers",
                    "lines",
                    "dlg",
                    "motion",
                ),
                index_rows,
                align=("l", "l", "l", "r", "r", "l", "l"),
                widths=(118, 36, 100, 40, 32, 48, 90),
            ),
        ),
    )

    lead = (
        "Generation context at wave 8 — arranged in line per pass so a stills "
        "batch, a motion batch, and a dialogue batch can each be reviewed whole. "
        "Tree: picture → media_ → image_ · sound_ · video_. "
        "Nothing is invented — empty leaves mean authoring never wrote the field.",
    )

    # Three sections under the same part: outline + TOC get one entry per pass.
    return [
        Section(
            id="packages",
            title=f"The package bundles ({n})",
            part="packages",
            lead=lead,
            entries=(glossary,),
        ),
        Section(
            id="packages_image",
            title=f"Pass · IMAGE ({n} stills)",
            part="packages",
            lead=(
                "All still / vision leaves in picture order. No dialogue text, "
                "no motion timing — image models only.",
            ),
            entries=(
                Item(
                    title="Pass · IMAGE",
                    kind="package_pass",
                    cid="packages_pass_image",
                    text=f"{n} image leaves · still / vision",
                    margin=("image",),
                    blocks=(
                        _note(
                            "§IMAGE§ Batch pass — every picture's image_ leaf, "
                            "one after another."
                        ),
                    ),
                ),
                *image_items,
            ),
        ),
        Section(
            id="packages_video",
            title=f"Pass · VIDEO ({n} clips)",
            part="packages",
            lead=(
                "Each frame's clip-local **video_prompt** leads its video leaf, with "
                "ordered continuation prompts when dialogue/action exceeds ten seconds. "
                "Machine-readable `t=START-ENDs clip_s=… frame=… dlg=…` uses a "
                "fresh local clock for every clip.",
            ),
            entries=(
                Item(
                    title="Pass · VIDEO",
                    kind="package_pass",
                    cid="packages_pass_video",
                    text=f"{n} video leaves · frame-local clip plans",
                    margin=("video",),
                    blocks=(
                        _note(
                            "§VIDEO§ Wave-9 primary/extension prompt plan for each "
                            "picture's video_ leaf."
                        ),
                    ),
                ),
                *_video_prompt_lead_items(doc),
                *video_items,
            ),
        ),
        Section(
            id="packages_dialogue",
            title=f"Pass · DIALOGUE ({n} sound packs)",
            part="packages",
            lead=(
                "All sound leaves in picture order — speakers[] with cast voice "
                "baseline + lines for TTS, plus ambience/effects.",
            ),
            entries=(
                Item(
                    title="Pass · DIALOGUE",
                    kind="package_pass",
                    cid="packages_pass_dialogue",
                    text=f"{n} sound leaves · speakers + lines",
                    margin=("sound",),
                    blocks=(
                        _note(
                            "§SOUND§ Batch pass — every picture's sound_ leaf "
                            "(dialogue + voice), one after another."
                        ),
                    ),
                ),
                *dialogue_items,
            ),
        ),
    ]


def _package_leaf_item(
    pic_id: str,
    pack: dict[str, Any],
    doc: _Doc,
    *,
    leaf: str,
) -> Item:
    """One picture's single media leaf for a pass (image | video | sound)."""
    media = pack.get("media") if isinstance(pack.get("media"), dict) else {}
    if pack.get("missing") or not media:
        return Item(
            title=f"{pic_id} — missing picture",
            kind="empty",
            cid=pic_id,
            blocks=(_note(f"No node for {pic_id}; package not assembled."),),
        )

    image = media.get("image") or {}
    sound = media.get("sound") or {}
    video = media.get("video") or {}
    image_f = image.get("fields") if isinstance(image.get("fields"), dict) else {}
    sound_f = sound.get("fields") if isinstance(sound.get("fields"), dict) else {}
    video_f = video.get("fields") if isinstance(video.get("fields"), dict) else {}

    media_cid = str(media.get("cid") or f"media_{pic_id}")
    image_cid = str(image.get("cid") or f"image_{pic_id}")
    sound_cid = str(sound.get("cid") or f"sound_{pic_id}")
    video_cid = str(video.get("cid") or f"video_{pic_id}")

    # Claim once when any leaf is built (idempotent set).
    doc.claim(media_cid, image_cid, sound_cid, video_cid, pic_id)

    if leaf == "image":
        blocks = list(_image_leaf_blocks(image_f, doc))
        leaf_cid = image_cid
        cast_n = len(image_f.get("cast") or []) if isinstance(image_f.get("cast"), list) else 0
        summary = f"{cast_n} cast · still"
        title = f"{pic_id} · image"
    elif leaf == "video":
        blocks = list(_video_leaf_blocks(video_f, doc))
        leaf_cid = video_cid
        motion = _one_line(str(video_f.get("motion") or "—"))[:48]
        summary = f"motion={motion}"
        title = f"{pic_id} · video"
    else:  # sound / dialogue
        blocks = list(_sound_leaf_blocks(sound_f, doc))
        leaf_cid = sound_cid
        speakers = sound_f.get("speakers") if isinstance(sound_f.get("speakers"), list) else []
        lines = sound_f.get("lines") if isinstance(sound_f.get("lines"), list) else []
        summary = f"{len(speakers)} speaker(s) · {len(lines)} line(s)"
        title = f"{pic_id} · dialogue"

    blocks = [b for b in blocks if b is not None]

    return Item(
        title=title,
        text=summary,
        kind="package",
        cid=leaf_cid,
        # margin: picture_id, leaf kind (image|video|sound) for PDF color + glossary
        margin=(pic_id, leaf),
        blocks=tuple(blocks),
    )


def _image_leaf_blocks(fields: dict[str, Any], doc: _Doc) -> list[Block]:
    """Still package — display the gen prompt, not metadata tables."""
    out: list[Block] = []
    out.append(_note("§IMAGE§ IMAGE · generation prompt"))
    prompt = str(fields.get("prompt") or "").strip()
    if prompt:
        out.append(_prose("prompt", prompt) or _note(prompt[:500]))
    else:
        # Fallback if older package shape
        bits = []
        for tag in fields.get("cast") or []:
            bits.append(f"[cast] {tag}")
        for tag in fields.get("extras") or []:
            bits.append(f"[extra] {tag}")
        if fields.get("location"):
            bits.append(f"[location] {fields.get('location')}")
        if fields.get("view"):
            bits.append(f"[view] {fields.get('view')}")
        if fields.get("composition"):
            bits.append(str(fields.get("composition")))
        if fields.get("blocking"):
            bits.append(f"Blocking: {fields.get('blocking')}")
        if bits:
            out.append(_prose("prompt", "\n".join(bits)) or _note("prompt empty"))
        else:
            out.append(_note("Image leaf empty (frame may be bare)."))
    return out


def _sound_leaf_blocks(fields: dict[str, Any], doc: _Doc) -> list[Block]:
    """Audio package — full sound prompt (ambience, perspective, effects, dialogue)."""
    out: list[Block] = []
    out.append(_note("§SOUND§ SOUND · generation prompt"))
    prompt = str(fields.get("prompt") or "").strip()
    if prompt:
        out.append(_prose("prompt", prompt) or _note(prompt[:500]))
    else:
        out.append(_note("Sound leaf empty."))
    return out


def _video_leaf_blocks(fields: dict[str, Any], doc: _Doc) -> list[Block]:
    """Video package — frame-local primary and continuation prompt plan."""
    out: list[Block] = []
    out.append(_note("§VIDEO§ VIDEO · generation prompt"))
    scene_vp = str(fields.get("video_prompt") or "").strip()
    if scene_vp:
        out.append(_prose("video_prompt (primary clip)", scene_vp) or _note(scene_vp[:500]))
    extensions = fields.get("video_extension_prompts") or []
    if isinstance(extensions, list):
        for index, extension in enumerate(extensions, start=2):
            if isinstance(extension, str) and extension.strip():
                out.append(_prose(f"video_prompt (clip {index})", extension) or _note(extension[:500]))
    prompt = str(fields.get("prompt") or "").strip()
    if prompt:
        out.append(_prose("frame leaf", prompt) or _note(prompt[:500]))
    if not scene_vp and not prompt:
        out.append(_note("Video leaf empty."))
    return out


def _video_prompt_lead_items(doc: _Doc) -> list[Item]:
    """Frame-local primary prompts from video_ nodes — lead the VIDEO pass."""
    seen: set[str] = set()
    items: list[Item] = []
    for node in doc.view.nodes(prefix="video_"):
        vp = (node.fields or {}).get("video_prompt")
        if not isinstance(vp, str) or not vp.strip():
            continue
        # V2 headers include frame + clip, so every picture remains distinct.
        head = vp.strip().splitlines()[0] if vp.strip() else ""
        key = head or vp[:120]
        if key in seen:
            continue
        seen.add(key)
        container = ""
        if "container=" in head:
            for part in head.split():
                if part.startswith("container="):
                    container = part.split("=", 1)[-1]
                    break
        title = f"video_prompt · {node.cid}" if container else "video_prompt (frame)"
        items.append(
            Item(
                title=title,
                text=f"{len(vp)} chars · clip-local timeline",
                kind="package",
                cid=node.cid,
                margin=(container or node.cid, "video"),
                blocks=(
                    _note("§VIDEO§ FRAME video_prompt — wave 9 clip plan"),
                    _prose("video_prompt", vp) or _note(vp[:800]),
                ),
            )
        )
    return items


def _provenance(doc: _Doc) -> Section:
    """Every node existing because a freedom tier permitted it, by tier.

    Written every run, empty or not. Under STRICT it is empty and that emptiness
    is the check: a section that only appeared when it had rows would be
    indistinguishable from a check that never ran.
    """
    by_tier: dict[str, list[Node]] = {}
    untagged: list[Node] = []
    for node in doc.view.nodes():
        tiers = _freedom_tiers(node, doc)
        for tier in tiers:
            by_tier.setdefault(tier, []).append(node)
        if not tiers and node.cid.startswith(AUTHORED_PREFIXES):
            untagged.append(node)

    order = [*canon.TAG_VOCABULARY.get(FREEDOM_TAG, ())]
    tiers = [tier for tier in order if tier in by_tier]
    tiers.extend(sorted(tier for tier in by_tier if tier not in order))

    entries: list[Item] = []
    for tier in tiers:
        nodes = sorted(by_tier[tier], key=lambda n: n.cid)
        entries.append(
            Item(
                title=f"{tier} ({len(nodes)})",
                kind="table",
                text=f"{len(nodes)} nodes",
                blocks=(
                    _table(
                        ("cid", "type", "written by", "wave", "what it says"),
                        [
                            [
                                node.cid, node.type, node.authored_by, node.wave,
                                _one_line(display_text(node, mode=DELIVERY) or display_text(node) or ""),
                            ]
                            for node in nodes
                        ],
                        align=("l", "l", "l", "r", "l"),
                        widths=(130, 46, 84, 28, 172),
                    ),
                ),
            )
        )
    if untagged:
        entries.append(
            Item(
                title=f"tier not recorded ({len(untagged)})",
                kind="table",
                text="minted in a gated namespace, carrying no freedom tag",
                blocks=(
                    _note(
                        "Minted in a namespace only a freedom tier opens, carrying no "
                        "freedom tag to say which one. Reported, not repaired."
                    ),
                    _table(
                        ("cid", "type", "written by", "wave"),
                        [[n.cid, n.type, n.authored_by, n.wave] for n in sorted(untagged, key=lambda n: n.cid)],
                        align=("l", "l", "l", "r"),
                        widths=(180, 60, 140, 60),
                    ),
                ),
            )
        )
    if not entries:
        entries.append(
            Item(
                title="Nothing here came from anywhere but the source",
                kind="empty",
                text="no node carries a freedom tag",
                blocks=(
                    _note(
                        "No node carries a freedom tag and no node was minted in a "
                        "namespace a freedom tier opens. Under STRICT that is what this "
                        "section is supposed to say — the emptiness is the proof, which "
                        "is why the section is printed rather than omitted."
                    ),
                ),
            )
        )
    total = sum(len(nodes) for nodes in by_tier.values()) + len(untagged)
    return Section(
        id="provenance",
        title=f"What the source did not supply ({total})",
        part="record",
        lead=(
            "Every node that exists because a freedom tier permitted an addition the "
            "source did not carry, grouped by the tier that permitted it.",
        ),
        entries=tuple(entries),
    )


def _unresolved(doc: _Doc) -> Section:
    """Pointers at nothing, measured values-only through `declared_edges`.

    Not `query.dangling`, which walks dict *keys* — and canon §3 has agents
    writing bare ids inside running text, so every field name opening with a
    namespace prefix and every agent name reads as a pointer to it. That measure
    returns thousands of rows and every one of them is a field name. This is the
    same question asked of values, and it returns single figures.
    """
    rows = [
        [item.source_cid, item.field, item.to_cid if item.from_cid == item.source_cid else item.from_cid]
        for item in doc.declared
        if not item.resolves
    ]
    if not rows:
        return Section(
            id="unresolved",
            title="Pointers at nothing (0)",
            part="record",
            lead=("Every declared pointer in this cut has a node at the other end.",),
            entries=(
                Item(
                    title="every pointer lands",
                    kind="empty",
                    text="0 unresolved",
                    blocks=(_note("graph.declared_edges found no pointer at an id nobody declares."),),
                ),
            ),
        )
    return Section(
        id="unresolved",
        title=f"Pointers at nothing ({len(rows)})",
        part="record",
        lead=(
            "Every declared pointer whose other end no node in this project holds, "
            "read out of field values rather than field names. Reported, never "
            "closed: reaching for the nearest plausible node is the id "
            "normalisation v1.5 deleted.",
        ),
        entries=(
            Item(
                title="Unresolved pointers",
                kind="table",
                text=f"{len(rows)} pointers",
                blocks=(
                    _table(
                        ("written on", "in field", "names"),
                        rows,
                        align=("l", "l", "l"),
                        widths=(190, 100, 160),
                    ),
                ),
            ),
        ),
    )


def _flags_section(doc: _Doc) -> Section:
    """The store's own flags: marked stale, and human-locked fields. Zero included."""
    stale = [node for node in doc.view.nodes() if node.stale]
    locked = [(node.cid, name) for node in doc.view.nodes() for name in node.locked]
    entries: list[Item] = [
        Item(
            title=f"Marked stale ({len(stale)})",
            kind="table" if stale else "empty",
            text=f"{len(stale)} nodes",
            blocks=(
                _table(
                    ("cid", "why"),
                    [[node.cid, node.stale_reason or "no reason recorded"] for node in stale],
                    align=("l", "l"),
                    widths=(170, 280),
                ),
            )
            if stale
            else (_note("Nothing in this medium is marked stale."),),
        ),
        Item(
            title=f"Human-locked fields ({len(locked)})",
            kind="table" if locked else "empty",
            text=f"{len(locked)} fields",
            blocks=(
                _table(
                    ("cid", "field"),
                    [[cid, name] for cid, name in locked],
                    align=("l", "l"),
                    widths=(250, 200),
                ),
            )
            if locked
            else (_note("No field in this medium is locked against an agent."),),
        ),
    ]
    return Section(
        id="flags",
        title="Marked stale, and locked",
        part="record",
        lead=(
            "The two flags the mechanical layer sets and a person sets. Printed at "
            "zero, because a flag nobody sees is a flag nobody acts on.",
        ),
        entries=tuple(entries),
    )


def _coverage_section(doc: _Doc, total_rows: int | None) -> Section:
    """The stretches of source no extent-emitting node claimed."""
    if total_rows is None:
        return Section(
            id="unclaimed",
            title="Unclaimed source",
            part="record",
            lead=("Coverage is the complement of what the extent-emitting nodes claimed.",),
            entries=(
                Item(
                    title="not measured",
                    kind="empty",
                    text="the normalized source's row count was not supplied",
                    blocks=(
                        _note(
                            "The normalized source's row count was not supplied to this "
                            "render, so coverage is not measured. Said out loud rather "
                            "than reported as zero gaps: a coverage check that silently "
                            "measures nothing reads exactly like complete coverage."
                        ),
                    ),
                ),
            ),
        )
    gaps = unclaimed_rows(doc.view, total_rows)
    claimed = total_rows - sum(hi - lo + 1 for lo, hi in gaps)
    blocks: list[Block] = [
        _note(f"{claimed} of {total_rows} rows are claimed by an extent-emitting node.")
    ]
    if gaps:
        blocks.append(
            _table(
                ("from", "to", "rows"),
                [[format_row(lo), format_row(hi), hi - lo + 1] for lo, hi in gaps],
                align=("l", "l", "r"),
                widths=(120, 120, 80),
            )
        )
    else:
        blocks.append(_note("No unclaimed stretch: every row is inside some node's extent."))
    return Section(
        id="unclaimed",
        title=f"Unclaimed source ({len(gaps)} stretches)",
        part="record",
        lead=("Rows of the source no lens claimed. Reported, never repaired.",),
        entries=(
            Item(
                title=f"{claimed} of {total_rows} rows claimed",
                kind="table",
                text=f"{claimed} of {total_rows} rows claimed",
                blocks=tuple(blocks),
            ),
        ),
    )


def _census(doc: _Doc) -> Section:
    """Nodes by namespace **and by scope**, in canon §6 order.

    The scope column is what shows at a glance that one namespace is entirely one
    medium's, which is the fault the cross-scope table counts from the other end.
    """
    counts: dict[str, dict[str | None, int]] = {}
    for node in doc.store.nodes():
        prefix = f"{node.type}_"
        counts.setdefault(prefix, {})
        counts[prefix][node.scope] = counts[prefix].get(node.scope, 0) + 1
    order = [p for p in canon.NAMESPACES if p in counts]
    order.extend(sorted(p for p in counts if p not in canon.NAMESPACES))
    media = sorted({s for by_scope in counts.values() for s in by_scope},
                   key=lambda s: (s is not None, s or ""))
    columns = ["namespace", "total", *[str(m or "shared") for m in media]]
    rows = [
        [
            prefix,
            sum(counts[prefix].values()),
            *[counts[prefix].get(m, 0) or "" for m in media],
        ]
        for prefix in order
    ]
    widths = [90.0, 46.0] + [max(48.0, 316.0 / max(1, len(media))) for _ in media]
    return Section(
        id="census",
        title=f"The census ({sum(sum(v.values()) for v in counts.values())} nodes)",
        part="record",
        lead=(
            "Every node in the project by namespace and by the medium that declares "
            "it, in canon §6's own order rather than by size — ordering a census by "
            "its own numbers is the document ranking namespaces.",
        ),
        entries=(
            Item(
                title="Nodes by namespace and scope",
                kind="table",
                text=f"{len(order)} namespaces",
                blocks=(_table(columns, rows, align=("l", "r", *["r"] * len(media)), widths=widths),),
            ),
        ),
    )


def _invoice(usage: dict[str, Any] | None) -> Section:
    """Per wave and per agent, as columns the model already split.

    `usage.calculator` renders a cost as one English sentence, and the renderer
    used to read that sentence back apart behind a regex with a documented
    fallback for the sentence that would not match. The split happens here now,
    once, and a bucket that carries no numbers prints its own words instead of
    being lost to a tidy table.
    """
    if not isinstance(usage, dict):
        return Section(
            id="run",
            title="The run",
            part="record",
            lead=("No usage report was supplied to this render.",),
            entries=(
                Item(
                    title="not priced",
                    kind="empty",
                    text="rendered without usage.json",
                    blocks=(
                        _note(
                            "Rendered without usage.json. Silence here is not a free "
                            "run; it is an unpriced one."
                        ),
                    ),
                ),
            ),
        )

    nested = usage.get("by_wave_agent") or {}
    totals = usage.get("totals") or {}
    models = _models_used(usage)
    rows: list[list[Any]] = []
    for wave, bucket in nested.items():
        tiers = models.get(("wave", str(wave)), ())
        rows.append(
            ["wave " + str(wave) + (f" · {', '.join(tiers)}" if tiers else ""),
             *_cost_cells(bucket.get("subtotal") or {}), "group"]
        )
        agents = bucket.get("agents") or {}
        for name, agent in agents.items():
            ran_on = models.get(("agent", f"{wave}/{name}"), ())
            rows.append(
                [f"    {name}" + (f" · {', '.join(ran_on)}" if ran_on else ""),
                 *_cost_cells(agent), ""]
            )
        if not agents:
            rows.append(["    no agents recorded", "", "", "", "", "", ""])
    rows.append(["Grand total", *_cost_cells(totals), "group"])

    blocks: list[Block] = [
        _table(
            ("wave / agent", "calls", "input tok", "cached", "output tok", "cost", ""),
            rows,
            align=("l", "r", "r", "r", "r", "r", "l"),
            widths=(174, 48, 76, 56, 76, 74, 0),
        )
    ]
    invoice = usage.get("invoice") or {}
    if invoice:
        blocks.append(
            _note(
                f"{invoice.get('line_count', 0)} invoice lines · "
                f"{_money(invoice.get('grand_total_usd'))} "
                f"{invoice.get('currency') or totals.get('currency') or 'USD'}"
            )
        )
    return Section(
        id="run",
        title="The run",
        part="record",
        lead=(
            "Per wave, then per agent: calls, input tokens, the share of them the "
            "provider already held, output tokens, and cost. The cached share is "
            "beside the tokens because the whole wave/prefix design is a bet on it.",
        ),
        entries=(
            Item(title="The invoice", kind="table", text=_cost_summary(totals), blocks=tuple(blocks)),
        ),
    )


def _cost_cells(bucket: dict[str, Any]) -> list[str]:
    share = float(bucket.get("cached_input_share") or 0.0) * 100.0
    return [
        _count(bucket.get("calls")),
        _count(bucket.get("input_tokens")),
        f"{share:.1f}%",
        _count(bucket.get("output_tokens")),
        _money(bucket.get("total_cost_usd")),
    ]


def _cost_summary(totals: dict[str, Any]) -> str:
    return (
        f"{_count(totals.get('calls'))} calls · "
        f"{_money(totals.get('total_cost_usd'))}"
    )


def _models_used(usage: dict[str, Any]) -> dict[tuple[str, str], tuple[str, ...]]:
    """Which model tier each wave and each agent was billed at, off the calls.

    Read off the recorded calls rather than asserted from the roster: the roster
    says which model a wave is configured for and the calls say which one it was
    billed at. Where those differ, the bill is the fact.
    """
    found: dict[tuple[str, str], list[str]] = {}
    for call in usage.get("calls") or []:
        if not isinstance(call, dict):
            continue
        meta = call.get("request_meta")
        meta = meta if isinstance(meta, dict) else {}
        label = ""
        for source in (call, meta):
            for key in ("tier", "model"):
                value = source.get(key)
                if isinstance(value, str) and value.strip():
                    label = value.strip()
                    break
            if label:
                break
        if not label:
            continue
        wave = str(call.get("wave") or meta.get("wave") or "unknown")
        agent = str(call.get("agent") or call.get("role") or "unknown")
        for key in (("wave", wave), ("agent", f"{wave}/{agent}")):
            seen = found.setdefault(key, [])
            if label not in seen:
                seen.append(label)
    return {key: tuple(value) for key, value in found.items()}


def _elsewhere(doc: _Doc) -> Section | None:
    """Every node the outline did not place, under a heading of its own.

    The fallback, and it is load-bearing. Two kinds arrive here. A canon
    namespace this outline has not been taught — added to §6 after this file was
    written — and a node whose prefix §6 does not own at all, which belongs to no
    registry, so a document assembled out of registries would leave it off the
    page entirely.

    It is emitted only when something lands in it, and the heading is the report:
    a node under *Elsewhere* is a node the document does not know where to put,
    and saying so is more use than a silent omission or an invented home.
    """
    left = doc.unclaimed()
    if not left:
        return None
    by_prefix: dict[str, list[Node]] = {}
    for node in left:
        by_prefix.setdefault(_prefix_of(node), []).append(node)
    order = [p for p in canon.NAMESPACES if p in by_prefix]
    order.extend(sorted(p for p in by_prefix if p not in canon.NAMESPACES))

    entries: list[Item] = []
    for prefix in order:
        nodes = sorted(by_prefix[prefix], key=lambda n: n.cid)
        known = prefix in canon.NAMESPACES
        entries.append(
            Item(
                title=f"{_label_for(prefix)} ({len(nodes)})",
                kind="group",
                text=(
                    "a namespace canon §6 owns that no part of this document places"
                    if known
                    else "a prefix canon §6 does not own, so it belongs to no registry"
                ),
            )
        )
        entries.extend(_plain_entry(node, doc) for node in nodes)
    return Section(
        id="unnamespaced",
        title=f"Elsewhere ({len(left)})",
        part="record",
        lead=(
            "Nodes this medium declares that no part of the document above placed. "
            "Printed under the name they arrived with, because a node type added "
            "tomorrow must not silently vanish from the page.",
        ),
        entries=tuple(entries),
    )


def _accounting(doc: _Doc) -> Section:
    """What this document shows and does not show, per namespace.

    The page that lets the frame card stop printing everything without lying
    about it. The old promise was *every key reaches the page exactly once*; this
    one is *every key is accounted for on this page*, which is the honest form of
    the same commitment once one namespace carries a million characters.
    """
    rows = doc.ledger.rows()
    table = [
        [
            row["prefix"],
            len(row["printed"]),
            len(row["folded"]),
            len(row["held"]),
            ", ".join(row["held"]) or "—",
        ]
        for row in rows
    ]
    held_total = sum(len(row["held"]) for row in rows)
    return Section(
        id="accounting",
        title="What this document shows, and what it does not",
        part="record",
        lead=(
            "Every top-level field name in the store, per namespace, in one of three "
            "columns. **Printed** is a field you can read on the page under its own "
            "name. **Folded** is one rendered through a richer block — a wrap, a "
            "view, a container's summary — and it reached the page there instead of "
            "in the flat run, never in neither place. **Held** is a field this "
            "document does not print; the store holds it and `graph/project_graph.json` "
            "carries it in full.",
        ),
        entries=(
            Item(
                title=f"Field accounting ({held_total} held)",
                kind="table",
                text=f"{held_total} field names are held back across {len(rows)} namespaces",
                blocks=(
                    _table(
                        ("namespace", "printed", "folded", "held", "which are held"),
                        table,
                        align=("l", "r", "r", "r", "l"),
                        widths=(76, 50, 48, 40, 236),
                    ),
                ),
            ),
        ),
    )


# --------------------------------------------------------------------------- #
# The cover
# --------------------------------------------------------------------------- #

def _cover(
    doc: _Doc,
    meta: dict[str, Any] | None,
    *,
    usage: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Page one — dash brief for a non-technical reader.

    Title, options chosen for the run, tree of how much was built, and what the
    models charged. Two runs and two media must still be tellable apart.
    """
    facts = dict(meta or {})
    piece = str(facts.get("piece") or doc.project or "")
    scope = doc.scope
    freedom = facts.get("freedom")
    if freedom is None and doc.policy is not None:
        freedom = getattr(getattr(doc.policy, "freedom", None), "tier", None)
    frame_budget = facts.get("frame_budget")
    if frame_budget is None and doc.policy is not None:
        frame_budget = getattr(doc.policy, "frame_budget", None) or 0

    options = [
        {"label": "Project title", "value": piece},
        {"label": "Project id", "value": facts.get("project_id") or doc.project},
        {"label": "Medium / scope", "value": scope or "all media in project"},
        {"label": "Creative freedom", "value": freedom or "not recorded"},
        {
            "label": "Frame budget",
            "value": (
                "none (uncapped index)"
                if not frame_budget
                else f"{frame_budget} frames"
            ),
        },
        {"label": "Run id", "value": facts.get("run") or "not recorded"},
        {"label": "Started", "value": facts.get("date") or "not recorded"},
        {
            "label": "Source length",
            "value": (
                f"{doc.total_rows:,} rows"
                if doc.total_rows
                else "not recorded"
            ),
        },
    ]

    return {
        "kind": "dash_brief",
        "piece": piece,
        "heading": "Dash brief",
        "medium": (scope or "").upper() or "EVERY CUT",
        "medium_note": (
            ""
            if scope
            else "No single medium was named for this book, so every cut in the "
                 "project is shown together. It is a reading of the whole graph and "
                 "it is not a deliverable for any one medium. For one medium only, "
                 "re-package with that scope selected."
        ),
        "options": options,
        # legacy key still read by older tests / callers
        "rows": [
            {"label": "Project", "value": facts.get("project_id") or doc.project},
            {"label": "Medium", "value": scope},
            {"label": "Freedom tier", "value": freedom},
            {"label": "Run", "value": facts.get("run")},
            {"label": "Started", "value": facts.get("date")},
            {"label": "Source rows", "value": doc.total_rows},
            {"label": "Frame budget", "value": frame_budget or "none"},
        ],
        "tree": _tree_skeleton(doc),
        "cost": _cover_cost(usage),
        "siblings": _sibling_sentence(doc),
    }


def _tree_skeleton(doc: _Doc) -> list[dict[str, Any]]:
    """Node-type amounts as a tree skeleton a non-technical reader can scan.

    Cut spine first (story events → containers → beats/panels → happenings →
    frames), with depth for the PDF's tree connectors; then world and register
    counts that sit beside the cut.
    """
    def count(prefix: str) -> int:
        return len(doc.nodes(prefix))

    # Cut tree — depths follow the medium that is actually present. Sibling
    # media (page_/cut_/panel_) hide when zero so a film brief does not list
    # comic/trailer tiers, and vice versa.
    cut: list[tuple[int, str, str]] = [
        (0, "chr_", "Story events"),
        (1, "scene_", "Scenes (film)"),
        (1, "page_", "Pages (comic)"),
        (1, "cut_", "Cuts (trailer)"),
        (2, "beat_", "Beats (film)"),
        (2, "panel_", "Panels (comic)"),
        (3, "evt_", "Happenings (film)"),
        (4, "frame_", "Frames / pictures"),
    ]
    rows: list[dict[str, Any]] = []
    for depth, prefix, label in cut:
        n = count(prefix)
        if n == 0 and prefix in ("page_", "cut_", "panel_"):
            continue
        rows.append({
            "depth": depth,
            "label": label,
            "prefix": prefix,
            "count": n,
        })

    # Keep this list short — the dash brief is one cover page; cost must still
    # fit under the tree. Full census lives later in the book.
    world: list[tuple[str, str]] = [
        ("cast_", "Cast"),
        ("loc_", "Places"),
        ("prop_", "Props"),
        ("state_", "Appearance states"),
        ("dlg_", "Source dialogue"),
        ("dlgx_", "Authored dialogue"),
        ("mov_", "Movements"),
        ("nar_", "Narratives"),
    ]
    for prefix, label in world:
        n = count(prefix)
        if n == 0:
            continue
        rows.append({
            "depth": 0,
            "label": label,
            "prefix": prefix,
            "count": n,
            "group": "world",
        })
    return rows


def _cover_cost(usage: dict[str, Any] | None) -> dict[str, Any]:
    """Total charge + per-model tokens and list prices for the dash brief."""
    if not isinstance(usage, dict):
        return {
            "available": False,
            "note": "No usage report was supplied — this book cannot show a bill.",
            "total_cost_usd": None,
            "currency": "USD",
            "models": [],
        }

    totals = usage.get("totals") or {}
    by_model = usage.get("by_model") or {}
    currency = str(totals.get("currency") or "USD")
    models: list[dict[str, Any]] = []

    for model_id, bucket in sorted(by_model.items()):
        if not isinstance(bucket, dict):
            continue
        rates = _list_prices_for_model(str(model_id))
        models.append({
            "model": str(model_id),
            "calls": int(bucket.get("calls") or 0),
            "input_tokens": int(bucket.get("input_tokens") or 0),
            "output_tokens": int(bucket.get("output_tokens") or 0),
            "cache_hit_tokens": int(bucket.get("cache_hit_tokens") or 0),
            "total_cost_usd": bucket.get("total_cost_usd"),
            "input_cost_usd": bucket.get("input_cost_usd"),
            "output_cost_usd": bucket.get("output_cost_usd"),
            **rates,
        })

    return {
        "available": True,
        "note": "",
        "total_cost_usd": totals.get("total_cost_usd"),
        "currency": currency,
        "calls": int(totals.get("calls") or 0),
        "input_tokens": int(totals.get("input_tokens") or 0),
        "output_tokens": int(totals.get("output_tokens") or 0),
        "cache_hit_tokens": int(totals.get("cache_hit_tokens") or 0),
        "models": models,
    }


def _list_prices_for_model(model_id: str) -> dict[str, Any]:
    """Published list prices ($/1M tokens) for the cover — not re-billing."""
    key = (model_id or "").strip().lower()
    try:
        from storyatom.usage import pricing as P
    except Exception:
        return {
            "price_input_per_1m": None,
            "price_cached_per_1m": None,
            "price_output_per_1m": None,
            "price_note": "price table unavailable",
        }

    if key in P._OPENAI_TABLE:
        input_rate, cache_rate, output_rate = P._OPENAI_TABLE[key]
        return {"price_input_per_1m": input_rate, "price_cached_per_1m": cache_rate,
            "price_output_per_1m": output_rate,
            "price_note": "OpenAI Standard list rates; cache writes and long context priced per call"}
    if key in getattr(P, "_GROK_TABLE", {}):
        si, sc, so, _li, _lc, _lo = P._GROK_TABLE[key]
        return {
            "price_input_per_1m": si,
            "price_cached_per_1m": sc,
            "price_output_per_1m": so,
            "price_note": "xAI short-context list $/1M tokens",
        }
    if key in getattr(P, "_DEEPSEEK_TABLE", {}):
        hit, miss, out = P._DEEPSEEK_TABLE[key]
        return {
            "price_input_per_1m": miss,
            "price_cached_per_1m": hit,
            "price_output_per_1m": out,
            "price_note": "DeepSeek list $/1M tokens (miss / hit / out)",
        }
    return {
        "price_input_per_1m": None,
        "price_cached_per_1m": None,
        "price_output_per_1m": None,
        "price_note": f"no published list price for {model_id}",
    }


def _sibling_sentence(doc: _Doc) -> str:
    parts: list[str] = []
    for medium in doc.media:
        containers = doc.containers_of(medium)
        if not containers:
            continue
        noun = MEDIUM_NOUN.get(_bare_prefix(containers[0]), "container")
        parts.append(f"{medium or 'no medium'} ({_plural(len(containers), noun)})")
    if not parts:
        return "This project holds no cut yet: no wave-4 container is in the store."
    if len(parts) == 1:
        return f"One cut in this project: {parts[0]}."
    return f"One of {len(parts)} cuts this project holds: {', '.join(parts)}."


# --------------------------------------------------------------------------- #
# Values
# --------------------------------------------------------------------------- #

def _title_of(unit: Unit) -> tuple[str, str]:
    """The container's title exactly as written, and the field it came from.

    A comic `page_` carries no title field at all, so the turn hook stands in and
    is labelled as a hook. Inventing a title here would hide the prompt fault
    `report.naming` exists to expose.
    """
    fields = unit.node.fields or {}
    for key in ("title", "name"):
        value = fields.get(key)
        if isinstance(value, str) and value.strip():
            return (value, key)
    value = fields.get("turn_hook")
    if isinstance(value, str) and value.strip():
        return (value, "turn_hook")
    return ("", "")


def _display(node: Node) -> str:
    shown = display_text(node)
    title = shown if shown else node.cid
    if node.stale:
        title = f"{title} · stale"
    return title


def _prefix_of(node: Node) -> str:
    namespace = canon.namespace_for(node.cid)
    return namespace.prefix if namespace is not None else _bare_prefix(node.cid)


def _label_for(prefix: str) -> str:
    return TITLES.get(prefix, prefix.rstrip("_"))


def _ids_in(value: Any) -> list[str]:
    """Every cid written inside one field's value, in order, without duplicates.

    Values only. A field NAME is the trap — `evt_id`, `scene_id`, `chr_events`
    all read as ids — and reading keys would attach half the piece to a key.
    """
    found: list[str] = []
    for _, text in iter_strings(value):
        for _, _, cid in canon.find_cids(text):
            if cid not in found:
                found.append(cid)
    if isinstance(value, str):
        for _, _, cid in canon.find_cids(value):
            if cid not in found:
                found.append(cid)
    return found


def _first_id(node: Node, prefixes: Sequence[str]) -> str:
    for cid in _ids_in(node.fields or {}):
        if cid.startswith(tuple(prefixes)):
            return cid
    return ""


def _freedom_tiers(node: Node, doc: _Doc) -> list[str]:
    found: list[str] = []
    for namespace, value in doc.store.tags_for(node.cid):
        tier = ""
        if namespace == FREEDOM_TAG and isinstance(value, str) and value.strip():
            tier = value
        elif namespace.startswith(FREEDOM_TAG + "/"):
            tier = namespace[len(FREEDOM_TAG) + 1:]
        if tier and tier not in found:
            found.append(tier)
    fields = node.fields or {}
    declared = fields.get(FREEDOM_TAG)
    if isinstance(declared, str) and declared.strip() and declared not in found:
        found.append(declared)
    return found


def _flatten(value: Any, deliver: Resolver) -> str:
    """A stored value as one line of display text, ids rehydrated.

    Nothing is truncated: a long field renders long, and a field that renders
    badly is a field to look at, not a field to cut.
    """
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return canon.rehydrate(value, deliver)
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, (list, tuple)):
        # An empty list is a fact the agent wrote — `props_present: []` says
        # nothing is in this scene — and rendering it as a blank makes the page
        # look like it failed to print a value rather than like it printed one.
        return ", ".join(_flatten(item, deliver) for item in value) if value else "(none)"
    if isinstance(value, dict):
        return (
            "; ".join(f"{key}={_flatten(item, deliver)}" for key, item in value.items())
            if value
            else "(none)"
        )
    return str(value)


def _short(value: Any) -> str:
    if isinstance(value, (list, tuple)):
        return "; ".join(_short(item) for item in value)
    if isinstance(value, dict):
        return "; ".join(f"{k}={_short(v)}" for k, v in value.items())
    if value is None:
        return ""
    return str(value)


def _one_line(text: str) -> str:
    return " ".join(str(text).split())


def _asked(floor: int, ceiling: int) -> str:
    return f"{floor}–{ceiling}" if (floor or ceiling) else "—"


def _figure(value: float | None) -> str:
    if value is None:
        return "not computable"
    shown = 0.0 if round(value, 2) == 0 else value
    return f"{shown:.2f}"


def _plural(value: Any, noun: str) -> str:
    try:
        count = int(value or 0)
    except (TypeError, ValueError):
        return f"{value} {noun}"
    return f"{count:,} {noun}" if count == 1 else f"{count:,} {noun}s"


def _count(value: Any) -> str:
    try:
        return f"{int(value or 0):,}"
    except (TypeError, ValueError):
        return str(value)


def _money(value: Any) -> str:
    try:
        return f"${float(value or 0):.6f}"
    except (TypeError, ValueError):
        return str(value)
