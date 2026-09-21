"""Accepted-frame reads compose locked fields without rewriting the reply."""
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from pipeline.production.board import digest
from pipeline.production.frame_metadata import accepted_frame_metadata


@pytest.mark.asyncio
async def test_metadata_composes_the_stored_reply_without_rewriting_it(monkeypatch):
    intent = {
        'frame_id': 'frame-1',
        'chr_ids': ['chr_mara'],
        'director_contract_version': 'storyatom.director_semantics/v2',
    }
    shot = {'shot_size': 'close'}
    envelope = {
        'status': 'ready',
        'agent_role': 'image_director',
        'result': {
            'director_contract_version': 'storyatom.director_semantics/v2',
            'shot': shot,
            'visible_variant_ids': ['var-1'],
        },
    }
    composed = {
        'frame_id': 'frame-1',
        'intent_sha256': digest(intent),
        'shot': {'shot_size': 'close', 'action': 'holds the lantern'},
        'visible_variant_ids': ['var-1'],
    }
    restore = AsyncMock(return_value='prepared')
    validate = AsyncMock(return_value=composed)
    monkeypatch.setattr('pipeline.directing.media.restore_image_director', restore)
    monkeypatch.setattr('pipeline.directing.decision.validate_image_direction', validate)
    board = SimpleNamespace(
        _json=AsyncMock(return_value=envelope),
        cloud='cloud',
        limits='limits',
    )
    catalog = {'entries': [{'entity_id': 'ent-1', 'variants': [
        {'variant_id': 'var-1', 'component_ids': ['state_dusk']}]}]}
    slot = {'accepted_take_id': 'take-1', 'acceptance': {'id': 'take-1', 'record': {
        'input': {'artifact_id': 'input'}, 'direction': {'artifact_id': 'dir'}}}}

    result = await accepted_frame_metadata(
        board=board, project_id='project', user_id='user', slot=slot, intent=intent, catalog=catalog)

    restore.assert_awaited_once()
    assert restore.await_args.kwargs['input_reference'] == {'artifact_id': 'input'}
    validate.assert_awaited_once()
    assert validate.await_args.args == ('prepared', envelope)
    assert 'action' not in shot
    assert result['variant_ids'] == ['var-1']
    assert result['state_ids'] == ['state_dusk']
