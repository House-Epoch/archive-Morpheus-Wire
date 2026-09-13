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


def remaining_video_timing(plan: dict, counters: dict, *, delivered_ms: int) -> dict:
    """Read capability fuses; persisted SQL counter names stay unchanged."""
    if plan.get('format') not in (None, '', SPEND_AUTHORIZATION_FORMAT):
        raise ValueError('Unsupported production duration contract')
    current = plan.get('format') == SPEND_AUTHORIZATION_FORMAT
    result = {}
    for kind, used in (('delivered', delivered_ms), ('generated', counters['generated_video_ms_cap'])):
        key = kind + '_video_ms_' + ('fuse' if current else 'cap')
        limit = plan.get(key)
        if type(limit) is not int or limit < 0 or type(used) is not int or used < 0:
            raise ValueError('Production duration limits and counters must be nonnegative integers')
        if current and plan.get('video_enabled') is not True:
            limit = 0
        result[kind + '_ms'] = max(0, limit - used)
    return result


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
    for key in ('authorized_micro_usd', 'max_attempts', 'runaway_request_fuse',
                'generated_video_ms_fuse', 'delivered_video_ms_fuse'):
        if plan[key] > 2**63 - 1:
            raise ValueError('Spend authorization exceeds the database integer range: ' + key)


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


def production_guidance(*, desired_frame_count: int | None, accepted_frames: int) -> dict:
    return {
        'desired_frame_count': desired_frame_count,
        'accepted_frames': accepted_frames,
    }
