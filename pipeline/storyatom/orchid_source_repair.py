"""Explicit Orchid-only source reconciliation, fenced and published from cloud bytes.

The reviewed source identities and checkpoint are fixed here. This is an
operator repair, not a general text deduplicator or an authoring fallback.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import sys
from contextlib import suppress
from pathlib import Path
from uuid import UUID

from core.vendor_pins import STORY_ATOM_PINNED_REF, story_atom_installed_ref, vendors_root
from core.windows_path import path_for_io
from pipeline.production.artifacts import CloudArtifacts
from pipeline.production.board import canonical
from pipeline.source_authority import require_checkpoint_source_authority
from pipeline.storyatom.adapter import stage1_waves_for_config
from pipeline.storyatom.authoring_checkpoint import source_repair_frontier
from pipeline.storyatom.orchid_source_sdk import SDK
from pipeline.storyatom.source_repair import claim_operator, pointer, read_asset, repair_byte_limit, repair_content, require, temporary_scratch

PROJECT = 'orchid__fresh_director_v2__20260912_1789198112557_48wptyg0gy2nzfer91f8n7832a'
OWNER = '9835f239-5a5d-4797-a1b2-b3f8915e6e44'
BASE = 'story_atom/sw_lg_' + PROJECT
SOURCE = 'the_orchid_and_the_florist.md'
SOURCE_SHA = '9a1b7f434c4a41a6ca28785469033c8a8dece73dd8332bbb0f1c58d998dc9b5b'
PITCH_SHA = 'fa69fe832142085d676e81204d2da0eb89716897b6cfae5acb1ad03a6e886c84'
CHECKPOINT_SHA = '5d362ed018105fcc338c5dc12a89ccc4b8e329e73199dd8770e890718ccc7e1f'
PATHS = [BASE+'/'+name for name in ('store.db','graph/project_graph.json','intake/manifest.json','source/grid.json','source/grid.txt')]+['source_files/source_index.json','source_files/onboarding_config.json']
INPUTS = [BASE+'/status.json']+[BASE+'/intake/raw/'+name for name in (SOURCE,'pitch.md')]+['source_files/'+name for name in (SOURCE,'pitch.md')]


def artifact_type(path):
    if path.endswith('/store.db'): return 'checkpoint','application/vnd.sqlite3'
    if path.endswith('/graph/project_graph.json'): return 'graph','application/json'
    if path.endswith('/source/grid.txt'): return 'source','text/plain'
    return 'manifest','application/json'


async def snapshot(client, root):
    rows = await client.list_project_assets(PROJECT)
    index = {r['logical_path']:r for r in rows}
    require(len(index)==len(rows), 'Ambiguous cloud asset pointers')
    selected = [index[p] for p in PATHS+INPUTS]
    project = path_for_io(root/PROJECT, force=True)
    for row in selected:
        target = project/row['logical_path']
        require(target.resolve().is_relative_to(project.resolve()), 'Source path escaped scratch')
        target.parent.mkdir(parents=True,exist_ok=True)
        target.write_bytes(await read_asset(client,row))
    return project,selected[:7],selected[7:]


async def sdk(project, mode, repair_id, expected=None):
    require(story_atom_installed_ref()==STORY_ATOM_PINNED_REF, 'Published Story Atom pin required')
    env = {k:v for k,v in os.environ.items() if k in {'PATH','SYSTEMROOT','WINDIR','TEMP','TMP'}}
    env['PYTHONUTF8']='1'
    proc = await asyncio.create_subprocess_exec(sys.executable,'-c',SDK,cwd=str(vendors_root()/'story_atom'),
        env=env,stdin=asyncio.subprocess.PIPE,stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.PIPE)
    try:
        out,error = await asyncio.wait_for(proc.communicate(canonical({'sandbox_path':str(project/BASE),
            'mode':mode,'repair_id':repair_id,'source_sha256':SOURCE_SHA,'expected':expected})),120)
    finally:
        if proc.returncode is None:
            proc.kill(); await proc.wait()
    require(proc.returncode==0, 'Source reconciliation SDK rejected checkpoint: '+error.decode(errors='replace')[-1000:])
    return json.loads(out)


def reconcile_documents(project):
    original=(project/'source_files'/SOURCE).read_bytes()
    pitch=(project/'source_files/pitch.md').read_bytes()
    require(hashlib.sha256(original).hexdigest()==SOURCE_SHA and hashlib.sha256(pitch).hexdigest()==PITCH_SHA,
            'Reviewed source revisions changed')
    require(pitch[249:]==original, 'Exact reviewed derived-body relationship changed')
    for name,raw in ((SOURCE,original),('pitch.md',pitch)):
        require((project/BASE/'intake/raw'/name).read_bytes()==raw, 'Raw intake differs from source identity')
    index=json.loads((project/'source_files/source_index.json').read_text(encoding='utf-8'))
    docs=index['documents']
    require(set(docs)=={'source_911b33d84eee21ae','source_2ea3ecb43ef7686b'}, 'Source identities changed')
    for key,name,sha,authority in [('source_911b33d84eee21ae',SOURCE,SOURCE_SHA,'canonical'),
                                 ('source_2ea3ecb43ef7686b','pitch.md',PITCH_SHA,'derived')]:
        doc=docs[key]
        require(doc['sourcePath']=='source_files/'+name and doc['original_sha256']==sha
                and doc['normalized_sha256']==sha, 'Source identity no longer matches reviewed bytes')
        doc['authority']=authority
    config=json.loads((project/'source_files/onboarding_config.json').read_text(encoding='utf-8'))
    require(isinstance(config['normalizedSources'],list), 'Normalized source registry changed')
    for item in config['normalizedSources']:
        require(item['document_id'] in docs and item=={k:v for k,v in docs[item['document_id']].items() if k!='authority'},
                'Onboarding source registry differs from source index')
        item['authority']=docs[item['document_id']]['authority']
    require(len(config['normalizedSources'])==2, 'Exact two source inventory records required')
    manifest=json.loads((project/BASE/'intake/manifest.json').read_text(encoding='utf-8'))
    require(manifest['file_count']==2 and manifest['row_count']==2770, 'Reviewed intake manifest changed')
    files=[v for v in manifest['files'] if v['original_name']==SOURCE]
    require(len(files)==1 and files[0]['sha256']==SOURCE_SHA and files[0]['bytes']==len(original), 'Canonical intake identity changed')
    manifest.update(files=files,total_bytes=len(original),file_count=1,row_count=1382)
    for path,value in [('source_files/source_index.json',index),('source_files/onboarding_config.json',config),
                       (BASE+'/intake/manifest.json',manifest)]:
        (project/path).write_bytes(canonical(value))


def verify_authority(project):
    report=require_checkpoint_source_authority(project,project/BASE,[project/'source_files'/SOURCE,project/'source_files/pitch.md'])
    require(report['canonical_documents']==['source_files/'+SOURCE]
            and report['derived_documents']==['source_files/pitch.md'] and report['authoritative_row_count']==1382,
            'Restored source authority differs from reviewed reconciliation')
    frontier=source_repair_frontier(project/BASE,
        stage1_waves_for_config('feature-length',{'creativeFreedom':'strict','expandPrompt':False}),'feature-length')
    require(frontier==('3','3.2','3.4','3.5'), 'Recovery would replay an unapproved semantic frontier')
    return {'source_authority':report,'recovery_frontier':frontier}


async def run_repair(client, *, repair_id, apply=False):
    repair_id=str(UUID(repair_id))
    cloud=CloudArtifacts(client,namespace='orchid-source-authority-'+repair_id)
    await cloud.authorize(PROJECT,OWNER)
    job=None; lease=None; payload={}
    job_key='source_extent_repair_'+repair_id; worker='source-repair-'+repair_id

    async def heartbeat():
        if job:
            require(await client.update_pipeline_job_if_owned(project_id=PROJECT,job_key=job_key,worker_name=worker,
                status='running',project_fence_token=job['project_fence_token'],project_fence_version=job['project_fence_version'],
                payload=payload,message='Reconciling reviewed canonical source authority'), 'Source recovery fence lost')

    async def keep_alive():
        while True:
            await asyncio.sleep(15); await heartbeat()

    async def put(value,role='manifest',media_type='application/json'):
        await heartbeat()
        return (await cloud.put(project_id=PROJECT,user_id=OWNER,content=repair_content(value,role),role=role,media_type=media_type)).reference()

    async def verify(record):
        require(record['project_id']==PROJECT and record['owner_user_id']==OWNER, 'Receipt belongs to another project')
        _,raw=await cloud.read(project_id=PROJECT,user_id=OWNER,artifact_id=record['proof_reference']['artifact_id'])
        proof=json.loads(raw)
        require(proof['format']=='ms.orchid_source_authority_proof/v1' and proof['repair_id']==repair_id,
                'Exact reconciliation proof required')
        with temporary_scratch('orchid-source-cold-') as scratch:
            project,rows,inputs=await snapshot(client,Path(scratch))
            require([pointer(v) for v in rows]==[{k:v[k] for k in pointer(rows[0])} for v in record['after_assets']],
                    'Project advanced after reconciliation; do not replay')
            require([pointer(v) for v in inputs]==record['source_inputs'], 'Original source inputs changed')
            result=await sdk(project,'verify',repair_id,proof['history'])
            result.update(verify_authority(project))
        result['scratch_discarded']=True
        return result

    existing=await client.select_rows('morpheuswire_source_repairs',filters={'id':'eq.'+repair_id})
    if existing:
        record=existing[0]; result=await verify(record)
        previous=await client.get_pipeline_job(PROJECT,job_key)
        if apply and previous and previous['status']!='complete':
            payload=previous['payload']
            require(payload['source_extent_repair']['proposal_reference']==record['proposal_reference'], 'Published repair job identity changed')
            job=await claim_operator(client,repair_id,payload,project_id=PROJECT,owner_user_id=OWNER)
            result=await verify(record)
            require(await client.transition_pipeline_job_if_owned(project_id=PROJECT,job_key=job_key,worker_name=worker,
                project_fence_token=job['project_fence_token'],project_fence_version=job['project_fence_version'],
                status='complete',progress=100,payload=payload,message='Published source reconciliation verified',result=result), 'Terminal fence lost')
        return {'status':'verified_existing','verification':result,'proof_reference':record['proof_reference']}
    active=await client.select_rows('morpheuswire_pipeline_jobs',filters={'project_id':'eq.'+PROJECT,'status':'in.(queued,running,cancel_requested)'})
    require(not [r for r in active if not(apply and r['job_key']==job_key and r['status'] in ('queued','running'))], 'Project has active work')
    try:
        with temporary_scratch('orchid-source-review-') as scratch:
            project,rows,inputs=await snapshot(client,Path(scratch)/'review')
            require(rows[0]['checksum_sha256']==CHECKPOINT_SHA, 'Reviewed Orchid checkpoint changed')
            originals={p:(project/p).read_bytes() for p in PATHS}
            before=await sdk(project,'inspect',repair_id)
            reconcile_documents(project)
            proposal={'format':'ms.orchid_source_authority/v1','checkpoint_sha256':CHECKPOINT_SHA,'source_sha256':SOURCE_SHA,
                'retained_dialogue':[f'dlg_{i}' for i in range(8081,8091)],'history':before['history'],
                'before_assets':[pointer(v) for v in rows],'source_inputs':[pointer(v) for v in inputs]}
            if not apply: return {'status':'reviewed','proposal':proposal,'inspection':before}
            proposal_ref=await put(proposal)
            payload={'worker_origin':worker,'source_authority_repair':True,'source_extent_repair':{
                'repair_id':repair_id,'proposal_reference':proposal_ref,'source_inputs':proposal['source_inputs']}}
            job=await claim_operator(client,repair_id,payload,project_id=PROJECT,owner_user_id=OWNER)
            await heartbeat(); lease=asyncio.create_task(keep_alive())
            project,fresh,fresh_inputs=await snapshot(client,Path(scratch)/'fenced')
            require([pointer(v) for v in fresh+fresh_inputs]==[pointer(v) for v in rows+inputs], 'Cloud changed before fenced claim')
            reconcile_documents(project)
            result=await sdk(project,'apply',repair_id,before['history'])
            result.update(verify_authority(project))
            refs={'before':{},'after':{}}
            after=[]
            for row in rows:
                path=row['logical_path']; role,mime=artifact_type(path)
                refs['before'][path]=await put(originals[path],role,mime)
                ref=await put((project/path).read_bytes(),role,mime); refs['after'][path]=ref
                artifact,_=await cloud.read(project_id=PROJECT,user_id=OWNER,artifact_id=ref['artifact_id'],maximum_bytes=repair_byte_limit(role))
                after.append({'asset_id':row['id'],'logical_path':path,'immutable_artifact_id':artifact.artifact_id,
                    'checksum_sha256':artifact.sha256,'storage_bucket':artifact.bucket,'storage_object_path':artifact.object_key,
                    'byte_size':artifact.byte_size,'content_type':artifact.media_type})
            proof_ref=await put({'format':'ms.orchid_source_authority_proof/v1','repair_id':repair_id,'proposal':proposal,
                'project_id':PROJECT,'owner_user_id':OWNER,'history':before['history'],'references':refs,'verification':result})
            await heartbeat()
            record=await client.rpc('morpheuswire_publish_source_authority_repair',{'p_repair_id':repair_id,
                'p_project_id':PROJECT,'p_owner_user_id':OWNER,'p_job_id':job['id'],'p_fence_token':job['project_fence_token'],
                'p_fence_version':job['project_fence_version'],'p_before':proposal['before_assets'],'p_after':after,
                'p_proposal_reference':proposal_ref,'p_proof_reference':proof_ref,'p_source_inputs':proposal['source_inputs']})
        result=await verify(record)
        verify_ref=await put(result)
        require(await client.transition_pipeline_job_if_owned(project_id=PROJECT,job_key=job_key,worker_name=worker,
            project_fence_token=job['project_fence_token'],project_fence_version=job['project_fence_version'],status='complete',
            progress=100,payload=payload,message='Canonical source restored from cloud and verified',
            result={'verification_reference':verify_ref,'proof_reference':proof_ref}), 'Terminal source recovery fence lost')
        return {'status':'complete','verification':result,'verification_reference':verify_ref,'proof_reference':proof_ref}
    except Exception:
        if job:
            with suppress(Exception):
                await client.transition_pipeline_job_if_owned(project_id=PROJECT,job_key=job_key,worker_name=worker,
                    project_fence_token=job['project_fence_token'],project_fence_version=job['project_fence_version'],
                    status='error',progress=0,payload=payload,message='Source reconciliation requires durable receipt inspection')
        raise
    finally:
        if lease:
            lease.cancel()
            with suppress(asyncio.CancelledError): await lease
