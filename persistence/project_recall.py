"""Strict read adapter over existing project/asset tables and Assets storage.

No hydration, workflow, purchase or reconciliation on read. The domain service
authorizes the account and project before entering project-specific methods.
"""
from __future__ import annotations

import time
from typing import Any
from urllib.parse import quote, urlsplit

import httpx
from core.project_recall import RecallError, _logical_parts, identifier
from persistence.assets.core import _storage_safe_object_path

_PROJECT_COLUMNS = "id,owner_user_id,name,metadata_revision,status,storage_prefix,created_at,updated_at"
_ASSET_COLUMNS = "id,project_id,logical_path,content_type,checksum_sha256,storage_bucket,storage_object_path,updated_at"


class SupabaseRecallRepository:
    # Same pure codec used by Assets.persist_asset; do not duplicate its rules.
    storage_path_encoder = staticmethod(_storage_safe_object_path)

    def __init__(self, assets: Any):
        self.assets = assets
        self.allowed_buckets = frozenset({assets.settings.asset_bucket, assets.settings.export_bucket})
        self.origin = urlsplit(assets.settings.url)
        if (self.origin.scheme != "https" or not self.origin.hostname or self.origin.username
                or self.origin.password or self.origin.query or self.origin.fragment or self.origin.path):
            raise ValueError("Hosted recall requires a canonical HTTPS storage origin")

    async def _rows(self, table: str, columns: str, filters: dict[str, str]) -> list[dict[str, Any]]:
        try:
            # select_rows historically converts non-list responses to []; do not
            # inherit that silent success. Reuse its existing transport directly.
            response = await self.assets._request(
                "GET", f"/rest/v1/{table}", params={"select": columns, **filters},
                headers=self.assets._headers(), timeout=15.0, suppress_error_log=True)
            data = await self.assets._decode_json(response)
        except Exception as exc:
            raise RecallError("record_service_unavailable", 503) from exc
        if not isinstance(data, list) or any(not isinstance(row, dict) for row in data):
            raise RecallError("invalid_record_service_response", 503)
        return data

    async def list_owned_projects(self, owner_id: str, limit: int, offset: int) -> list[dict[str, Any]]:
        return await self._rows("user_projects", _PROJECT_COLUMNS, {
            "owner_user_id": f"eq.{owner_id}", "order": "id.asc",
            "limit": str(limit), "offset": str(offset)})

    async def get_owned_project(self, owner_id: str, project_id: str) -> dict[str, Any] | None:
        rows = await self._rows("user_projects", _PROJECT_COLUMNS, {
            "owner_user_id": f"eq.{owner_id}", "id": f"eq.{project_id}", "limit": "1"})
        return rows[0] if rows else None

    async def list_assets(self, project_id: str, limit: int, offset: int) -> list[dict[str, Any]]:
        return await self._rows("morpheuswire_project_assets", _ASSET_COLUMNS, {
            "project_id": f"eq.{project_id}", "order": "id.asc", "limit": str(limit), "offset": str(offset)})

    async def get_asset(self, project_id: str, asset_id: str) -> dict[str, Any] | None:
        rows = await self._rows("morpheuswire_project_assets", _ASSET_COLUMNS, {
            "project_id": f"eq.{project_id}", "id": f"eq.{asset_id}", "limit": "1"})
        return rows[0] if rows else None

    def _reference(self, asset: dict[str, Any]) -> tuple[str, str]:
        bucket = asset.get("storage_bucket")
        if not isinstance(bucket, str) or bucket not in self.allowed_buckets:
            raise RecallError("asset_storage_bucket_not_allowed", 503)
        project = identifier(asset.get("project_id"))
        key = asset.get("storage_object_path")
        parts = _logical_parts(key)
        project_names = {project, self.storage_path_encoder(project)}
        if not (len(parts) >= 2 and parts[0] in project_names):
            from uuid import UUID
            try:
                owner = str(UUID(parts[0]))
            except (ValueError, TypeError) as exc:
                raise RecallError("asset_storage_namespace_mismatch", 503) from exc
            if len(parts) < 3 or owner != parts[0] or parts[1] not in project_names:
                raise RecallError("asset_storage_namespace_mismatch", 503)
        return bucket, key

    async def read_asset_bytes(self, asset: dict[str, Any], max_bytes: int) -> bytes:
        bucket, key = self._reference(asset)
        url = f'{self.assets.settings.url}/storage/v1/object/authenticated/{quote(bucket, safe="")}/{quote(key, safe="/")}'
        data = bytearray()
        try:
            async with self.assets.client.stream(
                "GET", url, params={"cache_bust": str(time.time_ns())},
                headers={**self.assets._headers(), "Cache-Control": "no-cache, no-store, max-age=0"},
                timeout=20.0, follow_redirects=False,
            ) as response:
                if response.status_code != 200:
                    raise RecallError("story_storage_read_unavailable", 503)
                length = response.headers.get("content-length")
                if length is not None and int(length) > max_bytes:
                    raise RecallError("story_snapshot_too_large", 413)
                async for chunk in response.aiter_bytes():
                    if len(data) + len(chunk) > max_bytes:
                        raise RecallError("story_snapshot_too_large", 413)
                    data.extend(chunk)
        except RecallError:
            raise
        except (httpx.HTTPError, ValueError) as exc:
            raise RecallError("story_storage_read_unavailable", 503) from exc
        return bytes(data)

    async def sign_asset(self, asset: dict[str, Any], ttl_seconds: int) -> str:
        if type(ttl_seconds) is not int or not 30 <= ttl_seconds <= 300:
            raise RecallError("invalid_delivery_expiry")
        bucket, key = self._reference(asset)
        try:
            url = await self.assets.create_signed_url(
                bucket, key, expires_in=ttl_seconds, response_content_type=asset.get("content_type"))
            parsed = urlsplit(url)
        except Exception as exc:
            raise RecallError("media_delivery_unavailable", 503) from exc
        expected = f'/storage/v1/object/sign/{quote(bucket, safe="")}/{quote(key, safe="/")}'
        if ((parsed.scheme, parsed.netloc, parsed.path) != (self.origin.scheme, self.origin.netloc, expected)
                or not parsed.query or parsed.fragment or parsed.username or parsed.password):
            raise RecallError("delivery_storage_authority_mismatch", 503)
        return url
