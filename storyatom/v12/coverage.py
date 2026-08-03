"""Whole-scene cinematography direction and budgeted coverage planning."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from storyatom.v12.budget import request_expansion, reserve
from storyatom.v12.contracts import stable_hash


SLOT_TYPES = {"setup_establishing", "action_onset", "action_impact", "dialogue_speaker", "listener_reaction", "prop_evidence_insert", "environmental_response", "movement_handoff", "transition", "resolve_aftermath"}


class BudgetExpansionRequired(ValueError):
    def __init__(self, ledger: dict[str, Any], amount: int):
        self.ledger = ledger; self.amount = amount
        super().__init__(f"Mandatory coverage requires {amount} additional frame units")


LEGAL_SECTORS = {0, 60, 120, 180, 240, 300}


def direct_scene(scene: dict[str, Any], checkpoints: list[dict[str, Any]], *, six_sector_geography: dict[str, Any]) -> dict[str, Any]:
    """Build a scene shot-plan scaffold. Geometry application is AI-owned.

    Missing establishing sector does not invent north; it flags AI review.
    """
    sectors = set(six_sector_geography.get("sectors") or LEGAL_SECTORS)
    if sectors and not sectors.issubset(LEGAL_SECTORS):
        # Non-legal vocabulary is AI review material; keep declared sectors.
        pass
    establishing_sector = six_sector_geography.get("establishing_sector")
    ai_review_required = establishing_sector not in LEGAL_SECTORS
    body = {
        "id": f"shotplan_{scene['id']}",
        "schema_version": "1.2",
        "scene_id": scene["id"],
        "ordered_event_ids": [event["id"] for beat in scene.get("beats", []) for event in beat.get("events", [])],
        "checkpoint_ids": [row["id"] for row in checkpoints],
        "axis_sector": establishing_sector if establishing_sector in LEGAL_SECTORS else None,
        "screen_direction": "maintain_until_declared_crossing",
        "establishing_geography": deepcopy(six_sector_geography),
        "shot_family_vocabulary": ["wide", "medium", "close", "insert"],
        "shot_scale_curve": ["wide", "medium", "close", "medium"],
        "lens_curve": ["35mm", "50mm", "85mm", "50mm"],
        "movement_strategy": "motivated",
        "focus_reveal_strategy": "cause_then_effect",
        "speaker_listener_strategy": "speaker_then_listener_reaction",
        "reaction_insert_strategy": "obligation_driven",
        "pacing_intensity_curve": [0.2, 0.5, 0.8, 0.4],
        "deliberate_axis_crossings": [],
        "ai_review_required": ai_review_required or bool(six_sector_geography.get("ai_review_required")),
        "geometry_authority": "ai",
    }
    body["plan_hash"] = stable_hash({k: v for k, v in body.items() if k != "plan_hash"})
    return body


def declare_axis_crossing(plan: dict[str, Any], *, event_id: str, from_sector: int, to_sector: int, reestablishment_slot_id: str | None) -> dict[str, Any]:
    if from_sector == to_sector or not reestablishment_slot_id:
        raise ValueError("Deliberate axis crossing requires a distinct sector and re-establishment slot")
    out = deepcopy(plan)
    out["deliberate_axis_crossings"].append({"event_id": event_id, "from_sector": from_sector, "to_sector": to_sector, "reestablishment_slot_id": reestablishment_slot_id})
    out["plan_hash"] = stable_hash({k: v for k, v in out.items() if k != "plan_hash"})
    return out


def _slot(event: dict[str, Any], index: int, kind: str, *, checkpoint_before_id: str | None, checkpoint_after_id: str | None, transition_ids: list[str] | None = None, dialogue_turn_id: str | None = None, dialogue_role: str | None = None) -> dict[str, Any]:
    sectors = event.get("relevant_sectors") or []
    view_sector = sectors[0] if sectors else event.get("view_sector")
    legal = view_sector in LEGAL_SECTORS
    return {
        "id": f"cov_{event['id']}_{index:02d}",
        "event_id": event["id"],
        "order": index,
        "slot_type": kind,
        "view_sector": view_sector if legal else view_sector,
        "ai_review_required": not legal,
        "geometry_note": None if legal else "missing_or_nonlegal_relevant_sector",
        "checkpoint_before_id": checkpoint_before_id,
        "checkpoint_after_id": checkpoint_after_id,
        "transition_ids": list(transition_ids or []),
        "moment_within_event": {"action_onset": "before", "transition": "during", "resolve_aftermath": "after"}.get(kind, "static"),
        "dialogue_turn_id": dialogue_turn_id,
        "dialogue_role": dialogue_role,
        "obligation_ids": [],
        "sealed": True,
    }


def plan_coverage(scene_plan: dict[str, Any], events: list[dict[str, Any]], checkpoints_by_event: dict[str, list[dict[str, Any]]], *, dialogue_coverage: str, ledger: dict[str, Any], deliverable: str = "cinematic_sequence") -> tuple[dict[str, Any], dict[str, Any]]:
    slots: list[dict[str, Any]] = []
    obligations: list[dict[str, Any]] = []
    waivers: list[dict[str, Any]] = []
    for event in events:
        points = checkpoints_by_event.get(event["id"]) or []
        before = next((p for p in points if p["moment"] == "before"), None)
        during = next((p for p in points if p["moment"] == "during"), None)
        after = next((p for p in points if p["moment"] == "after"), None)
        visual = list(event.get("visual_obligations") or [])
        dialogue_ids = list(event.get("dialogue_turn_ids") or [])
        if event.get("nonvisual") and not visual and not dialogue_ids:
            waivers.append({"event_id": event["id"], "reason": "nonvisual_event", "approved": True})
            continue
        event_slots: list[dict[str, Any]] = []
        transfers = [m for m in event.get("mutations", []) + event.get("state_mutations", []) if m.get("kind") == "prop_transfer"]
        if transfers:
            event_slots.append(_slot(event, 1, "action_onset", checkpoint_before_id=before and before["id"], checkpoint_after_id=before and before["id"]))
            prior_point = before
            for transfer in transfers:
                transition_point = next((point for point in points if transfer["id"] in (point.get("transition_ids") or [])), None)
                if not transition_point:
                    raise ValueError(f"Transfer {transfer['id']} lacks its own intra-event checkpoint")
                event_slots.append(_slot(event, len(event_slots) + 1, "transition", checkpoint_before_id=prior_point and prior_point["id"], checkpoint_after_id=transition_point["id"], transition_ids=[transfer["id"]]))
                prior_point = transition_point
            event_slots.append(_slot(event, len(event_slots) + 1, "resolve_aftermath", checkpoint_before_id=after and after["id"], checkpoint_after_id=after and after["id"]))
        elif visual:
            event_slots.append(_slot(event, 1, "action_impact", checkpoint_before_id=before and before["id"], checkpoint_after_id=after and after["id"]))
        for turn_id in dialogue_ids:
            order = len(event_slots) + 1
            phase = (event.get("dialogue_phases") or {}).get(turn_id, "before")
            if phase == "after":
                dialogue_point = after
            elif phase.startswith("during:"):
                transition_id = phase.split(":", 1)[1]
                dialogue_point = next((point for point in points if transition_id in (point.get("transition_ids") or [])), None)
                if not dialogue_point:
                    raise ValueError(f"Dialogue {turn_id} cites an unknown transition checkpoint")
            else:
                dialogue_point = before
            event_slots.append(_slot(event, order, "dialogue_speaker", checkpoint_before_id=dialogue_point and dialogue_point["id"], checkpoint_after_id=dialogue_point and dialogue_point["id"], dialogue_turn_id=turn_id, dialogue_role="speaker"))
            if dialogue_coverage in {"speaker_and_reaction", "exhaustive"}:
                reaction_point = after or dialogue_point
                event_slots.append(_slot(event, order + 1, "listener_reaction", checkpoint_before_id=reaction_point and reaction_point["id"], checkpoint_after_id=reaction_point and reaction_point["id"], dialogue_turn_id=turn_id, dialogue_role="listener"))
        for obligation in visual:
            oid = f"obligation_{event['id']}_{len(obligations)+1:02d}"
            obligations.append({"id": oid, "event_id": event["id"], "description": obligation, "mandatory": True, "coverage_slot_ids": [row["id"] for row in event_slots]})
            for row in event_slots:
                row["obligation_ids"].append(oid)
        slots.extend(event_slots)
    if deliverable == "comic_issue":
        for panel_index, slot in enumerate(slots, start=1):
            slot.update({"medium_unit": "panel", "page_number": (panel_index - 1) // 5 + 1, "panel_number": (panel_index - 1) % 5 + 1})
            if slot.get("dialogue_turn_id"):
                slot["balloon_order"] = panel_index
    needed = len(slots)
    try:
        updated = reserve(ledger, "frame", needed)
    except ValueError as exc:
        remaining = ledger["allocations"]["frame"]["allocated"] - ledger["allocations"]["frame"]["consumed"]
        amount = max(1, needed - remaining)
        pending = request_expansion(ledger, "frame", amount, "mandatory visual/dialogue coverage")
        raise BudgetExpansionRequired(pending, amount) from exc
    return {"schema_version": "1.2", "deliverable": deliverable, "scene_plan_id": scene_plan["id"], "scene_id": scene_plan["scene_id"], "sealed": True, "coverage_slots": slots, "obligations": obligations, "waivers": waivers}, updated
