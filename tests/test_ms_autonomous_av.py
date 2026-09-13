"""Production AV authorization and cold recovery, using synthetic cloud/provider adapters."""
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest

from pipeline.directing.av_profiles import AV, AVAuditError, EVIDENCE_SHA
from pipeline.production.autonomous_av import ProductionAVObservation
from tests.test_ms_av_observation import _observation, clip, terminal


@pytest.mark.asyncio
async def test_machine_av_uses_run_authority_and_recovers_original_paid_id(clip):
    calls = []
    def provider(request):
        calls.append(request.method)
        return httpx.Response(201, json=terminal())
    db, old, request, args = await _observation(clip, provider=provider)
    service = ProductionAVObservation(db, transport=old.transport)
    select, rpc = db.select_rows, db.rpc
    active = True
    async def rows(table, **kwargs):
        if table == 'morpheuswire_production_runs':
            return [{'status': 'ready', 'context': {'review_policy': 'automatic_clear'}}] if active else []
        return await select(table, **kwargs)
    async def call(name, payload):
        if name == service.reservation_rpc:
            return await rpc('morpheuswire_reserve_av_observation', payload)
        return await rpc(name, payload)
    db.select_rows, db.rpc = rows, call
    original = await old._read(args['project_id'], args['user_id'], request['approval_reference'])
    authority = {key: original[key] for key in ('project_id', 'owner_user_id', 'run_id', 'source_reference',
        'revision_stamp', 'evidence_reference', 'recorded_at')}
    authority.update(format='ms.production_av_authorization/v1', actor='machine', policy='automatic_clear',
        reviewer_user_id=None, automatic_acceptance=False, request_profile_ids=[AV], evidence_sha256=EVIDENCE_SHA)
    ref = await service._put(args['project_id'], args['user_id'], authority, role='manifest')
    usage = db.attempt['usage_job_id']
    del db.attempt
    args['attempt_id'] = str(uuid4())
    try:
        await service.reserve(project_id=args['project_id'], user_id=args['user_id'], run_id=args['run_id'],
            attempt_id=args['attempt_id'], input_reference=request['input_reference'],
            approval_reference=ref.reference(), request_profile_id=AV, usage_job_id=usage)
        result = await service.execute(**args)
        assert result['status'] == 'report_with_warnings'  # Paid malformed output stays unaccepted.
        active = False  # Recovery of paid output survives later policy closure.
        replacement = ProductionAVObservation(db, transport=old.transport)
        again = await replacement.execute(**args)
        assert again == result and calls == ['POST'] and len(db.settlements) == 1
        with pytest.raises(AVAuditError, match='no longer active'):
            await replacement._approval(args['project_id'], args['user_id'], args['run_id'], ref.reference(),
                request['source_reference'], for_submission=True)
    finally:
        await old.transport.aclose()
@pytest.mark.asyncio
@pytest.mark.parametrize('current', [False, True])
async def test_worker_recovers_failed_audit_chain_without_repeating_paid_work(current):
    from types import SimpleNamespace
    from uuid import UUID, uuid5
    from pipeline.production.autonomous_av import observe_clip
    run = '11111111-1111-4111-8111-111111111111'
    first = str(uuid5(UUID(run), 'production-av:clip:request'))
    second = str(uuid5(UUID(first), 'av-input-repair/v1'))
    service = SimpleNamespace(execute=AsyncMock(side_effect=[{'status': 'provider_failed'},
        {'status': 'quality_report_ready', 'output_reference': {'artifact_id': 'report'}}]))
    runtime = SimpleNamespace(identity={'run_id': run}, fence={}, av_observer=service,
        context={'plan': {'format': 'ms.spend_authorization/v1', 'max_attempts': 4} if current else {'contract_repair_call_cap': 2}}, _attempt_exists=AsyncMock(return_value=True))
    result = await observe_clip(runtime, artifact_reference={'artifact_id': 'clip'},
        input_reference={}, request_reference={'artifact_id': 'request'})
    assert result == {'status': 'ready', 'attempt_id': second, 'report_reference': {'artifact_id': 'report'}}
    assert [call.kwargs['attempt_id'] for call in service.execute.await_args_list] == [first, second]
    runtime.context['plan'] = {'contract_repair_call_cap': 0}
    service.execute.side_effect = [{'status': 'provider_failed'}]
    with pytest.raises(AVAuditError, match='exhausted'):
        await observe_clip(runtime, artifact_reference={'artifact_id': 'clip'},
            input_reference={}, request_reference={'artifact_id': 'request'})
