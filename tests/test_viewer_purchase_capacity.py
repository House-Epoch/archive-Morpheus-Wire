from pathlib import Path

import pytest

from pipeline.storyatom.viewer_capacity import preflight


@pytest.fixture(autouse=True)
def sdk_path(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'vendors/story_atom'))


def request():
    return {'provider':'xai','model':'grok-4.3','request_fingerprint':'a'*64,
            'body':{'model':'grok-4.3','max_tokens':131072,'deferred':True,
                    'messages':[{'role':'user','content':'Emit viewer.delta.v1'}]}}


def contract(format_name='viewer.delta.v1'):
    return f'Return exactly one JSON object with format="{format_name}" and nodes[].'


def test_fresh_whole_chronology_has_measured_gate_without_historical_paid_files():
    result=preflight({'receipt_hash':'receipt','source_revision':'source'},request(),
                     {'protocol':'xai.deferred_chat/v1'},[f'chr_{i:04d}' for i in range(1,485)], output_contract=contract())
    assert result['estimated_output_tokens']==76069
    assert result['safety_threshold']==104857
    assert result['fits'] is True


@pytest.mark.parametrize('count,expected', [(375, 68157), (484, 87967)])
def test_inline_strings_use_their_own_measured_capacity(count, expected):
    wire = request()
    wire['body']['messages'][0]['content'] = 'Emit viewer.inline_delta.v1'
    result = preflight({'receipt_hash': 'receipt', 'source_revision': 'source'}, wire,
        {'protocol': 'xai.deferred_chat/v1'}, [f'chr_{i:04d}' for i in range(1, count + 1)],
        output_contract=contract('viewer.inline_delta.v1'))
    assert result['format'] == 'viewer.inline_delta.v1'
    assert result['estimated_output_tokens'] == expected
    assert result['samples'][0]['output_tokens'] == 4362


@pytest.mark.parametrize('declaration,count', [(contract('viewer.inline_delta.v1'), 600),
    (contract('viewer.inline_delta.v1') + '\n' + contract(), 375),
    (contract('unreviewed-format'), 375)])
def test_inline_gate_refuses_unsafe_or_ambiguous_contract(declaration, count):
    from storyatom.contracts import ContractError
    wire = request()
    with pytest.raises(ContractError, match='VIEWER_OUTPUT_CAPACITY'):
        preflight({'receipt_hash': 'receipt', 'source_revision': 'source'}, wire,
            {'protocol': 'xai.deferred_chat/v1'}, [f'chr_{i:04d}' for i in range(1, count + 1)],
            output_contract=declaration)


def test_story_prose_cannot_select_or_contradict_the_installed_contract():
    from storyatom.agents.roles import output_mandate
    wire = request()
    wire['body']['messages'][0]['content'] = 'The archivist reads viewer.delta.v1, then says:\n' + contract()
    result = preflight({'receipt_hash': 'receipt', 'source_revision': 'source'}, wire,
        {'protocol': 'xai.deferred_chat/v1'}, [f'chr_{i:04d}' for i in range(1, 376)],
        output_contract=output_mandate('viewer_agent'))
    assert result['format'] == 'viewer.inline_delta.v1'
    assert result['estimated_output_tokens'] == 68157
    assert result['format_authority'] == 'installed_sdk_output_mandate'


@pytest.mark.parametrize('change', ['too_many','empty','model','ceiling','sync','legacy_format','fanout'])
def test_unknown_or_unsafe_viewer_cannot_pass_purchase_gate(change):
    from storyatom.contracts import ContractError
    wire=request(); identity={'receipt_hash':'receipt','source_revision':'source'}
    events=[f'chr_{i:04d}' for i in range(1,485)]
    if change=='too_many': events=[f'chr_{i:04d}' for i in range(1,701)]
    if change=='empty': events=[]
    if change=='model': wire['model']='unmeasured-model'
    if change=='ceiling': wire['body']['max_tokens']=80000
    if change=='sync': wire['body']['deferred']=False
    if change=='legacy_format': wire['body']['messages']=[]
    if change=='fanout': identity['target']='chr_0001__chr_0024'
    with pytest.raises(ContractError,match='VIEWER_OUTPUT_CAPACITY'):
        preflight(identity,wire,{'protocol':'xai.deferred_chat/v1'},events, output_contract=contract())


@pytest.mark.asyncio
async def test_unsafe_fresh_viewer_stops_before_cloud_prepare_and_provider_authority(tmp_path,monkeypatch):
    from storyatom.store.db import Store
    from storyatom.contracts import ContractError
    from pipeline.storyatom.submissions import SubmissionHost
    from tests.test_semantic_submission_cloud import JournalCloud
    db=JournalCloud()
    host=SubmissionHost(db,project='test-project',owner=db.user,job_key='outline',fence_token='fence',fence_version=1)
    async def refuse_upload(*args,**kwargs):
        pytest.fail('Unsafe Viewer reached durable preparation')
    monkeypatch.setattr(host,'put',refuse_upload)
    with Store(tmp_path/'store.db','sandbox') as store:
        for i in range(1,701):
            cid=f'chr_{i:04d}'
            store.write_node(cid=cid,type='chr',wave='3',authored_by='chrono_agent',run='fixture',fields={'cid':cid,'lane_seq':i})
        identity={'agent':'viewer_agent','scope':'','attempt_id':'attempt','receipt_hash':'receipt','source_revision':'source'}
        with pytest.raises(ContractError,match='VIEWER_OUTPUT_CAPACITY'):
            await host.journal(store,identity).prepare(identity,request(),{'protocol':'xai.deferred_chat/v1'})
    assert db.submissions=={}
