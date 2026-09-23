"""Cloud-backed frame lanes and generated-media persistence."""
from __future__ import annotations

import hashlib
import json
from uuid import UUID

from pipeline.directing.media import DirectorMediaLimits
from pipeline.production.artifacts import CloudArtifacts
from pipeline.production.budget import ProductionBudget
from pipeline.production.tariffs import _integer
from pipeline.directing.contract_version import type_for
from pipeline.storyatom.contracts import contract_call


def canonical(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()


def digest(value: object) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()


class GeneratedMediaFrameError(ValueError):
    pass


class ProductionBoard:
    def __init__(self, persistence, *, namespace: str = 'production', limits: DirectorMediaLimits):
        limits.validate()
        self.client = persistence
        self.cloud = CloudArtifacts(persistence, namespace=namespace)
        self.limits = limits

    @staticmethod
    def _fence(job_id: str, fence_token: str, fence_version: int) -> dict:
        _integer(fence_version, 'fence version', positive=True)
        return {'p_job_id': str(UUID(job_id)), 'p_fence_token': str(UUID(fence_token)), 'p_fence_version': fence_version}

    async def _json(self, project_id: str, user_id: str, reference: dict, role: str) -> dict:
        artifact, content = await self.cloud.read(project_id=project_id, user_id=user_id,
            artifact_id=reference.get('artifact_id'), maximum_bytes=self.limits.max_total_bytes)
        if artifact.reference() != reference or artifact.role != role or artifact.media_type != 'application/json':
            raise GeneratedMediaFrameError('Cloud evidence differs from its exact generated-media reference')
        value = json.loads(content)
        if not isinstance(value, dict):
            raise GeneratedMediaFrameError('Generated-media evidence must be a JSON object')
        # Observer artifacts may store a ready envelope; validate its inner body.
        if (role == 'observation' and value.get('agent_role') == 'observer'
                and isinstance(value.get('result'), dict) and value.get('status') == 'ready'):
            value = value['result']
            if not isinstance(value, dict):
                raise GeneratedMediaFrameError('Observer envelope result must be a JSON object')
        return value

    async def snapshot(self, *, project_id: str, user_id: str, run_id: str) -> dict:
        """One database statement, no catch-up writes or mutable local cache."""
        await self.cloud.authorize(project_id, user_id)
        ids = ProductionBudget._ids(run_id, user_id)
        result = await self.client.rpc('morpheuswire_generated_media_snapshot',
            {**ids, 'p_target_kind': 'frame'})
        if result['project_id'] != project_id:
            raise GeneratedMediaFrameError('Board does not belong to the requested project')
        return result

    async def commit_generated(self, *, project_id: str, user_id: str, run_id: str,
                               generated_media_id: str, frame_id: str,
                               expected_revision_stamp: dict, board_revision: str,
                               predecessor_id: str | None, record: dict,
                               job_id: str, fence_token: str, fence_version: int) -> dict:
        """Persist one generated frame as the next durable visual context.

        This path checks only mechanical cloud/provider evidence in the
        generated-media RPC. It has no review mode, verdict, or creative gate.
        """
        if record.get('format') != 'morpheus.generated_media/v1':
            raise GeneratedMediaFrameError('Generated frame record has an unknown format')
        return await self.client.rpc('morpheuswire_commit_generated_media', {
            **ProductionBudget._ids(run_id, user_id),
            'p_generated_media_id': str(UUID(generated_media_id)), 'p_target_kind': 'frame',
            'p_target_id': frame_id, 'p_expected_revision_stamp': expected_revision_stamp,
            'p_board_revision': board_revision,
            'p_predecessor_id': str(UUID(predecessor_id)) if predecessor_id else None,
            'p_record': record, **self._fence(job_id, fence_token, fence_version),
        })

    async def append_director_moment(self, *, project_id: str, user_id: str, run_id: str,
                                     revision_stamp: dict, position: int, frame_budget: int,
                                     turn_attempt_id: str,
                                     chronology_context: dict, decision_reference: dict,
                                     job_id: str, fence_token: str, fence_version: int) -> dict:
        """Persist one director-selected moment before rendering it.

        Story Atom chronology is supplied as context only. This append is the
        first durable production identity for a selected moment and is fenced
        and idempotent, so a lost response cannot create a second target.
        """
        if type(position) is not int or position < 1:
            raise GeneratedMediaFrameError('Director moment position must be positive')
        if type(frame_budget) is not int or frame_budget < 0 or position > frame_budget:
            raise GeneratedMediaFrameError('Director moment position exceeds the authorized frame budget')
        turn_attempt_id = str(UUID(turn_attempt_id))
        if not isinstance(chronology_context, dict) or not isinstance(decision_reference, dict):
            raise GeneratedMediaFrameError('Director moment context must be object-shaped')
        if not decision_reference.get('decision_id'):
            raise GeneratedMediaFrameError('Director moment decision identity is required')
        return await self.client.rpc('morpheuswire_append_director_moment', {
            **ProductionBudget._ids(run_id, user_id), 'p_revision_stamp': revision_stamp,
            'p_position': position, 'p_frame_budget': frame_budget,
            'p_turn_attempt_id': turn_attempt_id, 'p_chronology_context': chronology_context,
            'p_decision_reference': decision_reference, **self._fence(job_id, fence_token, fence_version),
        })

    async def director_moment_snapshot(self, *, project_id: str, user_id: str, run_id: str) -> dict:
        """Read durable selected decisions and their generated artifacts."""
        await self.cloud.authorize(project_id, user_id)
        result = await self.client.rpc('morpheuswire_director_moment_snapshot', {
            **ProductionBudget._ids(run_id, user_id),
        })
        if result.get('project_id') != project_id or result.get('run_id') != run_id:
            raise GeneratedMediaFrameError('Director moment state does not belong to the requested run')
        return result

    async def mark_director_finished(self, *, project_id: str, user_id: str, run_id: str,
                                     revision_stamp: dict, frame_budget: int,
                                     decision_reference: dict, job_id: str,
                                     fence_token: str, fence_version: int) -> dict:
        """Persist an explicit early finish or exhausted-budget decision."""
        if not isinstance(decision_reference, dict) or not decision_reference.get('decision_id'):
            raise GeneratedMediaFrameError('Finished Director decision identity is required')
        if type(frame_budget) is not int or frame_budget < 0:
            raise GeneratedMediaFrameError('Frame budget must be a non-negative integer')
        return await self.client.rpc('morpheuswire_finish_director_turn', {
            **ProductionBudget._ids(run_id, user_id), 'p_revision_stamp': revision_stamp,
            'p_frame_budget': frame_budget, 'p_decision_reference': decision_reference,
            **self._fence(job_id, fence_token, fence_version),
        })

    async def commit_selected_moment(self, *, project_id: str, user_id: str, run_id: str,
                                     moment_id: str, generated_media_id: str,
                                     expected_revision_stamp: dict, board_revision: str,
                                     record: dict, job_id: str, fence_token: str,
                                     fence_version: int) -> dict:
        """Commit a frame against a Director-selected moment, never a slot."""
        if record.get('format') != 'morpheus.generated_media/v1':
            raise GeneratedMediaFrameError('Generated frame record has an unknown format')
        return await self.client.rpc('morpheuswire_commit_selected_moment', {
            **ProductionBudget._ids(run_id, user_id), 'p_moment_id': str(UUID(moment_id)),
            'p_generated_media_id': str(UUID(generated_media_id)),
            'p_expected_revision_stamp': expected_revision_stamp, 'p_board_revision': board_revision,
            'p_record': record, **self._fence(job_id, fence_token, fence_version),
        })
    async def register_generated(self, *, project_id: str, user_id: str, run_id: str, revision_stamp: dict,
                                 coverage_reference: dict, job_id: str, fence_token: str,
                                 fence_version: int) -> dict:
        """Register the authored frame lane for automatic generated-media execution."""
        revision_stamp, coverage_reference = json.loads(canonical([revision_stamp, coverage_reference]))
        await contract_call({'operation': 'validate', 'type': 'RevisionStamp', 'value': revision_stamp})
        coverage = await self._json(project_id, user_id, coverage_reference, 'intent')
        await contract_call({'operation': 'validate', 'type': type_for('CoveragePlan', coverage), 'value': coverage})
        if (coverage['coverage_revision'] != revision_stamp['coverage_revision']
                or coverage['budget_revision'] != revision_stamp['budget_revision']
                or coverage['unmet_required_chr_ids']):
            raise GeneratedMediaFrameError('Coverage is incomplete or does not match the frozen run revisions')
        intents = coverage['frame_intents']
        slots = [{'frame_id': item['frame_id'], 'scene_id': item['scene_id'], 'intent_sha256': digest(item)}
                 for item in intents]
        return await self.client.rpc('morpheuswire_register_generated_frame_lane', {
            **ProductionBudget._ids(run_id, user_id), 'p_revision_stamp': revision_stamp,
            'p_coverage_reference': coverage_reference, 'p_slots': slots,
            **self._fence(job_id, fence_token, fence_version),
        })
