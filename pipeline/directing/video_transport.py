"""Finite xAI/Replicate video transports: one POST, then saved-ID GET recovery."""
from __future__ import annotations

import json
import re
from urllib.parse import urlsplit

import httpx

from pipeline.directing.paid import PaidDirectorError, ProviderHTTPFailure
from pipeline.directing.higgsfield_video_transport import HiggsfieldVideoTransport
from pipeline.directing.video_routes import validate_compiled_video_request

_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{0,199}\Z')


class XaiVideoTransport:
    def __init__(self, *, api_key: str, maximum_video_bytes=100_000_000,
            timeout_seconds=60, _transport=None):
        if not api_key or type(maximum_video_bytes) is not int or maximum_video_bytes < 1:
            raise PaidDirectorError('Explicit video credentials and positive byte bound required')
        self.key, self.maximum_video_bytes = api_key, maximum_video_bytes
        self.client = httpx.AsyncClient(timeout=httpx.Timeout(timeout_seconds, connect=10),
            transport=_transport or httpx.AsyncHTTPTransport(retries=0), follow_redirects=False)

    async def aclose(self):
        await self.client.aclose()

    async def _read(self, response, maximum):
        content = bytearray()
        async for chunk in response.aiter_bytes():
            if len(content) + len(chunk) > maximum:
                raise PaidDirectorError('Video response exceeds its configured bound; recover the same request')
            content.extend(chunk)
        return bytes(content)

    async def _request(self, method, path, payload=None):
        try:
            async with self.client.stream(method, 'https://api.x.ai/v1'+path,
                    headers={'Authorization': 'Bearer '+self.key}, json=payload) as response:
                raw = await self._read(response, 4_000_000)
                if response.status_code not in {200, 201, 202}:
                    raise ProviderHTTPFailure(response.status_code, raw, truncated=False, api_key=self.key)
                value = json.loads(raw)
        except (httpx.HTTPError, ValueError):
            raise PaidDirectorError('Video outcome uncertain; recover the same request without another POST') from None
        if not isinstance(value, dict):
            raise PaidDirectorError('Video provider returned a malformed receipt')
        return value

    async def submit(self, compiled, *, on_identity):
        request = validate_compiled_video_request(compiled, for_submission=True)
        if request['profile']['provider'] != 'xai':
            raise PaidDirectorError('Selected video profile does not belong to xAI')
        value = await self._request('POST', request['endpoint'], request['payload'])
        identity = value.get('request_id')
        if not isinstance(identity, str) or not _ID.fullmatch(identity):
            raise PaidDirectorError('Video submission did not return a recoverable identity')
        await on_identity(identity)
        return {**value, 'id': identity, 'status': 'pending'}

    async def recover(self, identity):
        if not isinstance(identity, str) or not _ID.fullmatch(identity):
            raise PaidDirectorError('Exact video request ID required')
        value = await self._request('GET', '/videos/'+identity)
        if value.get('request_id', identity) != identity:
            raise PaidDirectorError('Recovered video identity differs from its receipt')
        return {**value, 'id': identity}

    async def fetch(self, url):
        parts = urlsplit(url)
        if (parts.scheme != 'https' or parts.hostname != 'vidgen.x.ai' or parts.username
                or parts.password or parts.port not in {None, 443}):
            raise PaidDirectorError('Video output must use the documented xAI delivery host')
        try:
            async with self.client.stream('GET', url) as response:
                if response.status_code != 200:
                    raise PaidDirectorError('Video download unavailable; retain paid receipt')
                return await self._read(response, self.maximum_video_bytes)
        except httpx.HTTPError:
            raise PaidDirectorError('Video download interrupted; retain paid receipt') from None


class ReplicateVideoTransport(XaiVideoTransport):
    """Exact official Seedance model; one POST and unchanged prediction recovery."""

    async def _request(self, method, path, payload=None):
        try:
            async with self.client.stream(method, 'https://api.replicate.com/v1' + path,
                    headers={'Authorization': 'Bearer ' + self.key}, json=payload) as response:
                raw = await self._read(response, 4_000_000)
                if response.status_code not in {200, 201, 202}:
                    raise ProviderHTTPFailure(response.status_code, raw, truncated=False, api_key=self.key)
                value = json.loads(raw)
        except (httpx.HTTPError, ValueError):
            raise PaidDirectorError('Video prediction outcome uncertain; recover the same prediction without another POST') from None
        if not isinstance(value, dict) or not isinstance(value.get('id'), str) or not _ID.fullmatch(value['id']):
            raise PaidDirectorError('Video prediction has no valid recoverable identity')
        # Preserve provider version, metrics, logs and output exactly when
        # supplied. predict_time is not the billed output-video duration.
        return value

    def _model(self, value):
        if value.get('model') != 'bytedance/seedance-2.5':
            raise ProviderHTTPFailure(200, json.dumps(value).encode(), truncated=False, api_key=self.key)

    async def submit(self, compiled, *, on_identity):
        request = validate_compiled_video_request(compiled, for_submission=True)
        if request['profile']['provider'] != 'replicate':
            raise PaidDirectorError('Selected video profile does not belong to Replicate')
        value = await self._request('POST', request['endpoint'], request['payload'])
        await on_identity(value['id'])
        self._model(value)
        return value

    async def recover(self, identity):
        if not isinstance(identity, str) or not _ID.fullmatch(identity):
            raise PaidDirectorError('Exact prediction identity required for video GET recovery')
        value = await self._request('GET', '/predictions/' + identity)
        if value['id'] != identity:
            raise PaidDirectorError('Recovered video prediction identity changed')
        self._model(value)
        return value

    async def fetch(self, url):
        parts = urlsplit(url)
        host = (parts.hostname or '').lower()
        if (parts.scheme != 'https' or parts.username or parts.password or parts.port not in {None, 443}
                or not (host == 'replicate.delivery' or host.endswith('.replicate.delivery'))):
            raise PaidDirectorError('Video output must use the documented Replicate delivery hosts')
        try:
            async with self.client.stream('GET', url, headers={'Authorization': 'Bearer ' + self.key}) as response:
                if response.status_code != 200:
                    raise PaidDirectorError('Paid video download unavailable; retain the same prediction')
                return await self._read(response, self.maximum_video_bytes)
        except httpx.HTTPError:
            raise PaidDirectorError('Video download interrupted; retain the same prediction') from None


class _UnavailableVideoTransport:
    async def recover(self, *args, **kwargs):
        raise PaidDirectorError('Original video provider credentials unavailable; retain the paid receipt')
    submit = recover
    fetch = recover


class VideoTransportSuite:
    """Select transport from a durable paid attempt, never transient route state."""

    def __init__(self, *, xai_api_key: str, replicate_api_key: str, higgsfield_api_key: str = '',
            maximum_video_bytes=100_000_000):
        self.providers = {
            'xai': XaiVideoTransport(api_key=xai_api_key, maximum_video_bytes=maximum_video_bytes) if xai_api_key else _UnavailableVideoTransport(),
            'replicate': ReplicateVideoTransport(api_key=replicate_api_key, maximum_video_bytes=maximum_video_bytes) if replicate_api_key else _UnavailableVideoTransport(),
            'higgsfield': HiggsfieldVideoTransport(api_key=higgsfield_api_key, maximum_video_bytes=maximum_video_bytes) if higgsfield_api_key else _UnavailableVideoTransport()}

    def for_provider(self, provider):
        if provider not in self.providers:
            raise PaidDirectorError('Paid video provider has no installed exact recovery adapter')
        return self.providers[provider]

    async def aclose(self):
        for provider in self.providers.values():
            if hasattr(provider, 'aclose'):
                await provider.aclose()
