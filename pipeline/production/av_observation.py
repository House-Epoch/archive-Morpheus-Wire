"""Finite operator observation with durable public budget and usage attribution.

This service has no acceptance or production-worker hook. A scheduler supplies
the existing real job claim. Every invocation performs at most one provider
operation; callers poll by the same attempt ID, never by recreating a request.
"""
from __future__ import annotations

import hashlib
import json
from uuid import UUID

from pipeline.directing.av_media import prepare_av_inputs
from pipeline.directing.av_profiles import (
    AV,
    EVIDENCE,
    EVIDENCE_SHA,
    AVAuditError,
    observed_cost,
    profile,
    tariff,
    validate_approval,
    validate_request,
)
from pipeline.directing.av_report import INSTRUCTION, report_for
from pipeline.directing.cloud_images import _token
from pipeline.directing.paid import ProviderHTTPFailure
from pipeline.production.artifacts import CloudArtifacts
from pipeline.production.board import canonical, digest
from pipeline.production.budget import ProductionBudget


class PaidAVObservation:
    reservation_rpc = 'morpheuswire_reserve_av_observation'
    def __init__(self, persistence, *, transport, namespace='production'):
        self.client, self.transport = persistence, transport
        self.cloud = CloudArtifacts(persistence, namespace=namespace)
        self.budget = ProductionBudget(persistence, namespace=namespace)

    async def _read(self, project_id, user_id, reference, *, role='manifest'):
        artifact, raw = await self.cloud.read(project_id=project_id, user_id=user_id,
            artifact_id=reference['artifact_id'], maximum_bytes=4_000_000)
        if artifact.reference() != reference or artifact.role != role or artifact.media_type != 'application/json':
            raise AVAuditError('Audit evidence differs from its exact owned cloud reference')
        return json.loads(raw)

    async def _put(self, project_id, user_id, value, *, role='observation'):
        return await self.cloud.put(project_id=project_id, user_id=user_id, content=canonical(value),
            media_type='application/json', role=role)

    async def _approval(self, project_id, user_id, run_id, reference, source, *, for_submission):
        value = await self._read(project_id, user_id, reference)
        validate_approval(value, project_id=project_id, user_id=user_id, run_id=run_id,
            source_reference=source, for_submission=for_submission)
        evidence = await self._read(project_id, user_id, value['evidence_reference'])
        if evidence != EVIDENCE or digest(evidence) != EVIDENCE_SHA:
            raise AVAuditError('Operator approval requires exact installed primary billing and schema evidence')
        return value

    async def reserve(self, *, project_id: str, user_id: str, run_id: str, attempt_id: str,
                      input_reference: dict, approval_reference: dict, request_profile_id: str,
                      usage_job_id: str, job_id: str | None = None,
                      fence_token: str | None = None, fence_version: int | None = None) -> dict:
        spec = profile(request_profile_id)
        snapshot = await self.budget.snapshot(project_id=project_id, user_id=user_id, run_id=run_id)
        existing = await self.client.select_rows('morpheuswire_production_attempts', filters={
            'id': 'eq.'+str(UUID(attempt_id)), 'run_id': 'eq.'+str(UUID(run_id)), 'limit': '1'})
        if existing:
            request = await self._restore(project_id, user_id, existing[0])
            if (request['input_reference'] != input_reference or request['approval_reference'] != approval_reference
                    or request['request_profile_id'] != request_profile_id or existing[0]['usage_job_id'] != usage_job_id):
                raise AVAuditError('Existing audit attempt cannot be rebound')
            return {'attempt': existing[0], 'request_reference': existing[0]['input_manifest']}
        source = await self._read(project_id, user_id, input_reference)
        if (source.get('format') != 'ms.full_av_evidence/v1' or source.get('automatic_acceptance') is not False
                or source.get('all_packets_decoded') is not True or source.get('requested_video_fps') != 24
                or source.get('source_sha256') != source['source_reference']['sha256']):
            raise AVAuditError('Complete media preparation evidence required')
        verified = await prepare_av_inputs(cloud=self.cloud, project_id=project_id, user_id=user_id,
            source_reference=source['source_reference'], context_reference=source['context_reference'],
            image_references=source['image_references'])
        if verified['evidence_reference'] != input_reference or verified['audio_reference'] != source['audio_reference']:
            raise AVAuditError('Full media preparation must reproduce from the exact cloud bytes')
        approval = await self._approval(project_id, user_id, run_id, approval_reference,
            source['source_reference'], for_submission=True)
        if approval['revision_stamp'] != snapshot['revision_stamp']:
            raise AVAuditError('Operator approval differs from the active budget revisions')
        context = await self._read(project_id, user_id, source['context_reference'])
        refs = ([source['source_reference'], *source['image_references']] if request_profile_id == AV
                else [source['audio_reference']])
        from pipeline.directing.av_profiles import MAXIMUM_AV_IMAGE_REFERENCES
        if len(refs) > (1 + MAXIMUM_AV_IMAGE_REFERENCES if request_profile_id == AV else 1):
            raise AVAuditError('All source references must fit the finite profile')
        urls = []
        origin = self.client.settings.url.rstrip('/')
        for reference in refs:
            artifact, media_bytes = await self.cloud.read(project_id=project_id, user_id=user_id,
                artifact_id=reference['artifact_id'], maximum_bytes=100_000_000)
            if artifact.reference() != reference:
                raise AVAuditError('Audit media changed before request preparation')
            from pipeline.directing.av_file_transport import stage, object_key
            item = {'reference': reference}
            transport = await stage(self.client, artifact, media_bytes)
            if transport is not None:
                item['transport'] = transport
            key = object_key(item)
            url = await self.client.create_signed_url(artifact.bucket, key, expires_in=86400)
            claims = _token(url, origin=origin, bucket=artifact.bucket, object_key=key)
            urls.append({**item, 'url': url, 'issued_at': claims['iat'], 'expires_at': claims['exp']})
        prompt = canonical({'COMPLETE_AUTHORED_CONTEXT': context, 'EXACT_SOURCE_EVIDENCE': source,
            'REFERENCE_IMAGE_ORDER': source['image_references']}).decode()
        snapshot_tariff = tariff(request_profile_id, revision=snapshot['plan']['tariff_revision'],
            recorded_at=approval['recorded_at']).reservation_snapshot(spec['maximum_quantities'])
        request = {'format': 'ms.paid_av_observation/v2', 'project_id': project_id, 'owner_user_id': user_id,
            'run_id': run_id, 'request_profile_id': request_profile_id,
            'profile': {key: value for key, value in spec.items() if key not in {'meters', 'maximum_quantities'}},
            'input_reference': input_reference, 'approval_reference': approval_reference,
            'source_reference': source['source_reference'], 'source_evidence': source,
            'media_urls': urls, 'origin': origin, 'prompt': prompt, 'system_instruction': INSTRUCTION,
            'tariff_snapshot': snapshot_tariff, 'revision_stamp': snapshot['revision_stamp'],
            'automatic_acceptance': False}
        request['payload'] = ({'input': {'videos': [urls[0]['url']], 'images': [row['url'] for row in urls[1:]],
            'video_fps': 24, 'max_output_tokens': 4096, 'thinking_level': 'high', 'temperature': 1,
            'top_p': 0.95, 'prompt': prompt, 'system_instruction': INSTRUCTION}} if request_profile_id == AV else
            {'version': spec['model_version'], 'input': {'file_url': urls[0]['url'], 'translate': False}})
        request['request_digest'] = digest(request)
        validate_request(request)
        if len(canonical(request)) > 4_000_000:
            raise AVAuditError('Complete audit request exceeds its durable restore byte bound; no context was truncated')
        artifact = await self._put(project_id, user_id, request, role='manifest')
        payload = {
            **self.budget._ids(run_id, user_id, attempt_id),
            'p_target_id': source['source_reference']['artifact_id']+spec['suffix'],
            'p_request_digest': request['request_digest'], 'p_tariff_snapshot': snapshot_tariff,
            'p_revision_stamp': snapshot['revision_stamp'], 'p_input_manifest': artifact.reference(),
            'p_usage_job_id': str(UUID(usage_job_id)), 'p_approval_reference': approval_reference,
            'p_approval_canonical': canonical(approval).decode()}
        if approval.get('format') == 'ms.generated_media_av_authorization/v1':
            payload['p_input_canonical'] = canonical(request).decode()
        if job_id is not None or fence_token is not None or fence_version is not None:
            from pipeline.production.tariffs import _integer
            _integer(fence_version, 'fence version', positive=True)
            payload.update(p_job_id=str(UUID(job_id)), p_fence_token=str(UUID(fence_token)),
                p_fence_version=fence_version)
        result = await self.client.rpc(self.reservation_rpc, payload)
        return {'attempt': result, 'request_reference': artifact.reference()}

    async def _restore(self, project_id, user_id, attempt):
        request = await self._read(project_id, user_id, attempt['input_manifest'])
        validate_request(request)
        if (request['request_digest'] != attempt['request_digest'] or request['project_id'] != project_id
                or request['owner_user_id'] != user_id or request['run_id'] != attempt['run_id']
                or request['tariff_snapshot'] != attempt['tariff_snapshot'] or attempt['category'] != 'agent'
                or attempt['target_id'] != request['source_reference']['artifact_id']+request['profile']['suffix']):
            raise AVAuditError('Durable audit request differs from its paid attempt')
        return request

    async def _before_submit(self, project_id, user_id, run_id, request, snapshot):
        validate_request(request, for_submission=True)
        approval = await self._approval(project_id, user_id, run_id, request['approval_reference'],
            request['source_reference'], for_submission=True)
        if approval['revision_stamp'] != snapshot['revision_stamp'] or request['revision_stamp'] != snapshot['revision_stamp']:
            raise AVAuditError('Audit revision changed before first submission')
        source = await self._read(project_id, user_id, request['input_reference'])
        if source != request['source_evidence']:
            raise AVAuditError('Audit source preparation changed')
        for item in request['media_urls']:
            artifact, _ = await self.cloud.read(project_id=project_id, user_id=user_id,
                artifact_id=item['reference']['artifact_id'], maximum_bytes=100_000_000)
            if artifact.reference() != item['reference']:
                raise AVAuditError('Exact full audit media unavailable before submission')
            from pipeline.directing.av_file_transport import verify
            await verify(self.client, item)

    async def execute(self, *, project_id: str, user_id: str, run_id: str, attempt_id: str,
                      job_id: str, fence_token: str, fence_version: int) -> dict:
        snapshot = await self.budget.snapshot(project_id=project_id, user_id=user_id, run_id=run_id)
        ids = self.budget._ids(run_id, user_id, attempt_id)
        service_ids = {'run_id': run_id, 'user_id': user_id, 'attempt_id': attempt_id}
        recovered = await self.budget.recover_attempt(**service_ids)
        attempt = recovered['attempt']
        request = await self._restore(project_id, user_id, attempt)
        if attempt['status'] == 'complete':
            if attempt.get('outcome') == 'provider_failed':
                return {'status': 'provider_failed', 'attempt': attempt, 'automatic_acceptance': False}
            artifact, raw = await self.cloud.read(project_id=project_id, user_id=user_id,
                artifact_id=attempt['artifact_id'], maximum_bytes=4_000_000)
            report = json.loads(raw)
            if report.get('request_digest') != request['request_digest'] or report.get('automatic_acceptance') is not False:
                raise AVAuditError('Completed advisory artifact differs from its immutable request')
            from pipeline.production.av_report_recovery import recover
            reference, report = await recover(self,
                {'project_id': project_id, 'user_id': user_id, 'run_id': run_id},
                {'job_id': job_id, 'fence_token': fence_token, 'fence_version': fence_version},
                attempt, request, report, artifact.reference())
            return self._result(attempt, reference, report)
        response_reference = attempt.get('response_manifest')
        if not response_reference and not attempt.get('provider_request_id') and recovered['action'] not in {
                'cancel_stale_reservation', 'operator_reconciliation', 'no_submission'}:
            await self._before_submit(project_id, user_id, run_id, request, snapshot)
            await self.transport.verify_profile(request)
        if response_reference:
            response = await self._read(project_id, user_id, response_reference, role='observation')
        else:
            try:
                if attempt.get('provider_request_id'):
                    receipt = await self.transport.recover(attempt['provider_request_id'])
                else:
                    if recovered['action'] in {'cancel_stale_reservation', 'operator_reconciliation', 'no_submission'}:
                        return {'status': recovered['action'], 'attempt': attempt, 'automatic_acceptance': False}
                    begun = await self.client.rpc('morpheuswire_begin_av_observation', {
                        **ids, 'p_job_id': str(UUID(job_id)), 'p_fence_token': str(UUID(fence_token)),
                        'p_fence_version': fence_version, 'p_request_digest': request['request_digest']})
                    if not begun['may_submit']:
                        return {'status': 'submission_already_started', 'attempt': begun['attempt'], 'automatic_acceptance': False}

                    async def identity(value, raw):
                        nonlocal attempt
                        attempt = await self.budget.record_receipt(**service_ids, request_digest=request['request_digest'],
                            provider_request_id=value, receipt={'provider': 'replicate', 'model': request['profile']['model'],
                                'operation': request['profile']['operation'], 'request_id': value,
                                'response_digest': hashlib.sha256(raw).hexdigest()})

                    receipt = await self.transport.submit(request, on_identity=identity)
            except (AVAuditError, ProviderHTTPFailure) as exc:
                diagnostic = await self._put(project_id, user_id, {
                    'format': 'ms.av_transport_diagnostic/v1', 'request_digest': request['request_digest'],
                    'provider_request_id': attempt.get('provider_request_id'),
                    'failure_type': type(exc).__name__, 'evidence': getattr(exc, 'evidence', None)})
                await self.budget.record_diagnostic(**service_ids, request_digest=request['request_digest'],
                    diagnostic_manifest=diagnostic.reference())
                return {'status': 'awaiting_same_response' if attempt.get('provider_request_id') else 'operator_reconciliation',
                    'attempt': attempt, 'diagnostic_reference': diagnostic.reference(), 'automatic_acceptance': False}
            response = receipt.prediction
            if response['id'] != attempt.get('provider_request_id'):
                raise AVAuditError('Paid audit returned a different provider identity')
            raw = await self.cloud.put(project_id=project_id, user_id=user_id, content=receipt.raw,
                role='observation', media_type='application/json')
            if response.get('status') in {'starting', 'processing'}:
                await self.budget.record_diagnostic(**service_ids, request_digest=request['request_digest'],
                    diagnostic_manifest=raw.reference())
                return {'status': 'awaiting_same_response', 'attempt': attempt, 'automatic_acceptance': False}
            attempt = await self.budget.record_response(**service_ids, request_digest=request['request_digest'],
                provider_request_id=response['id'], response_manifest=raw.reference())
            response_reference = raw.reference()
        from pipeline.production.av_input_failure import matches, settle
        if matches(request, response):
            return await settle(self, identity={'project_id': project_id, 'user_id': user_id, 'run_id': run_id},
                fence={'job_id': job_id, 'fence_token': fence_token, 'fence_version': fence_version},
                attempt=attempt, request=request, response=response, response_reference=response_reference)
        try:
            cost, usage = observed_cost(request, response)
        except AVAuditError as exc:
            diagnostic = await self._put(project_id, user_id, {'format': 'ms.av_cost_reconciliation/v1',
                'request_digest': request['request_digest'], 'response_reference': response_reference, 'reason': str(exc)})
            await self.budget.record_diagnostic(**service_ids, request_digest=request['request_digest'],
                diagnostic_manifest=diagnostic.reference())
            return {'status': 'awaiting_actual_cost', 'attempt': attempt,
                'diagnostic_reference': diagnostic.reference(), 'automatic_acceptance': False}
        report = report_for(request, response, response_reference)
        artifact = await self._put(project_id, user_id, report)
        settlement = {
            **ids, 'p_actual_micro_usd': cost, 'p_actual_generated_ms': 0, 'p_outcome': 'delivered',
            'p_job_id': str(UUID(job_id)), 'p_fence_token': str(UUID(fence_token)),
            'p_fence_version': fence_version,
            'p_artifact_id': artifact.artifact_id, 'p_provider_usage': usage,
            'p_terminal_receipt': {'request_id': response['id'], 'status': 'succeeded',
                'response_digest': response_reference['sha256'], 'actual_micro_usd': cost, 'actual_generated_ms': 0}}
        attempt = await self.client.rpc('morpheuswire_settle_av_observation', settlement)
        return self._result(attempt, artifact.reference(), report)

    @staticmethod
    def _result(attempt, reference, report):
        return {'status': 'report_with_warnings' if report['contract_warnings'] else 'quality_report_ready',
            'attempt': attempt, 'output_reference': reference, 'contract_warnings': report['contract_warnings'],
            'automatic_acceptance': False}
