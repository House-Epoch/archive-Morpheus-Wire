"""Server-owned spend authorization for a production run.

This is financial and retry infrastructure, not a creative BudgetPlan.
Scene IDs are a roster. ``max_attempts`` is the canonical retry fuse.
Story Atom still validates ``BudgetPlan`` on its own owner contracts; convert
only at that vendor boundary via ``pipeline.storyatom.budget_plan_adapter``.
"""
from __future__ import annotations

from pipeline.production.retry_policy import MAX_ATTEMPTS

SPEND_AUTHORIZATION_FORMAT = 'ms.spend_authorization/v1'
# 1 CR = $0.10 → micro-USD.
_MICRO_USD_PER_CREDIT = 100_000
RUNAWAY_REQUEST_FUSE = 10_000
VIDEO_MS_FUSE = 3_600_000


def credits_to_authorized_micro_usd(balance_credits: float) -> int:
    if balance_credits <= 0:
        return 0
    return max(1, int(float(balance_credits) * _MICRO_USD_PER_CREDIT))


def scene_ids_from_authorization(plan: dict) -> list[str]:
    if isinstance(plan.get('scene_ids'), list) and plan['scene_ids']:
        return [str(item) for item in plan['scene_ids'] if str(item).strip()]
    rows = plan.get('scene_allocations') if isinstance(plan.get('scene_allocations'), list) else []
    return [str(row['scene_id']) for row in rows if isinstance(row, dict) and str(row.get('scene_id', '')).strip()]


CURRENT_SPEND_FORBIDDEN_FIELDS = frozenset({
    'scene_allocations', 'requested_frames', 'lower_frames', 'upper_frames', 'reserve_slots',
    'image_attempt_cap', 'video_attempt_cap', 'agent_call_cap', 'per_image_attempt_cap',
    'per_clip_attempt_cap', 'repair_hold_micro_usd', 'contract_repair_call_cap', 'semantic_replan_cap',
    'generated_video_ms_cap', 'delivered_video_ms_cap',
})
LEGACY_SPEND_FIELDS = (
    'authorized_micro_usd', 'repair_hold_micro_usd',
    'image_attempt_cap', 'video_attempt_cap', 'agent_call_cap', 'generated_video_ms_cap',
    'delivered_video_ms_cap', 'per_image_attempt_cap', 'per_clip_attempt_cap',
    'contract_repair_call_cap', 'semantic_replan_cap', 'upper_frames',
)


class SpendPlanError(ValueError):
    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(message)


def classify_spend_plan(plan: object) -> str:
    """Classify persisted production financial JSON without rewriting it.

    ``current`` is the only shape new runs may mint. Legacy BudgetPlan rows
    remain readable. Missing or malformed plans are explicit blocks, never
    unlimited authorization.
    """
    if not isinstance(plan, dict) or not plan:
        raise SpendPlanError('production_plan_missing', 'Production spend data is required')
    fmt = plan.get('format')
    if fmt == SPEND_AUTHORIZATION_FORMAT:
        try:
            validate_spend_authorization(plan)
        except ValueError as exc:
            raise SpendPlanError('production_plan_current_invalid', str(exc)) from exc
        return 'current'
    if fmt not in (None, '') and fmt != SPEND_AUTHORIZATION_FORMAT:
        raise SpendPlanError('production_plan_unsupported_format', 'Unknown production spend contract')
    missing = [field for field in LEGACY_SPEND_FIELDS if not str(plan.get(field, '')).isdigit()]
    if missing == list(LEGACY_SPEND_FIELDS):
        raise SpendPlanError('production_plan_missing', 'Production spend data is required')
    if missing:
        raise SpendPlanError('production_plan_legacy_invalid', 'Legacy spending cap is incomplete: ' + missing[0])
    if not str(plan.get('budget_revision') or '').strip() or not str(plan.get('tariff_revision') or '').strip():
        raise SpendPlanError('production_plan_legacy_invalid', 'Legacy spending cap requires revision identity')
    if int(plan['repair_hold_micro_usd']) > int(plan['authorized_micro_usd']):
        raise SpendPlanError('production_plan_legacy_invalid', 'Legacy repair hold exceeds authorized spend')
    return 'legacy'


def validate_spend_authorization(plan: dict) -> None:
    if not isinstance(plan, dict) or plan.get('format') != SPEND_AUTHORIZATION_FORMAT:
        raise ValueError('Production spend authorization format required')
    if not str(plan.get('budget_revision') or '').strip() or not str(plan.get('tariff_revision') or '').strip():
        raise ValueError('Spend authorization requires revision identity')
    if type(plan.get('authorized_micro_usd')) is not int or plan['authorized_micro_usd'] <= 0:
        raise ValueError('Wallet must fund at least one provider request')
    if type(plan.get('max_attempts')) is not int or plan['max_attempts'] != MAX_ATTEMPTS:
        raise ValueError('Spend authorization must use the canonical retry policy')
    if type(plan.get('runaway_request_fuse')) is not int or plan['runaway_request_fuse'] < 1:
        raise ValueError('Runaway request fuse required')
    if type(plan.get('video_enabled')) is not bool:
        raise ValueError('Spend authorization must declare whether video capability applies')
    for key in ('generated_video_ms_fuse', 'delivered_video_ms_fuse'):
        if type(plan.get(key)) is not int or plan[key] < 0:
            raise ValueError('Video duration fuses are capability limits, not allotments')
    if not scene_ids_from_authorization(plan):
        raise ValueError('Spend authorization requires authored scene ids')
    forbidden = CURRENT_SPEND_FORBIDDEN_FIELDS
    if forbidden & set(plan):
        raise ValueError('Spend authorization must not carry creative allocation fields')


def build_spend_authorization(
    *,
    budget_revision: str,
    tariff_revision: str,
    scene_ids: list[str],
    authorized_micro_usd: int,
    video_enabled: bool = True,
    runaway_request_fuse: int = RUNAWAY_REQUEST_FUSE,
    generated_video_ms_fuse: int = VIDEO_MS_FUSE,
    delivered_video_ms_fuse: int = VIDEO_MS_FUSE,
) -> dict:
    scenes = [str(item) for item in scene_ids if str(item).strip()]
    if not scenes:
        raise ValueError('Spend authorization requires authored scene ids')
    value = {
        'format': SPEND_AUTHORIZATION_FORMAT,
        'budget_revision': budget_revision,
        'tariff_revision': tariff_revision,
        'authorized_micro_usd': authorized_micro_usd,
        'scene_ids': scenes,
        'max_attempts': MAX_ATTEMPTS,
        'video_enabled': video_enabled,
        'runaway_request_fuse': runaway_request_fuse,
        'generated_video_ms_fuse': generated_video_ms_fuse,
        'delivered_video_ms_fuse': delivered_video_ms_fuse,
    }
    validate_spend_authorization(value)
    return value


def plan_generated_video_ms_fuse(plan: dict) -> int:
    """Duration fuse for generated video; mirrors SQL morpheuswire_plan_video_ms_fuse.

    Current spend authorization stores ``generated_video_ms_fuse``. Legacy
    BudgetPlan rows still expose ``generated_video_ms_cap``. Counters keep the
    legacy key name either way.
    """
    if not isinstance(plan, dict):
        return 0
    if plan.get('format') == SPEND_AUTHORIZATION_FORMAT:
        if plan.get('video_enabled') is not True:
            return 0
        return int(plan['generated_video_ms_fuse'])
    value = plan.get('generated_video_ms_fuse', plan.get('generated_video_ms_cap', 0))
    return int(value or 0)


def plan_delivered_video_ms_fuse(plan: dict) -> int:
    """Delivered-video duration fuse for current spend auth or legacy BudgetPlan."""
    if not isinstance(plan, dict):
        return 0
    if plan.get('format') == SPEND_AUTHORIZATION_FORMAT:
        if plan.get('video_enabled') is not True:
            return 0
        return int(plan['delivered_video_ms_fuse'])
    value = plan.get('delivered_video_ms_fuse', plan.get('delivered_video_ms_cap', 0))
    return int(value or 0)


def remaining_clip_timing_budget(*, plan: dict, counters: dict, slots: list) -> dict:
    """Automatic-clear clip continuity remaining generated/delivered ms.

    Reads duration limits from the live production plan shape (fuse or legacy
    cap). Does not invent BudgetPlan fields onto spend authorization.
    """
    delivered = 0
    for slot in slots:
        if not slot.get('generated_media_id'):
            continue
        fact = slot.get('generated_media') or {}
        record = fact.get('record') if isinstance(fact.get('record'), dict) else fact
        delivery = record.get('delivery') or {}
        delivered += int(delivery.get('end_ms', 0)) - int(delivery.get('start_ms', 0))
    return {
        'delivered_ms': max(0, plan_delivered_video_ms_fuse(plan) - delivered),
        'generated_ms': max(0, plan_generated_video_ms_fuse(plan)
            - int(counters['generated_video_ms_cap'])),
        'remaining_clip_ids': [slot['clip_id'] for slot in slots
                               if not slot.get('generated_media_id')],
    }


def plan_contract_repair_call_cap(plan: dict) -> int:
    """Per-target contract-repair retry fuse; mirrors SQL morpheuswire_plan_max_attempts.

    Current spend authorization stores ``max_attempts`` as the ADR-013 canonical
    **per-target** retry fuse (used by ``compile_with_repairs`` loop bounds and
    SQL ``production_target_attempt_limit``). It is not a run-wide repair
    allotment — owner remints on other targets must not exhaust clip repairs.
    Legacy BudgetPlan rows still expose run-wide ``contract_repair_call_cap``.
    Does not invent BudgetPlan fields onto spend authorization.
    """
    if not isinstance(plan, dict):
        return 0
    if plan.get('format') == SPEND_AUTHORIZATION_FORMAT:
        return int(plan['max_attempts'])
    value = plan.get('contract_repair_call_cap', 0)
    return int(value or 0)


def plan_semantic_replan_cap(plan: dict) -> int:
    """Per-target semantic-replan retry fuse; mirrors SQL morpheuswire_plan_max_attempts.

    Current spend authorization uses ``max_attempts`` as the per-target retry
    fuse. Legacy BudgetPlan rows still expose run-wide ``semantic_replan_cap``.
    """
    if not isinstance(plan, dict):
        return 0
    if plan.get('format') == SPEND_AUTHORIZATION_FORMAT:
        return int(plan['max_attempts'])
    value = plan.get('semantic_replan_cap', 0)
    return int(value or 0)


def production_guidance(*, desired_frame_count: int | None, accepted_frames: int) -> dict:
    return {
        'desired_frame_count': desired_frame_count,
        'accepted_frames': accepted_frames,
    }
