"""Validate opt-in subprocess outcomes against cloud state before queue transition."""
from __future__ import annotations

import json
import re

from pipeline.production.runs import ProductionRunError, ProductionRuns


def director_failure_fields(value: dict, *, waiting: bool = False) -> dict:
    """Project actor ownership without calling every machine failure human input."""
    status = value['status']
    if status in {'complete', 'generated'}:
        return {'failureClass': None, 'failureCause': None, 'retryable': False, 'requiresUserInput': False}
    classification = value.get('runtime_classification') or {}
    human = (value.get('requires_user_input') is True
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
                                   already_settled_ids: set[str] | None = None,
                                   settlement_summary: dict | None = None) -> set[str]:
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
        charged = int(result.get('charged_credits') or result.get('actual_credits') or 0)
        actual_cost = float(result.get('actual_base_cost_usd') or result.get('billable_usd') or 0.0)
        if charged or actual_cost:
            route = result.get('cost_route') or result.get('cost_basis')
            await persistence.rpc('morpheuswire_append_progressive_run_event', {
                'p_run_id': binding['run_id'],
                'p_event_id': 'director_cost_reconciled:' + usage_id,
                'p_kind': 'director_cost_settled',
                'p_operation_id': 'reconciled:' + usage_id,
                'p_usage_job_id': usage_id,
                'p_metadata': {'format': 'ms.director_cost_settled/v1', 'settlement': {
                    'usageJobId': usage_id, 'attemptId': 'reconciled:' + usage_id,
                    'operationId': 'reconciled:' + usage_id,
                    'creditFee': charged, 'providerActualCostUsd': actual_cost,
                    'costRoutes': [route] if route else [],
                    'components': [{'component': 'director_tokens', 'usage_job_id': usage_id,
                        'credit_fee': charged, 'provider_actual_cost_usd': actual_cost,
                        'already_settled': bool(result.get('reason') == 'no_delta')}],
                }},
            })
        if settlement_summary is not None:
            settlement_summary.setdefault('credit_fee', 0)
            settlement_summary.setdefault('provider_actual_cost_usd', 0.0)
            settlement_summary.setdefault('cost_routes', [])
            settlement_summary.setdefault('settlements', [])
            settlement_summary['credit_fee'] += charged
            settlement_summary['provider_actual_cost_usd'] += actual_cost
            route = result.get('cost_route') or result.get('cost_basis')
            if route and route not in settlement_summary['cost_routes']:
                settlement_summary['cost_routes'].append(route)
            settlement_summary['settlements'].append({
                'usage_job_id': usage_id,
                'credit_fee': charged,
                'provider_actual_cost_usd': round(actual_cost, 10),
                'cost_route': route,
            })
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
    if value.get('status') not in {'complete', 'generated', 'awaiting_provider', 'awaiting_reservation', 'needs_input'}:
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
    if operation == 'frames':
        snapshot = await persistence.rpc('morpheuswire_director_moment_snapshot', {
            'p_run_id': run_id, 'p_owner_user_id': user_id})
        moments = snapshot.get('moments') or []
        done = sum(bool(item.get('generated_media_id') and
            (item.get('generated_media') or {}).get('id') == item.get('generated_media_id')) for item in moments)
        finished = snapshot.get('finished')
        expected = done if finished else None
        if not finished:
            context = row.get('context') or {}
            plan = context.get('plan') or {}
            cap = plan.get('runaway_request_fuse')
            cap = cap // 2 if type(cap) is int else plan.get('upper_frames') or plan.get('image_attempt_cap')
            guidance = context.get('production_guidance') or {}
            desired = guidance.get('desired_frame_count')
            # Fresh film runs carry the operator's frame count in production
            # guidance even when the older plan ceiling fields are absent.
            # Falling back to ``done`` here makes a valid first generated
            # frame (1/2) look like a contract violation (1/1), after the
            # paid artifact and moment were already committed to Supabase.
            if type(desired) is int and desired >= 0:
                cap = min(cap, desired) if type(cap) is int else desired
            expected = cap if type(cap) is int and cap >= 0 else done
        return {'done': done, 'expected': expected, 'finished': bool(finished),
            'frame_budget': (finished or {}).get('frame_budget')}
    table = 'morpheuswire_production_clip_slots'
    slots = await persistence.select_rows(table, filters={'run_id': 'eq.' + run_id}, columns='generated_media_id')
    return {'done': sum(bool(slot.get('generated_media_id')) for slot in slots), 'expected': len(slots)}


async def verify_director_result(persistence, *, project_id: str, user_id: str, binding: dict, value: dict,
                                 outcome: dict | None = None, job: dict | None = None) -> dict:
    runs = ProductionRuns(persistence)
    row = await runs.get(project_id=project_id, user_id=user_id, run_id=binding['run_id'])
    budget = await runs.budget.snapshot(project_id=project_id, user_id=user_id, run_id=binding['run_id'])
    counts = await durable_progress(persistence, project_id=project_id, user_id=user_id,
        run_id=binding['run_id'], operation=binding['operation'])
    if value['status'] == 'generated':
        if binding['operation'] not in {'frames', 'clips'}:
            raise ProductionRunError('Only a media lane can report generated progress')
        if counts['done'] < 1 or (binding['operation'] == 'frames' and counts.get('finished')):
            raise ProductionRunError('Generated progress must record one unfinished durable media step')
        if (value['completed'], value['total']) != (counts['done'], counts['expected']):
            raise ProductionRunError('Generated progress counts differ from durable generated-media facts')
    elif value['status'] == 'complete':
        if binding['operation'] == 'frames':
            if value['status'] == 'complete' and not counts.get('finished'):
                raise ProductionRunError('Frame Director completion is missing its durable finished decision')
            if counts['done'] != counts['expected']:
                raise ProductionRunError('Frame Director progress differs from durable selected-moment media facts')
        elif not counts['expected'] or counts['done'] != counts['expected']:
            raise ProductionRunError('Director declared completion before every required cloud output was durably generated')
        if (value['completed'], value['total']) != (counts['done'], counts['expected']):
            raise ProductionRunError('Director completion counts differ from durable generated-media facts')
        if binding['operation'] == 'clips':
            if not value.get('assembly_reference'):
                raise ProductionRunError('Automatic video completion requires durable final assembly')
            from pipeline.production.autonomous_output import verify
            await verify(persistence, runs, project_id=project_id, user_id=user_id,
                run_id=binding['run_id'], reference=value['assembly_reference'])
    elif value['status'] == 'awaiting_reservation':
        await verify_reservation_retry(persistence, runs=runs, project_id=project_id, user_id=user_id,
            binding=binding, value=value, budget=budget, job=job)
    elif value['status'] == 'awaiting_provider':
        attempts = await persistence.select_rows('morpheuswire_production_attempts', filters={
            'run_id': 'eq.' + binding['run_id'], 'status': 'in.(submitting,submitted,reconcile_required)', 'limit': '1'})
        if not attempts:
            raise ProductionRunError('Provider wait has no durable submitted or uncertain attempt')
    else:
        if not value.get('diagnostic_reference') and not row['context']['prerequisites']:
            raise ProductionRunError('Input wait must identify durable missing prerequisites or a diagnostic')
    if value['status'] in {'generated', 'complete'} and binding['operation'] in {'frames', 'clips'}:
        observed = await persistence.rpc('morpheuswire_observed_generated_progress', {
            'p_run_id': binding['run_id'], 'p_owner_user_id': user_id,
            'p_stage': binding['operation'],
        })
        if (not isinstance(observed, dict)
                or type(observed.get('total')) is not int
                or type(observed.get('accepted')) is not int
                or observed['total'] != counts['done']
                or observed['accepted'] != counts['done']):
            raise ProductionRunError(
                'Current generated media lacks exact accepted observer proof; '
                'pause this run for operator reconciliation')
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
