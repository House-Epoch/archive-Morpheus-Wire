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
            "patches on world if present, significance/summary shells. "
            "Do not invent beat topology; you may soft-drop noise cast/loc/prop."
        )
    if role == "story":
        return (
            "ROLE FOCUS: Story / what HAPPENS.\n"
            "Prioritize story_spine, beat entry/exit/intent/what_happens, frame narrative_beat, "
            "dialogue_gist quality, reciprocity of entry/exit. "
            "Do not re-mint cast/loc ids; use roster already on the graph."
        )
    return (
        "ROLE FOCUS: Unified graph editor.\n"
        "Correct topology against source + extract counts, then add luxurious narrative detail "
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
        graph.build_log.append(
            f"graph_edit_agent[{role}]: applied={len(report.get('applied') or [])} "
            f"skipped={len(report.get('skipped') or [])} errors={len(report.get('errors') or [])}"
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
