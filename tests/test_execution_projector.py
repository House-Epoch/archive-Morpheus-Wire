import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from observability.projector import project_batch, run_projector


@pytest.mark.asyncio
async def test_projection_failure_does_not_interrupt_concurrent_work_or_expose_error_body(caplog):
    stop = asyncio.Event()
    calls = []

    async def rpc(name, payload):
        calls.append(name)
        raise RuntimeError('Authorization: PRIVATE_PROVIDER_SECRET')

    client = SimpleNamespace(rpc=rpc)
    async def financial_work():
        await asyncio.sleep(.02)
        stop.set()
        return 'receipt persisted and settled'

    projection, financial = await asyncio.gather(
        run_projector(client, stop, interval_seconds=.005, timeout_seconds=.01), financial_work())
    assert projection is None and financial == 'receipt persisted and settled'
    assert 'morpheuswire_project_execution_outbox' in calls
    assert 'PRIVATE_PROVIDER_SECRET' not in caplog.text
    assert 'RuntimeError' in caplog.text


@pytest.mark.asyncio
async def test_projection_timeout_is_bounded_and_shutdown_does_not_wait_for_provider_work():
    stop = asyncio.Event()
    async def rpc(name, payload):
        await asyncio.sleep(60)
    task = asyncio.create_task(run_projector(SimpleNamespace(rpc=rpc), stop, interval_seconds=.001, timeout_seconds=.01))
    await asyncio.sleep(.02)
    stop.set()
    await asyncio.wait_for(task, timeout=.1)


@pytest.mark.asyncio
async def test_batch_only_calls_projection_rpcs():
    client = SimpleNamespace(rpc=AsyncMock(return_value={'projected': 1, 'failed': 0}))
    assert await project_batch(client, reconcile=True) == {'projected': 1, 'failed': 0}
    assert [call.args[0] for call in client.rpc.await_args_list] == [
        'morpheuswire_reconcile_execution_projection','morpheuswire_project_execution_outbox']
