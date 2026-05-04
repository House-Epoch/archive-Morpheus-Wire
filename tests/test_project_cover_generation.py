from __future__ import annotations

import json
import subprocess
from pathlib import Path

from PIL import Image

import run_pipeline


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
