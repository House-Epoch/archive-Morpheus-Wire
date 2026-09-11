"""Current vs legacy repair eligibility; LOOK_APPEND type contract."""
from pipeline.production.repair_policy import (
    classify_look_failure,
    look_append_bible_issues,
    look_append_value_issues,
    map_reservation_failure,
    repair_authorization,
)
from pipeline.production.spend_envelope import SPEND_AUTHORIZATION_FORMAT, classify_spend_plan
from pipeline.production.retry_policy import MAX_ATTEMPTS


def test_current_spend_auth_allows_repair_without_repair_hold_key():
    plan = {'format': SPEND_AUTHORIZATION_FORMAT, 'max_attempts': MAX_ATTEMPTS}
    auth = repair_authorization(plan=plan, purpose='contract_repair')
    assert auth.allowed and auth.contract_kind == 'current' and auth.reason_code is None


def test_legacy_repair_hold_is_compatibility_only():
    allowed = repair_authorization(plan={'repair_hold_micro_usd': 12}, purpose='contract_repair')
    blocked = repair_authorization(plan={'repair_hold_micro_usd': 0}, purpose='contract_repair')
    missing = repair_authorization(plan={}, purpose='contract_repair')
    assert allowed.allowed and allowed.contract_kind == 'legacy'
    assert not blocked.allowed and blocked.reason_code == 'automatic_look_repair_budget_exhausted'
    assert not missing.allowed


def test_look_append_rejects_non_list_values():
    pointer = '/values/lighting_grammar'
    for value in ('dramatic side lighting', {'text': 'x'}, None, [['nested']], ['ok', 1]):
        issues = look_append_value_issues(value, pointer=pointer)
        assert issues and issues[0]['code'] == 'LOOK_APPEND'
    assert look_append_value_issues(['dramatic side lighting'], pointer=pointer) == []
    assert look_append_value_issues([], pointer=pointer)


def test_look_append_bible_missing_null_and_empty():
    assert look_append_bible_issues({'values': {}}) == []
    assert look_append_bible_issues({'values': {'lighting_grammar': None}})
    assert look_append_bible_issues({'values': {'lighting_grammar': []}}) == []
    assert look_append_bible_issues({'values': {'lighting_grammar': ['ok'], 'camera_grammar': 'handheld'}})


def test_look_append_override_requires_non_empty_list():
    bible = {'overrides': [{'operation': 'append', 'pointer': '/values/lighting_grammar',
        'value': 'Keep the lamp.'}]}
    assert look_append_bible_issues(bible)


def test_schema_only_failure_is_machine_repairable():
    checked = {'valid': False, 'issues': [{'code': 'LOOK_APPEND', 'pointer': '/values/lighting_grammar'}]}
    bible = {'values': {'lighting_grammar': 'dramatic'}, 'unresolved_decisions': []}
    result = classify_look_failure(checked, {'blocked': False}, bible)
    assert result['repairability'] == 'machine_repairable'
    assert result['repair_causes'] == ['visual_schema_invalid']


def test_reservation_failures_map_to_distinct_reasons():
    assert map_reservation_failure(RuntimeError('production_spending_limit')) == 'automatic_look_repair_spend_unavailable'
    assert map_reservation_failure(RuntimeError('production_target_attempt_limit')) == 'automatic_look_repair_attempt_limit_reached'
    assert map_reservation_failure(RuntimeError('production_attempt_or_duration_limit')) == 'automatic_look_repair_request_fuse_reached'


def test_hybrid_current_plan_with_repair_hold_is_invalid():
    from pipeline.production.spend_envelope import SpendPlanError, build_spend_authorization
    plan = build_spend_authorization(
        budget_revision='financial-1', tariff_revision='tariff-1',
        scene_ids=['scene-a'], authorized_micro_usd=100_000,
    )
    plan['repair_hold_micro_usd'] = 500000
    try:
        classify_spend_plan(plan)
    except SpendPlanError as exc:
        assert exc.code == 'production_plan_current_invalid'
    else:
        raise AssertionError('hybrid current plan must be rejected')
