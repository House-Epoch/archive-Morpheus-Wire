"""Observer provider envelopes must store the inner ArtifactObservation."""
import pytest

from pipeline.directing.observer import PaidObserver
from pipeline.directing.prompts import DirectorInputError


def _normalize(payload):
    return PaidObserver.__dict__['normalize_provider_payload'](None, payload)


def test_normalize_unwraps_ready_observer_envelope():
    body = {
        'observation_id': 'observation_1',
        'artifact_id': 'art_1',
        'intent_id': 'intent_1',
        'modality': 'still',
        'recommendation': 'review',
        'differences': [],
        'evidence': [],
    }
    envelope = {
        'agent_role': 'observer',
        'status': 'ready',
        'decision_summary': 'desk lamp matches; recommend review',
        'errors': [],
        'missing_ids': [],
        'result': body,
        'schema_version': '1.0.0',
        'context_id': 'context_1',
    }
    assert _normalize(envelope) == body


def test_normalize_keeps_bare_observation():
    body = {'observation_id': 'observation_1', 'artifact_id': 'art_1'}
    assert _normalize(body) is body


def test_normalize_rejects_unready_or_unknown_shapes():
    with pytest.raises(DirectorInputError, match='ready observer envelope'):
        _normalize({'agent_role': 'observer', 'status': 'blocked', 'result': {'observation_id': 'x'}})
    with pytest.raises(DirectorInputError, match='ArtifactObservation'):
        _normalize({'agent_role': 'observer', 'status': 'ready'})
