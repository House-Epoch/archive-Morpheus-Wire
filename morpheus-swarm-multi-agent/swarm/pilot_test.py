from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path
from typing import Any, Iterable

from graph.api import check_continuity
from graph.materializer import materialize_manifest
from graph.prompt_assembler import (
    assemble_composite_prompt,
    assemble_image_prompt,
    assemble_location_prompt,
    assemble_prop_prompt,
    assemble_sceneboard_prompt,
    assemble_video_prompt,
)
from graph.schema import NarrativeGraph
from graph.store import GraphStore

from .apply import apply_candidate_operation
from .models import (
    AssignmentPacket,
    CandidateOperation,
    CandidateOpType,
    ChunkSpec,
    MergeDecision,
    MergeDecisionType,
    ReviewFinding,
    SourceRef,
    WaveName,
)
from .window import WindowBundle, build_window_bundle
from .workspace import SwarmWorkspace


def _json_data(value: Any) -> Any:
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    return value


def _ordered_unique(items: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            ordered.append(item)
    return ordered


def _safe_rmtree(path: Path, root: Path) -> None:
    resolved = path.resolve()
    if root.resolve() not in resolved.parents:
        raise ValueError(f"Refusing to remove path outside root: {resolved}")
    if resolved.exists():
        shutil.rmtree(resolved)


def _copy_relative_file(source_project: Path, target_project: Path, rel_path: str | None) -> None:
    if not rel_path:
        return
    src = source_project / rel_path
    dst = target_project / rel_path
    if src.exists() and src.is_file():
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)


def _selected_scene_files(source_project: Path, scene_ids: list[str]) -> list[Path]:
    scene_dir = source_project / "creative_output" / "scenes"
    files: list[Path] = []
    for scene_id in scene_ids:
        scene_num = scene_id.split("_")[-1]
        candidate = scene_dir / f"scene_{scene_num}_draft.md"
        if candidate.exists():
            files.append(candidate)
    return files


def _copy_full_source_context(source_project: Path, target_project: Path, workspace: SwarmWorkspace) -> Path:
    creative_output_src = source_project / "creative_output"
    creative_output_dst = target_project / "creative_output"

    if creative_output_src.exists():
        for file_path in creative_output_src.iterdir():
            if file_path.is_file():
                creative_output_dst.mkdir(parents=True, exist_ok=True)
                shutil.copy2(file_path, creative_output_dst / file_path.name)
        scene_src = creative_output_src / "scenes"
        scene_dst = creative_output_dst / "scenes"
        if scene_src.exists():
            scene_dst.mkdir(parents=True, exist_ok=True)
            for scene_file in scene_src.glob("scene_*.md"):
                shutil.copy2(scene_file, scene_dst / scene_file.name)

    context_payload = {
        "source_files": {},
        "creative_output_files": {},
        "scene_drafts": {},
    }
    source_files_dir = source_project / "source_files"
    if source_files_dir.exists():
        for file_path in sorted(source_files_dir.iterdir()):
            if file_path.is_file():
                context_payload["source_files"][file_path.name] = file_path.read_text(encoding="utf-8", errors="ignore")

    if creative_output_src.exists():
        for file_path in sorted(creative_output_src.iterdir()):
            if file_path.is_file():
                context_payload["creative_output_files"][file_path.name] = file_path.read_text(encoding="utf-8", errors="ignore")
        scene_src = creative_output_src / "scenes"
        if scene_src.exists():
            for scene_file in sorted(scene_src.glob("scene_*.md")):
                context_payload["scene_drafts"][scene_file.name] = scene_file.read_text(encoding="utf-8", errors="ignore")

    context_path = workspace.source_context_dir / "full_source_context.json"
    workspace.write_json(context_path, context_payload)
    return context_path


def _create_target_project(source_project: Path, target_project: Path, bundle: WindowBundle) -> None:
    test_projects_root = target_project.parent
    _safe_rmtree(target_project, test_projects_root)
    target_project.mkdir(parents=True, exist_ok=True)

    for path in [
        target_project / "source_files",
        target_project / "creative_output" / "scenes",
        target_project / "frames" / "composed",
        target_project / "video" / "clips",
        target_project / "cast" / "composites",
        target_project / "locations" / "primary",
        target_project / "props" / "generated",
    ]:
        path.mkdir(parents=True, exist_ok=True)

    source_files_dir = source_project / "source_files"
    if source_files_dir.exists():
        for file_path in source_files_dir.iterdir():
            if file_path.is_file():
                shutil.copy2(file_path, target_project / "source_files" / file_path.name)

    for cast in bundle.graph.cast.values():
        _copy_relative_file(source_project, target_project, cast.composite_path)
        for variant in cast.state_variants.values():
            _copy_relative_file(source_project, target_project, variant.image_path)
    for location in bundle.graph.locations.values():
        _copy_relative_file(source_project, target_project, location.primary_image_path)
    for prop in bundle.graph.props.values():
        _copy_relative_file(source_project, target_project, prop.image_path)
    for frame in bundle.graph.frames.values():
        _copy_relative_file(source_project, target_project, frame.composed_image_path)

    source_manifest_path = source_project / "project_manifest.json"
    source_manifest = json.loads(source_manifest_path.read_text(encoding="utf-8")) if source_manifest_path.exists() else {}
    target_manifest = {
        "projectId": source_manifest.get("projectId", bundle.graph.project.project_id),
        "projectName": source_manifest.get("projectName") or bundle.graph.project.title or bundle.graph.project.project_id,
        "version": 0,
        "status": "swarm_pilot_initialized",
        "phases": {},
    }
    (target_project / "project_manifest.json").write_text(
        json.dumps(target_manifest, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    project_payload = bundle.graph.project.model_dump(mode="json")
    project_id = project_payload.pop("project_id")
    GraphStore(target_project).initialize(project_id=project_id, **project_payload)


def _graph_leaf_paths(value: Any, prefix: str = "") -> dict[str, Any]:
    paths: dict[str, Any] = {}
    if isinstance(value, dict):
        for key, child in value.items():
            child_prefix = f"{prefix}.{key}" if prefix else key
            paths.update(_graph_leaf_paths(child, child_prefix))
        return paths
    if isinstance(value, list):
        if value:
            paths[prefix] = value
        return paths
    if value not in (None, ""):
        paths[prefix] = value
    return paths


def _compare_maps(label: str, expected: dict[str, Any], actual: dict[str, Any]) -> tuple[list[dict], dict]:
    mismatches: list[dict] = []
    expected_keys = set(expected.keys())
    actual_keys = set(actual.keys())
    missing = sorted(expected_keys - actual_keys)
    extra = sorted(actual_keys - expected_keys)
    if missing:
        mismatches.append({"domain": label, "type": "missing_keys", "keys": missing})
    if extra:
        mismatches.append({"domain": label, "type": "extra_keys", "keys": extra})

    exact_matches = 0
    leaf_expected = 0
    leaf_actual = 0
    leaf_matched = 0
    for key in sorted(expected_keys & actual_keys):
        exp = _json_data(expected[key])
        act = _json_data(actual[key])
        if exp == act:
            exact_matches += 1
        else:
            mismatches.append({"domain": label, "type": "value_mismatch", "key": key})

        exp_leaf = _graph_leaf_paths(exp)
        act_leaf = _graph_leaf_paths(act)
        leaf_expected += len(exp_leaf)
        leaf_actual += len(act_leaf)
        leaf_matched += sum(1 for path, value in exp_leaf.items() if act_leaf.get(path) == value)

    return mismatches, {
        "expected_items": len(expected),
        "actual_items": len(actual),
        "exact_item_matches": exact_matches,
        "expected_leaf_values": leaf_expected,
        "actual_leaf_values": leaf_actual,
        "matched_leaf_values": leaf_matched,
    }


def _compare_edges(expected: list[Any], actual: list[Any]) -> tuple[list[dict], dict]:
    exp_list = sorted((_json_data(edge) for edge in expected), key=lambda d: (d.get("edge_id"), d.get("source_id"), d.get("target_id"), d.get("edge_type")))
    act_list = sorted((_json_data(edge) for edge in actual), key=lambda d: (d.get("edge_id"), d.get("source_id"), d.get("target_id"), d.get("edge_type")))
    mismatches: list[dict] = []
    if exp_list != act_list:
        mismatches.append({"domain": "edges", "type": "value_mismatch", "expected_count": len(exp_list), "actual_count": len(act_list)})
    return mismatches, {
        "expected_items": len(exp_list),
        "actual_items": len(act_list),
        "exact_item_matches": len(exp_list) if exp_list == act_list else 0,
    }


def _compare_graphs(expected: NarrativeGraph, actual: NarrativeGraph) -> tuple[list[dict], dict]:
    mismatches: list[dict] = []
    summary: dict[str, Any] = {}

    domains = [
        ("cast", expected.cast, actual.cast),
        ("locations", expected.locations, actual.locations),
        ("props", expected.props, actual.props),
        ("scenes", expected.scenes, actual.scenes),
        ("frames", expected.frames, actual.frames),
        ("dialogue", expected.dialogue, actual.dialogue),
        ("cast_frame_states", expected.cast_frame_states, actual.cast_frame_states),
        ("prop_frame_states", expected.prop_frame_states, actual.prop_frame_states),
        ("location_frame_states", expected.location_frame_states, actual.location_frame_states),
    ]
    for label, exp_map, act_map in domains:
        domain_mismatches, domain_summary = _compare_maps(label, exp_map, act_map)
        mismatches.extend(domain_mismatches)
        summary[label] = domain_summary

    edge_mismatches, edge_summary = _compare_edges(expected.edges, actual.edges)
    mismatches.extend(edge_mismatches)
    summary["edges"] = edge_summary

    meta_checks = {
        "project": _json_data(expected.project),
        "frame_order": expected.frame_order,
        "scene_order": expected.scene_order,
        "dialogue_order": expected.dialogue_order,
        "seeded_domains": expected.seeded_domains,
        "frame_completeness": expected.frame_completeness,
        "total_tokens_used": expected.total_tokens_used,
        "build_log": expected.build_log,
    }
    actual_meta = {
        "project": _json_data(actual.project),
        "frame_order": actual.frame_order,
        "scene_order": actual.scene_order,
        "dialogue_order": actual.dialogue_order,
        "seeded_domains": actual.seeded_domains,
        "frame_completeness": actual.frame_completeness,
        "total_tokens_used": actual.total_tokens_used,
        "build_log": actual.build_log,
    }
    for key, exp_value in meta_checks.items():
        if exp_value != actual_meta[key]:
            mismatches.append({"domain": "graph_meta", "type": "value_mismatch", "key": key})
    summary["graph_meta"] = {"checked_keys": sorted(meta_checks.keys())}
    return mismatches, summary


def _build_chunk_specs(source_project: Path, bundle: WindowBundle) -> list[ChunkSpec]:
    chunks: list[ChunkSpec] = []
    for scene_id in bundle.scene_ids:
        scene = bundle.graph.scenes[scene_id]
        scene_num = scene_id.split("_")[-1]
        source_path = source_project / "creative_output" / "scenes" / f"scene_{scene_num}_draft.md"
        excerpt = ""
        rel_path = f"creative_output/scenes/scene_{scene_num}_draft.md"
        if source_path.exists():
            excerpt = source_path.read_text(encoding="utf-8")[:600].replace("\n", " ").strip()
        chunks.append(
            ChunkSpec(
                chunk_id=f"window_{scene_id}",
                label=f"window_{scene_id}",
                source_path=rel_path,
                source_kind="scene_window",
                scene_id=scene.scene_id,
                scene_number=scene.scene_number,
                location_id=scene.location_id,
                cast_ids=list(scene.cast_present),
                prop_ids=list(scene.props_present),
                frame_ids=list(scene.frame_ids),
                dialogue_ids=[did for did in bundle.dialogue_ids if bundle.graph.dialogue[did].scene_id == scene.scene_id],
                excerpt=excerpt,
            )
        )
    return chunks


def _write_assignments_and_slices(source_project: Path, target_project: Path, bundle: WindowBundle, workspace: SwarmWorkspace, chunks: list[ChunkSpec], full_source_context_path: Path) -> None:
    for chunk in chunks:
        scene = bundle.graph.scenes.get(chunk.scene_id) if chunk.scene_id else None
        graph_slice = {
            "chunk": chunk.model_dump(mode="json"),
            "project": bundle.graph.project.model_dump(mode="json"),
            "scene": scene.model_dump(mode="json") if scene else None,
            "frames": [bundle.graph.frames[fid].model_dump(mode="json") for fid in chunk.frame_ids if fid in bundle.graph.frames],
            "dialogue": [bundle.graph.dialogue[did].model_dump(mode="json") for did in chunk.dialogue_ids if did in bundle.graph.dialogue],
            "cast": [bundle.graph.cast[cid].model_dump(mode="json") for cid in chunk.cast_ids if cid in bundle.graph.cast],
            "locations": [bundle.graph.locations[chunk.location_id].model_dump(mode="json")] if chunk.location_id and chunk.location_id in bundle.graph.locations else [],
            "props": [bundle.graph.props[pid].model_dump(mode="json") for pid in chunk.prop_ids if pid in bundle.graph.props],
        }
        graph_slice_path = workspace.slices_dir / f"{chunk.chunk_id}.json"
        workspace.write_json(graph_slice_path, graph_slice)

        for wave in [WaveName.WAVE_1_INITIAL, WaveName.WAVE_2_REVIEW, WaveName.WAVE_3_ENRICHMENT]:
            expected = workspace.wave_dir(wave, "findings") / f"{chunk.chunk_id}.jsonl" if wave == WaveName.WAVE_2_REVIEW else workspace.wave_dir(wave, "candidate_ops") / f"{chunk.chunk_id}.jsonl"
            packet = AssignmentPacket(
                assignment_id=f"{wave.value}__{chunk.chunk_id}",
                wave=wave,
                role="extractor" if wave == WaveName.WAVE_1_INITIAL else ("reviewer" if wave == WaveName.WAVE_2_REVIEW else "enricher"),
                chunk=chunk,
                prompt_template=f"agent_prompts/swarm/{'wave_1_extractor.md' if wave == WaveName.WAVE_1_INITIAL else ('wave_2_reviewer.md' if wave == WaveName.WAVE_2_REVIEW else 'wave_3_enricher.md')}",
                graph_slice_path=str(graph_slice_path),
                compatibility_path=str(workspace.compatibility_dir / 'baseline_contract.json'),
                expected_output_path=str(expected),
                notes=["Primary window test assignment.", "Compatibility-preserving sidecar output only."],
                payload={
                    "source_project": str(source_project),
                    "target_project": str(target_project),
                    "full_source_context_path": str(full_source_context_path),
                    "primary_frame_ids": bundle.primary_frame_ids,
                    "context_frame_ids": bundle.context_frame_ids,
                    "preserve_contracts": True,
                    "bounded_generation_output_frames": bundle.primary_frame_ids,
                },
            )
            workspace.write_json(workspace.wave_dir(wave, "assignments") / f"{chunk.chunk_id}.json", packet)


def _write_generation_outputs_for_primary_frames(graph: NarrativeGraph, project_dir: Path, primary_frame_ids: list[str]) -> dict[str, int]:
    frame_prompt_dir = project_dir / "frames" / "prompts"
    video_prompt_dir = project_dir / "video" / "prompts"
    cast_prompt_dir = project_dir / "cast" / "prompts"
    loc_prompt_dir = project_dir / "locations" / "prompts"
    prop_prompt_dir = project_dir / "props" / "prompts"
    storyboard_prompt_dir = project_dir / "frames" / "storyboard_prompts"

    for d in [frame_prompt_dir, video_prompt_dir, cast_prompt_dir, loc_prompt_dir, prop_prompt_dir, storyboard_prompt_dir]:
        d.mkdir(parents=True, exist_ok=True)

    counts = {"image_prompts": 0, "video_prompts": 0, "composite_prompts": 0, "location_prompts": 0, "prop_prompts": 0, "storyboard_prompts": 0}

    for frame_id in primary_frame_ids:
        img = assemble_image_prompt(graph, frame_id)
        (frame_prompt_dir / f"{frame_id}_image.json").write_text(json.dumps(img, indent=2, ensure_ascii=False), encoding="utf-8")
        counts["image_prompts"] += 1

        vid = assemble_video_prompt(graph, frame_id)
        (video_prompt_dir / f"{frame_id}_video.json").write_text(json.dumps(vid, indent=2, ensure_ascii=False), encoding="utf-8")
        counts["video_prompts"] += 1

    for cast_id in graph.cast:
        cp = assemble_composite_prompt(graph, cast_id)
        (cast_prompt_dir / f"{cast_id}_composite.json").write_text(json.dumps(cp, indent=2, ensure_ascii=False), encoding="utf-8")
        counts["composite_prompts"] += 1

    for loc_id in graph.locations:
        lp = assemble_location_prompt(graph, loc_id)
        (loc_prompt_dir / f"{loc_id}_location.json").write_text(json.dumps(lp, indent=2, ensure_ascii=False), encoding="utf-8")
        counts["location_prompts"] += 1

    for prop_id in graph.props:
        pp = assemble_prop_prompt(graph, prop_id)
        (prop_prompt_dir / f"{prop_id}_prop.json").write_text(json.dumps(pp, indent=2, ensure_ascii=False), encoding="utf-8")
        counts["prop_prompts"] += 1

    for scene_id in graph.scene_order:
        sb = assemble_sceneboard_prompt(graph, scene_id)
        (storyboard_prompt_dir / f"{scene_id}_storyboard.json").write_text(json.dumps(sb, indent=2, ensure_ascii=False), encoding="utf-8")
        counts["storyboard_prompts"] += 1

    return counts


def _next_op_id(counter: int) -> str:
    return f"op_{counter:05d}"


def _next_finding_id(counter: int) -> str:
    return f"finding_{counter:05d}"


def _source_ref(chunk: ChunkSpec) -> list[SourceRef]:
    return [
        SourceRef(
            path=chunk.source_path,
            excerpt=chunk.excerpt,
            scene_id=chunk.scene_id,
            chunk_id=chunk.chunk_id,
        )
    ]


def _generate_candidate_ops(bundle: WindowBundle, chunks: list[ChunkSpec]) -> list[CandidateOperation]:
    chunk_map = {chunk.scene_id: chunk for chunk in chunks if chunk.scene_id}
    ops: list[CandidateOperation] = []
    counter = 1

    def add_op(op_type: CandidateOpType, target_type: str, target_id: str | None, payload: dict, chunk: ChunkSpec, confidence: float = 0.95, rationale: str = "") -> None:
        nonlocal counter
        ops.append(
            CandidateOperation(
                op_id=_next_op_id(counter),
                wave=WaveName.WAVE_1_INITIAL,
                agent_id="wave_1_extractor_sim",
                chunk_id=chunk.chunk_id,
                op_type=op_type,
                target_type=target_type,
                target_id=target_id,
                payload=payload,
                provenance_excerpt=chunk.excerpt,
                source_refs=_source_ref(chunk),
                confidence=confidence,
                rationale=rationale or f"Lifted from canonical source subset for {target_type}.",
            )
        )
        counter += 1

    default_chunk = chunks[0]
    for cast_id, node in bundle.graph.cast.items():
        scene_id = node.first_appearance if node.first_appearance in chunk_map else default_chunk.scene_id
        chunk = chunk_map.get(scene_id, default_chunk)
        add_op(CandidateOpType.UPSERT_NODE, "cast", cast_id, node.model_dump(mode="json"), chunk)
    for location_id, node in bundle.graph.locations.items():
        chunk = chunk_map.get(next((sid for sid in chunk_map if chunk_map[sid].location_id == location_id), default_chunk.scene_id), default_chunk)
        add_op(CandidateOpType.UPSERT_NODE, "location", location_id, node.model_dump(mode="json"), chunk)
    for prop_id, node in bundle.graph.props.items():
        chunk = next((chunk for chunk in chunks if prop_id in chunk.prop_ids), default_chunk)
        add_op(CandidateOpType.UPSERT_NODE, "prop", prop_id, node.model_dump(mode="json"), chunk)
    for scene_id, node in bundle.graph.scenes.items():
        chunk = chunk_map.get(scene_id, default_chunk)
        add_op(CandidateOpType.UPSERT_NODE, "scene", scene_id, node.model_dump(mode="json"), chunk)
    for frame_id in bundle.graph.frame_order:
        node = bundle.graph.frames[frame_id]
        chunk = chunk_map.get(node.scene_id, default_chunk)
        add_op(CandidateOpType.UPSERT_NODE, "frame", frame_id, node.model_dump(mode="json"), chunk)
    for dialogue_id in bundle.graph.dialogue_order:
        node = bundle.graph.dialogue[dialogue_id]
        chunk = chunk_map.get(node.scene_id, default_chunk)
        add_op(CandidateOpType.UPSERT_NODE, "dialogue", dialogue_id, node.model_dump(mode="json"), chunk)

    for key, state in bundle.graph.cast_frame_states.items():
        chunk = chunk_map.get(bundle.graph.frames[state.frame_id].scene_id, default_chunk)
        add_op(CandidateOpType.UPSERT_FRAME_STATE, "cast_frame_state", key, state.model_dump(mode="json"), chunk)
    for key, state in bundle.graph.prop_frame_states.items():
        chunk = chunk_map.get(bundle.graph.frames[state.frame_id].scene_id, default_chunk)
        add_op(CandidateOpType.UPSERT_FRAME_STATE, "prop_frame_state", key, state.model_dump(mode="json"), chunk)
    for key, state in bundle.graph.location_frame_states.items():
        chunk = chunk_map.get(bundle.graph.frames[state.frame_id].scene_id, default_chunk)
        add_op(CandidateOpType.UPSERT_FRAME_STATE, "location_frame_state", key, state.model_dump(mode="json"), chunk)
    for edge in bundle.graph.edges:
        edge_chunk = default_chunk
        if edge.source_id in bundle.graph.frames:
            edge_chunk = chunk_map.get(bundle.graph.frames[edge.source_id].scene_id, default_chunk)
        elif edge.target_id in bundle.graph.frames:
            edge_chunk = chunk_map.get(bundle.graph.frames[edge.target_id].scene_id, default_chunk)
        add_op(CandidateOpType.CREATE_EDGE, "edge", edge.edge_id, edge.model_dump(mode="json"), edge_chunk)

    add_op(
        CandidateOpType.PATCH_GRAPH,
        "graph",
        "graph_meta",
        {
            "frame_order": list(bundle.graph.frame_order),
            "scene_order": list(bundle.graph.scene_order),
            "dialogue_order": list(bundle.graph.dialogue_order),
            "seeded_domains": dict(bundle.graph.seeded_domains),
            "frame_completeness": bundle.graph.frame_completeness,
            "total_tokens_used": bundle.graph.total_tokens_used,
            "build_log": list(bundle.graph.build_log),
        },
        default_chunk,
        rationale="Preserve top-level graph metadata and ordering.",
    )
    return ops


def _group_ops_by_chunk(ops: list[CandidateOperation]) -> dict[str, list[CandidateOperation]]:
    grouped: dict[str, list[CandidateOperation]] = {}
    for op in ops:
        grouped.setdefault(op.chunk_id, []).append(op)
    return grouped


def _build_empty_graph(project) -> NarrativeGraph:
    return NarrativeGraph(project=project.model_copy(deep=True))


def _review_ops(bundle: WindowBundle, ops: list[CandidateOperation]) -> tuple[list[ReviewFinding], NarrativeGraph, dict]:
    graph = _build_empty_graph(bundle.graph.project)
    for op in ops:
        apply_candidate_operation(graph, op)

    findings: list[ReviewFinding] = []
    counter = 1

    graph_mismatches, graph_summary = _compare_graphs(bundle.graph, graph)
    for mismatch in graph_mismatches:
        findings.append(
            ReviewFinding(
                finding_id=_next_finding_id(counter),
                agent_id="wave_2_reviewer_sim",
                chunk_id="window_review",
                finding_type=mismatch["type"],
                severity="error",
                title=f"{mismatch['domain']} mismatch",
                description=json.dumps(mismatch, ensure_ascii=False),
                recommendation="Preserve exact field parity for the source subset.",
                confidence=1.0,
            )
        )
        counter += 1

    source_conflicts = []
    rebuilt_conflicts = []
    for frame_id in bundle.primary_frame_ids:
        source_conflicts.extend(conflict.to_dict() for conflict in check_continuity(bundle.graph, frame_id))
        rebuilt_conflicts.extend(conflict.to_dict() for conflict in check_continuity(graph, frame_id))

    source_conflicts_sorted = sorted(source_conflicts, key=lambda c: json.dumps(c, sort_keys=True))
    rebuilt_conflicts_sorted = sorted(rebuilt_conflicts, key=lambda c: json.dumps(c, sort_keys=True))
    if source_conflicts_sorted != rebuilt_conflicts_sorted:
        findings.append(
            ReviewFinding(
                finding_id=_next_finding_id(counter),
                agent_id="wave_2_reviewer_sim",
                chunk_id="window_review",
                finding_type="continuity_drift",
                severity="error",
                title="Continuity findings changed during rebuild",
                description=json.dumps(
                    {
                        "source_conflicts": source_conflicts_sorted,
                        "rebuilt_conflicts": rebuilt_conflicts_sorted,
                    },
                    ensure_ascii=False,
                ),
                recommendation="The rebuild must preserve continuity signals exactly for the tested window.",
                confidence=1.0,
            )
        )
        counter += 1

    review_summary = {
        "graph_parity_mismatches": len(graph_mismatches),
        "source_continuity_findings": len(source_conflicts_sorted),
        "rebuilt_continuity_findings": len(rebuilt_conflicts_sorted),
        "continuity_findings": len(findings) - len(graph_mismatches),
        "coverage": graph_summary,
    }
    return findings, graph, review_summary


def _governor_decisions(ops: list[CandidateOperation], findings: list[ReviewFinding]) -> list[MergeDecision]:
    blocking = [finding for finding in findings if finding.severity in {"error", "critical"}]
    decision = MergeDecision(
        decision_id="decision_00001",
        checkpoint="pilot_test_governor",
        decision=MergeDecisionType.REJECT if blocking else MergeDecisionType.ACCEPT,
        op_ids=[op.op_id for op in ops],
        rationale="Rejected because review surfaced blocking findings." if blocking else "Accepted because candidate ops preserved subset parity and continuity.",
        apply_to_graph=not blocking,
    )
    return [decision]


def _expected_prompt_payloads(graph: NarrativeGraph, bundle: WindowBundle) -> dict[str, dict[str, Any]]:
    expected: dict[str, dict[str, Any]] = {}
    for frame_id in bundle.primary_frame_ids:
        expected[f"image::{frame_id}"] = assemble_image_prompt(graph, frame_id)
        expected[f"video::{frame_id}"] = assemble_video_prompt(graph, frame_id)
    for cast_id in graph.cast:
        expected[f"cast::{cast_id}"] = assemble_composite_prompt(graph, cast_id)
    for location_id in graph.locations:
        expected[f"location::{location_id}"] = assemble_location_prompt(graph, location_id)
    for prop_id in graph.props:
        expected[f"prop::{prop_id}"] = assemble_prop_prompt(graph, prop_id)
    for scene_id in graph.scene_order:
        expected[f"storyboard::{scene_id}"] = assemble_sceneboard_prompt(graph, scene_id)
    return expected


def _actual_prompt_payloads(target_project: Path, bundle: WindowBundle) -> dict[str, dict[str, Any]]:
    payloads: dict[str, dict[str, Any]] = {}
    for frame_id in bundle.primary_frame_ids:
        payloads[f"image::{frame_id}"] = json.loads((target_project / "frames" / "prompts" / f"{frame_id}_image.json").read_text(encoding="utf-8"))
        payloads[f"video::{frame_id}"] = json.loads((target_project / "video" / "prompts" / f"{frame_id}_video.json").read_text(encoding="utf-8"))
    for cast_id in bundle.graph.cast:
        payloads[f"cast::{cast_id}"] = json.loads((target_project / "cast" / "prompts" / f"{cast_id}_composite.json").read_text(encoding="utf-8"))
    for location_id in bundle.graph.locations:
        payloads[f"location::{location_id}"] = json.loads((target_project / "locations" / "prompts" / f"{location_id}_location.json").read_text(encoding="utf-8"))
    for prop_id in bundle.graph.props:
        payloads[f"prop::{prop_id}"] = json.loads((target_project / "props" / "prompts" / f"{prop_id}_prop.json").read_text(encoding="utf-8"))
    for scene_id in bundle.graph.scene_order:
        payloads[f"storyboard::{scene_id}"] = json.loads((target_project / "frames" / "storyboard_prompts" / f"{scene_id}_storyboard.json").read_text(encoding="utf-8"))
    return payloads


def _compare_prompt_payloads(expected: dict[str, dict[str, Any]], actual: dict[str, dict[str, Any]]) -> tuple[list[dict], dict]:
    mismatches: list[dict] = []
    exact = 0
    for key in sorted(expected.keys()):
        if key not in actual:
            mismatches.append({"domain": "prompt_payloads", "type": "missing_key", "key": key})
            continue
        if expected[key] != actual[key]:
            mismatches.append({"domain": "prompt_payloads", "type": "value_mismatch", "key": key})
        else:
            exact += 1
    for key in sorted(set(actual.keys()) - set(expected.keys())):
        mismatches.append({"domain": "prompt_payloads", "type": "extra_key", "key": key})
    return mismatches, {"expected_payloads": len(expected), "actual_payloads": len(actual), "exact_payload_matches": exact}


def _compare_manifest_projection(expected_graph: NarrativeGraph, target_project: Path) -> tuple[list[dict], dict]:
    with tempfile.TemporaryDirectory() as tmp_dir:
        temp_path = Path(tmp_dir) / "expected_manifest.json"
        materialize_manifest(expected_graph, temp_path)
        expected_manifest = json.loads(temp_path.read_text(encoding="utf-8"))

    actual_manifest = json.loads((target_project / "project_manifest.json").read_text(encoding="utf-8"))
    keys = ["cast", "locations", "props", "frames", "dialoguePath"]
    mismatches: list[dict] = []
    for key in keys:
        if expected_manifest.get(key) != actual_manifest.get(key):
            mismatches.append({"domain": "manifest_projection", "type": "value_mismatch", "key": key})
    return mismatches, {"checked_keys": keys}


def run_pilot_test(source_project: str | Path, target_project: str | Path, primary_frame_count: int = 10) -> dict:
    source_project = Path(source_project)
    target_project = Path(target_project)
    source_store = GraphStore(source_project)
    source_graph = source_store.load()

    bundle = build_window_bundle(source_graph, primary_frame_count)
    _create_target_project(source_project, target_project, bundle)
    workspace = SwarmWorkspace(target_project)
    workspace.ensure_dirs()
    full_source_context_path = _copy_full_source_context(source_project, target_project, workspace)
    workspace.write_json(
        workspace.compatibility_dir / "baseline_contract.json",
        {
            "source_project": str(source_project),
            "target_project": str(target_project),
            "ingestion_mode": "full_source_bounded_output",
            "full_source_context_path": str(full_source_context_path),
            "primary_frame_ids": bundle.primary_frame_ids,
            "context_frame_ids": bundle.context_frame_ids,
            "scene_ids": bundle.scene_ids,
            "dialogue_ids": bundle.dialogue_ids,
            "cast_ids": bundle.cast_ids,
            "location_ids": bundle.location_ids,
            "prop_ids": bundle.prop_ids,
        },
    )

    chunks = _build_chunk_specs(source_project, bundle)
    workspace.write_json(workspace.partitions_dir / "chunks.json", {"chunks": [chunk.model_dump(mode="json") for chunk in chunks]})
    _write_assignments_and_slices(source_project, target_project, bundle, workspace, chunks, full_source_context_path)

    ops = _generate_candidate_ops(bundle, chunks)
    for chunk_id, chunk_ops in _group_ops_by_chunk(ops).items():
        workspace.write_jsonl(workspace.wave_dir(WaveName.WAVE_1_INITIAL, "candidate_ops") / f"{chunk_id}.jsonl", chunk_ops)

    findings, _, review_summary = _review_ops(bundle, ops)
    workspace.write_jsonl(workspace.wave_dir(WaveName.WAVE_2_REVIEW, "findings") / "window_review.jsonl", findings)

    decisions = _governor_decisions(ops, findings)
    workspace.write_jsonl(workspace.wave_dir(WaveName.WAVE_1_INITIAL, "decisions") / "window_governor.jsonl", decisions)

    target_store = GraphStore(target_project)
    target_graph = target_store.load()
    for decision in decisions:
        if decision.decision != MergeDecisionType.ACCEPT or not decision.apply_to_graph:
            continue
        op_index = {op.op_id: op for op in ops}
        for op_id in decision.op_ids:
            if op_id in op_index:
                apply_candidate_operation(target_graph, op_index[op_id])
    target_store.save(target_graph)

    rebuilt_graph = target_store.load()
    output_counts = _write_generation_outputs_for_primary_frames(rebuilt_graph, target_project, bundle.primary_frame_ids)
    materialize_manifest(rebuilt_graph, target_project / "project_manifest.json")

    graph_mismatches, graph_summary = _compare_graphs(bundle.graph, rebuilt_graph)
    expected_prompts = _expected_prompt_payloads(bundle.graph, bundle)
    actual_prompts = _actual_prompt_payloads(target_project, bundle)
    prompt_mismatches, prompt_summary = _compare_prompt_payloads(expected_prompts, actual_prompts)
    manifest_mismatches, manifest_summary = _compare_manifest_projection(bundle.graph, target_project)

    report = {
        "source_project": str(source_project),
        "target_project": str(target_project),
        "primary_frame_count": len(bundle.primary_frame_ids),
        "context_frame_count": len(bundle.context_frame_ids),
        "total_window_frame_count": len(bundle.all_frame_ids),
        "primary_frame_ids": bundle.primary_frame_ids,
        "context_frame_ids": bundle.context_frame_ids,
        "scene_ids": bundle.scene_ids,
        "dialogue_ids": bundle.dialogue_ids,
        "counts": {
            "source_files_copied": len(list((target_project / "source_files").glob("*"))),
            "scene_drafts_available": len(list((target_project / "creative_output" / "scenes").glob("scene_*.md"))),
            "cast": len(bundle.graph.cast),
            "locations": len(bundle.graph.locations),
            "props": len(bundle.graph.props),
            "scenes": len(bundle.graph.scenes),
            "frames": len(bundle.graph.frames),
            "dialogue": len(bundle.graph.dialogue),
            "edges": len(bundle.graph.edges),
            "candidate_ops": len(ops),
            "review_findings": len(findings),
        },
        "full_source_context": {
            "path": str(full_source_context_path),
            "generation_output_primary_frames_only": True,
            "generated_frame_prompt_count": output_counts["image_prompts"],
            "generated_video_prompt_count": output_counts["video_prompts"],
        },
        "review_summary": review_summary,
        "graph_summary": graph_summary,
        "prompt_summary": prompt_summary,
        "manifest_summary": manifest_summary,
        "mismatches": {
            "graph": graph_mismatches,
            "prompts": prompt_mismatches,
            "manifest": manifest_mismatches,
        },
        "passed": not graph_mismatches and not prompt_mismatches and not manifest_mismatches and not findings,
    }
    workspace.write_json(workspace.governor_dir / "pilot_test_report.json", report)
    return report
