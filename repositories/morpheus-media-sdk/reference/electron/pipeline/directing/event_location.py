"""Where a story moment happens, and the reference image that shows it.

Every frame and every clip is grounded in a location reference. Story Atom does
not always name one on the event: a moment can sit in a sublocation
("subloc_night_market_voice_stall") that has no entry of its own, or name its
place only in the line. This resolves the moment to one of the story's
locations, falling back to the nearest moment that has one, and refuses to
let a render go out without that location's reference image.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from pipeline.directing.story_context import StoryContext, _resolve_location_reference


class MissingLocationReference(RuntimeError):
    pass


def _parent_location(token: str, locations: dict[str, Any]) -> Optional[str]:
    """`subloc_night_market_voice_stall` belongs to `loc_night_market`: the longest location body it contains."""
    body = token.split("_", 1)[1] if "_" in token else token
    matches = [lid for lid in locations if lid.split("_", 1)[-1] and lid.split("_", 1)[-1] in body]
    return max(matches, key=len) if matches else None


def _own_location(event: dict[str, Any], locations: dict[str, Any]) -> Optional[str]:
    direct = event.get("location_id")
    if isinstance(direct, str) and direct in locations:
        return direct
    participants = event.get("participants") or []
    tokens = [str(p) for p in participants] if isinstance(participants, list) else []
    tokens += re.findall(r"\b(?:loc|subloc)_[a-z0-9_]+\b", str(event.get("line") or ""), re.IGNORECASE)
    for token in tokens:
        if token in locations:
            return token
    for token in tokens:
        if token.startswith(("subloc_", "loc_")):
            parent = _parent_location(token, locations)
            if parent:
                return parent
    return None


def event_location_id(context: StoryContext, event: dict[str, Any]) -> Optional[str]:
    """The story location this moment happens in; None only when the story has no locations."""
    locations = context.locations or {}
    if not locations:
        return None
    own = _own_location(event, locations)
    if own:
        return own
    events = context.events or []
    index = next((i for i, e in enumerate(events) if e.get("cid") == event.get("cid")), None)
    if index is not None:
        # The nearest moment before, then after, that names its place.
        for neighbour in [*reversed(events[:index]), *events[index + 1:]]:
            found = _own_location(neighbour, locations)
            if found:
                return found
    return next(iter(locations))


def location_reference(project_dir: Path, context: StoryContext, event: dict[str, Any]) -> tuple[str, Path]:
    """(location id, reference image) for a moment. Raises when the place has no reference yet."""
    lid = event_location_id(context, event)
    if not lid:
        raise MissingLocationReference("The story has no locations; every frame and clip needs one.")
    info = context.locations.get(lid) or {}
    rel = info.get("reference_image") or _resolve_location_reference(project_dir, lid)
    path = (project_dir / rel) if rel and not Path(rel).is_absolute() else (Path(rel) if rel else None)
    if not path or not path.is_file():
        name = info.get("name") or lid
        raise MissingLocationReference(f"{name} has no reference image yet; render the location references first.")
    return lid, path


# ---------------------------------------------------------------------------
# Reference plans
# ---------------------------------------------------------------------------

SEEDANCE_MAX_REFERENCES = 14


@dataclass(frozen=True)
class Reference:
    path: Path
    kind: str  # frame | location | cast | prop
    label: str
    entity_id: str = ""


def event_location_ids(context: StoryContext, event: dict[str, Any]) -> list[str]:
    """Every story location a moment touches, in the order the line reaches them."""
    locations = context.locations or {}
    first = event_location_id(context, event)
    if not first:
        return []
    line = str(event.get("line") or "")
    tokens = [str(p) for p in (event.get("participants") or []) if isinstance(p, str)]
    tokens += re.findall(r"\b(?:loc|subloc)_[a-z0-9_]+\b", line, re.IGNORECASE)
    found: list[str] = []
    for token in tokens:
        lid = token if token in locations else (_parent_location(token, locations) if token.startswith(("loc_", "subloc_")) else None)
        if lid and lid not in found:
            found.append(lid)
    if first not in found:
        found.insert(0, first)

    def position(lid: str) -> int:
        hits = [line.find(t) for t in tokens if (t == lid or _parent_location(t, locations) == lid) and t in line]
        hits = [h for h in hits if h >= 0]
        return min(hits) if hits else (0 if lid == first else len(line))
    return sorted(found, key=position)


def _location_images(project_dir: Path, context: StoryContext, lid: str, *, full: bool) -> list[Path]:
    """The location's reference: its full six-view tour when `full`, plus the eye-level plate."""
    project_dir = Path(project_dir).resolve()
    info = context.locations.get(lid) or {}
    images: list[Path] = []
    candidates = []
    if full:
        candidates.append((info.get("tour_family") or {}).get("source_grid") or f"locations/{lid}_grid.png")
    candidates.append(info.get("reference_image") or _resolve_location_reference(project_dir, lid))
    for rel in candidates:
        if not rel:
            continue
        path = project_dir / rel if not Path(rel).is_absolute() else Path(rel)
        if path.is_file() and path not in images:
            images.append(path)
    return images


def reference_plan(project_dir: Path, context: StoryContext, event: dict[str, Any], *,
                   frame: Optional[Path] = None, limit: int = SEEDANCE_MAX_REFERENCES,
                   full_locations: bool = False, opening_only: bool = False) -> list[Reference]:
    """Ordered references for one render: start frame, every location, then cast and props.

    A still is one instant, so `opening_only` keeps just the place the moment starts in.

    Raises MissingLocationReference when no location the moment touches has an image.
    """
    from pipeline.directing.story_context import _resolve_cast_reference, _resolve_prop_reference

    project_dir = Path(project_dir).resolve()
    plan: list[Reference] = []

    def add(path: Optional[Path | str], kind: str, label: str, entity_id: str = "") -> None:
        if not path:
            return
        p = project_dir / path if not Path(path).is_absolute() else Path(path)
        if p.is_file() and all(r.path != p for r in plan) and len(plan) < limit:
            plan.append(Reference(p, kind, label, entity_id))

    if frame:
        add(frame, "frame", "opening frame")
    places = event_location_ids(context, event)
    for lid in places[:1] if opening_only else places:
        name = (context.locations.get(lid) or {}).get("name") or lid
        for image in _location_images(project_dir, context, lid, full=full_locations):
            add(image, "location", name, lid)
    if not any(r.kind == "location" for r in plan):
        location_reference(project_dir, context, event)  # raises with the place's name
    for cid in event.get("cast_ids") or []:
        info = context.cast.get(cid) or {}
        add(info.get("reference_image") or _resolve_cast_reference(project_dir, cid), "cast", info.get("name") or cid, cid)
    for pid in event.get("prop_ids") or []:
        info = context.props.get(pid) or {}
        add(info.get("reference_image") or _resolve_prop_reference(project_dir, pid), "prop", info.get("name") or pid, pid)
    return plan


def describe_references(plan: list[Reference]) -> str:
    """Name every reference by its file, so the prompt can point at it."""
    roles = {"frame": "opening frame — start exactly here", "location": "location", "cast": "character", "prop": "prop"}
    lines = [f"image {i} = {ref.path.name}: {ref.label} ({roles[ref.kind]})" if ref.kind != "frame"
             else f"image {i} = {ref.path.name}: {roles['frame']}" for i, ref in enumerate(plan, 1)]
    return "Reference images: " + "; ".join(lines) + "."


def reference_timeline(plan: list[Reference], duration: float) -> str:
    """Timestamped beats: each location gets its share of the clip, in order; people and props stay throughout."""
    places: list[tuple[str, list[str]]] = []
    for ref in plan:
        if ref.kind == "location":
            if places and places[-1][0] == ref.label:
                places[-1][1].append(ref.path.name)
            else:
                places.append((ref.label, [ref.path.name]))
    if not places:
        return ""
    span = duration / len(places)
    beats = [f"{i * span:.1f}s–{(i + 1) * span:.1f}s: {label} ({', '.join(files)})" for i, (label, files) in enumerate(places)]
    present = [f"{ref.label} ({ref.path.name})" for ref in plan if ref.kind in ("cast", "prop")]
    if present:
        beats.append(f"0.0s–{duration:.1f}s throughout: " + "; ".join(present))
    return "Timeline: " + " | ".join(beats) + "."
