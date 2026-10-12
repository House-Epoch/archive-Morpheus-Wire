"""Mechanical investigation before the model reasons (WP-11 S10).

The assistant should not have to *decide* to look things up. Before any
prompt reaches the model, this module runs the investigation a careful
producer would run, step by step, with the project's own read-only tools:

1. **Identify** the targets in the request and the Studio focus: explicit
   ids, `{{kind:id}}` references, and every cast / prop / location name the
   project index knows that appears in the sentence.
2. **Collect** the slice for each: the frame's context (blocking marks,
   each character's colouring, physiology and wardrobe, location, dialogue),
   and for each entity its node and how many pictures show it.
3. **Look** at the pictures involved when the request is about how they look
   (`review_picture`: frame + plates + slice, observe then judge).
4. **Classify** the change: swap / regenerate / edit / text / none.
5. **Quote** it with the right pricing tool, choosing the entity the way the
   swap contract means it — the person who *should* be in the shot, which
   the reviewer's mismatch list names.

The result is a numbered findings sheet the model reads first, plus the
structured quote, items and the exact call to run on approval. Everything
here is a tool result; nothing is inferred from prose.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any, Callable

LOGGER = logging.getLogger("morpheuswire.morpheus_dossier")

Executor = Callable[[str, str], str]

#: Read-only tools whose result carries the quote the approval card shows.
QUOTE_TOOLS = frozenset({"estimate_edit_cost", "plan_media_edit", "preview_entity_swap"})
#: Read-only tools whose result names the pictures/entities the card lists.
SCOPE_TOOLS = frozenset({"preview_contact_tree", "plan_lineage_edit", "plan_media_edit", "preview_entity_swap"})
#: The write tool that runs a quoted operation with the same arguments.
QUOTE_EXECUTES_WITH = {"preview_entity_swap": "swap_entity"}

_REF_TOKEN = re.compile(r"\{\{(cast|frame|panel|prop|location|entity|scene):([A-Za-z0-9_\-]+)\}\}")
_BARE_ID = re.compile(r"\b((?:cast|xtr|crd|prop|frame|panel|scene|loc|subloc|state|age)_[a-z0-9_]+)\b")
_ENTITY_PREFIXES = ("cast_", "xtr_", "crd_", "prop_", "loc_", "subloc_")
_PICTURE_PREFIXES = ("frame_", "panel_")

_SWAP_WORDS = re.compile(r"\b(swap|replace|recast|substitute|put\b.*\bin\b|new (reference|plate|face)|wrong (person|face|man|woman|character)|should be [A-Z])", re.IGNORECASE)
_REGEN_WORDS = re.compile(r"\b(regenerate|redraw|re-?render|redo|generate again|new image|new picture)\b", re.IGNORECASE)
_EDIT_WORDS = re.compile(r"\b(fix|edit|correct|repair|remove|add|change|adjust|extend|move)\b", re.IGNORECASE)
_TEXT_WORDS = re.compile(r"\b(rename|title|description|synopsis|outline|line|beat|wardrobe|hair|eyes|call (him|her|them)|name)\b", re.IGNORECASE)
_LOOK_WORDS = re.compile(r"\b(look|looks|wrong|check|who is|who's|which|duplicate|duplicated|same (face|person|man)|twice|match|matches|right (people|person|man)|correct|face|faces|see|show|picture|image|frame|shot|still)\b", re.IGNORECASE)
_PICTURE_WORDS = re.compile(r"\b(frame|shot|picture|image|still|panel)s?\b", re.IGNORECASE)


def _text(value: Any) -> str:
    return str(value or "").strip()


def _parse(result: str) -> dict[str, Any]:
    try:
        parsed = json.loads(result)
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def ids_in_text(*texts: str) -> tuple[list[str], list[str]]:
    """Entity ids and picture ids named in ``texts``, in order of first mention."""
    entities: list[str] = []
    pictures: list[str] = []
    for text in texts:
        for kind, cid in _REF_TOKEN.findall(text or ""):
            target = pictures if kind in {"frame", "panel"} else entities
            if cid not in target:
                target.append(cid)
        for cid in _BARE_ID.findall(text or ""):
            if cid.startswith(_PICTURE_PREFIXES):
                if cid not in pictures:
                    pictures.append(cid)
            elif cid.startswith(_ENTITY_PREFIXES) and cid not in entities:
                entities.append(cid)
    return entities, pictures


def capture_quote(
    name: str,
    result: str,
    captured_cost: dict[str, Any],
    captured_items: list[dict[str, str]],
) -> None:
    """Lift the price and the item list off a research tool's result (last quote wins)."""
    if name not in QUOTE_TOOLS and name not in SCOPE_TOOLS:
        return
    parsed = _parse(result)
    if not parsed:
        return
    if name in QUOTE_TOOLS:
        cost = parsed.get("cost") if isinstance(parsed.get("cost"), dict) else (parsed if "estimated_usd" in parsed or "total_usd" in parsed else None)
        if isinstance(cost, dict):
            captured_cost.clear()
            captured_cost.update(cost)
    if name in SCOPE_TOOLS:
        for picture in parsed.get("pictures") or []:
            if isinstance(picture, dict) and picture.get("cid"):
                _add_item(captured_items, str(picture.get("kind") or "picture"), str(picture["cid"]))
        for cid in parsed.get("touching_pictures") or []:
            _add_item(captured_items, "picture", str(cid))
        for cid in parsed.get("frames") or []:
            if isinstance(cid, str):
                _add_item(captured_items, "frame", cid)
        entity_id = _text(parsed.get("entity_id") or parsed.get("cast_id"))
        if entity_id:
            _add_item(captured_items, "reference", entity_id)


_KIND_BY_PREFIX = (("frame_", "frame"), ("panel_", "panel"), ("page_", "page"), ("clip_", "clip"))


def _canonical_kind(kind: str, cid: str) -> str:
    """The id says what it is; a loose 'picture' label must not double-list it."""
    for prefix, canonical in _KIND_BY_PREFIX:
        if cid.startswith(prefix):
            return canonical
    if cid.startswith(_ENTITY_PREFIXES):
        return "reference"
    return kind or "item"


def _add_item(items: list[dict[str, str]], kind: str, cid: str) -> None:
    # Live 2026-09-04: plan_media_edit listed frame_scene_0001_0001 as a
    # "picture" and preview_entity_swap listed it as a "frame", so the
    # approval form showed the same shot twice and priced "2 frames".
    if any(row.get("id") == cid for row in items):
        return
    items.append({"kind": _canonical_kind(kind, cid), "id": cid})


def capture_review(name: str, result: str, captured_mismatch: dict[str, list[str]]) -> None:
    """Remember which expected characters review_picture found not matching, per frame."""
    if name != "review_picture":
        return
    parsed = _parse(result)
    if not parsed or not parsed.get("available"):
        return
    frame_id = _text(parsed.get("frame_id"))
    if not frame_id:
        return
    missing = [
        _text(row.get("entity_id"))
        for row in parsed.get("entities_seen") or []
        if isinstance(row, dict) and row.get("matches_reference") is False and _text(row.get("entity_id"))
    ]
    if missing:
        captured_mismatch[frame_id] = missing


@dataclass
class Dossier:
    """What the mechanical investigation found, and the quote it produced."""

    request: str
    entities: list[str] = field(default_factory=list)
    pictures: list[str] = field(default_factory=list)
    names: dict[str, str] = field(default_factory=dict)
    contexts: dict[str, dict[str, Any]] = field(default_factory=dict)
    entity_pictures: dict[str, list[str]] = field(default_factory=dict)
    reviews: dict[str, dict[str, Any]] = field(default_factory=dict)
    mismatch: dict[str, list[str]] = field(default_factory=dict)
    change_kind: str = ""
    cost: dict[str, Any] = field(default_factory=dict)
    impact_cost: dict[str, Any] = field(default_factory=dict)
    items: list[dict[str, str]] = field(default_factory=list)
    quoted_call: dict[str, Any] = field(default_factory=dict)
    steps: list[str] = field(default_factory=list)
    tool_calls: list[str] = field(default_factory=list)

    @property
    def looked(self) -> bool:
        return bool(self.reviews)

    def label(self, cid: str) -> str:
        name = self.names.get(cid)
        return f"{name} ({cid})" if name and name != cid else cid

    def render(self) -> str:
        """The numbered findings sheet the model reads before it reasons."""
        lines = ["MECHANICAL FINDINGS — collected with the project tools before this turn was reasoned about:"]
        lines.extend(self.steps)
        if self.reviews:
            lines.append(
                "review_picture has already been run this turn on: "
                + ", ".join(self.reviews)
                + ". Its findings are above; do not run it again for the same question."
            )
        lines.append(
            "Use these as facts. Cite the ids. Do not re-derive what is stated here; add only what "
            "your own tool calls verify."
        )
        return "\n".join(lines)


def _entity_names_from_index(index: dict[str, Any]) -> dict[str, str]:
    names: dict[str, str] = {}
    for key in ("cast", "extras", "props", "locations", "sublocations", "scenes"):
        for row in index.get(key) or []:
            if isinstance(row, dict) and _text(row.get("cid")):
                names[_text(row.get("cid"))] = _text(row.get("name") or row.get("title")) or _text(row.get("cid"))
    return names


def _names_in_request(request: str, names: dict[str, str]) -> list[str]:
    """Entities whose display name (or its last word, when long enough) appears in the request."""
    found: list[str] = []
    lowered = f" {request.lower()} "
    for cid, name in names.items():
        candidates = {name.lower()}
        parts = [part for part in re.split(r"[\s\-–—]+", name.lower()) if len(part) >= 4]
        candidates.update(parts)
        for candidate in candidates:
            if candidate and re.search(rf"(?<![a-z0-9]){re.escape(candidate)}(?![a-z0-9])", lowered):
                if cid not in found:
                    found.append(cid)
                break
    return found


_QUESTION = re.compile(r"^\s*(what|who|whose|which|how|is|are|does|do|did|can|could|where|why|when)\b|\?\s*$", re.IGNORECASE)
_TEXT_VERBS = re.compile(r"\b(rename|retitle|reword|rewrite|describe|call)\b", re.IGNORECASE)


def classify_change(request: str) -> str:
    """swap | regenerate | edit | text | '' — the mechanical read of the verb.

    A question is never a change, whatever nouns it carries: "what is Bowen's
    wardrobe?" reads the graph; "rename Bowen's wardrobe" edits it.
    """
    text = request or ""
    if _QUESTION.search(text):
        return ""
    if _SWAP_WORDS.search(text):
        return "swap"
    if _REGEN_WORDS.search(text):
        return "regenerate"
    if _EDIT_WORDS.search(text) and _PICTURE_WORDS.search(text):
        return "edit"
    if _TEXT_VERBS.search(text) or (_TEXT_WORDS.search(text) and _EDIT_WORDS.search(text)):
        return "text"
    if _EDIT_WORDS.search(text):
        return "edit"
    return ""


def investigate(
    request: str,
    *,
    execute: Executor,
    focus_text: str = "",
    focus_targets: list[dict[str, Any]] | None = None,
    look: bool = True,
    max_pictures: int = 3,
) -> Dossier:
    """Run the five steps with the read-only tools and return the dossier."""
    dossier = Dossier(request=_text(request))
    calls = dossier.tool_calls

    def run(name: str, **arguments: Any) -> dict[str, Any]:
        calls.append(name)
        try:
            return _parse(execute(name, json.dumps(arguments)))
        except Exception:  # noqa: BLE001 - a failed step is reported, never fatal
            LOGGER.warning("dossier_tool_failed tool=%s", name, exc_info=True)
            return {}

    # Step 1 — identify.
    entities, pictures = ids_in_text(dossier.request, focus_text or "")
    for target in focus_targets or []:
        if not isinstance(target, dict):
            continue
        cid = _text(target.get("id"))
        if cid.startswith(_PICTURE_PREFIXES) and cid not in pictures:
            pictures.append(cid)
        elif cid.startswith(_ENTITY_PREFIXES) and cid not in entities:
            entities.append(cid)
    index = run("get_project_index")
    dossier.names = _entity_names_from_index(index)
    for cid in _names_in_request(dossier.request, dossier.names):
        if cid.startswith(_ENTITY_PREFIXES) and cid not in entities:
            entities.append(cid)
    dossier.entities = entities
    dossier.pictures = pictures[:max_pictures]
    identified = [dossier.label(cid) for cid in dossier.entities] + dossier.pictures
    dossier.steps.append(
        "Step 1 — Identified: " + (", ".join(identified) if identified else "no graph ids or known names in the request")
    )

    # Step 2 — collect.
    collected: list[str] = []
    for cid in dossier.entities:
        tree = run("preview_contact_tree", entity_id=cid)
        touching = [str(p) for p in tree.get("touching_pictures") or []]
        dossier.entity_pictures[cid] = touching
        collected.append(f"{dossier.label(cid)} appears in {len(touching)} picture(s)" + (f": {', '.join(touching[:8])}" if touching else ""))
    if not dossier.pictures and dossier.entities and _PICTURE_WORDS.search(dossier.request):
        # "fix Bowen's frames": the pictures are the ones the entity is in.
        for cid in dossier.entities:
            for pid in dossier.entity_pictures.get(cid, []):
                if pid not in dossier.pictures and len(dossier.pictures) < max_pictures:
                    dossier.pictures.append(pid)
    for pid in dossier.pictures:
        context = run("get_frame_context", frame_id=pid)
        slice_ = context.get("context") if isinstance(context.get("context"), dict) else {}
        dossier.contexts[pid] = slice_
        expected = [dossier.label(_text(row.get("cast_id"))) for row in slice_.get("cast") or [] if isinstance(row, dict)]
        marks = slice_.get("blocking_marks") or []
        placed = "; ".join(
            f"{dossier.label(_text(m.get('subject')))} {_text(m.get('placement'))}".strip()
            for m in marks
            if isinstance(m, dict) and _text(m.get("subject"))
        )
        rendered = "rendered" if context.get("image_artifact") else "not rendered yet"
        collected.append(
            f"{pid} ({rendered}): expects {', '.join(expected) or 'no cast'}"
            + (f"; blocking: {placed}" if placed else "")
            + (f"; scene: {_text((slice_.get('scene') or {}).get('title'))}" if (slice_.get("scene") or {}).get("title") else "")
        )
    dossier.steps.append("Step 2 — Collected: " + ("; ".join(collected) if collected else "nothing to collect"))

    # Step 3 — look.
    dossier.change_kind = classify_change(dossier.request)
    should_look = look and dossier.pictures and (
        _LOOK_WORDS.search(dossier.request) or dossier.change_kind in {"swap", "edit", "regenerate"}
    )
    looked: list[str] = []
    if should_look:
        for pid in dossier.pictures:
            review = run("review_picture", frame_id=pid, question=dossier.request)
            if not review.get("available"):
                looked.append(f"{pid}: could not look ({_text(review.get('reason')) or 'unavailable'})")
                continue
            dossier.reviews[pid] = review
            capture_review("review_picture", json.dumps(review), dossier.mismatch)
            seen = []
            for row in review.get("entities_seen") or []:
                if not isinstance(row, dict):
                    continue
                cid = _text(row.get("entity_id"))
                if row.get("present") and row.get("matches_reference"):
                    seen.append(f"{dossier.label(cid)} matches ({_text(row.get('where'))})")
                elif row.get("present"):
                    seen.append(f"{dossier.label(cid)} present but NOT matching ({_text(row.get('where'))}: {_text(row.get('note'))})")
                else:
                    seen.append(f"{dossier.label(cid)} missing")
            issues = "; ".join(f"{_text(i.get('kind'))}: {_text(i.get('description'))}" for i in review.get("issues") or [] if isinstance(i, dict))
            looked.append(
                f"{pid}: verdict {_text(review.get('verdict'))}. " + "; ".join(seen)
                + (f". Issues: {issues}" if issues else "")
                + (f". Suggested edit: {_text(review.get('suggested_edit_prompt'))}" if _text(review.get("suggested_edit_prompt")) else "")
            )
    dossier.steps.append("Step 3 — Looked: " + ("; ".join(looked) if looked else "not needed for this request"))

    # Step 4 — classify.
    dossier.steps.append(f"Step 4 — Change kind: {dossier.change_kind or 'none (a question or a read)'}")

    # Step 5 — quote.
    quoted = ""
    if dossier.change_kind == "swap":
        target = _swap_target(dossier)
        if target and dossier.pictures:
            result = run("preview_entity_swap", entity_id=target, frame_ids=dossier.pictures)
            capture_quote("preview_entity_swap", json.dumps(result), dossier.cost, dossier.items)
            if dossier.cost:
                dossier.quoted_call = {"tool": "preview_entity_swap", "arguments": {"entity_id": target, "frame_ids": list(dossier.pictures)}}
                quoted = f"paint {dossier.label(target)} into {', '.join(dossier.pictures)}"
        elif target:
            result = run("preview_entity_swap", entity_id=target)
            capture_quote("preview_entity_swap", json.dumps(result), dossier.cost, dossier.items)
            if dossier.cost:
                dossier.quoted_call = {"tool": "preview_entity_swap", "arguments": {"entity_id": target}}
                quoted = f"paint {dossier.label(target)} into every frame that shows them"
    elif dossier.change_kind in {"edit", "regenerate"} and dossier.pictures:
        result = run("plan_media_edit", picture_ids=dossier.pictures)
        capture_quote("plan_media_edit", json.dumps(result), dossier.cost, dossier.items)
        if dossier.cost:
            dossier.quoted_call = {"tool": "plan_media_edit", "arguments": {"picture_ids": list(dossier.pictures)}}
            quoted = f"{dossier.change_kind} {', '.join(dossier.pictures)}"
    elif dossier.change_kind == "text" and dossier.entities:
        # The words are free. The impact is reported so the user knows what
        # a later redraw of the affected media would cost, but it is not a
        # charge on this edit and nothing is pinned for execution.
        result = run("estimate_edit_cost", node_id=dossier.entities[0])
        impact: dict[str, Any] = {}
        capture_quote("estimate_edit_cost", json.dumps(result), impact, [])
        dossier.impact_cost = impact
    elif dossier.change_kind and dossier.entities:
        result = run("estimate_edit_cost", node_id=dossier.entities[0])
        capture_quote("estimate_edit_cost", json.dumps(result), dossier.cost, dossier.items)
        if dossier.cost:
            dossier.quoted_call = {"tool": "estimate_edit_cost", "arguments": {"node_id": dossier.entities[0]}}
            quoted = f"a change to {dossier.label(dossier.entities[0])} and what it forces to redraw"
    if quoted and dossier.cost:
        estimate = dossier.cost.get("estimated_usd", dossier.cost.get("total_usd"))
        dossier.steps.append(
            f"Step 5 — Provider-cost estimate: ~${float(estimate):.2f} for {quoted}"
            + (f"; executes with {QUOTE_EXECUTES_WITH[dossier.quoted_call['tool']]} using the same arguments" if dossier.quoted_call.get("tool") in QUOTE_EXECUTES_WITH else "")
        )
    elif dossier.change_kind == "text":
        redraw = (dossier.impact_cost.get("estimated_usd", dossier.impact_cost.get("total_usd"))
                  if dossier.impact_cost else None)
        dossier.steps.append(
            "Step 5 — Estimate: a text edit has no media-provider cost; apply it with update_graph_node."
            + (
                f" If the look changes, redrawing what shows {dossier.label(dossier.entities[0])} later has an estimated provider cost of ~${float(redraw):.2f}; that is separate and optional."
                if redraw
                else ""
            )
        )
    else:
        dossier.steps.append("Step 5 — Quote: none (nothing to price)")
    return dossier


def _swap_target(dossier: Dossier) -> str:
    """The person who SHOULD be in the shot: the reviewer's mismatch first, then the request."""
    for pid in dossier.pictures:
        for cid in dossier.mismatch.get(pid, []):
            return cid
    # Expected in the frame's slice and named in the request.
    for pid in dossier.pictures:
        expected = [_text(row.get("cast_id")) for row in (dossier.contexts.get(pid) or {}).get("cast") or [] if isinstance(row, dict)]
        for cid in dossier.entities:
            if cid in expected:
                return cid
    return next((cid for cid in dossier.entities if cid.startswith(("cast_", "xtr_", "crd_", "prop_"))), "")


__all__ = [
    "QUOTE_EXECUTES_WITH",
    "QUOTE_TOOLS",
    "SCOPE_TOOLS",
    "Dossier",
    "capture_quote",
    "capture_review",
    "classify_change",
    "ids_in_text",
    "investigate",
]
