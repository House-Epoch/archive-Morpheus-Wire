from __future__ import annotations

import asyncio
import base64

import httpx

from persistence import SupabasePersistence, SupabaseSettings
import persistence.assets.core as assets_core


def _client(handler) -> SupabasePersistence:
    return SupabasePersistence(
        SupabaseSettings(
            url="https://example.supabase.co",
            service_role_key="service-role",
            asset_bucket="project-assets",
            export_bucket="project-exports",
            signed_url_ttl_seconds=3600,
        ),
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )


def _metadata(request: httpx.Request) -> dict[str, str]:
    result: dict[str, str] = {}
    for item in request.headers["upload-metadata"].split(","):
        key, encoded = item.split(" ", 1)
        result[key] = base64.b64decode(encoded).decode("utf-8")
    return result


def test_large_storage_object_uses_tus_chunks(monkeypatch) -> None:
    monkeypatch.setattr(assets_core, "_RESUMABLE_UPLOAD_THRESHOLD_BYTES", 5)
    monkeypatch.setattr(assets_core, "_TUS_CHUNK_SIZE_BYTES", 6)
    uploaded = bytearray()
    offsets: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            assert request.url.path == "/storage/v1/upload/resumable"
            assert request.headers["tus-resumable"] == "1.0.0"
            assert request.headers["upload-length"] == "13"
            assert request.headers["x-upsert"] == "true"
            assert _metadata(request) == {
                "bucketName": "project-assets",
                "objectName": "comic/export/issue.zip",
                "contentType": "application/zip",
                "cacheControl": "3600",
            }
            return httpx.Response(
                201,
                headers={"Location": "/storage/v1/upload/resumable/upload-1"},
                request=request,
            )
        assert request.method == "PATCH"
        assert request.url.path == "/storage/v1/upload/resumable/upload-1"
        assert request.headers["x-upsert"] == "true"
        offset = int(request.headers["upload-offset"])
        offsets.append(offset)
        assert offset == len(uploaded)
        uploaded.extend(request.content)
        return httpx.Response(
            204,
            headers={"Upload-Offset": str(len(uploaded))},
            request=request,
        )

    client = _client(handler)
    asyncio.run(
        client._upload_storage_object(
            "project-assets",
            "comic/export/issue.zip",
            b"0123456789abc",
            content_type="application/zip",
        )
    )
    asyncio.run(client.aclose())

    assert offsets == [0, 6, 12]
    assert bytes(uploaded) == b"0123456789abc"


def test_tus_upsert_replaces_an_existing_object(monkeypatch) -> None:
    """The final PATCH, not just creation, must carry Supabase's upsert intent."""
    monkeypatch.setattr(assets_core, "_RESUMABLE_UPLOAD_THRESHOLD_BYTES", 5)
    monkeypatch.setattr(assets_core, "_TUS_CHUNK_SIZE_BYTES", 6)
    uploaded = bytearray()

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            assert request.headers["x-upsert"] == "true"
            return httpx.Response(
                201,
                headers={"Location": "/storage/v1/upload/resumable/existing-object"},
                request=request,
            )
        assert request.method == "PATCH"
        # This is the hosted Storage behavior seen when retrying an export
        # whose PDF already exists: finalization conflicts unless the PATCH
        # repeats the upsert header configured at TUS creation.
        if request.headers.get("x-upsert") != "true":
            return httpx.Response(409, text="The resource already exists", request=request)
        uploaded.extend(request.content)
        return httpx.Response(
            204,
            headers={"Upload-Offset": str(len(uploaded))},
            request=request,
        )

    client = _client(handler)
    asyncio.run(
        client._upload_storage_object(
            "project-assets",
            "comic/export/existing.pdf",
            b"existing-pdf",
            content_type="application/pdf",
        )
    )
    asyncio.run(client.aclose())

    assert bytes(uploaded) == b"existing-pdf"


def test_tus_recovers_committed_chunk_after_lost_response(monkeypatch) -> None:
    monkeypatch.setattr(assets_core, "_RESUMABLE_UPLOAD_THRESHOLD_BYTES", 5)
    monkeypatch.setattr(assets_core, "_TUS_CHUNK_SIZE_BYTES", 6)
    uploaded = bytearray()
    first_patch = True

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal first_patch
        if request.method == "POST":
            return httpx.Response(
                201,
                headers={"Location": "/storage/v1/upload/resumable/upload-2"},
                request=request,
            )
        if request.method == "HEAD":
            assert request.headers["x-upsert"] == "true"
            return httpx.Response(
                200,
                headers={"Upload-Offset": str(len(uploaded))},
                request=request,
            )
        offset = int(request.headers["upload-offset"])
        if first_patch:
            first_patch = False
            uploaded.extend(request.content)
            # Simulate a proxy failure after Storage committed the bytes. The
            # automatic retry sees the now-stale offset and receives 409.
            return httpx.Response(503, text="response lost", request=request)
        if offset != len(uploaded):
            return httpx.Response(409, text="offset mismatch", request=request)
        uploaded.extend(request.content)
        return httpx.Response(
            204,
            headers={"Upload-Offset": str(len(uploaded))},
            request=request,
        )

    client = _client(handler)

    async def no_sleep(_attempt: int) -> None:
        return None

    monkeypatch.setattr(client, "_sleep_with_backoff", no_sleep)
    asyncio.run(
        client._upload_storage_object(
            "project-assets",
            "comic/export/issue.zip",
            b"0123456789abc",
            content_type="application/zip",
        )
    )
    asyncio.run(client.aclose())

    assert bytes(uploaded) == b"0123456789abc"


def test_tus_retries_chunk_when_head_reports_no_progress(monkeypatch) -> None:
    monkeypatch.setattr(assets_core, "_RESUMABLE_UPLOAD_THRESHOLD_BYTES", 5)
    monkeypatch.setattr(assets_core, "_TUS_CHUNK_SIZE_BYTES", 6)
    uploaded = bytearray()
    patch_attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal patch_attempts
        if request.method == "POST":
            return httpx.Response(
                201,
                headers={"Location": "/storage/v1/upload/resumable/upload-3"},
                request=request,
            )
        if request.method == "HEAD":
            assert request.headers["x-upsert"] == "true"
            assert not uploaded
            return httpx.Response(200, headers={"Upload-Offset": "0"}, request=request)
        patch_attempts += 1
        if patch_attempts <= client._RETRY_MAX_ATTEMPTS:
            # All normal request retries fail before Storage commits bytes.
            return httpx.Response(503, text="not received", request=request)
        offset = int(request.headers["upload-offset"])
        assert offset == len(uploaded)
        uploaded.extend(request.content)
        return httpx.Response(
            204,
            headers={"Upload-Offset": str(len(uploaded))},
            request=request,
        )

    client = _client(handler)

    async def no_sleep(_attempt: int) -> None:
        return None

    monkeypatch.setattr(client, "_sleep_with_backoff", no_sleep)
    asyncio.run(
        client._upload_storage_object(
            "project-assets",
            "comic/export/issue.zip",
            b"0123456789abc",
            content_type="application/zip",
        )
    )
    asyncio.run(client.aclose())

    assert patch_attempts == client._RETRY_MAX_ATTEMPTS + 3
    assert bytes(uploaded) == b"0123456789abc"
