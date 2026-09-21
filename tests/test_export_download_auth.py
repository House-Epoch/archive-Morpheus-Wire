"""Real gateway auth/proxy contract with a deterministic upstream transport."""
import asyncio
from pathlib import Path
import httpx
import pytest
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import Response, StreamingResponse
from fastapi.testclient import TestClient
from web.auth_middleware import AuthMiddlewareDependencies, require_authenticated_user
from web.proxy import RuntimeProxyContext, register_runtime_proxy_routes, proxy_runtime_http, _runtime_inflight_requests


@pytest.mark.parametrize('extension', ['mp4', 'pdf', 'zip'])
@pytest.mark.parametrize('token,status', [('', 401), ('expired', 401), ('other', 404), ('owner', 200)])
def test_export_auth_and_ownership_before_any_upstream_bytes(tmp_path, extension, token, status):
    reads = []
    class Chunks(httpx.AsyncByteStream):
        async def __aiter__(self):
            for chunk in [b'first', b'second']:
                reads.append(chunk)
                yield chunk

    async def transport(request):
        if request.url.host == 'auth.test':
            credential = request.headers.get('authorization', '')
            return httpx.Response(200, json={'id': credential.removeprefix('Bearer ')}) if credential in {'Bearer owner', 'Bearer other'} else httpx.Response(401)
        return httpx.Response(200, stream=Chunks(), headers={
            'Content-Type': 'application/octet-stream', 'Content-Disposition': f'attachment; filename="fixture.{extension}"'})
    client = httpx.AsyncClient(transport=httpx.MockTransport(transport))
    deps = AuthMiddlewareDependencies(auth_enabled=lambda: True, supabase_url='https://auth.test',
        supabase_anon_key='test', supabase_service_role_key='', get_http_client=lambda: client,
        normalize_email=lambda value: value or '', gateway_log=lambda *a, **k: None)
    async def auth(request):
        return await require_authenticated_user(request, deps=deps)
    async def authorized(user, project):
        if user != 'owner' or project != 'fixture':
            raise HTTPException(404)
        return tmp_path
    async def runtime(*a, **k):
        return 4321
    context = RuntimeProxyContext(require_authenticated_user=auth, session_id_from_request=lambda r: '',
        implicit_session_id=lambda u: 'test', resolve_authorized_project_dir=authorized,
        ensure_runtime_backend=runtime, get_http_client=lambda: client, current_correlation_id=lambda: 'test',
        runtime_workspace_request=lambda *a: False, runtime_mutation_request=lambda m: False,
        upsert_write_lease=lambda *a, **k: None, writer_lease_conflict_response=lambda *a: Response(409),
        write_lease_headers=lambda *a: {}, gateway_log=lambda *a, **k: None, hop_by_hop_headers=set())
    app = FastAPI()
    register_runtime_proxy_routes(app, lambda: context)
    response = TestClient(app).get(f'/runtime/fixture/api/projects/fixture/video/export.{extension}',
                                  headers={'Authorization': f'Bearer {token}'} if token else {})
    assert response.status_code == status
    if status == 200:
        assert response.content == b'firstsecond'
        assert response.headers['content-disposition'].endswith(f'fixture.{extension}"')
    else:
        assert reads == []
    assert 'fixture' not in _runtime_inflight_requests
    asyncio.run(client.aclose())


@pytest.mark.parametrize('abort_at', [None, 'http.response.start', 'http.response.body', 'cancel'])
def test_proxy_does_not_buffer_export_before_returning_and_releases_on_close(tmp_path, abort_at):
    async def scenario():
        consumed = []
        closed = []
        class Chunks(httpx.AsyncByteStream):
            async def __aiter__(self):
                for _ in range(8):
                    consumed.append(True)
                    yield b'x' * 1024
            async def aclose(self):
                await asyncio.sleep(0)
                closed.append(True)
        client = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, stream=Chunks())))
        async def auth(r): return {'id': 'owner'}
        async def authorized(*a): return tmp_path
        async def runtime(*a, **k): return 4321
        context = RuntimeProxyContext(auth, lambda r: '', lambda u: '', authorized, runtime, lambda: client,
            lambda: '', lambda *a: False, lambda m: False, lambda *a, **k: None,
            lambda *a: Response(409), lambda *a: {}, lambda *a, **k: None, set())
        async def receive(): return {'type': 'http.request', 'body': b'', 'more_body': False}
        request = Request({'type': 'http', 'method': 'GET', 'path': '/', 'headers': [], 'query_string': b''}, receive)
        response = await proxy_runtime_http('fixture', 'api/projects/fixture/video/export.mp4', request, context=context)
        assert isinstance(response, StreamingResponse)
        assert consumed == []
        assert _runtime_inflight_requests['fixture'] == 1
        if abort_at is None:
            await anext(response.body_iterator)
            assert len(consumed) == 1
            await response.body_iterator.aclose()
            await response.background()
        else:
            from starlette.requests import ClientDisconnect
            async def send(message):
                if abort_at == 'cancel' and message['type'] == 'http.response.body':
                    raise asyncio.CancelledError()
                if message['type'] == abort_at:
                    raise OSError('client disconnected')
            with pytest.raises(asyncio.CancelledError if abort_at == 'cancel' else ClientDisconnect):
                await response({'type': 'http', 'asgi': {'spec_version': '2.4'}}, receive, send)
            # Do not manually close the iterator: the ASGI response owns cleanup.
            assert len(consumed) == (0 if abort_at == 'http.response.start' else 1)
        assert closed == [True]
        assert 'fixture' not in _runtime_inflight_requests
        await client.aclose()
    asyncio.run(scenario())
