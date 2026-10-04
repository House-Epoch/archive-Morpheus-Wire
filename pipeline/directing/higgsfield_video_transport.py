"""Higgsfield Seedance 2.5 transport with exact async identity recovery.

Generation POSTs require an exact registered intent. One replay requires the
private durable authority guard; ambiguity otherwise retains the same attempt.
Once a provider request ID is saved, recovery is GET-only through its saved URL.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import random
import time
from collections.abc import Callable
from urllib.parse import urlsplit
from uuid import UUID

import httpx

from pipeline.directing.paid import PaidDirectorError, ProviderHTTPFailure
from pipeline.directing.higgsfield_video_download import fetch_higgsfield_video
from pipeline.directing.video_routes import (
    HIGGSFIELD_SEEDANCE_IMAGE_PROFILE,
    HIGGSFIELD_SEEDANCE_REFERENCE_PROFILE,
    validate_compiled_video_request,
)

_BASE = 'https://api.higgsfield.ai'
_MODEL_IDS = {
    HIGGSFIELD_SEEDANCE_IMAGE_PROFILE: 'bytedance/seedance-2.5/image-to-video',
    HIGGSFIELD_SEEDANCE_REFERENCE_PROFILE: 'bytedance/seedance-2.5/reference-to-video',
}
_TERMINAL = {'completed', 'failed', 'nsfw', 'canceled'}


class _UncertainOutcome(PaidDirectorError):
    """A transport failure whose provider-side outcome cannot be known."""


class HiggsfieldVideoTransport:
    def __init__(self, *, api_key: str, maximum_video_bytes=100_000_000,
                 timeout_seconds=60, maximum_wait_seconds=3600,
                 _transport=None, _sleep: Callable = asyncio.sleep,
                 _monotonic: Callable = time.monotonic, _jitter: Callable = random.uniform,
                 _download: Callable = fetch_higgsfield_video):
        if (not isinstance(api_key, str) or not api_key.strip() or ':' not in api_key
                or type(maximum_video_bytes) is not int or maximum_video_bytes < 1
                or type(maximum_wait_seconds) is not int or maximum_wait_seconds < 1):
            raise PaidDirectorError('Explicit Higgsfield credentials and bounded video limits required')
        self.key = api_key
        self.maximum_video_bytes = maximum_video_bytes
        self.maximum_wait_seconds = maximum_wait_seconds
        self.sleep, self.monotonic, self.jitter = _sleep, _monotonic, _jitter
        self.download = _download
        self.output_urls = {}
        self.client = httpx.AsyncClient(timeout=httpx.Timeout(timeout_seconds, connect=10),
            transport=_transport or httpx.AsyncHTTPTransport(retries=0), follow_redirects=False)

    async def aclose(self):
        await self.client.aclose()

    async def _read(self, response, maximum: int) -> bytes:
        content = bytearray()
        async for chunk in response.aiter_bytes():
            if len(content) + len(chunk) > maximum:
                raise PaidDirectorError('Higgsfield response exceeds its configured bound')
            content.extend(chunk)
        return bytes(content)

    async def _request(self, method: str, url: str, *, payload: dict | None = None,
                       body_text: str | None = None,
                       idempotency_key: str | None = None) -> tuple[dict, int]:
        headers = {'Authorization': 'Key ' + self.key, 'Content-Type': 'application/json'}
        if idempotency_key is not None:
            headers['Idempotency-Key'] = idempotency_key
        body = ({'content': body_text.encode('utf-8')} if body_text is not None
            else {'json': payload} if payload is not None else {})
        try:
            async with self.client.stream(method, url, headers=headers, **body) as response:
                raw = await self._read(response, 4_000_000)
                if response.status_code not in {200, 201, 202}:
                    raise ProviderHTTPFailure(response.status_code, raw, truncated=False, api_key=self.key)
                if response.status_code == 202 and not raw:
                    return {}, response.status_code
                value = json.loads(raw)
        except ProviderHTTPFailure:
            raise
        except (httpx.HTTPError, ValueError):
            raise _UncertainOutcome('Higgsfield request outcome is uncertain; retain the same paid attempt') from None
        if not isinstance(value, dict):
            raise _UncertainOutcome('Higgsfield returned a malformed response after submission')
        return value, response.status_code

    @staticmethod
    def _validate_identity(identity: str) -> str:
        try:
            normalized = str(UUID(identity))
        except (AttributeError, TypeError, ValueError):
            raise PaidDirectorError('Higgsfield returned no valid request identity') from None
        if identity != normalized:
            raise PaidDirectorError('Higgsfield request identity is not canonical')
        return normalized

    @staticmethod
    def _validate_lifecycle_url(value: str, *, request_id: str, action: str) -> str:
        expected_path = f'/requests/{request_id}/' + ('status' if action == 'status' else 'cancel')
        try:
            parsed = urlsplit(value)
            if (not isinstance(value, str) or not value.startswith('https://')
                    or any(ord(char) < 33 or ord(char) == 127 for char in value)
                    or parsed.scheme != 'https' or parsed.hostname != 'api.higgsfield.ai'
                    or parsed.netloc.lower() not in {'api.higgsfield.ai', 'api.higgsfield.ai:443'}
                    or parsed.username or parsed.password or parsed.port not in {None, 443}
                    or parsed.path != expected_path or parsed.fragment):
                raise ValueError
            return value
        except (AttributeError, TypeError, ValueError):
            raise PaidDirectorError('Higgsfield returned an unsafe or mismatched request URL') from None

    @staticmethod
    def _intent(request: dict, *, compiled_request_text: str) -> tuple[dict, str]:
        """Build the durable pre-POST identity from the validated original request."""
        body = request['payload']
        body_text = json.dumps(body, ensure_ascii=False, sort_keys=True,
            separators=(',', ':'), allow_nan=False)
        body_bytes = body_text.encode('utf-8')
        ordered_inputs = []
        for ref in request['references']:
            entity_id = ref.get('entity_id')
            if entity_id is None and len(request['selected_frame_ids']) == 1:
                entity_id = request['selected_frame_ids'][0]
            if (entity_id not in request['selected_frame_ids'] or any(
                    row['entity_id'] == entity_id for row in ordered_inputs)):
                raise PaidDirectorError('Higgsfield renderer input lacks one exact selected moment binding')
            ordered_inputs.append({'role': ref['role'], 'entity_id': entity_id,
                'asset_id': ref['artifact_id'], 'checksum_sha256': ref['sha256'], 'url': ref['uri']})
        return {
            'schema': 'morpheus.higgsfield_submission_intent/v1',
            'provider': 'higgsfield', 'model': request['profile']['model'],
            'operation': ('image-to-video' if request['request_profile_id'] == HIGGSFIELD_SEEDANCE_IMAGE_PROFILE
                else 'reference-to-video'),
            'idempotency_key': request['idempotency_key'],
            'endpoint': _BASE + request['endpoint'],
            'body_sha256': hashlib.sha256(body_bytes).hexdigest(),
            'request_body': body,
            'compiled_request_sha256': hashlib.sha256(compiled_request_text.encode('utf-8')).hexdigest(),
            'ordered_inputs': ordered_inputs,
        }, body_text

    @staticmethod
    def _same_persisted_intent(value, expected: dict) -> bool:
        # Registration/authorization RPCs return an envelope; compare the
        # persisted body object, not a Python reconstruction of its meaning.
        return isinstance(value, dict) and value.get('intent') == expected

    @staticmethod
    def _intent_envelope_authorized(value, expected: dict, *, replay: bool,
                                    request_body_text: str) -> bool:
        return (HiggsfieldVideoTransport._same_persisted_intent(value, expected)
            and value.get('may_submit') is True
            and value.get('replayed') is replay
            and value.get('request_body_text') == request_body_text)

    async def _submit_with_key(self, intent: dict, *, request_body_text: str, authorize_replay) -> dict:
        """POST once; exact replay only after durable server authorization."""
        async def send_once():
            value, _ = await self._request('POST', intent['endpoint'], body_text=request_body_text,
                idempotency_key=intent['idempotency_key'])
            return value

        try:
            accepted = await send_once()
            self._validate_identity(accepted.get('request_id'))
            return accepted
        except ProviderHTTPFailure as exc:
            if exc.status_code < 500:
                raise
        except _UncertainOutcome:
            pass
        except PaidDirectorError:
            # A 2xx without a canonical request ID has an unknown acceptance
            # outcome and requires server authorization before an exact replay.
            pass
        authorized = await authorize_replay(intent)
        if not self._intent_envelope_authorized(authorized, intent, replay=True,
                request_body_text=request_body_text):
            raise PaidDirectorError('Higgsfield replay authority did not return the exact persisted intent')
        await self.sleep(1.0 + self.jitter(0.0, 0.25))
        accepted = await send_once()
        self._validate_identity(accepted.get('request_id'))
        return accepted

    async def _get_status(self, status_url: str, request_id: str) -> dict:
        delay = 2.0
        deadline = self.monotonic() + self.maximum_wait_seconds
        failures = 0
        while self.monotonic() < deadline:
            try:
                value, _ = await self._request('GET', status_url)
                if value.get('request_id') != request_id:
                    raise PaidDirectorError('Higgsfield status identity differs from its paid receipt')
                status = value.get('status')
                if status in _TERMINAL:
                    if status == 'completed' and isinstance(value.get('video'), dict):
                        url = value['video'].get('url')
                        if isinstance(url, str):
                            self.output_urls[request_id] = url
                    return value
                if status not in {'queued', 'in_progress'}:
                    raise PaidDirectorError('Higgsfield returned an unsupported request state')
                failures = 0
            except ProviderHTTPFailure as exc:
                if exc.status_code not in {500, 502, 503, 504} or failures >= 4:
                    raise
                failures += 1
            except _UncertainOutcome:
                if failures >= 4:
                    raise
                failures += 1
            await self.sleep(delay + self.jitter(0.0, 0.5))
            delay = min(delay * 1.5, 10.0)
        raise PaidDirectorError('Higgsfield generation is still running; retain its same request identity')

    @staticmethod
    def _normalize(value: dict, *, request_id: str, model: str) -> dict:
        status = value.get('status')
        normalized = {'id': request_id, 'request_id': request_id, 'model': model,
            'status': {'completed': 'succeeded', 'nsfw': 'failed', 'canceled': 'canceled'}.get(status, status)}
        if isinstance(value.get('video'), dict):
            normalized['video'] = dict(value['video'])
        if isinstance(value.get('usage'), dict):
            normalized['usage'] = dict(value['usage'])
        if isinstance(value.get('metrics'), dict):
            normalized['metrics'] = dict(value['metrics'])
        error = value.get('error')
        if isinstance(error, str):
            normalized['error'] = error[:1000]
        elif isinstance(error, dict):
            message = error.get('message')
            code = error.get('code')
            if isinstance(message, str):
                normalized['error'] = message[:1000]
            elif isinstance(code, (str, int)) and not isinstance(code, bool):
                normalized['error'] = str(code)[:200]
        return normalized

    async def submit(self, compiled: dict, *, register_intent, authorize_replay, on_identity,
                     compiled_request_text: str):
        request = validate_compiled_video_request(compiled, for_submission=True)
        if request['profile']['provider'] != 'higgsfield' or request['request_profile_id'] not in _MODEL_IDS:
            raise PaidDirectorError('Selected video profile does not belong to Higgsfield')
        key = request.get('idempotency_key')
        if (not isinstance(key, str) or not 1 <= len(key) <= 255
                or any(ord(char) < 33 or ord(char) > 126 for char in key)):
            raise PaidDirectorError('Immutable Higgsfield idempotency key is required before submission')
        intent, body_text = self._intent(request, compiled_request_text=compiled_request_text)
        registered = await register_intent(intent, compiled_request_text, body_text)
        if not self._intent_envelope_authorized(registered, intent, replay=False,
                request_body_text=body_text):
            raise PaidDirectorError('Higgsfield intent registration did not return its exact immutable intent')
        accepted = await self._submit_with_key(intent, request_body_text=body_text,
            authorize_replay=authorize_replay)
        request_id = self._validate_identity(accepted.get('request_id'))
        model = _MODEL_IDS[request['request_profile_id']]
        provider_operation = intent['operation']
        minimal_receipt = {'provider': 'higgsfield', 'model': model,
            'operation': provider_operation, 'request_id': request_id,
            'idempotency_key': key, 'endpoint': intent['endpoint'], 'body_sha256': intent['body_sha256']}
        try:
            status_url = self._validate_lifecycle_url(accepted.get('status_url'), request_id=request_id, action='status')
        except PaidDirectorError:
            # Even malformed lifecycle URLs must not erase an accepted provider
            # identity. The saved ID remains operator-reconcilable, never replayed.
            saved = await on_identity(request_id, receipt=minimal_receipt)
            if not isinstance(saved, dict) or saved.get('recorded') is not True or saved.get('provider_request_id') != request_id:
                raise PaidDirectorError('Higgsfield purchase identity could not be durably recorded')
            return {'id': request_id, 'request_id': request_id, 'model': model,
                'status': 'reconcile_required'}
        cancel_url = None
        try:
            if accepted.get('cancel_url') is not None:
                cancel_url = self._validate_lifecycle_url(accepted.get('cancel_url'),
                    request_id=request_id, action='cancel')
        except PaidDirectorError:
            # Cancellation is optional; preserve status recovery when the
            # provider's cancel URL is malformed, but never construct one.
            pass
        receipt = {'provider': 'higgsfield', 'model': model, 'operation': provider_operation,
            'request_id': request_id, 'idempotency_key': key, 'status_url': status_url,
            'endpoint': intent['endpoint'], 'body_sha256': intent['body_sha256']}
        if cancel_url is not None:
            receipt['cancel_url'] = cancel_url
        saved = await on_identity(request_id, receipt=receipt)
        if (not isinstance(saved, dict) or saved.get('recorded') is not True
                or saved.get('provider_request_id') != request_id or saved.get('recovery_ready') is not True):
            return {'id': request_id, 'request_id': request_id, 'model': model,
                'status': 'reconcile_required'}
        final = await self._get_status(status_url, request_id)
        return self._normalize(final, request_id=request_id, model=model)

    async def recover(self, identity: str, *, receipt: dict | None = None):
        request_id = self._validate_identity(identity)
        if not isinstance(receipt, dict) or receipt.get('provider') != 'higgsfield' or receipt.get('request_id') != request_id:
            raise PaidDirectorError('The exact Higgsfield lifecycle receipt is required for request recovery')
        status_url = self._validate_lifecycle_url(receipt.get('status_url'), request_id=request_id, action='status')
        model = receipt.get('model')
        if model not in set(_MODEL_IDS.values()):
            raise PaidDirectorError('Higgsfield receipt model is outside the installed profiles')
        final = await self._get_status(status_url, request_id)
        return self._normalize(final, request_id=request_id, model=model)

    async def cancel_queued(self, *, receipt: dict, status: str):
        request_id = self._validate_identity(receipt.get('request_id')) if isinstance(receipt, dict) else None
        if status != 'queued' or not isinstance(receipt, dict) or receipt.get('provider') != 'higgsfield':
            raise PaidDirectorError('Higgsfield can cancel only an exactly identified queued request')
        cancel_url = self._validate_lifecycle_url(receipt.get('cancel_url'), request_id=request_id, action='cancel')
        await self._request('POST', cancel_url)

    async def fetch(self, url: str, *, request_id: str, receipt: dict) -> bytes:
        identity = self._validate_identity(request_id)
        if (not isinstance(receipt, dict) or receipt.get('request_id') != identity
                or receipt.get('provider') != 'higgsfield'):
            raise PaidDirectorError('Higgsfield download requires its exact durable purchase receipt')
        if identity not in self.output_urls:
            # A cold persisted observation requires GET-only confirmation from
            # the original purchase before its CDN URL may be fetched.
            await self.recover(identity, receipt=receipt)
        if not isinstance(url, str) or self.output_urls.get(identity) != url:
            raise PaidDirectorError('Higgsfield output URL lacks an identity-matched authenticated status response')
        return await self.download(url, maximum_bytes=self.maximum_video_bytes)
