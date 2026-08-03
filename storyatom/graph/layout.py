"""Lay a comic's pages onto a physical signature.

A comic has a property no film format has: the reader holds it. Pages arrive in
**spreads** — page 1 alone, then (2,3), (4,5) — and a page turn happens only
after a recto. That geometry decides whether a reveal works at all. A reveal
printed on a recto is seen at the same moment as the verso beside it, so nothing
was turned and nothing was withheld; the same reveal one page later, on a verso,
cannot be seen until the reader commits.

None of that is decidable inside the beat phase, because beats are generated one
scene per call, in parallel. A call knows it is writing four pages; it does not
know they will be pages 17-20, and it certainly cannot see the run of identical
nine-panel grids the previous call just wrote. That shows up in real output as
sequences whose pages all carry the same panel count — which the comic scope
already names as its own failure mode and which no per-scene prompt can prevent.

So pagination happens once, over the whole issue, after the pages exist. It is
deterministic — nothing here calls a model. It writes `beat.layout` so the frame
phase composes for the page side it will actually be printed on, and it flags
what only a whole-issue view can see.
"""

from __future__ import annotations

from typing import Any

from storyatom.policy import RunPolicy

# Page 1 is a recto, seen alone. From there the reader sees (verso, recto)
# pairs, so odd pages are rectos and even pages are versos.
RECTO, VERSO = "recto", "verso"

# How many consecutive pages may share a panel count before the sequence reads
# as a grid rather than a rhythm. Three is the point at which it stops looking
# like a deliberate repeat.
FLAT_RUN = 3


def page_side(page: int) -> str:
    return RECTO if page % 2 else VERSO


def spread_of(page: int) -> tuple[int, int] | None:
    """The pair of pages visible at once, or None for the unpaired page 1."""
    if page <= 1:
        return None
    return (page, page + 1) if page % 2 == 0 else (page - 1, page)


def paginate(
    scenes: list[dict[str, Any]],
    beats_doc: dict[str, Any],
    policy: RunPolicy,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Number every page of the issue and report what the numbering reveals.

    Returns `(profile, flags)` and stamps `layout` onto each beat in place.
    """
    by_scene = (beats_doc or {}).get("by_scene") or {}
    pages: list[dict[str, Any]] = []
    page = 1
    for scene in scenes:
        sid = str(scene.get("id") or "")
        beats = (by_scene.get(sid) or {}).get("beats") or []
        for index, beat in enumerate(beats):
            if not isinstance(beat, dict):
                continue
            panels = len(beat.get("events") or [])
            is_last = index == len(beats) - 1
            layout = {
                "page": page,
                "side": page_side(page),
                "spread": list(spread_of(page)) if spread_of(page) else None,
                "panels": panels,
                # The last page of a sequence carries its turn — that is where
                # the scope asks for the reveal to sit.
                "carries_turn": is_last,
                # A turn only happens after a recto, so a reveal is protected
                # when it lands on a verso and spent when it lands on a recto.
                "turn_protected": is_last and page_side(page) == VERSO,
            }
            beat["layout"] = layout
            pages.append({"scene_id": sid, "beat_id": beat.get("id"), **layout})
            page += 1

    total = len(pages)
    counts = [p["panels"] for p in pages]
    turns = [p for p in pages if p["carries_turn"]]
    profile = {
        "pages": total,
        "panels": sum(counts),
        "panels_per_page": {
            "values": counts,
            "min": min(counts) if counts else 0,
            "max": max(counts) if counts else 0,
        },
        "turns": len(turns),
        "turns_protected": sum(1 for p in turns if p["turn_protected"]),
        "flat_runs": _flat_runs(counts),
        "page_budget": list(policy.page_band()) if policy.scope.page_count else None,
    }
    return profile, layout_flags(profile, pages, policy)


def _flat_runs(counts: list[int]) -> list[dict[str, Any]]:
    """Runs of consecutive pages carrying the same panel count."""
    runs: list[dict[str, Any]] = []
    start = 0
    for i in range(1, len(counts) + 1):
        if i < len(counts) and counts[i] == counts[start]:
            continue
        if i - start >= FLAT_RUN:
            runs.append({"from_page": start + 1, "to_page": i, "panels": counts[start]})
        start = i
    return runs


def layout_flags(
    profile: dict[str, Any],
    pages: list[dict[str, Any]],
    policy: RunPolicy,
) -> list[dict[str, Any]]:
    flags: list[dict[str, Any]] = []

    for page in pages:
        if page["panels"] == 0:
            flags.append(
                {
                    "code": "layout_empty_page",
                    "path": str(page.get("beat_id") or ""),
                    "message": f"page {page['page']} carries no panels",
                    "severity": "error",
                }
            )

    for run in profile["flat_runs"]:
        flags.append(
            {
                "code": "layout_flat_grid",
                "path": f"pages {run['from_page']}-{run['to_page']}",
                "message": (
                    f"pages {run['from_page']}–{run['to_page']} all carry {run['panels']} panels — "
                    "a run of identical pages reads as a storyboard, not a comic"
                ),
                "severity": "warning",
            }
        )

    spent = [p for p in pages if p["carries_turn"] and not p["turn_protected"]]
    if spent:
        listed = ", ".join(str(p["page"]) for p in spent[:6])
        flags.append(
            {
                "code": "layout_turn_spent_on_recto",
                "path": "layout",
                "message": (
                    f"{len(spent)} sequence-ending page(s) land on a recto ({listed}) — the reader "
                    "sees the turn beside its own setup, so nothing is withheld across the fold"
                ),
                "severity": "warning",
            }
        )

    if profile["page_budget"]:
        floor, ceiling = profile["page_budget"]
        total = profile["pages"]
        if total < floor or total > ceiling:
            flags.append(
                {
                    "code": "layout_off_signature",
                    "path": "layout",
                    "message": (
                        f"{total} pages against a {floor}–{ceiling} page issue — page count is a "
                        "physical constraint of the format, not a result"
                    ),
                    "severity": "warning",
                }
            )
    return flags
