"""Synthetic cloud recovery and exact proof arithmetic; no hosted financial writes."""
import base64
import hashlib
import json
from copy import deepcopy
from uuid import uuid4

import pytest

from pipeline.production.cost_adjustments import ProviderCostAdjustments, canonical
from tests.test_ms_cloud_artifacts import StorageDouble


async def setup():
    db = StorageDouble()
    service = ProviderCostAdjustments(db)
    user, run, attempt_id, wallet_id, usage_id = db.user, str(uuid4()), str(uuid4()), str(uuid4()), str(uuid4())
    image = 'data:image/png;base64,'+base64.b64encode(b'fixture').decode()
    source = {'resolution': '480p', 'duration': 4, 'image': image}
    request = {'payload': {'input': source}, 'references': [
        {'artifact_id': str(uuid4()), 'uri': image, 'sha256': hashlib.sha256(b'fixture').hexdigest()}]}
    request['request_digest'] = hashlib.sha256(canonical(request)).hexdigest()
    response = {'id': 'prediction-1', 'status': 'succeeded', 'model': 'bytedance/seedance-2.5',
        'input': {**source, 'image': 'data:image/png;base64,...'}, 'metrics': {'model_variant': 'non_video_in', 'resolution_target': '480p',
            'video_output_duration_seconds': 4}}

    async def put(value, role):
        return (await service.cloud.put(project_id='test-project', user_id=user,
            content=canonical(value), media_type='application/json', role=role)).reference()

    request_ref, response_ref = await put(request, 'manifest'), await put(response, 'observation')
    proof = {'format': 'ms.seedance_billing_metric_proof/v1', 'http_status': 200,
        'primary_url': 'https://replicate.com/bytedance/seedance-2.5', 'provider_response_reference': response_ref,
        'billing_config': {'current_tiers': [{'criteria': [
            {'title': 'model variant', 'type': 'equals', 'value': 'non_video_in'},
            {'title': 'target resolution', 'type': 'equals', 'value': '480p'}],
            'prices': [{'type': 'per-unit', 'metric': 'video_output_duration_seconds', 'price': '$0.1028'}]}]}}
    proof_ref = await put(proof, 'manifest')
    attempt = {'id': attempt_id, 'run_id': run, 'status': 'complete', 'category': 'video', 'outcome': 'delivered',
        'target_id': 'canary-1', 'provider_request_id': response['id'], 'actual_micro_usd': 417780,
        'actual_generated_ms': 4064, 'request_digest': request['request_digest'],
        'tariff_snapshot': {'provider': 'replicate', 'model': response['model'], 'fees_and_taxes_included': True,
            'additional_max_micro_usd': None, 'fixed_micro_usd': 0, 'surcharge_basis_points': 0,
            'meters': [{'name': 'generated_ms', 'micro_usd_per_unit': 102800, 'units_per_price': 1000},
                {'name': 'input_images', 'micro_usd_per_unit': 0, 'units_per_price': 1}]},
        'input_manifest': request_ref, 'response_manifest': response_ref,
        'media_wallet': {'item_charge_id': wallet_id}, 'diagnostic_manifests': [{'reason': 'duration discrepancy'}]}
    wallet = {'id': wallet_id, 'user_id': user, 'project_id': 'test-project', 'status': 'settled',
        'provider_request_id': response['id'], 'input_hash': request['request_digest'], 'item_id': 'canary-1',
        'stage': 'clips', 'provider': 'replicate', 'model': response['model'], 'usage_job_id': usage_id,
        'actual_cost_usd': .417780, 'settled_credits': 12}
    usage = {'id': attempt_id, 'billing_item_id': wallet_id, 'usage_job_id': usage_id, 'user_id': user,
        'project_id': 'test-project', 'request_id': response['id'], 'estimated_cost_usd': .417780,
        'metadata': {'cost_basis': 'observed_units_at_authorized_fee_inclusive_tariff'}}
    state = {'morpheuswire_production_budgets': {'id': run, 'project_id': 'test-project', 'owner_user_id': user,
        'state': 'billing_discrepancy', 'committed_micro_usd': 417780},
        'morpheuswire_production_attempts': attempt, 'morpheuswire_media_item_charges': wallet,
        'morpheuswire_token_usage': usage}
    original_select = db.select_rows

    async def select(table, *, filters, columns=None):
        if table in state:
            value = state[table]
            return [deepcopy(value)] if all(key == 'limit' or str(value.get(key)) == val[3:]
                for key, val in filters.items()) else []
        return await original_select(table, filters=filters, columns=columns)

    appended = {}

    async def rpc(name, args):
        assert name == 'morpheuswire_append_provider_cost_adjustment'
        proposal = json.loads(args['p_proposal_canonical'])
        assert hashlib.sha256(args['p_proposal_canonical'].encode()).hexdigest() == args['p_proposal_reference']['sha256']
        assert args['p_owner_user_id'] == user
        for key, table in [('attempt', 'morpheuswire_production_attempts'), ('wallet', 'morpheuswire_media_item_charges'),
            ('usage', 'morpheuswire_token_usage')]:
            assert state[table] == proposal['original'][key]
        old = appended.get(proposal['attempt_id'])
        assert old is None or old == proposal
        appended[proposal['attempt_id']] = deepcopy(proposal)
        return {'appended': old is None, 'adjustment': proposal}

    db.select_rows, db.rpc = select, rpc
    args = {'project_id': 'test-project', 'user_id': user, 'run_id': run,
        'attempt_id': attempt_id, 'billing_proof_reference': proof_ref}
    return service, db, state, args, appended, put, response, proof


@pytest.mark.asyncio
async def test_exact_metric_correction_is_read_only_and_preserves_every_original():
    service, db, state, args, _appended, *_ = await setup()
    before, writes = deepcopy(state), len(db.requests)
    proposal = await service.prepare(**args)
    assert (proposal['original_micro_usd'], proposal['corrected_micro_usd'], proposal['adjustment_micro_usd']) == (417780, 411200, -6580)
    assert proposal['provider_quantity'] == '4'
    assert proposal['wallet_credit_adjustment'] == 0 and proposal['settled_credits'] == 12
    assert proposal['preserve_media_discrepancy'] is True
    assert proposal['receipt_input_binding'] == 'observed_redacted_data_uri_original_request_bytes_verified'
    assert state == before and len(db.requests) == writes


@pytest.mark.asyncio
async def test_discard_service_rehydrate_cloud_proposal_and_append_once():
    service, db, state, args, appended, *_ = await setup()
    before = deepcopy(state)
    result = await service.persist_proposal(**args)
    del service
    first = await ProviderCostAdjustments(db).apply(project_id=args['project_id'],
        user_id=args['user_id'], proposal_reference=result['proposal_reference'])
    second = await ProviderCostAdjustments(db).apply(project_id=args['project_id'],
        user_id=args['user_id'], proposal_reference=result['proposal_reference'])
    assert first['appended'] is True and second['appended'] is False and len(appended) == 1
    assert state == before
    assert state['morpheuswire_production_budgets']['state'] == 'billing_discrepancy'


@pytest.mark.asyncio
@pytest.mark.parametrize('target,field,value', [
    ('morpheuswire_media_item_charges', 'settled_credits', 11),
    ('morpheuswire_media_item_charges', 'provider_request_id', 'different'),
    ('morpheuswire_token_usage', 'provider_cost_ticks', 1),
    ('morpheuswire_production_attempts', 'status', 'submitted'),
    ('morpheuswire_production_attempts', 'actual_micro_usd', 500000),
])
async def test_wrong_original_identity_or_credit_delta_is_refused(target, field, value):
    service, _db, state, args, appended, *_ = await setup()
    state[target][field] = value
    with pytest.raises(ValueError):
        await service.prepare(**args)
    assert appended == {}


@pytest.mark.asyncio
async def test_stale_review_cannot_be_applied_and_original_warning_is_not_cleared():
    service, _db, state, args, appended, *_ = await setup()
    saved = await service.persist_proposal(**args)
    state['morpheuswire_production_attempts']['diagnostic_manifests'].append({'reason': 'new warning'})
    with pytest.raises(ValueError, match='changed after review'):
        await service.apply(project_id=args['project_id'], user_id=args['user_id'], proposal_reference=saved['proposal_reference'])
    assert len(state['morpheuswire_production_attempts']['diagnostic_manifests']) == 2
    assert appended == {}


@pytest.mark.asyncio
async def test_other_owner_and_corrupted_storage_are_refused():
    service, db, _state, args, appended, *_ = await setup()
    with pytest.raises(PermissionError):
        await service.prepare(**{**args, 'user_id': str(uuid4())})
    db.corrupt = True
    with pytest.raises(RuntimeError, match='verification'):
        await service.prepare(**args)
    assert appended == {}


@pytest.mark.asyncio
@pytest.mark.parametrize('mutation', ['request_bytes', 'reference_hash'])
async def test_redacted_receipt_requires_original_request_digest_and_image_hash(mutation):
    service, _db, state, args, appended, put, *_ = await setup()
    attempt = state['morpheuswire_production_attempts']
    request = await service._read(args['project_id'], args['user_id'], attempt['input_manifest'], 'manifest')
    if mutation == 'request_bytes':
        request['payload']['input']['duration'] = 3
    else:
        request['references'][0]['sha256'] = 'f'*64
        request['request_digest'] = hashlib.sha256(canonical({k: v for k, v in request.items() if k != 'request_digest'})).hexdigest()
    attempt['input_manifest'] = await put(request, 'manifest')
    with pytest.raises(ValueError, match='paid digest|reference hash'):
        await service.prepare(**args)
    assert appended == {}


@pytest.mark.asyncio
@pytest.mark.parametrize('mutation', ['missing_metric', 'wrong_tier', 'different_price', 'extra_fee', 'wrong_image_echo'])
async def test_named_provider_metric_and_same_authorized_full_tariff_are_required(mutation):
    service, _db, state, args, appended, put, response, proof = await setup()
    if mutation == 'missing_metric':
        del response['metrics']['video_output_duration_seconds']
    elif mutation == 'wrong_tier':
        response['metrics']['resolution_target'] = '720p'
    elif mutation == 'different_price':
        proof['billing_config']['current_tiers'][0]['prices'][0]['price'] = '$0.1000'
    elif mutation == 'extra_fee':
        state['morpheuswire_production_attempts']['tariff_snapshot']['fixed_micro_usd'] = 1
    else:
        response['input']['image'] = 'https://unrelated.example/image.png'
    response_ref = await put(response, 'observation')
    state['morpheuswire_production_attempts']['response_manifest'] = response_ref
    proof['provider_response_reference'] = response_ref
    args['billing_proof_reference'] = await put(proof, 'manifest')
    with pytest.raises(ValueError):
        await service.prepare(**args)
    assert appended == {}
