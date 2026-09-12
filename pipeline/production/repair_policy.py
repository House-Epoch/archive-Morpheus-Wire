"""Repair eligibility for current spend authorization vs legacy BudgetPlan.

``repair_hold_micro_usd`` is not repair authority on ``ms.spend_authorization/v1``.
Current runs may repair inside the existing wallet envelope; SQL reservation
enforces remaining spend, ``max_attempts``, and the runaway fuse. Legacy
in-flight BudgetPlan rows still require a positive repair hold.

The Story Atom adapter may emit ``repair_hold_micro_usd: 0`` for vendor
compatibility. Morpheus must never treat that adapter field as current-contract
denial.
"""
from __future__ import annotations

from dataclasses import dataclass

from pipeline.production.spend_envelope import SPEND_AUTHORIZATION_FORMAT

REPAIR_PURPOSES = frozenset({'contract_repair', 'semantic_replan'})

LOOK_APPEND_CODE = 'LOOK_APPEND'
LOOK_LOCKED_CODE = 'LOOK_LOCKED'


@dataclass(frozen=True)
class RepairAuthorization:
    allowed: bool
    reason_code: str | None
    contract_kind: str


def repair_authorization(*, plan: dict, purpose: str) -> RepairAuthorization:
    if purpose not in REPAIR_PURPOSES:
        raise ValueError('Repair purpose must be contract_repair or semantic_replan')
    if isinstance(plan, dict) and plan.get('format') == SPEND_AUTHORIZATION_FORMAT:
        return RepairAuthorization(allowed=True, reason_code=None, contract_kind='current')
    try:
        remaining = int((plan or {}).get('repair_hold_micro_usd') or 0)
    except (TypeError, ValueError):
        remaining = 0
    if remaining > 0:
        return RepairAuthorization(allowed=True, reason_code=None, contract_kind='legacy')
    return RepairAuthorization(
        allowed=False,
        reason_code='automatic_look_repair_budget_exhausted' if purpose == 'contract_repair'
        else 'automatic_repair_budget_exhausted',
        contract_kind='legacy',
    )


def look_append_value_issues(value, *, pointer: str, scope_id: str | None = None) -> list[dict]:
    """LOOK_APPEND requires a flat array of non-empty strings."""
    issue = {
        'code': LOOK_APPEND_CODE,
        'owner': 'visual_development',
        'severity': 'blocking',
        'pointer': pointer,
        'scope_id': scope_id,
        'message': 'Append requires an array of items for a declared appendable visual field, not a string or scalar.',
    }
    if not isinstance(value, list):
        return [issue]
    if not value:
        return [{**issue, 'message': 'Append requires a non-empty array of items for a declared appendable visual field.'}]
    for item in value:
        if not isinstance(item, str) or not item.strip() or isinstance(item, list):
            return [{**issue, 'message': 'Append array items must be non-empty strings.'}]
    return []


def look_append_bible_issues(bible: dict) -> list[dict]:
    issues = []
    values = bible.get('values') if isinstance(bible.get('values'), dict) else {}
    for field in ('lighting_grammar', 'camera_grammar'):
        if field not in values:
            continue
        value = values[field]
        pointer = f'/values/{field}'
        if not isinstance(value, list):
            issues.extend(look_append_value_issues(value, pointer=pointer))
            continue
        for item in value:
            if not isinstance(item, str) or not item.strip():
                issues.extend(look_append_value_issues(value, pointer=pointer))
                break
    overrides = bible.get('overrides') if isinstance(bible.get('overrides'), list) else []
    for index, row in enumerate(overrides):
        if not isinstance(row, dict) or str(row.get('operation', '')).lower() != 'append':
            continue
        pointer = str(row.get('pointer') or '')
        found = look_append_value_issues(
            row.get('value'), pointer=pointer or f'/overrides/{index}/value',
            scope_id=row.get('scope_id'))
        for item in found:
            item['override_index'] = index
        issues.extend(found)
    return issues


def classify_look_failure(checked: dict, capacity: dict, bible: dict) -> dict:
    causes: list[str] = []
    codes = {item.get('code') for item in (checked.get('issues') or []) if isinstance(item, dict)}
    if look_append_bible_issues(bible) or LOOK_APPEND_CODE in codes:
        causes.append('visual_schema_invalid')
    if not checked.get('valid') and (codes - {LOOK_APPEND_CODE}):
        causes.append('visual_preflight_invalid')
    if capacity.get('blocked'):
        causes.append('renderer_capacity_exceeded')
    if bible.get('unresolved_decisions'):
        causes.append('unresolved_decision')
    if 'renderer_capacity_exceeded' in causes:
        repairability = 'capability_blocked'
        reason_code = 'automatic_look_repair_capability_blocked'
    elif 'unresolved_decision' in causes or 'visual_preflight_invalid' in causes:
        repairability = 'human_input_required'
        reason_code = 'automatic_look_repair_requires_input'
    elif 'visual_schema_invalid' in causes:
        repairability = 'machine_repairable'
        reason_code = None
    else:
        repairability = 'machine_repairable'
        reason_code = None
    return {
        'repair_causes': causes,
        'repairability': repairability,
        'reason_code': reason_code,
    }


def unauthorized_unresolved_resolution(previous: dict | None, bible: dict) -> bool:
    if not previous:
        return False
    before = previous.get('unresolved_decisions') or []
    after = bible.get('unresolved_decisions') or []
    return any(decision not in after for decision in before)


def locks_changed(previous: dict | None, bible: dict) -> bool:
    if not previous:
        return False
    return previous.get('locks') != bible.get('locks')


def map_reservation_failure(exc: BaseException) -> str | None:
    text = str(exc)
    if 'production_spending_limit' in text:
        return 'automatic_look_repair_spend_unavailable'
    if 'production_repair_allowance_reserved' in text:
        return 'automatic_look_repair_spend_unavailable'
    if 'production_target_attempt_limit' in text or 'production_run_purpose_limit' in text:
        return 'automatic_look_repair_attempt_limit_reached'
    if 'production_attempt_or_duration_limit' in text:
        return 'automatic_look_repair_request_fuse_reached'
    return None


def look_repair_stop(*, authorization: RepairAuthorization, classification: dict) -> str | None:
    if classification['repairability'] == 'capability_blocked':
        return 'automatic_look_repair_capability_blocked'
    if classification['repairability'] == 'human_input_required':
        return 'automatic_look_repair_requires_input'
    if not authorization.allowed:
        return authorization.reason_code
    return None


def execution_repair_classification(result: dict) -> str | None:
    """Describe a stopped operation; this never grants a retry or reserves money."""
    if result.get('repair_classification') in {
            'contract_repair', 'provider_execution_repair', 'semantic_replan', 'capability_block'}:
        return result['repair_classification']
    reason = result.get('reason_code') or result.get('reason')
    if reason == 'capability_block':
        return 'capability_block'
    if (result.get('transport_failure_type') or result.get('status') == 'provider_failed'
            or (result.get('attempt') or {}).get('outcome') == 'provider_failed'
            or reason in {'provider_response_unavailable', 'provider_recovery_window_exhausted',
                'provider_storage_limit', 'provider_model_mismatch', 'provider_execution_failed'}):
        return 'provider_execution_repair'
    if (result.get('source_error', {}).get('system') == 'story_atom'
            or reason in {'paid_response_validation_failed', 'observation_validation_failed'}):
        return 'contract_repair'
    return None
