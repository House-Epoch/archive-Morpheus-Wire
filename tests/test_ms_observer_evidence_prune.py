import pytest

from pipeline.directing.observed_state import FORMAT, schema_for_evidence, validate_observation


def test_observed_state_schema_lists_only_supplied_evidence_ids():
    schema = schema_for_evidence({'gen_1', 'plate_1'})
    claim_ids = schema['properties']['characters']['additionalProperties']['additionalProperties']
    assert claim_ids['properties']['evidence_artifact_ids']['items']['enum'] == ['gen_1', 'plate_1']
    assert schema['properties']['ending_evidence_artifact_ids']['items']['enum'] == ['gen_1', 'plate_1']


@pytest.mark.asyncio
async def test_unavailable_claim_evidence_is_rejected_without_mutation():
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
    original = value['observed_state']['characters']['cast_mara'].copy()
    with pytest.raises(ValueError, match='INVALID_SHAPE'):
        await validate_observation(value, require_state=True)
    assert value['observed_state']['characters']['cast_mara'] == original
