"""Discard all scratch and recover the exact request/response from cloud storage."""
import copy
import hashlib
import json
from pathlib import Path
import shutil

import pytest

from pipeline.storyatom.submissions import SubmissionHost
from tests.test_ms_cloud_artifacts import StorageDouble


class JournalCloud(StorageDouble):
    def __init__(self):
        super().__init__()
        self.submissions = {}
        self.validation_events = []
        self.fail_reference_once = False
        self.fail_evidence_once = False
        self.pointer = {'id':'checkpoint','project_id':'test-project','logical_path':'story_atom/sandbox/store.db',
                        'checksum_sha256':'a'*64,'storage_bucket':'project-assets','storage_object_path':'old'}

    async def select_rows(self,table,*,filters,columns=None):
        if table=='morpheuswire_semantic_submissions':
            row=self.submissions.get(filters['id'][3:])
            return [copy.deepcopy(row)] if row else []
        if table=='morpheuswire_project_assets' and 'logical_path' in filters:
            return ([copy.deepcopy(self.pointer)] if self.pointer is not None
                    and filters['logical_path'] == 'eq.'+self.pointer['logical_path'] else [])
        return await super().select_rows(table,filters=filters,columns=columns)

    async def rpc(self,name,args):
        if name=='morpheuswire_record_semantic_validation_evidence':
            if self.fail_evidence_once:
                self.fail_evidence_once=False
                raise RuntimeError('injected evidence journal failure')
            event={'id':args['p_evidence_id'],'submission_id':args['p_id'],
                   'event_type':args['p_event_type'],'evidence':copy.deepcopy(args['p_evidence'])}
            self.validation_events.append(event)
            return copy.deepcopy(event)
        if name=='morpheuswire_record_semantic_validation_envelope':
            if self.fail_reference_once:
                self.fail_reference_once=False
                raise RuntimeError('injected reference write failure')
            row=self.submissions[args['p_id']]
            ref=args['p_reference']
            asset=self.rows.get(ref['artifact_id'])
            assert asset and asset['metadata']['namespace']=='semantic-submissions'
            assert asset['metadata']['role']=='semantic-validation-envelope'
            assert asset['checksum_sha256']==ref['sha256']
            if row.get('semantic_validation_envelope_reference') is not None:
                if row['semantic_validation_envelope_reference'] != ref:
                    raise RuntimeError('semantic_validation_envelope_immutable')
            else:
                row['semantic_validation_envelope_reference']=copy.deepcopy(ref)
            return copy.deepcopy(row)
        assert name=='morpheuswire_semantic_submission'
        identity,operation,data=args['p_id'],args['p_operation'],args['p_data']
        row=self.submissions.get(identity)
        if operation=='prepare':
            if row:
                assert row['identity']==data['identity']
                assert row['request_reference']==data['request_reference']
            else:
                assert data['before']['checksum_sha256']==self.pointer['checksum_sha256']
                row={**copy.deepcopy(data),'id':identity,'version':0,'state':'prepared'}
                replacement=self.rows[data['checkpoint_reference']['artifact_id']]
                self.pointer.update({k:replacement[k] for k in ('checksum_sha256','storage_bucket','storage_object_path')})
        else:
            assert row['version']==args['p_version']
            row={**row,**data,'state':operation,'version':row['version']+1}
        self.submissions[identity]=row
        return copy.deepcopy(row)


@pytest.mark.asyncio
@pytest.mark.parametrize(('status','expected'), [('complete','complete'),('incomplete','incomplete'),('unparsed','unparsed')])
async def test_semantic_validation_envelope_points_to_canonical_journal_and_is_immutable(monkeypatch,status,expected):
    db=JournalCloud()
    host=SubmissionHost(db,project='test-project',owner=db.user,job_key='outline',fence_token='fence',fence_version=1)
    identity='semantic-attempt'
    request_ref={'artifact_id':'request','sha256':'a'*64,'media_type':'application/json','durable_uri':'supabase://bucket/request'}
    response_ref={'artifact_id':'response','sha256':'b'*64,'media_type':'application/octet-stream','durable_uri':'supabase://bucket/response'}
    db.submissions[identity]={'id':identity,'state':'response_received','version':4,
        'request_fingerprint':'a'*64,'request_reference':request_ref,'response_reference':response_ref}
    call={'status':status,'sequence':7,'receipt_hash':'receipt','blocking_problems':['shape issue']}

    await host.journal(None,{'attempt_id':identity}).complete(call)
    row=db.submissions[identity]
    reference=row['semantic_validation_envelope_reference']
    asset=db.rows[reference['artifact_id']]
    envelope=json.loads(await db.download_storage_object(asset['storage_bucket'],asset['storage_object_path']))
    assert envelope['scope']=='semantic_submission_journal_only'
    assert envelope['submission']=={'table':'morpheuswire_semantic_submissions','id':identity}
    assert envelope['outcome']==expected
    assert envelope['schema']=={'id':'storyatom.semantic-agent-output','version':'1'}
    assert envelope['validator']['id']=='storyatom.agents.runner.call_agent'
    assert envelope['validator']['version']==(Path(__file__).resolve().parents[1]/'vendors'/'STORY_ATOM_REF').read_text().strip()
    assert 'request' not in envelope and 'response' not in envelope
    assert row['request_fingerprint']=='a'*64 and row['request_reference']==request_ref
    assert row['response_reference']==response_ref
    if status=='complete':
        assert row['version']==6 and row['state']=='accepted'
    else:
        assert row['version']==4 and row['state']=='response_received'

    before=copy.deepcopy(reference)
    await host.record_semantic_validation_envelope(identity,before)
    changed=await host.put_semantic_validation_envelope(b'{"changed":true}')
    with pytest.raises(RuntimeError,match='immutable'):
        await host.record_semantic_validation_envelope(identity,changed)
    assert row['semantic_validation_envelope_reference']==before


@pytest.mark.asyncio
@pytest.mark.parametrize(('failure_phase','expected_phase'), [
    ('storage','storage_artifact_write'),('reference','journal_reference_write')])
async def test_envelope_write_failure_is_durably_recorded_and_original_flow_continues(failure_phase,expected_phase):
    db=JournalCloud()
    host=SubmissionHost(db,project='test-project',owner=db.user,job_key='outline',fence_token='fence',fence_version=1)
    identity='semantic-write-failure'
    db.submissions[identity]={'id':identity,'state':'response_received','version':4,
        'request_fingerprint':'a'*64,'request_reference':{'artifact_id':'r'},
        'response_reference':{'artifact_id':'s','sha256':'b'*64}}
    if failure_phase=='storage':
        async def failed_put(_content):
            raise OSError('injected storage failure')
        host.put_semantic_validation_envelope=failed_put
    else:
        db.fail_reference_once=True

    await host.journal(None,{'attempt_id':identity}).complete(
        {'status':'complete','sequence':7,'receipt_hash':'receipt','accepted_artifact':'graph-ref'})
    assert db.submissions[identity]['state']=='accepted'
    assert db.submissions[identity].get('semantic_validation_envelope_reference') is None
    assert [event['event_type'] for event in db.validation_events]==[
        'validation_result_observed','envelope_write_failed']
    assert db.validation_events[-1]['evidence']=={'phase':expected_phase,
        'error_type':'OSError' if failure_phase=='storage' else 'RuntimeError'}


@pytest.mark.asyncio
async def test_failure_to_record_validation_outcome_does_not_continue():
    db=JournalCloud()
    host=SubmissionHost(db,project='test-project',owner=db.user,job_key='outline',fence_token='fence',fence_version=1)
    identity='semantic-outcome-write-failure'
    db.submissions[identity]={'id':identity,'state':'response_received','version':4,
        'request_fingerprint':'a'*64,'request_reference':{'artifact_id':'r'},
        'response_reference':{'artifact_id':'s','sha256':'b'*64}}
    db.fail_evidence_once=True
    await host.journal(None,{'attempt_id':identity}).complete(
        {'status':'complete','sequence':7,'receipt_hash':'receipt','accepted_artifact':'graph-ref'})
    assert db.submissions[identity]['state']=='accepted'
    assert db.submissions[identity]['version']==6


@pytest.mark.asyncio
async def test_call_agent_exception_after_durable_response_is_recorded_then_reraised(monkeypatch,tmp_path):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'vendors/story_atom'))
    from storyatom.store.db import Store
    from storyatom.llm import submissions as sdk
    from pipeline.storyatom.hosted_cli import _install_call_agent_exception_observer

    db=JournalCloud()
    host=SubmissionHost(db,project='test-project',owner=db.user,job_key='outline',fence_token='fence',fence_version=1)
    sdk.configure_submission_journal(lambda *_:None)
    store=Store(tmp_path/'exception.db','sandbox')
    try:
        sequence=store.begin_authoring_call(run='run',agent='choreography_agent',wave='2.7',scope=None,
            target=None,receipt_hash='receipt',source_revision='source')
        attempt=store._conn.execute('select id from submission_intents where sequence=?',(sequence,)).fetchone()['id']
        db.submissions[attempt]={'id':attempt,'state':'response_received','version':2,
            'identity':{'sequence':str(sequence),'receipt_hash':'receipt'},
            'response_reference':{'artifact_id':'response','sha256':'b'*64}}
        class Runner:
            async def call_agent(self,**_kwargs):
                raise ValueError('injected semantic processing error')
        runner=Runner()
        _install_call_agent_exception_observer(runner,lambda:host)
        with pytest.raises(ValueError,match='injected semantic processing error'):
            await runner.call_agent(store=store,authoring_sequence=sequence)
        assert db.validation_events==[{
            'id':db.validation_events[0]['id'],'submission_id':attempt,
            'event_type':'call_agent_exception_after_response',
            'evidence':{'phase':'storyatom_call_agent','exception_type':'ValueError','sequence':str(sequence)}}]
    finally:
        sdk.configure_submission_journal(None)
        store.close()


@pytest.mark.asyncio
async def test_observer_failure_preserves_original_call_agent_exception(monkeypatch,tmp_path):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'vendors/story_atom'))
    from storyatom.store.db import Store
    from storyatom.llm import submissions as sdk
    from pipeline.storyatom.hosted_cli import _install_call_agent_exception_observer

    db=JournalCloud(); db.fail_evidence_once=True
    host=SubmissionHost(db,project='test-project',owner=db.user,job_key='outline',fence_token='fence',fence_version=1)
    sdk.configure_submission_journal(lambda *_:None)
    store=Store(tmp_path/'exception-evidence-fails.db','sandbox')
    try:
        sequence=store.begin_authoring_call(run='run',agent='choreography_agent',wave='2.7',scope=None,
            target=None,receipt_hash='receipt',source_revision='source')
        attempt=store._conn.execute('select id from submission_intents where sequence=?',(sequence,)).fetchone()['id']
        db.submissions[attempt]={'id':attempt,'state':'response_received','version':2,
            'identity':{'sequence':str(sequence),'receipt_hash':'receipt'},
            'response_reference':{'artifact_id':'response','sha256':'b'*64}}
        class Runner:
            async def call_agent(self,**_kwargs):
                raise ValueError('original semantic processing error')
        runner=Runner(); _install_call_agent_exception_observer(runner,lambda:host)
        with pytest.raises(ValueError,match='original semantic processing error'):
            await runner.call_agent(store=store,authoring_sequence=sequence)
        assert db.validation_events==[]
    finally:
        sdk.configure_submission_journal(None); store.close()


@pytest.mark.asyncio
@pytest.mark.parametrize(('status','baseline_state','instrumented_state'), [
    ('complete','accepted','accepted'),
    ('incomplete','response_received','response_received'),
    ('unparsed','response_received','response_received'),
])
async def test_validation_instrumentation_matches_baseline_lifecycle(status,baseline_state,instrumented_state):
    async def execute(instrumented):
        db=JournalCloud()
        host=SubmissionHost(db,project='test-project',owner=db.user,job_key='outline',fence_token='fence',fence_version=1)
        identity='same-semantic-attempt'
        db.submissions[identity]={'id':identity,'state':'response_received','version':4,
            'request_fingerprint':'a'*64,'request_reference':{'artifact_id':'r'},
            'response_reference':{'artifact_id':'s','sha256':'b'*64}}
        if not instrumented:
            # Model the pre-instrumentation completion behavior: only existing
            # lifecycle transitions run; all evidence work is skipped.
            async def baseline_complete(call):
                row=db.submissions[identity]
                if call['status']!='complete':
                    return
                row.update(state='accepted',version=row['version']+2,
                           receipt_hash=call['receipt_hash'],accepted_artifact=call.get('accepted_artifact'))
            journal=host.journal(None,{'attempt_id':identity})
            journal.complete=baseline_complete
            await journal.complete({'status':status,'sequence':7,'receipt_hash':'receipt','accepted_artifact':'graph-ref'})
        else:
            await host.journal(None,{'attempt_id':identity}).complete(
                {'status':status,'sequence':7,'receipt_hash':'receipt','accepted_artifact':'graph-ref'})
        row=db.submissions[identity]
        return row['state'],row['version']
    baseline=await execute(False)
    instrumented=await execute(True)
    assert baseline==(baseline_state, 6 if baseline_state=='accepted' else 4)
    assert instrumented==(instrumented_state, baseline[1])


def test_semantic_validation_envelope_requires_explicit_contract_and_known_outcome():
    from pipeline.storyatom.submissions import _semantic_validation_envelope
    row={'id':'semantic-attempt','request_fingerprint':'a'*64,'request_reference':{'artifact_id':'r'},
         'response_reference':{'artifact_id':'s','sha256':'b'*64}}
    with pytest.raises(ValueError,match='Explicit semantic schema'):
        _semantic_validation_envelope(row,{'status':'complete'}, {})
    contract={'schema_id':'schema','schema_version':'1','validator_id':'validator','validator_version':'1'}
    with pytest.raises(ValueError,match='Known semantic validation'):
        _semantic_validation_envelope(row,{'status':'guessed'},contract)


@pytest.mark.asyncio
async def test_checkpoint_intent_and_raw_response_survive_scratch_deletion(monkeypatch,tmp_path):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'vendors/story_atom'))
    from storyatom.store.db import Store
    from storyatom.llm import submissions as sdk
    db=JournalCloud()
    def host():
        return SubmissionHost(db,project='test-project',owner=db.user,job_key='outline',fence_token='fence',fence_version=1)
    first=host()
    sdk.configure_submission_journal(first.journal)
    try:
        scratch=tmp_path/'original';scratch.mkdir()
        store=Store(scratch/'store.db','sandbox')
        store.write_node(cid='chr_0001',type='chr',wave='3',authored_by='chrono_agent',run='fixture',
                         fields={'cid':'chr_0001','lane_seq':1})
        args=dict(run='run',agent='viewer_agent',wave='3.5',scope=None,target=None,receipt_hash='receipt',source_revision='source')
        seq=store.begin_authoring_call(**args)
        call=dict(store._conn.execute('select * from authoring_calls where sequence=?',(seq,)).fetchone())
        intent=store._conn.execute('select id from submission_intents where sequence=?',(seq,)).fetchone()['id']
        identity={k:call[k] for k in ('project','sequence','run','agent','wave','scope','target','receipt_hash','source_revision','dependency_revision')}
        identity['attempt_id']=intent
        request=dict(url='https://provider.test',body={'messages':[{'role':'system','content':'viewer.delta.v1'}],
                     'model':'grok-4.3','max_tokens':131072,'deferred':True},provider='xai',model='grok-4.3',
                     conversation_id='sandbox',request_fingerprint='b'*64)
        journal=first.journal(store,identity)
        row=await journal.prepare(identity,request,sdk.capability('xai'))
        manifest_reference=row['request_reference']
        manifest_asset=db.rows[manifest_reference['artifact_id']]
        manifest=json.loads(await db.download_storage_object(manifest_asset['storage_bucket'],manifest_asset['storage_object_path']))
        assert manifest['capacity_preflight']['expected_events']==1
        assert manifest['capacity_preflight']['request_fingerprint']==request['request_fingerprint']
        row=await journal.transition(row,'submission_started',{})
        row=await journal.transition(row,'provider_acknowledged',{'provider_request_id':'request-1'})
        raw=b'{"id":"paid-response", "choices": []}'
        await journal.receive(row,raw,None)
        store.close()
        shutil.rmtree(scratch)
        del store,first,journal
        # A replacement host reads only Storage and durable rows. No prior
        # directory or Python journal object participates in recovery.
        replacement=host()
        body=await db.download_storage_object(db.pointer['storage_bucket'],db.pointer['storage_object_path'])
        assert hashlib.sha256(body).hexdigest()==db.pointer['checksum_sha256']
        fresh=tmp_path/'replacement';fresh.mkdir();(fresh/'store.db').write_bytes(body)
        store=Store(fresh/'store.db','sandbox')
        sdk.configure_submission_journal(replacement.journal)
        assert store.begin_authoring_call(**{**args,'run':'new-worker'})==seq
        assert dict(store._conn.execute('select * from authoring_calls where sequence=?',(seq,)).fetchone())==call
        restored=replacement.journal(store,identity)
        from pipeline.storyatom import viewer_capacity
        monkeypatch.setattr(viewer_capacity,'preflight',lambda *_:pytest.fail('Paid retrieval re-ran purchase capacity'))
        state=await restored.prepare(identity,request,sdk.capability('xai'))
        assert state['state']=='response_received'
        assert await restored.response(state)==raw
        assert len(db.submissions)==1
        assert store._conn.execute('select count(*) from authoring_calls').fetchone()[0]==1
        store.close()
    finally:
        sdk.configure_submission_journal(None)


def test_legacy_unknown_cannot_receive_a_new_intent(monkeypatch,tmp_path):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'vendors/story_atom'))
    from storyatom.store.db import Store
    from storyatom.llm import submissions as sdk
    from storyatom.contracts import ContractError
    store=Store(tmp_path/'legacy.db','sandbox')
    args=dict(run='legacy',agent='viewer_agent',wave='3.5',scope=None,target=None,receipt_hash='receipt',source_revision='source')
    seq=store.begin_authoring_call(**args)
    before=tuple(store._conn.execute('select * from authoring_calls where sequence=?',(seq,)).fetchone())
    sdk.configure_submission_journal(lambda *_:pytest.fail('Legacy request reached provider journal'))
    try:
        with pytest.raises(ContractError,match='SEMANTIC_OUTCOME_UNKNOWN'):
            store.begin_authoring_call(**args)
        assert tuple(store._conn.execute('select * from authoring_calls where sequence=?',(seq,)).fetchone())==before
        assert store._conn.execute('select count(*) from submission_intents').fetchone()[0]==0
    finally:
        sdk.configure_submission_journal(None)
        store.close()


@pytest.mark.asyncio
async def test_prepare_publishes_initial_cloud_store_pointer(monkeypatch, tmp_path):
    """First paid prepare causally publishes and proves store.db authority."""
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'vendors/story_atom'))
    from storyatom.store.db import Store
    from storyatom.llm import submissions as sdk

    class MissingPointer(JournalCloud):
        def __init__(self):
            super().__init__()
            self.pointer = None
            self.lookups = []

        async def select_rows(self, table, *, filters, columns=None):
            if table == 'morpheuswire_project_assets' and 'logical_path' in filters:
                self.lookups.append(filters['logical_path'])
            return await super().select_rows(table, filters=filters, columns=columns)

        async def ensure_asset_synced(self, project_dir, logical, *, local_path, **_kwargs):
            raw = local_path.read_bytes()
            self.pointer = {'id': 'initial-checkpoint', 'project_id': project_dir.name,
                'logical_path': logical, 'checksum_sha256': hashlib.sha256(raw).hexdigest(),
                'storage_bucket': 'project-assets', 'storage_object_path': 'initial/store.db'}
            self.objects['project-assets/initial/store.db'] = raw
            return copy.deepcopy(self.pointer)

    db = MissingPointer()
    project_dir = tmp_path/'test-project'
    project_dir.mkdir()
    host = SubmissionHost(db, project='test-project', owner=db.user, job_key='outline',
                          fence_token='fence', fence_version=1, project_dir=project_dir)
    sdk.configure_submission_journal(host.journal)
    try:
        scratch = tmp_path / 'authoring'
        scratch.mkdir()
        store = Store(scratch / 'store.db', 'sandbox')
        args = dict(run='run', agent='chrono_agent', wave='3', scope=None, target=None, receipt_hash='receipt', source_revision='source')
        seq = store.begin_authoring_call(**args)
        call = dict(store._conn.execute('select * from authoring_calls where sequence=?', (seq,)).fetchone())
        intent = store._conn.execute('select id from submission_intents where sequence=?', (seq,)).fetchone()['id']
        identity = {k: call[k] for k in ('project', 'sequence', 'run', 'agent', 'wave', 'scope', 'target', 'receipt_hash', 'source_revision', 'dependency_revision')}
        identity['attempt_id'] = intent
        request = dict(url='https://provider.test', body={'messages': []}, provider='xai', model='grok-4.3',
                       conversation_id='sandbox', request_fingerprint='c' * 64)
        row = await host.journal(store, identity).prepare(identity, request, sdk.capability('xai'))
        assert row['state'] == 'prepared'
        assert db.pointer['logical_path'] == 'story_atom/sandbox/store.db'
        assert db.lookups == ['eq.story_atom/sandbox/store.db'] * 2
        assert hashlib.sha256(db.objects['project-assets/initial/store.db']).hexdigest() == db.pointer['checksum_sha256']
        store.close()
    finally:
        sdk.configure_submission_journal(None)
