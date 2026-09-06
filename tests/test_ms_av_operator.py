"""Offline cloud-worker faults. No hosted SQL, real wallet or paid evidence."""
import asyncio
import json
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest

from pipeline.directing.av_profiles import AUDIO, AV
from pipeline.production import av_operator as op
from tests.test_ms_av_observation import CloudDouble, terminal
from tests.test_ms_av_observation import clip as _source_clip
from tests.test_ms_director_media import fixture

clip = _source_clip


class DB(CloudDouble):
    def __init__(self):
        super().__init__()
        self.tables = {'user_projects': {'test-project': {'id': 'test-project', 'owner_user_id': self.user}}}
        self.rpcs, self.settlements, self.events = [], [], []
        self.valid = True
        self.heartbeat_error = None
        self.wallet_calls = 0
        self.queue_finish_failure = False
        self.usage_finish_failure = False
        self.stop_after_reserve = None

    def table(self, name):
        return self.tables.setdefault(name, {})

    async def select_rows(self, table, *, filters, columns=None):
        def matches(row):
            for key, expected in filters.items():
                if key in {'limit', 'order'}:
                    continue
                actual = row
                for part in key.split('->>'):
                    actual = actual.get(part) if isinstance(actual, dict) else None
                assert expected.startswith('eq.'), (key, expected)
                if str(actual) != expected[3:]:
                    return False
            return True
        return deepcopy([r for r in self.tables.get(table, {}).values() if matches(r)][:int(filters.get('limit', '100'))])

    async def _request(self, method, path, *, headers, content=None, json=None, params=None):
        self.requests.append((method, path, headers))
        if path.startswith('/storage/'):
            key = path.removeprefix('/storage/v1/object/')
            assert key not in self.objects
            self.objects[key] = content
        else:
            self.table(path.removeprefix('/rest/v1/')).setdefault(json['id'], deepcopy(json))

    async def get_wallet(self, user):
        assert user == self.user
        return {'balance_credits': 10000}

    async def claim_pipeline_job(self, worker, *, worker_origin, worker_revision):
        jobs = [r for r in self.table('morpheuswire_pipeline_jobs').values() if r['status'] == 'queued'
            and r['payload']['worker_origin'] == worker_origin and r['payload']['dispatch_revision'] == worker_revision]
        if not jobs:
            return None
        job = jobs[0]
        job.update(status='running', worker_name=worker, project_fence_token=str(uuid4()),
            project_fence_version=job.get('project_fence_version', 0)+1)
        return deepcopy(job)

    async def update_pipeline_job_if_owned(self, **args):
        if self.heartbeat_error:
            raise self.heartbeat_error
        return self.valid

    async def transition_pipeline_job_if_owned(self, **args):
        if not self.valid:
            return False
        if self.queue_finish_failure and args['status'] == 'complete':
            raise RuntimeError('Synthetic crash after wallet debit')
        job = next(r for r in self.table('morpheuswire_pipeline_jobs').values() if r['project_id'] == args['project_id'])
        job.update(status=args['status'], result=args['result'])
        return True

    async def complete_usage_job(self, usage_id, **args):
        if self.usage_finish_failure:
            return None
        row = self.table('morpheuswire_usage_jobs')[usage_id]
        row.update(args)
        return deepcopy(row)

    async def settle_wallet(self, user, pipeline_id, *, usage_job_id):
        from core.financials import job_credits_billed
        self.wallet_calls += 1
        assert user == self.user
        rows = [r for r in self.table('morpheuswire_token_usage').values() if r['usage_job_id'] == usage_job_id]
        assert 1 <= len(rows) <= 2
        total = sum(Decimal(str(r['estimated_cost_usd'])) for r in rows)
        self.table('morpheuswire_credit_transactions').setdefault(usage_job_id, {
            'id': usage_job_id, 'user_id': user, 'reference_id': usage_job_id,
            'reference_kind': 'usage_job', 'kind': 'job_settle',
            'credits': -job_credits_billed(float(total)), 'metadata': {'billable_usd': str(total)}})
        return {'settled': True}

    async def list_usage_unit_costs(self, usage_job_id):
        return [deepcopy(row) for row in self.table('morpheuswire_token_usage').values()
            if row['usage_job_id'] == usage_job_id]

    async def apply_incremental_charge(self, **args):
        # This persistence endpoint is synthetic. The SQL endpoint itself is
        # exercised independently by the actual PostgreSQL-engine suite.
        self.wallet_calls += 1
        assert args['user_id'] == self.user and args['metadata']['usage_row_count'] == 1
        usage = args['usage_job_id']
        self.table('morpheuswire_credit_transactions').setdefault(usage, {
            'id': usage, 'user_id': self.user, 'reference_id': usage, 'reference_kind': 'usage_job',
            'kind': 'job_settle', 'credits': -args['total_credits_now'], 'metadata': args['metadata']})
        return {'settled': True}

    async def rpc(self, name, p):
        self.rpcs.append(name)
        if name == 'morpheuswire_validate_av_audit_claim':
            return {'valid': self.valid}
        if name == 'morpheuswire_dispatch_av_audit':
            selected = json.loads(p['p_selection_canonical'])
            run, project = selected['audit_run_id'], selected['audit_project_id']
            row = {'run_id': run, 'project_id': project, 'source_project_id': selected['source_project_id'],
                'owner_user_id': self.user, 'selection': selected, 'selection_reference': p['p_selection_reference'],
                'job_id': op.stable(run, 'queue'), 'control_reference': None}
            prior = self.table('morpheuswire_av_audit_dispatches').setdefault(run, row)
            self.table('user_projects').setdefault(project, {'id': project, 'owner_user_id': self.user})
            self.table('morpheuswire_projects').setdefault(project, {'id': project, 'owner_user_id': self.user})
            self.table('morpheuswire_pipeline_jobs').setdefault(row['job_id'], {
                'id': row['job_id'], 'project_id': project, 'owner_user_id': self.user, 'status': 'queued',
                'job_key': op.JOB_KEY, 'payload': {'worker_origin': 'railway-prod', 'dispatch_revision': p['p_worker_revision'],
                    'operator_av_audit': {'format': 'ms.operator_av_dispatch/v1', 'run_id': run}}})
            return deepcopy(prior)
        if name == 'morpheuswire_attach_av_audit_control':
            self.table('morpheuswire_av_audit_dispatches')[p['p_run_id']]['control_reference'] = p['p_control_reference']
            return p['p_control_reference']
        if name == 'morpheuswire_create_production_budget':
            value = {'id': p['p_run_id'], 'project_id': p['p_project_id'], 'owner_user_id': p['p_owner_user_id'],
                'plan': p['p_plan'], 'revision_stamp': p['p_revision_stamp'], 'held_micro_usd': 0, 'committed_micro_usd': 0}
            return deepcopy(self.table('morpheuswire_production_budgets').setdefault(p['p_run_id'], value))
        attempts = self.table('morpheuswire_production_attempts')
        budget = self.table('morpheuswire_production_budgets')[p['p_run_id']]
        identity = p['p_attempt_id']
        if name == 'morpheuswire_reserve_av_observation':
            assert identity not in attempts
            self.events.append(('reserve', identity))
            budget['held_micro_usd'] += p['p_tariff_snapshot']['maximum_micro_usd']
            attempts[identity] = {'id': identity, 'run_id': p['p_run_id'], 'status': 'reserved',
                'target_id': p['p_target_id'], 'category': 'agent', 'usage_job_id': p['p_usage_job_id'],
                'request_digest': p['p_request_digest'], 'tariff_snapshot': p['p_tariff_snapshot'],
                'input_manifest': p['p_input_manifest'], 'diagnostic_manifests': [],
                'maximum_micro_usd': p['p_tariff_snapshot']['maximum_micro_usd']}
            profile_id = AV if p['p_target_id'].endswith(':av_audit') else AUDIO
            self.table('morpheuswire_av_observation_authorizations')[identity] = {
                'attempt_id': identity, 'run_id': p['p_run_id'], 'request_profile_id': profile_id,
                'approval_reference': p['p_approval_reference'], 'approval': json.loads(p['p_approval_canonical'])}
            if self.stop_after_reserve == len(self.events):
                self.valid = False
        row = attempts[identity]
        if name == 'morpheuswire_recover_production_attempt':
            return {'attempt': deepcopy(row), 'action': 'operator_reconciliation' if row['status'] == 'submitting' else 'resume'}
        if name == 'morpheuswire_begin_av_observation':
            assert self.valid
            usage = self.table('morpheuswire_usage_jobs')[row['usage_job_id']]
            assert usage['status'] == 'running' and usage['pipeline_job_id'] == p['p_job_id']
            if row['status'] != 'reserved':
                return {'may_submit': False, 'attempt': deepcopy(row)}
            row.update(status='submitting', job_id=p['p_job_id'], fence_token=p['p_fence_token'],
                fence_version=p['p_fence_version'])
            return {'may_submit': True, 'attempt': deepcopy(row)}
        if name == 'morpheuswire_record_production_receipt':
            row.update(status='submitted', provider_request_id=p['p_provider_request_id'], receipt=p['p_receipt'])
        elif name == 'morpheuswire_record_production_diagnostic':
            row['diagnostic_manifests'].append(p['p_diagnostic_manifest'])
        elif name == 'morpheuswire_record_production_response':
            row['response_manifest'] = p['p_response_manifest']
        elif name == 'morpheuswire_settle_av_observation':
            assert p['p_terminal_receipt']['response_digest'] == row['response_manifest']['sha256']
            self.settlements.append(deepcopy(p))
            budget['held_micro_usd'] -= row['tariff_snapshot']['maximum_micro_usd']
            budget['committed_micro_usd'] += p['p_actual_micro_usd']
            row.update(status='complete', artifact_id=p['p_artifact_id'], actual_micro_usd=p['p_actual_micro_usd'])
            request = await op.AVOperator(self).document(budget['project_id'], self.user, row['input_manifest'])
            self.table('morpheuswire_token_usage')[identity] = {
                'id': identity, 'project_id': budget['project_id'], 'user_id': self.user, 'usage_job_id': row['usage_job_id'],
                'provider': 'replicate', 'model': row['tariff_snapshot']['model'], 'request_kind': row['tariff_snapshot']['operation'],
                'request_id': row['provider_request_id'], 'billing_item_id': None, 'provider_cost_ticks': None,
                'provider_reported_cost_usd': None, 'estimated_cost_usd': p['p_actual_micro_usd']/1_000_000,
                'rate_card_estimate_usd': p['p_actual_micro_usd']/1_000_000,
                'metadata': {'source_reference': request['source_reference'], 'provider_usage': p['p_provider_usage'],
                    'production_run_id': p['p_run_id'], 'production_attempt_id': identity,
                    'request_digest': row['request_digest'], 'response_manifest': row['response_manifest'],
                    'approval_reference': request['approval_reference'], 'automatic_acceptance': False}}
        elif name != 'morpheuswire_reserve_av_observation':
            raise AssertionError(name)
        return deepcopy(row)


async def setup(clip, monkeypatch):
    db = DB()
    source_run, audit_run, media_id = (str(uuid4()) for _ in range(3))
    owner = db.user
    common = {'project_id': 'test-project', 'user_id': owner}
    operator = op.AVOperator(db, settle_wallet=db.settle_wallet)
    async def put(value, role='manifest', mime='application/json'):
        return await operator.put(common, value, role=role, mime=mime)
    source = await put(clip, 'clip', 'video/mp4')
    director = await put({'format': 'morpheus.video_director_input/v2', 'attachments': [],
        'task_json': json.dumps({'PROJECT': {'project_id': 'test-project'}, 'TARGET_CLIP': {'intent': {'clip_id': 'clip-1'}}}),
        'complete_authored_context': 'Synthetic whole-context fixture; never a live approval.'})
    direction = await put({'exact_direction': 'Synthetic only'}, 'observation')
    compiled = await put({'format': 'ms.compiled-video/2.0.0', 'request_digest': 'a'*64,
        'references': [], 'profile': {'provider': 'xai', 'api_field': 'reference_images'},
        'payload': {'reference_images': [], 'prompt': 'Exact semantic fixture.'}})
    stamp = fixture('context')['revision']
    plan = fixture('budget')
    stamp['budget_revision'] = plan['budget_revision']
    candidate = await put({'stage': 'clips', 'target_id': 'clip-1', 'artifact_reference': source,
        'revision_stamp': stamp, 'acceptance': {'input_reference': director, 'direction_reference': direction,
            'request_reference': compiled, 'video_attempt_id': media_id}})
    db.table('morpheuswire_production_budgets')[source_run] = {'id': source_run, **common, 'owner_user_id': owner,
        'plan': plan, 'revision_stamp': stamp}
    db.table('morpheuswire_production_attempts')[media_id] = {'id': media_id, 'run_id': source_run,
        'status': 'complete', 'outcome': 'delivered', 'artifact_id': source['artifact_id'], 'actual_micro_usd': 100,
        'input_manifest': compiled, 'request_digest': 'a'*64, 'provider_request_id': 'old-media'}
    db.table('morpheuswire_media_item_charges')['original'] = {'id': 'original', **common, 'status': 'settled',
        'actual_cost_usd': 0.0001, 'provider_request_id': 'old-media',
        'metadata': {'production_attempt_id': media_id, 'cloud_artifact': source}}
    now = datetime.now(timezone.utc)
    selected = {'format': 'ms.operator_av_selection/v1', 'source_project_id': 'test-project', 'user_id': owner,
        'source_run_id': source_run, 'clip_id': 'clip-1', 'source_reference': source, 'candidate_reference': candidate,
        'director_input_reference': director, 'direction_reference': direction, 'compiled_request_reference': compiled,
        'media_attempt_id': media_id, 'image_references': [], 'audit_project_id': 'synthetic-audit', 'audit_run_id': audit_run,
        'reason': 'Offline synthetic test only.', 'recorded_at': now.isoformat(), 'expires_at': (now+timedelta(hours=1)).isoformat(),
        'maximum_micro_usd': op.CAP, 'operator_authorized': True, 'automatic_acceptance': False}
    reference = await put(selected)
    # Acceptance SQL/helper has its own real engine tests. This prototype test
    # intercepts only that independently reviewed prerequisite, never returns a
    # fabricated hosted proof and never installs public state.
    monkeypatch.setattr(op, 'require_clean_media_contract', AsyncMock())
    return db, operator, selected, reference


async def prepared(clip, monkeypatch):
    db, operator, selected, reference = await setup(clip, monkeypatch)
    dispatched = await operator.dispatch(source_project_id='test-project', user_id=db.user,
        selection_reference=reference, worker_revision='synthetic123')
    job = await db.claim_pipeline_job('synthetic-worker', worker_origin='railway-prod', worker_revision='synthetic123')
    binding = {'job_id': job['id'], 'fence_token': job['project_fence_token'],
        'fence_version': job['project_fence_version'], 'worker_name': 'synthetic-worker'}
    dispatch = {**dispatched, 'user_id': db.user, 'job_key': op.JOB_KEY}
    control_ref = await operator.prepare(dispatch=dispatch, binding=binding)
    control = await operator.load_control(selected['audit_project_id'], db.user, control_ref)
    db.table('morpheuswire_pipeline_jobs')[job['id']]['status'] = 'queued'
    return db, operator, selected, control, control_ref


async def advance(operator, *, project_id, user_id, control_reference):
    control = await operator.load_control(project_id, user_id, control_reference)
    job = await operator.client.claim_pipeline_job('synthetic-worker', worker_origin='railway-prod', worker_revision='synthetic123')
    assert job
    binding = {'job_id': job['id'], 'fence_token': job['project_fence_token'],
        'fence_version': job['project_fence_version'], 'worker_name': 'synthetic-worker'}
    async with operator.heartbeat(control, binding) as guard:
        return await operator.advance(project_id=project_id, user_id=user_id, control_reference=control_reference,
            binding=binding, guard=guard, poll_seconds=0)


def transport(db, *, unknown=False, processing=False, stop_after_first_post=False):
    from pipeline.directing.av_transport import ReplicateAVTransport
    calls = []
    def respond(request):
        calls.append((request.method, request.url.path))
        if request.method == 'POST':
            assert len([r for r in db.events if r[0] == 'reserve']) == 2
            body = json.loads(request.content)
            identity = AUDIO if body.get('version') else AV
            if stop_after_first_post:
                db.valid = False
            if unknown and identity == AV:
                raise httpx.ReadError('Synthetic response lost after POST')
            value = terminal(identity, id='av-fixture' if identity == AV else 'audio-fixture')
            if processing:
                value.update(status='processing', output=None)
            return httpx.Response(201, json=value)
        identity = AV if request.url.path.endswith('av-fixture') else AUDIO
        return httpx.Response(200, json=terminal(identity, id='av-fixture' if identity == AV else 'audio-fixture'))
    client = ReplicateAVTransport(api_key='synthetic', _transport=httpx.MockTransport(respond))
    client.verify_profile = AsyncMock()
    return client, calls


@pytest.mark.asyncio
async def test_inspect_is_readonly_and_dispatch_does_not_decode_or_call_provider(clip, monkeypatch):
    db, operator, selected, reference = await setup(clip, monkeypatch)
    before = deepcopy((db.tables, db.objects, db.requests))
    info = await operator.inspect(selected)
    assert info['provider_posts'] == 0 and not info['source_bytes_decoded']
    assert (db.tables, db.objects, db.requests) == before
    monkeypatch.setattr(op, 'inspect_full_media', lambda *_: pytest.fail('Dispatch cannot decode locally'))
    await operator.dispatch(source_project_id='test-project', user_id=db.user, selection_reference=reference, worker_revision='synthetic123')
    assert not db.events and not db.settlements and len(db.table('morpheuswire_pipeline_jobs')) == 1


@pytest.mark.asyncio
async def test_exact_context_cannot_omit_an_original_reference(clip, monkeypatch):
    db, operator, selected, _ = await setup(clip, monkeypatch)
    selected['image_references'] = [selected['source_reference']]
    before = deepcopy(db.requests)
    with pytest.raises(op.OperatorError, match='complete ordered'):
        await operator.inspect(selected)
    assert db.requests == before


@pytest.mark.asyncio
async def test_cloud_copy_complete_pcm_and_recovery_code_survive_source_project_removal(clip, monkeypatch):
    db, operator, selected, control, reference = await prepared(clip, monkeypatch)
    assert control['source_reference']['sha256'] == selected['source_reference']['sha256']
    assert control['source_reference']['artifact_id'] != selected['source_reference']['artifact_id']
    evidence = await operator.document(control['project_id'], db.user, control['input_reference'])
    assert evidence['all_packets_decoded'] is True and evidence['semantic_audio_inspected'] is False
    assert control['plan']['agent_call_cap'] == 2 and control['plan']['image_attempt_cap'] == control['plan']['video_attempt_cap'] == 0
    assert not db.settlements and not db.events
    provenance = await operator.document(control['project_id'], db.user, control['copy_provenance_reference'])
    assert len(provenance['copies']) == 5
    for record in provenance['copies']:
        assert record['copied_reference']['sha256'] == record['source_reference']['sha256']
    del db.table('user_projects')['test-project']
    cold = op.AVOperator(db)
    assert await cold.load_control(control['project_id'], db.user, reference) == control


@pytest.mark.asyncio
async def test_repeat_dispatch_has_same_cloud_identity_and_does_not_requeue(clip, monkeypatch):
    db, operator, _selected, reference = await setup(clip, monkeypatch)
    args = {'source_project_id': 'test-project', 'user_id': db.user, 'selection_reference': reference, 'worker_revision': 'synthetic123'}
    first = await operator.dispatch(**args)
    db.table('morpheuswire_pipeline_jobs')[first['job_id']]['status'] = 'running'
    assert await operator.dispatch(**args) == first
    assert db.table('morpheuswire_pipeline_jobs')[first['job_id']]['status'] == 'running'
    assert len(db.table('morpheuswire_pipeline_jobs')) == 1 and not db.events


@pytest.mark.asyncio
async def test_pair_real_service_raw_receipts_cold_replay_then_single_wallet_debit(clip, monkeypatch):
    db, operator, _, control, reference = await prepared(clip, monkeypatch)
    client, calls = transport(db)
    operator.transport = client
    try:
        result = await advance(operator, project_id=control['project_id'], user_id=db.user, control_reference=reference)
    finally:
        await client.aclose()
    assert result['status'] == 'advisory_pair_wallet_settled'
    assert sum(method == 'POST' for method, _ in calls) == 2 and len(calls) == 2
    assert len(db.settlements) == 2 and db.wallet_calls == 1
    assert len(db.table('morpheuswire_credit_transactions')) == 1
    assert result['automatic_acceptance'] is False and any(r['contract_warnings'] for r in result['reports'])
    assert db.table('morpheuswire_pipeline_jobs')[control['job_id']]['status'] == 'complete'
    before = deepcopy((db.tables, db.objects, db.requests))
    readonly = op.AVOperator(db)
    check = await readonly.inspect_control(control['project_id'], db.user, reference)
    assert check['verified_pair']['actual_micro_usd'] == result['actual_micro_usd']
    assert check['provider_posts'] == 0 and (db.tables, db.objects, db.requests) == before


@pytest.mark.asyncio
async def test_known_processing_ids_get_only_after_fresh_worker(clip, monkeypatch):
    db, operator, _, control, reference = await prepared(clip, monkeypatch)
    client, calls = transport(db, processing=True)
    operator.transport = client
    first = await advance(operator, project_id=control['project_id'], user_id=db.user, control_reference=reference)
    assert first['status'] == 'awaiting_same_audit' and db.wallet_calls == 0
    await client.aclose()
    recovered_transport, recovered_calls = transport(db)
    cold = op.AVOperator(db, transport=recovered_transport, settle_wallet=db.settle_wallet)
    try:
        second = await advance(cold, project_id=control['project_id'], user_id=db.user, control_reference=reference)
    finally:
        await recovered_transport.aclose()
    assert second['status'] == 'advisory_pair_wallet_settled'
    assert [r[0] for r in calls] == ['POST', 'POST']
    assert [r[0] for r in recovered_calls] == ['GET', 'GET']


@pytest.mark.asyncio
async def test_unknown_post_stays_held_and_never_reposts_or_finishes_wallet(clip, monkeypatch):
    db, operator, _, control, reference = await prepared(clip, monkeypatch)
    client, calls = transport(db, unknown=True)
    operator.transport = client
    try:
        for _ in range(2):
            db.table('morpheuswire_pipeline_jobs')[control['job_id']]['status'] = 'queued'
            outcome = await advance(operator, project_id=control['project_id'], user_id=db.user, control_reference=reference)
            assert outcome['status'] == 'awaiting_same_audit'
    finally:
        await client.aclose()
    assert sum(method == 'POST' for method, _ in calls) == 2
    assert db.table('morpheuswire_production_budgets')[control['run_id']]['held_micro_usd'] == 5_800_000
    assert db.wallet_calls == 0


@pytest.mark.asyncio
async def test_lost_fence_never_reserves_or_posts(clip, monkeypatch):
    db, operator, _, control, reference = await prepared(clip, monkeypatch)
    db.valid = False
    client, calls = transport(db)
    operator.transport = client
    try:
        with pytest.raises(op.OperatorError, match='fence lost|Heartbeat'):
            await advance(operator, project_id=control['project_id'], user_id=db.user, control_reference=reference)
    finally:
        await client.aclose()
    assert not calls and not db.events and db.wallet_calls == 0


@pytest.mark.asyncio
async def test_heartbeat_transport_timeout_is_not_swallowed_as_poll_timeout(clip, monkeypatch):
    db, operator, _, control, _reference = await prepared(clip, monkeypatch)
    job = await db.claim_pipeline_job('synthetic-worker', worker_origin='railway-prod', worker_revision='synthetic123')
    binding = {'job_id': job['id'], 'fence_token': job['project_fence_token'], 'fence_version': job['project_fence_version'], 'worker_name': 'synthetic-worker'}
    db.heartbeat_error = TimeoutError('Synthetic heartbeat HTTP timeout')
    async with operator.heartbeat(control, binding) as guard:
        await asyncio.sleep(0)
        with pytest.raises(op.OperatorError, match='Heartbeat failed'):
            await guard()


@pytest.mark.asyncio
async def test_after_wallet_crash_fresh_worker_finishes_without_another_debit_or_post(clip, monkeypatch):
    db, operator, _, control, reference = await prepared(clip, monkeypatch)
    client, calls = transport(db)
    operator.transport = client
    db.queue_finish_failure = True
    try:
        with pytest.raises(RuntimeError, match='crash after wallet'):
            await advance(operator, project_id=control['project_id'], user_id=db.user, control_reference=reference)
        assert len(db.table('morpheuswire_credit_transactions')) == 1
        db.queue_finish_failure = False
        # Synthetic replacement for lease expiry/requeue, not a production write.
        db.table('morpheuswire_pipeline_jobs')[control['job_id']]['status'] = 'queued'
        cold = op.AVOperator(db, settle_wallet=db.settle_wallet)
        outcome = await advance(cold, project_id=control['project_id'], user_id=db.user, control_reference=reference)
    finally:
        await client.aclose()
    assert outcome['status'] == 'advisory_pair_wallet_settled'
    assert len(calls) == 2 and len(db.settlements) == 2 and len(db.table('morpheuswire_credit_transactions')) == 1


@pytest.mark.asyncio
async def test_missing_usage_completion_prevents_queue_success_after_known_wallet(clip, monkeypatch):
    db, operator, _, control, reference = await prepared(clip, monkeypatch)
    client, calls = transport(db)
    operator.transport = client
    db.usage_finish_failure = True
    try:
        with pytest.raises(op.OperatorError, match='durable before queue finish'):
            await advance(operator, project_id=control['project_id'], user_id=db.user, control_reference=reference)
    finally:
        await client.aclose()
    assert len(calls) == 2 and len(db.table('morpheuswire_credit_transactions')) == 1
    assert db.table('morpheuswire_pipeline_jobs')[control['job_id']]['status'] == 'running'


@pytest.mark.asyncio
@pytest.mark.parametrize('corruption', ['missing_usage', 'wrong_usage_cost', 'changed_raw_metrics', 'unknown_attempt', 'changed_grant'])
async def test_partial_or_contradictory_pair_cannot_finish_wallet(clip, monkeypatch, corruption):
    db, operator, _, control, reference = await prepared(clip, monkeypatch)
    client, _calls = transport(db)
    operator.transport = client
    original_finish = operator.finish
    operator.finish = AsyncMock(return_value={'status': 'test_intercept_before_wallet'})
    try:
        await advance(operator, project_id=control['project_id'], user_id=db.user, control_reference=reference)
    finally:
        await client.aclose()
    operator.finish = original_finish
    av_id = control['attempts'][AV]
    if corruption == 'missing_usage':
        del db.table('morpheuswire_token_usage')[av_id]
    elif corruption == 'wrong_usage_cost':
        db.table('morpheuswire_token_usage')[av_id]['estimated_cost_usd'] = 0
    elif corruption == 'unknown_attempt':
        db.table('morpheuswire_production_attempts')[av_id]['status'] = 'submitting'
    elif corruption == 'changed_grant':
        db.table('morpheuswire_av_observation_authorizations')[av_id]['approval']['reason'] = 'unapproved replacement'
    else:
        db.table('morpheuswire_token_usage')[av_id]['metadata']['provider_usage']['metrics']['token_output_count'] = 1
    guard = AsyncMock()
    with pytest.raises(op.OperatorError):
        await operator.finish(control, reference, {}, guard)
    assert db.wallet_calls == 0 and not db.table('morpheuswire_credit_transactions')


@pytest.mark.asyncio
async def test_recognized_worker_branch_prepares_and_settles_without_legacy_hydration(clip, monkeypatch):
    from workers import av_audit
    from workers import supabase_pipeline_worker as worker
    db, operator, _, reference = await setup(clip, monkeypatch)
    await operator.dispatch(source_project_id='test-project', user_id=db.user,
        selection_reference=reference, worker_revision='synthetic123')
    job = await db.claim_pipeline_job('synthetic-worker', worker_origin='railway-prod', worker_revision='synthetic123')
    client, calls = transport(db)
    monkeypatch.setenv('RAILWAY_ENVIRONMENT_ID', 'synthetic-env')
    monkeypatch.setenv('RAILWAY_SERVICE_ID', 'synthetic-service')
    monkeypatch.setattr(av_audit, 'AVOperator', lambda persistence: op.AVOperator(persistence, settle_wallet=db.settle_wallet))
    monkeypatch.setattr(av_audit, 'ReplicateAVTransport', lambda **_: client)
    monkeypatch.setattr(worker, 'get_persistence_client', lambda: db)
    monkeypatch.setattr(worker, 'WORKER_NAME', 'synthetic-worker')
    monkeypatch.setattr(worker, 'WORKER_ORIGIN', 'railway-prod')
    legacy = AsyncMock(side_effect=AssertionError('AV must not enter authoring/hydration or generic usage'))
    monkeypatch.setattr(worker, '_run_claimed_job_with_usage', legacy)
    await worker.run_claimed_job(job)
    assert not legacy.called and len(calls) == 2 and db.wallet_calls == 1
    current = db.table('morpheuswire_pipeline_jobs')[job['id']]
    assert current['status'] == 'complete' and 'operator_av_completion' in current['result']


@pytest.mark.asyncio
@pytest.mark.parametrize('crash_boundary', ['before_wallet', 'after_wallet'])
async def test_real_worker_finishes_cloud_terminal_pair_without_provider_config(clip, monkeypatch, crash_boundary):
    from workers import av_audit
    db, operator, _, control, reference = await prepared(clip, monkeypatch)
    client, calls = transport(db)
    operator.transport = client
    if crash_boundary == 'before_wallet':
        operator.finish = AsyncMock(return_value={'status': 'test_intercept_before_wallet'})
    else:
        db.queue_finish_failure = True
    try:
        if crash_boundary == 'after_wallet':
            with pytest.raises(RuntimeError, match='crash after wallet'):
                await advance(operator, project_id=control['project_id'], user_id=db.user, control_reference=reference)
        else:
            await advance(operator, project_id=control['project_id'], user_id=db.user, control_reference=reference)
    finally:
        await client.aclose()
    assert len(calls) == 2 and len(db.settlements) == 2
    db.queue_finish_failure = False
    # Simulate expired-lease rescue. Only immutable audit copies remain available.
    db.table('morpheuswire_pipeline_jobs')[control['job_id']]['status'] = 'queued'
    del db.table('user_projects')['test-project']
    job = await db.claim_pipeline_job('synthetic-worker', worker_origin='railway-prod', worker_revision='synthetic123')
    for name in ('REPLICATE_API_TOKEN', 'REPLICATE_API_KEY'):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv('RAILWAY_ENVIRONMENT_ID', 'synthetic-env')
    monkeypatch.setenv('RAILWAY_SERVICE_ID', 'synthetic-service')
    monkeypatch.setattr(av_audit, 'AVOperator', lambda persistence: op.AVOperator(persistence, settle_wallet=db.settle_wallet))
    def unavailable(**_):
        raise AssertionError('Known cloud terminal completion must not construct provider transport')
    monkeypatch.setattr(av_audit, 'ReplicateAVTransport', unavailable)
    await av_audit.run_claimed_av_audit(db, job, worker_name='synthetic-worker', worker_origin='railway-prod')
    assert db.table('morpheuswire_pipeline_jobs')[control['job_id']]['status'] == 'complete'
    assert len(calls) == 2 and len(db.settlements) == 2
    assert len(db.table('morpheuswire_credit_transactions')) == 1


@pytest.mark.asyncio
async def test_local_execution_cannot_use_recognized_worker_entry(monkeypatch):
    from workers.av_audit import av_worker_capabilities, run_claimed_av_audit
    for name in ('RAILWAY_ENVIRONMENT_ID', 'RAILWAY_SERVICE_ID'):
        monkeypatch.delenv(name, raising=False)
    assert av_worker_capabilities('railway-prod') is None
    with pytest.raises(op.OperatorError, match='real Railway'):
        await run_claimed_av_audit(None, {}, worker_name='local', worker_origin='railway-prod')
    monkeypatch.setenv('RAILWAY_ENVIRONMENT_ID', 'synthetic-env')
    monkeypatch.setenv('RAILWAY_SERVICE_ID', 'synthetic-service')
    assert av_worker_capabilities('local-dev') is None
    assert av_worker_capabilities('railway-prod') == [op.CAPABILITY, 'operator_multivideo_av_audit/v1']


@pytest.mark.asyncio
async def test_resume_cli_service_uses_exact_owned_control_without_source_or_provider_reads(clip, monkeypatch):
    db, _operator, _, control, reference = await prepared(clip, monkeypatch)
    del db.table('user_projects')['test-project']
    rpc = AsyncMock(return_value={'id': 'synthetic-only'})
    db.rpc = rpc
    cold = op.AVOperator(db)
    request = str(uuid4())
    result = await cold.resume(project_id=control['project_id'], user_id=db.user,
        control_reference=reference, request_id=request, reason='Retrieve the same known paid pair.')
    assert result == {'id': 'synthetic-only'}
    assert rpc.call_args.args == ('morpheuswire_resume_av_audit', {'p_run_id': control['run_id'],
        'p_owner_user_id': db.user, 'p_control_reference': reference, 'p_request_id': request,
        'p_reason': 'Retrieve the same known paid pair.'})
    assert not db.events and not db.wallet_calls


@pytest.mark.asyncio
async def test_claim_capability_is_opt_in_and_unknown_capability_fails_before_rpc():
    from persistence.pipeline_jobs import PipelineJobs
    receiver = type('Receiver', (), {})()
    receiver.rpc = AsyncMock(return_value=[])
    await PipelineJobs.claim_pipeline_job(receiver, 'legacy', worker_origin=None, worker_revision='old')
    assert receiver.rpc.call_args.args[0] == 'claim_morpheuswire_pipeline_job'
    await PipelineJobs.claim_pipeline_job(receiver, 'new', worker_origin='railway-prod', worker_revision='new',
        capabilities=[op.CAPABILITY])
    assert receiver.rpc.call_args.args[0] == 'claim_morpheuswire_pipeline_job_with_capabilities'
    assert receiver.rpc.call_args.args[1]['p_capabilities'] == [op.CAPABILITY]
    receiver.rpc.reset_mock()
    with pytest.raises(ValueError, match='Unknown'):
        await PipelineJobs.claim_pipeline_job(receiver, 'new', capabilities=['unknown'])
    assert not receiver.rpc.called


def stopped_fixture(db, control):
    """Synthetic equivalent of independently engine-tested Stop reconciliation."""
    dispatch = db.table('morpheuswire_av_audit_dispatches')[control['run_id']]
    job = db.table('morpheuswire_pipeline_jobs')[dispatch['job_id']]
    db.table('morpheuswire_av_audit_stops')[control['run_id']] = {
        'run_id': control['run_id'], 'project_id': dispatch['project_id'], 'owner_user_id': db.user,
        'job_id': dispatch['job_id'], 'control_reference': dispatch['control_reference'], 'source_job': deepcopy(job)}
    attempts = db.table('morpheuswire_production_attempts')
    for identity in control['attempts'].values():
        row = attempts.get(identity)
        if row is not None and row['status'] != 'reserved':
            continue
        db.table('morpheuswire_av_audit_cancellations')[identity] = {'attempt_id': identity,
            'run_id': control['run_id'], 'kind': 'never_reserved' if row is None else 'reserved_canceled',
            'original_attempt': deepcopy(row)}
        if row:
            assert not row.get('provider_request_id') and not row.get('job_id')
            db.table('morpheuswire_production_budgets')[control['run_id']]['held_micro_usd'] -= row['maximum_micro_usd']
            row.update(status='canceled', cancel_requested=True)
    db.valid = True
    db.table('morpheuswire_av_audit_stop_reconciliations')[control['run_id']] = {
        'run_id': control['run_id'], 'source_job': deepcopy(job)}
    job.update(status='queued', cancel_requested=False)


async def stopped_worker(db, monkeypatch, client=None, *, real_settlement=False):
    from workers import av_audit
    monkeypatch.setenv('RAILWAY_ENVIRONMENT_ID', 'synthetic-env')
    monkeypatch.setenv('RAILWAY_SERVICE_ID', 'synthetic-service')
    monkeypatch.setattr(av_audit, 'AVOperator', lambda persistence: op.AVOperator(persistence,
        settle_wallet=None if real_settlement else db.settle_wallet))
    def construct(**_):
        assert client is not None, 'Cloud-only stopped completion cannot need provider credentials'
        return client
    monkeypatch.setattr(av_audit, 'ReplicateAVTransport', construct)
    job = await db.claim_pipeline_job('synthetic-worker', worker_origin='railway-prod', worker_revision='synthetic123')
    assert job
    await av_audit.run_claimed_av_audit(db, job, worker_name='synthetic-worker', worker_origin='railway-prod')
    return db.table('morpheuswire_pipeline_jobs')[job['id']]


@pytest.mark.asyncio
@pytest.mark.parametrize('reserved_count', [1, 2])
async def test_stop_during_reserve_cancels_exact_unsubmitted_slots_without_provider_or_wallet(clip, monkeypatch, reserved_count):
    db, operator, _, control, reference = await prepared(clip, monkeypatch)
    client, calls = transport(db)
    operator.transport = client
    db.stop_after_reserve = reserved_count
    with pytest.raises(op.OperatorError, match='fence lost|Heartbeat failed'):
        await advance(operator, project_id=control['project_id'], user_id=db.user, control_reference=reference)
    await client.aclose()
    assert not calls and len(db.events) == reserved_count
    stopped_fixture(db, control)
    del db.table('user_projects')['test-project']
    result = await stopped_worker(db, monkeypatch)
    assert result['status'] == 'complete' and db.wallet_calls == 0 and not db.table('morpheuswire_token_usage')
    report = await op.AVOperator(db).document(control['project_id'], db.user, result['result']['operator_av_completion'])
    assert report['audit_status'] == 'canceled' and not report['reports'] and report['actual_micro_usd'] == 0
    assert len(report['canceled_slots']) == 2 and report['ledger_id'] is None and report['wallet_credits'] == 0
    assert len(db.events) == reserved_count and db.table('morpheuswire_production_budgets')[control['run_id']]['held_micro_usd'] == 0


@pytest.mark.asyncio
async def test_stop_before_preparation_closes_without_budget_usage_or_provider(clip, monkeypatch):
    db, operator, selected, selection_ref = await setup(clip, monkeypatch)
    dispatch = await operator.dispatch(source_project_id='test-project', user_id=db.user,
        selection_reference=selection_ref, worker_revision='synthetic123')
    control = {'run_id': selected['audit_run_id'], 'attempts': {p: op.stable(selected['audit_run_id'], p) for p in op.PROFILES}}
    stopped_fixture(db, control)
    del db.table('user_projects')['test-project']
    result = await stopped_worker(db, monkeypatch)
    assert result['status'] == 'complete' and db.wallet_calls == 0
    assert not db.table('morpheuswire_usage_jobs') and not db.events
    assert dispatch['run_id'] not in db.table('morpheuswire_production_budgets')


@pytest.mark.asyncio
@pytest.mark.parametrize('known_response', ['terminal', 'processing', 'unknown'])
async def test_stop_after_one_post_preserves_known_or_unknown_cost_and_never_submits_other_slot(clip, monkeypatch, known_response):
    from core import economy_settlement
    db, operator, _, control, reference = await prepared(clip, monkeypatch)
    client, calls = transport(db, stop_after_first_post=True,
        processing=known_response == 'processing', unknown=known_response == 'unknown')
    operator.transport = client
    with pytest.raises(op.OperatorError, match='fence lost|Heartbeat failed'):
        await advance(operator, project_id=control['project_id'], user_id=db.user, control_reference=reference)
    await client.aclose()
    assert len(calls) == 1
    stopped_fixture(db, control)
    del db.table('user_projects')['test-project']
    monkeypatch.setattr(economy_settlement, 'economy_enabled', lambda: True)
    monkeypatch.setattr(economy_settlement, 'get_economy_persistence', lambda: db)
    monkeypatch.setattr(economy_settlement, 'resolve_user_tier', AsyncMock(return_value=('payg', 0.5)))
    recovered, recovered_calls = transport(db)
    # The processing case retrieves the saved ID. Terminal and unknown cases
    # require no provider configuration at all on a replacement worker.
    result = await stopped_worker(db, monkeypatch, recovered if known_response == 'processing' else None, real_settlement=True)
    await recovered.aclose()
    assert all(method == 'GET' for method, _ in recovered_calls)
    if known_response == 'unknown':
        assert result['status'] == 'error' and not db.wallet_calls
        assert db.table('morpheuswire_production_budgets')[control['run_id']]['held_micro_usd'] == 5_800_000
        assert not db.table('morpheuswire_token_usage')
    else:
        assert result['status'] == 'complete' and len(db.table('morpheuswire_token_usage')) == 1
        report = await op.AVOperator(db).document(control['project_id'], db.user, result['result']['operator_av_completion'])
        assert report['audit_status'] == 'partial' and len(report['reports']) == len(report['canceled_slots']) == 1
        assert not report['automatic_acceptance'] and len(db.table('morpheuswire_credit_transactions')) == 1
        # Simulate a crash after known wallet settlement, before queue finish.
        result['status'] = 'queued'
        replay = await stopped_worker(db, monkeypatch, real_settlement=True)
        assert replay['status'] == 'complete' and len(db.table('morpheuswire_credit_transactions')) == 1
        assert len(db.settlements) == 1


@pytest.mark.asyncio
async def test_large_compiled_binary_copy_is_exact_while_audit_context_retains_all_semantics(clip, monkeypatch):
    import base64
    import io
    import random

    from PIL import Image

    from tests.test_ms_av_context import fixture as compiled_fixture
    db, operator, selected, _ = await setup(clip, monkeypatch)
    common = {'project_id': 'test-project', 'user_id': db.user}
    pixels = io.BytesIO()
    Image.frombytes('RGB', (1376, 768), random.Random(947).randbytes(1376*768*3)).save(pixels, format='PNG')
    image = await operator.put(common, pixels.getvalue(), role='frame', mime='image/png')
    uri = 'data:image/png;base64,'+base64.b64encode(pixels.getvalue()).decode()
    director = await operator.document('test-project', db.user, selected['director_input_reference'])
    director['attachments'] = [image]
    selected['director_input_reference'] = await operator.put(common, director)
    compiled, _, _ = compiled_fixture()
    compiled['request_digest'] = 'a'*64
    compiled['references'] = [{**image, 'uri': uri, 'role': 'opening_anchor'}]
    compiled['payload']['reference_images'] = [{'url': uri}]
    original = op.canonical(compiled)
    assert len(original) > 4_000_000
    selected['compiled_request_reference'] = await operator.put(common, original)
    selected['image_references'] = [image]
    candidate = await operator.document('test-project', db.user, selected['candidate_reference'])
    candidate['acceptance'].update(input_reference=selected['director_input_reference'],
        request_reference=selected['compiled_request_reference'])
    selected['candidate_reference'] = await operator.put(common, candidate)
    db.table('morpheuswire_production_attempts')[selected['media_attempt_id']]['input_manifest'] = selected['compiled_request_reference']
    selection_ref = await operator.put(common, selected)
    dispatch = await operator.dispatch(source_project_id='test-project', user_id=db.user,
        selection_reference=selection_ref, worker_revision='synthetic123')
    job = await db.claim_pipeline_job('synthetic-worker', worker_origin='railway-prod', worker_revision='synthetic123')
    binding = {'job_id': job['id'], 'fence_token': job['project_fence_token'],
        'fence_version': job['project_fence_version'], 'worker_name': 'synthetic-worker'}
    control_ref = await operator.prepare(dispatch={**dispatch, 'user_id': db.user, 'job_key': op.JOB_KEY}, binding=binding)
    control = await operator.load_control(dispatch['project_id'], db.user, control_ref)
    evidence = await operator.document(control['project_id'], db.user, control['input_reference'])
    context = await operator.document(control['project_id'], db.user, evidence['context_reference'])
    fields = context['compiled_request']['compiled_fields']
    assert fields['renderer_projection'] == compiled['renderer_projection']
    assert fields['payload']['prompt'] == compiled['payload']['prompt']
    assert fields['timing'] == compiled['timing'] and len(op.canonical(context)) < 50_000
    provenance = await operator.document(control['project_id'], db.user, control['copy_provenance_reference'])
    copied = next(row['copied_reference'] for row in provenance['copies']
        if row['source_reference'] == selected['compiled_request_reference'])
    del db.table('user_projects')['test-project']
    cold = op.AVOperator(db)
    _, restored = await cold.read(control['project_id'], db.user, copied, 'manifest', maximum=32_000_000)
    assert restored == original and copied['sha256'] == selected['compiled_request_reference']['sha256']
    assert context['image_copies_in_order'][0]['original_reference'] == image
    assert context['image_copies_in_order'][0]['copied_reference']['sha256'] == image['sha256']
    assert not db.events and not db.wallet_calls


@pytest.mark.asyncio
@pytest.mark.parametrize('field,value', [('actual_micro_usd', 0), ('outcome', 'canceled'), ('provider_request_id', ''),
    ('cancel_requested', False), ('request_digest', 'changed')])
async def test_cancellation_proof_rejects_non_null_or_changed_original_facts(field, value):
    db = DB(); run = str(uuid4()); identity = op.stable(run, AV)
    original = {'id': identity, 'run_id': run, 'status': 'reserved', 'request_digest': 'original'}
    current = {**original, 'status': 'canceled', 'cancel_requested': True, field: value}
    control = {'run_id': run, 'attempts': {AV: identity, AUDIO: op.stable(run, AUDIO)}}
    db.table('morpheuswire_av_audit_cancellations')[identity] = {'run_id': run, 'attempt_id': identity,
        'kind': 'reserved_canceled', 'original_attempt': original}
    with pytest.raises(op.OperatorError, match='never crossed submission'):
        await op.AVOperator(db).canceled_slots(control, [current])
