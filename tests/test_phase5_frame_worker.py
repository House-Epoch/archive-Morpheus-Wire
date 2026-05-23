from __future__ import annotations

from types import SimpleNamespace

import pytest

import pipeline.phase5_frame_worker as phase5_frame_worker
from pipeline.frame_compose import FrameComposeError, FrameComposeResult
from pipeline.phase5_frame_worker import (
    FinalFrameWorkerContext,
    frame_prompt_requires_sensitive_context,
    run_final_frame_worker,
)


def test_frame_prompt_requires_sensitive_context_detects_prompt_tokens() -> None:
    assert frame_prompt_requires_sensitive_context({"prompt": "A vial rests on the table"})
    assert frame_prompt_requires_sensitive_context({"prompt_sheet_nodes_text": "peer pressure beat"})
    assert not frame_prompt_requires_sensitive_context({"prompt": "A calm wide shot"})


def test_run_final_frame_worker_retries_transient_compose_failure(
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    compose_calls: list[dict] = []
    subprocess_calls: list[dict] = []

    def stream_subprocess(cmd, *, cwd, label, env):
        subprocess_calls.append({"cmd": cmd, "cwd": cwd, "label": label, "env": env})
        return SimpleNamespace(returncode=0, stdout="unused", stderr="")

    def compose_frame(**kwargs):
        compose_calls.append(kwargs)
        if len(compose_calls) == 1:
            raise FrameComposeError(
                error_type="UPSTREAM_TRANSIENT",
                frame_id=kwargs["frame_id"],
                detail="sidecar transient",
                is_retryable=True,
            )
        out_rel = kwargs["out_rel"]
        return FrameComposeResult(
            frame_id=kwargs["frame_id"],
            out_rel=out_rel,
            out_path=tmp_path / out_rel,
            reference_images_resolved=["cast/a.png", "locations/b.png"],
            reference_images_soft_missing=[],
            model_used="model-test",
            seed=None,
            downshifted=False,
            duration_ms=12,
        )

    monkeypatch.setattr(phase5_frame_worker, "compose_frame", compose_frame)

    context = FinalFrameWorkerContext(
        project_dir=tmp_path,
        skills_dir=tmp_path / "skills",
        env={"PROJECT_DIR": str(tmp_path), "SKILLS_DIR": str(tmp_path / "skills")},
        stream_subprocess=stream_subprocess,
        python_executable="python",
    )

    result = run_final_frame_worker(
        "f_001",
        {
            "prompt": "A vial rests beside the hero",
            "out_path": "frames/f_001.png",
            "size": "portrait_9_16",
            "reference_images": ["cast/a.png", "locations/b.png"],
            "prompt_sheet_nodes_text": "sheet text",
        },
        "frames/f_001.png",
        context,
    )

    assert len(compose_calls) == 2
    assert subprocess_calls == []
    assert result["returncode"] == 0
    assert result["stdout"] == ""
    assert result["out_path"] == tmp_path / "frames" / "f_001.png"
    assert result["reference_images"] == ["cast/a.png", "locations/b.png"]
