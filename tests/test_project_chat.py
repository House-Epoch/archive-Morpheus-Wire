"""Real project persistence/MCP/locks; injected CLI replies are offline fixtures."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from contracts.local_story_atom import LocalStoryAtom
from pipeline.llm import project_chat as chat
from mcp.project_chat_server import dispatch, handle, tool_list


@pytest.fixture
def project(tmp_path):
    (tmp_path / 'project.json').write_text('{"name":"Test fixture"}')
    LocalStoryAtom(tmp_path)
    return tmp_path


def test_stdio_mcp_initialization_and_native_write_readback(project):
    requests = [{'jsonrpc':'2.0','id':1,'method':'initialize','params':{}},
                {'jsonrpc':'2.0','method':'notifications/initialized'},
                {'jsonrpc':'2.0','id':2,'method':'tools/call','params':{'name':'story_atom_start',
                    'arguments':{'name':'Fixture', 'text':'Mara carries a lantern.', 'expectedRevision':0}}},
                {'jsonrpc':'2.0','id':3,'method':'tools/call','params':{'name':'graph_export','arguments':{}}}]
    proc = subprocess.run([sys.executable, '-B', str(chat.REPO/'mcp/project_chat_server.py'), str(project)],
        input='\n'.join(json.dumps(r) for r in requests)+'\n', text=True, capture_output=True,
        timeout=30, creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    assert proc.returncode == 0, proc.stderr
    replies = [json.loads(line) for line in proc.stdout.splitlines()]
    assert len(replies) == 3 and replies[0]['result']['capabilities'] == {'tools':{}}
    assert not replies[1]['result'].get('isError')
    graph = json.loads(replies[2]['result']['content'][0]['text'])
    assert graph['revision'] > 0 and any(n['type']=='source' for n in graph['nodes'])
    assert LocalStoryAtom(project).store.read() == graph


def test_concurrent_chat_process_is_refused(project):
    with chat.turn_lock(project):
        code = 'from pipeline.llm.project_chat import turn_lock; from pathlib import Path; import sys\nwith turn_lock(Path(sys.argv[1])): print("WRONG")'
        p = subprocess.run([sys.executable,'-B','-c',code,str(project)],capture_output=True,text=True,
            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),timeout=10)
        assert p.returncode != 0 and 'active writer' in p.stderr and 'WRONG' not in p.stdout
    with chat.turn_lock(project):
        pass


def test_native_resume_pending_task_and_no_duplicate_open(project, monkeypatch):
    calls=[]
    def fixture(provider, prompt, **kw):
        calls.append(kw)
        if len(calls)==2:
            assert kw['session']['providerSessionId']=='fixture-native-thread'
            pending=chat.status(project)['tasks'][0]
            dispatch(project,'chat_task',{'action':'complete','task_id':pending['id'],'evidence':'Fixture readback recorded'})
        return {'text':'Offline fixture reply','exitCode':0,'model':'fixture-model','sessionId':'fixture-native-thread',
                'savedSession':{'id':'fixture-router','providerSessionId':'fixture-native-thread','history':[{'turnNumber':len(calls)}]}}
    monkeypatch.setattr(chat.cli_route_client,'call',fixture)
    assert chat.send(project,provider_id='codex',model='fixture-model',effort='low',text='First')['ok']
    chat.task(project,'add',text='Read fixture state')
    assert chat.open_project(project)['pickedUp']
    assert chat.load_state(project)['tasks'][0]['status']=='completed'
    assert not chat.open_project(project)['pickedUp']
    assert len(calls)==2 and len(chat.history(project))==4


def test_failure_preserves_task_and_interrupted_turn(project,monkeypatch):
    chat.task(project,'add',text='Durable fixture task')
    def fail(*a,**kw):raise RuntimeError('offline fixture interrupted')
    monkeypatch.setattr(chat.cli_route_client,'call',fail)
    result=chat.open_project(project,'codex','fixture-model','low')
    assert not result['ok']
    assert chat.load_state(project)['activeTurn']
    assert chat.status(project)['tasks'][0]['status']=='running'


def test_tool_path_confined_and_coordinator_lease_respected(project):
    svc=LocalStoryAtom(project)
    svc.store.grant_lease('held','pregraph',0)
    response=handle(project,{'id':1,'method':'tools/call','params':{'name':'story_atom_start',
        'arguments':{'name':'Fixture','text':'Mara.','expectedRevision':0}}})
    assert response['result']['isError'] and 'single-writer' in response['result']['content'][0]['text']
    svc.store.release_lease('held')
    with pytest.raises(Exception,match='escapes project root'):
        dispatch(project,'story_atom_start',{'name':'Fixture','source_path':'../outside.txt','expectedRevision':0})


def test_agent_has_no_approval_confirmation_tool(project):
    names={t['name'] for t in tool_list()}
    assert {'story_atom_skill','get_skill','prepare_provider_job','execute_provider_job'}<=names
    assert not names.intersection({'confirm','confirm_job','media_confirm'})
    response=handle(project,{'id':1,'method':'tools/call','params':{'name':'media_confirm','arguments':{}}})
    assert response['result']['isError']


def test_native_registration_disables_builtin_execution(project):
    args,native=chat.agent_config(project,'codex')
    assert native and 'features.shell_tool=false' in args and 'features.unified_exec=false' in args
    assert 'sandbox_mode="read-only"' in args and 'approval_policy="never"' in args
    assert any('project_chat_server.py' in a for a in args)
    assert 'mcp_servers.morpheus.required=true' in args


def test_copied_session_cannot_resume_another_project(project,tmp_path):
    state=chat.load_state(project);state['projectRoot']=str(tmp_path/'different-project');chat.save_state(project,state)
    with pytest.raises(chat.DirectorChatError,match='different project'):
        chat.load_state(project)


def test_fallback_replays_tool_exchanges_and_repairs_errors(project, monkeypatch):
    calls=[]
    replies=[{'tool':'unknown_fixture_tool','arguments':{}}, {'tool':'chat_status','arguments':{}}, {'reply':'Fixture completed'}]
    def fixture(provider,prompt,**kw):
        calls.append(prompt)
        return {'text':json.dumps(replies[len(calls)-1]),'exitCode':0,'savedSession':{'id':'fixture-no-native-id','history':[]}}
    monkeypatch.setattr(chat.cli_route_client,'call',fixture)
    result=chat.send(project,provider_id='agy',model='fixture-model',effort='low',text='Remember fixture original task')
    assert result['ok'] and len(calls)==3
    assert all('Remember fixture original task' in prompt for prompt in calls)
    assert 'unknown local chat tool' in calls[1] and 'unknown_fixture_tool' in calls[2]
    assert 'conversationId' in calls[2]


def test_torn_journal_remains_visible_and_does_not_hide_new_receipt(project):
    path=chat.folder(project)/'tools.jsonl';path.write_text('{"incomplete":')
    chat.journal(project,kind='fixture_receipt',result={'actual':'test fixture'})
    state=chat.status(project)
    assert state['journalWarnings'] and state['recentTools'][0]['kind']=='fixture_receipt'


def test_torn_unicode_transcript_tail_keeps_history_and_next_message(project):
    chat.record(project, 'user', 'Earlier fixture message')
    path = chat.folder(project) / 'transcript.jsonl'
    with path.open('ab') as handle:
        handle.write(b'{"content":"torn\xe2\x80')
    assert chat.history(project)[0]['content'] == 'Earlier fixture message'
    chat.record(project, 'activity', 'Recovered fixture message')
    assert [m['content'] for m in chat.history(project)] == ['Earlier fixture message', 'Recovered fixture message']


def test_directed_form_read_is_independent_of_pass_stage(project):
    start=dispatch(project,'story_atom_start',{'name':'Fixture','text':'Mara sees a dark sea.','expectedRevision':0})
    form=dispatch(project,'chat_graph_form',{'kind':'locations'})
    assert form['revision']==start['revision']
    assert 'time_point_0001' in form['form']['fields']['time_points']['options']
    changed=dispatch(project,'story_atom_change',{'project_id':start['project_id'],'expectedRevision':form['revision'],
        'forms':{'locations':[{'name':'Dark Sea','time_points':['time_point_0001']}]}})
    assert changed['written']==1
    assert dispatch(project,'story_atom_node',{'project_id':start['project_id'],'node':'location_dark_sea'})['node']['node']=='location_dark_sea'
