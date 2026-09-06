from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from pipeline.production.execution_state import execution_state


@pytest.mark.asyncio
@pytest.mark.parametrize('job_status', ['queued', 'running'])
async def test_pending_original_request_is_recovery_not_a_new_render(job_status):
    client = SimpleNamespace(select_rows=AsyncMock(return_value=[]))
    state = await execution_state(client,
        run={'run_id': 'run', 'status': 'ready', 'context': {'review_policy': 'automatic_clear'}},
        budget={'plan': {'video_attempt_cap': 3}}, reviews=[], diagnostic=None,
        jobs=[{'status': job_status, 'job_key': 'frame_generation',
            'payload': {'ms_director_result': {'status': 'awaiting_provider'}}}])
    assert state['status'] == 'recovering'
    assert state['requires_user_action'] is False
    assert 'no duplicate' in state['message']
    assert client.select_rows.await_count == 2


@pytest.mark.asyncio
async def test_terminal_worker_stop_is_not_presented_as_a_new_error():
    client = SimpleNamespace(select_rows=AsyncMock(return_value=[]))
    state = await execution_state(client,
        run={'run_id': 'run', 'status': 'pending_preparation', 'context': {'review_policy': 'automatic_clear'}},
        budget={'plan': {'video_attempt_cap': 3}}, reviews=[], diagnostic=None,
        jobs=[{'status': 'error', 'cancel_requested': True, 'job_key': 'production_prepare',
            'message': 'Stopped by user', 'payload': {}}])
    assert state['status'] == 'stopped'
    assert state['requires_user_action'] is False
