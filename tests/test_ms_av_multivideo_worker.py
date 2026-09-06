"""Offline whole-cloud lifecycle faults; real FFmpeg, intercepted DB/HTTP only."""
import json
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest

from pipeline.directing.av_multivideo_paid import MULTIVIDEO, PROFILES
from pipeline.directing.av_profiles import AUDIO, AV, AVAuditError
from pipeline.production import av_multivideo_operator as multi
from pipeline.production import av_operator as old
from pipeline.production.artifacts import ArtifactError
from pipeline.production.av_multivideo_archive import restore_archive
from pipeline.production.av_multivideo_observation import (
    ReplicateMultivideoAVTransport,
)
from pipeline.production.board import canonical, digest
from tests.test_ms_av_multivideo import fixture, sha
from tests.test_ms_av_multivideo import videos as _videos
from tests.test_ms_av_observation import terminal
from tests.test_ms_av_operator import DB, advance
from tests.test_ms_director_media import fixture as sdk_fixture

videos = _videos


class MultiDB(DB):
    async def rpc(self, name, p):
        aliases = {'morpheuswire_dispatch_multivideo_av_audit':'morpheuswire_dispatch_av_audit',
            'morpheuswire_attach_multivideo_av_control':'morpheuswire_attach_av_audit_control',
            'morpheuswire_reserve_multivideo_av_observation':'morpheuswire_reserve_av_observation',
            'morpheuswire_begin_multivideo_av_observation':'morpheuswire_begin_av_observation',
            'morpheuswire_settle_multivideo_av_observation':'morpheuswire_settle_av_observation'}
        result = await super().rpc(aliases.get(name,name),p)
        self.rpcs[-1] = name
        if name == 'morpheuswire_dispatch_multivideo_av_audit':
            self.table('morpheuswire_pipeline_jobs')[result['job_id']]['payload']['operator_av_audit']['format'] = multi.DISPATCH_FORMAT
        if name == 'morpheuswire_attach_multivideo_av_control':
            control,archive = (json.loads(p[key]) for key in ('p_control_canonical','p_archive_canonical'))
            assert digest(control) == p['p_control_reference']['sha256']
            assert digest(archive) == control['archive_reference']['sha256']
            self.table('test_archive_controls')[p['p_run_id']] = control
        if name == 'morpheuswire_reserve_multivideo_av_observation':
            approval,archive = (json.loads(p[key]) for key in ('p_approval_canonical','p_archive_canonical'))
            assert digest(archive) == approval['archive_reference']['sha256']
            assert self.table('test_archive_controls')[p['p_run_id']]['approval_reference'] == p['p_approval_reference']
            grant = self.table('morpheuswire_av_observation_authorizations')[p['p_attempt_id']]
            if grant['request_profile_id'] == AV:
                grant['request_profile_id'] = MULTIVIDEO
        return result


def seed_originals(db, data):
    """Give synthetic source rows real immutable Storage paths and recursive hashes."""
    entries = data['entries']
    index = {r['reference']['artifact_id']:r for r in entries}

    def rewrite(value):
        if isinstance(value,dict):
            if set(value) >= {'artifact_id','sha256','media_type','durable_uri'} and value['artifact_id'] in index:
                return {**{key:rewrite(item) for key,item in value.items()},**index[value['artifact_id']]['reference']}
            result = {key:rewrite(item) for key,item in value.items()}
            if 'task_json' in result:
                result['task_json'] = canonical(rewrite(json.loads(result['task_json']))).decode()
                result['task_sha256'] = sha(result['task_json'].encode())
            if result.get('format','').startswith('ms.compiled-video/'):
                result['request_digest'] = digest({key:item for key,item in result.items() if key != 'request_digest'})
            return result
        return [rewrite(item) for item in value] if isinstance(value,list) else value

    for _ in range(30):
        changed = False
        for entry in entries:
            ref = entry['reference']
            raw = canonical(rewrite(json.loads(entry['bytes']))) if ref['media_type'] == 'application/json' else entry['bytes']
            new_ref = {**ref,'sha256':sha(raw),'durable_uri':
                f"supabase://project-assets/test-project/ms/production/{entry['role']}/{ref['artifact_id']}/{sha(raw)}"}
            changed |= raw != entry['bytes'] or ref != new_ref
            entry.update(bytes=raw,reference=new_ref)
        if not changed:
            break
    assert not changed
    data.update(selected=rewrite(data['selected']),predecessor=rewrite(data['predecessor']),
        rejected_review=rewrite(data['rejected_review']))
    for entry in entries:
        ref = entry['reference']
        key = ref['durable_uri'].removeprefix('supabase://project-assets/')
        db.objects['project-assets/'+key] = entry['bytes']
        db.table('morpheuswire_project_assets')[ref['artifact_id']] = {
            'id':ref['artifact_id'],'project_id':'test-project','metadata':{'namespace':'production','role':entry['role']},
            'checksum_sha256':ref['sha256'],'storage_object_path':key,'storage_bucket':'project-assets',
            'content_type':ref['media_type'],'byte_size':len(entry['bytes'])}


async def setup(videos, *, rejected=True, still_count=8):
    data = fixture(videos,rejected=rejected,still_count=still_count)
    db = MultiDB()
    db.user = data['selected']['user_id']
    db.table('user_projects')['test-project']['owner_user_id'] = db.user
    stamp,plan = sdk_fixture('context')['revision'],sdk_fixture('budget')
    stamp['budget_revision'] = plan['budget_revision']
    candidate = next(row for row in data['entries'] if row['reference'] == data['selected']['candidate_reference'])
    value = json.loads(candidate['bytes']); value['revision_stamp'] = stamp; candidate['bytes'] = canonical(value)
    seed_originals(db,data)
    selected = data['selected']
    operator = multi.MultivideoAVOperator(db,settle_wallet=db.settle_wallet)
    source_run = selected['run_id']
    candidate = await operator.document('test-project',db.user,selected['candidate_reference'])
    compiled = await operator.document('test-project',db.user,selected['compiled_request_reference'])
    director = await operator.document('test-project',db.user,selected['director_input_reference'])
    media_id = candidate['acceptance']['video_attempt_id']
    receipt = await operator.put({'project_id':'test-project','user_id':db.user},{'id':'historical-source-id'},role='observation')
    attempt = {'id':media_id,'run_id':source_run,'status':'complete','outcome':'delivered',
        'artifact_id':selected['source_reference']['artifact_id'],'actual_micro_usd':100,
        'input_manifest':selected['compiled_request_reference'],'request_digest':compiled['request_digest'],
        'provider_request_id':'historical-source-id','response_manifest':receipt}
    db.table('morpheuswire_production_attempts')[media_id] = attempt
    db.table('morpheuswire_production_runs')[source_run] = data['run']
    db.table('morpheuswire_production_budgets')[source_run] = {'id':source_run,'project_id':'test-project',
        'owner_user_id':db.user,'plan':plan,'revision_stamp':stamp}
    db.table('morpheuswire_media_item_charges')['source'] = {'id':'source','project_id':'test-project','user_id':db.user,
        'status':'settled','actual_cost_usd':0.0001,'provider_request_id':'historical-source-id',
        'metadata':{'production_attempt_id':media_id,'cloud_artifact':selected['source_reference']}}
    diagnostic = await operator.put({'project_id':'test-project','user_id':db.user},{
        'format':'ms.media_contract_diagnostic/v1','request_digest':attempt['request_digest'],
        'output_reference':selected['source_reference'],'contract_warnings':[]},role='observation')
    db.table('morpheuswire_media_contract_checks')[media_id] = {'run_id':source_run,'attempt_id':media_id,
        'request_digest':attempt['request_digest'],'output_reference':selected['source_reference'],
        'diagnostic_reference':diagnostic,'contract_warnings':[]}
    for table,key in [('morpheuswire_production_clip_acceptances','predecessor'),('morpheuswire_production_reviews','rejected_review')]:
        if data[key]: db.table(table)[data[key]['id']] = data[key]
    now = datetime.now(timezone.utc)
    selection = {'format':multi.SELECTION_FORMAT,'source_project_id':'test-project','user_id':db.user,
        'source_run_id':source_run,**{key:selected[key] for key in ('clip_id','source_reference','candidate_reference',
        'director_input_reference','direction_reference','compiled_request_reference')},'media_attempt_id':media_id,
        'image_references':[{key:ref[key] for key in ('artifact_id','sha256','media_type','durable_uri')} for ref in director['attachments']],
        'audit_project_id':'synthetic-multivideo','audit_run_id':str(uuid4()),'request_profile_ids':list(PROFILES),
        'rejected_review_id':data['rejected_review']['id'] if data['rejected_review'] else None,
        'reason':'Offline intercepted lifecycle test only.','recorded_at':now.isoformat(),
        'expires_at':(now+timedelta(hours=1)).isoformat(),'maximum_micro_usd':6_000_000,
        'operator_authorized':True,'automatic_acceptance':False}
    reference = await operator.put({'project_id':'test-project','user_id':db.user},selection)
    return db,operator,selection,reference


async def prepared(videos, **kwargs):
    db,operator,selected,reference = await setup(videos,**kwargs)
    dispatch = await operator.dispatch(source_project_id='test-project',user_id=db.user,
        selection_reference=reference,worker_revision='synthetic123')
    job = await db.claim_pipeline_job('synthetic-worker',worker_origin='railway-prod',worker_revision='synthetic123')
    binding = {'job_id':job['id'],'fence_token':job['project_fence_token'],
        'fence_version':job['project_fence_version'],'worker_name':'synthetic-worker'}
    ref = await operator.prepare(dispatch={**dispatch,'user_id':db.user,'job_key':old.JOB_KEY},binding=binding)
    control = await operator.load_control(selected['audit_project_id'],db.user,ref)
    db.table('morpheuswire_pipeline_jobs')[job['id']]['status'] = 'queued'
    return db,operator,selected,control,ref


def transport(db, *, processing=False, unknown=False, cost_unknown=False, stop_after_first_post=False, output=None):
    calls = []
    def respond(request):
        calls.append((request.method,request.url.path))
        if request.method == 'POST':
            assert len([event for event in db.events if event[0] == 'reserve']) == 2
            body = json.loads(request.content)
            which = AUDIO if body.get('version') else AV
            if stop_after_first_post and which == AV: db.valid = False
            if unknown and which == AV: raise httpx.ReadError('intercepted lost response')
        else:
            which = AV if request.url.path.endswith('multi-source') else AUDIO
        value = terminal(which,id='multi-source' if which == AV else 'blind-pcm')
        if output is not None and which == AV: value['output'] = output
        if request.method == 'POST' and processing: value.update(status='processing',output=None)
        if cost_unknown: value['metrics'] = {}
        return httpx.Response(201 if request.method == 'POST' else 200,content=json.dumps(value,ensure_ascii=True).encode())
    result = ReplicateMultivideoAVTransport(api_key='synthetic',_transport=httpx.MockTransport(respond))
    result.verify_profile = AsyncMock()
    return result,calls


def remove_original_project(db):
    db.table('user_projects').pop('test-project')
    for table in db.tables.values():
        for identity,row in list(table.items()):
            if row.get('project_id') == 'test-project': del table[identity]
    for key in list(db.objects):
        if key.startswith('project-assets/test-project/'): del db.objects[key]


@pytest.mark.asyncio
async def test_inspect_and_dispatch_do_not_decode_or_spend(videos,monkeypatch):
    db,operator,selected,ref = await setup(videos)
    before = deepcopy((db.tables,db.objects,db.requests))
    info = await operator.inspect(selected)
    assert info['image_count'] == 14 and not info['source_bytes_decoded'] and not info['representation_verified']
    assert before == (db.tables,db.objects,db.requests)
    monkeypatch.setattr(multi,'inspect_multivideo_source',AsyncMock(side_effect=AssertionError('No local decode')))
    await operator.dispatch(source_project_id='test-project',user_id=db.user,selection_reference=ref,worker_revision='synthetic123')
    assert not db.events and not db.settlements


@pytest.mark.asyncio
async def test_complete_archive_reproduces_from_copies_only_then_pair_recovers_without_originals(videos):
    db,operator,selected,control,reference = await prepared(videos)
    archive = await operator.document(control['project_id'],db.user,control['archive_reference'])
    assert len(archive['video_references']) == 3 and len(archive['image_references']) == 8
    assert len(archive['projection']['attachment_partition']) == 14
    assert all(copy['source_reference']['sha256'] == copy['copied_reference']['sha256'] for copy in archive['copies'])
    compiled = next(copy for copy in archive['copies'] if copy['source_reference'] == selected['compiled_request_reference'])
    _,raw = await operator.read(control['project_id'],db.user,compiled['copied_reference'],'manifest')
    assert json.loads(raw)['references'][0]['uri'].startswith('data:image/png;base64,')
    remove_original_project(db)
    assert await restore_archive(multi.MultivideoAVOperator(db),project_id=control['project_id'],user_id=db.user,
        run_id=control['run_id'],reference=control['archive_reference'],reproduce=True) == archive
    first,calls = transport(db,processing=True)
    try:
        operator.transport = first
        args = {'project_id':control['project_id'],'user_id':db.user,'control_reference':reference}
        assert (await advance(operator,**args))['status'] == 'awaiting_same_audit'
        assert [method for method,_ in calls] == ['POST','POST']
        cold = multi.MultivideoAVOperator(db,transport=first,settle_wallet=db.settle_wallet)
        result = await advance(cold,**args)
        assert result['status'] == 'advisory_pair_wallet_settled' and not result['automatic_acceptance']
        assert [method for method,_ in calls] == ['POST','POST','GET','GET']
        assert len(db.settlements) == 2 and len(db.table('morpheuswire_credit_transactions')) == 1
        assert len(db.table('morpheuswire_token_usage')) == 2 and result['reports'][0]['contract_warnings']
        before = deepcopy((db.settlements,db.table('morpheuswire_credit_transactions')))
        db.table('morpheuswire_pipeline_jobs')[control['job_id']]['status'] = 'queued'
        await advance(multi.MultivideoAVOperator(db,transport=None,settle_wallet=db.settle_wallet),**args)
        assert before == (db.settlements,db.table('morpheuswire_credit_transactions'))
        assert len(calls) == 4
    finally:
        await first.aclose()


@pytest.mark.asyncio
async def test_corrupt_archived_original_refuses_before_any_paid_reserve(videos):
    db,operator,_,control,reference = await prepared(videos)
    archive = await operator.document(control['project_id'],db.user,control['archive_reference'])
    original_sample = next(row for row in archive['copies'] if row['role'] == 'video_sample')
    key = original_sample['copied_reference']['durable_uri'].removeprefix('supabase://')
    db.objects[key] += b'corrupt'
    operator.transport, calls = transport(db)
    try:
        with pytest.raises(ArtifactError,match='verification'):
            await advance(operator,project_id=control['project_id'],user_id=db.user,control_reference=reference)
        assert not calls and not db.events and not db.settlements
    finally:
        await operator.transport.aclose()


@pytest.mark.asyncio
@pytest.mark.parametrize('failure',['unknown','cost_unknown'])
async def test_uncertain_paid_identity_or_cost_retains_hold_without_replacement(videos,failure):
    db,operator,_,control,reference = await prepared(videos)
    operator.transport,calls = transport(db,**{failure:True})
    try:
        args = {'project_id':control['project_id'],'user_id':db.user,'control_reference':reference}
        result = await advance(operator,**args)
        assert result['status'] == 'awaiting_same_audit'
        assert db.table('morpheuswire_production_budgets')[control['run_id']]['held_micro_usd'] > 0
        assert not db.table('morpheuswire_credit_transactions')
        if failure == 'unknown':
            attempt = db.table('morpheuswire_production_attempts')[control['attempts'][MULTIVIDEO]]
            assert attempt['status'] == 'submitting' and not attempt.get('provider_request_id')
        before = list(calls)
        db.table('morpheuswire_pipeline_jobs')[control['job_id']]['status'] = 'queued'
        await advance(multi.MultivideoAVOperator(db,transport=None,settle_wallet=db.settle_wallet),**args)
        assert calls == before
    finally:
        await operator.transport.aclose()


@pytest.mark.asyncio
async def test_new_transport_does_not_accept_original_or_disabled_prototype(videos,monkeypatch):
    from tests.test_ms_av_observation import _observation
    _db,service,request,_args = await _observation(videos[0])
    new = ReplicateMultivideoAVTransport(api_key='synthetic',_transport=httpx.MockTransport(lambda _:pytest.fail('No POST')))
    try:
        with pytest.raises(AVAuditError,match='Immutable paid multi-video'):
            await new.submit(request,on_identity=AsyncMock())
        assert request['request_profile_id'] == AV
    finally:
        await new.aclose(); await service.transport.aclose()


async def actual_worker(db,monkeypatch,client=None):
    from workers import av_audit
    monkeypatch.setenv('RAILWAY_ENVIRONMENT_ID','intercepted-env')
    monkeypatch.setenv('RAILWAY_SERVICE_ID','intercepted-service')
    monkeypatch.setattr(av_audit,'MultivideoAVOperator',lambda persistence: multi.MultivideoAVOperator(
        persistence,settle_wallet=db.settle_wallet))
    def construct(**_):
        assert client is not None,'Terminal copied-cloud recovery must not need provider credentials'
        return client
    monkeypatch.setattr(av_audit,'ReplicateMultivideoAVTransport',construct)
    job = await db.claim_pipeline_job('synthetic-worker',worker_origin='railway-prod',worker_revision='synthetic123')
    await av_audit.run_claimed_av_audit(db,job,worker_name='synthetic-worker',worker_origin='railway-prod')
    return db.table('morpheuswire_pipeline_jobs')[job['id']]


@pytest.mark.asyncio
@pytest.mark.parametrize('count',[1,2])
async def test_recognized_stopped_worker_cancels_only_new_exact_slots_without_usage_or_credits(videos,monkeypatch,count):
    from tests.test_ms_av_operator import stopped_fixture
    db,operator,_,control,reference = await prepared(videos)
    operator.transport,calls = transport(db)
    db.stop_after_reserve = count
    try:
        with pytest.raises(old.OperatorError,match='fence lost'):
            await advance(operator,project_id=control['project_id'],user_id=db.user,control_reference=reference)
        assert not calls and len(db.events) == count
        stopped_fixture(db,control)
        remove_original_project(db)
        job = await actual_worker(db,monkeypatch)
        assert job['status'] == 'complete' and not db.table('morpheuswire_token_usage')
        assert not db.table('morpheuswire_credit_transactions') and db.wallet_calls == 0
        completion = await operator.document(control['project_id'],db.user,job['result']['operator_av_completion'])
        assert completion['wallet_credits'] == 0 and completion['audit_status'] == 'canceled'
        assert {row['attempt_id'] for row in completion['canceled_slots']} == set(control['attempts'].values())
        assert old.stable(control['run_id'],AV) not in control['attempts'].values()
    finally:
        await operator.transport.aclose()


@pytest.mark.asyncio
@pytest.mark.parametrize('unknown',[False,True])
async def test_stopped_worker_preserves_one_paid_identity_and_never_submits_missing_companion(videos,monkeypatch,unknown):
    from tests.test_ms_av_operator import stopped_fixture
    db,operator,_,control,reference = await prepared(videos)
    operator.transport,calls = transport(db,stop_after_first_post=True,unknown=unknown)
    try:
        with pytest.raises(old.OperatorError,match='fence lost'):
            await advance(operator,project_id=control['project_id'],user_id=db.user,control_reference=reference)
        assert [method for method,_ in calls] == ['POST']
        stopped_fixture(db,control)
        remove_original_project(db)
        job = await actual_worker(db,monkeypatch)
        if unknown:
            assert job['status'] == 'error' and not db.table('morpheuswire_credit_transactions')
            assert db.table('morpheuswire_production_budgets')[control['run_id']]['held_micro_usd'] == 5_800_000
        else:
            assert job['status'] == 'complete' and len(db.table('morpheuswire_token_usage')) == 1
            completion = await operator.document(control['project_id'],db.user,job['result']['operator_av_completion'])
            assert completion['audit_status'] == 'partial' and len(completion['reports']) == 1
            assert not completion['automatic_acceptance'] and len(db.table('morpheuswire_credit_transactions')) == 1
        assert [method for method,_ in calls] == ['POST']
    finally:
        await operator.transport.aclose()


@pytest.mark.asyncio
async def test_unrepresentable_context_refuses_before_archive_budget_or_reserve(videos):
    db,operator,selected,reference = await setup(videos,still_count=11)
    dispatched = await operator.dispatch(source_project_id='test-project',user_id=db.user,
        selection_reference=reference,worker_revision='synthetic123')
    job = await db.claim_pipeline_job('synthetic-worker',worker_origin='railway-prod',worker_revision='synthetic123')
    with pytest.raises(AVAuditError,match='ten-image provider bound'):
        await operator.prepare(dispatch={**dispatched,'user_id':db.user,'job_key':old.JOB_KEY},binding={
            'job_id':job['id'],'fence_token':job['project_fence_token'],'fence_version':job['project_fence_version'],
            'worker_name':'synthetic-worker'})
    assert selected['audit_run_id'] not in db.table('morpheuswire_production_budgets')
    assert not db.events and not db.settlements


@pytest.mark.asyncio
async def test_actual_persistence_capability_allowlist_accepts_exact_new_pair_only():
    from types import SimpleNamespace

    from persistence.pipeline_jobs import PipelineJobs
    receiver = SimpleNamespace(rpc=AsyncMock(return_value=[]))
    await PipelineJobs.claim_pipeline_job(receiver,'new',worker_origin='railway-prod',worker_revision='reviewed',
        capabilities=[old.CAPABILITY,multi.CAPABILITY])
    assert receiver.rpc.call_args.args[0] == 'claim_morpheuswire_pipeline_job_with_capabilities'
    assert receiver.rpc.call_args.args[1]['p_capabilities'] == [old.CAPABILITY,multi.CAPABILITY]
    receiver.rpc.reset_mock()
    with pytest.raises(ValueError,match='Unknown'):
        await PipelineJobs.claim_pipeline_job(receiver,'unknown',capabilities=[multi.CAPABILITY,'unknown'])
    assert not receiver.rpc.called


@pytest.mark.asyncio
@pytest.mark.parametrize('output',[['['*1200+'0'+']'*1200],['\ud800'],['x'*1_000_001]],
    ids=['nested_parse_overflow','unpaired_surrogate','oversized_advisory'])
async def test_unusable_paid_advisory_still_keeps_receipt_cost_and_cold_warning(videos,output):
    db,operator,_,control,reference = await prepared(videos)
    operator.transport,calls = transport(db,output=output)
    try:
        args = {'project_id':control['project_id'],'user_id':db.user,'control_reference':reference}
        result = await advance(operator,**args)
        assert result['status'] == 'advisory_pair_wallet_settled'
        report = await operator.document(control['project_id'],db.user,result['reports'][0]['report_reference'],'observation')
        assert report['findings'] is None and report['contract_warnings'] and not report['human_audio_heard']
        response = await operator.document(control['project_id'],db.user,report['provider_response_reference'],'observation')
        assert response['output'] == output and len(db.settlements) == 2 and len(calls) == 2
        db.table('morpheuswire_pipeline_jobs')[control['job_id']]['status'] = 'queued'
        replay = await advance(multi.MultivideoAVOperator(db,transport=None,settle_wallet=db.settle_wallet),**args)
        assert replay['reports'][0] == result['reports'][0] and len(calls) == 2
    finally:
        await operator.transport.aclose()
