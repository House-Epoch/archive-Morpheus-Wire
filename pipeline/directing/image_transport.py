"""Single-POST Replicate transport with same-prediction recovery."""
from __future__ import annotations

import json
import re
from collections.abc import Awaitable, Callable
from urllib.parse import urlsplit

import httpx

from pipeline.directing.image_compile import MODEL, validate_compiled_image_request
from pipeline.directing.paid import PaidDirectorError, ProviderHTTPFailure
from pipeline.production.tariffs import _integer

_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{0,199}\Z')


class ReplicateImageTransport:
    def __init__(self, *, api_key: str, timeout_seconds: int = 60,
                 maximum_response_bytes: int = 4_000_000, maximum_image_bytes: int = 20_000_000,
                 _transport: httpx.AsyncBaseTransport | None = None):
        for key, value in (('timeout', timeout_seconds), ('response bytes', maximum_response_bytes),
                           ('image bytes', maximum_image_bytes)):
            _integer(value, key, positive=True)
        if not api_key or timeout_seconds > 300:
            raise PaidDirectorError('Explicit image credentials and a bounded HTTP timeout required')
        self.api_key = api_key
        self.maximum_response_bytes = maximum_response_bytes
        self.maximum_image_bytes = maximum_image_bytes
        # No default Authorization: even provider output URLs are untrusted.
        # Credentials are attached only after an exact provider host check.
        self.client = httpx.AsyncClient(timeout=httpx.Timeout(timeout_seconds, connect=10),
            transport=_transport or httpx.AsyncHTTPTransport(retries=0), follow_redirects=False)

    async def aclose(self) -> None:
        await self.client.aclose()

    async def _read(self, response: httpx.Response, maximum: int) -> bytes:
        content = bytearray()
        async for chunk in response.aiter_bytes():
            if len(content) + len(chunk) > maximum:
                raise PaidDirectorError('Provider response exceeds its byte bound; retain the same prediction')
            content.extend(chunk)
        return bytes(content)

    async def _prediction(self, method: str, path: str, payload: dict | None = None) -> dict:
        try:
            async with self.client.stream(method, 'https://api.replicate.com/v1/' + path,
                    headers={'Authorization': 'Bearer ' + self.api_key}, json=payload) as response:
                raw = await self._read(response, self.maximum_response_bytes)
                if response.status_code not in {200, 201, 202}:
                    raise ProviderHTTPFailure(response.status_code, raw, truncated=False, api_key=self.api_key)
                value = json.loads(raw)
        except (httpx.HTTPError, ValueError):
            raise PaidDirectorError('Image outcome unknown; recover the same prediction without another POST') from None
        if not isinstance(value, dict) or not isinstance(value.get('id'), str) or not _ID.fullmatch(value['id']):
            raise PaidDirectorError('Image response has no valid recoverable prediction identity')
        return value

    def _model(self, value):
        if value.get('model') != MODEL:
            raise ProviderHTTPFailure(200, json.dumps(value).encode(), truncated=False, api_key=self.api_key)

    async def submit(self, request: dict, *, on_identity: Callable[[str], Awaitable[None]]) -> dict:
        request = validate_compiled_image_request(request, for_submission=True)
        # Deliberately omit Prefer: wait. Persist the asynchronous ID before
        # later polling, parsing, download, observation or acceptance.
        response = await self._prediction('POST', 'models/' + MODEL + '/predictions', request['payload'])
        await on_identity(response['id'])
        self._model(response)
        return response

    async def recover(self, request_id: str) -> dict:
        if not isinstance(request_id, str) or not _ID.fullmatch(request_id):
            raise PaidDirectorError('Exact prediction identity required for GET-only recovery')
        response = await self._prediction('GET', 'predictions/' + request_id)
        if response['id'] != request_id:
            raise PaidDirectorError('Recovered prediction identity changed')
        self._model(response)
        return response

    async def fetch(self, url: str) -> bytes:
        parts = urlsplit(url)
        host = (parts.hostname or '').lower()
        if (parts.scheme != 'https' or parts.username or parts.password or parts.port not in {None, 443}
                or not (host == 'replicate.delivery' or host.endswith('.replicate.delivery'))):
            raise PaidDirectorError('Image output must use the documented Replicate delivery hosts')
        try:
            async with self.client.stream('GET', url, headers={'Authorization': 'Bearer ' + self.api_key}) as response:
                if response.status_code != 200:
                    raise PaidDirectorError('Paid image download unavailable; retain receipt and recover the same output')
                return await self._read(response, self.maximum_image_bytes)
        except httpx.HTTPError:
            raise PaidDirectorError('Paid image download interrupted; retain receipt and recover the same output') from None
