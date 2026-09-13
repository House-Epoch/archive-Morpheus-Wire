"""Canonical exceptional-retry policy for sequential Director production.

First attempt is not a retry. ``DEFAULT_MAX_RETRIES`` additional attempts are
allowed after an explicit failure reason. ``MAX_ATTEMPTS`` is therefore 4.
The durable retry index lives with the media target in Supabase; a worker
restart must not reset it.
"""
from __future__ import annotations

from typing import Final

DEFAULT_MAX_RETRIES: Final[int] = 3
MAX_ATTEMPTS: Final[int] = 1 + DEFAULT_MAX_RETRIES

RETRY_REASONS = frozenset({
    'provider_transport_failure',
    'provider_timeout',
    'malformed_director_response',
    'schema_validation_failure',
    'invalid_renderer_output',
    'media_missing',
    'hard_visual_failure',
})


def retry_index_for_attempt(attempt_number: int) -> int:
    """1-based attempt number → 0-based retry index (0 = first generation)."""
    if type(attempt_number) is not int or attempt_number < 1:
        raise ValueError('attempt_number must be a positive integer')
    return attempt_number - 1


def can_start_attempt(attempt_number: int) -> bool:
    return type(attempt_number) is int and 1 <= attempt_number <= MAX_ATTEMPTS


def repair_retry_limit(plan: dict, *, purpose: str = 'contract_repair') -> int:
    """Bound a durable repair-chain walk; SQL still admits every paid request.

    Current authorizations omit the old per-purpose allocation fields. Never
    translate through Story Atom's BudgetPlan to decide Morpheus authority.
    Legacy persisted plans retain their explicit historical limits.
    """
    from pipeline.production.spend_envelope import SPEND_AUTHORIZATION_FORMAT
    if purpose not in {'contract_repair', 'semantic_replan'}:
        raise ValueError('Unknown repair purpose')
    if not isinstance(plan, dict):
        raise ValueError('Production repair policy is missing')
    if plan.get('format') == SPEND_AUTHORIZATION_FORMAT:
        if type(plan.get('max_attempts')) is not int or plan['max_attempts'] != MAX_ATTEMPTS:
            raise ValueError('Production repair policy requires canonical max_attempts')
        return DEFAULT_MAX_RETRIES
    if plan.get('format') not in (None, ''):
        raise ValueError('Unsupported production repair policy')
    key = 'contract_repair_call_cap' if purpose == 'contract_repair' else 'semantic_replan_cap'
    limit = plan.get(key)
    if type(limit) is not int or limit < 0:
        raise ValueError('Production repair policy requires ' + key)
    return limit


def can_retry_after_failure(*, attempts_already_used: int, reason: str) -> bool:
    """True when another provider/director call is allowed after a coded failure."""
    if reason not in RETRY_REASONS:
        return False
    if type(attempts_already_used) is not int or attempts_already_used < 1:
        return False
    return attempts_already_used < MAX_ATTEMPTS
