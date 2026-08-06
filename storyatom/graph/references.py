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


def _asset_lookup(assets: list[Any] | None) -> dict[str, str]:
    """Every spelling of every supplied image → its canonical label.

    Both the minted `asset_001` and the uploaded filename resolve, because the
    source grid shows the agent both and neither is the more obvious answer.
    """
    lookup: dict[str, str] = {}
    for asset in assets or []:
        names = getattr(asset, "names", None)
        label = getattr(asset, "label", "") or ""
        if names is None:
            names = [str(asset)]
            label = str(asset)
        for name in names:
            lookup.setdefault(str(name).strip().lower(), label)
    return lookup


def normalize_references(
    raw: Any,
    known_ids: set[str] | None = None,
    known_assets: list[Any] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Clean the world phase's `references` into nodes. Returns `(nodes, remarks)`.

    A reference pointing at an id that does not exist is kept but unlinked: the
    observation is still true, it just has nothing to attach to. Dropping it
    would silently discard the only description of a supplied image.

    `known_assets` are the `ImageAttachment`s that were actually put in front of
    the agent. Naming one of them is how a reference stays traceable to the file
    somebody uploaded; naming anything else means the description belongs to no
    picture in the run, which is worth saying out loud rather than storing.
    """
    nodes: list[dict[str, Any]] = []
    remarks: list[dict[str, Any]] = []
    lookup = _asset_lookup(known_assets) if known_assets is not None else None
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
        if lookup is not None and asset:
            resolved = lookup.get(asset.lower())
            if resolved:
                # Stored under one spelling whichever the agent chose, so a
                # later pass can match a reference to its file by string.
                asset = resolved
            else:
                remarks.append(
                    {
                        "code": "reference_unknown_asset",
                        "path": f"references[{index}]",
                        "message": (
                            f"reference names asset {asset!r}, which was not supplied with this "
                            "run — the description is kept but belongs to no image on disk"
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
    return nodes, remarks


def unread_assets(
    nodes: list[dict[str, Any]],
    known_assets: list[Any] | None,
) -> list[dict[str, Any]]:
    """Remark on every supplied image that no reference accounts for.

    This is the failure the whole design is exposed to: the picture is read
    once, so a picture the world phase passed over is a picture the run never
    sees. Nothing downstream can notice — every later phase is reading text that
    simply does not mention it — and the wardrobe, the architecture or the
    palette somebody uploaded a photograph of is quietly absent from the
    finished piece. Said here, while the world graph can still be re-run.

    `asset` is what makes this answerable, so when every reference names one the
    named set is taken as complete and anything outside it is unread. When some
    reference names nothing, that reference could be about any picture and the
    only remaining evidence is arithmetic: fewer references than images means at
    least one was passed over. More references than images, none of them named,
    says nothing — and says it quietly, rather than accusing the agent of
    ignoring a photograph it described twice.
    """
    assets = list(known_assets or [])
    if not assets:
        return []
    described = [node for node in nodes if isinstance(node, dict)]
    named = {
        _clean(node.get("asset")).lower()
        for node in described
        if _clean(node.get("asset"))
    }
    if len(named) < len(described) and len(described) >= len(assets):
        return []
    remarks: list[dict[str, Any]] = []
    for asset in assets:
        names = {str(n).strip().lower() for n in (getattr(asset, "names", None) or [str(asset)])}
        if names & named:
            continue
        label = getattr(asset, "label", "") or str(asset)
        remarks.append(
            {
                "code": "reference_unread_asset",
                "path": label,
                "message": (
                    f"image {label} was attached to this phase and no reference describes it — "
                    "no later phase receives the picture, so nothing it shows reaches the piece"
                ),
                "severity": "warning",
            }
        )
    return remarks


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
