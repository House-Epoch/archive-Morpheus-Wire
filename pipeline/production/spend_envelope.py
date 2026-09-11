"""Server-owned financial envelope for a production run.

This is not a user or Director BudgetPlan. Scene rows exist only because the
pinned Story Atom ``BudgetPlan`` contract and live SQL still require them.
Targets are 1 per scene with unused slots in ``reserve_slots`` so the vendor
math holds; each scene maximum is the project upper bound so the envelope is
not a scene quota. Attempt fields are the canonical retry fuse, not allotments.
"""
from __future__ import annotations

from pipeline.production.retry_policy import MAX_ATTEMPTS

# 1 CR = $0.10 → micro-USD.
_MICRO_USD_PER_CREDIT = 100_000
_RUNAWAY_FUSE = 10_000
_VIDEO_MS_FUSE = 3_600_000


def credits_to_authorized_micro_usd(balance_credits: float) -> int:
    if balance_credits <= 0:
        return 0
    return max(1, int(float(balance_credits) * _MICRO_USD_PER_CREDIT))


def build_internal_spend_envelope(
    *,
    budget_revision: str,
    tariff_revision: str,
    scene_ids: list[str],
    desired_frame_count: int | None,
    authorized_micro_usd: int,
) -> dict:
    scenes = [str(item) for item in scene_ids if str(item).strip()]
    if not scenes:
        raise ValueError('Internal spend envelope requires authored scene ids')
    if type(authorized_micro_usd) is not int or authorized_micro_usd <= 0:
        raise ValueError('Wallet must fund at least one provider request')
    requested = desired_frame_count if type(desired_frame_count) is int and desired_frame_count >= 1 else len(scenes)
    requested = max(requested, len(scenes))
    # Same integer band as Story Atom frame_band(count, "banded").
    lower, upper = (9 * requested + 9) // 10, requested
    reserve = upper - len(scenes)
    allocations = [{'scene_id': scene_id, 'minimum': 1, 'target': 1, 'maximum': upper} for scene_id in scenes]
    return {
        'schema_version': '1.0.0',
        'budget_revision': budget_revision,
        'frame_mode': 'banded',
        'requested_frames': requested,
        'lower_frames': lower,
        'upper_frames': upper,
        'reserve_slots': reserve,
        'scene_allocations': allocations,
        'tariff_revision': tariff_revision,
        'authorized_micro_usd': authorized_micro_usd,
        'repair_hold_micro_usd': 0,
        'image_attempt_cap': _RUNAWAY_FUSE,
        'video_attempt_cap': _RUNAWAY_FUSE,
        'agent_call_cap': _RUNAWAY_FUSE,
        'generated_video_ms_cap': _VIDEO_MS_FUSE,
        'delivered_video_ms_cap': _VIDEO_MS_FUSE,
        'per_image_attempt_cap': MAX_ATTEMPTS,
        'per_clip_attempt_cap': MAX_ATTEMPTS,
        'contract_repair_call_cap': MAX_ATTEMPTS,
        'semantic_replan_cap': MAX_ATTEMPTS,
    }


def production_guidance(*, desired_frame_count: int | None, accepted_frames: int) -> dict:
    return {
        'desired_frame_count': desired_frame_count,
        'accepted_frames': accepted_frames,
    }
