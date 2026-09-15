"""Cloud journal for Story Atom's paid transport, independent of worker scratch."""
from __future__ import annotations

import asyncio
from contextlib import closing
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile

from persistence.assets import Assets
from persistence.client import SupabaseSettings
from pipeline.production.artifacts import CloudArtifacts


def encoded(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()


class SubmissionHost:
    def __init__(self, client, *, project, owner, job_key, fence_token, fence_version,
                 project_dir=None):
        self.client = client
        self.artifacts = CloudArtifacts(client, namespace='semantic-submissions')
        self.context = dict(p_project_id=project, p_owner_user_id=owner, p_job_key=job_key,
                            p_fence_token=fence_token, p_fence_version=int(fence_version))
        self.project, self.owner = project, owner
        self.project_dir = Path(project_dir) if project_dir is not None else None
        self.prepare_lock = asyncio.Lock()

    def journal(self, store, identity):
        return Journal(self, store, identity)

    async def put(self, content, *, checkpoint=False):
        return (await self.artifacts.put(project_id=self.project, user_id=self.owner, content=content,
                media_type='application/vnd.sqlite3' if checkpoint else 'application/json',
                role='checkpoint' if checkpoint else 'manifest')).reference()

    async def rpc(self, attempt, operation, version, data):
        value = await self.client.rpc('morpheuswire_semantic_submission', {
            **self.context, 'p_id': attempt, 'p_operation': operation, 'p_version': version, 'p_data': data})
        if not isinstance(value, dict) or value.get('id') != attempt:
            raise RuntimeError('Semantic submission journal did not acknowledge the exact attempt')
        return value


class Journal:
    def __init__(self, host, store, identity):
        self.host, self.store, self.identity = host, store, identity

    async def prepare(self, identity, request, capability):
        h = self.host
        async with h.prepare_lock:
            rows = await h.client.select_rows('morpheuswire_semantic_submissions',
                filters={'id': 'eq.'+identity['attempt_id'], 'project_id': 'eq.'+h.project, 'limit': '1'})
            manifest = dict(request)
            if not rows and identity.get('agent') == 'viewer_agent':
                from storyatom.graph.chrono import ordered_chrono_events
                from pipeline.storyatom.viewer_capacity import preflight
                events = [n.cid for n in ordered_chrono_events(self.store, scope=identity.get('scope') or None)]
                manifest['capacity_preflight'] = preflight(identity, request, capability, events)
            # Already-paid recovery retains its original manifest and capacity
            # evidence. The RPC still compares exact identity/fingerprint/model.
            request_reference = rows[0]['request_reference'] if rows else await h.put(encoded(manifest))
            data = {**{k: request[k] for k in ('request_fingerprint','provider','model','conversation_id')},
                    'identity': identity, 'request_reference': request_reference, 'capability': capability}
            if not rows:
                sandbox = str(identity.get('project') or '')
                if re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*', sandbox) is None:
                    raise RuntimeError('Canonical Story Atom checkpoint identity required')
                logical = 'story_atom/'+sandbox+'/store.db'
                pointers = await h.client.select_rows('morpheuswire_project_assets', filters={
                    'project_id': 'eq.'+h.project, 'logical_path': 'eq.'+logical, 'limit':'1'})
                checkpoint = self.snapshot()
                # The first semantic call creates Story Atom's SQLite store
                # inside this subprocess. Waiting cannot make its cloud pointer
                # appear: the worker publishes store.db only after this child
                # exits. Publish a transactionally consistent backup as the
                # initial canonical pointer, then prove that exact predicate.
                if len(pointers) != 1:
                    if h.project_dir is None or h.project_dir.name != h.project:
                        raise RuntimeError('Cloud checkpoint authority required before semantic submission')
                    with tempfile.TemporaryDirectory(prefix='semantic-authority-') as scratch:
                        path = Path(scratch)/'store.db'
                        path.write_bytes(checkpoint)
                        await h.client.ensure_asset_synced(
                            h.project_dir, logical, local_path=path,
                            _skip_ensure_project=True)
                    pointers = await h.client.select_rows('morpheuswire_project_assets', filters={
                        'project_id': 'eq.'+h.project, 'logical_path': 'eq.'+logical, 'limit':'1'})
                if len(pointers) != 1:
                    raise RuntimeError('Cloud checkpoint authority required before semantic submission')
                # Read the pointer before snapshotting; CAS rejects any intervening
                # cloud checkpoint update. SQLite backup includes the intent and
                # started paid-call row in a single consistent snapshot.
                data['before'] = {k:pointers[0][k] for k in ('id','checksum_sha256','storage_bucket','storage_object_path')}
                data['checkpoint_reference'] = await h.put(checkpoint, checkpoint=True)
            return await h.rpc(identity['attempt_id'], 'prepare', 0, data)

    def snapshot(self):
        with tempfile.TemporaryDirectory(prefix='semantic-checkpoint-') as scratch:
            path = Path(scratch)/'store.db'
            with self.store._lock:
                with closing(sqlite3.connect(path)) as target:
                    self.store._conn.backup(target)
            return path.read_bytes()

    async def transition(self, row, state, evidence):
        return await self.host.rpc(row['id'], state, row['version'], evidence)

    async def receive(self, row, body, response_id):
        h = self.host
        artifact = await h.artifacts.put(project_id=h.project, user_id=h.owner,
            content=body, media_type='application/octet-stream', role='manifest', source_request_id=row['id'])
        # Raw bytes are already durable even if JSON parsing/validation fails.
        try:
            value = json.loads(body)
            response_id = value.get('id') if isinstance(value,dict) else None
        except (ValueError, UnicodeError):
            response_id = None
        return await self.transition(row, 'response_received', {
            'response_reference': artifact.reference(),
            'provider_response_id': response_id if isinstance(response_id,str) else None})

    async def response(self, row):
        h = self.host
        reference = row['response_reference']
        artifact, body = await h.artifacts.read(project_id=h.project, user_id=h.owner,
            artifact_id=reference['artifact_id'], maximum_bytes=32*1024*1024)
        if artifact.reference() != reference:
            raise RuntimeError('Saved semantic response identity changed')
        return body

    async def complete(self, call):
        h = self.host
        rows = await h.client.select_rows('morpheuswire_semantic_submissions', filters={
            'id':'eq.'+self.identity['attempt_id'], 'project_id':'eq.'+h.project, 'limit':'1'})
        if len(rows) != 1:
            raise RuntimeError('Semantic acceptance has no durable provider response')
        row = rows[0]
        if call['status'] != 'complete':
            return  # Invalid semantics annotate the paid ledger; retain raw response.
        if row['state'] == 'response_received':
            row = await self.transition(row, 'validated', {'sequence':call['sequence'],
                'receipt_hash':call['receipt_hash']})
        if row['state'] == 'validated':
            await self.transition(row, 'accepted', {'sequence':call['sequence'],
                'accepted_artifact':call.get('accepted_artifact')})


def configured_host():
    settings = SupabaseSettings.from_env()
    if settings is None:
        raise RuntimeError('Cloud persistence is required for semantic provider submission')
    fields = {'project':'MORPHEUSWIRE_CURRENT_PROJECT_ID', 'owner':'MORPHEUSWIRE_CURRENT_USER_ID',
              'job_key':'MORPHEUSWIRE_CURRENT_RUN_ID','fence_token':'MORPHEUSWIRE_PROJECT_FENCE_TOKEN',
              'fence_version':'MORPHEUSWIRE_PROJECT_FENCE_VERSION'}
    values = {key:os.environ.get(name) for key,name in fields.items()}
    if not all(values.values()):
        raise RuntimeError('Owned project job and execution fence required for paid semantic work')
    projects_root = Path(os.environ.get('MORPHEUSWIRE_PROJECTS_ROOT') or '/data/projects')
    return SubmissionHost(Assets(settings), project_dir=projects_root/values['project'], **values)
