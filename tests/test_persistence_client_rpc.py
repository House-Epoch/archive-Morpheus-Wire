import json

import httpx
import pytest

from persistence.client import SupabaseClient, SupabaseSettings


@pytest.mark.asyncio
@pytest.mark.parametrize('status,body,expected', [(204, b'', None), (200, b'null', None),
    (200, b'{"valid":true}', {'valid': True})])
async def test_rpc_preserves_successful_void_and_json_results(status, body, expected):
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(status, content=body, request=request)

    client = SupabaseClient(SupabaseSettings('https://example.supabase.co', 'synthetic', 'assets', 'exports', 3600),
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    try:
        assert await client.rpc('capacity_check', {'run': 'synthetic'}) == expected
        assert len(requests) == 1
    finally:
        await client.aclose()


@pytest.mark.asyncio
@pytest.mark.parametrize('body', [b'', b'not json'])
async def test_rpc_does_not_hide_malformed_json_responses(body):
    client = SupabaseClient(SupabaseSettings('https://example.supabase.co', 'synthetic', 'assets', 'exports', 3600),
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(
            lambda request: httpx.Response(200, content=body, request=request))))
    try:
        with pytest.raises(json.JSONDecodeError):
            await client.rpc('json_result')
    finally:
        await client.aclose()
