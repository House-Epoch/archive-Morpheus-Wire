import hashlib
import os
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from persistence.checkpoint_edits import publish_human_edit, stage_reviewed_asset
from persistence.checkpoint_edits import stage_compiler_publication_assets, complete_checkpoint_pointer_publication
from persistence.client import SupabaseRequestError
from persistence.client import SupabaseClient, SupabaseSettings
from core.windows_path import path_for_io
import httpx


def auth_headers(extra=None):
    return {"authorization":"Bearer fixture-service-key","apikey":"fixture-service-key",**(extra or {})}


@pytest.mark.asyncio
async def test_create_only_readback_and_immutable_staging_receipt():
    service = SimpleNamespace(settings=SimpleNamespace(asset_bucket="assets",export_bucket="exports"),
        _headers=auth_headers,_request=AsyncMock(),download_storage_object=AsyncMock(return_value=b'{"revision":2}'))
    staged = await stage_reviewed_asset(service,project_id="owned_project",owner_user_id="owner",
        logical_path="story_atom/graph/project_graph.json",content=b'{"revision":2}',
        asset_kind="graph",bucket="assets",content_type="application/json",asset_id="known-id")
    args,kwargs = service._request.call_args_list[0]
    assert args[0] == 'POST' and kwargs['headers']['x-upsert'] == 'false'
    assert staged['sha256'] == hashlib.sha256(b'{"revision":2}').hexdigest()
    assert staged['assetId']=='known-id'
    assert service._request.call_args_list[-1].args[1].endswith('morpheuswire_record_verified_staged_asset')


@pytest.mark.asyncio
async def test_same_length_forged_bytes_cannot_register_staging_receipt():
    service = SimpleNamespace(settings=SimpleNamespace(asset_bucket="assets",export_bucket="exports"),
        _headers=auth_headers,_request=AsyncMock(),download_storage_object=AsyncMock(return_value=b'wrong'))
    with pytest.raises(ValueError,match='human_edit_staged_bytes_mismatch'):
        await stage_reviewed_asset(service,project_id="owned",owner_user_id="owner",logical_path="graph.json",
            content=b'right',asset_kind="graph",bucket="assets",content_type="application/json")
    assert service._request.await_count==1


@pytest.mark.asyncio
async def test_exact_stage_collision_recovers_after_lost_ack():
    service = SimpleNamespace(settings=SimpleNamespace(asset_bucket="assets",export_bucket="exports"),
        _headers=auth_headers,_request=AsyncMock(side_effect=[SupabaseRequestError('exists',status_code=409),None]),
        download_storage_object=AsyncMock(return_value=b'right'))
    result = await stage_reviewed_asset(service,project_id="owned",owner_user_id="owner",logical_path="graph.json",
        content=b'right',asset_kind="graph",bucket="assets",content_type="application/json")
    assert result['byteSize']==5 and service._request.await_count==2


@pytest.mark.asyncio
async def test_publication_uses_real_client_request_and_exact_command_payload():
    service=SimpleNamespace(_headers=auth_headers,_request=AsyncMock(return_value=SimpleNamespace(json=lambda:{"replayed":True})))
    result=await publish_human_edit(service,project_id="owned",owner_user_id="owner",command_id="stable",
        expected_approval_revision=3,expected_publication={"publicationId":"proof"},
        expected_source_assets=[{"assetId":"source"}],expected_source_context={"launch_input_revision":"v3"},changes=[])
    assert result['replayed'] and service._request.call_args.kwargs['json']['p_command_id']=='stable'


@pytest.mark.asyncio
async def test_real_client_auth_headers_upload_verification_and_rpc():
    requests=[]
    def transport(request):
        requests.append(request)
        assert request.headers['authorization']=='Bearer fixture-only-key'
        assert request.headers['apikey']=='fixture-only-key'
        if '/storage/v1/object/' in request.url.path:
            assert request.headers['x-upsert']=='false'
            return httpx.Response(200,json={'Key':'fixture'})
        if request.url.path.endswith('morpheuswire_record_verified_staged_asset'): return httpx.Response(204)
        return httpx.Response(200,json={'replayed':False})
    settings=SupabaseSettings('https://fixture.invalid','fixture-only-key','assets','exports',60)
    async with httpx.AsyncClient(base_url=settings.url,transport=httpx.MockTransport(transport)) as http_client:
        client=SupabaseClient(settings,http_client=http_client)
        client.download_storage_object=AsyncMock(return_value=b'right')
        await stage_reviewed_asset(client,project_id='owned',owner_user_id='owner',logical_path='graph.json',content=b'right',
            asset_kind='graph',bucket='assets',content_type='application/json')
        result=await publish_human_edit(client,project_id='owned',owner_user_id='owner',command_id='stable',expected_approval_revision=1,
            expected_publication={},expected_source_assets=[],expected_source_context={},changes=[])
        assert result=={'replayed':False} and len(requests)==3


@pytest.mark.asyncio
async def test_compiler_batch_preserves_prior_ids_and_stable_new_ids_without_index_writes(tmp_path):
    tmp_path = tmp_path / 'owned'
    tmp_path.mkdir()
    (tmp_path / 'graph.json').write_bytes(b'graph')
    (tmp_path / 'script.json').write_bytes(b'script')
    uploaded = []
    async def readback(bucket, path):
        return uploaded[-1]
    async def request(method, path, **kwargs):
        if '/storage/v1/object/' in path:
            uploaded.append(kwargs['content'])
        else:
            assert path.endswith('morpheuswire_record_verified_staged_asset')
    service = SimpleNamespace(settings=SimpleNamespace(asset_bucket='assets',export_bucket='exports'),
        _headers=auth_headers,_request=AsyncMock(side_effect=request), download_storage_object=readback)
    specs = [dict(logicalPath='graph.json',assetKind='graph',bucket='assets',contentType='application/json',
                  prior={'assetId':'11111111-1111-4111-8111-111111111111'}),
             dict(logicalPath='script.json',assetKind='script',bucket='assets',contentType='application/json',prior=None)]
    args = dict(project_dir=tmp_path,project_id='owned',owner_user_id='owner',
        command_id='22222222-2222-4222-8222-222222222222',operation='script',
        input_authoring_revision='input-v1',output_authoring_revision='output-v2',artifacts=specs)
    first = await stage_compiler_publication_assets(service,**args)
    second = await stage_compiler_publication_assets(service,**args)
    assert first == second
    assert first['receipt']['outputAuthoringRevision']=='output-v2'
    assert first['receipt']['artifacts']['graph.json']['assetId']==specs[0]['prior']['assetId']
    assert all('/.objects/compiler/' in c['next']['objectPath'] for c in first['changes'])
    assert len(first['changes'])==2 and service._request.await_count==8


@pytest.mark.asyncio
async def test_compiler_invalid_second_path_has_no_partial_storage_io(tmp_path):
    tmp_path = tmp_path / 'owned'
    tmp_path.mkdir()
    (tmp_path / 'graph.json').write_bytes(b'valid')
    service = SimpleNamespace(settings=SimpleNamespace(asset_bucket='assets',export_bucket='exports'),_request=AsyncMock())
    with pytest.raises(ValueError,match='compiler_publication_path_invalid'):
        await stage_compiler_publication_assets(service,project_dir=tmp_path,project_id='owned',owner_user_id='owner',
            command_id='22222222-2222-4222-8222-222222222222',operation='script',
            input_authoring_revision='v1',output_authoring_revision='v2',artifacts=[
                dict(logicalPath='graph.json',assetKind='graph',bucket='assets',contentType='application/json',prior=None),
                dict(logicalPath='../outside',assetKind='graph',bucket='assets',contentType='application/json',prior=None)])
    service._request.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.skipif(os.name != 'nt',reason='actual Win32 long path boundary')
async def test_compiler_reads_and_verifies_actual_windows_long_artifact(tmp_path):
    root = tmp_path / 'owned'
    rel = '/'.join(['deep_' + 'x' * 65] * 4 + ['graph.json'])
    local = root / rel
    assert len(str(local)) > 260
    path_for_io(local.parent).mkdir(parents=True)
    path_for_io(local).write_bytes(b'long-path-graph')
    service = SimpleNamespace(settings=SimpleNamespace(asset_bucket='assets',export_bucket='exports'),
        _headers=auth_headers,_request=AsyncMock(),download_storage_object=AsyncMock(return_value=b'long-path-graph'))
    result = await stage_compiler_publication_assets(service,project_dir=root,project_id='owned',owner_user_id='owner',
        command_id='22222222-2222-4222-8222-222222222222',operation='script',
        input_authoring_revision='v1',output_authoring_revision='v2',artifacts=[
            dict(logicalPath=rel,assetKind='graph',bucket='assets',contentType='application/json',prior=None)])
    assert result['receipt']['artifacts'][rel]['bytes']==len(b'long-path-graph')
    assert service._request.call_args_list[0].kwargs['content']==b'long-path-graph'
    service.download_storage_object.assert_awaited_once()


@pytest.mark.asyncio
async def test_compiler_rejects_project_folder_identity_mismatch_before_io(tmp_path):
    service = SimpleNamespace(_request=AsyncMock())
    with pytest.raises(ValueError,match='compiler_publication_project_identity_invalid'):
        await stage_compiler_publication_assets(service,project_dir=tmp_path,project_id='different',owner_user_id='owner',
            command_id='22222222-2222-4222-8222-222222222222',operation='script',input_authoring_revision='v1',
            output_authoring_revision='v2',artifacts=[])
    service._request.assert_not_awaited()


@pytest.mark.asyncio
async def test_compiler_terminal_rpc_carries_exact_fence_source_and_batch():
    service = SimpleNamespace(_headers=auth_headers,_request=AsyncMock(
        return_value=SimpleNamespace(json=lambda:{'replayed':True,'pointersCurrent':False})))
    result = await complete_checkpoint_pointer_publication(service,command_id='stable',
        transition={'fence':3},publication={'p_project_id':'owned'},expected_source_assets=[{'assetId':'s'}],
        expected_source_context={'launch_input_revision':'l1'},changes=[{'logicalPath':'graph.json'}])
    assert result == {'replayed':True,'pointersCurrent':False}
    call = service._request.call_args
    assert call.args[1].endswith('morpheuswire_complete_checkpoint_pointer_publication')
    assert call.kwargs['json']['p_transition']=={'fence':3}
    assert call.kwargs['json']['p_changes']==[{'logicalPath':'graph.json'}]
