"""One asynchronous Replicate POST; subsequent invocations GET its saved ID."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

import httpx

from pipeline.directing.av_profiles import EVIDENCE, AVAuditError, validate_request
from pipeline.directing.paid import ProviderHTTPFailure

ID = re.compile(r'[a-zA-Z0-9][a-zA-Z0-9_-]{0,199}\Z')


@dataclass(frozen=True)
class PredictionReceipt:
    prediction: dict = field(repr=False)
    raw: bytes = field(repr=False)
    status_code: int = 200


class ReplicateAVTransport:
    validate_paid_request = staticmethod(validate_request)
    def __init__(self, *, api_key: str, _transport=None):
        if not api_key:
            raise AVAuditError('Explicit operator provider credentials required')
        self.key = api_key
        self.client = httpx.AsyncClient(timeout=httpx.Timeout(30, connect=10), follow_redirects=False,
            transport=_transport or httpx.AsyncHTTPTransport(retries=0))

    async def aclose(self):
        await self.client.aclose()

    async def verify_profile(self, request):
        """Read-only version/schema check immediately before a new submission."""
        spec = request['profile']
        path = 'https://api.replicate.com/v1/models/'+spec['model']
        raw = bytearray()
        try:
            async with self.client.stream('GET', path, headers={'Authorization': 'Bearer '+self.key}) as response:
                if response.status_code != 200:
                    raise AVAuditError('Current model metadata unavailable; audit remains unsubmitted')
                async for chunk in response.aiter_bytes():
                    if len(raw)+len(chunk) > 4_000_000:
                        raise AVAuditError('Current model metadata unavailable; audit remains unsubmitted')
                    raw.extend(chunk)
        except httpx.HTTPError as exc:
            raise AVAuditError('Current model metadata unavailable; audit remains unsubmitted') from exc
        try:
            version = json.loads(raw)['latest_version']
            if (version['id'] != spec['model_version']
                    or version['openapi_schema'] != EVIDENCE['models'][spec['model']]['schema']):
                raise AVAuditError('Current provider schema/version differs from the approved evidence')
        except (KeyError, ValueError, TypeError) as exc:
            raise AVAuditError('Current provider schema/version differs from the approved evidence') from exc

    async def _request(self, method, path, *, payload=None, cancel_after=None):
        headers = {'Authorization': 'Bearer '+self.key}
        if cancel_after is not None:
            headers['Cancel-After'] = str(cancel_after)+'s'
        raw, status_code = bytearray(), None
        try:
            async with self.client.stream(method, 'https://api.replicate.com/v1'+path,
                    headers=headers, json=payload) as response:
                status_code = response.status_code
                async for chunk in response.aiter_bytes():
                    if len(raw)+len(chunk) > 4_000_000:
                        raw.extend(chunk[:4_000_000-len(raw)])
                        raise ProviderHTTPFailure(response.status_code, bytes(raw), truncated=True, api_key=self.key)
                    raw.extend(chunk)
                raw = bytes(raw)
                if response.status_code not in {200, 201, 202}:
                    raise ProviderHTTPFailure(response.status_code, raw, truncated=False, api_key=self.key)
                value = json.loads(raw)
        except httpx.HTTPError as exc:
            if status_code is not None:
                raise ProviderHTTPFailure(status_code, bytes(raw), truncated=True, api_key=self.key) from exc
            raise AVAuditError('Audit transport uncertain; never repeat the POST') from exc
        except ValueError as exc:
            raise ProviderHTTPFailure(status_code, bytes(raw), truncated=False, api_key=self.key) from exc
        if not isinstance(value, dict) or not isinstance(value.get('id'), str) or not ID.fullmatch(value['id']):
            raise ProviderHTTPFailure(status_code, bytes(raw), truncated=False, api_key=self.key)
        return PredictionReceipt(value, raw, status_code)

    async def submit(self, request: dict, *, on_identity):
        self.validate_paid_request(request, for_submission=True)
        value = await self._request('POST', request['profile']['endpoint'], payload=request['payload'],
            cancel_after=request['profile']['cancel_after_seconds'])
        # Save a valid ID before semantic model/version/output validation.
        await on_identity(value.prediction['id'], value.raw)
        return value

    async def recover(self, identity: str):
        if not isinstance(identity, str) or not ID.fullmatch(identity):
            raise AVAuditError('Exact saved audit prediction ID required')
        value = await self._request('GET', '/predictions/'+identity)
        if value.prediction['id'] != identity:
            raise ProviderHTTPFailure(value.status_code, value.raw, truncated=False, api_key=self.key)
        return value
