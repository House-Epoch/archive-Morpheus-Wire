"""Actual cloud adapter and existing Assets client, exclusively mocked HTTP."""
from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from types import SimpleNamespace
from urllib.parse import quote

import httpx
import pytest

from core.project_recall import RecallError
from persistence.assets import Assets
from persistence.client import SupabaseSettings
from persistence.project_recall import SupabaseRecallRepository
from test_project_recall import OWNER

ORIGIN = "https://storage.example"
SHA = hashlib.sha256(b"fixture image").hexdigest()
ROW = {"id": "asset-one", "project_id": "project-one", "storage_bucket": "project-assets",
       "logical_path": "media/frame.png", "content_type": "image/png", "checksum_sha256": SHA,
       "storage_object_path": f"project-one/.objects/frame_image/{SHA}.png"}


def configured(client):
    settings = SupabaseSettings(url=ORIGIN, service_role_key="fixture-only-backend-key",
                                asset_bucket="project-assets", export_bucket="project-exports", signed_url_ttl_seconds=300)
    assets = Assets(settings, http_client=client)
    return assets, SupabaseRecallRepository(assets)


async def test_real_assets_adapter_scopes_and_column_minimization():
    requests = []
    def upstream(request):
        requests.append(request)
        return httpx.Response(200, json=[])
    async with httpx.AsyncClient(transport=httpx.MockTransport(upstream)) as client:
        assets, repo = configured(client)
        assert await repo.get_owned_project(OWNER, "project-one") is None
        assert await repo.get_asset("project-one", "asset-one") is None
        assert await repo.list_owned_projects(OWNER, 26, 25) == []
        assert await repo.list_assets("project-one", 26, 25) == []
        await assets.aclose()
    assert [r.method for r in requests] == ["GET"] * 4
    assert requests[0].url.params["owner_user_id"] == "eq." + OWNER
    assert requests[0].url.params["id"] == "eq.project-one"
    assert requests[1].url.params["project_id"] == "eq.project-one"
    assert requests[1].url.params["id"] == "eq.asset-one"
    assert requests[2].url.params["limit"] == "26"
    assert requests[2].url.params["offset"] == "25"
    assert requests[2].url.params["order"] == "id.asc"
    assert "owner_email" not in requests[0].url.params["select"]
    assert "concept" not in requests[0].url.params["select"]
    assert all(r.headers["authorization"] == "Bearer fixture-only-backend-key" for r in requests)


@pytest.mark.parametrize("payload", [{}, {"error": "private"}, [None], [1], "unexpected"])
async def test_malformed_database_payload_is_not_empty_success(payload):
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=payload))) as client:
        assets, repo = configured(client)
        with pytest.raises(RecallError, match="invalid_record_service_response"):
            await repo.list_owned_projects(OWNER, 25, 0)
        await assets.aclose()


@pytest.mark.parametrize("changes", [
    {"storage_bucket": "other"}, {"storage_bucket": ["project-assets"]},
    {"storage_object_path": "project-two/file.png"},
    {"storage_object_path": "project-one/../file.png"},
    {"storage_object_path": "project-one/%2e%2e/file.png"},
    {"storage_object_path": "project-one\\private.png"},
    {"storage_object_path": "project-one/file\n.png"},
    {"storage_object_path": "https://attacker.example/file.png"},
    {"storage_object_path": "project-one//file.png"},
])
async def test_invalid_storage_locator_denied_before_any_http(changes):
    requests = []
    def upstream(request):
        requests.append(request)
        raise AssertionError("Invalid locator must not produce a request")
    async with httpx.AsyncClient(transport=httpx.MockTransport(upstream)) as client:
        assets, repo = configured(client)
        with pytest.raises(RecallError):
            await repo.sign_asset({**ROW, **changes}, 300)
        assert not requests
        await assets.aclose()


@pytest.mark.parametrize("path", [
    f"project-one/.objects/{SHA}.png",
    f"{OWNER}/project-one/.objects/{SHA}.png",
])
async def test_existing_signer_preserves_namespace_and_short_expiry(path):
    calls = []
    def upstream(request):
        calls.append(request)
        body = json.loads(request.content)
        assert body["expiresIn"] == 300
        return httpx.Response(200, json={"signedURL": f"/object/sign/project-assets/{path}?token=fixture-capability"})
    async with httpx.AsyncClient(transport=httpx.MockTransport(upstream)) as client:
        assets, repo = configured(client)
        url = await repo.sign_asset({**ROW, "storage_object_path": path}, 300)
        assert url.startswith(f"{ORIGIN}/storage/v1/object/sign/project-assets/{path}?")
        assert len(calls) == 1 and calls[0].method == "POST"
        await assets.aclose()


@pytest.mark.parametrize("url", [
    "https://attacker.example/file?token=x",
    "http://storage.example/storage/v1/object/sign/project-assets/file?token=x",
    "https://storage.example/storage/v1/object/sign/other/file?token=x",
    "https://storage.example/storage/v1/object/sign/project-assets/project-two/file?token=x",
])
async def test_signer_cannot_change_delivery_origin_or_resource(url):
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200))) as client:
        assets, repo = configured(client)
        async def malformed(*args, **kwargs): return url
        assets.create_signed_url = malformed
        with pytest.raises(RecallError, match="delivery_storage_authority_mismatch"):
            await repo.sign_asset(ROW, 300)
        await assets.aclose()


@pytest.mark.parametrize("status,body,limit,error", [
    (302, b"", 10, "story_storage_read_unavailable"),
    (200, b"x" * 20, 10, "story_snapshot_too_large"),
    (404, b"private upstream body", 100, "story_storage_read_unavailable"),
])
async def test_download_bounds_and_redirect_rejection(status, body, limit, error):
    calls = []
    def upstream(request):
        calls.append(request)
        return httpx.Response(status, content=body, headers={"Location": "https://attacker.example"})
    async with httpx.AsyncClient(transport=httpx.MockTransport(upstream)) as client:
        assets, repo = configured(client)
        with pytest.raises(RecallError, match=error):
            await repo.read_asset_bytes(ROW, limit)
        assert len(calls) == 1
        assert calls[0].headers["cache-control"].startswith("no-cache")
        await assets.aclose()


async def test_exact_bytes_retrieved_using_existing_authenticated_storage_client():
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, content=b"fixture image"))) as client:
        assets, repo = configured(client)
        raw = await repo.read_asset_bytes(ROW, 100)
        assert hashlib.sha256(raw).hexdigest() == SHA
        await assets.aclose()


async def test_upstream_error_is_sanitized_in_result_and_logs(caplog):
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(403, json={"message": "PRIVATE_SECRET_BODY"}))) as client:
        assets, repo = configured(client)
        with pytest.raises(RecallError) as caught:
            await repo.get_owned_project(OWNER, "project-one")
        assert str(caught.value) == "record_service_unavailable"
        assert "PRIVATE_SECRET_BODY" not in caplog.text
        assert "fixture-only-backend-key" not in caplog.text
        await assets.aclose()


@pytest.mark.parametrize("key", ["fixture-legacy-service-jwt", "sb_secret_fixture_backend_only"])
async def test_key_formats_work_across_record_download_and_delivery_requests(key):
    requests = []
    def upstream(request):
        requests.append(request)
        assert request.headers["apikey"] == key
        if key.startswith("sb_secret_"):
            assert "authorization" not in request.headers
        else:
            assert request.headers["authorization"] == "Bearer " + key
        if request.method == "POST":
            return httpx.Response(200, json={"signedURL":
                f"/object/sign/project-assets/{ROW['storage_object_path']}?token=fixture-capability"})
        if request.url.path.startswith("/rest/"):
            return httpx.Response(200, json=[])
        return httpx.Response(200, content=b"fixture image")
    async with httpx.AsyncClient(transport=httpx.MockTransport(upstream)) as client:
        settings = SupabaseSettings(url=ORIGIN, service_role_key=key,
            asset_bucket="project-assets", export_bucket="project-exports", signed_url_ttl_seconds=300)
        assets = Assets(settings, http_client=client)
        repo = SupabaseRecallRepository(assets)
        assert await repo.get_owned_project(OWNER, "project-one") is None
        assert await repo.read_asset_bytes(ROW, 100) == b"fixture image"
        assert (await repo.sign_asset(ROW, 300)).startswith(ORIGIN + "/storage/v1/object/sign/")
        await assets.aclose()
    assert len(requests) == 3
