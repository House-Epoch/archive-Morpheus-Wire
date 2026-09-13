import pytest

from pipeline.production.retry_policy import MAX_ATTEMPTS
from pipeline.production.spend_envelope import (
    SpendPlanError,
    build_spend_authorization,
    classify_spend_plan,
)


def test_current_spend_contract_is_the_normal_path():
    plan = build_spend_authorization(
        budget_revision='financial-1', tariff_revision='tariff-1',
        scene_ids=['scene-a'], authorized_micro_usd=100_000,
    )
    assert classify_spend_plan(plan) == 'current'


@pytest.mark.asyncio
async def test_python_sql_and_pinned_vendor_share_the_same_current_authorization():
    import json
    from pathlib import Path
    from pipeline.storyatom.budget_plan_adapter import story_atom_budget_plan
    from pipeline.storyatom.contracts import contract_call
    from pipeline.production.retry_policy import repair_retry_limit
    from pipeline.production.spend_envelope import remaining_video_timing
    expected = json.loads((Path(__file__).parent / 'fixtures/spend-authorization.json').read_text())
    actual = build_spend_authorization(budget_revision='budget-v1', tariff_revision='tariff-v1',
        scene_ids=['scene-a', 'scene-b'], authorized_micro_usd=5000)
    assert actual == expected  # Also consumed by the real PostgreSQL test suite.
    assert classify_spend_plan(actual) == 'current'
    adapted = story_atom_budget_plan(actual)
    await contract_call({'operation': 'validate', 'type': 'BudgetPlan', 'value': adapted})
    assert adapted['generated_video_ms_cap'] == actual['generated_video_ms_fuse']
    assert adapted['delivered_video_ms_cap'] == actual['delivered_video_ms_fuse']
    assert repair_retry_limit(actual) == 3
    assert remaining_video_timing(actual, {'generated_video_ms_cap': 0}, delivered_ms=0) == {
        'generated_ms': actual['generated_video_ms_fuse'], 'delivered_ms': actual['delivered_video_ms_fuse']}


def test_legacy_spending_cap_remains_readable():
    plan = {
        'budget_revision': 'legacy-1',
        'tariff_revision': 'tariff-1',
        'authorized_micro_usd': 5000000,
        'repair_hold_micro_usd': 100,
        'image_attempt_cap': 40,
        'video_attempt_cap': 20,
        'agent_call_cap': 30,
        'generated_video_ms_cap': 60000,
        'delivered_video_ms_cap': 60000,
        'per_image_attempt_cap': 4,
        'per_clip_attempt_cap': 4,
        'contract_repair_call_cap': 2,
        'semantic_replan_cap': 2,
        'upper_frames': 24,
        'scene_allocations': [{'scene_id': 'scene-a', 'minimum': 1, 'target': 6, 'maximum': 8}],
    }
    assert classify_spend_plan(plan) == 'legacy'


def test_missing_spend_data_is_an_explicit_block():
    with pytest.raises(SpendPlanError, match='required') as missing:
        classify_spend_plan(None)
    assert missing.value.code == 'production_plan_missing'
    with pytest.raises(SpendPlanError) as empty:
        classify_spend_plan({})
    assert empty.value.code == 'production_plan_missing'


def test_malformed_current_and_legacy_spend_are_explicit_blocks():
    current = build_spend_authorization(
        budget_revision='financial-1', tariff_revision='tariff-1',
        scene_ids=['scene-a'], authorized_micro_usd=100_000,
    )
    current['max_attempts'] = MAX_ATTEMPTS + 1
    with pytest.raises(SpendPlanError) as malformed_current:
        classify_spend_plan(current)
    assert malformed_current.value.code == 'production_plan_current_invalid'
    with pytest.raises(SpendPlanError) as unknown:
        classify_spend_plan({'format': 'ms.unknown/v0', 'authorized_micro_usd': 1})
    assert unknown.value.code == 'production_plan_unsupported_format'
    legacy = {
        'budget_revision': 'legacy-1',
        'tariff_revision': 'tariff-1',
        'authorized_micro_usd': 100,
        'repair_hold_micro_usd': 200,
        'image_attempt_cap': 1,
        'video_attempt_cap': 1,
        'agent_call_cap': 1,
        'generated_video_ms_cap': 0,
        'delivered_video_ms_cap': 0,
        'per_image_attempt_cap': 4,
        'per_clip_attempt_cap': 4,
        'contract_repair_call_cap': 1,
        'semantic_replan_cap': 1,
        'upper_frames': 6,
    }
    with pytest.raises(SpendPlanError) as hold:
        classify_spend_plan(legacy)
    assert hold.value.code == 'production_plan_legacy_invalid'


def test_python_create_and_revise_reject_legacy_budget_plan():
    from pipeline.production.budget import ProductionBudget
    from pipeline.production.spend_envelope import validate_spend_authorization

    legacy = {
        'budget_revision': 'legacy-1', 'tariff_revision': 'tariff-1',
        'authorized_micro_usd': 100, 'repair_hold_micro_usd': 0,
        'image_attempt_cap': 1, 'video_attempt_cap': 1, 'agent_call_cap': 1,
        'generated_video_ms_cap': 0, 'delivered_video_ms_cap': 0,
        'per_image_attempt_cap': 4, 'per_clip_attempt_cap': 4,
        'contract_repair_call_cap': 1, 'semantic_replan_cap': 1, 'upper_frames': 6,
    }
    with pytest.raises(ValueError, match='Production spend authorization format required'):
        validate_spend_authorization(legacy)
    assert 'validate_spend_authorization' in ProductionBudget.create.__code__.co_names
    assert 'validate_spend_authorization' in ProductionBudget.revise.__code__.co_names
