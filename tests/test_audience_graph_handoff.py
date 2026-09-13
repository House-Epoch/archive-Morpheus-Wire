"""Versioned graph consumed after Storage hydration, with no Viewer artifact."""
import json
import pytest
from pipeline.production.artifacts import CloudArtifacts
from pipeline.storyatom.graph_handle import open_story_atom_graph
from pipeline.storyatom.v15_graph import story_atom_graph_read_scope, graph_from_store_nodes
from web.workspace_snapshot import build_workspace_snapshot
from tests.test_ms_cloud_artifacts import StorageDouble


def graph_fixture():
    return graph_from_store_nodes([
        {'cid':'syn_main','fields':{'premise':'A keeper discovers a sealed ledger.'}},
        {'cid':'cast_ren','fields':{'name':'Ren','role':'keeper'}},
        {'cid':'loc_quay','fields':{'name':'The quay'}},
        {'cid':'chr_0001','fields':{'line':'Ren discovers the ledger.','lane_seq':1}},
        {'cid':'arc_ren','fields':{'of':'cast_ren','body':'Ren chooses to reveal the debt.'}},
        {'cid':'scene_0001','fields':{'title':'The ledger at dawn','number':1,'events':['chr_0001']}},
    ])

@pytest.mark.asyncio
async def test_new_cloud_graph_opens_workspace_and_scene_data_without_viewer(tmp_path):
    db=StorageDouble()
    first=CloudArtifacts(db,namespace='audience-migration-proof')
    graph=graph_fixture()
    assert graph['graph_contract']=='storyatom.graph/v2'
    ref=await first.put(project_id='test-project',user_id=db.user,content=json.dumps(graph).encode(),media_type='application/json',role='graph')
    del graph,first
    replacement=CloudArtifacts(db,namespace='audience-migration-proof')
    _,raw=await replacement.read(project_id='test-project',user_id=db.user,artifact_id=ref.artifact_id)
    project=tmp_path/'new-worker'/'test-project'
    target=project/'story_atom'/'sw_test'/'graph'/'project_graph.json'
    target.parent.mkdir(parents=True)
    target.write_bytes(raw)
    with story_atom_graph_read_scope():
        handle=open_story_atom_graph(project)
        assert handle.ready
        assert handle.counts()['scenes']==1
        assert handle.scenes()
        assert 'ledger' in handle.script_markdown().lower()
        snapshot=build_workspace_snapshot('test-project',project)
    assert not snapshot.get('_incomplete')
    assert snapshot['project']['storySource']=='story_atom'
    assert snapshot['outlineSockets']
    assert snapshot['scriptText']
    assert 'authoring_incomplete@viewer_agent' not in json.dumps(snapshot)
