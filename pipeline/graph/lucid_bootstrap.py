"""Full Lucid-style mechanical bootstrap → proposed graph file (no LLM).

Pipeline shape (diagram left spine)::

  source → O2 extract + census → minimal story shells from beats
        → claim_builder materialize → sketch_project layer
        → write graph/narrative_graph.json (topology_frozen=false)

Bible/Story / graph-edit agents then **edit this file**, they do not invent
topology from a blank page.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Mapping, Optional

from pipeline.graph.census import run_census
from pipeline.graph.claim_builder import build_graph_from_claims
from pipeline.graph.claim_schemas import BibleClaim, StoryBeatClaim, StoryClaim, StorySpineClaim
from pipeline.graph.extract.api import run_deterministic_extract, write_extract_proposal
from pipeline.graph.schema import BeatNode
from pipeline.graph.schema_support import Provenance
from pipeline.graph.sketch_project import apply_sketch_layer, culled_from_census_noise
from pipeline.graph.sketch_types import SketchMeta


def _promote_chapter_scene_shells(graph: Any, extract: Mapping[str, Any]) -> dict[str, int]:
    """Turn extract chapters into scene shells with true beats underneath.

    Without this, every graph beat is scene-shaped (v1 beat-as-scene), so the
    Studio outline shows 40–70 "scenes". After promotion: one scene per chapter
    and a handful of true beats per chapter — readable Scene → Beat → Camera.
    """
    extract_beats = list(extract.get("beats") or [])
    extract_scenes = list(extract.get("scenes") or [])
    if not extract_scenes or not extract_beats:
        return {"scenes": 0, "beats": 0}

    ordered = list(graph.beat_order or list((graph.beats or {}).keys()))
    groups: dict[str, list[str]] = {}
    for i, bid in enumerate(ordered):
        if bid not in (graph.beats or {}):
            continue
        sid = ""
        if i < len(extract_beats):
            sid = str(extract_beats[i].get("scene_id") or "").strip()
        if not sid:
            continue
        groups.setdefault(sid, []).append(bid)

    scene_by_id = {str(sc.get("scene_id") or ""): sc for sc in extract_scenes}
    new_order: list[str] = []
    promoted_scenes = 0
    promoted_beats = 0

    for sc in extract_scenes:
        sid = str(sc.get("scene_id") or "").strip()
        if not sid:
            continue
        members = list(groups.get(sid) or [])
        if not members:
            continue
        title = str(sc.get("title") or sid).strip() or sid
        scene_span = str(sc.get("source_span") or "")[:4000]
        # Aggregate roster/location from member beats
        cast_acc: list[str] = []
        seen_c: set[str] = set()
        loc = ""
        for mid in members:
            mb = graph.beats.get(mid)
            if mb is None:
                continue
            for c in list(getattr(mb, "cast_present", None) or []):
                if c not in seen_c:
                    seen_c.add(c)
                    cast_acc.append(c)
            if not loc:
                loc = str(getattr(mb, "primary_location", None) or "")

        if sid not in graph.beats:
            graph.beats[sid] = BeatNode(
                beat_id=sid,
                node_kind="scene",
                parent_scene_id="",
                title=title[:120],
                cast_present=list(cast_acc),
                primary_location=loc,
                frame_ids=[],
                what_happens=re.sub(r"\s+", " ", scene_span)[:400],
                line=re.sub(r"\s+", " ", scene_span)[:200],
                prose_span=scene_span,
                scene_intent="",
                beat_intent="",
                beat_origin="lucid_bootstrap_scene",
                provenance=Provenance(source_prose_chunk=scene_span[:200], generated_by="lucid_bootstrap"),
            )
            promoted_scenes += 1
        else:
            shell = graph.beats[sid]
            try:
                shell.node_kind = "scene"
                shell.parent_scene_id = ""
                shell.title = title[:120]
                shell.cast_present = list(cast_acc) or list(getattr(shell, "cast_present", None) or [])
                if loc:
                    shell.primary_location = loc
                if scene_span:
                    shell.prose_span = scene_span
            except Exception:  # noqa: BLE001
                pass

        new_order.append(sid)
        for mid in members:
            if mid == sid:
                continue
            mb = graph.beats.get(mid)
            if mb is None:
                continue
            try:
                mb.node_kind = "beat"
                mb.parent_scene_id = sid
            except Exception:  # noqa: BLE001
                continue
            promoted_beats += 1
            new_order.append(mid)
            for fid in list(getattr(mb, "frame_ids", None) or []):
                fr = (graph.frames or {}).get(fid)
                if fr is None:
                    continue
                try:
                    fr.parent_beat_id = mid
                    fr.scene_id = sid
                except Exception:  # noqa: BLE001
                    pass

    # Keep any beats not covered (fallback)
    for bid in ordered:
        if bid not in new_order and bid in (graph.beats or {}):
            new_order.append(bid)
    graph.beat_order = new_order
    return {"scenes": promoted_scenes, "beats": promoted_beats}


def _slug_title(text: str, fallback: str = "story") -> str:
    t = " ".join((text or "").strip().split())
    return t[:80] if t else fallback


def _minimal_bible_from_census(census: Mapping[str, Any]) -> dict[str, Any]:
    """Auto-confirm high-signal candidates as entity shells (no LLM)."""
    entities: list[dict[str, Any]] = []
    arbitration: list[dict[str, Any]] = []
    for cand in census.get("candidates") or []:
        cid = str(cand.get("id") or "").strip()
        if not cid:
            continue
        kind = str(cand.get("kind_guess") or "cast")
        conf = float(cand.get("confidence") or 0)
        # Entity gate already culled noise; still refuse weak props and low-signal cast.
        mentions = int(cand.get("mention_count") or 0)
        if kind == "location":
            keep = conf >= 0.55 or mentions >= 1
        elif kind == "prop":
            keep = conf >= 0.75 and mentions >= 3
        else:
            # cast: prefer dialogue/agency-backed shells (gate conf typically ≥0.78)
            keep = conf >= 0.72 or mentions >= 3
        action = "confirm" if keep else "drop"
        arbitration.append(
            {
                "candidate_id": cid,
                "action": action,
                "reason": "lucid_bootstrap_auto",
                "kind": kind,
                "display_name": cand.get("display_name") or cid,
            }
        )
        if not keep:
            continue
        entities.append(
            {
                "id": cid,
                "kind": kind if kind in {"cast", "location", "prop"} else "cast",
                "display_name": str(cand.get("display_name") or cid),
                "narrative_function": "",
                "role": "supporting" if kind == "cast" else "",
                "fields_to_enrich": (
                    ["appearance", "wardrobe"]
                    if kind == "cast"
                    else (["description"] if kind == "location" else ["appearance"])
                ),
                "provisional": conf < 0.65,
            }
        )
    return {
        "arbitration": arbitration,
        "entities": entities,
        "world_rules": {
            "era": "",
            "culture": "",
            "technology_level": "",
            "physics": "",
            "principles": "",
            "architecture_style": "",
        },
        "meta": {"generator": "lucid_bootstrap", "mode": "mechanical"},
    }


def _minimal_story_from_extract(
    extract: Mapping[str, Any],
    *,
    census_ids: set[str],
    title: str = "",
    candidates: Optional[list] = None,
) -> dict[str, Any]:
    """One Story beat per extract scene (or extract beat), 1 frame shell each."""
    scenes = list(extract.get("scenes") or [])
    extract_beats = list(extract.get("beats") or [])
    dialogue = list(extract.get("dialogue") or [])

    # id → surface names for span matching (prefer census display_name + aliases)
    cast_surfaces: dict[str, list[str]] = {}
    loc_surfaces: dict[str, list[str]] = {}
    for cid in census_ids:
        if cid.startswith("cast_"):
            surface = cid.replace("cast_", "").replace("_", " ")
            cast_surfaces[cid] = [surface, surface.title()]
        elif cid.startswith("loc_"):
            surface = cid.replace("loc_", "").replace("_", " ")
            loc_surfaces[cid] = [surface, surface.title()]
    for cand in candidates or []:
        cid = str(cand.get("id") or "")
        if not cid:
            continue
        names = [str(cand.get("display_name") or "")]
        names.extend(str(x) for x in (cand.get("merged_from") or []) if x)
        names.extend(str(x) for x in (cand.get("aliases") or []) if x)
        if cid.startswith("cast_"):
            bucket = cast_surfaces.setdefault(cid, [])
            for n in names:
                if n and n not in bucket:
                    bucket.append(n)
        elif cid.startswith("loc_"):
            bucket = loc_surfaces.setdefault(cid, [])
            for n in names:
                if n and n not in bucket:
                    bucket.append(n)

    def _cast_for_names(names: list[str]) -> list[str]:
        out: list[str] = []
        for n in names:
            key = (n or "").strip().lower()
            if not key:
                continue
            # direct id
            if key in census_ids:
                out.append(key)
                continue
            slug = "cast_" + "".join(ch if ch.isalnum() else "_" for ch in key).strip("_")
            if slug in census_ids:
                out.append(slug)
                continue
            for cid in census_ids:
                if not cid.startswith("cast_"):
                    continue
                surfaces = cast_surfaces.get(cid) or [cid]
                if any(key == s.lower() or key in s.lower() or s.lower() in key for s in surfaces):
                    out.append(cid)
                    break
                # surname match on multi-word registry name
                parts = [p for p in (cast_surfaces.get(cid) or [""])[0].split() if len(p) > 2]
                if parts and parts[-1].lower() in key.split():
                    out.append(cid)
                    break
        # unique
        seen: set[str] = set()
        uniq: list[str] = []
        for x in out:
            if x not in seen:
                seen.add(x)
                uniq.append(x)
        return uniq

    def _cast_in_span(span: str) -> list[str]:
        """Registry cast whose name/surname appears in the beat source span."""
        s = (span or "").lower()
        if not s:
            return []
        hits: list[str] = []
        for cid, surfaces in cast_surfaces.items():
            for surf in surfaces:
                token = (surf or "").strip().lower()
                if len(token) < 3:
                    continue
                if token in s:
                    hits.append(cid)
                    break
                parts = [p for p in token.split() if len(p) > 2]
                if parts and parts[-1] in s:
                    hits.append(cid)
                    break
        # unique
        seen: set[str] = set()
        return [x for x in hits if not (x in seen or seen.add(x))]  # type: ignore[func-returns-value]

    def _loc_in_span(span: str, fallback: str = "") -> str:
        s = (span or "").lower()
        best = ""
        best_len = 0
        for lid, surfaces in loc_surfaces.items():
            for surf in surfaces:
                token = (surf or "").strip().lower()
                if len(token) < 3:
                    continue
                if token in s and len(token) > best_len:
                    best, best_len = lid, len(token)
        if best:
            return best
        return fallback

    beats_out: list[dict[str, Any]] = []

    if extract_beats:
        # Group by scene, emit one Story beat per extract beat (may be dense)
        for i, eb in enumerate(extract_beats, start=1):
            bid = f"beat_{i:03d}"
            speakers = list(eb.get("speakers") or [])
            span = str(eb.get("source_span") or eb.get("line") or "")
            cast_ids = _cast_for_names([str(s) for s in speakers])
            # Prefer span-presence over speaker-only (avoids Petey on Ch.1 from noise speakers)
            span_cast = _cast_in_span(span)
            if span_cast:
                # speakers first (order), then other on-stage names in span
                ordered = list(cast_ids)
                for c in span_cast:
                    if c not in ordered:
                        ordered.append(c)
                # Drop anyone not evidenced in span when span is long enough to trust
                if len(span) >= 40:
                    ordered = [c for c in ordered if c in span_cast]
                cast_ids = ordered
            loc_name = ""
            sid = str(eb.get("scene_id") or "")
            for sc in scenes:
                if str(sc.get("scene_id")) == sid:
                    loc_name = str(sc.get("location_name") or "")
                    break
            loc_id = ""
            if loc_name:
                guess = "loc_" + "".join(
                    ch if ch.isalnum() else "_" for ch in loc_name.lower()
                ).strip("_")
                if guess in census_ids:
                    loc_id = guess
                else:
                    for cid in census_ids:
                        if cid.startswith("loc_") and loc_name.lower().replace(" ", "_") in cid:
                            loc_id = cid
                            break
            loc_id = _loc_in_span(span, loc_id)
            line = str(eb.get("line") or eb.get("source_span") or bid)[:200]
            # Prefer extract title (chapter-aware); fall back to first line
            title = str(eb.get("title") or "").strip() or line[:80]
            # Scene header for UI grouping (chapter title when available)
            scene_title = ""
            for sc in scenes:
                if str(sc.get("scene_id")) == sid:
                    scene_title = str(sc.get("title") or "")
                    if not loc_name:
                        loc_name = str(sc.get("location_name") or "")
                    break
            kind = str(eb.get("kind_hint") or "action")
            dlg = []
            if eb.get("has_dialogue") and speakers:
                dlg = [
                    {
                        "cast_id": cast_ids[0] if cast_ids else "",
                        "tone": "",
                        "gist": str(eb.get("dialogue_gist") or line)[:160],
                    }
                ]
            what = re.sub(r"\s+", " ", span or line)[:600]
            beats_out.append(
                {
                    "beat_id": bid,
                    "title": title[:100],
                    "time_of_day": "",
                    "cast_present": cast_ids,
                    "primary_location": loc_id,
                    "props_present": [],
                    "beat_intent": "",
                    "entry_state": "",
                    "exit_state": "",
                    "arc_position": "",
                    "what_happens": what,
                    "dialogue_gist": dlg,
                    "visual_requirements": {},
                    # Carry scene grouping for outline UI (chapter = scene)
                    "scene_id": sid,
                    "scene_title": scene_title,
                    "frame_bullets": [
                        {
                            "local_index": 1,
                            "kind_hint": kind if kind in {
                                "establish", "character", "dialogue", "action",
                                "reaction", "weight", "transition",
                            } else "action",
                            "line": line,
                            "cast_hint": cast_ids,
                            "prop_hint": [],
                            "has_dialogue": bool(eb.get("has_dialogue")),
                        }
                    ],
                }
            )
    else:
        # Fallback: one beat per scene
        for i, sc in enumerate(scenes or [{"scene_id": "scene_01", "source_span": ""}], start=1):
            bid = f"beat_{i:03d}"
            line = str(sc.get("source_span") or sc.get("title") or bid)[:200]
            beats_out.append(
                {
                    "beat_id": bid,
                    "title": str(sc.get("title") or bid)[:80],
                    "cast_present": [],
                    "primary_location": "",
                    "what_happens": line,
                    "frame_bullets": [
                        {
                            "local_index": 1,
                            "kind_hint": "action",
                            "line": line,
                            "cast_hint": [],
                            "has_dialogue": False,
                        }
                    ],
                }
            )

    # Cap extreme density for Stage 1 shells (agents may merge later).
    # Multi-chapter novels need more headroom than short pitches.
    max_beats = 80 if len(scenes) >= 4 else 40
    if len(beats_out) > max_beats:
        beats_out = beats_out[:max_beats]

    return {
        "story_spine": {
            "logline": "",
            "arc": [],
            "throughline": "",
        },
        "beats": beats_out,
        "continuity_chain": {},
        "narrative_threads": [],
        "invention_sensitivities": [],
        "meta": {
            "generator": "lucid_bootstrap",
            "title": title,
            "extract_dialogue_count": len(dialogue),
        },
    }


def materialize_proposed_graph(
    source_text: str,
    *,
    project_id: str = "lucid_project",
    title: str = "",
    creative_freedom: str = "balanced",
    project_dir: Optional[Path] = None,
) -> dict[str, Any]:
    """Run full mechanical bootstrap; return package with graph + census + extract.

    When ``project_dir`` is set, writes:
      - creative_output/census_proposal.json
      - creative_output/det_extract_proposal.json
      - creative_output/det_active_schema.json
      - creative_output/proposed_graph.json  (pre-edit snapshot)
      - graph/narrative_graph.json          (working file for agents)
    """
    text = source_text or ""
    extract = run_deterministic_extract(text)
    # Prefer already-gated extract candidates (avoid double-extract + noise path).
    # Still run merge_name_variants via run_census only when extract empty.
    if extract.get("candidates"):
        from pipeline.graph.census import merge_name_variants, public_candidate

        merged = merge_name_variants(list(extract.get("candidates") or []))
        public = [public_candidate(c) for c in merged]
        # Preserve mention_count for bible keep filter
        by_id = {str(c.get("id")): c for c in merged}
        for p in public:
            src = by_id.get(str(p.get("id")) or "")
            if src is not None:
                p["mention_count"] = int(src.get("mention_count") or 0)
        cast_n = sum(1 for c in public if c.get("kind_guess") == "cast")
        loc_n = sum(1 for c in public if c.get("kind_guess") == "location")
        prop_n = sum(1 for c in public if c.get("kind_guess") == "prop")
        census = {
            "candidates": public,
            "counts": {
                "candidates": len(public),
                "cast_candidates": cast_n,
                "loc_candidates": loc_n,
                "prop_candidates": prop_n,
                "scenes": int((extract.get("counts") or {}).get("scenes") or 0),
                "beats": int((extract.get("counts") or {}).get("beats") or 0),
                "dialogue": int((extract.get("counts") or {}).get("dialogue") or 0),
            },
            "source_format": str(extract.get("source_format") or "prose"),
            "generator": "pipeline.graph.lucid_bootstrap.gated_extract",
            "extract": {
                "scenes": extract.get("scenes") or [],
                "beats": extract.get("beats") or [],
                "dialogue": extract.get("dialogue") or [],
            },
            "gate": extract.get("gate") or {},
        }
    else:
        census = run_census(text)
    census_ids = {str(c.get("id")) for c in (census.get("candidates") or []) if c.get("id")}

    bible = _minimal_bible_from_census(census)
    story = _minimal_story_from_extract(
        extract,
        census_ids=census_ids,
        title=title or project_id,
        candidates=list(census.get("candidates") or []),
    )

    graph = build_graph_from_claims(
        bible,
        story,
        project_id=project_id,
        title=title or project_id,
        creative_freedom=creative_freedom,
        census_ids=census_ids,
        ontology_v2=False,
    )

    # Attach extract source spans onto beats for coding-agent roster audit.
    # Keep beat-level spans (do NOT expand to full chapter — that breaks roster audit).
    extract_beats = list(extract.get("beats") or [])
    scene_by_id = {
        str(sc.get("scene_id") or ""): sc for sc in (extract.get("scenes") or [])
    }
    ordered = list(graph.beat_order or list(graph.beats.keys()))
    for i, bid in enumerate(ordered):
        beat = graph.beats.get(bid)
        if beat is None:
            continue
        span = ""
        if i < len(extract_beats):
            eb = extract_beats[i]
            span = str(eb.get("source_span") or eb.get("line") or "")
            sid = str(eb.get("scene_id") or "")
            sc = scene_by_id.get(sid) or {}
            scene_span = str(sc.get("source_span") or "")
            # Only fall back to scene when beat span is empty/tiny
            if (not span or len(span) < 40) and scene_span:
                span = scene_span[:4000]
        if not span:
            span = str(getattr(beat, "what_happens", None) or getattr(beat, "line", None) or "")
        try:
            beat.prose_span = (span or "")[:4000]
        except Exception:  # noqa: BLE001
            pass
        # Reconcile roster to beat span (mechanical, before graph-edit agents)
        try:
            span_l = (span or "").lower()
            if span_l and len(span_l) >= 40:
                present: list[str] = []
                for cid, node in (graph.cast or {}).items():
                    names = [
                        str(getattr(node, "display_name", None) or ""),
                        str(getattr(node, "name", None) or ""),
                        cid.replace("cast_", "").replace("_", " "),
                    ]
                    for a in list(getattr(node, "aliases", None) or []):
                        names.append(str(a))
                    hit = False
                    for n in names:
                        token = (n or "").strip().lower()
                        if len(token) < 3:
                            continue
                        if token in span_l:
                            hit = True
                            break
                        parts = [p for p in token.replace("_", " ").split() if len(p) > 2]
                        if parts and parts[-1] in span_l:
                            hit = True
                            break
                    if hit:
                        present.append(cid)
                beat.cast_present = present
                for fid in list(getattr(beat, "frame_ids", None) or []):
                    fr = (graph.frames or {}).get(fid)
                    if fr is not None:
                        fr.cast_ids = list(present)
                # Location from span when possible
                best_loc, best_n = "", 0
                for lid, lnode in (graph.locations or {}).items():
                    for n in (
                        str(getattr(lnode, "name", None) or ""),
                        lid.replace("loc_", "").replace("_", " "),
                    ):
                        token = (n or "").strip().lower()
                        if len(token) >= 3 and token in span_l and len(token) > best_n:
                            best_loc, best_n = lid, len(token)
                if best_loc:
                    beat.primary_location = best_loc
                    for fid in list(getattr(beat, "frame_ids", None) or []):
                        fr = (graph.frames or {}).get(fid)
                        if fr is not None:
                            fr.location_id = best_loc
        except Exception:  # noqa: BLE001
            pass

    # Chapter shells + true beats so Studio Outline shows ~N chapters, not N×windows
    promote_report: dict[str, Any] = {}
    try:
        promote_report = _promote_chapter_scene_shells(graph, extract)
    except Exception as exc:  # noqa: BLE001
        promote_report = {"error": str(exc)[:200]}

    kept = set(graph.cast) | set(graph.locations) | set(graph.props)
    culled = culled_from_census_noise(
        list(census.get("candidates") or []),
        kept,
        reason="lucid_bootstrap_filtered",
    )
    apply_sketch_layer(
        graph,
        census=census,
        extract=extract,
        culled=culled,
        source="lucid_bootstrap",
    )
    # Hard-collapse alias shells + purge any soft-dropped leftovers
    try:
        from pipeline.graph.graph_edit_agent import _dedupe_entity_aliases

        dedupe_report = _dedupe_entity_aliases(graph)
    except Exception:  # noqa: BLE001
        dedupe_report = {}
    graph.sketch_meta = SketchMeta(
        source="lucid_bootstrap",
        generator="pipeline.graph.lucid_bootstrap",
        extract_counts={k: int(v) for k, v in (extract.get("counts") or {}).items() if isinstance(v, (int, float))},
        resolve_stats={
            "culled": len(culled),
            "entities": len(graph.cast) + len(graph.locations) + len(graph.props),
            "dedupe": dedupe_report,
            "promote": promote_report,
        },
        notes=["mechanical proposal — graph_edit agents must correct/enrich"],
    )
    graph.claim_meta = {
        **dict(getattr(graph, "claim_meta", None) or {}),
        "mode": "lucid_bootstrap",
        "topology_frozen": False,
        "generator": "pipeline.graph.lucid_bootstrap",
    }
    from pipeline.graph.ontology import iter_beats as _iter_beats
    from pipeline.graph.ontology import iter_scenes as _iter_scenes

    n_scenes = sum(1 for _ in _iter_scenes(graph))
    n_true_beats = sum(1 for _ in _iter_beats(graph))
    graph.build_log.append(
        f"lucid_bootstrap: cast={len(graph.cast)} locs={len(graph.locations)} "
        f"scenes={n_scenes} true_beats={n_true_beats} frames={len(graph.frames)} "
        f"culled={len(culled)} promote={promote_report} dedupe={dedupe_report}"
    )

    paths: dict[str, str] = {}
    if project_dir is not None:
        root = Path(project_dir)
        creative = root / "creative_output"
        creative.mkdir(parents=True, exist_ok=True)
        (root / "graph").mkdir(parents=True, exist_ok=True)

        def _dump(path: Path, data: Any) -> None:
            if hasattr(data, "model_dump"):
                payload = data.model_dump(mode="json")
            else:
                payload = data
            path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

        _dump(creative / "census_proposal.json", {
            "candidates": census.get("candidates"),
            "counts": census.get("counts"),
        })
        write_extract_proposal(root, text)
        from pipeline.graph.sketch_packet import build_det_active_schema

        _dump(
            creative / "det_active_schema.json",
            build_det_active_schema(census=census, extract=extract, graph=graph, culled=culled),
        )
        _dump(creative / "proposed_graph.json", graph)
        _dump(creative / "bootstrap_bible.json", bible)
        _dump(creative / "bootstrap_story.json", story)

        # Working graph file for agents (GraphStore path)
        try:
            from pipeline.graph.store import GraphStore

            store = GraphStore(root)
            store.ensure_dirs()
            store.save(graph)
            paths["graph"] = str(store.graph_path)
        except Exception:  # noqa: BLE001
            gpath = root / "graph" / "narrative_graph.json"
            _dump(gpath, graph)
            paths["graph"] = str(gpath)
        paths["proposed"] = str(creative / "proposed_graph.json")
        paths["census"] = str(creative / "census_proposal.json")

    return {
        "graph": graph,
        "census": census,
        "extract": extract,
        "bible": bible,
        "story": story,
        "culled": culled,
        "paths": paths,
        "mode": "lucid_bootstrap",
    }


__all__ = [
    "materialize_proposed_graph",
]
