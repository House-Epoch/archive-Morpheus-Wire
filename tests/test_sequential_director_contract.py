from pipeline.production.retry_policy import (
    DEFAULT_MAX_RETRIES,
    MAX_ATTEMPTS,
    can_retry_after_failure,
    can_start_attempt,
    retry_index_for_attempt,
)
from pipeline.production.spend_envelope import (
    build_internal_spend_envelope,
    credits_to_authorized_micro_usd,
    production_guidance,
)


def test_retry_policy_is_three_retries_after_the_first_attempt():
    assert DEFAULT_MAX_RETRIES == 3
    assert MAX_ATTEMPTS == 4
    assert retry_index_for_attempt(1) == 0
    assert can_start_attempt(4) and not can_start_attempt(5)
    assert can_retry_after_failure(attempts_already_used=1, reason='provider_timeout')
    assert can_retry_after_failure(attempts_already_used=3, reason='invalid_renderer_output')
    assert not can_retry_after_failure(attempts_already_used=4, reason='provider_timeout')
    assert not can_retry_after_failure(attempts_already_used=1, reason='want_another_look')


def test_spend_envelope_is_wallet_funded_guidance_not_scene_quotas():
    plan = build_internal_spend_envelope(
        budget_revision='financial-1', tariff_revision='tariff-1',
        scene_ids=['scene-a', 'scene-b'], desired_frame_count=30,
        authorized_micro_usd=credits_to_authorized_micro_usd(40),
    )
    assert plan['requested_frames'] == 30
    assert plan['repair_hold_micro_usd'] == 0
    assert plan['per_image_attempt_cap'] == MAX_ATTEMPTS
    assert {row['target'] for row in plan['scene_allocations']} == {1}
    assert all(row['maximum'] == plan['upper_frames'] for row in plan['scene_allocations'])
    assert plan['reserve_slots'] == plan['upper_frames'] - 2
    assert production_guidance(desired_frame_count=30, accepted_frames=17) == {
        'desired_frame_count': 30, 'accepted_frames': 17,
    }
    notes = production_guidance(desired_frame_count=30, accepted_frames=17)
    assert 'scene_budget' not in notes and 'attempts_remaining' not in notes
    assert 'repair_reserve' not in notes
