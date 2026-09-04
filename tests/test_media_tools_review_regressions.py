from __future__ import annotations

import os
from pathlib import Path
from typing import Any

os.environ["MORPHEUSWIRE_LOG_DIR"] = str(Path.cwd() / ".test-artifacts/runtime/logs")
os.environ["MORPHEUSWIRE_PROJECTS_ROOT"] = str(Path.cwd() / ".test-artifacts/runtime/projects")
os.environ["TMPDIR"] = str(Path.cwd() / ".test-artifacts/runtime/tmp")
os.environ["TMP"] = str(Path.cwd() / ".test-artifacts/runtime/tmp")
os.environ["TEMP"] = str(Path.cwd() / ".test-artifacts/runtime/tmp")

import pytest
from fastapi import HTTPException
from PIL import Image
from pydantic import ValidationError

import pipeline.agent.operations.mass_edit.commit as commit_module
from pipeline.agent.context._envelope import ContextSnapshot
from pipeline.agent.evaluators.visual_consistency_chunk import (
    evaluate_visual_consistency_chunk,
)
from pipeline.agent.operations.mass_edit.commit import (
    EditPair,
    commit_chunk_edits,
)
from pipeline.agent.operations.mass_edit.operation import _resolve_chunk_media_refs
from pipeline.agent.operations.media_tools.revisions import ensure_media_head_local
from pipeline.agent.operations.mass_edit.schema import FrameEditDirective, FrameIssue
from pipeline.agent.skills.media_tools._schema import MediaRef
from pipeline.agent.skills.media_tools.add_frame import AddFrameInput, run_add_frame
from pipeline.agent.skills.media_tools.edit_media import EditMediaInput, run_edit_media
from pipeline.agent.skills.media_tools.regenerate_media import (
    RegenerateMediaInput,
    run_regenerate_media,
)
from pipeline.agent.skills.media_tools.revert_media import (
    RevertMediaInput,
    run_revert_media,
)
from pipeline.agent.skills.media_tools.transition_clips import TransitionClipsInput
from persistence.media_revisions import archive_head
from web.routes import media_tools as media_tools_routes
from web.routes.media_tools import RevertFrameRequest, TransitionClipsRequest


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


class FakeAssetsPersistence:
    def __init__(self, remote_bytes: dict[str, bytes] | None = None) -> None:
        self.remote_bytes = remote_bytes or {}
        self.synced: list[tuple[Path, str, Path | None]] = []

    async def mirror_remote_asset_to_cache(self, project_dir: Path, rel_path: str) -> Path:
        content = self.remote_bytes.get(rel_path)
        if content is None:
            raise FileNotFoundError(rel_path)
        target = project_dir / ".cache" / "supabase_mirror" / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        return target

    async def ensure_asset_synced(
        self,
        project_dir: Path,
        rel_path: str,
        *,
        local_path: Path | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        self.synced.append((project_dir, rel_path, local_path))
        return {"logical_path": rel_path}

    async def get_asset_by_rel_path(self, project_id: str, rel_path: str) -> dict[str, Any] | None:
        if rel_path not in self.remote_bytes:
            return None
        return {
            "id": f"asset:{project_id}:{rel_path}",
            "storage_bucket": "test-bucket",
            "storage_object_path": f"{project_id}/{rel_path}",
            "checksum_sha256": "test-checksum",
        }


class CapturingMediaToolResponse:
    def __init__(self, output_path: Path) -> None:
        self.output_path = output_path

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict[str, Any]:
        return {
            "path": str(self.output_path),
            "prediction_id": "pred-1",
            "model": "test-model",
        }


class CapturingMediaToolClient:
    def __init__(self, output_path: Path) -> None:
        self.output_path = output_path
        self.posts: list[tuple[str, dict[str, Any]]] = []

    async def post(self, url: str, json: dict[str, Any],
                   headers: dict[str, Any] | None = None) -> CapturingMediaToolResponse:
        self.posts.append((url, json))
        return CapturingMediaToolResponse(self.output_path)


def test_reference_asset_boundary_allows_only_non_base_cast_state_assets() -> None:
    assert media_tools_routes._is_reference_asset_rel_path("cast/variants/cast_nova_rain.png")
    assert media_tools_routes._is_reference_asset_rel_path("cast/states/cast_nova_alert.webp")
    assert not media_tools_routes._is_reference_asset_rel_path("cast/variants/cast_nova_base.png")
    assert not media_tools_routes._is_reference_asset_rel_path("cast/composites/cast_nova_rain.png")

    with pytest.raises(HTTPException):
        media_tools_routes._normalize_reference_rel_path("cast/composites/cast_nova_rain.png")


def test_replacement_media_size_comes_from_current_head_dimensions(tmp_path: Path) -> None:
    landscape = tmp_path / "f_landscape.png"
    portrait = tmp_path / "f_portrait.png"
    square = tmp_path / "f_square.png"
    Image.new("RGB", (160, 90), (20, 40, 60)).save(landscape, format="PNG")
    Image.new("RGB", (96, 128), (20, 40, 60)).save(portrait, format="PNG")
    Image.new("RGB", (96, 96), (20, 40, 60)).save(square, format="PNG")

    assert media_tools_routes._media_size_for_image_path(landscape) == "landscape_16_9"
    assert media_tools_routes._media_size_for_image_path(portrait) == "portrait_3_4"
    assert media_tools_routes._media_size_for_image_path(square) == "square"


def test_frame_mutation_response_includes_versioned_head_url(tmp_path: Path) -> None:
    head_rel = "frames/composed/f_001_gen.png"
    head = tmp_path / head_rel
    head.parent.mkdir(parents=True)
    head.write_bytes(b"new-head")

    payload = media_tools_routes._frame_mutation_response(
        project_dir=tmp_path,
        frame_id="f_001",
        head_rel=head_rel,
        artifact_id="artifact-1",
        prediction_id="pred-1",
        model="google/nano-banana-2",
        manifest_commit_id="commit-1",
    )

    assert payload["image_url"].startswith(f"/api/projects/{tmp_path.name}/file/{head_rel}?v=")
    assert payload["thumbnail_url"] == payload["image_url"]


@pytest.mark.asyncio
async def test_edit_media_uses_current_frame_as_source_without_duplicate_reference(tmp_path: Path) -> None:
    head_rel = "frames/composed/f_001_gen.png"
    ref_rel = "cast/variants/cast_nova_rain.png"
    head = tmp_path / head_rel
    ref = tmp_path / ref_rel
    head.parent.mkdir(parents=True)
    ref.parent.mkdir(parents=True)
    head.write_bytes(b"head")
    ref.write_bytes(b"ref")
    client = CapturingMediaToolClient(tmp_path / "frames/composed/f_001_gen_edit.png")

    await run_edit_media(
        inp=EditMediaInput(
            media_ref=MediaRef(project_id="project-1", media_id="frame:f_001", kind="image", rel_path=head_rel),
            user_prompt="surface edit",
            reference_media_refs=[
                MediaRef(project_id="project-1", media_id="reference:head", kind="image", rel_path=head_rel),
                MediaRef(project_id="project-1", media_id="reference:cast", kind="image", rel_path=ref_rel),
            ],
        ),
        project_dir=tmp_path,
        sidecar_url="http://sidecar",
        http_client=client,  # type: ignore[arg-type]
    )

    assert client.posts[0][0] == "http://sidecar/internal/edit-image"
    body = client.posts[0][1]
    assert body["input_path"] == str(head)
    assert body["reference_images"] == [str(ref)]


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_reference_kind", ["absolute", "traversal", "cross-project"])
async def test_edit_media_rejects_reference_path_escape_before_sidecar_request(
    tmp_path: Path,
    bad_reference_kind: str,
) -> None:
    project_dir = tmp_path / "project-a"
    head_rel = "frames/composed/f_001_gen.png"
    head = project_dir / head_rel
    head.parent.mkdir(parents=True)
    head.write_bytes(b"head")
    outside = tmp_path / "secret.png"
    outside.write_bytes(b"secret")
    sibling = tmp_path / "project-b" / "secret.png"
    sibling.parent.mkdir()
    sibling.write_bytes(b"other-project-secret")
    bad_reference = {
        "absolute": str(outside.resolve()),
        "traversal": "cast/variants/../../../secret.png",
        "cross-project": "../project-b/secret.png",
    }[bad_reference_kind]
    client = CapturingMediaToolClient(project_dir / "frames/composed/f_001_gen_edit.png")

    with pytest.raises(ValueError, match="media path"):
        await run_edit_media(
            inp=EditMediaInput(
                media_ref=MediaRef(
                    project_id="project-a",
                    media_id="frame:f_001",
                    kind="image",
                    rel_path=head_rel,
                ),
                user_prompt="surface edit",
                reference_media_refs=[
                    MediaRef(
                        project_id="project-a",
                        media_id="reference:untrusted",
                        kind="image",
                        rel_path=bad_reference,
                    )
                ],
            ),
            project_dir=project_dir,
            sidecar_url="http://sidecar",
            http_client=client,  # type: ignore[arg-type]
        )

    assert client.posts == []


@pytest.mark.asyncio
async def test_edit_media_rejects_symlink_reference_escape_before_sidecar_request(
    tmp_path: Path,
) -> None:
    project_dir = tmp_path / "project-a"
    head_rel = "frames/composed/f_001_gen.png"
    head = project_dir / head_rel
    head.parent.mkdir(parents=True)
    head.write_bytes(b"head")
    outside = tmp_path / "secret.png"
    outside.write_bytes(b"secret")
    link = project_dir / "cast" / "variants" / "linked.png"
    link.parent.mkdir(parents=True)
    try:
        link.symlink_to(outside)
    except OSError as exc:
        pytest.skip(f"symlinks unavailable: {exc}")
    client = CapturingMediaToolClient(project_dir / "frames/composed/f_001_gen_edit.png")

    with pytest.raises(ValueError, match="escapes project sandbox"):
        await run_edit_media(
            inp=EditMediaInput(
                media_ref=MediaRef(
                    project_id="project-a",
                    media_id="frame:f_001",
                    kind="image",
                    rel_path=head_rel,
                ),
                user_prompt="surface edit",
                reference_media_refs=[
                    MediaRef(
                        project_id="project-a",
                        media_id="reference:untrusted",
                        kind="image",
                        rel_path="cast/variants/linked.png",
                    )
                ],
            ),
            project_dir=project_dir,
            sidecar_url="http://sidecar",
            http_client=client,  # type: ignore[arg-type]
        )

    assert client.posts == []


@pytest.mark.asyncio
async def test_regenerate_media_sends_current_frame_then_chosen_assets(tmp_path: Path) -> None:
    head_rel = "frames/composed/f_001_gen.png"
    ref_rel = "cast/variants/cast_nova_rain.png"
    head = tmp_path / head_rel
    ref = tmp_path / ref_rel
    head.parent.mkdir(parents=True)
    ref.parent.mkdir(parents=True)
    head.write_bytes(b"head")
    ref.write_bytes(b"ref")
    client = CapturingMediaToolClient(tmp_path / "frames/composed/f_001_gen_regen.png")

    await run_regenerate_media(
        inp=RegenerateMediaInput(
            media_ref=MediaRef(project_id="project-1", media_id="frame:f_001", kind="image", rel_path=head_rel),
            prompt="surface regenerate",
            reference_media_refs=[
                MediaRef(project_id="project-1", media_id="reference:head", kind="image", rel_path=head_rel),
                MediaRef(project_id="project-1", media_id="reference:cast", kind="image", rel_path=ref_rel),
            ],
        ),
        project_dir=tmp_path,
        sidecar_url="http://sidecar",
        http_client=client,  # type: ignore[arg-type]
    )

    assert client.posts[0][0] == "http://sidecar/internal/fresh-generation"
    body = client.posts[0][1]
    assert body["reference_images"] == [str(head), str(ref)]


@pytest.mark.asyncio
async def test_add_frame_uses_fresh_generation_nano_track(tmp_path: Path) -> None:
    (tmp_path / "project_manifest.json").write_text(
        '{"frames":[{"frameId":"f_001","sequenceIndex":0,"sceneId":"scene_1"}]}',
        encoding="utf-8",
    )
    ref_rel = "cast/variants/cast_nova_rain.png"
    ref = tmp_path / ref_rel
    ref.parent.mkdir(parents=True)
    ref.write_bytes(b"ref")
    client = CapturingMediaToolClient(tmp_path / "frames/composed/f_002_gen.png")

    await run_add_frame(
        inp=AddFrameInput(
            project_id="project-1",
            prompt="new frame prompt",
            after_frame_id="f_001",
            reference_media_refs=[
                MediaRef(project_id="project-1", media_id="reference:cast", kind="image", rel_path=ref_rel),
            ],
        ),
        project_dir=tmp_path,
        sidecar_url="http://sidecar",
        http_client=client,  # type: ignore[arg-type]
    )

    assert client.posts[0][0] == "http://sidecar/internal/fresh-generation"
    body = client.posts[0][1]
    assert body["reference_images"] == [str(ref)]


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


def test_transition_duration_validation_matches_seedance_contract() -> None:
    left = MediaRef(
        project_id="project-1",
        media_id="frame:f_001",
        kind="video",
        rel_path="video/clips/f_001.mp4",
    )
    right = MediaRef(
        project_id="project-1",
        media_id="frame:f_002",
        kind="video",
        rel_path="video/clips/f_002.mp4",
    )

    assert TransitionClipsRequest(
        left_frame_id="f_001",
        right_frame_id="f_002",
        duration_seconds=-1,
    ).duration_seconds == -1
    assert TransitionClipsRequest(
        left_frame_id="f_001",
        right_frame_id="f_002",
        duration_seconds=4,
    ).duration_seconds == 4
    assert TransitionClipsInput(
        left_clip=left,
        right_clip=right,
        duration_seconds=15,
    ).duration_seconds == 15

    with pytest.raises(ValidationError):
        TransitionClipsRequest(
            left_frame_id="f_001",
            right_frame_id="f_002",
            duration_seconds=2,
        )
    with pytest.raises(ValidationError):
        TransitionClipsInput(
            left_clip=left,
            right_clip=right,
            duration_seconds=16,
        )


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


@pytest.mark.asyncio
async def test_media_head_hydrates_from_cloud_when_local_head_is_absent(tmp_path: Path) -> None:
    rel_path = "frames/composed/f_001_gen.png"
    persistence = FakeAssetsPersistence({rel_path: b"remote-frame"})

    hydrated = await ensure_media_head_local(
        tmp_path,
        rel_path,
        persistence=persistence,
    )

    assert hydrated == tmp_path / rel_path
    assert hydrated.read_bytes() == b"remote-frame"


@pytest.mark.asyncio
async def test_mass_edit_resolves_cloud_backed_heads_for_evaluator(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    rel_path = "frames/composed/f_001_gen.png"
    persistence = FakeAssetsPersistence({rel_path: b"remote-frame"})
    monkeypatch.setattr(
        "pipeline.agent.operations.media_tools.revisions.get_assets_persistence",
        lambda: persistence,
    )
    monkeypatch.setattr(
        "pipeline.agent.context.read_media_metadata.get_assets_persistence",
        lambda: persistence,
    )

    snapshots = await _resolve_chunk_media_refs("project-1", tmp_path, ["f_001"])

    assert snapshots[0].body["local_exists"] is True
    assert snapshots[0].body["local_abs_path"].endswith(
        "frames/composed/f_001_gen.png"
    )


def test_commit_chunk_edits_archives_prior_head_for_revert(tmp_path: Path) -> None:
    head_rel_path = "frames/composed/f_001_gen.png"
    new_rel_path = "frames/composed/f_001_gen_edit.png"
    head_path = tmp_path / head_rel_path
    new_path = tmp_path / new_rel_path
    head_path.parent.mkdir(parents=True, exist_ok=True)
    head_path.write_text("old")
    new_path.write_text("new")

    outcome = commit_chunk_edits(
        tmp_path,
        [EditPair(head_rel_path=head_rel_path, new_artifact_rel_path=new_rel_path)],
    )

    assert outcome.failed_pairs == []
    assert head_path.read_text() == "new"
    assert (tmp_path / "frames/composed/.revisions/f_001_gen/f_001_rev_0.png").read_text() == "old"


@pytest.mark.asyncio
async def test_ensure_media_head_local_hydrates_canonical_head_path(
    tmp_path: Path,
) -> None:
    head_rel_path = "frames/composed/f_001_gen.png"
    persistence = FakeAssetsPersistence({head_rel_path: b"remote-head"})

    result = await ensure_media_head_local(
        tmp_path,
        head_rel_path,
        persistence=persistence,
    )

    assert result == tmp_path / head_rel_path
    assert result.read_bytes() == b"remote-head"


@pytest.mark.asyncio
async def test_transition_output_is_synced_to_storage(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    synced: list[str] = []

    async def fake_sync(_project_dir: Path, rel_path: str) -> None:
        synced.append(rel_path)

    monkeypatch.setattr(media_tools_routes, "_sync_committed_head", fake_sync)

    await media_tools_routes._sync_transition_output(
        tmp_path,
        "video/transitions/f_001_to_f_002_20260525123456.mp4",
    )

    assert synced == ["video/transitions/f_001_to_f_002_20260525123456.mp4"]


@pytest.mark.asyncio
async def test_transition_commit_syncs_promoted_heads_and_raw_transition(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    synced: list[str] = []

    async def fake_sync(_project_dir: Path, rel_path: str) -> None:
        synced.append(rel_path)

    async def fake_commit_sync(_project_dir: Path, pairs) -> None:
        synced.extend(pair.head_rel_path for pair in pairs)
        synced.append("graph/production_state.json")

    monkeypatch.setattr(media_tools_routes, "_sync_committed_head", fake_sync)
    monkeypatch.setattr(media_tools_routes, "sync_media_commit_to_cloud", fake_commit_sync)

    left_head = tmp_path / "video/clips/f_001.mp4"
    right_head = tmp_path / "video/clips/f_002.mp4"
    new_left = tmp_path / "video/clips/f_001_with_xfade_20260525123456.mp4"
    new_right = tmp_path / "video/clips/f_002_with_xfade_20260525123456.mp4"
    raw_transition = tmp_path / "video/transitions/f_001_to_f_002_20260525123456.mp4"
    for path, content in (
        (left_head, b"old-left"),
        (right_head, b"old-right"),
        (new_left, b"new-left"),
        (new_right, b"new-right"),
        (raw_transition, b"transition"),
    ):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)

    outcome = await media_tools_routes._commit_and_sync_transition_outputs(
        tmp_path,
        left_head_rel_path="video/clips/f_001.mp4",
        right_head_rel_path="video/clips/f_002.mp4",
        new_left_rel_path="video/clips/f_001_with_xfade_20260525123456.mp4",
        new_right_rel_path="video/clips/f_002_with_xfade_20260525123456.mp4",
        transition_rel_path="video/transitions/f_001_to_f_002_20260525123456.mp4",
    )

    assert outcome.failed_pairs == []
    assert left_head.read_bytes() == b"new-left"
    assert right_head.read_bytes() == b"new-right"
    assert synced == [
        "video/clips/f_001.mp4",
        "video/clips/f_002.mp4",
        "graph/production_state.json",
        "video/transitions/f_001_to_f_002_20260525123456.mp4",
    ]


def test_commit_chunk_edits_preflights_missing_artifacts_without_partial_commit(
    tmp_path: Path,
) -> None:
    first_head_rel = "frames/composed/f_001_gen.png"
    second_head_rel = "frames/composed/f_002_gen.png"
    first_new_rel = "frames/composed/f_001_gen_edit.png"
    missing_new_rel = "frames/composed/f_002_gen_edit.png"
    first_head = tmp_path / first_head_rel
    second_head = tmp_path / second_head_rel
    first_new = tmp_path / first_new_rel
    first_head.parent.mkdir(parents=True, exist_ok=True)
    first_head.write_text("old-1")
    second_head.write_text("old-2")
    first_new.write_text("new-1")

    outcome = commit_chunk_edits(
        tmp_path,
        [
            EditPair(head_rel_path=first_head_rel, new_artifact_rel_path=first_new_rel),
            EditPair(head_rel_path=second_head_rel, new_artifact_rel_path=missing_new_rel),
        ],
    )

    assert outcome.committed_pairs == []
    assert len(outcome.failed_pairs) == 1
    assert first_head.read_text() == "old-1"
    assert second_head.read_text() == "old-2"
    assert first_new.read_text() == "new-1"


def test_commit_chunk_edits_rolls_back_chunk_when_later_promotion_fails(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    first_head_rel = "frames/composed/f_001_gen.png"
    second_head_rel = "frames/composed/f_002_gen.png"
    first_new_rel = "frames/composed/f_001_gen_edit.png"
    second_new_rel = "frames/composed/f_002_gen_edit.png"
    first_head = tmp_path / first_head_rel
    second_head = tmp_path / second_head_rel
    first_new = tmp_path / first_new_rel
    second_new = tmp_path / second_new_rel
    first_head.parent.mkdir(parents=True, exist_ok=True)
    first_head.write_text("old-1")
    second_head.write_text("old-2")
    first_new.write_text("new-1")
    second_new.write_text("new-2")

    original_promote = commit_module.promote_artifact_to_head

    def fail_second_promotion(
        project_dir: Path,
        new_artifact_rel_path: str,
        head_rel_path: str,
    ) -> Path:
        if head_rel_path == second_head_rel:
            raise RuntimeError("forced second promotion failure")
        return original_promote(project_dir, new_artifact_rel_path, head_rel_path)

    monkeypatch.setattr(commit_module, "promote_artifact_to_head", fail_second_promotion)

    outcome = commit_chunk_edits(
        tmp_path,
        [
            EditPair(head_rel_path=first_head_rel, new_artifact_rel_path=first_new_rel),
            EditPair(head_rel_path=second_head_rel, new_artifact_rel_path=second_new_rel),
        ],
    )

    assert outcome.committed_pairs == []
    assert len(outcome.failed_pairs) == 1
    assert first_head.read_text() == "old-1"
    assert second_head.read_text() == "old-2"
    assert first_new.read_text() == "new-1"
    assert second_new.read_text() == "new-2"


def test_sync_hydration_lands_the_mirror_at_the_canonical_head_path(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    # Live 2026-09-04: the swap planner ran on a tool thread, the sync helper
    # handed the loop-bound persistence client to asyncio.run, and 9 of 19
    # frames came back "TCPTransport closed". The sync path must mirror with
    # its own client and copy the bytes to where the graph says the head is.
    import asyncio

    from pipeline.agent.operations.media_tools import revisions

    rel_path = "frames/composed/f_001_gen.png"

    def fake_mirror(project_dir: Path, rel: str) -> Path:
        cache = project_dir / ".cache" / "supabase_mirror" / rel
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_bytes(b"remote-frame")
        return cache

    monkeypatch.setattr(revisions.SupabaseSettings, "from_env", staticmethod(lambda: object()))
    monkeypatch.setattr(revisions, "_mirror_remote_asset_to_cache_sync", fake_mirror)

    async def _inside_a_loop() -> Path:
        # The media CLI lane plans from inside a running loop; the helper
        # must not try to start a second one there.
        return revisions.ensure_media_head_local_sync(tmp_path, rel_path)

    result = asyncio.run(_inside_a_loop())

    assert result == tmp_path / rel_path
    assert result.read_bytes() == b"remote-frame"
    assert (tmp_path / ".cache" / "supabase_mirror" / rel_path).is_file()


def test_sync_hydration_without_credentials_uses_persistence_off_loop(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from pipeline.agent.operations.media_tools import revisions

    rel_path = "frames/composed/f_002_gen.png"
    persistence = FakeAssetsPersistence({rel_path: b"remote-head"})
    monkeypatch.setattr(revisions.SupabaseSettings, "from_env", staticmethod(lambda: None))
    monkeypatch.setattr(revisions, "get_assets_persistence", lambda: persistence)

    result = revisions.ensure_media_head_local_sync(tmp_path, rel_path)

    assert result == tmp_path / rel_path
    assert result.read_bytes() == b"remote-head"
