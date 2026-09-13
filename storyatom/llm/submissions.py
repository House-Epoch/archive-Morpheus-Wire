"""Host-owned durable submission boundaries, independent of semantic validation.

The host supplies a journal; Story Atom never treats a scratch checkpoint as a
cloud acknowledgement. Unknown deliveries never authorize another POST.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
from contextvars import ContextVar
from functools import wraps
from typing import Protocol
from storyatom.contracts import ContractError


class SubmissionUnknown(ContractError):
    """A recorded submission needs reconciliation, never a transport retry."""

    def __init__(self, message):
        super().__init__('SEMANTIC_OUTCOME_UNKNOWN', '/provider/submission', message)


class SubmissionJournal(Protocol):
    async def prepare(self, identity: dict, request: dict, capability: dict) -> dict: ...
    async def transition(self, row: dict, state: str, evidence: dict) -> dict: ...
    async def response(self, row: dict) -> bytes: ...
    async def receive(self, row: dict, body: bytes, response_id: str | None) -> dict: ...
    async def complete(self, call: dict) -> None: ...


_factory = None
_current = ContextVar('storyatom_submission', default=None)
_audience = ContextVar('storyatom_optional_audience', default='')
PERSISTENCE_MARGIN_SECONDS = 120.0


def configure_submission_journal(factory):
    """Embedding host installs an async-journal factory before invoking the CLI."""
    global _factory
    _factory = factory


def journal_enabled():
    return _factory is not None


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(',', ':')).encode()).hexdigest()


def capability(provider):
    if provider == 'xai':
        return {'protocol': 'xai.deferred_chat/v1', 'retrieval': 'single_use',
                'retention_seconds': 86400, 'idempotent_submission': False,
                'lost_acknowledgement': 'operator_reconciliation',
                'lost_retrieval': 'operator_reconciliation'}
    return {'protocol': 'chat.completions/v1', 'retrieval': 'none',
            'retention_seconds': None, 'idempotent_submission': False,
            'lost_acknowledgement': 'operator_reconciliation',
            'lost_retrieval': 'operator_reconciliation'}


def journaled(function):
    @wraps(function)
    async def wrapped(**kwargs):
        sequence = kwargs.get('authoring_sequence')
        if _factory is None:
            return await function(**kwargs)
        if sequence is None:
            raise SubmissionUnknown('Paid semantic call requires a prepared authoring attempt')
        store = kwargs['store']
        call = dict(store._conn.execute('SELECT * FROM authoring_calls WHERE project=? AND sequence=?',
                                        (store.project, sequence)).fetchone())
        identity = {k: call[k] for k in ('project','sequence','run','agent','wave','scope','target',
                                        'receipt_hash','source_revision','dependency_revision')}
        intent = store._conn.execute('SELECT id FROM submission_intents WHERE project=? AND sequence=?',
                                     (store.project, sequence)).fetchone()
        if intent is None:
            raise SubmissionUnknown('Legacy attempt has no prepared durable submission identity')
        identity['attempt_id'] = intent['id']
        from storyatom.store.legacy_outcome import mapping
        replacement = mapping(store, sequence)
        if replacement:
            identity['reconciliation_id'] = replacement['grant_id']
        token = _current.set((_factory(store, identity), identity))
        audience_token = _audience.set(getattr(kwargs.get('payload'), 'audience_context', ''))
        try:
            return await function(**kwargs)
        finally:
            _current.reset(token)
            _audience.reset(audience_token)
    return wrapped


def current_submission():
    return _current.get()


async def complete_submission(store, sequence):
    if _factory is None:
        return
    call = dict(store._conn.execute('SELECT * FROM authoring_calls WHERE project=? AND sequence=?',
                                    (store.project,sequence)).fetchone())
    intent = store._conn.execute('SELECT id FROM submission_intents WHERE project=? AND sequence=?',
                                 (store.project,sequence)).fetchone()
    if intent is None:
        raise SubmissionUnknown('Accepted call has no prepared submission identity')
    await _factory(store, {'attempt_id':intent['id']}).complete(call)


async def deliver(client, body, headers, url, *, sleep=asyncio.sleep):
    """One POST or a receipt read. All decisive transitions await cloud commit.

For deferred xAI, a failed GET can have consumed the one-shot result, therefore
retrieval_started is deliberately not replayable after an interrupted delivery.
"""
    journal, identity = current_submission()
    caps = capability(client.provider)
    wire = dict(body)
    if caps['protocol'] == 'xai.deferred_chat/v1':
        wire['deferred'] = True
    request = {'url': url, 'body': wire, 'provider': client.provider,
               'model': client.model, 'conversation_id': client.conv_id,
               'request_fingerprint': fingerprint({'url': url, 'body': wire, 'conversation_id':client.conv_id})}
    if _audience.get():
        request['audience_context'] = _audience.get()
    async with asyncio.timeout(PERSISTENCE_MARGIN_SECONDS):
        row = await journal.prepare(identity, request, caps)
    retained = row.get('_retained_request')
    if retained is not None:
        wire, url = retained['body'], retained['url']
    if row['state'] in ('response_received', 'validated', 'accepted'):
        return json.loads(await journal.response(row))
    async with asyncio.timeout(client.timeout):
        row, raw = await _exchange(client, wire, headers, url, row, journal, caps, sleep)
    # Receiving a response at the edge of the provider deadline must not cancel
    # its durable save. The outer call grants this separate bounded margin.
    async with asyncio.timeout(PERSISTENCE_MARGIN_SECONDS):
        await journal.receive(row, raw, None)
    return json.loads(raw)


def canonical_request_fingerprint(request):
    """Compare saved transport excluding only the separately recorded suffix.

    Optional context can disappear without preventing retrieval of a paid
    canonical request. Every other message, image, model and setting must match.
    The original complete wire request remains the one sent or retrieved.
    """
    from copy import deepcopy
    body = deepcopy(request['body'])
    text = request.get('audience_context')
    if text:
        suffix = '\n\n' + text
        messages = [message for message in body['messages'] if message['role'] == 'user']
        content = messages[-1]['content']
        block = next((part for part in content if part.get('type') == 'text'), None) if isinstance(content, list) else None
        actual = block['text'] if block is not None else content
        if not isinstance(actual, str) or not actual.endswith(suffix):
            raise SubmissionUnknown('Optional context differs from its recorded transport suffix')
        if block is not None:
            block['text'] = actual[:-len(suffix)]
        else:
            messages[-1]['content'] = actual[:-len(suffix)]
    return fingerprint({'url': request['url'], 'body': body, 'conversation_id': request['conversation_id']})


async def _exchange(client, wire, headers, url, row, journal, caps, sleep):
    if row['state'] == 'prepared':
        # This must be compare-and-set, not a last-writer-wins update. A declined
        # claim raises in the journal; it never returns a reusable permission.
        row = await journal.transition(row, 'submission_started', {})
        if caps['protocol'] == 'xai.deferred_chat/v1':
            response = await client._http_client().post(url, headers=headers, json=wire)
            response.raise_for_status()
            request_id = response.json().get('request_id')
            if not isinstance(request_id, str) or not request_id or any(c not in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_' for c in request_id):
                raise SubmissionUnknown('Deferred submission returned no valid retrieval identity')
            row = await journal.transition(row, 'provider_acknowledged', {'provider_request_id': request_id})
        else:
            async with client._http_client().stream('POST', url, headers=headers, json=wire) as response:
                response.raise_for_status()
                row = await journal.transition(row, 'provider_acknowledged', {
                    'provider_request_id': response.headers.get('x-request-id'), 'retrieval': 'none'})
                raw = await response.aread()
                return row, raw
    if row['state'] != 'provider_acknowledged' or caps['retrieval'] == 'none':
        raise SubmissionUnknown('Recorded submission has no safely replayable delivery; reconciliation required')
    request_id = row.get('provider_request_id')
    if not isinstance(request_id,str) or not request_id or any(c not in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_' for c in request_id):
        raise SubmissionUnknown('Provider acknowledgement lacks a retrieval identity')
    while True:
        row = await journal.transition(row, 'retrieval_started', {})
        response = await client._http_client().get(
            client.base_url+'/chat/deferred-completion/'+request_id, headers=headers)
        if response.status_code == 202:
            row = await journal.transition(row, 'provider_acknowledged', {'pending': True})
            await sleep(5)
            continue
        response.raise_for_status()
        return row, response.content
