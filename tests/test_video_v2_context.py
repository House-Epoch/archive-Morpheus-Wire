"""Rendered frame pixels are labelled read-only context for Story Atom Video v2."""
from __future__ import annotations

import json
from types import SimpleNamespace

from pipeline.storyatom import video_context


class _Registry:
    def iter_records(self):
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
            "frame_scene_0001_0001": {"image_artifact_id": "frames/one.png"},
            "frame_scene_0001_0002": {"image_artifact_id": "frames/two.png"},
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
