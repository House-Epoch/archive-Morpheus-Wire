import asyncio

import httpx

from persistence.client import SupabaseClient, SupabaseSettings


def test_wrapped_supabase_429_too_many_connections_retries(monkeypatch) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if len(requests) == 1:
            return httpx.Response(
                429,
                text='{"statusCode":"429","error":"too_many_connections"}',
                request=request,
            )
        return httpx.Response(200, json={"ok": True}, request=request)

    client = SupabaseClient(
        SupabaseSettings(
            url="https://example.supabase.co",
            service_role_key="service-role",
            asset_bucket="assets",
            export_bucket="exports",
            signed_url_ttl_seconds=3600,
        ),
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )

    async def no_sleep(_attempt: int) -> None:
        return None

    monkeypatch.setattr(client, "_sleep_with_backoff", no_sleep)

    response = asyncio.run(client._request("GET", "/rest/v1/morpheuswire_project_assets"))
    asyncio.run(client.aclose())

    assert response.status_code == 200
    assert len(requests) == 2
