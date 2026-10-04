"""Owner-only explicit director bootstrap, preparation, stage and take approval."""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal
from uuid import UUID, uuid4, uuid5, NAMESPACE_URL

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator

from pipeline.production.runs import (
    ProductionRunError,
    ProductionRuns,
    canonical,
    frozen_revisions,
    production_director_enabled,
)



class StrictRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')


class RunRequest(StrictRequest):
    mode: Literal['ms.director']
    run_id: UUID
    authoring_revision: str = Field(min_length=1, max_length=220)
    refs: dict[str, Any] = Field(default_factory=dict)
    director_contract_version: Literal['storyatom.director_semantics/v2'] | None = None
    authorize_clip_timing: bool = True
    scope: str = Field(min_length=1, max_length=120)
    preferred_video_duration_ms: int = Field(default=5000, ge=1000, le=8000)
    video_brief: str | None = Field(default=None, max_length=4000)


class ArtifactRequest(StrictRequest):
    expected_version: int = Field(ge=1)
    refs: dict[str, Any]


class CloseRequest(StrictRequest):
    expected_version: int = Field(ge=1)
    reason: str = Field(min_length=1, max_length=8000)


class ReplacementRequest(CloseRequest):
    attempt_id: UUID
    acknowledge_uncertain_charge: Literal[True]
    failure_kind: Literal['provider_storage_limit', 'provider_response_unavailable'] = 'provider_storage_limit'


def storage_replacement_target(detail: dict, *, failure_kind: str = 'provider_storage_limit') -> str | None:
    """Expose an action only for the worker's exact classified failure."""
    if not isinstance(detail, dict) or failure_kind not in {'provider_storage_limit', 'provider_response_unavailable'}:
        return None
    candidates = []
    if detail.get('format') == 'ms.director_pending/v1' and detail.get('provider_reason') == failure_kind:
        candidates.append(detail.get('attempt_id'))
    recovery = detail if detail.get('format') == 'ms.paid_recovery/v1' else detail.get('paid_recovery', {})
    results = recovery.get('results', []) if isinstance(recovery, dict) else []
    for row in results if isinstance(results, list) else []:
        result = row.get('result') if isinstance(row, dict) else None
        if isinstance(result, dict) and result.get('reason') == failure_kind:
            candidates.append(row.get('attempt_id'))
    for candidate in candidates:
        try:
            return str(UUID(candidate))
        except (ValueError, TypeError, AttributeError):
            continue
    return None


class StageRequest(StrictRequest):
    authoring_revision: str = Field(min_length=1, max_length=220)
    expected_version: int = Field(ge=1)
    stage: Literal['prepare', 'frames', 'clips']
    # Numerical run caps are distinct from the item authorization and its
    # revision. Require owner acknowledgment again for each paid stage.
    authorize: Literal[True]
    approvalAuthority: dict[str, Any] | None = None
    dispatchCommandId: UUID | None = None

    @field_validator('approvalAuthority')
    @classmethod
    def validate_checkpoint_admission(cls, value: dict[str, Any] | None) -> dict[str, Any] | None:
        if value is None:
            return None
        UUID(str(value.get('command_id') or ''))
        revision = value.get('revision')
        if (not isinstance(revision, int) or isinstance(revision, bool) or revision < 0
                or value.get('required_gate') not in {'skeleton', 'pre_assets', 'references', 'script', 'timeline', 'video'}
                or not isinstance(value.get('source_assets'), list)):
            raise ValueError('Current checkpoint admission is required')
        return value


@dataclass(frozen=True)
class ProductionRunRouteDependencies:
    assert_project: Callable[[str], Path]
    current_actor_id: Callable[[], str]
    get_client: Callable[[], Any]
    current_authoring_revision: Callable[[str], Awaitable[str]]
    spawn_pipeline_phase_job: Callable[..., Awaitable[dict[str, Any]]]
    bootstrap: Callable[[str], Awaitable[dict[str, Any]]]
    web_build_revision: Callable[[], str]
    canonical_checkpoint_authority: Callable[[], bool] | None = None
    native_dispatch_payload: Callable[[], dict[str, Any]] | None = None


def create_production_run_router(deps: ProductionRunRouteDependencies) -> APIRouter:
    router = APIRouter(tags=['production-runs'])

    def service(project_id: str) -> tuple[ProductionRuns, str]:
        deps.assert_project(project_id)
        actor = deps.current_actor_id()
        if not actor:
            raise HTTPException(401, 'Authentication required')
        if not production_director_enabled():
            raise HTTPException(409, 'Director runtime is not enabled for this deployment')
        return ProductionRuns(deps.get_client()), actor

    async def current_revision(project_id: str, expected: str) -> None:
        actual = await deps.current_authoring_revision(project_id)
        if not actual or actual != expected:
            raise ProductionRunError('Authored revision changed; refresh the project and review the new plan')

    async def automatic_preflight(project_id: str, actor: str, authoring_revision: str) -> float:
        from core.economy import economy_preflight_gate
        from core.economy_settlement import economy_enabled, get_economy_persistence
        from core.spend_guard import job_start_minimum_credits
        from pipeline.media.billing import per_item_media_billing_enabled
        from pipeline.production.automatic_policy import cloud_dispatch_revision
        if not per_item_media_billing_enabled() or not economy_enabled() or get_economy_persistence() is None:
            raise ProductionRunError('Automatic production requires active per-item billing and wallet reconciliation')
        cloud_dispatch_revision()
        gate = await economy_preflight_gate(actor, project_id + ':production_prepare',
            estimated_base_cost_usd=0.0, min_hold_credits=job_start_minimum_credits(),
            authoring_revision=authoring_revision)
        if not gate.allowed or gate.audit_only:
            raise HTTPException(402, 'The wallet cannot fund the next provider request')
        return float(gate.balance_credits or 0)

    def problem(exc: Exception) -> HTTPException:
        # RPC conflict labels contain no private payload. Convert only known
        # owner-action blockers into a concrete action; keep other DB errors private.
        database_message = str(exc)
        try:
            body = exc.response.json()
            if isinstance(body, dict):
                database_message = str(body.get('message') or database_message)
        except (AttributeError, ValueError, TypeError):
            pass
        for code, message in (
            ('production_close_active_work', 'Stop or finish active project jobs before ending this plan.'),
            ('production_close_unsettled_usage', 'Existing provider requests or wallet charges must be reconciled before ending this plan.'),
            ('production_context_revision_conflict', 'Production context changed; refresh before continuing.'),
            ('production_close_identity_conflict', 'This plan was already ended with a different request.'),
            ('reasoning_replacement_active_work', 'Wait for active project work to stop before authorizing a replacement.'),
            ('reasoning_replacement_revision_conflict', 'Production context changed; refresh before authorizing a replacement.'),
            ('reasoning_replacement_capacity_unavailable', 'The retry limit for this media target has been reached.'),
            ('reasoning_replacement_identity_conflict', 'A replacement decision already exists; refresh its current state.'),
            ('automatic_amendment_active_work', 'Finish or stop active project work before changing its production policy.'),
            ('automatic_amendment_context_changed', 'Production context changed; refresh before continuing automatically.'),
            ('automatic_start_active_work', 'Existing project work must finish before this production can start.'),
            ('approval_authority_busy', 'Checkpoint authority is busy; retry the same dispatch command.'),
            ('approval_authority_stale', 'Checkpoint authority changed; refresh before continuing production.'),
            ('approval_asset_drift', 'Reviewed checkpoint assets changed; review them before continuing production.'),
            ('approval_source_drift', 'Checkpoint source changed; review the current authored output.'),
            ('approval_dispatch_already_admitted', 'This checkpoint dispatch was already admitted; recover its original command.'),
            ('native_dispatch_command_identity_conflict', 'This dispatch command has different frozen inputs; recover the original request.'),
            ('native_dispatch_context_stale', 'Production context changed; refresh before continuing.'),
            ('native_dispatch_publication_stale', 'Completed authored output changed; review the current checkpoint.'),
            ('native_dispatch_publication_unregistered', 'This checkpoint producer is not registered for production dispatch.'),
            ('native_dispatch_active_work', 'Existing project work must finish before this production can start.'),
            ('native_dispatch_frame_selection_incomplete', 'Complete Frame Director selections before starting video production.'),
            ('native_dispatch_payload_authority_conflict', 'This dispatch payload differs from its observed authority.'),
            ('native_dispatch_contract_invalid', 'This dispatch request is missing its original authority.'),
        ):
            if code in database_message:
                if code.startswith(('native_dispatch_', 'approval_')):
                    return HTTPException(409, detail={'error': code, 'message': message})
                return HTTPException(409, message)
        if isinstance(exc, PermissionError):
            return HTTPException(403, 'Project not available to this user')
        if isinstance(exc, FileNotFoundError):
            return HTTPException(404, str(exc))
        if isinstance(exc, ValueError):
            return HTTPException(409, str(exc))
        # Do not leak database details, tokens or provider payloads.
        return HTTPException(503, 'Production run persistence unavailable; no provider request was started')

    @router.get('/api/projects/{project_id}/production-mode')
    async def mode(project_id: str) -> dict:
        project_dir = deps.assert_project(project_id)
        if not deps.current_actor_id():
            raise HTTPException(401, 'Authentication required')
        from pipeline.project_runtime_config import read_project_scopes
        # The sequential director consumes scenes/frames/clips. Comic pages
        # use the page-package renderer and must retain that production route.
        import asyncio
        scopes = await asyncio.to_thread(read_project_scopes, project_dir)
        return {'enabled': production_director_enabled() and scopes != ['comic']}

    @router.get('/api/projects/{project_id}/production-runs/current')
    async def current(project_id: str) -> dict:
        if not production_director_enabled():
            deps.assert_project(project_id)
            return {'enabled': False, 'run': None}
        try:
            runs, actor = service(project_id)
            return {'enabled': True, 'run': await runs.current(project_id=project_id, user_id=actor)}
        except HTTPException:
            raise
        except Exception as exc:
            raise problem(exc) from exc

    @router.get('/api/projects/{project_id}/production-runs/bootstrap')
    async def bootstrap(project_id: str) -> dict:
        try:
            runs, actor = service(project_id)
            await runs.cloud.authorize(project_id, actor)
            return await deps.bootstrap(project_id)
        except HTTPException:
            raise
        except Exception as exc:
            raise problem(exc) from exc

    @router.post('/api/projects/{project_id}/production-runs')
    async def create(project_id: str, req: RunRequest) -> dict:
        try:
            runs, actor = service(project_id)
            await current_revision(project_id, req.authoring_revision)
            if set(req.refs) & {'executor_config', 'authoring_authorization'}:
                raise ProductionRunError('Executor configuration and owner consent are created by this authenticated approval')
            draft = await deps.bootstrap(project_id)
            if draft.get('prerequisites'):
                raise ProductionRunError('Production prerequisites: ' + ', '.join(draft['prerequisites']))
            if req.scope not in draft.get('scopes', []):
                raise ProductionRunError('Choose an exact currently authored medium scope')
            scenes = [s['scene_id'] for s in draft.get('scenes', []) if s.get('scope') == req.scope]
            if not scenes:
                raise ProductionRunError('Authored scenes are required before sequential production')
            if not draft.get('tariff_revision') or not draft.get('capability_revision'):
                raise ProductionRunError('Server pricing or capabilities changed; refresh before starting')
            balance = await automatic_preflight(project_id, actor, req.authoring_revision)
            from pipeline.production.spend_envelope import (
                build_spend_authorization,
                credits_to_authorized_micro_usd,
            )
            from pipeline.directing.executor_config import persist_server_config
            budget_revision = f'financial-{req.run_id}'
            stamp = frozen_revisions(str(req.run_id), {
                'story_revision': req.authoring_revision,
                'budget_revision': budget_revision,
                'capability_revision': draft['capability_revision'],
                'branch_id': f'production-{req.run_id}',
            })
            authorized = credits_to_authorized_micro_usd(balance)
            if authorized <= 0:
                raise HTTPException(402, 'The wallet cannot fund the next provider request')
            plan = build_spend_authorization(
                budget_revision=budget_revision, tariff_revision=draft['tariff_revision'],
                scene_ids=scenes, authorized_micro_usd=authorized)
            refs = {**req.refs, 'executor_config': await persist_server_config(runs.client, project_id=project_id, user_id=actor)}
            policy = {'format': 'ms.authoring_authorization/v1', 'project_id': project_id, 'owner_user_id': actor,
                'revision_stamp': stamp, 'approval': 'approved',
                'scope': req.scope,
                'frame_policy': {'allowed_changes': ['shot_size', 'angle', 'lens_intent', 'camera_height', 'camera_axis',
                    'composition', 'focus', 'performance', 'motion_phase', 'reference_selection', 'camera_motion'], 'locks': []},
                'clip_policy': {'allowed_changes': ['operation', 'selected_frame_ids', 'references',
                    'camera_motion', 'performance', 'transition', 'target_duration_ms'], 'locks': []},
                 'approved_omission_chr_ids': [], 'permitted_treatments_by_chr': {},
                 'reason': 'Sequential Director production from current story and durable generated media.'}
            if not req.authorize_clip_timing:
                policy['clip_policy']['allowed_changes'] = [item for item in policy['clip_policy']['allowed_changes']
                    if item != 'target_duration_ms']
            refs['authoring_authorization'] = (await runs.cloud.put(project_id=project_id, user_id=actor,
                content=canonical(policy), media_type='application/json', role='manifest')).reference()
            return await runs.create(project_id=project_id, user_id=actor, run_id=str(req.run_id),
                authoring_revision=req.authoring_revision, plan=plan, revision_stamp=stamp,
                refs=refs,
                desired_frame_count=draft.get('desired_frame_count'),
                preferred_video_duration_ms=req.preferred_video_duration_ms,
                video_brief=req.video_brief,
                video_duration_selectable=req.authorize_clip_timing,
                web_build_revision=deps.web_build_revision(),
                **({"director_contract_version": req.director_contract_version} if req.director_contract_version else {}))
        except HTTPException:
            raise
        except Exception as exc:
            raise problem(exc) from exc

    @router.get('/api/projects/{project_id}/production-runs/{run_id}')
    async def read(project_id: str, run_id: UUID, summary_only: bool = False) -> dict:
        try:
            runs, actor = service(project_id)
            row = await runs.get(project_id=project_id, user_id=actor, run_id=str(run_id))
            budget = await runs.budget.snapshot(project_id=project_id, user_id=actor, run_id=str(run_id))
            jobs = await runs.client.select_rows('morpheuswire_pipeline_jobs', filters={
                'project_id': 'eq.' + project_id, 'owner_user_id': 'eq.' + actor,
                'payload->ms_director->>run_id': 'eq.' + str(run_id), 'order': 'updated_at.desc', 'limit': '1'},
                columns='id,job_key,status,message,payload,cancel_requested')
            # Explicitly distinguish a run with no dispatch from an older API
            # that did not report queue state. This read never grants a stage.
            latest_job = ({'id': jobs[0]['id'], 'job_key': jobs[0]['job_key'],
                           'status': jobs[0]['status'], 'run_id': str(run_id)} if jobs else None)
            diagnostic = None
            if jobs:
                result = (jobs[0].get('payload') or {}).get('ms_director_result') or {}
                if result.get('run_id') == str(run_id) and result.get('status') == 'needs_input':
                    reference = result.get('diagnostic_reference')
                    detail = await runs._json(project_id, actor, reference, 'manifest') if reference else {}
                    from web.production_recovery import saved_media_recovery
                    diagnostic = {
                        'job_id': jobs[0]['id'], 'reference': reference,
                        **await saved_media_recovery(
                            runs, project_id=project_id, user_id=actor,
                            run=row, job=jobs[0], result=result, detail=detail),
                    }
                    reason = result.get('reason')
                    if reason:
                        diagnostic['reason'] = reason
                        diagnostic['repair_causes'] = result.get('repair_causes') or []
                        diagnostic['repairability'] = result.get('repairability')
                        diagnostic['stage'] = result.get('stage')
                        diagnostic['message'] = str(reason)
                    failure_kind = 'provider_storage_limit'
                    target = storage_replacement_target(detail)
                    if not target:
                        failure_kind = 'provider_response_unavailable'
                        target = storage_replacement_target(detail, failure_kind=failure_kind)
                    if target and result.get('stage') in {'prepare', 'frames', 'clips'}:
                        from pipeline.production.replacements import (
                            ReasoningReplacements,
                        )
                        authorized = await ReasoningReplacements(runs.client).for_original(
                            project_id=project_id, user_id=actor, run_id=str(run_id), attempt_id=target)
                        explanation = ('The provider could not store this planning response. ' if failure_kind == 'provider_storage_limit'
                            else 'The provider could not retrieve this planning response after repeated checks. ')
                        diagnostic['message'] = (explanation + 'Its cost remains unknown and reserved. '
                            + ('A separate replacement is authorized; resume the stage to continue.' if authorized else
                               'You may authorize a separate request within the existing spending authorization.'))
                        if not authorized:
                            diagnostic['replacement'] = {'attempt_id': target, 'stage': result['stage'], 'failure_kind': failure_kind}
                        else:
                            diagnostic['resolution'] = {'action': 'resume_authorized_replacement', 'stage': result['stage']}
            next_stage = None
            video_pending = False
            if (row['status'] == 'ready' and not diagnostic
                    and (latest_job is None or latest_job['status'] == 'complete')):
                frames = await runs.client.rpc('morpheuswire_director_moment_snapshot', {
                    'p_run_id': str(run_id), 'p_owner_user_id': actor})
                selected = frames.get('moments') or []
                if (not frames.get('finished') or any(not item.get('generated_media_id') or
                        (item.get('generated_media') or {}).get('id') != item.get('generated_media_id')
                        for item in selected)):
                    next_stage = 'frames'
                else:
                    video_pending = budget['plan'].get('video_enabled') is True
            capacity = None
            from pipeline.production.execution_state import execution_state
            execution = await execution_state(runs.client, run=row, budget=budget, jobs=jobs,
                diagnostic=diagnostic)
            if video_pending and row['context']['refs'].get('clip_lane'):
                clips = execution['lanes']['clips']
                if clips['total'] == 0 or clips['generated'] < clips['total']:
                    next_stage = 'clips'
                else:
                    video_pending = False
            return {'run': row, 'budget': budget, 'diagnostic': diagnostic,
                    'latest_job': latest_job, 'next_stage': next_stage, 'video_pending': video_pending,
                    'coverage_capacity': capacity, 'execution': execution}
        except HTTPException:
            raise
        except Exception as exc:
            raise problem(exc) from exc

    @router.post('/api/projects/{project_id}/production-runs/{run_id}/artifacts')
    async def attach(project_id: str, run_id: UUID, req: ArtifactRequest) -> dict:
        try:
            runs, actor = service(project_id)
            row = await runs.get(project_id=project_id, user_id=actor, run_id=str(run_id))
            await current_revision(project_id, row['context']['authoring_revision'])
            # These authority records are published by the trusted worker or
            # the authenticated approval flow, never attached by a browser.
            if set(req.refs) & {'executor_config', 'authoring_authorization', 'visual_bible', 'visual_decision'}:
                raise ProductionRunError('Executor, owner consent, and visual decisions require their authenticated production flow')
            return await runs.attach(project_id=project_id, user_id=actor, run_id=str(run_id),
                expected_version=req.expected_version, refs=req.refs)
        except HTTPException:
            raise
        except Exception as exc:
            raise problem(exc) from exc

    @router.get('/api/projects/{project_id}/production-runs/{run_id}/generated-media/{generated_media_id}/preview')
    async def generated_media_preview(project_id: str, run_id: UUID, generated_media_id: UUID) -> dict:
        """Resolve a generated-media fact to a short-lived signed preview.

        The browser supplies only the durable fact ID.  Ownership, run scope,
        role, and the immutable Storage reference are all checked server-side;
        event payloads never become URL authorities.
        """
        try:
            runs, actor = service(project_id)
            await runs.get(project_id=project_id, user_id=actor, run_id=str(run_id))
            rows = await runs.client.select_rows('morpheuswire_production_generated_media', filters={
                'id': 'eq.' + str(generated_media_id), 'run_id': 'eq.' + str(run_id), 'limit': '1'},
                columns='id,run_id,target_kind,artifact_reference')
            if len(rows) != 1 or not isinstance(rows[0].get('artifact_reference'), dict):
                raise HTTPException(404, 'Generated media is unavailable')
            from pipeline.production.artifacts import CloudArtifacts
            artifact = await CloudArtifacts(runs.client, namespace='production').describe(
                project_id=project_id, user_id=actor, artifact_id=rows[0]['artifact_reference'].get('artifact_id'))
            if artifact.reference() != rows[0]['artifact_reference'] or artifact.role not in {'frame', 'clip'}:
                raise HTTPException(404, 'Generated media preview is unavailable')
            return {'generated_media_id': str(generated_media_id), 'target_kind': rows[0]['target_kind'],
                    'preview_url': await runs.client.create_signed_url(artifact.bucket, artifact.object_key, expires_in=300)}
        except HTTPException:
            raise
        except Exception as exc:
            raise problem(exc) from exc

    @router.post('/api/projects/{project_id}/production-runs/{run_id}/close')
    async def close(project_id: str, run_id: UUID, req: CloseRequest) -> dict:
        try:
            runs, actor = service(project_id)
            # Closing a stale authoring revision is how the owner can replace
            # it. SQL still requires exact run version and no unsettled work.
            return await runs.close(project_id=project_id, user_id=actor, run_id=str(run_id),
                expected_version=req.expected_version, reason=req.reason)
        except HTTPException:
            raise
        except Exception as exc:
            raise problem(exc) from exc

    @router.post('/api/projects/{project_id}/production-runs/{run_id}/stages')
    async def stage(project_id: str, run_id: UUID, req: StageRequest) -> dict:
        try:
            runs, actor = service(project_id)
            if req.approvalAuthority is None or req.dispatchCommandId is None:
                raise HTTPException(428, detail={
                    'error': 'checkpoint_command_required',
                    'message': 'Send the observed checkpoint authority and original dispatch command before continuing production.',
                })
            job_key, phase = {'prepare': ('production_prepare', 4), 'frames': ('frame_generation', 5),
                              'clips': ('video_generation', 6)}[req.stage]

            async def fresh_prerequisites() -> None:
                # Existing command replay skips these live checks and never
                # creates a replacement grant after a lost acknowledgement.
                row = await runs.get(project_id=project_id, user_id=actor, run_id=str(run_id))
                await current_revision(project_id, req.authoring_revision)
                if row['version'] != req.expected_version:
                    raise ProductionRunError('Production context changed; refresh before continuing')
                await runs.validate_dispatch(project_id=project_id, user_id=actor, run_id=str(run_id),
                    job_key=job_key, authoring_revision=req.authoring_revision)
                from pipeline.media.billing import per_item_media_billing_enabled
                if not per_item_media_billing_enabled():
                    raise ProductionRunError('Director execution requires per-item billing and usage reconciliation')
                from core.economy_settlement import economy_enabled, get_economy_persistence
                if not economy_enabled() or get_economy_persistence() is None:
                    raise ProductionRunError('Director execution requires active wallet reconciliation')
                if req.stage != 'prepare':
                    stage_authorization_id = str(uuid5(NAMESPACE_URL,
                        f"morpheus:stage-grant:{run_id}:{req.stage}:{req.approvalAuthority['command_id']}:{req.dispatchCommandId}"))
                    await runs.client.create_media_execution_authorization(
                        authorization_id=stage_authorization_id,
                        project_id=project_id, stage=req.stage, authoring_revision=req.authoring_revision,
                        actor_id=actor, estimated_max_usd=0.0, defer_authoring_binding=False,
                        idempotency_key=f'ms:{run_id}:{req.stage}:{stage_authorization_id}',
                        metadata={'mode': 'ms.director', 'production_run_id': str(run_id),
                                  'budget_revision': row['context']['revision_stamp']['budget_revision'],
                                  'approval_authority': req.approvalAuthority})

            admission = await runs.dispatch(project_id=project_id, user_id=actor, run_id=str(run_id),
                job_key=job_key, authoring_revision=req.authoring_revision,
                command_id=str(req.dispatchCommandId), expected_version=req.expected_version,
                approval_authority=req.approvalAuthority,
                payload={'mediaOnly': req.stage == 'frames', 'media_only': req.stage == 'frames',
                         'skipAuthoringOnce': False, 'skip_authoring_once': False, 'phaseNumbers': [phase]},
                queue_context=deps.native_dispatch_payload,
                before_admission=fresh_prerequisites)
            if not admission['dispatchCurrent']:
                raise HTTPException(409, detail={'error': 'native_dispatch_obsolete', 'admission': admission})
            return {**admission, 'status': admission['currentJob']['status'],
                    'message': admission['currentJob'].get('message')}
        except HTTPException:
            raise
        except Exception as exc:
            raise problem(exc) from exc

    @router.post('/api/projects/{project_id}/production-runs/{run_id}/replacements')
    async def replacement(project_id: str, run_id: UUID, req: ReplacementRequest) -> dict:
        try:
            from pipeline.production.replacements import ReasoningReplacements
            runs, actor = service(project_id)
            row = await runs.get(project_id=project_id, user_id=actor, run_id=str(run_id))
            await current_revision(project_id, row['context']['authoring_revision'])
            return await ReasoningReplacements(runs.client).authorize(project_id=project_id, user_id=actor,
                run_id=str(run_id), expected_version=req.expected_version, attempt_id=str(req.attempt_id), reason=req.reason,
                **({'unavailable_response': True} if req.failure_kind == 'provider_response_unavailable' else {}))
        except HTTPException:
            raise
        except Exception as exc:
            raise problem(exc) from exc

    return router
