"""Validate opt-in subprocess outcomes against cloud state before queue transition."""
from __future__ import annotations

import json
import re

from pipeline.production.runs import ProductionRunError, ProductionRuns


def director_failure_fields(value: dict, *, waiting: bool = False) -> dict:
    """Project actor ownership without calling every machine failure human input."""
    status = value['status']
    if status == 'complete':
        return {'failureClass': None, 'failureCause': None, 'retryable': False, 'requiresUserInput': False}
    classification = value.get('runtime_classification') or {}
    human = (status == 'pending_review' or value.get('requires_user_input') is True
        or classification.get('requires_user_input') is True
        or value.get('repairability') == 'human_input_required') and not waiting
    machine_class = classification.get('class') or (
        'contract_validation' if str(value.get('reason_code') or '').startswith('storyatom_')
        or value.get('repairability') == 'contract_repair_required' else 'system_error')
    failure_class = ('reservation_wait' if status == 'awaiting_reservation' else 'provider_wait') if waiting else (
        'human_input' if human else machine_class)
    return {'failureClass': failure_class,
        'failureCause': value.get('reason_code') or value.get('reason') or 'ms_director_' + status,
        'retryable': waiting, 'requiresUserInput': human}


def _claim_args(binding: dict, user_id: str, job: dict) -> dict:
    return {'p_run_id': binding['run_id'], 'p_owner_user_id': user_id, 'p_job_id': job['id'],
        'p_fence_token': job['project_fence_token'], 'p_fence_version': job['project_fence_version']}


def terminal_claim(job: dict) -> dict:
    return {'job_id': job['id'], 'fence_token': job['project_fence_token'],
        'fence_version': job['project_fence_version']}


def safe_result_journal(value: dict) -> dict:
    """The pre-verification error journal never stores arbitrary subprocess text."""
    result = {key: value[key] for key in ('format', 'status', 'run_id', 'stage', 'completed', 'total')}
    error_type = value.get('error_type')
    if isinstance(error_type, str) and re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,127}', error_type):
        result['error_type'] = error_type
    if value.get('phase') == 'paid_recovery':
        result['phase'] = 'paid_recovery'
    return result


async def stop_unsubmitted_director(persistence, *, binding: dict, user_id: str, job: dict) -> dict:
    """Call only after the subprocess is gone, while this claim still owns its fence."""
    return await persistence.rpc('morpheuswire_stop_unsubmitted_production', _claim_args(binding, user_id, job))


async def reconcile_director_usage(persistence, *, binding: dict, user_id: str, project_id: str,
                                   job_key: str, current_usage_id: str | None,
                                   already_settled_ids: set[str] | None = None) -> set[str]:
    from core.economy_settlement import settle_postpaid_usage_job
    attempts = await persistence.select_rows('morpheuswire_production_attempts', filters={
        'run_id': 'eq.' + binding['run_id'], 'usage_job_id': 'not.is.null'}, columns='usage_job_id')
    usage_ids = {str(item['usage_job_id']) for item in attempts}
    if current_usage_id:
        usage_ids.add(current_usage_id)
    for usage_id in sorted(usage_ids - (already_settled_ids or set())):
        result = await settle_postpaid_usage_job(user_id, f'{project_id}:{job_key}', usage_job_id=usage_id)
        if result is None:
            raise RuntimeError('Director wallet reconciliation did not persist its settlement')
    return usage_ids


async def finish_director_usage(persistence, *, binding: dict, user_id: str, job: dict,
                                usage_ids: set[str], status: str, keep_usage_id: str | None = None) -> None:
    for usage_id in sorted(usage_ids - {keep_usage_id}):
        # The RPC rechecks every attempt/wallet and fence. Unresolved paid
        # attribution remains running even when the owner stopped the stage.
        await persistence.rpc('morpheuswire_finish_production_usage', {
            **_claim_args(binding, user_id, job), 'p_usage_job_id': usage_id, 'p_status': status})


def parse_director_result(lines: list[str], *, run_id: str, operation: str, exit_code: int) -> dict:
    values = []
    for line in lines:
        try:
            value = json.loads(line)
        except (ValueError, TypeError):
            continue
        if isinstance(value, dict) and value.get('format') == 'ms.director_runtime_result/v1':
            values.append(value)
    if len(values) != 1:
        raise ProductionRunError('Director must emit one terminal result; no legacy completion fallback is permitted')
    value = values[0]
    if value.get('run_id') != run_id or value.get('stage') != operation:
        raise ProductionRunError('Director result differs from the claimed run/stage')
    if value.get('status') not in {'complete', 'pending_review', 'awaiting_provider', 'awaiting_reservation', 'needs_input'}:
        raise ProductionRunError('Unknown director terminal state')
    if exit_code != (0 if value['status'] == 'complete' else 75):
        raise ProductionRunError('Director exit status contradicts its terminal result')
    if any(type(value.get(key)) is not int or value[key] < 0 for key in ('completed', 'total')) or value['completed'] > value['total']:
        raise ProductionRunError('Director progress must be an explicit bounded count')
    return value


async def durable_progress(persistence, *, project_id: str, user_id: str, run_id: str, operation: str) -> dict:
    runs = ProductionRuns(persistence)
    row = await runs.get(project_id=project_id, user_id=user_id, run_id=run_id)
    if operation == 'prepare':
        return {'done': int(row['status'] == 'ready'), 'expected': 1}
    table = 'morpheuswire_production_frame_slots' if operation == 'frames' else 'morpheuswire_production_clip_slots'
    slots = await persistence.select_rows(table, filters={'run_id': 'eq.' + run_id}, columns='accepted_take_id')
    return {'done': sum(bool(slot.get('accepted_take_id')) for slot in slots), 'expected': len(slots)}


async def verify_director_result(persistence, *, project_id: str, user_id: str, binding: dict, value: dict,
                                 outcome: dict | None = None, job: dict | None = None) -> dict:
    runs = ProductionRuns(persistence)
    row = await runs.get(project_id=project_id, user_id=user_id, run_id=binding['run_id'])
    budget = await runs.budget.snapshot(project_id=project_id, user_id=user_id, run_id=binding['run_id'])
    counts = await durable_progress(persistence, project_id=project_id, user_id=user_id,
        run_id=binding['run_id'], operation=binding['operation'])
    if value['status'] == 'complete':
        if not counts['expected'] or counts['done'] != counts['expected']:
            raise ProductionRunError('Director declared completion before every required cloud output was accepted')
        if (value['completed'], value['total']) != (counts['done'], counts['expected']):
            raise ProductionRunError('Director completion counts differ from durable acceptance')
        if binding['operation'] == 'clips' and row['context'].get('review_policy') == 'automatic_clear':
            if not value.get('assembly_reference'):
                raise ProductionRunError('Automatic video completion requires durable final assembly')
            from pipeline.production.autonomous_output import verify
            await verify(persistence, runs, project_id=project_id, user_id=user_id,
                run_id=binding['run_id'], reference=value['assembly_reference'])
    elif value['status'] == 'pending_review':
        if row['context'].get('review_policy') == 'automatic_clear' and binding['operation'] in {'frames', 'clips'}:
            raise ProductionRunError('Autonomous media cannot wait for a human decision')
        reviews = await runs.reviews(project_id=project_id, user_id=user_id, run_id=binding['run_id'])
        matching = [item for item in reviews if item['id'] == value.get('review_id')]
        if (not matching or matching[0]['decision'] != 'pending'
                or matching[0]['target_id'] != value.get('target_id')
                or matching[0]['revision_stamp'] != budget['revision_stamp']):
            raise ProductionRunError('Director wait has no exact pending owner review')
    elif value['status'] == 'awaiting_reservation':
        await verify_reservation_retry(persistence, runs=runs, project_id=project_id, user_id=user_id,
            binding=binding, value=value, budget=budget, job=job)
    elif value['status'] == 'awaiting_provider':
        attempts = await persistence.select_rows('morpheuswire_production_attempts', filters={
            'run_id': 'eq.' + binding['run_id'], 'status': 'in.(submitting,submitted,reconcile_required)', 'limit': '1'})
        if not attempts:
            raise ProductionRunError('Provider wait has no durable submitted or uncertain attempt')
    else:
        rejected = []
        if value.get('review_id'):
            rejected = [item for item in await runs.reviews(project_id=project_id, user_id=user_id, run_id=binding['run_id'])
                        if item['id'] == value['review_id'] and item['decision'] == 'rejected'
                        and item['revision_stamp'] == budget['revision_stamp']]
        if not value.get('diagnostic_reference') and not row['context']['prerequisites'] and not rejected:
            raise ProductionRunError('Input wait must identify durable missing prerequisites or a diagnostic')
    diagnostic = None
    if value.get('diagnostic_reference'):
        artifact, raw = await runs.cloud.read(
            project_id=project_id, user_id=user_id,
            artifact_id=value['diagnostic_reference']['artifact_id'])
        if artifact.reference() != value['diagnostic_reference']:
            raise ProductionRunError('Director diagnostic differs from its cloud reference')
        if len(raw) <= 4_000_000:
            try:
                diagnostic = json.loads(raw)
            except (ValueError, TypeError, RecursionError):
                pass
    if outcome is not None:
        from core.production_outcomes import worker_outcome
        outcome.update(worker_outcome(binding, value, diagnostic=diagnostic, verified=True))
    return counts


async def verify_reservation_retry(persistence, *, runs, project_id, user_id, binding, value, budget, job):
    """A transient reservation wait is distinct from an existing provider request."""
    ref = value.get('diagnostic_reference')
    if not isinstance(ref, dict) or not isinstance(job, dict):
        raise ProductionRunError('Reservation retry needs its exact cloud diagnostic and current claim')
    diagnostic = await runs._json(project_id, user_id, ref, 'manifest')
    if (set(diagnostic) != {'format', 'run_id', 'stage', 'target_id', 'attempt_id', 'revision_stamp',
            'job_id', 'fence_token', 'fence_version', 'request_reference', 'request_digest', 'reason', 'database_code'}
            or diagnostic['format'] != 'ms.media_reservation_retry/v1'
            or diagnostic['run_id'] != binding['run_id']
            or diagnostic['stage'] != binding['operation'] or binding['operation'] not in {'frames', 'clips'}
            or diagnostic['target_id'] != value.get('target_id') or not diagnostic['target_id']
            or diagnostic['revision_stamp'] != budget['revision_stamp']
            or diagnostic['reason'] != 'database_transaction_retry'
            or diagnostic['database_code'] not in {'55P03', '40001'}
            or diagnostic['job_id'] != job['id']
            or diagnostic['fence_token'] != job['project_fence_token']
            or diagnostic['fence_version'] != job['project_fence_version']):
        raise ProductionRunError('Reservation retry differs from its current run, revision or claim')
    from uuid import UUID
    try:
        UUID(diagnostic['attempt_id'])
    except (ValueError, TypeError, AttributeError) as exc:
        raise ProductionRunError('Reservation retry requires its exact attempted identity') from exc
    request = await runs._json(project_id, user_id, diagnostic['request_reference'], 'manifest')
    if not isinstance(request, dict) or request.get('request_digest') != diagnostic['request_digest']:
        raise ProductionRunError('Reservation retry differs from its saved request')
    await persistence.rpc('morpheuswire_validate_paid_recovery_claim', _claim_args(binding, user_id, job))
    category = 'image' if binding['operation'] == 'frames' else 'video'
    attempts = await persistence.select_rows('morpheuswire_production_attempts', filters={
        'run_id': 'eq.' + binding['run_id'], 'id': 'eq.' + diagnostic['attempt_id']})
    for attempt in attempts:
        if (attempt.get('status') != 'reserved' or attempt.get('cancel_requested')
                or attempt.get('target_id') != diagnostic['target_id'] or attempt.get('category') != category
                or attempt.get('revision_stamp') != budget['revision_stamp']
                or attempt.get('request_digest') != diagnostic['request_digest']
                or any(attempt.get(key) is not None for key in ('provider_request_id', 'receipt',
                    'response_manifest', 'terminal_receipt', 'actual_micro_usd', 'artifact', 'media_wallet',
                    'job_id', 'fence_token', 'fence_version'))):
            raise ProductionRunError('Reservation retry cannot stand in for a submitted, paid or changed request')
