"""Real References handlers with a mocked provider and durable journal adapter.

SQL state/privilege contracts are tested by reference-purchases.test.mjs.
These tests prove the producer request shape, awaited boundaries and HTTP counts.
"""
import asyncio
from dataclasses import replace
import hashlib
import io
import json
from types import SimpleNamespace
from uuid import uuid4

import httpx
from PIL import Image
import pytest

from pipeline.handlers.cast_image import CastImageHandler
from pipeline.handlers.location_grid import LocationGridHandler
from pipeline.handlers.models import CastImageInput, LocationGridInput, MODEL_ROUTES
from pipeline.handlers import base
from pipeline.media import billing
from pipeline.media import reference_purchase as purchase
from web.reference_purchase_admission import reference_callback_lease


class Durable:
    def __init__(self):
        self.rows, self.artifacts, self.events, self.costs = {}, {}, [], []
        self.lose_receipt_ack = False
        self.settlements, self.releases = [], []
        self.charges = {}

    async def select_rows(self, table, **kwargs):
        if table == 'morpheuswire_pipeline_jobs':
            return [{'job_key':'reference_build'}]
        if table == 'morpheuswire_media_item_charges':
            key=kwargs['filters']['id'][3:]
            return [self.charges[key]] if key in self.charges else []
        raise AssertionError(table)

    async def rpc(self, name, args):
        assert name == purchase.RPC
        key, action, data = args['p_id'], args['p_operation'], args['p_data']
        self.events.append(action)
        row = self.rows.get(key)
        if action == 'read':
            return dict(row) if row else {'id': key, 'state': 'absent'}
        if action == 'prepare':
            if row:
                for field in ('source_revision', 'input_hash', 'provider', 'model', 'request_digest'):
                    if row[field] != data[field]:
                        raise RuntimeError('original_request_conflict')
            else:
                row = self.rows[key] = {**data, 'id': key, 'state': 'prepared'}
        elif action == 'begin':
            allowed = row['state'] == 'prepared'
            if allowed:
                row.update(state='submitting', transport_job_id='original-job',
                    transport_fence_token=data['fence_token'], transport_fence_version=data['fence_version'])
            return {**row, 'may_submit': allowed}
        elif action == 'receipt':
            row.update(state='submitted', provider_request_id=data['provider_request_id'])
            if self.lose_receipt_ack:
                self.lose_receipt_ack = False
                raise RuntimeError('receipt committed but acknowledgement lost')
        elif action == 'unknown':
            if row['state'] == 'submitting':
                row['state'] = 'reconciliation_required'
        elif action == 'response':
            row.update(state='response_received', response_reference=data['response_reference'],
                response_status=data['response_status'])
        else:
            raise AssertionError(action)
        return dict(row)

    async def settle_media_item(self, **kwargs):
        self.settlements.append(kwargs)
        return {'reason': 'settled'}

    async def release_media_item(self, **kwargs):
        self.releases.append(kwargs)
        return {'reason': 'released'}

    async def list_media_item_usage_costs(self, _charge):
        return self.costs


class Cloud:
    def __init__(self, db, namespace):
        self.db = db

    async def put(self, *, content, role, media_type, **kwargs):
        digest = hashlib.sha256(content).hexdigest()
        ref = {'artifact_id': digest, 'sha256': digest, 'media_type': media_type,
            'durable_uri': 'supabase://test/'+digest}
        self.db.artifacts[digest] = (content, ref)
        return SimpleNamespace(reference=lambda: dict(ref))

    async def read(self, *, artifact_id, **kwargs):
        content, ref = self.db.artifacts[artifact_id]
        return SimpleNamespace(reference=lambda: dict(ref)), content


def binding():
    return purchase.ReferenceBinding(str(uuid4()), str(uuid4()), 'project', str(uuid4()),
        str(uuid4()), 'revision-1', 'a'*64, str(uuid4()), 1)


@pytest.fixture
def harness(monkeypatch):
    db = Durable()
    monkeypatch.setattr(purchase, 'CloudArtifacts', Cloud)
    monkeypatch.setattr(base, 'get_persistence_client', lambda: db)
    monkeypatch.setattr(billing, 'get_persistence_client', lambda: db)
    monkeypatch.setenv('MORPHEUSWIRE_LOCATION_PREVIS', 'off')
    monkeypatch.setattr(base._COST_TRACKER, 'record_replicate', lambda **kw: db.events.append('cost'))
    return db


def activate(bound):
    return purchase._binding.set(bound)


def test_actual_cast_and_location_children_use_distinct_primary_slots(harness, tmp_path):
    async def run():
        image = io.BytesIO(); Image.new('RGB', (48, 48)).save(image, format='PNG')
        calls, identities = [], {}
        async def provider(request):
            calls.append((request.method, str(request.url)))
            if request.method == 'POST':
                assert harness.events[-1] == 'begin'
                body = json.loads(request.content)
                assert body['input']['prompt'] and body['input']['aspect_ratio']
                row=next(r for r in harness.rows.values() if r['state']=='submitting')
                assert row['request_digest']==hashlib.sha256(purchase.canonical(body)).hexdigest()
                identity = 'paid'+str(len(identities)+1)
                result = {'id': identity, 'status': 'succeeded', 'model': 'google/nano-banana-2-lite',
                    'input': body['input'], 'output': 'https://output.test/'+identity}
                identities[identity] = result
                return httpx.Response(200, json=result)
            if request.url.host == 'output.test':
                assert 'response' in harness.events  # durable raw response before download
                return httpx.Response(200, content=image.getvalue())
            return httpx.Response(200, json=identities[request.url.path.rsplit('/',1)[-1]])
        async with httpx.AsyncClient(transport=httpx.MockTransport(provider)) as http:
            cast = CastImageHandler(replicate_token='test', http_client=http)
            grid = LocationGridHandler(replicate_token='test', http_client=http)
            children = [binding(), binding(), binding()]
            first_output = None
            for idx, bound in enumerate(children):
                token = activate(bound)
                try:
                    if idx < 2:
                        result = await cast.generate(CastImageInput(cast_id=f'cast_{idx}', prompt='A reference',
                            media_style='anime_flat', output_dir=tmp_path))
                    else:
                        result = await grid.generate(LocationGridInput(location_id='location_1',prompt='A place',
                            media_style='anime_flat',output_dir=tmp_path,template_type='tour'))
                    assert result.success, result.error
                    if idx == 0:
                        first_output = result.image_path
                finally:
                    purchase._binding.reset(token)
            assert len([call for call in calls if call[0] == 'POST']) == 3
            assert len(harness.rows) == 3
            assert len({row['provider_request_id'] for row in harness.rows.values()}) == 3
            assert all(row['state'] == 'response_received' for row in harness.rows.values())
            # Scratch output loss and a new claim cannot mint a second call.
            first_output.unlink()
            token = activate(replace(children[0], fence_token=str(uuid4()), fence_version=2))
            try:
                result = await cast.generate(CastImageInput(cast_id='cast_0',prompt='A reference',
                    media_style='anime_flat',output_dir=tmp_path))
                assert result.success
                assert result.image_path.is_file()
            finally:
                purchase._binding.reset(token)
            assert len([call for call in calls if call[0] == 'POST']) == 3
        assert harness.settlements == []  # purchase journal never moves wallet
    asyncio.run(run())


@pytest.mark.parametrize('lost_ack', [False, True])
def test_accepted_post_crash_and_lost_receipt_ack_resume_same_id(harness, lost_ack):
    async def run():
        bound, calls = binding(), []
        harness.lose_receipt_ack = lost_ack
        async def provider(request):
            calls.append(request.method)
            if request.method == 'POST':
                return httpx.Response(200,json={'id':'original1','status':'processing'})
            assert harness.rows[purchase.purchase_id(bound.billing_item_id)]['provider_request_id']=='original1'
            assert purchase.authorized_recovery_request(request)
            return httpx.Response(200,json={'id':'original1','status':'succeeded','output':'https://output.test/result'})
        async with httpx.AsyncClient(transport=httpx.MockTransport(provider)) as http:
            first = purchase.ReferencePurchase(harness, bound)
            if lost_ack:
                with pytest.raises(purchase.ProviderOutcomeUncertain):
                    await first.predict(http,'google/nano-banana-2-lite',{'prompt':'A'}, {'Authorization':'test'})
            else:
                await first.predict(http,'google/nano-banana-2-lite',{'prompt':'A'}, {'Authorization':'test'})
            del first
            resumed = purchase.ReferencePurchase(harness, replace(bound,fence_token=str(uuid4()),fence_version=2))
            result=await resumed.predict(http,'google/nano-banana-2-lite',{'prompt':'A'}, {'Authorization':'test'})
            assert result['id']=='original1' and result['status']=='succeeded'
            await resumed.predict(http,'google/nano-banana-2-lite',{'prompt':'A'}, {'Authorization':'test'})
            assert calls==['POST','GET']
            assert harness.settlements==[]
    asyncio.run(run())


def test_unknown_post_and_changed_input_never_repurchase(harness):
    async def run():
        bound, calls = binding(), []
        async def provider(request):
            calls.append(request.method)
            raise httpx.ReadTimeout('accepted upstream but acknowledgement lost',request=request)
        async with httpx.AsyncClient(transport=httpx.MockTransport(provider)) as http:
            first=purchase.ReferencePurchase(harness,bound)
            with pytest.raises(purchase.ProviderOutcomeUncertain):
                await first.predict(http,'google/nano-banana-2-lite',{'prompt':'A'}, {})
            for body in [{'prompt':'A'},{'prompt':'changed'}]:
                with pytest.raises(purchase.ProviderOutcomeUncertain):
                    await purchase.ReferencePurchase(harness,bound).predict(http,'google/nano-banana-2-lite',body,{})
            assert calls==['POST']
            assert harness.rows[first.id]['state']=='reconciliation_required'
    asyncio.run(run())


def test_source_drift_blocks_current_execution_but_allows_original_get(harness):
    async def run():
        bound, calls = binding(), []
        async def provider(request):
            calls.append(request.method)
            return httpx.Response(200,json={'id':'original1','status':'processing' if request.method=='POST' else 'succeeded'})
        async with httpx.AsyncClient(transport=httpx.MockTransport(provider)) as http:
            await purchase.ReferencePurchase(harness,bound).predict(http,'google/nano-banana-2-lite',{'prompt':'A'}, {})
            changed=purchase.ReferencePurchase(harness,replace(bound,source_revision='revision-2'))
            with pytest.raises(purchase.ProviderOutcomeUncertain):
                await changed.predict(http,'google/nano-banana-2-lite',{'prompt':'B'}, {})
            assert (await changed.recover_original(http,{}))['id']=='original1'
            assert calls==['POST','GET'] and harness.settlements==[]
    asyncio.run(run())


def test_missing_reference_usage_remains_unsettled_and_unreleased(harness, monkeypatch):
    async def run():
        bound=binding(); lease=billing.MediaItemLease(True,item_charge_id=bound.billing_item_id,
            lease_token=bound.lease_token,stage='references',max_cost_usd=.15,metadata={'reference_purchase':bound.data()})
        async def missing(_):
            raise billing.MediaItemBillingError('usage unavailable')
        monkeypatch.setattr(lease,'_routed_usage_cost',missing)
        with pytest.raises(billing.MediaItemBillingError):
            await lease.settle(artifact_content_hash='f'*64)
        harness.rows[purchase.purchase_id(bound.billing_item_id)]={**bound.data(),'id':purchase.purchase_id(bound.billing_item_id),
            'state':'reconciliation_required'}
        assert (await lease.release('worker died'))['reason']=='purchase_pending'
        assert harness.settlements==[] and harness.releases==[] and not lease._closed
    asyncio.run(run())


def test_required_upscale_fails_before_primary_purchase(harness, monkeypatch, tmp_path):
    async def run():
        monkeypatch.setattr(MODEL_ROUTES['cast_image'],'upscale','prunaai/p-image-upscale')
        bound=binding();token=activate(bound)
        try:
            handler=CastImageHandler(replicate_token='test')
            with pytest.raises(purchase.ProviderOutcomeUncertain,match='unsupported paid upscale'):
                await handler.generate(CastImageInput(cast_id='a',prompt='A',media_style='live_action',output_dir=tmp_path))
        finally:
            purchase._binding.reset(token)
        assert harness.rows=={}
    asyncio.run(run())


def test_callback_unrelated_routes_and_unbound_multichild_batch_are_closed(harness):
    async def run():
        for path in ['/internal/edit-image','/internal/fresh-generation','/internal/generate-video-transition','/internal/extend-video']:
            with pytest.raises(purchase.ProviderOutcomeUncertain,match='closed'):
                await reference_callback_lease(path=path,headers={},body={},claim={},persistence=harness)
        with pytest.raises(purchase.ProviderOutcomeUncertain,match='per child'):
            await reference_callback_lease(path='/internal/batch-generate-image',
                headers={'X-MorpheusWire-Billing-Item-Id':'a','X-MorpheusWire-Usage-Job-Id':'b'},
                body={'items':[{},{}]},claim={'job_id':'original-job'},persistence=harness)
        assert harness.rows=={}
    asyncio.run(run())


def test_real_batch_handler_binds_each_existing_charge_and_replays_without_purchase(harness,tmp_path):
    async def run():
        image=io.BytesIO();Image.new('RGB',(12,24)).save(image,format='PNG')
        first=binding();second=replace(first,billing_item_id=str(uuid4()),lease_token=str(uuid4()))
        leases=[]
        for bound in [first,second]:
            leases.append(billing.MediaItemLease(True,item_charge_id=bound.billing_item_id,
                lease_token=bound.lease_token,stage='references',metadata={'reference_purchase':bound.data()}))
        calls=[]
        async def provider(request):
            calls.append(request.method)
            if request.method=='POST':
                identity='paid'+str(sum(call=='POST' for call in calls))
                return httpx.Response(200,json={'id':identity,'status':'succeeded','output':'https://output.test/'+identity})
            return httpx.Response(200,content=image.getvalue())
        async with httpx.AsyncClient(transport=httpx.MockTransport(provider)) as http:
            handler=CastImageHandler(replicate_token='test',http_client=http)
            inputs=[CastImageInput(cast_id='a',prompt='A',media_style='live_action',output_dir=tmp_path),
                CastImageInput(cast_id='b',prompt='B',media_style='live_action',output_dir=tmp_path)]
            batch_lease=purchase.ReferenceBatchLease(tuple(leases))
            with batch_lease.usage_context():
                first_result=await handler.generate_batch(inputs,max_concurrent=2)
            assert first_result.succeeded==2
            assert len(harness.rows)==2 and calls.count('POST')==2
            with batch_lease.usage_context():
                second_result=await handler.generate_batch(inputs,max_concurrent=2)
            assert second_result.succeeded==2 and calls.count('POST')==2
            assert {row['billing_item_id'] for row in harness.rows.values()}=={first.billing_item_id,second.billing_item_id}
            assert all(row['state']=='response_received' for row in harness.rows.values())
            assert harness.settlements==[]
    asyncio.run(run())


def test_callback_positive_batch_binds_real_owned_children_and_closes_duplicates(harness):
    async def run():
        first = binding()
        second = replace(first, billing_item_id=str(uuid4()), lease_token=str(uuid4()))
        claim = {'job_id':'original-job', 'project_id':first.project_id,
            'owner_id':first.owner_user_id, 'input_revision':first.source_revision,
            'fence_token':first.fence_token, 'fence_version':first.fence_version}
        for bound in (first, second):
            harness.charges[bound.billing_item_id] = {'id':bound.billing_item_id,
                'stage':'references','status':'reserved','project_id':bound.project_id,
                'user_id':bound.owner_user_id,'usage_job_id':bound.usage_job_id,
                'lease_token':bound.lease_token,'item_id':'cast:'+bound.billing_item_id,
                'input_hash':bound.input_hash,'metadata':{'authoring_revision':bound.source_revision}}
        headers = {'X-MorpheusWire-Usage-Job-Id':first.usage_job_id}
        body = {'items':[{'billing_item_id':b.billing_item_id} for b in (first,second)]}
        lease = await reference_callback_lease(path='/internal/batch-generate-image',
            headers=headers,body=body,claim=claim,persistence=harness)
        assert [child.item_charge_id for child in lease.leases] == [first.billing_item_id,second.billing_item_id]
        with lease.usage_context():
            assert purchase.current_reference_batch() == lease.leases
            for expected, child in zip((first,second),lease.leases):
                with child.usage_context():
                    assert purchase.current_reference_purchase() == expected
        body['items'][1]['billing_item_id'] = first.billing_item_id
        with pytest.raises(purchase.ProviderOutcomeUncertain,match='per child'):
            await reference_callback_lease(path='/internal/batch-generate-image',
                headers=headers,body=body,claim=claim,persistence=harness)
        harness.charges[first.billing_item_id]['user_id'] = str(uuid4())
        with pytest.raises(purchase.ProviderOutcomeUncertain,match='authority differs'):
            await reference_callback_lease(path='/internal/generate-image',
                headers={**headers,'X-MorpheusWire-Billing-Item-Id':first.billing_item_id},
                body={},claim=claim,persistence=harness)
        assert harness.rows == {}
    asyncio.run(run())


def test_settled_missing_output_recovers_saved_response_without_post_or_debit(harness,monkeypatch,tmp_path):
    async def run():
        import core.economy
        from core.usage_tracking import activate_usage_context
        root = tmp_path / 'project'
        root.mkdir()
        bound = binding()
        output = root / 'cast' / 'composites' / 'a_ref.png'
        image=io.BytesIO();Image.new('RGB',(12,24)).save(image,format='PNG')
        calls=[]
        async def provider(request):
            calls.append(request.method)
            if request.method=='POST':
                return httpx.Response(200,json={'id':'settledoriginal1','status':'succeeded',
                    'output':'https://output.test/settledoriginal1'})
            assert request.url.host == 'output.test'  # saved raw result, no new prediction
            return httpx.Response(200,content=image.getvalue())
        async def authorization(*args,**kwargs):
            return {'id':'existing-authorization'}
        async def reserved(**kwargs):
            return {'reason':'already_settled','item_charge_id':bound.billing_item_id,'settled_credits':2}
        async def tier(_):
            return 'payg', .5
        monkeypatch.setenv(billing.MEDIA_BILLING_MODE_ENV,billing.PER_ITEM_BILLING_MODE)
        monkeypatch.setattr(billing,'_current_revision',lambda _:bound.source_revision)
        monkeypatch.setattr(harness,'get_media_execution_authorization',authorization,raising=False)
        monkeypatch.setattr(harness,'reserve_media_item',reserved,raising=False)
        monkeypatch.setattr(core.economy,'resolve_user_tier',tier)
        async with httpx.AsyncClient(transport=httpx.MockTransport(provider)) as http:
            handler=CastImageHandler(replicate_token='test',http_client=http)
            inp=CastImageInput(cast_id='a',prompt='A',media_style='live_action',output_dir=root,output_path=output)
            token=activate(bound)
            try:
                assert (await handler.generate(inp)).success
            finally:
                purchase._binding.reset(token)
            output.unlink()
            with activate_usage_context(user_id=bound.owner_user_id,usage_job_id=bound.usage_job_id,run_id='reference_build'):
                lease=await billing.reserve_media_item(project_dir=root,stage='references',item_id='cast:a',
                    input_hash=bound.input_hash,provider='replicate',model='google/nano-banana-2-lite',
                    max_cost_usd=.15,durable_artifact_path=output)
            assert lease.should_execute and lease._closed
            with lease.usage_context():
                result=await handler.generate(inp)
            assert result.success and output.is_file()
            await lease.settle(artifact_content_hash='f'*64)
            assert calls == ['POST','GET','GET']
            assert harness.settlements == [] and harness.releases == []
    asyncio.run(run())


def test_reference_settlement_uses_existing_formula_once_and_exact_purchase_cost(harness):
    async def run():
        bound=binding();key=purchase.purchase_id(bound.billing_item_id)
        harness.rows[key]={**bound.data(),'id':key,'state':'response_received','response_status':'succeeded',
            'provider':'replicate','model':'google/nano-banana-2-lite','provider_request_id':'original1'}
        harness.costs=[{'provider':'replicate','model':'google/nano-banana-2-lite','request_kind':'image',
            'provider_reported_cost_usd':.04,'estimated_cost_usd':.039,
            'metadata':{'reference_purchase_id':key,'prediction_id':'original1'}}]
        lease=billing.MediaItemLease(True,item_charge_id=bound.billing_item_id,lease_token=bound.lease_token,
            stage='references',max_cost_usd=.15,metadata={'reference_purchase':bound.data()})
        await lease.settle(artifact_content_hash='f'*64)
        await lease.settle(artifact_content_hash='f'*64)
        assert len(harness.settlements)==1
        assert harness.settlements[0]['actual_cost_usd']==pytest.approx(.04)
        assert harness.settlements[0]['provider_request_id']=='original1'
        harness.costs[0]['metadata']['prediction_id']='invented'
        lease._closed=False
        with pytest.raises(billing.MediaItemBillingError,match='differs'):
            await lease.settle(artifact_content_hash='f'*64)
        assert len(harness.settlements)==1
    asyncio.run(run())


def test_no_fallback_after_paid_terminal_failure_and_unbound_production_is_closed(harness,monkeypatch,tmp_path):
    async def run():
        calls=[]
        async def provider(request):
            calls.append(request.method)
            return httpx.Response(200,json={'id':'paidfailed1','status':'failed','error':'capacity'})
        async with httpx.AsyncClient(transport=httpx.MockTransport(provider)) as http:
            handler=CastImageHandler(replicate_token='test',http_client=http)
            token=activate(binding())
            try:
                result=await handler.generate(CastImageInput(cast_id='a',prompt='A',media_style='live_action',output_dir=tmp_path))
                assert not result.success
            finally:
                purchase._binding.reset(token)
            assert calls==['POST']
            assert next(iter(harness.rows.values()))['response_status']=='failed'
            monkeypatch.setenv('MORPHEUSWIRE_CURRENT_RUN_ID','reference_build')
            with pytest.raises(purchase.ProviderOutcomeUncertain,match='canonical purchase binding'):
                await handler.generate(CastImageInput(cast_id='b',prompt='B',media_style='live_action',output_dir=tmp_path))
            assert calls==['POST']
    asyncio.run(run())
