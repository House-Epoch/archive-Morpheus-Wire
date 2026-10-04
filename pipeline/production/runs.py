"""Opt-in Studio run configuration and claimed-worker bootstrap.

Supabase owns the configuration and budget. Missing typed artifacts are
prerequisites, never synthetic story or permission to use the legacy renderer.
An environment value carries identity only and is re-read.
"""
from __future__ import annotations

import json
import os
from collections.abc import Awaitable, Callable
from uuid import UUID, uuid5

from pipeline.directing.visual_capacity import (
    frozen_renderer_constraints,
    visual_renderer_capacity,
)
from pipeline.directing.visual_preflight import preflight_visual_bible
from pipeline.production.artifacts import CloudArtifacts
from pipeline.production.budget import ProductionBudget
from pipeline.storyatom.contracts import contract_call

TABLE = 'morpheuswire_production_runs'
ENV = 'MORPHEUSWIRE_MS_DIRECTOR_CONTEXT'
MAX_JSON_BYTES = 16 * 1024 * 1024
# Frame-to-frame production is autonomous.  Human review was never a real
# production lane and must not be representable in a newly-created run.
JOBS = {'production_prepare': 'prepare', 'frame_generation': 'frames', 'video_generation': 'clips'}
NATIVE_QUEUE_CONTEXT_KEYS = frozenset({'worker_origin', 'dispatch_revision', 'dispatch_revision_pin_released'})


def production_director_enabled() -> bool:
    return os.getenv('MORPHEUSWIRE_MS_DIRECTOR_ENABLED', '').strip().lower() in {'1', 'true'}


def frozen_revisions(run_id: str, revision_stamp: dict) -> dict:
    value = dict(revision_stamp)
    for key in ('coverage_revision', 'catalog_revision', 'look_revision', 'board_revision'):
        value.setdefault(key, key.removesuffix('_revision') + '-' + str(uuid5(UUID(run_id), key)))
    return value


from pipeline.directing.contract_version import (version, type_for, version_fields, require_same_version, lane_format)


class ProductionRunError(ValueError):
    pass


def stage_grant_matches(grant: dict | None, *, project_id: str, user_id: str,
                        stage: str, authoring_revision: str, run_id: str, budget_revision: str) -> bool:
    """A stage approval cannot carry spending permission into another plan."""
    if not isinstance(grant, dict):
        return False
    metadata = grant.get('metadata') or {}
    return (grant.get('status') == 'authorized' and grant.get('project_id') == project_id
        and grant.get('actor_id') == user_id and grant.get('stage') == stage
        and not grant.get('defer_authoring_binding') and grant.get('authoring_revision') == authoring_revision
        and metadata.get('mode') == 'ms.director' and metadata.get('production_run_id') == run_id
        and metadata.get('budget_revision') == budget_revision)


def canonical(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode()


def context_adds_prepared_outputs(previous: dict, current: dict) -> bool:
    """Only immutable preparation additions may refresh a recovered queue hint."""
    if {k: v for k, v in previous.items() if k not in {'refs', 'prerequisites'}} != {
            k: v for k, v in current.items() if k not in {'refs', 'prerequisites'}}:
        return False
    before, after = previous.get('refs', {}), current.get('refs', {})
    for key, value in before.items():
        if key == 'looks':
            if any(after.get('looks', {}).get(scene) != ref for scene, ref in value.items()):
                return False
        elif after.get(key) != value:
            return False
    return before != after


class ProductionRuns:
    def __init__(self, persistence, *, namespace: str = 'production'):
        self.client = persistence
        self.cloud = CloudArtifacts(persistence, namespace=namespace)
        self.budget = ProductionBudget(persistence, namespace=namespace)

    async def current(self, *, project_id: str, user_id: str) -> dict | None:
        await self.cloud.authorize(project_id, user_id)
        rows = await self.client.select_rows(TABLE, filters={
            'project_id': 'eq.' + project_id, 'owner_user_id': 'eq.' + str(UUID(user_id)),
            'status': 'neq.closed', 'limit': '1'})
        return rows[0] if rows else None

    async def get(self, *, project_id: str, user_id: str, run_id: str) -> dict:
        await self.cloud.authorize(project_id, user_id)
        rows = await self.client.select_rows(TABLE, filters={
            'run_id': 'eq.' + str(UUID(run_id)), 'project_id': 'eq.' + project_id,
            'owner_user_id': 'eq.' + str(UUID(user_id)), 'limit': '1'})
        if not rows:
            raise FileNotFoundError('Production run unavailable')
        return rows[0]

    async def close(self, *, project_id: str, user_id: str, run_id: str, expected_version: int, reason: str) -> dict:
        await self.get(project_id=project_id, user_id=user_id, run_id=run_id)
        if not reason.strip():
            raise ProductionRunError('Give the reason for ending this production plan')
        return await self.client.rpc('morpheuswire_close_production_run', {'p_run_id': str(UUID(run_id)),
            'p_owner_user_id': str(UUID(user_id)), 'p_expected_version': expected_version, 'p_reason': reason.strip()})

    async def _json(self, project_id: str, user_id: str, reference: dict, role: str, type_name: str | None = None) -> dict:
        artifact, content = await self.cloud.read(project_id=project_id, user_id=user_id,
            artifact_id=reference.get('artifact_id'), maximum_bytes=MAX_JSON_BYTES)
        if artifact.reference() != reference or artifact.role != role or artifact.media_type != 'application/json':
            raise ProductionRunError('Production artifact differs from its exact cloud identity')
        value = json.loads(content)
        if not isinstance(value, dict):
            raise ProductionRunError('Production artifact must be an object')
        # Settled observer attempts may keep a ready envelope under the attempt
        # artifact id; readers need the inner ArtifactObservation.
        if (role == 'observation' and value.get('agent_role') == 'observer'
                and isinstance(value.get('result'), dict) and value.get('status') == 'ready'):
            value = value['result']
            if not isinstance(value, dict):
                raise ProductionRunError('Observer envelope result must be an object')
        if type_name:
            await contract_call({'operation': 'validate', 'type': type_for(type_name, value), 'value': value})
        return value

    async def validate_refs(self, *, project_id: str, user_id: str, revision_stamp: dict, refs: dict,
                            current_revision_stamp: dict | None = None, budget_plan: dict | None = None,
                            director_contract_version: str | None = None) -> list[str]:
        if set(refs) - {'coverage', 'catalog', 'catalog_draft', 'catalog_sources', 'looks', 'source', 'graph', 'visual_bible', 'visual_decision', 'clip_plan', 'clip_lane', 'executor_config', 'authoring_authorization'}:
            raise ProductionRunError('Unknown runtime artifact role')
        authority = {'director_contract_version': director_contract_version} if director_contract_version else {}
        version(authority)
        missing = []
        coverage = catalog = config = None
        for key, role, type_name, pins in (
            ('catalog', 'catalog', 'EntityCatalog', ('catalog_revision', 'story_revision', 'look_revision')),
        ):
            reference = refs.get(key)
            if reference is None:
                missing.append(key)
                continue
            value = await self._json(project_id, user_id, reference, role, type_name)
            if any(value.get(pin) != revision_stamp[pin] for pin in pins):
                raise ProductionRunError(key + ' revision does not match the authorized run')
            if key == 'catalog' and value['project_id'] != project_id:
                raise ProductionRunError('Catalog belongs to another project')
            if key == 'catalog':
                catalog = value
        looks = refs.get('looks') or {}
        resolved_looks = {}
        if not isinstance(looks, dict):
            raise ProductionRunError('Look references must be indexed by exact scene ID')
        for scene_id, reference in looks.items():
            value = await self._json(project_id, user_id, reference, 'look', 'LookSnapshot')
            if value['scene_id'] != scene_id or value['look_revision'] != revision_stamp['look_revision']:
                raise ProductionRunError('Look snapshot scene/revision differs from the authorized run')
            resolved_looks[scene_id] = value
        # Existing coverage may inform downstream consumers, but it never
        # allocates Frame Director targets or creates required look/CHR slots.
        if refs.get('coverage') is not None:
            coverage = await self._json(project_id, user_id, refs['coverage'], 'intent', 'CoveragePlan')
            if any(coverage.get(pin) != revision_stamp[pin] for pin in ('coverage_revision', 'budget_revision')):
                raise ProductionRunError('Coverage context revision does not match the authorized run')
            require_same_version(authority, coverage)
        for key, role, type_name in (('source', 'source', None), ('graph', 'graph', None), ('visual_bible', 'look', 'VisualBible')):
            if refs.get(key) is not None:
                value = await self._json(project_id, user_id, refs[key], role, type_name)
                if key == 'visual_bible' and (value['approval'] != 'approved' or value['unresolved_decisions']
                        or value['look_revision'] != revision_stamp['look_revision']):
                    raise ProductionRunError('Visual development requires an approved, resolved bible at this look revision')
        for key in ('source', 'graph'):
            if refs.get(key) is None:
                missing.append(key)
        if refs.get('visual_decision') is not None:
            decision = await self._json(project_id, user_id, refs['visual_decision'], 'manifest')
            if (decision.get('format') != 'ms.visual_decision/v1'
                    or decision.get('authority') != 'morpheus.production.visual/v1'
                    or decision.get('decision') != 'approved'
                    or decision.get('run_id') != str(revision_stamp.get('branch_id', '')).removeprefix('production-')
                    or not all(isinstance(decision.get(key), dict) for key in
                               ('draft_reference', 'approved_reference', 'receipt_reference'))
                    or decision.get('approved_reference') != refs.get('visual_bible')):
                raise ProductionRunError('Visual decision differs from the approved Bible reference')
            draft = await self._json(project_id, user_id, decision['draft_reference'], 'look', 'VisualBible')
            approved = await self._json(project_id, user_id, refs['visual_bible'], 'look', 'VisualBible')
            receipt = await self._json(project_id, user_id, decision['receipt_reference'], 'observation')
            checked = decision.get('look_preflight') or {}
            if (draft.get('approval') != 'draft' or draft.get('unresolved_decisions')
                    or approved != {**draft, 'approval': 'approved'}
                    or receipt.get('status') != 'accepted' or receipt.get('result') != draft
                    or checked.get('valid') is not True or checked.get('issues') != []
                    or checked.get('bible_sha256') != decision['draft_reference']['sha256']
                    or approved.get('look_revision') != revision_stamp['look_revision']):
                raise ProductionRunError('Visual decision proof differs from its saved accepted source draft')
            if catalog is not None:
                if refs.get('catalog_draft') is None:
                    raise ProductionRunError('Approved visual catalog requires its exact source draft')
                from pipeline.directing.visual_preparation import approved_catalog_from_bible
                source_catalog = await self._json(project_id, user_id, refs['catalog_draft'], 'catalog', 'EntityCatalog')
                if catalog != approved_catalog_from_bible(source_catalog, approved):
                    raise ProductionRunError('Approved catalog differs from the visual decision and source plates')
                from pipeline.production.spend_envelope import scene_ids_from_authorization
                if budget_plan is not None and set(looks) != set(scene_ids_from_authorization(budget_plan)):
                    raise ProductionRunError('Approved scene looks differ from the authorized scene set')
                for scene_id, look in resolved_looks.items():
                    expected = (await contract_call({'operation': 'resolve_look', 'context': {
                        'bible': approved, 'scene_id': scene_id, 'snapshot_id': look['snapshot_id']}}))['result']
                    if look != expected:
                        raise ProductionRunError('Scene look differs from its approved visual Bible')
        if refs.get('executor_config') is None:
            missing.append('executor_config')
        else:
            config = await self._json(project_id, user_id, refs['executor_config'], 'manifest')
            if config.get('format') != 'ms.executor_config/v1':
                raise ProductionRunError('Server executor configuration format required')
        if refs.get('clip_lane') is not None:
            lane = await self._json(project_id, user_id, refs['clip_lane'], 'intent')
            require_same_version(authority, lane)
            if lane.get('format') != lane_format(lane) or not lane.get('clip_intents'):
                raise ProductionRunError('Authored clip lane required')
            if lane.get('planner') == 'morpheus.default_video_lane/v1':
                from pipeline.production.video_lane import validate_default_lane
                try:
                    validate_default_lane(lane, revision_stamp=revision_stamp,
                        director_contract_version=director_contract_version)
                except ValueError as exc:
                    raise ProductionRunError(str(exc)) from exc
            else:
                for intent in lane['clip_intents']:
                    require_same_version(authority, intent)
                    await contract_call({'operation': 'validate', 'type': type_for('ClipIntent', intent), 'value': intent})
        if refs.get('clip_plan') is not None:
            import hashlib

            from jsonschema import Draft202012Validator
            clip_plan = await self._json(project_id, user_id, refs['clip_plan'], 'intent')
            require_same_version(authority, clip_plan)
            plan_schema = (await contract_call({'operation': 'clip_plan_schema', **version_fields(authority)}))['result']
            if list(Draft202012Validator(plan_schema).iter_errors(clip_plan)):
                raise ProductionRunError('Authored Story Atom clip plan schema required')
            if (coverage is None or clip_plan['coverage_sha256'] != hashlib.sha256(canonical(coverage)).hexdigest()
                    or clip_plan['revision_stamp'] != (current_revision_stamp or revision_stamp)):
                raise ProductionRunError('Clip plan must bind this exact coverage and authorized revision')
        if refs.get('catalog_draft') is not None:
            draft = await self._json(project_id, user_id, refs['catalog_draft'], 'catalog', 'EntityCatalog')
            if draft['project_id'] != project_id or any(draft[key] != revision_stamp[key]
                    for key in ('catalog_revision', 'story_revision', 'look_revision')):
                raise ProductionRunError('Draft catalog differs from this authorized project and revision')
        if refs.get('catalog_sources') is not None:
            sources = await self._json(project_id, user_id, refs['catalog_sources'], 'manifest')
            if (sources.get('format') != 'storyatom.catalog_sources/v1'
                    or sources.get('revision_stamp') != revision_stamp):
                raise ProductionRunError('Canonical catalog sources require the exact authorized revision')
        if refs.get('authoring_authorization') is None:
            missing.append('authoring_authorization')
        else:
            from pipeline.directing.authoring_authorization import (
                validate_authoring_authorization,
            )
            policy = await self._json(project_id, user_id, refs['authoring_authorization'], 'manifest')
            await validate_authoring_authorization(policy, project_id=project_id, user_id=user_id, revision_stamp=revision_stamp)
        return missing

    async def create(self, *, project_id: str, user_id: str, run_id: str, authoring_revision: str,
                     plan: dict, revision_stamp: dict, refs: dict | None = None,
                     desired_frame_count: int | None = None, web_build_revision: str | None = None,
                     director_contract_version: str | None = None, video_duration_selectable: bool = True,
                     preferred_video_duration_ms: int = 5000, video_brief: str | None = None) -> dict:
        await self.cloud.authorize(project_id, user_id)
        run_id = str(UUID(run_id))
        if not authoring_revision:
            raise ProductionRunError('An authored revision is required')
        if type(preferred_video_duration_ms) is not int or not 1000 <= preferred_video_duration_ms <= 8000:
            raise ProductionRunError('Preferred video duration must be between one and eight seconds')
        if video_brief is not None and (not isinstance(video_brief, str) or len(video_brief) > 4000):
            raise ProductionRunError('Video brief must be text of at most 4000 characters')
        # IDs may name future owner outputs; refs alone indicate existence.
        revision_stamp = frozen_revisions(run_id, revision_stamp)
        from pipeline.production.spend_envelope import validate_spend_authorization
        validate_spend_authorization(plan)
        await contract_call({'operation': 'validate', 'type': 'RevisionStamp', 'value': revision_stamp})
        if revision_stamp['budget_revision'] != plan['budget_revision']:
            raise ProductionRunError('Budget revision does not match authorization')
        authority = {'director_contract_version': director_contract_version} if director_contract_version else {}
        version(authority)
        refs = json.loads(canonical(refs or {}))
        missing = await self.validate_refs(
            project_id=project_id, user_id=user_id,
            revision_stamp=revision_stamp, refs=refs, budget_plan=plan,
            director_contract_version=director_contract_version)
        context = {'format': 'ms.director_runtime/v1', 'mode': 'ms.director', 'run_id': run_id,
            'project_id': project_id, 'authoring_revision': authoring_revision, 'revision_stamp': revision_stamp,
            'refs': refs, 'prerequisites': missing,
            **version_fields(authority),
            'production_guidance': {
                'desired_frame_count': desired_frame_count,
                'accepted_frames': 0,
                'preferred_video_duration_ms': preferred_video_duration_ms,
                'video_brief': video_brief,
                'video_duration_selectable': video_duration_selectable,
            }}
        # Creation retries must reproduce the original content-addressed
        # context, even across web deployments. Unknown historical attribution
        # stays unknown. The creation RPC still verifies every authority input;
        # this lookup does not turn an existing run into an unchecked success.
        existing = await self.client.select_rows(TABLE, filters={
            'run_id': 'eq.' + run_id, 'project_id': 'eq.' + project_id,
            'owner_user_id': 'eq.' + str(UUID(user_id)), 'limit': '1'})
        if existing:
            require_same_version(existing[0]['context'], authority)
            web_build_revision = existing[0]['context'].get('web_build_revision')
        if web_build_revision and web_build_revision != 'dev':
            context['web_build_revision'] = web_build_revision
        artifact = await self.cloud.put(project_id=project_id, user_id=user_id, content=canonical(context),
            media_type='application/json', role='manifest', source_request_id=run_id)
        return await self.client.rpc('morpheuswire_create_production_run', {
            'p_run_id': run_id, 'p_project_id': project_id, 'p_owner_user_id': str(UUID(user_id)),
            'p_plan': plan, 'p_context': context, 'p_context_reference': artifact.reference()})

    async def attach(self, *, project_id: str, user_id: str, run_id: str, expected_version: int,
                     refs: dict, job_id: str | None = None, fence_token: str | None = None,
                     fence_version: int | None = None) -> dict:
        row = await self.get(project_id=project_id, user_id=user_id, run_id=run_id)
        if row['version'] != expected_version:
            raise ProductionRunError('Production context changed; refresh before attaching outputs')
        context = json.loads(canonical(row['context']))
        # Existing references are immutable; preparation adds missing outputs.
        for key, value in refs.items():
            if key == 'looks':
                current = context['refs'].setdefault('looks', {})
                for scene, ref in value.items():
                    if scene in current and current[scene] != ref:
                        raise ProductionRunError('Prepared look is immutable; authorize a new revision')
                    current[scene] = ref
            elif key in context['refs'] and context['refs'][key] != value:
                raise ProductionRunError('Prepared artifact is immutable; authorize a new revision')
            else:
                context['refs'][key] = value
        snapshot = await self.budget.snapshot(project_id=project_id, user_id=user_id, run_id=run_id)
        current_stamp = snapshot['revision_stamp']
        context['prerequisites'] = await self.validate_refs(
            project_id=project_id, user_id=user_id,
            revision_stamp=context['revision_stamp'], refs=context['refs'], current_revision_stamp=current_stamp,
            director_contract_version=version(context),
            # Clip owner checkpoints occur after frame acceptance. Their
            # purchased work must not be reclassified by a prospective still
            # plan bound. First frame dispatch independently enforces it.
            budget_plan=None if refs and set(refs) <= {'clip_plan', 'clip_lane'} else snapshot['plan'])
        artifact = await self.cloud.put(project_id=project_id, user_id=user_id, content=canonical(context),
            media_type='application/json', role='manifest', source_request_id=run_id)
        return await self.client.rpc('morpheuswire_attach_production_context', {
            'p_run_id': str(UUID(run_id)), 'p_owner_user_id': str(UUID(user_id)), 'p_expected_version': expected_version,
            'p_context': context, 'p_context_reference': artifact.reference(),
            'p_job_id': str(UUID(job_id)) if job_id else None,
            'p_fence_token': str(UUID(fence_token)) if fence_token else None, 'p_fence_version': fence_version})

    async def dispatch(self, *, project_id: str, user_id: str, job_key: str, authoring_revision: str,
                       run_id: str | None = None, command_id: str | None = None,
                       expected_version: int | None = None, approval_authority: dict | None = None,
                       payload: dict | None = None,
                       queue_context: Callable[[], dict] | None = None,
                       before_admission: Callable[[], Awaitable[None]] | None = None) -> dict | None:
        """Admit native work through SQL using the caller's frozen authority.

        A journaled command is replayed before live run/version checks or grant
        creation. The returned envelope exposes the actual current job and its
        current admission, including obsolete/cancelled retries. This method
        never writes a generic queue row or derives newer observed authority.
        """
        if job_key not in JOBS:
            return await self.validate_dispatch(project_id=project_id, user_id=user_id,
                job_key=job_key, authoring_revision=authoring_revision, run_id=run_id)
        gate = 'timeline' if job_key == 'video_generation' else 'script'
        if (not isinstance(approval_authority, dict) or not command_id or not run_id
                or type(expected_version) is not int or expected_version < 1
                or not isinstance(authoring_revision, str) or not authoring_revision
                or approval_authority.get('required_gate') != gate
                or type(approval_authority.get('revision')) is not int
                or approval_authority['revision'] < 1
                or not isinstance(approval_authority.get('source_assets'), list)):
            raise ProductionRunError('native_dispatch_authority_required: use the observed checkpoint and production run')
        try:
            actor = str(UUID(user_id))
            command = str(UUID(command_id))
            run = str(UUID(run_id))
            approved_command = str(UUID(approval_authority['command_id']))
            frozen_payload = json.loads(canonical(payload if payload is not None else {}))
            frozen_authority = json.loads(canonical(approval_authority))
        except (KeyError, ValueError, TypeError, AttributeError) as exc:
            raise ProductionRunError('native_dispatch_authority_required: explicit command UUIDs are required') from exc
        if not isinstance(frozen_payload, dict):
            raise ProductionRunError('native_dispatch_payload_invalid')
        if ('approval_authority' in frozen_payload
                and frozen_payload['approval_authority'] != frozen_authority):
            raise ProductionRunError('native_dispatch_payload_authority_conflict')
        frozen_payload['approval_authority'] = frozen_authority
        previous = await self.client.select_rows('morpheuswire_native_dispatch_commands', filters={
            'project_id': 'eq.' + project_id, 'actor_user_id': 'eq.' + actor,
            'command_id': 'eq.' + command, 'limit': '1'}, columns='command_id,request')
        if previous:
            # Restore only trusted server routing metadata, never newer client
            # approval/run/authoring inputs. SQL compares the complete request.
            original = previous[0]['request']['payload']
            for key in NATIVE_QUEUE_CONTEXT_KEYS:
                if key not in frozen_payload and key in original:
                    frozen_payload[key] = original[key]
        elif queue_context is not None:
            observed_queue_context = json.loads(canonical(queue_context()))
            if not isinstance(observed_queue_context, dict) or set(observed_queue_context) != NATIVE_QUEUE_CONTEXT_KEYS:
                raise ProductionRunError('native_dispatch_queue_context_required')
            for key, value in observed_queue_context.items():
                if key in frozen_payload and frozen_payload[key] != value:
                    raise ProductionRunError('native_dispatch_payload_authority_conflict')
                frozen_payload[key] = value
        if (not isinstance(frozen_payload.get('worker_origin'), str) or not frozen_payload['worker_origin']
                or not isinstance(frozen_payload.get('dispatch_revision'), str) or not frozen_payload['dispatch_revision']
                or type(frozen_payload.get('dispatch_revision_pin_released')) is not bool):
            raise ProductionRunError('native_dispatch_queue_context_required')
        parameters = {'p_project_id': project_id, 'p_actor_user_id': actor,
            'p_command_id': command, 'p_approval_command_id': approved_command,
            'p_expected_approval_revision': frozen_authority['revision'], 'p_run_id': run,
            'p_expected_run_version': expected_version, 'p_job_key': job_key,
            'p_authoring_revision': authoring_revision, 'p_payload': frozen_payload}
        # This read only chooses whether fresh external prerequisites may run.
        # SQL remains the immutable identity/replay and queue mutation authority.
        if not previous and before_admission is not None:
            await before_admission()
        receipt = await self.client.rpc('morpheuswire_dispatch_production_stage', parameters)
        if (not isinstance(receipt, dict) or receipt.get('commandId') != command
                or receipt.get('runId') != run or receipt.get('approval_authority') != frozen_authority
                or type(receipt.get('dispatchCurrent')) is not bool
                or type(receipt.get('replayed')) is not bool):
            raise ProductionRunError('native_dispatch_receipt_invalid')
        current = receipt.get('currentJob')
        if current is not None and not isinstance(current, dict):
            raise ProductionRunError('native_dispatch_receipt_invalid')
        if receipt['dispatchCurrent'] and (not isinstance(current, dict)
                or current.get('id') != receipt.get('jobId')
                or current.get('status') not in {'queued', 'running'}
                or current.get('cancel_requested')
                or not isinstance(current.get('payload'), dict)
                or current['payload'].get('native_dispatch_command_id') != command):
            raise ProductionRunError('native_dispatch_receipt_invalid')
        return receipt

    async def validate_dispatch(self, *, project_id: str, user_id: str, job_key: str, authoring_revision: str,
                                run_id: str | None = None) -> dict | None:
        """Read-only prerequisite preview; does not admit work or spend."""
        if job_key not in JOBS:
            if await self.current(project_id=project_id, user_id=user_id):
                raise ProductionRunError('End the current production plan before changing source, references or media style')
            return None
        row = (await self.get(project_id=project_id, user_id=user_id, run_id=run_id)
               if run_id else await self.current(project_id=project_id, user_id=user_id))
        if row is None:
            if job_key == 'production_prepare':
                raise ProductionRunError('Preparation requires explicit production-run budget authorization')
            raise ProductionRunError(
                'director_binding_required: frame/video production requires '
                'a validated and ready ms.director production run'
            )
        cleanup = await self.client.select_rows('morpheuswire_pipeline_jobs', filters={
            'project_id': 'eq.' + project_id, 'job_key': 'eq.production_stop',
            'status': 'in.(queued,running,cancel_requested)', 'limit': '1'}, columns='id')
        if cleanup:
            raise ProductionRunError('Stopped production reservations are still being reconciled; wait before resuming')
        context = row['context']
        if row['status'] == 'closed' or context['authoring_revision'] != authoring_revision:
            raise ProductionRunError('Authored revision changed; prepare and authorize the current revision')
        if job_key != 'production_prepare' and row['status'] != 'ready':
            raise ProductionRunError('Production prerequisites: ' + ', '.join(context['prerequisites']))
        if job_key == 'video_generation':
            moment_state = await self.client.rpc('morpheuswire_director_moment_snapshot', {
                'p_run_id': row['run_id'], 'p_owner_user_id': user_id})
            moments = moment_state.get('moments') or []
            if (not moment_state.get('finished') or not moments or any(
                    not item.get('generated_media_id') or
                    (item.get('generated_media') or {}).get('id') != item.get('generated_media_id')
                    for item in moments)):
                raise ProductionRunError('Complete Morpheus Frame Director selections before starting video production')
        return {'mode': 'ms.director', 'run_id': row['run_id'], 'context_reference': row['context_reference'],
                'context_version': row['version'], 'operation': JOBS[job_key]}

    async def coverage_capacity(self, *, project_id: str, user_id: str, row: dict) -> dict | None:
        from pipeline.directing.coverage_capacity import frozen_coverage_capacity
        snapshot = await self.budget.snapshot(project_id=project_id, user_id=user_id, run_id=row['run_id'])

        async def read(reference, role):
            type_name = {'catalog': 'EntityCatalog', 'intent': 'CoveragePlan'}.get(role)
            return await self._json(project_id, user_id, reference, role, type_name)

        return await frozen_coverage_capacity(read, {**row['context'], 'plan': snapshot['plan']})



async def load_claimed_run(persistence, *, project_id: str, user_id: str | None = None,
                           binding: dict | None = None) -> dict | None:
    """Rehydrate exact context and check the *current* queue claim, never trust env."""
    raw = os.getenv(ENV, '')
    if binding is None and not raw:
        return None
    binding = binding if binding is not None else json.loads(raw)
    if binding.get('mode') != 'ms.director':
        raise ProductionRunError('Invalid director execution mode')
    user_id = str(UUID(user_id or os.environ.get('MORPHEUSWIRE_CURRENT_USER_ID', '')))
    service = ProductionRuns(persistence)
    row = await service.get(project_id=project_id, user_id=user_id, run_id=binding['run_id'])
    context = await service._json(project_id, user_id, binding['context_reference'], 'manifest')
    if row['context_reference'] != binding['context_reference'] or row['version'] != binding['context_version'] or row['context'] != context:
        # A previous claimed worker may have persisted new preparation outputs
        # and died before updating the queue hint. Rehydrate additions only;
        # never accept changed policy, source pins, or replacement references.
        updated = await service._json(project_id, user_id, row['context_reference'], 'manifest')
        if (row['version'] <= binding['context_version'] or updated != row['context']
                or not context_adds_prepared_outputs(context, updated)):
            raise ProductionRunError('Production context changed after enqueue')
        context = updated
    if context['authoring_revision'] != binding['authoring_revision']:
        raise ProductionRunError('Production authored revision changed after enqueue')
    if binding['operation'] not in JOBS.values() or (binding['operation'] != 'prepare' and row['status'] != 'ready'):
        raise ProductionRunError('Production inputs are not ready for rendering')
    job_id = str(UUID(binding['job_id']))
    fence_token = str(UUID(binding['fence_token']))
    version = binding['fence_version']
    if type(version) is not int or version < 1:
        raise ProductionRunError('Live worker fence required')
    # SQL validates expiry and ownership with server time under the budget lock.
    await persistence.rpc('morpheuswire_validate_production_claim', {
        'p_run_id': row['run_id'], 'p_owner_user_id': user_id, 'p_job_id': job_id,
        'p_fence_token': fence_token, 'p_fence_version': version,
        'p_context_reference': row['context_reference'], 'p_authoring_revision': binding['authoring_revision']})
    budget = await service.budget.snapshot(project_id=project_id, user_id=user_id, run_id=row['run_id'])
    if (budget['revision_stamp'] | {'board_revision': context['revision_stamp']['board_revision']}) != context['revision_stamp']:
        raise ProductionRunError('Production budget or authored pins changed; reapproval required')
    usage_job_id = str(UUID(binding['usage_job_id']))
    usage = await persistence.select_rows('morpheuswire_usage_jobs', filters={
        'id': 'eq.' + usage_job_id, 'project_id': 'eq.' + project_id,
        'user_id': 'eq.' + user_id, 'pipeline_job_id': 'eq.' + job_id, 'limit': '1'})
    if not usage:
        raise ProductionRunError('Director usage job does not belong to this owner and live claim')
    only = binding.get('only')
    if only is not None and (not isinstance(only, list) or not only or any(not isinstance(item, str) or not item.strip() for item in only)):
        raise ProductionRunError('Director retry scope must name explicit authored targets')
    if binding.get('operation') == 'frames' and only is not None:
        state = await persistence.rpc('morpheuswire_director_moment_snapshot', {
            'p_run_id': row['run_id'], 'p_owner_user_id': user_id})
        selected_ids = {item.get('decision_reference', {}).get('decision_id') for item in state.get('moments', [])}
        if not set(only).issubset(selected_ids):
            raise ProductionRunError('Frame retry scope must identify a durable Morpheus Director decision')
    if type(binding.get('force', False)) is not bool:
        raise ProductionRunError('Director regeneration must be an explicit boolean')
    return {**context, 'authorized_revision_stamp': dict(context['revision_stamp']),
        'revision_stamp': budget['revision_stamp'], 'plan': budget['plan'],
        'context_reference': row['context_reference'], 'context_version': row['version'],
        'operation': binding['operation'], 'job_id': job_id, 'fence_token': fence_token,
        'fence_version': version, 'usage_job_id': usage_job_id, 'user_id': user_id,
        'only': only, 'force': binding.get('force', False)}
