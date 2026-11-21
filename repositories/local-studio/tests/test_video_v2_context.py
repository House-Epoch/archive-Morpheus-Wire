"""Rendered frame pixels are labelled read-only context for Story Atom Video v2."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from pipeline.storyatom import video_context


class _Registry:
    def __init__(self, records=None):
        self._records = records

    def iter_records(self):
        if self._records is not None:
            return self._records
        return [
            SimpleNamespace(
                kind="frame",
                package={
                    "frame_id": "frame_scene_0001_0002",
                    "container_id": "scene_0001",
                    "sequence": 20,
                },
            ),
            SimpleNamespace(
                kind="frame",
                package={
                    "frame_id": "frame_scene_0001_0001",
                    "container_id": "scene_0001",
                    "sequence": 10,
                },
            ),
        ]


def test_rendered_frame_manifest_preserves_canonical_ids_and_local_order(monkeypatch, tmp_path) -> None:
    project = tmp_path / "project"
    sandbox = project / "story_atom" / "project_id"
    renders = project / "frames"
    renders.mkdir(parents=True)
    first = renders / "one.png"
    second = renders / "two.png"
    first.write_bytes(b"one")
    second.write_bytes(b"two")

    state = {
        "artifacts": {
            "frame_scene_0001_0001": {"image_artifact_id": "frames/one.png", "status": "complete"},
            "frame_scene_0001_0002": {"image_artifact_id": "frames/two.png", "status": "complete"},
        }
    }

    monkeypatch.setattr(video_context.PackageRegistry, "load", classmethod(lambda cls, root, scope=None: _Registry()))
    monkeypatch.setattr(video_context, "load_production_state", lambda root: state)
    monkeypatch.setattr(video_context, "find_sandbox_dir", lambda root: sandbox)

    path = video_context.write_rendered_frame_context(project, scope="feature-length")
    assert path == sandbox / "video_context" / "rendered_frames.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["format"] == video_context.VIDEO_CONTEXT_FORMAT
    assert [row["frame_id"] for row in payload["frames"]] == [
        "frame_scene_0001_0001",
        "frame_scene_0001_0002",
    ]
    assert [row["order"] for row in payload["frames"]] == [1, 2]
    assert all(row["available"] for row in payload["frames"])
    assert payload["frames"][0]["artifact_path"] == str(first.resolve())
    assert payload["frames"][1]["artifact_path"] == str(second.resolve())
    assert payload["grids"] == []


def test_frame_owner_is_not_inferred_from_canonical_id_when_package_omits_container(monkeypatch, tmp_path) -> None:
    project = tmp_path / "project"
    sandbox = project / "story_atom" / "project_id"
    render = project / "frames" / "one.png"
    render.parent.mkdir(parents=True)
    render.write_bytes(b"one")
    records = [
        SimpleNamespace(
            kind="frame",
            package={
                "frame_id": "frame_scene_0042_0003",
                "container_id": "",
                "scene_id": "",
                "sequence": 55,
            },
        )
    ]
    state = {
        "artifacts": {
            "frame_scene_0042_0003": {"image_artifact_id": "frames/one.png", "status": "complete"},
        }
    }
    monkeypatch.setattr(video_context.PackageRegistry, "load", classmethod(lambda cls, root, scope=None: _Registry(records)))
    monkeypatch.setattr(video_context, "load_production_state", lambda root: state)
    monkeypatch.setattr(video_context, "find_sandbox_dir", lambda root: sandbox)

    path = video_context.write_rendered_frame_context(project, scope="feature-length")
    assert path is not None
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["frames"] == []


def test_stale_frame_file_is_reported_but_not_sent_as_current_pixel(monkeypatch, tmp_path) -> None:
    project = tmp_path / "project"
    sandbox = project / "story_atom" / "project_id"
    render = project / "frames" / "stale.png"
    render.parent.mkdir(parents=True)
    render.write_bytes(b"old")
    records = [
        SimpleNamespace(
            kind="frame",
            package={
                "frame_id": "frame_scene_0007_0001",
                "container_id": "scene_0007",
                "sequence": 1,
            },
        )
    ]
    state = {
        "artifacts": {
            "frame_scene_0007_0001": {"image_artifact_id": "frames/stale.png", "status": "stale"},
        }
    }
    monkeypatch.setattr(video_context.PackageRegistry, "load", classmethod(lambda cls, root, scope=None: _Registry(records)))
    monkeypatch.setattr(video_context, "load_production_state", lambda root: state)
    monkeypatch.setattr(video_context, "find_sandbox_dir", lambda root: sandbox)

    path = video_context.write_rendered_frame_context(project, scope="feature-length")
    assert path is not None
    payload = json.loads(path.read_text(encoding="utf-8"))
    row = payload["frames"][0]
    assert row["available"] is False
    assert row["artifact_path"] == ""
    assert row["mime"] == ""
    assert payload["grids"] == []


def _write_rgb(path, color):
    from PIL import Image

    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (32, 32), color).save(path)
    return path


def test_numbered_scene_grid_is_published_per_container(monkeypatch, tmp_path) -> None:
    project = tmp_path / "project"
    sandbox = project / "story_atom" / "project_id"
    first = _write_rgb(project / "frames" / "one.png", (10, 10, 10))
    second = _write_rgb(project / "frames" / "two.png", (20, 20, 20))
    state = {
        "artifacts": {
            "frame_scene_0001_0001": {"image_artifact_id": "frames/one.png", "status": "complete"},
            "frame_scene_0001_0002": {"image_artifact_id": "frames/two.png", "status": "complete"},
        }
    }
    monkeypatch.setattr(video_context.PackageRegistry, "load", classmethod(lambda cls, root, scope=None: _Registry()))
    monkeypatch.setattr(video_context, "load_production_state", lambda root: state)
    monkeypatch.setattr(video_context, "find_sandbox_dir", lambda root: sandbox)

    path = video_context.write_rendered_frame_context(project, scope="feature-length")
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert len(payload["grids"]) == 1
    grid = payload["grids"][0]
    assert grid["container_id"] == "scene_0001"
    assert [cell["frame_id"] for cell in grid["cells"]] == [
        "frame_scene_0001_0001",
        "frame_scene_0001_0002",
    ]
    assert Path(grid["artifact_path"]).is_file()
    storyboard_pdf = payload["storyboard_pdf"]
    assert storyboard_pdf["frame_count"] == 2
    assert storyboard_pdf["frame_ids"] == [
        "frame_scene_0001_0001",
        "frame_scene_0001_0002",
    ]
    pdf_path = Path(storyboard_pdf["artifact_path"])
    assert pdf_path.is_file()
    assert pdf_path.read_bytes().startswith(b"%PDF")
    assert first.is_file() and second.is_file()
