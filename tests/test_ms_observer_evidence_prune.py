import pytest

from pipeline.directing.observed_state import FORMAT, _prune_unavailable_claim_evidence


def test_prune_drops_unavailable_claim_evidence_and_empty_claims():
    value = {
        'evidence': [
            {'artifact_id': 'gen_1', 'evidence_id': 'ev1', 'description': 'still'},
        ],
        'observed_state': {
            'format': FORMAT,
            'kind': 'frame',
            'characters': {
                'cast_mara': {
                    'identity': {
                        'value': 'ok',
                        'certainty': 'observed',
                        'evidence_artifact_ids': ['gen_1', 'missing_plate'],
                    },
                    'wardrobe': {
                        'value': 'maybe',
                        'certainty': 'uncertain',
                        'evidence_artifact_ids': ['missing_plate'],
                    },
                }
            },
            'props': {},
            'camera': {},
            'lighting': {},
            'continuity': {},
            'uncertainties': ['x'],
            'do_not_assume': [],
            'ending_evidence_artifact_ids': [],
        },
    }
    _prune_unavailable_claim_evidence(value)
    props = value['observed_state']['characters']['cast_mara']
    assert props['identity']['evidence_artifact_ids'] == ['gen_1']
    assert 'wardrobe' not in props
