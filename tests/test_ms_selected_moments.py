from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from pipeline.production.board import ProductionBoard


@pytest.mark.asyncio
async def test_selected_moment_snapshot_is_owner_authorized():
    run_id = str(uuid4())
    user_id = str(uuid4())
    board = ProductionBoard.__new__(ProductionBoard)
    board.cloud = SimpleNamespace(authorize=AsyncMock())
    snapshot = {'project_id': 'project', 'run_id': run_id, 'moments': [], 'finished': None}
    board.client = SimpleNamespace(rpc=AsyncMock(return_value=snapshot))

    assert await board.director_moment_snapshot(project_id='project', user_id=user_id, run_id=run_id) == snapshot
    board.cloud.authorize.assert_awaited_once_with('project', user_id)
    name, args = board.client.rpc.await_args.args
    assert name == 'morpheuswire_director_moment_snapshot'
    assert args == {'p_run_id': run_id, 'p_owner_user_id': user_id}


@pytest.mark.asyncio
async def test_selected_moment_snapshot_rejects_another_project():
    run_id = str(uuid4())
    board = ProductionBoard.__new__(ProductionBoard)
    board.cloud = SimpleNamespace(authorize=AsyncMock())
    board.client = SimpleNamespace(rpc=AsyncMock(return_value={'project_id': 'other', 'run_id': run_id}))

    with pytest.raises(ValueError, match='does not belong'):
        await board.director_moment_snapshot(project_id='project', user_id=str(uuid4()), run_id=run_id)


@pytest.mark.asyncio
async def test_finish_is_bound_to_revision_and_active_fence():
    run_id, user_id = str(uuid4()), str(uuid4())
    job_id, token = str(uuid4()), str(uuid4())
    board = ProductionBoard.__new__(ProductionBoard)
    board.client = SimpleNamespace(rpc=AsyncMock(return_value={'run_id': run_id}))
    result = await board.mark_director_finished(
        project_id='project', user_id=user_id, run_id=run_id, revision_stamp={'board_revision': 'board'},
        frame_budget=4, decision_reference={'decision_id': 'director-finished'}, job_id=job_id,
        fence_token=token, fence_version=9)

    assert result == {'run_id': run_id}
    name, args = board.client.rpc.await_args.args
    assert name == 'morpheuswire_finish_director_turn'
    assert args['p_decision_reference'] == {'decision_id': 'director-finished'}
    assert args['p_frame_budget'] == 4
    assert args['p_job_id'] == job_id and args['p_fence_token'] == token and args['p_fence_version'] == 9
