"""Offline fault injection with real HTTP adapter, cloud artifact code and FFmpeg.

These tests provide no paid provider, hosted wallet or visual quality attestation.
"""
import base64
import hashlib
import json
import subprocess
import time
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest

from pipeline.directing.av_media import inspect_full_media, prepare_av_inputs
from pipeline.directing.av_profiles import (
    AUDIO,
    AV,
    EVIDENCE,
    EVIDENCE_SHA,
    AVAuditError,
    observed_cost,
    profile,
    tariff,
    validate_request,
)
from pipeline.directing.av_report import report_for
from pipeline.directing.av_transport import ReplicateAVTransport
from pipeline.directing.prompts import DirectorInputError
from pipeline.production.av_observation import PaidAVObservation
from pipeline.production.board import canonical, digest
from tests.test_ms_cloud_artifacts import StorageDouble


class CloudDouble(StorageDouble):
    settings = SimpleNamespace(asset_bucket='project-assets', export_bucket='project-exports', url='https://storage.example')

    async def create_signed_url(self, bucket, key, *, expires_in):
        now = int(time.time())
        token = base64.urlsafe_b64encode(canonical({'url': bucket+'/'+key, 'iat': now, 'exp': now+expires_in})).decode().rstrip('=')
        return 'https://storage.example/storage/v1/object/sign/'+bucket+'/'+key+'?token=header.'+token+'.signature'

    async def select_rows(self, table, *, filters, columns=None):
        if table == 'morpheuswire_production_budgets':
            return [self.budget]
        if table == 'morpheuswire_production_attempts':
            return [self.attempt] if hasattr(self, 'attempt') and filters['id'] == 'eq.'+self.attempt['id'] else []
        return await super().select_rows(table, filters=filters, columns=columns)

    async def rpc(self, name, payload):
        self.rpcs.append(name)
        if name == 'morpheuswire_reserve_av_observation':
            self.attempt = {'id': payload['p_attempt_id'], 'run_id': payload['p_run_id'], 'status': 'reserved',
                'target_id': payload['p_target_id'], 'category': 'agent', 'usage_job_id': payload['p_usage_job_id'],
                'request_digest': payload['p_request_digest'], 'tariff_snapshot': payload['p_tariff_snapshot'],
                'input_manifest': payload['p_input_manifest'], 'diagnostic_manifests': []}
        elif name == 'morpheuswire_recover_production_attempt':
            action = 'operator_reconciliation' if self.attempt['status'] == 'submitting' else 'resume'
            return {'attempt': deepcopy(self.attempt), 'action': action}
        elif name == 'morpheuswire_begin_av_observation':
            if self.attempt['status'] != 'reserved':
                return {'may_submit': False, 'attempt': deepcopy(self.attempt)}
            self.attempt['status'] = 'submitting'
            return {'may_submit': True, 'attempt': deepcopy(self.attempt)}
        elif name == 'morpheuswire_record_production_receipt':
            self.attempt.update(provider_request_id=payload['p_provider_request_id'], receipt=payload['p_receipt'], status='submitted')
        elif name == 'morpheuswire_record_production_diagnostic':
            self.attempt['diagnostic_manifests'].append(payload['p_diagnostic_manifest'])
        elif name == 'morpheuswire_record_production_response':
            self.attempt['response_manifest'] = payload['p_response_manifest']
        elif name == 'morpheuswire_settle_av_observation':
            assert self.attempt['response_manifest']['sha256'] == payload['p_terminal_receipt']['response_digest']
            self.settlements.append(payload)
            self.attempt.update(status='complete', artifact_id=payload['p_artifact_id'], actual_micro_usd=payload['p_actual_micro_usd'])
        else:
            raise AssertionError(name)
        return deepcopy(self.attempt)


@pytest.fixture(scope='module')
def clip(tmp_path_factory):
    path = tmp_path_factory.mktemp('whole-av')/'source.mp4'
    subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=320x180:rate=24:duration=4',
        '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=48000:duration=4', '-c:v', 'libx264',
        '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-movflags', '+faststart', '-shortest', str(path)], check=True)
    return path.read_bytes()


async def _observation(clip, identity=AV, provider=None):
    db = CloudDouble()
    db.rpcs, db.settlements = [], []
    run_id, attempt_id, usage_id = (str(uuid4()) for _ in range(3))
    db.budget = {'id': run_id, 'project_id': 'test-project', 'owner_user_id': db.user,
        'plan': {'tariff_revision': 'offline-av-tariff'},
        'revision_stamp': {'budget_revision': 'offline-budget', 'story_revision': 'offline-story',
            'coverage_revision': 'offline-coverage', 'catalog_revision': 'offline-catalog',
            'look_revision': 'offline-look', 'board_revision': 'offline-board',
            'capability_revision': 'offline-capability', 'branch_id': 'offline-branch'}}
    transport = ReplicateAVTransport(api_key='synthetic', _transport=httpx.MockTransport(provider or (lambda req: httpx.Response(500))))
    service = PaidAVObservation(db, transport=transport)
    common = {'project_id': 'test-project', 'user_id': db.user}
    source = await service.cloud.put(**common, content=clip, media_type='video/mp4', role='clip')
    context = await service.cloud.put(**common, content=canonical({'complete_story': 'offline fixture only',
        'expected_dialogue': 'Do not treat this expected text as heard words.'}), media_type='application/json', role='manifest')
    inputs = await prepare_av_inputs(cloud=service.cloud, **common, source_reference=source.reference(),
        context_reference=context.reference(), image_references=[])
    evidence = await service.cloud.put(**common, content=canonical(EVIDENCE), media_type='application/json', role='manifest')
    now = datetime.now(timezone.utc)
    approval = {'format': 'ms.operator_av_approval/v1', 'project_id': 'test-project', 'owner_user_id': db.user,
        'run_id': run_id, 'source_reference': source.reference(), 'request_profile_ids': [AV, AUDIO],
        'maximum_micro_usd': 6_000_000, 'evidence_sha256': EVIDENCE_SHA, 'automatic_acceptance': False,
        'operator_authorized': True, 'reason': 'Offline authorization fixture, no provider access.',
        'recorded_at': now.isoformat(), 'expires_at': (now+timedelta(hours=1)).isoformat(),
        'revision_stamp': db.budget['revision_stamp'], 'evidence_reference': evidence.reference()}
    approved = await service.cloud.put(**common, content=canonical(approval), media_type='application/json', role='manifest')
    await service.reserve(**common, run_id=run_id, attempt_id=attempt_id, input_reference=inputs['evidence_reference'],
        approval_reference=approved.reference(), request_profile_id=identity, usage_job_id=usage_id)
    args = {**common, 'run_id': run_id, 'attempt_id': attempt_id, 'job_id': str(uuid4()),
        'fence_token': str(uuid4()), 'fence_version': 1}
    request = await service._restore('test-project', db.user, db.attempt)
    transport.verify_profile = AsyncMock()
    return db, service, request, args


def terminal(identity=AV, **changes):
    spec = profile(identity)
    return {'id': 'audit123', 'model': spec['model'], 'version': spec['model_version'], 'status': 'succeeded',
        'metrics': {'token_input_count': 200001, 'token_output_count': 5000} if identity == AV else {'predict_time': 23.4567},
        'output': ['invalid JSON, deliberately paid malformed output'] if identity == AV else {'segments': []}, **changes}


def test_primary_evidence_schema_hashes_and_full_output_reservation():
    assert len(EVIDENCE_SHA) == 64
    av = tariff(AV, revision='test', recorded_at='2026-09-06T00:00:00Z').reservation_snapshot(profile(AV)['maximum_quantities'])
    audio = tariff(AUDIO, revision='test', recorded_at='2026-09-06T00:00:00Z').reservation_snapshot(profile(AUDIO)['maximum_quantities'])
    assert av['maximum_micro_usd'] == 5_800_000 and audio['maximum_micro_usd'] == 200_000
    assert av['meters'][1]['maximum_quantity'] == 65536
    assert av['fees_and_taxes_included'] is False


@pytest.mark.parametrize(('inputs', 'outputs', 'expected'), [(200000, 65536, 1186432), (200001, 4096, 873732), (1048576, 65536, 5373952)])
def test_actual_token_tier_and_inclusive_reasoning_quantity(inputs, outputs, expected):
    response = terminal(metrics={'token_input_count': inputs, 'token_output_count': outputs})
    amount, usage = observed_cost({'request_profile_id': AV}, response)
    assert amount == expected and usage['metrics'] == response['metrics']
    assert 'cost_in_usd_ticks' not in usage


@pytest.mark.parametrize('metrics', [{}, {'token_input_count': True, 'token_output_count': 1},
    {'token_input_count': 10, 'token_output_count': 65537}, {'token_input_count': -1, 'token_output_count': 1}])
def test_missing_or_excess_billed_tokens_never_become_zero_or_reserved_max(metrics):
    with pytest.raises(AVAuditError):
        observed_cost({'request_profile_id': AV}, terminal(metrics=metrics))


@pytest.mark.parametrize('seconds', [None, True, float('nan'), 0, -1, 120.001])
def test_compute_must_be_actual_finite_and_within_provider_runtime_deadline(seconds):
    with pytest.raises(AVAuditError):
        observed_cost({'request_profile_id': AUDIO}, terminal(AUDIO, metrics={'predict_time': seconds}))


def test_compute_rounds_up_actual_named_metric_and_non_success_holds():
    assert observed_cost({'request_profile_id': AUDIO}, terminal(AUDIO))[0] == 22871
    with pytest.raises(AVAuditError, match='reconciliation'):
        observed_cost({'request_profile_id': AUDIO}, terminal(AUDIO, status='canceled'))
    with pytest.raises(AVAuditError, match='version'):
        observed_cost({'request_profile_id': AV}, terminal(version='changed'))


@pytest.mark.parametrize('extra', [{'cost': 999}, {'usage': {'cost_in_usd_ticks': 1}},
    {'metrics': {'token_input_count': 2, 'token_output_count': 3, 'invoice_cost': 0.001}}])
def test_independent_cost_evidence_cannot_be_silently_ignored(extra):
    with pytest.raises(AVAuditError, match='billing evidence'):
        observed_cost({'request_profile_id': AV}, terminal(**extra))


@pytest.mark.asyncio
@pytest.mark.parametrize('body', [b'invalid JSON with synthetic key', b'{"status":"succeeded"}', b'x'*4_000_001],
    ids=['malformed_json', 'missing_id', 'oversized'])
async def test_malformed_or_oversize_paid_reply_has_durable_redacted_diagnostic(clip, body):
    methods = []

    def provider(request):
        methods.append(request.method)
        return httpx.Response(201, content=body)

    db, service, _, args = await _observation(clip, provider=provider)
    try:
        result = await service.execute(**args)
        assert result['status'] == 'operator_reconciliation' and not db.settlements
        artifact, raw = await service.cloud.read(project_id='test-project', user_id=db.user,
            artifact_id=result['diagnostic_reference']['artifact_id'])
        evidence = json.loads(raw)['evidence']
        assert evidence['status_code'] == 201
        assert evidence['body_sha256'] == hashlib.sha256(body[:4_000_000]).hexdigest()
        assert evidence['body_truncated'] == (len(body) > 4_000_000)
        assert base64.b64decode(evidence['body_base64']) == body[:4_000_000].replace(b'synthetic', b'[REDACTED_API_KEY]')
        assert artifact.reference() == result['diagnostic_reference']
        await PaidAVObservation(db, transport=service.transport).execute(**args)
        assert methods == ['POST']
    finally:
        await service.transport.aclose()


@pytest.mark.asyncio
async def test_complete_context_over_request_restore_cap_stops_before_reservation(clip):
    db, service, request, args = await _observation(clip)
    common = {key: args[key] for key in ('project_id', 'user_id')}
    try:
        context = await service.cloud.put(**common, content=canonical({'complete_source': 'x'*2_100_000}),
            media_type='application/json', role='manifest')
        prepared = await prepare_av_inputs(cloud=service.cloud, **common, source_reference=request['source_reference'],
            context_reference=context.reference(), image_references=[])
        previous = db.rpcs.count('morpheuswire_reserve_av_observation')
        with pytest.raises(AVAuditError, match='restore byte bound'):
            await service.reserve(**common, run_id=args['run_id'], attempt_id=str(uuid4()),
                input_reference=prepared['evidence_reference'], approval_reference=request['approval_reference'],
                request_profile_id=AV, usage_job_id=db.attempt['usage_job_id'])
        assert db.rpcs.count('morpheuswire_reserve_av_observation') == previous
    finally:
        await service.transport.aclose()


@pytest.mark.asyncio
async def test_model_preflight_uses_get_and_rejects_changed_schema_without_submission(clip):
    calls = []

    def provider(request):
        calls.append(request.method)
        assert request.url.path == '/v1/models/google/gemini-3.1-pro'
        return httpx.Response(200, json={'latest_version': {'id': profile(AV)['model_version'],
            'openapi_schema': EVIDENCE['models']['google/gemini-3.1-pro']['schema']}})

    _, service, request, _ = await _observation(clip)
    transport = ReplicateAVTransport(api_key='synthetic', _transport=httpx.MockTransport(provider))
    try:
        await transport.verify_profile(request)
        altered = deepcopy(request)
        altered['profile']['model_version'] = '0'*64
        with pytest.raises(AVAuditError, match='schema/version'):
            await transport.verify_profile(altered)
        assert calls == ['GET', 'GET']
    finally:
        await transport.aclose()
        await service.transport.aclose()


@pytest.mark.asyncio
async def test_reservation_replay_keeps_same_signed_urls_and_usage_identity(clip):
    db, service, request, args = await _observation(clip)
    try:
        assert 'tariff_revision' not in request['revision_stamp']
        assert request['tariff_snapshot']['revision'] == db.budget['plan']['tariff_revision']
        signed = AsyncMock(wraps=db.create_signed_url)
        db.create_signed_url = signed
        common = {key: args[key] for key in ('project_id', 'user_id', 'run_id', 'attempt_id')}
        again = await service.reserve(**common, input_reference=request['input_reference'],
            approval_reference=request['approval_reference'], request_profile_id=AV,
            usage_job_id=db.attempt['usage_job_id'])
        assert again['request_reference'] == db.attempt['input_manifest']
        signed.assert_not_called()
        with pytest.raises(AVAuditError, match='rebound'):
            await service.reserve(**common, input_reference=request['input_reference'],
                approval_reference=request['approval_reference'], request_profile_id=AUDIO,
                usage_job_id=db.attempt['usage_job_id'])
    finally:
        await service.transport.aclose()


@pytest.mark.asyncio
async def test_terminal_archive_failure_recovers_same_id_without_another_post(clip):
    methods = []

    def provider(request):
        methods.append(request.method)
        return httpx.Response(201 if request.method == 'POST' else 200, json=terminal(AUDIO))

    db, service, _, args = await _observation(clip, AUDIO, provider)
    record = service.budget.record_response
    service.budget.record_response = AsyncMock(side_effect=RuntimeError('offline database outage'))
    try:
        with pytest.raises(RuntimeError, match='database outage'):
            await service.execute(**args)
        assert db.attempt['provider_request_id'] == 'audit123' and not db.settlements
        service.budget.record_response = record
        fresh = PaidAVObservation(db, transport=service.transport)
        assert (await fresh.execute(**args))['status'] == 'quality_report_ready'
        assert methods == ['POST', 'GET'] and len(db.settlements) == 1
    finally:
        await service.transport.aclose()


def test_whole_motion_audio_decode_and_pcm_preserve_all_timestamps(clip):
    proof, wav = inspect_full_media(clip)
    assert proof['motion_frame_count'] == 96 and len(proof['motion_frames']) == 96
    assert proof['audio_pcm']['sample_count'] >= 192000
    assert proof['audio_pcm']['sample_rate'] == 48000 and proof['audio_pcm']['channels'] == 1
    assert proof['all_packets_decoded'] and wav[:4] == b'RIFF'
    assert proof['source_sha256'] == hashlib.sha256(clip).hexdigest()
    assert proof['provider_frame_coverage_verified'] is False and proof['semantic_audio_inspected'] is False
    with pytest.raises(DirectorInputError, match='decod'):
        inspect_full_media(clip[:len(clip)*2//3])


@pytest.mark.asyncio
async def test_one_post_durable_identity_before_parse_raw_before_settlement_and_cold_replay(clip):
    methods = []
    response = terminal()
    raw = json.dumps(response, indent=3).encode()

    def provider(request):
        methods.append(request.method)
        assert request.headers['Cancel-After'] == '600s' and 'Prefer' not in request.headers
        assert json.loads(request.content)['input']['max_output_tokens'] == 4096
        return httpx.Response(201, content=raw)

    db, service, _request, args = await _observation(clip, provider=provider)
    try:
        result = await service.execute(**args)
        assert result['status'] == 'report_with_warnings' and result['automatic_acceptance'] is False
        assert db.attempt['receipt']['response_digest'] == hashlib.sha256(raw).hexdigest()
        assert db.rpcs.index('morpheuswire_record_production_receipt') < db.rpcs.index('morpheuswire_record_production_response')
        assert db.rpcs.index('morpheuswire_record_production_response') < db.rpcs.index('morpheuswire_settle_av_observation')
        assert db.settlements[0]['p_actual_micro_usd'] == 890004
        _, saved = await service.cloud.read(project_id='test-project', user_id=db.user, artifact_id=db.attempt['response_manifest']['artifact_id'])
        assert saved == raw
        fresh = PaidAVObservation(db, transport=service.transport)
        assert await fresh.execute(**args) == result
        assert methods == ['POST'] and len(db.settlements) == 1
    finally:
        await service.transport.aclose()


@pytest.mark.asyncio
async def test_uncertain_post_never_repeated_and_no_usage_fabricated(clip):
    methods = []

    def provider(request):
        methods.append(request.method)
        raise httpx.ReadTimeout('intercepted', request=request)

    db, service, _, args = await _observation(clip, provider=provider)
    try:
        assert (await service.execute(**args))['status'] == 'operator_reconciliation'
        fresh = PaidAVObservation(db, transport=service.transport)
        assert (await fresh.execute(**args))['status'] == 'operator_reconciliation'
        assert methods == ['POST'] and not db.settlements and db.attempt['status'] == 'submitting'
    finally:
        await service.transport.aclose()


@pytest.mark.asyncio
async def test_known_id_get_recovers_after_approval_and_source_removed(clip):
    methods = []

    def provider(request):
        methods.append(request.method)
        if request.method == 'POST':
            return httpx.Response(201, json=terminal(AUDIO, status='processing', metrics={}))
        assert request.url.path == '/v1/predictions/audit123'
        return httpx.Response(200, json=terminal(AUDIO))

    db, service, request, args = await _observation(clip, AUDIO, provider)
    try:
        assert (await service.execute(**args))['status'] == 'awaiting_same_response'
        # Discard every mutable input and approval. Immutable paid request and
        # provider ID alone must still settle the purchased response.
        for ref in (request['source_reference'], request['approval_reference'], request['input_reference']):
            del db.rows[ref['artifact_id']]
        fresh = PaidAVObservation(db, transport=service.transport)
        result = await fresh.execute(**args)
        assert result['status'] == 'quality_report_ready'
        assert methods == ['POST', 'GET'] and len(db.settlements) == 1
        assert db.settlements[0]['p_actual_micro_usd'] == 22871
    finally:
        await service.transport.aclose()


@pytest.mark.asyncio
async def test_wrong_model_identity_preserved_and_missing_metrics_keep_hold(clip):
    db, service, _, args = await _observation(clip, provider=lambda req: httpx.Response(201, json=terminal(model='unexpected')))
    try:
        result = await service.execute(**args)
        assert result['status'] == 'awaiting_actual_cost'
        assert db.attempt['provider_request_id'] == 'audit123' and db.attempt['response_manifest']
        assert not db.settlements and db.attempt['status'] == 'submitted'
        assert (await PaidAVObservation(db, transport=service.transport).execute(**args))['status'] == 'awaiting_actual_cost'
    finally:
        await service.transport.aclose()


@pytest.mark.asyncio
async def test_wrong_get_identity_retains_original_id_and_exact_diagnostic(clip):
    methods = []

    def provider(request):
        methods.append(request.method)
        value = terminal(AUDIO, status='processing', metrics={}) if request.method == 'POST' else terminal(AUDIO, id='another123')
        return httpx.Response(201 if request.method == 'POST' else 200, json=value)

    db, service, _, args = await _observation(clip, AUDIO, provider)
    try:
        await service.execute(**args)
        result = await PaidAVObservation(db, transport=service.transport).execute(**args)
        assert result['status'] == 'awaiting_same_response' and db.attempt['provider_request_id'] == 'audit123'
        _, raw = await service.cloud.read(project_id='test-project', user_id=db.user,
            artifact_id=result['diagnostic_reference']['artifact_id'])
        assert json.loads(base64.b64decode(json.loads(raw)['evidence']['body_base64']))['id'] == 'another123'
        assert methods == ['POST', 'GET'] and not db.settlements
    finally:
        await service.transport.aclose()


@pytest.mark.asyncio
async def test_expired_url_or_changed_reference_fails_before_begin_and_direct_transport(clip):
    db, service, request, _ = await _observation(clip)
    try:
        changed = deepcopy(request)
        changed['media_urls'][0]['reference']['sha256'] = '0'*64
        changed['request_digest'] = digest({k: v for k, v in changed.items() if k != 'request_digest'})
        with pytest.raises(AVAuditError, match='exact full source'):
            validate_request(changed)
        expired = deepcopy(request)
        original = expired['media_urls'][0]
        # Direct input lifetime validation cannot be bypassed by recomputing a digest.
        original['issued_at'] -= 172800
        original['expires_at'] -= 172800
        payload = {'url': original['url'].split('/object/sign/')[1].split('?')[0],
            'iat': original['issued_at'], 'exp': original['expires_at']}
        token = base64.urlsafe_b64encode(canonical(payload)).decode().rstrip('=')
        original['url'] = original['url'].split('?')[0]+'?token=header.'+token+'.signature'
        expired['payload']['input']['videos'] = [original['url']]
        expired['request_digest'] = digest({k: v for k, v in expired.items() if k != 'request_digest'})
        validate_request(expired)  # Restoration permits expired immutable URLs.
        with pytest.raises(AVAuditError, match='deadline'):
            await service.transport.submit(expired, on_identity=AsyncMock())
        assert 'morpheuswire_begin_av_observation' not in db.rpcs
    finally:
        await service.transport.aclose()


@pytest.mark.asyncio
async def test_named_video_transport_rehydrates_exact_bytes_and_rejects_corruption(clip):
    from pipeline.directing.av_file_transport import verify
    db, service, request, _ = await _observation(clip)
    try:
        item = request['media_urls'][0]
        assert request['format'] == 'ms.paid_av_observation/v2'
        assert item['transport']['object_key'].endswith('/source.mp4')
        assert item['transport']['sha256'] == request['source_reference']['sha256']
        await verify(db, item)
        db.download_storage_object = AsyncMock(return_value=b'changed clip')
        with pytest.raises(AVAuditError, match='original cloud media bytes'):
            await verify(db, item)
    finally:
        await service.transport.aclose()


def test_official_hidden_version_is_explicit_and_legacy_version_binding_stays_strict():
    response = terminal(version='hidden')
    assert observed_cost({'format': 'ms.paid_av_observation/v2', 'request_profile_id': AV}, response)[0] >= 0
    with pytest.raises(AVAuditError, match='version'):
        observed_cost({'format': 'ms.paid_av_observation/v1', 'request_profile_id': AV}, response)


def test_only_exact_official_mime_failure_can_use_nonbillable_policy():
    from pipeline.production.av_input_failure import ERROR, matches
    request = {'request_profile_id': AV, 'profile': profile(AV)}
    response = terminal(version='hidden', status='failed', error=ERROR, output=None, metrics={'predict_time': 2.8})
    assert matches(request, response)
    for patch in ({'status': 'canceled'}, {'error': 'unknown failure'}, {'model': 'different'},
                  {'version': 'unknown'}, {'output': ['result']}, {'metrics': {'token_input_count': 12}}):
        assert not matches(request, {**response, **patch})


@pytest.mark.asyncio
async def test_advisory_timestamps_and_actual_words_are_never_accepted_automatically(clip):
    _, service, request, _ = await _observation(clip)
    try:
        value = {'source_sha256': request['source_reference']['sha256'], 'visual_findings': [],
            'dialogue': [{'start_ms': 1, 'end_ms': 5000, 'heard_text': 'uncertain', 'speaker_label': 'speaker0',
                'identity_hypothesis': '', 'uncertainty': 'offscreen'}], 'speaker_matches': [],
            'uncertainties': ['Internal frame attention unverified'], 'automatic_acceptance': False}
        report = report_for(request, terminal(output=[json.dumps(value)]), {})
        assert report['contract_warnings'] and report['automatic_acceptance'] is False
        assert report['provider_frame_coverage_verified'] is False
    finally:
        await service.transport.aclose()
