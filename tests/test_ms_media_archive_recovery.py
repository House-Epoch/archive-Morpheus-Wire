"""Cold exact-cloud media recovery with no provider access after wallet debit."""
from copy import deepcopy
from uuid import uuid4

import httpx
import pytest

from persistence.client import SupabaseRequestError, _database_code
from pipeline.production.media_execution import PaidMediaExecution
from tests.test_ms_paid_media_execution import setup


@pytest.mark.parametrize('code', ['55P03', '40001', 'P0001'])
def test_database_error_preserves_only_structured_sqlstate(code):
    response = httpx.Response(409, json={'code': code, 'message': 'private body'})
    assert _database_code(response) == code
    error = SupabaseRequestError('private', database_code=_database_code(response))
    assert error.database_code == code


@pytest.mark.parametrize('code', [None, 5, {}, [], '55P03secret', '55P0\n', '\u00e91234', '55_03'])
def test_database_error_rejects_non_sqlstate_values(code):
    assert _database_code(httpx.Response(409, json={'code': code})) is None
    assert SupabaseRequestError('private', database_code=code).database_code is None
    assert _database_code(httpx.Response(409, text='55P03')) is None


async def interrupted(monkeypatch, tmp_path, failure):
    db, service, args, transport, *_ = await setup(monkeypatch, tmp_path)
    await service.execute(**args)
    original = db.rpc
    async def broken(name, values):
        if name == 'morpheuswire_settle_media_request':
            raise failure
        return await original(name, values)
    db.rpc = broken
    return db, service, args, transport, original


@pytest.mark.asyncio
@pytest.mark.parametrize('code', ['55P03', '40001'])
async def test_transient_settlement_retries_saved_cloud_bytes_without_any_provider_method(monkeypatch, tmp_path, code):
    db, service, args, transport, original = await interrupted(monkeypatch, tmp_path,
        SupabaseRequestError('private SQL body', status_code=409, database_code=code))
    pending = await service.execute(**args)
    assert pending['status'] == 'awaiting_wallet_settlement'
    assert pending['reason'] == 'database_transaction_retry' and 'private' not in str(pending)
    assert db.attempt['status'] == 'submitted' and len(db.settlements) == 1
    before = deepcopy(db.events)
    # Discard the executor and scratch path. Only durable Storage and row doubles survive.
    async def forbidden(*args, **kwargs):
        pytest.fail('Archived paid output cannot contact provider')
    transport.submit = transport.recover = transport.fetch = forbidden
    fresh = PaidMediaExecution(db, transport=transport, category='image', namespace='test-paid-media')
    fresh.budget = service.budget
    db.rpc = original
    recovered = await fresh.execute(**{**args, 'project_dir': tmp_path/'new-pod'/'test-project'})
    assert recovered['status'] == 'delivered'
    assert recovered['output_reference'] == pending['output_reference']
    assert db.events[len(before):] == ['response_saved', 'budget_settled']
    assert len(db.settlements) == 1
    assert (await fresh.execute(**args))['status'] == 'delivered'
    assert db.events.count('budget_settled') == 1


@pytest.mark.asyncio
@pytest.mark.parametrize('code', [None, 'P0001'])
async def test_opaque_settlement_errors_remain_operator_errors(monkeypatch, tmp_path, code):
    db, service, args, _, _ = await interrupted(monkeypatch, tmp_path,
        SupabaseRequestError('opaque', database_code=code))
    with pytest.raises(SupabaseRequestError):
        await service.execute(**args)
    assert len(db.settlements) == 1 and db.attempt['status'] == 'submitted'


@pytest.mark.asyncio
@pytest.mark.parametrize('lock_conflict', [False, True])
@pytest.mark.parametrize('reused_job', [False, True])
async def test_missing_usage_uses_original_job_not_recovery_job_and_keeps_wallet_charge(monkeypatch, tmp_path, lock_conflict, reused_job):
    db, service, args, transport, original = await interrupted(monkeypatch, tmp_path, SupabaseRequestError('old failure'))
    with pytest.raises(SupabaseRequestError):
        await service.execute(**args)
    old_job, old_usage, new_job = str(uuid4()), str(uuid4()), str(uuid4())
    if reused_job:
        new_job = old_job
    db.attempt.update(job_id=old_job, usage_job_id=None)
    wallet = next(iter(db.wallets.values()))
    wallet['usage_job_id'] = None
    select = db.select_rows
    async def rows(table, *, filters, columns=None):
        if table == 'morpheuswire_pipeline_jobs':
            pytest.fail('Current queue payload cannot resolve original paid usage')
        return await select(table, filters=filters, columns=columns)
    db.select_rows = rows
    repairs = []
    lock_pending = lock_conflict
    async def repair(name, values):
        nonlocal lock_pending
        if name == 'morpheuswire_resolve_original_media_usage':
            assert values == {'p_run_id':args['run_id'], 'p_owner_user_id':db.user, 'p_attempt_id':args['attempt_id']}
            return {'format':'ms.original_media_usage/v1','run_id':args['run_id'],'attempt_id':args['attempt_id'],
                'project_id':args['project_id'],'owner_user_id':db.user,'original_job_id':old_job,'usage_job_id':old_usage}
        if name == 'morpheuswire_attribute_settled_media_usage':
            if lock_pending:
                lock_pending = False
                raise SupabaseRequestError('private lock owner details', database_code='55P03')
            assert values['p_original_job_id'] == old_job and values['p_job_id'] == new_job
            assert values['p_usage_job_id'] == old_usage
            assert values['p_provider_request_id'] == 'provider-one'
            assert values['p_diagnostic_reference'] in db.attempt['diagnostic_manifests']
            repairs.append(deepcopy(values))
            db.attempt['usage_job_id'] = wallet['usage_job_id'] = old_usage
            return {'attempt_id':args['attempt_id']}
        return await original(name, values)
    db.rpc = repair
    async def forbidden(*args, **kwargs): pytest.fail('Cold recovery must use cloud archive')
    transport.submit = transport.recover = transport.fetch = forbidden
    fresh = PaidMediaExecution(db, transport=transport, category='image', namespace='test-paid-media')
    fresh.budget = service.budget
    recovery_args = {**args, 'job_id':new_job, 'project_dir':tmp_path/'discarded-pod'/'test-project'}
    if lock_conflict:
        pending = await fresh.execute(**recovery_args)
        assert pending['status'] == 'awaiting_wallet_settlement' and pending['reason'] == 'database_transaction_retry'
        assert wallet['usage_job_id'] is None and not repairs
        assert len(db.settlements) == 1
    recovered = await fresh.execute(**recovery_args)
    assert recovered['status'] == 'delivered' and len(repairs) == 1
    assert len(db.settlements) == 1 and db.events.count('POST') == 1
    assert (await fresh.execute(**args))['status'] == 'delivered' and len(repairs) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize('corruption', ['bytes', 'request', 'observed'])
async def test_archive_corruption_never_falls_back_to_expiring_provider_url(monkeypatch, tmp_path, corruption):
    db, service, args, transport, original = await interrupted(monkeypatch, tmp_path, SupabaseRequestError('old failure'))
    with pytest.raises(SupabaseRequestError):
        await service.execute(**args)
    reference = db.attempt['diagnostic_manifests'][0]
    diagnostic = await service._read(args['project_id'], db.user, reference, 'observation')
    if corruption == 'bytes':
        ref = diagnostic['output_reference']
        row = db.rows[ref['artifact_id']]
        db.objects[row['storage_bucket']+'/'+row['storage_object_path']] += b'corrupt'
    else:
        diagnostic['request_digest' if corruption == 'request' else 'observed'] = ('wrong' if corruption == 'request' else {**diagnostic['observed'], 'width': 1})
        from pipeline.production.board import canonical
        changed = await service.cloud.put(project_id=args['project_id'], user_id=db.user,
            content=canonical(diagnostic), media_type='application/json', role='observation')
        db.attempt['diagnostic_manifests'] = [changed.reference()]
    db.rpc = original
    async def forbidden(*args, **kwargs): pytest.fail('Corrupt archive must fail closed')
    transport.fetch = transport.recover = transport.submit = forbidden
    with pytest.raises((ValueError, RuntimeError)):
        await service.execute(**args)
    assert db.attempt['status'] == 'submitted' and len(db.settlements) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize('status', [409, 503])
async def test_http_boundary_preserves_database_code_after_final_attempt(monkeypatch, status):
    from persistence.client import SupabaseClient, SupabaseSettings
    def handler(request):
        return httpx.Response(status, request=request, json={'code':'55P03','message':'private'})
    client = SupabaseClient(SupabaseSettings(url='https://example.supabase.co', service_role_key='test',
        asset_bucket='assets', export_bucket='exports', signed_url_ttl_seconds=3600),
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    monkeypatch.setattr(client, '_RETRY_MAX_ATTEMPTS', 1)
    try:
        with pytest.raises(SupabaseRequestError) as caught:
            await client._request('POST', '/rest/v1/rpc/test', json={})
        assert caught.value.database_code == '55P03' and caught.value.status_code == status
    finally:
        await client.aclose()


@pytest.mark.asyncio
@pytest.mark.parametrize('bad_key', ['format', 'run_id', 'attempt_id', 'project_id', 'owner_user_id', 'original_job_id', 'usage_job_id'])
async def test_original_usage_resolver_mismatch_never_reaches_attribution_or_provider(monkeypatch, tmp_path, bad_key):
    db, service, args, transport, original = await interrupted(monkeypatch, tmp_path, SupabaseRequestError('old failure'))
    with pytest.raises(SupabaseRequestError):
        await service.execute(**args)
    old_job = str(uuid4())
    db.attempt.update(job_id=old_job, usage_job_id=None)
    next(iter(db.wallets.values()))['usage_job_id'] = None
    async def resolved(name, values):
        if name == 'morpheuswire_resolve_original_media_usage':
            result = {'format':'ms.original_media_usage/v1','run_id':args['run_id'],'attempt_id':args['attempt_id'],
                'project_id':args['project_id'],'owner_user_id':db.user,'original_job_id':old_job,'usage_job_id':str(uuid4())}
            result[bad_key] = 'wrong'
            return result
        assert name != 'morpheuswire_attribute_settled_media_usage'
        return await original(name, values)
    db.rpc = resolved
    async def forbidden(*args, **kwargs): pytest.fail('Only saved cloud output may be recovered')
    transport.submit = transport.recover = transport.fetch = forbidden
    from pipeline.directing.paid import PaidDirectorError
    with pytest.raises((ValueError, PaidDirectorError)):
        await service.execute(**args)
    assert db.attempt['status'] == 'submitted' and len(db.settlements) == 1
