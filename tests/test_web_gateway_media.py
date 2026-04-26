from __future__ import annotations

import asyncio
from pathlib import Path

import httpx
from fastapi import HTTPException
from starlette.requests import Request

import web_gateway


def _request(path: str) -> Request:
    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": path,
            "headers": [],
            "query_string": b"",
            "client": ("testclient", 1234),
            "server": ("testserver", 80),
            "scheme": "http",
        }
    )


def _http_status_error(status_code: int, message: str = "missing object") -> httpx.HTTPStatusError:
    request = httpx.Request("POST", "https://example.supabase.co/storage/v1/object/sign/user-media/demo")
    response = httpx.Response(status_code, request=request, text=message)
    return httpx.HTTPStatusError(message, request=request, response=response)


def test_bridge_media_signed_url_does_not_backfill_missing_storage_object_by_default(tmp_path: Path, monkeypatch) -> None:
    project_dir = tmp_path / "project"
    image_path = project_dir / "cast" / "composites" / "cast_lyron_ref.png"
    image_path.parent.mkdir(parents=True, exist_ok=True)
    image_path.write_bytes(b"png")

    create_calls: list[str] = []
    uploaded: list[tuple[str, str, str, Path, str | None]] = []

    async def fake_require_authenticated_user(_request: Request) -> dict[str, str]:
        return {"id": "user-123"}

    async def fake_resolve_authorized_project_dir(owner_user_id: str, project_id: str) -> Path:
        assert owner_user_id == "user-123"
        assert project_id == "proj-123"
        return project_dir

    async def fake_create_signed_url(
        object_key: str,
        *,
        ttl_seconds: int = 3600,
        width: int | None = None,
        height: int | None = None,
        resize: str | None = None,
        quality: int | None = None,
        output_format: str | None = None,
    ) -> dict[str, object]:
        create_calls.append(object_key)
        raise _http_status_error(400)

    async def fake_upload_media_file(
        owner_user_id: str,
        project_id: str,
        kind: str,
        local_path: Path,
        *,
        filename: str | None = None,
        content_type: str | None = None,
        upsert: bool = True,
    ) -> dict[str, object]:
        uploaded.append((owner_user_id, project_id, kind, local_path, filename))
        return {"path": "user-123/proj-123/cast/cast_lyron_ref.png", "bucket": "user-media"}

    monkeypatch.setattr(web_gateway, "require_authenticated_user", fake_require_authenticated_user)
    monkeypatch.setattr(web_gateway, "resolve_authorized_project_dir", fake_resolve_authorized_project_dir)
    monkeypatch.setattr(web_gateway.media_mirror, "create_signed_url", fake_create_signed_url)
    monkeypatch.setattr(web_gateway.media_mirror, "upload_media_file", fake_upload_media_file)
    # Skip DB-first branch so the test exercises the user-media backfill path.
    monkeypatch.setattr(web_gateway, "get_supabase_persistence", lambda _: None)
    monkeypatch.delenv("MORPHEUSWIRE_ALLOW_LOCAL_MEDIA_BACKFILL_ON_READ", raising=False)

    try:
        asyncio.run(
            web_gateway.bridge_media_signed_url(
                "proj-123",
                _request("/bridge/projects/proj-123/media/signed-url"),
                "cast",
                "cast_lyron_ref.png",
            )
        )
    except HTTPException as exc:
        assert exc.status_code == 502
        assert exc.detail == "Storage sign failed."
    else:
        raise AssertionError("Expected missing storage object to fail without local backfill")

    assert create_calls == ["user-123/proj-123/cast/cast_lyron_ref.png"]
    assert uploaded == []


def test_bridge_media_signed_url_backfill_is_explicit_opt_in(tmp_path: Path, monkeypatch) -> None:
    project_dir = tmp_path / "project"
    image_path = project_dir / "cast" / "composites" / "cast_lyron_ref.png"
    image_path.parent.mkdir(parents=True, exist_ok=True)
    image_path.write_bytes(b"png")

    create_calls: list[str] = []
    uploaded: list[tuple[str, str, str, Path, str | None]] = []

    async def fake_require_authenticated_user(_request: Request) -> dict[str, str]:
        return {"id": "user-123"}

    async def fake_resolve_authorized_project_dir(owner_user_id: str, project_id: str) -> Path:
        assert owner_user_id == "user-123"
        assert project_id == "proj-123"
        return project_dir

    async def fake_create_signed_url(
        object_key: str,
        *,
        ttl_seconds: int = 3600,
        width: int | None = None,
        height: int | None = None,
        resize: str | None = None,
        quality: int | None = None,
        output_format: str | None = None,
    ) -> dict[str, object]:
        create_calls.append(object_key)
        if len(create_calls) == 1:
            raise _http_status_error(400)
        return {
            "signedUrl": "https://signed.example/cast_lyron_ref.png",
            "objectKey": object_key,
            "bucket": "user-media",
            "ttlSeconds": ttl_seconds,
            "transform": None,
        }

    async def fake_upload_media_file(
        owner_user_id: str,
        project_id: str,
        kind: str,
        local_path: Path,
        *,
        filename: str | None = None,
        content_type: str | None = None,
        upsert: bool = True,
    ) -> dict[str, object]:
        uploaded.append((owner_user_id, project_id, kind, local_path, filename))
        return {"path": "user-123/proj-123/cast/cast_lyron_ref.png", "bucket": "user-media"}

    monkeypatch.setattr(web_gateway, "require_authenticated_user", fake_require_authenticated_user)
    monkeypatch.setattr(web_gateway, "resolve_authorized_project_dir", fake_resolve_authorized_project_dir)
    monkeypatch.setattr(web_gateway.media_mirror, "create_signed_url", fake_create_signed_url)
    monkeypatch.setattr(web_gateway.media_mirror, "upload_media_file", fake_upload_media_file)
    monkeypatch.setattr(web_gateway, "get_supabase_persistence", lambda _: None)
    monkeypatch.setenv("MORPHEUSWIRE_ALLOW_LOCAL_MEDIA_BACKFILL_ON_READ", "1")

    result = asyncio.run(
        web_gateway.bridge_media_signed_url(
            "proj-123",
            _request("/bridge/projects/proj-123/media/signed-url"),
            "cast",
            "cast_lyron_ref.png",
        )
    )

    assert result["signedUrl"] == "https://signed.example/cast_lyron_ref.png"
    assert create_calls == [
        "user-123/proj-123/cast/cast_lyron_ref.png",
        "user-123/proj-123/cast/cast_lyron_ref.png",
    ]
    assert uploaded == [("user-123", "proj-123", "cast", image_path, "cast_lyron_ref.png")]


def test_bridge_media_signed_url_forwards_thumbnail_transform(tmp_path: Path, monkeypatch) -> None:
    """The bridge must forward width/height/quality/format/resize to the signer
    so the browser receives a Supabase render/image URL for thumbnails. Without
    this the cast strip + frame grid keep downloading full-resolution images
    and tab switches stay slow."""

    project_dir = tmp_path / "project"
    project_dir.mkdir(parents=True, exist_ok=True)

    captured_kwargs: dict[str, object] = {}

    async def fake_require_authenticated_user(_request: Request) -> dict[str, str]:
        return {"id": "user-123"}

    async def fake_resolve_authorized_project_dir(_owner_user_id: str, _project_id: str) -> Path:
        return project_dir

    async def fake_create_signed_url(
        object_key: str,
        *,
        ttl_seconds: int = 3600,
        width: int | None = None,
        height: int | None = None,
        resize: str | None = None,
        quality: int | None = None,
        output_format: str | None = None,
    ) -> dict[str, object]:
        captured_kwargs.update(
            {
                "object_key": object_key,
                "ttl_seconds": ttl_seconds,
                "width": width,
                "height": height,
                "resize": resize,
                "quality": quality,
                "output_format": output_format,
            }
        )
        return {
            "signedUrl": "https://signed.example/transform/cast_lyron_ref.png?width=320",
            "objectKey": object_key,
            "bucket": "user-media",
            "ttlSeconds": ttl_seconds,
            "transform": {"width": width, "height": height},
        }

    monkeypatch.setattr(web_gateway, "require_authenticated_user", fake_require_authenticated_user)
    monkeypatch.setattr(web_gateway, "resolve_authorized_project_dir", fake_resolve_authorized_project_dir)
    monkeypatch.setattr(web_gateway.media_mirror, "create_signed_url", fake_create_signed_url)
    # Skip DB-first branch so the test exercises the user-media transform path.
    monkeypatch.setattr(web_gateway, "get_supabase_persistence", lambda _: None)

    result = asyncio.run(
        web_gateway.bridge_media_signed_url(
            "proj-123",
            _request("/bridge/projects/proj-123/media/signed-url"),
            "cast",
            "cast_lyron_ref.png",
            ttl=600,
            width=320,
            height=320,
            resize="cover",
            quality=70,
            format="webp",
        )
    )

    assert captured_kwargs == {
        "object_key": "user-123/proj-123/cast/cast_lyron_ref.png",
        "ttl_seconds": 600,
        "width": 320,
        "height": 320,
        "resize": "cover",
        "quality": 70,
        "output_format": "webp",
    }
    assert result["signedUrl"].endswith("?width=320")


def test_bridge_media_signed_url_project_asset_shape_is_client_compatible(tmp_path: Path, monkeypatch) -> None:
    project_dir = tmp_path / "project"
    project_dir.mkdir(parents=True, exist_ok=True)

    class FakePersistence:
        async def get_asset_by_rel_path(self, project_id: str, rel_path: str) -> dict[str, str] | None:
            assert project_id == "proj-123"
            assert rel_path == "cast/composites/cast_lyron_ref.png"
            return {
                "logical_path": rel_path,
                "storage_bucket": "project-assets",
                "storage_object_path": "proj-123/cast/composites/cast_lyron_ref.png",
            }

        async def create_signed_url(self, bucket: str, object_key: str, *, expires_in: int = 3600) -> str:
            assert bucket == "project-assets"
            assert object_key == "proj-123/cast/composites/cast_lyron_ref.png"
            assert expires_in == 600
            return "https://signed.example/project-assets/cast_lyron_ref.png"

    async def fake_require_authenticated_user(_request: Request) -> dict[str, str]:
        return {"id": "user-123"}

    async def fake_resolve_authorized_project_dir(_owner_user_id: str, _project_id: str) -> Path:
        return project_dir

    monkeypatch.setattr(web_gateway, "require_authenticated_user", fake_require_authenticated_user)
    monkeypatch.setattr(web_gateway, "resolve_authorized_project_dir", fake_resolve_authorized_project_dir)
    monkeypatch.setattr(web_gateway, "get_supabase_persistence", lambda _: FakePersistence())

    result = asyncio.run(
        web_gateway.bridge_media_signed_url(
            "proj-123",
            _request("/bridge/projects/proj-123/media/signed-url"),
            "cast",
            "cast_lyron_ref.png",
            ttl=600,
        )
    )

    assert result["url"] == "https://signed.example/project-assets/cast_lyron_ref.png"
    assert result["signedUrl"] == result["url"]
    assert result["object_key"] == "proj-123/cast/composites/cast_lyron_ref.png"
    assert result["objectKey"] == result["object_key"]
    assert result["ttlSeconds"] == 600


def test_bridge_media_signed_url_finds_cast_variant_project_asset(tmp_path: Path, monkeypatch) -> None:
    project_dir = tmp_path / "project"
    project_dir.mkdir(parents=True, exist_ok=True)
    checked_paths: list[str] = []

    class FakePersistence:
        async def get_asset_by_rel_path(self, project_id: str, rel_path: str) -> dict[str, str] | None:
            assert project_id == "proj-123"
            checked_paths.append(rel_path)
            if rel_path != "cast/variants/cast_lyron_wet.png":
                return None
            return {
                "logical_path": rel_path,
                "storage_bucket": "project-assets",
                "storage_object_path": "proj-123/cast/variants/cast_lyron_wet.png",
            }

        async def create_signed_url(self, bucket: str, object_key: str, *, expires_in: int = 3600) -> str:
            assert bucket == "project-assets"
            assert object_key == "proj-123/cast/variants/cast_lyron_wet.png"
            return "https://signed.example/project-assets/cast_lyron_wet.png"

    async def fake_require_authenticated_user(_request: Request) -> dict[str, str]:
        return {"id": "user-123"}

    async def fake_resolve_authorized_project_dir(_owner_user_id: str, _project_id: str) -> Path:
        return project_dir

    monkeypatch.setattr(web_gateway, "require_authenticated_user", fake_require_authenticated_user)
    monkeypatch.setattr(web_gateway, "resolve_authorized_project_dir", fake_resolve_authorized_project_dir)
    monkeypatch.setattr(web_gateway, "get_supabase_persistence", lambda _: FakePersistence())

    result = asyncio.run(
        web_gateway.bridge_media_signed_url(
            "proj-123",
            _request("/bridge/projects/proj-123/media/signed-url"),
            "cast",
            "cast_lyron_wet.png",
        )
    )

    assert checked_paths == [
        "cast/composites/cast_lyron_wet.png",
        "cast/composites/cast_lyron_wet_ref.png",
        "cast/variants/cast_lyron_wet.png",
    ]
    assert result["signedUrl"] == "https://signed.example/project-assets/cast_lyron_wet.png"
    assert result["object_key"] == "proj-123/cast/variants/cast_lyron_wet.png"


def test_bridge_media_signed_url_returns_404_when_local_media_is_missing(tmp_path: Path, monkeypatch) -> None:
    project_dir = tmp_path / "project"
    project_dir.mkdir(parents=True, exist_ok=True)

    async def fake_require_authenticated_user(_request: Request) -> dict[str, str]:
        return {"id": "user-123"}

    async def fake_resolve_authorized_project_dir(_owner_user_id: str, _project_id: str) -> Path:
        return project_dir

    async def fake_create_signed_url(
        _object_key: str,
        *,
        ttl_seconds: int = 3600,
        width: int | None = None,
        height: int | None = None,
        resize: str | None = None,
        quality: int | None = None,
        output_format: str | None = None,
    ) -> dict[str, object]:
        raise _http_status_error(400)

    monkeypatch.setattr(web_gateway, "require_authenticated_user", fake_require_authenticated_user)
    monkeypatch.setattr(web_gateway, "resolve_authorized_project_dir", fake_resolve_authorized_project_dir)
    monkeypatch.setattr(web_gateway.media_mirror, "create_signed_url", fake_create_signed_url)

    try:
        asyncio.run(
            web_gateway.bridge_media_signed_url(
                "proj-123",
                _request("/bridge/projects/proj-123/media/signed-url"),
                "cast",
                "cast_lyron_ref.png",
            )
        )
    except HTTPException as exc:
        assert exc.status_code == 404
        assert exc.detail == "Media asset not found."
    else:
        raise AssertionError("Expected missing local media to return 404")


def test_bridge_project_cover_returns_placeholder_when_cover_is_not_ready(
    tmp_path: Path,
    monkeypatch,
) -> None:
    project_dir = tmp_path / "project"
    project_dir.mkdir(parents=True, exist_ok=True)

    class MissingCoverPersistence:
        async def get_signed_url_for_rel_path(self, _project_dir: Path, _rel_path: str) -> str:
            raise FileNotFoundError("cover not generated")

    async def fake_require_authenticated_user(_request: Request) -> dict[str, str]:
        return {"id": "user-123"}

    async def fake_resolve_authorized_project_dir(_owner_user_id: str, _project_id: str) -> Path:
        return project_dir

    monkeypatch.setattr(web_gateway, "require_authenticated_user", fake_require_authenticated_user)
    monkeypatch.setattr(web_gateway, "resolve_authorized_project_dir", fake_resolve_authorized_project_dir)
    monkeypatch.setattr(web_gateway, "get_supabase_persistence", lambda _: MissingCoverPersistence())

    response = asyncio.run(
        web_gateway.bridge_project_cover(
            "proj-123",
            _request("/bridge/projects/proj-123/cover"),
        )
    )

    assert response.status_code == 307
    assert response.headers["location"].startswith("/storyboard-") or response.headers[
        "location"
    ].startswith("/timeline-")
    assert response.headers["cache-control"] == "private, max-age=300"
