from __future__ import annotations

import asyncio

from persistence.assets.core import Assets
from persistence.client import SupabaseSettings


class _Response:
    def __init__(self, payload):
        self._payload = payload

    def json(self):
        return self._payload


async def test_unavailable_image_transform_is_probed_once_per_circuit_window(monkeypatch):
    assets = Assets(
        SupabaseSettings(
            url="https://example.supabase.co",
            service_role_key="service-role-test",
            asset_bucket="project-assets",
            export_bucket="project-exports",
            signed_url_ttl_seconds=3600,
        )
    )
    calls = {"transform": 0, "original": 0}

    async def request(_method, path, **_kwargs):
        if "/render/image/sign/" in path:
            calls["transform"] += 1
            raise RuntimeError("image transformation add-on is unavailable")
        calls["original"] += 1
        return _Response({"signedURL": "/object/sign/project-assets/original"})

    monkeypatch.setattr(assets, "_request", request)

    urls = await asyncio.gather(*[
        assets.create_signed_url(
            "project-assets",
            f"project/frames/frame_{index}.png",
            width=640,
        )
        for index in range(20)
    ])

    assert calls == {"transform": 1, "original": 20}
    assert all(url.startswith("https://example.supabase.co/storage/v1/") for url in urls)


async def test_missing_transform_route_is_disabled_for_process_lifetime(monkeypatch):
    assets = Assets(
        SupabaseSettings(
            url="https://example.supabase.co",
            service_role_key="service-role-test",
            asset_bucket="project-assets",
            export_bucket="project-exports",
            signed_url_ttl_seconds=3600,
        )
    )
    calls = {"transform": 0, "original": 0}

    async def request(_method, path, **_kwargs):
        if "/render/image/sign/" in path:
            calls["transform"] += 1
            raise RuntimeError(
                "Supabase request failed: POST "
                f"{path} -> 404 Route POST:/storage/v1/render/image/sign missing"
            )
        calls["original"] += 1
        return _Response({"signedURL": "/object/sign/project-assets/original"})

    monkeypatch.setattr(assets, "_request", request)
    await assets.create_signed_url("project-assets", "project/frame.png", width=640)
    # Even an artificially expired normal retry window cannot reopen a route
    # Supabase explicitly says does not exist.
    assets._image_transform_retry_at = 0.0
    await assets.create_signed_url("project-assets", "project/frame-2.png", width=640)

    assert calls == {"transform": 1, "original": 2}
