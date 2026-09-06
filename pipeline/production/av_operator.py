"""Finite operator AV audit: cloud-only preparation, exact claims and known-cost settlement."""
from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager
from copy import deepcopy
from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID, uuid5

from pipeline.directing.av_context import (
    COMPILED_MAX_BYTES,
    CONTEXT_FORMAT,
    compiled_context,
)
from pipeline.directing.av_media import inspect_full_media, prepare_av_inputs
from pipeline.directing.av_profiles import (
    AUDIO,
    AV,
    EVIDENCE,
    EVIDENCE_SHA,
    observed_cost,
    validate_request,
)
from pipeline.production.artifacts import CloudArtifacts
from pipeline.production.av_observation import PaidAVObservation
from pipeline.production.board import canonical
from pipeline.production.budget import ProductionBudget
from pipeline.production.media_contract import require_clean_media_contract
from pipeline.storyatom.contracts import contract_call

PROFILES = (AV, AUDIO)
CAP = 6_000_000
FORMAT = 'ms.operator_av_control/v1'
JOB_KEY = 'operator_av_audit'
CAPABILITY = 'operator_av_audit/v1'


class OperatorError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise OperatorError(message)


def identity(value):
    return {key: value[key] for key in ('project_id', 'user_id', 'run_id')}


def stable(run_id, label):
    return str(uuid5(UUID(run_id), 'ms.operator_av:' + label))


def selection(value):
    expected = {'format', 'source_project_id', 'user_id', 'source_run_id', 'clip_id',
        'source_reference', 'candidate_reference', 'director_input_reference', 'direction_reference',
        'compiled_request_reference', 'media_attempt_id', 'image_references', 'audit_project_id',
        'audit_run_id', 'reason', 'recorded_at', 'expires_at', 'maximum_micro_usd',
        'operator_authorized', 'automatic_acceptance'}
    require(isinstance(value, dict) and set(value) == expected, 'Exact operator source selection required')
    require(value['format'] == 'ms.operator_av_selection/v1' and value['operator_authorized'] is True
        and value['automatic_acceptance'] is False and value['maximum_micro_usd'] == CAP,
        'Separate explicit six-dollar advisory selection required')
    for key in ('user_id', 'source_run_id', 'audit_run_id', 'media_attempt_id'):
        UUID(value[key])
    require(value['audit_project_id'] != value['source_project_id'] and
        value['audit_run_id'] != value['source_run_id'], 'Audit must be isolated from source production')
    require(isinstance(value['reason'], str) and value['reason'].strip(), 'Concrete operator reason required')
    images = value['image_references']
    require(isinstance(images, list) and len(images) <= 10 and
        len({row['artifact_id'] for row in images}) == len(images), 'Complete original reference set must fit ten images')
    start, end = (datetime.fromisoformat(value[key].replace('Z', '+00:00')) for key in ('recorded_at', 'expires_at'))
    require(start.tzinfo is not None and end.tzinfo is not None and 0 < (end-start).total_seconds() <= 86400,
        'Approval must have an exact at-most-24-hour window')
    return value


class AVOperator:
    profile_ids = PROFILES
    control_format = FORMAT
    validate_selection = staticmethod(selection)
    paid_observation = PaidAVObservation
    validate_paid_request = staticmethod(validate_request)
    observed_paid_cost = staticmethod(observed_cost)
    def __init__(self, client, *, transport=None, settle_wallet=None):
        self.client = client
        self.cloud = CloudArtifacts(client, namespace='production')
        self.budget = ProductionBudget(client)
        self.transport = transport
        self.settle_wallet = settle_wallet

    async def rows(self, table, filters):
        return await self.client.select_rows(table, filters={**filters, 'limit': '3'})

    async def one(self, table, filters):
        rows = await self.rows(table, filters)
        require(len(rows) == 1, 'Exact single owned '+table+' row required')
        return rows[0]

    async def read(self, project, user, reference, role, *, maximum=4_000_000, mime='application/json'):
        artifact, raw = await self.cloud.read(project_id=project, user_id=user,
            artifact_id=reference['artifact_id'], maximum_bytes=maximum)
        require(artifact.reference() == reference and artifact.role == role and artifact.media_type == mime,
            'Artifact differs from its exact owned source reference')
        return artifact, raw

    async def document(self, project, user, reference, role='manifest', *, maximum=4_000_000):
        _, raw = await self.read(project, user, reference, role, maximum=maximum)
        value = json.loads(raw)
        require(isinstance(value, dict), 'Exact JSON object required')
        return value

    async def put(self, control, value, *, role='manifest', mime='application/json'):
        artifact = await self.cloud.put(project_id=control['project_id'], user_id=control['user_id'],
            content=value if isinstance(value, bytes) else canonical(value), role=role, media_type=mime)
        return artifact.reference()

    async def load_selection(self, project, user, reference):
        value = self.validate_selection(await self.document(project, user, reference))
        require(value['source_project_id'] == project and value['user_id'] == user,
            'Selection belongs to another source project or owner')
        return value

    async def inspect(self, selected):
        """Metadata and immutable JSON reads only. No FFmpeg, signed URLs, uploads or jobs."""
        value = self.validate_selection(selected)
        project, user = value['source_project_id'], value['user_id']
        await self.cloud.authorize(project, user)
        budget = await self.budget.snapshot(project_id=project, user_id=user, run_id=value['source_run_id'])
        candidate = await self.document(project, user, value['candidate_reference'])
        acceptance = candidate.get('acceptance') or {}
        expected = {'input_reference': value['director_input_reference'], 'direction_reference': value['direction_reference'],
            'request_reference': value['compiled_request_reference'], 'video_attempt_id': value['media_attempt_id']}
        require(candidate.get('stage') == 'clips' and candidate.get('target_id') == value['clip_id']
            and candidate.get('artifact_reference') == value['source_reference']
            and all(acceptance.get(key) == item for key, item in expected.items()), 'Candidate/source lineage differs')
        director = await self.document(project, user, value['director_input_reference'])
        require(director.get('format') == 'morpheus.video_director_input/v2', 'Exact video director context required')
        exact_images = [{key: item[key] for key in ('artifact_id', 'sha256', 'media_type', 'durable_uri')}
            for item in director['attachments']]
        require(exact_images == value['image_references'], 'The complete ordered original director image set is required')
        task = json.loads(director['task_json'])
        require(task['PROJECT']['project_id'] == project and task['TARGET_CLIP']['intent']['clip_id'] == value['clip_id'],
            'Director context belongs to another source')
        direction = await self.document(project, user, value['direction_reference'], 'observation')
        compiled = await self.document(project, user, value['compiled_request_reference'], maximum=COMPILED_MAX_BYTES)
        attempt = await self.one('morpheuswire_production_attempts', {'id': 'eq.'+value['media_attempt_id'],
            'run_id': 'eq.'+value['source_run_id']})
        require(attempt['status'] == 'complete' and attempt.get('outcome') == 'delivered'
            and attempt.get('artifact_id') == value['source_reference']['artifact_id']
            and type(attempt.get('actual_micro_usd')) is int
            and attempt['input_manifest'] == value['compiled_request_reference']
            and attempt['request_digest'] == compiled['request_digest'], 'Source renderer must be exactly settled')
        await require_clean_media_contract(self.client, self.cloud, project_id=project, user_id=user,
            run_id=value['source_run_id'], attempt_id=value['media_attempt_id'], output_reference=value['source_reference'])
        wallet = await self.one('morpheuswire_media_item_charges', {'project_id': 'eq.'+project,
            'user_id': 'eq.'+user, 'metadata->>production_attempt_id': 'eq.'+value['media_attempt_id']})
        require(wallet.get('status') == 'settled' and wallet.get('provider_request_id') == attempt.get('provider_request_id')
            and wallet.get('metadata', {}).get('cloud_artifact') == value['source_reference']
            and Decimal(str(wallet['actual_cost_usd']))*1_000_000 == attempt['actual_micro_usd'],
            'Exact original real media wallet settlement required')
        refs = [value['source_reference'], *exact_images]
        for index, reference in enumerate(refs):
            artifact = await self.cloud.describe(project_id=project, user_id=user, artifact_id=reference['artifact_id'],
                maximum_bytes=100_000_000 if index == 0 else 7_000_000)
            require(artifact.reference() == reference and
                (artifact.role == 'clip' and artifact.media_type == 'video/mp4' if index == 0
                 else artifact.media_type in {'image/png', 'image/jpeg'}), 'Original full media metadata differs')
        return {'format': 'ms.operator_av_inspection/v1', 'source_reference': value['source_reference'],
            'image_count': len(exact_images), 'maximum_micro_usd': CAP, 'provider_posts': 0,
            'source_bytes_decoded': False, 'human_accepted': False,
            'context': {'format': CONTEXT_FORMAT, 'source_project_id': project, 'source_run_id': value['source_run_id'],
                'director_input_reference': value['director_input_reference'], 'director_input': director,
                'direction_reference': value['direction_reference'], 'direction': direction,
                'compiled_request_reference': value['compiled_request_reference'],
                'compiled_request': compiled_context(compiled, value['compiled_request_reference'], exact_images),
                'candidate_reference': value['candidate_reference'], 'candidate': candidate},
            'source_plan': budget['plan'], 'source_revision_stamp': candidate['revision_stamp']}

    async def insert_once(self, table, row, *, keys=('id',)):
        # DB ignore-duplicates never overwrites another owner or a prior attempt.
        await self.client._request('POST', '/rest/v1/'+table, params={'on_conflict': ','.join(keys)},
            headers=self.client._headers({'Prefer': 'resolution=ignore-duplicates,return=minimal'}), json=row)
        return await self.one(table, {key: 'eq.'+str(row[key]) for key in keys})

    async def dispatch(self, *, source_project_id, user_id, selection_reference, worker_revision):
        selected = await self.load_selection(source_project_id, user_id, selection_reference)
        await self.inspect(selected)
        require(isinstance(worker_revision, str) and 1 <= len(worker_revision) <= 12 and worker_revision != 'dev',
            'Exact dispatch build revision required')
        return await self.client.rpc('morpheuswire_dispatch_av_audit', {
            'p_owner_user_id': user_id, 'p_selection_reference': selection_reference,
            'p_selection_canonical': canonical(selected).decode(), 'p_worker_revision': worker_revision})

    async def resume(self, *, project_id, user_id, control_reference, request_id, reason):
        """Explicit same-job recovery only; SQL excludes unknown or unsubmitted work."""
        control = await self.load_control(project_id, user_id, control_reference)
        request_id = str(UUID(request_id))
        require(isinstance(reason, str) and 1 <= len(reason.strip()) <= 8000,
            'Concrete recovery reason required')
        return await self.client.rpc('morpheuswire_resume_av_audit', {
            'p_run_id': control['run_id'], 'p_owner_user_id': user_id,
            'p_control_reference': control_reference, 'p_request_id': request_id, 'p_reason': reason})

    async def prepare(self, *, dispatch, binding):
        selected = self.validate_selection(dispatch['selection'])
        source_project_id, user_id = selected['source_project_id'], selected['user_id']
        selection_reference = dispatch['selection_reference']
        await self.fence(dispatch, binding)
        require(datetime.now(timezone.utc) < datetime.fromisoformat(selected['expires_at'].replace('Z', '+00:00')),
            'New preparation requires unexpired explicit selection')
        inspected = await self.inspect(selected)
        control = {'format': self.control_format, 'project_id': selected['audit_project_id'], 'user_id': user_id,
            'run_id': selected['audit_run_id'], 'selection_reference': selection_reference,
            'selection': selected, 'maximum_micro_usd': CAP, 'automatic_acceptance': False,
            'profiles': list(self.profile_ids), 'attempts': {item: stable(selected['audit_run_id'], item) for item in self.profile_ids},
            'usage_job_id': stable(selected['audit_run_id'], 'usage'), 'job_id': stable(selected['audit_run_id'], 'queue'),
            'job_key': JOB_KEY}
        # All decoding occurs on the approved cloud worker, before reservation.
        _, source_raw = await self.read(source_project_id, user_id, selected['source_reference'], 'clip',
            maximum=100_000_000, mime='video/mp4')
        await asyncio.to_thread(inspect_full_media, source_raw)
        from core.financials import job_credits_billed
        wallet = await self.client.get_wallet(user_id)
        require(wallet is not None and wallet['balance_credits'] >= job_credits_billed(CAP/1_000_000),
            'Existing real wallet cannot cover the full pair')
        copied, provenance = [], []
        for index, reference in enumerate([selected['source_reference'], *selected['image_references']]):
            original, raw = await self.cloud.read(project_id=source_project_id, user_id=user_id,
                artifact_id=reference['artifact_id'], maximum_bytes=100_000_000 if index == 0 else 7_000_000)
            require(original.reference() == reference, 'Source changed before immutable cloud copy')
            target = await self.put(control, raw, role=original.role, mime=original.media_type)
            require(target['sha256'] == reference['sha256'], 'Cloud copy content hash differs')
            copied.append(target)
            provenance.append({'source_project_id': source_project_id, 'source_reference': reference,
                'copied_reference': target})
        # Retain the exact original JSON bytes as separate immutable artifacts,
        # in addition to the complete semantic bundle supplied to the AV model.
        for key, role in (('director_input_reference', 'manifest'), ('direction_reference', 'observation'),
                          ('compiled_request_reference', 'manifest'), ('candidate_reference', 'manifest')):
            _, raw = await self.read(source_project_id, user_id, selected[key], role,
                maximum=COMPILED_MAX_BYTES if key == 'compiled_request_reference' else 4_000_000)
            target = await self.put(control, raw, role=role)
            require(target['sha256'] == selected[key]['sha256'], 'Complete original context copy differs')
            provenance.append({'source_project_id': source_project_id, 'source_reference': selected[key],
                'copied_reference': target})
        control['copy_provenance_reference'] = await self.put(control, {'format': 'ms.operator_av_copies/v1',
            'selection_reference': selection_reference, 'copies': provenance, 'human_accepted': False})
        context_ref = await self.put(control, {**inspected['context'],
            'copy_provenance_reference': control['copy_provenance_reference'],
            'source_copy': {'original_reference': selected['source_reference'], 'copied_reference': copied[0]},
            'image_copies_in_order': [{'image_index': index+1, 'original_reference': original,
                'copied_reference': copy} for index, (original, copy) in enumerate(zip(
                    selected['image_references'], copied[1:], strict=True))]})
        inputs = await prepare_av_inputs(cloud=self.cloud, project_id=control['project_id'], user_id=user_id,
            source_reference=copied[0], context_reference=context_ref, image_references=copied[1:])
        stamp = deepcopy(inspected['source_revision_stamp'])
        stamp['budget_revision'] = 'av-audit-'+control['run_id']
        plan = deepcopy(inspected['source_plan'])
        plan.update(budget_revision=stamp['budget_revision'], tariff_revision='av-audit-'+EVIDENCE_SHA,
            authorized_micro_usd=CAP, repair_hold_micro_usd=0, image_attempt_cap=0, video_attempt_cap=0,
            agent_call_cap=2, generated_video_ms_cap=0, delivered_video_ms_cap=0,
            contract_repair_call_cap=0, semantic_replan_cap=0)
        await contract_call({'operation': 'validate', 'type': 'BudgetPlan', 'value': plan})
        await self.budget.create(**identity(control), plan=plan, revision_stamp=stamp)
        evidence = await self.put(control, EVIDENCE)
        approval = {'format': 'ms.operator_av_approval/v1', 'project_id': control['project_id'],
            'owner_user_id': user_id, 'run_id': control['run_id'], 'source_reference': copied[0],
            'request_profile_ids': list(self.profile_ids), 'maximum_micro_usd': CAP, 'evidence_sha256': EVIDENCE_SHA,
            'automatic_acceptance': False, 'operator_authorized': True, 'reason': selected['reason'],
            'recorded_at': selected['recorded_at'], 'expires_at': selected['expires_at'],
            'revision_stamp': stamp, 'evidence_reference': evidence}
        control.update(input_reference=inputs['evidence_reference'], approval_reference=await self.put(control, approval),
            plan=plan, revision_stamp=stamp, source_reference=copied[0])
        control_reference = await self.put(control, control)
        await self.fence(dispatch, binding)
        await self.client.rpc('morpheuswire_attach_av_audit_control', {
            'p_run_id': control['run_id'], 'p_owner_user_id': user_id,
            **{'p_'+key: binding[key] for key in ('job_id', 'fence_token', 'fence_version')},
            'p_control_reference': control_reference})
        return control_reference

    async def load_control(self, project_id, user_id, reference):
        control = await self.document(project_id, user_id, reference)
        require(control.get('format') == self.control_format and control.get('project_id') == project_id
            and control.get('user_id') == user_id and control.get('maximum_micro_usd') == CAP
            and control.get('profiles') == list(self.profile_ids) and control.get('automatic_acceptance') is False,
            'Exact immutable operator control required')
        selected = self.validate_selection(control['selection'])
        require(selected['audit_project_id'] == project_id and selected['audit_run_id'] == control['run_id']
            and selected['user_id'] == user_id and control['attempts'] == {p: stable(control['run_id'], p) for p in self.profile_ids}
            and control['usage_job_id'] == stable(control['run_id'], 'usage')
            and control['job_id'] == stable(control['run_id'], 'queue')
            and control['job_key'] == JOB_KEY, 'Stable audit identities changed')
        return control

    async def inspect_control(self, project_id, user_id, reference):
        """Developer-side observation of existing DB/Storage only, even after expiry."""
        control = await self.load_control(project_id, user_id, reference)
        budget = await self.budget.snapshot(**identity(control))
        attempts = await self.rows('morpheuswire_production_attempts', {'run_id': 'eq.'+control['run_id']})
        require({row['id'] for row in attempts} <= set(control['attempts'].values()),
            'Unrelated attempt exists in the finite audit budget')
        result = {'format': 'ms.operator_av_readonly_status/v1', **identity(control),
            'held_micro_usd': budget['held_micro_usd'], 'committed_micro_usd': budget['committed_micro_usd'],
            'attempts': [{'id': row['id'], 'status': row['status'], 'provider_request_id': row.get('provider_request_id'),
                'response_manifest': row.get('response_manifest')} for row in attempts],
            'provider_posts': 0, 'automatic_acceptance': False}
        if len(attempts) == 2 and all(row['status'] == 'complete' for row in attempts):
            result['verified_pair'] = await self.known_pair(control)
        stops = await self.rows('morpheuswire_av_audit_stops', {'run_id': 'eq.'+control['run_id']})
        if stops:
            result['stop'] = stops[0]
            result['canceled_slots'] = await self.canceled_slots(control, attempts)
            complete = {row['id'] for row in attempts if row['status'] == 'complete'}
            canceled = {row['attempt_id'] for row in result['canceled_slots']}
            if complete | canceled == set(control['attempts'].values()):
                result['verified_partial_or_canceled'] = await self.known_pair(control, allow_canceled=True)
        return result

    async def needs_provider_transport(self, control, *, stopped=False):
        """Stored terminal bytes and unknown no-ID holds need no provider config."""
        rows = await self.rows('morpheuswire_production_attempts', {'run_id': 'eq.'+control['run_id']})
        expected = set(control['attempts'].values())
        require({row['id'] for row in rows} <= expected, 'Unrelated attempt exists in the finite audit budget')
        if not stopped and len(rows) != len(expected):
            return True
        return any(row['status'] != 'complete' and not row.get('response_manifest')
            and ((not stopped and row['status'] == 'reserved') or row.get('provider_request_id')) for row in rows)

    async def advance_stopped(self, *, dispatch, binding, guard, poll_seconds=720):
        """Retrieve existing paid identities after Stop; never reserve or submit."""
        require(type(poll_seconds) is int and 0 <= poll_seconds <= 900, 'Finite polling window required')
        stopped = await self.one('morpheuswire_av_audit_stops', {'run_id': 'eq.'+dispatch['run_id']})
        await self.one('morpheuswire_av_audit_stop_reconciliations', {'run_id': 'eq.'+dispatch['run_id']})
        require(stopped['project_id'] == dispatch['project_id'] and stopped['owner_user_id'] == dispatch['user_id']
            and stopped['job_id'] == binding['job_id'], 'Exact durable stopped audit required')
        reference = dispatch.get('control_reference')
        control = (await self.load_control(dispatch['project_id'], dispatch['user_id'], reference) if reference else
            {**identity(dispatch), 'job_id': binding['job_id'], 'job_key': JOB_KEY,
                'usage_job_id': stable(dispatch['run_id'], 'usage'),
                'attempts': {profile: stable(dispatch['run_id'], profile) for profile in self.profile_ids}})
        if reference is not None:
            require(control['selection'] == dispatch['selection']
                and control['selection_reference'] == dispatch['selection_reference']
                and control['run_id'] == dispatch['run_id'] and control['job_id'] == binding['job_id'],
                'Stopped control differs from this exact operator dispatch')
        if reference is None:
            # Stop during preparation has no paid authority. No invented budget,
            # usage row, provider response or zero-priced invoice is needed.
            attempts = await self.rows('morpheuswire_production_attempts', {'run_id': 'eq.'+control['run_id']})
            proofs = await self.canceled_slots(control, attempts)
            budgets = await self.rows('morpheuswire_production_budgets', {'id': 'eq.'+control['run_id']})
            usages = await self.rows('morpheuswire_token_usage', {'usage_job_id': 'eq.'+control['usage_job_id']})
            require(not attempts and not usages and len(proofs) == 2
                and all(row['kind'] == 'never_reserved' for row in proofs)
                and all(row['held_micro_usd'] == row['committed_micro_usd'] == 0 for row in budgets),
                'Unprepared canceled audit cannot hide paid work')
            return await self.publish_completion(control, None, binding, guard, {'actual_micro_usd': 0,
                'reports': [], 'canceled_slots': proofs, 'audit_status': 'canceled', 'automatic_acceptance': False})
        await self.usage(control, reference, binding, stopped=True)
        paid = self.paid_observation(self.client, transport=self.transport)
        end = asyncio.get_running_loop().time()+poll_seconds
        while True:
            attempts = await self.rows('morpheuswire_production_attempts', {'run_id': 'eq.'+control['run_id']})
            proofs = await self.canceled_slots(control, attempts)
            canceled = {row['attempt_id'] for row in proofs}
            require({row['id'] for row in attempts} | canceled == set(control['attempts'].values()),
                'Stopped audit has incomplete cancellation proof')
            statuses = []
            for attempt in attempts:
                if attempt['id'] in canceled:
                    continue
                await guard()
                if not attempt.get('provider_request_id') and not attempt.get('response_manifest'):
                    statuses.append('operator_reconciliation')
                    continue
                result = await paid.execute(**identity(control), attempt_id=attempt['id'],
                    **{key: binding[key] for key in ('job_id', 'fence_token', 'fence_version')})
                statuses.append(result['status'])
            if all(status in {'quality_report_ready', 'report_with_warnings'} for status in statuses):
                return await self.finish(control, reference, binding, guard, allow_canceled=True)
            if asyncio.get_running_loop().time() >= end or any(status not in {
                'awaiting_same_response', 'quality_report_ready', 'report_with_warnings'} for status in statuses):
                pending = await self.put(control, {'format': 'ms.operator_av_stopped_pending/v1',
                    'control_reference': reference, 'statuses': statuses, 'canceled_slots': proofs,
                    'automatic_acceptance': False})
                await guard()
                changed = await self.client.transition_pipeline_job_if_owned(project_id=control['project_id'],
                    job_key=JOB_KEY, worker_name=binding['worker_name'], project_fence_token=binding['fence_token'],
                    project_fence_version=binding['fence_version'], status='queued' if all(status in {
                        'awaiting_same_response', 'quality_report_ready', 'report_with_warnings'} for status in statuses) else 'error',
                    progress=0, message='Stopped audit retains original paid identities pending reconciliation',
                    result={'operator_av_pending': pending})
                require(changed, 'Claim lost while retaining stopped audit costs')
                return {'status': 'stopped_audit_awaiting_same_id', 'pending_reference': pending}
            await asyncio.sleep(2)

    async def usage(self, control, reference, binding, *, stopped=False):
        await self.fence(control, binding)
        usage = await self.insert_once('morpheuswire_usage_jobs', {'id': control['usage_job_id'],
            'project_id': control['project_id'], 'user_id': control['user_id'], 'pipeline_job_id': binding['job_id'],
            'run_id': control['run_id'], 'job_type': JOB_KEY, 'status': 'running',
            'metadata': {'operator_av_control': reference, 'maximum_micro_usd': CAP, 'automatic_acceptance': False}})
        require(usage['project_id'] == control['project_id'] and usage['user_id'] == control['user_id']
            and usage['pipeline_job_id'] == binding['job_id'] and usage['metadata']['operator_av_control'] == reference
            and usage['status'] in ({'running', 'succeeded', 'canceled'} if stopped else {'running', 'succeeded'}),
            'Exact audit usage binding changed')
        return usage

    async def fence(self, control, binding):
        result = await self.client.rpc('morpheuswire_validate_av_audit_claim', {
            'p_run_id': control['run_id'], 'p_owner_user_id': control['user_id'],
            **{'p_'+key: binding[key] for key in ('job_id', 'fence_token', 'fence_version')}})
        require(result.get('valid') is True, 'Cloud audit fence lost; retain existing holds')

    @asynccontextmanager
    async def heartbeat(self, control, binding):
        stopped, lost = asyncio.Event(), []
        async def pulse():
            while not stopped.is_set():
                try:
                    ok = await self.client.update_pipeline_job_if_owned(project_id=control['project_id'],
                        job_key=control['job_key'], worker_name=binding['worker_name'],
                        project_fence_token=binding['fence_token'], project_fence_version=binding['fence_version'])
                    if not ok:
                        lost.append('claim_lost')
                        return
                except Exception as exc:  # noqa: BLE001 - bare-except-ok: fail closed on any uncertain heartbeat and retain paid holds
                    lost.append(type(exc).__name__)
                    return
                try:
                    await asyncio.wait_for(stopped.wait(), timeout=2)
                except TimeoutError:
                    continue
        task = asyncio.create_task(pulse())
        async def guard():
            require(not lost, 'Heartbeat failed; retain existing paid identities and holds')
            await self.fence(control, binding)
        try:
            yield guard
        finally:
            stopped.set()
            await task

    async def canceled_slots(self, control, attempts):
        proofs = await self.rows('morpheuswire_av_audit_cancellations', {'run_id': 'eq.'+control['run_id']})
        expected = set(control['attempts'].values())
        by_id = {row['id']: row for row in attempts}
        require({row['attempt_id'] for row in proofs} <= expected, 'Unrelated cancellation proof in audit')
        for proof in proofs:
            row, prior = by_id.get(proof['attempt_id']), proof.get('original_attempt')
            if proof['kind'] == 'never_reserved':
                require(row is None and prior is None, 'Missing-slot proof contradicts an actual attempt')
            else:
                mutable = {'status', 'cancel_requested', 'updated_at'}
                unpaid_fields = ('provider_request_id', 'receipt', 'response_manifest', 'terminal_receipt',
                    'job_id', 'fence_token', 'fence_version', 'actual_micro_usd', 'actual_generated_ms',
                    'artifact_id', 'outcome', 'media_wallet')
                require(proof['kind'] == 'reserved_canceled' and row and row['status'] == 'canceled'
                    and prior and prior['id'] == row['id'] and prior['run_id'] == control['run_id']
                    and prior['status'] == 'reserved' and row.get('cancel_requested') is True
                    and all(prior.get(key) is None and row.get(key) is None for key in unpaid_fields)
                    and {key: value for key, value in row.items() if key not in mutable}
                        == {key: value for key, value in prior.items() if key not in mutable},
                    'Cancellation must prove the exact original slot never crossed submission')
        return proofs

    async def known_pair(self, control, *, allow_canceled=False):
        attempts = await self.rows('morpheuswire_production_attempts', {'run_id': 'eq.'+control['run_id']})
        usages = await self.rows('morpheuswire_token_usage', {'usage_job_id': 'eq.'+control['usage_job_id']})
        grants = await self.rows('morpheuswire_av_observation_authorizations', {'run_id': 'eq.'+control['run_id']})
        proofs = await self.canceled_slots(control, attempts) if allow_canceled else []
        canceled = {row['attempt_id'] for row in proofs}
        complete = [row for row in attempts if row['id'] not in canceled]
        require({row['id'] for row in attempts} | canceled == set(control['attempts'].values())
            and len(usages) == len(complete) and {r['id'] for r in usages} == {r['id'] for r in complete},
            'Every slot needs exact real usage or proven never-submitted cancellation before wallet completion')
        approval = await self.document(control['project_id'], control['user_id'], control['approval_reference'])
        require(len(grants) == len(attempts) and {r['attempt_id'] for r in grants} == {r['id'] for r in attempts}
            and all(row['attempt_id'] == control['attempts'][row['request_profile_id']]
                and row['approval_reference'] == control['approval_reference'] and row['approval'] == approval for row in grants),
            'Both exact immutable database authorizations required before wallet completion')
        by_id = {row['id']: row for row in usages}
        reports, total = [], 0
        for attempt in complete:
            require(attempt['status'] == 'complete' and type(attempt.get('actual_micro_usd')) is int
                and attempt['actual_micro_usd'] >= 0 and attempt['usage_job_id'] == control['usage_job_id']
                and attempt.get('response_manifest') and attempt.get('provider_request_id'), 'Pair contains unknown/unsettled work')
            request = await self.document(control['project_id'], control['user_id'], attempt['input_manifest'])
            self.validate_paid_request(request)
            require(request['request_profile_id'] in self.profile_ids and request['source_reference'] == control['source_reference']
                and request['input_reference'] == control['input_reference'] and request['approval_reference'] == control['approval_reference']
                and request['request_digest'] == attempt['request_digest']
                and request['project_id'] == control['project_id'] and request['owner_user_id'] == control['user_id']
                and request['run_id'] == control['run_id']
                and attempt['id'] == control['attempts'][request['request_profile_id']],
                'Settled request differs from approved source')
            row = by_id[attempt['id']]
            expected = Decimal(attempt['actual_micro_usd']) / 1_000_000
            require(row['project_id'] == control['project_id'] and row['user_id'] == control['user_id']
                and row['request_id'] == attempt['provider_request_id'] and row['billing_item_id'] is None
                and row['provider_reported_cost_usd'] is None and row['provider_cost_ticks'] is None
                and Decimal(str(row['estimated_cost_usd'])) == expected
                and Decimal(str(row['rate_card_estimate_usd'])) == expected
                and row['provider'] == 'replicate' and row['model'] == request['tariff_snapshot']['model']
                and row['request_kind'] == request['tariff_snapshot']['operation']
                and row['metadata'].get('production_run_id') == control['run_id']
                and row['metadata'].get('production_attempt_id') == attempt['id']
                and row['metadata'].get('request_digest') == attempt['request_digest']
                and row['metadata'].get('response_manifest') == attempt['response_manifest']
                and row['metadata'].get('approval_reference') == control['approval_reference']
                and row['metadata'].get('automatic_acceptance') is False
                and row['metadata'].get('source_reference') == control['source_reference'], 'Exact known rate-card usage required')
            response = await self.document(control['project_id'], control['user_id'], attempt['response_manifest'], 'observation')
            actual, provider_usage = self.observed_paid_cost(request, response)
            require(response['id'] == attempt['provider_request_id'] and actual == attempt['actual_micro_usd']
                and row['metadata'].get('provider_usage') == provider_usage,
                'Stored raw terminal metrics differ from exact settled usage')
            artifact, raw = await self.cloud.read(project_id=control['project_id'], user_id=control['user_id'],
                artifact_id=attempt['artifact_id'], maximum_bytes=4_000_000)
            report = json.loads(raw)
            require(artifact.role == 'observation' and artifact.media_type == 'application/json'
                and report['request_digest'] == attempt['request_digest'] and report['automatic_acceptance'] is False
                and report['source_reference'] == control['source_reference']
                and report['input_reference'] == control['input_reference']
                and report['provider_response_reference'] == attempt['response_manifest'], 'Exact stored advisory report required')
            reports.append({'profile': request['request_profile_id'], 'report_reference': artifact.reference(),
                'contract_warnings': report['contract_warnings'], 'provider_request_id': attempt['provider_request_id']})
            total += attempt['actual_micro_usd']
        budget = await self.budget.snapshot(**identity(control))
        require(budget['plan'] == control['plan'] and budget['revision_stamp'] == control['revision_stamp']
            and budget['held_micro_usd'] == 0 and budget['committed_micro_usd'] == total and total <= CAP,
            'Whole-pair budget must have exactly known settled cost and no unknown hold')
        return {'actual_micro_usd': total, 'reports': reports, 'canceled_slots': proofs,
            'audit_status': 'complete_pair' if not proofs else 'partial' if reports else 'canceled',
            'automatic_acceptance': False}

    async def finish(self, control, reference, binding, guard, *, allow_canceled=False):
        pair = await self.known_pair(control, allow_canceled=allow_canceled)
        return await self.publish_completion(control, reference, binding, guard, pair)

    async def publish_completion(self, control, reference, binding, guard, pair):
        await guard()
        from core.financials import job_credits_billed
        expected = job_credits_billed(pair['actual_micro_usd']/1_000_000) if pair['reports'] else 0
        if self.settle_wallet is None:
            from core.economy_settlement import settle_postpaid_usage_job
            settle = settle_postpaid_usage_job
        else:
            settle = self.settle_wallet
        ledger = await self.rows('morpheuswire_credit_transactions', {'user_id': 'eq.'+control['user_id'],
            'reference_id': 'eq.'+control['usage_job_id'], 'reference_kind': 'eq.usage_job', 'kind': 'eq.job_settle'})
        if pair['reports']:
            result = await settle(control['user_id'], control['project_id']+':'+control['job_key'], usage_job_id=control['usage_job_id'])
            ledger = await self.rows('morpheuswire_credit_transactions', {'user_id': 'eq.'+control['user_id'],
                'reference_id': 'eq.'+control['usage_job_id'], 'reference_kind': 'eq.usage_job', 'kind': 'eq.job_settle'})
            require(result is not None and len(ledger) == 1 and Decimal(str(ledger[0]['credits'])) == -expected
                and Decimal(str(ledger[0]['metadata']['billable_usd']))*1_000_000 == pair['actual_micro_usd'],
                'Exact real wallet ledger proof missing; do not finish job')
            require(await self.client.get_wallet(control['user_id']) is not None, 'Actual wallet row missing after known settlement')
        else:
            require(pair['audit_status'] == 'canceled' and len(pair['canceled_slots']) == 2
                and pair['actual_micro_usd'] == 0 and not ledger,
                'Zero-spend closure requires both never-submitted proofs and no wallet charge')
        final = await self.put(control, {'format': 'ms.operator_av_completion/v1', 'control_reference': reference,
            **pair, 'usage_job_id': control['usage_job_id'], 'ledger_id': ledger[0]['id'] if ledger else None,
            'wallet_credits': expected})
        await guard()
        usages = await self.rows('morpheuswire_usage_jobs', {'id': 'eq.'+control['usage_job_id']})
        require(usages or not pair['reports'], 'Known paid usage job is required')
        if usages:
            require(reference is not None and len(usages) == 1
                and usages[0]['project_id'] == control['project_id'] and usages[0]['user_id'] == control['user_id']
                and usages[0]['pipeline_job_id'] == binding['job_id']
                and usages[0]['metadata']['operator_av_control'] == reference,
                'Exact original usage binding required before closure')
            terminal_status = 'succeeded' if pair['audit_status'] == 'complete_pair' else 'canceled'
            completed = await self.client.complete_usage_job(control['usage_job_id'], status=terminal_status,
                estimated_cost_usd=pair['actual_micro_usd']/1_000_000, metadata={'operator_av_control': reference,
                    'completion_reference': final, 'audit_status': pair['audit_status'], 'automatic_acceptance': False})
            require(completed and completed['status'] == terminal_status
                and completed['metadata']['completion_reference'] == final,
                'Known wallet completion must be durable before queue finish')
        await guard()
        changed = await self.client.transition_pipeline_job_if_owned(project_id=control['project_id'], job_key=control['job_key'],
            worker_name=binding['worker_name'], project_fence_token=binding['fence_token'], project_fence_version=binding['fence_version'],
            status='complete', progress=100, message='Advisory audit '+pair['audit_status']+' archived; no clip acceptance',
            result={'operator_av_completion': final})
        require(changed, 'Wallet is settled; recover exact cloud completion before finishing released job')
        status = {'complete_pair': 'advisory_pair_wallet_settled', 'partial': 'partial_audit_wallet_settled',
            'canceled': 'audit_canceled_without_provider_spend'}[pair['audit_status']]
        return {'status': status, 'completion_reference': final, **pair}

    async def advance(self, *, project_id, user_id, control_reference, binding, guard, poll_seconds=720):
        require(type(poll_seconds) is int and 0 <= poll_seconds <= 900, 'Finite zero-to-900-second polling window required')
        control = await self.load_control(project_id, user_id, control_reference)
        usage = await self.usage(control, control_reference, binding)
        if usage['status'] == 'succeeded':
            return await self.finish(control, control_reference, binding, guard)
        require(self.transport is not None or not await self.needs_provider_transport(control),
            'Explicit approved cloud provider transport required')
        paid = self.paid_observation(self.client, transport=self.transport)
        await guard()
        from core.financials import job_credits_billed
        existing = await self.rows('morpheuswire_production_attempts', {'run_id': 'eq.'+control['run_id']})
        if not any(row.get('provider_request_id') or row['status'] in {'submitting', 'submitted', 'complete'} for row in existing):
            wallet = await self.client.get_wallet(user_id)
            require(wallet and wallet['balance_credits'] >= job_credits_billed(CAP/1_000_000), 'Real wallet cannot cover full pair')
        for profile_id in self.profile_ids:
            await guard()
            await paid.reserve(**identity(control), attempt_id=control['attempts'][profile_id],
                input_reference=control['input_reference'], approval_reference=control['approval_reference'],
                request_profile_id=profile_id, usage_job_id=control['usage_job_id'])
        end = asyncio.get_running_loop().time()+poll_seconds
        while True:
            results = []
            for profile_id in self.profile_ids:
                await guard()
                results.append(await paid.execute(**identity(control), attempt_id=control['attempts'][profile_id],
                    **{key: binding[key] for key in ('job_id', 'fence_token', 'fence_version')}))
            if all(row['status'] in {'quality_report_ready', 'report_with_warnings'} for row in results):
                # Discard service state and reread the terminal request, report and
                # receipt through fresh cloud objects before wallet completion.
                cold = self.paid_observation(self.client, transport=self.transport)
                for profile_id in self.profile_ids:
                    await guard()
                    replay = await cold.execute(**identity(control), attempt_id=control['attempts'][profile_id],
                        **{key: binding[key] for key in ('job_id', 'fence_token', 'fence_version')})
                    require(replay['status'] in {'quality_report_ready', 'report_with_warnings'},
                        'Fresh cloud advisory replay failed; preserve known costs')
                return await self.finish(control, control_reference, binding, guard)
            if asyncio.get_running_loop().time() >= end or any(row['status'] != 'awaiting_same_response'
                and row['status'] not in {'quality_report_ready', 'report_with_warnings'} for row in results):
                pending = await self.put(control, {'format': 'ms.operator_av_pending/v1', 'control_reference': control_reference,
                    'statuses': [row['status'] for row in results], 'automatic_acceptance': False})
                await guard()
                changed = await self.client.transition_pipeline_job_if_owned(project_id=project_id, job_key=control['job_key'],
                    worker_name=binding['worker_name'], project_fence_token=binding['fence_token'], project_fence_version=binding['fence_version'],
                    status='queued' if all(row['status'] in {'awaiting_same_response', 'quality_report_ready', 'report_with_warnings'} for row in results) else 'error',
                    progress=0, message='Same audit identities await retrieval or explicit reconciliation',
                    result={'operator_av_pending': pending})
                require(changed, 'Claim lost while parking; preserve original attempt identities')
                return {'status': 'awaiting_same_audit', 'pending_reference': pending}
            await asyncio.sleep(2)
