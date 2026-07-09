"""Project mechanical extract → Morpheus sketch layer (Tier A/B).

Pure code. Does not invent topology from blank page when a graph already
has claim shells — it *enriches* nodes and fills graph sidecars:

  culled_items, entity_presence, beat attachments, operator triple hints,
  sketch_meta, optional act containers, composition seeds.

Use with O2 ``run_deterministic_extract`` / ``run_census`` output or a
future Lucid bootstrap export.
"""

from __future__ import annotations

import hashlib
import re
from typing import Any, Mapping, MutableMapping, Optional, Sequence

from pipeline.graph.schema_enums import EdgeType
from pipeline.graph.schema_support import GraphEdge, Provenance, canonical_edge_id
from pipeline.graph.sketch_types import (
    ActContainer,
    BeatAttachment,
    CompositionSeed,
    CulledItem,
    EntityPresenceRecord,
    SketchMeta,
)


# ─── small heuristics (Lucid createBeatFromPoint spirit, minimal) ───────────

_VERB_HINTS: list[tuple[re.Pattern[str], str, str]] = [
    (re.compile(r"\b(enter|enters|entered|entering)\b", re.I), "enters", "action"),
    (re.compile(r"\b(exit|exits|exited|leaving|leaves|left)\b", re.I), "exits", "action"),
    (re.compile(r"\b(say|says|said|ask|asks|asked|reply|replies|replied|whisper|whispered|shout|shouts)\b", re.I), "speaks", "dialogue"),
    (re.compile(r"\b(look|looks|looked|stare|stares|gaze|gazes)\b", re.I), "looks", "relation"),
    (re.compile(r"\b(hold|holds|held|grip|grips|carry|carries)\b", re.I), "holds", "action"),
    (re.compile(r"\b(sit|sits|sat|standing|stands|stood|walk|walks|walked)\b", re.I), "moves", "action"),
    (re.compile(r"\b(open|opens|opened|close|closes|closed)\b", re.I), "acts_on", "action"),
    (re.compile(r"\b(is|are|was|were|become|becomes|remains)\b", re.I), "is", "state"),
]

_ATTEMPTED_RE = re.compile(
    r"\b(?:tried to|failed to|attempted to|couldn't|could not|unable to)\b",
    re.I,
)


def _prov(agent: str = "sketch_project") -> Provenance:
    return Provenance(
        source_prose_chunk="(sketch)",
        generated_by=agent,
        confidence=0.8,
    )


def _clip(text: str, n: int = 200) -> str:
    t = re.sub(r"\s+", " ", (text or "").strip())
    return t if len(t) <= n else t[: n - 1] + "…"


def infer_verb_triple(prose: str) -> dict[str, Any]:
    """Minimal item/verb/object heuristic from a beat line or span."""
    text = (prose or "").strip()
    if not text:
        return {
            "item_text": "",
            "verb_canonical": "",
            "verb_original": "",
            "object_text": "",
            "beat_type": "action",
            "is_attempted": False,
            "shorthand_line": "",
        }
    is_attempted = bool(_ATTEMPTED_RE.search(text))
    verb_canonical = ""
    verb_original = ""
    beat_type = "action"
    for pat, canon, btype in _VERB_HINTS:
        m = pat.search(text)
        if m:
            verb_canonical = canon
            verb_original = m.group(1)
            beat_type = btype
            break
    # Item ≈ first Capitalized token or first word
    item = ""
    m_item = re.match(r"^([A-Z][A-Za-z'\-]+(?:\s+[A-Z][A-Za-z'\-]+)?)", text)
    if m_item:
        item = m_item.group(1)
    else:
        item = text.split()[0] if text.split() else ""
    # Object ≈ after verb remainder (short)
    object_text = ""
    if verb_original:
        parts = re.split(re.escape(verb_original), text, maxsplit=1, flags=re.I)
        if len(parts) > 1:
            object_text = _clip(parts[1].strip(" .,;:"), 80)
    shorthand = ""
    if verb_canonical:
        shorthand = f"{item} {verb_canonical}" + (f" {object_text}" if object_text else "")
        if is_attempted:
            shorthand = f"(attempted) {shorthand}"
    return {
        "item_text": item,
        "verb_canonical": verb_canonical,
        "verb_original": verb_original,
        "object_text": object_text,
        "beat_type": beat_type,
        "is_attempted": is_attempted,
        "shorthand_line": _clip(shorthand or text, 160),
    }


def structural_composition_seed(
    *,
    cast_count: int = 0,
    has_dialogue: bool = False,
    is_new_location: bool = False,
    kind_hint: str = "",
) -> CompositionSeed:
    """Tiny structural composition infer (Lucid composition-engine subset)."""
    shot = "medium"
    if cast_count <= 1:
        shot = "medium_close" if has_dialogue else "wide" if is_new_location else "medium"
    elif cast_count == 2:
        shot = "two_shot"
    else:
        shot = "wide" if is_new_location else "group"
    angle = "eye_level"
    if kind_hint in {"establish", "transition"}:
        shot = "wide"
        angle = "high" if is_new_location else "eye_level"
    movement = "static"
    if kind_hint in {"action", "transition"}:
        movement = "tracking"
    focus = "ensemble" if cast_count > 2 else "subject"
    return CompositionSeed(
        shot=shot,
        angle=angle,
        placement="center",
        grouping="single" if cast_count <= 1 else ("pair" if cast_count == 2 else "group"),
        focus=focus,
        movement=movement,
        blocking="",
        transition="cut",
        lens="normal",
        rule="rule_of_thirds",
        origin="structural",
    )


def _version_hash(*parts: str) -> str:
    h = hashlib.sha1()
    for p in parts:
        h.update((p or "").encode("utf-8", errors="replace"))
        h.update(b"\0")
    return h.hexdigest()[:16]


def apply_entity_sketch_from_census(
    graph: Any,
    census: Mapping[str, Any],
    *,
    culled: Optional[Sequence[Mapping[str, Any]]] = None,
) -> dict[str, int]:
    """Stamp sketch fields on cast/loc/prop from census candidates + optional cull list."""
    counts = {"cast": 0, "location": 0, "prop": 0, "culled": 0}
    candidates = list(census.get("candidates") or [])
    by_id = {str(c.get("id") or ""): c for c in candidates if c.get("id")}

    def _stamp(node: Any, cand: Mapping[str, Any]) -> None:
        if node is None:
            return
        conf = float(cand.get("confidence") or 0.0)
        node.extract_confidence = conf
        node.mention_count = int(cand.get("mention_count") or 0)
        node.evidence = list(cand.get("evidence") or [])[:8]
        node.merged_from = list(cand.get("merged_from") or [])
        node.sketch_status = "proposed"
        name = str(getattr(node, "display_name", None) or getattr(node, "name", "") or "")
        node.version_hash = _version_hash(
            str(getattr(node, "cast_id", None) or getattr(node, "location_id", None) or getattr(node, "prop_id", None) or ""),
            name,
            str(conf),
        )
        if not (getattr(node, "significance", None) or "").strip():
            # leave empty — corrector fills
            pass

    for cid, cast in (getattr(graph, "cast", None) or {}).items():
        cand = by_id.get(cid)
        if cand:
            _stamp(cast, cand)
            counts["cast"] += 1
        else:
            # match by display name
            for c in candidates:
                if str(c.get("display_name") or "").casefold() == str(getattr(cast, "name", "") or "").casefold():
                    _stamp(cast, c)
                    counts["cast"] += 1
                    break

    for lid, loc in (getattr(graph, "locations", None) or {}).items():
        cand = by_id.get(lid)
        if cand:
            _stamp(loc, cand)
            counts["location"] += 1

    for pid, prop in (getattr(graph, "props", None) or {}).items():
        cand = by_id.get(pid)
        if cand:
            _stamp(prop, cand)
            counts["prop"] += 1

    if culled is not None:
        items = [
            CulledItem.model_validate(c) if not isinstance(c, CulledItem) else c
            for c in culled
        ]
        graph.culled_items = list(items)
        counts["culled"] = len(items)

    return counts


def _name_to_entity_id(graph: Any, name: str) -> str:
    raw = (name or "").strip()
    if not raw:
        return ""
    key = raw.casefold()
    for cid, node in (getattr(graph, "cast", None) or {}).items():
        names = {
            str(getattr(node, "name", "") or "").casefold(),
            str(getattr(node, "display_name", "") or "").casefold(),
            str(getattr(node, "source_name", "") or "").casefold(),
        }
        for a in getattr(node, "aliases", None) or []:
            names.add(str(a).casefold())
        if key in names:
            return cid
    for lid, node in (getattr(graph, "locations", None) or {}).items():
        if key in {
            str(getattr(node, "name", "") or "").casefold(),
            str(getattr(node, "display_name", "") or "").casefold(),
        }:
            return lid
    for pid, node in (getattr(graph, "props", None) or {}).items():
        if key in {
            str(getattr(node, "name", "") or "").casefold(),
            str(getattr(node, "display_name", "") or "").casefold(),
        }:
            return pid
    return ""


def enrich_beats_from_extract(
    graph: Any,
    extract: Mapping[str, Any],
    *,
    writer: str = "sketch_project",
) -> dict[str, int]:
    """Fill beat triple/attachments/presence from O2 extract beats + dialogue."""
    stats = {"beats": 0, "attachments": 0, "presence": 0, "frames": 0}
    extract_beats = list(extract.get("beats") or [])
    extract_scenes = list(extract.get("scenes") or [])
    dialogue = list(extract.get("dialogue") or [])
    scene_by_id = {str(s.get("scene_id") or ""): s for s in extract_scenes}

    # Index dialogue by scene
    dlg_by_scene: dict[str, list[dict[str, Any]]] = {}
    for d in dialogue:
        sid = str(d.get("scene_id") or "")
        dlg_by_scene.setdefault(sid, []).append(d)

    beats = getattr(graph, "beats", None) or {}
    for bid, beat in beats.items():
        line = (
            str(getattr(beat, "line", "") or "")
            or str(getattr(beat, "what_happens", "") or "")
            or str(getattr(beat, "prose_span", "") or "")
        )
        # Match extract beat by id suffix or line overlap
        matched = None
        for eb in extract_beats:
            if str(eb.get("beat_id") or "") == bid:
                matched = eb
                break
        if matched is None:
            for eb in extract_beats:
                eline = str(eb.get("line") or "")
                if eline and (eline[:40] in line or line[:40] in eline):
                    matched = eb
                    break

        if matched:
            if not getattr(beat, "prose_span", None):
                beat.prose_span = str(matched.get("source_span") or matched.get("line") or "")[:400]
            if not getattr(beat, "kind_hint", None) and matched.get("kind_hint"):
                beat.kind_hint = str(matched.get("kind_hint") or "")
            if not getattr(beat, "beat_type", None) and matched.get("kind_hint"):
                # map kind_hint loosely
                kh = str(matched.get("kind_hint") or "")
                beat.beat_type = "dialogue" if kh == "dialogue" else "action"
            line = line or str(matched.get("line") or "")

        triple = infer_verb_triple(line or str(getattr(beat, "prose_span", "") or ""))
        if not getattr(beat, "verb_canonical", None):
            beat.verb_canonical = triple["verb_canonical"]
            beat.verb_original = triple["verb_original"]
            beat.item_text = triple["item_text"]
            beat.object_text = triple["object_text"]
            beat.is_attempted = triple["is_attempted"]
            beat.shorthand_line = triple["shorthand_line"]
            if not getattr(beat, "beat_type", None):
                beat.beat_type = triple["beat_type"]
            # Resolve item entity if name matches
            if triple["item_text"] and not getattr(beat, "item_entity_id", None):
                beat.item_entity_id = _name_to_entity_id(graph, triple["item_text"])
            if triple["object_text"] and not getattr(beat, "object_entity_id", None):
                # first token as guess
                first = triple["object_text"].split()[0] if triple["object_text"].split() else ""
                beat.object_entity_id = _name_to_entity_id(graph, first)

        if not getattr(beat, "beat_origin", None):
            beat.beat_origin = "import"
        if not getattr(beat, "extract_confidence", None):
            beat.extract_confidence = 0.75
        if not getattr(beat, "confidence_tier", None):
            beat.confidence_tier = "high"
        beat.breadcrumb = beat.breadcrumb or f"/story/{bid}"

        # Attachments: dialogue from speakers on this beat / scene
        attachments: list[BeatAttachment] = list(getattr(beat, "attachments", None) or [])
        if not attachments:
            # action attachment from prose
            prose = str(getattr(beat, "prose_span", "") or line or "")
            if prose:
                att_id = f"{bid}__att_action"
                attachments.append(
                    BeatAttachment(
                        attachment_id=att_id,
                        attachment_type="action",
                        ordinal=0,
                        content=_clip(prose, 500),
                        provenance_origin=writer,
                    )
                )
                stats["attachments"] += 1
            # dialogue: from beat.dialogue_lines or extract speakers
            dlg_lines = list(getattr(beat, "dialogue_lines", None) or [])
            if not dlg_lines and matched and matched.get("speakers"):
                for i, sp in enumerate(matched.get("speakers") or []):
                    dlg_lines.append(
                        {
                            "dialogue_id": f"{bid}_dlg_{i+1:02d}",
                            "cast_id": _name_to_entity_id(graph, str(sp)),
                            "speaker": sp,
                            "text": str(matched.get("dialogue_gist") or matched.get("line") or ""),
                        }
                    )
            for i, dl in enumerate(dlg_lines):
                att_id = str(dl.get("dialogue_id") or f"{bid}__att_dlg_{i+1:02d}")
                speaker = str(dl.get("cast_id") or dl.get("speaker") or "")
                speaker_id = speaker if speaker in (getattr(graph, "cast", None) or {}) else _name_to_entity_id(graph, speaker)
                attachments.append(
                    BeatAttachment(
                        attachment_id=att_id,
                        attachment_type="dialogue",
                        ordinal=len(attachments),
                        content=str(dl.get("text") or dl.get("gist") or ""),
                        speaker_id=speaker_id,
                        speaker_name=str(dl.get("speaker") or ""),
                        tone=str(dl.get("tone") or ""),
                        provenance_origin=writer,
                    )
                )
                stats["attachments"] += 1

            # signal from parent scene
            sid = str(getattr(beat, "parent_scene_id", None) or getattr(beat, "scene_id", "") or "")
            scene_ex = scene_by_id.get(sid) or {}
            sig_parts = [
                str(scene_ex.get("int_ext") or ""),
                str(scene_ex.get("location_name") or getattr(beat, "primary_location", "") or ""),
                str(scene_ex.get("time_of_day") or getattr(beat, "time_of_day", "") or ""),
            ]
            sig = " | ".join(p for p in sig_parts if p)
            if sig:
                attachments.append(
                    BeatAttachment(
                        attachment_id=f"{bid}__att_signal",
                        attachment_type="signal",
                        ordinal=len(attachments),
                        content=sig,
                        signal_type="location",
                        signal_content=sig,
                        provenance_origin=writer,
                    )
                )
                stats["attachments"] += 1
            beat.attachments = attachments

        # Presence from cast_present + speakers
        presence: list[EntityPresenceRecord] = list(getattr(beat, "presence", None) or [])
        if not presence:
            seen: set[str] = set()
            for cid in list(getattr(beat, "cast_present", None) or []) + list(
                getattr(beat, "cast_in_frame", None) or []
            ):
                cid = str(cid or "").strip()
                if not cid or cid in seen:
                    continue
                seen.add(cid)
                presence.append(
                    EntityPresenceRecord(
                        entity_id=cid,
                        grain_id=bid,
                        grain_kind="beat",
                        role="supporting",
                        intensity=0.6,
                        entity_type="cast",
                        origin=writer,
                    )
                )
                stats["presence"] += 1
            for att in attachments:
                if att.attachment_type == "dialogue" and att.speaker_id and att.speaker_id not in seen:
                    seen.add(att.speaker_id)
                    presence.append(
                        EntityPresenceRecord(
                            entity_id=att.speaker_id,
                            grain_id=bid,
                            grain_kind="beat",
                            role="focus",
                            intensity=0.85,
                            entity_type="cast",
                            character_name=att.speaker_name,
                            origin=writer,
                        )
                    )
                    stats["presence"] += 1
            loc = str(getattr(beat, "primary_location", "") or "")
            if loc:
                presence.append(
                    EntityPresenceRecord(
                        entity_id=loc,
                        grain_id=bid,
                        grain_kind="beat",
                        role="location",
                        intensity=0.5,
                        entity_type="location",
                        origin=writer,
                    )
                )
                stats["presence"] += 1
            beat.presence = presence

        stats["beats"] += 1

        # Frame shells: attach attachment refs + composition seed
        for fid in list(getattr(beat, "frame_ids", None) or []):
            fr = (getattr(graph, "frames", None) or {}).get(fid)
            if fr is None:
                continue
            if not getattr(fr, "attachment_ids", None):
                fr.attachment_ids = [a.attachment_id for a in attachments if a.attachment_id]
            if not getattr(fr, "sketch_signals", None):
                fr.sketch_signals = [
                    a.content for a in attachments if a.attachment_type == "signal" and a.content
                ]
            if getattr(fr, "composition_seed", None) is None:
                cast_n = len(getattr(fr, "cast_ids", None) or getattr(beat, "cast_present", None) or [])
                fr.composition_seed = structural_composition_seed(
                    cast_count=cast_n,
                    has_dialogue=bool(getattr(beat, "has_dialogue", False) or getattr(fr, "is_dialogue", False)),
                    is_new_location=False,
                    kind_hint=str(getattr(beat, "kind_hint", "") or getattr(fr, "visual_flow_element", "") or ""),
                )
            if not getattr(fr, "breadcrumb", None):
                fr.breadcrumb = f"/story/{bid}/{fid}"
            if not getattr(fr, "coverage_rank", None) or fr.coverage_rank == 1:
                fr.coverage_rank = int(getattr(fr, "rank", None) or 1)
            stats["frames"] += 1

    return stats


def build_presence_index(graph: Any) -> list[EntityPresenceRecord]:
    """Flatten beat/scene presence into graph.entity_presence + beat_entity_presence dicts."""
    records: list[EntityPresenceRecord] = []
    for bid, beat in (getattr(graph, "beats", None) or {}).items():
        for p in getattr(beat, "presence", None) or []:
            rec = p if isinstance(p, EntityPresenceRecord) else EntityPresenceRecord.model_validate(p)
            if not rec.grain_id:
                rec = rec.model_copy(update={"grain_id": bid, "grain_kind": rec.grain_kind or "beat"})
            records.append(rec)
    for sid, scene in (getattr(graph, "scene_nodes", None) or {}).items():
        for p in getattr(scene, "presence", None) or []:
            rec = p if isinstance(p, EntityPresenceRecord) else EntityPresenceRecord.model_validate(p)
            if not rec.grain_id:
                rec = rec.model_copy(update={"grain_id": sid, "grain_kind": rec.grain_kind or "scene"})
            records.append(rec)

    graph.entity_presence = records
    # Keep legacy dict list in sync for older readers
    graph.beat_entity_presence = [
        {
            "beat_id": r.grain_id if r.grain_kind == "beat" else "",
            "scene_id": r.grain_id if r.grain_kind == "scene" else "",
            "entity_id": r.entity_id,
            "role": r.role,
            "intensity": r.intensity,
            "entity_type": r.entity_type,
            "origin": r.origin,
        }
        for r in records
    ]
    return records


def build_cooccurrence_edges(graph: Any, *, max_edges: int = 200) -> list[GraphEdge]:
    """Mechanical co-occurrence edges from beat cast_present (no LLM)."""
    edges: list[GraphEdge] = []
    seen: set[str] = set()
    for bid, beat in (getattr(graph, "beats", None) or {}).items():
        cast_ids = [str(c) for c in (getattr(beat, "cast_present", None) or []) if c]
        for i, a in enumerate(cast_ids):
            for b in cast_ids[i + 1 :]:
                eid = canonical_edge_id(a, EdgeType.CO_OCCURRENCE, b)
                if eid in seen:
                    continue
                seen.add(eid)
                edges.append(
                    GraphEdge(
                        edge_id=eid,
                        source_id=a,
                        target_id=b,
                        edge_type=EdgeType.CO_OCCURRENCE,
                        weight=1.0,
                        evidence=[f"co-present on {bid}"],
                        provenance=_prov("sketch_project.cooccurrence"),
                    )
                )
                if len(edges) >= max_edges:
                    return edges
    return edges


def merge_sketch_edges(graph: Any, new_edges: Sequence[GraphEdge]) -> int:
    """Append edges that don't already exist (by edge_id)."""
    existing = {e.edge_id for e in (getattr(graph, "edges", None) or []) if getattr(e, "edge_id", None)}
    added = 0
    for e in new_edges:
        if e.edge_id and e.edge_id in existing:
            continue
        graph.edges.append(e)
        existing.add(e.edge_id)
        added += 1
    return added


def propose_act_containers(graph: Any, *, n_acts: int = 3) -> list[ActContainer]:
    """Lightweight act split by ordinal thirds (Lucid CP2 spirit)."""
    order = list(getattr(graph, "beat_order", None) or [])
    if not order:
        order = list((getattr(graph, "beats", None) or {}).keys())
    if not order:
        return []
    n = max(1, min(n_acts, len(order)))
    size = max(1, (len(order) + n - 1) // n)
    acts: list[ActContainer] = []
    for i in range(n):
        chunk = order[i * size : (i + 1) * size]
        if not chunk:
            continue
        act_id = f"act_{i + 1:02d}"
        acts.append(
            ActContainer(
                act_id=act_id,
                title=f"Act {i + 1}",
                ordinal=i,
                start_ordinal=i * size,
                end_ordinal=i * size + len(chunk) - 1,
                beat_ids=list(chunk),
                breadcrumb=f"/story/{act_id}",
            )
        )
    graph.acts = acts
    graph.act_order = [a.act_id for a in acts]
    return acts


def apply_sketch_layer(
    graph: Any,
    *,
    census: Optional[Mapping[str, Any]] = None,
    extract: Optional[Mapping[str, Any]] = None,
    culled: Optional[Sequence[Mapping[str, Any]]] = None,
    build_edges: bool = True,
    build_acts: bool = True,
    source: str = "o2_extract",
) -> dict[str, Any]:
    """Full sketch-layer pass on an existing NarrativeGraph."""
    report: dict[str, Any] = {}
    if census is not None or culled is not None:
        report["entities"] = apply_entity_sketch_from_census(
            graph, census or {}, culled=culled
        )
    if extract is not None:
        report["beats"] = enrich_beats_from_extract(graph, extract)
    else:
        # Still enrich triples from existing beat lines
        report["beats"] = enrich_beats_from_extract(graph, {"beats": [], "scenes": [], "dialogue": []})

    presence = build_presence_index(graph)
    report["presence_n"] = len(presence)

    if build_edges:
        new_e = build_cooccurrence_edges(graph)
        report["edges_added"] = merge_sketch_edges(graph, new_e)

    if build_acts and not (getattr(graph, "acts", None) or []):
        report["acts"] = len(propose_act_containers(graph))

    counts = {}
    if extract:
        counts = dict((extract.get("counts") or {}))
    if census:
        for k, v in (census.get("counts") or {}).items():
            counts.setdefault(k, v)

    graph.sketch_meta = SketchMeta(
        source=source,
        generator="pipeline.graph.sketch_project",
        extract_counts={k: int(v) for k, v in counts.items() if isinstance(v, (int, float))},
        resolve_stats={"culled": len(getattr(graph, "culled_items", None) or [])},
        notes=["sketch layer applied"],
    )
    try:
        graph.build_log.append(
            f"sketch_project: beats={report.get('beats', {})} presence={report.get('presence_n', 0)}"
        )
    except Exception:  # noqa: BLE001
        pass
    return report


def culled_from_census_noise(
    all_candidates: Sequence[Mapping[str, Any]],
    kept_ids: set[str],
    *,
    reason: str = "below_keep_set",
) -> list[CulledItem]:
    """Helper: candidates not in kept_ids become culled_items."""
    out: list[CulledItem] = []
    for c in all_candidates:
        cid = str(c.get("id") or "")
        if cid and cid in kept_ids:
            continue
        out.append(
            CulledItem(
                name=str(c.get("display_name") or c.get("name") or cid),
                kind_guess=str(c.get("kind_guess") or c.get("kind") or ""),
                confidence=float(c.get("confidence") or 0.0),
                reason=reason,
                evidence=list(c.get("evidence") or [])[:5],
                mention_count=int(c.get("mention_count") or 0),
                source="census",
                original_candidate_id=cid,
            )
        )
    return out


__all__ = [
    "apply_entity_sketch_from_census",
    "apply_sketch_layer",
    "build_cooccurrence_edges",
    "build_presence_index",
    "culled_from_census_noise",
    "enrich_beats_from_extract",
    "infer_verb_triple",
    "merge_sketch_edges",
    "propose_act_containers",
    "structural_composition_seed",
]
