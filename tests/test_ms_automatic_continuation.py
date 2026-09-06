"""Continuation service contracts; server-side queue/CAS has real SQL tests."""
import ast
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from persistence.client import SupabaseRequestError
from pipeline.directing.prompts import DirectorInputError
from pipeline.production.automatic_continuation import (
    advance_after_completion,
    advance_ready_continuations,
    request_continuation,
)
from tests.test_ms_director_runtime import setup_runtime


def prepared_runtime():
    runtime, _, _, _ = setup_runtime()
    runtime.context.update(review_policy='automatic_clear', usage_job_id=str(uuid4()))
    result = {'id': str(uuid4()), **{key: runtime.identity[key] for key in ('run_id', 'project_id')},
        'owner_user_id': runtime.identity['user_id'], 'from_stage': 'frames', 'next_stage': 'clips',
        'source_job_id': runtime.fence['job_id'], 'source_usage_job_id': runtime.context['usage_job_id'],
        'source_fence_token': runtime.fence['fence_token'], 'source_fence_version': runtime.fence['fence_version']}
    runtime.client = SimpleNamespace(rpc=AsyncMock(return_value=result))
    return runtime, result


@pytest.mark.asyncio
async def test_fenced_intent_does_not_dispatch_before_worker_finishes_usage():
    runtime, expected = prepared_runtime()
    assert await request_continuation(runtime, stage='frames') == expected
    name, params = runtime.client.rpc.await_args.args
    assert name == 'morpheuswire_request_automatic_continuation'
    assert params['p_job_id'] == runtime.fence['job_id']
    assert params['p_fence_version'] == runtime.fence['fence_version']
    assert not any('dispatch' in key or 'grant' in key for key in params)
    runtime.context['review_policy'] = 'human_every_frame'
    runtime.client.rpc.reset_mock()
    assert await request_continuation(runtime, stage='frames') is None
    runtime.client.rpc.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize('field', ['run_id', 'source_job_id', 'source_usage_job_id', 'source_fence_token', 'next_stage'])
async def test_continuation_cannot_be_rebound_to_another_source(field):
    runtime, row = prepared_runtime()
    row[field] = 'different'
    with pytest.raises(DirectorInputError, match='exact completed stage'):
        await request_continuation(runtime, stage='frames')


@pytest.mark.asyncio
async def test_failed_post_finish_dispatch_retains_intent_for_a_fresh_worker_sweep(caplog):
    # Synthetic durable RPC outcome: the queue write is withheld, then a fresh
    # worker sees the same server-side intent. No local state supplies its ID.
    queued = {'status': 'queued', 'intent_id': str(uuid4()), 'job_id': str(uuid4())}
    db = SimpleNamespace(rpc=AsyncMock(side_effect=[
        SupabaseRequestError('PRIVATE_HTTP_VALUE', status_code=503), {'results': [queued]}, {'results': [queued]}]))
    assert (await advance_after_completion(db, worker_revision='abcdef123456'))['status'] == 'deferred'
    assert await advance_ready_continuations(db, worker_revision='abcdef123456') == {'results': [queued]}
    assert await advance_after_completion(db, worker_revision='abcdef123456') == {'results': [queued]}
    assert 'PRIVATE_HTTP_VALUE' not in caplog.text
    assert all(call.args == ('morpheuswire_advance_pending_automatic_continuations',
        {'p_worker_revision': 'abcdef123456', 'p_limit': 20}) for call in db.rpc.await_args_list)


def test_real_worker_hook_follows_terminal_and_usage_closure_and_has_cold_sweep():
    source = Path('workers/supabase_pipeline_worker.py').read_text(encoding='utf-8')
    tree = ast.parse(source)
    body = next(node for node in tree.body if isinstance(node, ast.AsyncFunctionDef) and node.name == '_run_claimed_job_body')
    calls = [(node.lineno, node.func.id) for node in ast.walk(body) if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)]
    post = next(line for line, name in calls if name == 'advance_after_completion')
    assert max(line for line, name in calls if name == 'finish_director_usage' and line < post) < post
    assert max(line for line, name in calls if name == '_transition_claimed_job' and line < post) < post
    main = next(node for node in tree.body if isinstance(node, ast.AsyncFunctionDef) and node.name == 'main')
    assert any(isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
        and node.func.id == 'advance_ready_continuations' for node in ast.walk(main))
