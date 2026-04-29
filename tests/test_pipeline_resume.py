from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

import run_pipeline


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def test_detect_resume_phase_reruns_phase_5_when_manifest_complete_but_artifacts_incomplete(
    tmp_path: Path, monkeypatch
) -> None:
    _write_json(
        tmp_path / "project_manifest.json",
        {
            "phases": {
                "phase_0": {"status": "complete"},
                "phase_1": {"status": "complete"},
                "phase_2": {"status": "complete"},
                "phase_3": {"status": "complete"},
                "phase_4": {"status": "complete"},
                "phase_5": {"status": "complete"},
                "phase_6": {"status": "ready"},
            }
        },
    )

    monkeypatch.setattr(run_pipeline, "MANIFEST_PATH", tmp_path / "project_manifest.json")
    monkeypatch.setattr(run_pipeline, "PROJECT_DIR", tmp_path)
    monkeypatch.setattr(
        run_pipeline,
        "_phase_reuse_status",
        lambda phase_num, _project_dir: (False, ["Only 0/1 frames composed"]) if phase_num == 5 else (True, []),
    )

    assert run_pipeline.detect_resume_phase() == 5


def test_phase_5_frame_generation_does_not_advance_after_frame_generation_failures(monkeypatch) -> None:
    advanced: list[tuple[int, int, bool]] = []

    monkeypatch.setattr(run_pipeline, "_generate_final_frames", lambda _dry_run: (0, 0, 2))
    monkeypatch.setattr(run_pipeline, "emit_substage", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(run_pipeline, "log_header", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(run_pipeline, "log", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(run_pipeline, "log_ok", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(run_pipeline, "advance_phase", lambda *args: advanced.append(args))

    with pytest.raises(RuntimeError, match="not advancing to video generation"):
        run_pipeline.phase_5_frame_generation(True, {})

    assert advanced == []


def test_phase_6_video_generation_skips_existing_clips_before_refinement(tmp_path: Path, monkeypatch) -> None:
    _write_json(tmp_path / "project_manifest.json", {"frames": [{"frameId": "f_001"}]})
    image_path = tmp_path / "frames" / "composed" / "f_001_gen.png"
    image_path.parent.mkdir(parents=True, exist_ok=True)
    image_path.write_bytes(b"png")
    clip_path = tmp_path / "video" / "clips" / "f_001.mp4"
    clip_path.parent.mkdir(parents=True, exist_ok=True)
    clip_path.write_bytes(b"x" * 6000)
    prompt_path = tmp_path / "video" / "prompts" / "f_001_video.json"
    _write_json(
        prompt_path,
        {
            "frame_id": "f_001",
            "prompt": "graph prompt",
            "duration": 4,
            "input_image_path": "frames/composed/f_001_gen.png",
        },
    )

    calls: list[str] = []

    async def _fail_refine(*_args, **_kwargs):
        calls.append("refine")
        raise AssertionError("refine should be skipped when clip already exists")

    monkeypatch.setattr(run_pipeline, "PROJECT_DIR", tmp_path)
    monkeypatch.setattr(run_pipeline, "MANIFEST_PATH", tmp_path / "project_manifest.json")
    monkeypatch.setattr(run_pipeline, "collect_files_in", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(run_pipeline, "list_dir_files", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(run_pipeline, "save_phase_report", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(run_pipeline, "run_quality_gate", lambda *_args, **_kwargs: True)
    monkeypatch.setattr(run_pipeline, "advance_phase", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(
        run_pipeline,
        "_generate_video_clip",
        lambda *_args, **_kwargs: calls.append("generate") or SimpleNamespace(returncode=0),
    )
    monkeypatch.setenv("XAI_API_KEY", "present")
    monkeypatch.setattr("graph.frame_prompt_refiner.refine_video_prompt", _fail_refine)

    run_pipeline.phase_6_video_generation(False, {})

    assert calls == []
