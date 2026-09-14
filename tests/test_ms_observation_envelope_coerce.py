"""Continuity must coerce ready observer envelopes before ArtifactObservation validate."""
import pytest
from pipeline.directing.observed_state import coerce_artifact_observation
from pipeline.directing.prompts import DirectorInputError


def test_coerce_ready_observer_envelope_in_place():
    body = {
        'observation_id': 'observation_1',
        'artifact_id': 'art_1',
        'intent_id': 'intent_1',
        'modality': 'still',
        'context_manifest_id': 'ctx_1',
        'recommendation': 'accept',
        'differences': [],
        'evidence': [{'artifact_id': 'art_1', 'evidence_id': 'ev1', 'description': 'x', 'timestamp_ms': None}],
        'facts': [],
        'uncertainties': [],
        'summary': 'ok',
        'schema_version': '1.0.0',
    }
    envelope = {
        'agent_role': 'observer',
        'status': 'ready',
        'decision_summary': 'ok',
        'errors': [],
        'missing_ids': [],
        'result': body,
        'schema_version': '1.0.0',
        'context_id': 'ctx_1',
    }
    out = coerce_artifact_observation(envelope)
    assert out is envelope
    assert envelope.get('observation_id') == 'observation_1'
    assert 'agent_role' not in envelope
    assert envelope['artifact_id'] == 'art_1'


def test_coerce_bare_observation_unchanged():
    body = {'observation_id': 'o1', 'artifact_id': 'a1'}
    assert coerce_artifact_observation(body) is body
    assert body == {'observation_id': 'o1', 'artifact_id': 'a1'}


def test_coerce_rejects_non_ready_envelope():
    with pytest.raises(DirectorInputError):
        coerce_artifact_observation({
            'agent_role': 'observer', 'status': 'blocked', 'result': {'observation_id': 'x'},
        })
