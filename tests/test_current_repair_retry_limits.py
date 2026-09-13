import pytest

from pipeline.production.retry_policy import repair_retry_limit


@pytest.mark.parametrize('purpose', ['contract_repair', 'semantic_replan'])
def test_current_plan_uses_three_retries_without_legacy_allocations(purpose):
    plan = {'format': 'ms.spend_authorization/v1', 'max_attempts': 4}
    assert repair_retry_limit(plan, purpose=purpose) == 3
    assert plan == {'format': 'ms.spend_authorization/v1', 'max_attempts': 4}


@pytest.mark.parametrize('limit', [0, 1, 2])
def test_legacy_limit_is_preserved(limit):
    assert repair_retry_limit({'contract_repair_call_cap': limit}) == limit


@pytest.mark.parametrize('plan', [None, {}, {'format': 'future'},
    {'format': 'ms.spend_authorization/v1'},
    {'format': 'ms.spend_authorization/v1', 'max_attempts': 5},
    {'format': 'ms.spend_authorization/v1', 'max_attempts': True},
    {'contract_repair_call_cap': True}, {'contract_repair_call_cap': -1}])
def test_invalid_plan_never_becomes_unlimited_repair(plan):
    with pytest.raises(ValueError):
        repair_retry_limit(plan)


@pytest.mark.parametrize('current', [False, True])
def test_duration_projection_uses_actual_limits_and_durable_counters(current):
    from pipeline.production.spend_envelope import remaining_video_timing
    plan = ({'format': 'ms.spend_authorization/v1', 'video_enabled': True,
        'generated_video_ms_fuse': 6000, 'delivered_video_ms_fuse': 5000} if current else
        {'generated_video_ms_cap': 6000, 'delivered_video_ms_cap': 5000})
    assert remaining_video_timing(plan, {'generated_video_ms_cap': 4200}, delivered_ms=4000) == {
        'generated_ms': 1800, 'delivered_ms': 1000}
    assert remaining_video_timing(plan, {'generated_video_ms_cap': 7000}, delivered_ms=6000) == {
        'generated_ms': 0, 'delivered_ms': 0}


def test_disabled_video_does_not_gain_duration_from_capability_fuses():
    from pipeline.production.spend_envelope import remaining_video_timing
    assert remaining_video_timing({'format': 'ms.spend_authorization/v1', 'video_enabled': False,
        'generated_video_ms_fuse': 6000, 'delivered_video_ms_fuse': 5000},
        {'generated_video_ms_cap': 0}, delivered_ms=0) == {'generated_ms': 0, 'delivered_ms': 0}


@pytest.mark.parametrize('field', ['authorized_micro_usd', 'runaway_request_fuse',
    'generated_video_ms_fuse', 'delivered_video_ms_fuse'])
def test_python_refuses_limits_that_cannot_be_stored_by_sql(field):
    from pipeline.production.spend_envelope import build_spend_authorization, validate_spend_authorization
    plan = build_spend_authorization(budget_revision='budget', tariff_revision='tariff',
        scene_ids=['scene'], authorized_micro_usd=1000)
    plan[field] = 2**63
    with pytest.raises(ValueError, match='database integer range'):
        validate_spend_authorization(plan)
