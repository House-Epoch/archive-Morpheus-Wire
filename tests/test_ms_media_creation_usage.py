"""Fresh media identity through real cloud/budget/billing adapters; no providers."""
from copy import deepcopy
from dataclasses import asdict
from uuid import uuid4

import pytest

import core.economy
from core.usage_tracking import activate_usage_context, get_current_context
from persistence.client import SupabaseRequestError
from pipeline.media import billing
from pipeline.production.budget import ProductionBudget
from pipeline.production.media_execution import PaidMediaExecution
from tests.test_ms_paid_media_execution import setup


async def created(monkeypatch, tmp_path, category='image', lost_reply=False):
    db, service, args, transport, compiled, tariff = await setup(monkeypatch,tmp_path,category)
    original_usage=str(uuid4())
    baseline=deepcopy(db.attempt)
    baseline.update(usage_job_id=original_usage,job_id=None)
    original_select=db.select_rows
    async def select(table, *, filters, columns=None):
        if table=='morpheuswire_production_budgets':
            return [{'id':args['run_id'],'project_id':args['project_id'],'owner_user_id':db.user,
                'revision_stamp':baseline['revision_stamp'],'plan':{'tariff_revision':tariff.revision}}]
        return await original_select(table,filters=filters,columns=columns)
    db.select_rows=select
    delegate=db.rpc
    reserved=[]
    async def rpc(name,value):
        if name=='morpheuswire_reserve_media_request':
            reserved.append(deepcopy(value))
            assert value['p_usage_job_id']==original_usage
            assert {key:value['p_'+key] for key in ('job_id','fence_token','fence_version')}=={
                key:args[key] for key in ('job_id','fence_token','fence_version')}
            db.attempt={**baseline,'input_manifest':value['p_input_manifest']}
            if lost_reply:
                raise SupabaseRequestError('reservation reply interrupted')
            return deepcopy(db.attempt)
        if name=='morpheuswire_begin_media_request':
            assert next(iter(db.wallets.values()))['usage_job_id']==db.attempt['usage_job_id']==original_usage
        return await delegate(name,value)
    db.rpc=rpc
    service.budget=ProductionBudget(db,namespace='test-paid-media')
    reserve_args={key:args[key] for key in ('project_id','user_id','run_id','attempt_id','job_id','fence_token','fence_version')}
    reserve_args.update(usage_job_id=original_usage,target_id='target_1',compiled=compiled,tariff=tariff)
    if lost_reply:
        with pytest.raises(SupabaseRequestError):
            await service.reserve(**reserve_args)
    else:
        row=await service.reserve(**reserve_args)
        assert row['usage_job_id']==original_usage and row['job_id'] is None
    # Restore the real saved-input executor with disposable fresh instance,
    # keeping only the synthetic cloud database/storage from the first worker.
    cold=PaidMediaExecution(db,transport=transport,category=category,namespace='test-paid-media')
    prior_budget=(await setup_budget(db,baseline))
    cold.budget=prior_budget
    if category=='video': cold.inspect_output=service.inspect_output
    return db,cold,args,original_usage,reserved,transport


async def setup_budget(db,baseline):
    """Cloud lifecycle double; reserve itself above used the actual adapter."""
    class Budget:
        async def snapshot(self,**kwargs): return {'revision_stamp':baseline['revision_stamp']}
        async def recover_attempt(self,**kwargs):
            return {'attempt':deepcopy(db.attempt),'action':'operator_reconciliation'
                if db.attempt['status']=='submitting' and not db.attempt.get('provider_request_id') else 'continue'}
        async def record_receipt(self,**kwargs):
            db.events.append('receipt');db.attempt.update(status='submitted',provider_request_id=kwargs['provider_request_id'])
            return deepcopy(db.attempt)
        async def record_response(self,**kwargs):
            db.events.append('response_saved');db.attempt['response_manifest']=kwargs['response_manifest'];return deepcopy(db.attempt)
        async def record_diagnostic(self,**kwargs):
            refs=db.attempt.setdefault('diagnostic_manifests',[])
            if kwargs['diagnostic_manifest'] not in refs: refs.append(kwargs['diagnostic_manifest'])
            return deepcopy(db.attempt)
    return Budget()


async def real_wallet(monkeypatch,db,original_usage,*,fail=False):
    monkeypatch.setattr('pipeline.production.media_execution.reserve_media_item',billing.reserve_media_item)
    monkeypatch.setenv(billing.MEDIA_BILLING_MODE_ENV,billing.PER_ITEM_BILLING_MODE)
    monkeypatch.setattr(billing,'_current_revision',lambda _root:db.attempt['revision_stamp']['story_revision'])
    async def tier(_user):return ('payg',0.5)
    monkeypatch.setattr(core.economy,'resolve_user_tier',tier)
    async def reserve(**value):
        assert value['usage_job_id']==original_usage and value['user_id']==db.user
        db.events.append('real_wallet_original_usage')
        if fail:raise SupabaseRequestError('wallet reservation interrupted')
        identity,token=str(uuid4()),str(uuid4())
        db.wallets[identity]={'id':identity,'lease_token':token,'status':'reserved','provider':value['provider'],
            'model':value['model'],'stage':value['stage'],'max_cost_usd':value['max_cost_usd'],
            'metadata':value['metadata'],'usage_job_id':value['usage_job_id']}
        return {'reason':'reserved','item_charge_id':identity,'lease_token':token}
    db.reserve_media_item=reserve


@pytest.mark.asyncio
@pytest.mark.parametrize('category',['image','video'])
@pytest.mark.parametrize('lost_reply',[False,True])
async def test_cold_after_creation_uses_original_usage_even_when_retry_context_changed(monkeypatch,tmp_path,category,lost_reply):
    db,service,args,original,reserved,_transport=await created(monkeypatch,tmp_path,category,lost_reply)
    await real_wallet(monkeypatch,db,original)
    with activate_usage_context(project_id=args['project_id'],user_id=db.user,usage_job_id=str(uuid4()),
            run_id='new-retry',team_id='foreign-team',billing_item_id='foreign-item'):
        context=asdict(get_current_context())
        assert (await service.execute(**args))['status']=='awaiting_same_response'
        assert asdict(get_current_context())==context
        assert (await service.execute(**args))['status']=='delivered'
        assert (await service.execute(**args))['status']=='delivered'
    assert len(reserved)==1 and db.events.count('POST')==1
    assert db.events.count('real_wallet_original_usage')==1 and len(db.settlements)==1
    assert db.attempt['usage_job_id']==original
    assert next(iter(db.wallets.values()))['usage_job_id']==original


@pytest.mark.asyncio
async def test_wallet_exception_restores_retry_context_without_changing_creation_binding(monkeypatch,tmp_path):
    db,service,args,original,reserved,_=await created(monkeypatch,tmp_path)
    await real_wallet(monkeypatch,db,original,fail=True)
    with activate_usage_context(usage_job_id=str(uuid4())):
        context=asdict(get_current_context())
        with pytest.raises(SupabaseRequestError):await service.execute(**args)
        assert asdict(get_current_context())==context
    assert db.attempt['usage_job_id']==original and len(reserved)==1 and 'POST' not in db.events


@pytest.mark.asyncio
async def test_unknown_submission_preserves_creation_binding_and_does_not_reserve_again(monkeypatch,tmp_path):
    db,service,args,original,reserved,transport=await created(monkeypatch,tmp_path)
    db.attempt['status']='submitting'
    async def forbidden(*args,**kwargs):pytest.fail('Unknown submission cannot create new paid work')
    transport.submit=transport.recover=transport.fetch=forbidden
    result=await service.execute(**args)
    assert result['status']=='operator_reconciliation'
    assert len(reserved)==1 and db.attempt['usage_job_id']==original and not db.wallets


@pytest.mark.asyncio
async def test_missing_original_usage_refuses_before_any_new_cloud_input_or_reservation(monkeypatch,tmp_path):
    db,service,args,_,compiled,tariff=await setup(monkeypatch,tmp_path)
    before=deepcopy(db.rows)
    with pytest.raises((ValueError,TypeError,AttributeError)):
        await service.reserve(project_id=args['project_id'],user_id=db.user,run_id=args['run_id'],attempt_id=args['attempt_id'],
            target_id='target_1',compiled=compiled,tariff=tariff,usage_job_id=None,
            job_id=args['job_id'],fence_token=args['fence_token'],fence_version=args['fence_version'])
    assert db.rows==before and not db.events
