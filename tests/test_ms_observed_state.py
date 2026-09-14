from copy import deepcopy
import pytest
from pipeline.directing.observed_state import FORMAT, story_atom_observation, validate_observation
from pipeline.directing.prompts import DirectorInputError
from tests.test_ms_director_media import fixture


def observation():
    value = fixture('observation')
    evidence = value['evidence'][0]['artifact_id']
    value['observed_state'] = {'format': FORMAT, 'kind': 'frame',
        'characters': {}, 'props': {'prop_key': {'location': {
            'value': None, 'certainty': 'uncertain', 'evidence_artifact_ids': [evidence]}}},
        'camera': {}, 'lighting': {}, 'continuity': {},
        'uncertainties': ['Key location is obscured.'],
        'do_not_assume': ['The character touched the key.'], 'ending_evidence_artifact_ids': []}
    return value


@pytest.mark.asyncio
async def test_uncertainty_preserved_without_changing_story_atom_projection():
    value = observation()
    original = deepcopy(value)
    await validate_observation(value, require_state=True)
    assert value == original
    assert story_atom_observation(value) == fixture('observation')
    assert value['observed_state']['props']['prop_key']['location']['value'] is None


@pytest.mark.asyncio
async def test_missing_native_state_or_fabricated_evidence_rejected():
    with pytest.raises(DirectorInputError):
        await validate_observation(fixture('observation'), require_state=True)
    value = observation()
    value['observed_state']['props']['prop_key']['location']['evidence_artifact_ids'] = ['not_seen']
    with pytest.raises(DirectorInputError, match='Invalid Morpheus observed visual state'):
        await validate_observation(value)


@pytest.mark.asyncio
async def test_unknown_value_cannot_be_labeled_observed():
    value = observation()
    value['observed_state']['props']['prop_key']['location']['certainty'] = 'observed'
    with pytest.raises(DirectorInputError, match='Unknown observation'):
        await validate_observation(value)
