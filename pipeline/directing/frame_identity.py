"""Authored frame-slot identity for the director frames lane.

Story Atom v1.5 picture units are event CIDs (``evt_*``). Coverage and the
production board are keyed by frame slots such as ``scene_0001_003``. Recovery
copied event lists onto ``retryTargets``; the frames lane then refused the
whole retry. Harbor Glass parked after 2/29 accepted frames because of that
namespace mismatch, not because ``scene_0001_003`` was absent from coverage.

Source evt identities remain valid provenance. Resolve them against exact cloud
coverage before binding executable scope. An event that no frame intent names
is not a slot, so it does not cancel the slots that did map. A scope that maps
to nothing, or an id that is not an event, still fails closed.
"""
from __future__ import annotations

from typing import Any

from pipeline.directing.prompts import DirectorInputError


def is_story_atom_event_cid(value: str) -> bool:
    return str(value or '').strip().startswith('evt_')


def event_ids_from_frame_intent(intent: dict) -> list[str]:
    """Story Atom event CIDs attached to one authored frame intent.

    Live coverage uses ``evt_ids`` (a list). Older envelopes used singular
    ``evt_id`` / ``event_id``.
    """
    collected: list[str] = []
    raw_ids = intent.get('evt_ids')
    if isinstance(raw_ids, (list, tuple)):
        collected.extend(raw_ids)
    elif raw_ids:
        collected.append(raw_ids)
    for key in ('evt_id', 'event_id'):
        value = intent.get(key)
        if value:
            collected.append(value)
    return [text for item in collected if (text := str(item or '').strip())]


def normalize_frame_only_targets(selected_ids, frame_intents) -> list[str]:
    """Resolve explicit scope with the same strict adapter used at claim."""
    return sanitize_frame_lane_targets(selected_ids, frame_intents) or []


def adapt_frame_retry_targets(selected_ids, frame_intents) -> dict[str, list[str]]:
    """Return the auditable event-to-frame adaptation for one retry scope.

    The returned lists are derived from the same authored coverage snapshot:
    ``mapped`` is safe to pass as the frames lane's ``only`` scope and
    ``unresolved`` must be treated as a contract error by an authoritative
    caller.  Keeping both lists avoids the old lossy ``zip`` validation, which
    could hide an unmapped event after a duplicate target had been collapsed.
    """
    if selected_ids is None:
        return {"selected": [], "mapped": [], "unresolved": []}
    selected = [selected_ids] if isinstance(selected_ids, (str, bytes)) else list(selected_ids)
    frame_ids = set()
    event_to_frame: dict[str, str] = {}
    for intent in frame_intents or ():
        frame_id = str(intent.get('frame_id') or '').strip()
        if not frame_id:
            continue
        frame_ids.add(frame_id)
        for event_id in event_ids_from_frame_intent(intent):
            prior = event_to_frame.get(event_id)
            if prior and prior != frame_id:
                raise DirectorInputError(f'Event {event_id} maps to multiple authored frame slots')
            event_to_frame[event_id] = frame_id
    mapped: list[str] = []
    unresolved: list[str] = []
    for raw in selected:
        if not isinstance(raw, str) or not raw.strip():
            raise DirectorInputError('Retry targets must be nonempty string identities')
        target = raw.strip()
        if is_story_atom_event_cid(target):
            frame_id = event_to_frame.get(target)
            if frame_id:
                mapped.append(frame_id)
            else:
                unresolved.append(target)
        elif target in frame_ids:
            mapped.append(target)
        else:
            unresolved.append(target)
    return {
        "selected": list(dict.fromkeys(str(item).strip() for item in selected if str(item).strip())),
        "mapped": list(dict.fromkeys(mapped)),
        "unresolved": list(dict.fromkeys(unresolved)),
    }


def sanitize_frame_lane_targets(
    selected_ids, frame_intents=None, *, fail_closed: bool = True
) -> list[str] | None:
    """Resolve exact coverage scope. Deferred readers retain every source ID.

    None alone means unscoped resume. An empty explicit scope stays empty.
    fail_closed=False is for discovery/persistence without cloud coverage, never
    execution: retain the entire original scope if any mapping is unresolved.
    """
    if selected_ids is None:
        return None
    adapted = adapt_frame_retry_targets(selected_ids, frame_intents or ())
    if adapted['unresolved']:
        outside_events = [
            item for item in adapted['unresolved'] if is_story_atom_event_cid(item)
        ]
        other = [
            item for item in adapted['unresolved'] if item not in outside_events
        ]
        # An event that no frame intent names is not a slot in this lane.
        # It must not cancel the slots that did map. A scope that maps to
        # nothing, or an id that is not an event, still fails closed.
        if fail_closed and (other or not adapted['mapped']):
            raise DirectorInputError(
                'Retry target has no authored frame slot in current coverage: '
                + ', '.join(adapted['unresolved']))
        if fail_closed:
            return adapted['mapped']
        return adapted['selected']
    return adapted['mapped']


def adapt_frame_generation_payload(payload: dict[str, Any], frame_intents=None) -> dict[str, Any]:
    """Rewrite a frames job payload onto coverage frame_ids.

    Media CLI and Story Atom recovery identify failed pictures by ``evt_*``.
    With exact coverage supplied, persist production slot IDs. Without it,
    preserve source identities for strict cloud resolution at claim. Never use
    local directory discovery or erase an unresolved source identity.
    """
    if not isinstance(payload, dict):
        return payload
    updated = dict(payload)
    intents = list(frame_intents or ())
    for key in ("retryTargets", "retry_targets", "failedItemIds"):
        value = updated.get(key)
        if not isinstance(value, list):
            continue
        mapped = sanitize_frame_lane_targets(value, intents, fail_closed=False)
        updated[key] = list(mapped or [])
    for key in ("failedItems", "failed_items"):
        items = updated.get(key)
        if not isinstance(items, list):
            continue
        rewritten: list[Any] = []
        for item in items:
            if not isinstance(item, dict):
                rewritten.append(item)
                continue
            raw = item.get("id") or item.get("cid")
            row = dict(item)
            mapped = sanitize_frame_lane_targets([raw], intents, fail_closed=False) if raw else None
            if mapped and not is_story_atom_event_cid(mapped[0]):
                if is_story_atom_event_cid(str(raw or "")):
                    row["event_cid"] = str(raw).strip()
                row["id"] = mapped[0]
                row.pop("cid", None)
            elif is_story_atom_event_cid(str(raw or "")):
                row["event_cid"] = str(raw).strip()
                # Preserve unresolved identity for exact cloud resolution at claim.
                # Removing it would turn a targeted retry into an unscoped one.
            rewritten.append(row)
        updated[key] = rewritten
    return updated
