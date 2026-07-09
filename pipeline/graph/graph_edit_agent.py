"""Graph-edit agent — receives the graph *file* and patches it (coding-agent style).

Does not invent topology from blank. Loads ``graph/narrative_graph.json``,
builds edit context (source + DET_ACTIVE_SCHEMA + field usage), calls
grok-latest structured CorrectionBatch, applies ops, validates, saves.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal, Mapping, Optional

from pipeline.graph.field_usage import field_usage_for_prompt
from pipeline.graph.schema import NarrativeGraph
from pipeline.graph.sketch_correct import apply_correction_ops
from pipeline.graph.sketch_correct_schemas import (
    CorrectionBatch,
    correction_batch_json_schema,
    parse_correction_batch,
)
from pipeline.graph.sketch_packet import (
    build_det_active_schema,
    render_det_active_schema_for_prompt,
)

EditRole = Literal["bible", "story", "unified"]


def _load_prompt() -> str:
    path = Path(__file__).resolve().parents[2] / "agent_prompts" / "stage1" / "graph_edit_agent.md"
    if path.is_file():
        return path.read_text(encoding="utf-8")
    return "You edit the proposed NarrativeGraph via CorrectionBatch ops only."


def _role_focus(role: EditRole) -> str:
    if role == "bible":
        return (
            "ROLE FOCUS: Bible / what EXISTS.\n"
            "Prioritize entity arbitration (confirm/merge/drop/restore), world_rules via "
            "patches on world if present, significance/summary shells.\n"
            "CANONICAL NAMING (mandatory):\n"
            "- One shell per real person/place. Merge title/surname fragments into the fullest "
            "source-accurate display name (e.g. merge cast_commander_alsire → "
            "cast_commander_lyron_alsire; display_name=\"Commander Lyron Alsire\").\n"
            "- Prefer ids already on the graph; use merge then drop leftover aliases.\n"
            "- After merges, patch the keeper: display_name + name = canonical form; "
            "aliases hold shorter forms (Lyron, Commander Alsire).\n"
            "- Locations: loc_* only; never cast_* ids as places.\n"
            "Do not invent beat topology; drop noise cast/loc/prop."
        )
    if role == "story":
        return (
            "ROLE FOCUS: Story / what HAPPENS.\n"
            "Prioritize story_spine, beat entry/exit/intent/what_happens, frame narrative_beat, "
            "dialogue_gist quality, reciprocity of entry/exit.\n"
            "BEAT / FRAME ROSTERS (mandatory accuracy):\n"
            "- beats.*.cast_present and frames.*.cast_ids = only people physically present or "
            "speaking in that beat's source span (not the whole story).\n"
            "- beats.*.primary_location / frames.*.location_id = where the beat is set "
            "(must be a loc_* id that exists).\n"
            "- If a person is only mentioned (not on stage), do NOT put them on cast_present.\n"
            "- After any cast merge, rewrite every beat/frame roster to the keeper id.\n"
            "Do not re-mint cast/loc ids; use roster already on the graph."
        )
    return (
        "ROLE FOCUS: Unified graph editor.\n"
        "Correct topology against source + extract counts, merge duplicate entity shells to "
        "canonical names, fix per-beat rosters, then add luxurious narrative detail "
        "on Stage-1-editable fields only."
    )


def build_graph_edit_user_prompt(
    *,
    source_text: str,
    graph: NarrativeGraph,
    census: Optional[Mapping[str, Any]] = None,
    role: EditRole = "unified",
    creative_freedom: str = "balanced",
    graph_path: str = "",
) -> str:
    packet = build_det_active_schema(
        census=census,
        extract=(census or {}).get("extract") if isinstance(census, Mapping) else None,
        graph=graph,
        culled=getattr(graph, "culled_items", None),
    )
    schema_text = render_det_active_schema_for_prompt(packet, max_chars=9000)
    # Compact graph file view for the agent (coding-agent style)
    graph_dump = graph.model_dump(mode="json")
    # Prefer shells: drop huge empty media fields
    compact = {
        "claim_meta": graph_dump.get("claim_meta"),
        "sketch_meta": graph_dump.get("sketch_meta"),
        "story_spine": graph_dump.get("story_spine"),
        "world": {
            k: graph_dump.get("world", {}).get(k)
            for k in ("era", "culture", "technology_level", "principles", "architecture_style")
        },
        "cast": {
            cid: {
                "name": n.get("name"),
                "display_name": n.get("display_name"),
                "summary": n.get("summary"),
                "significance": n.get("significance"),
                "sketch_status": n.get("sketch_status"),
                "age": n.get("age"),
            }
            for cid, n in (graph_dump.get("cast") or {}).items()
        },
        "locations": {
            lid: {
                "name": n.get("name"),
                "summary": n.get("summary"),
                "significance": n.get("significance"),
                "sketch_status": n.get("sketch_status"),
            }
            for lid, n in (graph_dump.get("locations") or {}).items()
        },
        "props": {
            pid: {
                "name": n.get("name"),
                "summary": n.get("summary"),
                "sketch_status": n.get("sketch_status"),
            }
            for pid, n in (graph_dump.get("props") or {}).items()
        },
        "beats": {
            bid: {
                "title": b.get("title"),
                "beat_intent": b.get("beat_intent"),
                "entry_state": b.get("entry_state"),
                "exit_state": b.get("exit_state"),
                "what_happens": b.get("what_happens"),
                "line": b.get("line"),
                "cast_present": b.get("cast_present"),
                "primary_location": b.get("primary_location"),
                "frame_ids": b.get("frame_ids"),
                "shorthand_line": b.get("shorthand_line"),
                "has_dialogue": b.get("has_dialogue"),
            }
            for bid, b in (graph_dump.get("beats") or {}).items()
        },
        "frames": {
            fid: {
                "parent_beat_id": f.get("parent_beat_id"),
                "narrative_beat": f.get("narrative_beat"),
                "cast_ids": f.get("cast_ids"),
                "location_id": f.get("location_id"),
                "visual_flow_element": f.get("visual_flow_element"),
            }
            for fid, f in (graph_dump.get("frames") or {}).items()
        },
        "beat_order": graph_dump.get("beat_order"),
        "frame_order": graph_dump.get("frame_order"),
        "culled_items": graph_dump.get("culled_items"),
    }
    graph_json = json.dumps(compact, indent=2, ensure_ascii=False)
    if len(graph_json) > 14000:
        graph_json = graph_json[:13980] + "\n… [truncated]\n"

    usage = field_usage_for_prompt(stage1_only=True, max_chars=5000)
    return "\n".join(
        [
            f"GRAPH_FILE: {graph_path or 'graph/narrative_graph.json'}",
            f"creative_freedom: {creative_freedom}",
            _role_focus(role),
            "",
            usage,
            "",
            "DET_ACTIVE_SCHEMA:",
            schema_text,
            "",
            "PROPOSED_GRAPH (edit this document via ops):",
            graph_json,
            "",
            "SOURCE:",
            (source_text or "")[:12000],
            "",
            "Emit CorrectionBatch JSON only — ops applied to the graph file.",
        ]
    )


_TITLE_TOKENS = {
    "commander", "captain", "doctor", "dr", "mr", "mrs", "ms", "miss", "sir",
    "lady", "lord", "agent", "general", "colonel", "major", "sergeant",
    "admiral", "chief", "inspector", "professor", "prince", "princess", "king", "queen",
}


def _norm_name(s: str) -> str:
    return " ".join((s or "").lower().replace("_", " ").split())


def _name_tokens(s: str) -> list[str]:
    return [t for t in _norm_name(s).split() if t and t not in _TITLE_TOKENS and len(t) > 1]


def _should_merge_cast_names(a: str, b: str) -> bool:
    """True when two display names are the same person under different labels."""
    na, nb = _norm_name(a), _norm_name(b)
    if not na or not nb:
        return False
    if na == nb or na in nb or nb in na:
        return True
    ta, tb = set(_name_tokens(a)), set(_name_tokens(b))
    if not ta or not tb:
        return False
    # Shared surname (last significant token) + one is prefix/subset of the other
    if ta & tb:
        # "alsire" in both "commander alsire" and "commander lyron alsire"
        if (ta <= tb or tb <= ta) and len(ta & tb) >= 1:
            return True
        # Overlap of ≥2 content tokens
        if len(ta & tb) >= 2:
            return True
    return False


def _rewrite_cast_refs(graph: NarrativeGraph, drop: str, into: str) -> None:
    for beat in (graph.beats or {}).values():
        cp = list(getattr(beat, "cast_present", None) or [])
        if drop in cp:
            beat.cast_present = [into if x == drop else x for x in cp]
            # de-dupe preserving order
            seen: set[str] = set()
            beat.cast_present = [x for x in beat.cast_present if not (x in seen or seen.add(x))]  # type: ignore[func-returns-value]
    for fr in (graph.frames or {}).values():
        cids = list(getattr(fr, "cast_ids", None) or [])
        if drop in cids:
            fr.cast_ids = [into if x == drop else x for x in cids]
            seen2: set[str] = set()
            fr.cast_ids = [x for x in fr.cast_ids if not (x in seen2 or seen2.add(x))]  # type: ignore[func-returns-value]


def _rewrite_loc_refs(graph: NarrativeGraph, drop: str, into: str) -> None:
    for beat in (graph.beats or {}).values():
        if str(getattr(beat, "primary_location", "") or "") == drop:
            try:
                beat.primary_location = into
            except Exception:  # noqa: BLE001
                pass
    for fr in (graph.frames or {}).values():
        if str(getattr(fr, "location_id", "") or "") == drop:
            try:
                fr.location_id = into
            except Exception:  # noqa: BLE001
                pass


def purge_dropped_entities(graph: NarrativeGraph) -> dict[str, int]:
    """Hard-remove nodes with sketch_status=dropped (and scrub refs)."""
    removed = {"cast": 0, "location": 0, "prop": 0}
    for kind, reg in (
        ("cast", graph.cast),
        ("location", graph.locations),
        ("prop", graph.props),
    ):
        for eid in list((reg or {}).keys()):
            node = reg.get(eid)
            if node is None:
                continue
            st = str(getattr(node, "sketch_status", "") or "").lower()
            if st != "dropped":
                continue
            if kind == "cast":
                for beat in (graph.beats or {}).values():
                    cp = list(getattr(beat, "cast_present", None) or [])
                    if eid in cp:
                        beat.cast_present = [x for x in cp if x != eid]
                for fr in (graph.frames or {}).values():
                    cids = list(getattr(fr, "cast_ids", None) or [])
                    if eid in cids:
                        fr.cast_ids = [x for x in cids if x != eid]
            elif kind == "location":
                for beat in (graph.beats or {}).values():
                    if str(getattr(beat, "primary_location", "") or "") == eid:
                        try:
                            beat.primary_location = ""
                        except Exception:  # noqa: BLE001
                            pass
                for fr in (graph.frames or {}).values():
                    if str(getattr(fr, "location_id", "") or "") == eid:
                        try:
                            fr.location_id = ""
                        except Exception:  # noqa: BLE001
                            pass
            try:
                del reg[eid]
                removed[kind] += 1
            except Exception:  # noqa: BLE001
                pass
    return removed


def _dedupe_entity_aliases(graph: NarrativeGraph) -> dict[str, Any]:
    """Merge obvious duplicate cast/loc shells (substring / shared surname).

    Examples: cast_commander_alsire → cast_commander_lyron_alsire,
    loc_petey_shop → loc_peteys_tailor_shop.
    Prefers confirmed over dropped/proposed; longer canonical display name wins.
    """
    merged = 0

    def _cast_rank(cid: str, node: Any) -> tuple:
        st = str(getattr(node, "sketch_status", "") or "")
        conf = 2 if st == "confirmed" else (0 if st == "dropped" else 1)
        name = _norm_name(getattr(node, "display_name", None) or getattr(node, "name", None) or cid)
        # Prefer more content tokens (Commander Lyron Alsire > Commander Alsire)
        tokens = _name_tokens(name)
        return (conf, len(tokens), len(name), -len(cid))

    cast_ids = list((graph.cast or {}).keys())
    for i, cid in enumerate(cast_ids):
        if cid not in graph.cast:
            continue
        node = graph.cast[cid]
        name = getattr(node, "display_name", None) or getattr(node, "name", None) or cid
        for cid2 in cast_ids[i + 1 :]:
            if cid2 not in graph.cast or cid not in graph.cast:
                continue
            node2 = graph.cast[cid2]
            name2 = getattr(node2, "display_name", None) or getattr(node2, "name", None) or cid2
            if not _should_merge_cast_names(str(name), str(name2)):
                continue
            # Keeper = higher rank
            if _cast_rank(cid, node) >= _cast_rank(cid2, node2):
                into, drop = cid, cid2
            else:
                into, drop = cid2, cid
            if drop not in graph.cast or into not in graph.cast:
                continue
            into_node = graph.cast[into]
            drop_node = graph.cast[drop]
            aliases = list(getattr(into_node, "aliases", None) or [])
            drop_name = str(
                getattr(drop_node, "display_name", None) or getattr(drop_node, "name", None) or drop
            )
            for a in (drop_name, drop):
                if a and a not in aliases and _norm_name(a) != _norm_name(
                    getattr(into_node, "display_name", None) or getattr(into_node, "name", None) or into
                ):
                    aliases.append(a)
            try:
                into_node.aliases = aliases
                # Prefer longer display as canonical
                into_disp = str(getattr(into_node, "display_name", None) or getattr(into_node, "name", None) or "")
                drop_disp = str(getattr(drop_node, "display_name", None) or getattr(drop_node, "name", None) or "")
                if len(_name_tokens(drop_disp)) > len(_name_tokens(into_disp)):
                    into_node.display_name = drop_disp
                    into_node.name = drop_disp
                if hasattr(into_node, "sketch_status"):
                    into_node.sketch_status = "confirmed"
            except Exception:  # noqa: BLE001
                pass
            _rewrite_cast_refs(graph, drop, into)
            del graph.cast[drop]
            merged += 1

    # Locations: substring / token-subset merge
    loc_ids = list((graph.locations or {}).keys())
    for i, lid in enumerate(loc_ids):
        if lid not in graph.locations:
            continue
        node = graph.locations[lid]
        name = _norm_name(getattr(node, "name", None) or lid)
        if len(name) < 4:
            continue
        for lid2 in loc_ids[i + 1 :]:
            if lid2 not in graph.locations or lid not in graph.locations:
                continue
            node2 = graph.locations[lid2]
            name2 = _norm_name(getattr(node2, "name", None) or lid2)
            if not name2:
                continue
            ta, tb = set(name.split()), set(name2.split())
            if not (name == name2 or name in name2 or name2 in name or (ta and tb and (ta <= tb or tb <= ta))):
                continue
            into, drop = (lid, lid2) if len(name) >= len(name2) else (lid2, lid)
            if drop not in graph.locations or into not in graph.locations:
                continue
            _rewrite_loc_refs(graph, drop, into)
            del graph.locations[drop]
            merged += 1

    purged = purge_dropped_entities(graph)
    return {"merged": merged, "purged": purged}


def run_graph_edit_on_file(
    project_dir: Path | str,
    *,
    source_text: str = "",
    role: EditRole = "unified",
    allow_llm: bool = True,
    model: str = "",
    creative_freedom: str = "balanced",
    dry_run: bool = False,
    actor: str = "graph_edit_agent",
) -> dict[str, Any]:
    """Load graph file, call LLM editor, apply ops, save (unless dry_run)."""
    project_dir = Path(project_dir)
    from pipeline.graph.store import GraphStore

    store = GraphStore(project_dir)
    if not store.exists():
        raise FileNotFoundError(f"No graph at {store.graph_path}; run lucid_bootstrap first")
    graph = store.load()

    # Topology freeze guard
    meta = dict(getattr(graph, "claim_meta", None) or {})
    if meta.get("topology_frozen") and role in {"bible", "unified"}:
        # Still allow narrative patches after freeze, but strip topology ops later
        pass

    census = {}
    census_path = project_dir / "creative_output" / "census_proposal.json"
    if census_path.is_file():
        try:
            census = json.loads(census_path.read_text(encoding="utf-8"))
            extract_path = project_dir / "creative_output" / "det_extract_proposal.json"
            if extract_path.is_file() and "extract" not in census:
                census["extract"] = json.loads(extract_path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            census = {}

    if not source_text.strip():
        pitch = project_dir / "source_files" / "pitch.md"
        if pitch.is_file():
            source_text = pitch.read_text(encoding="utf-8", errors="replace")

    batch: CorrectionBatch
    if allow_llm:
        from pipeline.llm.task_routing import get_sync_graph_edit_client, graph_edit_model

        system = _load_prompt()
        user = build_graph_edit_user_prompt(
            source_text=source_text,
            graph=graph,
            census=census,
            role=role,
            creative_freedom=creative_freedom,
            graph_path=str(store.graph_path),
        )
        # Always Grok (xAI) for graph-edit — never DeepSeek global default.
        client = get_sync_graph_edit_client()
        model_name = (model or "").strip() or graph_edit_model()
        result = client.generate_json(
            schema=correction_batch_json_schema(),
            system_prompt=system,
            prompt=user,
            model=model_name,
            task_hint=f"graph_edit_{role}",
            temperature=0.35,
            max_tokens=12288,
            schema_name="correction_batch",
        )
        if not isinstance(result, dict):
            raise RuntimeError(f"graph_edit LLM returned {type(result).__name__}")
        batch = parse_correction_batch(result)
    else:
        batch = CorrectionBatch(ops=[], notes="allow_llm=False", meta={"role": role})

    # Persist raw batch for audit
    claims_dir = project_dir / "creative_output" / "claims"
    claims_dir.mkdir(parents=True, exist_ok=True)
    (claims_dir / f"graph_edit_{role}.json").write_text(
        json.dumps(batch.model_dump(mode="json"), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    ops = batch.to_ops()
    # If frozen: keep narrative patch/confirm; strip topology-mutation fields
    # and drop structural ops (merge/drop/add/restore).
    if meta.get("topology_frozen"):
        topology_keys = {
            "frame_ids",
            "beat_id",
            "frame_id",
            "beat_order",
            "frame_order",
            "cast_present",
            "cast_ids",
            "primary_location",
            "location_id",
        }
        filtered = []
        for o in ops:
            if o.op not in {"patch", "confirm"}:
                continue
            if o.op == "patch" and o.fields:
                cleaned = {k: v for k, v in o.fields.items() if k not in topology_keys}
                if not cleaned:
                    continue
                o = o.model_copy(update={"fields": cleaned})
            filtered.append(o)
        ops = filtered

    report = apply_correction_ops(graph, ops, actor=f"{actor}:{role}", dry_run=dry_run)
    if not dry_run:
        # Stamp editor meta
        graph.claim_meta = {
            **dict(getattr(graph, "claim_meta", None) or {}),
            "last_graph_edit_role": role,
            "mode": "lucid_bootstrap+graph_edit",
        }
        # Collapse near-duplicate cast/loc shells left by extract (e.g. Lyron aliases)
        try:
            dedupe_report = _dedupe_entity_aliases(graph)
        except Exception:  # noqa: BLE001
            dedupe_report = {}
        graph.build_log.append(
            f"graph_edit_agent[{role}]: applied={len(report.get('applied') or [])} "
            f"skipped={len(report.get('skipped') or [])} errors={len(report.get('errors') or [])}"
            + (f" dedupe={dedupe_report}" if dedupe_report else "")
        )
        store.save(graph)
        # Refresh det_active_schema
        try:
            from pipeline.graph.sketch_packet import build_det_active_schema

            packet = build_det_active_schema(
                census=census,
                extract=census.get("extract") if isinstance(census.get("extract"), dict) else None,
                graph=graph,
                culled=getattr(graph, "culled_items", None),
            )
            (project_dir / "creative_output" / "det_active_schema.json").write_text(
                json.dumps(packet, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
        except Exception:  # noqa: BLE001
            pass

    return {
        "ok": True,
        "role": role,
        "ops_n": len(ops),
        "report": report,
        "graph_path": str(store.graph_path),
        "batch_path": str(claims_dir / f"graph_edit_{role}.json"),
        "dry_run": dry_run,
    }


def freeze_topology(project_dir: Path | str, *, by: str = "stage1_approve") -> dict[str, Any]:
    """Stage 1 approve: freeze topology so later agents cannot restructure shells."""
    from pipeline.graph.store import GraphStore

    store = GraphStore(project_dir)
    if not store.exists():
        return {"ok": False, "reason": "no_graph"}
    graph = store.load()
    meta = dict(getattr(graph, "claim_meta", None) or {})
    meta["topology_frozen"] = True
    meta["topology_frozen_by"] = by
    graph.claim_meta = meta
    graph.build_log.append(f"topology_frozen by={by}")
    store.save(graph)
    return {"ok": True, "topology_frozen": True, "graph_path": str(store.graph_path)}


__all__ = [
    "build_graph_edit_user_prompt",
    "freeze_topology",
    "run_graph_edit_on_file",
]
