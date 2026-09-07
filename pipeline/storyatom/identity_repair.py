"""Fenced, explicit canonical-reference recovery through the Story Atom SDK.

This corrects an operator-reviewed historical ID, never guesses a replacement.
Source bytes, paid manifests, authoring-call history and completed media remain
unchanged. The existing source-repair RPC retains its legacy payload key.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from contextlib import suppress
from pathlib import Path
from uuid import UUID, NAMESPACE_URL, uuid5
import hashlib

from core.vendor_pins import STORY_ATOM_PINNED_REF, story_atom_installed_ref, vendors_root
from pipeline.directing.intent_authoring import _scratch_source
from pipeline.production.artifacts import CloudArtifacts
from pipeline.production.board import canonical, digest
from pipeline.storyatom.source_repair import (
    MAX_BYTES, claim_operator, hydrate_source, pointer, read_asset, require, temporary_scratch,
    repair_byte_limit, repair_content,
)


_SDK = r'''
import json,sys,hashlib
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path
from storyatom.store.db import Store
from storyatom.assistant import AssistantSDK
from storyatom.package.rehydrate import rehydrate_graph
from storyatom.package.handoff import current_authoring_revision
from storyatom.store.stale import mark_stale

def digest(v):
    return hashlib.sha256(json.dumps(v,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()).hexdigest()

r=json.load(sys.stdin)
with Store(Path(r['store']),r['sandbox']) as store:
    before=rehydrate_graph(store)
    missing,correct,label=r['missing'],r['correct'],r['label']
    assert missing.startswith(('cast_','xtr_','crd_')) and correct.startswith(('cast_','xtr_','crd_'))
    assert store.node(missing) is None, 'Missing ID is already declared'
    node=store.node(correct,scope=None)
    assert node is not None and label in (node.fields.get('name'),node.fields.get('label')), 'Exact canonical identity label required'
    changes=[]
    def replace(v):
        if isinstance(v,list): return [replace(x) for x in v]
        if isinstance(v,dict): return {k:replace(x) for k,x in v.items()}
        return correct if v==missing else v
    for n in store.nodes():
        fields=[]
        if n.authored_by in ('dialogue_agent','dialogue_extract_agent','speech_tags'):
            fields=['speaker','addressee']
        elif n.authored_by=='faction_agent': fields=['members']
        for field in fields:
            original=n.fields.get(field)
            updated=replace(original)
            if updated!=original:
                assert field not in n.locked, 'Locked identity requires a separate owner revision'
                if n.authored_by=='speech_tags':
                    parent=store.node(n.fields['parent'],scope=n.scope)
                    assert parent is not None and parent.fields.get(field)==original, 'Speech tag no longer matches its parent'
                changes.append({'cid':n.cid,'scope':n.scope,'field':field,'before':original,'after':updated,
                                'version':n.version,'owner':n.authored_by})
        unexplained=deepcopy(n.fields)
        for field in fields: unexplained.pop(field,None)
        assert missing not in json.dumps(unexplained), 'Missing identity occurs outside supported exact reference slots'
    assert changes, 'No supported invalid references remain'
    proposal={'format':'ms.canonical_body_repair/v1','actor':'machine:canonical_body_recovery',
              'missing_id':missing,'canonical_id':correct,'canonical_label':label,
              'graph_digest':digest(before),'changes':changes,
              'unfinished_authoring_calls':store.unfinished_authoring_calls()}
    if not r['apply']:
        print(json.dumps({'proposal':proposal,'graph':before}))
    else:
        assert proposal==r['proposal'], 'Reviewed checkpoint changed'
        sdk=AssistantSDK(store)
        audit=[]
        for change in changes:
            patch=sdk.edit(change['cid'],change['field'],change['after'],
                author='machine:canonical_body_recovery',scope=change['scope'])
            audit.append(asdict(patch))
        stale=[]
        for cid,scope in {(c['cid'],c['scope']) for c in changes}:
            stale.extend(mark_stale(store,cid,scope=scope,reason='Canonical identity binding corrected; content requires current-context review',run=r['repair_id']))
        assert store.unfinished_authoring_calls()==proposal['unfinished_authoring_calls'], 'Authoring history changed'
        after=rehydrate_graph(store)
        assert len(after['nodes'])==len(before['nodes']), 'Recovery must not mint or delete story nodes'
        print(json.dumps({'graph':after,'audit':audit,'stale':sorted(set(stale)),
                          'authoring_revision':current_authoring_revision(store)}))
'''


_PROP_SDK = r'''
import json,sys,hashlib
from dataclasses import asdict
from pathlib import Path
from storyatom.store.db import Store
from storyatom.package.rehydrate import rehydrate_graph
from storyatom.package.handoff import current_authoring_revision
def digest(v):
 return hashlib.sha256(json.dumps(v,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()).hexdigest()
r=json.load(sys.stdin)
with Store(Path(r['store']),r['sandbox']) as s:
 before=rehydrate_graph(s); original_nodes=[asdict(n) for n in s.nodes()]; d=r['declaration']; cid=r['correct']
 assert cid==r['missing'] and cid.startswith('prop_') and s.node(cid) is None
 assert d['name']==r['label'] and set(d)=={'name','description','source_quote'}
 fields={'cid':cid,'name':d['name'],'description':d['description'],'seen':True,
         'source_evidence':d['source_quote'],'modes':[]}
 proposal={'format':'ms.canonical_body_repair/v1','actor':'machine:source_prop_recovery',
  'missing_id':cid,'canonical_id':cid,'canonical_label':r['label'],'graph_digest':digest(before),
  'changes':[{'cid':cid,'operation':'declare_source_prop','fields':fields}],
  'unfinished_authoring_calls':s.unfinished_authoring_calls()}
 if not r['apply']: print(json.dumps({'proposal':proposal,'graph':before}))
 else:
  assert proposal==r['proposal'], 'Reviewed checkpoint changed'
  s.write_node(cid=cid,type='prop',wave='2',authored_by='machine:source_prop_recovery',
               run=r['repair_id'],fields=fields)
  after=rehydrate_graph(s)
  assert [asdict(n) for n in s.nodes() if n.cid!=cid]==original_nodes, 'Existing authored nodes changed'
  assert s.unfinished_authoring_calls()==proposal['unfinished_authoring_calls']
  print(json.dumps({'graph':after,'audit':[{'author':'machine:source_prop_recovery',
   'operation':'declare_source_prop','cid':cid,'source_quote':d['source_quote']}],
   'stale':[],'authoring_revision':current_authoring_revision(s)}))
'''


_REVIEW_SDK = r'''
import json,sys,hashlib
from dataclasses import asdict
from pathlib import Path
from storyatom.store.db import Store
from storyatom.package.rehydrate import rehydrate_graph
from storyatom.package.handoff import current_authoring_revision
def digest(v):
 return hashlib.sha256(json.dumps(v,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()).hexdigest()
r=json.load(sys.stdin)
with Store(Path(r['store']),r['sandbox']) as s:
 before=rehydrate_graph(s); reviews=r['stale_reviews']; changes=[]; selected=[]
 assert reviews and len({(v['cid'],v['scope']) for v in reviews})==len(reviews)
 for v in reviews:
  assert set(v)=={'cid','scope','snapshot_digest','repair_id','evidence'}
  n=s.node(v['cid'],scope=v['scope'])
  assert n and n.stale and digest(asdict(n))==v['snapshot_digest'], 'Reviewed stale snapshot changed'
  assert n.stale_reason.startswith('Canonical identity binding corrected;'), 'Unrelated staleness requires separate review'
  flags=[p for p in s.patches_for(n.cid) if p.kind=='stale']
  assert flags and flags[-1].run==v['repair_id'], 'Staleness belongs to another repair'
  assert v['evidence'].strip() and r['missing'] not in json.dumps(n.fields), 'Review evidence or canonical references invalid'
  changes.append({'cid':n.cid,'scope':n.scope,'snapshot':asdict(n),'review':v})
  selected.append(n)
 proposal={'format':'ms.canonical_body_repair/v1','actor':'machine:canonical_dependency_review',
  'missing_id':r['missing'],'canonical_id':r['correct'],'canonical_label':r['label'],
  'graph_digest':digest(before),'changes':changes,'unfinished_authoring_calls':s.unfinished_authoring_calls()}
 if not r['apply']: print(json.dumps({'proposal':proposal,'graph':before}))
 else:
  assert proposal==r['proposal'], 'Reviewed checkpoint changed'
  audit=[]
  for n,v in zip(selected,reviews):
   s.review_stale(n,author=proposal['actor'],run=r['repair_id'],evidence=v['evidence'])
   audit.append(asdict(s.patches_for(n.cid)[-1]))
  assert s.unfinished_authoring_calls()==proposal['unfinished_authoring_calls']
  print(json.dumps({'graph':rehydrate_graph(s),'audit':audit,
   'stale':[n.cid for n in s.nodes() if n.stale],'authoring_revision':current_authoring_revision(s)}))
'''


async def checkpoint_sdk(path, sandbox, *, missing, correct, label, apply=False, proposal=None, repair_id='', declaration=None, stale_reviews=None, dialogue_reviews=None):
    require(story_atom_installed_ref() == STORY_ATOM_PINNED_REF, 'Pinned Story Atom required')
    env = {key: value for key, value in os.environ.items() if key in {'PATH', 'SYSTEMROOT', 'WINDIR', 'TEMP', 'TMP'}}
    env['PYTHONUTF8'] = '1'
    require(sum(bool(v) for v in (declaration, stale_reviews, dialogue_reviews)) <= 1, 'Recovery operations must be separate')
    from pipeline.storyatom.dialogue_repair import DIALOGUE_SDK
    proc = await asyncio.create_subprocess_exec(sys.executable, '-c', DIALOGUE_SDK if dialogue_reviews else _REVIEW_SDK if stale_reviews else _PROP_SDK if declaration else _SDK,
        cwd=str(vendors_root()/'story_atom'), env=env, stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    try:
        out, error = await asyncio.wait_for(proc.communicate(canonical({
            'store':str(path), 'sandbox':sandbox, 'missing':missing, 'correct':correct,
            'label':label, 'apply':apply, 'proposal':proposal, 'repair_id':repair_id, 'declaration':declaration, 'stale_reviews':stale_reviews, 'dialogue_reviews':dialogue_reviews})), 60)
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
    require(proc.returncode == 0, 'Canonical recovery SDK rejected input: ' + error.decode(errors='replace')[-600:])
    return json.loads(out)


async def recover_identity(client, *, project_id, owner_user_id, repair_id, missing, correct, label, apply=False, declaration=None, stale_reviews=None, dialogue_reviews=None):
    repair_id = str(UUID(repair_id))
    cloud = CloudArtifacts(client, namespace='body-repair-'+repair_id)
    await cloud.authorize(project_id, owner_user_id)
    if stale_reviews:
        for prior_id in {str(UUID(v['repair_id'])) for v in stale_reviews}:
            receipts = await client.select_rows('morpheuswire_source_repairs', filters={'id':'eq.'+prior_id})
            require(len(receipts)==1 and receipts[0]['project_id']==project_id
                    and receipts[0]['owner_user_id']==owner_user_id, 'Original identity repair receipt required')
            # The fenced receipt, not the mutable workspace asset index, owns
            # this reference. Older tree syncs corrupted that index while the
            # original content-addressed object and receipt remained intact.
            ref = receipts[0]['proof_reference']
            namespace = 'body-repair-'+prior_id
            sha = ref['sha256']
            expected_id = str(uuid5(NAMESPACE_URL, f'ms:{project_id}:{namespace}:manifest:application/json:{sha}'))
            key = f'{project_id}/ms/{namespace}/manifest/{expected_id}/{sha}'
            require(ref['artifact_id']==expected_id and ref['media_type']=='application/json'
                    and ref['durable_uri']==f'supabase://{client.settings.asset_bucket}/{key}',
                    'Original receipt must name its exact content-addressed proof')
            raw = await client.download_storage_object(client.settings.asset_bucket, key)
            require(hashlib.sha256(raw).hexdigest()==sha, 'Original repair proof checksum mismatch')
            prior = json.loads(raw)
            require(prior['actor']=='machine:canonical_body_recovery'
                    and prior['proposal']['missing_id']==missing
                    and prior['proposal']['canonical_id']==correct
                    and prior['proposal']['canonical_label']==label, 'Dependency review must bind the original identity repair')
            require(all(v['cid'] in prior['stale'] for v in stale_reviews if v['repair_id']==prior_id),
                    'Reviewed dependency was not invalidated by that repair')
    existing = await client.select_rows('morpheuswire_source_repairs', filters={'id':'eq.'+repair_id})
    if existing:
        record = existing[0]
        require(record['project_id'] == project_id and record['owner_user_id'] == owner_user_id,
                'Repair receipt belongs to another owner or project')
        _, raw = await cloud.read(project_id=project_id, user_id=owner_user_id,
                                  artifact_id=record['proof_reference']['artifact_id'], maximum_bytes=MAX_BYTES)
        proof = json.loads(raw)
        require(proof['format'] == 'ms.canonical_body_repair_proof/v1'
                and proof['proposal']['missing_id'] == missing
                and proof['proposal']['canonical_id'] == correct
                and proof['proposal']['canonical_label'] == label,
                'Repair identity differs from its durable receipt')
        if stale_reviews:
            require([c.get('review') for c in proof['proposal']['changes']]==stale_reviews,
                    'Dependency reviews differ from the durable receipt')
        if dialogue_reviews:
            require(proof['actor']=='machine:dialogue_source_recovery'
                    and [c.get('review') for c in proof['proposal']['changes']]==dialogue_reviews,
                    'Dialogue reviews differ from the durable receipt')
        # Never apply the SDK edits a second time, even after a lost response.
        with temporary_scratch('body-repair-receipt-') as scratch:
            _, _, rows, _ = await hydrate_source(client, Path(scratch), project_id=project_id)
            for row, key in zip(rows, ('after_checkpoint', 'after_graph'), strict=True):
                artifact, _ = await cloud.read(project_id=project_id, user_id=owner_user_id,
                    artifact_id=proof['references'][key]['artifact_id'],
                    maximum_bytes=repair_byte_limit('checkpoint' if key == 'after_checkpoint' else 'graph'))
                require(row['checksum_sha256'] == artifact.sha256,
                        'Project advanced after repair; inspect the receipt without replaying changes')
        previous = await client.get_pipeline_job(project_id, 'source_extent_repair_' + repair_id)
        if apply and previous and previous['status'] != 'complete':
            payload = previous['payload']
            require(payload['source_extent_repair']['proposal_reference'] == record['proposal_reference'],
                    'Repair job no longer matches the durable receipt')
            job = await claim_operator(client, repair_id, payload, project_id=project_id, owner_user_id=owner_user_id)
            with temporary_scratch('body-repair-fenced-verify-') as scratch:
                _, _, current, _ = await hydrate_source(client, Path(scratch), project_id=project_id)
                require([pointer(row) for row in current] == [pointer(row) for row in rows],
                        'Published checkpoint changed before recovery claim')
            require(await client.transition_pipeline_job_if_owned(project_id=project_id,
                job_key='source_extent_repair_' + repair_id, worker_name='source-repair-' + repair_id,
                project_fence_token=job['project_fence_token'], project_fence_version=job['project_fence_version'],
                status='complete', progress=100, message='Published canonical repair verified after recovery',
                payload=payload, result={'repair_id':repair_id, 'proof_reference':record['proof_reference']}),
                'Repair verification lost its terminal fence')
        return {'status':'verified_existing', 'record':record, 'proof_reference':record['proof_reference'],
                'scratch_discarded':True}
    active = await client.select_rows('morpheuswire_pipeline_jobs', filters={
        'project_id':'eq.'+project_id,'status':'in.(queued,running,cancel_requested)'})
    require(not [row for row in active if not (apply
        and row['job_key'] == 'source_extent_repair_' + repair_id
        and row['status'] in {'queued', 'running'})], 'Project has active work')
    job = None
    lease_task = None
    payload = {}
    worker = 'source-repair-'+repair_id
    job_key = 'source_extent_repair_'+repair_id

    async def heartbeat():
        if job:
            require(await client.update_pipeline_job_if_owned(project_id=project_id,job_key=job_key,
                worker_name=worker,status='running',project_fence_token=job['project_fence_token'],
                project_fence_version=job['project_fence_version'],payload=payload,
                message='Recovering exact canonical character references'), 'Recovery lost execution fence')

    async def put(value, role='manifest', media_type='application/json'):
        await heartbeat()
        return (await cloud.put(project_id=project_id,user_id=owner_user_id,
            content=repair_content(value,role),role=role,media_type=media_type)).reference()

    async def keep_alive():
        while True:
            await asyncio.sleep(15)
            await heartbeat()

    async def snapshot(root):
        project,base,rows,inputs = await hydrate_source(client,root,project_id=project_id)
        _,grid,files = await asyncio.to_thread(_scratch_source,project,MAX_BYTES)
        require(any(label in item['text'] for item in files), 'Canonical label absent from original source')
        if declaration:
            require(set(declaration) == {'name', 'description', 'source_quote'}
                and declaration['name'] == label
                and declaration['description'] in declaration['source_quote']
                and any(declaration['source_quote'] in item['text'] for item in files),
                'Prop recovery requires exact original-source evidence, not invented description')
        original = (project/base/'store.db').read_bytes()
        result = await checkpoint_sdk(project/base/'store.db',base.name,missing=missing,correct=correct,label=label, declaration=declaration, stale_reviews=stale_reviews, dialogue_reviews=dialogue_reviews)
        return project,base,rows,inputs,original,result,{'grid':grid,'files':files}

    try:
        with temporary_scratch('body-repair-') as scratch:
            initial = await snapshot(Path(scratch)/'review')
            proposal = initial[5]['proposal']
            reviewed = [pointer(row) for row in initial[2]+initial[3]]
            if not apply:
                return {'proposal':proposal,'source_digest':digest(initial[6]),'before_assets':reviewed}
            proposal_ref = await put(proposal)
            payload = {'worker_origin':worker,'canonical_body_repair':True,'source_extent_repair':{
                'repair_id':repair_id,'proposal_reference':proposal_ref,'source_inputs':[pointer(row) for row in initial[3]]}}
            job = await claim_operator(client,repair_id,payload,project_id=project_id,owner_user_id=owner_user_id)
            await heartbeat()
            lease_task = asyncio.create_task(keep_alive())
            project,base,rows,inputs,original,fresh,source = await snapshot(Path(scratch)/'fenced')
            require(fresh['proposal']==proposal and reviewed==[pointer(row) for row in rows+inputs], 'Cloud checkpoint changed before claim')
            refs = {'before_checkpoint':await put(original,'checkpoint','application/vnd.sqlite3'),
                    'before_graph':await put(await read_asset(client,rows[1]),'graph'),
                    'before_store_projection':await put(fresh['graph'],'graph'),'source':await put(source,'source')}
            result = await checkpoint_sdk(project/base/'store.db',base.name,missing=missing,correct=correct,label=label,
                                           apply=True,proposal=proposal,repair_id=repair_id, declaration=declaration, stale_reviews=stale_reviews, dialogue_reviews=dialogue_reviews)
            refs['after_checkpoint'] = await put((project/base/'store.db').read_bytes(),'checkpoint','application/vnd.sqlite3')
            refs['after_graph'] = await put(result['graph'],'graph')
            proof_ref = await put({'format':'ms.canonical_body_repair_proof/v1','repair_id':repair_id,
                'project_id':project_id,'owner_user_id':owner_user_id,'actor':proposal['actor'],
                'proposal':proposal,'references':refs,'audit':result['audit'],'stale':result['stale'],
                'source_digest':digest(source),'authoring_revision':result['authoring_revision']})
            after = []
            for old,ref in zip(rows,[refs['after_checkpoint'],refs['after_graph']],strict=True):
                artifact,_ = await cloud.read(project_id=project_id,user_id=owner_user_id,artifact_id=ref['artifact_id'])
                after.append({'asset_id':old['id'],'logical_path':old['logical_path'],
                    'immutable_artifact_id':artifact.artifact_id,'checksum_sha256':artifact.sha256,
                    'storage_bucket':artifact.bucket,'storage_object_path':artifact.object_key,
                    'byte_size':artifact.byte_size,'content_type':artifact.media_type})
            await heartbeat()
            record = await client.rpc('morpheuswire_publish_source_repair',{'p_repair_id':repair_id,
                'p_project_id':project_id,'p_owner_user_id':owner_user_id,'p_job_id':job['id'],
                'p_fence_token':job['project_fence_token'],'p_fence_version':job['project_fence_version'],
                'p_before':[pointer(row) for row in rows],'p_after':after,'p_proposal_reference':proposal_ref,
                'p_proof_reference':proof_ref,'p_source_inputs':[pointer(row) for row in inputs]})
        # The applied filesystem is gone. Verify exact bytes through current cloud pointers.
        with temporary_scratch('body-repair-verify-') as scratch:
            _,_,restored,_ = await hydrate_source(client,Path(scratch),project_id=project_id)
            require([pointer(row) for row in restored]==[{key:value for key,value in row.items()
                if key in pointer(restored[0])} for row in after], 'Published checkpoint changed before rehydration')
        require(await client.transition_pipeline_job_if_owned(project_id=project_id,job_key=job_key,
            worker_name=worker,project_fence_token=job['project_fence_token'],project_fence_version=job['project_fence_version'],
            status='complete',progress=100,message='Canonical references recovered and cloud bytes verified',
            payload=payload,result={'repair_id':repair_id,'proof_reference':proof_ref,'scratch_discarded':True}), 'Recovery terminal fence lost')
        return {'status':'complete','record':record,'proof_reference':proof_ref,'scratch_discarded':True}
    except Exception:
        if job:
            with suppress(Exception):
                await client.transition_pipeline_job_if_owned(project_id=project_id,job_key=job_key,
                    worker_name=worker,project_fence_token=job['project_fence_token'],project_fence_version=job['project_fence_version'],
                    status='error',progress=0,message='Canonical recovery needs operator inspection of durable receipt',payload=payload)
        raise
    finally:
        if lease_task:
            lease_task.cancel()
            with suppress(asyncio.CancelledError):
                await lease_task
