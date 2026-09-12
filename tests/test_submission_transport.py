"""The paid boundary cannot be retried after an ambiguous POST/one-shot GET."""
import asyncio
import copy
import json
from types import SimpleNamespace

import httpx
import pytest

from storyatom.llm import submissions as s


class Journal:
    def __init__(self, state='prepared'):
        self.row = dict(id='attempt', state=state, version=0, provider_request_id='request-1')
        self.events = []
        self.raw = None

    async def prepare(self, identity, request, caps):
        self.events.append(('prepare', request))
        return copy.deepcopy(self.row)

    async def transition(self, row, state, evidence):
        assert row['version'] == self.row['version'], 'CAS conflict'
        self.events.append((state,evidence))
        self.row = {**self.row, **evidence, 'state':state, 'version':row['version']+1}
        return copy.deepcopy(self.row)

    async def receive(self, row, body, response_id):
        self.raw = body
        return await self.transition(row, 'response_received', {})

    async def response(self, row):
        return self.raw


async def invoke(journal, handler, provider='xai', timeout=1800):
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        client = SimpleNamespace(provider=provider, model='model', conv_id='project', timeout=timeout,
                                 base_url='https://provider.test/v1', _http_client=lambda:http)
        token = s._current.set((journal,{'attempt_id':'attempt'}))
        try:
            return await s.deliver(client, {'messages':[]}, {}, client.base_url+'/chat/completions',
                                   sleep=lambda _:asyncio.sleep(0))
        finally:
            s._current.reset(token)


def test_ack_is_durable_before_poll_and_pending_is_safely_resumable():
    journal, methods = Journal(), []
    def handler(request):
        methods.append(request.method)
        if request.method == 'POST':
            assert journal.row['state'] == 'submission_started'
            assert json.loads(request.content)['deferred'] is True
            return httpx.Response(200,json={'request_id':'request-1'})
        assert journal.row['state'] == 'retrieval_started'
        assert any(e[0]=='provider_acknowledged' for e in journal.events)
        return httpx.Response(202) if len(methods)==2 else httpx.Response(200,json={'id':'response-1'})
    assert asyncio.run(invoke(journal,handler)) == {'id':'response-1'}
    assert methods == ['POST','GET','GET']
    assert journal.row['state']=='response_received'
    assert asyncio.run(invoke(journal,lambda _:pytest.fail('Replay purchased a request'))) == {'id':'response-1'}


@pytest.mark.parametrize('lost_method', ['POST','GET'])
def test_transport_loss_never_reposts_or_retrieves_consumed_result(lost_method):
    journal = Journal()
    def handler(request):
        if request.method == lost_method:
            raise httpx.ReadTimeout('lost',request=request)
        return httpx.Response(200,json={'request_id':'request-1'})
    with pytest.raises(httpx.ReadTimeout):
        asyncio.run(invoke(journal,handler))
    assert journal.row['state'] == ('submission_started' if lost_method=='POST' else 'retrieval_started')
    with pytest.raises(s.SubmissionUnknown):
        asyncio.run(invoke(journal,lambda _:pytest.fail('Ambiguous delivery replayed')))


def test_acknowledged_request_restores_with_get_only():
    journal = Journal('provider_acknowledged')
    def handler(request):
        assert request.method=='GET'
        return httpx.Response(200,json={'id':'existing'})
    assert asyncio.run(invoke(journal,handler))=={'id':'existing'}


@pytest.mark.parametrize('provider', ['xai','openai'])
def test_malformed_response_is_preserved_before_json_validation(provider):
    journal=Journal()
    def handler(request):
        if provider=='xai' and request.method=='POST':
            return httpx.Response(200,json={'request_id':'request-1'})
        return httpx.Response(200,content=b'{not valid json')
    with pytest.raises(ValueError):
        asyncio.run(invoke(journal,handler,provider))
    assert journal.raw==b'{not valid json'
    assert journal.row['state']=='response_received'
    with pytest.raises(ValueError):
        asyncio.run(invoke(journal,lambda _:pytest.fail('Invalid paid response repurchased'),provider))


def test_failed_prepare_cannot_send_and_invalid_retrieval_id_cannot_redirect():
    class Broken(Journal):
        async def prepare(self,*args):
            raise RuntimeError('Storage unavailable')
    with pytest.raises(RuntimeError,match='Storage unavailable'):
        asyncio.run(invoke(Broken(),lambda _:pytest.fail('POST before durable prepare')))
    journal=Journal('provider_acknowledged')
    journal.row['provider_request_id']='../../another-api'
    with pytest.raises(s.SubmissionUnknown):
        asyncio.run(invoke(journal,lambda _:pytest.fail('Unvalidated retrieval path')))


def test_synchronous_unknown_declares_no_retrieval():
    journal=Journal('provider_acknowledged')
    with pytest.raises(s.SubmissionUnknown):
        asyncio.run(invoke(journal,lambda _:pytest.fail('Synchronous unknown replayed'),'openai'))
    assert s.capability('openai')['retrieval']=='none'
    assert s.capability('xai')['retrieval']=='single_use'
    assert not s.capability('xai')['idempotent_submission']


def test_provider_deadline_does_not_cancel_received_response_persistence():
    class SlowSave(Journal):
        async def receive(self,*args):
            await asyncio.sleep(1.1)
            return await super().receive(*args)
    async def handler(request):
        if request.method=='POST':
            return httpx.Response(200,json={'request_id':'request-1'})
        await asyncio.sleep(0.01)
        return httpx.Response(200,json={'id':'saved-at-deadline'})
    journal=SlowSave()
    assert asyncio.run(invoke(journal,handler,timeout=1.0))=={'id':'saved-at-deadline'}
    assert journal.row['state']=='response_received'
