"""Authored frame-slot identity for the director frames lane.

Story Atom v1.5 picture units are event CIDs (``evt_*``). Coverage and the
production board are keyed by frame slots such as ``scene_0001_003``. Recovery
copied event lists onto ``retryTargets``; the frames lane then refused the
whole retry. Harbor Glass parked after 2/29 accepted frames because of that
namespace mismatch, not because ``scene_0001_003`` was absent from coverage.

Every frames-lane writer must go through this adapter so no project can persist
``evt_*`` as production ``only=`` / ``retryTargets``.
"""
from __future__ import annotations

import json
from pathlib import Path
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
    """Convert recovery event CIDs into the lane's authored frame IDs.

    ``only`` is a frame-lane contract, not a Story Atom event contract. Keep
    this conversion deterministic and fail closed if malformed coverage maps
    one event to more than one authored slot.
    """
    event_to_frame = {}
    for intent in frame_intents or ():
        frame_id = str(intent.get('frame_id') or '').strip()
        if not frame_id:
            continue
        for event_id in event_ids_from_frame_intent(intent):
            prior = event_to_frame.get(event_id)
            if prior and prior != frame_id:
                raise DirectorInputError(
                    f'Event {event_id} maps to multiple authored frame slots'
                )
            event_to_frame[event_id] = frame_id
    if selected_ids is None:
        return []
    if isinstance(selected_ids, (str, bytes)):
        selected_ids = [selected_ids]
    normalized: list[str] = []
    for target in selected_ids:
        text = str(target).strip()
        if text:
            normalized.append(event_to_frame.get(text, text))
    return list(dict.fromkeys(normalized))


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
    event_to_frame: dict[str, str] = {}
    for intent in frame_intents or ():
        frame_id = str(intent.get('frame_id') or '').strip()
        if not frame_id:
            continue
        for event_id in event_ids_from_frame_intent(intent):
            prior = event_to_frame.get(event_id)
            if prior and prior != frame_id:
                raise DirectorInputError(f'Event {event_id} maps to multiple authored frame slots')
            event_to_frame[event_id] = frame_id
    mapped: list[str] = []
    unresolved: list[str] = []
    for raw in selected:
        target = str(raw or '').strip()
        if not target:
            continue
        if is_story_atom_event_cid(target):
            frame_id = event_to_frame.get(target)
            if frame_id:
                mapped.append(frame_id)
            else:
                unresolved.append(target)
        else:
            mapped.append(target)
    return {
        "selected": list(dict.fromkeys(str(item).strip() for item in selected if str(item).strip())),
        "mapped": list(dict.fromkeys(mapped)),
        "unresolved": list(dict.fromkeys(unresolved)),
    }


def sanitize_frame_lane_targets(
    selected_ids, frame_intents=None, *, fail_closed: bool = False
) -> list[str] | None:
    """Frame-lane retry scope, or None to continue every unaccepted slot.

    By default, unmapped ``evt_*`` IDs are dropped for compatibility with
    legacy retry discovery. The authoritative production-run adapter passes
    ``fail_closed=True``: an event target without an authored coverage mapping
    must stop before paid dispatch rather than widening the retry to every
    unfinished frame.
    """
    if selected_ids is None:
        return None
    adapted = adapt_frame_retry_targets(selected_ids, frame_intents or ())
    mapped = adapted["mapped"]
    unresolved = adapted["unresolved"]
    if fail_closed and unresolved:
        raise DirectorInputError(
            "Story Atom retry target has no authored frame slot in current coverage: "
            + ", ".join(dict.fromkeys(unresolved))
        )
    return mapped or None


def load_frame_intents_from_project(project_dir) -> list[dict]:
    """Read authored frame intents from a hydrated production intent tree."""
    root = Path(project_dir) / "ms" / "production" / "intent"
    if not root.is_dir():
        return []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            continue
        intents = data.get("frame_intents") if isinstance(data, dict) else None
        if isinstance(intents, list):
            return intents
    return []


def adapt_frame_generation_payload(payload: dict[str, Any], frame_intents=None) -> dict[str, Any]:
    """Rewrite a frames job payload onto coverage frame_ids.

    Media CLI and Story Atom recovery identify failed pictures by ``evt_*``.
    The production job must not store those as ``retryTargets`` or failed ids,
    or the next claim poisons ``only=`` for every project.
    """
    if not isinstance(payload, dict):
        return payload
    updated = dict(payload)
    intents = list(frame_intents or ())
    for key in ("retryTargets", "retry_targets", "failedItemIds"):
        value = updated.get(key)
        if not isinstance(value, list):
            continue
        mapped = sanitize_frame_lane_targets(value, intents)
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
            mapped = sanitize_frame_lane_targets([raw], intents) if raw else None
            if mapped:
                if is_story_atom_event_cid(str(raw or "")):
                    row["event_cid"] = str(raw).strip()
                row["id"] = mapped[0]
                row.pop("cid", None)
            elif is_story_atom_event_cid(str(raw or "")):
                row["event_cid"] = str(raw).strip()
                row.pop("id", None)
                row.pop("cid", None)
            rewritten.append(row)
        updated[key] = rewritten
    return updated
