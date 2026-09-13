"""Run policy cloud-manifest binding, independent of missing rolling bootstrap."""
from uuid import uuid4

import pytest

from pipeline.directing.sequential_contract import SequentialPolicy
from pipeline.production.runs import ProductionRuns, ProductionRunError
from tests.test_ms_production_runs import RunsDouble
from tests.test_ms_director_media import fixture


@pytest.mark.asyncio
async def test_selected_policy_is_in_immutable_cloud_context_and_restores_without_scratch():
    db = RunsDouble()
    stamp = fixture('context')['revision']
    stamp['budget_revision'] = db.plan['budget_revision']
    policy = SequentialPolicy(8, stamp['story_revision']).document()
    run = await ProductionRuns(db).create(project_id='test-project', user_id=db.user, run_id=str(uuid4()),
        authoring_revision='authoring-v1', plan=db.plan, revision_stamp=stamp,
        review_policy='automatic_clear_after_scene_opening', desired_frame_count=8, sequential_policy=policy)
    restored = await ProductionRuns(db)._json('test-project', db.user, run['context_reference'], 'manifest')
    assert restored['sequential_policy'] == policy
    assert restored == run['context']
    # A stored policy is not proof the scene-independent bootstrap exists.
    assert 'coverage' in restored['prerequisites']


@pytest.mark.asyncio
@pytest.mark.parametrize('budget,revision', [(9, 'story_v1'), (8, 'wrong-story')])
async def test_policy_cannot_change_initialization_target_or_story(budget, revision):
    db = RunsDouble()
    stamp = fixture('context')['revision']
    stamp['budget_revision'] = db.plan['budget_revision']
    with pytest.raises(ProductionRunError):
        await ProductionRuns(db).create(project_id='test-project', user_id=db.user, run_id=str(uuid4()),
            authoring_revision='authoring-v1', plan=db.plan, revision_stamp=stamp,
            review_policy='automatic_clear_after_scene_opening', desired_frame_count=8,
            sequential_policy=SequentialPolicy(budget, revision).document())
    db.rpc.assert_not_called()
