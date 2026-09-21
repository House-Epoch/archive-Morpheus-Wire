"""Accepted-frame reads project locked shot fields without rewriting the reply."""
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from pipeline.production.board import digest
from pipeline.production.frame_metadata import accepted_frame_metadata


@pytest.mark.asyncio
async def test_metadata_projects_locked_action_and_leaves_the_stored_shot(monkeypatch):
    intent = {
        'frame_id': 'frame-1',
        'chr_ids': ['chr_mara'],
        'director_contract_version': 'storyatom.director_semantics/v2',
        'allowed_changes': ['shot_size', 'angle'],
        'base_shot': {'shot_size': 'wide', 'angle': 'authored-angle', 'action': 'holds the lantern'},
    }
    intent_sha = digest(intent)
    shot = {'shot_size': 'close', 'angle': 'model-angle'}
    envelope = {
        'status': 'ready',
        'agent_role': 'image_director',
        'result': {
            'frame_id': 'frame-1',
            'intent_sha256': intent_sha,
            'director_contract_version': 'storyatom.director_semantics/v2',
            'shot': shot,
            'visible_variant_ids': ['var-1'],
        },
    }
    seen = {}

    async def fake_contract(request):
        seen['value'] = request['value']
        seen['type'] = request['type']
        return {'ok': True}

    monkeypatch.setattr('pipeline.production.frame_metadata.contract_call', fake_contract)
    board = SimpleNamespace(_json=AsyncMock(return_value=envelope))
    catalog = {'entries': [{'entity_id': 'ent-1', 'variants': [
        {'variant_id': 'var-1', 'component_ids': ['state_dusk']}]}]}

    result = await accepted_frame_metadata(
        board=board, project_id='project', user_id='user',
        slot={'accepted_take_id': 'take-1', 'acceptance': {'id': 'take-1', 'record': {'direction': {'artifact_id': 'dir'}}}},
        intent=intent, catalog=catalog)

    assert seen['type'] == 'FrameDirectionV2'
    assert seen['value']['shot']['action'] == 'holds the lantern'
    assert seen['value']['shot']['angle'] == 'model-angle'
    assert 'action' not in shot
    assert result['variant_ids'] == ['var-1']
    assert result['state_ids'] == ['state_dusk']
