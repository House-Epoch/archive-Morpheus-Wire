"""Exercise the subprocess's real persistence composition over cloud HTTP."""
import json
from uuid import uuid4

import httpx
import pytest

from pipeline.storyatom.submissions import configured_host


@pytest.mark.asyncio
async def test_configured_host_persists_and_cold_reads_verified_artifact(monkeypatch, tmp_path):
    owner = str(uuid4())
    for name, value in {
        'SUPABASE_URL': 'https://cloud.test', 'SUPABASE_SERVICE_ROLE_KEY': 'test-only',
        'MORPHEUSWIRE_CURRENT_PROJECT_ID': 'test-project', 'MORPHEUSWIRE_CURRENT_USER_ID': owner,
        'MORPHEUSWIRE_CURRENT_RUN_ID': 'outline', 'MORPHEUSWIRE_PROJECT_FENCE_TOKEN': str(uuid4()),
        'MORPHEUSWIRE_PROJECT_FENCE_VERSION': '1',
    }.items():
        monkeypatch.setenv(name, value)
    objects, rows, downloads = {}, {}, []

    def transport(request):
        assert request.headers['authorization'] == 'Bearer test-only'
        path = request.url.path
        if path == '/rest/v1/user_projects':
            assert request.url.params['owner_user_id'] == 'eq.' + owner
            return httpx.Response(200, json=[{'id': 'test-project'}])
        if path == '/rest/v1/morpheuswire_project_assets':
            if request.method == 'POST':
                row = json.loads(request.content)
                rows[row['id']] = row
                return httpx.Response(201)
            row = rows.get(request.url.params['id'][3:])
            return httpx.Response(200, json=[row] if row else [])
        if path.startswith('/storage/v1/object/authenticated/'):
            assert request.headers['cache-control'] == 'no-cache, no-store, max-age=0'
            assert request.url.params['cache_bust']
            downloads.append(path)
            return httpx.Response(200, content=objects[path.removeprefix('/storage/v1/object/authenticated/')])
        if path.startswith('/storage/v1/object/') and request.method in {'POST', 'PUT'}:
            key = path.removeprefix('/storage/v1/object/')
            assert key not in objects
            objects[key] = request.content
            return httpx.Response(200)
        pytest.fail(f'Unexpected cloud request: {request.method} {path}')

    def host():
        result = configured_host()
        result.client._http_client = httpx.AsyncClient(transport=httpx.MockTransport(transport))
        return result

    scratch = tmp_path / 'response.json'
    scratch.write_bytes(b'{"id":"preserved-provider-response"}')
    first = host()
    try:
        reference = await first.put(scratch.read_bytes())
    finally:
        await first.client.client.aclose()
    scratch.unlink()
    del first
    replacement = host()
    try:
        artifact, raw = await replacement.artifacts.read(project_id='test-project', user_id=owner,
            artifact_id=reference['artifact_id'])
        assert artifact.reference() == reference
        assert raw == b'{"id":"preserved-provider-response"}'
        assert len(objects) == len(rows) == 1
        assert len(downloads) == 2
    finally:
        await replacement.client.client.aclose()
