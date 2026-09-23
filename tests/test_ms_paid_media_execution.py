"""Intercepted provider/cloud lifecycle; not live DB recovery or media quality."""
import base64
import hashlib
from copy import deepcopy
from io import BytesIO
from uuid import uuid4
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from PIL import Image

from pipeline.directing.image_compile import MODEL, compile_image_request
from pipeline.directing.paid import PaidDirectorError
from pipeline.directing.video_routes import VideoProfileError, compile_video_request, get_video_profile
from pipeline.media.billing import MediaItemLease
from pipeline.production.board import canonical
from pipeline.production.media_execution import PaidMediaExecution
from pipeline.production.tariffs import Meter, TariffSnapshot
from tests.test_ms_cloud_artifacts import StorageDouble
from tests.test_ms_director_media import fixture, pixels


@pytest.mark.asyncio
async def test_production_media_settlement_projects_one_idempotent_progressive_event():
    service = PaidMediaExecution.__new__(PaidMediaExecution)
    service.client = SimpleNamespace(rpc=AsyncMock(return_value={}))
    run_id, attempt_id, usage_job_id = (str(uuid4()) for _ in range(3))
    await service._append_progressive_settlement_event(
        run_id=run_id, attempt={'id': attempt_id, 'usage_job_id': usage_job_id},
        actual_micro_usd=250000, cost_basis='provider_invoice', settled_credits=11)
    name, payload = service.client.rpc.await_args.args
    assert name == 'morpheuswire_append_progressive_run_event'
    assert payload['p_event_id'] == 'media_settled:' + attempt_id
    assert payload['p_metadata']['settlement']['creditFee'] == 11
    assert payload['p_metadata']['settlement']['providerActualCostUsd'] == pytest.approx(.25)


@pytest.mark.asyncio
async def test_non_production_media_context_does_not_emit_progressive_event():
    service = PaidMediaExecution.__new__(PaidMediaExecution)
    service.client = SimpleNamespace(rpc=AsyncMock(return_value={}))
    await service._append_progressive_settlement_event(
        run_id='local-run', attempt={'id': 'local-attempt', 'usage_job_id': 'local-usage'},
        actual_micro_usd=250000, cost_basis='tariff_observed', settled_credits=11)
    service.client.rpc.assert_not_awaited()


async def setup(monkeypatch, tmp_path, category='image', provider='xai', profile_id=None):
    db = StorageDouble()
    db.wallets, db.events, db.settlements = {}, [], []
    run_id, attempt_id, job_id, fence_token = (str(uuid4()) for _ in range(4))
    revision = fixture('context')['revision']
    frame=pixels('blue',(1376,768))
    compiled = (compile_image_request(prompt='An empty quiet room.', references=[], operation='generate',
        base_artifact_id=None, revision=revision) if category == 'image' else compile_video_request(
        request_profile_id=profile_id or ('seedance_i2v_adaptive_480p_v3' if provider == 'replicate' else 'xai_i2v_480p_native_v2'), prompt='The curtain stirs.',
        references=[{'artifact_id': 'frame_1', 'role': 'opening_anchor', 'sha256': hashlib.sha256(frame).hexdigest(),
            'media_type': 'image/png', 'uri': 'data:image/png;base64,'+base64.b64encode(frame).decode()}],
        selected_frame_ids=['frame_1'], target_duration_ms=4000, expected_artifact_ids=['frame_1'],
        branch_revision=revision, visual_input_mode='single_frame'))
    tariff = TariffSnapshot('test-tariff', 'replicate' if category == 'image' else provider,
        MODEL if category == 'image' else 'bytedance/seedance-2.5' if provider == 'replicate' else 'grok-imagine-video-1.5', 'image' if category == 'image' else 'image_to_video',
        '2026-09-05T00:00:00Z', (Meter('output_images', 11),) if category == 'image' else (
            Meter('generated_ms', 1), Meter('input_images', 3)), fees_and_taxes_included=True)
    class Transport:
        fail_fetch = False
        async def submit(self, request, *, on_identity):
            db.events.append('POST')
            assert db.attempt['media_wallet'] and db.attempt['status'] == 'submitting'
            await on_identity('provider-one')
            assert db.attempt['provider_request_id'] == 'provider-one'
            return {'id': 'provider-one', 'status': 'pending'}
        async def recover(self, identity):
            assert identity == 'provider-one'
            db.events.append('GET')
            if category == 'image':
                return {'id': identity, 'model': MODEL, 'status': 'succeeded', 'output': ['https://replicate.delivery/image.png']}
            if provider == 'replicate':
                return {'id': identity, 'model': 'bytedance/seedance-2.5', 'status': 'succeeded',
                    'version': 'synthetic-provider-version', 'output': 'https://replicate.delivery/video.mp4',
                    'input': {'duration':4,'resolution':'480p'},
                    'metrics': {'predict_time': 70,'video_output_duration_seconds':4,
                        'model_variant':'non_video_in','resolution_target':'480p'}}
            return {'id': identity, 'model': 'grok-imagine-video-1.5', 'status': 'done',
                'video': {'url': 'https://vidgen.x.ai/video.mp4', 'duration': 4}}
        async def fetch(self, url):
            assert db.attempt.get('response_manifest')
            db.events.append('fetch')
            if self.fail_fetch:
                raise PaidDirectorError('temporary download failure')
            if category == 'image':
                out = BytesIO()
                with Image.open(BytesIO(pixels('blue'))) as image:
                    image.convert('RGB').save(out, format='JPEG')
                return out.getvalue()
            return b'synthetic paid video bytes'
    transport = Transport()
    service = PaidMediaExecution(db, transport=transport, category=category, namespace='test-paid-media')
    request_artifact = await service.cloud.put(project_id='test-project', user_id=db.user, content=canonical(compiled),
        media_type='application/json', role='manifest')
    facts = service.request_facts(compiled)
    db.attempt = {'id': attempt_id, 'run_id': run_id, 'target_id': 'target_1', 'category': category,
        'status': 'reserved', 'request_digest': compiled['request_digest'], 'revision_stamp': revision,
        'tariff_snapshot': tariff.reservation_snapshot(facts['quantities']), 'input_manifest': request_artifact.reference(),
        'maximum_micro_usd': tariff.maximum_charge(facts['quantities'])}
    db.authorization = {'id': str(uuid4()), 'actor_id': db.user, 'project_id': 'test-project',
        'stage': facts['stage'], 'status': 'authorized', 'authoring_revision': revision['story_revision'], 'metadata': {'mode': 'ms.director', 'production_run_id': run_id,
            'budget_revision': revision['budget_revision']}}
    async def get_authorization(project_id, stage, *, authoring_revision, production_run_id=None):
        assert (project_id, stage, authoring_revision, production_run_id) == (
            'test-project', facts['stage'], revision['story_revision'], run_id)
        return deepcopy(db.authorization)
    db.get_media_execution_authorization = get_authorization
    original_select = db.select_rows
    async def select_rows(table, *, filters, columns=None):
        if table == 'morpheuswire_production_budgets':
            return [{'id': run_id, 'project_id': 'test-project', 'owner_user_id': db.user}]
        if table == 'morpheuswire_media_item_charges':
            return [deepcopy(row) for row in db.wallets.values()]
        return await original_select(table, filters=filters, columns=columns)
    db.select_rows = select_rows
    async def rpc(name, value):
        if name == 'morpheuswire_append_progressive_run_event':
            rows = getattr(db, 'progressive_run_events', [])
            existing = next((row for row in rows if row['event_id'] == value['p_event_id']), None)
            if existing:
                if existing != value:
                    raise AssertionError('progressive event replay changed its identity')
                return {'event_id': value['p_event_id'], 'replayed': True}
            db.progressive_run_events = [*rows, deepcopy(value)]
            return {'event_id': value['p_event_id'], 'replayed': False}
        if name == 'morpheuswire_record_media_contract':
            assert value['p_request_digest'] == db.attempt['request_digest']
            assert value['p_diagnostic_reference'] in db.attempt['diagnostic_manifests']
            return {'recorded': True}
        if name == 'morpheuswire_bind_production_media_wallet':
            db.events.append('wallet_bound')
            db.attempt['media_wallet'] = {'item_charge_id': value['p_item_charge_id'],
                'lease_token': value['p_lease_token'], 'stage': facts['stage']}
        elif name == 'morpheuswire_begin_media_request':
            db.events.append('begin')
            db.attempt['status'] = 'submitting'
            return {'may_submit': True, 'attempt': deepcopy(db.attempt)}
        elif name == 'morpheuswire_settle_media_request':
            assert next(iter(db.wallets.values()))['status'] == 'settled'
            db.events.append('budget_settled')
            db.attempt.update(status='complete', outcome='delivered', artifact_id=value['p_artifact_id'],
                actual_micro_usd=value['p_actual_micro_usd'], actual_generated_ms=value['p_actual_generated_ms'],
                terminal_receipt=value['p_terminal_receipt'])
        else: raise AssertionError(name)
        return deepcopy(db.attempt)
    db.rpc = rpc
    class Budget:
        async def snapshot(self, **kwargs):
            return {'revision_stamp': revision, 'plan': {'tariff_revision': 'test-tariff'}}
        async def recover_attempt(self, **kwargs):
            action = 'operator_reconciliation' if db.attempt['status'] == 'submitting' and not db.attempt.get('provider_request_id') else 'continue'
            return {'attempt': deepcopy(db.attempt), 'action': action}
        async def record_receipt(self, **kwargs):
            db.events.append('receipt')
            db.attempt.update(status='submitted', provider_request_id=kwargs['provider_request_id'])
            return deepcopy(db.attempt)
        async def record_response(self, **kwargs):
            db.events.append('response_saved')
            db.attempt['response_manifest'] = kwargs['response_manifest']
            return deepcopy(db.attempt)
        async def record_diagnostic(self, **kwargs):
            refs = db.attempt.setdefault('diagnostic_manifests', [])
            if kwargs['diagnostic_manifest'] not in refs:
                refs.append(kwargs['diagnostic_manifest'])
            return deepcopy(db.attempt)
    service.budget = Budget()
    async def reserve_wallet(**kwargs):
        db.events.append('wallet_reserved')
        identity, token = str(uuid4()), str(uuid4())
        db.wallets[identity] = {'id': identity, 'lease_token': token, 'status': 'reserved',
            'provider': facts['provider'], 'model': facts['model'], 'stage': facts['stage'],
            'max_cost_usd': kwargs['max_cost_usd'], 'metadata': kwargs['metadata'], 'usage_job_id': str(uuid4())}
        return MediaItemLease(enabled=True, item_charge_id=identity, lease_token=token,
            item_id='target_1', stage=facts['stage'], max_cost_usd=kwargs['max_cost_usd'])
    async def settle_wallet(**kwargs):
        db.events.append('wallet_settled')
        db.settlements.append(kwargs)
        assert kwargs['artifact_content_hash'] in {row['checksum_sha256'] for row in db.rows.values()}
        db.wallets[kwargs['item_charge_id']].update(status='settled', lease_token=None)
        return {'reason': 'settled'}
    db.settle_media_item = settle_wallet
    monkeypatch.setattr('pipeline.production.media_execution.reserve_media_item', reserve_wallet)
    monkeypatch.setattr('pipeline.media.billing.get_persistence_client', lambda: db)
    if category == 'video':
        async def inspect(raw, *, include_frame_rate=False, include_track_timing=False):
            if provider == 'replicate':
                assert include_frame_rate and include_track_timing
                return {'media_type':'video/mp4','role':'clip','generated_ms':4064,'measured_media':{
                    'width':864,'height':480,'duration_ms':4064,'frame_rate':'24/1','motion_duration_ms':4042,
                    'audio_duration_ms':4064,'audio_stream_count':1,'motion_frame_count':97,
                    'has_audio_stream':True,'full_stream_decode_passed':True}}
            return {'media_type': 'video/mp4', 'role': 'clip', 'generated_ms': 4000}
        service.inspect_output = inspect
    options = {'project_id': 'test-project', 'user_id': db.user, 'run_id': run_id, 'attempt_id': attempt_id,
        'project_dir': tmp_path/'test-project', 'stage': facts['stage'], 'job_id': job_id,
        'fence_token': fence_token, 'fence_version': 1}
    return db, service, options, transport, compiled, tariff


@pytest.mark.asyncio
async def test_actual_jpeg_settles_original_png_request_but_warning_survives_paid_replay(monkeypatch, tmp_path):
    from pipeline.directing.image_compile import _compile_image_request
    db, service, options, _, current, price = await setup(monkeypatch, tmp_path)
    old = _compile_image_request(prompt=current['payload']['input']['prompt'], references=[], operation='generate',
        base_artifact_id=None, revision=current['revision'], request_profile_id='replicate_nano_banana_2_lite_16x9_png_v2')
    source = await service.cloud.put(project_id=options['project_id'], user_id=db.user, content=canonical(old),
        media_type='application/json', role='manifest')
    db.attempt.update(input_manifest=source.reference(), request_digest=old['request_digest'])
    # This receipt and wallet predate retirement; no new POST is allowed now.
    await service._wallet(project_id=options['project_id'], user_id=db.user, run_id=options['run_id'],
        attempt=db.attempt, project_dir=options['project_dir'], stage='frames', facts=service.request_facts(old))
    db.attempt.update(status='submitted', provider_request_id='provider-one')
    result = await service.execute(**options)
    assert result['status'] == 'delivered_with_warnings' and result['attempt']['status'] == 'complete'
    assert result['output_reference']['media_type'] == 'image/jpeg'
    assert result['contract_warnings'] == [{'code': 'provider_output_format_mismatch',
        'requested_media_type': 'image/png', 'actual_media_type': 'image/jpeg'}]
    diagnostic = await service._read(options['project_id'], db.user,
        result['attempt']['diagnostic_manifests'][0], 'observation')
    raw = diagnostic['raw_artifact_reference']
    assert raw['media_type'] == 'application/octet-stream'
    assert raw['sha256'] == result['output_reference']['sha256']
    assert db.settlements[0]['actual_cost_usd'] == price.maximum_charge({'output_images': 1})/1_000_000
    again = await service.execute(**options)
    assert again['status'] == 'delivered_with_warnings' and again['contract_warnings'] == result['contract_warnings']
    assert len(db.settlements) == 1 and db.events.count('POST') == 0


@pytest.mark.asyncio
async def test_retired_reserved_png_cannot_take_wallet_or_submission_marker(monkeypatch, tmp_path):
    from pipeline.directing.image_compile import _compile_image_request
    from pipeline.directing.prompts import DirectorInputError
    db, service, options, _, current, _ = await setup(monkeypatch, tmp_path)
    old = _compile_image_request(prompt=current['payload']['input']['prompt'], references=[], operation='generate',
        base_artifact_id=None, revision=current['revision'], request_profile_id='replicate_nano_banana_2_lite_16x9_png_v2')
    ref = await service.cloud.put(project_id=options['project_id'], user_id=db.user, content=canonical(old),
        media_type='application/json', role='manifest')
    db.attempt.update(input_manifest=ref.reference(), request_digest=old['request_digest'])
    with pytest.raises(DirectorInputError, match='recovery-only'):
        await service.execute(**options)
    assert db.attempt['status'] == 'reserved' and db.events == [] and not db.wallets


@pytest.mark.asyncio
@pytest.mark.parametrize('category', ['image', 'video'])
async def test_same_request_recovery_persists_response_and_artifact_before_exact_wallet_charge(monkeypatch, tmp_path, category):
    db, service, options, *_ = await setup(monkeypatch, tmp_path, category)
    result = await service.execute(**options)
    assert result['status'] == 'awaiting_same_response'
    assert db.events == ['wallet_reserved', 'wallet_bound', 'begin', 'POST', 'receipt']
    result = await service.execute(**options)
    assert result['status'] == 'delivered'
    expected = 11 if category == 'image' else 4003
    assert db.settlements[0]['actual_cost_usd'] == expected/1_000_000
    assert db.events[-4:] == ['response_saved', 'fetch', 'wallet_settled', 'budget_settled']
    assert len(db.settlements) == 1 and db.events.count('POST') == 1 and db.events.count('wallet_reserved') == 1
    assert (await service.execute(**options))['status'] == 'delivered'
    assert len(db.settlements) == 1 and db.events.count('POST') == 1


@pytest.mark.asyncio
async def test_seedance_paid_recovery_prices_named_billed_seconds_without_losing_aac_delivery(monkeypatch, tmp_path):
    db, service, options, transport, *_ = await setup(monkeypatch, tmp_path, 'video', 'replicate')
    selected = []
    class Suite:
        def for_provider(self, name):
            selected.append(name)
            assert name == 'replicate'
            return transport
    service.transport = Suite()
    assert (await service.execute(**options))['status'] == 'awaiting_same_response'
    db.authorization = None
    result = await service.execute(**options)
    assert result['status'] == 'delivered'
    assert selected == ['replicate', 'replicate'] and db.events.count('POST') == 1
    # Provider explicitly bills four seconds; the full delivered AAC is 4064ms.
    assert result['attempt']['actual_generated_ms'] == 4064
    assert db.settlements[0]['actual_cost_usd'] == 0.004003
    response = await service._read('test-project', db.user, result['response_reference'], 'observation')
    assert response['version'] == 'synthetic-provider-version' and response['metrics']['predict_time'] == 70


@pytest.mark.asyncio
async def test_download_retry_reads_cloud_response_reuses_wallet_and_never_posts(monkeypatch, tmp_path):
    db, service, options, transport, *_ = await setup(monkeypatch, tmp_path)
    await service.execute(**options)
    db.authorization = None  # Revocation cannot prevent retrieval of the bought result.
    transport.fail_fetch = True
    assert (await service.execute(**options))['status'] == 'awaiting_same_artifact'
    assert not db.settlements and db.attempt['response_manifest']
    transport.fail_fetch = False
    assert (await service.execute(**options))['status'] == 'delivered'
    assert db.events.count('POST') == 1 and db.events.count('GET') == 1


@pytest.mark.asyncio
@pytest.mark.parametrize('mutation', ['run', 'budget', 'actor', 'revoked', 'missing'])
async def test_new_wallet_refuses_grant_from_another_run_or_budget_before_reserving(monkeypatch, tmp_path, mutation):
    db, service, options, *_ = await setup(monkeypatch, tmp_path)
    if mutation == 'run':
        db.authorization['metadata']['production_run_id'] = str(uuid4())
    elif mutation == 'budget':
        db.authorization['metadata']['budget_revision'] = 'old-budget'
    elif mutation == 'actor':
        db.authorization['actor_id'] = str(uuid4())
    elif mutation == 'revoked':
        db.authorization['status'] = 'revoked'
    else:
        db.authorization = None
    with pytest.raises(PaidDirectorError, match='exact production run and budget'):
        await service.execute(**options)
    assert db.events == [] and not db.wallets


@pytest.mark.asyncio
async def test_uncertain_submit_keeps_same_wallet_and_refuses_second_post(monkeypatch, tmp_path):
    db, service, options, transport, *_ = await setup(monkeypatch, tmp_path)
    async def uncertain(*args, **kwargs):
        db.events.append('POST')
        raise PaidDirectorError('connection lost after write')
    transport.submit = uncertain
    assert (await service.execute(**options))['status'] == 'operator_reconciliation'
    assert (await service.execute(**options))['status'] == 'operator_reconciliation'
    assert db.events.count('POST') == 1 and next(iter(db.wallets.values()))['status'] == 'reserved'


@pytest.mark.asyncio
async def test_wallet_settlement_recovery_after_budget_failure_never_debits_twice(monkeypatch, tmp_path):
    db, service, options, *_ = await setup(monkeypatch, tmp_path)
    await service.execute(**options)
    original = db.rpc
    async def fail_budget(name, params):
        if name == 'morpheuswire_settle_media_request': raise OSError('transient budget DB error')
        return await original(name, params)
    db.rpc = fail_budget
    with pytest.raises(OSError): await service.execute(**options)
    assert len(db.settlements) == 1
    db.rpc = original
    assert (await service.execute(**options))['status'] == 'delivered'
    assert len(db.settlements) == 1


@pytest.mark.asyncio
async def test_unknown_fee_allowance_never_becomes_actual_charge(monkeypatch, tmp_path):
    db, service, options, *_ = await setup(monkeypatch, tmp_path)
    db.attempt['tariff_snapshot']['fees_and_taxes_included'] = False
    db.attempt['tariff_snapshot']['additional_max_micro_usd'] = 100
    db.attempt['tariff_snapshot']['maximum_micro_usd'] += 100
    db.attempt['maximum_micro_usd'] += 100
    await service.execute(**options)
    result = await service.execute(**options)
    assert result['status'] == 'awaiting_actual_cost' and result['output_reference']
    assert not db.settlements


@pytest.mark.asyncio
async def test_480p_output_settles_exact_invoice_and_preserves_diagnostic_on_replay(monkeypatch,tmp_path):
    db,service,options,transport,request,_=await setup(monkeypatch,tmp_path,'video',profile_id='xai_i2v_480p_native_v2')
    assert service.request_facts(request)['generated_ms']==4042
    async def inspect(raw,*,include_frame_rate=False):
        return {'media_type':'video/mp4','role':'clip','generated_ms':4042,
            'measured_media':{'duration_ms':4042,'width':854,'height':480,
                'frame_rate':'24/1','has_audio_stream':True,'full_stream_decode_passed':True}}
    service.inspect_output=inspect
    original=transport.recover
    async def recover(identity):
        return {**await original(identity),'usage':{'cost_in_usd_ticks':30_000_000}}
    transport.recover=recover
    assert (await service.execute(**options))['status']=='awaiting_same_response'
    result=await service.execute(**options)
    assert result['attempt']['actual_generated_ms']==4042 and result['attempt']['actual_micro_usd']==3000
    assert db.settlements[0]['actual_cost_usd']==0.003  # invoice, not bound or guessed zero
    assert result['status']=='delivered' and not result['contract_warnings']
    replay=await service.execute(**options)
    assert replay['status']==result['status'] and replay['contract_warnings']==result['contract_warnings']
    assert db.events.count('POST')==1 and len(db.settlements)==1


def test_removed_higher_resolution_profile_is_not_selectable():
    with pytest.raises(VideoProfileError, match='Unknown renderer request profile'):
        get_video_profile('xai_i2v_1080p_native_v3')
