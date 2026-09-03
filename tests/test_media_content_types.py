from __future__ import annotations

import asyncio
import hashlib
import logging
import os
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

os.environ["MORPHEUSWIRE_LOG_DIR"] = str(Path.cwd() / ".test-artifacts" / "runtime" / "logs")

import media.mirror as media_mirror
import web.security_headers as security_headers
import web.gateway_app as web_gateway
from media.paths import media_content_type, relative_media_path_candidates
from persistence import SupabasePersistence, SupabaseSettings

_CANDIDATE_REL_PATHS = (
    "frames/composed/f_001_gen.png",
    "frames/composed/f_001.png",
    "video/clips/frame_001.mp4",
    "props/variants/prop_lantern_lit.png",
    "props/generated/prop_lantern_lit.png",
    "cast/composites/cast_mara_ref.png",
    "locations/primary/loc_observatory.png",
    "covers/project_cover.png",
)


def _list_from_rel_path_fake(get_asset_by_rel_path, rel_paths):
    """Build a list_project_assets fake from an existing per-path fake."""

    async def list_project_assets(project_id, *, asset_kinds=None):
        rows = []
        for rel in rel_paths:
            row = await get_asset_by_rel_path(project_id, rel)
            if row:
                rows.append({**row, "logical_path": rel})
        return rows

    return list_project_assets




def test_media_content_type_forces_browser_playable_video_types() -> None:
    assert media_content_type("clip.mp4") == "video/mp4"
    assert media_content_type("clip.M4V") == "video/mp4"
    assert media_content_type("clip.webm") == "video/webm"
    assert media_content_type("clip.mov") == "video/quicktime"


def test_supabase_project_asset_upload_uses_video_content_type(tmp_path) -> None:
    project_dir = tmp_path / "project_1"
    clip = project_dir / "video" / "clips" / "frame_001.mp4"
    clip.parent.mkdir(parents=True)
    clip.write_bytes(b"mp4 bytes")

    client = SupabasePersistence(
        SupabaseSettings(
            url="https://example.supabase.co",
            service_role_key="service-role",
            asset_bucket="project-assets",
            export_bucket="project-exports",
            signed_url_ttl_seconds=3600,
        )
    )
    uploaded: dict[str, str] = {}

    async def fake_ensure_project(project_dir_arg, *, include_graph_snapshot=False):
        return {}

    async def fake_get_asset_by_rel_path(project_id, rel_path):
        return None

    async def fake_upload_storage_object(bucket, object_path, content, *, content_type, cache_control="3600"):
        uploaded["bucket"] = bucket
        uploaded["object_path"] = object_path
        uploaded["content_type"] = content_type

    async def fake_verify_upload_cache_control(bucket, object_path, expected):
        return None

    async def fake_upsert_rows(table, payload, *, on_conflict):
        return [payload]

    client.ensure_project = fake_ensure_project
    client.get_asset_by_rel_path = fake_get_asset_by_rel_path
    client.list_project_assets = _list_from_rel_path_fake(
        fake_get_asset_by_rel_path, _CANDIDATE_REL_PATHS
    )
    client._upload_storage_object = fake_upload_storage_object
    client._verify_upload_cache_control = fake_verify_upload_cache_control
    client.upsert_rows = fake_upsert_rows

    row = asyncio.run(client.ensure_asset_synced(project_dir, "video/clips/frame_001.mp4"))

    assert uploaded["bucket"] == "project-assets"
    checksum = hashlib.sha256(b"mp4 bytes").hexdigest()
    assert uploaded["object_path"] == f"project_1/objects/video_clip/{checksum}.mp4"
    assert row["storage_object_path"] == uploaded["object_path"]


def test_changed_media_uses_new_object_key_before_pointer_update(tmp_path) -> None:
    project_dir = tmp_path / "project_1"
    rel = "video/clips/frame_001.mp4"
    clip = project_dir / rel
    clip.parent.mkdir(parents=True)
    clip.write_bytes(b"first bytes")
    client = SupabasePersistence(
        SupabaseSettings(
            url="https://example.supabase.co",
            service_role_key="service-role",
            asset_bucket="project-assets",
            export_bucket="project-exports",
            signed_url_ttl_seconds=3600,
        )
    )
    current: dict[str, object] | None = None
    uploaded: list[str] = []
    reject_pointer_update = False

    async def fake_ensure_project(*_args, **_kwargs):
        return {}

    async def fake_get_asset(*_args):
        return current

    async def fake_upload(_bucket, object_path, _content, **_kwargs):
        uploaded.append(object_path)

    async def fake_verify(*_args, **_kwargs):
        return None

    async def fake_upsert(_table, payload, *, on_conflict):
        nonlocal current
        if reject_pointer_update:
            raise RuntimeError("asset row unavailable")
        current = dict(payload)
        return [dict(payload)]

    client.ensure_project = fake_ensure_project
    client.get_asset_by_rel_path = fake_get_asset
    client._upload_storage_object = fake_upload
    client._verify_upload_cache_control = fake_verify
    client.upsert_rows = fake_upsert

    first = asyncio.run(client.ensure_asset_synced(project_dir, rel))
    clip.write_bytes(b"second bytes")
    reject_pointer_update = True
    with pytest.raises(RuntimeError, match="asset row unavailable"):
        asyncio.run(client.ensure_asset_synced(project_dir, rel))

    assert len(uploaded) == 2
    assert uploaded[0] != uploaded[1]
    assert current is not None
    assert current["storage_object_path"] == first["storage_object_path"]
    assert uploaded["content_type"] == "video/mp4"
    assert row["content_type"] == "video/mp4"


def test_supabase_project_asset_upload_sanitizes_storage_object_key(tmp_path) -> None:
    project_dir = tmp_path / "project_1"
    artifact = project_dir / "logs" / "stage2_node_rep" / "run_001" / "θ_history.json"
    artifact.parent.mkdir(parents=True)
    artifact.write_bytes(b'{"ok":true}')

    client = SupabasePersistence(
        SupabaseSettings(
            url="https://example.supabase.co",
            service_role_key="service-role",
            asset_bucket="project-assets",
            export_bucket="project-exports",
            signed_url_ttl_seconds=3600,
        )
    )
    uploaded: dict[str, str] = {}

    async def fake_ensure_project(project_dir_arg, *, include_graph_snapshot=False):
        return {}

    async def fake_get_asset_by_rel_path(project_id, rel_path):
        return None

    async def fake_upload_storage_object(bucket, object_path, content, *, content_type, cache_control="3600"):
        uploaded["bucket"] = bucket
        uploaded["object_path"] = object_path
        uploaded["content_type"] = content_type

    async def fake_verify_upload_cache_control(bucket, object_path, expected):
        return None

    async def fake_upsert_rows(table, payload, *, on_conflict):
        return [payload]

    client.ensure_project = fake_ensure_project
    client.get_asset_by_rel_path = fake_get_asset_by_rel_path
    client.list_project_assets = _list_from_rel_path_fake(
        fake_get_asset_by_rel_path, _CANDIDATE_REL_PATHS
    )
    client._upload_storage_object = fake_upload_storage_object
    client._verify_upload_cache_control = fake_verify_upload_cache_control
    client.upsert_rows = fake_upsert_rows

    row = asyncio.run(client.ensure_asset_synced(project_dir, "logs/stage2_node_rep/run_001/θ_history.json"))

    assert uploaded["bucket"] == "project-assets"
    assert uploaded["object_path"] == "project_1/logs/stage2_node_rep/run_001/theta_history.json"
    assert row["logical_path"] == "logs/stage2_node_rep/run_001/θ_history.json"
    assert row["storage_object_path"] == "project_1/logs/stage2_node_rep/run_001/theta_history.json"


def test_project_asset_signed_url_preserves_video_content_type(tmp_path) -> None:
    project_dir = tmp_path / "project_1"
    project_dir.mkdir()

    client = SupabasePersistence(
        SupabaseSettings(
            url="https://example.supabase.co",
            service_role_key="service-role",
            asset_bucket="project-assets",
            export_bucket="project-exports",
            signed_url_ttl_seconds=3600,
        )
    )
    signed_payload: dict[str, object] = {}

    async def fake_get_asset_by_rel_path(project_id, rel_path):
        return {
            "storage_bucket": "project-assets",
            "storage_object_path": "project_1/video/clips/frame_001.mp4",
            "content_type": "video/mp4",
        }

    async def fake_create_signed_url(bucket, object_path, *, expires_in=None, response_content_type=None):
        signed_payload["bucket"] = bucket
        signed_payload["object_path"] = object_path
        signed_payload["expires_in"] = expires_in
        signed_payload["response_content_type"] = response_content_type
        return "https://example.supabase.co/storage/v1/object/sign/project-assets/project_1/video/clips/frame_001.mp4"

    client.get_asset_by_rel_path = fake_get_asset_by_rel_path
    client.list_project_assets = _list_from_rel_path_fake(
        fake_get_asset_by_rel_path, _CANDIDATE_REL_PATHS
    )
    client.create_signed_url = fake_create_signed_url

    url = asyncio.run(client.get_signed_url_for_rel_path(project_dir, "video/clips/frame_001.mp4"))

    assert url.startswith("https://example.supabase.co/storage/v1/object/sign/")
    assert signed_payload["bucket"] == "project-assets"
    assert signed_payload["object_path"] == "project_1/video/clips/frame_001.mp4"
    assert signed_payload["response_content_type"] == "video/mp4"


def test_signed_url_location_includes_video_response_content_type() -> None:
    client = SupabasePersistence(
        SupabaseSettings(
            url="https://example.supabase.co",
            service_role_key="service-role",
            asset_bucket="project-assets",
            export_bucket="project-exports",
            signed_url_ttl_seconds=3600,
        )
    )
    signed_requests: list[dict[str, object]] = []

    async def fake_request(method, path, *, headers=None, json=None):
        signed_requests.append({"method": method, "path": path, "json": json})

        class Response:
            def json(self):
                return {"signedURL": "/storage/v1/object/sign/project-assets/project_1/video/clips/frame_001.mp4?token=abc"}

        return Response()

    client._request = fake_request

    url = asyncio.run(
        client.create_signed_url(
            "project-assets",
            "project_1/video/clips/frame_001.mp4",
            response_content_type="video/mp4",
        )
    )
    params = parse_qs(urlparse(url).query)

    assert signed_requests[0]["json"] == {
        "expiresIn": 3600,
        "options": {"response-content-type": "video/mp4"},
    }
    assert params["token"] == ["abc"]
    assert params["response-content-type"] == ["video/mp4"]


def test_default_csp_allows_supabase_media_and_stripe_checkout() -> None:
    csp = security_headers._build_default_csp("https://example.supabase.co")

    assert "media-src 'self' blob:" in csp
    assert "media-src 'self' blob: https://example.supabase.co" in csp
    assert "connect-src 'self' https://example.supabase.co wss://*.supabase.co" in csp
    assert "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com" in csp
    assert "font-src 'self' data: https://fonts.gstatic.com" in csp
    assert "https://js.stripe.com" in csp
    assert "https://*.js.stripe.com" in csp
    assert "https://api.stripe.com" in csp
    assert "https://checkout.stripe.com" in csp
    assert "https://hooks.stripe.com" in csp
    assert "frame-src " in csp


def test_bridge_media_signed_url_preserves_project_asset_content_type(monkeypatch, tmp_path) -> None:
    signed_payload: dict[str, object] = {}

    async def fake_require_authenticated_user(request):
        return {"id": "owner_1"}

    async def fake_resolve_authorized_project_dir(owner_user_id, project_id):
        return tmp_path / owner_user_id / project_id

    class FakePersistence:
        async def list_project_assets(self, project_id, *, asset_kinds=None):
            rows = []
            for rel in _CANDIDATE_REL_PATHS:
                row = await self.get_asset_by_rel_path(project_id, rel)
                if row:
                    rows.append({**row, "logical_path": rel})
            return rows

        async def get_asset_by_rel_path(self, project_id, rel_path):
            if rel_path == "video/clips/frame_001.mp4":
                return {
                    "storage_bucket": "project-assets",
                    "storage_object_path": f"{project_id}/video/clips/frame_001.mp4",
                    "content_type": "video/mp4",
                }
            return None

        async def create_signed_url(self, bucket, object_path, *, expires_in=None, response_content_type=None, **kwargs):
            signed_payload["bucket"] = bucket
            signed_payload["object_path"] = object_path
            signed_payload["expires_in"] = expires_in
            signed_payload["response_content_type"] = response_content_type
            signed_payload.update(kwargs)
            return "https://example.supabase.co/storage/v1/object/sign/project-assets/project_1/video/clips/frame_001.mp4?token=abc&response-content-type=video%2Fmp4"

    monkeypatch.setattr(web_gateway, "require_authenticated_user", fake_require_authenticated_user)
    monkeypatch.setattr(web_gateway, "resolve_authorized_project_dir", fake_resolve_authorized_project_dir)
    monkeypatch.setattr(web_gateway, "get_assets_persistence", lambda _client: FakePersistence())

    result = asyncio.run(
        web_gateway.bridge_media_signed_url(
            "project_1",
            object(),
            kind="clips",
            filename="frame_001.mp4",
        )
    )

    assert result["signedUrl"].endswith("response-content-type=video%2Fmp4")
    assert signed_payload == {
        "bucket": "project-assets",
        "object_path": "project_1/video/clips/frame_001.mp4",
        "expires_in": 3600,
        "response_content_type": "video/mp4",
    }


def test_prop_signed_url_candidates_include_state_variants() -> None:
    assert relative_media_path_candidates("props", "prop_radio_radio_active.png") == [
        "props/generated/prop_radio_radio_active.png",
        "props/variants/prop_radio_radio_active.png",
    ]


def test_bridge_media_signed_url_resolves_prop_variant_project_asset(monkeypatch, tmp_path) -> None:
    signed_payload: dict[str, object] = {}
    lookup_paths: list[str] = []

    async def fake_require_authenticated_user(request):
        return {"id": "owner_1"}

    async def fake_resolve_authorized_project_dir(owner_user_id, project_id):
        return tmp_path / owner_user_id / project_id

    class FakePersistence:
        async def list_project_assets(self, project_id, *, asset_kinds=None):
            lookup_paths.append("props/variants/prop_radio_radio_active.png")
            return [
                {
                    "logical_path": "props/variants/prop_radio_radio_active.png",
                    "storage_bucket": "project-assets",
                    "storage_object_path": (
                        f"{project_id}/props/variants/prop_radio_radio_active.png"
                    ),
                    "content_type": "image/png",
                }
            ]

        async def get_asset_by_rel_path(self, project_id, rel_path):
            if rel_path == "props/variants/prop_radio_radio_active.png":
                return {
                    "storage_bucket": "project-assets",
                    "storage_object_path": f"{project_id}/props/variants/prop_radio_radio_active.png",
                    "content_type": "image/png",
                }
            return None

        async def create_signed_url(self, bucket, object_path, *, expires_in=None, response_content_type=None, **kwargs):
            signed_payload["bucket"] = bucket
            signed_payload["object_path"] = object_path
            signed_payload["expires_in"] = expires_in
            signed_payload["response_content_type"] = response_content_type
            signed_payload.update(kwargs)
            return "https://example.supabase.co/storage/v1/object/sign/project-assets/project_1/props/variants/prop_radio_radio_active.png?token=abc"

    monkeypatch.setattr(web_gateway, "require_authenticated_user", fake_require_authenticated_user)
    monkeypatch.setattr(web_gateway, "resolve_authorized_project_dir", fake_resolve_authorized_project_dir)
    monkeypatch.setattr(web_gateway, "get_assets_persistence", lambda _client: FakePersistence())

    result = asyncio.run(
        web_gateway.bridge_media_signed_url(
            "project_1",
            object(),
            kind="props",
            filename="prop_radio_radio_active.png",
            width=320,
            height=180,
            resize="cover",
            quality=70,
            format="webp",
        )
    )

    assert result["signedUrl"].startswith("https://example.supabase.co/storage/v1/object/sign/")
    # The index is read once for the project; candidate precedence
    # (generated -> variants) is then resolved in memory, so the variant row
    # is what signs even though "generated" is tried first.
    assert lookup_paths == ["props/variants/prop_radio_radio_active.png"]
    assert signed_payload == {
        "bucket": "project-assets",
        "object_path": "project_1/props/variants/prop_radio_radio_active.png",
        "expires_in": 3600,
        "response_content_type": "image/png",
        "width": 320,
        "height": 180,
        "resize": "cover",
        "quality": 70,
        "output_format": "webp",
    }


def test_bridge_media_signed_url_returns_pending_for_indexed_asset_race(monkeypatch, tmp_path) -> None:
    log_events: list[tuple[int, str, dict[str, object]]] = []

    async def fake_require_authenticated_user(request):
        return {"id": "owner_1"}

    async def fake_resolve_authorized_project_dir(owner_user_id, project_id):
        return tmp_path / owner_user_id / project_id

    class FakePersistence:
        async def list_project_assets(self, project_id, *, asset_kinds=None):
            rows = []
            for rel in _CANDIDATE_REL_PATHS:
                row = await self.get_asset_by_rel_path(project_id, rel)
                if row:
                    rows.append({**row, "logical_path": rel})
            return rows

        async def get_asset_by_rel_path(self, project_id, rel_path):
            return None

    monkeypatch.setattr(web_gateway, "require_authenticated_user", fake_require_authenticated_user)
    monkeypatch.setattr(web_gateway, "resolve_authorized_project_dir", fake_resolve_authorized_project_dir)
    monkeypatch.setattr(web_gateway, "get_assets_persistence", lambda _client: FakePersistence())
    monkeypatch.setattr(
        web_gateway,
        "gateway_log",
        lambda level, event, **fields: log_events.append((level, event, fields)),
    )

    result = asyncio.run(
        web_gateway.bridge_media_signed_url(
            "project_1",
            object(),
            kind="frames",
            filename="f_001_gen.png",
        )
    )

    assert result["pending"] is True
    assert result["signedUrl"] is None
    assert log_events == [
        (
            logging.INFO,
            "media_signed_url_db_pending",
            {
                "project_id": "project_1",
                "kind": "frames",
                "filename": "f_001_gen.png",
                "candidates": ["frames/composed/f_001_gen.png"],
            },
        )
    ]


def test_user_media_upload_uses_video_content_type(tmp_path, monkeypatch) -> None:
    clip = tmp_path / "frame_001.mp4"
    clip.write_bytes(b"mp4 bytes")
    uploaded: dict[str, str] = {}

    monkeypatch.setattr(media_mirror, "is_available", lambda: True)

    async def fake_post(url, headers, content):
        uploaded["content_type"] = headers["Content-Type"]

        class Response:
            status_code = 200
            text = ""
            request = None

        return Response()

    class FakeClient:
        async def post(self, url, headers, content):
            return await fake_post(url, headers, content)

    monkeypatch.setattr(media_mirror, "_storage_client", lambda: FakeClient())

    result = asyncio.run(
        media_mirror.upload_media_file(
            "owner_1",
            "project_1",
            "clips",
            clip,
        )
    )

    assert uploaded["content_type"] == "video/mp4"
    assert result["contentType"] == "video/mp4"


def test_ensure_bucket_accepts_supabase_wrapped_duplicate(monkeypatch) -> None:
    monkeypatch.setattr(media_mirror, "is_available", lambda: True)

    class Response:
        status_code = 400
        text = '{"statusCode":"409","code":"BucketAlreadyExists"}'
        request = None

        @staticmethod
        def json():
            return {"statusCode": "409", "code": "BucketAlreadyExists"}

    class FakeClient:
        async def post(self, url, headers, json):
            return Response()

    monkeypatch.setattr(media_mirror, "_storage_client", lambda: FakeClient())

    asyncio.run(media_mirror.ensure_bucket_exists())
