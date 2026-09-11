"""Known paid receipts recover without current authoring or new provider POSTs."""
import json
from copy import deepcopy
from uuid import uuid4

import pytest

from pipeline.directing.media import DirectorMediaLimits
from pipeline.directing.paid import PaidDirectorError
from pipeline.production.recovery import _ReceiptOnlyReasoning, recover_paid_requests
from tests.test_ms_cloud_artifacts import StorageDouble
from tests.test_ms_paid_media_execution import setup


@pytest.mark.asyncio
async def test_reasoning_receipt_settles_before_any_missing_input_or_contract_validation():
    db = StorageDouble()
    from tests.provider_recovery_double import install_recovery_rpc
    install_recovery_rpc(db)
    attempt = {'id':str(uuid4()), 'target_id':'missing_target:director', 'category':'agent',
        'status':'submitted', 'provider_request_id':'known-response', 'request_digest':'a'*64,
        'tariff_snapshot':{'provider':'xai','operation':'responses','model':'original-model'}}
    events = []
    class Budget:
        async def snapshot(self, **kwargs): return {'state':'needs_reapproval'}
        async def recover_attempt(self, **kwargs): return {'attempt':deepcopy(attempt), 'action':'recover_same_request'}
        async def record_response(self, **kwargs):
            events.append('response-saved');attempt['response_manifest']=kwargs['response_manifest'];return deepcopy(attempt)
        async def settle_attempt(self, **kwargs):
            assert attempt['response_manifest']
            assert kwargs['actual_micro_usd'] == 3
            events.append('settled');attempt.update(status='complete',artifact_id=kwargs['artifact_id']);return deepcopy(attempt)
    class Transport:
        async def submit(self, *args, **kwargs): pytest.fail('Recovery cannot POST')
        async def retrieve(self, identity):
            events.append('GET');assert identity=='known-response'
            return {'id':identity,'status':'completed','model':'original-model','usage':{'cost_in_usd_ticks':30000},
                'output':[{'type':'message','role':'assistant','content':[{'type':'output_text','text':json.dumps({'private':'unvalidated output'})}]}]}
    service = _ReceiptOnlyReasoning(db,target_suffix=':director',transport=Transport(),namespace='test-recovery',
        limits=DirectorMediaLimits(1,1000000,4000000,1000000))
    service.budget=Budget()
    args = {'project_id':'test-project','user_id':db.user,'run_id':str(uuid4()),'attempt_id':attempt['id'],
        'job_id':str(uuid4()),'fence_token':str(uuid4()),'fence_version':1}
    result=await service.execute(**args)
    assert result['status']=='paid_response_recovered' and events==['GET','response-saved','settled']
    artifact,raw=await service.cloud.read(project_id='test-project',user_id=db.user,artifact_id=result['output_reference']['artifact_id'])
    assert json.loads(raw)=={'private':'unvalidated output'} and artifact.role=='observation'
    attempt.pop('provider_request_id')
    with pytest.raises(PaidDirectorError,match='cannot submit'):
        await service.execute(**args)


@pytest.mark.asyncio
@pytest.mark.parametrize('category',['image','video'])
async def test_claimed_recovery_uses_original_wallet_after_current_revision_changes(monkeypatch,tmp_path,category):
    db,service,args,transport,*_=await setup(monkeypatch,tmp_path,category)
    await service.execute(**args)
    async def forbidden_post(*args,**kwargs): pytest.fail('Recovery cannot re-submit')
    transport.submit=forbidden_post
    original_select,original_rpc=db.select_rows,db.rpc
    async def select(table,*,filters,columns=None):
        if table=='morpheuswire_production_attempts':
            assert filters['provider_request_id']=='not.is.null'
            return [deepcopy(db.attempt)]
        return await original_select(table,filters=filters,columns=columns)
    async def rpc(name,values):
        if name=='morpheuswire_validate_paid_recovery_claim':
            return {'valid':True,'project_id':'test-project'}
        return await original_rpc(name,values)
    db.select_rows,db.rpc=select,rpc
    async def changed_snapshot(**kwargs):
        return {'revision_stamp':{'story_revision':'new-authoring'},'state':'needs_reapproval'}
    service.budget.snapshot=changed_snapshot
    monkeypatch.setattr('pipeline.production.recovery.ProductionBudget',lambda *args,**kwargs:service.budget)
    monkeypatch.setattr('pipeline.production.recovery.PaidMediaExecution',lambda *args,**kwargs:service)
    result=await recover_paid_requests(db,**{key:value for key,value in args.items() if key not in {'attempt_id','stage'}},
        reasoning_transport=None,image_transport=transport,video_transport=transport,namespace='test-paid-media')
    assert result['results'][0]['result']['status']=='delivered' and result['next_cursor'] is None
    assert db.events.count('POST')==1 and db.events.count('GET')==1 and len(db.settlements)==1
