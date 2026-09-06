"""Binary transport projection never removes semantic text or changes originals."""
import base64
import hashlib
from copy import deepcopy

import pytest

from pipeline.directing.av_context import compiled_context
from pipeline.directing.av_profiles import AVAuditError
from pipeline.production.board import canonical


def fixture(*, version='3.0.0', provider='xai', api_field='reference_images'):
    raw = b'Synthetic image bytes; this unit test does not claim media decoding.'
    reference = {'artifact_id': 'image-fixture', 'sha256': hashlib.sha256(raw).hexdigest(),
        'media_type': 'image/png', 'durable_uri': 'supabase://fixture/original'}
    uri = 'data:image/png;base64,'+base64.b64encode(raw).decode()
    slots = [{'url': uri}] if provider == 'xai' else [uri]
    payload = {'prompt': 'Every original word: "Do not move the key."', 'duration': 4,
        'reference_images': slots} if api_field == 'reference_images' else {'prompt': 'Exact words.', 'image': slots[0]}
    compiled = {'format': 'ms.compiled-video/'+version, 'references': [{**reference, 'uri': uri, 'role': 'opening_anchor'}],
        'profile': {'provider': provider, 'api_field': api_field}, 'request_digest': 'original-digest',
        'payload': {'input': payload} if provider == 'replicate' else payload,
        'timing': {'target_duration_ms': 4000, 'returned_duration_ms': 4042},
        'output_geometry_policy': {'expected_width': 1280, 'expected_height': 720}}
    if version == '3.0.0':
        compiled['renderer_projection'] = {'catalog_snapshot': {'full': 'Mara and Ivo'},
            'authored_sources': [{'object_id': 'scene', 'text': 'All authored dialogue and details.'}],
            'semantic_body': {'text': uri+' This semantic string must not be rewritten.'}}
    source = {'artifact_id': 'compiled-fixture', 'sha256': hashlib.sha256(canonical(compiled)).hexdigest(),
        'media_type': 'application/json', 'durable_uri': 'supabase://fixture/compiled'}
    return compiled, source, [reference]


@pytest.mark.parametrize('version,provider,field', [('2.0.0','xai','image'), ('3.0.0','xai','reference_images'),
    ('2.0.0','replicate','image'), ('3.0.0','replicate','reference_images')])
def test_only_declared_binary_slots_change_and_full_semantics_round_trip(version, provider, field):
    original, source, references = fixture(version=version, provider=provider, api_field=field)
    before = canonical(original)
    projected = compiled_context(original, source, references)
    assert canonical(original) == before and projected['original_reference'] == source
    restored = deepcopy(projected['compiled_fields'])
    for path in projected['replaced_paths']:
        left, right = restored, original
        for key in path[:-1]:
            left, right = left[key], right[key]
        binding = left[path[-1]]
        assert binding['reference'] == references[0] and binding['image_index'] == 1
        assert binding['original_uri_sha256'] == hashlib.sha256(right[path[-1]].encode()).hexdigest()
        left[path[-1]] = right[path[-1]]
    assert canonical(restored) == before
    assert projected['compiled_fields']['timing'] == original['timing']
    if 'renderer_projection' in original:
        assert projected['compiled_fields']['renderer_projection'] == original['renderer_projection']


@pytest.mark.parametrize('fault', ['missing_binding', 'wrong_pixels', 'wrong_slot', 'unknown_format'])
def test_unbound_or_changed_binary_transport_is_never_silently_removed(fault):
    original, source, references = fixture()
    if fault == 'missing_binding': references = []
    if fault == 'wrong_pixels': original['references'][0]['sha256'] = '0'*64
    if fault == 'wrong_slot': original['payload']['reference_images'][0]['url'] += 'changed'
    if fault == 'unknown_format': original['format'] = 'future-unknown'
    with pytest.raises(AVAuditError):
        compiled_context(original, source, references)
