"""Fenced continuation intent; queue admission follows settled worker completion."""
from __future__ import annotations

import logging
from uuid import UUID

from core.logging import log_event
from persistence.client import SupabaseRequestError
from pipeline.directing.prompts import DirectorInputError

LOGGER = logging.getLogger(__name__)


async def request_continuation(runtime, *, stage: str) -> dict | None:
    if runtime.context.get('review_policy') != 'automatic_clear':
        return None
    if stage not in {'prepare', 'frames', 'clips'}:
        raise DirectorInputError('Automatic continuation requires a recognized production stage')
    result = await runtime.client.rpc('morpheuswire_request_automatic_continuation', {
        'p_run_id': str(UUID(runtime.identity['run_id'])),
        'p_owner_user_id': str(UUID(runtime.identity['user_id'])), 'p_stage': stage,
        **{'p_' + key: value for key, value in runtime.fence.items()}})
    expected = {**runtime.identity, 'owner_user_id': runtime.identity['user_id'],
        'from_stage': stage, 'next_stage': {'prepare': 'frames', 'frames': 'clips', 'clips': 'export'}[stage],
        'source_job_id': runtime.fence['job_id'], 'source_usage_job_id': runtime.context['usage_job_id'],
        'source_fence_token': runtime.fence['fence_token'], 'source_fence_version': runtime.fence['fence_version']}
    expected.pop('user_id')
    if not isinstance(result, dict) or any(result.get(key) != value for key, value in expected.items()):
        raise DirectorInputError('Automatic continuation differs from its exact completed stage and usage')
    try:
        UUID(result['id'])
    except (ValueError, TypeError, KeyError, AttributeError) as exc:
        raise DirectorInputError('Automatic continuation has no durable identity') from exc
    return result


async def advance_ready_continuations(persistence, *, worker_revision: str):
    """Idempotent server-side admission, also called by the normal cold sweep.

    The RPC verifies predecessor terminal job, actual settled usages, current
    run/policy/authoring and project availability. This helper never queues a
    locally inferred job or mints a grant. A waiting result retains its intent.
    """
    if (not isinstance(worker_revision, str) or not 1 <= len(worker_revision) <= 12
            or worker_revision.lower() in {'dev', 'unknown'}):
        raise DirectorInputError('Automatic continuation requires the deployed worker revision')
    return await persistence.rpc('morpheuswire_advance_pending_automatic_continuations', {
        'p_worker_revision': worker_revision, 'p_limit': 20})


async def advance_after_completion(persistence, *, worker_revision: str):
    """A queue outage cannot turn an already settled completed stage into failure."""
    try:
        return await advance_ready_continuations(persistence, worker_revision=worker_revision)
    except (SupabaseRequestError, DirectorInputError) as exc:
        log_event(LOGGER, logging.WARNING, 'worker_automatic_continuation_deferred',
            error_type=type(exc).__name__)
        return {'status': 'deferred', 'reason': 'durable_intent_waits_for_worker_sweep'}
