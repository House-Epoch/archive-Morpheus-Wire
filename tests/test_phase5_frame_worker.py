from __future__ import annotations

from types import SimpleNamespace

from pipeline.phase5_frame_worker import (
    FinalFrameWorkerContext,
    frame_prompt_requires_sensitive_context,
    run_final_frame_worker,
)


def test_frame_prompt_requires_sensitive_context_detects_prompt_tokens() -> None:
    assert frame_prompt_requires_sensitive_context({"prompt": "A vial rests on the table"})
    assert frame_prompt_requires_sensitive_context({"prompt_sheet_nodes_text": "peer pressure beat"})
    assert not frame_prompt_requires_sensitive_context({"prompt": "A calm wide shot"})


def test_run_final_frame_worker_builds_command_and_retries_transient_failure(tmp_path) -> None:
    calls: list[dict] = []

    def stream_subprocess(cmd, *, cwd, label, env):
        calls.append({"cmd": cmd, "cwd": cwd, "label": label, "env": env})
        if len(calls) == 1:
            return SimpleNamespace(returncode=1, stdout="failure_type: UPSTREAM_TRANSIENT", stderr="")
        return SimpleNamespace(returncode=0, stdout="ok", stderr="")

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

    assert [call["label"] for call in calls] == ["frame_f_001", "frame_f_001_retry"]
    assert calls[0]["cmd"] == [
        "python",
        str(tmp_path / "skills" / "sw_generate_frame"),
        "--prompt",
        "A vial rests beside the hero",
        "--out",
        "frames/f_001.png",
        "--size",
        "portrait_9_16",
        "--frame-id",
        "f_001",
        "--prompt-sheet-nodes-text",
        "sheet text",
        "--ref-images",
        "cast/a.png,locations/b.png",
        "--sensitive-context",
    ]
    assert result["returncode"] == 0
    assert result["stdout"] == "ok"
    assert result["out_path"] == tmp_path / "frames" / "f_001.png"
    assert result["reference_images"] == ["cast/a.png", "locations/b.png"]
