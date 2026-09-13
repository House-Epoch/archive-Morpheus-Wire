"""Owner-only explicit director bootstrap, preparation, stage and take approval."""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from pipeline.directing.video_routes import validate_compiled_video_request
from pipeline.production.runs import (
    ProductionRunError,
    ProductionRuns,
    canonical,
    frozen_revisions,
    production_director_enabled,
)

LOOK_REPAIR_MESSAGES = {
    'automatic_look_repair_requires_input': 'Machine Look could not approve the current visual draft. A human decision is needed.',
    'automatic_look_repair_capability_blocked': 'Machine Look could not approve the current visual draft. A renderer capability issue is blocking production.',
    'automatic_look_repair_spend_unavailable': 'Machine Look could not approve the current visual draft. Spending authorization is exhausted.',
    'automatic_look_repair_attempt_limit_reached': 'Machine Look could not approve the current visual draft. The retry limit was reached.',
    'automatic_look_repair_request_fuse_reached': 'Machine Look could not approve the current visual draft. The request fuse was reached.',
    'automatic_look_repair_budget_exhausted': 'Machine Look could not approve the current visual draft. Legacy repair allowance is exhausted.',
}


def look_repair_message(reason: str) -> str:
    if reason in LOOK_REPAIR_MESSAGES:
        return LOOK_REPAIR_MESSAGES[reason]
    if str(reason).startswith('automatic_look_repair_'):
        return 'Machine Look could not approve the current visual draft. Visual contract repair is needed.'
    return str(reason)


class StrictRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')


class RunRequest(StrictRequest):
    mode: Literal['ms.director']
    run_id: UUID
    authoring_revision: str = Field(min_length=1, max_length=220)
    review_policy: Literal['automatic_clear'] = 'automatic_clear'
    refs: dict[str, Any] = Field(default_factory=dict)
    director_contract_version: Literal['storyatom.director_semantics/v2'] | None = None
    authorize_clip_timing: bool = True
    scope: str = Field(min_length=1, max_length=120)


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


class AutomaticPolicyRequest(CloseRequest):
    amendment_id: UUID
    review_policy: Literal['automatic_clear']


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
    authoring_revision: str = Field(min_length=1)
    expected_version: int = Field(ge=1)
    stage: Literal['prepare', 'frames', 'clips']
    # Numerical run caps are distinct from the item authorization and its
    # revision. Require owner acknowledgment again for each paid stage.
    authorize: Literal[True]


class ReviewRequest(StrictRequest):
    revision_stamp: dict[str, Any]
    decision: Literal['approved', 'rejected']
    reason: str = Field(min_length=1, max_length=8000)


@dataclass(frozen=True)
class ProductionRunRouteDependencies:
    assert_project: Callable[[str], Path]
    current_actor_id: Callable[[], str]
    get_client: Callable[[], Any]
    current_authoring_revision: Callable[[str], Awaitable[str]]
    spawn_pipeline_phase_job: Callable[..., Awaitable[dict[str, Any]]]
    bootstrap: Callable[[str], Awaitable[dict[str, Any]]]
    web_build_revision: Callable[[], str]


async def enrich_clip_review(runs: ProductionRuns, *, project_id: str, actor: str,
                            review: dict, candidate: dict, observation: dict) -> dict:
    """Read the exact saved renderer decision; this read never starts work."""
    acceptance = candidate.get('acceptance') or {}
    if (candidate.get('format') != 'ms.director_review/v1' or candidate.get('stage') != 'clips'
            or candidate.get('target_id') != review['target_id']
            or candidate.get('revision_stamp') != review['revision_stamp']
            or acceptance.get('clip_id') != review['target_id']
            or acceptance.get('expected_revision_stamp') != review['revision_stamp']
            or acceptance.get('artifact_reference') != candidate.get('artifact_reference')
            or acceptance.get('observation_reference') != candidate.get('observation_reference')
            or not acceptance.get('direction_reference') or not acceptance.get('request_reference')):
        raise ProductionRunError('Clip explanation differs from the exact review candidate')
    decision = await runs._json(project_id, actor, acceptance['direction_reference'], 'observation', 'VideoToolDecision')
    envelope = decision['envelope']
    direction = envelope['result']
    if (envelope['status'] != 'ready' or envelope['agent_role'] != 'video_director' or not direction
            or direction['clip_id'] != review['target_id'] or direction['revision'] != review['revision_stamp']
            or envelope['context_id'] != direction['context_manifest_id']
            or envelope['decision_summary'] != direction['decision_summary']
            or observation.get('context_manifest_id') != envelope['context_id']
            or observation.get('intent_id') != review['target_id']
            or observation.get('artifact_id') != candidate['artifact_reference']['artifact_id']):
        raise ProductionRunError('Clip explanation differs from the reviewed clip or observation')
    request = validate_compiled_video_request(await runs._json(project_id, actor, acceptance['request_reference'], 'manifest'))
    selection = decision['selection']
    if (request['route_id'] != selection['route_id'] or request['request_profile_id'] != selection['request_profile_id']
            or request['visual_input_mode'] != selection['visual_input_mode']
            or request['profile']['operation'] != direction['operation']
            or request['branch_revision'] != review['revision_stamp']
            or request['selected_frame_ids'] != direction['selected_frame_ids']
            or request['timing']['target_duration_ms'] != direction['target_duration_ms']
            or [(item['artifact_id'], item['role']) for item in request['references']]
                != [(item['artifact_id'], item['role']) for item in direction['references']]):
        raise ProductionRunError('Clip explanation differs from the exact rendered request')
    profile = request['profile']
    return {'video_direction': decision, 'renderer': {key: profile[key] for key in (
        'provider', 'model', 'request_profile_id', 'route_id', 'operation')}}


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
        from pipeline.media.billing import per_item_media_billing_enabled
        from pipeline.production.automatic_policy import cloud_dispatch_revision
        if not per_item_media_billing_enabled() or not economy_enabled() or get_economy_persistence() is None:
            raise ProductionRunError('Automatic production requires active per-item billing and wallet reconciliation')
        cloud_dispatch_revision()
        gate = await economy_preflight_gate(actor, project_id + ':production_prepare',
            estimated_base_cost_usd=0.05, authoring_revision=authoring_revision)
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
        ):
            if code in database_message:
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
        return {'enabled': production_director_enabled() and scopes[0] != 'comic'}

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
            if req.review_policy == 'automatic_clear':
                balance = await automatic_preflight(project_id, actor, req.authoring_revision)
            else:
                balance = 0.0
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
                'reason': 'Sequential Director production from current story and accepted media.'}
            if not req.authorize_clip_timing:
                policy['clip_policy']['allowed_changes'] = [item for item in policy['clip_policy']['allowed_changes']
                    if item != 'target_duration_ms']
            refs['authoring_authorization'] = (await runs.cloud.put(project_id=project_id, user_id=actor,
                content=canonical(policy), media_type='application/json', role='manifest')).reference()
            return await runs.create(project_id=project_id, user_id=actor, run_id=str(req.run_id),
                authoring_revision=req.authoring_revision, plan=plan, revision_stamp=stamp,
                review_policy=req.review_policy, refs=refs,
                desired_frame_count=draft.get('desired_frame_count'),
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
            reviews = await runs.reviews(project_id=project_id, user_id=actor, run_id=str(run_id))
            for item in reviews:
                item['machine_managed'] = row['context'].get('review_policy') == 'automatic_clear'
                item['current'] = item['revision_stamp'] == budget['revision_stamp']
                if item['stage'] == 'look' and row['context'].get('refs', {}).get('visual_bible'):
                    # The approved context supersedes the draft, without
                    # changing its historical human decision or reviewer.
                    item['current'] = False
            # Poll metadata without downloading review media or running image preflights.
            # The full read still authenticates and enriches the exact displayed candidate.
            display_reviews = list(reversed(reviews)) if row['context'].get('review_policy') == 'automatic_clear' else reviews
            for item in ([] if summary_only else display_reviews):
                if not item['machine_managed'] and (item['decision'] != 'pending' or not item['current']):
                    continue
                if item['machine_managed'] and item['stage'] == 'look':
                    continue
                candidate = await runs._json(project_id, actor, item['candidate_reference'], 'manifest')
                if item['stage'] == 'look':
                    visual = await runs.look_review(project_id=project_id, user_id=actor, row=item,
                        context={**row['context'], 'plan': budget['plan']})
                    item['visual_bible'] = visual['visual_bible']
                    item['look_preflight'] = visual['look_preflight']
                    item['renderer_capacity'] = visual['renderer_capacity']
                    item['catalog'] = visual['catalog']
                    item['component_names'] = visual['component_names']
                    item['reference_previews'] = []
                    for reference_id, artifact in visual['artifacts'].items():
                        item['reference_previews'].append({'artifact_id': reference_id,
                            'url': await runs.client.create_signed_url(artifact.bucket, artifact.object_key, expires_in=300)})
                    break
                reference = candidate.get('artifact_reference')
                observation_ref = candidate.get('observation_reference')
                if not reference or not observation_ref:
                    raise ProductionRunError('Review candidate lacks exact generated media and observation references')
                artifact, _ = await runs.cloud.read(project_id=project_id, user_id=actor, artifact_id=reference['artifact_id'])
                if artifact.reference() != reference or artifact.role != ('frame' if item['stage'] == 'frames' else 'clip'):
                    raise ProductionRunError('Review media differs from the exact candidate')
                item['preview_url'] = await runs.client.create_signed_url(artifact.bucket, artifact.object_key, expires_in=300)
                item['observation'] = await runs._json(project_id, actor, observation_ref, 'observation', 'ArtifactObservation')
                if item['stage'] == 'clips':
                    item.update(await enrich_clip_review(runs, project_id=project_id, actor=actor,
                        review=item, candidate=candidate, observation=item['observation']))
                # The user acts on one ordered take at a time. Other candidates
                # stay available by identity, with no accidental batch approval.
                break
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
                    # Machine look verdicts/blocks are observations; runtime
                    # exception and paid-recovery envelopes are manifests.
                    diagnostic_role = ('observation' if result.get('reason') in {
                        'automatic_look_repair_budget_exhausted', 'automatic_look_repair_capability_blocked',
                        'automatic_look_repair_requires_input'} else 'manifest')
                    detail = await runs._json(project_id, actor, reference, diagnostic_role) if reference else {}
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
                        if reason.startswith('automatic_look_repair_'):
                            diagnostic['message'] = look_repair_message(reason)
                    from web.production_recovery import saved_look_repair
                    look_detail = detail
                    replay_conflict = (detail.get('format') == 'ms.director_runtime_diagnostic/v1'
                        and detail.get('run_id') == str(run_id) and detail.get('stage') == 'prepare'
                        and detail.get('error_type') == 'SupabaseRequestError' and detail.get('database_code') == 'P0001'
                        and any(site.get('function') == 'record_machine_look'
                            and site.get('path') == 'pipeline/directing/machine_visual_review.py'
                            for site in detail.get('failure_details', {}).get('call_sites', [])))
                    if replay_conflict:
                        prior = await runs.client.select_rows('morpheuswire_machine_look_verdicts', filters={
                            'run_id': 'eq.' + str(run_id), 'owner_user_id': 'eq.' + actor,
                            'order': 'created_at.desc', 'limit': '1'})
                        look_detail = (await runs._json(project_id, actor, prior[0]['verdict_reference'], 'observation')
                            if prior else {})
                    look_resume = saved_look_repair(run=row, job=jobs[0], result=result, detail=look_detail,
                        budget=budget, reviews=reviews, project_id=project_id, user_id=actor,
                        replay_conflict=replay_conflict)
                    if look_resume:
                        diagnostic['resolution'] = look_resume
                        diagnostic['message'] = ('The saved visual plan needs a formatting repair. '
                            'Resume repairs it within the existing authorization and attempt limits.')
                    if (row['context'].get('review_policy') == 'automatic_clear'
                            and detail.get('format') == 'ms.machine_take_blocked/v1'
                            and detail.get('actor') == 'machine' and detail.get('stage') == result.get('stage')):
                        verdict = await runs._json(project_id, actor, detail['verdict_reference'], 'observation')
                        if (verdict.get('run_id') == str(run_id) and verdict.get('decision') == 'blocked'
                                and verdict.get('target_id') == detail.get('target_id')):
                            diagnostic['message'] = verdict['reason']
                    failure_kind = 'provider_storage_limit'
                    target = storage_replacement_target(detail)
                    if not target:
                        failure_kind = 'provider_response_unavailable'
                        target = storage_replacement_target(detail, failure_kind=failure_kind)
                        if row['context'].get('review_policy') != 'automatic_clear':
                            target = None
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
            if (row['status'] == 'ready' and not diagnostic
                    and not any(item['decision'] == 'pending' and item['current'] and not item['machine_managed'] for item in reviews)
                    and (latest_job is None or latest_job['status'] == 'complete')):
                # Every slot is required. These are the current accepted-take
                # pointers, not historical images or the last operation name.
                frames = await runs.client.select_rows('morpheuswire_production_frame_slots',
                    filters={'run_id': 'eq.' + str(run_id)}, columns='accepted_take_id')
                if not frames or any(not slot.get('accepted_take_id') for slot in frames):
                    next_stage = 'frames'
                else:
                    clips = await runs.client.select_rows('morpheuswire_production_clip_slots',
                        filters={'run_id': 'eq.' + str(run_id)}, columns='accepted_take_id')
                    if not clips or any(not slot.get('accepted_take_id') for slot in clips):
                        next_stage = 'clips'
            capacity = None if summary_only else await runs.coverage_capacity(project_id=project_id, user_id=actor, row=row)
            from pipeline.production.execution_state import execution_state
            execution = await execution_state(runs.client, run=row, budget=budget, jobs=jobs,
                reviews=reviews, diagnostic=diagnostic)
            return {'run': row, 'budget': budget, 'reviews': reviews, 'diagnostic': diagnostic,
                    'latest_job': latest_job, 'next_stage': next_stage, 'coverage_capacity': capacity, 'execution': execution}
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
            # Server registry evidence must be published by the trusted worker.
            if set(req.refs) & {'executor_config', 'authoring_authorization'}:
                raise ProductionRunError('Executor configuration and owner consent require their original authenticated approval')
            return await runs.attach(project_id=project_id, user_id=actor, run_id=str(run_id),
                expected_version=req.expected_version, refs=req.refs)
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

    @router.post('/api/projects/{project_id}/production-runs/{run_id}/automatic-policy')
    async def automatic_policy(project_id: str, run_id: UUID, req: AutomaticPolicyRequest) -> dict:
        try:
            from pipeline.production.automatic_policy import AutomaticPolicy
            runs, actor = service(project_id)
            row = await runs.get(project_id=project_id, user_id=actor, run_id=str(run_id))
            await current_revision(project_id, row['context']['authoring_revision'])
            await automatic_preflight(project_id, actor, row['context']['authoring_revision'])
            return await AutomaticPolicy(runs.client).amend(project_id=project_id, user_id=actor, run_id=str(run_id),
                amendment_id=str(req.amendment_id), expected_version=req.expected_version, reason=req.reason)
        except HTTPException:
            raise
        except Exception as exc:
            raise problem(exc) from exc

    @router.post('/api/projects/{project_id}/production-runs/{run_id}/stages')
    async def stage(project_id: str, run_id: UUID, req: StageRequest) -> dict:
        try:
            runs, actor = service(project_id)
            row = await runs.get(project_id=project_id, user_id=actor, run_id=str(run_id))
            await current_revision(project_id, req.authoring_revision)
            if row['version'] != req.expected_version:
                raise ProductionRunError('Production context changed; refresh before continuing')
            job_key, phase = {'prepare': ('production_prepare', 4), 'frames': ('frame_generation', 5),
                              'clips': ('video_generation', 6)}[req.stage]
            await runs.dispatch(project_id=project_id, user_id=actor, run_id=str(run_id),
                job_key=job_key, authoring_revision=req.authoring_revision)
            from pipeline.media.billing import per_item_media_billing_enabled
            if not per_item_media_billing_enabled():
                raise ProductionRunError('Director execution requires per-item billing and usage reconciliation')
            from core.economy_settlement import economy_enabled, get_economy_persistence
            if not economy_enabled() or get_economy_persistence() is None:
                raise ProductionRunError('Director execution requires active wallet reconciliation')
            if req.stage != 'prepare':
                # The grant is exact-revision only. An existing deferred legacy
                # grant cannot authorize this new director path.
                stage_authorization_id = str(uuid4())
                await runs.client.create_media_execution_authorization(
                    authorization_id=stage_authorization_id,
                    project_id=project_id, stage=req.stage, authoring_revision=req.authoring_revision,
                    actor_id=actor, estimated_max_usd=0.0, defer_authoring_binding=False,
                    idempotency_key=f'ms:{run_id}:{req.stage}:{stage_authorization_id}',
                    metadata={'mode': 'ms.director', 'production_run_id': str(run_id),
                              'budget_revision': row['context']['revision_stamp']['budget_revision']})
            queued = await deps.spawn_pipeline_phase_job(job_key, phase, expected_authoring_revision=req.authoring_revision,
                production_run_id=str(run_id), display_name='Production preparation' if req.stage == 'prepare' else None)
            if row['context'].get('review_policy') == 'automatic_clear':
                # A legacy phase snapshot can still say references/script are
                # ready for review. This request resumes an authorized worker.
                queued = {**queued, 'message': 'Autonomous production queued' if queued.get('status') == 'queued'
                    else 'Autonomous production is managed by the worker'}
            return queued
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

    @router.post('/api/projects/{project_id}/production-runs/{run_id}/reviews/{review_id}')
    async def review(project_id: str, run_id: UUID, review_id: UUID, req: ReviewRequest) -> dict:
        try:
            runs, actor = service(project_id)
            row = await runs.get(project_id=project_id, user_id=actor, run_id=str(run_id))
            await current_revision(project_id, row['context']['authoring_revision'])
            return await runs.review(project_id=project_id, user_id=actor, run_id=str(run_id), review_id=str(review_id),
                revision_stamp=req.revision_stamp, decision=req.decision, reason=req.reason)
        except HTTPException:
            raise
        except Exception as exc:
            raise problem(exc) from exc

    return router
