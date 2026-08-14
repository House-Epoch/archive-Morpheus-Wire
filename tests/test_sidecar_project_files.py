from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest
from fastapi import HTTPException
from PIL import Image

from web.sidecar_project_files import (
    ProjectFileResponseDependencies,
    project_file_response,
    thumbnail_response,
)


class FakeAssetPersistence:
    def __init__(self, *, signed_url: str = "https://storage.example/file.png") -> None:
        self.signed_url = signed_url
        self.sign_calls: list[tuple[Path, str]] = []
        self.sync_calls: list[tuple[Path, str, Path]] = []
        self.raise_missing_once = False

    async def get_signed_url_for_rel_path(self, project_dir: Path, rel_path: str) -> str:
        self.sign_calls.append((project_dir, rel_path))
        if self.raise_missing_once:
            self.raise_missing_once = False
            raise FileNotFoundError(rel_path)
        return self.signed_url

    async def ensure_asset_synced(self, project_dir: Path, rel_path: str, *, local_path: Path) -> None:
        self.sync_calls.append((project_dir, rel_path, local_path))


def _deps(
    persistence: Any | None,
    *,
    should_persist: bool = True,
    logs: list[tuple[Any, ...]] | None = None,
) -> ProjectFileResponseDependencies:
    return ProjectFileResponseDependencies(
        get_assets_persistence=lambda _client: persistence,
        http_client=object(),
        should_persist_rel_path=lambda _rel_path: should_persist,
        log_exception=lambda *args, **_kwargs: (logs or []).append(args),
    )


def test_project_file_response_redirects_to_signed_storage_url(tmp_path: Path) -> None:
    persistence = FakeAssetPersistence()

    response = asyncio.run(
        project_file_response(
            tmp_path,
            "frames/f_001.png",
            deps=_deps(persistence),
        )
    )

    assert response.status_code == 307
    assert response.headers["location"] == "https://storage.example/file.png"
    assert persistence.sign_calls == [(tmp_path, "frames/f_001.png")]
    assert persistence.sync_calls == []


def test_project_file_response_syncs_existing_media_before_redirect(tmp_path: Path) -> None:
    target = tmp_path / "frames" / "f_001.png"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"png-data")
    persistence = FakeAssetPersistence(signed_url="https://storage.example/synced.png")
    persistence.raise_missing_once = True

    response = asyncio.run(
        project_file_response(
            tmp_path,
            "frames/f_001.png",
            deps=_deps(persistence),
        )
    )

    assert response.status_code == 307
    assert response.headers["location"] == "https://storage.example/synced.png"
    assert persistence.sync_calls == [(tmp_path, "frames/f_001.png", target.resolve())]
    assert persistence.sign_calls == [
        (tmp_path, "frames/f_001.png"),
        (tmp_path, "frames/f_001.png"),
    ]


def test_project_file_response_rejects_path_escape(tmp_path: Path) -> None:
    with pytest.raises(HTTPException) as exc_info:
        asyncio.run(
                project_file_response(
                    tmp_path,
                    "frames/../../outside.txt",
                    deps=_deps(None),
                )
            )

    assert exc_info.value.status_code == 403


def test_thumbnail_response_renders_cached_webp(tmp_path: Path) -> None:
    source = tmp_path / "frames" / "f_001.png"
    source.parent.mkdir(parents=True)
    Image.new("RGB", (320, 180), (20, 40, 60)).save(source, format="PNG")

    response = thumbnail_response(
        tmp_path,
        "frames/f_001.png",
        width=128,
        height=72,
        fit="cover",
        fmt="webp",
        quality=70,
    )

    thumb_path = Path(response.path)
    assert response.media_type == "image/webp"
    assert thumb_path.exists()
    assert tmp_path / ".cache" / "thumbnails" in thumb_path.parents
    with Image.open(thumb_path) as image:
        assert image.size == (128, 72)


def test_thumbnail_inside_preserves_source_aspect_ratio_without_upscaling(tmp_path: Path) -> None:
    source = tmp_path / "cast" / "hero.png"
    source.parent.mkdir(parents=True)
    Image.new("RGB", (300, 600), (20, 40, 60)).save(source, format="PNG")

    response = thumbnail_response(
        tmp_path,
        "cast/hero.png",
        width=320,
        height=320,
        fit="inside",
        fmt="webp",
        quality=75,
    )

    with Image.open(Path(response.path)) as image:
        assert image.size == (160, 320)
