"""Ending an idle failed plan reaches the fenced, unpaid cleanup worker."""
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from core.cloud_errors import SupabaseRequestError
from pipeline.production.runs import ProductionRunError, ProductionRuns


@pytest.mark.asyncio
@pytest.mark.parametrize('failure,code,has_job,queued', [
    ('production_close_unsettled_usage', 'P0001', True, True),
    ('production_close_unsettled_usage', 'P0001', False, False),
    ('production_context_revision_conflict', 'P0001', True, False),
    ('production_close_active_work', 'P0001', True, False),
    ('production_close_unsettled_usage', None, True, False),
])
async def test_close_only_queues_cleanup_for_owned_parked_unsettled_plan(failure, code, has_job, queued):
    owner, run, job = (str(uuid4()) for _ in range(3))
    error = SupabaseRequestError(failure, database_code=code)
    db = SimpleNamespace(enabled=True, rpc=AsyncMock(side_effect=[error, {'status': 'queued'}]),
        select_rows=AsyncMock(return_value=[{'id': job}] if has_job else []))
    service = ProductionRuns(db)
    service.get = AsyncMock(return_value={'version': 4})
    with pytest.raises(ProductionRunError if queued else SupabaseRequestError):
        await service.close(project_id='project', user_id=owner, run_id=run,
            expected_version=4, reason='Replace expired plan')
    service.get.assert_awaited_once_with(project_id='project', user_id=owner, run_id=run)
    assert db.rpc.await_count == (2 if queued else 1)
    if queued:
        assert db.rpc.await_args.args == ('morpheuswire_request_production_stop', {
            'p_run_id': run, 'p_owner_user_id': owner, 'p_original_job_id': job})
        filters = db.select_rows.await_args.kwargs['filters']
        assert filters['owner_user_id'] == 'eq.' + owner
        assert filters['payload->ms_director->>run_id'] == 'eq.' + run
        assert filters['status'] == 'eq.error'


@pytest.mark.asyncio
async def test_reconciled_plan_closes_without_starting_any_worker():
    db = SimpleNamespace(enabled=True, rpc=AsyncMock(return_value={'status': 'closed'}), select_rows=AsyncMock())
    service = ProductionRuns(db)
    service.get = AsyncMock()
    assert await service.close(project_id='project', user_id=str(uuid4()), run_id=str(uuid4()),
        expected_version=4, reason='Replace expired plan') == {'status': 'closed'}
    db.select_rows.assert_not_awaited()
    assert db.rpc.await_count == 1

