"""Vendor-pin adapter only.

Story Atom owner contracts still validate ``BudgetPlan``. Morpheus must not
treat that schema as production architecture. Call this immediately before
``contract_call`` into Story Atom, never from Studio or Director output.

Current ``ms.spend_authorization/v1`` has no repair reserve. This adapter still
emits ``repair_hold_micro_usd: 0`` plus retry fuses so the vendor schema is
complete. That zero is vendor padding. Morpheus repair eligibility uses
``pipeline.production.repair_policy.repair_authorization`` against the live
spend authorization, never this translated hold.
"""
from __future__ import annotations

from pipeline.production.retry_policy import MAX_ATTEMPTS
from pipeline.production.spend_envelope import (
    SPEND_AUTHORIZATION_FORMAT,
    scene_ids_from_authorization,
)


def story_atom_budget_plan(authorization: dict) -> dict:
    if authorization.get('format') != SPEND_AUTHORIZATION_FORMAT:
        return authorization
    scenes = scene_ids_from_authorization(authorization)
    requested = max(len(scenes), 1)
    allocations = [{'scene_id': scene_id, 'minimum': 1, 'target': 1, 'maximum': 1} for scene_id in scenes]
    fuse = authorization['runaway_request_fuse']
    video_fuse = authorization['generated_video_ms_fuse'] if authorization['video_enabled'] else 0
    delivered = authorization['delivered_video_ms_fuse'] if authorization['video_enabled'] else 0
    return {
        'schema_version': '1.0.0',
        'budget_revision': authorization['budget_revision'],
        'frame_mode': 'exact',
        'requested_frames': requested,
        'lower_frames': requested,
        'upper_frames': requested,
        'reserve_slots': 0,
        'scene_allocations': allocations,
        'tariff_revision': authorization['tariff_revision'],
        'authorized_micro_usd': authorization['authorized_micro_usd'],
        'repair_hold_micro_usd': 0,
        'image_attempt_cap': fuse,
        'video_attempt_cap': fuse if authorization['video_enabled'] else 0,
        'agent_call_cap': fuse,
        'generated_video_ms_cap': video_fuse,
        'delivered_video_ms_cap': delivered,
        'per_image_attempt_cap': MAX_ATTEMPTS,
        'per_clip_attempt_cap': MAX_ATTEMPTS,
        'contract_repair_call_cap': MAX_ATTEMPTS,
        'semantic_replan_cap': MAX_ATTEMPTS,
    }
