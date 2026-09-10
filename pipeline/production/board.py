"""Cloud-backed frame acceptance; no story authorship or provider dispatch.

The trusted worker supplies an authored CoveragePlan and already settled media.
Every frame (including reuse) needs direction and observation. The transaction
owns order, lease, revision and current accepted pointers; Storage owns bytes.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
from uuid import UUID

from pipeline.directing.decision import validate_image_direction
from pipeline.directing.media import (
    DirectorMediaLimits,
    _dimensions,
    restore_image_director,
)
from pipeline.directing.prompts import DirectorInputError, RELEASE
from pipeline.production.artifacts import CloudArtifacts
from pipeline.production.budget import ProductionBudget
from pipeline.production.media_contract import (
    MediaContractError,
    require_clean_media_contract,
)
from pipeline.production.tariffs import _integer
from pipeline.storyatom.contracts import contract_call


def canonical(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()


def digest(value: object) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()


class FrameAcceptanceError(ValueError):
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
            raise FrameAcceptanceError('Acceptance evidence differs from its exact cloud reference')
        value = json.loads(content)
        if not isinstance(value, dict):
            raise FrameAcceptanceError('Acceptance evidence must be a JSON object')
        return value

    async def register(self, *, project_id: str, user_id: str, run_id: str, revision_stamp: dict,
                       coverage_reference: dict, review_policy: str,
                       job_id: str, fence_token: str, fence_version: int) -> dict:
        """Index the coverage owner's exact array order, without adding slots.

        This is the initial lane only. Adaptive changes must return to the
        coverage owner and use a separate revision transaction, not call this
        method with a replacement plan.
        """
        revision_stamp, coverage_reference = json.loads(canonical([revision_stamp, coverage_reference]))
        await contract_call({'operation': 'validate', 'type': 'RevisionStamp', 'value': revision_stamp})
        coverage = await self._json(project_id, user_id, coverage_reference, 'intent')
        await contract_call({'operation': 'validate', 'type': 'CoveragePlan', 'value': coverage})
        if (coverage['coverage_revision'] != revision_stamp['coverage_revision']
                or coverage['budget_revision'] != revision_stamp['budget_revision']
                or coverage['unmet_required_chr_ids']):
            raise FrameAcceptanceError('Coverage is incomplete or does not match the frozen run revisions')
        intents = coverage['frame_intents']
        if not intents or len({item['frame_id'] for item in intents}) != len(intents):
            raise FrameAcceptanceError('Coverage must contain unique authored frame slots')
        for intent in intents:
            await contract_call({'operation': 'validate', 'type': 'FrameIntent', 'value': intent})
        return await self.client.rpc('morpheuswire_register_frame_lane', {
            **ProductionBudget._ids(run_id, user_id), 'p_revision_stamp': revision_stamp,
            'p_coverage_reference': coverage_reference, 'p_review_policy': review_policy,
            'p_slots': [{'frame_id': item['frame_id'], 'scene_id': item['scene_id'], 'intent_sha256': digest(item)} for item in intents],
            **self._fence(job_id, fence_token, fence_version),
        })

    async def snapshot(self, *, project_id: str, user_id: str, run_id: str) -> dict:
        """One database statement, no catch-up writes or mutable local cache."""
        await self.cloud.authorize(project_id, user_id)
        result = await self.client.rpc('morpheuswire_production_board_snapshot', ProductionBudget._ids(run_id, user_id))
        if result['project_id'] != project_id:
            raise FrameAcceptanceError('Board does not belong to the requested project')
        return result

    async def commit(self, *, project_id: str, user_id: str, run_id: str, acceptance_id: str, frame_id: str,
                     expected_revision_stamp: dict, board_revision: str, predecessor_take_id: str | None,
                     input_reference: dict, direction_reference: dict, artifact_reference: dict,
                     observation_reference: dict, director_attempt_id: str, image_attempt_id: str | None,
                     observer_attempt_id: str, review_mode: str, review_reason: str,
                     job_id: str, fence_token: str, fence_version: int,
                     machine_verdict_reference: dict | None = None) -> dict:
        """Accept verified evidence under the frozen review policy using a CAS.

        Human mode is an explicit authenticated owner's review action, never an
        LLM-generated approval. The caller must not map model output to that
        parameter. The legacy automatic policy excludes scene-opening frames;
        automatic_clear requires an exact recorded machine verdict instead.
        Replaying identical arguments recovers an uncertain commit; its returned
        current revision may be newer than the historical acceptance.
        """
        expected_revision_stamp, input_reference, direction_reference, artifact_reference, observation_reference = json.loads(
            canonical([expected_revision_stamp, input_reference, direction_reference, artifact_reference, observation_reference]))
        if review_mode not in {'human', 'automatic'} or not isinstance(review_reason, str) or not review_reason.strip():
            raise FrameAcceptanceError('An explicit review mode and reason are required')
        await contract_call({'operation': 'validate', 'type': 'RevisionStamp', 'value': expected_revision_stamp})
        state = await self.snapshot(project_id=project_id, user_id=user_id, run_id=run_id)
        # The snapshot's revision need not match during replay. Only the locked
        # RPC decides whether this is a new current commit or identical history.
        coverage = await self._json(project_id, user_id, state['lane']['coverage_reference'], 'intent')
        intent = next((item for item in coverage['frame_intents'] if item['frame_id'] == frame_id), None)
        if intent is None or coverage['coverage_revision'] != expected_revision_stamp['coverage_revision']:
            raise FrameAcceptanceError('Frame is absent from the registered coverage revision')
        prepared = await restore_image_director(cloud=self.cloud, project_id=project_id, user_id=user_id,
            input_reference=input_reference, limits=self.limits)
        task = json.loads(prepared.assembled.task_json)
        context = task['CALL']['context_manifest']
        source_intent = (
            prepared.source_intent
            if prepared.assembled.prompt_release == RELEASE
            else task['TARGET_FRAME']['intent']
        )
        if (source_intent != intent
                or task['TARGET_FRAME'].get('intent_sha256') != digest(intent)
                or context['revision'] != expected_revision_stamp):
            raise FrameAcceptanceError('Direction was not made from the exact authored intent and expected board')
        slots = state['slots']
        position = next(i for i, row in enumerate(slots) if row['frame_id'] == frame_id)
        if position == 0 and predecessor_take_id is not None or position > 0 and predecessor_take_id is None:
            raise FrameAcceptanceError('An exact accepted predecessor is required for every dependent frame')
        if predecessor_take_id is not None:
            rows = await self.client.select_rows('morpheuswire_production_frame_acceptances', filters={
                'id': 'eq.'+str(UUID(predecessor_take_id)), 'run_id': 'eq.'+str(UUID(run_id)), 'limit': '1'})
            if not rows or rows[0]['frame_id'] != slots[position-1]['frame_id']:
                raise FrameAcceptanceError('Predecessor does not occupy the preceding authored slot')
            prior = rows[0]['record']
            if (prior['artifact']['artifact_id'] not in context['prior_accepted_artifact_ids']
                    or prior['observation'] not in task['CONTINUITY']['observation_artifacts']):
                raise FrameAcceptanceError('Direction omitted the accepted predecessor image or exact observation')
        direction = await self._json(project_id, user_id, direction_reference, 'observation')
        try:
            result = await validate_image_direction(prepared, direction)
        except DirectorInputError as exc:
            raise FrameAcceptanceError(str(exc)) from exc
        if result['operation'] == 'reuse':
            if image_attempt_id is not None or result['base_artifact_id'] != artifact_reference['artifact_id']:
                raise FrameAcceptanceError('Reuse must preserve the exact approved image without an image request')
        elif image_attempt_id is None:
            raise FrameAcceptanceError('Generated or edited takes require a settled image attempt')
        artifact, pixels = await self.cloud.read(project_id=project_id, user_id=user_id,
            artifact_id=artifact_reference.get('artifact_id'), maximum_bytes=self.limits.max_image_bytes)
        if artifact.reference() != artifact_reference or artifact.role != 'frame':
            raise FrameAcceptanceError('Accepted media must be an exact clean cloud frame')
        await asyncio.to_thread(_dimensions, pixels, artifact.media_type, self.limits.max_pixels)
        observation = await self._json(project_id, user_id, observation_reference, 'observation')
        await contract_call({'operation': 'validate', 'type': 'ArtifactObservation', 'value': observation})
        if (observation['artifact_id'] != artifact.artifact_id or observation['intent_id'] != frame_id
                or observation['modality'] != 'still'
                or observation['context_manifest_id'] != context['context_manifest_id']
                or not any(item['artifact_id'] == artifact.artifact_id for item in observation['evidence'])):
            raise FrameAcceptanceError('Observation must inspect this exact frame and pinned intent context')
        if any(item['severity'] == 'blocking' for item in observation['differences']):
            raise FrameAcceptanceError('Blocking differences need repair or an authored revision; the paid take is retained')
        adaptive = review_mode == 'automatic' and state['lane']['review_policy'] == 'automatic_clear'
        if review_mode == 'automatic' and not adaptive and (observation['recommendation'] != 'accept'
                or observation['uncertainties'] or observation['differences']):
            raise FrameAcceptanceError('Uncertainty or differences require explicit human review; the paid take is retained')
        if adaptive:
            if machine_verdict_reference is None:
                raise FrameAcceptanceError('Automatic acceptance requires an exact recorded machine verdict')
            verdict = await self._json(project_id, user_id, machine_verdict_reference, 'observation')
            if (verdict.get('format') != 'ms.machine_take_verdict/v1' or verdict.get('run_id') != run_id
                    or verdict.get('owner_user_id') != user_id or verdict.get('project_id') != project_id
                    or verdict.get('stage') != 'frames' or verdict.get('target_id') != frame_id
                    or verdict.get('revision_stamp') != expected_revision_stamp or verdict.get('policy') != 'automatic_clear'
                    or verdict.get('decision') != 'accept' or verdict.get('actor') != 'machine'
                    or verdict.get('reviewer_user_id') is not None
                    or verdict.get('observation_reference') != observation_reference
                    or verdict.get('observer_attempt_id') != observer_attempt_id
                    or verdict.get('retained_differences') != observation['differences']
                    or verdict.get('retained_uncertainties') != observation['uncertainties']):
                raise FrameAcceptanceError('Machine verdict differs from this exact frame observation')
        elif machine_verdict_reference is not None:
            raise FrameAcceptanceError('Machine verdict cannot change a legacy or human review')
        try:
            await require_clean_media_contract(self.client, self.cloud, project_id=project_id, user_id=user_id,
                run_id=run_id, attempt_id=image_attempt_id, output_reference=artifact_reference)
        except MediaContractError as exc:
            raise FrameAcceptanceError(str(exc)) from exc
        record = {'format': 'morpheus.frame_acceptance/v1', 'intent_sha256': digest(intent),
            'operation': result['operation'], 'input': input_reference, 'direction': direction_reference,
            'artifact': artifact_reference, 'observation': observation_reference,
            'director_attempt_id': str(UUID(director_attempt_id)),
            'image_attempt_id': str(UUID(image_attempt_id)) if image_attempt_id else None,
            'observer_attempt_id': str(UUID(observer_attempt_id)),
            'review': {'mode': review_mode, 'reason': review_reason,
                       'reviewer_user_id': str(UUID(user_id)) if review_mode == 'human' else None}}
        if adaptive:
            record['review']['machine_verdict_reference'] = machine_verdict_reference
        return await self.client.rpc('morpheuswire_commit_frame_acceptance', {
            **ProductionBudget._ids(run_id, user_id), 'p_acceptance_id': str(UUID(acceptance_id)), 'p_frame_id': frame_id,
            'p_expected_revision_stamp': expected_revision_stamp, 'p_board_revision': board_revision,
            'p_predecessor_take_id': str(UUID(predecessor_take_id)) if predecessor_take_id else None,
            'p_record': record, **self._fence(job_id, fence_token, fence_version),
        })
