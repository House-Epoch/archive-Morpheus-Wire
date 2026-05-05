from __future__ import annotations

import json
import subprocess
from pathlib import Path

from PIL import Image

import run_pipeline
import workspace_api


def _cover_summary() -> dict:
    return {
        "projectName": "Power Rangers Rise Of",
        "tagline": "A city under pressure answers the signal.",
        "summary": (
            "Teen heroes discover a threat moving through their city and have "
            "to align their identities before the first battle breaks open."
        ),
        "topEntities": [
            {"name": "Zane", "entityType": "cast", "frameCount": 8, "description": "red ranger lead"},
            {"name": "Reporter 1", "entityType": "cast", "frameCount": 2, "description": "newsroom witness"},
        ],
    }


def test_project_cover_failure_writes_fallback_png_and_meta(tmp_path: Path, monkeypatch) -> None:
    def fake_stream_subprocess(cmd, cwd=None, env=None, timeout=None, label="process", **kwargs):
        assert "--size" in cmd
        assert cmd[cmd.index("--size") + 1] == "portrait_3_4"
        assert timeout == 900
        return subprocess.CompletedProcess(cmd, returncode=1, stdout="server unavailable", stderr="")

    monkeypatch.setattr(run_pipeline, "_build_project_cover_summary", lambda project_dir: _cover_summary())
    monkeypatch.setattr(run_pipeline, "_stream_subprocess", fake_stream_subprocess)

    run_pipeline._generate_project_cover_art(tmp_path, dry_run=False)

    cover_path = tmp_path / "reports" / "project_cover.png"
    meta_path = tmp_path / "reports" / "project_cover_meta.json"

    assert cover_path.exists()
    assert cover_path.stat().st_size >= run_pipeline.MIN_VALID_SIZE
    with Image.open(cover_path) as image:
        assert image.format == "PNG"
        assert image.size == (1536, 2048)

    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    assert meta["imagePath"] == "reports/project_cover.png"
    assert meta["generationStatus"] == "fallback"
    assert meta["model"] == "local/fallback-poster"
    assert "server unavailable" in meta["generationError"]


def test_project_cover_timeout_writes_fallback_instead_of_bubbling(tmp_path: Path, monkeypatch) -> None:
    def fake_stream_subprocess(cmd, cwd=None, env=None, timeout=None, label="process", **kwargs):
        raise subprocess.TimeoutExpired(cmd, timeout)

    monkeypatch.setattr(run_pipeline, "_build_project_cover_summary", lambda project_dir: _cover_summary())
    monkeypatch.setattr(run_pipeline, "_stream_subprocess", fake_stream_subprocess)

    run_pipeline._generate_project_cover_art(tmp_path, dry_run=False)

    meta = json.loads((tmp_path / "reports" / "project_cover_meta.json").read_text(encoding="utf-8"))
    assert (tmp_path / meta["imagePath"]).exists()
    assert meta["generationStatus"] == "fallback"
    assert "timed out" in meta["generationError"]


def test_project_cover_meta_stamps_manifest_for_cloud_scaffold(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / "project_manifest.json").write_text(json.dumps({"projectName": "Cloud Cover"}), encoding="utf-8")

    def fake_stream_subprocess(cmd, cwd=None, env=None, timeout=None, label="process", **kwargs):
        return subprocess.CompletedProcess(cmd, returncode=1, stdout="server unavailable", stderr="")

    monkeypatch.setattr(run_pipeline, "_build_project_cover_summary", lambda project_dir: _cover_summary())
    monkeypatch.setattr(run_pipeline, "_stream_subprocess", fake_stream_subprocess)

    run_pipeline._generate_project_cover_art(tmp_path, dry_run=False)

    manifest = json.loads((tmp_path / "project_manifest.json").read_text(encoding="utf-8"))
    cover = manifest["project"]["cover"]
    assert cover["imagePath"] == "reports/project_cover.png"
    assert cover["summaryPath"] == "reports/project_cover_summary.md"
    assert cover["metaPath"] == "reports/project_cover_meta.json"
    assert manifest["project"]["coverImagePath"] == "reports/project_cover.png"


def test_workspace_exposes_cloud_cover_url_after_reference_phase(tmp_path: Path) -> None:
    project_dir = tmp_path / "cloud_cover_project"
    project_dir.mkdir()
    manifest = {
        "projectName": "Cloud Cover Project",
        "phases": {
            "phase_0": {"completedAt": "2026-05-05T00:00:00+00:00"},
            "phase_4": {"status": "complete"},
        },
    }

    summary = workspace_api._build_project_summary(
        project_dir.name,
        project_dir,
        manifest,
        {},
        completion_state={4: True},
    )
    stats = workspace_api._artifact_stats(project_dir, {}, manifest)

    assert summary["coverImageUrl"] == f"/api/projects/{project_dir.name}/file/reports/project_cover.png"
    assert stats["projectCoverPresent"] is True


def test_workspace_counts_cloud_prompt_artifacts_after_phase_three(tmp_path: Path) -> None:
    project_dir = tmp_path / "cloud_prompt_project"
    project_dir.mkdir()
    manifest = {
        "phases": {"phase_3": {"status": "complete"}},
        "frames": [{"frameId": "f_001"}, {"frameId": "f_002"}],
    }

    stats = workspace_api._artifact_stats(project_dir, {}, manifest)

    assert stats["frameCount"] == 2
    assert stats["imagePromptCount"] == 2
    assert stats["videoPromptCount"] == 2
