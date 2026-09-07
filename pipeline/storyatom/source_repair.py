"""One approved Brass Key coordinate repair, applied by a fenced operator.

All durable inputs/receipts live in Supabase. The SDK owns proposal, apply,
projection and inspection; local paths are discarded hydrated scratch only.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import sys
import tempfile
from contextlib import suppress
from copy import deepcopy
from pathlib import Path, PurePosixPath
from uuid import UUID

from core.vendor_pins import (
    STORY_ATOM_PINNED_REF,
    story_atom_installed_ref,
    vendors_root,
)
from core.windows_path import path_for_io
from pipeline.directing.intent_authoring import _scratch_source
from pipeline.production.artifacts import CloudArtifacts
from pipeline.production.board import canonical, digest
from pipeline.storyatom.adapter import SubprocessStoryAtomEngine
from pipeline.storyatom.contracts import contract_call

PROJECT = 'the_brass_key__full_browser_proof_20260905_1788645570706_38p2xxajb4ye3cjwkbwetygvar'
OWNER = '9835f239-5a5d-4797-a1b2-b3f8915e6e44'
CHECKPOINT_SHA = 'a5554c4a0a7ca1c495e98fa5086309650c1affb9ce8ece000ce2c7ff4bc19aec'
SOURCE_SHA = 'a4d6f71b5eb47a1344f40f81a1535be407b419c9dc79df47515c6e4e859ca5d2'
GRAPH_DIGEST = '1c261e7be5c402ec72b9651a7743937bafa65d5fe889d0fa4e4b954d20b9bf40'
GRAPH_SHA = '85023ce1738603859816942c3ffb70a574992d4a04f8a66cb606c1c9bdac6cd6'
CHANGES = [('dlg_0001', [413, 413], [13, 13]), ('dlg_0002', [415, 416], [15, 16])]
MAX_BYTES = 32_000_000
MAX_CHECKPOINT_BYTES = 128_000_000


def repair_byte_limit(role: str) -> int:
    # SQLite contains historical versions and audit rows as well as current
    # story data. Its growth budget is distinct from a source/JSON document.
    return MAX_CHECKPOINT_BYTES if role == 'checkpoint' else MAX_BYTES


def repair_content(value, role: str) -> bytes:
    raw = value if isinstance(value, bytes) else canonical(value)
    require(0 < len(raw) <= repair_byte_limit(role), 'Repair artifact byte limit: ' + role)
    return raw

_INSPECT = '''
import json,sys
from dataclasses import asdict
from pathlib import Path
from storyatom.assistant import AssistantSDK
from storyatom.store.db import Store
from storyatom.package.handoff import current_authoring_revision
from storyatom.package.rehydrate import rehydrate_graph
request=json.load(sys.stdin)
with Store(Path(request['store']),request['sandbox']) as store:
    sdk=AssistantSDK(store)
    print(json.dumps({'graph':rehydrate_graph(store),'revision':current_authoring_revision(store),
        'impacts':{cid:[asdict(item) for item in sdk.impact(cid,scope=None)] for cid in request['targets']},
        'patches':[asdict(patch) for cid in request['targets'] for patch in store.patches_for(cid)]},default=str))
'''


def require(ok, message):
    if not ok:
        raise ValueError(message)


def temporary_scratch(prefix):
    # Give tempfile the extended Windows path from creation through cleanup;
    # otherwise its unprefixed rmtree cannot remove >260-character children.
    intended = Path(tempfile.gettempdir()).resolve()
    scratch = tempfile.TemporaryDirectory(prefix=prefix, dir=str(path_for_io(intended, force=True)))
    require(Path(scratch.name).resolve().is_relative_to(path_for_io(intended, force=True).resolve()),
        'Temporary source workspace escaped the intended directory')
    return scratch


async def inspect_store(path: Path, sandbox: str) -> dict:
    require(story_atom_installed_ref() == STORY_ATOM_PINNED_REF, 'Pinned Story Atom revision required')
    env = {key: value for key, value in os.environ.items() if key in {'PATH', 'SYSTEMROOT', 'WINDIR', 'TEMP', 'TMP'}}
    env['PYTHONUTF8'] = '1'
    proc = await asyncio.create_subprocess_exec(sys.executable, '-c', _INSPECT, cwd=str(vendors_root()/'story_atom'),
        env=env, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    try:
        out, _ = await asyncio.wait_for(proc.communicate(canonical({'store': str(path_for_io(path, force=True)),
            'sandbox': sandbox, 'targets': [row[0] for row in CHANGES]})), 60)
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
    require(proc.returncode == 0, 'Pinned source checkpoint inspection failed')
    return json.loads(out)


def pointer(row):
    return {key: row[key] for key in ('logical_path', 'checksum_sha256', 'storage_bucket', 'storage_object_path')} | {'asset_id': row['id']}


async def read_asset(client, row):
    role = 'checkpoint' if row.get('logical_path', '').endswith('/store.db') else 'manifest'
    require(0 < row['byte_size'] <= repair_byte_limit(role), 'Source checkpoint byte limit')
    raw = await client.download_storage_object(row['storage_bucket'], row['storage_object_path'])
    require(len(raw) == row['byte_size'] and hashlib.sha256(raw).hexdigest() == row['checksum_sha256'], 'Exact cloud asset bytes required')
    return raw


async def hydrate_source(client, root: Path, *, project_id: str = PROJECT):
    rows = await client.list_project_assets(project_id)
    stores = [row for row in rows if row['logical_path'].startswith('story_atom/') and row['logical_path'].endswith('/store.db')]
    require(len(stores) == 1, 'One exact canonical source checkpoint required')
    store = stores[0]
    base = PurePosixPath(store['logical_path']).parent
    require(re.fullmatch(r'story_atom/[A-Za-z0-9][A-Za-z0-9_.-]*', str(base)), 'Invalid canonical sandbox path')
    index = {row['logical_path']: row for row in rows}
    require(len(index) == len(rows), 'Ambiguous cloud source pointers')
    graph = index[str(base/'graph/project_graph.json')]
    selected = [store, graph, index[str(base/'intake/manifest.json')], index[str(base/'status.json')]]
    grids = [index[str(base/name)] for name in ('source/grid.json', 'source/source_grid.json') if str(base/name) in index]
    require(len(grids) == 1, 'One exact original source grid required')
    selected += grids
    manifest = json.loads(await read_asset(client, selected[2]))
    for item in manifest['files']:
        relative = safe_relative(item['sandbox_path'])
        require(not relative.is_absolute() and '..' not in relative.parts and relative.parts[:2] == ('intake', 'raw'), 'Original source path escaped intake')
        selected.append(index[str(base/relative)])
    project_dir = root/project_id
    for row in selected:
        relative = safe_relative(row['logical_path'])
        target = path_for_io(project_dir/relative, force=True)
        require(target.resolve().is_relative_to(path_for_io(project_dir, force=True).resolve()), 'Cloud source path escaped scratch')
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(await read_asset(client, row))
    return project_dir, base, [store, graph], selected[2:]


def safe_relative(value):
    require(isinstance(value, str) and value and not any(part in {'', '.', '..'} for part in value.split('/'))
        and '\\' not in value and ':' not in value, 'Cloud source path escaped scratch')
    relative = PurePosixPath(value)
    require(not relative.is_absolute(), 'Cloud source path escaped scratch')
    return relative


async def prepare_snapshot(client, root):
    project_dir, base, rows, source_rows = await hydrate_source(client, root)
    require(rows[0]['checksum_sha256'] == CHECKPOINT_SHA, 'Reviewed checkpoint changed; regenerate proposal before applying')
    require(rows[1]['checksum_sha256'] == GRAPH_SHA, 'Reviewed graph projection changed')
    # Store.open upgrades legacy SQLite schemas. Preserve actual downloaded
    # bytes before that owner operation; the copy is disposable execution.
    originals = {'checkpoint': path_for_io(project_dir/base/'store.db', force=True).read_bytes(),
        'graph': path_for_io(project_dir/base/'graph/project_graph.json', force=True).read_bytes()}
    _, grid, files = await asyncio.to_thread(_scratch_source, project_dir, MAX_BYTES)
    before = await inspect_store(project_dir/base/'store.db', base.name)
    graph = before['graph']
    proposal = (await contract_call({'operation': 'propose_dialogue_extent_repairs', 'context': {
        'projected_graph': graph, 'source_files': files, 'source_grid': grid,
        'targets': [{'cid': cid, 'scope': None} for cid, _, _ in CHANGES], 'expected_graph_digest': GRAPH_DIGEST}}))['result']
    validate_proposal(proposal, before)
    return project_dir, base, rows, source_rows, graph, grid, files, proposal, before, originals


def validate_proposal(proposal, before):
    require(proposal['status'] == 'proposed' and proposal['preconditions']['projected_graph_digest'] == GRAPH_DIGEST
        and proposal['preconditions']['source_sha256'] == SOURCE_SHA, 'Exact approved source and graph required')
    patches = proposal['patchset']['patches']
    require([(p['cid'], p['before'], p['after']) for p in patches] == CHANGES
        and all(p['scope'] is None and p['field'] == 'extent' for p in patches), 'Only the two approved extent corrections may apply')
    nodes = {(node['cid'], node.get('scope')): node for node in before['graph']['nodes']}
    for condition in proposal['preconditions']['nodes']:
        node = nodes[(condition['cid'], condition['scope'])]
        require(digest(node['fields']) == condition['fields_digest'] and digest(node.get('body', '')) == condition['body_digest']
            and node.get('version', 0) == condition['version'] and node.get('locked', []) == condition['locked'], 'Fresh store differs from the reviewed projected source')
    require(not any(item['verdict'] != 'unaffected' for rows in before['impacts'].values() for item in rows), 'Repair impact changed; original owners must review dependencies')


def validate_applied(before, after):
    require(before['revision'] == after['revision'], 'Coordinate correction changed compiled packages; owner rebuild required')
    nodes = {(node['cid'], node.get('scope')): node for node in before['graph']['nodes']}
    later = {(node['cid'], node.get('scope')): node for node in after['graph']['nodes']}
    require(set(nodes) == set(later) and before['graph']['edges'] == after['graph']['edges'], 'Repair changed canonical identities or edges')
    changes = {cid: (old, new) for cid, old, new in CHANGES}
    for identity, original in nodes.items():
        expected = deepcopy(original)
        if identity[0] in changes:
            require(identity[1] is None and expected['fields']['extent'] == changes[identity[0]][0], 'Wrong source scope or extent')
            expected['fields']['extent'] = changes[identity[0]][1]
            expected['locked'] = list(dict.fromkeys([*expected.get('locked', []), 'extent']))
        # Rehydrated prose is a mechanical display projection of these fields.
        for key in ('cid', 'scope', 'authored_by', 'run', 'version', 'fields', 'body', 'locked', 'stale', 'stale_reason'):
            require(expected.get(key) == later[identity].get(key), 'Repair changed an unapproved authored field or stale flag')
    old_ids = {row['id'] for row in before['patches']}
    audit = [row for row in after['patches'] if row['id'] not in old_ids]
    require(len(audit) == 4 and all(row['field'] == 'extent' and row['author'] == 'human:' + OWNER for row in audit)
        and sorted(row['kind'] for row in audit) == ['edit', 'edit', 'lock', 'lock'], 'Exact reversible edit and lock audit required')
    for cid, old, new in CHANGES:
        edits = [row for row in audit if row['node_cid'] == cid and row['kind'] == 'edit']
        locks = [row for row in audit if row['node_cid'] == cid and row['kind'] == 'lock']
        require(len(edits) == len(locks) == 1 and edits[0]['before'] == old and edits[0]['after'] == new,
            'Audit does not match both approved source corrections')
    return audit


def projection_delta(raw_graph, store_graph):
    """Audit the old serialized projection separately from authoritative edits."""
    original = json.loads(raw_graph)
    nodes = {(node['cid'], node.get('scope')): node for node in original['nodes']}
    later = {(node['cid'], node.get('scope')): node for node in store_graph['nodes']}
    return {'raw_graph_sha256': hashlib.sha256(raw_graph).hexdigest(), 'store_graph_digest': digest(store_graph),
        'top_level_fields': sorted(key for key in set(original) | set(store_graph)
            if key != 'nodes' and original.get(key) != store_graph.get(key)),
        'nodes': [{'cid': cid, 'scope': scope, 'fields': sorted(key for key in set(nodes.get((cid, scope), {})) | set(later.get((cid, scope), {}))
            if nodes.get((cid, scope), {}).get(key) != later.get((cid, scope), {}).get(key))}
            for cid, scope in sorted(set(nodes) | set(later), key=lambda pair: (pair[0], pair[1] or ''))
            if nodes.get((cid, scope)) != later.get((cid, scope))]}


async def verify_published(client, cloud, record):
    """Recover only from immutable cloud proof and a freshly hydrated store."""
    require(record['project_id'] == PROJECT and record['owner_user_id'] == OWNER, 'Repair identity belongs to another owner')

    async def exact(reference, role):
        artifact, raw = await cloud.read(project_id=PROJECT, user_id=OWNER,
            artifact_id=reference['artifact_id'], maximum_bytes=repair_byte_limit(role))
        require(artifact.reference() == reference and artifact.role == role, 'Exact repair evidence unavailable')
        return raw

    proof = json.loads(await exact(record['proof_reference'], 'manifest'))
    proposal = json.loads(await exact(record['proposal_reference'], 'manifest'))
    require(proof['format'] == 'ms.source_extent_repair_proof/v1' and proof['repair_id'] == record['id']
        and proof['project_id'] == PROJECT and proof['owner_user_id'] == OWNER and proof['proposal'] == proposal,
        'Published proof does not match this approved repair')
    before_raw = await exact(proof['references']['before_checkpoint'], 'checkpoint')
    require(hashlib.sha256(before_raw).hexdigest() == CHECKPOINT_SHA, 'Original checkpoint proof changed')
    original_graph = await exact(proof['references']['before_graph'], 'graph')
    require(hashlib.sha256(original_graph).hexdigest() == GRAPH_SHA, 'Original graph proof changed')
    original_source = json.loads(await exact(proof['references']['source'], 'source'))
    with temporary_scratch('ms-source-repair-verify-') as scratch:
        restored, base, rows, source_rows = await hydrate_source(client, Path(scratch))
        require([pointer(row) for row in rows] == [{key: item[key] for key in pointer(rows[0])} for item in record['after_assets']]
            and [pointer(row) for row in source_rows] == record['source_inputs'], 'Published repair is no longer the current source checkpoint')
        _, grid, files = await asyncio.to_thread(_scratch_source, restored, MAX_BYTES)
        require(original_source == {'files': files, 'grid': grid}, 'Rehydrated original source differs from the repair proof')
        previous_path = Path(scratch)/'before.db'
        previous_path.write_bytes(before_raw)
        before = await inspect_store(previous_path, base.name)
        validate_proposal(proposal, before)
        require(proof['projection_before'] == projection_delta(original_graph, before['graph']), 'Original graph projection audit changed')
        after = await inspect_store(restored/base/'store.db', base.name)
        require(digest(after['graph']) == hashlib.sha256(await exact(proof['references']['after_graph'], 'graph')).hexdigest(),
            'Rehydrated source differs from the published graph')
        audit = validate_applied(before, after)
        require(audit == proof['audit'], 'Restored source audit differs from the durable repair proof')
    return {'format': 'ms.source_extent_repair_verified/v1', 'repair_id': record['id'],
        'record': record, 'scratch_discarded': True, 'rehydrated': True,
        'package_revision': after['revision'], 'graph_digest': digest(after['graph'])}


async def claim_operator(client, repair_id, payload, *, project_id: str = PROJECT, owner_user_id: str = OWNER):
    """Explicit retries recover only this expired claim through the queue RPC."""
    job_key, worker = 'source_extent_repair_' + repair_id, 'source-repair-' + repair_id
    active = await client.select_rows('morpheuswire_pipeline_jobs', filters={'project_id': 'eq.' + project_id,
        'status': 'in.(queued,running,cancel_requested)'})
    require(not [row for row in active if row['job_key'] != job_key], 'Another project job is active')
    previous = await client.get_pipeline_job(project_id, job_key)
    if previous:
        require(previous['owner_user_id'] == owner_user_id and not previous.get('cancel_requested')
            and previous['status'] in {'queued', 'running', 'error'}
            and previous['payload']['source_extent_repair'] == payload['source_extent_repair'],
            'Repair job identity is in use or explicitly stopped')
        if previous['status'] == 'running':
            require(await client.rpc('morpheuswire_recover_source_repair_claim', {'p_repair_id': repair_id,
                'p_project_id': project_id, 'p_owner_user_id': owner_user_id, 'p_job_id': previous['id'],
                'p_observed_lease_token': previous['project_fence_token'],
                'p_observed_fence_version': previous['project_fence_version']}), 'Previous repair worker holds a live fence or was stopped')
            previous = await client.get_pipeline_job(project_id, job_key)
    if previous and previous['status'] == 'queued':
        queued = previous
    else:
        queued = await client.update_pipeline_job(project_id=project_id, job_key=job_key, status='queued', progress=0,
            message='Approved exact source coordinate repair', active_phase=0, target_phase=0, owner_user_id=owner_user_id,
            cancel_requested=False, payload=payload)
    candidate = await client.claim_pipeline_job(worker, worker_origin=worker,
        worker_revision=queued['payload']['dispatch_revision'])
    if not (candidate and candidate['job_key'] == job_key and candidate['owner_user_id'] == owner_user_id
            and candidate.get('project_fence_token') and candidate.get('project_fence_version')):
        # Never overwrite a concurrently claimed worker or clear a user Stop.
        with suppress(Exception):
            await client.update_rows('morpheuswire_pipeline_jobs', filters={'id': 'eq.' + queued['id'],
                'project_id': 'eq.' + project_id, 'status': 'eq.queued', 'worker_name': 'is.null'},
                payload={'status': 'error', 'message': 'Source repair claim unavailable; explicit operator retry required'})
        raise ValueError('Exact isolated repair claim unavailable')
    return candidate


async def run_repair(client, *, repair_id: str, apply: bool = False):
    repair_id = str(UUID(repair_id))
    cloud = CloudArtifacts(client, namespace='source-extent-repair-' + repair_id)
    await cloud.authorize(PROJECT, OWNER)
    job_key, worker = 'source_extent_repair_' + repair_id, 'source-repair-' + repair_id
    origin = worker
    existing = await client.select_rows('morpheuswire_source_repairs', filters={'id': 'eq.' + repair_id})
    if existing:
        record = existing[0]
        verification = await verify_published(client, cloud, record)
        previous_job = await client.get_pipeline_job(PROJECT, job_key)
        if apply and previous_job and previous_job.get('status') != 'complete':
            payload = previous_job['payload']
            require(payload['source_extent_repair'] == {'repair_id': repair_id,
                'proposal_reference': record['proposal_reference'], 'source_inputs': record['source_inputs']},
                'Published repair job no longer matches its immutable receipt')
            job = await claim_operator(client, repair_id, payload)
            # The read-only verification above may predate a reclaimed fence.
            # Re-read every byte and current pointer under this new claim.
            verification = await verify_published(client, cloud, record)
            reference = (await cloud.put(project_id=PROJECT, user_id=OWNER, content=canonical(verification),
                role='manifest', media_type='application/json')).reference()
            require(await client.transition_pipeline_job_if_owned(project_id=PROJECT, job_key=job_key, worker_name=worker,
                project_fence_token=job['project_fence_token'], project_fence_version=job['project_fence_version'],
                status='complete', progress=100, message='Published source repair recovered and cloud checkpoint verified',
                payload=payload, result={'verification_reference': reference}), 'Recovered repair lost its terminal fence')
            previous_job = {'status': 'complete'}
        return {'status': 'verified_existing', 'repair_id': repair_id, 'verification': verification,
            'job_status': previous_job.get('status') if previous_job else None,
            'terminal_reconciliation_required': bool(previous_job and previous_job.get('status') != 'complete')}
    active = await client.select_rows('morpheuswire_pipeline_jobs', filters={'project_id': 'eq.' + PROJECT,
        'status': 'in.(queued,running,cancel_requested)'})
    require(not [row for row in active if not (row['job_key'] == job_key and row['status'] in {'queued', 'running'} and apply)],
        'Stop or finish other project work before source repair')
    job, lease_task, refs, payload = None, None, {}, {}

    async def heartbeat():
        if job is None:
            return
        require(await client.update_pipeline_job_if_owned(project_id=PROJECT, job_key=job_key, worker_name=worker,
            status='running', project_fence_token=job['project_fence_token'], project_fence_version=job['project_fence_version'],
            message='Applying exact owner-approved source coordinates', payload=payload), 'Source repair lost its project fence')

    async def put(value, role='manifest', media_type='application/json'):
        await heartbeat()
        return (await cloud.put(project_id=PROJECT, user_id=OWNER, content=repair_content(value, role),
            role=role, media_type=media_type)).reference()

    async def keep_alive():
        while True:
            await asyncio.sleep(15)
            await heartbeat()

    try:
        with temporary_scratch('ms-source-repair-') as scratch:
            project_dir, base, rows, source_rows, _graph, grid, files, proposal, before, originals = await prepare_snapshot(client, Path(scratch)/'proposal')
            if not apply:
                return {'status': 'proposal_only', 'proposal': proposal, 'impacts': before['impacts'], 'before_assets': [pointer(row) for row in rows]}
            refs['proposal'] = await put(proposal)
            payload = {'worker_origin': origin, 'source_extent_repair': {'repair_id': repair_id,
                'proposal_reference': refs['proposal'], 'source_inputs': [pointer(row) for row in source_rows]}}
            job = await claim_operator(client, repair_id, payload)
            await heartbeat()
            lease_task = asyncio.create_task(keep_alive())
            # Hydrate all source bytes again under the live project fence.
            # Publication separately compares/locks every input pointer.
            reviewed = [pointer(row) for row in [*rows, *source_rows]]
            project_dir, base, rows, source_rows, _graph, grid, files, fresh_proposal, before, originals = await prepare_snapshot(client, Path(scratch)/'fenced')
            require(fresh_proposal == proposal and [pointer(row) for row in [*rows, *source_rows]] == reviewed,
                'Source inputs changed before fenced apply')
            store_path = path_for_io(project_dir/base/'store.db', force=True)
            refs['before_checkpoint'] = await put(originals['checkpoint'], 'checkpoint', 'application/vnd.sqlite3')
            refs['before_graph'] = await put(originals['graph'], 'graph')
            refs['source'] = await put({'files': files, 'grid': grid}, 'source')
            ask_id = 'source_extent_repair_' + repair_id.replace('-', '')
            ask = path_for_io(project_dir/base/'asks'/f'{ask_id}.json', force=True)
            ask.parent.mkdir(parents=True, exist_ok=True)
            ask.write_bytes(canonical(proposal['patchset']))
            result = await asyncio.to_thread(SubprocessStoryAtomEngine(timeout_seconds=60).apply_patchset,
                sandbox_root=path_for_io(project_dir/'story_atom', force=True), project_id=base.name,
                ask_id=ask_id, approved_by=OWNER)
            require(result.ok, 'Original Story Atom owner apply failed; cloud source remains unchanged')
            await heartbeat()
            after = await inspect_store(store_path, base.name)
            audit = validate_applied(before, after)
            refs['after_checkpoint'] = await put(store_path.read_bytes(), 'checkpoint', 'application/vnd.sqlite3')
            refs['after_graph'] = await put(after['graph'], 'graph')
            refs['proof'] = await put({'format': 'ms.source_extent_repair_proof/v1', 'repair_id': repair_id, 'project_id': PROJECT,
                'owner_user_id': OWNER, 'references': refs, 'proposal': proposal, 'audit': audit,
                'projection_before': projection_delta(originals['graph'], before['graph']),
                'impact': before['impacts'], 'package_revision_before': before['revision'], 'package_revision_after': after['revision']})
            replacements = []
            for old, reference in zip(rows, [refs['after_checkpoint'], refs['after_graph']], strict=True):
                artifact, _ = await cloud.read(project_id=PROJECT, user_id=OWNER, artifact_id=reference['artifact_id'])
                replacements.append({'asset_id': old['id'], 'logical_path': old['logical_path'],
                    'immutable_artifact_id': artifact.artifact_id, 'checksum_sha256': artifact.sha256,
                    'storage_bucket': artifact.bucket, 'storage_object_path': artifact.object_key,
                    'byte_size': artifact.byte_size, 'content_type': artifact.media_type})
            await heartbeat()
            record = await client.rpc('morpheuswire_publish_source_repair', {'p_repair_id': repair_id, 'p_project_id': PROJECT,
                'p_owner_user_id': OWNER, 'p_job_id': job['id'], 'p_fence_token': job['project_fence_token'],
                'p_fence_version': job['project_fence_version'], 'p_before': [pointer(row) for row in rows],
                'p_after': replacements, 'p_proposal_reference': refs['proposal'], 'p_proof_reference': refs['proof'],
                'p_source_inputs': [pointer(row) for row in source_rows]})
        # The applied scratch is gone. Verification starts from current cloud
        # pointers and a new directory, never from the just-written local store.
        verification = await verify_published(client, cloud, record)
        refs['verification'] = await put(verification)
        require(await client.transition_pipeline_job_if_owned(project_id=PROJECT, job_key=job_key, worker_name=worker,
            project_fence_token=job['project_fence_token'], project_fence_version=job['project_fence_version'],
            status='complete', progress=100, message='Exact source coordinates repaired and cloud checkpoint rehydrated',
            payload=payload | {'source_extent_repair_result': refs}, result={'verification_reference': refs['verification']}), 'Repair completed but terminal fence was lost')
        return {'status': 'verified', 'repair_id': repair_id, 'references': refs}
    except BaseException:
        if job is not None:
            with suppress(Exception):
                await client.transition_pipeline_job_if_owned(project_id=PROJECT, job_key=job_key, worker_name=worker,
                    project_fence_token=job['project_fence_token'], project_fence_version=job['project_fence_version'],
                    status='error', progress=0, message='Source repair stopped; inspect immutable proof before retrying',
                    payload=payload | {'source_extent_repair_result': refs}, result={'references': refs})
        raise
    finally:
        if lease_task is not None:
            lease_task.cancel()
            with suppress(asyncio.CancelledError, Exception):
                await lease_task
