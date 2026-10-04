"""Full video/audio evidence under the existing production budget.

The observer reports evidence; only machine take acceptance advances the board.
Original request IDs, receipts and inclusive usage settlement use the AV adapter.
"""
from __future__ import annotations

from uuid import UUID, uuid5

from pipeline.directing.av_media import prepare_av_inputs
from pipeline.directing.av_profiles import AV, EVIDENCE, EVIDENCE_SHA, AVAuditError
from pipeline.production.av_observation import PaidAVObservation
from pipeline.production.board import canonical
from pipeline.production.spend_envelope import plan_contract_repair_call_cap


class ProductionAVObservation(PaidAVObservation):
    reservation_rpc = 'morpheuswire_reserve_production_av_observation'

    async def reserve(self, **kwargs):
        approval = await self._read(kwargs['project_id'], kwargs['user_id'], kwargs['approval_reference'])
        if approval.get('format') == 'ms.generated_media_av_authorization/v1':
            if any(kwargs.get(key) is None for key in ('job_id', 'fence_token', 'fence_version')):
                raise AVAuditError('Generated audiovisual reservation requires the current worker fence')
            service = GeneratedMediaAVObservation(self.client, transport=self.transport,
                namespace=self.cloud.namespace)
            return await PaidAVObservation.reserve(service, **kwargs)
        kwargs = {key: value for key, value in kwargs.items()
                  if key not in {'job_id', 'fence_token', 'fence_version'}}
        return await super().reserve(**kwargs)

    async def _approval(self, project_id, user_id, run_id, reference, source, *, for_submission):
        value = await self._read(project_id, user_id, reference)
        if value.get('format') == 'ms.generated_media_av_authorization/v1':
            return await self._generated_approval(project_id, user_id, run_id, value, source,
                for_submission=for_submission)
        if (value.get('format') != 'ms.production_av_authorization/v1'
                or value.get('project_id') != project_id or value.get('owner_user_id') != user_id
                or value.get('run_id') != run_id or value.get('source_reference') != source
                or value.get('request_profile_ids') != [AV] or value.get('actor') != 'machine'
                or value.get('policy') != 'automatic_clear'
                or value.get('reviewer_user_id') is not None
                or value.get('automatic_acceptance') is not False or value.get('evidence_sha256') != EVIDENCE_SHA):
            raise AVAuditError('Exact production audiovisual authorization required')
        if await self._read(project_id, user_id, value['evidence_reference']) != EVIDENCE:
            raise AVAuditError('Production audiovisual billing evidence changed')
        if for_submission:
            rows = await self.client.select_rows('morpheuswire_production_runs', filters={
                'run_id': 'eq.'+run_id, 'project_id': 'eq.'+project_id,
                'owner_user_id': 'eq.'+user_id, 'limit': '1'})
            if (len(rows) != 1 or rows[0]['status'] != 'ready'
                    or not isinstance(rows[0].get('context'), dict)
                    or rows[0]['context'].get('review_policy') != 'automatic_clear'):
                raise AVAuditError('Production authorization is no longer active')
        return value

    async def _generated_approval(self, project_id, user_id, run_id, value, source, *, for_submission):
        required = {'format', 'project_id', 'owner_user_id', 'run_id', 'source_reference',
            'director_input_reference', 'request_reference', 'video_decision_id', 'media_attempt_id',
            'request_profile_ids', 'actor', 'reviewer_user_id', 'lineage_case',
            'automatic_acceptance', 'evidence_reference',
            'evidence_sha256', 'revision_stamp', 'recorded_at', 'decision_projection_canonical'}
        try:
            UUID(value['media_attempt_id'])
            UUID(value['video_decision_id'])
        except (KeyError, ValueError, TypeError, AttributeError) as exc:
            raise AVAuditError('Exact generated audiovisual authorization required') from exc
        if (set(value) != required or value['project_id'] != project_id or value['owner_user_id'] != user_id
                or value['run_id'] != run_id or value['source_reference'] != source
                or value['request_profile_ids'] != [AV] or value['actor'] != 'machine'
                or value['reviewer_user_id'] is not None
                or value['lineage_case'] not in {'committed', 'historical_paid_recovery'}
                or value['automatic_acceptance'] is not False or value['evidence_sha256'] != EVIDENCE_SHA
                or not isinstance(value['revision_stamp'], dict)
                or not isinstance(value['director_input_reference'], dict)
                or not isinstance(value['request_reference'], dict)
                or (value['decision_projection_canonical'] is not None
                    and not isinstance(value['decision_projection_canonical'], str))):
            raise AVAuditError('Exact generated audiovisual authorization required')
        if await self._read(project_id, user_id, value['evidence_reference']) != EVIDENCE:
            raise AVAuditError('Generated audiovisual billing evidence changed')
        if for_submission:
            rows = await self.client.select_rows('morpheuswire_production_runs', filters={
                'run_id': 'eq.'+run_id, 'project_id': 'eq.'+project_id,
                'owner_user_id': 'eq.'+user_id, 'limit': '1'})
            if (len(rows) != 1 or rows[0].get('status') != 'ready'
                    or not isinstance(rows[0].get('context'), dict)
                    or rows[0]['context'].get('format') != 'ms.director_runtime/v1'
                    or rows[0]['context'].get('mode') != 'ms.director'
                    or 'review_policy' in rows[0]['context']):
                raise AVAuditError('Generated audiovisual authorization is no longer active')
        return value


class GeneratedMediaAVObservation(ProductionAVObservation):
    reservation_rpc = 'morpheuswire_reserve_generated_av_observation'


async def _clip_authorization(runtime, *, snapshot, artifact_reference, input_reference,
                              request_reference, evidence):
    """Describe SQL-owned modern lineage, or the explicitly supported legacy policy."""
    row = await runtime.runs.get(**runtime.identity)
    context = row.get('context') or {}
    common = {'project_id': runtime.identity['project_id'], 'owner_user_id': runtime.identity['user_id'],
        'run_id': runtime.identity['run_id'], 'source_reference': artifact_reference,
        'director_input_reference': input_reference, 'request_reference': request_reference,
        'request_profile_ids': [AV], 'actor': 'machine', 'automatic_acceptance': False,
        'evidence_reference': evidence, 'evidence_sha256': EVIDENCE_SHA,
        'revision_stamp': snapshot['revision_stamp'], 'recorded_at': runtime.config['recorded_at']}
    if (context.get('format') == 'ms.director_runtime/v1' and context.get('mode') == 'ms.director'
            and 'review_policy' not in context):
        attempts = await runtime.client.select_rows('morpheuswire_production_attempts', filters={
            'run_id': 'eq.'+runtime.identity['run_id'], 'category': 'eq.video',
            'artifact_id': 'eq.'+artifact_reference['artifact_id'], 'limit': '2'})
        if (len(attempts) != 1 or attempts[0].get('status') != 'complete'
                or attempts[0].get('outcome') != 'delivered'
                or attempts[0].get('input_manifest') != request_reference
                or attempts[0].get('revision_stamp') != snapshot['revision_stamp']
                or attempts[0].get('actual_micro_usd') is None or not attempts[0].get('provider_request_id')):
            raise AVAuditError('Generated audiovisual authorization requires the exact settled video request')
        media = attempts[0]
        decisions = await runtime.client.select_rows('morpheuswire_production_video_decisions', filters={
            'run_id': 'eq.'+runtime.identity['run_id'], 'clip_id': 'eq.'+media['target_id'], 'limit': '2'})
        if len(decisions) != 1 or decisions[0].get('input_reference') != input_reference:
            raise AVAuditError('Generated audiovisual authorization requires the exact selected video decision')
        projection = (decisions[0].get('decision_reference') or {}).get('projection_reference')
        projection_canonical = (canonical(await runtime.read(projection, 'manifest')).decode('utf-8')
            if projection is not None else None)
        commitments = await runtime.client.select_rows('morpheuswire_av_commitments', filters={
            'run_id': 'eq.'+runtime.identity['run_id'], 'media_attempt_id': 'eq.'+media['id'], 'limit': '2'})
        if len(commitments) > 1:
            raise AVAuditError('Generated audiovisual commitment identity is ambiguous')
        return {**common, 'format': 'ms.generated_media_av_authorization/v1',
            'video_decision_id': decisions[0]['id'], 'media_attempt_id': media['id'],
            'reviewer_user_id': None,
            'decision_projection_canonical': projection_canonical,
            'lineage_case': 'committed' if commitments else 'historical_paid_recovery'}
    if context.get('review_policy') == 'automatic_clear' and row.get('status') == 'ready':
        return {**common, 'format': 'ms.production_av_authorization/v1',
            'policy': 'automatic_clear', 'reviewer_user_id': None}
    raise AVAuditError('Production audiovisual authorization requires a supported current run contract')


def _clip_image_references(task: dict, original: dict, request: dict) -> list[dict]:
    """Resolve original pixels from the exact persisted video input contract."""
    keys = ('artifact_id', 'sha256', 'media_type', 'durable_uri')
    try:
        references = request['references']
        if not isinstance(references, list) or not references:
            raise ValueError
        selected = [row['artifact_id'] for row in references]
        if len(selected) != len(set(selected)):
            raise ValueError
        if task.get('CALL', {}).get('selected_moment_video_contract') == 'morpheus.selected_moment_video/v1':
            available = task['CALL']['available_video_moments']
            ids = request['selected_frame_ids']
            if (not isinstance(available, list) or not isinstance(ids, list) or not ids
                    or any(not isinstance(cid, str) or not cid for cid in ids)
                    or len(ids) != len(set(ids))):
                raise ValueError
            by_decision = {row['decision_id']: row['artifact_reference'] for row in available}
            if len(by_decision) != len(available) or any(cid not in by_decision for cid in ids):
                raise ValueError
            # Selected moments include textual/context selections as well as
            # renderer inputs. AV inspects their original pixels, never the
            # storyboard contact sheet used for Director selection.
            images = [{key: by_decision[cid][key] for key in keys} for cid in ids]
            by_artifact = {row['artifact_id']: row for row in images}
            for row in references:
                expected = by_artifact.get(row['artifact_id'])
                if expected is None or any(row.get(key) != expected[key]
                                          for key in ('sha256', 'media_type')):
                    raise ValueError
                if row.get('durable_uri') != expected['durable_uri']:
                    raise ValueError
        else:
            required = task['TARGET_CLIP']['intent']['required_frame_ids']
            if not isinstance(required, list) or any(not isinstance(cid, str) or not cid for cid in required):
                raise ValueError
            required = set(required)
            attachments = original['attachments']
            covered = set()
            images = []
            for image in attachments:
                if not isinstance(image['source_ids'], list) or any(
                        not isinstance(cid, str) or not cid for cid in image['source_ids']):
                    raise ValueError
                source_ids = set(image['source_ids'])
                if image['artifact_id'] in selected or required.intersection(source_ids):
                    images.append({key: image[key] for key in keys})
                    covered.update(required.intersection(source_ids))
            by_artifact = {row['artifact_id']: row for row in images}
            if covered != required or any(cid not in by_artifact for cid in selected):
                raise ValueError
            for row in references:
                if any(row.get(key) != by_artifact[row['artifact_id']][key]
                       for key in ('sha256', 'media_type')):
                    raise ValueError
        unique = {}
        for image in images:
            if image['artifact_id'] in unique and unique[image['artifact_id']] != image:
                raise ValueError
            unique[image['artifact_id']] = image
        return list(unique.values())
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise AVAuditError('Exact selected original video-frame references required for audiovisual review') from exc


async def observe_clip(runtime, *, artifact_reference, input_reference, request_reference):
    """Resume the same full AV request, including after discarding all scratch."""
    service = runtime.av_observer
    attempt_id = str(uuid5(UUID(runtime.identity['run_id']),
        'production-av:'+artifact_reference['artifact_id']+':'+request_reference['artifact_id']))
    for _ in range(plan_contract_repair_call_cap(runtime.context['plan']) + 1):
        if not await runtime._attempt_exists(attempt_id):
            break
        existing = await service.execute(**runtime.identity, **runtime.fence, attempt_id=attempt_id)
        if existing['status'] != 'provider_failed':
            if existing['status'] == 'quality_report_ready':
                return {'status': 'ready', 'attempt_id': attempt_id, 'report_reference': existing['output_reference']}
            return existing
        attempt_id = str(uuid5(UUID(attempt_id), 'av-input-repair/v1'))
    else:
        raise AVAuditError('Audiovisual input repair exhausted the authorized attempt allowance')
    if not await runtime._attempt_exists(attempt_id):
        original = await runtime.read(input_reference, 'manifest')
        import json
        task = json.loads(original['task_json'])
        request = await runtime.read(request_reference, 'manifest')
        images = _clip_image_references(task, original, request)
        context_ref = await runtime.put({'format': 'ms.production_av_context/v1',
            'director_input_reference': input_reference, 'director_input': original,
            'request_reference': request_reference, 'delivery': request['timing'],
            'inspected_image_references': images,
            'coverage': 'Accepted required source frames and exact selected renderer images; other context remains textual.'})
        inputs = await prepare_av_inputs(cloud=runtime.cloud,
            project_id=runtime.identity['project_id'], user_id=runtime.identity['user_id'],
            source_reference=artifact_reference, context_reference=context_ref, image_references=images)
        snapshot = await runtime.runs.budget.snapshot(**runtime.identity)
        evidence = await runtime.put(EVIDENCE)
        authorization = await runtime.put(await _clip_authorization(runtime, snapshot=snapshot,
            artifact_reference=artifact_reference, input_reference=input_reference,
            request_reference=request_reference, evidence=evidence))
        await runtime._ensure_postpaid_affordability()
        await service.reserve(**runtime.identity, **runtime.fence, attempt_id=attempt_id,
            input_reference=inputs['evidence_reference'], approval_reference=authorization,
            request_profile_id=AV, usage_job_id=runtime.context['usage_job_id'])
    result = await service.execute(**runtime.identity, **runtime.fence, attempt_id=attempt_id)
    if result['status'] == 'quality_report_ready':
        return {'status': 'ready', 'attempt_id': attempt_id, 'report_reference': result['output_reference']}
    return result


async def validate_clip_av(client, cloud, *, project_id, user_id, run_id, source, proof,
                           input_reference, request_reference=None):
    """Validate exact settled full-source report; never infer audio from samples."""
    service = ProductionAVObservation(client, transport=None, namespace=cloud.namespace)
    rows = await client.select_rows('morpheuswire_production_attempts', filters={
        'id': 'eq.'+str(UUID(proof['attempt_id'])), 'run_id': 'eq.'+str(UUID(run_id)), 'limit': '1'})
    if len(rows) != 1:
        raise AVAuditError('Exact audiovisual attempt unavailable')
    attempt = rows[0]
    report_id = proof['report_reference']['artifact_id']
    if attempt.get('artifact_id') != report_id:
        normalized = await client.select_rows('morpheuswire_av_report_normalizations', filters={
            'attempt_id': 'eq.' + attempt['id'], 'run_id': 'eq.' + run_id, 'limit': '1'})
        if (len(normalized) != 1 or normalized[0]['report_reference'] != proof['report_reference']
                or normalized[0]['original_reference']['artifact_id'] != attempt.get('artifact_id')):
            raise AVAuditError('Audiovisual report lacks exact paid normalization lineage')
    report = await service._read(project_id, user_id, proof['report_reference'], role='observation')
    request = await service._restore(project_id, user_id, attempt)
    context = await service._read(project_id, user_id, request['source_evidence']['context_reference'])
    if (context.get('format') != 'ms.production_av_context/v1'
            or context.get('director_input_reference') != input_reference
            or request_reference is not None and context.get('request_reference') != request_reference):
        raise AVAuditError('Full video/audio report inspected a different director or renderer request')
    if (attempt.get('status') != 'complete' or attempt.get('outcome') != 'delivered'
            or attempt.get('actual_micro_usd') is None or not attempt.get('provider_request_id')
            or report.get('contract_warnings') != [] or report.get('source_reference') != source
            or request['source_reference'] != source or request['request_profile_id'] != AV
            or report.get('request_digest') != attempt['request_digest']
            or report.get('provider_request_id') != attempt['provider_request_id']
            or report.get('provider_response_reference') != attempt.get('response_manifest')
            or not report.get('findings') or report['findings'].get('source_sha256') != source['sha256']):
        raise AVAuditError('Full video/audio report must match its exact settled source and request')
    canonical(report)
    return report
