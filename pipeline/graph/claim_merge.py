"""S2 — Deterministic merge of Bible + Story claims (§3.3).

Rules:
- Story id refs must resolve against bible entity ids (post-arbitration).
- Unresolvable ref → auto-add provisional bible entry (never drop, never fuzzy).
- Semantic tension → claim_tension note; not merge-blocking.
"""

from __future__ import annotations

from typing import Any, Optional

from pipeline.graph.claim_schemas import (
    BibleClaim,
    BibleEntityClaim,
    StoryClaim,
    parse_bible_claim,
    parse_story_claim,
)


def _guess_kind(entity_id: str) -> str:
    eid = (entity_id or "").strip().lower()
    if eid.startswith("loc_") or eid.startswith("location_"):
        return "location"
    if eid.startswith("prop_"):
        return "prop"
    return "cast"


def _display_from_id(entity_id: str) -> str:
    eid = (entity_id or "").strip()
    for prefix in ("cast_", "loc_", "prop_", "location_"):
        if eid.lower().startswith(prefix):
            slug = eid[len(prefix) :]
            return slug.replace("_", " ").title() or eid
    return eid.replace("_", " ").title() or eid


def apply_arbitration_to_entity_ids(bible: BibleClaim) -> set[str]:
    """Ids that remain after drop/merge arbitration (entities list is authority)."""
    living = bible.entity_ids()
    for arb in bible.arbitration:
        if arb.action == "drop" and arb.candidate_id in living:
            # If still in entities list, leave it — entities list wins after agent edit
            pass
        if arb.action == "merge" and arb.into_id:
            living.add(arb.into_id)
    return living


def merge_claims(
    bible: Any,
    story: Any,
    *,
    census_ids: Optional[set[str]] = None,
) -> dict[str, Any]:
    """Merge bible + story claims into a resolved package for claim_builder.

    Returns::

        {
          "bible": BibleClaim (possibly with provisional entities added),
          "story": StoryClaim,
          "provisional_ids": [...],
          "claim_tensions": [...],
          "resolved_entity_ids": set-as-list,
          "unresolved_fixed": [...],  # refs that became provisional
        }
    """
    b = parse_bible_claim(bible)
    s = parse_story_claim(story)
    known = set(b.entity_ids())
    if census_ids:
        known |= {str(x).strip() for x in census_ids if str(x).strip()}

    provisional: list[str] = []
    tensions: list[dict[str, Any]] = list(
        {"entity_id": e.id, "notes": list(e.claim_tensions)}
        for e in b.entities
        if e.claim_tensions
    )
    unresolved_fixed: list[str] = []

    for ref in sorted(s.all_entity_refs()):
        if ref in known:
            continue
        # Auto-add provisional bible entry
        kind = _guess_kind(ref)
        entity = BibleEntityClaim(
            id=ref,
            kind=kind,  # type: ignore[arg-type]
            display_name=_display_from_id(ref),
            role="provisional",
            narrative_function="auto-added from story claim unresolvable ref",
            provisional=True,
            fields_to_enrich=["appearance"] if kind == "cast" else ["description"],
        )
        b.entities.append(entity)
        known.add(ref)
        provisional.append(ref)
        unresolved_fixed.append(ref)

    # Semantic tension hooks (story cast present with bible drop arbitration)
    dropped = {
        a.candidate_id
        for a in b.arbitration
        if a.action == "drop" and a.candidate_id
    }
    for ref in s.all_entity_refs():
        if ref in dropped:
            tensions.append(
                {
                    "entity_id": ref,
                    "kind": "story_uses_dropped_census",
                    "note": "Story claim references id bible arbitration dropped",
                }
            )
            # Ensure entity exists as provisional if not already
            if ref not in b.entity_ids():
                b.entities.append(
                    BibleEntityClaim(
                        id=ref,
                        kind=_guess_kind(ref),  # type: ignore[arg-type]
                        display_name=_display_from_id(ref),
                        provisional=True,
                        claim_tensions=["story_uses_dropped_census"],
                    )
                )
                provisional.append(ref)
                known.add(ref)

    return {
        "bible": b,
        "story": s,
        "provisional_ids": sorted(set(provisional)),
        "claim_tensions": tensions,
        "resolved_entity_ids": sorted(known),
        "unresolved_fixed": sorted(set(unresolved_fixed)),
    }


__all__ = [
    "apply_arbitration_to_entity_ids",
    "merge_claims",
]
