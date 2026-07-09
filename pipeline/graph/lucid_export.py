"""Lucid bootstrap export → Morpheus census / extract / culled shape.

Accepts a JSON snapshot from Lucid Lines phase-1/phase-2 export (or our
agreed ``lucid_export/`` bundle) and normalizes it for:

  - ``run_census``-compatible candidates
  - O2 ``extract`` (scenes, beats, dialogue, counts)
  - ``culled_items`` for corrector context
  - optional id_map for sketch_meta

Does **not** talk to Lucid DB or run Node — pure Python adapter over JSON.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence, Union

from pipeline.graph.extract.ids import mint_id, slugify
from pipeline.graph.sketch_types import CulledItem, SketchMeta


PathLike = Union[str, Path]


def load_lucid_export(path: PathLike) -> dict[str, Any]:
    """Load a Lucid export JSON file (single bundle or directory of parts)."""
    p = Path(path)
    if p.is_dir():
        bundle: dict[str, Any] = {}
        for name, key in (
            ("sketch_raw.json", None),
            ("culled_items.json", "culled_items"),
            ("counts.json", "counts"),
            ("source_text.txt", "_source_text_file"),
        ):
            fp = p / name
            if not fp.is_file():
                continue
            if name.endswith(".txt"):
                bundle["source_text"] = fp.read_text(encoding="utf-8", errors="replace")
            else:
                data = json.loads(fp.read_text(encoding="utf-8"))
                if key is None and isinstance(data, dict):
                    bundle.update(data)
                else:
                    bundle[key or name] = data
        # Prefer explicit source_text.txt if both exist
        src_txt = p / "source_text.txt"
        if src_txt.is_file():
            bundle["source_text"] = src_txt.read_text(encoding="utf-8", errors="replace")
        if not bundle:
            raise FileNotFoundError(f"No lucid export artifacts under {p}")
        return bundle
    data = json.loads(Path(p).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Lucid export root must be a JSON object")
    return data


def _kind_from_lucid_type(entity_type: str) -> str:
    t = (entity_type or "").strip().lower()
    if t in {"character", "cast", "chr"}:
        return "cast"
    if t in {"location", "loc", "place"}:
        return "location"
    if t in {"prop", "prp", "object"}:
        return "prop"
    if t in {"faction", "world", "world_detail"}:
        return "location" if t == "faction" else "cast"  # soft map; corrector can retype
    return "cast"


def _entity_list(raw: Mapping[str, Any]) -> list[dict[str, Any]]:
    if isinstance(raw.get("entities"), list):
        return list(raw["entities"])
    if isinstance(raw.get("entityRecords"), list):
        return list(raw["entityRecords"])
    if isinstance(raw.get("confirmed"), list):
        return list(raw["confirmed"])
    # Nested resolve result
    resolve = raw.get("resolveResult") or raw.get("resolve") or {}
    if isinstance(resolve, Mapping) and isinstance(resolve.get("confirmed"), list):
        return list(resolve["confirmed"])
    return []


def _noise_list(raw: Mapping[str, Any]) -> list[dict[str, Any]]:
    if isinstance(raw.get("culled_items"), list):
        return list(raw["culled_items"])
    if isinstance(raw.get("noise"), list):
        return list(raw["noise"])
    if isinstance(raw.get("noiseRemoved"), list):
        return list(raw["noiseRemoved"])
    resolve = raw.get("resolveResult") or raw.get("resolve") or {}
    if isinstance(resolve, Mapping) and isinstance(resolve.get("noise"), list):
        return list(resolve["noise"])
    return []


def _scene_list(raw: Mapping[str, Any]) -> list[dict[str, Any]]:
    if isinstance(raw.get("scenes"), list):
        return list(raw["scenes"])
    # Grain points
    points = raw.get("points") or raw.get("pointRecords") or []
    if isinstance(points, list):
        return [
            p
            for p in points
            if str(p.get("pointType") or p.get("point_type") or "").lower() == "scene"
            or p.get("grainLevel") == 1
            or p.get("grain_level") == 1
        ]
    return []


def _beat_list(raw: Mapping[str, Any]) -> list[dict[str, Any]]:
    if isinstance(raw.get("beats"), list):
        return list(raw["beats"])
    points = raw.get("points") or raw.get("pointRecords") or []
    if isinstance(points, list):
        return [
            p
            for p in points
            if str(p.get("pointType") or p.get("point_type") or "").lower() == "beat"
            or p.get("grainLevel") == 2
            or p.get("grain_level") == 2
        ]
    return []


def _dialogue_from_components(raw: Mapping[str, Any]) -> list[dict[str, Any]]:
    comps = raw.get("frame_components") or raw.get("frameComponents") or []
    out: list[dict[str, Any]] = []
    if not isinstance(comps, list):
        return out
    for c in comps:
        ctype = str(c.get("componentType") or c.get("component_type") or c.get("attachmentType") or "").lower()
        if ctype != "dialogue":
            continue
        out.append(
            {
                "speaker": c.get("speaker") or c.get("speaker_name") or "",
                "line": c.get("content") or c.get("text") or "",
                "scene_id": c.get("scene_id") or c.get("framePointId") or c.get("frame_point_id") or "",
                "pattern": "lucid_component",
                "offset": int(c.get("ordinal") or 0),
            }
        )
    return out


def adapt_lucid_export(raw: Mapping[str, Any]) -> dict[str, Any]:
    """Normalize Lucid export → ``{census, extract, culled_items, sketch_meta, source_text}``."""
    used_ids: set[str] = set()
    id_map: dict[str, str] = {}  # lucid id/name → morpheus id

    candidates: list[dict[str, Any]] = []
    for ent in _entity_list(raw):
        name = str(
            ent.get("display_name")
            or ent.get("name")
            or ent.get("entity_name")
            or ""
        ).strip()
        if not name:
            continue
        lucid_id = str(ent.get("id") or ent.get("entity_id") or "")
        kind = _kind_from_lucid_type(
            str(ent.get("entityType") or ent.get("entity_type") or ent.get("kind") or ent.get("deducedType") or "cast")
        )
        mid = mint_id(kind, name, used=used_ids)
        if lucid_id:
            id_map[lucid_id] = mid
        id_map[name.casefold()] = mid
        conf = ent.get("confidence")
        if conf is None:
            conf = ent.get("extract_confidence") or 0.7
        evidence = ent.get("evidence") or ent.get("contexts") or []
        if isinstance(evidence, str):
            evidence = [evidence]
        candidates.append(
            {
                "id": mid,
                "display_name": name,
                "kind_guess": kind,
                "confidence": float(conf or 0.0),
                "evidence": [str(e)[:200] for e in list(evidence)[:8]],
                "merged_from": list(ent.get("aliases") or ent.get("merged_from") or [])[:12],
                "mention_count": int(ent.get("mentionCount") or ent.get("mention_count") or 0),
                "lucid_id": lucid_id,
            }
        )

    culled: list[CulledItem] = []
    for n in _noise_list(raw):
        if isinstance(n, CulledItem):
            culled.append(n)
            continue
        name = str(n.get("name") or n.get("display_name") or "").strip()
        if not name:
            continue
        culled.append(
            CulledItem(
                name=name,
                kind_guess=_kind_from_lucid_type(
                    str(n.get("deducedType") or n.get("entityType") or n.get("kind_guess") or "")
                ),
                confidence=float(n.get("confidence") or 0.0),
                reason=str(n.get("reasoning") or n.get("reason") or "lucid_noise"),
                evidence=[str(e)[:160] for e in list(n.get("evidence") or n.get("contexts") or [])[:5]],
                mention_count=int(n.get("mentionCount") or n.get("mention_count") or 0),
                source="lucid_resolve",
                original_candidate_id=str(n.get("id") or ""),
            )
        )

    scenes_out: list[dict[str, Any]] = []
    for i, sc in enumerate(_scene_list(raw), start=1):
        lucid_sid = str(sc.get("id") or sc.get("scene_id") or sc.get("pointId") or f"scene_{i}")
        sid = f"scene_{i:02d}"
        id_map[lucid_sid] = sid
        loc = str(
            sc.get("location")
            or sc.get("location_name")
            or sc.get("locationText")
            or sc.get("title")
            or ""
        )
        scenes_out.append(
            {
                "scene_index": i,
                "scene_id": sid,
                "title": str(sc.get("title") or sc.get("scene_heading") or loc or sid),
                "location_name": loc,
                "int_ext": str(sc.get("int_ext") or sc.get("intExt") or ""),
                "time_of_day": str(sc.get("time_of_day") or sc.get("timeOfDay") or ""),
                "source_span": str(sc.get("raw_text") or sc.get("prose") or sc.get("source_span") or "")[:2000],
                "char_start": int(sc.get("offset") or sc.get("char_start") or 0),
                "char_end": 0,
                "source_format": str(raw.get("format") or raw.get("source_format") or "screenplay"),
                "lucid_id": lucid_sid,
                "characters_present": list(
                    sc.get("characters_present") or sc.get("charactersPresent") or []
                ),
            }
        )

    # Beats
    beats_raw = _beat_list(raw)
    beats_out: list[dict[str, Any]] = []
    if beats_raw:
        # Group under scenes by parentId when present
        by_parent: dict[str, list[dict[str, Any]]] = {}
        orphans: list[dict[str, Any]] = []
        for b in beats_raw:
            parent = str(b.get("parentId") or b.get("parent_id") or b.get("pointId") or b.get("scene_id") or "")
            parent_m = id_map.get(parent, parent)
            # If parent is still a uuid-ish, map via scene list ordinal
            if parent_m not in {s["scene_id"] for s in scenes_out}:
                orphans.append(b)
            else:
                by_parent.setdefault(parent_m, []).append(b)

        for sc in scenes_out:
            sid = sc["scene_id"]
            group = by_parent.get(sid) or []
            if not group and not beats_out and orphans:
                # assign orphans round-robin later
                continue
            sc_beat_ids: list[str] = []
            for bi, b in enumerate(group, start=1):
                bid = f"{sid}_b{bi:02d}"
                lucid_bid = str(b.get("id") or b.get("beat_id") or "")
                if lucid_bid:
                    id_map[lucid_bid] = bid
                line = str(
                    b.get("shorthandLine")
                    or b.get("shorthand_line")
                    or b.get("summary")
                    or b.get("prose")
                    or b.get("proseSpan")
                    or b.get("line")
                    or ""
                )
                speakers = []
                if b.get("itemText") or b.get("item_text"):
                    speakers = []  # not dialogue speakers
                beats_out.append(
                    {
                        "beat_index": bi,
                        "beat_id": bid,
                        "scene_id": sid,
                        "kind_hint": str(b.get("beatType") or b.get("beat_type") or b.get("kind_hint") or "action"),
                        "line": re.sub(r"\s+", " ", line)[:200],
                        "has_dialogue": str(b.get("beatType") or b.get("beat_type") or "").lower() == "dialogue",
                        "dialogue_gist": "",
                        "speakers": speakers,
                        "source_span": str(b.get("proseSpan") or b.get("prose") or line)[:400],
                        "item_text": str(b.get("itemText") or b.get("item_text") or ""),
                        "verb_canonical": str(b.get("verbCanonical") or b.get("verb_canonical") or ""),
                        "object_text": str(b.get("objectText") or b.get("object_text") or ""),
                        "shorthand_line": str(b.get("shorthandLine") or b.get("shorthand_line") or ""),
                        "lucid_id": lucid_bid,
                    }
                )
                sc_beat_ids.append(bid)
            sc["beat_ids"] = sc_beat_ids
            sc["beat_count"] = len(sc_beat_ids)

        # Orphans → first scene or synthetic scene_01
        if orphans:
            sid = scenes_out[0]["scene_id"] if scenes_out else "scene_01"
            if not scenes_out:
                scenes_out.append(
                    {
                        "scene_index": 1,
                        "scene_id": sid,
                        "title": "Scene 1",
                        "location_name": "",
                        "int_ext": "",
                        "time_of_day": "",
                        "source_span": "",
                        "source_format": "prose",
                        "beat_ids": [],
                    }
                )
            base = len(scenes_out[0].get("beat_ids") or [])
            for j, b in enumerate(orphans, start=1):
                bi = base + j
                bid = f"{sid}_b{bi:02d}"
                line = str(b.get("summary") or b.get("prose") or b.get("line") or "")
                beats_out.append(
                    {
                        "beat_index": bi,
                        "beat_id": bid,
                        "scene_id": sid,
                        "kind_hint": str(b.get("beatType") or "action"),
                        "line": re.sub(r"\s+", " ", line)[:200],
                        "has_dialogue": False,
                        "dialogue_gist": "",
                        "speakers": [],
                        "source_span": line[:400],
                        "shorthand_line": str(b.get("shorthandLine") or ""),
                    }
                )
                scenes_out[0].setdefault("beat_ids", []).append(bid)
            scenes_out[0]["beat_count"] = len(scenes_out[0].get("beat_ids") or [])
    else:
        # No beats: one beat per scene from action/prose
        for sc in scenes_out:
            sid = sc["scene_id"]
            bid = f"{sid}_b01"
            line = re.sub(r"\s+", " ", str(sc.get("source_span") or sc.get("title") or ""))[:200]
            beats_out.append(
                {
                    "beat_index": 1,
                    "beat_id": bid,
                    "scene_id": sid,
                    "kind_hint": "action",
                    "line": line,
                    "has_dialogue": False,
                    "dialogue_gist": "",
                    "speakers": [],
                    "source_span": str(sc.get("source_span") or "")[:400],
                }
            )
            sc["beat_ids"] = [bid]
            sc["beat_count"] = 1

    dialogue = _dialogue_from_components(raw)
    # Also harvest SceneFrame dialogue_lines
    for i, sc in enumerate(_scene_list(raw), start=1):
        sid = f"scene_{i:02d}"
        for dl in sc.get("dialogue_lines") or sc.get("dialogueLines") or []:
            dialogue.append(
                {
                    "speaker": dl.get("character") or dl.get("speaker") or "",
                    "line": dl.get("text") or dl.get("line") or "",
                    "scene_id": sid,
                    "pattern": "lucid_scene_frame",
                    "offset": int(dl.get("offset") or 0),
                }
            )

    for sc in scenes_out:
        sid = sc["scene_id"]
        sc["dialogue_count"] = sum(1 for d in dialogue if d.get("scene_id") == sid)

    cast_n = sum(1 for c in candidates if c["kind_guess"] == "cast")
    loc_n = sum(1 for c in candidates if c["kind_guess"] == "location")
    prop_n = sum(1 for c in candidates if c["kind_guess"] == "prop")

    extract = {
        "scenes": scenes_out,
        "beats": beats_out,
        "dialogue": dialogue,
        "candidates": candidates,
        "counts": {
            "scenes": len(scenes_out),
            "beats": len(beats_out),
            "dialogue": len(dialogue),
            "cast_candidates": cast_n,
            "loc_candidates": loc_n,
            "prop_candidates": prop_n,
            "candidates": len(candidates),
        },
        "source_format": str(raw.get("format") or raw.get("source_format") or "screenplay"),
        "generator": "pipeline.graph.lucid_export",
    }

    census = {
        "candidates": [
            {
                "id": c["id"],
                "display_name": c["display_name"],
                "kind_guess": c["kind_guess"],
                "confidence": c["confidence"],
                "evidence": c["evidence"],
                "merged_from": c.get("merged_from") or [],
                "mention_count": c.get("mention_count") or 0,
            }
            for c in candidates
        ],
        "counts": dict(extract["counts"]),
        "source_format": extract["source_format"],
        "generator": "pipeline.graph.lucid_export",
        "extract": {
            "scenes": extract["scenes"],
            "beats": extract["beats"],
            "dialogue": extract["dialogue"],
        },
    }

    source_text = str(
        raw.get("source_text")
        or raw.get("rawText")
        or raw.get("raw_text")
        or raw.get("current_text")
        or ""
    )

    meta = SketchMeta(
        source="lucid_bootstrap",
        generator="pipeline.graph.lucid_export",
        extract_counts={k: int(v) for k, v in extract["counts"].items()},
        resolve_stats={"culled": len(culled), "entities": len(candidates)},
        id_map=id_map,
        notes=["adapted from Lucid export JSON"],
    )

    return {
        "census": census,
        "extract": extract,
        "culled_items": culled,
        "sketch_meta": meta,
        "source_text": source_text,
        "id_map": id_map,
    }


def write_adapted_sidecars(project_dir: PathLike, adapted: Mapping[str, Any]) -> dict[str, Path]:
    """Write census / extract / culled / det_active_schema under creative_output/."""
    root = Path(project_dir) / "creative_output"
    root.mkdir(parents=True, exist_ok=True)
    paths: dict[str, Path] = {}

    def _dump(name: str, data: Any) -> Path:
        path = root / name
        if hasattr(data, "model_dump"):
            payload = data.model_dump(mode="json")
        elif isinstance(data, list) and data and hasattr(data[0], "model_dump"):
            payload = [x.model_dump(mode="json") for x in data]
        else:
            payload = data
        path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return path

    paths["census"] = _dump("census_proposal.json", adapted.get("census") or {})
    paths["extract"] = _dump("det_extract_proposal.json", adapted.get("extract") or {})
    paths["culled"] = _dump(
        "culled_items.json",
        [c.model_dump(mode="json") if hasattr(c, "model_dump") else c for c in (adapted.get("culled_items") or [])],
    )
    try:
        from pipeline.graph.sketch_packet import build_det_active_schema

        packet = build_det_active_schema(
            census=adapted.get("census"),
            extract=adapted.get("extract"),
            culled=adapted.get("culled_items"),
        )
        paths["det_active_schema"] = _dump("det_active_schema.json", packet)
    except Exception:  # noqa: BLE001
        pass
    meta = adapted.get("sketch_meta")
    if meta is not None:
        paths["sketch_meta"] = _dump(
            "sketch_meta.json",
            meta.model_dump(mode="json") if hasattr(meta, "model_dump") else meta,
        )
    return paths


def import_lucid_export_to_project(
    project_dir: PathLike,
    export_path: PathLike,
    *,
    apply_to_graph: bool = False,
) -> dict[str, Any]:
    """Load Lucid export, write sidecars, optionally enrich existing graph.

    When ``apply_to_graph`` and ``graph/narrative_graph.json`` exists, runs
    ``apply_sketch_layer`` with adapted census/extract/culled.
    """
    raw = load_lucid_export(export_path)
    adapted = adapt_lucid_export(raw)
    paths = write_adapted_sidecars(project_dir, adapted)
    result: dict[str, Any] = {
        "ok": True,
        "paths": {k: str(v) for k, v in paths.items()},
        "counts": (adapted.get("extract") or {}).get("counts") or {},
        "culled_n": len(adapted.get("culled_items") or []),
        "source_text_len": len(adapted.get("source_text") or ""),
    }
    if apply_to_graph:
        from pipeline.graph.store import GraphStore
        from pipeline.graph.sketch_project import apply_sketch_layer

        store = GraphStore(str(project_dir))
        graph = store.load()
        report = apply_sketch_layer(
            graph,
            census=adapted.get("census"),
            extract=adapted.get("extract"),
            culled=adapted.get("culled_items"),
            source="lucid_bootstrap",
        )
        meta = adapted.get("sketch_meta")
        if meta is not None:
            graph.sketch_meta = meta if not hasattr(meta, "model_dump") else meta
        store.save(graph)
        result["sketch_report"] = report
        result["graph_path"] = str(store.graph_path)
    return result


__all__ = [
    "adapt_lucid_export",
    "import_lucid_export_to_project",
    "load_lucid_export",
    "write_adapted_sidecars",
]
