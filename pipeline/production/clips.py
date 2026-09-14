"""Cloud clip acceptance with ordered predecessors and explicit delivery ranges.

Under automatic_clear, a successfully rendered clip and its independently
measured sampled evidence commit directly. Human review remains a separate path.
All durable truth and paid-attempt provenance live in Supabase transactions.
"""
from __future__ import annotations

import asyncio
import json
from uuid import UUID

from pipeline.directing.decision import validate_video_direction
from pipeline.directing.video_media import restore_video_director
from pipeline.directing.video_routes import validate_compiled_video_request
from pipeline.directing.video_samples import VideoEvidenceLimits, _decode
from pipeline.production.board import ProductionBoard, canonical, digest
from pipeline.production.budget import ProductionBudget
from pipeline.production.media_contract import (
    MediaContractError,
    require_clean_media_contract,
)
from pipeline.directing.contract_version import type_for, require_same_version, lane_format
from pipeline.directing.observed_state import validate_observation
from pipeline.storyatom.contracts import contract_call


class ClipAcceptanceError(ValueError):
    pass


class ClipAcceptance(ProductionBoard):
    def __init__(self, persistence, *, namespace='production', limits: VideoEvidenceLimits):
        limits.validate()
        super().__init__(persistence, namespace=namespace, limits=limits.images)
        self.video_limits = limits

    async def register(self, *, project_id: str, user_id: str, run_id: str,
            revision_stamp: dict, intent_reference: dict, review_policy: str,
            job_id: str, fence_token: str, fence_version: int) -> dict:
        """Index the immutable Story Atom clip array; never invent/reorder clips."""
        revision_stamp, intent_reference = json.loads(canonical([revision_stamp, intent_reference]))
        await contract_call({'operation': 'validate', 'type': 'RevisionStamp', 'value': revision_stamp})
        lane = await self._json(project_id, user_id, intent_reference, 'intent')
        intents = lane.get('clip_intents')
        if (lane.get('format') != lane_format(lane) or not isinstance(intents, list) or not intents
                or len({item['clip_id'] for item in intents}) != len(intents)):
            raise ClipAcceptanceError('Clip lane must contain unique authored clip intents in exact order')
        for intent in intents:
            require_same_version(lane, intent)
            await contract_call({'operation': 'validate', 'type': type_for('ClipIntent', intent), 'value': intent})
            if not intent['required_frame_ids']:
                raise ClipAcceptanceError('Every authored clip requires accepted frame grounding')
        return await self.client.rpc('morpheuswire_register_clip_lane', {
            **ProductionBudget._ids(run_id, user_id), 'p_revision_stamp': revision_stamp,
            'p_intent_reference': intent_reference, 'p_review_policy': review_policy,
            'p_slots': [{'clip_id': item['clip_id'], 'scene_id': item['scene_id'],
                'required_frame_ids': item['required_frame_ids'], 'intent_sha256': digest(item)} for item in intents],
            **self._fence(job_id, fence_token, fence_version)})

    async def snapshot(self, *, project_id: str, user_id: str, run_id: str) -> dict:
        await self.cloud.authorize(project_id, user_id)
        value = await self.client.rpc('morpheuswire_production_clip_snapshot', ProductionBudget._ids(run_id, user_id))
        if value['project_id'] != project_id:
            raise ClipAcceptanceError('Clip lane belongs to a different project')
        return value

    async def commit(self, *, project_id: str, user_id: str, run_id: str,
            acceptance_id: str, clip_id: str, expected_revision_stamp: dict, board_revision: str,
            predecessor_take_id: str | None, input_reference: dict, direction_reference: dict,
            request_reference: dict, artifact_reference: dict, observation_reference: dict,
            observation_evidence_reference: dict, director_attempt_id: str, video_attempt_id: str,
            observer_attempt_id: str | None, delivered_start_ms: int, delivered_end_ms: int,
            review_mode: str, review_reason: str,
            job_id: str, fence_token: str, fence_version: int,
            machine_verdict_reference: dict | None = None) -> dict:
        """Commit current evidence or replay the same already-durable decision.

        Automatic-clear acceptance retains truthful sampled limitations and
        measured duration without requiring another paid observer or verifier.
        """
        values = json.loads(canonical([expected_revision_stamp, input_reference, direction_reference,
            request_reference, artifact_reference, observation_reference, observation_evidence_reference]))
        (expected_revision_stamp, input_reference, direction_reference, request_reference,
            artifact_reference, observation_reference, observation_evidence_reference) = values
        if review_mode not in {'human', 'automatic'} or not isinstance(review_reason, str) or not review_reason.strip():
            raise ClipAcceptanceError('An explicit authenticated review mode and reason are required')
        for value in (delivered_start_ms, delivered_end_ms):
            if type(value) is not int or value < 0:
                raise ClipAcceptanceError('Delivered interval must contain integer nonnegative milliseconds')
        if delivered_end_ms <= delivered_start_ms:
            raise ClipAcceptanceError('Delivered interval must have positive duration')
        await contract_call({'operation': 'validate', 'type': 'RevisionStamp', 'value': expected_revision_stamp})
        await self.cloud.authorize(project_id, user_id)
        base = {'input': input_reference, 'direction': direction_reference, 'request': request_reference,
            'artifact': artifact_reference, 'observation': observation_reference,
            'observation_evidence': observation_evidence_reference,
            'director_attempt_id': str(UUID(director_attempt_id)), 'video_attempt_id': str(UUID(video_attempt_id)),
            'observer_attempt_id': str(UUID(observer_attempt_id)) if observer_attempt_id else None,
            'delivery': {'start_ms': delivered_start_ms, 'end_ms': delivered_end_ms},
            'review': {'mode': review_mode, 'reason': review_reason,
                'reviewer_user_id': str(UUID(user_id)) if review_mode == 'human' else None}}
        if machine_verdict_reference is not None:
            base['review'].update(actor='machine', machine_verdict_reference=machine_verdict_reference)

        async def commit_record(record):
            try:
                await require_clean_media_contract(self.client, self.cloud, project_id=project_id, user_id=user_id,
                    run_id=run_id, attempt_id=video_attempt_id, output_reference=artifact_reference)
            except MediaContractError as exc:
                raise ClipAcceptanceError(str(exc)) from exc
            return await self.client.rpc('morpheuswire_commit_clip_acceptance', {
                **ProductionBudget._ids(run_id, user_id), 'p_acceptance_id': str(UUID(acceptance_id)),
                'p_clip_id': clip_id, 'p_expected_revision_stamp': expected_revision_stamp,
                'p_board_revision': board_revision,
                'p_predecessor_take_id': str(UUID(predecessor_take_id)) if predecessor_take_id else None,
                'p_record': record, **self._fence(job_id, fence_token, fence_version)})

        history = await self.client.select_rows('morpheuswire_production_clip_acceptances', filters={
            'id': 'eq.' + str(UUID(acceptance_id)), 'run_id': 'eq.' + str(UUID(run_id)), 'limit': '1'})
        if history:
            prior_record = history[0]['record']
            if any(prior_record.get(key) != value for key, value in base.items()):
                raise ClipAcceptanceError('Acceptance ID was already committed with different evidence')
            # The transaction checks historical identity without requiring an
            # obsolete director context to become the current board again.
            return await commit_record(prior_record)

        state = await self.snapshot(project_id=project_id, user_id=user_id, run_id=run_id)
        lane = await self._json(project_id, user_id, state['lane']['intent_reference'], 'intent')
        intent = next((row for row in lane['clip_intents'] if row['clip_id'] == clip_id), None)
        if intent is None:
            raise ClipAcceptanceError('Clip is absent from its authored lane')
        prepared = await restore_video_director(cloud=self.cloud, project_id=project_id, user_id=user_id,
            input_reference=input_reference, limits=self.video_limits)
        task = json.loads(prepared.assembled.task_json)
        context = task['CALL']['context_manifest']
        if task['TARGET_CLIP']['intent'] != intent or context['revision'] != expected_revision_stamp:
            raise ClipAcceptanceError('Director context differs from the exact authored clip or revision')
        decision = await self._json(project_id, user_id, direction_reference, 'observation')
        direction = await validate_video_direction(prepared, decision)
        if 'envelope' in direction:
            direction = direction['envelope']['result']
        request = validate_compiled_video_request(await self._json(project_id, user_id, request_reference, 'manifest'))
        if (request['request_profile_id'] != decision['selection']['request_profile_id']
                or request['route_id'] != decision['selection']['route_id']
                or request['branch_revision'] != expected_revision_stamp
                or request['selected_frame_ids'] != direction['selected_frame_ids']
                or [row['artifact_id'] for row in request['references']] != [row['artifact_id'] for row in direction['references']]
                or [row['role'] for row in request['references']] != [row['role'] for row in direction['references']]):
            raise ClipAcceptanceError('Rendered request differs from the selected direction and revision')
        timing = request['timing']
        semantic_duration = timing['target_duration_ms']
        if direction.get('director_contract_version'):
            from pipeline.directing.duration import normalize_duration, profile_durations
            from pipeline.directing.video_routes import get_video_profile
            expected_duration = normalize_duration(intent=intent, target_duration_ms=direction['target_duration_ms'],
                duration_reason=direction['duration_reason'],
                provider_supported_ms=profile_durations(get_video_profile(request['request_profile_id'])))
            if request.get('duration_execution') != expected_duration:
                raise ClipAcceptanceError('Provider timing differs from the exact accepted intent and Director decision')
            semantic_duration = expected_duration['director_target_duration_ms']
        if (semantic_duration != direction['target_duration_ms']
                or delivered_start_ms != timing['delivered_start_ms']
                or not request.get('output_timing_policy') and delivered_end_ms != timing['delivered_end_ms']):
            raise ClipAcceptanceError('Delivery differs from the compiled timeline mapping')
        position = next(i for i, row in enumerate(state['slots']) if row['clip_id'] == clip_id)
        predecessor = None if position == 0 else state['slots'][position - 1].get('acceptance')
        if (position == 0 and predecessor_take_id is not None
                or position > 0 and (not predecessor or predecessor['id'] != predecessor_take_id)):
            raise ClipAcceptanceError('Every dependent clip requires the immediately previous accepted clip')
        if predecessor:
            previous = predecessor['record']
            prior_observation = await self._json(project_id, user_id, previous['observation'], 'observation')
            if (direction['previous_clip_artifact_id'] != previous['artifact']['artifact_id']
                    or direction['previous_observation_id'] != prior_observation['observation_id']
                    or previous['observation'] not in task['CONTINUITY']['observation_artifacts']):
                raise ClipAcceptanceError('Director omitted the exact accepted predecessor and observation')
        elif direction['previous_clip_artifact_id'] is not None or direction['previous_observation_id'] is not None:
            raise ClipAcceptanceError('First clip cannot invent a predecessor')

        frame_board = ProductionBoard(self.client, namespace=self.cloud.namespace, limits=self.limits)
        frames = await frame_board.snapshot(project_id=project_id, user_id=user_id, run_id=run_id)
        accepted = {row['frame_id']: row for row in frames['slots'] if row.get('acceptance')
            and row.get('accepted_take_id') == row['acceptance']['id']}
        required = set(intent['required_frame_ids']) | set(direction['selected_frame_ids'])
        if not required.issubset(accepted):
            raise ClipAcceptanceError('Clip requires current accepted frames before it can progress')
        frame_takes = [{'frame_id': frame_id, 'acceptance_id': accepted[frame_id]['accepted_take_id'],
            'artifact': accepted[frame_id]['acceptance']['record']['artifact']}
            for frame_id in direction['selected_frame_ids']]
        artifact, raw = await self.cloud.read(project_id=project_id, user_id=user_id,
            artifact_id=artifact_reference['artifact_id'], maximum_bytes=self.video_limits.max_video_bytes)
        if artifact.reference() != artifact_reference or artifact.role != 'clip' or artifact.media_type != 'video/mp4':
            raise ClipAcceptanceError('Accepted video is not the exact cloud clip')
        measured, _ = await asyncio.to_thread(_decode, raw, (), self.video_limits)
        from pipeline.directing.video_routes import (
            VideoProfileError,
            measured_video_timing,
        )
        try:
            timing = measured_video_timing(request, measured['duration_ms'])
        except VideoProfileError as exc:
            raise ClipAcceptanceError(str(exc)) from exc
        if delivered_end_ms != timing['delivered_end_ms']:
            raise ClipAcceptanceError('Measured delivered video differs from the explicit request timeline')
        evidence = await self._json(project_id, user_id, observation_evidence_reference, 'manifest')
        if (evidence.get('format') != 'morpheus.video_samples/v1'
                or evidence.get('source') != artifact_reference or evidence.get('clip_id') != clip_id
                or evidence.get('measured_media') != measured or evidence.get('audio_inspected') is not False
                or not evidence.get('samples') or not evidence.get('limitations')):
            raise ClipAcceptanceError('Observer input must identify the exact video and truthful sampled coverage')
        for sample in evidence['samples']:
            if type(sample.get('timestamp_ms')) is not int or not 0 <= sample['timestamp_ms'] < measured['duration_ms']:
                raise ClipAcceptanceError('Temporal sample lies outside the accepted video')
            sample_artifact, _ = await self.cloud.read(project_id=project_id, user_id=user_id,
                artifact_id=sample['artifact']['artifact_id'], maximum_bytes=self.limits.max_image_bytes)
            if sample_artifact.reference() != sample['artifact'] or sample_artifact.role != 'video_sample':
                raise ClipAcceptanceError('Observer sample differs from its exact cloud identity')
        observation = await self._json(project_id, user_id, observation_reference, 'observation')
        await validate_observation(observation, require_state=bool(intent.get('director_contract_version')))
        if (observation['artifact_id'] != artifact.artifact_id or observation['intent_id'] != clip_id
                or observation['context_manifest_id'] != context['context_manifest_id']
                or observation['modality'] != 'sampled_video' or not observation['uncertainties']
                or not any(row['artifact_id'] == artifact.artifact_id for row in observation['evidence'])):
            raise ClipAcceptanceError('Sampled observation cannot claim complete temporal or audio inspection')
        if any(row['severity'] == 'blocking' for row in observation['differences']):
            raise ClipAcceptanceError('Blocking differences require repair or an authored revision; paid clip retained')
        automatic_clear = review_mode == 'automatic' and state['lane'].get('review_policy') == 'automatic_clear'
        if review_mode == 'automatic' and not automatic_clear:
            raise ClipAcceptanceError('Automatic clip acceptance requires the automatic_clear policy')
        if machine_verdict_reference is not None:
            if not automatic_clear or observer_attempt_id is None:
                raise ClipAcceptanceError('Machine verdict requires its exact automatic observer attempt')
            verdict = await self._json(project_id, user_id, machine_verdict_reference, 'observation')
            if (verdict.get('format') != 'ms.machine_take_verdict/v1' or verdict.get('run_id') != run_id
                    or verdict.get('owner_user_id') != user_id or verdict.get('project_id') != project_id
                    or verdict.get('stage') != 'clips' or verdict.get('target_id') != clip_id
                    or verdict.get('revision_stamp') != expected_revision_stamp or verdict.get('policy') != 'automatic_clear'
                    or verdict.get('decision') != 'accept' or verdict.get('actor') != 'machine'
                    or verdict.get('reviewer_user_id') is not None
                    or verdict.get('observation_reference') != observation_reference
                    or verdict.get('observer_attempt_id') != observer_attempt_id
                    or verdict.get('retained_differences') != observation['differences']
                    or verdict.get('retained_uncertainties') != observation['uncertainties']):
                raise ClipAcceptanceError('Machine verdict differs from this exact clip observation')
            candidate = await self._json(project_id, user_id, verdict['candidate_reference'], 'manifest')
            binding = candidate.get('acceptance', {})
            if any(binding.get(key) != value for key, value in {
                    'clip_id': clip_id, 'expected_revision_stamp': expected_revision_stamp,
                    'artifact_reference': artifact_reference, 'request_reference': request_reference,
                    'input_reference': input_reference, 'direction_reference': direction_reference,
                    'observation_reference': observation_reference,
                    'observation_evidence_reference': observation_evidence_reference,
                    'director_attempt_id': director_attempt_id, 'video_attempt_id': video_attempt_id,
                    'observer_attempt_id': observer_attempt_id, 'delivered_start_ms': delivered_start_ms,
                    'delivered_end_ms': delivered_end_ms}.items()):
                raise ClipAcceptanceError('Machine verdict candidate differs from the exact clip acceptance')
            from pipeline.production.autonomous_av import validate_clip_av
            await validate_clip_av(self.client, self.cloud, project_id=project_id, user_id=user_id,
                run_id=run_id, source=artifact_reference, proof=evidence['av_observation'],
                input_reference=input_reference, request_reference=request_reference)
        attempt_inputs = {}
        attempts = [('director', director_attempt_id, 'input_reference', input_reference)]
        if observer_attempt_id is not None:
            attempts.append(('observer', observer_attempt_id,
                'observation_evidence_reference', observation_evidence_reference))
        for kind, attempt_id, field, expected in attempts:
            rows = await self.client.select_rows('morpheuswire_production_attempts', filters={
                'id': 'eq.' + str(UUID(attempt_id)), 'run_id': 'eq.' + str(UUID(run_id)), 'limit': '1'})
            if not rows or not rows[0].get('input_manifest'):
                raise ClipAcceptanceError(f'Settled {kind} attempt has no exact cloud input manifest')
            manifest = rows[0]['input_manifest']
            wrapper = await self._json(project_id, user_id, manifest, 'manifest')
            if wrapper.get(field) != expected:
                raise ClipAcceptanceError(f'{kind} attempt observed different input evidence')
            attempt_inputs[kind + '_request'] = manifest
        record = {**base, 'format': 'morpheus.clip_acceptance/v1', 'intent_sha256': digest(intent),
            'operation': direction['operation'], 'route_id': request['route_id'],
            'request_profile_id': request['request_profile_id'], 'request_digest': request['request_digest'],
            'frame_takes': frame_takes, 'timing': timing, 'measured_media': measured,
            **attempt_inputs, 'observation_coverage': {'representation': 'temporal_samples', 'audio_inspected': False,
                'limitations': evidence['limitations']}}
        if machine_verdict_reference is not None:
            record['observation_coverage']['full_av_observation'] = evidence['av_observation']
        return await commit_record(record)
