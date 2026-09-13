"""Rehydration — the join that turns a pointer back into text, at render time.

Constraint 3 is read full, write pointer: agents are handed registries whole and
write `cid`s, and this is the layer that substitutes the text back. It is a
**join**, never a migration. Nothing here writes a rehydrated string into the
store. The store keeps pointers and the views resolve them, which is what makes a
rename one row rather than a rewrite of forty stored bodies, and what keeps the
graph re-renderable after every later edit.

Three rules carry the module, and all three are about what it refuses to do.

**An id that resolves to nothing stays visible.** `canon.rehydrate` leaves the
raw token exactly as written wherever the resolver returns None. That token is
the only signal a reader ever gets that a node was dropped or never declared, so
guessing at it — or removing it, or bracketing it — would delete the evidence
along with the problem.

**Reference and delivery are different questions about the same id.** An id
mentioned in a summary is a *reference* and rehydrates to a name; a `dlg_` id
placed in a frame is a *delivery* and rehydrates to the line the source actually
carries. `DELIVERY` is the fuller join rather than a different one — entities
still resolve to names under it — so a caller with prose that mixes the two wants
`DELIVERY`, and `REFERENCE` is for the caller that wants a dialogue id to stay a
dialogue id.

**A node with no display text resolves to nothing.** Its slug is derived from its
name and reads as one, so leaving `cast_ren` visible is legible; inventing "Ren"
by title-casing the slug would be this layer authoring display prose, which is
the same act as correcting an id one line further on.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from storyatom import canon
from storyatom.store.db import Node, Store

__all__ = [
    "AUTHORED_MARK",
    "AUTHORED_PREFIXES",
    "DELIVERED_PREFIXES",
    "DELIVERY",
    "DISPLAY_FIELDS",
    "GRAPH_FORMAT",
    "LINE_FIELDS",
    "REFERENCE",
    "build_resolver",
    "display_text",
    "rehydrate_graph",
    "rehydrate_value",
]

REFERENCE = "reference"
DELIVERY = "delivery"

# The keys the agent notes actually emit a display handle under: `name` on every
# named entity, `label` on an `xtr_` or a `crd_`, `title` where a lens titles its
# reading. Read in order, first non-empty string wins. This is a display
# convention and not a schema — a node that carries none of them resolves to
# nothing and keeps its id in the text.
DISPLAY_FIELDS: tuple[str, ...] = ("name", "label", "title")

# `dialogue_agent` emits the words under `line`; `dlgx_agent` emits them under
# `text`. Two agents, two field names, and the resolver has to answer to both or
# every authored line stays a bare `dlgx_chr_0031_0001` token in every view.
# Read in order, first non-empty wins. Delivery substitutes the words and nothing
# else: a line is not a summary of a line.
LINE_FIELDS: tuple[str, ...] = ("line", "text")

# The two namespaces whose ids are *delivered* rather than referred to. `dlgx_`
# rides with `dlg_` because an authored line is still a line; keeping it a
# separate namespace is what lets a STRICT run be checked by reading whether a
# namespace that should be empty is empty.
DELIVERED_PREFIXES: tuple[str, ...] = ("spk_", "dlgx_")

# The subset of those that were **authored** rather than extracted. The package
# layer may not flatten `dlgx_` into `dlg_`: collapse them and a STRICT run can
# no longer be checked by reading whether a namespace that should be empty is
# empty, and a coverage read counts authored lines as source coverage. `dlg_`
# never matches inside `dlgx_chr_0031_0001` because the prefix carries its trailing
# underscore, so the id side is already safe — this keeps the distinction in the
# TEXT the resolver returns, which is the half the id side cannot cover.
AUTHORED_PREFIXES: tuple[str, ...] = ("dlgx_",)

# How an authored line is marked in a rendered view. A marker rather than a
# rewrite: the words are the agent's, verbatim, and only their frame says who
# wrote them.
AUTHORED_MARK = "†"   # dagger

GRAPH_FORMAT = "storyatom.graph/v1.5"


def display_text(node: Node, *, mode: str = REFERENCE) -> str | None:
    """The text this node displays as, or None where it has none to display.

    Returned **verbatim**, unstripped and unaltered. A display name with a
    trailing space is the name the agent wrote, and tidying it here would be the
    normalising of spelling that constraint 1 forbids one function further down.
    """
    if mode not in (REFERENCE, DELIVERY):
        raise ValueError(f"unknown rehydration mode {mode!r}; it is {REFERENCE} or {DELIVERY}")
    fields = node.fields if isinstance(node.fields, dict) else {}
    if mode == DELIVERY and node.cid.startswith(DELIVERED_PREFIXES):
        # A dialogue node with no line has nothing to deliver, and falling back
        # to a name here would put a speaker's name where their words belong.
        line = _first_text(fields, LINE_FIELDS)
        if line is not None and node.cid.startswith(AUTHORED_PREFIXES):
            # Never the same shape as a `dlg_`. An authored line stays legible as
            # authored in every rendered view, because that legibility is the
            # entire reason the second namespace exists. The words themselves are
            # untouched — the mark sits beside them, not inside them.
            return f"{AUTHORED_MARK}{line}"
        return line
    return _first_text(fields, DISPLAY_FIELDS)


def _first_text(fields: dict, keys: tuple[str, ...]) -> str | None:
    for key in keys:
        value = fields.get(key)
        if isinstance(value, str) and value.strip():
            return value
    return None


def build_resolver(store: Store, *, mode: str = REFERENCE) -> Callable[[str], str | None]:
    """`cid` -> display text, consulting `cid_history`. None where it is unknown.

    Prose written against `cast_ren` before somebody renamed her still says
    `cast_ren`, and it is never rewritten — canon §1 keeps the guid and appends
    the old handle to `cid_history` instead. So the resolver answers to every
    handle a node has ever had, and the rename costs one row rather than a sweep
    over every body in the store.

    The index is read **once**, at build time. A render pass that re-queried per
    token would resolve the top of a document against one state of the store and
    the bottom against another, and produce a page that never existed. It also
    means the resolver never touches the store again, which is half of why
    rehydration cannot mutate it.

    `mode` is keyword-only and defaults to the contract's single-argument call.
    """
    live: dict[str, list[str | None]] = {}
    claims: dict[str, list[str | None]] = {}

    for node in store.nodes():
        text = display_text(node, mode=mode)
        # Present with a None value: the cid is known, and known-with-no-text is
        # not the same fact as unknown even though both leave the token visible.
        live.setdefault(node.cid, []).append(text)
        for handle in node.cid_history:
            if handle == node.cid:
                continue
            claims.setdefault(handle, []).append(text)

    def one(texts: list[str | None]) -> str | None:
        """One display text, or none where more than one node answers to the handle.

        Two answers to a question that has one, so it has none — the rule the
        retired handles already ran under, applied to the live ones too now that
        identity is (project, cid, scope). An **unscoped** package holds a
        comic's `scene_0001` and a feature's at once, and rehydrating the token
        to whichever the walk reached last would put one medium's words on the
        other's page with nothing to say so. The id stays visible instead, which
        is the report. A scoped package never lands here: `ScopedStore` hands
        over one medium plus the shared spine, and at most one of those declares
        any given handle.
        """
        return texts[0] if len(texts) == 1 else None

    current: dict[str, str | None] = {handle: one(texts) for handle, texts in live.items()}
    retired: dict[str, str | None] = {
        # A handle two nodes both claim resolves to nothing. Picking one would be
        # this layer deciding which rename a reader meant, and the id staying
        # visible is the report.
        handle: one(texts)
        for handle, texts in claims.items()
    }

    def resolve(cid: str) -> str | None:
        if not isinstance(cid, str) or not cid:
            return None
        if cid in current:
            return current[cid]
        return retired.get(cid)

    return resolve


def rehydrate_value(value: Any, resolver: Callable[[str], str | None]) -> Any:
    """Rehydrate every string inside a decoded JSON value, keeping its shape.

    Dict **keys** are left alone. A key is a handle — `states: {state_ren_dry:
    …}` — and two handles can share a display name, so rehydrating keys would
    silently collapse two entries into one. Losing an entry to make a page read
    better is exactly the trade this pipeline does not make.
    """
    if isinstance(value, str):
        return canon.rehydrate(value, resolver)
    if isinstance(value, dict):
        return {key: rehydrate_value(item, resolver) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [rehydrate_value(item, resolver) for item in value]
    return value


def rehydrate_graph(store: Store) -> dict:
    """The whole store as one document: every node verbatim, and the join beside it.

    Both halves are present on purpose. `fields` and `body` are what the agent
    wrote, down to a malformed cid; `rehydrated` is the same text with every id
    resolved. A reader gets prose, a machine gets pointers, and neither is
    reconstructed from the other — which is what stops the rendered view from
    quietly becoming the record.

    The join runs in `DELIVERY` mode because a body can carry both kinds of id at
    once: a frame naming `cast_ren` and delivering `dlg_0042` wants a name in one
    position and the line in the other, and delivery is the only resolver that
    gets both right in a single pass.

    `unresolved` lists every id the join could not answer for, sorted. It reports
    and repairs nothing — `store.query.dangling` says where each one was written.

    No timestamp, deliberately: two runs over one store produce identical bytes,
    so a diff between two graph files is a diff in the graph.
    """
    reference = build_resolver(store)
    delivery = build_resolver(store, mode=DELIVERY)
    unresolved: set[str] = set()

    def watched(resolver: Callable[[str], str | None]) -> Callable[[str], str | None]:
        def resolve(cid: str) -> str | None:
            text = resolver(cid)
            if text is None:
                unresolved.add(cid)
            return text

        return resolve

    joined = watched(delivery)

    from storyatom.contracts.graph_authority import is_legacy_record
    nodes: list[dict] = []
    by_type: dict[str, int] = {}
    for node in store.nodes():
        if is_legacy_record(node.cid):
            continue
        by_type[node.type] = by_type.get(node.type, 0) + 1
        nodes.append(
            {
                "guid": node.guid,
                "cid": node.cid,
                "type": node.type,
                "wave": node.wave,
                "scope": node.scope,
                "authored_by": node.authored_by,
                "run": node.run,
                "version": node.version,
                "fields": node.fields,
                "body": node.body,
                "locked": list(node.locked),
                "stale": node.stale,
                "stale_reason": node.stale_reason,
                "cid_history": list(node.cid_history),
                "tags": [
                    {"namespace": namespace, "value": value}
                    for namespace, value in store.tags_for(node.cid)
                ],
                "display": reference(node.cid),
                "rehydrated": {
                    "fields": rehydrate_value(node.fields, joined),
                    "body": canon.rehydrate(node.body, joined),
                },
            }
        )

    edges = [
        {
            "id": edge.id,
            "from_cid": edge.from_cid,
            "to_cid": edge.to_cid,
            "type": edge.type,
            "evidence": edge.evidence,
            "span_from": edge.span_from,
            "span_to": edge.span_to,
            "authored_by": edge.authored_by,
            "run": edge.run,
            "rehydrated": {"evidence": canon.rehydrate(edge.evidence, joined)},
        }
        for edge in store.edges()
        if not is_legacy_record(edge.from_cid) and not is_legacy_record(edge.to_cid)
    ]

    return {
        "format": GRAPH_FORMAT,
        "graph_contract": "storyatom.graph/v2",
        "project": store.project,
        "counts": {"nodes": len(nodes), "edges": len(edges), "by_type": by_type},
        "nodes": nodes,
        "edges": edges,
        "unresolved": sorted(cid for cid in unresolved if not is_legacy_record(cid)),
        # Preserve known authoring blockers in graph-only cloud handoffs too.
        # These are execution findings, never story nodes or coverage claims.
        "unfinished_authoring_calls": [
            {**{key: call[key] for key in ('agent', 'wave', 'scope', 'target', 'status')},
             **({'blocking_problems': call['blocking_problems']} if call.get('blocking_problems') else {})}
            for call in store.unfinished_authoring_calls(scope=getattr(store, 'scope', None))
        ],
    }
