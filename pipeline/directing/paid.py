"""Budgeted image-director invocation with exact cloud inputs and no POST retry.

The worker supplies an approved production context and an operator-priced model
route. This does not schedule frames, render images, debit wallet credits or
approve a take. Unknown provider outcomes retain the existing attempt and hold.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID

import httpx

from pipeline.directing.cloud_images import (
    CloudImageURLPolicy,
    issue_cloud_images,
    require_image_url_lifetime,
    validate_cloud_images,
    verified_new_request_policy,
)
from pipeline.directing.decision import validate_image_direction
from pipeline.directing.media import (
    DirectorMediaLimits,
    PreparedImageDirector,
    restore_image_director,
)
from pipeline.directing.prompts import DirectorInputError
from pipeline.production.board import canonical, digest
from pipeline.production.budget import ProductionBudget
from pipeline.production.tariffs import TariffSnapshot, _integer
from pipeline.storyatom.contracts import HandoffContractError

_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,239}\Z')
# The replacement RPC also requires the original attempt to be ten minutes old.
MISSING_RESPONSE_GRACE = timedelta(minutes=10)


def _missing_response(value: dict, *, request_digest: str, provider_request_id: str) -> bool:
    """Exact owned GET failure; never evidence that the original request was free."""
    if (value.get('format') != 'morpheus.provider_http_failure/v1'
            or value.get('status_code') != 404 or value.get('body_truncated') is not False
            or value.get('request_digest') != request_digest
            or value.get('provider_request_id') != provider_request_id):
        return False
    try:
        body = base64.b64decode(value['body_base64'], validate=True)
        parsed = json.loads(body)
        return (hashlib.sha256(body).hexdigest() == value.get('body_sha256')
            and parsed.get('code') == 'not-found'
            and parsed.get('error') == f'Response with id={provider_request_id} not found')
    except (KeyError, ValueError, TypeError, AttributeError):
        return False


def _missing_since(evidence: dict) -> datetime | None:
    try:
        value = datetime.fromisoformat(evidence['missing_since'])
        return value if value.utcoffset() is not None else None
    except (KeyError, ValueError, TypeError):
        return None


def _unavailable_response(value: dict, *, request_digest: str, provider_request_id: str) -> bool:
    """Require the worker's terminal cloud classification and elapsed window."""
    first_seen = _missing_since(value)
    return (value.get('failure_class') == 'provider_response_unavailable'
        and first_seen is not None
        and datetime.now(timezone.utc) - first_seen >= MISSING_RESPONSE_GRACE
        and _missing_response(value, request_digest=request_digest, provider_request_id=provider_request_id))


class PaidDirectorError(RuntimeError):
    """Redacted execution error; never contains an API key, prompt or body."""


class ProviderHTTPFailure(PaidDirectorError):
    """Bounded diagnostic bytes are persisted privately, never in exception text."""
    def __init__(self, status_code: int, body: bytes, *, truncated: bool, api_key: str):
        super().__init__('Provider HTTP response requires reconciliation (status '+str(status_code)+')'
                         + ('; byte limit exceeded' if truncated else ''))
        self.status_code = status_code
        self.evidence = {'format': 'morpheus.provider_http_failure/v1', 'status_code': status_code,
            'body_sha256': hashlib.sha256(body).hexdigest(), 'body_truncated': truncated,
            'body_base64': base64.b64encode(body.replace(api_key.encode(), b'[REDACTED_API_KEY]')).decode()}


def _reject_nonfinite(value: str) -> None:
    raise ValueError('Non-finite values are not JSON')


def _provider_storage_limit(evidence: dict, *, request_digest: str, provider_request_id: str | None) -> bool:
    """Recognize the exact retained xAI storage failure, never partial output.

    Older attempts have no classification field. Re-derive it from their
    checksummed private SSE evidence and the same durable request identity.
    Generic 404s, disconnects and provider errors remain uncertain recoveries.
    """
    if (not provider_request_id or evidence.get('format') != 'morpheus.provider_http_failure/v1'
            or evidence.get('status_code') != 200 or evidence.get('body_truncated') is not False
            or evidence.get('request_digest') != request_digest
            or evidence.get('provider_request_id') != provider_request_id):
        return False
    try:
        body = base64.b64decode(evidence['body_base64'], validate=True)
        if hashlib.sha256(body).hexdigest() != evidence.get('body_sha256'):
            return False
        events, data = [], []
        for line in body.splitlines():
            if line.startswith(b'data:'):
                data.append(line[5:].removeprefix(b' '))
            elif not line and data:
                event = json.loads(b'\n'.join(data), parse_constant=_reject_nonfinite)
                if not isinstance(event, dict):
                    return False
                events.append(event)
                data = []
        if data or not events:
            return False
    except (KeyError, TypeError, ValueError):
        return False
    identities = [event.get('response', {}).get('id') for event in events
                  if event.get('type') in {'response.created', 'response.in_progress'}
                  and isinstance(event.get('response'), dict)]
    if not identities or any(value != provider_request_id for value in identities):
        return False
    if any(event.get('type') in {'response.done', 'response.completed', 'response.incomplete', 'response.failed'}
           for event in events):
        return False
    last = events[-1]
    return (last.get('type') == 'error' and last.get('message')
            == 'Response is too large to store. You can avoid this error by setting `store` to false in your request.')


class XaiResponsesTransport:
    """One HTTP request per method call; GET recovers an existing response ID."""
    def __init__(self, *, api_key: str, timeout_seconds: int, maximum_response_bytes: int,
                 _transport: httpx.AsyncBaseTransport | None = None):
        _integer(timeout_seconds, 'provider timeout', positive=True)
        _integer(maximum_response_bytes, 'provider response byte limit', positive=True)
        if not api_key or timeout_seconds > 3600:
            raise PaidDirectorError('Explicit provider credentials and bounded timeout required')
        self.maximum_response_bytes = maximum_response_bytes
        self.timeout_seconds = timeout_seconds
        self._api_key = api_key
        self.client = httpx.AsyncClient(base_url='https://api.x.ai/v1/',
            headers={'Authorization': 'Bearer '+api_key}, timeout=httpx.Timeout(timeout_seconds, connect=10),
            transport=_transport or httpx.AsyncHTTPTransport(retries=0), follow_redirects=False)

    async def _events(self, response: httpx.Response, on_identity: Callable[[str], Awaitable[None]]) -> dict:
        """Persist a lifecycle response ID before consuming subsequent events.

        Full terminal response objects remain untouched. Deltas never substitute
        for a completed response or authoritative usage. Both total wire bytes
        and individual unbroken lines fit within the explicit response limit.
        """
        wire, pending = bytearray(), bytearray()
        data = []
        identity = None

        def invalid(truncated=False):
            return ProviderHTTPFailure(response.status_code, bytes(wire), truncated=truncated, api_key=self._api_key)

        async for chunk in response.aiter_bytes():
            if len(wire)+len(chunk) > self.maximum_response_bytes:
                wire.extend(chunk[:self.maximum_response_bytes-len(wire)])
                raise invalid(True)
            wire.extend(chunk)
            pending.extend(chunk)
            while b'\n' in pending:
                line, _, rest = pending.partition(b'\n')
                pending = bytearray(rest)
                line = line.removesuffix(b'\r')
                if line.startswith(b'data:'):
                    data.append(line[5:].removeprefix(b' '))
                elif not line and data:
                    encoded = b'\n'.join(data)
                    data = []
                    try:
                        event = json.loads(encoded, parse_constant=_reject_nonfinite)
                    except ValueError:
                        raise invalid() from None
                    if not isinstance(event, dict) or event.get('type') == 'error':
                        raise invalid()
                    kind = event.get('type')
                    if kind not in {'response.created', 'response.in_progress', 'response.done',
                                    'response.completed', 'response.incomplete', 'response.failed'}:
                        continue
                    value = event.get('response')
                    candidate = value.get('id') if isinstance(value, dict) else None
                    if not isinstance(candidate, str) or not _ID.fullmatch(candidate) or identity is not None and candidate != identity:
                        raise invalid()
                    if identity is None:
                        await on_identity(candidate)
                        identity = candidate
                    if kind in {'response.done', 'response.completed', 'response.incomplete', 'response.failed'}:
                        return value
        # Even after response.created, EOF/[DONE] is not completion. A durable
        # receipt allows the worker to GET the same response on its next turn.
        raise invalid()

    async def _request(self, method: str, path: str, payload: dict | None = None,
                       on_identity: Callable[[str], Awaitable[None]] | None = None) -> dict:
        try:
            async with asyncio.timeout(self.timeout_seconds), self.client.stream(method, path, json=payload) as response:
                if response.status_code == 200 and response.headers.get('content-type', '').split(';')[0] == 'text/event-stream':
                    if on_identity is None:
                        raise PaidDirectorError('Streaming submission requires durable receipt persistence')
                    return await self._events(response, on_identity)
                content = bytearray()
                async for chunk in response.aiter_bytes():
                    if len(content)+len(chunk) > self.maximum_response_bytes:
                        content.extend(chunk[:self.maximum_response_bytes-len(content)])
                        raise ProviderHTTPFailure(response.status_code, bytes(content), truncated=True, api_key=self._api_key)
                    content.extend(chunk)
                if response.status_code != 200:
                    raise ProviderHTTPFailure(response.status_code, bytes(content), truncated=False, api_key=self._api_key)
                try:
                    value = json.loads(content, parse_constant=_reject_nonfinite)
                except ValueError:
                    raise ProviderHTTPFailure(response.status_code, bytes(content), truncated=False, api_key=self._api_key) from None
        except (httpx.HTTPError, ValueError, TimeoutError) as exc:
            failure = PaidDirectorError('Provider outcome unknown; no replacement request was submitted')
            failure.transport_failure_type = type(exc).__name__
            raise failure from None
        if not isinstance(value, dict) or not _ID.fullmatch(value.get('id', '') if isinstance(value.get('id'), str) else ''):
            raise ProviderHTTPFailure(response.status_code, bytes(content), truncated=False, api_key=self._api_key)
        if on_identity is not None:
            await on_identity(value['id'])
        return value

    async def submit(self, payload: dict, *, on_identity: Callable[[str], Awaitable[None]] | None = None) -> dict:
        if payload.get('stream') and on_identity is None:
            raise PaidDirectorError('Streaming submission requires durable receipt persistence')
        return await self._request('POST', 'responses', payload, on_identity)

    async def retrieve(self, response_id: str) -> dict:
        if not isinstance(response_id, str) or not _ID.fullmatch(response_id):
            raise PaidDirectorError('Provider response identity is invalid')
        return await self._request('GET', 'responses/'+response_id)

    async def aclose(self) -> None:
        await self.client.aclose()


@dataclass(frozen=True)
class DirectorModelRoute:
    """Operator capability snapshot; no model may fill in its own paid limits.

    Reserve a whole documented model input window until an authoritative token
    counter is integrated. Image tokens are included in that window. Output
    includes reasoning; server tools and context truncation are disabled.
    """
    model: str
    context_window_tokens: int
    max_output_tokens: int
    tariff: TariffSnapshot
    stream: bool = True
    image_transport: CloudImageURLPolicy | None = None
    reasoning_effort: str | None = None

    def validate(self) -> None:
        _integer(self.context_window_tokens, 'model context window', positive=True)
        _integer(self.max_output_tokens, 'director output ceiling', positive=True)
        if type(self.stream) is not bool:
            raise PaidDirectorError('Explicit streaming mode required')
        # grok-4.7 defaults to high when the field is omitted. New calls name
        # medium or high. low, xhigh, and an omitted effort are rejected.
        # A stored reservation without the field keeps that exact payload.
        if self.model == 'grok-4.7':
            if self.reasoning_effort not in {'medium', 'high'}:
                raise PaidDirectorError('grok-4.7 calls require explicit reasoning effort medium or high')
        elif self.reasoning_effort is not None:
            raise PaidDirectorError('Reasoning effort is only recorded on grok-4.7 calls')
        if self.image_transport is not None:
            if not isinstance(self.image_transport, CloudImageURLPolicy):
                raise PaidDirectorError('Versioned cloud image transport policy required')
            self.image_transport.validate()
        if (not isinstance(self.model, str) or not self.model.strip() or self.max_output_tokens > self.context_window_tokens
                or self.tariff.provider != 'xai' or self.tariff.model != self.model or self.tariff.operation != 'responses'
                or {m.name for m in self.tariff.meters} != {'input_tokens', 'output_tokens'}):
            raise PaidDirectorError('A matching priced xAI model route with exact input/output bounds is required')
        self.tariff.maximum_charge(self.maximum_quantities())

    def maximum_quantities(self) -> dict:
        return {'input_tokens': self.context_window_tokens, 'output_tokens': self.max_output_tokens}


@dataclass(frozen=True)
class DirectorRequest:
    record: dict = field(repr=False)
    payload: dict = field(repr=False)

    def validate_for_submission(self, *, timeout_seconds: int) -> None:
        require_image_url_lifetime(self.record.get('image_transport'), timeout_seconds=timeout_seconds)


def request_for(prepared, input_reference: dict, route: DirectorModelRoute, *, image_transport: dict | None = None) -> DirectorRequest:
    route.validate()
    task = json.loads(prepared.assembled.task_json)
    if task['CALL']['execution_mode'] != 'production':
        raise DirectorInputError('Evaluation-only inputs cannot authorize a paid director call')
    for image in prepared.transport_attachments():
        if image.artifact.media_type not in {'image/png', 'image/jpeg'} or len(image.content) > 20*1024*1024:
            raise DirectorInputError('xAI image understanding requires PNG/JPEG inputs no larger than 20 MiB')
        if image.width*image.height < 512:
            raise DirectorInputError('xAI image understanding requires at least 512 pixels per attachment')
    documents = tuple(getattr(prepared, 'transport_documents', lambda: ())())
    for document in documents:
        # Provenance/SA still require the durable PDF; model transport must not
        # send input_file (xAI treats file attachments as pdf_browse bait).
        if (document.artifact.role != 'pdf' or document.artifact.media_type != 'application/pdf'
                or not document.content.startswith(b'%PDF-')):
            raise DirectorInputError('xAI owner document input requires an exact durable PDF')
    messages = prepared.messages()
    if route.image_transport is not None:
        if image_transport is None:
            raise DirectorInputError('Cloud image transport must be issued and persisted for this request')
        validate_cloud_images(prepared, image_transport, route.image_transport)
    elif image_transport is not None:
        raise DirectorInputError('Image URLs cannot be inserted into a historical data-URI request')
    content = []
    image_index = 0
    for part in messages[1]['content']:
        if part['type'] == 'text':
            content.append({'type': 'input_text', 'text': part['text']})
        else:
            url = image_transport['images'][image_index]['url'] if image_transport is not None else part['image_url']['url']
            content.append({'type': 'input_image', 'image_url': url, 'detail': part['image_url']['detail']})
            image_index += 1
    if image_transport is not None and image_index != len(prepared.transport_attachments()):
        raise DirectorInputError('Every full image must reach the provider in the original order')
    if documents and image_transport is not None:
        transported = image_transport.get('documents', [])
        if len(transported) != len(documents):
            raise DirectorInputError('Cloud transport must retain every owner document for provenance')
        # Deliberately omit input_file parts — catalog pages travel as input_image.
    parameters = {'model': route.model, 'max_output_tokens': route.max_output_tokens, 'store': True,
                  'truncation': 'disabled', 'tools': [], 'text': {'format': {'type': 'json_object'}}}
    if route.reasoning_effort in {'medium', 'high'}:
        parameters['reasoning'] = {'effort': route.reasoning_effort}
    if route.stream:
        parameters['stream'] = True
    system_content = messages[0]['content']
    if documents:
        system_content += (
            '\n\nCatalog pages are attached as images. Never emit tool calls or pdf_browse. '
            'Return only the JSON object matching the response schema.'
        )
    payload = {**parameters, 'input': [
        {'role': 'system', 'content': system_content}, {'role': 'user', 'content': content}]}
    role = task['CALL']['agent_role']
    suffix = ':director'
    if role == 'image_director' and isinstance(prepared, PreparedImageDirector):
        from pipeline.directing.director_moments import FRAME_TURN_CONTRACT, LEGACY_FRAME_TURN_CONTRACT
        target = (task['TARGET_FRAME']['turn_id']
            if task['CALL'].get('frame_turn_contract') in {FRAME_TURN_CONTRACT, LEGACY_FRAME_TURN_CONTRACT}
            else task['TARGET_FRAME']['intent']['frame_id'])
        request_format, target = 'morpheus.paid_image_director/v1', target
    elif role == 'video_director':
        from pipeline.directing.video_media import PreparedVideoDirector
        if not isinstance(prepared, PreparedVideoDirector):
            raise DirectorInputError('Video dispatch requires video-specific prepared evidence')
        request_format, target = 'morpheus.paid_video_director/v2', task['TARGET_CLIP']['intent']['clip_id']
    elif role == 'observer':
        from pipeline.directing.observer import PreparedObservation
        if not isinstance(prepared, PreparedObservation):
            raise DirectorInputError('Observation dispatch requires exact prepared media evidence')
        request_format, target, suffix = 'morpheus.paid_observer/v1', task['TARGET']['intent_id'], ':observer'
    elif role == 'story_owner':
        from pipeline.directing.intent_authoring import PreparedStoryOwner
        if not isinstance(prepared, PreparedStoryOwner):
            raise DirectorInputError('Owner dispatch requires a Story Atom prepared assignment')
        request_format, target, suffix = 'morpheus.paid_story_owner/v1', task['OWNER_REQUEST']['request_id'], ':owner'
    else:
        raise DirectorInputError('Paid director input role/type mismatch')
    record = {'format': request_format, 'provider': 'xai', 'endpoint': '/v1/responses',
        'input_reference': dict(input_reference), 'input_digest': prepared.input_digest, 'parameters': parameters,
        'context_window_tokens': route.context_window_tokens, 'revision_stamp': task['CALL']['context_manifest']['revision'],
        'target_id': target+suffix, 'request_digest': digest(payload)}
    if role == 'observer':
        record['observation_evidence_reference'] = task['observation_evidence_reference']
    if image_transport is not None:
        record['image_transport'] = image_transport
    if role in {'image_director', 'video_director'}:
        from pipeline.directing.director_cache import cached_scene_body, cached_story_body
        story = cached_story_body(task)
        scene = cached_scene_body(task)
        record['story_graph_cache'] = story['story_graph_cache']
        record['scene_cache'] = {
            'scene_id': scene.get('scene_id'),
            'look_revision': scene.get('look_revision'),
        }
    return DirectorRequest(record, payload)


class PaidImageDirector:
    request_format = 'morpheus.paid_image_director/v1'
    target_suffix = ':director'
    ready_status = 'direction_ready'

    def __init__(self, persistence, *, transport: XaiResponsesTransport, limits: DirectorMediaLimits,
                 namespace: str = 'production'):
        self.budget = ProductionBudget(persistence, namespace=namespace)
        self.cloud, self.transport, self.limits = self.budget.artifacts, transport, limits

    async def restore_input(self, *, project_id: str, user_id: str, input_reference: dict):
        return await restore_image_director(cloud=self.cloud, project_id=project_id, user_id=user_id,
            input_reference=input_reference, limits=self.limits)

    async def validate_output(self, prepared, envelope: dict) -> None:
        await validate_image_direction(prepared, envelope)

    def normalize_provider_payload(self, envelope: dict) -> dict:
        """Identity for directors. Observers may unwrap a ready envelope."""
        return envelope

    async def _provider_failure(self, project_id: str, user_id: str, ids: dict, attempt: dict,
                                failure: ProviderHTTPFailure, recovery) -> dict:
        evidence = {**failure.evidence, 'request_digest': attempt['request_digest'],
                    'provider_request_id': attempt.get('provider_request_id')}
        storage_limit = _provider_storage_limit(evidence, request_digest=attempt['request_digest'],
                                               provider_request_id=attempt.get('provider_request_id'))
        if storage_limit:
            evidence['failure_class'] = 'provider_storage_limit'
        missing = _missing_response(evidence, request_digest=attempt['request_digest'],
                                    provider_request_id=attempt.get('provider_request_id'))
        unavailable = False
        if missing:
            now = datetime.now(timezone.utc)
            first_seen = now
            for reference in attempt.get('diagnostic_manifests', []):
                prior = await self._read(project_id, user_id, reference, 'observation')
                if _missing_response(prior, request_digest=attempt['request_digest'],
                                     provider_request_id=attempt['provider_request_id']):
                    observed = _missing_since(prior)
                    if observed is not None:
                        first_seen = min(first_seen, observed)
            # The first observation survives pod loss in the immutable cloud
            # diagnostic. Duplicate GETs reuse its bytes rather than reset the
            # deadline. Historical diagnostics start one bounded window here.
            evidence['missing_since'] = first_seen.isoformat()
            unavailable = now - first_seen >= MISSING_RESPONSE_GRACE
            if unavailable:
                evidence['failure_class'] = 'provider_response_unavailable'
        diagnostic = await self.cloud.put(project_id=project_id, user_id=user_id, role='observation',
            media_type='application/json', content=canonical(evidence))
        updated = await self.budget.record_diagnostic(**ids, request_digest=attempt['request_digest'],
            diagnostic_manifest=diagnostic.reference())
        if missing:
            schedule = await recovery.unavailable(evidence, diagnostic.reference())
            return recovery.pending(schedule, updated)
        if storage_limit or unavailable:
            return {'status': 'operator_reconciliation', 'reason': evidence['failure_class'],
                    'attempt': updated, 'http_status': failure.status_code,
                    'diagnostic_reference': diagnostic.reference()}
        if updated.get('provider_request_id'):
            schedule = await recovery.step('check_failed')
            if schedule:
                return recovery.pending(schedule, updated)
        return {'status': 'awaiting_same_response' if updated.get('provider_request_id') else 'operator_reconciliation',
                'attempt': updated, 'http_status': failure.status_code,
                'diagnostic_reference': diagnostic.reference()}

    async def reserve(self, *, project_id: str, user_id: str, run_id: str, attempt_id: str,
                      input_reference: dict, route: DirectorModelRoute, usage_job_id: str, repair: bool = False,
                      purpose: str = 'normal') -> dict:
        if not route.stream:
            raise PaidDirectorError('New director attempts require streaming receipt persistence')
        route.validate()
        policy = route.image_transport or verified_new_request_policy(route.model)
        if policy is not None:
            await self.budget.snapshot(project_id=project_id, user_id=user_id, run_id=run_id)
            rows = await self.cloud.client.select_rows('morpheuswire_production_attempts', filters={
                'id': 'eq.'+str(UUID(attempt_id)), 'run_id': 'eq.'+str(UUID(run_id)), 'limit': '2'})
            if rows:
                if len(rows) != 1:
                    raise PaidDirectorError('Ambiguous existing director reservation')
                if (rows[0].get('usage_job_id') != str(UUID(usage_job_id))
                        or rows[0].get('repair') is not repair or rows[0].get('purpose') != purpose):
                    raise PaidDirectorError('Existing director reservation has different usage or repair attribution')
                if route.tariff.reservation_snapshot(route.maximum_quantities()) != rows[0]['tariff_snapshot']:
                    raise PaidDirectorError('Existing director reservation has different prices or paid limits')
                previous, original = await self._restore(project_id, user_id, rows[0])
                recorded = original.record.get('image_transport')
                original_policy = CloudImageURLPolicy(**recorded['policy']) if recorded is not None else None
                if route.image_transport is not None and route.image_transport != original_policy:
                    raise PaidDirectorError('Existing director reservation has a different explicit image transport')
                # A new release default never changes an already recorded
                # request. Restore its exact transport before comparing inputs.
                repeated = request_for(previous, input_reference, replace(route, image_transport=original_policy),
                    image_transport=original.record.get('image_transport'))
                if repeated.record != original.record:
                    raise PaidDirectorError('Existing director reservation has different inputs or policy')
                return rows[0]
            route = replace(route, image_transport=policy)
        prepared = await self.restore_input(project_id=project_id, user_id=user_id, input_reference=input_reference)
        urls = (await issue_cloud_images(cloud=self.cloud, prepared=prepared, project_id=project_id,
            user_id=user_id, policy=route.image_transport)) if route.image_transport is not None else None
        request = request_for(prepared, input_reference, route, image_transport=urls)
        manifest = await self.cloud.put(project_id=project_id, user_id=user_id, content=canonical(request.record),
            media_type='application/json', role='manifest')
        return await self.budget.reserve_attempt(run_id=run_id, user_id=user_id, attempt_id=attempt_id,
            target_id=request.record['target_id'], category='agent', repair=repair, purpose=purpose,
            request_digest=request.record['request_digest'], tariff=route.tariff, maximum_quantities=route.maximum_quantities(),
            revision_stamp=request.record['revision_stamp'], input_manifest=manifest.reference(), usage_job_id=usage_job_id)

    async def _read(self, project_id: str, user_id: str, reference: dict, role: str) -> dict:
        artifact, raw = await self.cloud.read(project_id=project_id, user_id=user_id,
            artifact_id=reference.get('artifact_id'), maximum_bytes=self.limits.max_total_bytes)
        if artifact.reference() != reference or artifact.role != role or artifact.media_type != 'application/json':
            raise PaidDirectorError('Paid call manifest differs from its exact cloud identity')
        return json.loads(raw)

    async def _restore(self, project_id: str, user_id: str, attempt: dict) -> tuple[PreparedImageDirector, DirectorRequest]:
        manifest = attempt.get('input_manifest')
        if not manifest:
            raise PaidDirectorError('Paid director attempt has no durable request input')
        record = await self._read(project_id, user_id, manifest, 'manifest')
        if (record.get('format') != self.request_format or record.get('provider') != 'xai'
                or record.get('endpoint') != '/v1/responses' or record.get('request_digest') != attempt['request_digest']
                or record.get('revision_stamp') != attempt['revision_stamp'] or record.get('target_id') != attempt['target_id']
                or attempt['category'] != 'agent' or attempt['tariff_snapshot']['provider'] != 'xai'):
            raise PaidDirectorError('Durable director request does not match its reservation')
        # Reconstitute the operator tariff without inventing current prices.
        from pipeline.production.tariffs import Meter
        tariff = attempt['tariff_snapshot']
        recorded_reasoning = record['parameters'].get('reasoning')
        if recorded_reasoning is None:
            reasoning_effort = None
        elif recorded_reasoning in ({'effort': 'medium'}, {'effort': 'high'}):
            reasoning_effort = recorded_reasoning['effort']
        else:
            raise PaidDirectorError('Restored reasoning effort is not a recorded medium or high setting')
        route = DirectorModelRoute(record['parameters']['model'], record['context_window_tokens'],
            record['parameters']['max_output_tokens'], TariffSnapshot(
                revision=tariff['revision'], provider=tariff['provider'], model=tariff['model'], operation=tariff['operation'],
                recorded_at=tariff['recorded_at'], meters=tuple(Meter(row['name'], row['micro_usd_per_unit'], row['units_per_price']) for row in tariff['meters']),
                fixed_micro_usd=tariff['fixed_micro_usd'], surcharge_basis_points=tariff['surcharge_basis_points'],
                fees_and_taxes_included=tariff['fees_and_taxes_included'], additional_max_micro_usd=tariff['additional_max_micro_usd']),
                stream=record['parameters'].get('stream', False),
                image_transport=CloudImageURLPolicy(**record['image_transport']['policy']) if 'image_transport' in record else None,
                reasoning_effort=reasoning_effort)
        if route.tariff.reservation_snapshot(route.maximum_quantities()) != tariff:
            raise PaidDirectorError('Durable request bounds differ from the paid reservation')
        prepared = await self.restore_input(project_id=project_id, user_id=user_id, input_reference=record['input_reference'])
        if route.image_transport is not None:
            validate_cloud_images(prepared, record['image_transport'], route.image_transport,
                project_id=project_id, user_id=user_id, origin=self.cloud.client.settings.url)
        request = request_for(prepared, record['input_reference'], route, image_transport=record.get('image_transport'))
        if request.record != record:
            raise PaidDirectorError('Restored paid request changed; no provider call was submitted')
        return prepared, request

    async def execute(self, *, project_id: str, user_id: str, run_id: str, attempt_id: str,
                      job_id: str, fence_token: str, fence_version: int,
                      retry_storage_limit_lookup: bool = False) -> dict:
        """Resume by durable IDs alone; each invocation makes at most one POST.

        A known provider ID is retrieved; an already persisted response is read
        only from Storage. Missing receipts return reconciliation without a POST.
        Recover paid output before input revalidation: a missing prior image must
        not prevent saving an already purchased response before provider expiry.
        """
        if type(retry_storage_limit_lookup) is not bool:
            raise PaidDirectorError('Explicit storage-limit lookup selection required')
        await self.budget.snapshot(project_id=project_id, user_id=user_id, run_id=run_id)
        ids = {'run_id': str(UUID(run_id)), 'user_id': str(UUID(user_id)), 'attempt_id': str(UUID(attempt_id))}
        recovered = await self.budget.recover_attempt(**ids)
        attempt = recovered['attempt']
        if retry_storage_limit_lookup and not attempt.get('provider_request_id'):
            raise PaidDirectorError('Storage-limit lookup requires an existing provider response identity')
        if attempt['status'] != 'complete' and recovered['action'] in {'cancel_stale_reservation', 'operator_reconciliation', 'no_submission'}:
            return {'status': recovered['action'], 'attempt': attempt}
        if (attempt['category'] != 'agent' or not attempt['target_id'].endswith(self.target_suffix)
                or attempt['tariff_snapshot']['provider'] != 'xai' or attempt['tariff_snapshot']['operation'] != 'responses'):
            raise PaidDirectorError('Attempt does not belong to the image director provider route')
        if attempt['status'] == 'complete' and attempt.get('artifact_id'):
            # Settled output: never re-put/re-settle. Envelope unwrap would mint a
            # new artifact id and trip production_settlement_identity_conflict.
            prepared, _ = await self._restore(project_id, user_id, attempt)
            artifact, raw = await self.cloud.read(
                project_id=project_id, user_id=user_id,
                artifact_id=attempt['artifact_id'], maximum_bytes=self.limits.max_total_bytes)
            if (artifact.artifact_id != attempt['artifact_id'] or artifact.role != 'observation'
                    or artifact.media_type != 'application/json'):
                raise PaidDirectorError('Settled observation artifact differs from its attempt identity')
            stored = json.loads(raw)
            # Keep the settled artifact id for acceptance provenance. Unwrap only
            # in memory for validate_output — minting a new observation here made
            # output_reference diverge from attempt.artifact_id and tripped
            # production_acceptance_attempt_unsettled on automatic frame commit.
            envelope = stored
            try:
                envelope = self.normalize_provider_payload(envelope)
            except DirectorInputError:
                pass
            output_reference = artifact.reference()
            # Replay must keep first-settlement ranking: a failed/cancelled
            # provider terminal and a model mismatch outrank later contract
            # validation of the settled envelope. Otherwise cold restore
            # reports observation_validation_failed for a paid miss.
            paid_response = None
            if attempt.get('response_manifest'):
                paid_response = await self._read(
                    project_id, user_id, attempt['response_manifest'], 'observation')
            if isinstance(paid_response, dict) and paid_response.get('status') in {'failed', 'cancelled'}:
                return {'status': 'needs_input', 'reason': 'provider_execution_failed',
                        'repair_classification': 'provider_execution_repair',
                        'attempt': attempt, 'output_reference': output_reference}
            if (isinstance(paid_response, dict)
                    and paid_response.get('model') != attempt['tariff_snapshot']['model']):
                return {'status': 'needs_input', 'reason': 'provider_model_mismatch',
                        'attempt': attempt, 'output_reference': output_reference}
            try:
                await self.validate_output(prepared, envelope)
            except (HandoffContractError, DirectorInputError) as exc:
                reason = ('observation_validation_failed' if self.ready_status == 'observation_ready'
                          else 'paid_response_validation_failed')
                details = {'repair_classification': 'contract_repair'}
                if isinstance(exc, HandoffContractError) and exc.code:
                    code = 'storyatom_' + str(exc.code).lower()
                    details = {**details, 'source_error': {'system': 'story_atom', 'code': exc.code, 'pointer': exc.pointer},
                        'runtime_classification': {'code': code, 'class': 'contract_validation',
                            'requires_user_input': False, 'repairability': 'contract_repair_required'},
                        'reason_code': code, 'upstream_code': exc.code, 'field_path': exc.pointer,
                        'requires_user_input': False}
                    reason = code
                return {'status': 'needs_input', 'reason': reason, **details,
                        'attempt': attempt, 'output_reference': output_reference}
            return {'status': self.ready_status, 'attempt': attempt, 'output_reference': output_reference}
        from pipeline.production.provider_recovery import ProviderRecovery
        recovery = ProviderRecovery(self.cloud.client, ids=ids, job_id=job_id,
            fence_token=fence_token, fence_version=fence_version)
        prepared = None
        request_digest = attempt['request_digest']
        if attempt.get('response_manifest'):
            response = await self._read(project_id, user_id, attempt['response_manifest'], 'observation')
        elif attempt.get('provider_request_id'):
            schedule = await recovery.step('claim')
            if not schedule.get('check_allowed') and not retry_storage_limit_lookup:
                return recovery.pending(schedule, attempt)
            if not retry_storage_limit_lookup:
                for reference in attempt.get('diagnostic_manifests', []):
                    evidence = await self._read(project_id, user_id, reference, 'observation')
                    if _unavailable_response(evidence, request_digest=request_digest,
                                             provider_request_id=attempt['provider_request_id']):
                        schedule = await recovery.unavailable(evidence, reference)
                        return {**recovery.pending(schedule, attempt), 'http_status': 404}
                    if _provider_storage_limit(evidence, request_digest=request_digest,
                                               provider_request_id=attempt['provider_request_id']):
                        return {'status': 'operator_reconciliation', 'reason': 'provider_storage_limit',
                                'attempt': attempt, 'http_status': 200, 'diagnostic_reference': reference}
            try:
                response = await self.transport.retrieve(attempt['provider_request_id'])
            except ProviderHTTPFailure as failure:
                return await self._provider_failure(project_id, user_id, ids, attempt, failure, recovery)
            except PaidDirectorError as failure:
                schedule = await recovery.step('check_failed')
                if schedule:
                    return recovery.pending(schedule, attempt)
                return {'status': 'awaiting_same_response', 'attempt': attempt,
                        'transport_failure_type': getattr(failure, 'transport_failure_type', type(failure).__name__)}
        else:
            prepared, request = await self._restore(project_id, user_id, attempt)
            if request.record.get('image_transport') is not None:
                request.validate_for_submission(timeout_seconds=self.transport.timeout_seconds)
            begun = await self.budget.begin_submission(**ids, job_id=job_id, fence_token=fence_token,
                fence_version=fence_version, request_digest=request_digest, require_input=True, require_usage=True)
            if not begun['may_submit']:
                return {'status': 'submission_already_started', 'attempt': begun['attempt']}

            async def received_identity(response_id: str) -> None:
                nonlocal attempt
                receipt = {'provider': 'xai', 'model': attempt['tariff_snapshot']['model'], 'operation': 'responses', 'request_id': response_id,
                    'response_digest': digest({'request_id': response_id, 'request_digest': request_digest})}
                attempt = await self.budget.record_receipt(**ids, request_digest=request_digest,
                    provider_request_id=response_id, receipt=receipt)

            try:
                response = await self.transport.submit(request.payload, on_identity=received_identity)
            except ProviderHTTPFailure as failure:
                return await self._provider_failure(project_id, user_id, ids, attempt, failure, recovery)
            except PaidDirectorError as failure:
                if attempt.get('provider_request_id'):
                    return {'status': 'awaiting_same_response', 'attempt': attempt,
                            'transport_failure_type': getattr(failure, 'transport_failure_type', type(failure).__name__)}
                raise
        if response.get('id') != attempt['provider_request_id']:
            raise PaidDirectorError('Provider returned a different response identity')
        if response.get('status') in {'queued', 'in_progress'}:
            return {'status': 'awaiting_same_response', 'attempt': attempt}
        # Preserve the exact paid response before interpretation, validation or
        # settlement. Recovery never relies on this process retaining bytes.
        raw_artifact = await self.cloud.put(project_id=project_id, user_id=user_id, content=canonical(response),
            media_type='application/json', role='observation')
        attempt = await self.budget.record_response(**ids, request_digest=request_digest,
            provider_request_id=response['id'], response_manifest=raw_artifact.reference())
        await recovery.step('recovered')
        if response.get('status') not in {'completed', 'incomplete', 'failed', 'cancelled'}:
            return {'status': 'awaiting_terminal_status', 'attempt': attempt}
        usage = response.get('usage')
        ticks = usage.get('cost_in_usd_ticks') if isinstance(usage, dict) else None
        if type(ticks) is not int or ticks < 0:
            return {'status': 'awaiting_actual_cost', 'attempt': attempt}
        cost = _integer((ticks+9999)//10000, 'actual provider micro-USD')
        # A paid malformed/empty/incomplete result is delivered evidence, not a
        # ready direction. Its complete response and cost stay in cloud history.
        envelope: Any = None
        output = response.get('output')
        if response.get('status') == 'completed' and isinstance(output, list):
            texts = [part.get('text') for item in output if isinstance(item, dict)
                     and item.get('type') == 'message' and item.get('role') == 'assistant' and isinstance(item.get('content'), list)
                     for part in item['content'] if isinstance(part, dict) and part.get('type') == 'output_text']
            if len(texts) == 1 and isinstance(texts[0], str):
                try:
                    envelope = json.loads(texts[0], parse_constant=_reject_nonfinite)
                except ValueError:
                    pass  # Raw paid response retained; this is not an implicit repair.
        if not isinstance(envelope, dict):
            envelope = {'format': 'morpheus.unusable_director_response/v1', 'response': raw_artifact.reference()}
        elif envelope.get('format') != 'morpheus.unusable_director_response/v1':
            # Observers may emit a ready envelope; persist the inner observation.
            # If normalization rejects the shape, keep the paid bytes for
            # diagnostics and let validate_output classify the contract failure.
            try:
                envelope = self.normalize_provider_payload(envelope)
            except DirectorInputError:
                pass
        result_artifact = await self.cloud.put(project_id=project_id, user_id=user_id, content=canonical(envelope),
            media_type='application/json', role='observation')
        failed = response['status'] in {'failed', 'cancelled'}
        attempt = await self.budget.settle_attempt(**ids, actual_micro_usd=cost, actual_generated_ms=0,
            outcome='provider_failed' if failed else 'delivered',
            artifact_id=result_artifact.artifact_id, provider_usage=usage,
            terminal_receipt={'request_id': response['id'], 'status': 'failed' if failed else 'succeeded',
                'response_digest': raw_artifact.sha256, 'actual_micro_usd': cost, 'actual_generated_ms': 0})
        if failed:
            return {'status': 'needs_input', 'reason': 'provider_execution_failed',
                    'repair_classification': 'provider_execution_repair',
                    'attempt': attempt, 'output_reference': result_artifact.reference()}
        if response.get('model') != attempt['tariff_snapshot']['model']:
            return {'status': 'needs_input', 'reason': 'provider_model_mismatch',
                    'attempt': attempt, 'output_reference': result_artifact.reference()}
        try:
            if prepared is None:
                prepared, _ = await self._restore(project_id, user_id, attempt)
            await self.validate_output(prepared, envelope)
        except (HandoffContractError, DirectorInputError) as exc:
            reason = ('observation_validation_failed' if self.ready_status == 'observation_ready'
                      else 'paid_response_validation_failed')
            details = {'repair_classification': 'contract_repair'}
            if isinstance(exc, HandoffContractError) and exc.code:
                code = 'storyatom_' + str(exc.code).lower()
                details = {**details, 'source_error': {'system': 'story_atom', 'code': exc.code, 'pointer': exc.pointer},
                    'runtime_classification': {'code': code, 'class': 'contract_validation',
                        'requires_user_input': False, 'repairability': 'contract_repair_required'},
                    'reason_code': code, 'upstream_code': exc.code, 'field_path': exc.pointer,
                    'requires_user_input': False}
                reason = code
            return {'status': 'needs_input', 'reason': reason, **details,
                    'attempt': attempt, 'output_reference': result_artifact.reference()}
        return {'status': self.ready_status,
                'attempt': attempt, 'output_reference': result_artifact.reference()}


class PaidVideoDirector(PaidImageDirector):
    """The same durable paid-attempt lifecycle with a distinct v2 input/output.

    Route selection stays inside the settled result artifact. Restoration never
    downgrades the wrapper to the legacy image/video envelope.
    """
    request_format = 'morpheus.paid_video_director/v2'

    def __init__(self, persistence, *, transport: XaiResponsesTransport, limits,
                 namespace: str = 'production'):
        limits.validate()
        self.video_limits = limits
        super().__init__(persistence, transport=transport, limits=limits.images, namespace=namespace)

    async def restore_input(self, *, project_id: str, user_id: str, input_reference: dict):
        from pipeline.directing.video_media import restore_video_director
        return await restore_video_director(cloud=self.cloud, project_id=project_id, user_id=user_id,
            input_reference=input_reference, limits=self.video_limits)

    async def validate_output(self, prepared, envelope: dict) -> None:
        from pipeline.directing.decision import validate_video_direction
        await validate_video_direction(prepared, envelope)

    async def execute(self, **kwargs) -> dict:
        result = await super().execute(**kwargs)
        source_error = result.get('source_error') or {}
        if (result.get('status') != 'needs_input'
                or result.get('reason') != 'storyatom_invalid_shape'
                or source_error.get('pointer') not in {
                    '/envelope/result/chr_ids', '/envelope/result/transition'}
                or not isinstance(result.get('output_reference'), dict)):
            return result
        attempt = result['attempt']
        if (attempt.get('status') != 'complete' or attempt.get('outcome') != 'delivered'
                or attempt.get('artifact_id') != result['output_reference'].get('artifact_id')):
            return result
        project_id, user_id = kwargs['project_id'], kwargs['user_id']
        prepared, _ = await self._restore(project_id, user_id, attempt)
        original, raw = await self.cloud.read(project_id=project_id, user_id=user_id,
            artifact_id=attempt['artifact_id'], maximum_bytes=self.limits.max_total_bytes)
        if original.reference() != result['output_reference'] or original.role != 'observation':
            return result
        from pipeline.directing.video_decision_projection import FORMAT, project_paid_video_decision
        projection = project_paid_video_decision(prepared, json.loads(raw))
        if projection is None:
            return result
        decision, changes = projection
        try:
            await self.validate_output(prepared, decision)
        except (HandoffContractError, DirectorInputError):
            return result
        projected = await self.cloud.put(project_id=project_id, user_id=user_id,
            content=canonical(decision), media_type='application/json', role='observation')
        evidence = {'format': FORMAT, 'run_id': attempt['run_id'],
            'attempt_id': attempt['id'], 'input_reference': attempt['input_manifest'],
            'source_reference': original.reference(), 'projected_reference': projected.reference(),
            'changed_paths': changes}
        provenance = await self.cloud.put(project_id=project_id, user_id=user_id,
            content=canonical(evidence), media_type='application/json', role='manifest')
        return {'status': self.ready_status, 'attempt': attempt,
            'output_reference': projected.reference(),
            'source_output_reference': original.reference(),
            'projection_reference': provenance.reference()}
