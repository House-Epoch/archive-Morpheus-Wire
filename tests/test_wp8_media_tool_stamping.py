from __future__ import annotations

from pathlib import Path

import pytest

from pipeline.agent.operations.mass_edit import commit as commit_module
from pipeline.agent.operations.mass_edit.commit import EditPair, commit_chunk_edits
from pipeline.agent.operations.media_tools.revisions import sync_media_commit_to_cloud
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


def test_media_tool_commit_rolls_back_when_story_atom_stamp_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = make_project(tmp_path, frames=1)
    head_rel = "frames/composed/frame_0001_gen.png"
    replacement_rel = "frames/composed/frame_0001_edit.png"
    head = project / head_rel
    replacement = project / replacement_rel
    head.parent.mkdir(parents=True, exist_ok=True)
    head.write_bytes(b"old head")
    replacement.write_bytes(b"paid replacement")
    state_before = (project / "graph/production_state.json").read_bytes()

    monkeypatch.setattr(
        commit_module,
        "open_story_atom_graph",
        lambda _project: (_ for _ in ()).throw(RuntimeError("graph unavailable")),
    )

    outcome = commit_chunk_edits(
        project,
        [EditPair(head_rel_path=head_rel, new_artifact_rel_path=replacement_rel)],
    )

    assert outcome.committed_pairs == []
    assert "graph unavailable" in outcome.failed_pairs[0][1]
    assert head.read_bytes() == b"old head"
    assert replacement.read_bytes() == b"paid replacement"
    assert (project / "graph/production_state.json").read_bytes() == state_before


@pytest.mark.asyncio
async def test_media_commit_publishes_head_and_production_pointer(tmp_path: Path) -> None:
    project = make_project(tmp_path, frames=1)
    head_rel = "frames/composed/frame_0001_gen.png"
    replacement_rel = "frames/composed/frame_0001_edit.png"
    head = project / head_rel
    replacement = project / replacement_rel
    head.parent.mkdir(parents=True, exist_ok=True)
    head.write_bytes(b"old head")
    replacement.write_bytes(b"new head")
    outcome = commit_chunk_edits(
        project,
        [EditPair(head_rel_path=head_rel, new_artifact_rel_path=replacement_rel)],
    )

    class Persistence:
        def __init__(self) -> None:
            self.paths: list[str] = []

        async def ensure_asset_synced(self, _project, rel_path, *, local_path):
            self.paths.append(str(rel_path))
            assert local_path.is_file()
            return {"storage_object_path": str(rel_path)}

    persistence = Persistence()
    await sync_media_commit_to_cloud(
        project,
        outcome.committed_pairs,
        persistence=persistence,
    )

    assert persistence.paths == [head_rel, "graph/production_state.json"]
