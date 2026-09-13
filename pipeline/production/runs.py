"""Opt-in Studio run configuration and claimed-worker bootstrap.

Supabase owns the configuration, budget, and review decisions. Missing typed
artifacts are prerequisites, never synthetic story or permission to use the
legacy renderer. An environment value carries identity only and is re-read.
"""
from __future__ import annotations

import json
import os
from uuid import UUID, uuid5
from core.cloud_errors import SupabaseRequestError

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
POLICIES = {'human_every_frame', 'automatic_clear_after_scene_opening', 'automatic_clear'}
JOBS = {'production_prepare': 'prepare', 'frame_generation': 'frames', 'video_generation': 'clips'}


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
        try:
            return await self.client.rpc('morpheuswire_close_production_run', {'p_run_id': str(UUID(run_id)),
                'p_owner_user_id': str(UUID(user_id)), 'p_expected_version': expected_version, 'p_reason': reason.strip()})
        except SupabaseRequestError as exc:
            if exc.database_code != 'P0001' or 'production_close_unsettled_usage' not in str(exc):
                raise
            # Ending a parked plan is also an explicit stop. Only the existing
            # fenced cleanup worker may release never-submitted reservations;
            # uncertain provider charges remain held. Never report closure yet.
            jobs = await self.client.select_rows('morpheuswire_pipeline_jobs', filters={
                'project_id': 'eq.' + project_id, 'owner_user_id': 'eq.' + str(UUID(user_id)),
                'payload->ms_director->>run_id': 'eq.' + str(UUID(run_id)),
                'job_key': 'in.(production_prepare,frame_generation,video_generation)',
                'status': 'eq.error', 'order': 'updated_at.desc', 'limit': '1'})
            if not jobs:
                raise
            await self.client.rpc('morpheuswire_request_production_stop', {
                'p_run_id': str(UUID(run_id)), 'p_owner_user_id': str(UUID(user_id)),
                'p_original_job_id': jobs[0]['id']})
            raise ProductionRunError('Reservation cleanup is queued. Wait for it to finish, then confirm end again. '
                'Existing provider charges remain recorded; unresolved requests must still be reconciled.') from exc

    async def _json(self, project_id: str, user_id: str, reference: dict, role: str, type_name: str | None = None) -> dict:
        artifact, content = await self.cloud.read(project_id=project_id, user_id=user_id,
            artifact_id=reference.get('artifact_id'), maximum_bytes=MAX_JSON_BYTES)
        if artifact.reference() != reference or artifact.role != role or artifact.media_type != 'application/json':
            raise ProductionRunError('Production artifact differs from its exact cloud identity')
        value = json.loads(content)
        if not isinstance(value, dict):
            raise ProductionRunError('Production artifact must be an object')
        if type_name:
            await contract_call({'operation': 'validate', 'type': type_for(type_name, value), 'value': value})
        return value

    async def validate_refs(self, *, project_id: str, user_id: str, revision_stamp: dict, refs: dict,
                            current_revision_stamp: dict | None = None, budget_plan: dict | None = None,
                            director_contract_version: str | None = None) -> list[str]:
        if set(refs) - {'coverage', 'catalog', 'catalog_draft', 'catalog_sources', 'looks', 'source', 'graph', 'visual_bible', 'clip_plan', 'clip_lane', 'executor_config', 'authoring_authorization'}:
            raise ProductionRunError('Unknown runtime artifact role')
        authority = {'director_contract_version': director_contract_version} if director_contract_version else {}
        version(authority)
        missing = []
        coverage = catalog = config = None
        for key, role, type_name, pins in (
            ('coverage', 'intent', 'CoveragePlan', ('coverage_revision', 'budget_revision')),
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
            if key == 'coverage':
                require_same_version(authority, value)
                coverage = value
                if value['unmet_required_chr_ids']:
                    missing.extend('coverage.required:' + item for item in value['unmet_required_chr_ids'])
        looks = refs.get('looks') or {}
        if not isinstance(looks, dict):
            raise ProductionRunError('Look references must be indexed by exact scene ID')
        for scene_id, reference in looks.items():
            value = await self._json(project_id, user_id, reference, 'look', 'LookSnapshot')
            if value['scene_id'] != scene_id or value['look_revision'] != revision_stamp['look_revision']:
                raise ProductionRunError('Look snapshot scene/revision differs from the authorized run')
        if coverage is None:
            if not looks:
                missing.append('looks')
        else:
            missing.extend('look:' + scene for scene in sorted({f['scene_id'] for f in coverage['frame_intents']} - set(looks)))
        for key, role, type_name in (('source', 'source', None), ('graph', 'graph', None), ('visual_bible', 'look', 'VisualBible')):
            if refs.get(key) is not None:
                value = await self._json(project_id, user_id, refs[key], role, type_name)
                if key == 'visual_bible' and (value['approval'] != 'approved' or value['unresolved_decisions']
                        or value['look_revision'] != revision_stamp['look_revision']):
                    raise ProductionRunError('Visual development requires an approved, resolved bible at this look revision')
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
        if coverage is not None and catalog is not None and config is not None and budget_plan is not None:
            from pipeline.directing.coverage_capacity import (
                coverage_capacity,
                coverage_constraints,
            )
            constraints = coverage_constraints(
                config=config, executor_reference=refs['executor_config'],
                catalog=catalog, catalog_reference=refs['catalog'], plan=budget_plan)
            evidence = coverage_capacity(coverage, catalog, constraints)
            missing.extend('coverage.observer_capacity:' + issue['frame_id'] for issue in evidence['issues'])
        return missing

    async def create(self, *, project_id: str, user_id: str, run_id: str, authoring_revision: str,
                     plan: dict, revision_stamp: dict, review_policy: str = 'automatic_clear', refs: dict | None = None,
                     desired_frame_count: int | None = None, web_build_revision: str | None = None,
                     director_contract_version: str | None = None, sequential_policy: dict | None = None) -> dict:
        await self.cloud.authorize(project_id, user_id)
        run_id = str(UUID(run_id))
        if not authoring_revision or review_policy not in POLICIES:
            raise ProductionRunError('An authored revision and explicit review policy are required')
        # IDs may name future owner outputs; refs alone indicate existence.
        revision_stamp = frozen_revisions(run_id, revision_stamp)
        if sequential_policy is not None:
            from pipeline.directing.sequential_contract import SequentialPolicy
            saved_policy = SequentialPolicy.from_document(sequential_policy)
            if (saved_policy.story_revision != revision_stamp['story_revision']
                    or desired_frame_count != saved_policy.frame_budget):
                raise ProductionRunError('Sequential frame policy must match the initialization target and story revision')
            sequential_policy = saved_policy.document()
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
            'review_policy': review_policy, 'refs': refs, 'prerequisites': missing,
            **version_fields(authority),
            'production_guidance': {
                'desired_frame_count': desired_frame_count,
                'accepted_frames': 0,
            }}
        if sequential_policy is not None:
            context['sequential_policy'] = sequential_policy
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
        # Freeze new construction rules once. A retry of an older creation must
        # reproduce its original context, not inherit the installed defaults.
        from pipeline.directing.request_policy import POLICY, saved_request_policy
        if existing and 'direction_request_policy' in existing[0]['context']:
            context['direction_request_policy'] = saved_request_policy(existing[0]['context']['direction_request_policy'])
        elif not existing and director_contract_version:
            context['direction_request_policy'] = saved_request_policy(POLICY)
        if web_build_revision and web_build_revision != 'dev':
            context['web_build_revision'] = web_build_revision
        artifact = await self.cloud.put(project_id=project_id, user_id=user_id, content=canonical(context),
            media_type='application/json', role='manifest', source_request_id=run_id)
        if review_policy == 'automatic_clear':
            from pipeline.production.automatic_policy import cloud_dispatch_revision
            return await self.client.rpc('morpheuswire_create_automatic_run', {
                'p_run_id': run_id, 'p_project_id': project_id, 'p_owner_user_id': str(UUID(user_id)),
                'p_plan': plan, 'p_context_canonical': canonical(context).decode(),
                'p_context_reference': artifact.reference(), 'p_worker_revision': cloud_dispatch_revision()})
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
                       run_id: str | None = None) -> dict | None:
        if job_key not in JOBS:
            if await self.current(project_id=project_id, user_id=user_id):
                raise ProductionRunError('End the current production plan before changing source, references or media style')
            return None
        row = (await self.get(project_id=project_id, user_id=user_id, run_id=run_id)
               if run_id else await self.current(project_id=project_id, user_id=user_id))
        if row is None:
            if job_key == 'production_prepare':
                raise ProductionRunError('Preparation requires explicit production-run budget authorization')
            return None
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
        if job_key == 'frame_generation':
            # A previously published ready row predates this guard. Check the
            # whole plan before registering its first media lane. Existing
            # lanes recover their purchased work using exact stored inputs.
            lanes = await self.client.select_rows(
                'morpheuswire_production_frame_lanes',
                filters={'run_id': 'eq.' + row['run_id']}, columns='run_id')
            if not lanes:
                evidence = await self.coverage_capacity(project_id=project_id, user_id=user_id, row=row)
                if evidence and evidence['blocked']:
                    raise ProductionRunError('; '.join(issue['message'] for issue in evidence['issues']))
        if job_key == 'video_generation':
            slots = await self.client.select_rows('morpheuswire_production_frame_slots',
                filters={'run_id': 'eq.' + row['run_id']}, columns='accepted_take_id')
            if not slots or any(not slot.get('accepted_take_id') for slot in slots):
                raise ProductionRunError('Accept every required frame before approving video production')
            # The clip-stage approval includes its metered source-owner
            # planning/performance calls. The runtime persists their clip lane
            # before it can dispatch any renderer.
        return {'mode': 'ms.director', 'run_id': row['run_id'], 'context_reference': row['context_reference'],
                'context_version': row['version'], 'operation': JOBS[job_key]}

    async def coverage_capacity(self, *, project_id: str, user_id: str, row: dict) -> dict | None:
        from pipeline.directing.coverage_capacity import frozen_coverage_capacity
        snapshot = await self.budget.snapshot(project_id=project_id, user_id=user_id, run_id=row['run_id'])

        async def read(reference, role):
            type_name = {'catalog': 'EntityCatalog', 'intent': 'CoveragePlan'}.get(role)
            return await self._json(project_id, user_id, reference, role, type_name)

        return await frozen_coverage_capacity(read, {**row['context'], 'plan': snapshot['plan']})

    async def publish_review(self, *, project_id: str, user_id: str, run_id: str, review_id: str,
                             stage: str, target_id: str, revision_stamp: dict, candidate_reference: dict,
                             job_id: str, fence_token: str, fence_version: int) -> dict:
        await self.get(project_id=project_id, user_id=user_id, run_id=run_id)
        candidate = await self._json(project_id, user_id, candidate_reference, 'manifest')
        if (candidate.get('format') != 'ms.director_review/v1' or candidate.get('stage') != stage
                or candidate.get('target_id') != target_id or candidate.get('revision_stamp') != revision_stamp):
            raise ProductionRunError('Review candidate does not bind this exact target/revision')
        return await self.client.rpc('morpheuswire_publish_production_review', {
            'p_run_id': str(UUID(run_id)), 'p_owner_user_id': str(UUID(user_id)), 'p_review_id': str(UUID(review_id)),
            'p_stage': stage, 'p_target_id': target_id, 'p_revision_stamp': revision_stamp,
            'p_candidate_reference': candidate_reference, 'p_job_id': str(UUID(job_id)),
            'p_fence_token': str(UUID(fence_token)), 'p_fence_version': fence_version})

    async def reviews(self, *, project_id: str, user_id: str, run_id: str) -> list[dict]:
        await self.get(project_id=project_id, user_id=user_id, run_id=run_id)
        return await self.client.select_rows('morpheuswire_production_reviews', filters={
            'run_id': 'eq.' + str(UUID(run_id)), 'order': 'created_at.asc'})

    async def look_review(self, *, project_id: str, user_id: str, row: dict, context: dict) -> dict:
        """Re-read every exact visual artifact for display and again for approval."""
        candidate = await self._json(project_id, user_id, row['candidate_reference'], 'manifest')
        if (candidate.get('format') != 'ms.director_review/v1' or candidate.get('stage') != 'look'
                or candidate.get('target_id') != row['target_id'] or candidate.get('revision_stamp') != row['revision_stamp']):
            raise ProductionRunError('Visual review identity differs from its immutable candidate')
        stamp = row['revision_stamp']
        bible = await self._json(project_id, user_id, candidate['visual_bible_reference'], 'look', 'VisualBible')
        if bible['bible_id'] != row['target_id'] or bible['look_revision'] != stamp['look_revision']:
            raise ProductionRunError('Visual bible does not match this exact target and look revision')
        artifacts = {}
        async def image(reference_id: str, reference: dict | None = None):
            artifact, content = await self.cloud.read(project_id=project_id, user_id=user_id,
                artifact_id=reference_id, maximum_bytes=MAX_JSON_BYTES)
            if not artifact.media_type.startswith('image/') or (reference is not None and artifact.reference() != reference):
                raise ProductionRunError('Visual reference differs from its exact image identity')
            import asyncio
            from io import BytesIO

            from PIL import Image
            def dimensions():
                with Image.open(BytesIO(content)) as opened:
                    size = opened.size
                    opened.verify()
                    return size
            size = await asyncio.to_thread(dimensions)
            artifacts[reference_id] = artifact
            return size
        for identity in bible['reference_artifact_ids']:
            await image(identity)
        catalog = None
        if candidate.get('catalog_reference') is not None:
            catalog = await self._json(project_id, user_id, candidate['catalog_reference'], 'catalog', 'EntityCatalog')
            if catalog['project_id'] != project_id or any(catalog[key] != stamp[key]
                    for key in ('catalog_revision', 'story_revision', 'look_revision')):
                raise ProductionRunError('Visual catalog does not match this project and authorized revision')
            for entry in catalog['entries']:
                for variant in entry['variants']:
                    for asset in variant['assets']:
                        if asset['look_revision'] != stamp['look_revision']:
                            raise ProductionRunError('Catalog plate belongs to another look revision')
                        size = await image(asset['artifact']['artifact_id'], asset['artifact'])
                        if size != (asset['width'], asset['height']):
                            raise ProductionRunError('Catalog plate dimensions differ from its actual image')
        component_names = {}
        if candidate.get('catalog_sources_reference') is not None:
            sources = await self._json(project_id, user_id, candidate['catalog_sources_reference'], 'manifest')
            if sources.get('format') != 'storyatom.catalog_sources/v1' or sources.get('revision_stamp') != stamp:
                raise ProductionRunError('Catalog source names are not bound to this authorized revision')
            component_names = sources.get('component_names', {})
            if (not isinstance(component_names, dict) or any(not isinstance(key, str) or not isinstance(value, str)
                    for key, value in component_names.items()) or candidate.get('component_names', {}) != component_names):
                raise ProductionRunError('Catalog component names differ from their exact canonical source')
        elif candidate.get('component_names'):
            raise ProductionRunError('Catalog component names require their exact canonical source artifact')
        async def read(reference, role):
            return await self._json(project_id, user_id, reference, role)
        constraints = await frozen_renderer_constraints(read, context)
        return {'visual_bible': bible, 'catalog': catalog, 'artifacts': artifacts, 'component_names': component_names,
                'look_preflight': await preflight_visual_bible(bible),
                'renderer_capacity': visual_renderer_capacity(bible, constraints)}

    async def review(self, *, project_id: str, user_id: str, run_id: str, review_id: str,
                     revision_stamp: dict, decision: str, reason: str) -> dict:
        run = await self.get(project_id=project_id, user_id=user_id, run_id=run_id)
        if decision not in {'approved', 'rejected'} or not reason.strip():
            raise ProductionRunError('Explicit owner decision and reason are required')
        rows = [row for row in await self.reviews(project_id=project_id, user_id=user_id, run_id=run_id)
                if row['id'] == review_id]
        if not rows:
            raise FileNotFoundError('Review unavailable')
        if run['context'].get('review_policy') == 'automatic_clear' and rows[0]['stage'] in {'frames', 'clips'}:
            raise ProductionRunError('This candidate is machine-managed; the worker owns its decision and continuation')
        if rows[0]['stage'] == 'look' and decision == 'approved':
            budget = await self.budget.snapshot(project_id=project_id, user_id=user_id, run_id=run_id)
            visual = await self.look_review(project_id=project_id, user_id=user_id, row=rows[0],
                context={**run['context'], 'plan': budget['plan']})
            if not visual['look_preflight']['valid']:
                raise ProductionRunError('Request visual changes to repair conflicting look rules before approval')
            if visual['renderer_capacity']['blocked']:
                raise ProductionRunError(' '.join(item['message'] for item in visual['renderer_capacity']['issues']))
            if visual['visual_bible']['unresolved_decisions'] or rows[0]['revision_stamp'] != revision_stamp:
                raise ProductionRunError('Resolve every visual decision at the current look revision before approval')
        return await self.client.rpc('morpheuswire_decide_production_review', {
            'p_run_id': str(UUID(run_id)), 'p_owner_user_id': str(UUID(user_id)), 'p_review_id': str(UUID(review_id)),
            'p_revision_stamp': revision_stamp, 'p_decision': decision, 'p_reason': reason.strip()})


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
    if type(binding.get('force', False)) is not bool:
        raise ProductionRunError('Director regeneration must be an explicit boolean')
    return {**context, 'authorized_revision_stamp': dict(context['revision_stamp']),
        'revision_stamp': budget['revision_stamp'], 'plan': budget['plan'],
        'context_reference': row['context_reference'], 'context_version': row['version'],
        'operation': binding['operation'], 'job_id': job_id, 'fence_token': fence_token,
        'fence_version': version, 'usage_job_id': usage_job_id, 'user_id': user_id,
        'only': only, 'force': binding.get('force', False)}
