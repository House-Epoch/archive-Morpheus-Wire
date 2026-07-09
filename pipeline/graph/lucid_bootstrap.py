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
from pathlib import Path
from typing import Any, Mapping, Optional

from pipeline.graph.census import run_census
from pipeline.graph.claim_builder import build_graph_from_claims
from pipeline.graph.claim_schemas import BibleClaim, StoryBeatClaim, StoryClaim, StorySpineClaim
from pipeline.graph.extract.api import run_deterministic_extract, write_extract_proposal
from pipeline.graph.schema_support import Provenance
from pipeline.graph.sketch_project import apply_sketch_layer, culled_from_census_noise
from pipeline.graph.sketch_types import SketchMeta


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
        # Soft filter: keep cast/loc always if conf>=0.45 or mentions>=2; props if conf>=0.5
        mentions = int(cand.get("mention_count") or 0)
        keep = conf >= 0.45 or mentions >= 2 or kind == "location"
        if kind == "prop" and conf < 0.5 and mentions < 2:
            keep = False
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
) -> dict[str, Any]:
    """One Story beat per extract scene (or extract beat), 1 frame shell each."""
    scenes = list(extract.get("scenes") or [])
    extract_beats = list(extract.get("beats") or [])
    dialogue = list(extract.get("dialogue") or [])

    # Map speakers → cast ids when possible
    name_to_id: dict[str, str] = {}
    for cid in census_ids:
        if cid.startswith("cast_"):
            name_to_id[cid.replace("cast_", "").replace("_", " ")] = cid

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
                if cid.startswith("cast_") and key in cid.replace("_", " "):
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

    beats_out: list[dict[str, Any]] = []

    if extract_beats:
        # Group by scene, emit one Story beat per extract beat (may be dense)
        for i, eb in enumerate(extract_beats, start=1):
            bid = f"beat_{i:03d}"
            speakers = list(eb.get("speakers") or [])
            cast_ids = _cast_for_names([str(s) for s in speakers])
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
            line = str(eb.get("line") or eb.get("source_span") or bid)[:200]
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
            beats_out.append(
                {
                    "beat_id": bid,
                    "title": line[:80],
                    "time_of_day": "",
                    "cast_present": cast_ids,
                    "primary_location": loc_id,
                    "props_present": [],
                    "beat_intent": "",
                    "entry_state": "",
                    "exit_state": "",
                    "arc_position": "",
                    "what_happens": line,
                    "dialogue_gist": dlg,
                    "visual_requirements": {},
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

    # Cap extreme density for Stage 1 shells (agents may merge later)
    if len(beats_out) > 40:
        beats_out = beats_out[:40]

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
    census = run_census(text)
    census_ids = {str(c.get("id")) for c in (census.get("candidates") or []) if c.get("id")}

    bible = _minimal_bible_from_census(census)
    story = _minimal_story_from_extract(
        extract,
        census_ids=census_ids,
        title=title or project_id,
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
    graph.sketch_meta = SketchMeta(
        source="lucid_bootstrap",
        generator="pipeline.graph.lucid_bootstrap",
        extract_counts={k: int(v) for k, v in (extract.get("counts") or {}).items() if isinstance(v, (int, float))},
        resolve_stats={"culled": len(culled), "entities": len(kept)},
        notes=["mechanical proposal — graph_edit agents must correct/enrich"],
    )
    graph.claim_meta = {
        **dict(getattr(graph, "claim_meta", None) or {}),
        "mode": "lucid_bootstrap",
        "topology_frozen": False,
        "generator": "pipeline.graph.lucid_bootstrap",
    }
    graph.build_log.append(
        f"lucid_bootstrap: cast={len(graph.cast)} beats={len(graph.beats)} "
        f"frames={len(graph.frames)} culled={len(culled)}"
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
