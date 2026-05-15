"""Phase 3 deterministic post-processing helpers."""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable


@dataclass(frozen=True)
class Phase3PostprocessingContext:
    app_dir: Path
    skills_dir: Path
    stream_subprocess: Callable[..., Any]
    run_project_report: Callable[[Path], None]
    reconcile_scene_cast_presence: Callable[[Path], None]
    read_manifest: Callable[[], dict[str, Any]]
    write_manifest: Callable[[dict[str, Any]], None]
    log: Callable[[str], None]
    log_ok: Callable[[str], None]
    log_warn: Callable[[str], None]
    python_executable: str = sys.executable


def run_phase_3_postprocessing(project_dir: Path, context: Phase3PostprocessingContext) -> None:
    """Assemble, materialize, and hard-gate video-direction validity."""
    context.log("Running deterministic prompt assembly + materialization...")

    assemble_result = context.stream_subprocess(
        [
            context.python_executable,
            str(context.skills_dir / "graph_assemble_prompts"),
            "--project-dir",
            str(project_dir),
        ],
        cwd=project_dir,
        label="graph_assemble_prompts",
    )
    if assemble_result.returncode != 0:
        raise RuntimeError("Phase 3 prompt assembly failed. Fix graph shot-packet data before proceeding.")

    context.run_project_report(project_dir)

    dialogue_result = context.stream_subprocess(
        [
            context.python_executable,
            str(context.skills_dir / "graph_validate_dialogue"),
            "--project-dir",
            str(project_dir),
        ],
        cwd=project_dir,
        label="graph_validate_dialogue",
    )
    if dialogue_result.returncode != 0:
        raise RuntimeError(
            "Phase 3 dialogue validation failed. Fix dialogue recovery, frame assignment, "
            "or creative-freedom tier compliance before proceeding."
        )

    prompt_pair_result = context.stream_subprocess(
        [
            context.python_executable,
            str(context.app_dir / "pipeline" / "graph" / "prompt_pair_validator.py"),
            "--project-dir",
            str(project_dir),
        ],
        cwd=project_dir,
        label="prompt_pair_validator",
    )
    if prompt_pair_result.returncode != 0:
        raise RuntimeError(
            "Phase 3 prompt consistency validation failed. Fix contradictory subject counts, "
            "dialogue metadata, or prompt continuity before proceeding."
        )

    context.reconcile_scene_cast_presence(project_dir)

    materialize_result = context.stream_subprocess(
        [
            context.python_executable,
            str(context.skills_dir / "graph_materialize"),
            "--project-dir",
            str(project_dir),
        ],
        cwd=project_dir,
        label="graph_materialize",
    )
    if materialize_result.returncode != 0:
        raise RuntimeError("Phase 3 materialization failed. Fix graph serialization issues before proceeding.")

    validate_result = context.stream_subprocess(
        [
            context.python_executable,
            str(context.skills_dir / "graph_validate_video_direction"),
            "--project-dir",
            str(project_dir),
        ],
        cwd=project_dir,
        label="graph_validate_video_direction",
    )
    if validate_result.returncode != 0:
        context.log_warn(
            "Phase 3 video-direction validator flagged issues — retrying with --fix "
            "to auto-cap durations and heal mechanical gaps before bouncing the operator."
        )
        fix_result = context.stream_subprocess(
            [
                context.python_executable,
                str(context.skills_dir / "graph_validate_video_direction"),
                "--project-dir",
                str(project_dir),
                "--fix",
            ],
            cwd=project_dir,
            label="graph_validate_video_direction --fix",
        )
        if fix_result.returncode == 0:
            context.log_ok("Phase 3 video-direction auto-fix resolved all flagged issues")
            try:
                manifest = context.read_manifest()
                auto_log = manifest.setdefault("autoResolved", [])
                auto_log.append(
                    {
                        "phase": 3,
                        "at": datetime.now(timezone.utc).isoformat(),
                        "kind": "video_direction_fix",
                        "skill": "graph_validate_video_direction",
                    }
                )
                context.write_manifest(manifest)
            except Exception:
                pass
            context.log_ok("Deterministic post-processing complete")
            return
        validate_result = fix_result
    if validate_result.returncode != 0:
        stdout_text = (validate_result.stdout or "").strip()
        stderr_text = (validate_result.stderr or "").strip()
        error_detail_lines: list[str] = []
        if stdout_text:
            in_errors_block = False
            for raw_line in stdout_text.splitlines():
                line = raw_line.rstrip()
                if line.startswith("ERRORS:"):
                    in_errors_block = True
                    continue
                if in_errors_block:
                    if not line or (not line.startswith("  -") and not line.startswith("\t")):
                        break
                    error_detail_lines.append(line.strip().lstrip("-").strip())
                    if len(error_detail_lines) >= 20:
                        error_detail_lines.append("... (truncated)")
                        break
        detail_suffix = ""
        if error_detail_lines:
            detail_suffix = " Validator reported: " + " | ".join(error_detail_lines)
        elif stderr_text:
            detail_suffix = " Validator stderr tail: " + stderr_text[-500:]
        raise RuntimeError(
            "Phase 3 video-direction validation failed. Fix missing composition/directing payloads "
            "or split overlong dialogue before proceeding to Phase 4."
            + detail_suffix
        )

    context.log_ok("Deterministic post-processing complete")


def reconcile_scene_cast_presence(project_dir: Path) -> None:
    """Fold actual visible-cast usage back into scene.cast_present after enrichment."""
    from pipeline.graph.api import build_shot_packet
    from pipeline.graph.store import GraphStore

    store = GraphStore(str(project_dir))
    graph = store.load()

    shot_packet_dir = project_dir / "frames" / "shot_packets"

    beat_cast_usage: dict[str, set[str]] = {
        beat_id: set(beat.cast_present or [])
        for beat_id, beat in graph.beats.items()
    }
    for frame_id in graph.frame_order:
        frame = graph.frames.get(frame_id)
        if frame is None or frame.beat_id not in graph.beats:
            continue
        visible_cast_ids: list[str] = []
        packet_path = shot_packet_dir / f"{frame_id}.json"
        if packet_path.exists():
            try:
                packet_data = json.loads(packet_path.read_text(encoding="utf-8"))
                raw_ids = packet_data.get("visible_cast_ids") or []
                if isinstance(raw_ids, list):
                    visible_cast_ids = [cast_id for cast_id in raw_ids if isinstance(cast_id, str)]
            except Exception:
                visible_cast_ids = []
        if not visible_cast_ids and not packet_path.exists():
            try:
                visible_cast_ids = build_shot_packet(graph, frame_id).visible_cast_ids or []
            except Exception:
                visible_cast_ids = []
        beat_cast_usage.setdefault(frame.beat_id, set()).update(
            cast_id for cast_id in visible_cast_ids if cast_id in graph.cast
        )

    changed = False
    for beat_id, cast_ids in beat_cast_usage.items():
        beat = graph.beats.get(beat_id)
        if beat is None:
            continue
        resolved = sorted(cast_ids)
        if resolved != list(beat.cast_present or []):
            beat.cast_present = resolved
            changed = True

    if changed:
        store.save(graph)
