"""The Higgsfield RPC bridge preserves exact source text and narrow receipts."""
import hashlib
import json
from uuid import uuid4
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from pipeline.production.budget import ProductionBudget
from pipeline.production.media_execution import PaidMediaExecution
from pipeline.production.tariffs import Meter, TariffSnapshot


class RPCRecorder:
    def __init__(self):
        self.enabled = True
        self.calls = []

    async def rpc(self, name, payload):
        self.calls.append((name, payload))
        if name.startswith('morpheuswire_register_higgsfield'):
            return {'intent': payload['p_intent'], 'may_submit': True, 'replayed': False,
                'request_body_text': payload['p_request_body_text']}
        if name.startswith('morpheuswire_authorize_higgsfield'):
            return {'intent': payload['p_intent'], 'may_submit': True, 'replayed': True,
                'request_body_text': '{}'}
        return {'recorded': True, 'provider_request_id': payload['p_provider_receipt']['request_id'],
            'recovery_ready': 'status_url' in payload['p_provider_receipt'], 'replayed': False}


def intent_and_text():
    body = {'prompt': 'A quiet turn.', 'duration': 5, 'image_url': 'https://assets.example/frame.png',
        'resolution': '480p', 'generate_audio': True, 'output_format': 'mp4'}
    body_text = json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    source_text = '{"format":"ms.compiled-video/2.0.0","request_digest":"immutable"}'
    intent = {'schema': 'morpheus.higgsfield_submission_intent/v1', 'provider': 'higgsfield',
        'model': 'bytedance/seedance-2.5/image-to-video', 'operation': 'image-to-video',
        'idempotency_key': str(uuid4()),
        'endpoint': 'https://api.higgsfield.ai/bytedance/seedance-2.5/image-to-video',
        'body_sha256': hashlib.sha256(body_text.encode()).hexdigest(), 'request_body': body,
        'compiled_request_sha256': hashlib.sha256(source_text.encode()).hexdigest(),
        'ordered_inputs': [{'role': 'opening_anchor', 'entity_id': 'f1', 'asset_id': 'a1',
            'checksum_sha256': 'a'*64, 'url': body['image_url']}]}
    return intent, source_text, body_text


@pytest.mark.asyncio
async def test_higgsfield_rpc_bridge_binds_original_claim_and_exact_text():
    client = RPCRecorder()
    budget = ProductionBudget(client)
    attempt_id, job_id, fence_token = (str(uuid4()) for _ in range(3))
    intent, source_text, body_text = intent_and_text()
    await budget.register_higgsfield_submission_intent(attempt_id=attempt_id, job_id=job_id,
        fence_token=fence_token, fence_version=3, intent=intent,
        compiled_request_text=source_text, request_body_text=body_text)
    await budget.authorize_higgsfield_submission_replay(attempt_id=attempt_id, job_id=job_id,
        fence_token=fence_token, fence_version=3, intent=intent)
    request_id = str(uuid4())
    receipt = {'request_id': request_id, 'provider': 'higgsfield', 'model': intent['model'],
        'operation': intent['operation'], 'idempotency_key': intent['idempotency_key'],
        'endpoint': intent['endpoint'], 'body_sha256': intent['body_sha256'],
        'status_url': f'https://api.higgsfield.ai/requests/{request_id}/status'}
    await budget.record_higgsfield_submission_receipt(attempt_id=attempt_id, job_id=job_id,
        fence_token=fence_token, fence_version=3, provider_receipt=receipt)

    assert [name for name, _ in client.calls] == [
        'morpheuswire_register_higgsfield_submission_intent',
        'morpheuswire_authorize_higgsfield_submission_replay',
        'morpheuswire_record_higgsfield_submission_receipt']
    register = client.calls[0][1]
    assert register['p_compiled_request_text'] == source_text
    assert register['p_request_body_text'] == body_text
    assert register['p_attempt_id'] == attempt_id and register['p_job_id'] == job_id
    assert set(client.calls[2][1]) == {'p_attempt_id', 'p_job_id', 'p_fence_token',
        'p_fence_version', 'p_provider_receipt'}


@pytest.mark.asyncio
async def test_generic_receipt_writer_rejects_lifecycle_fields():
    client = RPCRecorder()
    budget = ProductionBudget(client)
    with pytest.raises(ValueError, match='durable provider provenance'):
        await budget.record_receipt(run_id=str(uuid4()), user_id=str(uuid4()), attempt_id=str(uuid4()),
            request_digest='d'*64, provider_request_id=str(uuid4()),
            receipt={'provider': 'higgsfield', 'request_id': 'x', 'status_url': 'https://api.higgsfield.ai/x'})
    assert not client.calls


@pytest.mark.asyncio
@pytest.mark.parametrize('origin', ['HTTPS://api.higgsfield.ai',
    '\nhttps://api.higgsfield.ai', 'https://api.higgsfield.ai:0443',
    'https://api.higgsfield.ai:'])
async def test_provider_receipt_bridge_rejects_urls_outside_sql_raw_origin_grammar(origin):
    client = RPCRecorder()
    budget = ProductionBudget(client)
    intent, _, _ = intent_and_text()
    identity = str(uuid4())
    receipt = {key: intent[key] for key in (
        'provider', 'model', 'operation', 'idempotency_key', 'endpoint', 'body_sha256')}
    receipt.update(request_id=identity, status_url=f'{origin}/requests/{identity}/status')
    with pytest.raises(ValueError, match='same-origin request URL'):
        await budget.record_higgsfield_submission_receipt(attempt_id=str(uuid4()),
            job_id=str(uuid4()), fence_token=str(uuid4()), fence_version=3,
            provider_receipt=receipt)
    assert not client.calls


def test_higgsfield_tariff_is_not_reported_as_actual_invoice_cost():
    service = PaidMediaExecution.__new__(PaidMediaExecution)
    service.category = 'video'
    tariff = TariffSnapshot('estimate', 'higgsfield', 'bytedance/seedance-2.5/image-to-video',
        'image_to_video', '2026-10-04T00:00:00Z',
        (Meter('generated_ms', 100), Meter('input_images', 50)), fees_and_taxes_included=True)
    cost, basis = service._observed_cost(response={'status': 'succeeded'}, facts={
        'provider': 'higgsfield', 'quantities': {'input_images': 1}}, tariff=tariff,
        observed={'generated_ms': 5000})
    assert cost is None and basis == 'higgsfield_actual_invoice_unavailable'


@pytest.mark.asyncio
async def test_expired_parked_inputs_block_before_wallet_begin_or_provider_post(monkeypatch):
    from pipeline.directing import higgsfield_video_inputs as inputs
    from pipeline.directing.prompts import DirectorInputError
    service = PaidMediaExecution.__new__(PaidMediaExecution)
    service.category = 'video'
    service.client = RPCRecorder()
    service.transport = SimpleNamespace(submit=AsyncMock())
    attempt = {'id': str(uuid4()), 'category': 'video', 'status': 'reserved',
        'tariff_snapshot': {'provider': 'higgsfield'}}
    service.budget = SimpleNamespace(snapshot=AsyncMock(), recover_attempt=AsyncMock(
        return_value={'action': 'submit', 'attempt': attempt}))
    service.cloud = SimpleNamespace(client=SimpleNamespace(settings=SimpleNamespace(url='https://project.supabase.co')))
    service._restore = AsyncMock(return_value=({}, {'provider': 'higgsfield'}, None))
    service.validate_request = Mock()
    service._wallet = AsyncMock()
    monkeypatch.setattr(inputs, 'verify_higgsfield_source_origin', AsyncMock())
    monkeypatch.setattr(inputs, 'require_higgsfield_input_lifetime', Mock(
        side_effect=DirectorInputError('original URLs expired')))
    result = await service.execute(project_id='project', user_id=str(uuid4()), run_id=str(uuid4()),
        attempt_id=attempt['id'], project_dir='.', stage='clips', job_id=str(uuid4()),
        fence_token=str(uuid4()), fence_version=3)
    assert result['status'] == 'operator_reconciliation'
    assert result['attempt'] is attempt
    assert service.client.calls == []
    service._wallet.assert_not_awaited()
    service.transport.submit.assert_not_awaited()
