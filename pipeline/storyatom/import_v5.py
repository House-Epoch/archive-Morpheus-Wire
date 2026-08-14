"""One-way import of a sealed legacy graph into a Story Atom sandbox.

Older projects store story in ``graph/narrative_graph.v5.json`` or the
pre-v5 ``graph/narrative_graph.json`` (schema 3 dicts). This module copies
that story into ``story_atom/imported_v5/graph/project_graph.json`` so the
Studio sockets and gate facts can read Story Atom. The source file is never
rewritten.

Failures return a quarantine record. Nothing is deleted.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pipeline.storyatom.legacy_v5 import (
    SOURCE_EMPTY,
    SOURCE_LEGACY_V5,
    SOURCE_STORY_ATOM,
    classify_story_source,
    ensure_legacy_v5_frozen,
    load_legacy_v5,
    story_source_path,
)

SANDBOX_NAME = "imported_v5"
SOURCE_QUARANTINE = "quarantine"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _text(value: Any) -> str:
    return str(value or "").strip()


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _as_rows(value: Any) -> list[dict[str, Any]]:
    """Schema 5 lists and schema 3 id→object maps both become a list of dicts."""
    if isinstance(value, list):
        return [item for item in value if isinstance(item, dict)]
    if not isinstance(value, dict) or not value:
        return []
    sample_keys = set(value.keys())
    # A single node dumped as a dict (rare) vs an id-keyed map.
    if sample_keys & {"cast_id", "location_id", "prop_id", "beat_id", "frame_id", "scene_id", "name"}:
        if not any(isinstance(item, dict) and ("cast_id" in item or "name" in item or "beat_id" in item) for item in value.values()):
            return [value]
    rows: list[dict[str, Any]] = []
    for key, item in value.items():
        if not isinstance(item, dict):
            continue
        row = dict(item)
        row.setdefault("id", key)
        rows.append(row)
    return rows


def _cid(prefix: str, raw: Any, fallback: str) -> str:
    text = _text(raw) or fallback
    if text.startswith(prefix):
        return text
    slug = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in text).strip("_")
    return f"{prefix}{slug or fallback}"


def _node(cid: str, type_name: str, fields: dict[str, Any]) -> dict[str, Any]:
    payload = {"cid": cid, **{key: value for key, value in fields.items() if value not in (None, "", [], {})}}
    return {
        "cid": cid,
        "type": type_name,
        "authored_by": "legacy_v5_import",
        "fields": payload,
        "body": "",
    }


def graph_to_story_atom_nodes(graph: dict[str, Any]) -> list[dict[str, Any]]:
    """Project a legacy graph dict into Story Atom ``nodes[]``."""
    nodes: list[dict[str, Any]] = []
    project = graph.get("project") if isinstance(graph.get("project"), dict) else {}
    story = graph.get("story") if isinstance(graph.get("story"), dict) else {}
    world = graph.get("world") if isinstance(graph.get("world"), dict) else {}

    synopsis = _text(story.get("synopsis")) or _text(project.get("extra_details")) or _text(world.get("world_description"))
    title = _text(project.get("title")) or _text(graph.get("title"))
    if synopsis or title:
        nodes.append(
            _node(
                "syn_main",
                "syn",
                {
                    "premise": synopsis or title,
                    "follows": _text(story.get("follows")),
                    "turns_on": _text(story.get("turns_on")),
                    "changes": _text(story.get("changes")),
                    "costs": _text(story.get("costs")),
                    "ends_on": _text(story.get("ends_on")),
                },
            )
        )

    aesthetic = _text(world.get("visuals")) or _text(project.get("media_style_prefix")) or _text(world.get("world_description"))
    if aesthetic:
        nodes.append(_node("aes_main", "aes", {"register": aesthetic}))

    for index, event in enumerate(_as_rows(story.get("key_events")) or [{"summary": item} for item in (story.get("key_events") or []) if isinstance(item, str)], start=1):
        line = _text(event.get("summary") or event.get("name") or event.get("title"))
        if line:
            nodes.append(_node(f"ke_{index:04d}", "ke", {"name": line, "summary": line}))

    for index, theme in enumerate(_as_rows(story.get("narratives")) or _as_rows(graph.get("themes")), start=1):
        name = _text(theme.get("title") or theme.get("name"))
        if name:
            nodes.append(
                _node(
                    f"nar_{index:04d}",
                    "nar",
                    {"title": name, "spine": _text(theme.get("spine") or theme.get("summary")), "resolution": _text(theme.get("resolution"))},
                )
            )

    for cast in _as_rows(graph.get("cast")):
        cid = _cid("cast_", cast.get("cast_id") or cast.get("id") or cast.get("name"), f"cast_{len(nodes)}")
        identity = cast.get("identity") if isinstance(cast.get("identity"), dict) else {}
        nodes.append(
            _node(
                cid,
                "cast",
                {
                    "name": _text(cast.get("name") or cast.get("display_name") or cid),
                    "role": _text(cast.get("role") or cast.get("station") or cast.get("summary")),
                    "station": _text(cast.get("station") or cast.get("summary")),
                    "description": _text(cast.get("description") or cast.get("summary")),
                    "branch": _text(cast.get("species") or "person"),
                    "genotype": identity or cast.get("genotype") or {},
                    "ages": [],
                },
            )
        )
        variants = cast.get("age_variants") if isinstance(cast.get("age_variants"), dict) else {}
        if not variants and _text(cast.get("age")):
            variants = {"default": {"name": _text(cast.get("age"))}}
        age_ids: list[str] = []
        for age_key, age in variants.items():
            age_row = age if isinstance(age, dict) else {"name": str(age)}
            age_cid = _cid("age_", age_row.get("age_id") or f"{cid}_{age_key}", f"age_{cid}_{age_key}")
            age_ids.append(age_cid)
            nodes.append(
                _node(
                    age_cid,
                    "age",
                    {
                        "name": _text(age_row.get("name") or age_key),
                        "cast_id": cid,
                        "edges": [{"to": cid, "type": "belongs_to"}],
                    },
                )
            )
        if age_ids:
            for node in nodes:
                if node.get("cid") == cid:
                    node["fields"]["ages"] = age_ids

    for location in _as_rows(graph.get("locations")):
        cid = _cid("loc_", location.get("location_id") or location.get("id") or location.get("name"), "loc_unknown")
        nodes.append(
            _node(
                cid,
                "loc",
                {
                    "name": _text(location.get("name") or cid),
                    "description": _text(location.get("description") or location.get("appearance")),
                },
            )
        )

    for sub in _as_rows(graph.get("sublocations")):
        cid = _cid("subloc_", sub.get("location_id") or sub.get("id") or sub.get("name"), "subloc_unknown")
        parent = _text(sub.get("parent_location_id") or sub.get("parent_id") or "")
        nodes.append(
            _node(
                cid,
                "subloc",
                {
                    "name": _text(sub.get("name") or cid),
                    "description": _text(sub.get("description") or sub.get("appearance")),
                    "parent_id": parent,
                    "edges": [{"to": parent, "type": "belongs_to"}] if parent else [],
                },
            )
        )

    for prop in _as_rows(graph.get("props")):
        cid = _cid("prop_", prop.get("prop_id") or prop.get("id") or prop.get("name"), "prop_unknown")
        nodes.append(
            _node(
                cid,
                "prop",
                {
                    "name": _text(prop.get("name") or cid),
                    "appearance": _text(prop.get("appearance") or prop.get("description")),
                    "function": _text(prop.get("function") or prop.get("description")),
                },
            )
        )

    scenes = _as_rows(graph.get("scenes"))
    beats = _as_rows(graph.get("beats"))
    frames = _as_rows(graph.get("frames"))
    if not scenes and beats:
        # Schema 3 often has beats but no scenes. One scene per beat keeps
        # outline counts and stage-3 reads non-empty.
        for index, beat in enumerate(beats, start=1):
            scene_id = _cid("scene_", beat.get("scene_id") or f"{index:04d}", f"scene_{index:04d}")
            scenes.append(
                {
                    "scene_id": scene_id,
                    "ordinal": index,
                    "title": _text(beat.get("title") or beat.get("beat_id") or scene_id),
                    "summary": _text(beat.get("summary") or beat.get("initial_action")),
                    "cast_ids": beat.get("cast_present") or beat.get("cast_ids") or [],
                    "location_ids": [beat.get("primary_location") or beat.get("location_id") or ""],
                }
            )

    for index, scene in enumerate(scenes, start=1):
        cid = _cid("scene_", scene.get("scene_id") or scene.get("id"), f"scene_{index:04d}")
        nodes.append(
            _node(
                cid,
                "scene",
                {
                    "title": _text(scene.get("title") or scene.get("heading") or cid),
                    "summary": _text(scene.get("summary") or scene.get("synopsis")),
                    "ordinal": scene.get("ordinal") or scene.get("number") or index,
                    "cast_ids": scene.get("cast_ids") or [],
                    "location_ids": scene.get("location_ids") or [],
                    "prop_ids": scene.get("prop_ids") or [],
                },
            )
        )

    for index, beat in enumerate(beats, start=1):
        cid = _cid("beat_", beat.get("beat_id") or beat.get("id"), f"beat_{index:04d}")
        scene_id = _text(beat.get("scene_id") or "")
        if not scene_id.startswith("scene_"):
            scene_id = _cid("scene_", scene_id or f"{index:04d}", f"scene_{index:04d}")
        line = _text(beat.get("initial_action") or beat.get("summary") or beat.get("title") or cid)
        nodes.append(
            _node(
                cid,
                "beat",
                {
                    "scene_id": scene_id,
                    "ordinal": beat.get("ordinal") or index,
                    "line": line,
                    "atmosphere": _text(beat.get("atmosphere")),
                    "initial_action": _text(beat.get("initial_action") or line),
                    "cast_ids": beat.get("cast_present") or beat.get("cast_ids") or [],
                    "location_id": _text(beat.get("primary_location") or beat.get("location_id")),
                },
            )
        )
        nodes.append(
            _node(
                _cid("chr_", f"{index:04d}", f"chr_{index:04d}"),
                "chr",
                {
                    "line": line,
                    "participants": beat.get("cast_present") or beat.get("cast_ids") or [],
                    "lane_seq": index,
                },
            )
        )

    for index, frame in enumerate(frames, start=1):
        cid = _cid("frame_", frame.get("frame_id") or frame.get("id"), f"frame_{index:04d}")
        nodes.append(
            _node(
                cid,
                "frame",
                {
                    "beat_id": _text(frame.get("beat_id") or frame.get("parent_beat_id")),
                    "scene_id": _text(frame.get("scene_id")),
                    "line": _text(frame.get("action_summary") or frame.get("narrative_beat") or frame.get("description")),
                    "cast_ids": frame.get("cast_ids") or [],
                    "location_id": _text(frame.get("location_id")),
                },
            )
        )

    for index, line in enumerate(_as_rows(graph.get("dialogue")), start=1):
        cid = _cid("dlg_", line.get("dialogue_id") or line.get("id"), f"dlg_{index:04d}")
        nodes.append(
            _node(
                cid,
                "dlg",
                {
                    "speaker_id": _text(line.get("speaker_id") or line.get("cast_id")),
                    "speaker_name": _text(line.get("speaker_name") or line.get("speaker")),
                    "text": _text(line.get("text") or line.get("line")),
                },
            )
        )

    return nodes


def import_legacy_v5(project_dir: Path | str) -> dict[str, Any]:
    """Write a Story Atom sandbox from a legacy graph, or quarantine.

    Idempotent when Story Atom is already ready. Never mutates the v5 file.
    """
    root = Path(project_dir)
    source = classify_story_source(root)
    if source == SOURCE_STORY_ATOM:
        return {"ok": True, "source": SOURCE_STORY_ATOM, "action": "already_story_atom"}

    graph = load_legacy_v5(root)
    if not isinstance(graph, dict) or not graph:
        record = {
            "source": SOURCE_QUARANTINE,
            "writable": False,
            "reason": "no readable legacy graph",
            "updated_at": _now(),
        }
        _write_json(story_source_path(root), record)
        return {"ok": False, "source": SOURCE_QUARANTINE, "action": "quarantine", "reason": record["reason"]}

    nodes = graph_to_story_atom_nodes(graph)
    if not nodes:
        record = {
            "source": SOURCE_QUARANTINE,
            "writable": False,
            "reason": "legacy graph projected to zero Story Atom nodes",
            "updated_at": _now(),
        }
        _write_json(story_source_path(root), record)
        return {"ok": False, "source": SOURCE_QUARANTINE, "action": "quarantine", "reason": record["reason"]}

    ensure_legacy_v5_frozen(root)
    sandbox = root / "story_atom" / SANDBOX_NAME
    package = {
        "format": "storyatom.graph/v1.5",
        "project": _text((graph.get("project") or {}).get("project_id") if isinstance(graph.get("project"), dict) else "") or root.name,
        "imported_from": SOURCE_LEGACY_V5,
        "imported_at": _now(),
        "counts": {"nodes": len(nodes)},
        "nodes": nodes,
    }
    _write_json(sandbox / "graph" / "project_graph.json", package)
    record = {
        "source": SOURCE_STORY_ATOM,
        "writable": False,
        "imported_from": SOURCE_LEGACY_V5,
        "sandbox": f"story_atom/{SANDBOX_NAME}",
        "node_count": len(nodes),
        "updated_at": _now(),
    }
    _write_json(story_source_path(root), record)
    return {
        "ok": True,
        "source": SOURCE_STORY_ATOM,
        "action": "imported",
        "node_count": len(nodes),
        "sandbox": str(sandbox),
        "prior_source": source or SOURCE_EMPTY,
    }


__all__ = [
    "SANDBOX_NAME",
    "SOURCE_QUARANTINE",
    "graph_to_story_atom_nodes",
    "import_legacy_v5",
]
