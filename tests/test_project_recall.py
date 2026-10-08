from __future__ import annotations

import hashlib
import json
import time
from copy import deepcopy

import pytest

from core.project_recall import ProjectRecallService, READ_SCOPE, RecallError, RecallPrincipal

OWNER = '00000000-0000-4000-8000-000000000001'
OTHER = '00000000-0000-4000-8000-000000000002'
STORY = json.dumps({'nodes': [{'cid': 'scene_one', 'text': 'The river remembers.'}]}).encode()
STORY_SHA = hashlib.sha256(STORY).hexdigest()
MEDIA_SHA = hashlib.sha256(b'fixture image').hexdigest()


def principal(user=OWNER, scopes=frozenset({READ_SCOPE}), expires=None):
    return RecallPrincipal(user, scopes, int(time.time()) + 300 if expires is None else expires)


class Repository:
    def __init__(self):
        self.project = {'id': 'project-one', 'owner_user_id': OWNER, 'name': 'River', 'status': 'draft'}
        self.rows = {
            'story-one': {'id': 'story-one', 'project_id': 'project-one',
                          'logical_path': 'story_atom/river/graph/project_graph.json',
                          'content_type': 'application/json', 'checksum_sha256': STORY_SHA,
                          'storage_bucket': 'project-assets',
                          'storage_object_path': 'project-one/story_atom/river/graph/project_graph.json'},
            'media-one': {'id': 'media-one', 'project_id': 'project-one',
                          'logical_path': 'media/frames/river.png', 'content_type': 'image/png',
                          'checksum_sha256': MEDIA_SHA, 'storage_bucket': 'project-assets',
                          'storage_object_path': f'project-one/.objects/frame_image/{MEDIA_SHA}.png'},
        }
        self.bytes = STORY
        self.calls = []
        self.revoke_on_read = False
        self.change_on_read = False

    async def list_owned_projects(self, owner_id, limit, offset):
        self.calls.append('list_projects')
        rows = [self.project] if self.project and self.project['owner_user_id'] == owner_id else []
        return deepcopy(rows[offset:offset + limit])

    async def get_owned_project(self, owner_id, project_id):
        self.calls.append('authorize')
        return deepcopy(self.project)  # Deliberately untrusted adapter: service checks owner AND id.

    async def list_assets(self, project_id, limit, offset):
        self.calls.append('list_assets')
        return deepcopy(list(self.rows.values())[offset:offset + limit])

    async def get_asset(self, project_id, asset_id):
        self.calls.append('get_asset')
        return deepcopy(self.rows.get(asset_id))

    async def read_asset_bytes(self, asset, max_bytes):
        self.calls.append('read_bytes')
        if self.revoke_on_read:
            self.project = None
        if self.change_on_read:
            self.rows['story-one']['checksum_sha256'] = 'f' * 64
        return self.bytes

    async def sign_asset(self, asset, ttl_seconds):
        self.calls.append(('sign', ttl_seconds))
        return 'https://storage.example/storage/v1/object/sign/project-assets/' + asset['storage_object_path'] + '?token=fixture'


@pytest.fixture
def setup():
    repository = Repository()
    return repository, ProjectRecallService(repository)


async def test_read_records_do_not_invent_revisions_or_execution(setup):
    repository, service = setup
    result = await service.get_project(principal(), 'project-one')
    assert result['project']['revision'] is None
    assert result['current_story_status'] == 'requires_authoritative_source_pin'
    assert result['project']['listing_status'] == 'draft'
    assert repository.calls == ['authorize']


@pytest.mark.parametrize('who,code', [
    (principal(OTHER), 'project_not_found'),
    (principal(user='not-a-user'), 'authentication_required'),
    (principal(expires=1), 'authentication_required'),
    (principal(scopes=frozenset()), 'insufficient_scope'),
])
async def test_unauthorized_actor_cannot_reach_assets(setup, who, code):
    repository, service = setup
    with pytest.raises(RecallError, match=code):
        await service.list_assets(who, 'project-one')
    assert 'list_assets' not in repository.calls


@pytest.mark.parametrize('identifier', ['../private', '/etc/passwd', 'C:\\secret', 'p&owner_user_id=eq.other', 'p%2Fq', 'p,q'])
async def test_untrusted_identifiers_are_not_paths_or_filters(setup, identifier):
    repository, service = setup
    with pytest.raises(RecallError, match='invalid_identifier'):
        await service.get_project(principal(), identifier)
    assert not repository.calls


async def test_projection_recall_is_hash_pinned_and_paged(setup):
    repository, service = setup
    result = await service.read_story_snapshot(principal(), 'project-one', 'story-one', STORY_SHA, length=12)
    assert result['text'] == STORY.decode()[:12]
    assert result['next_offset'] == 12
    assert result['authority'] == 'projection_not_authoring_source'
    assert result['snapshot']['current_authority'] == 'not_established_by_asset_index'
    assert repository.calls == ['authorize', 'get_asset', 'read_bytes', 'authorize', 'get_asset']


@pytest.mark.parametrize('mode,code', [
    ('corrupt', 'asset_content_hash_mismatch'),
    ('changed', 'asset_revision_conflict'),
    ('revoked', 'project_not_found'),
])
async def test_read_reconciles_integrity_pointer_and_access(setup, mode, code):
    repository, service = setup
    if mode == 'corrupt':
        repository.bytes = b'corrupt'
    repository.change_on_read = mode == 'changed'
    repository.revoke_on_read = mode == 'revoked'
    with pytest.raises(RecallError, match=code):
        await service.read_story_snapshot(principal(), 'project-one', 'story-one', STORY_SHA)


async def test_stale_request_cannot_read_new_bytes(setup):
    repository, service = setup
    with pytest.raises(RecallError, match='asset_revision_conflict'):
        await service.read_story_snapshot(principal(), 'project-one', 'story-one', 'f' * 64)
    assert 'read_bytes' not in repository.calls


async def test_private_media_uses_immutable_reference_and_short_ttl(setup):
    repository, service = setup
    result = await service.deliver_media(principal(), 'project-one', 'media-one', MEDIA_SHA)
    assert result['expires_in_seconds'] == 300
    assert result['url'].startswith('https://storage.example/')
    assert ('sign', 300) in repository.calls
    assert result['asset']['sha256'] == MEDIA_SHA


@pytest.mark.parametrize('field,value,code', [
    ('project_id', 'other-project', 'asset_not_found'),
    ('checksum_sha256', None, 'asset_integrity_metadata_unavailable'),
    ('storage_object_path', 'other-project/image.png', 'asset_storage_namespace_mismatch'),
    ('storage_object_path', 'project-one/../image.png', 'invalid_asset_locator'),
    ('storage_object_path', 'project-one/image.png', 'immutable_media_reference_required'),
    ('content_type', 'text/html', 'not_a_deliverable_media_asset'),
    ('content_type', 'image/svg+xml', 'not_a_deliverable_media_asset'),
])
async def test_delivery_failures_do_not_sign(setup, field, value, code):
    repository, service = setup
    repository.rows['media-one'][field] = value
    with pytest.raises(RecallError, match=code):
        await service.deliver_media(principal(), 'project-one', 'media-one', MEDIA_SHA)
    assert not any(isinstance(c, tuple) and c[0] == 'sign' for c in repository.calls)


async def test_legacy_graph_and_secret_assets_are_not_story_recall(setup):
    repository, service = setup
    repository.rows['story-one']['logical_path'] = 'graph/narrative_graph.json'
    with pytest.raises(RecallError, match='not_a_story_atom_projection'):
        await service.read_story_snapshot(principal(), 'project-one', 'story-one', STORY_SHA)
    repository.rows['story-one']['logical_path'] = '.env'
    listed = await service.list_assets(principal(), 'project-one')
    assert [r['asset_id'] for r in listed['assets']] == ['media-one']


async def test_live_index_pagination_does_not_claim_snapshot_completeness(setup):
    _, service = setup
    first = await service.list_assets(principal(), 'project-one', limit=1)
    second = await service.list_assets(principal(), 'project-one', limit=1, offset=first['next_offset'])
    assert len(first['assets']) == len(second['assets']) == 1
    assert second['next_offset'] is None
    assert first['pagination_consistency'] == 'live_index_not_snapshot'


@pytest.mark.parametrize('limit,offset', [(0, 0), (101, 0), (1, -1), (True, 0)])
async def test_page_bounds(setup, limit, offset):
    _, service = setup
    with pytest.raises(RecallError, match='invalid_pagination'):
        await service.list_projects(principal(), limit, offset)
