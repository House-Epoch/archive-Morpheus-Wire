"""Wave-8 comic page leaf — one ready-to-read sheet, like `image_` for a still.

`page_agent` claims `dlg_` / `dlgx_` ids (cap 200 characters). `panel_agent`
places those ids. This module **assembles** `comic_page_{page}`:

- collects the page claim and every panel on it
- delivers the spoken line onto each panel slot
- injects any page-claimed id that no panel placed, so the sheet is not mute
- exposes one `prompt` a host can send, plus structured `panels[]` / `lettering[]`

Nothing invents speech. Missing ids stay visible.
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
    claimed = _dialogue_placements(fields.get("dialogue"))
    claimed_ids = [item["id"] for item in claimed]
    panels = _panels_for_page(base, page_id)
    placed: set[str] = set()
    panel_rows: list[dict[str, Any]] = []

    for index, panel in enumerate(panels, start=1):
        pfields = dict(panel.fields or {})
        refs = _dialogue_placements(pfields.get("dialogue"))
        if not refs:
            refs = []
        delivered = []
        for ref in refs:
            did = ref["id"]
            line = _one_delivered(base, did, resolve)
            line["lettering"] = ref.get("lettering") or "balloon"
            delivered.append(line)
            placed.add(did)
        panel_rows.append(
            {
                "cid": panel.cid,
                "index": index,
                "delivery_order": pfields.get("delivery_order") or index,
                "size": pfields.get("size") or "",
                "shape": pfields.get("shape") or "",
                "description": str(
                    pfields.get("description")
                    or pfields.get("composition")
                    or ""
                ).strip(),
                "dialogue": delivered,
            }
        )

    leftovers = [did for did in claimed_ids if did not in placed]
    if leftovers and panel_rows:
        target = panel_rows[-1]
        for did in leftovers:
            line = _one_delivered(base, did, resolve)
            line["lettering"] = "balloon"
            line["injected"] = True
            target["dialogue"].append(line)
            placed.add(did)

    all_ids = list(dict.fromkeys([*claimed_ids, *placed]))
    page_lines = _deliver_lines(base, all_ids, resolve)
    lettering_chars = sum(len(str(row.get("text") or "")) for row in page_lines)
    lettering = _lettering_rows(panel_rows)
    prompt = _format_page_prompt(node, fields, panel_rows, lettering)

    leaf = {
        "of": page_id,
        "page": page_id,
        "number": fields.get("number") or fields.get("ordinal"),
        "recto_verso": fields.get("recto_verso") or "",
        "events": list(fields.get("events") or []),
        "dialogue": claimed_ids,
        "balloon_budget": LETTERING_CAP,
        "lettering_chars": lettering_chars,
        "over_budget": lettering_chars > LETTERING_CAP,
        "panels": panel_rows,
        "lettering": lettering,
        "prompt": prompt,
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
        if owner == page_id or panel.cid.startswith(f"panel_{page_id}_"):
            rows.append(panel)
    rows.sort(
        key=lambda node: (
            (node.fields or {}).get("delivery_order") is None,
            (node.fields or {}).get("delivery_order") or 10**9,
            node.cid,
        )
    )
    return rows


def _dialogue_placements(value: Any) -> list[dict[str, str]]:
    """Accept `["dlg_1"]` or `[{"id": "dlg_1", "lettering": "burst"}]`."""
    if value in (None, "", [], {}):
        return []
    items = value if isinstance(value, (list, tuple)) else [value]
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in items:
        did = ""
        style = "balloon"
        if isinstance(item, str):
            did = item.strip()
        elif isinstance(item, dict):
            did = str(item.get("id") or item.get("cid") or item.get("dialogue_id") or "").strip()
            style = str(item.get("lettering") or item.get("style") or "balloon").strip() or "balloon"
        if not did or did in seen:
            continue
        if not (did.startswith("dlg_") or did.startswith("dlgx_")):
            continue
        seen.add(did)
        out.append({"id": did, "lettering": style})
    return out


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
                    "panel": panel.get("index"),
                    "panel_id": panel.get("cid"),
                    "id": line.get("id"),
                    "speaker": speaker,
                    "lettering": line.get("lettering") or "balloon",
                    "text": text,
                    "chars": len(text),
                    "injected": bool(line.get("injected")),
                }
            )
    return rows


def _format_page_prompt(
    page: Node,
    fields: dict[str, Any],
    panels: list[dict[str, Any]],
    lettering: list[dict[str, Any]],
) -> str:
    number = fields.get("number") or fields.get("ordinal") or ""
    parts = [
        "Create one finished comic-book page, fully orchestrated as a single image."
    ]
    if number != "":
        parts[0] = f"{parts[0]} Page {number}."
    for panel in panels:
        body = str(panel.get("description") or "").strip() or str(panel.get("cid"))
        layout = "; ".join(
            f"{key}={panel.get(key)}"
            for key in ("size", "shape")
            if str(panel.get(key) or "").strip()
        )
        head = f"Panel {panel.get('index')}"
        if layout:
            head = f"{head} ({layout})"
        parts.append(f"{head}: {body}")
    if lettering:
        bits = []
        for row in lettering:
            speaker = str(row.get("speaker") or "").strip()
            style = str(row.get("lettering") or "balloon")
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
