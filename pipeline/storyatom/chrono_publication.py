"""Fenced, provider-free publication of Orchid's exact paid Chrono delivery."""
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
from pipeline.storyatom.chrono_publication_sdk import SDK
from pipeline.storyatom.orchid_source_repair import PROJECT, OWNER, BASE, SOURCE, PATHS as SOURCE_PATHS, INPUTS as SOURCE_INPUTS, artifact_type
from pipeline.storyatom.source_repair import claim_operator, pointer, read_asset, repair_byte_limit, repair_content, require, temporary_scratch

CHECKPOINT_SHA = 'c0959485d77c5a8401c794082ab755e4dad080811d9ef31df2923aef82236396'
RESPONSE_SHA = '9f004789cc9fd8516dab9c08c113e54f82fdcb4475123c92ec22417db786831a'
HISTORY_SHA = '82606210c270981ea41215844479b36687db8376841d2f72592d7b4e3710b26e'
SOURCE_RECEIPT = '5b559b0a-8011-4e49-8bd1-cb7b9e9ab346'
PATHS = SOURCE_PATHS[:2]
INPUTS = SOURCE_PATHS[2:] + SOURCE_INPUTS + [BASE+'/agents/wave_3/chrono_agent/main.'+name+'.json' for name in ('output','usage')]


async def snapshot(client, root):
    rows = await client.list_project_assets(PROJECT)
    index = {row['logical_path']: row for row in rows}
    require(len(index) == len(rows), 'Ambiguous cloud pointers')
    selected = [index[path] for path in PATHS+INPUTS]
    project = path_for_io(root/PROJECT, force=True)
    for row in selected:
        target = project/row['logical_path']
        require(target.resolve().is_relative_to(project.resolve()), 'Artifact path escaped scratch')
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(await read_asset(client, row))
    receipts = await client.select_rows('morpheuswire_source_repairs', filters={'id': 'eq.'+SOURCE_RECEIPT})
    require(len(receipts) == 1 and receipts[0]['project_id'] == PROJECT and receipts[0]['owner_user_id'] == OWNER,
            'Exact source reconciliation receipt required')
    after = {row['logical_path']: row for row in receipts[0]['after_assets']}
    for path in SOURCE_PATHS[2:]:
        require(pointer(index[path]) == {key: after[path][key] for key in pointer(index[path])}, 'Reconciled source pointer changed')
    authority = require_checkpoint_source_authority(project, project/BASE,
        [project/'source_files'/SOURCE, project/'source_files/pitch.md'])
    require(authority['canonical_documents'] == ['source_files/'+SOURCE] and authority['authoritative_row_count'] == 1382,
            'Canonical source authority changed')
    return project, selected[:2], selected[2:]


async def sdk(project, mode, publication_id, authority):
    require(story_atom_installed_ref() == STORY_ATOM_PINNED_REF, 'Published vendor pin mismatch')
    env = {k: v for k, v in os.environ.items() if k in {'PATH','SYSTEMROOT','WINDIR','TEMP','TMP'}}
    env['PYTHONUTF8'] = '1'
    proc = await asyncio.create_subprocess_exec(sys.executable, '-c', SDK, cwd=str(vendors_root()/'story_atom'),
        env=env, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    try:
        out, error = await asyncio.wait_for(proc.communicate(canonical({'sandbox_path': str(project/BASE),
            'mode': mode, 'publication_id': publication_id, 'authority_proof': authority,
            'history_sha256': HISTORY_SHA, 'response_sha256': RESPONSE_SHA})), 120)
    finally:
        if proc.returncode is None:
            proc.kill(); await proc.wait()
    require(proc.returncode == 0, 'Saved response publication refused: '+error.decode(errors='replace')[-1000:])
    from pipeline.storyatom.authoring_checkpoint import preserved_chrono_frontier, OUTLINE_WAVES
    require(preserved_chrono_frontier(project/BASE, OUTLINE_WAVES, 'feature-length') == ('3.2','3.4','3.5'),
            'Published checkpoint would replay paid Dialogue or Chrono')
    return json.loads(out)


async def run_publication(client, *, publication_id, build_revision, apply=False):
    publication_id = str(UUID(publication_id))
    require(len(build_revision) == 40 and all(c in '0123456789abcdef' for c in build_revision), 'Immutable build revision required')
    if apply:
        from persistence.pipeline_jobs import service_build_revision
        require(service_build_revision() == build_revision[:12] and build_revision in
                [os.getenv(k, '').strip().lower() for k in ('MORPHEUSWIRE_BUILD_REVISION', 'RAILWAY_GIT_COMMIT_SHA', 'GIT_COMMIT_SHA', 'SOURCE_COMMIT')],
                'Publication must run on the exact deployed build')
    authority = {'checkpoint_sha256': CHECKPOINT_SHA, 'source_repair_receipt': SOURCE_RECEIPT,
                 'build_revision': build_revision, 'story_atom_pin': STORY_ATOM_PINNED_REF}
    cloud = CloudArtifacts(client, namespace='chrono-publication-'+publication_id)
    await cloud.authorize(PROJECT, OWNER)
    job = None
    lease = None
    payload = {}
    job_key, worker = 'source_extent_repair_'+publication_id, 'source-repair-'+publication_id

    async def heartbeat():
        if job:
            require(await client.update_pipeline_job_if_owned(project_id=PROJECT, job_key=job_key, worker_name=worker,
                project_fence_token=job['project_fence_token'], project_fence_version=job['project_fence_version'],
                status='running', payload=payload, message='Publishing preserved story repair'), 'Publication fence lost')

    async def put(value, role='manifest', mime='application/json'):
        await heartbeat()
        return (await cloud.put(project_id=PROJECT, user_id=OWNER, content=repair_content(value,role),
                                role=role, media_type=mime)).reference()

    async def keep_alive():
        while True:
            await asyncio.sleep(15)
            await heartbeat()

    async def verify(record):
        require(record['project_id'] == PROJECT and record['owner_user_id'] == OWNER, 'Publication owner mismatch')
        artifact, raw = await cloud.read(project_id=PROJECT, user_id=OWNER, artifact_id=record['proof_reference']['artifact_id'])
        require(artifact.reference() == record['proof_reference'], 'Publication proof identity changed')
        saved = json.loads(raw)
        require(saved['authority'] == authority and saved['publication_id'] == publication_id, 'Publication build or identity changed')
        with temporary_scratch('chrono-cold-') as scratch:
            project, rows, inputs = await snapshot(client, Path(scratch))
            require([pointer(r) for r in rows] == [{k: r[k] for k in pointer(rows[0])} for r in record['after_assets']], 'Published checkpoint advanced')
            require([pointer(r) for r in inputs] == record['source_inputs'], 'Publication input pointer changed')
            result = await sdk(project, 'verify', publication_id, authority)
            require(result == saved['store_proof'], 'Restored receipt differs from published proof')
        return result

    records = await client.select_rows('morpheuswire_chrono_publications', filters={'id': 'eq.'+publication_id})
    if records:
        result = await verify(records[0])
        prior_job = await client.get_pipeline_job(PROJECT, job_key)
        require(prior_job is not None, 'Publication job is missing')
        if apply and prior_job['status'] != 'complete':
            payload = prior_job['payload']
            require(payload['source_extent_repair']['proposal_reference'] == records[0]['proposal_reference'], 'Publication claim identity changed')
            job = await claim_operator(client, publication_id, payload, project_id=PROJECT, owner_user_id=OWNER)
            result = await verify(records[0])
            verify_ref = await put({'scratch_discarded': True, 'store_proof': result})
            require(await client.transition_pipeline_job_if_owned(project_id=PROJECT, job_key=job_key, worker_name=worker,
                project_fence_token=job['project_fence_token'], project_fence_version=job['project_fence_version'],
                status='complete', progress=100, payload=payload, message='Preserved chronology cold-restore verified',
                result={'verification_reference': verify_ref, 'proof_reference': records[0]['proof_reference']}), 'Verification fence lost')
        return {'status': 'verified_existing', 'verification': result}
    active = await client.select_rows('morpheuswire_pipeline_jobs', filters={'project_id': 'eq.'+PROJECT, 'status': 'in.(queued,running,cancel_requested)'})
    require(not [r for r in active if not (apply and r['job_key'] == job_key and r['status'] in ('queued', 'running'))],
            'Project has active work')
    try:
        with temporary_scratch('chrono-publication-') as scratch:
            project, rows, inputs = await snapshot(client, Path(scratch)/'review')
            require(rows[0]['checksum_sha256'] == CHECKPOINT_SHA, 'Exact reviewed checkpoint changed')
            result = await sdk(project, 'apply', publication_id, authority)
            proposal = {'format': 'ms.chrono_publication/v1', 'publication_id': publication_id, 'authority': authority,
                        'response_sha256': RESPONSE_SHA, 'before_assets': [pointer(r) for r in rows],
                        'source_inputs': [pointer(r) for r in inputs], 'store_proof': result}
            if not apply:
                return {'status': 'eligible', 'proposal': proposal, 'provider_submissions': 0}
            proposal_ref = await put(proposal)
            payload = {'worker_origin': worker, 'dispatch_revision': build_revision,
                       'chrono_response_publication': {'source_repair_receipt': SOURCE_RECEIPT, 'response_sha256': RESPONSE_SHA},
                       'source_extent_repair': {'repair_id': publication_id, 'proposal_reference': proposal_ref,
                                               'source_inputs': proposal['source_inputs']}}
            job = await claim_operator(client, publication_id, payload, project_id=PROJECT, owner_user_id=OWNER)
            await heartbeat()
            lease = asyncio.create_task(keep_alive())
            project, fresh, fresh_inputs = await snapshot(client, Path(scratch)/'fenced')
            require([pointer(r) for r in fresh+fresh_inputs] == [pointer(r) for r in rows+inputs], 'Cloud changed before fenced claim')
            result = await sdk(project, 'apply', publication_id, authority)
            require(result == proposal['store_proof'], 'Fenced candidate differs from reviewed publication')
            after = []
            for row in rows:
                role, mime = artifact_type(row['logical_path'])
                ref = await put((project/row['logical_path']).read_bytes(), role, mime)
                artifact, _ = await cloud.read(project_id=PROJECT, user_id=OWNER, artifact_id=ref['artifact_id'], maximum_bytes=repair_byte_limit(role))
                after.append({'asset_id': row['id'], 'logical_path': row['logical_path'], 'immutable_artifact_id': artifact.artifact_id,
                    'checksum_sha256': artifact.sha256, 'storage_bucket': artifact.bucket, 'storage_object_path': artifact.object_key,
                    'byte_size': artifact.byte_size, 'content_type': artifact.media_type})
            proof_ref = await put({'publication_id': publication_id, 'authority': authority, 'store_proof': result})
            await heartbeat()
            record = await client.rpc('morpheuswire_publish_chrono_response', {'p_repair_id': publication_id,
                'p_project_id': PROJECT, 'p_owner_user_id': OWNER, 'p_job_id': job['id'],
                'p_fence_token': job['project_fence_token'], 'p_fence_version': job['project_fence_version'],
                'p_before': proposal['before_assets'], 'p_after': after, 'p_proposal_reference': proposal_ref,
                'p_proof_reference': proof_ref, 'p_source_inputs': proposal['source_inputs']})
        result = await verify(record)
        verify_ref = await put({'scratch_discarded': True, 'store_proof': result})
        require(await client.transition_pipeline_job_if_owned(project_id=PROJECT, job_key=job_key, worker_name=worker,
            project_fence_token=job['project_fence_token'], project_fence_version=job['project_fence_version'],
            status='complete', progress=100, payload=payload, message='Preserved chronology published and cold-restored',
            result={'verification_reference': verify_ref, 'proof_reference': proof_ref}), 'Terminal publication fence lost')
        return {'status': 'complete', 'verification_reference': verify_ref, 'verification': result}
    except Exception:
        if job:
            with suppress(Exception):
                await client.transition_pipeline_job_if_owned(project_id=PROJECT, job_key=job_key, worker_name=worker,
                    project_fence_token=job['project_fence_token'], project_fence_version=job['project_fence_version'],
                    status='error', progress=0, payload=payload, message='Preserved publication requires receipt verification')
        raise
    finally:
        if lease:
            lease.cancel()
            with suppress(asyncio.CancelledError):
                await lease


async def require_verified_publication(client, project_id):
    """A pointer commit alone must never authorize downstream provider work."""
    if project_id != PROJECT:
        return  # The reviewed publication operation is explicitly Orchid-only.
    records = await client.select_rows('morpheuswire_chrono_publications', filters={'project_id': 'eq.'+project_id})
    for record in records:
        job = await client.get_pipeline_job(project_id, 'source_extent_repair_'+record['id'])
        require(job is not None and job['status'] == 'complete' and
                (job.get('result') or {}).get('verification_reference') and
                (job.get('result') or {}).get('proof_reference') == record['proof_reference'],
                'Cold verification of preserved chronology is required before downstream execution')
        current = {row['logical_path']: row for row in await client.list_project_assets(project_id)}
        for expected in record['source_inputs']:
            path = expected['logical_path']
            if path.endswith('/status.json') or '/agents/' in path:
                continue  # Execution output is not source or policy authority.
            require(path in current and pointer(current[path]) == expected,
                    'Published source or policy changed; automatic provider continuation is prohibited')
