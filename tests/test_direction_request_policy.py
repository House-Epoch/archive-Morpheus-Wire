from copy import deepcopy
from uuid import uuid4

import pytest

from pipeline.directing.contract_version import DIRECTOR_V2
from pipeline.directing.frame_prompt_contract import FRAME_PROMPT_RELEASE, FRAME_PROMPT_POLICY
from pipeline.directing.prompts import DirectorInputError
from pipeline.directing.request_policy import POLICY, apply_request_policy
from pipeline.directing.sequential_contract import CACHE_LAYOUT
from pipeline.production.runs import ProductionRuns
from tests.test_ms_director_media import fixture
from tests.test_ms_production_runs import RunsDouble


@pytest.mark.parametrize('stage', ['FRAME', 'CLIP'])
def test_saved_policy_selects_exact_release_and_preserves_authored_reference_requirements(stage):
    task = {'CALL': {'agent_role': 'image_director' if stage == 'FRAME' else 'video_director',
                    'director_contract_version': DIRECTOR_V2, 'prompt_release': 'existing-video-release'},
            'TARGET_'+stage: {'intent': {'required_variant_ids': ['variant-a']}},
            'CATALOG': {'snapshot': {'entries': [{'kind': 'cast', 'variants': [
                {'variant_id': 'variant-a', 'component_ids': ['cast_a', 'age_adult', 'state_base', 'state_wet']}]}]}}}
    original = deepcopy(task)
    apply_request_policy(task, {'director_contract_version': DIRECTOR_V2, 'direction_request_policy': POLICY})
    assert task['CALL']['context_layout'] == CACHE_LAYOUT
    assert task['CALL']['required_reference_variant_ids'] == ['variant-a']
    assert task['CALL']['required_state_ids'] == ['state_base', 'state_wet']
    assert task['TARGET_'+stage] == original['TARGET_'+stage]
    if stage == 'FRAME':
        assert task['CALL']['prompt_release'] == FRAME_PROMPT_RELEASE
        assert task['CALL']['renderer_prompt_policy'] == FRAME_PROMPT_POLICY
    else:
        assert task['CALL']['prompt_release'] == 'existing-video-release'
        assert 'renderer_prompt_policy' not in task['CALL']


def test_historical_absence_preserves_request_bytes_and_unknown_policy_fails():
    task = {'CALL': {'prompt_release': 'historical'}}
    original = deepcopy(task)
    apply_request_policy(task, {})
    assert task == original
    with pytest.raises(DirectorInputError, match='Unsupported saved'):
        apply_request_policy(task, {'direction_request_policy': {**POLICY, 'context_layout': 'other'}})


@pytest.mark.asyncio
async def test_new_v2_creation_persists_policy_and_retry_preserves_it():
    db = RunsDouble()
    runs = ProductionRuns(db)
    stamp = fixture('context')['revision']
    stamp['budget_revision'] = db.plan['budget_revision']
    args = dict(project_id='test-project', user_id=db.user, run_id=str(uuid4()),
        authoring_revision='authoring-v1', plan=db.plan, revision_stamp=stamp,
        review_policy='automatic_clear_after_scene_opening', director_contract_version=DIRECTOR_V2)
    first = await runs.create(**args)
    assert first['context']['direction_request_policy'] == POLICY
    assert (await runs.create(**args))['context_reference'] == first['context_reference']
    # An archived v2 run predating the policy is not upgraded by a creation retry.
    db.run['context'].pop('direction_request_policy')
    legacy = await runs.create(**args)
    assert 'direction_request_policy' not in legacy['context']
