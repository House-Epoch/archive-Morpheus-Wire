from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from web.frame_context_recovery import saved_frame_context


@pytest.mark.asyncio
async def test_historical_slot_diagnostic_does_not_offer_frame_resume():
    runs = SimpleNamespace(
        client=SimpleNamespace(select_rows=AsyncMock()),
        budget=SimpleNamespace(snapshot=AsyncMock()),
        _json=AsyncMock(),
    )
    run = {'run_id': 'run', 'context': {'refs': {'coverage': {'artifact_id': 'old'}}}}
    detail = {
        'format': 'ms.director_runtime_diagnostic/v1',
        'run_id': 'run',
        'stage': 'frames',
        'revision_stamp': {'coverage_revision': 'old'},
    }

    result = await saved_frame_context(
        runs,
        project_id='project',
        user_id='owner',
        run=run,
        job={'job_key': 'frame_generation', 'status': 'error'},
        result={'run_id': 'run', 'stage': 'frames'},
        detail=detail,
    )

    assert result is None
    runs.client.select_rows.assert_not_awaited()
    runs.budget.snapshot.assert_not_awaited()
    runs._json.assert_not_awaited()
