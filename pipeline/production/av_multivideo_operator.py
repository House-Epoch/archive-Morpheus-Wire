"""Explicit multi-source operation on the existing cloud queue, Stop and wallet."""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from uuid import UUID

from pipeline.directing.av_multivideo_paid import (
    APPROVAL_FORMAT,
    PROFILES,
    observed_paid_cost,
    validate_request,
)
from pipeline.directing.av_profiles import EVIDENCE, EVIDENCE_SHA
from pipeline.production.av_multivideo import inspect_multivideo_source
from pipeline.production.av_multivideo_archive import publish_archive
from pipeline.production.av_multivideo_observation import PaidMultivideoAVObservation
from pipeline.production.av_operator import (
    CAP,
    JOB_KEY,
    AVOperator,
    identity,
    require,
    stable,
)
from pipeline.production.board import canonical
from pipeline.storyatom.contracts import contract_call

SELECTION_FORMAT = 'ms.operator_multivideo_av_selection/v1'
DISPATCH_FORMAT = 'ms.operator_multivideo_av_dispatch/v1'
CONTROL_FORMAT = 'ms.operator_multivideo_av_control/v1'
CAPABILITY = 'operator_multivideo_av_audit/v1'


def selection(value):
    keys = {'format','source_project_id','user_id','source_run_id','clip_id','source_reference',
        'candidate_reference','director_input_reference','direction_reference','compiled_request_reference',
        'media_attempt_id','image_references','audit_project_id','audit_run_id','reason','recorded_at',
        'expires_at','maximum_micro_usd','operator_authorized','automatic_acceptance',
        'request_profile_ids','rejected_review_id'}
    require(isinstance(value,dict) and set(value) == keys,'Exact separate multi-video operator selection required')
    require(value['format'] == SELECTION_FORMAT and value['operator_authorized'] is True
        and value['automatic_acceptance'] is False and type(value['maximum_micro_usd']) is int
        and value['maximum_micro_usd'] == CAP and value['request_profile_ids'] == list(PROFILES),
        'Exact six-dollar multi-video pair authorization required')
    for key in ('user_id','source_run_id','audit_run_id','media_attempt_id'):
        UUID(value[key])
    if value['rejected_review_id'] is not None:
        UUID(value['rejected_review_id'])
    require(value['audit_project_id'] != value['source_project_id'] and value['audit_run_id'] != value['source_run_id'],
        'Audit must be isolated from source production')
    require(isinstance(value['reason'],str) and value['reason'].strip(),'Concrete operator reason required')
    refs = value['image_references']
    require(isinstance(refs,list) and len(refs) <= 32 and len({row['artifact_id'] for row in refs}) == len(refs),
        'Every original image must fit the finite 32-image archive')
    start,end = [datetime.fromisoformat(value[key].replace('Z','+00:00')) for key in ('recorded_at','expires_at')]
    require(start.tzinfo and end.tzinfo and 0 < (end-start).total_seconds() <= 86400,
        'At-most-24-hour exact operator window required')
    return value


class MultivideoAVOperator(AVOperator):
    profile_ids = PROFILES
    control_format = CONTROL_FORMAT
    validate_selection = staticmethod(selection)
    paid_observation = PaidMultivideoAVObservation
    validate_paid_request = staticmethod(validate_request)
    observed_paid_cost = staticmethod(observed_paid_cost)

    async def inspect(self, selected):
        # Same metadata-only source lineage checks. Expensive full motion/PNG
        # reproduction is intentionally confined to prepare on a claimed worker.
        result = await super().inspect(selected)
        return {**result,'format':'ms.operator_multivideo_av_inspection/v1',
            'representation_verified':False,'maximum_original_images':32,'maximum_provider_stills':10}

    async def dispatch(self, *, source_project_id, user_id, selection_reference, worker_revision):
        selected = await self.load_selection(source_project_id,user_id,selection_reference)
        await self.inspect(selected)
        require(isinstance(worker_revision,str) and 1 <= len(worker_revision) <= 12 and worker_revision != 'dev',
            'Exact dispatch build revision required')
        return await self.client.rpc('morpheuswire_dispatch_multivideo_av_audit',{
            'p_owner_user_id':user_id,'p_selection_reference':selection_reference,
            'p_selection_canonical':canonical(selected).decode(),'p_worker_revision':worker_revision})

    async def prepare(self, *, dispatch, binding):
        selected = selection(dispatch['selection'])
        await self.fence(dispatch,binding)
        require(datetime.now(timezone.utc) < datetime.fromisoformat(selected['expires_at'].replace('Z','+00:00')),
            'New preparation requires unexpired explicit selection')
        inspected = await self.inspect(selected)
        control = {'format':CONTROL_FORMAT,'project_id':selected['audit_project_id'],'user_id':selected['user_id'],
            'run_id':selected['audit_run_id'],'selection_reference':dispatch['selection_reference'],'selection':selected,
            'maximum_micro_usd':CAP,'automatic_acceptance':False,'profiles':list(PROFILES),
            'attempts':{item:stable(selected['audit_run_id'],item) for item in PROFILES},
            'usage_job_id':stable(selected['audit_run_id'],'usage'),'job_id':stable(selected['audit_run_id'],'queue'),
            'job_key':JOB_KEY}
        from core.financials import job_credits_billed
        wallet = await self.client.get_wallet(selected['user_id'])
        require(wallet and wallet['balance_credits'] >= job_credits_billed(CAP/1_000_000),
            'Existing real wallet cannot cover the full pair')
        exact = {key:selected[key] for key in ('clip_id','source_reference','candidate_reference',
            'director_input_reference','direction_reference','compiled_request_reference')}
        exact.update(project_id=selected['source_project_id'],user_id=selected['user_id'],run_id=selected['source_run_id'])
        originals = await inspect_multivideo_source(self.client,selected=exact,rejected_review_id=selected['rejected_review_id'])
        require(originals['source_authentication']['attempt']['id'] == selected['media_attempt_id']
            and originals['projection']['semantic_context']['director_input']['attachments']
                == inspected['context']['director_input']['attachments'],
            'Original source or complete image order changed during preparation')
        archive_reference,archive = await publish_archive(self,inspected=originals,control=control,binding=binding)
        stamp = deepcopy(inspected['source_revision_stamp'])
        stamp['budget_revision'] = 'av-audit-'+control['run_id']
        plan = deepcopy(inspected['source_plan'])
        plan.update(budget_revision=stamp['budget_revision'],tariff_revision='av-audit-'+EVIDENCE_SHA,
            authorized_micro_usd=CAP,repair_hold_micro_usd=0,image_attempt_cap=0,video_attempt_cap=0,
            agent_call_cap=2,generated_video_ms_cap=0,delivered_video_ms_cap=0,
            contract_repair_call_cap=0,semantic_replan_cap=0)
        await contract_call({'operation':'validate','type':'BudgetPlan','value':plan})
        await self.fence(dispatch,binding)
        await self.budget.create(**identity(control),plan=plan,revision_stamp=stamp)
        evidence = await self.put(control,EVIDENCE)
        approval = {'format':APPROVAL_FORMAT,'project_id':control['project_id'],'owner_user_id':selected['user_id'],
            'run_id':control['run_id'],'source_reference':archive['source_reference'],'request_profile_ids':list(PROFILES),
            'maximum_micro_usd':CAP,'evidence_sha256':EVIDENCE_SHA,'automatic_acceptance':False,
            'operator_authorized':True,'reason':selected['reason'],'recorded_at':selected['recorded_at'],
            'expires_at':selected['expires_at'],'revision_stamp':stamp,'evidence_reference':evidence,
            'archive_reference':archive_reference}
        control.update(input_reference=archive_reference,archive_reference=archive_reference,
            approval_reference=await self.put(control,approval),plan=plan,revision_stamp=stamp,
            source_reference=archive['source_reference'])
        control_reference = await self.put(control,control)
        await self.fence(dispatch,binding)
        await self.client.rpc('morpheuswire_attach_multivideo_av_control',{
            'p_run_id':control['run_id'],'p_owner_user_id':selected['user_id'],
            **{'p_'+key:binding[key] for key in ('job_id','fence_token','fence_version')},
            'p_control_reference':control_reference,'p_control_canonical':canonical(control).decode(),
            'p_archive_canonical':canonical(archive).decode()})
        return control_reference

    async def load_control(self, project_id, user_id, reference):
        control = await super().load_control(project_id,user_id,reference)
        require(control['archive_reference'] == control['input_reference'],
            'Exact registered multi-video archive required')
        return control
