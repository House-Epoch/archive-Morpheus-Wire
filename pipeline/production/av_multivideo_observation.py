"""Distinct finite multi-source grants on the installed one-POST lifecycle."""
from __future__ import annotations

from uuid import UUID

from pipeline.directing.av_multivideo_paid import (
    MULTIVIDEO,
    archive_sources,
    make_request,
    observed_paid_cost,
    paid_profile,
    report_for,
    validate_approval,
    validate_request,
)
from pipeline.directing.av_profiles import EVIDENCE, EVIDENCE_SHA, AVAuditError
from pipeline.directing.av_transport import ReplicateAVTransport
from pipeline.directing.cloud_images import _token
from pipeline.production.av_multivideo_archive import restore_archive
from pipeline.production.av_observation import PaidAVObservation
from pipeline.production.board import canonical, digest


class ReplicateMultivideoAVTransport(ReplicateAVTransport):
    validate_paid_request = staticmethod(validate_request)


class PaidMultivideoAVObservation(PaidAVObservation):
    validate_paid_request = staticmethod(validate_request)
    observed_paid_cost = staticmethod(observed_paid_cost)
    make_report = staticmethod(report_for)
    begin_rpc = 'morpheuswire_begin_multivideo_av_observation'
    settle_rpc = 'morpheuswire_settle_multivideo_av_observation'

    async def _approval(self, project_id, user_id, run_id, reference, source, *, for_submission):
        value = await self._read(project_id,user_id,reference)
        validate_approval(value,project_id=project_id,user_id=user_id,run_id=run_id,
            source_reference=source,for_submission=for_submission)
        evidence = await self._read(project_id,user_id,value['evidence_reference'])
        if evidence != EVIDENCE or digest(evidence) != EVIDENCE_SHA:
            raise AVAuditError('Exact installed primary billing and schema evidence required')
        return value

    async def _archive(self, project_id, user_id, run_id, reference, *, reproduce):
        # An existing paid request restores its own cloud bytes in _restore;
        # only new spending invokes this expensive full-pixel reproduction.
        from pipeline.production.av_operator import AVOperator
        return await restore_archive(AVOperator(self.client),project_id=project_id,user_id=user_id,
            run_id=run_id,reference=reference,reproduce=reproduce)

    async def reserve(self, *, project_id, user_id, run_id, attempt_id, input_reference,
                      approval_reference, request_profile_id, usage_job_id):
        spec = paid_profile(request_profile_id)
        existing = await self.client.select_rows('morpheuswire_production_attempts',filters={
            'id':'eq.'+str(UUID(attempt_id)),'run_id':'eq.'+str(UUID(run_id)),'limit':'1'})
        if existing:
            request = await self._restore(project_id,user_id,existing[0])
            if (request['input_reference'] != input_reference or request['approval_reference'] != approval_reference
                or request['request_profile_id'] != request_profile_id or existing[0]['usage_job_id'] != usage_job_id):
                raise AVAuditError('Existing multi-video paid attempt cannot be rebound')
            return {'attempt':existing[0],'request_reference':existing[0]['input_manifest']}
        snapshot = await self.budget.snapshot(project_id=project_id,user_id=user_id,run_id=run_id)
        source = await self._archive(project_id,user_id,run_id,input_reference,reproduce=True)
        approval = await self._approval(project_id,user_id,run_id,approval_reference,
            source['source_reference'],for_submission=True)
        if approval['revision_stamp'] != snapshot['revision_stamp'] or approval['archive_reference'] != input_reference:
            raise AVAuditError('Exact current archive and budget authorization required')
        videos,images = archive_sources(source)
        refs = [*videos,*images] if request_profile_id == MULTIVIDEO else [source['audio_reference']]
        urls = []
        origin = self.client.settings.url.rstrip('/')
        for ref in refs:
            artifact,_ = await self.cloud.read(project_id=project_id,user_id=user_id,
                artifact_id=ref['artifact_id'],maximum_bytes=100_000_000)
            if artifact.reference() != ref:
                raise AVAuditError('Exact complete copied provider media required')
            url = await self.client.create_signed_url(artifact.bucket,artifact.object_key,expires_in=86400)
            claims = _token(url,origin=origin,bucket=artifact.bucket,object_key=artifact.object_key)
            urls.append({'reference':ref,'url':url,'issued_at':claims['iat'],'expires_at':claims['exp']})
        request = make_request(project_id=project_id,user_id=user_id,run_id=run_id,identity=request_profile_id,
            archive_reference=input_reference,archive=source,approval_reference=approval_reference,
            snapshot=snapshot,approval=approval,media_urls=urls,origin=origin)
        artifact = await self._put(project_id,user_id,request,role='manifest')
        result = await self.client.rpc('morpheuswire_reserve_multivideo_av_observation',{
            **self.budget._ids(run_id,user_id,attempt_id),
            'p_target_id':source['source_reference']['artifact_id']+spec['suffix'],
            'p_request_digest':request['request_digest'],'p_tariff_snapshot':request['tariff_snapshot'],
            'p_revision_stamp':snapshot['revision_stamp'],'p_input_manifest':artifact.reference(),
            'p_usage_job_id':str(UUID(usage_job_id)),'p_approval_reference':approval_reference,
            'p_approval_canonical':canonical(approval).decode(),'p_archive_canonical':canonical(source).decode()})
        return {'attempt':result,'request_reference':artifact.reference()}

    async def _before_submit(self, project_id, user_id, run_id, request, snapshot):
        validate_request(request,for_submission=True)
        approval = await self._approval(project_id,user_id,run_id,request['approval_reference'],
            request['source_reference'],for_submission=True)
        if (approval['revision_stamp'] != snapshot['revision_stamp']
            or request['revision_stamp'] != snapshot['revision_stamp']
            or approval['archive_reference'] != request['archive_reference']):
            raise AVAuditError('Archive approval or revisions changed before first submission')
        source = await self._archive(project_id,user_id,run_id,request['archive_reference'],reproduce=True)
        if source != request['source_evidence']:
            raise AVAuditError('Complete archived source changed before first submission')
