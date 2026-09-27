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
from uuid import uuid4

from persistence.assets import Assets
from persistence.client import SupabaseSettings
from pipeline.production.artifacts import CloudArtifacts

SEMANTIC_VALIDATION_CONTRACT = {
    # This identifies the runner boundary, not per-agent JSON-schema coverage.
    'schema_id': 'storyatom.semantic-agent-output',
    'schema_version': '1',
    'validator_id': 'storyatom.agents.runner.call_agent',
    'validator_version': (Path(__file__).resolve().parents[2] / 'vendors' / 'STORY_ATOM_REF').read_text(
        encoding='utf-8').strip(),
}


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

    async def put_semantic_validation_envelope(self, content):
        return (await self.artifacts.put(project_id=self.project, user_id=self.owner,
                content=content, media_type='application/json',
                role='semantic-validation-envelope')).reference()

    async def rpc(self, attempt, operation, version, data):
        value = await self.client.rpc('morpheuswire_semantic_submission', {
            **self.context, 'p_id': attempt, 'p_operation': operation, 'p_version': version, 'p_data': data})
        if not isinstance(value, dict) or value.get('id') != attempt:
            raise RuntimeError('Semantic submission journal did not acknowledge the exact attempt')
        return value

    async def record_semantic_validation_envelope(self, attempt, reference):
        value = await self.client.rpc('morpheuswire_record_semantic_validation_envelope', {
            **self.context, 'p_id': attempt, 'p_reference': reference})
        if not isinstance(value, dict) or value.get('id') != attempt:
            raise RuntimeError('Semantic validation envelope was not acknowledged by its journal')
        if value.get('semantic_validation_envelope_reference') != reference:
            raise RuntimeError('Semantic validation envelope reference changed')
        return value

    async def record_semantic_validation_evidence(self, attempt, event_type, evidence):
        evidence_id = str(uuid4())
        value = await self.client.rpc('morpheuswire_record_semantic_validation_evidence', {
            **self.context, 'p_id': attempt, 'p_event_type': event_type,
            'p_evidence_id': evidence_id, 'p_evidence': evidence})
        if not isinstance(value, dict) or value.get('id') != evidence_id:
            raise RuntimeError('Semantic validation evidence was not durably acknowledged')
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
        # Validation evidence is advisory instrumentation: failures must never
        # hold the existing semantic submission lifecycle transition.
        if row.get('response_reference') is not None:
            await _observe_semantic_validation_safely(h, row['id'], 'validation_result_observed', {
                'outcome': call['status'], 'sequence': str(call['sequence']),
                'receipt_hash': call['receipt_hash'],
                'blocking_problems': call.get('blocking_problems') or [],
            })
            try:
                envelope = _semantic_validation_envelope(row, call, SEMANTIC_VALIDATION_CONTRACT)
            except Exception as exc:
                await _observe_semantic_validation_safely(h, row['id'], 'envelope_write_failed', {
                    'phase': 'envelope_materialization', 'error_type': type(exc).__name__})
            else:
                try:
                    reference = await h.put_semantic_validation_envelope(encoded(envelope))
                except Exception as exc:
                    await _observe_semantic_validation_safely(h, row['id'], 'envelope_write_failed', {
                        'phase': 'storage_artifact_write', 'error_type': type(exc).__name__})
                else:
                    try:
                        await h.record_semantic_validation_envelope(row['id'], reference)
                    except Exception as exc:
                        await _observe_semantic_validation_safely(h, row['id'], 'envelope_write_failed', {
                            'phase': 'journal_reference_write', 'error_type': type(exc).__name__})
        if call['status'] != 'complete':
            return  # Invalid semantics annotate the paid ledger; retain raw response.
        if row['state'] == 'response_received':
            row = await self.transition(row, 'validated', {'sequence':call['sequence'],
                'receipt_hash':call['receipt_hash']})
        if row['state'] == 'validated':
            await self.transition(row, 'accepted', {'sequence':call['sequence'],
                'accepted_artifact':call.get('accepted_artifact')})


async def record_call_agent_exception(host, store, sequence, error):
    """Record an exception only when this exact attempt already has a durable response."""
    intent = store._conn.execute(
        'SELECT id FROM submission_intents WHERE project=? AND sequence=?',
        (store.project, sequence)).fetchone()
    if intent is None:
        return False
    rows = await host.client.select_rows('morpheuswire_semantic_submissions', filters={
        'id': 'eq.' + intent['id'], 'project_id': 'eq.' + host.project, 'limit': '1'})
    if len(rows) != 1 or rows[0].get('state') != 'response_received':
        return False
    await _observe_semantic_validation_safely(host, intent['id'], 'call_agent_exception_after_response', {
        'phase': 'storyatom_call_agent', 'exception_type': type(error).__name__,
        'sequence': str(sequence),
    })
    return True


async def _observe_semantic_validation_safely(host, attempt, event_type, evidence):
    """Attempt advisory evidence persistence without affecting execution semantics."""
    try:
        await host.record_semantic_validation_evidence(attempt, event_type, evidence)
    except Exception:
        # The durable authority is unavailable; do not invent a fallback or
        # replace the result/error of the instrumented operation.
        return False
    return True


def _semantic_validation_envelope(row, call, contract):
    """Build a pointer-only replay envelope for one semantic journal result."""
    required = ('schema_id', 'schema_version', 'validator_id', 'validator_version')
    if not isinstance(contract, dict) or any(
            not isinstance(contract.get(key), str) or not contract[key].strip()
            for key in required):
        raise ValueError('Explicit semantic schema and validator identity required')
    if (not row.get('request_fingerprint') or not row.get('request_reference')
            or not row.get('response_reference') or not row['response_reference'].get('sha256')):
        raise ValueError('Canonical semantic request and response evidence required')
    status = call.get('status')
    if status not in ('complete', 'unparsed', 'incomplete'):
        raise ValueError('Known semantic validation result required')
    outcome = status
    attempt_id = row['id']
    return {
        'contract': 'morpheuswire.semantic_submission_validation_envelope',
        'version': 1,
        'scope': 'semantic_submission_journal_only',
        'submission': {'table': 'morpheuswire_semantic_submissions', 'id': attempt_id},
        'schema': {'id': contract['schema_id'], 'version': contract['schema_version']},
        'validator': {'id': contract['validator_id'], 'version': contract['validator_version']},
        'outcome': outcome,
        'validation_evidence': {
            'sequence': call.get('sequence'),
            'receipt_hash': call.get('receipt_hash'),
            'blocking_problems': call.get('blocking_problems') or [],
        },
        'authority_note': 'Request and response hashes and artifact references resolve only from the linked semantic submission row.',
    }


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
