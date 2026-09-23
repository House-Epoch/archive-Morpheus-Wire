from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from pipeline.production.execution_state import execution_state


@pytest.mark.asyncio
@pytest.mark.parametrize('job_key, message', [
    ('video_generation', 'Preparing video production'),
    ('frame_generation', 'Preparing frame production'),
])
async def test_unregistered_media_lane_is_preparation_not_zero_of_zero(job_key, message):
    client = SimpleNamespace(select_rows=AsyncMock(return_value=[]),
        rpc=AsyncMock(return_value={'moments': [], 'revision_stamp': {}, 'finished': None}))
    state = await execution_state(client,
        run={'run_id': 'run', 'owner_user_id': 'owner', 'status': 'ready', 'context': {}},
        budget={'plan': {'video_enabled': True, 'runaway_request_fuse': 0}}, diagnostic=None,
        jobs=[{'status': 'running', 'job_key': job_key, 'payload': {}}])
    assert state['status'] == 'preparing'
    assert state['message'] == message
    assert state['requires_user_action'] is False


@pytest.mark.asyncio
@pytest.mark.parametrize('job_status', ['queued', 'running'])
async def test_pending_original_request_is_recovery_not_a_new_render(job_status):
    client = SimpleNamespace(select_rows=AsyncMock(return_value=[]),
        rpc=AsyncMock(return_value={'moments': [], 'revision_stamp': {}, 'finished': None}))
    state = await execution_state(client,
        run={'run_id': 'run', 'owner_user_id': 'owner', 'status': 'ready', 'context': {}},
        budget={'plan': {'video_enabled': True, 'runaway_request_fuse': 2}}, diagnostic=None,
        jobs=[{'status': job_status, 'job_key': 'frame_generation',
            'payload': {'ms_director_result': {'status': 'awaiting_provider'}}}])
    assert state['status'] == 'recovering'
    assert state['requires_user_action'] is False
    assert 'no duplicate' in state['message']
    assert client.select_rows.await_count == 1


@pytest.mark.asyncio
async def test_terminal_worker_stop_is_not_presented_as_a_new_error():
    client = SimpleNamespace(select_rows=AsyncMock(return_value=[]),
        rpc=AsyncMock(return_value={'moments': [], 'revision_stamp': {}, 'finished': None}))
    state = await execution_state(client,
        run={'run_id': 'run', 'owner_user_id': 'owner', 'status': 'pending_preparation', 'context': {}},
        budget={'plan': {'video_enabled': True, 'runaway_request_fuse': 2}}, diagnostic=None,
        jobs=[{'status': 'error', 'cancel_requested': True, 'job_key': 'production_prepare',
            'message': 'Stopped by user', 'payload': {}}])
    assert state['status'] == 'stopped'
    assert state['requires_user_action'] is False
