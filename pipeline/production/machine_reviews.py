"""Audited machine decisions from already-paid, exact take observations.

This service never submits or reserves a provider request. Human reviews remain
separate facts. Nonblocking details stay in the original observation and the
verdict so subsequent direction can adapt without chasing a perfect score.
"""
from __future__ import annotations

import json
from uuid import UUID, uuid5

from pipeline.directing.observer import PaidObserver
from pipeline.directing.prompts import DirectorInputError
from pipeline.production.artifacts import CloudArtifacts
from pipeline.production.board import canonical, digest
from pipeline.production.budget import ProductionBudget

FORMAT = 'ms.machine_take_verdict/v1'
POLICY = 'automatic_clear'


def frame_verdict(*, project_id, user_id, run_id, candidate_reference, candidate, observation):
    return take_verdict(stage='frames', project_id=project_id, user_id=user_id, run_id=run_id,
        candidate_reference=candidate_reference, candidate=candidate, observation=observation)


def take_verdict(*, stage, project_id, user_id, run_id, candidate_reference, candidate, observation, blocked_reason=None):
    """Decision policy only; exact SDK/cloud/paid provenance is checked below."""
    acceptance = candidate['acceptance']
    if (stage not in {'frames', 'clips'} or candidate.get('format') != 'ms.director_review/v1' or candidate.get('stage') != stage
            or candidate.get('target_id') != acceptance.get('frame_id' if stage == 'frames' else 'clip_id')
            or candidate.get('revision_stamp') != acceptance.get('expected_revision_stamp')
            or candidate.get('artifact_reference') != acceptance.get('artifact_reference')
            or candidate.get('observation_reference') != acceptance.get('observation_reference')
            or observation.get('modality') != ('still' if stage == 'frames' else 'sampled_video')
            or observation.get('intent_id') != candidate['target_id']
            or observation.get('artifact_id') != candidate['artifact_reference']['artifact_id']):
        raise DirectorInputError('Machine review requires the exact current frame candidate and observation')
    blocking = any(row['severity'] == 'blocking' for row in observation['differences'])
    decision = 'repair' if blocking else 'accept'
    reason = ('Blocking story, continuity or visual-contract differences require a bounded repair from the saved observation.'
              if blocking else 'No blocking differences were observed; retain the exact nonblocking details for subsequent direction.')
    if blocking and blocked_reason:
        decision, reason = 'blocked', blocked_reason
    return {'format': FORMAT, 'verdict_id': str(uuid5(UUID(run_id), 'machine-take:' + digest(candidate_reference))),
        'run_id': run_id, 'owner_user_id': user_id, 'project_id': project_id,
        'stage': stage, 'target_id': candidate['target_id'], 'revision_stamp': candidate['revision_stamp'],
        'candidate_reference': candidate_reference, 'observation_reference': candidate['observation_reference'],
        'observer_attempt_id': str(UUID(acceptance['observer_attempt_id'])), 'policy': POLICY,
        'decision': decision, 'actor': 'machine', 'reviewer_user_id': None, 'reason': reason,
        'retained_differences': observation['differences'], 'retained_uncertainties': observation['uncertainties']}


class MachineTakeReviews:
    def __init__(self, persistence, *, limits, namespace='production'):
        self.client = persistence
        self.cloud = CloudArtifacts(persistence, namespace=namespace)
        self.observer = PaidObserver(persistence, transport=None, limits=limits, namespace=namespace)

    async def _document(self, project_id, user_id, reference, role):
        artifact, raw = await self.cloud.read(project_id=project_id, user_id=user_id,
            artifact_id=reference['artifact_id'], maximum_bytes=4_000_000)
        if artifact.reference() != reference or artifact.role != role or artifact.media_type != 'application/json':
            raise DirectorInputError('Machine review document differs from its exact cloud reference')
        value = json.loads(raw)
        canonical(value)
        return value, raw.decode('utf-8')

    async def frame(self, *, project_id, user_id, run_id, candidate_reference,
                    job_id, fence_token, fence_version):
        return await self.take(stage='frames', project_id=project_id, user_id=user_id, run_id=run_id,
            candidate_reference=candidate_reference, job_id=job_id, fence_token=fence_token, fence_version=fence_version)

    async def clip(self, **kwargs):
        return await self.take(stage='clips', **kwargs)

    async def take(self, *, stage, project_id, user_id, run_id, candidate_reference,
                   job_id, fence_token, fence_version):
        candidate, candidate_text = await self._document(project_id, user_id, candidate_reference, 'manifest')
        acceptance = candidate['acceptance']
        observation, observation_text = await self._document(project_id, user_id,
            candidate['observation_reference'], 'observation')
        rows = await self.client.select_rows('morpheuswire_production_attempts', filters={
            'id': 'eq.' + str(UUID(acceptance['observer_attempt_id'])), 'run_id': 'eq.' + str(UUID(run_id)), 'limit': '1'})
        if (len(rows) != 1 or rows[0].get('status') != 'complete' or rows[0].get('outcome') != 'delivered'
                or rows[0].get('artifact_id') != candidate['observation_reference']['artifact_id']
                or rows[0].get('target_id') != candidate['target_id'] + ':observer'):
            raise DirectorInputError('Machine review requires the exact settled observer output')
        prepared, _ = await self.observer._restore(project_id, user_id, rows[0])
        request, request_text = await self._document(project_id, user_id, rows[0]['input_manifest'], 'manifest')
        _, observer_input_text = await self._document(project_id, user_id, request['input_reference'], 'manifest')
        task = json.loads(prepared.assembled.task_json)
        if (task['director_input_reference'] != acceptance['input_reference']
                or task['TARGET']['artifact'] != candidate['artifact_reference']):
            raise DirectorInputError('Machine observer inspected a different direction or artifact')
        await self.observer.validate_output(prepared, observation)
        if stage == 'clips':
            from pipeline.production.autonomous_av import validate_clip_av
            evidence, _ = await self._document(project_id, user_id,
                acceptance['observation_evidence_reference'], 'manifest')
            if task.get('observation_evidence_reference') != acceptance['observation_evidence_reference']:
                raise DirectorInputError('Clip observer inspected different video/audio evidence')
            await validate_clip_av(self.client, self.cloud, project_id=project_id, user_id=user_id,
                run_id=run_id, source=candidate['artifact_reference'], proof=evidence['av_observation'],
                input_reference=acceptance['input_reference'], request_reference=acceptance['request_reference'])
        blocked_reason = None
        if any(item['severity'] == 'blocking' for item in observation['differences']):
            prior = await self.client.select_rows('morpheuswire_machine_take_verdicts', filters={
                'id': 'eq.'+str(uuid5(UUID(run_id), 'machine-take:'+digest(candidate_reference))),
                'run_id': 'eq.'+str(UUID(run_id)), 'limit': '1'})
            if prior:
                # A later reservation cannot rewrite this immutable decision.
                if prior[0]['candidate_reference'] != candidate_reference or prior[0]['observation'] != observation:
                    raise DirectorInputError('Machine verdict history differs from the exact paid evidence')
                return prior[0]
            blocked_reason = await self.client.rpc('morpheuswire_machine_repair_block_reason', {
                **ProductionBudget._ids(run_id, user_id), 'p_stage': stage, 'p_target_id': candidate['target_id']})
        verdict = take_verdict(stage=stage, project_id=project_id, user_id=user_id, run_id=run_id,
            candidate_reference=candidate_reference, candidate=candidate, observation=observation, blocked_reason=blocked_reason)
        stored = await self.cloud.put(project_id=project_id, user_id=user_id, content=canonical(verdict),
            media_type='application/json', role='observation')
        row = await self.client.rpc('morpheuswire_record_machine_take_verdict', {
            **ProductionBudget._ids(run_id, user_id), 'p_verdict_id': verdict['verdict_id'],
            'p_stage': verdict['stage'], 'p_target_id': verdict['target_id'],
            'p_revision_stamp': verdict['revision_stamp'], 'p_candidate_reference': candidate_reference,
            'p_candidate_canonical': candidate_text, 'p_observation_canonical': observation_text,
            'p_observer_request_canonical': request_text, 'p_observer_input_canonical': observer_input_text,
            'p_verdict_reference': stored.reference(), 'p_verdict_canonical': canonical(verdict).decode(),
            'p_job_id': str(UUID(job_id)), 'p_fence_token': str(UUID(fence_token)), 'p_fence_version': fence_version})
        if (row.get('id') != verdict['verdict_id'] or row.get('verdict') != verdict
                or row.get('verdict_reference') != stored.reference()):
            raise DirectorInputError('Durable machine verdict differs from the verified observation')
        return row
