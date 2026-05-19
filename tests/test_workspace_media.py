from __future__ import annotations

from web import workspace_api, workspace_media


def _touch(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"media")


def test_workspace_api_reexports_media_helpers_for_compatibility():
    helper_names = [
        "_IMAGE_ASSET_SUFFIXES",
        "_annotate_timeline_video_pushes",
        "_asset_available",
        "_build_expanded_frame",
        "_entity_path_candidates",
        "_manifest_frame_map",
        "_relative_image_path_from_url",
        "_resolve_entity_image_display_rel",
        "_resolve_entity_image_rel",
        "_resolve_existing_rel_path",
        "_resolve_frame_image_display_rel",
        "_resolve_frame_image_rel",
        "_resolve_frame_video_rel",
        "_resolve_path_with_variants",
        "_video_push_base_id",
    ]

    for helper_name in helper_names:
        assert getattr(workspace_api, helper_name) is getattr(workspace_media, helper_name)


def test_relative_image_path_from_project_and_legacy_urls():
    assert (
        workspace_media._relative_image_path_from_url(
            "/api/projects/project_a/file/frames/composed/f_001_gen.png?v=123"
        )
        == "frames/composed/f_001_gen.png"
    )
    assert (
        workspace_media._relative_image_path_from_url("/api/project/file/video/clips/f_001.mp4?download=1")
        == "video/clips/f_001.mp4"
    )
    assert workspace_media._relative_image_path_from_url("frames/composed/f_001_gen.png") == (
        "frames/composed/f_001_gen.png"
    )
    assert workspace_media._relative_image_path_from_url(None) is None


def test_resolve_path_with_variants_checks_suffixes_and_globs(tmp_path):
    _touch(tmp_path / "frames/composed/f_001_gen.jpg")
    _touch(tmp_path / "frames/composed/f_002_gen.webp")

    assert workspace_media._resolve_path_with_variants(tmp_path, "./frames/composed/f_001_gen.png") == (
        "frames/composed/f_001_gen.jpg"
    )
    assert workspace_media._resolve_path_with_variants(tmp_path, "frames/composed/f_002_gen.*") == (
        "frames/composed/f_002_gen.webp"
    )
    assert workspace_media._resolve_path_with_variants(tmp_path, "frames/composed/missing.png") is None


def test_frame_and_entity_resolution_storage_fallbacks(tmp_path):
    assert workspace_media._resolve_frame_image_rel(tmp_path, "f_100") is None
    assert workspace_media._resolve_frame_image_rel(
        tmp_path,
        "f_100",
        storage_object_path="bucket/project/frames/f_100.png",
    ) == "frames/composed/f_100_gen.png"
    assert workspace_media._resolve_frame_image_rel(tmp_path, "f_100", "custom/frame.png") is None
    assert workspace_media._resolve_frame_image_display_rel(tmp_path, "f_100", "custom/frame.png") == (
        "custom/frame.png"
    )

    assert workspace_media._resolve_frame_video_rel(
        tmp_path,
        "f_100",
        storage_object_path="bucket/project/video/f_100.webm",
    ) == "video/clips/f_100.webm"

    assert workspace_media._resolve_entity_image_rel(
        tmp_path,
        "cast",
        "cast_nova",
        storage_object_path="bucket/project/cast/cast_nova.png",
    ) == "cast/composites/cast_nova_ref.png"
    assert workspace_media._resolve_entity_image_display_rel(
        tmp_path,
        "location",
        "loc_rooftop",
        "locations/primary/loc_rooftop.png",
    ) == "locations/primary/loc_rooftop.png"


def test_asset_available_accepts_local_file_or_storage_pointer(tmp_path):
    assert not workspace_media._asset_available(tmp_path, None)
    assert workspace_media._asset_available(tmp_path, "frames/composed/f_001_gen.png", "storage/path.png")

    _touch(tmp_path / "frames/composed/f_001_gen.png")
    assert workspace_media._asset_available(tmp_path, "frames/composed/f_001_gen.png")


def test_build_expanded_frame_derives_media_paths_from_urls(tmp_path):
    frame = workspace_media._build_expanded_frame(
        tmp_path,
        {
            "id": "f_001",
            "storyboardId": "sb_001",
            "imageUrl": "/api/projects/old/file/frames/composed/f_001_gen.png?v=9",
            "videoUrl": "/api/project/file/video/clips/f_001.mp4?download=1",
            "duration": "8",
            "dialogueId": "dlg_001",
            "trimStart": "1.5",
        },
        {
            "id": "f_001a",
            "duration": "1",
            "trimEnd": "2.25",
            "direction": "right",
        },
    )

    assert frame["id"] == "f_001a"
    assert frame["storyboardId"] == "sb_001"
    assert frame["imagePath"] == "frames/composed/f_001_gen.png"
    assert frame["videoPath"] == "video/clips/f_001.mp4"
    assert frame["imageUrl"] == f"/api/projects/{tmp_path.name}/file/frames/composed/f_001_gen.png"
    assert frame["videoUrl"] == f"/api/projects/{tmp_path.name}/file/video/clips/f_001.mp4"
    assert frame["status"] == "complete"
    assert frame["duration"] == 2
    assert frame["trimStart"] == 1.5
    assert frame["trimEnd"] == 2.25
    assert frame["sourceFrameId"] == "f_001"
    assert frame["isExpanded"] is True


def test_annotate_timeline_video_pushes_groups_contiguous_clips():
    timeline = [
        {"id": "f_001", "sequence": 1, "videoUrl": "/file/shared.mp4", "videoPath": "video/shared.mp4", "duration": 2},
        {"id": "f_002", "sequence": 2, "videoUrl": "/file/shared.mp4", "videoPath": "video/shared.mp4", "duration": 3},
        {"id": "f_003", "sequence": 3, "videoUrl": "/file/solo.mp4", "videoPath": "video/solo.mp4", "duration": 4},
    ]

    workspace_media._annotate_timeline_video_pushes(timeline)

    assert timeline[0]["videoPushId"] == timeline[1]["videoPushId"]
    assert timeline[0]["videoPushFrameIds"] == ["f_001", "f_002"]
    assert timeline[0]["videoPushRole"] == "start"
    assert timeline[1]["videoPushRole"] == "end"
    assert timeline[0]["videoPushDuration"] == 5.0
    assert timeline[0]["videoShape"] == "bundle"
    assert timeline[2]["videoPushFrameIds"] == ["f_003"]
    assert timeline[2]["videoPushRole"] == "single"
