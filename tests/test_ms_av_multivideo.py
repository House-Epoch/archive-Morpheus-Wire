"""Prospective source projection: offline fixtures and real FFmpeg, no paid proof."""
import base64
import hashlib
import io
import json
import subprocess
from copy import deepcopy
from types import SimpleNamespace
from uuid import uuid4

import pytest
from PIL import Image

from pipeline.directing import av_multivideo as projection
from pipeline.directing.av_media import LIMITS
from pipeline.directing.av_multivideo import project_archive
from pipeline.directing.av_multivideo_profile import (
    MULTIVIDEO,
    build_request,
    observed_prototype_cost,
    prospective_profile,
    report_for,
    validate_request,
)
from pipeline.directing.av_profiles import AV, AVAuditError, profile
from pipeline.directing.video_samples import _decode
from pipeline.production import av_multivideo as loader
from pipeline.production.av_operator import AVOperator
from pipeline.production.board import canonical, digest


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


@pytest.fixture(scope='module')
def videos(tmp_path_factory):
    directory = tmp_path_factory.mktemp('multivideo')
    result = []
    for index in range(3):
        path = directory / f'{index}.mp4'
        subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-f', 'lavfi', '-i',
            'testsrc2=size=160x90:rate=24:duration=1', '-f', 'lavfi', '-i',
            f'sine=frequency={440+index*100}:sample_rate=48000:duration=1',
            '-vf', f'hue=h={index*75}', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac', str(path)],
            capture_output=True, check=True, timeout=30)
        result.append(path.read_bytes())
    return result


def fixture(videos, *, still_count=8, previous=True, rejected=False):
    entries = []

    def add(value, role='manifest', mime='application/json'):
        raw = canonical(value) if isinstance(value, dict) else value
        identity = str(uuid4())
        ref = {'artifact_id': identity, 'sha256': sha(raw), 'media_type': mime,
            'durable_uri': 'supabase://project-assets/test/'+identity}
        entries.append({'reference': ref, 'role': role, 'bytes': raw})
        return ref

    selected = {'project_id': 'test-project', 'user_id': str(uuid4()), 'run_id': str(uuid4()), 'clip_id': 'clip2'}
    run = {'run_id': selected['run_id'], 'project_id': selected['project_id'], 'owner_user_id': selected['user_id']}
    images, stills, manifests, temporal = [], [], [], []

    def attach(ref, raw, *, source_id='source'):
        with Image.open(io.BytesIO(raw)) as image:
            width, height = image.size
        images.append({**ref, 'source_ids': [source_id], 'representation': 'full_media', 'annotated': False,
            'allowed_reference_roles': [], 'byte_size': len(raw), 'width': width, 'height': height})

    for i in range(still_count):
        raw = io.BytesIO()
        Image.new('RGB', (160, 90), (i*15, 128, 255-i*10)).save(raw, format='PNG')
        ref = add(raw.getvalue(), 'identity', 'image/png')
        stills.append(ref)
        attach(ref, raw.getvalue())

    def sample_group(raw, clip_id):
        source = add(raw, 'clip', 'video/mp4')
        measured, samples = _decode(raw, (0, 500, 800), LIMITS)
        rows = []
        for timestamp, sample in zip((0, 500, 800), samples, strict=True):
            ref = add(sample, 'video_sample', 'image/png')
            attach(ref, sample, source_id=clip_id)
            rows.append({'timestamp_ms': timestamp, 'artifact': ref})
        record = {'format': 'morpheus.video_samples/v1', 'source': source, 'clip_id': clip_id,
            'representation': 'temporal_samples', 'sample_semantics': 'first_decoded_frame_at_or_after_timestamp',
            'measured_media': measured, 'samples': rows, 'audio_inspected': False,
            'limitations': ['Only three discrete samples were observed.']}
        manifest = add(record)
        temporal.append(record)
        manifests.append(manifest)
        return source, manifest

    continuity = {'previous_clip_artifact_id': None, 'observations': [], 'observation_artifacts': []}
    predecessor = review = None
    if previous:
        prior, manifest = sample_group(videos[1], 'clip1')
        observation = {'format': 'observation-fixture', 'text': 'Exact predecessor observation', 'audio_inspected': False}
        observation_ref = add(observation, 'observation')
        predecessor = {'id': str(uuid4()), 'run_id': selected['run_id'], 'clip_id': 'clip1', 'record': {
            'format': 'morpheus.clip_acceptance/v1', 'artifact': prior, 'observation_evidence': manifest,
            'observation': observation_ref}}
        continuity.update(previous_clip_artifact_id=prior['artifact_id'], observations=[observation],
            observation_artifacts=[observation_ref])
    if rejected:
        prior, manifest = sample_group(videos[2], 'clip2')
        observation = {'format': 'observation-fixture', 'text': 'Wrong gesture on rejected take', 'audio_inspected': False}
        observation_ref = add(observation, 'observation')
        candidate = {'format': 'ms.director_review/v1', 'stage': 'clips', 'target_id': 'clip2',
            'revision_stamp': {'original': 'revision'}, 'artifact_reference': prior,
            'acceptance': {'observation_reference': observation_ref, 'observation_evidence_reference': manifest}}
        review = {'id': str(uuid4()), 'run_id': selected['run_id'], 'stage': 'clips', 'target_id': 'clip2',
            'decision': 'rejected', 'reviewer_user_id': selected['user_id'], 'reason': 'Keep the exact intended gesture.',
            'candidate_reference': add(candidate), 'revision_stamp': candidate['revision_stamp']}
        continuity['rejected_take'] = {'artifact': prior, 'accepted': False, 'observation': observation,
            'owner_review_reason': review['reason']}
    task = {'PROJECT': {'project_id': selected['project_id']}, 'TARGET_CLIP': {'intent': {'clip_id': 'clip2'}},
        'CONTINUITY': continuity, 'MEDIA': {'temporal_evidence': temporal},
        'FULL_SOURCE': 'All original source words, voices and action. No normalization or truncation.'}
    instruction = 'Exact full director instruction.'
    task_json = canonical(task).decode()
    director = {'format': 'morpheus.video_director_input/v2', 'instruction': instruction,
        'instruction_sha256': sha(instruction.encode()), 'task_json': task_json, 'task_sha256': sha(task_json.encode()),
        'selections': [{'reference': ref, 'source_ids': ['source'], 'allowed_reference_roles': ['identity']} for ref in stills],
        'required_visual_artifact_ids': [ref['artifact_id'] for ref in stills],
        'attachments': images, 'video_sample_references': manifests,
        'board_provenance_references': [add({'format': 'board-fixture', 'all_source_relationships': ['exact board source']})]}
    selected['director_input_reference'] = add(director)
    selected['direction_reference'] = add({'format': 'direction-fixture', 'words': 'Exact renderer direction.'}, 'observation')
    input_ref = stills[0]
    raw = next(row['bytes'] for row in entries if row['reference'] == input_ref)
    uri = 'data:image/png;base64,'+base64.b64encode(raw).decode()
    compiled = {'format': 'ms.compiled-video/3.0.0', 'profile': {'provider': 'xai', 'api_field': 'reference_images'},
        'references': [{**input_ref, 'uri': uri, 'role': 'identity'}],
        'payload': {'reference_images': [{'url': uri}], 'prompt': 'Exact authored action and dialogue.', 'duration': 1},
        'renderer_projection': {'format': 'fixture-named-source-projection', 'catalog_snapshot': {'all': 'unabridged'},
            'authored_sources': [{'text': task['FULL_SOURCE']}]},
        'timing': {'target_duration_ms': 1000, 'maximum_returned_duration_ms': 1042}}
    compiled['request_digest'] = digest(compiled)
    selected['compiled_request_reference'] = add(compiled)
    selected['source_reference'] = add(videos[0], 'clip', 'video/mp4')
    current_measured, current_pngs = _decode(videos[0], (0, 500, 800), LIMITS)
    current_samples = {'format': 'morpheus.video_samples/v1', 'source': selected['source_reference'], 'clip_id': 'clip2',
        'measured_media': current_measured, 'audio_inspected': False,
        'samples': [{'timestamp_ms': timestamp, 'artifact': add(raw, 'video_sample', 'image/png')}
            for timestamp, raw in zip((0, 500, 800), current_pngs, strict=True)]}
    candidate = {'format': 'ms.director_review/v1', 'stage': 'clips', 'target_id': 'clip2',
        'revision_stamp': {'original': 'revision'}, 'artifact_reference': selected['source_reference'],
        'acceptance': {'artifact_reference': selected['source_reference'],
            'input_reference': selected['director_input_reference'], 'direction_reference': selected['direction_reference'],
            'request_reference': selected['compiled_request_reference'], 'video_attempt_id': str(uuid4()),
            'observation_reference': add({'format': 'current-observation-fixture', 'audio_inspected': False}, 'observation'),
            'observation_evidence_reference': add(current_samples),
            'predecessor_take_id': predecessor['id'] if predecessor else None}}
    selected['candidate_reference'] = add(candidate)
    return {'selected': selected, 'entries': entries, 'run': run, 'predecessor': predecessor, 'rejected_review': review}


def mutate_doc(data, ref, function):
    row = next(entry for entry in data['entries'] if entry['reference'] == ref)
    old_ref = deepcopy(ref)
    value = json.loads(row['bytes'])
    function(value)
    row['bytes'] = canonical(value)
    row['reference']['sha256'] = sha(row['bytes'])
    # References are shared in the synthetic fixture; replace embedded JSON
    # copies recursively to keep every changed fixture hash internally honest.
    def replace(value):
        if isinstance(value, dict):
            if all(value.get(key) == item for key, item in old_ref.items()):
                value.update(row['reference'])
            for item in value.values(): replace(item)
        elif isinstance(value, list):
            for item in value: replace(item)
    for entry in data['entries']:
        if entry is row or entry['reference']['media_type'] != 'application/json': continue
        value = json.loads(entry['bytes'])
        before = canonical(value)
        replace(value)
        if canonical(value) != before:
            entry['bytes'] = canonical(value)
            entry['reference']['sha256'] = sha(entry['bytes'])
    return value


def projected(data):
    return project_archive(**data)


def urls_for(value):
    result = []
    for ref in [row['reference'] for row in value['videos']] + value['images']:
        path = ref['durable_uri'].removeprefix('supabase://')
        claims = {'iat': 1000, 'exp': 87400, 'url': path}
        token = 'fixture.'+base64.urlsafe_b64encode(canonical(claims)).decode().rstrip('=')+'.signature'
        result.append({'reference': ref, 'issued_at': 1000, 'expires_at': 87400,
            'url': 'https://test.supabase.co/storage/v1/object/sign/'+path+'?token='+token})
    return result


@pytest.mark.parametrize('previous,rejected,count', [(False,False,1), (True,False,2), (False,True,2), (True,True,3)])
def test_exact_partition_preserves_originals_and_full_source_scopes(videos, previous, rejected, count):
    data = fixture(videos, previous=previous, rejected=rejected)
    original_bytes = {row['reference']['artifact_id']: row['bytes'] for row in data['entries']}
    value = projected(data)
    assert len(value['videos']) == count and len(value['images']) == 8
    partition = value['attachment_partition']
    assert [row['original_image_index'] for row in partition] == list(range(1, 9+3*(count-1)))
    assert len([row for row in partition if row['representation'] == 'verified_full_video_source']) == 3*(count-1)
    for item in value['videos'][1:]:
        assert item['sample_proof']['source_sha256'] == item['reference']['sha256']
        assert item['sample_proof']['samples'][-1]['pts_seconds'] == '5/6'
    compiled = value['semantic_context']['compiled_request']['compiled_fields']
    assert compiled['references'][0]['uri']['image_index'] == 1
    assert compiled['renderer_projection']['authored_sources'][0]['text'].startswith('All original source words')
    assert {row['reference']['artifact_id']: row['bytes'] for row in data['entries']} == original_bytes
    assert not value['automatic_acceptance'] and not value['provider_preprocessing_equivalence_verified']
    assert value['independent_audio_scope']['source_reference'] == data['selected']['source_reference']
    candidate_ref = data['selected']['candidate_reference']
    retained = value['source_rows']['current_candidate_original_json'].encode('utf-8')
    assert retained == original_bytes[candidate_ref['artifact_id']] and sha(retained) == candidate_ref['sha256']
    if rejected:
        candidate_ref = data['rejected_review']['candidate_reference']
        original = next(row['bytes'] for row in data['entries'] if row['reference'] == candidate_ref)
        retained = value['source_rows']['rejected_candidate_original_json'].encode('utf-8')
        assert retained == original and sha(retained) == candidate_ref['sha256']
    else:
        assert value['source_rows']['rejected_candidate_original_json'] is None


@pytest.mark.parametrize('fault', ['wrong_owner','wrong_run','wrong_take','unrequested_prior','wrong_reject_owner',
    'wrong_reject_target','not_rejected','wrong_reject_reason','missing_archive','corrupt_archive','unused_archive'])
def test_unbound_sources_fail_closed(videos, fault):
    data = fixture(videos, rejected=True)
    if fault == 'wrong_owner': data['run']['owner_user_id'] = 'someone-else'
    if fault == 'wrong_run': data['predecessor']['run_id'] = 'different-run'
    if fault == 'wrong_take': data['predecessor']['id'] = 'different-take'
    if fault == 'unrequested_prior': data['predecessor'] = None
    if fault == 'wrong_reject_owner': data['rejected_review']['reviewer_user_id'] = 'someone-else'
    if fault == 'wrong_reject_target': data['rejected_review']['target_id'] = 'clip3'
    if fault == 'not_rejected': data['rejected_review']['decision'] = 'approved'
    if fault == 'wrong_reject_reason': data['rejected_review']['reason'] = 'Another reason'
    if fault == 'missing_archive': data['entries'].pop(0)
    if fault == 'corrupt_archive': data['entries'][0]['bytes'] += b'changed'
    if fault == 'unused_archive':
        row = deepcopy(data['entries'][0]); row['reference']['artifact_id'] = str(uuid4()); data['entries'].append(row)
    with pytest.raises(AVAuditError): projected(data)


def test_eleven_remaining_original_stills_refused_without_dropping(videos):
    with pytest.raises(AVAuditError, match='ten-image'):
        projected(fixture(videos, still_count=11))


@pytest.mark.parametrize('fault', ['independent_role','annotation','source_id','extra_temporal_source'])
def test_extra_temporal_or_independent_sample_semantics_are_not_hidden(videos, fault):
    data = fixture(videos)
    def change(value):
        if fault == 'independent_role': value['attachments'][8]['allowed_reference_roles'] = ['identity']
        if fault == 'annotation': value['attachments'][8]['annotated'] = True
        if fault == 'source_id': value['attachments'][8]['source_ids'].append('independent-subject')
        if fault == 'extra_temporal_source':
            task = json.loads(value['task_json'])
            task['MEDIA']['temporal_evidence'].append({'source': 'unrequested'})
            value['task_json'] = canonical(task).decode()
            value['task_sha256'] = sha(value['task_json'].encode())
    mutate_doc(data, data['selected']['director_input_reference'], change)
    with pytest.raises(AVAuditError): projected(data)


def test_full_context_is_refused_before_request_if_it_exceeds_bound(videos):
    data = fixture(videos)
    def change(value):
        value['instruction'] = 'Exact unabridged semantic instruction. ' * 60_000
        value['instruction_sha256'] = sha(value['instruction'].encode())
    mutate_doc(data, data['selected']['director_input_reference'], change)
    value = projected(data)
    assert len(value['semantic_context']['director_input']['instruction']) > 2_000_000
    with pytest.raises(AVAuditError, match='no text was truncated'):
        build_request(value, media_urls=urls_for(value), origin='https://test.supabase.co')


@pytest.mark.parametrize('protection', ['selected', 'required', 'compiled'])
def test_sample_also_used_as_actual_still_remains_an_original_still(videos, protection):
    data = fixture(videos)
    director_ref = data['selected']['director_input_reference']
    director_row = next(row for row in data['entries'] if row['reference'] == director_ref)
    director = json.loads(director_row['bytes'])
    sample = projection.reference(director['attachments'][8])
    if protection == 'compiled':
        ref = data['selected']['compiled_request_reference']
        def add_compiled(value):
            raw = next(row['bytes'] for row in data['entries'] if row['reference'] == sample)
            uri = 'data:image/png;base64,'+base64.b64encode(raw).decode()
            value['references'].append({**sample, 'uri': uri, 'role': 'action_beat'})
            value['payload']['reference_images'].append({'url': uri})
        mutate_doc(data, ref, add_compiled)
    else:
        def protect(value):
            if protection == 'selected': value['selections'].append({'reference': sample})
            else: value['required_visual_artifact_ids'].append(sample['artifact_id'])
        mutate_doc(data, director_ref, protect)
    value = projected(data)
    assert len(value['images']) == 9 and value['images'][8] == sample
    assert value['attachment_partition'][8]['protected_renderer_or_independent_input']
    if protection == 'compiled':
        assert value['semantic_context']['compiled_request']['compiled_fields']['references'][1]['uri']['image_index'] == 9


def test_aggregate_bound_is_checked_without_trimming_source(videos, monkeypatch):
    data = fixture(videos, rejected=True)
    real = projection.reproduce_video_sample_pixels
    def inflated(*args):
        value = real(*args)
        value['full_media_evidence']['measured_media']['duration_ms'] = 15064
        return value
    # Deliberately changed full measurements contradict the original source first.
    monkeypatch.setattr(projection, 'reproduce_video_sample_pixels', inflated)
    with pytest.raises(AVAuditError, match='measured sample source'):
        projected(data)


@pytest.fixture(scope='module')
def audit_request(videos):
    value = projected(fixture(videos, rejected=True))
    return build_request(value, media_urls=urls_for(value), origin='https://test.supabase.co')


def test_profile_payload_and_worst_case_tariff_are_distinct_and_disabled(audit_request):
    base_before = deepcopy(profile(AV))
    value = prospective_profile()
    assert value['request_profile_id'] == MULTIVIDEO and not value['enabled']
    assert value['maximum_micro_usd'] == 5_800_000 and value['pair_maximum_micro_usd'] == 6_000_000
    assert audit_request['payload']['input']['video_fps'] == 24 and audit_request['payload']['input']['max_output_tokens'] == 4096
    assert len(audit_request['payload']['input']['videos']) == 3 and len(audit_request['payload']['input']['images']) == 8
    with pytest.raises(AVAuditError, match='prototype is disabled'):
        validate_request(audit_request, for_submission=True)
    assert profile(AV) == base_before
    receipt = {'model': value['model'], 'version': value['model_version'], 'status': 'succeeded',
        'metrics': {'token_input_count': 1_048_576, 'token_output_count': 65_536}}
    cost, basis = observed_prototype_cost(audit_request, receipt)
    assert cost == 5_373_952 and cost + value['additional_max_micro_usd'] == 5_800_000
    assert not basis['settlement_performed'] and basis['request_profile_id'] == MULTIVIDEO
    receipt['metrics']['token_input_count'] += 1
    with pytest.raises(AVAuditError, match='exceed'): observed_prototype_cost(audit_request, receipt)


def test_three_sources_cannot_exceed_the_combined_duration_cap_even_with_new_digest(audit_request):
    value = deepcopy(audit_request['projection'])
    for video in value['videos']:
        video['full_media_evidence']['measured_media']['duration_ms'] = 15_042
    value['projection_digest'] = digest({key: item for key, item in value.items() if key != 'projection_digest'})
    with pytest.raises(AVAuditError, match='aggregate duration'):
        build_request(value, media_urls=urls_for(value), origin='https://test.supabase.co')


@pytest.mark.parametrize('fault', ['order','fps','prompt','scope','image','profile','origin'])
def test_exact_request_cannot_be_reinterpreted_for_a_different_projection(audit_request, fault):
    value = deepcopy(audit_request)
    if fault == 'order': value['payload']['input']['videos'].reverse()
    if fault == 'fps': value['payload']['input']['video_fps'] = 1
    if fault == 'prompt': value['payload']['input']['prompt'] += 'changed'
    if fault == 'scope': value['video_scopes'][0]['role'] = 'accepted_predecessor'
    if fault == 'image': value['payload']['input']['images'].pop()
    if fault == 'profile': value['request_profile_id'] = AV
    if fault == 'origin': value['origin'] = 'https://other.supabase.co'
    with pytest.raises(ValueError): validate_request(value)


def report(audit_request, *, category='dialogue', index=1):
    scope = audit_request['video_scopes'][index-1]
    return {'findings': [{'category': category, 'description': 'The audible phrase is uncertain.', 'evidence': [{
        'video_index': index, 'role': scope['role'], 'source_sha256': scope['reference']['sha256'],
        'start_ms': 0, 'end_ms': 900}]}], 'limitations': ['Speaker labels are not verified identities.']}


def test_report_binds_exact_current_dialogue_and_two_local_continuity_intervals(audit_request):
    value = report(audit_request)
    outcome = report_for(audit_request, canonical(value))
    assert outcome['findings'] == value['findings'] and outcome['contract_warning'] is None
    assert not outcome['human_audio_heard'] and not outcome['automatic_acceptance']
    value['findings'][0]['category'] = 'continuity'
    value['findings'][0]['evidence'] += report(audit_request, category='visual', index=2)['findings'][0]['evidence']
    assert report_for(audit_request, canonical(value))['contract_warning'] is None


@pytest.mark.parametrize('fault', ['prior_dialogue','sha','role','past_end','nan','huge_integer','continuity_one','unknown_video'])
def test_ambiguous_or_impossible_report_preserves_only_warning(audit_request, fault):
    value = report(audit_request, index=2 if fault == 'prior_dialogue' else 1)
    evidence = value['findings'][0]['evidence'][0]
    if fault == 'sha': evidence['source_sha256'] = '0'*64
    if fault == 'role': evidence['role'] = 'rejected_target'
    if fault == 'past_end': evidence['end_ms'] = 1001
    if fault == 'nan': evidence['start_ms'] = float('nan')
    if fault == 'huge_integer': evidence['end_ms'] = 10**500
    if fault == 'continuity_one': value['findings'][0]['category'] = 'continuity'
    if fault == 'unknown_video': evidence['video_index'] = 4
    result = report_for(audit_request, json.dumps(value).encode())
    assert result['findings'] is None and result['contract_warning']


def test_cold_archive_reconstruction_requires_only_exact_copied_bytes(videos, tmp_path):
    data = fixture(videos, rejected=True)
    first = projected(data)
    # Offline immutable-store double; this is not hosted Supabase proof.
    objects = {row['reference']['sha256']: bytes(row['bytes']) for row in data.pop('entries')}
    index = first['archive_index']
    scratch = tmp_path / 'discarded.txt'; scratch.write_text('Disposable and not consulted on recovery')
    scratch.unlink()
    fresh = [{**item, 'bytes': objects[item['reference']['sha256']]} for item in index]
    second = projected({**deepcopy(data), 'entries': fresh})
    assert second == first
    compiled_ref = data['selected']['compiled_request_reference']
    assert sha(objects[compiled_ref['sha256']]) == compiled_ref['sha256']


@pytest.mark.asyncio
async def test_readonly_loader_authenticates_actual_rows_before_any_media_work(videos, monkeypatch):
    data = fixture(videos)
    selected = data['selected']
    candidate = json.loads(next(row['bytes'] for row in data['entries'] if row['reference'] == selected['candidate_reference']))
    compiled = json.loads(next(row['bytes'] for row in data['entries'] if row['reference'] == selected['compiled_request_reference']))
    attempt = {'id': candidate['acceptance']['video_attempt_id'], 'run_id': selected['run_id'], 'status': 'complete',
        'outcome': 'delivered', 'artifact_id': selected['source_reference']['artifact_id'], 'actual_micro_usd': 250000,
        'input_manifest': selected['compiled_request_reference'], 'request_digest': compiled['request_digest'],
        'provider_request_id': 'already-paid-id'}
    diagnostic = {'format': 'ms.media_contract_diagnostic/v1', 'request_digest': attempt['request_digest'],
        'output_reference': selected['source_reference'], 'contract_warnings': []}
    diagnostic_ref = {'artifact_id': str(uuid4()), 'sha256': sha(canonical(diagnostic)),
        'media_type': 'application/json', 'durable_uri': 'supabase://project-assets/diagnostic'}
    all_entries = data['entries'] + [{'reference': diagnostic_ref, 'role': 'observation', 'bytes': canonical(diagnostic)}]
    tables = {'morpheuswire_production_runs': [data['run']], 'morpheuswire_production_attempts': [attempt],
        'morpheuswire_media_item_charges': [{'project_id': selected['project_id'], 'user_id': selected['user_id'],
            'metadata': {'production_attempt_id': attempt['id'], 'cloud_artifact': selected['source_reference']},
            'actual_cost_usd': '0.25', 'status': 'settled', 'provider_request_id': 'already-paid-id'}],
        'morpheuswire_production_clip_acceptances': [data['predecessor']],
        'morpheuswire_media_contract_checks': [{'run_id': selected['run_id'], 'attempt_id': attempt['id'],
            'output_reference': selected['source_reference'], 'request_digest': attempt['request_digest'],
            'diagnostic_reference': diagnostic_ref, 'contract_warnings': []}]}
    class ReadOnlyDB:
        enabled = True
        async def select_rows(self, table, *, filters):
            def match(row):
                for key, value in filters.items():
                    if key == 'limit': continue
                    actual = row
                    for part in key.split('->>'):
                        actual = actual.get(part) if isinstance(actual, dict) else None
                    if str(actual) != value.removeprefix('eq.'): return False
                return True
            return deepcopy([row for row in tables[table] if match(row)])
        async def rpc(self, *args, **kwargs): raise AssertionError('No RPC or reservation authorized')
        async def _request(self, *args, **kwargs): raise AssertionError('No HTTP writes authorized')
    class ReadOnlyCloud:
        async def authorize(self, project, user):
            assert project == selected['project_id'] and user == selected['user_id']
        async def read(self, *, project_id, user_id, artifact_id, maximum_bytes):
            await self.authorize(project_id, user_id)
            item = next(row for row in all_entries if row['reference']['artifact_id'] == artifact_id)
            assert len(item['bytes']) <= maximum_bytes and sha(item['bytes']) == item['reference']['sha256']
            artifact = SimpleNamespace(reference=lambda: deepcopy(item['reference']),
                role=item['role'], media_type=item['reference']['media_type'])
            return artifact, bytes(item['bytes'])
        async def describe(self, **kwargs): return (await self.read(**kwargs))[0]
    client = ReadOnlyDB()
    reader = AVOperator(client); reader.cloud = ReadOnlyCloud()
    monkeypatch.setattr(loader, 'AVOperator', lambda client: reader)
    value = await loader.inspect_multivideo_source(client, selected=selected)
    assert value['provider_posts'] == 0 and not value['archive_published']
    assert len(value['projection']['images']) == 8
    attempt['status'] = 'submitted'
    monkeypatch.setattr(loader, 'project_archive', lambda **kwargs: pytest.fail('No decoding after unpaid source refusal'))
    with pytest.raises(AVAuditError, match='settled current renderer'):
        await loader.inspect_multivideo_source(client, selected=selected)
