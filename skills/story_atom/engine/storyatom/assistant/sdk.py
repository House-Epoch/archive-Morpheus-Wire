"""The four tools, and the line between the three that read and the one that writes.

`search` · `grep` · `link` · `edit`. The split between the first two is not
redundancy. `search` answers *which node is this* and answers it **by structure**,
which is exact — a type, a wave, a tag, a field that contains `fac_wall_keepers`
is a query with a definite answer. `grep` answers *where does this appear* and
answers it **by text**, which is fuzzy and returns whatever happens to share a
word. The store is typed, so most requests resolve by lookup and never need text
matching at all, and an assistant that greps first is guessing where it could
have known — a guess that returns three plausible hits looks exactly like an
answer. `link` walks `edges`, which is what makes blast radius computable rather
than estimated.

`edit` takes **one field on one node per call**, and the type check on `field` is
the enforcement rather than the docstring. A patch touching four fields is four
rows in `patches`, four before/after pairs, and four things a person can reverse
independently; bundling them saves one call and costs the audit trail.

**The assistant proposes and shows. It does not apply and report.** Not because
writes are dangerous — because ambiguity is the normal condition of the input.
*"The harbour is too warm"* resolves honestly to a `vis_` palette, an `aes_`
register, a `loc_` description or forty wave-7 atmosphere patches, and the
sentence does not distinguish them. The characteristic failure looks exactly like
competence: pick one reading, apply it, report success, and the person never
learns the other three were equally available readings of their own sentence. So
:class:`PatchSet` carries ``alternatives`` — every other honest reading — beside
``patches``, with the blast radius attached and a stated recommendation. Never
silently choose.

Two things this module refuses to do, and both are refusals of authorship:

- **It mints no id in any namespace.** Every prefix belongs to a lens. If a node
  needs to exist that does not, the answer is a scoped re-run of the agent that
  owns the prefix, and :meth:`AssistantSDK.propose` says so rather than authoring
  anything. `canon.owner_of` supplies the name.
- **It states no value it was not given.** A proposal resolves *targets*. Where
  the request names a node but no value, the patch carries :data:`UNRESOLVED` and
  :meth:`AssistantSDK.apply` refuses to write it. Reading a value out of an
  English sentence would be code deciding what somebody meant.

:meth:`AssistantSDK.apply` locks every field it writes, because a human-authored
field must survive a re-run — a re-running agent reads a locked field as given
and writes around it. Without that the edit is theatre: patch a node, re-run its
wave, and the edit is gone. It then marks the dependents stale and stops, which
is the one mechanical act allowed on the graph's shape because it moves and
reports rather than judging. Nothing is re-run unasked.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field as dataclass_field
from typing import Any

from storyatom import canon
from storyatom.intake.grid import Grid
from storyatom.intake.span import Span
from storyatom.store.db import (
    ANY_SCOPE,
    Edge,
    Node,
    Patch,
    Scope,
    Store,
    iter_strings,
)
from storyatom.store.query import Impact, blast_radius
from storyatom.store.stale import mark_stale

__all__ = [
    "ABSENT",
    "ASSISTANT_AUTHOR",
    "AssistantSDK",
    "DIRECTIONS",
    "GrepHit",
    "PatchSet",
    "ProposedPatch",
    "RESOLUTION_ORDER",
    "STOPWORDS",
    "UNRESOLVED",
    "content_words",
]

# The assistant is an agent and signs as one. An unattributed edit did not come
# from a person, and writing `human:` over it would put a name in the audit trail
# that nobody said. It also means an unattributed edit cannot touch a locked
# field, which is the correct refusal rather than an inconvenience.
ASSISTANT_AUTHOR = "agent:assistant_agent"

DIRECTIONS: tuple[str, ...] = ("out", "in", "both")

# How a node was reached, most exact first. This ranks the *resolution*, never
# the content: an id written in the request is an exact address, a slug match is
# structural, a field-name match is structural about the field, and a text match
# is whatever happened to share a word. The contract requires a recommendation —
# "says which it would pick" — and this is the rule it is made by, stated rather
# than felt. Nothing outside the recommended reading is dropped; it all goes to
# `alternatives`.
RESOLUTION_ORDER: tuple[str, ...] = ("id", "name", "field", "text")

# Query-side only. These words are dropped from a *request* before it is matched
# against the store; nothing stored is ever filtered on them.
STOPWORDS: frozenset[str] = frozenset({
    "the", "and", "but", "for", "with", "from", "into", "onto", "about", "than",
    "then", "there", "their", "them", "they", "she", "her", "his", "him", "you",
    "your", "our", "its", "this", "that", "these", "those", "too", "very",
    "more", "less", "not", "should", "would", "could", "make", "made", "makes",
    "change", "changed", "changes", "set", "put", "are", "was", "were", "been",
    "being", "has", "had", "have", "can", "may", "might", "must", "just",
    "only", "also", "much", "many", "feel", "feels", "read", "reads", "look",
    "looks", "seem", "seems", "want", "wants", "need", "needs", "please",
})

_WORD = re.compile(r"[a-z0-9]+")


class _Sentinel:
    """A value that is not a value. `None` cannot say either of these things.

    An agent may legitimately store `null`, so "the field is not on this node"
    and "the request states no value" both need to be distinguishable from it.
    """

    __slots__ = ("_name",)

    def __init__(self, name: str) -> None:
        self._name = name

    def __repr__(self) -> str:
        return self._name


#: The field is not on the node. `before` carries this where a proposal names a
#: field the node does not have — which is information, not an error.
ABSENT = _Sentinel("<absent>")

#: The request named a target and no value. `apply` refuses to write it.
UNRESOLVED = _Sentinel("<unresolved>")


def content_words(text: str) -> list[str]:
    """The words of a request worth matching on, in order, deduped.

    Lowercase, three characters or more, stopwords dropped. This shapes a
    *query*; it never touches anything stored.
    """
    seen: list[str] = []
    for word in _WORD.findall((text or "").lower()):
        if len(word) < 3 or word in STOPWORDS or word in seen:
            continue
        seen.append(word)
    return seen


@dataclass(frozen=True)
class GrepHit:
    """One text match, carrying the coordinate of whichever substrate it is in.

    There are two coordinate systems and a hit points into the one it lives in.
    A hit in the normalized source carries a real :class:`Span` — row and column,
    addressable because the source is fixed-width. A hit inside a node carries
    the node's `cid` and the dotted path to the field, which is that node's
    address in the graph. Inventing a row range for a stored field would be
    guessing where the claim sits in the source.
    """

    where: str          # "source" | "field" | "body"
    cid: str | None     # None for a source hit
    detail: str         # dotted path to the field, the file for a source hit
    text: str           # the row or the field value, verbatim
    start: int
    end: int
    span: Span | None = None

    @property
    def match(self) -> str:
        return self.text[self.start:self.end]


@dataclass
class ProposedPatch:
    """One `{node, field, before, after}` with the reading that produced it.

    `why` is not decoration. A proposal that names four nodes is only reviewable
    if each one says how it was reached, because the person is choosing between
    readings of their own sentence and the readings are what differ.
    """

    cid: str
    field: str
    before: Any
    after: Any
    why: str
    # Which medium's node this reading landed on. Carried rather than re-resolved
    # at apply time because identity is (project, cid, scope): a proposal that
    # said `scene_0001` and a write that looked `scene_0001` up again are only
    # the same node in a project holding one medium.
    scope: str | None = None


@dataclass
class PatchSet:
    """A proposal, and every other honest reading of the same request.

    `patches` is the recommended reading. `alternatives` is everything else that
    resolved — never dropped, because the whole failure this guards against is a
    confident resolution the person never learns was a choice.
    """

    request: str
    patches: list[ProposedPatch] = dataclass_field(default_factory=list)
    alternatives: list[ProposedPatch] = dataclass_field(default_factory=list)
    blast_radius: list[Impact] = dataclass_field(default_factory=list)
    recommendation: str = ""

    def render(self) -> str:
        """The proposal as a person reads it before approving."""
        lines = [f"# Proposal — {self.request}", ""]
        lines.append("## Would write" if self.patches else "## Would write nothing")
        for patch in self.patches:
            lines.append(f"- `{patch.cid}` · `{patch.field}`")
            lines.append(f"  - before: {patch.before!r}")
            lines.append(f"  - after:  {patch.after!r}")
            lines.append(f"  - why: {patch.why}")
        if self.alternatives:
            lines += ["", "## Other honest readings of the same sentence"]
            for patch in self.alternatives:
                lines.append(f"- `{patch.cid}` · `{patch.field}` — {patch.why}")
        if self.blast_radius:
            lines += ["", "## What a write here reaches"]
            for impact in self.blast_radius:
                hops = "hop" if impact.hops == 1 else "hops"
                lines.append(
                    f"- `{impact.cid}` — {impact.verdict}, {impact.hops} {hops} "
                    f"via {impact.edge_type}"
                )
        lines += ["", "## Recommendation", self.recommendation]
        return "\n".join(lines)


@dataclass(frozen=True)
class _Reading:
    """A candidate `(scope, cid, field)` and how it was arrived at."""

    kind: str
    cid: str
    field: str
    why: str
    scope: str | None = None


class AssistantSDK:
    """The control surface over one project's store.

    `grid` is optional and only `grep(source=True)` needs it; without one the
    normalized source is not searched and :attr:`has_source` says so, rather than
    an empty result implying the source was read and held nothing.

    `author` signs every write. It defaults to the assistant rather than to a
    person, so an edit nobody approved cannot touch a locked field.
    """

    def __init__(
        self,
        store: Store,
        *,
        grid: Grid | None = None,
        run: str = "",
        author: str = ASSISTANT_AUTHOR,
    ) -> None:
        self.store = store
        self.grid = grid
        self.run = run
        self.author = author

    @property
    def has_source(self) -> bool:
        """Whether the normalized source is available to `grep`."""
        return self.grid is not None and bool(self.grid.rows)

    # ------------------------------------------------------------------ #
    # search — structured. Try this first, always.
    # ------------------------------------------------------------------ #

    def search(
        self,
        *,
        cid: str | None = None,
        prefix: str | None = None,
        type: str | None = None,      # noqa: A002 - the contract names it `type`
        wave: str | None = None,
        tag: str | None = None,
        member_of: str | None = None,
        scope: str | None = None,
    ) -> list[Node]:
        """Structured lookup. Every filter given is required; nothing is inferred.

        `cid` resolves through `cid_history`, so a handle a rename retired still
        finds its node. `tag` is written `namespace/value` — `tier/extra` — or as
        a bare `namespace` to match any value in it.

        **A cid two media hold comes back twice.** Identity is (project, cid,
        scope), so `scene_0001` in a project holding a comic and a feature is two
        nodes — and this returns a list, which is somewhere both of them fit.
        Showing the person both is the honest answer to a question that has two;
        `scope="comic"` is how they ask the one they meant, and it reads that
        medium plus the shared spine, the same way a payload does.

        `member_of` is membership as the graph actually expresses it, three ways
        and no others: an edge pointing at the target, a **field** on the
        candidate carrying the target's id, and an owner-scoped child of it —
        `state_ren_oilskin` belongs to `cast_ren` by construction. Prose bodies
        are deliberately excluded: a node that merely mentions a faction in a
        sentence is a `grep` result, and folding that in here would make the
        structured tool fuzzy, which is the one thing it is for.
        """
        if cid is not None:
            candidates = self.store.nodes_at(cid)
        elif prefix is not None or type is not None or wave is not None:
            candidates = self.store.nodes(type=type, wave=wave, prefix=prefix)
        else:
            candidates = self.store.nodes()

        if scope is not None:
            # This medium plus the shared spine — `query.registry`'s reading, so
            # a scoped search and a scoped payload see the same graph.
            candidates = [n for n in candidates if n.scope is None or n.scope == scope]

        if cid is not None:
            candidates = [
                node for node in candidates
                if (prefix is None or node.cid.startswith(prefix))
                and (type is None or node.type == type)
                and (wave is None or node.wave == wave)
            ]

        if tag is not None:
            allowed = self._cids_for_tag(tag)
            candidates = [node for node in candidates if allowed & set(node.handles)]

        if member_of is not None:
            allowed = self._members_of(member_of)
            candidates = [node for node in candidates if node.cid in allowed]

        return sorted(candidates, key=lambda node: node.cid)

    def _cids_for_tag(self, tag: str) -> set[str]:
        namespace, sep, value = tag.partition("/")
        namespace = namespace.strip()
        value = value.strip()
        if sep and value:
            return set(self.store.cids_with_tag(namespace, value))
        # Namespace only. There is no store query for "any value in this
        # namespace", so the tags are read per node — correct, and slow in a way
        # that a project-sized store does not notice.
        return {
            node.cid
            for node in self.store.nodes()
            if any(ns == namespace for ns, _ in self.store.tags_for(node.cid))
        }

    def _members_of(self, target: str) -> set[str]:
        # Every handle across every medium holding the id, not one medium's. The
        # three cid-keyed tables carry no scope, so membership is a question
        # about the handle; narrowing it here would drop members the graph does
        # not know are anyone else's.
        handles = {h for node in self.store.nodes_at(target) for h in node.handles} or {target}
        members = {edge.from_cid for edge in self.store.edges_to(target)}

        for candidate in self.store.nodes():
            for _, text in iter_strings(candidate.fields):
                if any(found in handles for _, _, found in canon.find_cids(text)):
                    members.add(candidate.cid)
                    break

        members.update(self._owned_children(handles))
        members.discard(target)
        return members

    def _owned_children(self, handles: set[str]) -> set[str]:
        """Owner-scoped children of any handle the target answers to.

        The owner is carried in the child's own id, so the child is found by
        construction rather than by an edge somebody remembered to write. The
        real owner slugs are handed to `canon.parse` so a two-word parent —
        `cast_ren_smith` — splits at the right underscore instead of reading as
        `ren`.

        The comparison is on `owner_cid` rather than on the raw segment, because
        the two owned forms write that segment differently: `state_ren_oilskin`
        carries the parent's slug alone and `mov_chr_0114_0002` carries the whole
        parent id. `parse` resolves both to the same answer, which is the point
        of the field — matching on the segment would find the states of a
        `cast_` and miss the motions of a `chr_`.
        """
        children: set[str] = set()
        for handle in handles:
            owner_ns = canon.namespace_for(handle)
            if owner_ns is None:
                continue
            if not handle[len(owner_ns.prefix):]:
                continue
            slugs = [
                other.cid[len(owner_ns.prefix):]
                for other in self.store.nodes(prefix=owner_ns.prefix)
            ]
            for child_ns in canon.NAMESPACES.values():
                if child_ns.owner_prefix != owner_ns.prefix:
                    continue
                for child in self.store.nodes(prefix=child_ns.prefix):
                    parsed = canon.parse(child.cid, owner_slugs=slugs)
                    if parsed is not None and parsed.owner_cid == handle:
                        children.add(child.cid)
        return children

    # ------------------------------------------------------------------ #
    # grep — text, and it returns coordinates
    # ------------------------------------------------------------------ #

    def grep(
        self,
        pattern: str,
        *,
        bodies: bool = True,
        fields: bool = True,
        source: bool = True,
        regex: bool = True,
        ignore_case: bool = True,
    ) -> list[GrepHit]:
        """Full text over node bodies, prose fields and the normalized source.

        `regex=False` takes the pattern literally, which is the answer for a
        request full of punctuation. A pattern that will not compile raises and
        names that flag — falling back to a literal search silently would run a
        different query from the one that was asked for.
        """
        matcher = self._compile(pattern, regex=regex, ignore_case=ignore_case)
        hits: list[GrepHit] = []

        if fields or bodies:
            for node in self.store.nodes():
                if fields:
                    for path, text in iter_strings(node.fields):
                        hits.extend(
                            GrepHit("field", node.cid, path, text, m.start(), m.end())
                            for m in matcher.finditer(text)
                        )
                if bodies and node.body:
                    hits.extend(
                        GrepHit("body", node.cid, "", node.body, m.start(), m.end())
                        for m in matcher.finditer(node.body)
                    )

        if source and self.grid is not None:
            for row in self.grid.rows:
                for m in matcher.finditer(row.text):
                    # Columns are 1-based and inclusive at both ends, so a match
                    # at index 3..37 is c04-c37 — the same arithmetic
                    # `Grid.text_at` reads back.
                    hits.append(
                        GrepHit(
                            "source", None, row.file, row.text, m.start(), m.end(),
                            Span(row.r, m.start() + 1, row.r, m.end()),
                        )
                    )
        return hits

    @staticmethod
    def _compile(pattern: str, *, regex: bool, ignore_case: bool) -> re.Pattern[str]:
        flags = re.IGNORECASE if ignore_case else 0
        body = pattern if regex else re.escape(pattern)
        try:
            return re.compile(body, flags)
        except re.error as exc:
            raise ValueError(
                f"{pattern!r} is not a regular expression ({exc}); pass regex=False "
                f"to search for it literally"
            ) from exc

    # ------------------------------------------------------------------ #
    # link — the edges, which is what makes blast radius a query
    # ------------------------------------------------------------------ #

    def link(self, cid: str, *, direction: str = "both", hops: int = 1) -> list[Edge]:
        """What points at this, what this points at, out to `hops`.

        Deduped by edge id and returned nearest-hop first. The walk follows
        whichever direction was asked for at every hop rather than only the
        first, because "what does this reach" and "what reaches this" are two
        different questions and mixing them mid-walk answers neither.
        """
        if direction not in DIRECTIONS:
            raise ValueError(
                f"{direction!r} is not a direction; use one of {', '.join(DIRECTIONS)}"
            )
        found: list[Edge] = []
        seen_edges: set[int] = set()
        seen_nodes = {cid}
        frontier = [cid]

        for _ in range(max(0, hops)):
            arrivals: list[str] = []
            for target in frontier:
                edges: list[Edge] = []
                if direction in ("out", "both"):
                    edges.extend(self.store.edges_from(target))
                if direction in ("in", "both"):
                    edges.extend(self.store.edges_to(target))
                for edge in edges:
                    if edge.id in seen_edges:
                        continue
                    seen_edges.add(edge.id)
                    found.append(edge)
                    for end in (edge.from_cid, edge.to_cid):
                        if end not in seen_nodes:
                            seen_nodes.add(end)
                            arrivals.append(end)
            if not arrivals:
                break
            frontier = arrivals
        return found

    def impact(
        self, cid: str, *, max_hops: int = 4, scope: Scope = ANY_SCOPE
    ) -> list[Impact]:
        """The blast radius, classified per hop.

        Additive to the contract's four tools and not a fifth one: it is `link`'s
        walk with the store's own verdict attached, and `propose` needs it to
        fill `PatchSet.blast_radius` before anybody approves anything.

        `scope` only resolves the origin handle; the walk itself runs over
        `edges`, which carries no scope. See `query.blast_radius`.
        """
        return blast_radius(self.store, cid, max_hops=max_hops, scope=scope)

    # ------------------------------------------------------------------ #
    # edit — the only write
    # ------------------------------------------------------------------ #

    def edit(
        self,
        cid: str,
        field: str,
        after: Any,
        *,
        author: str | None = None,
        kind: str = "edit",
        scope: Scope = ANY_SCOPE,
    ) -> Patch:
        """One field, one node, one call.

        The rule lives in this check rather than in a comment above it. A list, a
        tuple, a dict or a comma-joined string of field names is refused, because
        the audit trail is the product: four fields is four reversible rows, and
        a caller that bundles them has bought one call with somebody's ability to
        undo half of it.

        Nothing is minted. A cid with no node raises out of the store — the
        answer to a node that should exist is a scoped re-run of the agent that
        owns its prefix, never an id from here.

        `scope` names the medium where a cid two of them hold. Left unsaid it
        raises `AmbiguousScopeError` out of the store rather than editing one of
        them, which is the point: an edit that landed on the trailer's scene
        because nobody asked is an edit the person never sees fail.
        """
        if not isinstance(cid, str) or not cid:
            raise TypeError(f"a cid is one non-empty string, got {cid!r}")
        if isinstance(field, (list, tuple, set, frozenset, dict)):
            raise TypeError(
                f"edit takes one field name, got {type(field).__name__} — "
                f"call edit once per field so each is reversible on its own"
            )
        if not isinstance(field, str) or not field:
            raise TypeError(f"a field name is one non-empty string, got {field!r}")
        if "," in field:
            raise ValueError(
                f"{field!r} names more than one field; call edit once per field so "
                f"each lands as its own patches row"
            )

        signer = self.author if author is None else author
        marker = self._patch_marker(cid)
        self.store.patch_field(
            cid, field, after, author=signer, run=self.run, kind=kind, scope=scope
        )
        written = self._patches_since(cid, marker)
        if not written:      # unreachable: patch_field always writes a row
            raise RuntimeError(f"{cid}.{field} wrote no patches row")
        return written[-1]

    # ------------------------------------------------------------------ #
    # propose / apply
    # ------------------------------------------------------------------ #

    def propose(
        self,
        request: str,
        *,
        field: str | None = None,
        after: Any = UNRESOLVED,
        max_hops: int = 4,
    ) -> PatchSet:
        """Resolve plain language to a patch set and **return** it. Writes nothing.

        `field` and `after` are additive and both default to unstated: they are
        how a caller that already knows the answer supplies it. Without them a
        proposal resolves *targets only* — the nodes and fields the sentence
        lands on, each with its `before` — and every `after` is
        :data:`UNRESOLVED`. Reading a value out of an English sentence is code
        deciding what somebody meant, and it is the one thing this module will
        not do.

        Where the request names a node and not a field, every field that node
        carries is offered. That is deliberate and it is the most valuable
        behaviour here: *"make it more emotional"* resolves to no field anywhere
        in the store, and the useful answer is a list of fields the person did
        not know existed, not "I cannot find that".
        """
        readings = self._readings(request, field)
        strongest = next(
            (kind for kind in RESOLUTION_ORDER if any(r.kind == kind for r in readings)),
            None,
        )
        patches: list[ProposedPatch] = []
        alternatives: list[ProposedPatch] = []
        for reading in readings:
            target = patches if reading.kind == strongest else alternatives
            target.append(self._proposed(reading, after))

        radius: dict[str, Impact] = {}
        for cid, scope in dict.fromkeys((p.cid, p.scope) for p in patches):
            for hit in self.impact(cid, max_hops=max_hops, scope=scope):
                standing = radius.get(hit.cid)
                if standing is None or hit.hops < standing.hops:
                    radius[hit.cid] = hit

        return PatchSet(
            request=request,
            patches=patches,
            alternatives=alternatives,
            blast_radius=sorted(radius.values(), key=lambda i: (i.hops, i.cid)),
            recommendation=self._recommendation(request, strongest, patches, alternatives),
        )

    def apply(self, patch_set: PatchSet, *, approved_by: str) -> list[Patch]:
        """Write the approved reading, lock what it wrote, mark what it reached.

        Only `patch_set.patches` is written. `alternatives` are the readings the
        person did **not** pick, and writing them would be the silent choice this
        whole shape exists to prevent.

        Every field written is locked, because a re-running agent must read a
        human decision as given and write around it. Then the dependents are
        flagged stale and the call stops: marked, never cascaded, so one
        adjective does not become two thousand calls.
        """
        unresolved = [p for p in patch_set.patches if p.after is UNRESOLVED]
        if unresolved:
            named = ", ".join(f"{p.cid}.{p.field}" for p in unresolved)
            raise ValueError(
                f"the request states no value for {named}; a proposal resolves the "
                f"node and the field, and the value is the person's to say"
            )

        author = _as_human(approved_by)
        written: list[Patch] = []
        # `(cid, scope)`, not `cid`: the proposal resolved which medium it landed
        # on and the write has to name the same one, or the comic's scene is
        # edited and the feature's is flagged stale.
        touched: list[tuple[str, str | None]] = []
        for proposed in patch_set.patches:
            marker = self._patch_marker(proposed.cid)
            self.edit(proposed.cid, proposed.field, proposed.after,
                      author=author, kind="edit", scope=proposed.scope)
            self.store.lock(proposed.cid, proposed.field, author=author, run=self.run,
                            scope=proposed.scope)
            written.extend(self._patches_since(proposed.cid, marker))
            if (proposed.cid, proposed.scope) not in touched:
                touched.append((proposed.cid, proposed.scope))

        for cid, scope in touched:
            mark_stale(
                self.store, cid,
                reason=f"{cid} was edited by {author}: {patch_set.request}",
                run=self.run,
                scope=scope,
            )
        return written

    # ---- resolution -----------------------------------------------------

    def _readings(self, request: str, field: str | None) -> list[_Reading]:
        """Every `(cid, field)` the request could land on, strongest reading kept.

        Four passes, and the order of `RESOLUTION_ORDER` is the order of
        exactness rather than of importance. A pair reached twice keeps the more
        exact reading; nothing reached at all is dropped.
        """
        tokens = content_words(request)
        found: dict[tuple[str, str], _Reading] = {}

        def offer(reading: _Reading) -> None:
            # Keyed on the scope too, so a request that writes `scene_0001` in a
            # project holding a comic and a feature offers both readings instead
            # of one of them quietly winning the dict.
            key = (reading.scope or "", reading.cid, reading.field)
            standing = found.get(key)
            if standing is None or _rank(reading.kind) < _rank(standing.kind):
                found[key] = reading

        for _, _, written in canon.find_cids(request):
            for node in self.store.nodes_at(written):
                why = f"the request writes {written}"
                if written != node.cid:
                    why += f", which {node.cid} still answers to"
                if node.scope is not None:
                    why += f" in {node.scope}"
                for name in self._fields_for(node, field, why):
                    offer(_Reading("id", node.cid, name, why, node.scope))

        for node in self.store.nodes():
            hit = self._name_match(node, tokens)
            if hit is None:
                continue
            why = f"{hit!r} matches {node.cid}; the request names the node, not the field"
            for name in self._fields_for(node, field, why):
                offer(_Reading("name", node.cid, name, why, node.scope))

        for node in self.store.nodes():
            for name in node.fields:
                if not isinstance(name, str):
                    continue
                if name.lower() in tokens:
                    why = f"{name} is a field on {node.cid}"
                    for resolved in self._fields_for(node, field or name, why):
                        offer(_Reading("field", node.cid, resolved, why, node.scope))

        for token in tokens:
            for hit in self.grep(token, source=False, regex=False):
                if hit.cid is None:
                    continue
                for node in self.store.nodes_at(hit.cid):
                    where = hit.detail or "body"
                    name = field or _top_level(hit.detail)
                    why = f"{token!r} appears in {node.cid}.{where}"
                    for resolved in self._fields_for(node, name, why):
                        offer(_Reading("text", node.cid, resolved, why, node.scope))

        return sorted(
            found.values(), key=lambda r: (_rank(r.kind), r.cid, r.scope or "", r.field)
        )

    def _fields_for(self, node: Node, field: str | None, why: str) -> list[str]:
        """Which fields a reading of this node covers.

        A named field is that field, present or not — a proposal that names a
        field the node does not carry is information rather than an error. An
        unnamed one is every field the node has plus its prose body, because the
        person named the thing and not the part of it.
        """
        if field is not None:
            return [field]
        names = [str(name) for name in node.fields]
        names.append("body")
        return names

    @staticmethod
    def _name_match(node: Node, tokens: Sequence[str]) -> str | None:
        """A request word against the segments of this node's own slug.

        The slug is the handle the minting lens derived from the source's words
        and then froze, so a token equal to one of its segments is an address.
        The node's `name` **field** is deliberately not read here: matching a
        field value is a text match, and dressing one as a structural resolution
        is how a `lane_` whose name happens to contain *harbour* ends up
        recommended over `loc_harbour`. `grep` finds it, and it is reported as
        what it is.
        """
        namespace = canon.namespace_for(node.cid)
        body = node.cid[len(namespace.prefix):] if namespace else node.cid
        parts = {part for part in body.split("_") if part}
        for token in tokens:
            if token in parts:
                return token
        return None

    def _proposed(self, reading: _Reading, after: Any) -> ProposedPatch:
        node = self.store.node(reading.cid, scope=reading.scope)
        if node is None:        # unreachable: readings come from stored nodes
            before: Any = ABSENT
        elif reading.field == "body":
            before = node.body
        else:
            before = node.fields.get(reading.field, ABSENT)
        return ProposedPatch(
            cid=reading.cid,
            field=reading.field,
            before=before,
            after=after,
            why=reading.why,
            scope=reading.scope,
        )

    def _recommendation(
        self,
        request: str,
        strongest: str | None,
        patches: list[ProposedPatch],
        alternatives: list[ProposedPatch],
    ) -> str:
        lines: list[str] = []
        if strongest is None:
            lines.append(
                f"Nothing in the store resolves {request!r}. That is not a refusal — "
                f"here is what is in it, and what each namespace's owner could be "
                f"re-run to change:"
            )
            lines.extend(_namespace_menu(self.store))
        else:
            cids = ", ".join(dict.fromkeys(patch.cid for patch in patches))
            lines.append(
                f"Recommended reading: {_KIND_PROSE[strongest]} — {cids}. It is "
                f"recommended because it is the most exact resolution the request "
                f"supports, not because it is the most likely to be wanted."
            )
        if alternatives:
            others = ", ".join(dict.fromkeys(patch.cid for patch in alternatives))
            lines.append(
                f"{len(alternatives)} other reading(s) of the same sentence, on "
                f"{others}. They are listed rather than dropped: the sentence does "
                f"not distinguish them, and choosing for you is the failure this "
                f"proposal exists to avoid."
            )
        if any(patch.after is UNRESOLVED for patch in patches):
            lines.append(
                "No value was stated, so nothing here can be applied yet. Name the "
                "field and the value you want, or pick one of the fields above."
            )
        missing = self._missing_ids(request)
        if missing:
            lines.append(
                "Written in the request and declared by no node: "
                + "; ".join(missing)
                + ". This SDK mints no id in any namespace, so a node that has to "
                "exist is a scoped re-run of the agent that owns its prefix."
            )
        return "\n".join(lines)

    def _missing_ids(self, request: str) -> list[str]:
        missing: list[str] = []
        for _, _, cid in canon.find_cids(request):
            if self.store.nodes_at(cid):
                continue
            namespace = canon.namespace_for(cid)
            owner = namespace.agent if namespace else "no agent in the roster"
            missing.append(f"{cid} ({owner} owns that prefix)")
        return missing

    # ---- patches rows ---------------------------------------------------

    def _patch_marker(self, cid: str) -> int:
        """The highest patches id already recorded against this node.

        `patch_field` returns nothing, so the row it wrote is identified by being
        newer than everything that was there before the call.
        """
        rows = self.store.patches_for(cid)
        return rows[-1].id if rows else 0

    def _patches_since(self, cid: str, marker: int) -> list[Patch]:
        return [row for row in self.store.patches_for(cid) if row.id > marker]


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #

_KIND_PROSE: dict[str, str] = {
    "id": "the request writes the id outright",
    "name": "a structured match on the node's own slug",
    "field": "a structured match on a field name",
    "text": "a text match in stored prose",
}


def _rank(kind: str) -> int:
    return RESOLUTION_ORDER.index(kind) if kind in RESOLUTION_ORDER else len(RESOLUTION_ORDER)


def _top_level(path: str) -> str:
    """The patchable field name at the head of a dotted path.

    `palette.ground` is written by patching `palette`; the store holds a field,
    not a path into one. The full path stays in the reading's `why`, so nothing
    about where the text actually sat is lost.
    """
    if not path:
        return "body"
    return path.split(".", 1)[0].split("[", 1)[0]


def _as_human(approved_by: str) -> str:
    """`patches.author` reads `human:<id>`, and an approval is a person's.

    A string that already carries a qualifier is left exactly as given, including
    an `agent:` one — which will then be refused by a locked field, correctly.
    """
    return approved_by if ":" in approved_by else f"human:{approved_by}"


def _namespace_menu(store: Store) -> list[str]:
    """What exists, and who would have to re-run to change it.

    The answer to a request that resolves to nothing is never "I cannot find
    that" — it is the list of things that could move in that direction.
    """
    lines: list[str] = []
    seen: set[str] = set()
    for node in store.nodes():
        namespace = canon.namespace_for(node.cid)
        if namespace is None or namespace.prefix in seen:
            continue
        seen.add(namespace.prefix)
        lines.append(f"- `{namespace.prefix}` — {namespace.agent}, wave {namespace.wave}")
    return lines
