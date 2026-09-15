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
