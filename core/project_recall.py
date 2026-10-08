"""Surface-neutral, strictly read-only project and Story Atom recall.

Adapters supply a verified principal and an owner-scoped repository. This module
has no workflow, purchase, recovery, graph-write, or local-path capability.
The response envelope is not a new persistent project or narrative model.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from dataclasses import dataclass
from typing import Any, Callable, Protocol
from urllib.parse import urlsplit
from uuid import UUID

READ_SCOPE = 'morpheus:read'
_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,199}\Z')
_SHA = re.compile(r'[a-f0-9]{64}\Z')
_MEDIA_TYPES = frozenset({
    'image/png', 'image/jpeg', 'image/webp', 'image/gif',
    'video/mp4', 'video/webm', 'audio/mpeg', 'audio/mp4',
    'audio/wav', 'audio/x-wav', 'audio/ogg', 'application/pdf',
})
MAX_STORY_BYTES = 32 * 1024 * 1024


class RecallError(ValueError):
    def __init__(self, code: str, status: int = 400):
        self.code, self.status = code, status
        super().__init__(code)


@dataclass(frozen=True)
class RecallPrincipal:
    user_id: str
    scopes: frozenset[str]
    expires_at: int

    def require_read(self) -> str:
        try:
            canonical = str(UUID(self.user_id))
            if canonical != self.user_id:
                raise ValueError("Noncanonical account ID")
        except (ValueError, TypeError, AttributeError):
            raise RecallError('authentication_required', 401) from None
        if type(self.expires_at) is not int or self.expires_at <= time.time():
            raise RecallError('authentication_required', 401)
        if READ_SCOPE not in self.scopes:
            raise RecallError('insufficient_scope', 403)
        return self.user_id


class RecallRepository(Protocol):
    async def list_owned_projects(self, owner_id: str, limit: int, offset: int) -> list[dict[str, Any]]: ...
    async def get_owned_project(self, owner_id: str, project_id: str) -> dict[str, Any] | None: ...
    async def list_assets(self, project_id: str, limit: int, offset: int) -> list[dict[str, Any]]: ...
    async def get_asset(self, project_id: str, asset_id: str) -> dict[str, Any] | None: ...
    async def read_asset_bytes(self, asset: dict[str, Any], max_bytes: int) -> bytes: ...
    async def sign_asset(self, asset: dict[str, Any], ttl_seconds: int) -> str: ...


def identifier(value: str) -> str:
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise RecallError('invalid_identifier')
    return value


def _page(limit: int, offset: int) -> None:
    if type(limit) is not int or type(offset) is not int or not 1 <= limit <= 100 or not 0 <= offset <= 1_000_000:
        raise RecallError('invalid_pagination')


def _logical_parts(value: Any) -> list[str]:
    if (not isinstance(value, str) or not value or len(value) > 2048
            or any(ord(c) < 32 or ord(c) == 127 for c in value)
            or any(c in value for c in ('\\', '%', ':'))):
        raise RecallError('invalid_asset_locator', 503)
    parts = value.split('/')
    if any(p in ('', '.', '..') for p in parts):
        raise RecallError('invalid_asset_locator', 503)
    return parts


def asset_role(row: dict[str, Any]) -> str | None:
    try:
        parts = _logical_parts(row.get('logical_path'))
    except RecallError:
        return None
    if parts[0] == 'story_atom' and len(parts) >= 3:
        if parts[-1] == 'store.db':
            return 'story_source_reference'
        if len(parts) >= 4 and parts[-2] == 'graph' and re.fullmatch(r'project_graph(?:\.[A-Za-z0-9_-]+)?\.json', parts[-1]):
            return 'story_projection'
    if row.get('content_type') in _MEDIA_TYPES:
        return 'media'
    return None


def _project_summary(row: dict[str, Any]) -> dict[str, Any]:
    revision = row.get('revision')
    if isinstance(revision, bool) or not isinstance(revision, (str, int)):
        revision = None
    metadata_revision = row.get('metadata_revision')
    if type(metadata_revision) is not int or not 0 <= metadata_revision <= 9_007_199_254_740_991:
        metadata_revision = None
    return {
        'project_id': row['id'], 'name': row.get('name'),
        'metadata_revision': metadata_revision,
        'metadata_revision_status': 'recorded' if metadata_revision is not None else 'unavailable',
        'listing_status': row.get('status'), 'created_at': row.get('created_at'),
        'updated_at': row.get('updated_at'), 'revision': revision,
        'revision_status': 'recorded' if revision is not None else 'unavailable',
    }


def _asset_summary(row: dict[str, Any]) -> dict[str, Any]:
    return {
        'asset_id': row['id'], 'project_id': row['project_id'],
        'logical_path': row['logical_path'], 'role': asset_role(row),
        'content_type': row.get('content_type'), 'sha256': row.get('checksum_sha256'),
        'updated_at': row.get('updated_at'),
        'current_authority': 'not_established_by_asset_index',
    }


class ProjectRecallService:
    def __init__(self, repository: RecallRepository, *, storage_path_encoder: Callable[[str], str] | None = None):
        self.repository = repository
        # Explicitly injected publisher codec, never inferred from returned asset paths.
        # The cloud adapter reuses the existing Assets publisher implementation.
        self.storage_path_encoder = storage_path_encoder or (lambda path: path)

    async def _authorize(self, principal: RecallPrincipal, project_id: str) -> dict[str, Any]:
        owner = principal.require_read()
        identifier(project_id)
        row = await self.repository.get_owned_project(owner, project_id)
        if not row or row.get('owner_user_id') != owner or row.get('id') != project_id:
            # Conceal the difference between nonexistent and another user's project.
            raise RecallError('project_not_found', 404)
        return row

    async def list_projects(self, principal: RecallPrincipal, limit: int = 50, offset: int = 0) -> dict[str, Any]:
        owner = principal.require_read()
        _page(limit, offset)
        rows = await self.repository.list_owned_projects(owner, limit + 1, offset)
        if not isinstance(rows, list) or any(not isinstance(r, dict) or r.get('owner_user_id') != owner for r in rows):
            raise RecallError('ownership_repository_mismatch', 503)
        for row in rows:
            identifier(row.get('id'))
        return {'envelope_schema_version': 1, 'projects': [_project_summary(r) for r in rows[:limit]],
                'next_offset': offset + limit if len(rows) > limit else None,
                'pagination_consistency': 'live_index_not_snapshot'}

    async def get_project(self, principal: RecallPrincipal, project_id: str) -> dict[str, Any]:
        row = await self._authorize(principal, project_id)
        return {'envelope_schema_version': 1, 'project': _project_summary(row),
                'story_model': 'Story Atom', 'read_only': True,
                'current_story_revision': None,
                'current_story_status': 'requires_authoritative_source_pin'}

    async def list_assets(self, principal: RecallPrincipal, project_id: str,
                          limit: int = 50, offset: int = 0) -> dict[str, Any]:
        await self._authorize(principal, project_id)
        _page(limit, offset)
        rows = await self.repository.list_assets(project_id, limit + 1, offset)
        if not isinstance(rows, list) or any(not isinstance(r, dict) or r.get('project_id') != project_id for r in rows):
            raise RecallError('asset_repository_mismatch', 503)
        visible = [_asset_summary(r) for r in rows[:limit] if r.get('id') and asset_role(r)]
        await self._authorize(principal, project_id)
        return {'envelope_schema_version': 1, 'assets': visible,
                'next_offset': offset + limit if len(rows) > limit else None,
                'pagination_consistency': 'live_index_not_snapshot',
                'selection': 'explicit_asset_id_and_hash_required',
                'note': 'An asset index does not prove which source or projection is current.'}

    async def _asset(self, principal: RecallPrincipal, project_id: str,
                     asset_id: str, expected_sha256: str) -> dict[str, Any]:
        project = await self._authorize(principal, project_id)
        identifier(asset_id)
        if not isinstance(expected_sha256, str) or not _SHA.fullmatch(expected_sha256):
            raise RecallError('expected_sha256_required')
        row = await self.repository.get_asset(project_id, asset_id)
        if not row or row.get('id') != asset_id or row.get('project_id') != project_id:
            raise RecallError('asset_not_found', 404)
        if not _SHA.fullmatch(str(row.get('checksum_sha256') or '')):
            raise RecallError('asset_integrity_metadata_unavailable', 503)
        if row['checksum_sha256'] != expected_sha256:
            raise RecallError('asset_revision_conflict', 409)
        _logical_parts(row.get('logical_path'))
        parts = _logical_parts(row.get('storage_object_path'))
        owner = principal.require_read()
        namespaces = []
        for prefix in (project_id, f'{owner}/{project_id}'):
            namespaces.extend((_logical_parts(prefix), _logical_parts(self.storage_path_encoder(prefix))))
        registered = project.get('storage_prefix')
        if registered:
            prefix = _logical_parts(registered)
            # An owner-scoped registered prefix is authoritative, not a model input.
            # Unscoped arbitrary prefixes are not admitted as aliases.
            if prefix[0] == owner and len(prefix) >= 2:
                namespaces.append(prefix)
        if not any(len(parts) > len(prefix) and parts[:len(prefix)] == prefix for prefix in namespaces):
            raise RecallError('asset_storage_namespace_mismatch', 503)
        return row

    async def read_story_snapshot(self, principal: RecallPrincipal, project_id: str,
                                  asset_id: str, expected_sha256: str,
                                  offset: int = 0, length: int = 8000) -> dict[str, Any]:
        if type(offset) is not int or type(length) is not int or not 0 <= offset <= MAX_STORY_BYTES or not 1 <= length <= 16000:
            raise RecallError('invalid_text_range')
        row = await self._asset(principal, project_id, asset_id, expected_sha256)
        if asset_role(row) != 'story_projection':
            raise RecallError('not_a_story_atom_projection', 400)
        data = await self.repository.read_asset_bytes(row, MAX_STORY_BYTES)
        if len(data) > MAX_STORY_BYTES:
            raise RecallError('story_snapshot_too_large', 413)
        if hashlib.sha256(data).hexdigest() != expected_sha256:
            raise RecallError('asset_content_hash_mismatch', 409)
        try:
            text = data.decode('utf-8-sig')
            graph = json.loads(text)
        except (UnicodeError, ValueError, RecursionError):
            raise RecallError('invalid_story_atom_projection', 503) from None
        if not isinstance(graph, dict) or not isinstance(graph.get('nodes'), list):
            raise RecallError('invalid_story_atom_projection', 503)
        await self._asset(principal, project_id, asset_id, expected_sha256)
        end = min(len(text), offset + length)
        return {'envelope_schema_version': 1, 'snapshot': _asset_summary(row),
                'story_model': 'Story Atom', 'authority': 'projection_not_authoring_source',
                'text': text[offset:end], 'offset_unit': 'unicode_codepoints',
                'offset': offset, 'total_characters': len(text),
                'next_offset': end if end < len(text) else None}

    async def deliver_media(self, principal: RecallPrincipal, project_id: str,
                            asset_id: str, expected_sha256: str) -> dict[str, Any]:
        row = await self._asset(principal, project_id, asset_id, expected_sha256)
        if asset_role(row) != 'media':
            raise RecallError('not_a_deliverable_media_asset')
        parts = _logical_parts(row['storage_object_path'])
        object_markers = {'.objects', self.storage_path_encoder('.objects')}
        if (len(parts) < 4 or parts[-3] not in object_markers
                or not (parts[-1] == expected_sha256 or parts[-1].startswith(expected_sha256 + '.'))):
            # Never bless an old mutable locator as an immutable media receipt.
            raise RecallError('immutable_media_reference_required', 409)
        url = await self.repository.sign_asset(row, ttl_seconds=300)
        parsed = urlsplit(url)
        if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password or parsed.fragment:
            raise RecallError('invalid_delivery_url', 503)
        await self._asset(principal, project_id, asset_id, expected_sha256)
        return {'envelope_schema_version': 1, 'asset': _asset_summary(row),
                'url': url, 'expires_in_seconds': 300,
                'delivery': 'short_lived_bearer_link',
                'revocation': 'project_revocation_blocks_new_links; issued_links_expire_within_300_seconds',
                'integrity': 'content_addressed_reference; recipient_should_verify_sha256'}
