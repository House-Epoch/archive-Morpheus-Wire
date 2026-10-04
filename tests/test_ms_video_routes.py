"""Strict selected renderer compilation and single-submit recovery boundaries."""
import base64
import hashlib
from copy import deepcopy
from pathlib import Path

import pytest

from pipeline.directing.video_routes import (
    VideoProfileError,
    compile_video_request,
    default_production_eligible_profiles,
    provider_visual_binding,
    validate_compiled_video_request,
    video_operation_options,
)
from pipeline.handlers.models import VideoClipInput
from pipeline.handlers.video_clip import VideoClipHandler


def reference(asset='frame_1', role='opening_anchor'):
    return {'artifact_id': asset, 'role': role, 'sha256': 'a' * 64,
        'media_type': 'image/png', 'uri': f'https://assets.example/{asset}.png'}


def compiled(**overrides):
    args = {'request_profile_id':'xai_i2v_480p_native_v2', 'prompt':'She turns toward the doorway.',
        'references':[reference()], 'selected_frame_ids':['frame_1'], 'target_duration_ms':5000,
        'expected_artifact_ids':['frame_1'], 'branch_revision':{'branch_id': 'branch_main', 'story_revision': 's1'},
        'visual_input_mode':'single_frame'}
    args.update(overrides)
    return compile_video_request(**args)


def test_catalog_records_entire_suite_but_cannot_claim_access_or_quality():
    options = video_operation_options()
    assert len(options) == 12
    assert len({o['route_id'] for o in options}) == 12
    assert {o['capability']['model_id'] for o in options if 'seedance' in o['route_id']} == {
        'bytedance/seedance-2.5', 'bytedance/seedance-2.5/image-to-video',
        'bytedance/seedance-2.5/reference-to-video'}
    assert all(not o['enabled'] and o['exclusion_reasons'] for o in options)
    assert all(o['evidence']['transport_canary'] == 'unverified' for o in options)
    assert all(o['annotated_board_allowed'] is False for o in options)


def test_caller_evidence_does_not_enable_an_unknown_schema():
    evidence = {o['request_profile_id']: {'account_access': True, 'budget_authorized': True,
        'transport_canary_passed': True, 'tariff_revision': 't1', 'capability_revision': 'c1'}
        for o in video_operation_options()}
    options = video_operation_options(evidence=evidence)
    # Default production locks to 480p; higher tiers need explicit authorization.
    assert [o['request_profile_id'] for o in options if o['enabled']] == [
        'xai_i2v_480p_native_v2', 'xai_r2v_480p_native_v2']
    assert default_production_eligible_profiles(options) == [
        'xai_i2v_480p_native_v2', 'xai_r2v_480p_native_v2']


def test_default_selection_prefers_480p_for_xai_and_seedance():
    """Product lock: automatic_clear prefers 480p across live providers."""
    from pipeline.directing.video_routes import (
        _HIGGSFIELD_IMAGE_SCHEMA_SHA256, _HIGGSFIELD_REFERENCE_SCHEMA_SHA256, _SEEDANCE_SCHEMA_SHA256)

    base = {'account_access': True, 'budget_authorized': True,
            'transport_canary_passed': True, 'tariff_revision': 't1', 'capability_revision': 'c1'}
    evidence = {o['request_profile_id']: dict(base) for o in video_operation_options()}
    for profile_id, fact in evidence.items():
        if profile_id.startswith('seedance_'):
            fact['schema_sha256'] = _SEEDANCE_SCHEMA_SHA256
    evidence['higgsfield_seedance25_r2v_480p_v1']['schema_sha256'] = _HIGGSFIELD_REFERENCE_SCHEMA_SHA256
    evidence['higgsfield_seedance25_i2v_480p_v1']['schema_sha256'] = _HIGGSFIELD_IMAGE_SCHEMA_SHA256
    options = video_operation_options(evidence=evidence)
    enabled = [o['request_profile_id'] for o in options if o['enabled']]
    assert 'xai_i2v_480p_native_v2' in enabled
    assert 'xai_r2v_480p_native_v2' in enabled
    assert 'seedance_i2v_adaptive_480p_v3' in enabled
    assert 'seedance_anchors_v2' in enabled
    assert 'seedance_references_v2' in enabled
    assert enabled[0] == 'higgsfield_seedance25_i2v_480p_v1'
    preferred = default_production_eligible_profiles(options)
    assert preferred == enabled
    assert all(o['output_contract']['resolution'] == '480p'
                for o in options if o['request_profile_id'] in preferred)
    assert all(o['preference']['preferred_resolution'] == '480p' for o in options)
    assert options[0]['preference']['preferred_for'] == 'default 480p production'
    assert not {'xai_i2v_1080p_native_v3', 'xai_r2v_720p_native_v3'} & set(enabled)


def test_explicit_resolution_evidence_cannot_register_an_uninstalled_profile():
    evidence = {o['request_profile_id']: {'account_access': True, 'budget_authorized': True,
        'transport_canary_passed': True, 'tariff_revision': 't1', 'capability_revision': 'c1'}
        for o in video_operation_options()}
    evidence['xai_i2v_1080p_native_v3'] = {'explicit_resolution_authorized': True}
    evidence['xai_r2v_720p_native_v3'] = {'explicit_resolution_authorized': True}
    options = video_operation_options(evidence=evidence)
    assert [o['request_profile_id'] for o in options if o['enabled']] == [
        'xai_i2v_480p_native_v2', 'xai_r2v_480p_native_v2']
    assert default_production_eligible_profiles(options) == [
        'xai_i2v_480p_native_v2', 'xai_r2v_480p_native_v2']


def test_opening_request_preserves_shape_without_stretch_or_extra_inputs():
    request = compiled(prompt='雨' * 4096)
    assert request['payload']['image'] == {'url': 'https://assets.example/frame_1.png'}
    assert request['payload']['prompt'] == '雨' * 4096
    assert 'aspect_ratio' not in request['payload']
    assert 'reference_images' not in request['payload']
    assert validate_compiled_video_request(request) == request


def test_reference_mode_carries_every_selected_image_in_direction_order():
    refs = [reference('frame_2', 'action_beat'), reference('identity_1', 'identity')]
    request = compiled(request_profile_id='xai_r2v_480p_native_v2', references=refs,
        expected_artifact_ids=['frame_2', 'identity_1'], visual_input_mode='reference_set')
    assert request['payload']['reference_images'] == [{'url': r['uri']} for r in refs]
    assert 'image' not in request['payload']


def test_exact_data_uri_bytes_must_match_authorized_hash_before_compilation():
    pixels = b'exact authorized byte payload'
    ref = {**reference(), 'sha256': hashlib.sha256(pixels).hexdigest(),
        'uri': 'data:image/png;base64,' + base64.b64encode(pixels).decode()}
    request = compiled(references=[ref])
    assert validate_compiled_video_request(request) == request
    with pytest.raises(VideoProfileError, match='selected cloud SHA-256'):
        compiled(references=[{**ref, 'uri': 'data:image/png;base64,' + base64.b64encode(b'changed').decode()}])


@pytest.mark.asyncio
async def test_completed_receipt_write_failure_retains_paid_url_without_download(tmp_path):
    handler = VideoClipHandler(replicate_token='', xai_key='test-key')
    async def poll(*args, **kwargs):
        return {'status': 'done', 'video': {'url': 'https://vidgen.x.ai/paid.mp4', 'duration': 5}}
    async def receipt(*args):
        raise OSError('cloud unavailable')
    async def download(*args):
        pytest.fail('Durable completed response must precede download')
    handler._xai_video_poll = poll
    handler.download_output = download
    result = await handler.generate(handler_input(tmp_path, compiled(), receipt, recover_request_id='paid-request'))
    assert result.provider_url and result.provider_receipt['response']['status'] == 'done'
    assert result.delivery_status == 'receipt_pending' and result.video_path is None
    assert result.error_detail['automatic_resubmit_allowed'] is False


@pytest.mark.parametrize('changes,diagnostic', [
    ({'prompt': 'a' * 4097}, 'no content was dropped'),
    ({'target_duration_ms': 3500}, 'no implicit clamp'),
    ({'target_duration_ms': 16000}, 'no implicit clamp'),
    ({'selected_frame_ids': []}, 'selected accepted frame'),
    ({'expected_artifact_ids': []}, 'complete selection'),
    ({'references': [reference(role='identity')]}, 'not supported'),
    ({'references': [{**reference(), 'annotation_mode': 'labels'}]}, 'Annotated'),
    ({'references': [{**reference(), 'sha256': ''}]}, 'SHA-256'),
    ({'references': [{**reference(), 'uri': 'http://unsafe.example/frame.png'}]}, 'HTTPS'),
    ({'source_duration_ms': 5000}, 'source-video'),
    ({'delivered_start_ms': 1000}, 'derived trims'),
    ({'request_profile_id': 'seedance_edit_v2'}, 'timeline_contract'),
    ({'request_profile_id': 'xai_extend_inherit_v2'}, 'timeline_mapping'),
])
def test_invalid_selection_fails_before_any_transport(changes, diagnostic):
    with pytest.raises(VideoProfileError, match=diagnostic):
        compiled(**changes)


@pytest.mark.parametrize('mutation', ['model', 'endpoint', 'role', 'audio', 'revision'])
def test_dispatch_rejects_compiled_request_mutation(mutation):
    request = deepcopy(compiled())
    if mutation == 'model': request['payload']['model'] = 'invented-model'
    elif mutation == 'endpoint': request['endpoint'] = '/other'
    elif mutation == 'role': request['references'][0]['role'] = 'identity'
    elif mutation == 'audio': request['payload']['generate_audio'] = False
    else: request['branch_revision']['story_revision'] = 'changed'
    with pytest.raises(VideoProfileError):
        validate_compiled_video_request(request)


def test_seedance_fixed_opening_profile_uses_documented_named_endpoint_and_plain_uri():
    request = compiled(request_profile_id='seedance_i2v_v2', prompt='A complete production brief. ' * 60)
    assert request['endpoint'] == '/models/bytedance/seedance-2.5/predictions'
    assert request['payload'] == {'input': {'prompt': 'A complete production brief. ' * 60,
        'image': reference()['uri'], 'duration': 5, 'resolution': '480p', 'aspect_ratio': '16:9',
        'generate_audio': True, 'watermark': False, 'output_format': 'mp4'}}
    assert validate_compiled_video_request(request) == request
    assert request['schema_sha256']
    with pytest.raises(VideoProfileError, match='no implicit clamp'):
        compiled(request_profile_id='seedance_i2v_v2', target_duration_ms=3000)
    with pytest.raises(VideoProfileError, match='permits 2000'):
        compiled(request_profile_id='seedance_i2v_v2', prompt='x' * 2001)


def test_seedance_temporal_anchors_require_exact_order_and_adaptive_aspect():
    refs = [reference('first', 'opening_anchor'), reference('last', 'closing_anchor')]
    request = compiled(request_profile_id='seedance_anchors_v2', references=refs,
        expected_artifact_ids=['first', 'last'], visual_input_mode='reference_set', target_duration_ms=30000)
    payload = request['payload']['input']
    assert payload['image'] == refs[0]['uri'] and payload['last_frame_image'] == refs[1]['uri']
    assert payload['aspect_ratio'] == 'adaptive' and payload['duration'] == 30
    assert 'reference_images' not in payload
    assert provider_visual_binding('seedance_anchors_v2', 0, 'opening_anchor') == {'provider_input_path': 'input.image'}
    assert provider_visual_binding('seedance_anchors_v2', 1, 'closing_anchor') == {'provider_input_path': 'input.last_frame_image'}
    assert validate_compiled_video_request(request) == request
    with pytest.raises(VideoProfileError, match='opening image then the closing'):
        compiled(request_profile_id='seedance_anchors_v2', references=refs[::-1],
            expected_artifact_ids=['last', 'first'], visual_input_mode='reference_set')


def test_seedance_reference_profile_preserves_all_thirty_images_and_one_based_aliases():
    refs = [reference('ref_' + str(n), 'identity') for n in range(30)]
    request = compiled(request_profile_id='seedance_references_v2', references=refs,
        expected_artifact_ids=[row['artifact_id'] for row in refs], visual_input_mode='reference_set')
    assert request['payload']['input']['reference_images'] == [row['uri'] for row in refs]
    assert not {'image', 'last_frame_image', 'reference_videos', 'reference_audios'} & set(request['payload']['input'])
    assert provider_visual_binding('seedance_references_v2', 29, 'identity') == {
        'provider_input_path': 'input.reference_images[29]', 'provider_alias': '[Image30]'}
    assert validate_compiled_video_request(request) == request
    with pytest.raises(VideoProfileError, match='input slots'):
        compiled(request_profile_id='seedance_references_v2', references=refs+[reference('extra', 'identity')],
            expected_artifact_ids=[row['artifact_id'] for row in refs]+['extra'], visual_input_mode='reference_set')


def test_higgsfield_reference_profile_preserves_every_selected_anchor_and_exact_schema():
    from pipeline.directing.video_routes import HIGGSFIELD_SEEDANCE_REFERENCE_PROFILE

    refs = [reference('selected_' + str(n), role)
        for n, role in enumerate(('opening_anchor', 'identity', 'state', 'place', 'look',
                                   'previous_frame', 'action_beat', 'storyboard', 'closing_anchor', 'look'))]
    request = compiled(request_profile_id=HIGGSFIELD_SEEDANCE_REFERENCE_PROFILE, references=refs,
        expected_artifact_ids=[row['artifact_id'] for row in refs], visual_input_mode='reference_set',
        target_duration_ms=30000)
    payload = request['payload']
    assert request['endpoint'] == '/bytedance/seedance-2.5/reference-to-video'
    assert payload == {'prompt': 'She turns toward the doorway.', 'duration': 30, 'resolution': '480p',
        'aspect_ratio': '16:9', 'image_urls': [row['uri'] for row in refs],
        'output_format': 'mp4', 'generate_audio': True}
    assert request['idempotency_key'] and len(request['idempotency_key']) == 36
    assert request['schema_sha256']
    assert [row['artifact_id'] for row in request['references']] == [row['artifact_id'] for row in refs]
    assert provider_visual_binding(HIGGSFIELD_SEEDANCE_REFERENCE_PROFILE, 9, 'look') == {
        'provider_input_path': 'image_urls[9]'}
    assert validate_compiled_video_request(request) == request

    mutated = deepcopy(request)
    mutated['idempotency_key'] = 'not-the-authorized-key'
    with pytest.raises(VideoProfileError, match='modified'):
        validate_compiled_video_request(mutated)


def test_higgsfield_image_profile_preserves_opening_and_optional_closing_anchor():
    from pipeline.directing.video_routes import HIGGSFIELD_SEEDANCE_IMAGE_PROFILE

    refs = [reference('opening', 'opening_anchor'), reference('closing', 'closing_anchor')]
    request = compiled(request_profile_id=HIGGSFIELD_SEEDANCE_IMAGE_PROFILE, references=refs,
        expected_artifact_ids=['opening', 'closing'], visual_input_mode='reference_set', target_duration_ms=4000)
    assert request['endpoint'] == '/bytedance/seedance-2.5/image-to-video'
    assert request['payload'] == {'prompt': 'She turns toward the doorway.', 'duration': 4, 'resolution': '480p',
        'image_url': refs[0]['uri'], 'end_image_url': refs[1]['uri'],
        'output_format': 'mp4', 'generate_audio': True}
    assert 'aspect_ratio' not in request['payload']
    assert request['profile']['aspect_ratio'] == 'unknown'
    assert provider_visual_binding(HIGGSFIELD_SEEDANCE_IMAGE_PROFILE, 0, 'opening_anchor') == {
        'provider_input_path': 'image_url'}
    assert provider_visual_binding(HIGGSFIELD_SEEDANCE_IMAGE_PROFILE, 1, 'closing_anchor') == {
        'provider_input_path': 'end_image_url'}
    assert validate_compiled_video_request(request) == request
    with pytest.raises(VideoProfileError, match='opening then optional closing'):
        compiled(request_profile_id=HIGGSFIELD_SEEDANCE_IMAGE_PROFILE,
            references=refs[::-1], expected_artifact_ids=['closing', 'opening'], visual_input_mode='reference_set')


def test_higgsfield_reference_profile_fails_closed_above_application_cap():
    refs = [reference('selected_' + str(n), 'identity') for n in range(11)]
    with pytest.raises(VideoProfileError, match='input slots'):
        compiled(request_profile_id='higgsfield_seedance25_r2v_480p_v1', references=refs,
            expected_artifact_ids=[row['artifact_id'] for row in refs], visual_input_mode='reference_set')


def test_seedance_runtime_needs_exact_schema_revision_and_all_current_account_proofs():
    from tests.test_ms_seedance_adaptive import adaptive_request
    request = adaptive_request()
    profile_id = request['request_profile_id']
    proof = {'account_access': True, 'budget_authorized': True, 'transport_canary_passed': True,
        'tariff_revision': 'synthetic', 'capability_revision': 'synthetic', 'schema_sha256': request['schema_sha256']}
    options = video_operation_options(evidence={profile_id: proof, 'seedance_i2v_v2': proof})
    assert [row['request_profile_id'] for row in options if row['enabled']] == [profile_id]
    changed = {**proof, 'schema_sha256': '0'*64}
    assert not any(row['enabled'] for row in video_operation_options(evidence={profile_id: changed}))
    changed = {**proof, 'transport_canary_passed': False}
    assert not any(row['enabled'] for row in video_operation_options(evidence={profile_id: changed}))


def handler_input(tmp_path, request, receipt_callback, **overrides):
    args = {'frame_id':'frame_1', 'dialogue_text':'unrelated legacy dialogue',
        'motion_prompt':'unrelated legacy prompt', 'media_style':'2d_animation', 'output_dir':tmp_path,
        'selected_profile_request':request, 'authorized_request_digest':request['request_digest'],
        'on_provider_receipt':receipt_callback}
    args.update(overrides)
    return VideoClipInput(**args)


@pytest.mark.asyncio
async def test_seedance_selected_handler_retains_id_and_recovers_without_style_fallback(monkeypatch, tmp_path):
    from tests.test_ms_seedance_adaptive import adaptive_request
    events = []
    request = adaptive_request()
    class Transport:
        def __init__(self, *, api_key):
            assert api_key == 'synthetic-key'
        async def submit(self, value, *, on_identity):
            assert value == request
            events.append('POST')
            await on_identity('seedance-one')
            return {'id': 'seedance-one', 'status': 'starting'}
        async def recover(self, identity):
            assert identity == 'seedance-one'
            events.append('GET')
            return {'id': identity, 'status': 'succeeded', 'output': 'https://replicate.delivery/video.mp4'}
        async def fetch(self, url):
            assert events[-1] == 'receipt-completed'
            events.append('fetch')
            return b'synthetic video'
        async def aclose(self):
            pass
    monkeypatch.setattr('pipeline.directing.video_transport.ReplicateVideoTransport', Transport)
    async def receipt(identity, value):
        assert identity == 'seedance-one'
        events.append('receipt-' + value['phase'])
    handler = VideoClipHandler(replicate_token='synthetic-key', xai_key='')
    pending = await handler.generate(handler_input(tmp_path, request, receipt))
    assert pending.delivery_status == 'provider_pending' and pending.prediction_id == 'seedance-one'
    done = await handler.generate(handler_input(tmp_path, request, receipt, recover_request_id=pending.prediction_id))
    assert done.success and done.model_used == 'bytedance/seedance-2.5' and done.video_path.read_bytes() == b'synthetic video'
    assert events == ['POST', 'receipt-submitted', 'receipt-pending', 'GET', 'receipt-completed', 'fetch']


@pytest.mark.asyncio
async def test_selected_dispatch_records_receipts_before_poll_and_download(tmp_path: Path):
    request = compiled()
    events = []
    handler = VideoClipHandler(replicate_token='unused', xai_key='test-key')

    async def submit(payload, headers, *, endpoint):
        assert payload == request['payload']
        assert endpoint == '/videos/generations'
        events.append('submit')
        return {'request_id': 'request-1'}

    async def receipt(request_id, value):
        assert request_id == 'request-1'
        assert value['request_digest'] == request['request_digest']
        events.append(value['phase'])

    async def poll(request_id, **kwargs):
        assert events == ['submit', 'submitted']
        events.append('poll')
        return {'status': 'done', 'video': {'url': 'https://provider.example/video.mp4', 'duration': 5}}

    async def download(url, path):
        assert events[-1] == 'completed'
        events.append('download')
        path.write_bytes(b'paid-fixture')

    handler._xai_video_submit = submit
    handler._xai_video_poll = poll
    handler.download_output = download
    handler._track_replicate_cost = lambda **kwargs: None
    result = await handler.generate(handler_input(tmp_path, request, receipt))
    assert result.success and result.prediction_id == 'request-1'
    assert result.model_used == 'grok-imagine-video-1.5'  # Director overrides legacy animation style.
    assert events == ['submit', 'submitted', 'poll', 'completed', 'download']


@pytest.mark.asyncio
async def test_recovery_only_gets_existing_request_and_retains_download_failure(tmp_path):
    request = compiled()
    handler = VideoClipHandler(replicate_token='', xai_key='test-key')
    async def forbidden_post(*args, **kwargs):
        pytest.fail('Recovery must not create a second paid video')
    async def receipt(request_id, value):
        assert request_id == 'request-existing'
    async def poll(request_id, **kwargs):
        assert request_id == 'request-existing'
        return {'status': 'done', 'video': {'url': 'https://provider.example/paid.mp4', 'duration': 5}}
    async def failed_download(*args):
        raise OSError('temporary disk unavailable')
    handler._xai_video_submit = forbidden_post
    handler._xai_video_poll = poll
    handler.download_output = failed_download
    handler._track_replicate_cost = lambda **kwargs: None
    result = await handler.generate(handler_input(tmp_path, request, receipt, recover_request_id='request-existing'))
    assert result.success and result.delivery_status == 'delivered_with_warnings'
    assert result.provider_url.endswith('/paid.mp4') and result.video_path is None
    assert result.provider_receipt['response']['status'] == 'done'


@pytest.mark.asyncio
async def test_failed_receipt_write_never_polls_or_resubmits(tmp_path):
    request = compiled()
    handler = VideoClipHandler(replicate_token='', xai_key='test-key')
    submits = []
    async def submit(*args, **kwargs):
        submits.append(1)
        return {'request_id': 'paid-request'}
    async def receipt(*args):
        raise OSError('cloud temporarily unavailable')
    async def forbidden_poll(*args, **kwargs):
        pytest.fail('Must durably record the request before polling')
    handler._xai_video_submit = submit
    handler._xai_video_poll = forbidden_poll
    result = await handler.generate(handler_input(tmp_path, request, receipt))
    assert submits == [1]
    assert not result.success and result.prediction_id == 'paid-request'
    assert result.delivery_status == 'provider_pending'
    assert result.error_detail['automatic_resubmit_allowed'] is False


@pytest.mark.asyncio
async def test_uncertain_submit_is_single_attempt_and_requires_reconciliation(tmp_path):
    request = compiled()
    handler = VideoClipHandler(replicate_token='', xai_key='test-key')
    submits = []
    async def submit(*args, **kwargs):
        submits.append(1)
        raise TimeoutError('provider may have accepted')
    async def receipt(*args): pass
    handler._xai_video_submit = submit
    result = await handler.generate(handler_input(tmp_path, request, receipt))
    assert submits == [1] and result.delivery_status == 'submission_uncertain'
    assert result.error_detail['next_action'] == 'operator_reconcile_submission'


@pytest.mark.asyncio
async def test_selected_dispatch_requires_digest_and_receipt_sink(tmp_path):
    request = compiled()
    handler = VideoClipHandler(replicate_token='', xai_key='test-key')
    async def receipt(*args): pass
    with pytest.raises(ValueError, match='spend authorization'):
        await handler.generate(handler_input(tmp_path, request, receipt, authorized_request_digest='wrong'))
    with pytest.raises(ValueError, match='receipt callback'):
        await handler.generate(handler_input(tmp_path, request, None))
