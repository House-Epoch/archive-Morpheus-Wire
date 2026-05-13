"""Phase 5 final-frame worker helpers."""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

SENSITIVE_FRAME_TOKENS = (
    "vial",
    "dropper",
    "administers",
    "administering",
    "drops into",
    "open wide",
    "mouth open",
    "forced to open",
    "peer pressure",
    "drugged",
    "intimate coercion",
)


@dataclass(frozen=True)
class FinalFrameWorkerContext:
    project_dir: Path
    skills_dir: Path
    env: dict[str, str]
    stream_subprocess: Callable[..., Any]
    python_executable: str = sys.executable


def frame_prompt_requires_sensitive_context(prompt_data: dict[str, Any]) -> bool:
    parts = [
        str(prompt_data.get("prompt", "")),
        str(prompt_data.get("prompt_sheet_nodes_text", "")),
        str(prompt_data.get("negative_prompt", "")),
        str(prompt_data.get("beat_id", "")),
        str(prompt_data.get("scene_id", "")),
    ]
    haystack = " ".join(parts).lower()
    return any(token in haystack for token in SENSITIVE_FRAME_TOKENS)


def run_final_frame_worker(
    frame_id: str,
    prompt_data: dict[str, Any],
    out_rel: str,
    context: FinalFrameWorkerContext,
) -> dict[str, Any]:
    """Generate one final frame and return structured result data."""
    out_path = context.project_dir / out_rel
    reference_images = list(prompt_data.get("reference_images") or [])
    cmd = [
        context.python_executable,
        str(context.skills_dir / "sw_generate_frame"),
        "--prompt",
        prompt_data["prompt"],
        "--out",
        out_rel,
        "--size",
        prompt_data.get("size", "landscape_16_9"),
        "--frame-id",
        frame_id,
    ]
    if prompt_data.get("prompt_sheet_nodes_text"):
        cmd.extend(["--prompt-sheet-nodes-text", str(prompt_data.get("prompt_sheet_nodes_text") or "")])
    if reference_images:
        cmd.extend(["--ref-images", ",".join(reference_images)])
    if frame_prompt_requires_sensitive_context(prompt_data):
        cmd.append("--sensitive-context")

    result = context.stream_subprocess(
        cmd,
        cwd=context.project_dir,
        label=f"frame_{frame_id}",
        env=context.env,
    )
    stdout_text = result.stdout or ""
    stderr_text = result.stderr or ""

    if result.returncode != 0 and "failure_type: UPSTREAM_TRANSIENT" in stdout_text:
        retry_result = context.stream_subprocess(
            cmd,
            cwd=context.project_dir,
            label=f"frame_{frame_id}_retry",
            env=context.env,
        )
        result = retry_result
        stdout_text = retry_result.stdout or ""
        stderr_text = retry_result.stderr or ""

    return {
        "frame_id": frame_id,
        "out_rel": out_rel,
        "out_path": out_path,
        "reference_images": reference_images,
        "returncode": result.returncode,
        "stdout": stdout_text,
        "stderr": stderr_text,
    }
