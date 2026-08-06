"""Reference images as graph nodes.

An image is a source, not a prompt attachment. Attaching the file to every call
that might care about it is wrong twice over: it costs an image payload per call
regardless of whether that call has anything to do with the picture, and it only
works on a provider that can see images at all — the frames phase cannot, and it
is the phase that writes what a shot looks like.

So the picture is read **once**, by the phases that turn source into graph. Those
phases say what the image shows and which node it depicts, and the result becomes
a node like any other:

    references: [
      {id: "ref_001", asset: "mei.png", depicts: ["cast_mei"],
       kind: "cast", description: "…"}
    ]

Everything downstream then receives the reference the same way it receives
atmosphere or staging — resolved for the entity it is actually working on,
as text, on any provider. A reference for a prop never reaches a location call,
and a text-only model gets the observation without needing the pixels.
"""

from __future__ import annotations

from typing import Any

REFERENCE_KINDS = ("cast", "location", "prop", "style", "unassigned")

# An id prefix implies its kind, which is how a reference that names a node but
# not a kind still files correctly.
_PREFIX_KIND = {"cast_": "cast", "loc_": "location", "subloc_": "location", "prop_": "prop"}


def _clean(value: Any) -> str:
    return value.strip() if isinstance(value, str) and value.strip() else ""


def _asset_row(asset: Any) -> dict[str, str]:
    """One supplied image, as `{id, file}`.

    Accepts the `AssetRef` dataclass, its `asdict` form, or a bare filename, so
    the caller can hand over whatever it is already holding.
    """
    if isinstance(asset, str):
        return {"id": _clean(asset), "file": _clean(asset)}
    get = asset.get if isinstance(asset, dict) else (lambda k, d="": getattr(asset, k, d))
    path = _clean(get("path", ""))
    return {
        "id": _clean(get("id", "")),
        "file": _clean(get("source_file", "")) or path.rsplit("/", 1)[-1],
    }


def asset_table(known_assets: Any) -> list[dict[str, str]]:
    """The supplied images, normalised and in attachment order."""
    rows = [_asset_row(a) for a in known_assets or []]
    return [row for row in rows if row["id"] or row["file"]]


def _resolve_asset(token: str, table: list[dict[str, str]]) -> str:
    """The canonical asset id a reference's `asset` field names, or `""`.

    A model writes back whichever handle it was shown — the asset id, the
    original filename, or the filename with its extension dropped — so all
    three resolve. Nothing else does: a token matching no supplied image is a
    reference pointing at a picture this run does not have, and guessing which
    one it meant is how a description of one character lands on another.
    """
    if not token or not table:
        return ""
    wanted = token.lower().rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    for row in table:
        handles = {row["id"].lower(), row["file"].lower()}
        handles.add(row["file"].lower().rsplit(".", 1)[0])
        handles.discard("")
        if wanted in handles or wanted.rsplit(".", 1)[0] in handles:
            return row["id"] or row["file"]
    return ""


def _kind_for(depicts: list[str], declared: str) -> str:
    """`style` is only ever a deliberate declaration, never a fallback.

    A style reference is broadcast to every call that composes an image, so
    letting an unassigned one drift into that kind would push a description of
    one character's dress into every shot in the piece. A reference that names
    nothing is `unassigned` and reaches nobody until it is fixed.
    """
    if declared in REFERENCE_KINDS and declared != "unassigned":
        return declared
    for entity_id in depicts:
        for prefix, kind in _PREFIX_KIND.items():
            if entity_id.startswith(prefix):
                return kind
    return "unassigned"


def normalize_references(
    raw: Any,
    known_ids: set[str] | None = None,
    known_assets: Any = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Clean the world phase's `references` into nodes. Returns `(nodes, remarks)`.

    A reference pointing at an id that does not exist is kept but unlinked: the
    observation is still true, it just has nothing to attach to. Dropping it
    would silently discard the only description of a supplied image.

    `known_assets` is the images this run actually uploaded. Supplying it turns
    two silent losses into remarks: a reference naming a picture that was never
    sent, and — the one that matters — a picture that *was* sent and that no
    reference describes. The second is a whole image the user supplied reaching
    the world call and producing nothing in the graph, which is invisible from
    the artifacts because an unread image and an unsupplied one look identical
    downstream.
    """
    nodes: list[dict[str, Any]] = []
    remarks: list[dict[str, Any]] = []
    table = asset_table(known_assets)
    named: set[str] = set()
    for index, item in enumerate(raw or [], start=1):
        if not isinstance(item, dict):
            continue
        description = _clean(item.get("description"))
        if not description:
            continue
        depicts = [
            _clean(entity_id)
            for entity_id in (item.get("depicts") or [])
            if _clean(entity_id)
        ]
        if known_ids is not None:
            unknown = [entity_id for entity_id in depicts if entity_id not in known_ids]
            for entity_id in unknown:
                remarks.append(
                    {
                        "code": "reference_unknown_node",
                        "path": f"references[{index}]",
                        "message": (
                            f"reference depicts {entity_id!r}, which is not a node in this graph — "
                            "the description is kept but reaches no agent"
                        ),
                        "severity": "warning",
                    }
                )
            depicts = [entity_id for entity_id in depicts if entity_id in known_ids]
        asset = _clean(item.get("asset"))
        if table:
            resolved = _resolve_asset(asset, table)
            if resolved:
                asset = resolved
                named.add(resolved)
            elif asset:
                remarks.append(
                    {
                        "code": "reference_asset_unknown",
                        "path": f"references[{index}]",
                        "message": (
                            f"reference names image {asset!r}, which is not one of the "
                            f"{len(table)} supplied with this run — the description is kept but "
                            "nothing says which picture it was read off"
                        ),
                        "severity": "warning",
                    }
                )
            else:
                remarks.append(
                    {
                        "code": "reference_asset_unnamed",
                        "path": f"references[{index}]",
                        "message": (
                            "reference does not say which supplied image it describes, so no "
                            "image can be reported as read or unread"
                        ),
                        "severity": "warning",
                    }
                )
        node = {
            "id": _clean(item.get("id")) or f"ref_{index:03d}",
            "asset": asset,
            "depicts": depicts,
            # Kind is decided from what the reference *claimed* to depict, so a
            # node lost to the unknown-id filter still reads as a broken cast
            # reference rather than turning into a style one.
            "kind": _kind_for(
                depicts or [_clean(x) for x in (item.get("depicts") or [])],
                _clean(item.get("kind")),
            ),
            "description": description,
        }
        if not depicts and node["kind"] != "style":
            remarks.append(
                {
                    "code": "reference_unassigned",
                    "path": node["id"],
                    "message": (
                        "reference names no node it depicts, so no downstream agent will "
                        "receive it"
                    ),
                    "severity": "warning",
                }
            )
        nodes.append(node)

    # An image the user uploaded and the world phase never wrote down is the
    # loss with no trace: the file is in the sandbox, the call carried it, and
    # the graph contains nothing that came out of it. Every later phase then
    # behaves exactly as it would have on a run with no images at all.
    for row in table:
        handle = row["id"] or row["file"]
        if handle in named:
            continue
        remarks.append(
            {
                "code": "reference_asset_unread",
                "path": handle,
                "message": (
                    f"image {row['file'] or handle!r} was supplied and attached to the world "
                    "call, and no reference describes it — nothing in the graph came out of "
                    "that picture, so no later phase can tell it from an image never sent"
                ),
                "severity": "warning",
            }
        )
    return nodes, remarks


def index_references(world_doc: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    """Map every entity id to the references that depict it.

    `"*"` collects the style references — ones that describe the piece's look
    without naming a node. Those belong to whoever is composing an image rather
    than to any single entity.
    """
    index: dict[str, list[dict[str, Any]]] = {}
    for node in world_doc.get("references") or []:
        if not isinstance(node, dict) or not _clean(node.get("description")):
            continue
        targets = node.get("depicts") or []
        if not targets and node.get("kind") == "style":
            index.setdefault("*", []).append(node)
            continue
        for entity_id in targets:
            index.setdefault(entity_id, []).append(node)
    return index


def reference_block(
    index: dict[str, list[dict[str, Any]]],
    *entity_ids: str,
    include_style: bool = False,
) -> str:
    """The references that bear on these entities, as a prompt block.

    Empty when nothing depicts them, so a call about a go board is never handed
    a description of somebody's dress.
    """
    seen: set[str] = set()
    rows: list[dict[str, Any]] = []
    for entity_id in list(entity_ids) + (["*"] if include_style else []):
        for node in index.get(entity_id) or []:
            # `index_references` admits a node on a non-empty description alone,
            # so an id is not guaranteed — a hand-edited world graph, or one
            # written by an earlier run, reaches here without one. Falling back
            # to the description still deduplicates the reference; raising would
            # take down the whole phase over a missing label.
            key = _clean(node.get("id")) or _clean(node.get("description"))
            if key in seen:
                continue
            seen.add(key)
            rows.append(node)
    if not rows:
        return ""
    lines = [
        "\n## REFERENCE IMAGES (binding — a picture of this was supplied with the source)",
        "Observed, not inferred. Where the prose is silent, the reference decides; where the "
        "reference is silent, the prose decides. Never translate a named garment, fixture or "
        "object into a lookalike from a neighbouring culture.",
    ]
    for node in rows:
        depicts = ", ".join(node.get("depicts") or []) or "the piece as a whole"
        lines.append(f"- **{depicts}** — {node['description']}")
    lines.append(
        "A reference shows ONE state. It fixes what is constant and the single state it shows; "
        "every other state the story implies is still required, dressed consistently with it "
        "rather than copied from it."
    )
    return "\n".join(lines) + "\n"
