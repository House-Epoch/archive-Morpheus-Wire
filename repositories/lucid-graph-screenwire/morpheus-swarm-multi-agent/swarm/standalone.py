from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from graph.materializer import materialize_all
from graph.prompt_assembler import assemble_all_prompts
from graph.store import GraphStore

from .apply import apply_merge_decisions
from .context import build_graph_slice
from .models import AssignmentPacket, ChunkSpec, MergeDecision, ReviewFinding, WaveName
from .orchestrator import SwarmOrchestrator
from .workspace import SwarmWorkspace


APP_DIR = Path(__file__).resolve().parent.parent
PROMPTS_DIR = APP_DIR / "agent_prompts"
SKILLS_DIR = APP_DIR / "skills"
DEFAULT_MODEL = "claude-opus-4-6"
CLAUDE_CLI = shutil.which("claude") or "claude"
DEFAULT_WAVE_PARALLELISM = 4


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _load_manifest(project_dir: Path) -> dict[str, Any]:
    manifest_path = project_dir / "project_manifest.json"
    if not manifest_path.exists():
        return {}
    return json.loads(manifest_path.read_text(encoding="utf-8"))


def _write_manifest(project_dir: Path, manifest: dict[str, Any]) -> None:
    manifest_path = project_dir / "project_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")


def _ensure_manifest_phase(manifest: dict[str, Any], phase_num: int, status: str) -> None:
    phase_key = f"phase_{phase_num}"
    phase_data = manifest.setdefault("phases", {}).setdefault(phase_key, {})
    phase_data["status"] = status
    if status == "complete" and "completedAt" not in phase_data:
        phase_data["completedAt"] = _utc_now_iso()


def _finalize_phase_2_manifest(project_dir: Path) -> None:
    manifest = _load_manifest(project_dir)
    manifest.setdefault("version", 0)
    for phase_num in [0, 1]:
        phase_key = f"phase_{phase_num}"
        phase_data = manifest.setdefault("phases", {}).setdefault(phase_key, {})
        if phase_data.get("status") != "complete":
            phase_data["status"] = "complete"
            phase_data.setdefault("completedAt", _utc_now_iso())

    manifest.setdefault("phases", {}).setdefault("phase_2", {})
    manifest["phases"]["phase_2"]["status"] = "complete"
    manifest["phases"]["phase_2"]["completedAt"] = _utc_now_iso()
    manifest.setdefault("phases", {}).setdefault("phase_3", {})
    manifest["phases"]["phase_3"]["status"] = "ready"
    manifest["status"] = "phase_2_complete"
    manifest["version"] = int(manifest.get("version", 0)) + 1
    _write_manifest(project_dir, manifest)


def _ensure_graph(project_dir: Path) -> Path:
    store = GraphStore(project_dir)
    if store.exists():
        return store.graph_path

    manifest = _load_manifest(project_dir)
    project_id = manifest.get("projectId") or project_dir.name
    project_name = manifest.get("projectName") or project_id
    store.initialize(project_id=project_id, title=project_name)
    return store.graph_path


def _capture_full_source_context(project_dir: Path, workspace: SwarmWorkspace) -> Path:
    workspace.ensure_dirs()
    payload: dict[str, Any] = {
        "source_files": {},
        "creative_output_files": {},
        "scene_drafts": {},
    }

    source_dir = project_dir / "source_files"
    if source_dir.exists():
        for path in sorted(source_dir.iterdir()):
            if path.is_file():
                payload["source_files"][path.name] = path.read_text(encoding="utf-8", errors="ignore")

    creative_dir = project_dir / "creative_output"
    if creative_dir.exists():
        for path in sorted(creative_dir.iterdir()):
            if path.is_file():
                payload["creative_output_files"][path.name] = path.read_text(encoding="utf-8", errors="ignore")
        scene_dir = creative_dir / "scenes"
        if scene_dir.exists():
            for scene_file in sorted(scene_dir.glob("scene_*.md")):
                payload["scene_drafts"][scene_file.name] = scene_file.read_text(encoding="utf-8", errors="ignore")

    out_path = workspace.source_context_dir / "full_source_context.json"
    workspace.write_json(out_path, payload)
    return out_path


def _run_claude_agent(
    agent_id: str,
    prompt_file: Path,
    project_dir: Path,
    prompt_prefix: str,
    model: str,
) -> subprocess.CompletedProcess:
    if not prompt_file.exists():
        raise FileNotFoundError(f"Prompt file not found: {prompt_file}")

    system_prompt = prompt_prefix + "\n\n" + prompt_file.read_text(encoding="utf-8")
    env = {**os.environ, "PROJECT_DIR": str(project_dir), "SKILLS_DIR": str(SKILLS_DIR)}
    env.pop("CLAUDECODE", None)

    trigger_msg = (
        "Execute your instructions now. Read the specified files, write the required JSONL or JSON output, "
        "and do not stop for approval."
    )

    prompt_tmpfile = tempfile.NamedTemporaryFile(
        mode="w",
        suffix=".md",
        prefix=f"prompt_{agent_id}_",
        dir=str(project_dir),
        delete=False,
        encoding="utf-8",
    )
    prompt_tmpfile.write(system_prompt)
    prompt_tmpfile.close()

    cmd = [
        CLAUDE_CLI,
        "--print",
        "-p",
        trigger_msg,
        "--system-prompt-file",
        prompt_tmpfile.name,
        "--dangerously-skip-permissions",
        "--output-format",
        "text",
        "--model",
        model,
    ]

    try:
        return subprocess.run(
            cmd,
            cwd=str(project_dir),
            env=env,
            capture_output=True,
            text=True,
        )
    finally:
        try:
            os.unlink(prompt_tmpfile.name)
        except OSError:
            pass


def _sanitize_jsonl_file(path: Path) -> None:
    if not path.exists():
        return

    text = path.read_text(encoding="utf-8", errors="ignore").strip()
    if not text:
        path.write_text("", encoding="utf-8")
        return

    if text.startswith("```"):
        lines = []
        for line in text.splitlines():
            if line.strip().startswith("```"):
                continue
            if line.strip():
                lines.append(line)
        text = "\n".join(lines).strip()

    normalized_lines: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        try:
            obj = json.loads(stripped)
        except json.JSONDecodeError:
            normalized_lines.append(stripped)
            continue
        if isinstance(obj, dict) and obj.get("decision") == "NO_OP":
            obj["decision"] = "defer"
            obj.setdefault("apply_to_graph", False)
            obj.setdefault("rationale", "Governor reported no applicable operations.")
        normalized_lines.append(json.dumps(obj, ensure_ascii=False))

    normalized_text = "\n".join(normalized_lines).strip()
    path.write_text(normalized_text + ("\n" if normalized_text else ""), encoding="utf-8")


def _write_agent_log(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


def _id_rules_for_chunk(packet: AssignmentPacket) -> str:
    scene_num = packet.chunk.scene_number or 0
    scene_label = f"{scene_num:02d}" if scene_num else "00"
    return (
        "Use stable IDs.\n"
        f"- scene nodes: scene_{scene_label} for this chunk when a scene node is created\n"
        "- cast nodes: cast_<slugified_name>\n"
        "- location nodes: loc_<slugified_name>\n"
        "- prop nodes: prop_<slugified_name>\n"
        f"- frame nodes in this chunk: scene_{scene_label}_f_<3-digit-sequence>\n"
        f"- dialogue nodes in this chunk: scene_{scene_label}_d_<3-digit-sequence>\n"
        "Reuse existing IDs from the graph slice when present. Do not invent random IDs.\n"
    )


def _worker_prefix(packet: AssignmentPacket, full_source_context_path: Path) -> str:
    return (
        "IMPORTANT EXECUTION OVERRIDE:\n"
        "This is a standalone swarm build from source material, not a graph replay.\n"
        f"Project directory: {packet.payload['project_dir']}\n"
        f"Assignment packet: {packet.assignment_id}\n"
        f"Chunk source file to inspect first: {packet.chunk.source_path}\n"
        f"Graph slice JSON: {packet.graph_slice_path}\n"
        f"Compatibility baseline JSON: {packet.compatibility_path}\n"
        f"Full source context JSON: {full_source_context_path}\n"
        f"Required output path: {packet.expected_output_path}\n"
        "Read graph/schema.py to respect field names and default-safe payload shapes.\n"
        "Read the assignment packet JSON and the chunk source before extracting.\n"
        "Write JSONL directly to the required output path. Overwrite existing content.\n"
        "Each line must be one valid candidate operation object with no markdown fences.\n"
        "Optimize for chunk-local coverage. Include scene, cast, location, prop, frame, dialogue, state, and edge ops when supported by the evidence.\n"
        + _id_rules_for_chunk(packet)
    )


def _enricher_prefix(packet: AssignmentPacket, full_source_context_path: Path) -> str:
    return (
        "IMPORTANT EXECUTION OVERRIDE:\n"
        "This is the enrichment wave for a standalone swarm build.\n"
        "The canonical graph has already been populated by Wave 1 extraction and Wave 2 review.\n"
        "Your job is to enrich existing nodes with richer detail, NOT restructure or duplicate.\n"
        f"Project directory: {packet.payload['project_dir']}\n"
        f"Chunk source file: {packet.chunk.source_path}\n"
        f"Graph slice JSON (post-apply, current canonical state): {packet.graph_slice_path}\n"
        f"Compatibility baseline JSON: {packet.compatibility_path}\n"
        f"Full source context JSON: {full_source_context_path}\n"
        f"Required output path: {packet.expected_output_path}\n"
        "Read graph/schema.py to respect field names and default-safe payload shapes.\n"
        "Read the graph slice JSON first — it contains the current canonical nodes for this chunk.\n"
        "Write JSONL directly to the required output path. Overwrite existing content.\n"
        "Each line must be one valid candidate operation object with no markdown fences.\n"
        "Use op_type upsert_node or upsert_frame_state. Include ALL existing fields from the graph slice node plus your enrichments.\n"
        "Focus on: composition detail, environment nuance, blocking, emotional gradients, duration hints, action summaries, background depth, visual flow.\n"
        + _id_rules_for_chunk(packet)
    )


def _reviewer_prefix(packet: AssignmentPacket, full_source_context_path: Path, candidate_ops_path: Path) -> str:
    return (
        "IMPORTANT EXECUTION OVERRIDE:\n"
        "This is the review wave for a standalone swarm build.\n"
        f"Project directory: {packet.payload['project_dir']}\n"
        f"Chunk source file: {packet.chunk.source_path}\n"
        f"Graph slice JSON: {packet.graph_slice_path}\n"
        f"Compatibility baseline JSON: {packet.compatibility_path}\n"
        f"Full source context JSON: {full_source_context_path}\n"
        f"Wave 1 candidate ops JSONL to review: {candidate_ops_path}\n"
        f"Required findings output path: {packet.expected_output_path}\n"
        "Write JSONL directly to the required findings output path. Overwrite existing content.\n"
        "Each line must be one valid review finding object with no markdown fences.\n"
        "Focus on duplicate entities, conflicting IDs, missing frame links, weak provenance, missing required fields, and unsupported claims.\n"
    )


def _governor_prefix(
    project_dir: Path,
    workspace: SwarmWorkspace,
    decision_path: Path,
    candidate_ops_wave: WaveName = WaveName.WAVE_1_INITIAL,
    findings_wave: WaveName | None = WaveName.WAVE_2_REVIEW,
) -> str:
    lines = [
        "IMPORTANT EXECUTION OVERRIDE:\n",
        "You are governing a standalone swarm graph build from source material.\n",
        f"Project directory: {project_dir}\n",
        f"Canonical graph path: {project_dir / 'graph' / 'narrative_graph.json'}\n",
        f"Compatibility baseline JSON: {workspace.compatibility_dir / 'baseline_contract.json'}\n",
        f"Full source context JSON: {workspace.source_context_dir / 'full_source_context.json'}\n",
        f"Candidate ops directory: {workspace.wave_dir(candidate_ops_wave, 'candidate_ops')}\n",
    ]
    if findings_wave is not None:
        lines.append(f"Findings directory: {workspace.wave_dir(findings_wave, 'findings')}\n")
    lines.extend([
        f"Required decision output path: {decision_path}\n",
        "Write JSONL directly to the required decision output path. Overwrite existing content.\n",
        "Emit decisions in safe application order: scenes, cast, locations, props, frames, dialogue, frame states, edges, graph patches.\n",
        "Prefer ACCEPT when an op is well-grounded and compatible. Use REWRITE only when you need to normalize IDs or fill missing required fields.\n",
        "Each line must be one valid merge decision object with no markdown fences.\n",
    ])
    return "".join(lines)


def _run_wave(project_dir: Path, wave: WaveName, model: str) -> dict[str, Any]:
    workspace = SwarmWorkspace(project_dir)
    assignment_files = workspace.list_json_files(workspace.wave_dir(wave, "assignments"))
    full_source_context_path = workspace.source_context_dir / "full_source_context.json"
    max_workers = min(DEFAULT_WAVE_PARALLELISM, max(1, len(assignment_files)))

    def _run_assignment(assignment_path: Path) -> dict[str, Any]:
        started = time.time()
        packet = AssignmentPacket.model_validate_json(assignment_path.read_text(encoding="utf-8"))
        expected_output_path = Path(packet.expected_output_path)
        expected_output_path.parent.mkdir(parents=True, exist_ok=True)

        if wave == WaveName.WAVE_1_INITIAL:
            prompt_prefix = _worker_prefix(packet, full_source_context_path)
        elif wave == WaveName.WAVE_2_REVIEW:
            candidate_ops_path = workspace.wave_dir(WaveName.WAVE_1_INITIAL, "candidate_ops") / f"{packet.chunk.chunk_id}.jsonl"
            prompt_prefix = _reviewer_prefix(packet, full_source_context_path, candidate_ops_path)
        elif wave == WaveName.WAVE_3_ENRICHMENT:
            prompt_prefix = _enricher_prefix(packet, full_source_context_path)
        else:
            raise ValueError(f"Unsupported wave runner: {wave}")

        prompt_path = APP_DIR / packet.prompt_template
        result = _run_claude_agent(
            agent_id=f"{wave.value}__{packet.chunk.chunk_id}",
            prompt_file=prompt_path,
            project_dir=project_dir,
            prompt_prefix=prompt_prefix,
            model=model,
        )
        _sanitize_jsonl_file(expected_output_path)

        duration_seconds = round(time.time() - started, 2)
        log_payload = {
            "assignment": packet.assignment_id,
            "chunk_id": packet.chunk.chunk_id,
            "wave": wave.value,
            "returncode": result.returncode,
            "duration_seconds": duration_seconds,
            "stdout": result.stdout[-4000:],
            "stderr": result.stderr[-4000:],
            "output_exists": expected_output_path.exists(),
            "output_size": expected_output_path.stat().st_size if expected_output_path.exists() else 0,
        }
        _write_agent_log(
            workspace.wave_dir(wave, "logs") / f"{packet.chunk.chunk_id}.json",
            log_payload,
        )
        return log_payload

    results: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_map = {
            executor.submit(_run_assignment, assignment_path): assignment_path
            for assignment_path in assignment_files
        }
        for future in as_completed(future_map):
            results.append(future.result())

    results.sort(key=lambda item: item.get("chunk_id", ""))

    return {
        "wave": wave.value,
        "assignments": len(assignment_files),
        "parallelism": max_workers,
        "outputs_present": sum(1 for item in results if item["output_exists"]),
        "nonzero_exit_count": sum(1 for item in results if item["returncode"] != 0),
        "details": results,
    }


def _run_governor(
    project_dir: Path,
    model: str,
    candidate_ops_wave: WaveName = WaveName.WAVE_1_INITIAL,
    findings_wave: WaveName | None = WaveName.WAVE_2_REVIEW,
    decision_wave: WaveName = WaveName.WAVE_2_REVIEW,
    decision_filename: str = "morpheus_governor.jsonl",
) -> dict[str, Any]:
    workspace = SwarmWorkspace(project_dir)
    decision_path = workspace.wave_dir(decision_wave, "decisions") / decision_filename
    decision_path.parent.mkdir(parents=True, exist_ok=True)
    prompt_prefix = _governor_prefix(
        project_dir, workspace, decision_path,
        candidate_ops_wave=candidate_ops_wave,
        findings_wave=findings_wave,
    )
    prompt_path = PROMPTS_DIR / "swarm" / "morpheus_governor.md"
    result = _run_claude_agent(
        agent_id="morpheus_governor",
        prompt_file=prompt_path,
        project_dir=project_dir,
        prompt_prefix=prompt_prefix,
        model=model,
    )
    _sanitize_jsonl_file(decision_path)
    _write_agent_log(
        workspace.governor_dir / "morpheus_governor_run.json",
        {
            "returncode": result.returncode,
            "stdout": result.stdout[-4000:],
            "stderr": result.stderr[-4000:],
            "decision_path": str(decision_path),
            "decision_exists": decision_path.exists(),
            "decision_size": decision_path.stat().st_size if decision_path.exists() else 0,
        },
    )
    decision_count = len(workspace.read_jsonl_models(decision_path, MergeDecision)) if decision_path.exists() else 0
    return {
        "decision_path": str(decision_path),
        "returncode": result.returncode,
        "decision_count": decision_count,
    }


def _rebuild_graph_slices(project_dir: Path, workspace: SwarmWorkspace) -> int:
    """Rebuild graph slices from the current canonical graph state.

    Called after Wave 1/2 apply so that Wave 3 enrichers see the updated graph.
    Returns the number of slices rebuilt.
    """
    chunks_path = workspace.partitions_dir / "chunks.json"
    if not chunks_path.exists():
        return 0
    chunks_data = workspace.read_json(chunks_path).get("chunks", [])
    chunks = [ChunkSpec.model_validate(item) for item in chunks_data]
    for chunk in chunks:
        build_graph_slice(project_dir, chunk, workspace)
    return len(chunks)


def run_standalone_phase_2(project_dir: str | Path, model: str = DEFAULT_MODEL) -> dict[str, Any]:
    project_dir = Path(project_dir)
    workspace = SwarmWorkspace(project_dir)
    workspace.ensure_dirs()

    graph_path = _ensure_graph(project_dir)
    full_source_context_path = _capture_full_source_context(project_dir, workspace)

    orchestrator = SwarmOrchestrator(project_dir)
    bootstrap = orchestrator.bootstrap()

    # --- Wave 1: Parallel extraction ---
    wave_1 = _run_wave(project_dir, WaveName.WAVE_1_INITIAL, model)

    # --- Wave 2: Parallel review ---
    prepare_wave_2 = orchestrator.prepare_wave(WaveName.WAVE_2_REVIEW)
    wave_2 = _run_wave(project_dir, WaveName.WAVE_2_REVIEW, model)

    # --- Governor round 1: Merge extraction + review ---
    governor_1 = _run_governor(
        project_dir, model,
        candidate_ops_wave=WaveName.WAVE_1_INITIAL,
        findings_wave=WaveName.WAVE_2_REVIEW,
        decision_wave=WaveName.WAVE_2_REVIEW,
        decision_filename="morpheus_governor.jsonl",
    )

    # --- Apply round 1 ---
    decision_paths_1 = workspace.list_jsonl_files(workspace.wave_dir(WaveName.WAVE_2_REVIEW, "decisions"))
    apply_summary_1 = apply_merge_decisions(project_dir, decision_paths_1)

    # --- Wave 3: Parallel enrichment (post-apply graph) ---
    slices_rebuilt = _rebuild_graph_slices(project_dir, workspace)
    prepare_wave_3 = orchestrator.prepare_wave(WaveName.WAVE_3_ENRICHMENT)
    wave_3 = _run_wave(project_dir, WaveName.WAVE_3_ENRICHMENT, model)

    # --- Governor round 2: Merge enrichment ops ---
    governor_2 = _run_governor(
        project_dir, model,
        candidate_ops_wave=WaveName.WAVE_3_ENRICHMENT,
        findings_wave=None,
        decision_wave=WaveName.WAVE_3_ENRICHMENT,
        decision_filename="morpheus_governor_enrichment.jsonl",
    )

    # --- Apply round 2 ---
    decision_paths_2 = workspace.list_jsonl_files(workspace.wave_dir(WaveName.WAVE_3_ENRICHMENT, "decisions"))
    apply_summary_2 = apply_merge_decisions(project_dir, decision_paths_2)

    # --- Seed domains, materialize, assemble prompts ---
    store = GraphStore(project_dir)
    graph = store.load()
    graph.seeded_domains["cast_identity"] = bool(graph.cast)
    graph.seeded_domains["locations"] = bool(graph.locations)
    graph.seeded_domains["props"] = bool(graph.props)
    graph.seeded_domains["scenes"] = bool(graph.scenes)
    graph.seeded_domains["frames"] = bool(graph.frames)
    graph.seeded_domains["dialogue"] = bool(graph.dialogue)
    store.save(graph)

    materialize_counts = materialize_all(graph, project_dir)
    prompt_counts = assemble_all_prompts(graph, project_dir)
    _finalize_phase_2_manifest(project_dir)

    review_files = workspace.list_jsonl_files(workspace.wave_dir(WaveName.WAVE_2_REVIEW, "findings"))
    review_count = sum(len(workspace.read_jsonl_models(path, ReviewFinding)) for path in review_files)

    return {
        "project_dir": str(project_dir),
        "graph_path": str(graph_path),
        "full_source_context_path": str(full_source_context_path),
        "bootstrap": bootstrap,
        "wave_1": wave_1,
        "prepare_wave_2": prepare_wave_2,
        "wave_2": wave_2,
        "governor_1": governor_1,
        "apply_summary_1": apply_summary_1,
        "slices_rebuilt": slices_rebuilt,
        "prepare_wave_3": prepare_wave_3,
        "wave_3": wave_3,
        "governor_2": governor_2,
        "apply_summary_2": apply_summary_2,
        "review_finding_count": review_count,
        "graph_counts": {
            "cast": len(graph.cast),
            "locations": len(graph.locations),
            "props": len(graph.props),
            "scenes": len(graph.scenes),
            "frames": len(graph.frames),
            "dialogue": len(graph.dialogue),
            "edges": len(graph.edges),
        },
        "materialize_counts": materialize_counts,
        "prompt_counts": prompt_counts,
    }
