"""Internal generation bridge helpers for the sidecar app."""
from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class InternalGenerationUtilityDependencies:
    project_dir: Callable[[], Path]
    upload_to_replicate: Callable[[Path], Awaitable[str]]
    refine_video_prompt: Callable[[dict[str, Any], Path], Awaitable[dict[str, Any]]] | None = None
    refine_all_video_prompts: Callable[..., Awaitable[Any]] | None = None


async def upload_to_replicate(req: Any, *, deps: InternalGenerationUtilityDependencies) -> dict[str, str]:
    file_path = Path(req.file_path)
    if not file_path.is_absolute():
        file_path = deps.project_dir() / file_path
    url = await deps.upload_to_replicate(file_path)
    return {"url": url}


async def refine_video_prompts(req: Any, *, deps: InternalGenerationUtilityDependencies) -> dict[str, int] | Any:
    project_dir = deps.project_dir()
    frame_ids = list(req.frame_ids or [])
    if not frame_ids:
        refine_all_video_prompts_fn = deps.refine_all_video_prompts
        if refine_all_video_prompts_fn is None:
            from pipeline.graph.prompt_assembler.refiner import refine_all_video_prompts

            refine_all_video_prompts_fn = refine_all_video_prompts
        return await refine_all_video_prompts_fn(
            project_dir,
            concurrency=req.concurrency,
        )

    refine_video_prompt_fn = deps.refine_video_prompt
    if refine_video_prompt_fn is None:
        from pipeline.graph.prompt_assembler.refiner import refine_video_prompt

        refine_video_prompt_fn = refine_video_prompt

    prompt_dir = project_dir / "video" / "prompts"
    results = {"refined": 0, "skipped": 0, "failed": 0}
    for frame_id in frame_ids:
        prompt_path = prompt_dir / f"{frame_id}_video.json"
        if not prompt_path.exists():
            results["skipped"] += 1
            continue

        data = json.loads(prompt_path.read_text(encoding="utf-8"))
        if data.get("refined_by") == "grok-vision":
            results["skipped"] += 1
            continue

        refined = await refine_video_prompt_fn(data, project_dir)
        prompt_path.write_text(
            json.dumps(refined, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        refined_by = str(refined.get("refined_by") or "")
        if refined_by == "grok-vision":
            results["refined"] += 1
        elif "failed" in refined_by:
            results["failed"] += 1
        else:
            results["skipped"] += 1
    return results
