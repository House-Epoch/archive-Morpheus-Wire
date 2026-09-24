import pytest

from pipeline.production.retry_policy import MAX_ATTEMPTS
from pipeline.production.spend_envelope import (
    SpendPlanError,
    build_spend_authorization,
    classify_spend_plan,
    plan_contract_repair_call_cap,
    plan_delivered_video_ms_fuse,
    plan_generated_video_ms_fuse,
    plan_semantic_replan_cap,
    remaining_clip_timing_budget,
)


def test_current_spend_contract_is_the_normal_path():
    plan = build_spend_authorization(
        budget_revision='financial-1', tariff_revision='tariff-1',
        scene_ids=['scene-a'], authorized_micro_usd=100_000,
    )
    assert classify_spend_plan(plan) == 'current'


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

def test_plan_video_ms_fuses_read_current_spend_not_legacy_caps():
    plan = build_spend_authorization(
        budget_revision='financial-1', tariff_revision='tariff-1',
        scene_ids=['scene-a'], authorized_micro_usd=100_000,
        generated_video_ms_fuse=90_000, delivered_video_ms_fuse=80_000,
    )
    assert 'delivered_video_ms_cap' not in plan
    assert 'generated_video_ms_cap' not in plan
    assert plan_generated_video_ms_fuse(plan) == 90_000
    assert plan_delivered_video_ms_fuse(plan) == 80_000
    disabled = build_spend_authorization(
        budget_revision='financial-1', tariff_revision='tariff-1',
        scene_ids=['scene-a'], authorized_micro_usd=100_000, video_enabled=False,
        generated_video_ms_fuse=0, delivered_video_ms_fuse=0,
    )
    assert plan_generated_video_ms_fuse(disabled) == 0
    assert plan_delivered_video_ms_fuse(disabled) == 0


def test_plan_video_ms_fuses_still_read_legacy_budget_plan_caps():
    legacy = {
        'budget_revision': 'legacy-1', 'tariff_revision': 'tariff-1',
        'authorized_micro_usd': 5000000, 'repair_hold_micro_usd': 100,
        'image_attempt_cap': 40, 'video_attempt_cap': 20, 'agent_call_cap': 30,
        'generated_video_ms_cap': 60000, 'delivered_video_ms_cap': 55000,
        'per_image_attempt_cap': 4, 'per_clip_attempt_cap': 4,
        'contract_repair_call_cap': 2, 'semantic_replan_cap': 2, 'upper_frames': 24,
        'scene_allocations': [{'scene_id': 'scene-a', 'minimum': 1, 'target': 6, 'maximum': 8}],
    }
    assert classify_spend_plan(legacy) == 'legacy'
    assert plan_generated_video_ms_fuse(legacy) == 60_000
    assert plan_delivered_video_ms_fuse(legacy) == 55_000


def test_remaining_clip_timing_budget_uses_spend_authorization_fuses():
    plan = build_spend_authorization(
        budget_revision='financial-1', tariff_revision='tariff-1',
        scene_ids=['scene-a'], authorized_micro_usd=100_000,
        generated_video_ms_fuse=30_000, delivered_video_ms_fuse=25_000,
    )
    slots = [
        {'clip_id': 'clip-1', 'generated_media_id': 'take-1',
         'generated_media': {'record': {'delivery': {'start_ms': 0, 'end_ms': 4000}}}},
        {'clip_id': 'clip-2', 'generated_media_id': None},
        {'clip_id': 'clip-3', 'generated_media_id': None},
    ]
    # Counters keep the legacy key name even under current spend authorization.
    remaining = remaining_clip_timing_budget(
        plan=plan, counters={'generated_video_ms_cap': 7_000}, slots=slots)
    assert remaining == {
        'delivered_ms': 21_000,
        'generated_ms': 23_000,
        'remaining_clip_ids': ['clip-2', 'clip-3'],
    }


def test_remaining_clip_timing_budget_does_not_keyerror_on_current_plan():
    """Regression for orchid clips stall: budget['plan']['delivered_video_ms_cap']."""
    plan = build_spend_authorization(
        budget_revision='financial-orchid', tariff_revision='tariff-1',
        scene_ids=['scene-a'], authorized_micro_usd=100_000,
    )
    remaining = remaining_clip_timing_budget(
        plan=plan, counters={'generated_video_ms_cap': 0},
        slots=[{'clip_id': f'clip-{i}', 'generated_media_id': None} for i in range(1, 24)])
    assert remaining['delivered_ms'] == plan['delivered_video_ms_fuse']
    assert remaining['generated_ms'] == plan['generated_video_ms_fuse']
    assert len(remaining['remaining_clip_ids']) == 23


def test_plan_repair_caps_read_current_max_attempts_not_budget_plan_keys():
    """Regression for orchid #827: compile_with_repairs KeyError contract_repair_call_cap."""
    plan = build_spend_authorization(
        budget_revision='financial-orchid', tariff_revision='tariff-1',
        scene_ids=['scene-a'], authorized_micro_usd=100_000,
    )
    assert 'contract_repair_call_cap' not in plan
    assert 'semantic_replan_cap' not in plan
    assert plan_contract_repair_call_cap(plan) == MAX_ATTEMPTS
    assert plan_semantic_replan_cap(plan) == MAX_ATTEMPTS
    assert plan_contract_repair_call_cap(plan) == plan['max_attempts']


def test_plan_repair_caps_still_read_legacy_budget_plan_keys():
    legacy = {
        'budget_revision': 'legacy-1', 'tariff_revision': 'tariff-1',
        'authorized_micro_usd': 5000000, 'repair_hold_micro_usd': 100,
        'image_attempt_cap': 40, 'video_attempt_cap': 20, 'agent_call_cap': 30,
        'generated_video_ms_cap': 60000, 'delivered_video_ms_cap': 55000,
        'per_image_attempt_cap': 4, 'per_clip_attempt_cap': 4,
        'contract_repair_call_cap': 2, 'semantic_replan_cap': 3, 'upper_frames': 24,
        'scene_allocations': [{'scene_id': 'scene-a', 'minimum': 1, 'target': 6, 'maximum': 8}],
    }
    assert classify_spend_plan(legacy) == 'legacy'
    assert plan_contract_repair_call_cap(legacy) == 2
    assert plan_semantic_replan_cap(legacy) == 3


def test_spend_auth_max_attempts_is_per_target_retry_fuse_not_run_wide_allotment():
    """Orchid purpose_limit: ADR-013 max_attempts bounds one target, not the run.

    SQL production_run_purpose_limit must not apply max_attempts run-wide for
    ms.spend_authorization/v1 (see 20260914160000). Python readers still expose
    the per-target fuse for compile_with_repairs loop bounds.
    """
    plan = build_spend_authorization(
        budget_revision='financial-orchid', tariff_revision='tariff-1',
        scene_ids=['scene-a'], authorized_micro_usd=100_000,
    )
    assert plan['format'] == 'ms.spend_authorization/v1'
    assert plan['max_attempts'] == MAX_ATTEMPTS
    # Per-target fuse available to runtime loops.
    assert plan_contract_repair_call_cap(plan) == MAX_ATTEMPTS
    # Spend auth forbids inventing a separate run-wide repair allotment field.
    assert 'contract_repair_call_cap' not in plan
