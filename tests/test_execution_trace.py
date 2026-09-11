"""Canonical identity, awaited telemetry and secret-safe cloud references."""
import asyncio
import json
from types import SimpleNamespace
from uuid import uuid4

import pytest

from observability.agents import agent_span
from observability.redaction import redact_observability_payload
from observability.spans import TracePersistenceError, execution_span
from observability.trace import TraceContext, TraceContextError, bind_trace, current_trace
from pipeline.production.artifacts import CloudArtifacts
from tests.test_ms_cloud_artifacts import StorageDouble


def runtime():
    db = StorageDouble()
    db.calls = []
    async def rpc(name, args):
        db.calls.append((name, args))
        return args
    db.rpc = rpc
    return SimpleNamespace(client=db, cloud=CloudArtifacts(db, namespace='execution-test'),
        identity={'project_id':'test-project','user_id':db.user,'run_id':str(uuid4())}, context={})


@pytest.mark.asyncio
async def test_run_agent_provider_validator_share_trace_and_exact_parent_chain():
    r = runtime()
    async with execution_span(r, operation='frames', stage='frames', actor_type='worker') as stage:
        async with agent_span(r, agent_name='frame_director', agent_role='image_director', provider='xai',
                              model='test-model', prompt=b'Produce structured direction.') as agent:
            async with execution_span(r, operation='responses', actor_type='provider') as provider:
                assert provider.context.parent_span_id == agent.context.span_id
            async with execution_span(r, operation='validate_direction', actor_type='validator') as validator:
                assert validator.context.parent_span_id == agent.context.span_id
        assert agent.context.parent_span_id == stage.context.span_id
    starts = [a['p_span'] for n,a in r.client.calls if n == 'morpheuswire_start_execution_span']
    assert len(starts) == 4
    assert {s['trace_id'] for s in starts} == {r.identity['run_id']}
    assert current_trace() is None
    assert [n for n,_ in r.client.calls].count('morpheuswire_record_traced_agent') == 1


@pytest.mark.asyncio
async def test_parallel_children_do_not_share_span_or_leak_context():
    r = runtime()
    async with execution_span(r, operation='frames') as parent:
        async def child(name):
            async with execution_span(r, operation=name) as span:
                await asyncio.sleep(0)
                assert current_trace().span_id == span.context.span_id
                return span.context
        one, two = await asyncio.gather(child('one'),child('two'))
        assert one.span_id != two.span_id
        assert one.parent_span_id == two.parent_span_id == parent.context.span_id
    assert current_trace() is None


@pytest.mark.asyncio
async def test_telemetry_failure_prevents_operation_and_cannot_erase_saved_response():
    r = runtime()
    original = r.client.rpc
    async def fail_start(name,args):
        raise OSError('database unavailable')
    r.client.rpc = fail_start
    called = False
    with pytest.raises(TracePersistenceError):
        async with execution_span(r,operation='submit'):
            called = True
    assert not called
    async def fail_finish(name,args):
        if name == 'morpheuswire_finish_execution_span':
            raise OSError('database unavailable')
        return await original(name,args)
    r.client.rpc = fail_finish
    saved = []
    with pytest.raises(TracePersistenceError):
        async with execution_span(r,operation='submit'):
            saved.append('durable-provider-response')
    assert saved == ['durable-provider-response'] and current_trace() is None


@pytest.mark.asyncio
async def test_cancellation_and_blocked_result_are_durable_outcomes():
    r = runtime()
    with pytest.raises(asyncio.CancelledError):
        async with execution_span(r,operation='poll'):
            raise asyncio.CancelledError()
    async with execution_span(r,operation='recovery') as span:
        span.result({'status':'needs_input','reason':'provider_response_unavailable'})
    ends = [a for n,a in r.client.calls if n == 'morpheuswire_finish_execution_span']
    assert [x['p_status'] for x in ends] == ['canceled','blocked']
    assert ends[-1]['p_reason_code'] == 'provider_response_unavailable'


def test_identity_survives_process_context_discard_and_rejects_cross_run_trace():
    run, owner = str(uuid4()), str(uuid4())
    first = TraceContext.for_run(project_id='project',owner_user_id=owner,run_id=run)
    restored = TraceContext(**json.loads(json.dumps(first.record())))
    assert first == restored
    with pytest.raises(TraceContextError):
        TraceContext(**{**first.record(),'trace_id':str(uuid4())})
    with bind_trace(first):
        assert current_trace(required=True) == first
    with pytest.raises(TraceContextError):
        current_trace(required=True)


def test_central_redaction_preserves_usage_and_references_without_credentials(monkeypatch):
    secret = 'opaque-provider-credential-12345'
    monkeypatch.setenv('OPENAI_API',secret)
    value = {'authorization':'Bearer abc','cookie':'session=private','input_tokens':32,
        'provider_request_id':'request-1','input_reference':{'artifact_id':str(uuid4()),'sha256':'a'*64},
        'nested':[{'url':'https://user:pass@storage.test/object?token=secret#private','error':'failed '+secret}],
        'body_base64':'encoded-raw-provider-body'}
    clean = redact_observability_payload(value)
    encoded = json.dumps(clean)
    assert secret not in encoded and 'user:pass' not in encoded and '?token' not in encoded
    assert 'encoded-raw-provider-body' not in encoded
    assert clean['input_tokens'] == 32 and clean['input_reference'] == value['input_reference']
    assert clean['provider_request_id'] == 'request-1'


@pytest.mark.asyncio
async def test_large_agent_input_is_cloud_reference_not_relational_payload():
    r = runtime()
    content = ('story fact\n' * 5000).encode()
    async with agent_span(r,agent_name='visual_owner',agent_role='story_owner',provider='xai',model='test',
                          prompt=content,context=content):
        pass
    agent = next(a['p_agent'] for n,a in r.client.calls if n == 'morpheuswire_record_traced_agent')
    assert 'prompt' not in agent and 'context' not in agent
    assert len(agent['prompt_sha256']) == 64
    artifact, raw = await r.cloud.read(project_id='test-project',user_id=r.identity['user_id'],
        artifact_id=agent['prompt_reference']['artifact_id'])
    assert artifact.reference() == agent['prompt_reference']
    assert json.loads(raw)['text'].encode() == content
