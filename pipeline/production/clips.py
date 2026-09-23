"""Cloud-backed clip lane and generated-media persistence."""
from __future__ import annotations

import json
from uuid import UUID

from pipeline.directing.video_samples import VideoEvidenceLimits
from pipeline.production.board import ProductionBoard, canonical, digest
from pipeline.production.budget import ProductionBudget
from pipeline.directing.contract_version import lane_format
from pipeline.storyatom.contracts import contract_call


class GeneratedMediaClipError(ValueError):
    pass


class ProductionClips(ProductionBoard):
    def __init__(self, persistence, *, namespace='production', limits: VideoEvidenceLimits):
        limits.validate()
        super().__init__(persistence, namespace=namespace, limits=limits.images)
        self.video_limits = limits

    async def register_generated(self, *, project_id: str, user_id: str, run_id: str,
            revision_stamp: dict, intent_reference: dict, job_id: str,
            fence_token: str, fence_version: int) -> dict:
        """Register the authored clip lane for generated-media execution."""
        revision_stamp, intent_reference = json.loads(canonical([revision_stamp, intent_reference]))
        await contract_call({'operation': 'validate', 'type': 'RevisionStamp', 'value': revision_stamp})
        lane = await self._json(project_id, user_id, intent_reference, 'intent')
        intents = lane.get('clip_intents')
        if (lane.get('format') != lane_format(lane) or not isinstance(intents, list) or not intents
                or len({item['clip_id'] for item in intents}) != len(intents)):
            raise GeneratedMediaClipError('Clip lane must contain unique authored clip intents in exact order')
        if lane.get('planner') == 'morpheus.default_video_lane/v1':
            from pipeline.production.video_lane import validate_default_lane
            authored_stamp = lane.get('revision_stamp')
            if (not isinstance(authored_stamp, dict)
                    or any(authored_stamp.get(key) != value for key, value in revision_stamp.items()
                        if key != 'board_revision')):
                raise GeneratedMediaClipError('Default video lane differs from the authorized project revisions')
            try:
                validate_default_lane(lane, revision_stamp=authored_stamp,
                    director_contract_version=lane.get('director_contract_version'))
            except ValueError as exc:
                raise GeneratedMediaClipError(str(exc)) from exc
        slots = [{'clip_id': item['clip_id'], 'scene_id': item['scene_id'],
                  'required_frame_ids': item.get('required_frame_ids', []), 'intent_sha256': digest(item)}
                 for item in intents]
        return await self.client.rpc('morpheuswire_register_generated_clip_lane', {
            **ProductionBudget._ids(run_id, user_id), 'p_revision_stamp': revision_stamp,
            'p_intent_reference': intent_reference, 'p_slots': slots,
            **self._fence(job_id, fence_token, fence_version)})

    async def snapshot(self, *, project_id: str, user_id: str, run_id: str) -> dict:
        await self.cloud.authorize(project_id, user_id)
        ids = ProductionBudget._ids(run_id, user_id)
        value = await self.client.rpc('morpheuswire_generated_media_snapshot',
            {**ids, 'p_target_kind': 'clip'})
        if value['project_id'] != project_id:
            raise GeneratedMediaClipError('Clip lane belongs to a different project')
        return value

    async def commit_generated(self, *, project_id: str, user_id: str, run_id: str,
                               generated_media_id: str, clip_id: str,
                               expected_revision_stamp: dict, board_revision: str,
                               predecessor_id: str | None, record: dict,
                               job_id: str, fence_token: str, fence_version: int) -> dict:
        """Persist one durable generated clip without review authority."""
        if record.get('format') != 'morpheus.generated_media/v1':
            raise GeneratedMediaClipError('Generated clip record has an unknown format')
        return await self.client.rpc('morpheuswire_commit_generated_media', {
            **ProductionBudget._ids(run_id, user_id),
            'p_generated_media_id': str(UUID(generated_media_id)), 'p_target_kind': 'clip',
            'p_target_id': clip_id, 'p_expected_revision_stamp': expected_revision_stamp,
            'p_board_revision': board_revision,
            'p_predecessor_id': str(UUID(predecessor_id)) if predecessor_id else None,
            'p_record': record, 'p_job_id': str(UUID(job_id)),
            'p_fence_token': str(UUID(fence_token)), 'p_fence_version': fence_version,
        })
