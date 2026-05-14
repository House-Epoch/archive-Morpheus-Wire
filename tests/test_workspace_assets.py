from __future__ import annotations

from pathlib import Path

from web.workspace_assets import entity_upload_path, frame_upload_path, project_file_url


def test_project_file_url_versions_existing_media(tmp_path: Path) -> None:
    project_dir = tmp_path / "project_1"
    image_path = project_dir / "frames" / "composed" / "f_001.png"
    image_path.parent.mkdir(parents=True)
    image_path.write_bytes(b"image")

    url = project_file_url(project_dir, "frames/composed/f_001.png")

    assert url is not None
    assert url.startswith("/api/projects/project_1/file/frames/composed/f_001.png?v=")


def test_project_file_url_handles_missing_and_empty_paths(tmp_path: Path) -> None:
    project_dir = tmp_path / "project_1"

    assert project_file_url(project_dir, "") is None
    assert project_file_url(project_dir, "missing.txt") == "/api/projects/project_1/file/missing.txt"


def test_upload_paths_normalize_extensions(tmp_path: Path) -> None:
    assert entity_upload_path(tmp_path, "cast_ava", "cast", "portrait.JPG").as_posix().endswith(
        "/cast/composites/cast_ava_ref.jpg"
    )
    assert frame_upload_path(tmp_path, "f_001", ".webp").as_posix().endswith(
        "/frames/composed/f_001_gen.webp"
    )
