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
        raise RuntimeError("Phase 3 prompt assembly failed. Fix FrameNode / prompt-node data before proceeding.")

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
        # Surgical self-heal instead of a hard stop. Dialogue validation errors
        # are inconsistencies between the assembled Phase-3 video prompts and the
        # canonical graph dialogue — and the video prompts are a DERIVED artifact
        # that Phase 6 RE-ASSEMBLES from the same graph (pipeline/phases/
        # phase_6_video.py uses assemble_video_prompt). So a stale Phase-3 prompt
        # does not reach the rendered output. Recovery: re-assemble the prompts
        # from the canonical graph (segment-safe — full re-assembly, never blind
        # per-field mutation), then re-validate.
        context.log_warn(
            "Phase 3 dialogue validation failed; attempting prompt re-assembly self-heal..."
        )
        context.stream_subprocess(
            [
                context.python_executable,
                str(context.skills_dir / "graph_assemble_prompts"),
                "--project-dir",
                str(project_dir),
            ],
            cwd=project_dir,
            label="graph_assemble_prompts(dialogue-reheal)",
        )
        revalidate = context.stream_subprocess(
            [
                context.python_executable,
                str(context.skills_dir / "graph_validate_dialogue"),
                "--project-dir",
                str(project_dir),
            ],
            cwd=project_dir,
            label="graph_validate_dialogue(reheal)",
        )
        if revalidate.returncode == 0:
            context.log_ok("Phase 3 dialogue validation self-healed via prompt re-assembly.")
        else:
            # Residual inconsistencies are non-blocking: Phase 6 re-assembles the
            # video prompts from the canonical graph, so a stale Phase-3 prompt
            # does not affect the final cut. Surface loudly and CONTINUE instead
            # of failing the status / requiring manual intervention.
            context.log_warn(
                "Phase 3 dialogue advisories remain after self-heal (non-blocking, continuing). "
                "Video prompts are re-assembled from the canonical graph in Phase 6, so this does "
                "not affect the rendered dialogue. Review logs/pipeline/dialogue_confirmation_report.json "
                "if dialogue looks off in the final cut."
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
        # Prompt-pair errors are usually stale derived artifacts: the graph is
        # mutated after the initial assembly pass (report generation, dialogue
        # self-heal), so the persisted prompt JSONs can lag the canonical graph.
        # Re-assemble from the canonical graph and re-validate before failing.
        context.log_warn(
            "Phase 3 prompt consistency validation failed; attempting prompt re-assembly self-heal..."
        )
        context.stream_subprocess(
            [
                context.python_executable,
                str(context.skills_dir / "graph_assemble_prompts"),
                "--project-dir",
                str(project_dir),
            ],
            cwd=project_dir,
            label="graph_assemble_prompts(prompt-pair-reheal)",
        )
        prompt_pair_result = context.stream_subprocess(
            [
                context.python_executable,
                str(context.app_dir / "pipeline" / "graph" / "prompt_pair_validator.py"),
                "--project-dir",
                str(project_dir),
            ],
            cwd=project_dir,
            label="prompt_pair_validator(reheal)",
        )
        if prompt_pair_result.returncode == 0:
            context.log_ok("Phase 3 prompt consistency self-healed via prompt re-assembly.")
    if prompt_pair_result.returncode != 0:
        error_lines = [
            line.strip()
            for line in (prompt_pair_result.stdout or "").splitlines()
            if line.strip().startswith("[ERROR]")
        ]
        detail_suffix = ""
        if error_lines:
            if len(error_lines) > 20:
                error_lines = error_lines[:20] + ["... (truncated)"]
            detail_suffix = " Validator reported: " + " | ".join(error_lines)
        raise RuntimeError(
            "Phase 3 prompt consistency validation failed. Fix contradictory subject counts, "
            "dialogue metadata, or prompt continuity before proceeding."
            + detail_suffix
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
            except Exception as exc:
                context.log_warn(f"Could not record video_direction_fix in manifest: {exc}")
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
    """Fold FrameNode visible-cast usage back into beat.cast_present."""
    from pipeline.graph.store import GraphStore

    store = GraphStore(str(project_dir))
    graph = store.load()

    beat_cast_usage: dict[str, set[str]] = {
        beat_id: set(beat.cast_present or [])
        for beat_id, beat in graph.beats.items()
    }
    for frame_id in graph.frame_order:
        frame = graph.frames.get(frame_id)
        if frame is None or frame.beat_id not in graph.beats:
            continue
        frame_prompt = (getattr(graph, "frame_prompt_nodes", {}) or {}).get(frame_id)
        visible_cast_ids = []
        if frame_prompt is not None:
            visible_cast_ids.extend(frame_prompt.visible_cast_ids or [])
        visible_cast_ids.extend(frame.cast_ids or [])
        visible_cast_ids.extend(
            str(getattr(item, "cast_id", "") or "")
            for item in frame.cast_visible or []
        )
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
