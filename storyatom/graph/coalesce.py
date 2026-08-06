"""Deterministic merge of phase artifacts into project_graph.json."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from storyatom.graph.atmosphere import world_atmosphere

from storyatom.graph.normalize import (
    apply_cast_enrichment,
    apply_location_geography,
    normalize_beats_for_scene,
    normalize_location_enrichment,
    normalize_world_doc,
    remap_frame_parents,
    remark_location_optionals,
    scan_placeholder_strings,
)
from storyatom.sandbox import paths as P
from storyatom.sandbox.project import SandboxProject


def _load(project: SandboxProject, rel: str) -> Any:
    if project.exists(rel):
        return project.read_json(rel)
    return None


def _frame_matches(
    frame: dict[str, Any],
    *,
    scene_id: str,
    beat_id: str,
    event_id: str | None = None,
) -> bool:
    """Match frames with scene+beat (and optional event) — never beat id alone."""
    if frame.get("parent_beat_id") != beat_id:
        return False
    fs = frame.get("parent_scene_id")
    if fs and fs != scene_id:
        return False
    if event_id is not None:
        fe = frame.get("event_id")
        if fe is not None and fe != event_id:
            return False
    return True


def coalesce(project: SandboxProject) -> dict[str, Any]:
    status = _load(project, P.STATUS) or {}
    manifest = _load(project, P.INTAKE_MANIFEST) or {}
    world = _load(project, P.GRAPH_WORLD) or {}
    story = _load(project, P.GRAPH_STORY) or {}
    entities = _load(project, P.GRAPH_ENTITIES) or {}
    scenes = _load(project, P.GRAPH_SCENES) or {}
    beats = _load(project, P.GRAPH_BEATS) or {}
    frames = _load(project, P.GRAPH_FRAMES) or {}

    remarks: list[dict[str, Any]] = []
    id_map: dict[str, str] = {}

    # Mechanically expand excerpt tokens / stamp text from source grid (package time only)
    try:
        from storyatom.ingest.excerpts import ExcerptRegistry, harvest_and_expand
        from storyatom.ingest.multi import load_grid

        if project.exists(P.SOURCE_GRID_JSON):
            grid = load_grid(project)
            reg = ExcerptRegistry.from_dict(_load(project, P.SOURCE_EXCERPTS) or {})
            world, reg = harvest_and_expand(world, grid, reg)
            story, reg = harvest_and_expand(story, grid, reg)
            scenes, reg = harvest_and_expand(scenes, grid, reg)
            beats, reg = harvest_and_expand(beats, grid, reg)
            frames, reg = harvest_and_expand(frames, grid, reg)
            reg.fill_texts(grid)
            project.write_json(P.SOURCE_EXCERPTS, reg.to_dict())
        else:
            remarks.append(
                {
                    "code": "excerpt_expand_skipped",
                    "path": P.SOURCE_GRID_JSON,
                    "message": "No source grid; excerpt tokens left unresolved at package",
                    "severity": "info",
                }
            )
    except Exception as exc:
        remarks.append(
            {
                "code": "excerpt_expand_failed",
                "path": "source/excerpts",
                "message": f"Excerpt expansion failed: {type(exc).__name__}: {exc}",
                "severity": "warning",
            }
        )

    # Safety net: models sometimes nest cast/locations/props/factions under world.world
    world = normalize_world_doc(world if isinstance(world, dict) else {})

    cast = [dict(c) for c in (world.get("cast") or [])]
    locations = [dict(loc) for loc in (world.get("locations") or [])]
    props = [dict(p) for p in (world.get("props") or [])]
    factions = [dict(f) if isinstance(f, dict) else f for f in (world.get("factions") or [])]
    # The dress idiom every wardrobe in the graph was cut from. It ships with the
    # package for the same reason the atmosphere register does: without it the
    # finished graph cannot say where its clothes came from.
    cultures = [dict(c) for c in (world.get("cultures") or []) if isinstance(c, dict)]
    if not cast and not locations and not props:
        remarks.append(
            {
                "code": "world_entities_empty",
                "path": "world",
                "message": (
                    "No cast/locations/props after hoist from world graph — "
                    "wiki dashboard will show zeros. Check Phase 1 world.json shape."
                ),
                "severity": "warning",
            }
        )

    enrich_cast = (entities.get("cast") or {}) if isinstance(entities, dict) else {}
    enrich_loc = (entities.get("locations") or {}) if isinstance(entities, dict) else {}
    enrich_prop = (entities.get("props") or {}) if isinstance(entities, dict) else {}

    for i, c in enumerate(cast):
        cid = c.get("id")
        if cid and cid in enrich_cast:
            # Merge enrich states onto world ages (match ages[].id ↔ ages[].age_id)
            cast[i] = apply_cast_enrichment(c, enrich_cast[cid], remarks=remarks)
        else:
            cast[i] = apply_cast_enrichment(c, c.get("enrichment"), remarks=remarks)

    for i, loc in enumerate(locations):
        lid = loc.get("id")
        if lid and lid in enrich_loc:
            locations[i] = apply_location_geography(loc, enrich_loc[lid])
        elif loc.get("enrichment") or loc.get("interior") is not None or loc.get("exterior") is not None:
            locations[i] = apply_location_geography(loc, loc.get("enrichment"))

    for p in props:
        pid = p.get("id")
        if pid and pid in enrich_prop:
            p["enrichment"] = enrich_prop[pid]

    remarks.extend(remark_location_optionals(locations))

    scene_list = scenes.get("scenes") if isinstance(scenes, dict) else scenes
    if not isinstance(scene_list, list):
        scene_list = []

    beat_by_scene = beats.get("by_scene") if isinstance(beats, dict) else {}
    if not isinstance(beat_by_scene, dict):
        beat_by_scene = {}

    raw_frames = frames.get("frames") if isinstance(frames, dict) else []
    if not isinstance(raw_frames, list):
        raw_frames = []

    # Normalize all scenes' beats first (builds id_map for frame remap)
    normalized_by_scene: dict[str, dict[str, Any]] = {}
    for sc in scene_list:
        sid = str(sc.get("id") or "scene_unknown")
        raw = beat_by_scene.get(sid) or beat_by_scene.get(str(sid)) or {"beats": []}
        if not isinstance(raw, dict):
            raw = {"beats": []}
        normalized_by_scene[sid] = normalize_beats_for_scene(sid, raw, remarks, id_map)

    # Remap every frame's parents using id_map + its declared scene
    remapped_frames: list[dict[str, Any]] = []
    for fr in raw_frames:
        f = dict(fr)
        sid = f.get("parent_scene_id")
        # If missing scene, try resolve from beat id after map
        f = remap_frame_parents(f, id_map=id_map, scene_id=sid)
        remapped_frames.append(f)

    nested_scenes: list[dict[str, Any]] = []
    total_beats = 0
    total_events = 0
    nested_frame_count = 0
    used_frame_indexes: set[int] = set()
    seen_ids: dict[str, str] = {}

    def track_id(node_id: str | None, path: str) -> None:
        if not node_id:
            return
        if node_id in seen_ids and seen_ids[node_id] != path:
            remarks.append(
                {
                    "code": "duplicate_id",
                    "path": path,
                    "message": f"Duplicate id {node_id!r} also at {seen_ids[node_id]}",
                    "severity": "error",
                    "value": node_id,
                }
            )
        else:
            seen_ids[node_id] = path

    for sc in scene_list:
        sid = str(sc.get("id") or "scene_unknown")
        sc_copy = dict(sc)
        track_id(sid, f"scenes.{sid}")

        scene_beats_doc = normalized_by_scene.get(sid) or {"beats": []}
        beats_arr = scene_beats_doc.get("beats") or []
        nested_beats: list[dict[str, Any]] = []

        for b in beats_arr:
            b_copy = dict(b)
            bid = b_copy.get("id") or ""
            track_id(bid, f"scenes.{sid}.beats.{bid}")
            total_beats += 1

            events = list(b_copy.get("events") or [])
            event_frames_all: list[dict[str, Any]] = []

            for ev in events:
                total_events += 1
                eid = ev.get("id")
                track_id(eid, f"scenes.{sid}.beats.{bid}.events.{eid}")

                for idx, f in enumerate(remapped_frames):
                    if idx in used_frame_indexes:
                        continue
                    if not _frame_matches(f, scene_id=sid, beat_id=bid, event_id=eid):
                        continue
                    fr = dict(f)
                    fr["parent_scene_id"] = sid
                    fr["parent_beat_id"] = bid
                    fr["event_id"] = eid
                    event_frames_all.append(fr)
                    used_frame_indexes.add(idx)
                    nested_frame_count += 1

            # Fallback: frames with correct scene+beat but missing/mismatched event
            if not any(True for idx, f in enumerate(remapped_frames)
                       if idx not in used_frame_indexes
                       and _frame_matches(f, scene_id=sid, beat_id=bid)):
                pass
            else:
                for idx, f in enumerate(remapped_frames):
                    if idx in used_frame_indexes:
                        continue
                    if not _frame_matches(f, scene_id=sid, beat_id=bid):
                        continue
                    # only if event unset or not already claimed for another event
                    fe = f.get("event_id")
                    known_eids = {e.get("id") for e in events}
                    if fe and fe in known_eids:
                        continue  # should have matched above
                    if fe and fe not in known_eids:
                        # event id still wrong after remap — attach to first event if only one
                        if len(events) == 1:
                            fr = dict(f)
                            fr["parent_scene_id"] = sid
                            fr["parent_beat_id"] = bid
                            fr["event_id"] = events[0].get("id")
                            event_frames_all.append(fr)
                            used_frame_indexes.add(idx)
                            nested_frame_count += 1
                            remarks.append(
                                {
                                    "code": "frame_event_reattached",
                                    "path": f"scenes.{sid}.beats.{bid}",
                                    "message": f"Reattached frame event {fe!r} → {events[0].get('id')!r}",
                                    "severity": "info",
                                }
                            )
                        continue
                    # no event id: attach to first event without a frame yet or first event
                    target_eid = (events[0].get("id") if events else None)
                    fr = dict(f)
                    fr["parent_scene_id"] = sid
                    fr["parent_beat_id"] = bid
                    if target_eid:
                        fr["event_id"] = target_eid
                    event_frames_all.append(fr)
                    used_frame_indexes.add(idx)
                    nested_frame_count += 1

            b_copy["events"] = events
            b_copy["frames"] = event_frames_all
            nested_beats.append(b_copy)

        sc_copy["beats"] = nested_beats
        nested_scenes.append(sc_copy)

    orphan_frames: list[dict[str, Any]] = []
    for idx, f in enumerate(remapped_frames):
        if idx not in used_frame_indexes:
            orphan_frames.append(f)
            remarks.append(
                {
                    "code": "orphan_frame",
                    "path": f"frames.{f.get('event_id') or f.get('id') or idx}",
                    "message": "Frame could not be nested under scene+beat (check parent ids)",
                    "severity": "warning",
                    "parent_scene_id": f.get("parent_scene_id"),
                    "parent_beat_id": f.get("parent_beat_id"),
                    "event_id": f.get("event_id"),
                }
            )

    graph_body: dict[str, Any] = {
        "world": {
            "era": (world.get("world") or {}).get("era"),
            "advancements": (world.get("world") or {}).get("advancements"),
            # The aesthetic register every scene, beat and frame inherited.
            # Same helper the prompts use, so packaging tolerates both nestings
            # and drops placeholders instead of shipping "tone": "unknown".
            "atmosphere": world_atmosphere(world),
            # Reference images are graph nodes: what a supplied picture showed
            # and which entities it depicts. They fed every downstream phase, so
            # the packaged graph has to record them or the finished piece cannot
            # say where its appearances came from.
            "references": world.get("references") or [],
            "principles": (world.get("world") or {}).get("principles") or [],
            "species": (world.get("world") or {}).get("species") or {},
            "locations": locations,
            "factions": factions,
            "cultures": cultures,
            "cast": cast,
            "props": props,
            "assumptions": world.get("assumptions") or [],
        },
        "story": {
            "logline": story.get("logline"),
            "time_span": story.get("time_span"),
            # The telling's own register and the record that anyone changes.
            # Both are authored into `story.json` and both were absent from this
            # list, so they reached the atmosphere cascade — which reads
            # `story.json` directly — and were dropped from the packaged graph
            # and the wiki. An explicit key list silently loses every field
            # added after it was written.
            "genre": story.get("genre"),
            "arcs": story.get("arcs") or [],
            "narratives": story.get("narratives") or [],
            "dialogue": story.get("dialogue") or [],
            "key_events": story.get("key_events") or [],
            "assumptions": story.get("assumptions") or [],
        },
        "scenes": nested_scenes,
    }
    remarks.extend(scan_placeholder_strings(graph_body))

    by_sev = {"error": 0, "warning": 0, "info": 0}
    for r in remarks:
        sev = r.get("severity") or "info"
        by_sev[sev] = by_sev.get(sev, 0) + 1

    graph: dict[str, Any] = {
        "format": "storyatom.story_atom/v1",
        "meta": {
            "project_id": project.project_id,
            "name": status.get("name"),
            "creative_freedom": status.get("creative_freedom"),
            "scope": status.get("scope"),
            "intake": {
                "file_count": manifest.get("file_count"),
                "total_bytes": manifest.get("total_bytes"),
                "files": [
                    {
                        "name": f.get("original_name"),
                        "sha256": f.get("sha256"),
                        "bytes": f.get("bytes"),
                    }
                    for f in (manifest.get("files") or [])
                ],
            },
            "integrity": {
                "remarks_count": len(remarks),
                "by_severity": by_sev,
                "orphan_frames": len(orphan_frames),
                "id_rewrites": sum(1 for r in remarks if r.get("code", "").endswith("_rewritten")),
            },
        },
        **graph_body,
        "stats": {
            "cast": len(cast),
            "locations": len(locations),
            "props": len(props),
            "factions": len(factions),
            "cultures": len(cultures),
            "scenes": len(nested_scenes),
            "beats": total_beats,
            "events": total_events,
            "frames": nested_frame_count,
            "frames_flat": len(raw_frames),
            "orphan_frames": len(orphan_frames),
        },
        "remarks": remarks,
    }

    body = json.dumps(
        {k: v for k, v in graph.items() if k != "remarks"},
        sort_keys=True,
        ensure_ascii=False,
    )
    graph["meta"]["content_sha256"] = hashlib.sha256(body.encode("utf-8")).hexdigest()

    project.write_json(P.PROJECT_GRAPH, graph)
    # Plan contract name (identical payload)
    project.write_json(P.STORY_ATOM, graph)
    project.write_json("graph/remarks.json", {"remarks": remarks, "by_severity": by_sev})
    return graph
