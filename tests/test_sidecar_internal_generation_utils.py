from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from web.sidecar_internal_generation import (
    InternalGenerationUtilityDependencies,
    refine_video_prompts,
    upload_to_replicate,
)


def _deps(
    project_dir: Path,
    *,
    upload_calls: list[Path] | None = None,
    refine_video_prompt=None,
    refine_all_video_prompts=None,
) -> InternalGenerationUtilityDependencies:
    async def upload(path: Path) -> str:
        if upload_calls is not None:
            upload_calls.append(path)
        return f"replicate://{path.name}"

    return InternalGenerationUtilityDependencies(
        project_dir=lambda: project_dir,
        upload_to_replicate=upload,
        refine_video_prompt=refine_video_prompt,
        refine_all_video_prompts=refine_all_video_prompts,
    )


@pytest.mark.asyncio
async def test_upload_to_replicate_resolves_relative_project_path(tmp_path: Path) -> None:
    calls: list[Path] = []

    result = await upload_to_replicate(
        SimpleNamespace(file_path="frames/f_001.png"),
        deps=_deps(tmp_path, upload_calls=calls),
    )

    assert calls == [tmp_path / "frames/f_001.png"]
    assert result == {"url": "replicate://f_001.png"}


@pytest.mark.asyncio
async def test_upload_to_replicate_preserves_absolute_path(tmp_path: Path) -> None:
    calls: list[Path] = []
    source = tmp_path / "source.png"

    result = await upload_to_replicate(
        SimpleNamespace(file_path=str(source)),
        deps=_deps(tmp_path / "project", upload_calls=calls),
    )

    assert calls == [source]
    assert result == {"url": "replicate://source.png"}


@pytest.mark.asyncio
async def test_refine_video_prompts_refines_requested_frames(tmp_path: Path) -> None:
    prompt_dir = tmp_path / "video" / "prompts"
    prompt_dir.mkdir(parents=True)
    (prompt_dir / "f_001_video.json").write_text(json.dumps({"prompt": "one"}), encoding="utf-8")
    (prompt_dir / "f_002_video.json").write_text(
        json.dumps({"prompt": "two", "refined_by": "grok-vision"}),
        encoding="utf-8",
    )
    (prompt_dir / "f_003_video.json").write_text(json.dumps({"prompt": "three"}), encoding="utf-8")
    refined_inputs: list[dict[str, Any]] = []

    async def refine_one(data: dict[str, Any], project_dir: Path) -> dict[str, Any]:
        assert project_dir == tmp_path
        refined_inputs.append(data)
        if data["prompt"] == "three":
            return {"prompt": "three", "refined_by": "grok-vision-failed"}
        return {"prompt": data["prompt"], "refined_by": "grok-vision"}

    result = await refine_video_prompts(
        SimpleNamespace(frame_ids=["f_001", "f_002", "missing", "f_003"], concurrency=3),
        deps=_deps(tmp_path, refine_video_prompt=refine_one, refine_all_video_prompts=None),
    )

    assert result == {"refined": 1, "skipped": 2, "failed": 1}
    assert refined_inputs == [{"prompt": "one"}, {"prompt": "three"}]
    assert json.loads((prompt_dir / "f_001_video.json").read_text(encoding="utf-8"))["refined_by"] == "grok-vision"
    assert json.loads((prompt_dir / "f_003_video.json").read_text(encoding="utf-8"))["refined_by"] == "grok-vision-failed"


@pytest.mark.asyncio
async def test_refine_video_prompts_delegates_full_run(tmp_path: Path) -> None:
    calls: list[dict[str, Any]] = []

    async def refine_all(project_dir: Path, *, concurrency: int) -> dict[str, int]:
        calls.append({"project_dir": project_dir, "concurrency": concurrency})
        return {"refined": 2}

    result = await refine_video_prompts(
        SimpleNamespace(frame_ids=None, concurrency=7),
        deps=_deps(tmp_path, refine_video_prompt=None, refine_all_video_prompts=refine_all),
    )

    assert calls == [{"project_dir": tmp_path, "concurrency": 7}]
    assert result == {"refined": 2}
