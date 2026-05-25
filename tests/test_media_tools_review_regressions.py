from __future__ import annotations

import os
from pathlib import Path

os.environ["SCREENWIRE_LOG_DIR"] = str(Path.cwd() / ".test-artifacts/runtime/logs")
os.environ["SCREENWIRE_PROJECTS_ROOT"] = str(Path.cwd() / ".test-artifacts/runtime/projects")
os.environ["TMPDIR"] = str(Path.cwd() / ".test-artifacts/runtime/tmp")
os.environ["TMP"] = str(Path.cwd() / ".test-artifacts/runtime/tmp")
os.environ["TEMP"] = str(Path.cwd() / ".test-artifacts/runtime/tmp")

import pytest
from pydantic import ValidationError

from pipeline.agent.context._envelope import ContextSnapshot
from pipeline.agent.evaluators.visual_consistency_chunk import (
    evaluate_visual_consistency_chunk,
)
from pipeline.agent.operations.mass_edit.schema import FrameEditDirective, FrameIssue
from pipeline.agent.skills.media_tools._schema import MediaRef
from pipeline.agent.skills.media_tools.revert_media import (
    RevertMediaInput,
    run_revert_media,
)
from persistence.media_revisions import archive_head
from web.routes.media_tools import RevertFrameRequest


class FakeXAIClient:
    def __init__(self) -> None:
        self.image_paths: list[str] = []
        self.prompt = ""

    async def generate_json_with_images(self, **kwargs: object) -> dict[str, object]:
        self.image_paths = list(kwargs["image_paths"])  # type: ignore[arg-type]
        self.prompt = str(kwargs["prompt"])
        return {
            "chunk_index": 0,
            "frame_ids": ["f_001", "f_003"],
            "directives": [
                {
                    "frame_id": "f_001",
                    "needs_edit": True,
                    "issues": [
                        {
                            "kind": "visual_mismatch",
                            "description": "warmer light needed",
                        },
                    ],
                    "edit_prompt": "make the lighting warmer",
                    "reference_frame_ids": ["f_003"],
                },
                {"frame_id": "f_003", "needs_edit": False},
            ],
        }


def _media_snapshot(frame_id: str, image_path: Path | None) -> ContextSnapshot:
    return ContextSnapshot(
        kind="media_metadata",
        project_id="project-1",
        body={
            "frame_id": frame_id,
            "local_exists": image_path is not None,
            "local_abs_path": str(image_path) if image_path else "",
        },
    )


@pytest.mark.asyncio
async def test_visual_consistency_chunk_aligns_prompt_to_attached_images(tmp_path: Path) -> None:
    first = tmp_path / "f_001.png"
    third = tmp_path / "f_003.png"
    first.write_bytes(b"first")
    third.write_bytes(b"third")
    client = FakeXAIClient()

    result = await evaluate_visual_consistency_chunk(
        xai_client=client,  # type: ignore[arg-type]
        chunk_index=0,
        media_snapshots=[
            _media_snapshot("f_001", first),
            _media_snapshot("f_002", None),
            _media_snapshot("f_003", third),
        ],
        creative_brief=ContextSnapshot(
            kind="creative_brief",
            project_id="project-1",
            body={"title": "Test", "tone": "warm"},
        ),
    )

    assert client.image_paths == [str(first), str(third)]
    assert "['f_001', 'f_003']" in client.prompt
    assert "f_002" not in client.prompt
    assert result.inputs_ref["frame_ids"] == ["f_001", "f_002", "f_003"]
    assert result.inputs_ref["missing_frame_ids"] == ["f_002"]
    assert result.body["frame_ids"] == ["f_001", "f_002", "f_003"]
    assert result.body["directives"] == [
        FrameEditDirective(
            frame_id="f_001",
            needs_edit=True,
            issues=[
                FrameIssue(
                    kind="visual_mismatch",
                    description="warmer light needed",
                )
            ],
            edit_prompt="make the lighting warmer",
            reference_frame_ids=["f_003"],
        ).model_dump(),
        FrameEditDirective(frame_id="f_002", needs_edit=False).model_dump(),
        FrameEditDirective(frame_id="f_003", needs_edit=False).model_dump(),
    ]


def test_revert_request_accepts_only_one_step_swap() -> None:
    assert RevertMediaInput(
        media_ref=MediaRef(
            project_id="project-1",
            media_id="frame:f_001",
            kind="image",
            rel_path="frames/composed/f_001_gen.png",
        ),
        steps_back=1,
    ).steps_back == 1
    assert RevertFrameRequest(steps_back=1).steps_back == 1

    with pytest.raises(ValidationError):
        RevertMediaInput(
            media_ref=MediaRef(
                project_id="project-1",
                media_id="frame:f_001",
                kind="image",
                rel_path="frames/composed/f_001_gen.png",
            ),
            steps_back=2,
        )
    with pytest.raises(ValidationError):
        RevertFrameRequest(steps_back=2)


def test_one_step_revert_toggles_head_with_latest_revision(tmp_path: Path) -> None:
    head_rel_path = "frames/composed/f_001_gen.png"
    head_path = tmp_path / head_rel_path
    head_path.parent.mkdir(parents=True)
    head_path.write_text("original")
    archive_head(tmp_path, head_rel_path)
    head_path.write_text("edited")

    result = run_revert_media(
        inp=RevertMediaInput(
            media_ref=MediaRef(
                project_id="project-1",
                media_id="frame:f_001",
                kind="image",
                rel_path=head_rel_path,
            ),
        ),
        project_dir=tmp_path,
    )

    assert result.reverted is True
    assert result.revisions_remaining == 1
    assert head_path.read_text() == "original"
