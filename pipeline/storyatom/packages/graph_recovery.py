"""Mechanical fallback from already-authored Story Atom graph facts.

Wave 1–3.5 writes locations, cast, props, and frames onto the graph. Later
clip packages sometimes omit a plate or name a place-view cell
(``loc_*_orb_000``) as ``location_reference``. That is a packaging miss, not
a missing story fact.

This module only indexes pointers the graph already carries. It does not
rewrite the package, flip ``provider_ready``, pick a location or state when
frames disagree, or invent a cid wave 1–3 never authored.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Collection, Iterable

_PLACE_VIEW_SUFFIX = re.compile(r"_(orb|rad)_(\d{3})$")


@dataclass(frozen=True)
class AuthoredFrameFacts:
    locations: frozenset[str] = field(default_factory=frozenset)
    state_ids: frozenset[str] = field(default_factory=frozenset)
    extra_ids: frozenset[str] = field(default_factory=frozenset)
    prop_ids: frozenset[str] = field(default_factory=frozenset)
    prop_modes: frozenset[str] = field(default_factory=frozenset)
    cast_states: frozenset[tuple[str, str]] = field(default_factory=frozenset)


def split_authored_place_view(reference_id: str) -> tuple[str, str] | None:
    """Split ``loc_studio_orb_000`` into ``(loc_studio, orb_000)``.

    Returns None when the token is already a location or is not a degree view.
    """
    token = str(reference_id or "").strip()
    if not token.startswith(("loc_", "subloc_")):
        return None
    match = _PLACE_VIEW_SUFFIX.search(token)
    if not match:
        return None
    parent = token[: match.start()]
    if not parent.startswith(("loc_", "subloc_")):
        return None
    return parent, f"{match.group(1)}_{match.group(2)}"


def recover_place_keys(
    reference_id: str,
    authored_locations: Collection[str],
) -> dict[str, str] | None:
    """Map a place-view reference onto the graph's authored location.

    The parent must already appear on the clip's wave 1–3 frames or scene.
    """
    split = split_authored_place_view(reference_id)
    if split is None:
        return None
    parent, view_id = split
    authored = {
        str(item).strip()
        for item in authored_locations
        if str(item).strip().startswith(("loc_", "subloc_"))
    }
    if parent not in authored:
        return None
    return {
        "cid": parent,
        "location_id": parent,
        "view_id": view_id,
        "reference_id": str(reference_id).strip(),
        "recovered_from": "graph",
    }


def authored_locations_for_package(
    project_dir: Path | str,
    package: dict[str, Any],
) -> frozenset[str]:
    """Locations already authored on this clip's frames or container."""
    return authored_frame_facts(project_dir, package).locations


def authored_frame_facts(
    project_dir: Path | str,
    package: dict[str, Any],
) -> AuthoredFrameFacts:
    """Wave 1–3.5 pointers already authored on this clip's frames or scene."""
    try:
        from pipeline.storyatom.graph_handle import PictureUnit, open_story_atom_graph

        sa = open_story_atom_graph(project_dir)
    except Exception:
        return AuthoredFrameFacts()
    graph = getattr(sa, "graph", None)
    if not isinstance(graph, dict) or not graph.get("nodes"):
        return AuthoredFrameFacts()

    frame_ids = _package_frame_ids(package)
    pictures = {picture.cid: picture for picture in sa.pictures()}
    locations: list[str] = []
    state_ids: list[str] = []
    extra_ids: list[str] = []
    prop_ids: list[str] = []
    prop_modes: list[str] = []
    cast_states: list[tuple[str, str]] = []

    for frame_id in frame_ids:
        picture = pictures.get(frame_id)
        if picture is None:
            node = sa.node(frame_id) or {}
            picture = PictureUnit(
                cid=frame_id,
                kind="frame",
                location_id=str(node.get("location") or node.get("location_id") or ""),
                image_cid=str(node.get("image_cid") or ""),
            )
        token = sa._place_cid(picture.location_id) or str(picture.location_id or "").strip()
        if not token:
            node = sa.node(frame_id) or {}
            fields = node.get("fields") if isinstance(node.get("fields"), dict) else {}
            token = sa._place_cid(
                str(
                    node.get("location")
                    or node.get("location_id")
                    or fields.get("location")
                    or fields.get("location_id")
                    or ""
                )
            )
        parent = _location_parent(token)
        if parent:
            locations.append(parent)
        refs = sa.frame_reference_ids(picture)
        loc = _location_parent(str(refs.get("location") or ""))
        if loc:
            locations.append(loc)
        for entry in refs.get("cast") or []:
            if not isinstance(entry, dict):
                continue
            cast_id = str(entry.get("cast_id") or "").strip()
            state_id = str(entry.get("state_id") or "").strip()
            if cast_id.startswith(("xtr_", "crd_")):
                extra_ids.append(cast_id)
                continue
            if state_id.startswith("state_"):
                state_ids.append(state_id)
                if cast_id.startswith("cast_"):
                    cast_states.append((cast_id, state_id))
        for prop in refs.get("props") or []:
            text = str(prop or "").strip()
            if text.startswith("prop_"):
                prop_ids.append(text)
        for mode in refs.get("prop_modes") or []:
            text = str(mode or "").strip()
            if text.startswith("mode_"):
                prop_modes.append(text)

    container_id = str(package.get("container_id") or "").strip()
    if container_id:
        node = sa.node(container_id) or {}
        parent = _location_parent(
            sa._place_cid(
                str(
                    node.get("location")
                    or node.get("location_id")
                    or node.get("sublocation")
                    or ""
                )
            )
        )
        if parent:
            locations.append(parent)
    return AuthoredFrameFacts(
        locations=frozenset(locations),
        state_ids=frozenset(state_ids),
        extra_ids=frozenset(extra_ids),
        prop_ids=frozenset(prop_ids),
        prop_modes=frozenset(prop_modes),
        cast_states=frozenset(cast_states),
    )


def recover_v2_place_requirements(
    project_dir: Path | str,
    package: dict[str, Any],
    requirements: Iterable[Any],
) -> list[Any]:
    """Rewrite place-view location plates onto the graph-authored parent."""
    return recover_v2_requirements(project_dir, package, requirements)


def recover_v2_requirements(
    project_dir: Path | str,
    package: dict[str, Any],
    requirements: Iterable[Any],
) -> list[Any]:
    """Index already-authored wave 1–3.5 plates onto clip bindings."""
    from pipeline.storyatom.packages.resolver import BindingRequirement

    facts = authored_frame_facts(project_dir, package)
    out: list[Any] = []
    saw = {"place": False, "cast": False, "extra": False, "prop": False}
    for req in requirements:
        role = str(getattr(req, "role", "") or "")
        keys = dict(getattr(req, "keys", {}) or {})
        if role == "place":
            saw["place"] = True
            recovered = recover_place_keys(
                str(keys.get("reference_id") or keys.get("cid") or ""),
                facts.locations,
            )
            if recovered is not None:
                keys = {**keys, **recovered}
        elif role == "cast":
            saw["cast"] = True
            recovered = _recover_cast_keys(keys, facts)
            if recovered is not None:
                keys = {**keys, **recovered}
        elif role == "extra":
            saw["extra"] = True
        elif role == "prop":
            saw["prop"] = True
            recovered = _recover_prop_keys(keys, facts)
            if recovered is not None:
                keys = {**keys, **recovered}
        out.append(
            BindingRequirement(role, keys, bool(getattr(req, "required", True)))
            if keys != dict(getattr(req, "keys", {}) or {})
            else req
        )
    if not saw["place"] and len(facts.locations) == 1:
        location_id = next(iter(facts.locations))
        out.append(
            BindingRequirement(
                "place",
                {
                    "cid": location_id,
                    "location_id": location_id,
                    "reference_id": location_id,
                    "reference_role": "location_reference",
                    "recovered_from": "graph",
                },
                True,
            )
        )
    if not saw["cast"] and len(facts.state_ids) == 1:
        state_id = next(iter(facts.state_ids))
        out.append(
            BindingRequirement(
                "cast",
                {
                    "cid": state_id,
                    "reference_id": state_id,
                    "reference_role": "cast_state",
                    "recovered_from": "graph",
                },
                True,
            )
        )
    if not saw["extra"] and len(facts.extra_ids) == 1:
        extra_id = next(iter(facts.extra_ids))
        out.append(
            BindingRequirement(
                "extra",
                {
                    "cid": extra_id,
                    "reference_id": extra_id,
                    "reference_role": "extra_identity",
                    "recovered_from": "graph",
                },
                True,
            )
        )
    if not saw["prop"] and len(facts.prop_modes) == 1:
        mode_id = next(iter(facts.prop_modes))
        out.append(
            BindingRequirement(
                "prop",
                {
                    "cid": mode_id,
                    "reference_id": mode_id,
                    "mode_id": mode_id,
                    "reference_role": "prop_reference",
                    "recovered_from": "graph",
                },
                True,
            )
        )
    return out


def _recover_cast_keys(
    keys: dict[str, str],
    facts: AuthoredFrameFacts,
) -> dict[str, str] | None:
    reference_id = str(keys.get("reference_id") or keys.get("cid") or "").strip()
    if reference_id.startswith("state_") and reference_id in facts.state_ids:
        return None
    matches = {
        state_id
        for cast_id, state_id in facts.cast_states
        if not reference_id or reference_id in {cast_id, state_id}
    }
    if not matches and len(facts.state_ids) == 1:
        matches = set(facts.state_ids)
    if len(matches) != 1:
        return None
    state_id = next(iter(matches))
    return {
        "cid": state_id,
        "reference_id": state_id,
        "recovered_from": "graph",
    }


def _recover_prop_keys(
    keys: dict[str, str],
    facts: AuthoredFrameFacts,
) -> dict[str, str] | None:
    reference_id = str(keys.get("reference_id") or keys.get("cid") or "").strip()
    mode_id = str(keys.get("mode_id") or "").strip()
    if mode_id.startswith("mode_") and mode_id in facts.prop_modes:
        return None
    if reference_id.startswith("mode_") and reference_id in facts.prop_modes:
        return {
            "cid": reference_id,
            "mode_id": reference_id,
            "recovered_from": "graph",
        }
    if reference_id.startswith("prop_") and reference_id in facts.prop_ids:
        if len(facts.prop_modes) != 1:
            return None
        mode = next(iter(facts.prop_modes))
        return {
            "cid": mode,
            "mode_id": mode,
            "prop_id": reference_id,
            "recovered_from": "graph",
        }
    if not reference_id and len(facts.prop_modes) == 1:
        mode = next(iter(facts.prop_modes))
        return {
            "cid": mode,
            "mode_id": mode,
            "recovered_from": "graph",
        }
    return None


def _package_frame_ids(package: dict[str, Any]) -> list[str]:
    frame_ids: list[str] = []
    for row in package.get("frames") or []:
        if isinstance(row, dict):
            frame_id = str(row.get("frame_id") or "").strip()
            if frame_id:
                frame_ids.append(frame_id)
    for raw in package.get("frames_consumed") or []:
        frame_id = str(raw or "").strip()
        if frame_id:
            frame_ids.append(frame_id)
    return list(dict.fromkeys(frame_ids))


def _location_parent(token: str) -> str:
    text = str(token or "").strip()
    split = split_authored_place_view(text)
    if split is not None:
        return split[0]
    if text.startswith(("loc_", "subloc_")):
        return text
    return ""
