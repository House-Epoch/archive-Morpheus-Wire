"""Exact URL transport with real input restore and synthetic signed Storage."""
import base64
import json
import time
from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest

from pipeline.directing.cloud_images import (
    CloudImageURLPolicy,
    issue_cloud_images,
    require_image_url_lifetime,
    verified_new_request_policy,
)
from pipeline.directing.executor_config import director_route
from pipeline.directing.media import DirectorMediaLimits, prepare_image_director
from pipeline.directing.paid import (
    PaidImageDirector,
    XaiResponsesTransport,
    request_for,
)
from pipeline.directing.prompts import DirectorInputError
from pipeline.production.board import canonical
from tests.test_ms_director_media import LIMITS, args, pixels, setup_inputs
from tests.test_ms_executor_config import config_fixture
from tests.test_ms_paid_director import route


def signed_url(origin, bucket, key, issued, expires):
    payload = base64.urlsafe_b64encode(json.dumps({'url': bucket+'/'+key, 'iat': issued, 'exp': expires}).encode()).decode().rstrip('=')
    return origin+'/storage/v1/object/sign/'+bucket+'/'+key+'?token=header.'+payload+'.synthetic-signature'


async def setup():
    db, cloud, raw, prior, observation, task = await setup_inputs(size=(32, 24))
    task['CALL']['execution_mode'] = 'production'
    prepared = await prepare_image_director(**args(db, cloud, prior, observation, task))
    reference = (await cloud.put(project_id='test-project', user_id=db.user, content=canonical(prepared.record()),
        media_type='application/json', role='manifest')).reference()
    db.settings = SimpleNamespace(**vars(db.settings), url='https://owned-project.supabase.co')

    async def sign(bucket, key, *, expires_in):
        issued = int(time.time())
        return signed_url(db.settings.url, bucket, key, issued, issued+expires_in)

    db.create_signed_url = AsyncMock(side_effect=sign)
    policy = CloudImageURLPolicy()
    model_route = replace(route(), image_transport=policy)
    return db, cloud, raw, prepared, reference, model_route


def test_cloud_transport_is_explicit_opt_in_without_changing_legacy_config():
    config = config_fixture()
    assert director_route(config).image_transport is None
    config['director']['image_transport'] = CloudImageURLPolicy().record()
    assert director_route(config).image_transport == CloudImageURLPolicy()
    config['director']['image_transport']['mode'] = 'unverified-mode'
    with pytest.raises(DirectorInputError, match='bounded cloud-image'):
        director_route(config)


def test_verified_default_is_scoped_to_the_model_actually_proved():
    assert verified_new_request_policy('grok-4.6') == CloudImageURLPolicy()
    assert verified_new_request_policy('grok-4.7') == CloudImageURLPolicy()
    assert verified_new_request_policy('grok-4.3') is None


@pytest.mark.asyncio
async def test_fourteen_original_owner_images_reach_wire_in_order_without_context_loss(monkeypatch):
    # Owner semantics are doubled; original cloud image loading, request
    # serialization and the actual HTTP adapter execute. No external POST.
    import pipeline.directing.intent_authoring as owner
    from tests.test_ms_story_owner import inputs

    db, cloud, runtime, _sdk = await inputs(monkeypatch)
    plates, original_bytes = [], []
    for index in range(14):
        raw = pixels(color=(index*17, 20, 30), size=(32, 24))
        artifact = await cloud.put(project_id='test-project', user_id=db.user, role='state',
            media_type='image/png', content=raw)
        plates.append({'reference': artifact.reference(), 'source_ids': ['state_'+str(index)]})
        original_bytes.append(raw)
    runtime.update(phase='visuals', reference_images=plates)

    async def sdk(request):
        assert request['operation'] == 'prepare_visual_development'
        assert request['context']['source_text'] == 'Complete canonical source. Never trim this sentence.'
        context = request['context']['runtime_context']
        return {'ok': True, 'result': {'phase': 'visuals', 'request_id': 'fourteen_visuals',
            'instruction': 'Read every full reference and retain the complete source.',
            'response_schema': {'type': 'object'}, 'task': {'runtime_context': context,
                'context_manifest': {'revision': {'board_revision': 'board_1'}}}}}

    monkeypatch.setattr(owner, 'contract_call', AsyncMock(side_effect=sdk))
    prepared = await owner.prepare_story_owner(cloud=cloud, project_id='test-project', user_id=db.user,
        runtime_context=runtime, limits=DirectorMediaLimits(20, 1_000_000, 20_000_000, 1_000_000))
    reference = (await cloud.put(project_id='test-project', user_id=db.user, role='manifest',
        media_type='application/json', content=canonical(prepared.record()))).reference()
    db.settings = SimpleNamespace(**vars(db.settings), url='https://owned-project.supabase.co')
    issued = int(time.time())
    db.create_signed_url = AsyncMock(side_effect=lambda bucket, key, *, expires_in:
        signed_url(db.settings.url, bucket, key, issued, issued+expires_in))
    model_route = replace(route(), image_transport=CloudImageURLPolicy())
    record = await issue_cloud_images(cloud=cloud, prepared=prepared, project_id='test-project', user_id=db.user,
        policy=model_route.image_transport)
    request = request_for(prepared, reference, model_route, image_transport=record)
    historical = request_for(prepared, reference, route())
    new_content, old_content = (item.payload['input'][1]['content'] for item in (request, historical))
    assert request.payload['input'][0] == historical.payload['input'][0]
    assert [part for part in new_content if part['type'] == 'input_text'] == [
        part for part in old_content if part['type'] == 'input_text']
    assert [base64.b64decode(part['image_url'].split(',', 1)[1]) for part in old_content
        if part['type'] == 'input_image'] == original_bytes
    expected_urls = [item['url'] for item in record['images']]
    assert len(expected_urls) == len(set(expected_urls)) == 14
    assert [part['image_url'] for part in new_content if part['type'] == 'input_image'] == expected_urls
    assert all(image.allowed_reference_roles == () for image in prepared.attachments)
    changed = deepcopy(record)
    changed['images'].reverse()
    with pytest.raises(DirectorInputError, match='complete provenance'):
        request_for(prepared, reference, model_route, image_transport=changed)
    received = []

    def wire(http_request):
        received.append(json.loads(http_request.content))
        assert received[-1] == request.payload
        assert received[-1]['store'] is True and received[-1]['truncation'] == 'disabled'
        assert 'data:image' not in http_request.content.decode()
        return httpx.Response(200, json={'id': 'fourteen-images-response', 'status': 'in_progress'})

    transport = XaiResponsesTransport(api_key='synthetic', timeout_seconds=10,
        maximum_response_bytes=1_000_000, _transport=httpx.MockTransport(wire))
    try:
        identity = AsyncMock()
        result = await transport.submit(request.payload, on_identity=identity)
        assert result['id'] == 'fourteen-images-response'
        identity.assert_awaited_once_with('fourteen-images-response')
    finally:
        await transport.aclose()
    assert len(received) == 1 and db.create_signed_url.await_count == 14


@pytest.mark.asyncio
async def test_url_payload_preserves_every_image_and_all_text_with_store_true():
    db, cloud, raw, prepared, reference, model_route = await setup()
    record = await issue_cloud_images(cloud=cloud, prepared=prepared, project_id='test-project', user_id=db.user,
        policy=model_route.image_transport)
    request = request_for(prepared, reference, model_route, image_transport=record)
    historical = request_for(prepared, reference, route())
    new_content, old_content = (item.payload['input'][1]['content'] for item in (request, historical))
    assert len(new_content) == len(old_content)
    for actual, original in zip(new_content, old_content, strict=True):
        if actual['type'] == 'input_text':
            assert actual == original
        else:
            assert actual['detail'] == original['detail'] == 'high'
            assert actual['image_url'] == record['images'][0]['url']
            assert base64.b64decode(original['image_url'].split(',', 1)[1]) == raw
    assert request.payload['input'][0] == historical.payload['input'][0]
    assert request.payload['store'] is True and request.payload['truncation'] == 'disabled'
    assert request.payload['tools'] == []
    assert 'data:image' not in json.dumps(request.payload)
    assert 'token=' not in repr(request)
    assert 'image_transport' not in historical.record
    assert request_for(prepared, reference, route()).record == historical.record
    assert request_for(prepared, reference, route()).payload == historical.payload


@pytest.mark.asyncio
@pytest.mark.parametrize('change', ['hash', 'owner', 'project', 'thumbnail', 'other_host', 'expiry', 'missing_image'])
async def test_url_record_cannot_change_image_identity_origin_expiry_or_completeness(change):
    db, cloud, _raw, prepared, reference, model_route = await setup()
    record = await issue_cloud_images(cloud=cloud, prepared=prepared, project_id='test-project', user_id=db.user,
        policy=model_route.image_transport)
    if change == 'hash':
        record['images'][0]['attachment']['sha256'] = '0'*64
    elif change == 'owner':
        record['owner_user_id'] = 'not-a-user'
    elif change == 'project':
        record['project_id'] = 'another-project'
    elif change == 'thumbnail':
        record['images'][0]['url'] = record['images'][0]['url'].replace('/object/sign/', '/render/image/sign/')
    elif change == 'other_host':
        record['images'][0]['url'] = record['images'][0]['url'].replace('owned-project.supabase.co', 'untrusted.example')
    elif change == 'expiry':
        record['images'][0]['expires_at'] += 86400
    else:
        record['images'] = []
    with pytest.raises(DirectorInputError):
        request_for(prepared, reference, model_route, image_transport=record)


@pytest.mark.asyncio
async def test_expiry_blocks_first_post_but_restoration_does_not_renew_urls():
    db, cloud, _raw, prepared, reference, model_route = await setup()
    record = await issue_cloud_images(cloud=cloud, prepared=prepared, project_id='test-project', user_id=db.user,
        policy=model_route.image_transport)
    first = request_for(prepared, reference, model_route, image_transport=record)
    expiration = record['images'][0]['expires_at']
    require_image_url_lifetime(record, timeout_seconds=3600, now=expiration-3900)
    with pytest.raises(DirectorInputError, match='submission lifetime'):
        require_image_url_lifetime(record, timeout_seconds=3600, now=expiration-3899)
    with pytest.raises(DirectorInputError, match='timeout'):
        require_image_url_lifetime(record, timeout_seconds=3800, now=expiration-10000)
    restored = request_for(prepared, reference, model_route, image_transport=deepcopy(record))
    assert restored.record == first.record and restored.payload == first.payload
    assert db.create_signed_url.await_count == 1


async def lifecycle():
    db, cloud, _raw, prepared, reference, model_route = await setup()
    from tests.provider_recovery_double import install_recovery_rpc
    install_recovery_rpc(db)
    state = {}
    original_select = db.select_rows
    run_id, attempt_id, usage = (str(uuid4()) for _ in range(3))

    async def select(table, *, filters, columns=None):
        if table == 'morpheuswire_production_attempts':
            return [deepcopy(state['attempt'])] if 'attempt' in state else []
        return await original_select(table, filters=filters, columns=columns)

    db.select_rows = select
    budget = AsyncMock()
    budget.snapshot.return_value = {'id': run_id, 'project_id': 'test-project', 'owner_user_id': db.user}

    async def reserve(**values):
        state['attempt'] = {'id': attempt_id, 'run_id': run_id, 'status': 'reserved', 'category': 'agent',
            **{key: values[key] for key in ('target_id', 'request_digest', 'revision_stamp', 'input_manifest',
                'usage_job_id', 'repair', 'purpose')},
            'tariff_snapshot': values['tariff'].reservation_snapshot(values['maximum_quantities'])}
        return deepcopy(state['attempt'])

    budget.reserve_attempt.side_effect = reserve
    budget.recover_attempt.side_effect = lambda **kwargs: {'attempt': deepcopy(state['attempt']), 'action': 'continue'}

    def fresh():
        transport = SimpleNamespace(timeout_seconds=10, submit=AsyncMock(), retrieve=AsyncMock())
        service = PaidImageDirector(db, transport=transport, limits=LIMITS, namespace=cloud.namespace)
        service.budget = budget
        return service, transport

    options = {'project_id': 'test-project', 'user_id': db.user, 'run_id': run_id, 'attempt_id': attempt_id,
        'input_reference': reference, 'route': model_route, 'usage_job_id': usage}
    return db, state, prepared, options, budget, fresh


@pytest.mark.asyncio
async def test_reservation_replay_and_fresh_worker_restore_reuse_exact_urls():
    db, _state, _prepared, options, budget, fresh = await lifecycle()
    first, _ = fresh()
    attempt = await first.reserve(**options)
    _prepared, original = await first._restore(options['project_id'], options['user_id'], attempt)
    del first
    restored, _ = fresh()
    again = await restored.reserve(**options)
    _prepared, request = await restored._restore(options['project_id'], options['user_id'], again)
    assert request.record == original.record and request.payload == original.payload
    assert db.create_signed_url.await_count == 1 and budget.reserve_attempt.await_count == 1


@pytest.mark.asyncio
async def test_expired_request_stays_unsubmitted_and_known_id_recovery_uses_get(monkeypatch):
    db, state, _prepared, options, budget, fresh = await lifecycle()
    service, _transport = fresh()
    attempt = await service.reserve(**options)
    _prepared, original = await service._restore(options['project_id'], options['user_id'], attempt)
    expires = original.record['image_transport']['images'][0]['expires_at']
    monkeypatch.setattr('pipeline.directing.cloud_images.time.time', lambda: expires+1)
    arguments = {key: options[key] for key in ('project_id', 'user_id', 'run_id', 'attempt_id')}
    arguments.update(job_id=str(uuid4()), fence_token=str(uuid4()), fence_version=1)
    service, transport = fresh()
    with pytest.raises(DirectorInputError, match='submission lifetime'):
        await service.execute(**arguments)
    budget.begin_submission.assert_not_awaited()
    transport.submit.assert_not_awaited()
    state['attempt'].update(status='submitted', provider_request_id='already-bought')
    transport.retrieve.return_value = {'id': 'already-bought', 'status': 'in_progress'}
    result = await service.execute(**arguments)
    assert result['status'] == 'awaiting_same_response'
    transport.retrieve.assert_awaited_once_with('already-bought')
    assert db.create_signed_url.await_count == 1
    transport.submit.assert_not_awaited()


@pytest.mark.asyncio
async def test_existing_historical_attempt_restores_data_uris_under_new_worker_code():
    db, _state, _prepared, options, _budget, fresh = await lifecycle()
    service, _ = fresh()
    options['route'] = route()
    attempt = await service.reserve(**options)
    prepared, restored = await fresh()[0]._restore(options['project_id'], options['user_id'], attempt)
    original = request_for(prepared, options['input_reference'], route())
    assert restored.payload == original.payload and restored.record == original.record
    db.create_signed_url.assert_not_awaited()


def proven_model_route():
    original = route()
    return replace(original, model='grok-4.6', tariff=replace(original.tariff, model='grok-4.6'))


@pytest.mark.asyncio
async def test_new_grok46_reservation_uses_verified_default_and_replays_saved_urls():
    db, _state, _prepared, options, budget, fresh = await lifecycle()
    options['route'] = proven_model_route()
    first = await fresh()[0].reserve(**options)
    _prepared, request = await fresh()[0]._restore(options['project_id'], options['user_id'], first)
    assert request.record['image_transport']['policy'] == CloudImageURLPolicy().record()
    assert options['route'].image_transport is None
    assert await fresh()[0].reserve(**options) == first
    assert db.create_signed_url.await_count == 1 and budget.reserve_attempt.await_count == 1


@pytest.mark.asyncio
async def test_historical_grok46_reservation_stays_data_uri_after_release_default():
    db, _state, prepared, options, budget, fresh = await lifecycle()
    options['route'] = proven_model_route()
    # Persist the exact previously supported data-URI record, simulating an
    # existing reservation purchased before this transport release.
    original = request_for(prepared, options['input_reference'], options['route'])
    cloud = fresh()[0].cloud
    reference = (await cloud.put(project_id=options['project_id'], user_id=options['user_id'], role='manifest',
        media_type='application/json', content=canonical(original.record))).reference()
    attempt = await budget.reserve_attempt(target_id=original.record['target_id'],
        request_digest=original.record['request_digest'], revision_stamp=original.record['revision_stamp'],
        input_manifest=reference, usage_job_id=options['usage_job_id'], repair=False, purpose='normal',
        tariff=options['route'].tariff, maximum_quantities=options['route'].maximum_quantities())
    assert await fresh()[0].reserve(**options) == attempt
    _prepared, restored = await fresh()[0]._restore(options['project_id'], options['user_id'], attempt)
    assert restored.record == original.record and restored.payload == original.payload
    db.create_signed_url.assert_not_awaited()
    assert budget.reserve_attempt.await_count == 1


@pytest.mark.asyncio
@pytest.mark.parametrize('change', ['tariff', 'limit', 'usage', 'input', 'explicit_policy'])
async def test_default_reservation_replay_cannot_change_financial_or_input_attribution(change):
    db, _state, _prepared, options, budget, fresh = await lifecycle()
    options['route'] = proven_model_route()
    await fresh()[0].reserve(**options)
    if change == 'tariff':
        options['route'] = replace(options['route'], tariff=replace(options['route'].tariff, revision='changed-price'))
    elif change == 'limit':
        options['route'] = replace(options['route'], max_output_tokens=1001)
    elif change == 'usage':
        options['usage_job_id'] = str(uuid4())
    elif change == 'input':
        options['input_reference'] = {**options['input_reference'], 'sha256': '0'*64}
    else:
        options['route'] = replace(options['route'], image_transport=CloudImageURLPolicy(expires_in_seconds=43200))
    from pipeline.directing.paid import PaidDirectorError
    with pytest.raises(PaidDirectorError, match='different'):
        await fresh()[0].reserve(**options)
    assert db.create_signed_url.await_count == 1 and budget.reserve_attempt.await_count == 1
