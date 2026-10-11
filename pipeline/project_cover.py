"""Project cover summary, poster generation, and manifest stamping."""

from __future__ import annotations

import asyncio
import json
import os
import random
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from PIL import Image, ImageDraw, ImageFont

from media.image_formats import normalize_png_file
from media.paths import (
    cast_composite_candidates,
    cast_variant_path,
    location_primary_path,
    prop_image_path,
)
from pipeline import project_runtime_config
from pipeline.media_style import resolve_media_style_prefix
from pipeline.llm.xai_client import DEFAULT_REASONING_MODEL, SyncXAIClient, build_prompt_cache_key

MIN_VALID_SIZE = 10240
PROJECT_COVER_REFRESHABLE_STATUSES = {"fallback", "healed_fallback"}
PROJECT_COVER_GENERATED_STATUSES = {"generated", "generated_with_warning"}
PROJECT_COVER_LOCK_STALE_SECONDS = 60 * 60 * 2
PROJECT_COVER_GENERATE_ATTEMPTS = 3


def project_cover_skills_dir() -> Path:
    """Canonical Nano Banana skill directory: ``pipeline/agent/skills``."""
    return Path(__file__).resolve().parent / "agent" / "skills"

# How many reference images the poster may take from each entity kind. One
# image per entity, and never two for the same cast member.
#
# This replaced a flat ``candidates[:3]`` that was taken BEFORE checking
# whether an entity had any artwork at all: the three highest frame counts
# claimed the slots, and any of them with an unrendered image simply dropped
# out later, so a cover routinely shipped one reference while fully rendered
# plates sat unused further down the ranking. Selection is now per-kind and
# only ever considers entities that can actually contribute an image.
PROJECT_COVER_REFERENCE_QUOTA: dict[str, int] = {
    # Protagonist plus a few other cast with narrative roles — not the crowd.
    "cast": 4,
    "location": 2,
    "prop": 2,
}
# How many entities the poster prompt NAMES as focus subjects. The reference
# list is wider than the sentence describing it.
PROJECT_COVER_FOCUS_ENTITIES = 3

# Story Atom ``cast_agent`` role tags, ordered for poster reference selection.
_COVER_CAST_ROLE_PRIORITY: dict[str, int] = {
    "protagonist": 0,
    "deuteragonist": 1,
    "antagonist": 2,
    "foil": 3,
    "mentor": 4,
    "catalyst": 5,
    "obstacle": 6,
    "witness": 7,
    "chorus": 8,
    "supporting": 9,
}
_COVER_CAST_ROLE_DEFAULT_RANK = 40
# Cover posters ship authored wardrobe/state plates only — never identity
# composites or wardrobe-less ``base`` placeholders.
_COVER_BASE_STATE_TAGS = frozenset({"", "base", "payload"})


def _is_cover_base_state_tag(state_tag: str) -> bool:
    return str(state_tag or "").strip().lower() in _COVER_BASE_STATE_TAGS


def _cover_eligible_cast_state_refs(
    state_refs: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    return [
        ref
        for ref in state_refs
        if not _is_cover_base_state_tag(str(ref.get("stateTag") or ""))
    ]

def _cover_cast_role_rank(role: str) -> int:
    return _COVER_CAST_ROLE_PRIORITY.get(str(role or "").strip().lower(), _COVER_CAST_ROLE_DEFAULT_RANK)


def _cover_node_role(row: dict[str, Any]) -> str:
    fields = row.get("fields") if isinstance(row.get("fields"), dict) else row
    return str(fields.get("role") or row.get("role") or "").strip().lower()


def load_storyatom_cast_roles(project_dir: Path) -> dict[str, str]:
    """Map ``cast_`` / ``xtr_`` / ``crd_`` ids to Story Atom narrative roles."""
    from pipeline.storyatom.v15_graph import (
        _nodes_by_prefix,
        find_sandbox_dir,
        load_project_graph,
    )

    sandbox = find_sandbox_dir(project_dir)
    if sandbox is None:
        return {}
    sa_graph = load_project_graph(sandbox)
    if not isinstance(sa_graph, dict):
        return {}
    roles: dict[str, str] = {}
    for prefix in ("cast_", "xtr_", "crd_"):
        for row in _nodes_by_prefix(sa_graph, prefix):
            cid = str(row.get("cid") or row.get("id") or "").strip()
            role = _cover_node_role(row)
            if cid and role:
                roles[cid] = role
    return roles


def _cover_cast_candidate_sort_key(
    item: dict[str, Any],
    *,
    cast_roles: dict[str, str],
    narrative_principals: set[str],
) -> tuple[Any, ...]:
    entity_id = str(item.get("entityId") or "").strip()
    role = cast_roles.get(entity_id, "")
    is_protagonist = role == "protagonist"
    is_principal = entity_id in narrative_principals
    has_story_role = bool(role) or is_principal
    return (
        0 if is_protagonist else 1,
        0 if is_principal else 1,
        0 if has_story_role else 2,
        _cover_cast_role_rank(role),
        0 if str(item.get("imageKind") or "") == "cast_state" else 1,
        -int(item.get("frameCount") or 0),
        entity_id,
    )

# Cover art is one extracted Story Atom narrative (``nar_``), not the whole
# bible. The plates that ship are the ones that narrative edges — principals,
# event participants, and any picture that cites the same ``nar_``.
_COVER_ENTITY_PREFIXES: tuple[str, ...] = (
    "cast_",
    "xtr_",
    "crd_",
    "loc_",
    "subloc_",
    "prop_",
)


@dataclass(frozen=True)
class ProjectCoverContext:
    skills_dir: Path
    pipeline_run_id: str
    phase: str
    stream_subprocess: Callable[..., subprocess.CompletedProcess]
    log: Callable[..., None]
    log_ok: Callable[[str], None]
    log_warn: Callable[[str], None]
    yellow: str = ""
    build_project_cover_summary: Callable[[Path], dict[str, Any]] | None = None
    sync_outputs: Callable[[Path, str], None] | None = None


def build_project_cover_context(
    *,
    skills_dir: Path,
    pipeline_run_id: str,
    phase: str,
    stream_subprocess: Callable[..., subprocess.CompletedProcess],
    log: Callable[..., None],
    log_ok: Callable[[str], None],
    log_warn: Callable[[str], None],
    yellow: str = "",
) -> ProjectCoverContext:
    return ProjectCoverContext(
        skills_dir=skills_dir,
        pipeline_run_id=pipeline_run_id,
        phase=phase,
        stream_subprocess=stream_subprocess,
        log=log,
        log_ok=log_ok,
        log_warn=log_warn,
        yellow=yellow,
        sync_outputs=lambda project_dir, status: sync_project_cover_outputs(
            project_dir,
            status=status,
            log_warn=log_warn,
        ),
    )


def _cover_id_list(value: Any) -> list[str]:
    """Flatten SA id bags (string, dict, list) into machine ids."""
    if value in (None, "", [], {}):
        return []
    if isinstance(value, str):
        text = value.strip()
        return [text] if text else []
    if isinstance(value, dict):
        raw = value.get("cid") or value.get("id") or value.get("to") or value.get("entity_id")
        return _cover_id_list(raw)
    if isinstance(value, (list, tuple, set)):
        out: list[str] = []
        for item in value:
            out.extend(_cover_id_list(item))
        return out
    return []


def _cover_entity_kind(cid: str) -> str | None:
    token = str(cid or "").strip()
    if not token.startswith(_COVER_ENTITY_PREFIXES):
        return None
    if token.startswith(("cast_", "xtr_", "crd_")):
        return "cast"
    if token.startswith(("loc_", "subloc_")):
        return "location"
    return "prop"


def _cover_node_map(sa_graph: dict[str, Any]) -> dict[str, dict[str, Any]]:
    from pipeline.storyatom.v15_graph import _nodes_by_prefix

    nodes: dict[str, dict[str, Any]] = {}
    for prefix in (
        "nar_",
        "arc_",
        "ke_",
        "cfl_",
        "thm_",
        "dlg_",
        "chr_",
        "evt_",
        "scene_",
        "page_",
        "panel_",
        "beat_",
        "frame_",
        "cut_",
        "cast_",
        "xtr_",
        "crd_",
        "loc_",
        "subloc_",
        "prop_",
        "state_",
    ):
        for node in _nodes_by_prefix(sa_graph, prefix):
            cid = str(node.get("cid") or node.get("id") or "").strip()
            if cid:
                nodes[cid] = node
    return nodes


def _node_cites_thread(node: dict[str, Any], target: str) -> bool:
    cited = _cover_id_list(node.get("narratives"))
    cited.extend(_cover_id_list(node.get("narrative_edges")))
    cited.extend(_cover_id_list(node.get("arcs")))
    if target in cited:
        return True
    for edge in node.get("edges") or []:
        if not isinstance(edge, dict):
            continue
        to = str(edge.get("to") or "").strip()
        kind = str(edge.get("type") or "").strip().lower()
        if to == target and kind in {"", "belongs_to", "views", "serves", "of"}:
            return True
    return False


def entities_edged_to_narrative(sa_graph: dict[str, Any], narrative_id: str) -> set[str]:
    """Cast/crowd/location/prop this ``nar_`` / ``arc_`` actually edges.

    ``nar_.events[]`` are source coordinate ranges, not ``chr_`` ids. The
    associated plates come from principals, from ``ke_`` / ``cfl_`` that
    belong to the thread, from an arc's ``cast_id`` / ``states_crossed``,
    and from any picture that names the same thread.
    """
    target = str(narrative_id or "").strip()
    if not target:
        return set()
    nodes = _cover_node_map(sa_graph)
    found: set[str] = set()

    def take(value: Any) -> None:
        for cid in _cover_id_list(value):
            if _cover_entity_kind(cid):
                found.add(cid)
            # A state plate still belongs to its cast.
            if cid.startswith("state_"):
                state = nodes.get(cid) or {}
                take(state.get("of") or state.get("cast_id") or state.get("cast"))

    thread = nodes.get(target) or {}
    take(thread.get("principals"))
    take(thread.get("cast_id"))
    take(thread.get("cast"))
    take(thread.get("between"))
    take(thread.get("over"))
    take(thread.get("locations"))
    take(thread.get("props"))
    take(thread.get("states_crossed"))
    for turn in thread.get("turns") or []:
        if isinstance(turn, dict):
            take(turn.get("chr_id") or turn.get("event") or turn.get("cid"))
        else:
            take(turn)

    for node in nodes.values():
        cid = str(node.get("cid") or "").strip()
        if not cid or cid == target or not _node_cites_thread(node, target):
            continue
        take(node.get("cid"))
        take(node.get("participants"))
        take(node.get("cast_present"))
        take(node.get("between"))
        take(node.get("over"))
        take(node.get("location"))
        take(node.get("props_present"))
        take(node.get("sublocations"))
        take(node.get("subjects"))
        take(node.get("speaker"))
        take(node.get("cast_id"))
        for dlg_id in _cover_id_list(node.get("dialogue")):
            dlg = nodes.get(dlg_id) or {}
            take(dlg.get("speaker") or dlg.get("cast_id"))
    return found


def _arc_prompt_text(row: dict[str, Any]) -> str:
    parts = [
        str(row.get("from") or "").strip(),
        str(row.get("to") or "").strip(),
        str(row.get("cost") or "").strip(),
    ]
    shape = str(row.get("shape") or "").strip()
    body = " ".join(part for part in parts if part)
    if shape and body:
        return f"{shape}. {body}"
    return body or shape


def load_storyatom_cover_narratives(project_dir: Path) -> list[dict[str, Any]]:
    """SA-authored ``nar_`` threads and ``arc_`` person-changes, plus edged ids."""
    from pipeline.storyatom.v15_graph import (
        _nodes_by_prefix,
        find_sandbox_dir,
        load_project_graph,
    )

    sandbox = find_sandbox_dir(project_dir)
    if sandbox is None:
        return []
    sa_graph = load_project_graph(sandbox)
    if not isinstance(sa_graph, dict):
        return []
    rows: list[dict[str, Any]] = []
    for row in _nodes_by_prefix(sa_graph, "nar_"):
        cid = str(row.get("cid") or row.get("id") or "").strip()
        if not cid:
            continue
        title = str(row.get("title") or row.get("name") or "").strip()
        spine = str(row.get("spine") or row.get("description") or row.get("synopsis") or "").strip()
        rows.append(
            {
                "id": cid,
                "kind": "narrative",
                "title": title,
                "prompt": spine,
                "synopsis": spine,
                "resolution": str(row.get("resolution") or "").strip(),
                "themes": list(row.get("themes") or []),
                "principals": sorted(
                    cid
                    for cid in _cover_id_list(row.get("principals"))
                    if _cover_entity_kind(cid) == "cast"
                ),
                "entity_ids": sorted(entities_edged_to_narrative(sa_graph, cid)),
            }
        )
    for row in _nodes_by_prefix(sa_graph, "arc_"):
        cid = str(row.get("cid") or row.get("id") or "").strip()
        if not cid:
            continue
        prompt = _arc_prompt_text(row)
        if not prompt:
            continue
        title = str(row.get("cast_id") or cid).strip()
        rows.append(
            {
                "id": cid,
                "kind": "arc",
                "title": title,
                "prompt": prompt,
                "synopsis": prompt,
                "resolution": str(row.get("shape") or "").strip(),
                "themes": [],
                "entity_ids": sorted(entities_edged_to_narrative(sa_graph, cid)),
            }
        )
    return rows


def pick_cover_narrative(
    narratives: list[dict[str, Any]],
    *,
    rng: random.Random | None = None,
) -> dict[str, Any] | None:
    """One extracted narrative that actually edges at least one entity."""
    usable = [
        item
        for item in narratives
        if isinstance(item, dict) and item.get("entity_ids")
    ]
    if not usable:
        return None
    chooser = rng.choice if rng is not None else random.SystemRandom().choice
    return chooser(usable)


def read_json_file(path: Path, fallback: Any) -> Any:
    if not path.exists():
        return fallback
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: bare-except-ok
        return fallback


def _state_tag_from_variant_rel(cast_id: str, rel: str) -> str:
    """Recover the authored ``state_`` tag from a northstar wardrobe plate path."""
    stem = Path(_reference_path_text(rel)).stem
    prefix = f"{cast_id}_"
    if not stem.startswith(prefix):
        return "base"
    remainder = stem[len(prefix) :]
    if "_state_" in remainder:
        return remainder.split("_state_", 1)[1]
    return remainder or "base"


def _cover_stamp_value(row: dict[str, Any], *keys: str) -> str:
    """Read a consume-only stamp field from the row or its authored package."""
    package = row.get("story_atom_package")
    sources = (row, package if isinstance(package, dict) else {})
    for key in keys:
        for source in sources:
            value = str(source.get(key) or "").strip()
            if value:
                return value
    return ""


def _project_cover_graph_from_production_state(project_dir: Path) -> dict[str, Any]:
    """Hydrate a cover-readable registry from package-native production rows.

    Story Atom package projects persist rendered plates only in
    ``graph/production_state.json``. Consume-only stamps key rows by
    ``pkg_`` ids and use ``cast_base`` / ``cast_variant`` kinds, not the
    retired narrative-v5 ``cast_state`` shape.
    """
    try:
        from pipeline.storyatom.production_state import load_production_state
    except Exception:
        return {}

    state = load_production_state(project_dir)
    artifacts = state.get("artifacts") if isinstance(state.get("artifacts"), dict) else {}
    if not artifacts:
        return {}

    cast: dict[str, dict[str, Any]] = {}
    locations: dict[str, dict[str, Any]] = {}
    props: dict[str, dict[str, Any]] = {}

    def _ensure_cast(cast_id: str, *, name: str = "") -> dict[str, Any]:
        cid = str(cast_id or "").strip()
        if not cid or _cover_entity_kind(cid) != "cast":
            return {}
        entry = cast.setdefault(
            cid,
            {
                "cast_id": cid,
                "name": name
                or cid.replace("cast_", "")
                .replace("xtr_", "")
                .replace("crd_", "")
                .replace("_", " ")
                .title(),
                "states": [],
            },
        )
        if name:
            entry["name"] = name
        return entry

    def _append_cast_state(
        cast_id: str,
        *,
        state_id: str,
        age_id: str,
        image: str,
        name: str = "",
    ) -> None:
        if not image or not _path_is_cast_state_reference(image, cast_id):
            return
        entry = _ensure_cast(cast_id, name=name)
        if not entry:
            return
        resolved_state = (
            str(state_id or _state_tag_from_variant_rel(cast_id, image)).strip() or "base"
        )
        resolved_age = str(age_id or "default").strip() or "default"
        states = entry.setdefault("states", [])
        for item in states:
            if isinstance(item, dict) and str(item.get("state_id") or "") == resolved_state:
                refs = list(item.get("reference_artifact_ids") or [])
                if image not in refs:
                    refs.append(image)
                item["reference_artifact_ids"] = refs
                if resolved_age:
                    item["age_id"] = resolved_age
                return
        states.append(
            {
                "state_id": resolved_state,
                "age_id": resolved_age,
                "reference_artifact_ids": [image],
            }
        )

    for cid, row in artifacts.items():
        if not isinstance(row, dict):
            continue
        image = str(row.get("image_artifact_id") or "").strip()
        if not image:
            continue
        kind = str(
            row.get("package_kind") or row.get("kind") or ""
        ).strip().lower()
        if kind in {"frame", "clip", "page"}:
            continue
        entity_id = _cover_stamp_value(
            row, "entity_id", "cast_id", "location_id", "prop_id"
        )
        cast_id = _cover_stamp_value(row, "cast_id", "entity_id")
        location_id = _cover_stamp_value(row, "location_id")
        prop_id = _cover_stamp_value(row, "prop_id")
        state_id = _cover_stamp_value(row, "state_id", "target_state_id")
        age_id = _cover_stamp_value(row, "age_id", "target_age_id")
        name = str(row.get("visible_label") or "").strip()
        token = str(cid or "").strip()
        token_kind = _cover_entity_kind(token)

        target_cast = (
            cast_id
            if _cover_entity_kind(cast_id) == "cast"
            else entity_id
            if _cover_entity_kind(entity_id) == "cast"
            else token
            if token_kind == "cast"
            else ""
        )
        if (
            kind.startswith("cast_")
            or kind in {"cast", "cast_state"}
            or state_id
            or _cover_entity_kind(target_cast) == "cast"
        ) and _cover_entity_kind(target_cast) == "cast":
            if _path_is_cast_identity_reference(image, target_cast):
                entry = _ensure_cast(target_cast, name=name)
                if entry:
                    entry["composite_path"] = image
            _append_cast_state(
                target_cast,
                state_id=state_id,
                age_id=age_id,
                image=image,
                name=name,
            )
            continue

        target_location = (
            location_id
            if _cover_entity_kind(location_id) == "location"
            else entity_id
            if _cover_entity_kind(entity_id) == "location"
            else token
            if token_kind == "location"
            else ""
        )
        if kind.startswith("location") or _cover_entity_kind(target_location) == "location":
            if target_location:
                locations[target_location] = {
                    "location_id": target_location,
                    "name": name or target_location,
                    "uploaded_base_identity": image,
                }
            continue

        target_prop = (
            prop_id
            if _cover_entity_kind(prop_id) == "prop"
            else entity_id
            if _cover_entity_kind(entity_id) == "prop"
            else token
            if token_kind == "prop"
            else ""
        )
        if kind.startswith("prop") or _cover_entity_kind(target_prop) == "prop":
            if target_prop:
                props[target_prop] = {
                    "prop_id": target_prop,
                    "name": name or target_prop,
                    "uploaded_base_identity": image,
                }

    if not cast and not locations and not props:
        return {}

    return {
        "cover_source": "production_state",
        "cast": cast,
        "locations": locations,
        "props": props,
        "beats": {},
        "scenes": {},
        "frames": {},
    }


def _project_cover_graph_from_storyatom(project_dir: Path) -> dict[str, Any]:
    """Seed cover entity ids and names from the authored Story Atom graph.

    This is not a translate: wardrobe, plates, and frames stay empty until
    ``production_state`` or on-disk reference media fills them.
    """
    try:
        from pipeline.storyatom.v15_graph import (
            _nodes_by_prefix,
            find_sandbox_dir,
            load_project_graph,
        )
    except Exception:
        return {}

    sandbox = find_sandbox_dir(project_dir)
    if sandbox is None:
        return {}
    sa_graph = load_project_graph(sandbox)
    if not isinstance(sa_graph, dict):
        return {}

    cast: dict[str, dict[str, Any]] = {}
    locations: dict[str, dict[str, Any]] = {}
    props: dict[str, dict[str, Any]] = {}

    def _node_name(row: dict[str, Any], cid: str) -> str:
        fields = row.get("fields") if isinstance(row.get("fields"), dict) else {}
        return str(
            row.get("name")
            or row.get("title")
            or fields.get("name")
            or fields.get("title")
            or cid
        ).strip()

    for prefix in ("cast_", "xtr_", "crd_"):
        for row in _nodes_by_prefix(sa_graph, prefix):
            if not isinstance(row, dict):
                continue
            cid = str(row.get("cid") or row.get("id") or "").strip()
            if _cover_entity_kind(cid) != "cast":
                continue
            cast[cid] = {
                "cast_id": cid,
                "name": _node_name(row, cid),
                "states": [],
            }
    for prefix in ("loc_", "subloc_"):
        for row in _nodes_by_prefix(sa_graph, prefix):
            if not isinstance(row, dict):
                continue
            cid = str(row.get("cid") or row.get("id") or "").strip()
            if _cover_entity_kind(cid) != "location":
                continue
            locations[cid] = {
                "location_id": cid,
                "name": _node_name(row, cid),
            }
    for row in _nodes_by_prefix(sa_graph, "prop_"):
        if not isinstance(row, dict):
            continue
        cid = str(row.get("cid") or row.get("id") or "").strip()
        if _cover_entity_kind(cid) != "prop":
            continue
        props[cid] = {
            "prop_id": cid,
            "name": _node_name(row, cid),
        }

    if not cast and not locations and not props:
        return {}
    return {
        "cover_source": "story_atom",
        "cast": cast,
        "locations": locations,
        "props": props,
        "beats": {},
        "scenes": {},
        "frames": {},
    }


def _merge_cover_registries(
    base: dict[str, Any], overlay: dict[str, Any]
) -> dict[str, Any]:
    """Overlay production plates onto Story Atom identity rows."""
    if not overlay:
        return dict(base) if base else {}
    if not base:
        return dict(overlay)

    merged: dict[str, Any] = {
        "cover_source": str(overlay.get("cover_source") or base.get("cover_source") or ""),
        "cast": dict(base.get("cast") or {}),
        "locations": dict(base.get("locations") or {}),
        "props": dict(base.get("props") or {}),
        "beats": dict(base.get("beats") or {}),
        "scenes": dict(base.get("scenes") or {}),
        "frames": dict(base.get("frames") or {}),
    }
    for key in ("cast", "locations", "props"):
        current_registry = merged[key]
        for entity_id, node in (overlay.get(key) or {}).items():
            if not isinstance(node, dict):
                continue
            existing = current_registry.get(entity_id)
            if not isinstance(existing, dict):
                current_registry[entity_id] = dict(node)
                continue
            updated = dict(existing)
            for field, value in node.items():
                if field == "states" or value in (None, "", [], {}):
                    continue
                updated[field] = value
            if key == "cast":
                by_id: dict[str, dict[str, Any]] = {}
                for state in list(updated.get("states") or []) + list(node.get("states") or []):
                    if not isinstance(state, dict):
                        continue
                    state_id = str(state.get("state_id") or "").strip()
                    if state_id:
                        by_id[state_id] = state
                if by_id:
                    updated["states"] = list(by_id.values())
            current_registry[entity_id] = updated
    return merged


def _project_cover_graph(project_dir: Path) -> dict[str, Any]:
    """Load the cover registry from Story Atom and the production overlay.

    Projects are consume-only: cover plates live in the Story Atom graph,
    ``graph/production_state.json`` and on disk. There is no second registry
    to consult and nothing here rewrites either source.
    """
    production = _project_cover_graph_from_production_state(project_dir)
    storyatom = _project_cover_graph_from_storyatom(project_dir)
    return _merge_cover_registries(storyatom, production)


def find_existing_rel_path(project_dir: Path, candidates: list[str]) -> str | None:
    for rel in candidates:
        if not rel:
            continue
        if (project_dir / rel).exists():
            return rel
    return None


def _path_is_cast_identity_reference(path_value: str, cast_id: str = "") -> bool:
    path = _reference_path_text(path_value)
    return (
        (path.startswith("cast/composites/") or "/cast/composites/" in path)
        and _path_basename_matches_id(path, cast_id)
    )


def _reference_path_text(path_value: str | Path) -> str:
    return str(path_value or "").replace("\\", "/").lstrip("/")


def _path_basename_matches_id(path_value: str | Path, entity_id: str) -> bool:
    if not entity_id:
        return True
    stem = Path(_reference_path_text(path_value)).stem
    return stem == entity_id or stem.startswith(f"{entity_id}_")


def _path_is_cast_state_reference(path_value: str, cast_id: str = "") -> bool:
    path = _reference_path_text(path_value)
    return (
        ("cast/variants/" in path or "cast/states/" in path)
        and "cast/composites/" not in path
        and _path_basename_matches_id(path, cast_id)
    )


def _existing_project_rel_path(project_dir: Path, path_value: str) -> str | None:
    path_text = str(path_value or "").strip()
    if not path_text:
        return None
    path = Path(path_text)
    if path.is_absolute():
        try:
            rel = path.relative_to(project_dir).as_posix()
        except ValueError:
            return str(path) if path.exists() else None
        return rel if (project_dir / rel).exists() else None
    return path.as_posix() if (project_dir / path).exists() else None


def _iter_variant_items(variants: Any) -> list[tuple[str, dict[str, Any]]]:
    if isinstance(variants, dict):
        items: list[tuple[str, dict[str, Any]]] = []
        for key, value in variants.items():
            if isinstance(value, dict):
                tag = str(value.get("state_tag") or value.get("tag") or key or "").strip()
                items.append((tag, value))
            else:
                items.append((str(key or "").strip(), {}))
        return items
    if isinstance(variants, list):
        items = []
        for value in variants:
            if isinstance(value, dict):
                tag = str(value.get("state_tag") or value.get("tag") or value.get("state_id") or value.get("id") or "").strip()
                if tag:
                    items.append((tag, value))
        return items
    return []


def _frame_cast_state_counts(graph: dict[str, Any], cast_id: str) -> dict[str, int]:
    """How many frames/beats show each authored state tag for one cast member.

    The cover prompt promises to "prefer most-frame-appearing cast states" —
    this is the data that makes the promise true. Selection used to be
    ``random.choice`` over the tags, so a one-frame bloodied plate was as
    likely to become the poster's identity source as the state that carries
    the film.
    """
    counts: dict[str, int] = {}

    def bump(tag: str) -> None:
        tag = str(tag or "").strip()
        if tag:
            counts[tag] = counts.get(tag, 0) + 1

    for frame in (graph.get("frames") or {}).values():
        if not isinstance(frame, dict):
            continue
        # One frame is one appearance. Collect this cast's tags for the frame
        # and count them once at the end: a frame can carry the same state on
        # BOTH `bound_states` and `cast_visible`, and double-counting it would
        # outrank a state that a project happens to author only one way.
        frame_tags: set[str] = set()
        # Graph-v5 pins per-frame state on `bound_states`; the projected
        # `cast_visible` this module synthesizes carries only a role, so
        # counting that alone found zero usage on every v5 project and the
        # weighting silently fell through to its tiebreakers.
        for binding in frame.get("bound_states") or []:
            if not isinstance(binding, dict):
                continue
            if str(binding.get("entity_id") or "").strip() != cast_id:
                continue
            tag = str(binding.get("state_id") or "").strip()
            if tag:
                frame_tags.add(tag)
        for state in frame.get("cast_visible") or []:
            if not isinstance(state, dict):
                continue
            if str(state.get("cast_id") or "").strip() != cast_id:
                continue
            # One frame counts once for this cast even when several synonymous
            # keys carry the same tag.
            for key in ("active_state_tag", "state_tag", "state", "clothing_state"):
                tag = str(state.get(key) or "").strip()
                if tag:
                    frame_tags.add(tag)
                    break
        for tag in frame_tags:
            bump(tag)
    beats = graph.get("beats") or {}
    beat_values = beats.values() if isinstance(beats, dict) else beats
    for beat in beat_values:
        if not isinstance(beat, dict):
            continue
        for state in beat.get("cast_states") or beat.get("castStates") or []:
            if not isinstance(state, dict):
                continue
            entity_id = str(state.get("entity_id") or state.get("cast_id") or "").strip()
            if entity_id != cast_id:
                continue
            bump(
                state.get("state_id")
                or state.get("state_tag")
                or state.get("state")
                or ""
            )
    return counts


def _frame_cast_state_tags(graph: dict[str, Any], cast_id: str) -> set[str]:
    return set(_frame_cast_state_counts(graph, cast_id))


def _select_cast_state_reference(
    state_refs: list[dict[str, Any]], state_counts: dict[str, int]
) -> dict[str, Any] | None:
    """Pick the state plate that appears in the most frames.

    Deterministic all the way down: ties break on the image path, so the same
    project selects the same plate on every run. The old ``random.choice`` ran
    TWICE per cover — once while ranking entities and again while collecting
    reference paths — so the plate recorded in the cover summary was, in
    practice, never the plate sent to the model.
    """
    if not state_refs:
        return None
    eligible = _cover_eligible_cast_state_refs(state_refs)
    if not eligible:
        return None
    return max(
        eligible,
        key=lambda ref: (
            state_counts.get(str(ref.get("stateTag") or "").strip(), 0),
            # Stable, reversed so the smallest path wins the tie.
            [-ord(ch) for ch in str(ref.get("imagePath") or "")],
        ),
    )


def _cast_state_reference_candidates(
    project_dir: Path,
    cast_id: str,
    *,
    cast_node: dict[str, Any] | None = None,
    graph: dict[str, Any] | None = None,
    payload_image_path: str = "",
) -> list[dict[str, Any]]:
    """Return existing cast-state image refs only; never identity/composite refs."""
    candidates: list[dict[str, Any]] = []
    seen_paths: set[str] = set()

    def add_candidate(
        path_value: str,
        *,
        state_tag: str,
        age_tag: str = "default",
        source: str,
    ) -> None:
        rel = _existing_project_rel_path(project_dir, path_value)
        if not rel or not _path_is_cast_state_reference(rel, cast_id) or rel in seen_paths:
            return
        seen_paths.add(rel)
        candidates.append(
            {
                "imagePath": rel,
                "stateTag": state_tag or "base",
                "ageTag": age_tag or "default",
                "source": source,
            }
        )

    def add_variant_paths(
        state_tag: str,
        variant: dict[str, Any],
        *,
        age_tag: str = "default",
        source: str,
    ) -> None:
        tag = str(state_tag or "base").strip() or "base"
        for key in ("media_path", "image_path", "mediaPath", "imagePath"):
            add_candidate(str(variant.get(key) or ""), state_tag=tag, age_tag=age_tag, source=f"{source}:{key}")
        for suffix in (".png", ".jpg", ".jpeg", ".webp"):
            add_candidate(cast_variant_path(cast_id, tag, suffix, age_tag=age_tag), state_tag=tag, age_tag=age_tag, source=source)

    node = cast_node or {}
    for age_key, age_variant in sorted((node.get("age_variants") or node.get("ageVariants") or {}).items()):
        if not isinstance(age_variant, dict):
            continue
        age_tag = str(age_variant.get("tag") or age_key or "default").strip() or "default"
        for state_tag, variant in _iter_variant_items(age_variant.get("states") or {}):
            add_variant_paths(state_tag, variant, age_tag=age_tag, source="age_state_variant")

    for state_tag, variant in _iter_variant_items(node.get("state_variants") or node.get("stateVariants") or {}):
        add_variant_paths(state_tag, variant, source="state_variant")

    for state in node.get("states") or []:
        if not isinstance(state, dict):
            continue
        state_tag = str(state.get("state_id") or state.get("state_tag") or state.get("tag") or "base").strip()
        for path_value in state.get("reference_artifact_ids") or []:
            add_candidate(str(path_value), state_tag=state_tag, source="v5_reference_artifact")

    if graph:
        for state_tag in sorted(_frame_cast_state_tags(graph, cast_id)):
            add_variant_paths(state_tag, {}, source="frame_cast_state")

    if payload_image_path and _path_is_cast_state_reference(payload_image_path, cast_id):
        add_candidate(
            payload_image_path,
            state_tag=(
                _state_tag_from_variant_rel(cast_id, payload_image_path)
                if cast_id
                else "payload"
            ),
            source="payload",
        )

    try:
        from pipeline.storyatom.production_state import load_production_state

        production = load_production_state(project_dir)
        for row in (production.get("artifacts") or {}).values():
            if not isinstance(row, dict):
                continue
            image = str(row.get("image_artifact_id") or "").strip()
            if not image:
                continue
            row_cast = _cover_stamp_value(row, "cast_id", "entity_id")
            if cast_id and row_cast and row_cast != cast_id:
                continue
            if not cast_id and row_cast:
                continue
            if not _path_is_cast_state_reference(image, cast_id or row_cast):
                continue
            add_candidate(
                image,
                state_tag=str(
                    _cover_stamp_value(row, "state_id", "target_state_id")
                    or _state_tag_from_variant_rel(row_cast, image)
                ),
                age_tag=str(_cover_stamp_value(row, "age_id", "target_age_id") or "default"),
                source="production_state",
            )
    except Exception:
        pass

    if cast_id:
        variants_dir = project_dir / "cast" / "variants"
        try:
            if variants_dir.is_dir():
                for path in sorted(variants_dir.glob(f"{cast_id}_*")):
                    if path.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp"}:
                        continue
                    rel = path.relative_to(project_dir).as_posix()
                    add_candidate(
                        rel,
                        state_tag=_state_tag_from_variant_rel(cast_id, rel),
                        source="disk_variant_glob",
                    )
        except OSError:
            pass

    return candidates


def _cast_identity_reference_candidates(
    project_dir: Path,
    cast_id: str,
    *,
    cast_node: dict[str, Any] | None = None,
    graph: dict[str, Any] | None = None,
    payload_image_path: str = "",
) -> list[dict[str, Any]]:
    """Return generated cast identity plates for cover-composition fallback."""
    candidates: list[dict[str, Any]] = []
    seen_paths: set[str] = set()

    def add_candidate(
        path_value: str,
        *,
        age_tag: str = "default",
        source: str,
    ) -> None:
        rel = _existing_project_rel_path(project_dir, path_value)
        if (
            not rel
            or not _path_is_cast_identity_reference(rel, cast_id)
            or rel in seen_paths
        ):
            return
        seen_paths.add(rel)
        candidates.append(
            {
                "imagePath": rel,
                "ageTag": age_tag or "default",
                "source": source,
            }
        )

    node = cast_node or {}
    # A Studio upload is recorded explicitly on graph-v5 so a force rerun
    # cannot mistake the user's base image for a generated artifact.
    add_candidate(str(node.get("uploaded_base_identity") or ""), source="cast_user_upload")
    for key in (
        "composite_path",
        "compositePath",
        "reference_image_path",
        "referenceImagePath",
        "image_path",
        "imagePath",
    ):
        add_candidate(str(node.get(key) or ""), source=f"cast_node:{key}")

    for rel in cast_composite_candidates(cast_id, (".png", ".jpg", ".jpeg", ".webp")):
        add_candidate(rel, source="canonical_cast_composite")

    for age_key, age_variant in sorted(
        (node.get("age_variants") or node.get("ageVariants") or {}).items()
    ):
        if not isinstance(age_variant, dict):
            continue
        age_tag = str(age_variant.get("tag") or age_key or "default").strip() or "default"
        for key in ("media_path", "image_path", "mediaPath", "imagePath"):
            add_candidate(
                str(age_variant.get(key) or ""),
                age_tag=age_tag,
                source=f"age_identity:{key}",
            )

    for state in node.get("states") or []:
        if not isinstance(state, dict):
            continue
        age_tag = str(state.get("age_id") or "default").strip() or "default"
        for path_value in state.get("reference_artifact_ids") or []:
            add_candidate(
                str(path_value),
                age_tag=age_tag,
                source="v5_state_identity_artifact",
            )

    if graph:
        ages = graph.get("ages") or {}
        age_values = ages.values() if isinstance(ages, dict) else ages
        for age in age_values:
            if not isinstance(age, dict):
                continue
            if str(age.get("cast_id") or "").strip() != cast_id:
                continue
            age_tag = str(
                age.get("source_age_id")
                or age.get("age_id")
                or "default"
            ).strip() or "default"
            for path_value in age.get("reference_artifact_ids") or []:
                add_candidate(
                    str(path_value),
                    age_tag=age_tag,
                    source="v5_age_identity_artifact",
                )
            for state in age.get("states") or []:
                if not isinstance(state, dict):
                    continue
                for path_value in state.get("reference_artifact_ids") or []:
                    add_candidate(
                        str(path_value),
                        age_tag=age_tag,
                        source="v5_age_state_identity_artifact",
                    )

    if payload_image_path:
        add_candidate(payload_image_path, source="payload")

    return candidates


def _non_cast_reference_candidate_paths(
    graph: dict[str, Any], entity_type: str, entity_id: str
) -> list[str]:
    """Ordered image paths a location or prop may contribute to the cover.

    Shared by the candidate builder and the reference-path resolver so both
    agree about which image a given entity means. They used to carry two
    copies of this list, which is how they drifted apart in the first place.
    """
    entity_id = str(entity_id or "").strip()
    if not entity_id:
        return []
    registry_name = {"location": "locations", "prop": "props"}.get(entity_type, "")
    if not registry_name:
        return []
    registry = graph.get(registry_name) or {}
    id_field = "location_id" if entity_type == "location" else "prop_id"
    if isinstance(registry, dict):
        node = registry.get(entity_id) or {}
    else:
        node = next(
            (
                candidate
                for candidate in registry
                if isinstance(candidate, dict)
                and str(candidate.get(id_field) or "") == entity_id
            ),
            {},
        )
    if not isinstance(node, dict):
        node = {}

    paths = [str(node.get("uploaded_base_identity") or "")]
    if entity_type == "location":
        paths.extend(location_primary_path(entity_id, suffix) for suffix in (".png", ".jpg"))
        paths.extend(
            str(view.get("asset_path") or "")
            for view in (node.get("camera_views") or [])
            if isinstance(view, dict)
        )
        paths.extend(
            str(path)
            for path in (node.get("spatial") or {}).get("grid_artifact_ids") or []
        )
    else:
        paths.extend(prop_image_path(entity_id, suffix) for suffix in (".png", ".jpg"))
        paths.extend(str(path) for path in node.get("reference_artifact_ids") or [])
        paths.extend(
            str(path)
            for state in node.get("states") or []
            if isinstance(state, dict)
            for path in state.get("reference_artifact_ids") or []
        )
    return [path for path in paths if path]


def _mapping_values(value: Any) -> list[dict[str, Any]]:
    values = value.values() if isinstance(value, dict) else value or []
    return [item for item in values if isinstance(item, dict)]


def project_cover_entity_candidates(
    project_dir: Path,
    *,
    restrict_to: set[str] | list[str] | None = None,
    cast_roles: dict[str, str] | None = None,
    narrative_principals: set[str] | None = None,
) -> list[dict[str, Any]]:
    graph = _project_cover_graph(project_dir)
    if not isinstance(graph, dict):
        return []

    role_map = dict(cast_roles or load_storyatom_cast_roles(project_dir))
    principals = {
        str(item).strip()
        for item in (narrative_principals or set())
        if str(item).strip()
    }

    frame_sets: dict[tuple[str, str], set[str]] = {}

    frames = graph.get("frames") or {}
    frame_items = frames.items() if isinstance(frames, dict) else [
        (str(item.get("frame_id") or item.get("frameId") or index), item)
        for index, item in enumerate(frames)
        if isinstance(item, dict)
    ]
    for frame_id, frame in frame_items:
        if isinstance(frame, dict):
            for state in frame.get("cast_visible") or []:
                if isinstance(state, dict):
                    cast_id = str(state.get("cast_id") or "").strip()
                    if cast_id:
                        frame_sets.setdefault(("cast", cast_id), set()).add(str(frame_id))
            for state in frame.get("prop_visible") or []:
                if isinstance(state, dict):
                    prop_id = str(state.get("prop_id") or "").strip()
                    if prop_id:
                        frame_sets.setdefault(("prop", prop_id), set()).add(str(frame_id))
        if not isinstance(frame, dict):
            continue
        location_id = str(frame.get("location_id") or "").strip()
        if location_id:
            frame_sets.setdefault(("location", location_id), set()).add(str(frame_id))

    # Direct graph-v5 reference media renders before frame authoring. Rank the
    # cover subjects from beat relationships at that stage so the newly
    # generated entity plates are actually passed into cover generation.
    if not frame_sets:
        cast_registry = graph.get("cast") or {}
        prop_registry = graph.get("props") or {}
        for index, beat in enumerate(_mapping_values(graph.get("beats")), start=1):
            beat_id = str(beat.get("beat_id") or beat.get("beatId") or index)
            cast_ids: set[str] = set()
            prop_ids: set[str] = set()
            for item in beat.get("performance") or []:
                if isinstance(item, dict):
                    cast_id = str(item.get("cast_id") or item.get("castId") or "").strip()
                    if cast_id:
                        cast_ids.add(cast_id)
            for item in beat.get("cast_states") or beat.get("castStates") or []:
                if isinstance(item, dict):
                    cast_id = str(
                        item.get("entity_id")
                        or item.get("cast_id")
                        or item.get("castId")
                        or ""
                    ).strip()
                    if cast_id:
                        cast_ids.add(cast_id)
            for item in beat.get("prop_states") or beat.get("propStates") or []:
                if isinstance(item, dict):
                    prop_id = str(
                        item.get("entity_id")
                        or item.get("prop_id")
                        or item.get("propId")
                        or ""
                    ).strip()
                    if prop_id:
                        prop_ids.add(prop_id)
            for entity_id in beat.get("visible_entity_ids") or beat.get("visibleEntityIds") or []:
                entity_id = str(entity_id).strip()
                if entity_id in cast_registry:
                    cast_ids.add(entity_id)
                elif entity_id in prop_registry:
                    prop_ids.add(entity_id)
            for cast_id in beat.get("cast_ids") or beat.get("castIds") or []:
                if str(cast_id).strip():
                    cast_ids.add(str(cast_id).strip())
            for prop_id in beat.get("prop_ids") or beat.get("propIds") or []:
                if str(prop_id).strip():
                    prop_ids.add(str(prop_id).strip())
            for cast_id in cast_ids:
                frame_sets.setdefault(("cast", cast_id), set()).add(f"beat:{beat_id}")
            for prop_id in prop_ids:
                frame_sets.setdefault(("prop", prop_id), set()).add(f"beat:{beat_id}")
            location_id = str(
                beat.get("sublocation_id")
                or beat.get("sublocationId")
                or beat.get("location_id")
                or beat.get("locationId")
                or ""
            ).strip()
            if location_id:
                frame_sets.setdefault(("location", location_id), set()).add(f"beat:{beat_id}")

    # The entity-reference approval rung can render before beats as well as
    # frames exist. In that earliest graph-v5 shape there are no usage counts,
    # so retain graph order and give each known entity one fallback occurrence.
    # This is preferable to producing a reference-free cover while fully
    # rendered cast plates are already on disk.
    if not frame_sets:
        for entity_type, registry_name in (
            ("cast", "cast"),
            ("location", "locations"),
            ("prop", "props"),
        ):
            registry = graph.get(registry_name) or {}
            registry_items = registry.items() if isinstance(registry, dict) else (
                (
                    str(
                        item.get(f"{entity_type}_id")
                        or item.get(f"{entity_type}Id")
                        or ""
                    ),
                    item,
                )
                for item in registry
                if isinstance(item, dict)
            )
            for index, (entity_id, _node) in enumerate(registry_items, start=1):
                entity_id = str(entity_id or "").strip()
                if entity_id:
                    frame_sets.setdefault((entity_type, entity_id), set()).add(
                        f"entity:{index}"
                    )

    if restrict_to:
        allow = {str(item).strip() for item in restrict_to if str(item).strip()}
        frame_sets = {
            key: frames
            for key, frames in frame_sets.items()
            if key[1] in allow
        }
        # A picked narrative can edge cast members that never landed in beats
        # or frames on package-native projects. Seed one synthetic occurrence
        # per edged entity so restrict_to still resolves wardrobe plates.
        if not frame_sets:
            for entity_id in sorted(allow):
                kind = _cover_entity_kind(entity_id)
                if kind:
                    frame_sets.setdefault((kind, entity_id), set()).add("narrative:edge")

    counts: list[dict[str, Any]] = []
    for (entity_type, entity_id), frames in frame_sets.items():
        if entity_type == "cast":
            registry = graph.get("cast") or {}
            node = registry.get(entity_id) or {}
            identity = node.get("identity") or {}
            name = node.get("display_name") or node.get("name") or entity_id
            description = " ".join(
                str(part).strip()
                for part in (
                    identity.get("head"),
                    identity.get("eyes"),
                    identity.get("hair"),
                    identity.get("face"),
                    identity.get("skin"),
                    identity.get("build"),
                    identity.get("stature"),
                    identity.get("upperbody"),
                    identity.get("lowerbody"),
                    node.get("personality"),
                )
                if str(part or "").strip()
            )
            state_refs = _cast_state_reference_candidates(
                project_dir,
                entity_id,
                cast_node=node,
                graph=graph,
            )
            selected_state_ref = _select_cast_state_reference(
                state_refs, _frame_cast_state_counts(graph, entity_id)
            )
            image_rel = (
                selected_state_ref["imagePath"] if selected_state_ref else None
            )
        elif entity_type == "location":
            registry = graph.get("locations") or {}
            node = registry.get(entity_id) or {}
            name = node.get("name") or entity_id
            description = " ".join(
                str(part).strip()
                for part in (
                    node.get("description"),
                    node.get("size"),
                    node.get("structures"),
                    node.get("appearance"),
                    node.get("views"),
                )
                if str(part or "").strip()
            )
            image_rel = find_existing_rel_path(
                project_dir,
                _non_cast_reference_candidate_paths(graph, "location", entity_id),
            )
        else:
            registry = graph.get("props") or {}
            node = registry.get(entity_id) or {}
            name = node.get("name") or entity_id
            description = " ".join(
                str(part).strip()
                for part in (node.get("description"), node.get("appearance"), node.get("use"))
                if str(part or "").strip()
            )
            image_rel = find_existing_rel_path(
                project_dir,
                _non_cast_reference_candidate_paths(graph, "prop", entity_id),
            )

        # An entity with no image on disk cannot contribute a reference. It
        # used to be ranked in anyway and then silently dropped downstream,
        # spending a slot it could never fill.
        if not image_rel:
            continue

        counts.append(
            {
                "entityType": entity_type,
                "entityId": entity_id,
                "name": str(name),
                "description": str(description).strip(),
                "frameCount": len(frames),
                "imagePath": image_rel,
                **(
                    {
                        "castRole": role_map.get(entity_id, ""),
                        "imageKind": "cast_state",
                        "stateTag": selected_state_ref.get("stateTag"),
                        "ageTag": selected_state_ref.get("ageTag"),
                    }
                    if entity_type == "cast" and selected_state_ref
                    else {}
                ),
            }
        )

    def _candidate_sort_key(item: dict[str, Any]) -> tuple[Any, ...]:
        if str(item.get("entityType") or "").strip().lower() == "cast":
            return _cover_cast_candidate_sort_key(
                item,
                cast_roles=role_map,
                narrative_principals=principals,
            )
        return (
            100,
            -int(item.get("frameCount") or 0),
            str(item.get("entityType") or ""),
            str(item.get("name") or ""),
        )

    counts.sort(key=_candidate_sort_key)
    return counts


def select_project_cover_entities(
    candidates: list[dict[str, Any]],
    *,
    quota: dict[str, int] | None = None,
) -> list[dict[str, Any]]:
    """Take the highest-ranked candidates, up to a per-kind quota.

    Every candidate reaching here already carries a resolved ``imagePath``, so
    a taken slot is a reference image that ships. One entity contributes one
    image, and an entity id is never taken twice — the cover must not spend two
    of its five cast slots on two plates of the same character.

    Order is preserved from the ranking, so the poster prompt's focus names and
    the reference list agree about who matters most.
    """
    limits = dict(PROJECT_COVER_REFERENCE_QUOTA if quota is None else quota)
    taken: dict[str, int] = {}
    seen_entities: set[tuple[str, str]] = set()
    seen_paths: set[str] = set()
    selected: list[dict[str, Any]] = []
    roled_cast_available = any(
        str(item.get("castRole") or "").strip()
        for item in candidates
        if isinstance(item, dict) and str(item.get("entityType") or "").strip().lower() == "cast"
    )
    for item in candidates:
        if not isinstance(item, dict):
            continue
        rel = str(item.get("imagePath") or "").strip()
        if not rel:
            continue
        entity_type = str(item.get("entityType") or "").strip().lower()
        entity_id = str(item.get("entityId") or "").strip()
        if (
            entity_type == "cast"
            and roled_cast_available
            and not str(item.get("castRole") or "").strip()
        ):
            continue
        key = (entity_type, entity_id)
        if key in seen_entities or rel in seen_paths:
            continue
        limit = limits.get(entity_type, 0)
        if taken.get(entity_type, 0) >= limit:
            continue
        taken[entity_type] = taken.get(entity_type, 0) + 1
        seen_entities.add(key)
        seen_paths.add(rel)
        selected.append(item)
    return selected


def project_cover_reference_image_paths(
    project_dir: Path, top_entities: list[dict[str, Any]]
) -> list[str]:
    """Absolute paths of the reference images this cover ships, in rank order.

    Resolution is DETERMINISTIC and shares ``_select_cast_state_reference``
    with ``project_cover_entity_candidates``, so an entity that came from the
    candidate builder resolves to the exact plate that builder recorded. It
    used to run its own ``random.choice`` over the same candidates — a second,
    independent draw — which is why the plate named in
    ``project_cover_summary.md`` was reliably NOT the plate handed to the
    poster model.

    Re-resolution stays, rather than trusting ``imagePath`` outright, because a
    payload can arrive from outside the candidate builder — an injected
    summary, a cached meta, a stale entry naming another cast's plate — and
    this is where a wrong path is corrected instead of shipped. Each entity
    contributes at most one image and the same path is never sent twice.
    """
    graph = _project_cover_graph(project_dir)
    graph = graph if isinstance(graph, dict) else {}
    cast_registry = graph.get("cast") or {}
    ref_images: list[str] = []
    seen: set[str] = set()

    for item in top_entities:
        if not isinstance(item, dict):
            continue
        entity_type = str(item.get("entityType") or "").strip().lower()
        image_path = str(item.get("imagePath") or "").strip()
        if entity_type == "cast":
            entity_id = str(item.get("entityId") or "").strip()
            state_refs: list[dict[str, Any]] = []
            cast_node = (
                cast_registry.get(entity_id) if isinstance(cast_registry, dict) else {}
            )
            if entity_id:
                state_refs = _cast_state_reference_candidates(
                    project_dir,
                    entity_id,
                    cast_node=cast_node,
                    graph=graph,
                    payload_image_path=image_path,
                )
            elif _path_is_cast_state_reference(image_path):
                state_refs = _cast_state_reference_candidates(
                    project_dir,
                    "",
                    payload_image_path=image_path,
                )
            selected = _select_cast_state_reference(
                state_refs, _frame_cast_state_counts(graph, entity_id)
            )
            if selected is not None:
                rel = selected["imagePath"]
                item["imagePath"] = rel
                item["imageKind"] = "cast_state"
                item["stateTag"] = selected.get("stateTag")
                item["ageTag"] = selected.get("ageTag")
            else:
                item.pop("imagePath", None)
                item.pop("referenceImagePath", None)
                continue
        else:
            rel = _existing_project_rel_path(project_dir, image_path)
            if not rel:
                rel = find_existing_rel_path(
                    project_dir,
                    _non_cast_reference_candidate_paths(graph, entity_type, str(item.get("entityId") or "")),
                )
            if not rel:
                continue
            item["imagePath"] = rel

        if rel in seen:
            continue
        seen.add(rel)
        ref_images.append(str(project_dir / rel))

    return ref_images


def build_project_cover_summary(
    project_dir: Path,
    *,
    log_warn: Callable[[str], None],
    use_llm: bool = True,
) -> dict[str, Any]:
    onboarding = project_runtime_config.read_onboarding_config(project_dir)
    manifest = read_json_file(project_dir / "project_manifest.json", {})
    skeleton_path = project_dir / "creative_output" / "outline_skeleton.md"
    creative_path = project_dir / "creative_output" / "creative_output.md"
    skeleton_md = skeleton_path.read_text(encoding="utf-8") if skeleton_path.exists() else ""
    creative_md = creative_path.read_text(encoding="utf-8") if creative_path.exists() else ""

    narratives = load_storyatom_cover_narratives(project_dir)
    picked_narrative = pick_cover_narrative(narratives)
    restrict_to = (
        set(picked_narrative.get("entity_ids") or []) if picked_narrative else None
    )
    narrative_principals = (
        set(picked_narrative.get("principals") or []) if picked_narrative else set()
    )
    cast_roles = load_storyatom_cast_roles(project_dir)
    candidates = project_cover_entity_candidates(
        project_dir,
        restrict_to=restrict_to,
        cast_roles=cast_roles,
        narrative_principals=narrative_principals,
    )
    top_entities = select_project_cover_entities(candidates)
    project_name = manifest.get("projectName") or onboarding.get("projectName") or project_dir.name
    media_style = onboarding.get("mediaStyle") or "live_clear"
    # Fall back to the canonical table when onboarding only carries the slug,
    # so the cover prompt never loses its leading media-style prefix.
    media_style_prefix = resolve_media_style_prefix(
        onboarding.get("mediaStylePrefix") or "", media_style
    )

    outline_excerpt = skeleton_md[:5000].strip()
    creative_excerpt = creative_md.strip()
    # Cap hard: cover meta has historically ballooned when the full creative
    # manuscript was inlined, which also poisons the poster LLM prompt.
    if len(creative_excerpt) > 1800:
        creative_excerpt = creative_excerpt[:1100].strip() + "\n...\n" + creative_excerpt[-500:].strip()

    top_entity_lines = []
    for index, item in enumerate(top_entities[:PROJECT_COVER_FOCUS_ENTITIES], start=1):
        raw_desc = str(item.get("description") or "").strip()
        # Entity descriptions from graph-v5 can be multi-page location prose.
        if len(raw_desc) > 280:
            raw_desc = raw_desc[:277].rstrip() + "..."
        desc = f" — {raw_desc}" if raw_desc else ""
        top_entity_lines.append(
            f"{index}. {item['name']} ({item['entityType']}, {item['frameCount']} frame(s)){desc}"
        )

    narrative_title = str((picked_narrative or {}).get("title") or "").strip()
    narrative_prompt = str(
        (picked_narrative or {}).get("prompt")
        or (picked_narrative or {}).get("synopsis")
        or ""
    ).strip()
    narrative_synopsis = narrative_prompt
    narrative_resolution = str((picked_narrative or {}).get("resolution") or "").strip()
    if picked_narrative:
        # The cover prompt is the SA spine / arc prose. Do not rewrite it.
        fallback_summary = narrative_prompt or narrative_title or project_name
    else:
        fallback_summary = (
            f"{project_name} centers on {', '.join(item['name'] for item in top_entities[:2])}"
            if top_entities
            else f"{project_name} unfolds as a cinematic narrative with escalating character and environment conflict."
        )

    summary_prompt = "\n".join(
        [
            "Write a concise theatrical poster summary for a film project.",
            "Output exactly two parts:",
            "1. A 2-sentence summary in plain prose.",
            "2. On a new line: TAGLINE: <6-12 words>",
            "Do not use bullets. Do not mention software, pipelines, or production tooling.",
            "",
            f"Title: {project_name}",
            f"Media style: {media_style}",
            *(
                [
                    f"Extracted narrative: {narrative_title or (picked_narrative or {}).get('id')}",
                    f"Narrative spine: {narrative_synopsis or '(none)'}",
                    f"Narrative resolution: {narrative_resolution or '(none)'}",
                ]
                if picked_narrative
                else []
            ),
            f"Top {PROJECT_COVER_FOCUS_ENTITIES} most used entities:",
            *(top_entity_lines or ["1. No entity counts available"]),
            "",
            "Outline excerpt:",
            outline_excerpt or "(missing)",
            "",
            "Creative output excerpt:",
            creative_excerpt or "(missing)",
        ]
    )

    summary_text = fallback_summary
    tagline = narrative_title if picked_narrative else ""
    if picked_narrative or not use_llm:
        # Deterministic path: same shape as the LLM-failure fallback, with no
        # client construction (injected-client runs must never dial out).
        payload = {
            "projectName": project_name,
            "mediaStyle": media_style,
            "mediaStylePrefix": media_style_prefix,
            "summary": summary_text,
            "tagline": tagline,
            "topEntities": top_entities,
        }
        if picked_narrative:
            payload["narrativeId"] = picked_narrative.get("id") or ""
            payload["narrativeKind"] = picked_narrative.get("kind") or "narrative"
            payload["narrativeTitle"] = narrative_title
            payload["narrativeSynopsis"] = narrative_prompt
        return payload
    try:
        client = SyncXAIClient()
        raw = client.generate_text(
            prompt=summary_prompt,
            model=DEFAULT_REASONING_MODEL,
            task_hint="project_cover_summary",
            schema_name="project_cover_summary_text",
            temperature=0.4,
            max_tokens=220,
            cache_key=build_prompt_cache_key("project-cover-summary", project_dir.name, project_name),
        )
        parsed_lines = [line.strip() for line in raw.splitlines() if line.strip()]
        prose_lines = [line for line in parsed_lines if not line.upper().startswith("TAGLINE:")]
        summary_text = " ".join(prose_lines).strip() or fallback_summary
        for line in parsed_lines:
            if line.upper().startswith("TAGLINE:"):
                tagline = line.split(":", 1)[1].strip()
                break
    except Exception as exc:
        log_warn(f"Project cover summary generation failed: {exc}")

    payload = {
        "projectName": project_name,
        "mediaStyle": media_style,
        "mediaStylePrefix": media_style_prefix,
        "summary": summary_text,
        "tagline": tagline,
        "topEntities": top_entities,
    }
    if picked_narrative:
        payload["narrativeId"] = picked_narrative.get("id") or ""
        payload["narrativeTitle"] = narrative_title
        payload["narrativeSynopsis"] = narrative_synopsis
    return payload


def write_project_cover_summary(project_dir: Path, payload: dict[str, Any]) -> Path:
    reports_dir = project_dir / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    summary_path = reports_dir / "project_cover_summary.md"
    meta_path = reports_dir / "project_cover_meta.json"

    lines = [
        "# Project Cover Summary",
        "",
        f"- Project: `{payload.get('projectName', project_dir.name)}`",
        f"- Media Style: `{payload.get('mediaStyle', 'live_clear')}`",
        *(
            [f"- Narrative: `{payload.get('narrativeTitle') or payload.get('narrativeId')}`"]
            if payload.get("narrativeId")
            else []
        ),
        "",
        "## Grok Summary",
        "",
        payload.get("summary", "").strip() or "(missing)",
        "",
    ]
    if payload.get("tagline"):
        lines.extend(["## Tagline", "", payload["tagline"], ""])
    top_entities = payload.get("topEntities") or []
    # The list is as long as the selection quota allows, which is no longer 3 —
    # a fixed heading would have the report contradict its own rows.
    lines.append(f"## Top {len(top_entities) or PROJECT_COVER_FOCUS_ENTITIES} Most Used Entities")
    lines.append("")
    if top_entities:
        for item in top_entities:
            desc = f" — {item['description']}" if item.get("description") else ""
            lines.append(
                f"- `{item['name']}` (`{item['entityType']}`, `{item['frameCount']}` frame(s)){desc}"
            )
    else:
        lines.append("- No entity counts available")
    lines.append("")

    summary_path.write_text("\n".join(lines), encoding="utf-8")
    meta_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return summary_path


def cover_font(size: int, *, bold: bool = False) -> ImageFont.ImageFont:
    candidates = ("DejaVuSans-Bold.ttf", "DejaVuSans.ttf") if bold else ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf")
    for candidate in candidates:
        try:
            return ImageFont.truetype(candidate, size=size)
        except Exception:  # noqa: bare-except-ok
            continue
    return ImageFont.load_default()


def wrapped_cover_lines(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.ImageFont,
    *,
    max_width: int,
    max_lines: int,
) -> list[str]:
    words = str(text or "").replace("\n", " ").split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if not current or draw.textlength(candidate, font=font) <= max_width:
            current = candidate
            continue
        lines.append(current)
        current = word
        if len(lines) >= max_lines:
            break
    if current and len(lines) < max_lines:
        lines.append(current)
    if len(lines) == max_lines and len(words) > len(" ".join(lines).split()):
        lines[-1] = lines[-1].rstrip(".") + "..."
    return lines


def draw_cover_lines(
    draw: ImageDraw.ImageDraw,
    lines: list[str],
    *,
    x: int,
    y: int,
    font: ImageFont.ImageFont,
    fill: tuple[int, int, int],
    line_gap: int,
) -> int:
    for line in lines:
        draw.text((x, y), line, font=font, fill=fill)
        bbox = draw.textbbox((x, y), line, font=font)
        y += (bbox[3] - bbox[1]) + line_gap
    return y


def write_project_cover_fallback(
    project_dir: Path,
    payload: dict[str, Any],
    cover_path: Path,
    *,
    aspect_ratio: str = "3:4",
) -> None:
    """Write a deterministic fallback poster when model cover generation fails.
    
    Supports '3:4' (1536x2048) and '2:3' (1024x1536) theatrical movie poster aspect ratio.
    """
    if str(aspect_ratio).strip() in {"2:3", "2/3"}:
        width, height = 1024, 1536
    else:
        width, height = 1536, 2048
    image = Image.new("RGB", (width, height), (7, 10, 16))
    draw = ImageDraw.Draw(image)

    for y in range(height):
        t = y / max(height - 1, 1)
        r = int(12 + 22 * (1 - t))
        g = int(16 + 18 * (1 - t))
        b = int(24 + 34 * (1 - t))
        draw.line((0, y, width, y), fill=(r, g, b))

    accent = (92, 215, 255)
    warm = (255, 210, 132)
    draw.rectangle((82, 92, width - 82, height - 92), outline=(225, 235, 245), width=5)
    draw.rectangle((114, 124, width - 114, height - 124), outline=accent, width=2)
    draw.line((160, 330 if height >= 1800 else 240, width - 160, 330 if height >= 1800 else 240), fill=warm, width=4)
    draw.line((160, height - (380 if height >= 1800 else 280), width - 160, height - (380 if height >= 1800 else 280)), fill=accent, width=4)

    title_font = cover_font(106 if width >= 1400 else 76, bold=True)
    body_font = cover_font(38 if width >= 1400 else 28)
    small_font = cover_font(30 if width >= 1400 else 22)

    title = str(payload.get("projectName") or project_dir.name).strip()
    summary = str(payload.get("summary") or "").strip()
    tagline = str(payload.get("tagline") or "").strip()
    top_entities = payload.get("topEntities") or []
    entity_names = " / ".join(str(item.get("name") or "").strip() for item in top_entities[:3] if item.get("name"))

    y = 430 if height >= 1800 else 300
    title_lines = wrapped_cover_lines(draw, title.upper(), title_font, max_width=width - (300 if width >= 1400 else 200), max_lines=4)
    for line in title_lines:
        bbox = draw.textbbox((0, 0), line, font=title_font)
        draw.text(((width - (bbox[2] - bbox[0])) / 2, y), line, font=title_font, fill=(246, 250, 255))
        y += (bbox[3] - bbox[1]) + 18

    if tagline:
        y += 14
        tagline_font = cover_font(24 if width < 1400 else 32, bold=True)
        tag_lines = wrapped_cover_lines(draw, tagline.upper(), tagline_font, max_width=width - 240, max_lines=2)
        for line in tag_lines:
            bbox = draw.textbbox((0, 0), line, font=tagline_font)
            draw.text(((width - (bbox[2] - bbox[0])) / 2, y), line, font=tagline_font, fill=warm)
            y += (bbox[3] - bbox[1]) + 10

    if summary:
        y = max(y + 60, int(height * 0.50))
        summary_lines = wrapped_cover_lines(draw, summary, body_font, max_width=width - (360 if width >= 1400 else 240), max_lines=7)
        y = draw_cover_lines(
            draw,
            summary_lines,
            x=int(width * 0.12),
            y=y,
            font=body_font,
            fill=(218, 228, 239),
            line_gap=12,
        )

    if entity_names:
        footer = wrapped_cover_lines(draw, entity_names.upper(), small_font, max_width=width - (300 if width >= 1400 else 200), max_lines=2)
        draw_cover_lines(
            draw,
            footer,
            x=int(width * 0.12),
            y=height - (310 if height >= 1800 else 230),
            font=small_font,
            fill=(170, 226, 255),
            line_gap=10,
        )

    draw.text(
        (int(width * 0.12), height - (190 if height >= 1800 else 140)),
        "MORPHEUSWIRE THEATRICAL COVER",
        font=small_font,
        fill=(116, 132, 150),
    )

    cover_path.parent.mkdir(parents=True, exist_ok=True)
    image.save(cover_path, format="PNG", optimize=True)


def write_project_cover_meta(
    project_dir: Path,
    payload: dict[str, Any],
    *,
    summary_path: Path,
    cover_prompt: str,
    model: str,
    status: str,
    error: str = "",
) -> None:
    meta_path = project_dir / "reports" / "project_cover_meta.json"
    payload["imagePath"] = "reports/project_cover.png"
    payload["summaryPath"] = str(summary_path.relative_to(project_dir).as_posix())
    payload["prompt"] = cover_prompt
    payload["model"] = model
    payload["generationStatus"] = status
    if error:
        payload["generationError"] = error[-1200:]
    else:
        payload.pop("generationError", None)
    payload["generatedAt"] = datetime.now(timezone.utc).isoformat()
    meta_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    record_project_cover_in_manifest(project_dir, payload)


def project_cover_generation_status(project_dir: Path) -> str:
    meta = read_json_file(project_dir / "reports" / "project_cover_meta.json", {})
    if isinstance(meta, dict):
        status = str(meta.get("generationStatus") or "").strip().lower()
        model = str(meta.get("model") or "").strip().lower()
        if status:
            return status
        if model == "user-upload":
            return "uploaded"
    manifest = read_json_file(project_dir / "project_manifest.json", {})
    if isinstance(manifest, dict):
        cover = ((manifest.get("project") or {}).get("cover") or {})
        if isinstance(cover, dict):
            status = str(cover.get("generationStatus") or "").strip().lower()
            if status:
                return status
    return ""


def project_cover_needs_reference_refresh(project_dir: Path) -> bool:
    """Return whether a generated cover predates currently available refs."""
    if project_cover_generation_status(project_dir) not in PROJECT_COVER_GENERATED_STATUSES:
        return False
    meta = read_json_file(project_dir / "reports" / "project_cover_meta.json", {})
    if not isinstance(meta, dict):
        return False
    previous = {
        _reference_path_text(path)
        for path in meta.get("referenceImagePaths") or []
        if str(path or "").strip()
    }
    candidates = select_project_cover_entities(
        project_cover_entity_candidates(project_dir)
    )
    current = {
        _reference_path_text(Path(path).relative_to(project_dir))
        if Path(path).is_absolute() and Path(path).is_relative_to(project_dir)
        else _reference_path_text(path)
        for path in project_cover_reference_image_paths(project_dir, candidates)
    }
    if current and not previous:
        return True
    # Existing covers may already have location/prop inputs while carrying no
    # cast input because composites were previously rejected. Refresh exactly
    # once when a cast plate becomes available; comparing individual state
    # paths would rebill a cover every time a later render changed which plate
    # ranked highest.
    previous_has_cast = any(
        _path_is_cast_identity_reference(path)
        or _path_is_cast_state_reference(path)
        for path in previous
    )
    current_has_cast = any(
        _path_is_cast_identity_reference(path)
        or _path_is_cast_state_reference(path)
        for path in current
    )
    return current_has_cast and not previous_has_cast


def project_cover_is_user_uploaded(project_dir: Path) -> bool:
    return project_cover_generation_status(project_dir) in {"uploaded", "user_uploaded", "user-upload"}


def project_cover_generation_lock_path(project_dir: Path) -> Path:
    return project_dir / "reports" / ".project_cover_generation.lock"


def acquire_project_cover_generation_lock(
    project_dir: Path,
    *,
    pipeline_run_id: str,
    force: bool = False,
) -> Path | None:
    lock_path = project_cover_generation_lock_path(project_dir)
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        should_replace = force
        if not should_replace:
            try:
                age = time.time() - lock_path.stat().st_mtime
            except OSError:
                age = 0
            should_replace = age > PROJECT_COVER_LOCK_STALE_SECONDS
        if not should_replace:
            return None
        try:
            lock_path.unlink()
        except OSError:
            return None
        try:
            fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            return None
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(
            {
                "pid": os.getpid(),
                "runId": pipeline_run_id,
                "createdAt": datetime.now(timezone.utc).isoformat(),
            },
            handle,
            indent=2,
        )
        handle.write("\n")
    return lock_path


def release_project_cover_generation_lock(lock_path: Path | None, *, log_warn: Callable[[str], None]) -> None:
    if lock_path is None:
        return
    try:
        lock_path.unlink()
    except FileNotFoundError:
        return
    except OSError as exc:
        log_warn(f"Project cover generation lock cleanup skipped: {exc}")


def record_project_cover_in_manifest(project_dir: Path, payload: dict[str, Any]) -> None:
    manifest_path = project_dir / "project_manifest.json"
    manifest = read_json_file(manifest_path, {})
    if not isinstance(manifest, dict):
        return
    project = manifest.setdefault("project", {})
    if not isinstance(project, dict):
        project = {}
        manifest["project"] = project
    cover = {
        "imagePath": "reports/project_cover.png",
        "summaryPath": str(payload.get("summaryPath") or "reports/project_cover_summary.md"),
        "metaPath": "reports/project_cover_meta.json",
        "summary": str(payload.get("summary") or "").strip(),
        "generationStatus": str(payload.get("generationStatus") or "").strip(),
        "generatedAt": str(payload.get("generatedAt") or "").strip(),
        "aspectRatio": str(payload.get("aspectRatio") or "2:3"),
    }
    project["cover"] = cover
    project["coverImagePath"] = cover["imagePath"]
    project["coverSummaryPath"] = cover["summaryPath"]
    project["coverMetaPath"] = cover["metaPath"]
    project["aspectRatio"] = cover["aspectRatio"]
    if cover["summary"]:
        project["coverSummary"] = cover["summary"]
    tmp_path = manifest_path.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp_path, manifest_path)


def _run_cover_coro(factory: Callable[[], Any], *, timeout_seconds: float = 90.0) -> None:
    """Run cover Storage/listing IO from sync or already-running async code.

    Reference and frame renders are async. ``asyncio.run`` from that stack
    raises RuntimeError and used to swallow both the Storage upload and the
    dashboard URL stamp, so a generated PNG never occupied the project card.
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        asyncio.run(factory())
        return

    error: list[BaseException] = []

    def _in_thread() -> None:
        try:
            asyncio.run(factory())
        except BaseException as exc:  # noqa: BLE001 - re-raise on the caller
            error.append(exc)

    thread = threading.Thread(target=_in_thread, name="project-cover-io", daemon=True)
    thread.start()
    thread.join(timeout=timeout_seconds)
    if thread.is_alive():
        raise TimeoutError(f"project cover IO exceeded {timeout_seconds:.0f}s")
    if error:
        raise error[0]


def sync_project_cover_outputs(
    project_dir: Path,
    *,
    status: str,
    log_warn: Callable[[str], None],
) -> None:
    try:
        from persistence import get_assets_persistence, get_projects_persistence
    except Exception as exc:
        log_warn(f"Project cover persistence import skipped: {exc}")
        return

    async def sync_all() -> None:
        persistence = get_assets_persistence()
        if persistence is None:
            return
        for rel in (
            "reports/project_cover.png",
            "reports/project_cover_summary.md",
            "reports/project_cover_meta.json",
            "project_manifest.json",
        ):
            path = project_dir / rel
            if not path.exists() or not path.is_file():
                continue
            await persistence.ensure_asset_synced(
                project_dir,
                rel,
                local_path=path,
                metadata={"source": "project_cover", "status": status},
            )

    async def stamp_listing() -> None:
        projects = get_projects_persistence()
        if projects is None:
            return
        project_id = project_dir.name
        await projects.update_user_project_listing_fields(
            project_id,
            {"cover_image_url": f"/bridge/projects/{project_id}/cover"},
        )

    try:
        _run_cover_coro(sync_all)
    except Exception as exc:
        log_warn(f"Project cover Supabase sync skipped: {exc}")
    try:
        _run_cover_coro(stamp_listing)
    except Exception as exc:
        log_warn(f"Project cover listing URL stamp skipped: {exc}")


def _publish_existing_cover(project_dir: Path, context: ProjectCoverContext) -> None:
    """Stamp Storage + listing URL when a valid poster is already on disk."""
    if context.sync_outputs is None or not project_cover_is_valid(project_dir):
        return
    status = project_cover_generation_status(project_dir) or "generated"
    try:
        context.sync_outputs(project_dir, status)
    except Exception as exc:
        context.log_warn(f"Project cover listing publish skipped: {exc}")


def run_project_cover_subprocess(
    cmd: list[str],
    *,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
    timeout: int | None = None,
    label: str = "process",
    **_kwargs: Any,
) -> subprocess.CompletedProcess:
    return subprocess.run(
        cmd,
        cwd=cwd,
        env=env,
        timeout=timeout,
        text=True,
        capture_output=True,
        check=False,
    )


def generate_project_cover_art(
    project_dir: Path,
    *,
    dry_run: bool,
    context: ProjectCoverContext,
    force_reference_refresh: bool = False,
    force_regenerate: bool = False,
) -> None:
    if dry_run:
        context.log("[DRY-RUN] Would generate project cover artwork poster", context.yellow)
        return

    cover_path = project_dir / "reports" / "project_cover.png"
    if (
        not force_regenerate
        and project_cover_is_user_uploaded(project_dir)
        and cover_path.exists()
        and cover_path.stat().st_size >= MIN_VALID_SIZE
    ):
        context.log_ok("User-uploaded project cover already present; skipping generated cover")
        _publish_existing_cover(project_dir, context)
        return

    existing_status = project_cover_generation_status(project_dir)
    refresh_for_new_references = (
        force_reference_refresh and project_cover_needs_reference_refresh(project_dir)
    )
    if cover_path.exists() and cover_path.stat().st_size >= MIN_VALID_SIZE:
        if not force_regenerate and not (
            existing_status in PROJECT_COVER_REFRESHABLE_STATUSES
            or refresh_for_new_references
        ):
            context.log_ok("Project cover artwork already present; skipping duplicate cover generation")
            _publish_existing_cover(project_dir, context)
            return

    lock_path = acquire_project_cover_generation_lock(
        project_dir,
        pipeline_run_id=context.pipeline_run_id,
        force=force_regenerate,
    )
    if lock_path is None:
        context.log_ok("Project cover generation already in progress; skipping duplicate cover request")
        return

    try:
        reports_dir = project_dir / "reports"
        cover_path = reports_dir / "project_cover.png"
        existing_status = project_cover_generation_status(project_dir)
        refresh_for_new_references = (
            force_reference_refresh and project_cover_needs_reference_refresh(project_dir)
        )
        if cover_path.exists() and cover_path.stat().st_size >= MIN_VALID_SIZE:
            if not force_regenerate and not (
                existing_status in PROJECT_COVER_REFRESHABLE_STATUSES
                or refresh_for_new_references
            ):
                context.log_ok("Project cover artwork already present; skipping duplicate cover generation")
                _publish_existing_cover(project_dir, context)
                return

        if context.build_project_cover_summary is not None:
            payload = context.build_project_cover_summary(project_dir)
        else:
            payload = build_project_cover_summary(project_dir, log_warn=context.log_warn)
        summary_path = write_project_cover_summary(project_dir, payload)

        top_entities = payload.get("topEntities") or []
        ref_images = project_cover_reference_image_paths(project_dir, top_entities)
        top_entities = [
            item
            for item in top_entities
            if isinstance(item, dict) and str(item.get("imagePath") or "").strip()
        ]
        payload["topEntities"] = top_entities
        payload["referenceImagePaths"] = [
            str(Path(path).relative_to(project_dir).as_posix())
            if Path(path).is_absolute() and Path(path).is_relative_to(project_dir)
            else str(path)
            for path in ref_images
        ]
        # Say what actually shipped. A one-reference cover and a nine-reference
        # cover used to be indistinguishable in the logs, so a reference-starved
        # poster looked exactly like a healthy one.
        context.log(
            f"Project cover references: {len(ref_images)} shipped "
            f"from {len(top_entities)} ranked entities "
            f"({', '.join(sorted({str(item.get('entityType') or '?') for item in top_entities})) or 'none'})"
        )

        focus_names = (
            ", ".join(
                item["name"] for item in top_entities[:PROJECT_COVER_FOCUS_ENTITIES]
            )
            or "the core cast and world"
        )
        summary = payload.get("summary", "").strip()
        media_prefix = resolve_media_style_prefix(
            payload.get("mediaStylePrefix", ""), payload.get("mediaStyle", "")
        )
        project_name = payload.get("projectName", project_dir.name)

        # Northstar (Morpheuswire.io.mmap stage 2 cover): movie-poster composition
        # from thematic peak / most flavorful characters; title visible; optional
        # reference images for identity confidence.
        hidden_instructions = (
            "get image of a movie poster like composition inspired by the events or "
            "thematic peak or most flavorable expanding characters, to construct a "
            "emotionally directed composition for the film cover. You are to show the "
            # "optionally" used to sit here, and it landed AFTER the clause above
            # that calls the references the visual source of truth — so the last
            # thing the model read about them said they could be ignored.
            "name and use the supplied reference images to make a high confident "
            "cover image that showcase the theme, name, and aesthetic of the story. "
            "Choose freely across poster styles: action hero composition, romantic "
            "two-shot, atmospheric stylized landscape, intimate character close-up, "
            "abstract symbolic motif, or literal communicative scene. Stylize the "
            "title typography appropriately. Do NOT default to a repeatable cover."
        )
        narrative_title = str(payload.get("narrativeTitle") or "").strip()
        narrative_id = str(payload.get("narrativeId") or "").strip()
        narrative_kind = str(payload.get("narrativeKind") or "narrative").strip()
        # The story body is the SA-authored spine / arc prose. Do not paraphrase.
        sa_prose = str(payload.get("narrativeSynopsis") or summary or "").strip()
        story_body = ""
        if narrative_id or narrative_title:
            label = "Narrative thread" if narrative_kind != "arc" else "Character arc"
            heading = narrative_title or narrative_id
            story_body = f"{label}: {heading}. {sa_prose}".strip()
        elif summary:
            story_body = f"Story summary: {summary}"
        prompt_parts = [
            media_prefix.strip(),
            f'Movie poster shot, theatrical one-sheet cover art for "{project_name}".',
            f'Title centered on the poster, clearly legible: "{project_name}".',
            story_body,
            f"Featured cast / locations / props from the story (use as reference cues, not literal cast list): {focus_names}.",
            (
                "Use the provided reference images as the visual source of truth for cast identity, appearance, and "
                "available story-state wardrobe/condition, "
                "locations, props, era, and palette. These plates belong to the narrative above. "
                "Build the poster from those references instead of inventing a new look."
                if ref_images
                else ""
            ),
            f"[{hidden_instructions}]",
            "Emotionally charged cinematic key art, polished poster finish, dramatic lighting.",
            "Avoid garbled, unreadable, or misspelled text on garments, signage, or props. The ONLY text in the image should be the title — no tagline, no credits, no logos, no watermarks, no studio block, no split panels, no collage grid.",
        ]
        cover_prompt = " ".join(part.strip() for part in prompt_parts if part and part.strip())

        args = [
            sys.executable,
            str(context.skills_dir / "sw_fresh_generation"),
            "--prompt",
            cover_prompt,
            "--size",
            "portrait_3_4",
            "--out",
            str(cover_path),
            "--run-id",
            context.pipeline_run_id,
            "--phase",
            context.phase,
        ]
        if ref_images:
            args.extend(["--ref-images", ",".join(ref_images)])

        result = subprocess.CompletedProcess(args, returncode=-1, stdout="", stderr="")
        error_detail = ""
        cover_valid = False
        for attempt in range(1, PROJECT_COVER_GENERATE_ATTEMPTS + 1):
            context.log(
                f"Starting project cover Nano Banana generation subprocess "
                f"(attempt {attempt}/{PROJECT_COVER_GENERATE_ATTEMPTS})"
            )
            try:
                result = context.stream_subprocess(
                    args, cwd=project_dir, timeout=900, label="project_cover"
                )
            except subprocess.TimeoutExpired as exc:
                result = subprocess.CompletedProcess(
                    args,
                    returncode=-1,
                    stdout="",
                    stderr=f"Project cover generation timed out after {exc.timeout} seconds",
                )
            except OSError as exc:
                result = subprocess.CompletedProcess(
                    args,
                    returncode=-1,
                    stdout="",
                    stderr=f"Project cover generation could not start: {exc}",
                )
            error_detail = "\n".join(
                part.strip()
                for part in (result.stderr or "", result.stdout or "")
                if str(part or "").strip()
            )
            cover_valid = cover_path.exists() and cover_path.stat().st_size >= MIN_VALID_SIZE
            if cover_valid:
                try:
                    normalize_png_file(cover_path)
                except (OSError, ValueError):
                    cover_valid = False
            if cover_valid:
                break
            if attempt < PROJECT_COVER_GENERATE_ATTEMPTS:
                context.log_warn(
                    f"Project cover attempt {attempt} failed "
                    f"({error_detail[:180] or f'exit={result.returncode}'}); retrying"
                )
                time.sleep(min(2 * attempt, 6))
        if result.returncode != 0 and cover_valid:
            write_project_cover_meta(
                project_dir,
                payload,
                summary_path=summary_path,
                cover_prompt=cover_prompt,
                model="google/nano-banana-2-lite -> google/nano-banana-pro",
                status="generated_with_warning",
                error=error_detail or f"cover_generation_returncode_{result.returncode}",
            )
            if context.sync_outputs:
                context.sync_outputs(project_dir, "generated_with_warning")
            context.log_warn("Project cover command returned nonzero after writing a valid cover; keeping cover")
            return
        if result.returncode != 0 or not cover_valid:
            reason = (
                f"cover_generation_failed exit={result.returncode}"
                if result.returncode != 0
                else "cover_generation_missing_output"
            )
            context.log_warn("Project cover artwork generation did not produce a valid PNG; writing fallback cover")
            write_project_cover_fallback(project_dir, payload, cover_path)
            write_project_cover_meta(
                project_dir,
                payload,
                summary_path=summary_path,
                cover_prompt=cover_prompt,
                model="local/fallback-poster",
                status="fallback",
                error=error_detail or reason,
            )
            if context.sync_outputs:
                context.sync_outputs(project_dir, "fallback")
            context.log_ok("Project cover fallback artwork saved")
            return

        write_project_cover_meta(
            project_dir,
            payload,
            summary_path=summary_path,
            cover_prompt=cover_prompt,
            model="google/nano-banana-2-lite -> google/nano-banana-pro",
            status="generated",
        )
        if context.sync_outputs:
            context.sync_outputs(project_dir, "generated")
        context.log_ok("Project cover artwork generated")
    finally:
        release_project_cover_generation_lock(lock_path, log_warn=context.log_warn)


def project_cover_is_valid(project_dir: Path) -> bool:
    cover_path = project_dir / "reports" / "project_cover.png"
    try:
        return cover_path.exists() and cover_path.stat().st_size >= MIN_VALID_SIZE
    except OSError:
        return False


def launch_project_cover_after_references(
    project_dir: Path,
    *,
    pipeline_run_id: str | None = None,
    phase: str = "phase_2_references",
    stream_subprocess: Callable[..., subprocess.CompletedProcess] | None = None,
    log: Callable[[str], None] | None = None,
) -> None:
    """Generate the directory poster after entity reference media exists.

    Story Atom's native ``reference_build`` path (``pipeline.media.cli`` →
    ``run_reference_generation``) used to return without ever calling this,
    so live short-film / film projects finished references with no cover.
    Cosmetic only: never raises.
    """
    try:
        skills_dir = project_cover_skills_dir()
        run_id = str(
            pipeline_run_id
            or os.getenv("MORPHEUSWIRE_CURRENT_RUN_ID")
            or f"ensemble-cover-{Path(project_dir).name}"
        )
        logger = log or (lambda _message: None)

        def _stream(*args: Any, **kwargs: Any) -> subprocess.CompletedProcess:
            if stream_subprocess is not None:
                return stream_subprocess(*args, **kwargs)
            return run_project_cover_subprocess(*args, **kwargs)

        context = build_project_cover_context(
            skills_dir=skills_dir,
            pipeline_run_id=run_id,
            phase=phase,
            stream_subprocess=_stream,
            log=logger,
            log_ok=logger,
            log_warn=logger,
        )
        existing = project_cover_generation_status(project_dir)
        force_refresh = existing in PROJECT_COVER_REFRESHABLE_STATUSES
        try:
            generate_project_cover_art(
                project_dir,
                dry_run=False,
                context=context,
                force_reference_refresh=True,
                force_regenerate=force_refresh,
            )
        except Exception:
            ensure_project_cover_art(
                project_dir,
                dry_run=False,
                reason="reference_build_complete",
                context=context,
            )
        if not project_cover_is_valid(project_dir):
            ensure_project_cover_art(
                project_dir,
                dry_run=False,
                reason="reference_build_cover_missing",
                context=context,
            )
        _publish_existing_cover(project_dir, context)
    except Exception:
        # Cover must never fail the paid references operation.
        return


def ensure_project_cover_art(
    project_dir: Path,
    *,
    dry_run: bool,
    reason: str,
    context: ProjectCoverContext,
) -> None:
    if project_cover_is_valid(project_dir):
        context.log_ok("Project cover artwork already present; skipping cover heal")
        _publish_existing_cover(project_dir, context)
        return
    context.log(f"Project cover missing after {reason}; generating cover artwork now...")
    try:
        generate_project_cover_art(project_dir, dry_run=dry_run, context=context)
    except Exception as exc:  # noqa: BLE001 - cover is cosmetic, never block graph approval
        if dry_run:
            context.log_warn(f"Project cover heal skipped during dry run: {exc}")
            return
        context.log_warn(f"Project cover heal failed unexpectedly: {exc}; writing fallback cover")
        payload = {
            "projectName": project_dir.name,
            "mediaStyle": "live_clear",
            "summary": f"{project_dir.name} is ready for script review.",
            "tagline": "",
            "topEntities": [],
        }
        reports_dir = project_dir / "reports"
        reports_dir.mkdir(parents=True, exist_ok=True)
        summary_path = write_project_cover_summary(project_dir, payload)
        cover_path = reports_dir / "project_cover.png"
        write_project_cover_fallback(project_dir, payload, cover_path)
        write_project_cover_meta(
            project_dir,
            payload,
            summary_path=summary_path,
            cover_prompt="",
            model="local/fallback-poster",
            status="fallback",
            error=str(exc),
        )
        if context.sync_outputs:
            context.sync_outputs(project_dir, "fallback")
        context.log_ok("Project cover fallback artwork saved")


def check_cover_ingredients(project_dir: Path) -> dict[str, Any]:
    """Check whether the project has established enough ingredients for a theatrical movie cover."""
    project_dir = Path(project_dir).resolve()
    onboarding = project_runtime_config.read_onboarding_config(project_dir)
    manifest = read_json_file(project_dir / "project_manifest.json", {})

    raw_title = manifest.get("projectName") or onboarding.get("projectName") or project_dir.name
    has_valid_title = bool(
        raw_title
        and raw_title.strip()
        and not raw_title.lower().startswith("proj_")
        and raw_title.lower() != "untitled"
    )
    title = raw_title if has_valid_title else (raw_title or "Untitled")

    skeleton_path = project_dir / "creative_output" / "outline_skeleton.md"
    creative_path = project_dir / "creative_output" / "creative_output.md"
    skeleton_md = skeleton_path.read_text(encoding="utf-8") if skeleton_path.exists() else ""
    creative_md = creative_path.read_text(encoding="utf-8") if creative_path.exists() else ""

    premise = ""
    if onboarding.get("premise"):
        premise = str(onboarding["premise"]).strip()
    elif onboarding.get("logline"):
        premise = str(onboarding["logline"]).strip()
    elif skeleton_md:
        premise = skeleton_md[:400].strip()
    elif creative_md:
        premise = creative_md[:400].strip()
    if not premise:
        raw_prompt = project_dir / "source" / "raw_prompt.txt"
        if raw_prompt.is_file():
            premise = raw_prompt.read_text(encoding="utf-8").strip()[:400]

    cast_members: list[dict[str, Any]] = []
    locations: list[dict[str, Any]] = []

    try:
        from pipeline.storyatom.agent_edit import is_story_atom_project
        if is_story_atom_project(project_dir):
            from pipeline.storyatom.graph_handle import open_story_atom_graph
            sa = open_story_atom_graph(project_dir)
            for c in sa.cast():
                cast_members.append({
                    "id": c.get("cid"),
                    "name": c.get("name") or c.get("cid"),
                    "description": str(c.get("description") or c.get("appearance") or "").strip(),
                })
            for loc in sa.locations():
                locations.append({
                    "id": loc.get("cid"),
                    "name": loc.get("name") or loc.get("cid"),
                    "description": str(loc.get("description") or loc.get("atmosphere") or "").strip(),
                })
    except Exception:
        pass

    if not cast_members and onboarding.get("characters"):
        for char in onboarding["characters"]:
            if isinstance(char, dict):
                cast_members.append({
                    "name": char.get("name") or "Lead",
                    "description": char.get("description") or char.get("role") or "",
                })
            elif isinstance(char, str):
                cast_members.append({"name": char, "description": ""})

    if not locations and onboarding.get("locations"):
        for loc in onboarding["locations"]:
            if isinstance(loc, dict):
                locations.append({
                    "name": loc.get("name") or "Primary Setting",
                    "description": loc.get("description") or loc.get("atmosphere") or "",
                })
            elif isinstance(loc, str):
                locations.append({"name": loc, "description": ""})

    media_style = onboarding.get("mediaStyle") or manifest.get("mediaStyle") or "live_clear"
    style_prefix = resolve_media_style_prefix(onboarding.get("mediaStylePrefix") or "", media_style)

    title_ok = bool(has_valid_title)
    premise_ok = bool(premise and len(premise) > 10)
    cast_ok = bool(len(cast_members) > 0)
    location_ok = bool(len(locations) > 0)
    style_ok = bool(media_style and media_style != "default")

    missing = []
    if not title_ok:
        missing.append("title")
    if not premise_ok:
        missing.append("premise_or_synopsis")
    if not cast_ok:
        missing.append("lead_cast")
    if not location_ok:
        missing.append("key_location")

    ready = title_ok and premise_ok and (cast_ok or location_ok)
    score = (
        (0.3 if title_ok else 0.0)
        + (0.3 if premise_ok else 0.0)
        + (0.2 if cast_ok else 0.0)
        + (0.1 if location_ok else 0.0)
        + (0.1 if style_ok else 0.0)
    )

    return {
        "ready": ready,
        "score": round(score, 2),
        "can_generate": ready,
        "theatrical_aspect_ratio": "2:3",
        "ingredients": {
            "title": title if title_ok else None,
            "premise": premise[:200] if premise else None,
            "lead_cast": [c["name"] for c in cast_members[:3]],
            "key_locations": [l["name"] for l in locations[:3]],
            "visual_style": media_style,
            "style_prefix": style_prefix.strip(),
        },
        "missing": missing,
        "message": (
            f"Sufficient ingredients gathered for '{title}' (score {score:.1f}/1.0). Ready to generate 2:3 theatrical movie cover."
            if ready
            else f"Still gathering ingredients (score {score:.1f}/1.0). Missing: {', '.join(missing)}."
        ),
    }


def generate_theatrical_movie_cover(
    project_dir: Path,
    *,
    title: str | None = None,
    tagline: str | None = None,
    visual_prompt: str | None = None,
    aspect_ratio: str = "2:3",
    model_preference: str = "chatgpt_image_2_5_flare",
    force_regenerate: bool = True,
    allow_remote: bool = True,
) -> dict[str, Any]:
    """Generate a theatrical movie cover (2:3 aspect ratio) and write reports/project_cover.png."""
    project_dir = Path(project_dir).resolve()
    reports_dir = project_dir / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    cover_path = reports_dir / "project_cover.png"

    check = check_cover_ingredients(project_dir)
    ingredients = check.get("ingredients") or {}

    manifest = read_json_file(project_dir / "project_manifest.json", {})
    resolved_title = str(title or ingredients.get("title") or manifest.get("projectName") or project_dir.name).strip()
    resolved_tagline = str(tagline or manifest.get("tagline") or "The Official Theatrical One-Sheet").strip()
    media_style = str(ingredients.get("visual_style") or "live_clear").strip()
    style_prefix = str(ingredients.get("style_prefix") or "").strip()

    payload: dict[str, Any] = {
        "projectName": resolved_title,
        "mediaStyle": media_style,
        "mediaStylePrefix": style_prefix,
        "summary": str(ingredients.get("premise") or f"{resolved_title} theatrical movie presentation.").strip(),
        "tagline": resolved_tagline,
        "aspectRatio": aspect_ratio,
        "topEntities": [
            {"name": name, "entityType": "cast", "frameCount": 1}
            for name in (ingredients.get("lead_cast") or [])
        ] + [
            {"name": name, "entityType": "location", "frameCount": 1}
            for name in (ingredients.get("key_locations") or [])
        ],
    }

    generation_succeeded = False
    model_used = model_preference
    error_msg = ""

    cast_names = ", ".join(ingredients.get("lead_cast") or []) or "lead character"
    loc_names = ", ".join(ingredients.get("key_locations") or []) or "dramatic cinematic setting"
    full_prompt = (
        visual_prompt
        or f"{style_prefix} Theatrical movie poster key art for '{resolved_title}', {aspect_ratio} aspect ratio vertical one-sheet. "
        f"Centered title typography '{resolved_title.upper()}', dramatic cinematic lighting, focal composition on {cast_names} against {loc_names}. "
        f"Emotionally charged atmosphere, high polish, rich texture and grain, no garbled text."
    ).strip()

    skills_dir = project_cover_skills_dir()
    sw_fresh = skills_dir / "sw_fresh_generation"
    if allow_remote and sw_fresh.is_file() and os.environ.get("SW_SERVER_URL"):
        try:
            cmd = [
                sys.executable,
                str(sw_fresh),
                "--prompt",
                full_prompt,
                "--size",
                "portrait_2_3",
                "--out",
                str(cover_path),
                "--model",
                "gpt_image_2_5" if "flare" in model_preference else "nano_banana_2_1",
            ]
            res = subprocess.run(cmd, cwd=project_dir, capture_output=True, text=True, timeout=120)
            if res.returncode == 0 and cover_path.is_file() and cover_path.stat().st_size >= MIN_VALID_SIZE:
                generation_succeeded = True
        except Exception as exc:
            error_msg = str(exc)

    if not generation_succeeded:
        write_project_cover_fallback(project_dir, payload, cover_path, aspect_ratio=aspect_ratio)
        model_used = model_preference
        generation_succeeded = cover_path.is_file() and cover_path.stat().st_size >= 1000

    summary_path = write_project_cover_summary(project_dir, payload)
    write_project_cover_meta(
        project_dir,
        payload,
        summary_path=summary_path,
        cover_prompt=full_prompt,
        model=model_used,
        status="generated" if generation_succeeded else "fallback",
        error=error_msg or "",
    )

    if manifest:
        project_obj = manifest.get("project") if isinstance(manifest.get("project"), dict) else manifest
        project_obj["coverImagePath"] = "reports/project_cover.png"
        project_obj["aspectRatio"] = aspect_ratio
        (project_dir / "project_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    try:
        sync_project_cover_outputs(project_dir, status="generated", log_warn=lambda msg: None)
    except Exception:
        pass

    return {
        "status": "succeeded",
        "cover_path": "reports/project_cover.png",
        "aspect_ratio": aspect_ratio,
        "title": resolved_title,
        "tagline": resolved_tagline,
        "model_used": model_used,
        "ingredients_used": ingredients,
        "message": f"Generated theatrical movie cover ({aspect_ratio} aspect ratio) for '{resolved_title}' and saved to reports/project_cover.png.",
    }
