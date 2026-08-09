"""The wiki model — the store, arranged for a page. Deterministic, no LLM.

v1 built this from a coalesced graph dict, which meant the wiki knew the name of
every field in the pipeline and broke whenever one moved. v1.5 reads the store,
and the store holds whatever the agent wrote: so this arranges nodes by the one
structure that is guaranteed — **the namespace** — and renders each node's own
fields in the order it wrote them.

That is a smaller view than v1's hand-authored dossier, and it is the honest one.
A per-namespace renderer that knew `location_agent` emits `wrap` would silently
drop the day that agent emits `wrap_slices` instead; this one prints the field
under whatever name it arrived with. The PDF is no longer the deliverable — it is
one rendering of a document map that was already legible — so the view that
cannot lie is worth more than the view that reads best.

Nine parts, in the order a reader needs them: the ground, the people, the world,
the story, the lines, the cut, and then the three that make the document
trustworthy rather than merely pretty — what the source did not supply, what is
missing, and what the run cost. **The renderer may arrange and it may rehydrate;
it may not judge.** Nothing here scores a node, ranks a scene, hides a field it
finds uninteresting or corrects an id on the way to the page. Where the store
holds a malformed id, the page shows it as written.

Four things get special handling, and all four come from the contract rather than
from taste.

**Dialogue is delivered, not referenced**: a `dlg_` node renders as the line the
source carries, blocked by speaker, because that is what a `dlg_` id means when it
is placed rather than mentioned. And **every id in every body is rehydrated**, so
a frame that says `cast_ren prop_ledger dlg_0042` reads as ordinary English on the
page while staying pointers in the store.

**An authored line is legible as authored.** `dlgx_` is a separate namespace for
exactly one reason, and a page that prints it as plain dialogue throws away the
only thing that namespace buys. It is marked, and where it rewords a `dlg_` the
original is set beside it so the two can be read against each other.

**Arranging is not hiding.** Where a section re-renders a field as something
richer than one flat line — a location's six wrap slices, a frame's view, the
lines a frame delivers — that field is rendered *there instead of* in the flat
run, never in neither place. Every key a node carries reaches the page exactly
once.

**The fallback is load-bearing.** A namespace this outline does not name still
gets a heading of its own with its fields in the order the agent wrote them, and
a node whose prefix canon §6 does not own is printed under `Elsewhere`. A node
type added tomorrow must not silently vanish from the page.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any

from storyatom import canon
from storyatom.intake.span import find_spans, format_row
from storyatom.package.rehydrate import (
    AUTHORED_MARK,
    AUTHORED_PREFIXES,
    DELIVERED_PREFIXES,
    DELIVERY,
    DISPLAY_FIELDS,
    build_resolver,
    display_text,
)
from storyatom.store.db import Node, Store, iter_strings
from storyatom.store.query import dangling, registry, unclaimed_rows

__all__ = [
    "MODEL_FORMAT",
    "PARTS",
    "Entry",
    "Section",
    "WikiDocument",
    "build_wiki_document",
    "build_wiki_model",
]

MODEL_FORMAT = "storyatom.wiki_model/v1.5"

# What `package.rehydrate.build_resolver` hands back: a cid, and the text it
# displays as, or None where this layer has none to write.
Resolver = Callable[[str], str | None]


# --------------------------------------------------------------------------- #
# The shape the renderer consumes
# --------------------------------------------------------------------------- #
#
# Typed on the way out so the renderer never reaches into the store: it is handed
# sections, each with a title, an optional lead and a list of entries, and there
# is nothing else for it to ask. The serialised key names are `heading`, `body`
# and `items` because that is the contract the PDF renderer and the project page
# already read, and renaming a key to match a field name would be this module
# breaking two consumers to please itself.


@dataclass(frozen=True)
class Entry:
    """One thing on the page — usually one node, sometimes an arranged row.

    `kind` tells the renderer what it is looking at and nothing more. It is a
    presentation hint, never a rank: `node`, `group` (a heading inside a
    section), `dialogue` (carries `rows`), `row` (an arranged line), `empty` (a
    section that is deliberately empty and says so).
    """

    title: str
    text: str = ""
    kind: str = "node"
    cid: str = ""
    rows: tuple[dict[str, Any], ...] = ()

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"title": self.title, "text": self.text, "kind": self.kind}
        if self.cid:
            out["cid"] = self.cid
        if self.rows:
            # `dialogue_block` is the name the renderer and the project page have
            # always read speaker-blocked rows under.
            out["dialogue_block"] = [dict(row) for row in self.rows]
        return out


@dataclass(frozen=True)
class Section:
    """A titled run of entries, with an optional lead paragraph above them."""

    id: str
    title: str
    part: str = ""
    lead: tuple[str, ...] = ()
    entries: tuple[Entry, ...] = ()
    kind: str = "list"
    stats: tuple[dict[str, Any], ...] = ()

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"id": self.id, "heading": self.title, "kind": self.kind}
        if self.part:
            out["part"] = self.part
        if self.lead:
            out["body"] = list(self.lead)
        if self.stats:
            out["stats"] = [dict(stat) for stat in self.stats]
        if self.entries:
            out["items"] = [entry.to_dict() for entry in self.entries]
        return out


@dataclass(frozen=True)
class WikiDocument:
    """One page-shaped view of one store."""

    title: str
    project_id: str
    parts: tuple[str, ...]
    sections: tuple[Section, ...]
    format: str = MODEL_FORMAT

    def to_dict(self) -> dict[str, Any]:
        return {
            "format": self.format,
            "title": self.title,
            "project_id": self.project_id,
            "parts": list(self.parts),
            "sections": [section.to_dict() for section in self.sections],
        }


# --------------------------------------------------------------------------- #
# The outline
# --------------------------------------------------------------------------- #

PARTS: tuple[tuple[str, str], ...] = (
    ("piece", "1 · The Piece"),
    ("cast", "2 · The Cast"),
    ("world", "3 · The World"),
    ("story", "4 · The Story"),
    ("dialogue", "5 · The Dialogue"),
    ("cut", "6 · The Cut"),
    ("provenance", "7 · Provenance"),
    ("absent", "8 · What Is Not There"),
    ("run", "9 · The Run"),
    ("elsewhere", "Elsewhere"),
)

# Where a namespace sits when the outline names it. A prefix missing here falls
# to `PART_BY_WAVE`, and a prefix canon §6 does not own falls to `elsewhere` —
# neither is dropped.
PART_BY_PREFIX: dict[str, str] = {
    "aes_": "piece", "vis_": "piece", "cul_": "piece", "spc_": "piece",
    "cast_": "cast", "age_": "cast", "xtr_": "cast", "crd_": "cast", "state_": "cast",
    "loc_": "world", "subloc_": "world", "prop_": "world", "mode_": "world",
    "fac_": "world", "lore_": "world",
    "nar_": "story", "ke_": "story", "cfl_": "story", "thm_": "story",
    "chr_": "story", "lane_": "story", "rel_": "story", "arc_": "story",
    "vw_": "story", "mov_": "story",
    "dlg_": "dialogue", "dlgx_": "dialogue",
    "scene_": "cut", "page_": "cut", "cut_": "cut", "beat_": "cut",
    "evt_": "cut", "panel_": "cut", "frame_": "cut",
}

# The fallback, for a namespace §6 gains that this outline has not been taught.
# The wave a namespace is minted at is the best available guess at where it
# belongs, because the waves are already ordered by how much the rest of the
# piece rests on them.
PART_BY_WAVE: dict[str, str] = {
    "1": "piece",
    "2": "world",
    "2.5": "dialogue",
    "3": "story",
    "3.2": "dialogue",
    "3.5": "story",
    "4": "cut",
    "5": "cut",
    "6": "cut",
    "7": "cut",
    "8": "cut",
}

# A heading per namespace. Canon §6 gives the prefixes; these are the words a
# reader knows them by, and a prefix with no entry here falls back to its own
# spelling rather than to a guess.
SECTION_TITLES: dict[str, str] = {
    "aes_": "Aesthetic",
    "vis_": "Visuals",
    "cul_": "Cultures",
    "spc_": "Species",
    "cast_": "Cast",
    "age_": "Ages",
    "xtr_": "Extras",
    "crd_": "Crowds",
    "loc_": "Locations",
    "subloc_": "Sub-locations",
    "prop_": "Props",
    "mode_": "Prop modes",
    "dlg_": "Dialogue",
    "dlgx_": "Authored dialogue",
    "chr_": "Chronology",
    "lane_": "Lanes",
    "rel_": "Relations",
    "fac_": "Factions",
    "nar_": "Narratives",
    "ke_": "Key events",
    "cfl_": "Conflicts",
    "thm_": "Themes",
    "lore_": "Lore",
    "arc_": "Arcs",
    "vw_": "Viewer disclosure",
    "mov_": "Movement",
    "state_": "States",
    "scene_": "Scenes",
    "cut_": "Cuts",
    "page_": "Pages",
    "beat_": "Beats",
    "evt_": "Events",
    "panel_": "Panels",
    "frame_": "Frames",
}

# The containers wave 4 mints, in the order a reader meets them, and the levels
# hung underneath one. Read as an outline rather than as a schema: a level with
# no nodes in this store is simply absent from the page.
CONTAINER_PREFIXES: tuple[str, ...] = ("scene_", "page_", "cut_")
UNIT_PREFIXES: tuple[str, ...] = ("beat_", "evt_", "panel_", "frame_")

# A frame carries exactly one `view`: one of six 60-degree slices, read either
# orbital (from outside, walking around the place) or radial (from inside,
# turning on the spot). The head of the token says which wrap it is measured
# against, and the wrap is the field of that name on the location.
WRAP_SENSE: dict[str, str] = {"orbital": "from outside", "radial": "from inside"}
VIEW_WRAP: dict[str, str] = {"orb": "orbital", "rad": "radial"}
SLICES: tuple[str, ...] = ("000", "060", "120", "180", "240", "300")

# The tag namespace that records an addition the source did not supply, and the
# tier that permitted it. Written either as `freedom` -> `balanced` or flattened
# to `freedom/balanced` -> `true`; both spellings appear in stores in the wild
# and both are read, because a provenance section that missed one spelling would
# report an empty page as proof of a STRICT run.
FREEDOM_TAG = "freedom"


def build_wiki_model(
    store: Store,
    *,
    usage: dict[str, Any] | None = None,
    total_rows: int | None = None,
) -> dict[str, Any]:
    """One page-shaped view of the store. Same store, same bytes, every time.

    `usage` is the report `usage.calculator.build_usage_report` writes, and
    `total_rows` the normalized source's row count. Both are optional and both
    are *said out loud* when they are missing rather than rendered as zero: a
    coverage check that silently measured nothing reads exactly like complete
    coverage, and an invoice that silently priced nothing reads exactly like a
    free run.
    """
    return build_wiki_document(store, usage=usage, total_rows=total_rows).to_dict()


def build_wiki_document(
    store: Store,
    *,
    usage: dict[str, Any] | None = None,
    total_rows: int | None = None,
) -> WikiDocument:
    """The same view, typed. This is the shape the renderer is written against."""
    src = _Sources(store)
    by_part: dict[str, list[Section]] = {}

    def add(part: str, section: Section | None) -> None:
        if section is not None:
            by_part.setdefault(part, []).append(section)

    _piece(src, add)
    _cast(src, add)
    _world(src, add)
    _story(src, add)
    _dialogue(src, add)
    _cut(src, add)
    _provenance(src, add)
    _absent(src, add, total_rows)
    _run(add, usage)
    _leftovers(src, add)

    counts = {part: sum(len(s.entries) for s in sections) for part, sections in by_part.items()}
    sections: list[Section] = [
        Section(
            id="title",
            title=f"Story Atom — {store.project}",
            lead=(
                f"Project: {store.project}",
                f"Nodes: {len(store.nodes())} · edges: {len(store.edges())}",
                "Every id below was rehydrated to the text the store holds. An id that "
                "resolved to nothing is printed as written.",
            ),
        ),
        Section(
            id="dashboard",
            title="Dashboard",
            kind="stats_grid",
            stats=tuple(
                {"label": title, "value": counts[part]}
                for part, title in PARTS
                if counts.get(part)
            ),
        ),
    ]

    parts_present: list[str] = []
    for part, title in PARTS:
        if part not in by_part:
            continue
        parts_present.append(part)
        sections.append(Section(id=f"part_{part}", title=title, part=part, kind="part"))
        sections.extend(by_part[part])

    return WikiDocument(
        title=f"Story Atom — {store.project}",
        project_id=store.project,
        parts=tuple(parts_present),
        sections=tuple(sections),
    )


# --------------------------------------------------------------------------- #
# What each part can ask the store
# --------------------------------------------------------------------------- #

@dataclass
class _Sources:
    """The store, its two resolvers, and a note of what has reached the page.

    Both resolvers are built **once**. A pass that re-queried would resolve the
    top of the document against one state of the store and the bottom against
    another, and produce a page that never existed.

    `claimed` is how the namespace fallback knows what it still owes: a builder
    claims every node it renders, and anything left over at the end gets a
    heading of its own. It is bookkeeping about the page, never about the node.
    """

    store: Store
    claimed: set[str] = field(default_factory=set)
    reference: Resolver = field(init=False)
    deliver: Resolver = field(init=False)
    _registries: dict[str, list[Node]] = field(default_factory=dict, init=False)
    _edges_from: dict[str, list[Any]] = field(default_factory=dict, init=False)
    _tiers: dict[str, list[str]] = field(default_factory=dict, init=False)

    def __post_init__(self) -> None:
        self.reference = build_resolver(self.store)
        self.deliver = build_resolver(self.store, mode=DELIVERY)

    def registry(self, prefix: str) -> list[Node]:
        if prefix not in self._registries:
            self._registries[prefix] = registry(self.store, prefix)
        return self._registries[prefix]

    def edges_from(self, cid: str) -> list[Any]:
        if cid not in self._edges_from:
            self._edges_from[cid] = self.store.edges_from(cid)
        return self._edges_from[cid]

    def node(self, cid: str) -> Node | None:
        """One node at that handle, and never a refusal in the middle of a render.

        Identity is (project, cid, scope), so a bare `Store.node` raises where two
        media hold a handle. A **scoped** package cannot reach that: the store
        here is a `ScopedStore` and this sees one medium plus the shared spine, at
        most one of which declares any handle. An **unscoped** package can, and
        it takes the first reading rather than stopping — an unscoped wiki is
        already documented as every branch interleaved and not a deliverable for
        any of them, so refusing to draw it would withhold the one thing it is
        for. `nodes_at` orders shared-first, so which one it takes is at least the
        same on every run.
        """
        found = self.store.nodes_at(cid)
        return found[0] if found else None

    def claim(self, nodes: Iterable[Node]) -> list[Node]:
        found = list(nodes)
        self.claimed.update(node.cid for node in found)
        return found

    def unclaimed(self, prefix: str) -> list[Node]:
        return [node for node in self.registry(prefix) if node.cid not in self.claimed]

    def cids(self, *prefixes: str) -> set[str]:
        return {node.cid for prefix in prefixes for node in self.registry(prefix)}

    def text(self, cid: str) -> str:
        """A cid as the words a reader knows it by, or the cid itself.

        Never invented: a node with no display field keeps its handle, because
        title-casing a slug would be this layer authoring the entity's name.
        """
        return self.reference(cid) or cid

    def freedom_tiers(self, node: Node) -> list[str]:
        """Every freedom tier this node's tags name, in the order written.

        Both spellings are read — `freedom` -> `balanced`, and the flattened
        `freedom/balanced` -> `true` — because both are written in the wild, and
        a provenance section that saw only one would report an empty page as
        proof of a STRICT run.
        """
        if node.cid in self._tiers:
            return self._tiers[node.cid]
        found: list[str] = []
        for namespace, value in self.store.tags_for(node.cid):
            tier = ""
            if namespace == FREEDOM_TAG and isinstance(value, str) and value.strip():
                tier = value
            elif namespace.startswith(FREEDOM_TAG + "/"):
                tier = namespace[len(FREEDOM_TAG) + 1:]
            if tier and tier not in found:
                found.append(tier)
        self._tiers[node.cid] = found
        return found


Add = Callable[[str, "Section | None"], None]


# --------------------------------------------------------------------------- #
# 1 · The Piece
# --------------------------------------------------------------------------- #

def _piece(src: _Sources, add: Add) -> None:
    """The register, the visual spec, the cultures, the species.

    The ground everything else was described inside, and therefore first: a
    reader who meets a culture id in a state's wardrobe three pages later has
    already read what it means.
    """
    lead = {
        "aes_": (
            "The register the piece is drawn in. Every later description was "
            "written inside it.",
        ),
        "vis_": ("The visual spec — palette, light, texture, the signature image.",),
    }
    for prefix in ("aes_", "vis_", "cul_", "spc_"):
        add("piece", _section_for(src, prefix, "piece", lead=lead.get(prefix, ())))


# --------------------------------------------------------------------------- #
# 2 · The Cast
# --------------------------------------------------------------------------- #

def _cast(src: _Sources, add: Add) -> None:
    add(
        "cast",
        _section_for(
            src,
            "cast_",
            "cast",
            lead=(
                "Named people, in the order they were declared. Voice and ages "
                "travel with the person, because a line reads differently in a "
                "mouth you have already heard.",
            ),
        ),
    )
    for prefix in ("age_", "xtr_", "crd_"):
        add("cast", _section_for(src, prefix, "cast"))
    add(
        "cast",
        _section_for(
            src,
            "state_",
            "cast",
            lead=(
                "A state is owned by one person and named for the moment that "
                "caused it, so the cause is printed beside the name rather than "
                "left at the bottom of the wardrobe.",
            ),
            headline="cause",
        ),
    )


# --------------------------------------------------------------------------- #
# 3 · The World
# --------------------------------------------------------------------------- #

def _world(src: _Sources, add: Add) -> None:
    add("world", _locations_section(src))
    add("world", _section_for(src, "subloc_", "world"))
    add("world", _section_for(src, "prop_", "world"))
    add("world", _section_for(src, "mode_", "world", headline="cause"))
    for prefix in ("fac_", "lore_"):
        add("world", _section_for(src, prefix, "world"))


def _locations_section(src: _Sources) -> Section | None:
    """Locations, each with the wrap a frame is drawn against.

    The wrap is the reason a location is more than a paragraph: six 60-degree
    slices, orbital from outside or radial from inside, measured from a declared
    anchor. It is expanded here rather than flattened onto one line — and it is
    expanded *instead of* the flat line, never as well as, so every key the node
    carries reaches the page exactly once.
    """
    nodes = src.unclaimed("loc_")
    if not nodes:
        return None
    src.claim(nodes)
    entries: list[Entry] = []
    for node in nodes:
        block, handled = _wrap_block(node, src)
        entries.append(_entry(node, src, extra=block, skip=handled))
    return Section(
        id="loc",
        title=f"{SECTION_TITLES['loc_']} ({len(nodes)})",
        part="world",
        lead=(
            "Each location carries a wrap: six 60-degree slices measured from the "
            "anchor named beside them. Orbital reads from outside the place, "
            "radial from inside it. A frame's view names one of these slices, and "
            "that is what makes the frame drawable.",
        ),
        entries=tuple(entries),
    )


def _wrap_block(node: Node, src: _Sources) -> tuple[str, set[str]]:
    """The six slices, spelled out. Returns the block and the keys it consumed.

    A slice the location never declared is reported as undeclared rather than
    omitted: the six are the shape of the wrap, and a gap in it is a fact about
    the location, not an untidiness to smooth over.
    """
    fields = node.fields if isinstance(node.fields, dict) else {}
    anchor = fields.get("facing")
    lines: list[str] = []
    handled: set[str] = set()
    for key, sense in WRAP_SENSE.items():
        wrap = fields.get(key)
        if not isinstance(wrap, dict):
            continue
        handled.add(key)
        head = f"wrap · {key} ({sense})"
        if isinstance(anchor, str) and anchor.strip():
            head += f", measured from {canon.rehydrate(anchor, src.deliver)}"
            handled.add("facing")
        lines.append(head)
        for slice_key in SLICES:
            value = wrap.get(slice_key)
            rendered = (
                _flatten(value, src.deliver)
                if slice_key in wrap
                else "(no slice declared)"
            )
            lines.append(f"  {slice_key}° — {rendered}")
        for extra_key, value in wrap.items():
            if extra_key in SLICES:
                continue
            # Not one of the six. Printed under the name it arrived with, because
            # a slice this layer does not recognise is still a slice somebody wrote.
            lines.append(f"  {extra_key} — {_flatten(value, src.deliver)}")
    return ("\n".join(lines), handled)


# --------------------------------------------------------------------------- #
# 4 · The Story
# --------------------------------------------------------------------------- #

def _story(src: _Sources, add: Add) -> None:
    for prefix in ("nar_", "ke_", "cfl_", "thm_"):
        add("story", _section_for(src, prefix, "story"))
    add("story", _chronology_section(src))
    for prefix in ("rel_", "arc_", "vw_", "mov_"):
        add("story", _section_for(src, prefix, "story"))


def _chronology_section(src: _Sources) -> Section | None:
    """The index, with both of its orders.

    `chr_` is numbered in source order and `lane_` plus lane position carries
    story order, and keeping both is the whole point of the index. So the events
    run down the page in source order with their lane tag visible, each lane is
    declared as a thread with its own events listed in its own order, and where
    the two orders disagree — a flashback — it is named rather than left for the
    reader to reconstruct.

    The stretches between events are printed too. They are read out of the
    extents the agent wrote, not counted: a gap is simply the rows between one
    event's last row and the next event's first.
    """
    events = src.unclaimed("chr_")
    lanes = src.unclaimed("lane_")
    if not events and not lanes:
        return None
    src.claim(events)
    src.claim(lanes)

    entries: list[Entry] = []
    reach = {node.cid: _reach(node) for node in events}
    lane_of = {node.cid: _lane_of(node, src) for node in events}

    if lanes:
        entries.append(Entry(title=f"Lanes declared ({len(lanes)})", kind="group"))
        for lane in lanes:
            members = [node for node in events if lane_of[node.cid] == lane.cid]
            entries.append(
                _entry(
                    lane,
                    src,
                    extra=_lane_block(lane, members, src),
                    title_suffix=_plural(len(members), "event"),
                )
            )
        loose = [node for node in events if lane_of[node.cid] is None]
        if loose:
            entries.append(
                Entry(
                    title=f"On no declared lane ({len(loose)})",
                    kind="group",
                    text=", ".join(node.cid for node in loose),
                )
            )

    if events and lanes:
        # Only worth a heading where there is a lane block above it to be told
        # apart from. With no lanes declared there is one order on the page, and
        # labelling it would imply a second one somewhere.
        entries.append(Entry(title=f"Source order ({len(events)})", kind="group"))
    previous: Node | None = None
    for node in events:
        gap = _gap_between(reach.get(previous.cid) if previous else None, reach.get(node.cid))
        if gap:
            entries.append(Entry(title=gap, kind="row"))
        lane_cid = lane_of[node.cid]
        suffix = f"on {src.text(lane_cid)}" if lane_cid else ""
        entries.append(_entry(node, src, title_suffix=suffix))
        previous = node

    return Section(
        id="chr",
        title=f"{SECTION_TITLES['chr_']} ({len(events)})",
        part="story",
        lead=(
            "Two orders, kept apart on purpose. The events run down this page in "
            "source order — the order the source tells them in — while each lane "
            "carries story order, the order they happened in. Where a lane runs "
            "against the page, that is a flashback, and it is named below.",
        ),
        entries=tuple(entries),
    )


def _lane_of(node: Node, src: _Sources) -> str | None:
    """Which lane this event was declared on, by field or by tag. None if neither.

    Two spellings are read because two exist: `lane: lane_1` in the fields, and a
    `lane/lane_1` tag on the node. Neither is corrected into the other.
    """
    fields = node.fields if isinstance(node.fields, dict) else {}
    value = fields.get("lane")
    if isinstance(value, str) and value.strip():
        return value
    for namespace, tag_value in src.store.tags_for(node.cid):
        if namespace == "lane" and isinstance(tag_value, str) and tag_value.strip():
            return tag_value
        if namespace.startswith("lane/"):
            return namespace[len("lane/"):]
    return None


def _lane_block(lane: Node, members: Sequence[Node], src: _Sources) -> str:
    """One lane's events in lane order, and where that disagrees with the page.

    The comparison is the whole reason both orders are stored. An event whose
    place in its lane differs from its place on the page is reported with both
    numbers beside it; nothing is reordered and nothing is flagged as wrong.
    """
    if not members:
        return "no events declared on this lane"
    ordered = sorted(members, key=lambda n: (_lane_seq(n) is None, _lane_seq(n), n.cid))
    source_rank = {node.cid: index for index, node in enumerate(members)}
    lines = ["story order · " + " → ".join(node.cid for node in ordered)]
    disagree = [
        f"{node.cid} (story {index + 1}, page {source_rank[node.cid] + 1})"
        for index, node in enumerate(ordered)
        if source_rank[node.cid] != index
    ]
    if disagree:
        lines.append("story order and page order disagree at: " + ", ".join(disagree))
    else:
        lines.append("story order and page order agree along this lane")
    return "\n".join(lines)


def _lane_seq(node: Node) -> Any:
    fields = node.fields if isinstance(node.fields, dict) else {}
    value = fields.get("lane_seq")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value


def _reach(node: Node) -> tuple[int, int] | None:
    """The first and last source row this event's coordinates touch, or None.

    Read with the same span grammar the coverage query uses, over every string
    the node carries. A node that wrote no coordinate has no reach, and that is
    reported by there being no gap either side of it rather than by a zero.
    """
    spans = []
    fields = node.fields if isinstance(node.fields, dict) else {}
    for _, text in iter_strings(fields):
        spans.extend(find_spans(text))
    spans.extend(find_spans(node.body))
    if not spans:
        return None
    rows = [row for span in spans for row in (span.r_from, span.r_to)]
    return (min(rows), max(rows))


def _gap_between(
    before: tuple[int, int] | None, after: tuple[int, int] | None
) -> str:
    if before is None or after is None:
        return ""
    if after[0] <= before[1] + 1:
        return ""
    lo, hi = before[1] + 1, after[0] - 1
    return (
        f"gap · {format_row(lo)}–{format_row(hi)} "
        f"({_plural(hi - lo + 1, 'row')} between events)"
    )


# --------------------------------------------------------------------------- #
# 5 · The Dialogue
# --------------------------------------------------------------------------- #

def _dialogue(src: _Sources, add: Add) -> None:
    add("dialogue", _delivered_section(src, "dlg_"))
    add("dialogue", _authored_section(src))
    for prefix in DELIVERED_PREFIXES:
        # Any delivered namespace this outline has not been taught still lands
        # beside the two it has.
        if prefix not in ("dlg_", "dlgx_"):
            add("dialogue", _delivered_section(src, prefix))


#: The modes whose lines are simply somebody's words, which is the ordinary case
#: and needs no column saying so. `spoken` is the name `quoted` carried before
#: the enum was renamed to say what it tests for; both are read.
_PLAIN_MODES = frozenset({"quoted", "spoken"})


def _delivered_section(src: _Sources, prefix: str) -> Section | None:
    """Dialogue delivered — speaker, direction, and the line as the source has it.

    The speaker id resolves to a name and the line is reproduced verbatim. This
    is the one place in the system where reproducing a line is correct: every
    agent was told to cite `dlg_` ids precisely so that the words would be
    substituted back exactly once, here.
    """
    nodes = src.unclaimed(prefix)
    if not nodes:
        return None
    src.claim(nodes)
    heading = SECTION_TITLES.get(prefix, prefix.rstrip("_"))
    rows = tuple(_dialogue_row(node, src) for node in nodes)
    return Section(
        id=prefix.rstrip("_"),
        title=f"{heading} ({len(nodes)})",
        part="dialogue",
        kind="dialogue",
        lead=("Every line the source carries, in source order, blocked by speaker.",),
        entries=(Entry(title=heading, kind="dialogue", rows=rows),),
    )


def _dialogue_row(node: Node, src: _Sources, *, rewords: str = "") -> dict[str, Any]:
    fields = node.fields if isinstance(node.fields, dict) else {}
    speaker = fields.get("speaker")
    speaker_id = speaker if isinstance(speaker, str) else ""
    mode = fields.get("mode")
    row: dict[str, Any] = {
        "speaker_id": speaker_id,
        "speaker_name": (src.reference(speaker_id) or speaker_id) if speaker_id else "",
        # `mode` is only worth printing where it is not the default one: every
        # line being marked "quoted" is a column of noise. `spoken` is the name
        # that mode carried before the enum said what it tests for, and runs
        # written under it are still read here.
        "direction": mode if isinstance(mode, str) and mode not in _PLAIN_MODES else "",
        "line": display_text(node, mode=DELIVERY) or "",
        "cid": node.cid,
        # Carried on every row rather than only on the authored ones, so a
        # renderer never has to read the absence of a key as "from the source".
        "authored": node.cid.startswith(AUTHORED_PREFIXES),
    }
    if rewords:
        row["rewords"] = rewords
    return row


def _authored_section(src: _Sources) -> Section | None:
    """Authored dialogue, marked as authored, beside the line it rewords.

    `dlgx_` is a separate namespace for exactly one reason: so an invented line
    can be told from a real one. A wiki that prints both as plain dialogue throws
    that away — so every row here is marked, the words themselves carry the
    dagger `display_text` puts on them, and where a line rewords a `dlg_` the
    original is set immediately above it. Two lines, both verbatim, and the
    reader decides.

    The section is emitted only when the namespace has rows in it. Its emptiness
    is reported in Provenance, where a STRICT run is checked.
    """
    nodes = src.unclaimed("dlgx_")
    if not nodes:
        return None
    src.claim(nodes)
    source_lines = src.cids("dlg_")
    entries: list[Entry] = []
    for node in nodes:
        original = _reworded(node, source_lines)
        rows: list[dict[str, Any]] = []
        title = f"{AUTHORED_MARK} {node.cid} · authored"
        if original is not None:
            source_node = src.node(original)
            if source_node is not None:
                rows.append(_dialogue_row(source_node, src))
            else:
                # The pointer is kept visible rather than dropped: an id that
                # resolves to nothing is the only report a reader ever gets.
                rows.append(
                    {
                        "speaker_id": "",
                        "speaker_name": "",
                        "direction": "reworded",
                        "line": original,
                        "cid": original,
                        "authored": False,
                    }
                )
            title += f", rewords {original}"
        rows.append(_dialogue_row(node, src, rewords=original or ""))
        entries.append(Entry(title=title, kind="dialogue", cid=node.cid, rows=tuple(rows)))
    return Section(
        id="dlgx",
        title=f"{SECTION_TITLES['dlgx_']} ({len(nodes)})",
        part="dialogue",
        kind="dialogue",
        lead=(
            f"Not in the source. Every line below was written by the pipeline "
            f"under a freedom tier and is marked {AUTHORED_MARK}. Where one "
            f"rewords a source line, the source line is printed above it.",
        ),
        entries=tuple(entries),
    )


def _reworded(node: Node, source_lines: set[str]) -> str | None:
    """The `dlg_` this authored line was written against, or None.

    `rewords` is read first because that is the field the contract names, and
    then any other field carrying a `dlg_` id, because a field name is the thing
    most likely to move and an authored line pointing at its original is worth
    more than a tidy lookup. Whatever is found is printed as written, resolved
    or not.
    """
    fields = node.fields if isinstance(node.fields, dict) else {}
    named = fields.get("rewords")
    if isinstance(named, str) and named.strip():
        return named
    for path, text in iter_strings(fields):
        if path == "speaker":
            continue
        for _, _, cid in canon.find_cids(text):
            if cid in source_lines:
                return cid
    return None


# --------------------------------------------------------------------------- #
# 6 · The Cut
# --------------------------------------------------------------------------- #

def _cut(src: _Sources, add: Add) -> None:
    """The containers, their beats and events, and the frames under each.

    Attachment is read from whatever pointer the child actually wrote — a field
    naming the parent, or an edge at it — rather than from a field name this
    module has memorised. `beat_agent` writing `scene_id` today and `container`
    tomorrow changes nothing here, which is the same argument that made the
    namespace the organising structure in the first place.

    A unit that points at nothing still reaches the page, under a heading that
    says so. That is the only honest place for it: dropping it would make the
    cut look complete.
    """
    containers = [node for prefix in CONTAINER_PREFIXES for node in src.unclaimed(prefix)]
    units = {prefix: src.unclaimed(prefix) for prefix in UNIT_PREFIXES}
    if not containers and not any(units.values()):
        return

    src.claim(containers)
    for nodes in units.values():
        src.claim(nodes)

    container_cids = {node.cid for node in containers}
    beats = units["beat_"]
    beat_cids = {node.cid for node in beats}
    events = units["evt_"]
    event_cids = {node.cid for node in events}

    # The other direction of the same join. A beat that lists an `evt_` id has
    # claimed it whether or not anybody ever declared a node at that id, and a
    # frame that says `evt_id:` that id is under that beat — through a token
    # that resolves to nothing. Read from the parent as well as from the child
    # because the pipeline writes both ways round, and only the cut's own
    # prefixes are read here: a beat naming `loc_lyra_home` has named a place,
    # not adopted one.
    claimed_by: dict[str, str] = {}
    for container in containers:
        for token in _claims(container, src, ("beat_", "evt_", "panel_", "frame_")):
            claimed_by.setdefault(token, container.cid)
    for beat in beats:
        for token in _claims(beat, src, ("evt_", "panel_", "frame_")):
            claimed_by[token] = beat.cid   # the more specific parent wins

    # An owned sequence names its parent inside its own id —
    # `frame_scene_0002_0001` — so the id is asked first and everything below is
    # what answers for a store written before the grammar said so.
    beat_parent = {
        node.cid: _owned_by(node, container_cids)
        or _attach(node, src, container_cids)
        or claimed_by.get(node.cid)
        for node in beats
    }
    event_parent = {
        node.cid: _owned_by(node, beat_cids)
        or _attach(node, src, beat_cids)
        or claimed_by.get(node.cid)
        or _attach(node, src, container_cids)
        for node in events
    }

    # A frame hangs off the most specific thing it names — the event it depicts,
    # then the beat, then the container. Most specific first, because a frame
    # that names both wants to sit under the event.
    leaves = [*units["panel_"], *units["frame_"]]
    leaf_parent: dict[str, str | None] = {}
    for node in leaves:
        under = _owned_by(node, event_cids) or _attach(node, src, event_cids)
        if under is not None:
            leaf_parent[node.cid] = event_parent.get(under) or under
            continue
        through = next(
            (claimed_by[token] for token in _claims(node, src, ("evt_",)) if token in claimed_by),
            None,
        )
        leaf_parent[node.cid] = (
            _owned_by(node, beat_cids)
            or _attach(node, src, beat_cids)
            or claimed_by.get(node.cid)
            or through
            or _owned_by(node, container_cids)
            or _attach(node, src, container_cids)
        )

    entries: list[Entry] = []
    placed: set[str] = set()

    def render_leaves(parent_cid: str) -> None:
        for node in leaves:
            if leaf_parent.get(node.cid) != parent_cid:
                continue
            placed.add(node.cid)
            entries.append(_frame_entry(node, src))

    for container in containers:
        entries.append(
            Entry(
                title=_title(container, suffix=container.cid),
                kind="group",
                cid=container.cid,
                text=_node_text(container, src),
            )
        )
        placed.add(container.cid)
        for beat in beats:
            if beat_parent.get(beat.cid) != container.cid:
                continue
            placed.add(beat.cid)
            entries.append(_entry(beat, src))
            for event in events:
                if event_parent.get(event.cid) != beat.cid:
                    continue
                placed.add(event.cid)
                entries.append(_entry(event, src))
                render_leaves(event.cid)
            render_leaves(beat.cid)
        render_leaves(container.cid)

    orphans = [
        node
        for node in (*beats, *events, *leaves)
        if node.cid not in placed
    ]
    if orphans:
        entries.append(
            Entry(
                title=f"Not placed under a container ({len(orphans)})",
                kind="group",
                text=(
                    "Each of these names no container the store declares, or names "
                    "one it does not hold. Printed as written."
                ),
            )
        )
        for node in orphans:
            entries.append(
                _frame_entry(node, src)
                if node.cid.startswith(("frame_", "panel_"))
                else _entry(node, src)
            )

    add(
        "cut",
        Section(
            id="cut",
            title=f"The cut ({len(containers)} containers · {len(leaves)} frames)",
            part="cut",
            lead=(
                "Containers in delivery order, their beats and events beneath them, "
                "and the frames under each. A frame carries exactly one view — one "
                "of six 60-degree slices — and the wrap slice it resolved against is "
                "printed beside it, because that is what makes a frame drawable.",
            ),
            entries=tuple(entries),
        ),
    )


def _attach(node: Node, src: _Sources, candidates: set[str]) -> str | None:
    """The first id this node writes that names one of `candidates`, or None.

    Fields in the order the agent wrote them, then edges in the order they were
    written. No field name is assumed and nothing is inferred from position: a
    child says what it belongs to by naming it, and this reads the naming.
    """
    if not candidates:
        return None
    fields = node.fields if isinstance(node.fields, dict) else {}
    for _, text in iter_strings(fields):
        if text in candidates:
            return text
        for _, _, cid in canon.find_cids(text):
            if cid in candidates:
                return cid
    for edge in src.edges_from(node.cid):
        if edge.to_cid in candidates:
            return edge.to_cid
    return None


def _owned_by(node: Node, candidates: set[str]) -> str | None:
    """The parent this node's own id names, where that parent is one of these."""
    owner = _declared_owner(node)
    return owner if owner is not None and owner in candidates else None


def _claims(node: Node, src: _Sources, prefixes: tuple[str, ...]) -> list[str]:
    """Every id in one of these namespaces that this node writes, in order.

    Fields first, then edges. A token nobody declared is returned exactly as
    written — that is the point: the beat that lists an `evt_` id and the frame
    that says `evt_id:` that same id are joined through an id no node holds, and
    dropping it would leave the frame unplaced for a reason that is not true.
    """
    found: list[str] = []
    fields = node.fields if isinstance(node.fields, dict) else {}
    for _, text in iter_strings(fields):
        for _, _, cid in canon.find_cids(text):
            if cid.startswith(prefixes) and cid not in found:
                found.append(cid)
    for edge in src.edges_from(node.cid):
        if edge.to_cid.startswith(prefixes) and edge.to_cid not in found:
            found.append(edge.to_cid)
    return found


def _frame_entry(node: Node, src: _Sources) -> Entry:
    """One frame: its single view, the place it faces, and the lines it delivers.

    `view` and the dialogue list are rendered by the geometry block instead of
    in the flat run of fields — expanded, not hidden. Every other key the frame
    carries prints exactly where the agent wrote it.
    """
    block, handled = _geometry_block(node, src)
    return _entry(node, src, extra=block, skip=handled)


def _geometry_block(node: Node, src: _Sources) -> tuple[str, set[str]]:
    fields = node.fields if isinstance(node.fields, dict) else {}
    handled: set[str] = set()
    lines: list[str] = []

    places = src.cids("loc_", "subloc_")
    faced = _attach(node, src, places)
    for key, value in fields.items():
        if isinstance(value, str) and value == faced:
            handled.add(key)

    facing = f" · facing {src.text(faced)}" if faced else ""
    view = fields.get("view")
    if isinstance(view, str) and view.strip():
        handled.add("view")
        head, _, degrees = view.partition("_")
        wrap_key = VIEW_WRAP.get(head.lower())
        if wrap_key is None:
            # Printed as written. A view this layer cannot read is a view
            # somebody wrote, and guessing at it would delete the evidence.
            lines.append(
                f"view · {view} — not one of the six slices this layer reads{facing}"
            )
        else:
            sense = WRAP_SENSE.get(wrap_key, "")
            lines.append(f"view · {wrap_key} {degrees}° ({sense}){facing}")
            lines.append(_wrap_slice(faced, wrap_key, degrees, src))
    elif faced:
        lines.append(f"view · not declared{facing}")

    spoken = _delivered_here(node, src)
    if spoken:
        handled.add("dialogue")
        lines.append(f"delivers · {_plural(len(spoken), 'line')}")
        lines.extend(f"  {row}" for row in spoken)
    return ("\n".join(lines), handled)


def _wrap_slice(place: str | None, wrap_key: str, degrees: str, src: _Sources) -> str:
    """The slice text this view resolved against, or what could not be found."""
    if not place:
        return "  wrap · no place named, so no slice was resolved"
    node = src.node(place)
    if node is None:
        return f"  wrap · {place} is not a node the store declares"
    fields = node.fields if isinstance(node.fields, dict) else {}
    wrap = fields.get(wrap_key)
    if not isinstance(wrap, dict):
        return f"  wrap · {place} declares no {wrap_key} wrap"
    if degrees not in wrap:
        return f"  wrap · {place} {wrap_key} has no {degrees} slice"
    return f"  wrap · {place} {wrap_key} {degrees}° — {_flatten(wrap[degrees], src.deliver)}"


def _delivered_here(node: Node, src: _Sources) -> list[str]:
    """The dialogue this frame places, as speaker and line.

    Read from the node's own `dialogue` field and from its `delivers` edges,
    both, because a frame may write either and the page owes the reader the
    words rather than the pointer.
    """
    fields = node.fields if isinstance(node.fields, dict) else {}
    found: list[str] = []
    seen: set[str] = set()

    def take(cid: str) -> None:
        if cid in seen or not cid.startswith(DELIVERED_PREFIXES):
            return
        seen.add(cid)
        line = src.node(cid)
        if line is None:
            found.append(f"{cid} — no node declares this line")
            return
        row = _dialogue_row(line, src)
        name = (row["speaker_name"] or row["speaker_id"] or "UNKNOWN").upper()
        direction = f" ({row['direction']})" if row["direction"] else ""
        found.append(f"{name}{direction}: {row['line']}")

    for _, text in iter_strings(fields.get("dialogue")):
        for _, _, cid in canon.find_cids(text):
            take(cid)
        if isinstance(text, str) and text.startswith(DELIVERED_PREFIXES):
            take(text)
    for edge in src.edges_from(node.cid):
        if edge.type == "delivers":
            take(edge.to_cid)
    return found


# --------------------------------------------------------------------------- #
# 7 · Provenance
# --------------------------------------------------------------------------- #

def _provenance(src: _Sources, add: Add) -> None:
    """What the source did not supply, and which tier let it in.

    The section is written **every run, empty or not**. Under STRICT it is empty,
    and that emptiness is the check: a section that only appeared when it had
    rows would be indistinguishable from a check that never ran. It is a
    cross-reference — each node is printed in full in its own part — so the rows
    here are one line apiece, saying what a thing is and who authorised it.
    """
    by_tier: dict[str, list[Node]] = {}
    untagged: list[Node] = []
    for node in src.store.nodes():
        tiers = src.freedom_tiers(node)
        for tier in tiers:
            by_tier.setdefault(tier, []).append(node)
        if not tiers and node.cid.startswith(AUTHORED_PREFIXES):
            untagged.append(node)

    order = [*canon.TAG_VOCABULARY.get(FREEDOM_TAG, ())]
    tiers = [tier for tier in order if tier in by_tier]
    tiers.extend(sorted(tier for tier in by_tier if tier not in order))

    entries: list[Entry] = []
    for tier in tiers:
        nodes = sorted(by_tier[tier], key=lambda n: n.cid)
        entries.append(Entry(title=f"{tier} ({len(nodes)})", kind="group"))
        entries.extend(_provenance_entry(node) for node in nodes)
    if untagged:
        entries.append(
            Entry(
                title=f"tier not recorded ({len(untagged)})",
                kind="group",
                text=(
                    "Minted in a namespace only a freedom tier opens, carrying no "
                    "freedom tag to say which one. Reported, not repaired."
                ),
            )
        )
        entries.extend(_provenance_entry(node) for node in sorted(untagged, key=lambda n: n.cid))
    if not entries:
        entries.append(
            Entry(
                title="Nothing here came from anywhere but the source",
                kind="empty",
                text=(
                    "No node carries a freedom tag and no node was minted in a "
                    "namespace a freedom tier opens. Under STRICT that is what this "
                    "section is supposed to say — the emptiness is the proof, which "
                    "is why the section is printed rather than omitted."
                ),
            )
        )

    add(
        "provenance",
        Section(
            id="provenance",
            title=f"What the source did not supply ({sum(1 for e in entries if e.kind == 'node')})",
            part="provenance",
            lead=(
                "Every node that exists because a freedom tier permitted an addition "
                "the source did not carry, grouped by the tier that permitted it. "
                "Each is printed in full in its own part; these are the handles.",
            ),
            entries=tuple(entries),
        ),
    )


def _provenance_entry(node: Node) -> Entry:
    """One handle, one line. The node itself is printed in full in its own part.

    `DELIVERY` first so an authored line arrives carrying its dagger: the row
    that says a line was invented should show the words it invented, marked.
    """
    shown = display_text(node, mode=DELIVERY) or display_text(node) or node.cid
    return Entry(
        title=shown,
        kind="node",
        cid=node.cid,
        text=f"{node.cid} · {node.type} · written by {node.authored_by} at wave {node.wave}",
    )


# --------------------------------------------------------------------------- #
# 8 · What is not there
# --------------------------------------------------------------------------- #

def _absent(src: _Sources, add: Add, total_rows: int | None) -> None:
    """The honest half of the document, and it belongs in the document.

    Three readings, none of them a score: the stretches of source no extent
    claimed, the pointers with nothing at the other end, and the nodes the store
    itself marked stale. All three exist in REPORT.md; a reader who opens the
    wiki and not the report is exactly the reader who needs them.
    """
    entries: list[Entry] = []

    entries.append(Entry(title="Unclaimed source", kind="group"))
    if total_rows is None:
        # Said out loud rather than reported as zero gaps. A coverage check that
        # silently measures nothing reads exactly like complete coverage.
        entries.append(
            Entry(
                title="not measured",
                kind="empty",
                text="The normalized source's row count was not supplied to this render.",
            )
        )
    else:
        gaps = unclaimed_rows(src.store, total_rows)
        claimed = total_rows - sum(hi - lo + 1 for lo, hi in gaps)
        entries.append(
            Entry(
                title=f"{claimed} of {total_rows} rows claimed",
                kind="row",
                text="Coverage is the complement of what the extent-emitting nodes claimed.",
            )
        )
        if not gaps:
            entries.append(Entry(title="no unclaimed stretches", kind="empty"))
        entries.extend(
            Entry(
                title=f"{format_row(lo)}–{format_row(hi)}",
                kind="row",
                text=f"{_plural(hi - lo + 1, 'row')} no lens claimed",
            )
            for lo, hi in gaps
        )

    found = dangling(src.store)
    entries.append(Entry(title=f"Dangling ids ({len(found)})", kind="group"))
    if not found:
        entries.append(Entry(title="every pointer has a node at the other end", kind="empty"))
    entries.extend(
        Entry(
            title=item.cid,
            kind="row",
            cid=item.cid,
            text=(
                f"written on {item.source_cid} in {item.where}"
                + (f" {item.detail}" if item.detail else "")
            ),
        )
        for item in found
    )

    stale = [node for node in src.store.nodes() if node.stale]
    entries.append(Entry(title=f"Marked stale ({len(stale)})", kind="group"))
    if not stale:
        entries.append(Entry(title="nothing marked", kind="empty"))
    entries.extend(
        Entry(
            title=node.cid,
            kind="row",
            cid=node.cid,
            text=node.stale_reason or "no reason recorded",
        )
        for node in stale
    )

    add(
        "absent",
        Section(
            id="absent",
            title="What is not there",
            part="absent",
            lead=(
                "Rows of the source no lens claimed, ids pointing at nodes nobody "
                "declared, and nodes written before something upstream of them "
                "moved. Reported, never repaired.",
            ),
            entries=tuple(entries),
        ),
    )


# --------------------------------------------------------------------------- #
# 9 · The Run
# --------------------------------------------------------------------------- #

def _run(add: Add, usage: dict[str, Any] | None) -> None:
    """The invoice, per wave and per agent, with the cached share.

    `usage.calculator.by_wave_agent` already computes it and this prints it: a
    run costs what its waves cost, a wave costs what its agents cost, and the
    person reading the wiki is the person who paid for it. The cached share is
    beside the tokens because the whole wave/prefix design is a bet on it — an
    agent low on it has a broken prefix, and a number you have to derive from two
    other columns is a number nobody reads.
    """
    if not isinstance(usage, dict):
        add(
            "run",
            Section(
                id="run",
                title="The run",
                part="run",
                lead=("No usage report was supplied to this render.",),
                entries=(
                    Entry(
                        title="not priced",
                        kind="empty",
                        text=(
                            "Rendered without usage.json. Silence here is not a free "
                            "run; it is an unpriced one."
                        ),
                    ),
                ),
            ),
        )
        return

    nested = usage.get("by_wave_agent") or {}
    totals = usage.get("totals") or {}
    models = _models_used(usage)
    entries: list[Entry] = []
    for wave, section in nested.items():
        tiers = models.get(("wave", str(wave)), ())
        entries.append(
            Entry(
                title=f"wave {wave}" + (f" · {', '.join(tiers)}" if tiers else ""),
                kind="group",
                text=_cost_line(section.get("subtotal") or {}),
            )
        )
        agents = section.get("agents") or {}
        if not agents:
            entries.append(Entry(title="no agents recorded", kind="empty"))
        for name, bucket in agents.items():
            ran_on = models.get(("agent", f"{wave}/{name}"), ())
            entries.append(
                Entry(
                    title=name + (f" · {', '.join(ran_on)}" if ran_on else ""),
                    kind="row",
                    text=_cost_line(bucket),
                )
            )
    if not nested:
        entries.append(Entry(title="no wave usage recorded", kind="empty"))
    entries.append(Entry(title="Grand total", kind="group", text=_cost_line(totals)))
    invoice = usage.get("invoice") or {}
    if invoice:
        entries.append(
            Entry(
                title="Invoice",
                kind="row",
                text=(
                    f"{invoice.get('line_count', 0)} lines · "
                    f"{_money(invoice.get('grand_total_usd'))} "
                    f"{invoice.get('currency') or totals.get('currency') or 'USD'}"
                ),
            )
        )
    add(
        "run",
        Section(
            id="run",
            title="The run",
            part="run",
            lead=(
                "Per wave, then per agent: calls, input tokens, the share of them the "
                "provider already held, output tokens, and cost.",
            ),
            entries=tuple(entries),
        ),
    )


def _models_used(usage: dict[str, Any]) -> dict[tuple[str, str], tuple[str, ...]]:
    """Which model tier each wave and each agent actually ran on.

    Read off the recorded calls in the order they were recorded, not asserted
    from the roster: the roster says which model a wave is *configured* for, and
    the calls say which one it was billed at. Where those differ, the bill is the
    fact.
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


def _cost_line(bucket: dict[str, Any]) -> str:
    share = float(bucket.get("cached_input_share") or 0.0) * 100.0
    return (
        f"{_plural(bucket.get('calls'), 'call')} · "
        f"in {_count(bucket.get('input_tokens'))} tok "
        f"({share:.1f}% cached) · "
        f"out {_count(bucket.get('output_tokens'))} tok · "
        f"{_money(bucket.get('total_cost_usd'))}"
    )


def _plural(value: Any, noun: str) -> str:
    """`1 row`, `4 rows`. A count is read, so it is written as English."""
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


# --------------------------------------------------------------------------- #
# The fallback — what the outline has not been taught
# --------------------------------------------------------------------------- #

def _leftovers(src: _Sources, add: Add) -> None:
    """Every node the outline did not place, under a heading of its own.

    Two kinds arrive here. A canon namespace this outline has not been taught —
    added to §6 after this file was written — gets its own section, filed by the
    wave it is minted at. And a node whose prefix §6 does not own belongs to no
    registry at all, so walking the namespaces would leave it off the page
    entirely; it is printed under `Elsewhere`, and the heading is the report.
    """
    for prefix in canon.NAMESPACES:
        if not src.unclaimed(prefix):
            continue
        add(_part_for(prefix), _section_for(src, prefix, _part_for(prefix)))

    stray = [node for node in src.store.nodes() if node.cid not in src.claimed]
    if not stray:
        return
    src.claim(stray)
    add(
        "elsewhere",
        Section(
            id="unnamespaced",
            title=f"Ids in no namespace ({len(stray)})",
            part="elsewhere",
            entries=tuple(_entry(node, src) for node in stray),
        ),
    )


def _part_for(prefix: str) -> str:
    if prefix in PART_BY_PREFIX:
        return PART_BY_PREFIX[prefix]
    namespace = canon.NAMESPACES.get(prefix)
    return PART_BY_WAVE.get(namespace.wave, "elsewhere") if namespace else "elsewhere"


# --------------------------------------------------------------------------- #
# Sections and entries
# --------------------------------------------------------------------------- #

def _section_for(
    src: _Sources,
    prefix: str,
    part: str,
    *,
    lead: tuple[str, ...] = (),
    headline: str = "",
) -> Section | None:
    """One namespace, grouped under its owner where canon says it has one.

    Dispatched on the **form in the table**, never on a list of prefixes spelled
    here: canon §6 is the file that grows, and a namespace that becomes owned
    tomorrow should start reading as owned tomorrow rather than the day somebody
    remembers to update this module.
    """
    namespace = canon.NAMESPACES.get(prefix)
    owner = getattr(namespace, "owner_prefix", None) if namespace is not None else None
    if (
        namespace is not None
        and namespace.form == canon.OWNED
        and isinstance(owner, str)
        and owner in canon.NAMESPACES
    ):
        return _owned_section(src, prefix, owner, part, lead=lead, headline=headline)
    return _namespace_section(src, prefix, part, lead=lead)


def _namespace_section(
    src: _Sources,
    prefix: str,
    part: str,
    *,
    lead: tuple[str, ...] = (),
) -> Section | None:
    nodes = src.unclaimed(prefix)
    if not nodes:
        # Nothing to render, so nothing is rendered. An empty section teaches a
        # reader to skip sections — the two that are printed empty on purpose,
        # Provenance and What is not there, are printed by their own builders and
        # say why they are empty.
        return None
    src.claim(nodes)
    heading = SECTION_TITLES.get(prefix, prefix.rstrip("_"))
    return Section(
        id=prefix.rstrip("_"),
        title=f"{heading} ({len(nodes)})",
        part=part,
        lead=lead,
        entries=tuple(_entry(node, src) for node in nodes),
    )


def _owned_section(
    src: _Sources,
    prefix: str,
    owner_prefix: str,
    part: str,
    *,
    lead: tuple[str, ...] = (),
    headline: str = "",
) -> Section | None:
    """An owned namespace, grouped under the node that owns it.

    The owner is read from a field naming it where there is one, and otherwise
    from the id itself — `state_ren_oilskin` belongs to `cast_ren` by
    construction, which is the naming rule that makes a mis-assigned state
    wrong on sight. Owners come in registry order, then any owner the registry
    does not hold, then the nodes whose owner cannot be read at all. None of the
    three is dropped.
    """
    nodes = src.unclaimed(prefix)
    if not nodes:
        return None
    src.claim(nodes)
    owners = src.registry(owner_prefix)
    owner_cids = {node.cid for node in owners}
    owner_slugs = [cid[len(owner_prefix):] for cid in owner_cids]
    grouped: dict[str, list[Node]] = {}
    for node in nodes:
        owner = _owner_of(node, owner_prefix, owner_cids, owner_slugs) or ""
        grouped.setdefault(owner, []).append(node)

    entries: list[Entry] = []
    order = [node.cid for node in owners if node.cid in grouped]
    order.extend(sorted(cid for cid in grouped if cid and cid not in order))
    for owner_cid in order:
        members = grouped[owner_cid]
        entries.append(
            Entry(
                title=f"{src.text(owner_cid)} ({len(members)})",
                kind="group",
                cid=owner_cid,
            )
        )
        entries.extend(_entry(node, src, title_suffix=_headline(node, headline, src)) for node in members)
    loose = grouped.get("", [])
    if loose:
        entries.append(
            Entry(
                title=f"No owner this layer could read ({len(loose)})",
                kind="group",
                text="The id names no owner the store declares. Printed as written.",
            )
        )
        entries.extend(_entry(node, src, title_suffix=_headline(node, headline, src)) for node in loose)

    heading = SECTION_TITLES.get(prefix, prefix.rstrip("_"))
    return Section(
        id=prefix.rstrip("_"),
        title=f"{heading} ({len(nodes)})",
        part=part,
        lead=lead,
        entries=tuple(entries),
    )


def _owner_of(
    node: Node,
    owner_prefix: str,
    owner_cids: set[str],
    owner_slugs: Sequence[str],
) -> str | None:
    """Which node owns this one — read from the id first, then from a field.

    The id first because that is the guarantee: `state_ren_oilskin` belongs to
    `cast_ren` by construction, which is the naming rule that makes a
    mis-assigned state wrong on sight. A field is consulted only when the id
    cannot be read, and then only where it names an owner the store actually
    declares — a bare prefix match would read the *key* `cast_id` as an owner
    called `id`.
    """
    named = _declared_owner(node, owner_slugs)
    if named is not None:
        return named
    parsed = canon.parse(node.cid, owner_slugs=owner_slugs)
    if parsed is not None and parsed.owner_slug:
        return owner_prefix + parsed.owner_slug
    fields = node.fields if isinstance(node.fields, dict) else {}
    for _, text in iter_strings(fields):
        if text in owner_cids:
            return text
    return None


def _declared_owner(node: Node, owner_slugs: Sequence[str] = ()) -> str | None:
    """The whole owner id the cid carries, where the grammar spells one out.

    An owned *sequence* carries its parent entire — `frame_scene_0002_0001` —
    so the parent can be named without knowing which of the owned forms this is.
    Read through `canon.parse` rather than by splitting the string here, and read
    defensively: canon §6 is the one file in the system that grows, and a wiki
    that crashed on a namespace form it had not met would take the whole render
    down over a heading.
    """
    parsed = canon.parse(node.cid, owner_slugs=owner_slugs)
    named = getattr(parsed, "owner_cid", None) if parsed is not None else None
    return named if isinstance(named, str) and named else None


def _headline(node: Node, key: str, src: _Sources) -> str:
    """The one field worth repeating in the title, where the section names one.

    A state is named for the moment that caused it, so the cause belongs beside
    the name rather than at the bottom of a wardrobe. The field is still printed
    in full below, in the place the agent wrote it: this repeats, it does not
    move.
    """
    if not key:
        return ""
    fields = node.fields if isinstance(node.fields, dict) else {}
    value = fields.get(key)
    if not isinstance(value, str) or not value.strip():
        return ""
    return canon.rehydrate(value, src.deliver)


def _entry(
    node: Node,
    src: _Sources,
    *,
    extra: str = "",
    skip: Iterable[str] = (),
    title_suffix: str = "",
) -> Entry:
    """One node as one entry: its display handle, then everything it holds.

    A node with no display field keeps its `cid` as the title. The slug was cut
    from the name at declaration, so it reads as one — and inventing a prettier
    title from it would be this layer authoring the entity's name.
    """
    return Entry(
        title=_title(node, suffix=title_suffix),
        text=_node_text(node, src, extra=extra, skip=skip),
        kind="node",
        cid=node.cid,
    )


def _title(node: Node, *, suffix: str = "") -> str:
    shown = display_text(node)
    title = shown if shown else node.cid
    if suffix:
        # A middle dot rather than a dash: a display name is quite likely to
        # contain a dash of its own, and two dashes in one heading read as one
        # name rather than as a name and a note about it.
        title = f"{title} · {suffix}"
    if node.stale:
        # Reported on the page for the same reason it is reported at a gate: a
        # flag nobody sees is a flag nobody acts on.
        title = f"{title} · stale"
    return title


def _title_field(node: Node) -> str | None:
    """Which field supplied the title, so the body does not repeat it.

    Walks the same tuple `display_text` reads, so the two can never disagree
    about which field became the heading.
    """
    fields = node.fields if isinstance(node.fields, dict) else {}
    for key in DISPLAY_FIELDS:
        value = fields.get(key)
        if isinstance(value, str) and value.strip():
            return key
    return None


def _node_text(
    node: Node,
    src: _Sources,
    *,
    extra: str = "",
    skip: Iterable[str] = (),
) -> str:
    fields = node.fields if isinstance(node.fields, dict) else {}
    omit = set(skip)
    title_field = _title_field(node)
    if title_field is not None:
        omit.add(title_field)
    rendered = " | ".join(
        f"{key}: {_flatten(value, src.deliver)}"
        for key, value in fields.items()
        if key not in omit
    )
    body = canon.rehydrate(node.body, src.deliver)
    # `cid` last: a reader who needs the handle wants it to hand, and a reader
    # who does not wants it out of the way.
    tail = f"[{node.cid}]"
    return "\n".join(part for part in (rendered, extra, body, tail) if part)


# --------------------------------------------------------------------------- #
# Values
# --------------------------------------------------------------------------- #

def _flatten(value: Any, deliver: Resolver) -> str:
    """A stored value as one line of display text, ids rehydrated.

    Flat rather than structured because the PDF has no structure to put it in.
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
        return ", ".join(_flatten(item, deliver) for item in value)
    if isinstance(value, dict):
        return "; ".join(f"{key}={_flatten(item, deliver)}" for key, item in value.items())
    return str(value)
