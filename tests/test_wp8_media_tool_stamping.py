from __future__ import annotations

from pathlib import Path

from pipeline.agent.operations.mass_edit.commit import EditPair, commit_chunk_edits
from pipeline.storyatom.production_state import load_production_state
from tests.support.storyatom_project import make_project


def _commit_head(project: Path, head: str, replacement: str) -> None:
    head_path = project / head
    replacement_path = project / replacement
    head_path.parent.mkdir(parents=True, exist_ok=True)
    replacement_path.parent.mkdir(parents=True, exist_ok=True)
    head_path.write_bytes(b"old head")
    replacement_path.write_bytes(b"new head")
    outcome = commit_chunk_edits(
        project,
        [EditPair(head_rel_path=head, new_artifact_rel_path=replacement)],
    )
    assert outcome.failed_pairs == []


def test_media_tool_commits_stamp_image_and_video_heads(tmp_path: Path) -> None:
    project = make_project(tmp_path, frames=1)

    _commit_head(
        project,
        "frames/composed/frame_0001_gen.png",
        "frames/composed/frame_0001_edit.png",
    )
    _commit_head(
        project,
        "video/clips/frame_0001.mp4",
        "video/clips/frame_0001_extended.mp4",
    )

    artifacts = load_production_state(project)["artifacts"]
    assert artifacts["frame_0001"]["image_artifact_id"] == (
        "frames/composed/frame_0001_gen.png"
    )
    assert artifacts["frame_0001"]["source"] == "media_tools"
    assert artifacts["video_frame_0001"]["video_artifact_id"] == (
        "video/clips/frame_0001.mp4"
    )
    assert artifacts["video_frame_0001"]["frame_ids"] == ["frame_0001"]
    assert artifacts["video_frame_0001"]["source"] == "media_tools"
