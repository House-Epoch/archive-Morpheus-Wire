"""AI-first cinematic orchestration — scaffolds only assign IDs and structure.

Semantic meaning (state, coverage 0..N, direction, REP, prompts) is authored by
AI roles or preserved from agent event fields. Helpers never act as creative
acceptance authority.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from storyatom.v12.contracts import stable_hash

LEGAL_SECTORS = (0, 60, 120, 180, 240, 300)


def soft_event_sector(event: dict[str, Any]) -> Any:
    sectors = event.get("relevant_sectors") or []
    if sectors:
        return sectors[0]
    return event.get("view_sector")  # may be None — do not invent north


def soft_checkpoints_for_event(
    event: dict[str, Any],
    *,
    timeline_id: str = "main",
    sequence: int,
    cast: dict[str, Any],
    props: dict[str, Any],
) -> list[dict[str, Any]]:
    """AI-authored meaning preferred; scaffold before/after from event fields."""
    eid = event.get("id") or f"event_{sequence}"
    mutations = list(event.get("state_mutations") or event.get("mutations") or [])
    # Soft apply: only structural holder/condition pointers when present; never raise.
    after_cast = deepcopy(cast)
    after_props = deepcopy(props)
    for mut in mutations:
        if not isinstance(mut, dict):
            continue
        kind = mut.get("kind") or ""
        if kind in {"prop_transfer", "prop_holder"} and mut.get("prop_id"):
            pid = mut["prop_id"]
            row = dict(after_props.get(pid) or {"prop_id": pid})
            if mut.get("to_holder_id") or mut.get("holder_id") or mut.get("after"):
                row["holder_id"] = mut.get("to_holder_id") or mut.get("holder_id") or mut.get("after")
            after_props[pid] = row
        if kind in {"prop_condition"} and mut.get("prop_id"):
            pid = mut["prop_id"]
            row = dict(after_props.get(pid) or {"prop_id": pid})
            row["condition_state_id"] = mut.get("after") or mut.get("condition_state_id") or row.get("condition_state_id")
            after_props[pid] = row
        if kind in {"cast_axis", "cast_state"} and mut.get("cast_id"):
            cid = mut["cast_id"]
            row = dict(after_cast.get(cid) or {"cast_id": cid})
            field = mut.get("field") or "condition_state_id"
            if mut.get("after") is not None:
                row[field] = mut.get("after")
            after_cast[cid] = row

    before = {
        "id": f"ckpt_{eid}_before",
        "schema_version": "1.2",
        "timeline_id": timeline_id,
        "story_time_id": f"story_time_{timeline_id}",
        "sequence": sequence,
        "event_id": eid,
        "moment": "before",
        "cast": deepcopy(cast),
        "props": deepcopy(props),
        "transient": {},
        "transition_ids": [],
        "authority": "ai_state_inference",
    }
    during_list: list[dict[str, Any]] = []
    for i, mut in enumerate(mutations):
        mid = mut.get("id") if isinstance(mut, dict) else None
        mid = mid or f"mut_{eid}_{i}"
        during_list.append(
            {
                "id": f"ckpt_{eid}_during_{i}",
                "schema_version": "1.2",
                "timeline_id": timeline_id,
                "story_time_id": f"story_time_{timeline_id}",
                "sequence": sequence + i + 1,
                "event_id": eid,
                "moment": "during",
                "cast": deepcopy(after_cast if i == len(mutations) - 1 else cast),
                "props": deepcopy(after_props if i == len(mutations) - 1 else props),
                "transient": {},
                "transition_ids": [mid],
                "transition_index": i,
                "authority": "ai_state_inference",
            }
        )
    after = {
        "id": f"ckpt_{eid}_after",
        "schema_version": "1.2",
        "timeline_id": timeline_id,
        "story_time_id": f"story_time_{timeline_id}",
        "sequence": sequence + max(1, len(mutations)),
        "event_id": eid,
        "moment": "after",
        "cast": after_cast,
        "props": after_props,
        "transient": {},
        "transition_ids": [],
        "authority": "ai_state_inference",
    }
    return [before, *during_list, after]


def soft_coverage_for_event(
    event: dict[str, Any],
    checkpoints: list[dict[str, Any]],
    *,
    dialogue_coverage: str = "speaker_and_reaction",
) -> list[dict[str, Any]]:
    """Zero-to-many slots from event content — AI may replace entirely.

    Returns empty list for nonvisual events without obligations (AI waiver).
    """
    eid = event.get("id")
    if not eid:
        return []
    visual = list(event.get("visual_obligations") or [])
    dialogue_ids = list(event.get("dialogue_turn_ids") or [])
    if event.get("nonvisual") and not visual and not dialogue_ids:
        return []  # zero frames — AI waiver

    before = next((p for p in checkpoints if p.get("moment") == "before"), None)
    after = next((p for p in checkpoints if p.get("moment") == "after"), None)
    during = [p for p in checkpoints if p.get("moment") == "during"]
    sector = soft_event_sector(event)
    slots: list[dict[str, Any]] = []
    order = 1

    def add(kind: str, ck_before: dict | None, ck_after: dict | None, **extra: Any) -> None:
        nonlocal order
        slots.append(
            {
                "id": f"cov_{eid}_{order:02d}",
                "event_id": eid,
                "order": order,
                "slot_type": kind,
                "view_sector": sector,
                "ai_review_required": sector not in LEGAL_SECTORS,
                "geometry_authority": "ai",
                "checkpoint_before_id": ck_before and ck_before.get("id"),
                "checkpoint_after_id": ck_after and ck_after.get("id"),
                "transition_ids": list(extra.get("transition_ids") or []),
                "moment_within_event": extra.get("moment_within_event", "static"),
                "dialogue_turn_id": extra.get("dialogue_turn_id"),
                "dialogue_role": extra.get("dialogue_role"),
                "obligation_ids": list(extra.get("obligation_ids") or []),
                "sealed": True,
                "authority": "ai_coverage_planner",
            }
        )
        order += 1

    # Action / visual spine
    if during:
        add("action_onset", before, before, moment_within_event="before")
        for d in during:
            add(
                "transition",
                before,
                d,
                transition_ids=list(d.get("transition_ids") or []),
                moment_within_event="during",
            )
        add("resolve_aftermath", after, after, moment_within_event="after")
    elif visual:
        add("action_impact", before, after, moment_within_event="static")
    elif not dialogue_ids:
        # Minimal one frame so the event remains representable if AI left sparse
        add("action_impact", before, after, moment_within_event="static")

    for turn_id in dialogue_ids:
        add(
            "dialogue_speaker",
            before or after,
            before or after,
            dialogue_turn_id=turn_id,
            dialogue_role="speaker",
            moment_within_event="before",
        )
        if dialogue_coverage in {"speaker_and_reaction", "exhaustive"}:
            add(
                "listener_reaction",
                after or before,
                after or before,
                dialogue_turn_id=turn_id,
                dialogue_role="listener",
                moment_within_event="after",
            )
    return slots


def soft_scene_plan(scene: dict[str, Any], events: list[dict[str, Any]], checkpoints: list[dict[str, Any]]) -> dict[str, Any]:
    sector = next((soft_event_sector(ev) for ev in events if soft_event_sector(ev) is not None), None)
    body = {
        "id": f"shotplan_{scene.get('id')}",
        "schema_version": "1.2",
        "scene_id": scene.get("id"),
        "ordered_event_ids": [ev.get("id") for ev in events if ev.get("id")],
        "checkpoint_ids": [c.get("id") for c in checkpoints if c.get("id")],
        "axis_sector": sector if sector in LEGAL_SECTORS else None,
        "establishing_sector": sector,
        "ai_review_required": sector not in LEGAL_SECTORS,
        "geometry_authority": "ai",
        "authority": "ai_scene_cinematography_director",
        "shot_family_vocabulary": ["wide", "medium", "close", "insert"],
        "screen_direction": "maintain_until_declared_crossing",
    }
    body["plan_hash"] = stable_hash({k: v for k, v in body.items() if k != "plan_hash"})
    return body


def cast_prop_maps_from_world(world: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    cast: dict[str, Any] = {}
    for row in world.get("cast") or []:
        if not isinstance(row, dict) or not row.get("id"):
            continue
        age = (row.get("ages") or [{}])[0]
        state = (age.get("states") or [{}])[0] if isinstance(age, dict) else {}
        cast[row["id"]] = {
            "cast_id": row["id"],
            "age_id": (age or {}).get("id") or (age or {}).get("age_id"),
            "wardrobe_state_id": (state or {}).get("wardrobe_state_id") or (state or {}).get("id"),
            "condition_state_id": (state or {}).get("condition_state_id"),
            "grooming_state_id": (state or {}).get("grooming_state_id"),
            "transformation_state_id": (state or {}).get("transformation_state_id"),
        }
    props: dict[str, Any] = {}
    for row in world.get("props") or []:
        if not isinstance(row, dict) or not row.get("id"):
            continue
        props[row["id"]] = {
            "prop_id": row["id"],
            "holder_id": row.get("holder_id"),
            "condition_state_id": row.get("condition_state_id")
            or ((row.get("appearance") or {}).get("active_state_id")),
            "location_id": row.get("location_id"),
            "container_id": row.get("container_id"),
            "visible": row.get("visible", True),
        }
    return cast, props


def compile_ai_cinematic(
    *,
    world: dict[str, Any],
    scenes: list[dict[str, Any]],
    beats_doc: dict[str, Any],
    dialogue_coverage: str = "speaker_and_reaction",
    ai_state: dict[str, Any] | None = None,
    ai_director: dict[str, Any] | None = None,
    ai_coverage: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build state checkpoints, scene plans, and coverage slots under AI authority.

    Prefer AI role payloads when they supply checkpoints/slots/plans; otherwise
    soft-scaffold from event fields without deterministic semantic rejection.
    """
    scene_by_id = {row["id"]: row for row in scenes if isinstance(row, dict) and row.get("id")}
    cast_map, prop_map = cast_prop_maps_from_world(world)
    all_checkpoints: list[dict[str, Any]] = []
    all_slots: list[dict[str, Any]] = []
    all_waivers: list[dict[str, Any]] = []
    all_obligations: list[dict[str, Any]] = []
    scene_plans: list[dict[str, Any]] = []
    seq = 0
    timeline_cast = deepcopy(cast_map)
    timeline_props = deepcopy(prop_map)

    # Prefer wholesale AI coverage if present
    if isinstance(ai_coverage, dict) and isinstance(ai_coverage.get("coverage_slots"), list) and ai_coverage["coverage_slots"]:
        slots = ai_coverage["coverage_slots"]
        for slot in slots:
            if isinstance(slot, dict):
                slot = dict(slot)
                slot.setdefault("sealed", True)
                slot.setdefault("authority", "ai_coverage_planner")
                all_slots.append(slot)
        if isinstance(ai_coverage.get("waivers"), list):
            all_waivers.extend(ai_coverage["waivers"])
        if isinstance(ai_coverage.get("obligations"), list):
            all_obligations.extend(ai_coverage["obligations"])

    # Prefer AI state checkpoints if present
    if isinstance(ai_state, dict) and isinstance(ai_state.get("checkpoints"), list) and ai_state["checkpoints"]:
        all_checkpoints = [dict(c) for c in ai_state["checkpoints"] if isinstance(c, dict)]

    scene_order = {
        row["id"]: int(row.get("order") or row.get("number") or index + 1)
        for index, row in enumerate(scenes)
        if isinstance(row, dict) and row.get("id")
    }

    for scene_id, scene_beats in sorted(
        (beats_doc.get("by_scene") or {}).items(),
        key=lambda item: (scene_order.get(item[0], 10**9), item[0]),
    ):
        events = [event for beat in (scene_beats.get("beats") or []) for event in (beat.get("events") or []) if isinstance(event, dict)]
        scene = scene_by_id.get(scene_id) or {"id": scene_id, "beats": scene_beats.get("beats") or []}
        scene_ckpts: list[dict[str, Any]] = []
        for event in events:
            if not all_checkpoints or not any(c.get("event_id") == event.get("id") for c in all_checkpoints):
                ckpts = soft_checkpoints_for_event(
                    event,
                    timeline_id="main",
                    sequence=seq,
                    cast=timeline_cast,
                    props=timeline_props,
                )
                seq = ckpts[-1]["sequence"] + 1 if ckpts else seq + 1
                # advance timeline soft state
                if ckpts:
                    timeline_cast = deepcopy(ckpts[-1].get("cast") or timeline_cast)
                    timeline_props = deepcopy(ckpts[-1].get("props") or timeline_props)
                    all_checkpoints.extend(ckpts)
                    scene_ckpts.extend(ckpts)
            else:
                scene_ckpts.extend([c for c in all_checkpoints if c.get("event_id") == event.get("id")])

            if not all_slots or not any(s.get("event_id") == event.get("id") for s in all_slots):
                event_ckpts = [c for c in all_checkpoints if c.get("event_id") == event.get("id")]
                slots = soft_coverage_for_event(event, event_ckpts, dialogue_coverage=dialogue_coverage)
                if not slots:
                    all_waivers.append(
                        {
                            "event_id": event.get("id"),
                            "reason": "ai_zero_frame_or_nonvisual",
                            "approved": True,
                            "authority": "ai_coverage_planner",
                        }
                    )
                else:
                    all_slots.extend(slots)

        # Director plan
        plan = None
        if isinstance(ai_director, dict):
            plans = ai_director.get("scene_shot_plans") or ai_director.get("plans") or []
            plan = next((p for p in plans if isinstance(p, dict) and p.get("scene_id") == scene_id), None)
        if not plan:
            plan = soft_scene_plan(scene, events, scene_ckpts)
        scene_plans.append(plan)

    return {
        "checkpoints": all_checkpoints,
        "coverage_slots": all_slots,
        "waivers": all_waivers,
        "obligations": all_obligations,
        "scene_shot_plans": scene_plans,
        "cast": timeline_cast,
        "props": timeline_props,
        "authority": "ai",
    }


def merge_ai_role_payload(role_doc: dict[str, Any] | None) -> dict[str, Any]:
    """Normalize AI role artifact (live or stub) to a dict payload."""
    if not isinstance(role_doc, dict):
        return {}
    # strip wire meta
    out = {k: v for k, v in role_doc.items() if k not in {"schema_version", "producer_version", "wire_phase"}}
    return out
