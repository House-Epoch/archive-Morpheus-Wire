"""CloudArtifacts.put must use resumable upload past Storage's standard ceiling."""
from __future__ import annotations

import asyncio
import base64
import hashlib
from uuid import NAMESPACE_URL, uuid5

import httpx

from persistence import SupabasePersistence, SupabaseSettings
import persistence.assets.core as assets_core
from pipeline.production.artifacts import CloudArtifacts


def _metadata(request: httpx.Request) -> dict[str, str]:
    result: dict[str, str] = {}
    for item in request.headers["upload-metadata"].split(","):
        key, encoded = item.split(" ", 1)
        result[key] = base64.b64decode(encoded).decode("utf-8")
    return result


def test_cloud_artifacts_put_export_uses_tus_above_threshold(monkeypatch) -> None:
    monkeypatch.setattr(assets_core, "_RESUMABLE_UPLOAD_THRESHOLD_BYTES", 5)
    monkeypatch.setattr(assets_core, "_TUS_CHUNK_SIZE_BYTES", 6)
    content = b"0123456789abc"
    uploaded = bytearray()
    store: dict[str, bytes] = {}
    project_id = "test-project"
    user_id = "9835f239-5a5d-4797-a1b2-b3f8915e6e44"
    checksum = hashlib.sha256(content).hexdigest()
    identity = str(uuid5(NAMESPACE_URL, f"ms:{project_id}:production:export:application/zip:{checksum}"))
    key = f"{project_id}/ms/production/export/{identity}/{checksum}"
    asset_row = {
        "id": identity, "project_id": project_id,
        "storage_bucket": "project-exports", "storage_object_path": key,
        "checksum_sha256": checksum, "content_type": "application/zip",
        "byte_size": len(content),
        "metadata": {"namespace": "production", "role": "export",
                     "contract": "ms.handoff/1.0.0", "source_request_id": None},
    }
    asset_selects = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "POST" and path == "/storage/v1/upload/resumable":
            assert request.headers["upload-length"] == str(len(content))
            meta = _metadata(request)
            assert meta["bucketName"] == "project-exports"
            assert meta["objectName"] == key
            assert meta["contentType"] == "application/zip"
            assert meta["cacheControl"] == "max-age=31536000, immutable"
            # Direct standard POST must not be used for this payload.
            return httpx.Response(
                201,
                headers={"Location": "/storage/v1/upload/resumable/export-1"},
                request=request,
            )
        if request.method == "PATCH" and path == "/storage/v1/upload/resumable/export-1":
            offset = int(request.headers["upload-offset"])
            assert offset == len(uploaded)
            uploaded.extend(request.content)
            if len(uploaded) == len(content):
                store[f"project-exports/{key}"] = bytes(uploaded)
            return httpx.Response(
                204, headers={"Upload-Offset": str(len(uploaded))}, request=request,
            )
        if request.method == "GET" and "/storage/v1/object/authenticated/project-exports/" in path:
            object_path = path.split("/storage/v1/object/authenticated/project-exports/", 1)[1]
            body = store.get(f"project-exports/{object_path}")
            assert body is not None
            return httpx.Response(200, content=body, request=request)
        if request.method == "GET" and path.startswith("/rest/v1/morpheuswire_project_assets"):
            asset_selects["n"] += 1
            # 1: existing check -> empty; later: describe/read -> row
            if asset_selects["n"] == 1:
                return httpx.Response(200, json=[], request=request)
            return httpx.Response(200, json=[asset_row], request=request)
        if request.method == "POST" and path.startswith("/rest/v1/morpheuswire_project_assets"):
            return httpx.Response(201, content=b"", request=request)
        if request.method == "POST" and "/storage/v1/object/project-exports/" in path:
            raise AssertionError("standard storage POST must not be used for large export put")
        raise AssertionError(f"unexpected {request.method} {path}")

    client = SupabasePersistence(
        SupabaseSettings(
            url="https://example.supabase.co",
            service_role_key="service-role",
            asset_bucket="project-assets",
            export_bucket="project-exports",
            signed_url_ttl_seconds=3600,
        ),
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )
    cloud = CloudArtifacts(client, namespace="production")

    async def _authorize(pid, uid):
        return None

    cloud.authorize = _authorize  # type: ignore[method-assign]
    artifact = asyncio.run(cloud.put(
        project_id=project_id, user_id=user_id, content=content,
        media_type="application/zip", role="export"))
    asyncio.run(client.aclose())
    assert bytes(uploaded) == content
    assert artifact.artifact_id == identity
    assert artifact.bucket == "project-exports"
    assert artifact.sha256 == checksum
