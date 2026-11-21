"""Wave-8 comic page leaf — one ready-to-read sheet, like `image_` for a still.

`page_agent` claims `spk_` / `dlgx_` ids (cap 200 characters). `panel_agent`
places those ids. This module **assembles** `comic_page_{page}`:

- collects the page claim and every panel on it
- delivers the spoken line onto each panel slot
- exposes one `prompt` a host can send, plus structured `panels[]` / `lettering[]`

Panel placement, lettering mode, delivery order, and visual description are
Panel-agent authority. Packaging dereferences and serializes those exact values;
it never injects an unplaced line, chooses a lettering default, or mints order.
Missing authored values stay visible as blocking findings.
"""

from __future__ import annotations

from typing import Any

from storyatom.package.media import PACKAGE_RUN, _base, _deliver_lines, _write
from storyatom.package.rehydrate import DELIVERY, build_resolver
from storyatom.store.db import Node, Store

__all__ = [
    "LETTERING_CAP",
    "assemble_comic_pages",
    "package_comic_page",
]

LETTERING_CAP = 200


def package_comic_page(
    store: Store,
    page: Node | str,
    *,
    resolve: Any = None,
) -> dict[str, Any]:
    """Build the ready-to-read leaf for one `page_`."""
    node = page if isinstance(page, Node) else store.node(str(page))
    if node is None:
        cid = str(page) if not isinstance(page, Node) else page.cid
        return {"page_id": cid, "missing": True, "comic_page": None}

    base = _base(store)
    if resolve is None:
        resolve = build_resolver(base, mode=DELIVERY)
    fields = dict(node.fields or {})
    page_id = node.cid
    panels = _panels_for_page(base, page_id)
    replacements = _dialogue_replacements(base)
    claimed_ids = _effective_dialogue_ids(
        _dialogue_claim_ids(fields.get("dialogue")),
        replacements,
    )
    placed: set[str] = set()
    panel_rows: list[dict[str, Any]] = []
    findings: list[dict[str, str]] = []
    orders: list[int] = []

    for panel in panels:
        pfields = dict(panel.fields or {})
        raw_order = pfields.get("delivery_order")
        if not isinstance(raw_order, int) or isinstance(raw_order, bool) or raw_order <= 0:
            findings.append({
                "kind": "panel_delivery_order_missing",
                "where": panel.cid,
                "detail": "panel has no agent-authored positive integer delivery_order",
            })
        else:
            orders.append(raw_order)
        description = pfields.get("description")
        if not isinstance(description, str) or not description.strip():
            findings.append({
                "kind": "panel_description_missing",
                "where": panel.cid,
                "detail": "panel has no exact agent-authored description renderer field",
            })
        refs, placement_findings = _dialogue_placements(pfields.get("dialogue"), panel.cid)
        refs = _effective_dialogue_refs(refs, replacements)
        findings.extend(placement_findings)
        delivered = []
        for ref in refs:
            did = ref["id"]
            line = _one_delivered(base, did, resolve)
            line["lettering"] = ref["lettering"]
            if line.get("missing") or not str(line.get("text") or "").strip():
                findings.append({
                    "kind": "comic_dialogue_missing",
                    "where": panel.cid,
                    "detail": f"{did} resolves to no canonical dialogue text",
                })
            delivered.append(line)
            placed.add(did)
        panel_rows.append(
            {
                "cid": panel.cid,
                "delivery_order": raw_order,
                "size": pfields.get("size"),
                "shape": pfields.get("shape"),
                "description": description,
                "dialogue": delivered,
            }
        )

    leftovers = [did for did in claimed_ids if did not in placed]
    if leftovers:
        findings.append({
            "kind": "comic_dialogue_unplaced",
            "where": page_id,
            "detail": "Panel did not place claimed dialogue: " + ", ".join(leftovers),
        })
    duplicates = sorted({order for order in orders if orders.count(order) > 1})
    for order in duplicates:
        findings.append({
            "kind": "panel_delivery_order_duplicate",
            "where": page_id,
            "detail": f"delivery_order {order} is duplicated",
        })
    if len(orders) == len(panels) and sorted(orders) != list(range(1, len(panels) + 1)):
        findings.append({
            "kind": "panel_delivery_order_sequence",
            "where": page_id,
            "detail": "panel delivery_order must be the authored contiguous sequence 1..N",
        })

    page_lines = _deliver_lines(base, claimed_ids, resolve)
    lettering_chars = sum(len(str(row.get("text") or "")) for row in page_lines)
    lettering = _lettering_rows(panel_rows)
    balloon_budget = fields.get("balloon_budget")
    if not isinstance(balloon_budget, int) or isinstance(balloon_budget, bool) or balloon_budget < 0:
        findings.append({
            "kind": "comic_balloon_budget_missing",
            "where": page_id,
            "detail": "page has no agent-authored non-negative integer balloon_budget",
        })
        over_budget: bool | None = None
    else:
        over_budget = lettering_chars > balloon_budget
        if over_budget:
            findings.append({
                "kind": "comic_balloon_budget_exceeded",
                "where": page_id,
                "detail": f"authored dialogue uses {lettering_chars} characters against budget {balloon_budget}",
            })
    provider_ready = not findings
    prompt = _format_page_prompt(node, fields, panel_rows, lettering) if provider_ready else None

    leaf = {
        "of": page_id,
        "page": page_id,
        "number": fields.get("number"),
        "recto_verso": fields.get("recto_verso"),
        "events": list(fields.get("events") or []),
        "dialogue": claimed_ids,
        "balloon_budget": balloon_budget,
        "lettering_chars": lettering_chars,
        "over_budget": over_budget,
        "panels": panel_rows,
        "lettering": lettering,
        "prompt": prompt,
        "unplaced_dialogue_ids": leftovers,
        "provider_ready": provider_ready,
        "blocking_findings": findings,
    }
    return {
        "page_id": page_id,
        "missing": False,
        "scope": node.scope,
        "comic_page": {
            "cid": f"comic_page_{page_id}",
            "of": page_id,
            "fields": leaf,
        },
    }


def assemble_comic_pages(
    store: Store,
    *,
    run: str | None = None,
) -> dict[str, Any]:
    """Mint `comic_page_{page}` for every `page_` in the store."""
    resolve = build_resolver(_base(store), mode=DELIVERY)
    run_id = (run or PACKAGE_RUN).strip() or PACKAGE_RUN
    by_page: dict[str, Any] = {}
    written = 0
    for page in store.nodes(prefix="page_"):
        pack = package_comic_page(store, page, resolve=resolve)
        by_page[page.cid] = pack
        leaf = pack.get("comic_page") or {}
        fields = leaf.get("fields") if isinstance(leaf.get("fields"), dict) else {}
        if pack.get("missing") or not fields:
            continue
        written += _write(
            store,
            cid=str(leaf.get("cid") or f"comic_page_{page.cid}"),
            type="comic_page",
            scope=pack.get("scope"),
            run=run_id,
            fields=fields,
        )
    return {
        "format": "storyatom.comic_page_package.v1",
        "by_page": by_page,
        "counts": {
            "pages": len(by_page),
            "nodes_written": written,
            "comic_page": sum(1 for _ in store.nodes(prefix="comic_page_")),
        },
        "assembled": True,
    }


def _panels_for_page(store: Store, page_id: str) -> list[Node]:
    rows: list[Node] = []
    for panel in store.nodes(prefix="panel_"):
        fields = panel.fields or {}
        owner = str(fields.get("page_id") or "").strip()
        if owner == page_id:
            rows.append(panel)
    rows.sort(
        key=lambda node: (
            not isinstance((node.fields or {}).get("delivery_order"), int)
            or isinstance((node.fields or {}).get("delivery_order"), bool)
            or (node.fields or {}).get("delivery_order") <= 0,
            (node.fields or {}).get("delivery_order")
            if isinstance((node.fields or {}).get("delivery_order"), int)
            and not isinstance((node.fields or {}).get("delivery_order"), bool)
            else 0,
            node.cid,
        )
    )
    return rows


def _dialogue_claim_ids(value: Any) -> list[str]:
    items = value if isinstance(value, list) else []
    return list(dict.fromkeys(
        item.strip()
        for item in items
        if isinstance(item, str) and item.strip().startswith(("spk_", "dlg_", "dlgx_"))
    ))


def _dialogue_replacements(store: Store) -> dict[str, str]:
    """Map immutable source dialogue to its authored production replacement."""
    replacements: dict[str, str] = {}
    for node in store.nodes(prefix="dlgx_"):
        fields = dict(node.fields or {})
        value = fields.get("rewords")
        sources = value if isinstance(value, list) else [value]
        for source in sources:
            source_id = str(source or "").strip()
            if source_id.startswith(("spk_", "dlg_")) and source_id not in replacements:
                replacements[source_id] = node.cid
    return replacements


def _effective_dialogue_ids(
    dialogue_ids: list[str],
    replacements: dict[str, str],
) -> list[str]:
    """Prefer each explicit dlgx replacement while preserving reading order."""
    return list(dict.fromkeys(replacements.get(dialogue_id, dialogue_id) for dialogue_id in dialogue_ids))


def _effective_dialogue_refs(
    refs: list[dict[str, str]],
    replacements: dict[str, str],
) -> list[dict[str, str]]:
    """Collapse source/replacement panel placements into one effective balloon."""
    out: list[dict[str, str]] = []
    indexes: dict[str, int] = {}
    for ref in refs:
        source_id = ref["id"]
        effective_id = replacements.get(source_id, source_id)
        normalized = {**ref, "id": effective_id}
        existing = indexes.get(effective_id)
        if existing is None:
            indexes[effective_id] = len(out)
            out.append(normalized)
        elif source_id == effective_id:
            # If both forms were placed, the explicit dlgx row owns lettering.
            out[existing] = normalized
    return out


def _dialogue_placements(
    value: Any,
    panel_id: str,
) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    """Preserve only explicit Panel-authored id + lettering placements."""
    if value in (None, "", [], {}):
        return [], []
    if not isinstance(value, list):
        return [], [{
            "kind": "comic_dialogue_structure_missing",
            "where": panel_id,
            "detail": "panel dialogue must be an authored JSON list",
        }]
    items = value
    out: list[dict[str, str]] = []
    findings: list[dict[str, str]] = []
    seen: set[str] = set()
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            findings.append({
                "kind": "comic_dialogue_structure_missing",
                "where": panel_id,
                "detail": f"dialogue[{index}] must explicitly author id and lettering",
            })
            continue
        did = item.get("id") if isinstance(item.get("id"), str) else ""
        style = item.get("lettering") if isinstance(item.get("lettering"), str) else ""
        did = did.strip()
        style = style.strip()
        if not (did.startswith("spk_") or did.startswith("dlg_") or did.startswith("dlgx_")):
            findings.append({
                "kind": "comic_dialogue_id_missing",
                "where": panel_id,
                "detail": f"dialogue[{index}] has no canonical authored id",
            })
            continue
        if not style:
            findings.append({
                "kind": "comic_dialogue_lettering_missing",
                "where": panel_id,
                "detail": f"dialogue[{index}] has no agent-authored lettering mode",
            })
            continue
        if did in seen:
            findings.append({
                "kind": "comic_dialogue_duplicate",
                "where": panel_id,
                "detail": f"{did} is placed more than once on this panel",
            })
            continue
        seen.add(did)
        out.append({"id": did, "lettering": style})
    return out, findings


def _one_delivered(store: Store, dialogue_id: str, resolve: Any) -> dict[str, Any]:
    rows = _deliver_lines(store, [dialogue_id], resolve)
    return rows[0] if rows else {"id": dialogue_id, "text": "", "missing": True}


def _lettering_rows(panels: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for panel in panels:
        for line in panel.get("dialogue") or []:
            text = str(line.get("text") or "").strip()
            if not text:
                continue
            speaker = str(line.get("speaker_name") or line.get("speaker") or "").strip()
            rows.append(
                {
                    "panel": panel.get("delivery_order"),
                    "panel_id": panel.get("cid"),
                    "id": line.get("id"),
                    "speaker": speaker,
                    "lettering": line.get("lettering"),
                    "text": text,
                    "chars": len(text),
                }
            )
    return rows


def _format_page_prompt(
    page: Node,
    fields: dict[str, Any],
    panels: list[dict[str, Any]],
    lettering: list[dict[str, Any]],
) -> str:
    number = fields.get("number")
    parts = [
        "Create one finished comic-book page, fully orchestrated as a single image."
    ]
    if number != "":
        parts[0] = f"{parts[0]} Page {number}."
    for panel in panels:
        body = str(panel.get("description") or "").strip()
        layout = "; ".join(
            f"{key}={panel.get(key)}"
            for key in ("size", "shape")
            if str(panel.get(key) or "").strip()
        )
        head = f"Panel {panel.get('delivery_order')}"
        if layout:
            head = f"{head} ({layout})"
        parts.append(f"{head}: {body}")
    if lettering:
        bits = []
        for row in lettering:
            speaker = str(row.get("speaker") or "").strip()
            style = str(row.get("lettering") or "")
            direction = f"{speaker}, {style}" if speaker else style
            bits.append(f"Panel {row.get('panel')} — {direction}: {row.get('text')}")
        parts.append(
            "Letter the following dialogue in its specified panel. Panel numbers, "
            "speaker names, and lettering styles are artist directions; write only "
            "the words after the colon inside the page: " + "; ".join(bits)
        )
    parts.append(
        "Preserve the authored panel sizes and reading order. Do not draw panel "
        "numbers, labels, annotations, UI, signatures, or watermarks."
    )
    return "\n".join(parts)
