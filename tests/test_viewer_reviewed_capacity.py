import copy

import pytest

from storyatom.waves.viewer_capacity import reviewed_compact_capacity


def fixture():
    args = dict(expected_events=484, ceiling=131072, receipt_hash='request', shared_prefix_hash='semantic')
    proof = dict(format='viewer.delta.v1', expected_events=484, output_ceiling=131072,
                 receipt_hash='request', shared_prefix_hash='semantic', provider='xai', model='grok-4.3',
                 measurement='xai.tokenize-text', samples=[
                     dict(original_sha256='a'*64, compact_sha256='b'*64, events=24, output_tokens=2079, lossless=True),
                     dict(original_sha256='c'*64, compact_sha256='d'*64, events=24, output_tokens=3772, lossless=True)])
    return proof, args


def test_measured_compact_margin_for_whole_orchid():
    proof, args = fixture()
    result = reviewed_compact_capacity(proof, **args)
    assert result['observed_rate_high_estimate'] == 76069
    assert result['safety_threshold'] == 104857
    assert result['fits_observed_rates'] is True


@pytest.mark.parametrize('field,value', [
    ('expected_events', 483), ('receipt_hash', 'stale'), ('shared_prefix_hash', 'changed'),
    ('output_ceiling', 128000), ('format', 'legacy'), ('model', 'other'), ('samples', []),
    ('measurement', 'bytes-divided-by-four'),
])
def test_changed_binding_or_unmeasured_evidence_refused(field, value):
    proof, args = fixture()
    proof[field] = value
    with pytest.raises(ValueError):
        reviewed_compact_capacity(proof, **args)


@pytest.mark.parametrize('field,value', [
    ('output_tokens', 21618), ('events', 0), ('lossless', False), ('compact_sha256', ''),
    ('output_tokens', True), ('original_sha256', 'a'*64),
])
def test_bad_sample_or_unsafe_capacity_refused(field, value):
    proof, args = fixture()
    proof['samples'][1][field] = value
    with pytest.raises(ValueError):
        reviewed_compact_capacity(proof, **args)
