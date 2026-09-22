"""Claimed cloud worker for ordered Story Atom direction and take acceptance.

Every resume starts with the current Supabase run and fence. A target advances
only after its exact cloud acceptance transaction; no future prompt batch or
local output directory determines progress.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
from pathlib import Path
from uuid import UUID, uuid5

from persistence.client import SupabaseRequestError
from pipeline.directing.executor_config import (
    agent_route as director_route,
    load_executor_config,
    media_limits,
    tariff,
)
from pipeline.directing.image_compile import MODEL, PROFILE_ID, compile_image_direction
from pipeline.directing.media import ImageSelection, prepare_image_director
from pipeline.directing.observer import (
    PaidObserver,
    preflight_still_observer_capacity,
    preflight_video_observer_capacity,
    prepare_observer,
)
from pipeline.directing.paid import (
    PaidDirectorError,
    PaidImageDirector,
    PaidVideoDirector,
    XaiResponsesTransport,
)
from pipeline.directing.frame_identity import (
    event_ids_from_frame_intent as _event_ids_from_frame_intent,
    normalize_frame_only_targets as _normalize_frame_only_targets,
)
from pipeline.directing.prompts import RELEASE, VIDEO_RELEASE, SEMANTICS_RELEASE, DirectorInputError
from pipeline.production.retry_policy import MAX_ATTEMPTS
from pipeline.directing.video_compile import (
    compile_video_direction,
    preflight_video_renderer,
    video_renderer_capacity,
)
from pipeline.directing.video_media import prepare_video_director
from pipeline.directing.video_routes import (
    VideoProfileError,
    measured_video_timing,
    video_operation_options,
)
from pipeline.directing.video_samples import derive_video_samples
from pipeline.production.board import ProductionBoard, canonical, digest
from pipeline.production.clips import ClipAcceptance
from pipeline.production.runs import ProductionRuns, load_claimed_run
from pipeline.production.visual_board import build_visual_board
from pipeline.storyatom.contracts import contract_call


def _clip_predecessor_inputs(intent, accepted, selected_frame_ids):
    """Attach a declared preceding still without making it a current clip anchor."""
    order = list(accepted)
    position = order.index(intent['opening_frame_id'])
    previous_id = order[position-1] if position else None
    current_artifacts = {accepted[key]['acceptance']['record']['artifact']['artifact_id'] for key in selected_frame_ids}
    result = []
    for reference in intent['base_design']['references']:
        if reference['role'] != 'previous_frame' or reference['artifact_id'] in current_artifacts:
            continue
        artifact = accepted[previous_id]['acceptance']['record']['artifact'] if previous_id else None
        if artifact is None or reference['artifact_id'] != artifact['artifact_id']:
            raise DirectorInputError('Clip continuity reference is not its exact preceding accepted frame')
        result.append(ImageSelection(artifact, (previous_id,), ('previous_frame',)))
    return result


def _merge_image_selections(selections):
    """One byte-identical attachment can ground several accepted frame slots."""
    merged = {}
    for selection in selections:
        key = selection.reference['artifact_id']
        existing = merged.get(key)
        if existing is None:
            merged[key] = selection
            continue
        if existing.reference != selection.reference:
            raise DirectorInputError('One selected artifact identity maps to different cloud bytes')
        merged[key] = ImageSelection(existing.reference,
            tuple(dict.fromkeys((*existing.source_ids, *selection.source_ids))),
            tuple(dict.fromkeys((*existing.allowed_reference_roles, *selection.allowed_reference_roles))))
    return list(merged.values())


def _clip_anchor_selections(intent: dict, accepted: dict) -> list[ImageSelection]:
    """Select only authored clip anchors; every other accepted frame stays in Chronicle lineage."""
    required = list(dict.fromkeys([*intent['required_frame_ids'], *intent.get('eligible_frame_ids', [])]))
    for frame_id in required:
        if frame_id not in accepted:
            raise DirectorInputError('Video needs the accepted authored frame: ' + frame_id)
    artifact_to_frame = {
        slot['acceptance']['record']['artifact']['artifact_id']: frame_id
        for frame_id, slot in accepted.items()
    }
    roles = {}
    opening = intent.get('opening_frame_id')
    if opening:
        if opening not in accepted:
            raise DirectorInputError('Video needs the accepted authored frame: ' + opening)
        roles.setdefault(opening, []).append('opening_anchor')
    deliberate_roles = {'opening_anchor', 'closing_anchor', 'action_beat', 'montage_cut'}
    for binding in intent.get('base_design', {}).get('references', []):
        role = binding.get('role')
        if role not in deliberate_roles:
            continue
        frame_id = artifact_to_frame.get(binding.get('artifact_id'))
        if frame_id is None or frame_id not in required:
            raise DirectorInputError('Clip anchor is not an accepted authored frame')
        if role not in roles.setdefault(frame_id, []):
            roles[frame_id].append(role)
    return [ImageSelection(accepted[frame_id]['acceptance']['record']['artifact'], (frame_id,), tuple(anchor_roles))
            for frame_id, anchor_roles in roles.items()]


def _clip_transported_evidence(selections, observation_refs, observations, prior_ids, *,
                               retain_artifact_ids=()):
    """Send observations only for images this request actually attaches.

    Chronicle lineage still names every accepted frame. Video preparation
    rejects an observation whose pixels were not attached, so unattached
    chronicle frames stay in the board record and stay out of this evidence.
    An accepted predecessor clip is retained: its temporal sample is attached
    separately from the still selections.
    """
    retained = {row.reference['artifact_id'] for row in selections} | set(retain_artifact_ids)
    paired = [(reference, observation) for reference, observation in zip(
        observation_refs, observations, strict=True) if observation.get('artifact_id') in retained]
    return ([row[0] for row in paired], [row[1] for row in paired],
            [item for item in prior_ids if item in retained])


def _clip_board_selection(storyboard: dict) -> ImageSelection:
    """Attach the derived Chronicle board; video preparation requires its pixels."""
    board = storyboard.get('board') if isinstance(storyboard, dict) else None
    panels = tuple(storyboard.get('panel_order') or ()) if isinstance(storyboard, dict) else ()
    if (not isinstance(board, dict) or not board.get('artifact_id') or not panels
            or len(set(panels)) != len(panels)):
        raise DirectorInputError('Clip Chronicle is missing its derived board image')
    return ImageSelection(
        {key: board[key] for key in ('artifact_id', 'sha256', 'media_type', 'durable_uri')},
        panels, ())


_RESERVATION_RULES = (
    'production_target_attempt_limit',
    'production_run_purpose_limit',
    'production_spending_limit',
    'production_attempt_or_duration_limit',
    'production_repair_allowance_reserved',
    'production_attempt_purpose_invalid',
    'production_observer_commitment_required',
    'production_rewrite_evidence_conflict',
    'production_rewrite_identity_conflict',
    'production_rewrite_settled_predecessor_required',
    'production_rewrite_unpurchased_take_required',
    'production_rewrite_input_hash',
    'production_rewrite_claim_required',
    'production_rewrite_policy_required',
)


def live_emit_clip_attempt_id(predecessor_id: str, instruction_sha256: str) -> str:
    """One successor id for a settled clip reply under a changed emit contract."""
    return str(uuid5(UUID(predecessor_id), 'live-emit-repair/v1:' + instruction_sha256))


def settled_frame_director_contract_failure(paid: dict) -> bool:
    """True when a delivered frame direction failed contract validation.

    In-flight and provider-failed attempts stay on keep-recorded restore.
    Only a settled delivered reply may be superseded by a new attempt.
    """
    if paid.get('status') != 'needs_input':
        return False
    attempt = paid.get('attempt') or {}
    if attempt.get('status') != 'complete' or attempt.get('outcome') != 'delivered':
        return False
    classification = paid.get('runtime_classification') or {}
    return (
        paid.get('repair_classification') == 'contract_repair'
        or classification.get('class') == 'contract_validation'
        or classification.get('repairability') == 'contract_repair_required'
    )


def reservation_rule(exc: BaseException) -> str | None:
    """Return the money-safety rule named by a reservation failure, if any."""
    text = str(exc)
    for code in _RESERVATION_RULES:
        if code in text:
            return code
    return None


class DirectorRuntime:
    def __init__(self, persistence, *, context: dict, config: dict, project_dir: Path, reasoning_transport,
                 image_execution, video_execution):
        self.client, self.context, self.config, self.project_dir = persistence, context, config, project_dir
        self.runs = ProductionRuns(persistence)
        self.cloud = self.runs.cloud
        self.limits = media_limits(config)
        self.board = ProductionBoard(persistence, limits=self.limits.images)
        self.clips = ClipAcceptance(persistence, limits=self.limits)
        self.directors = {
            'frames': PaidImageDirector(persistence, transport=reasoning_transport, limits=self.limits.images),
            'clips': PaidVideoDirector(persistence, transport=reasoning_transport, limits=self.limits)}
        self.observer = PaidObserver(persistence, transport=reasoning_transport, limits=self.limits)
        from pipeline.production.machine_reviews import MachineTakeReviews
        self.machine_reviews = MachineTakeReviews(persistence, limits=self.limits)
        self.renderers = {'frames': image_execution, 'clips': video_execution}
        self.identity = {key: context[key] for key in ('project_id', 'user_id', 'run_id')}
        self.fence = {key: context[key] for key in ('job_id', 'fence_token', 'fence_version')}
        self.repair = None
        self.replacement_attempt_ids = set()

    def id(self, target: str, purpose: str, revision: dict) -> str:
        return str(uuid5(UUID(self.context['run_id']), digest({'target': target, 'purpose': purpose, 'revision': revision,
            'repair_review_id': self.repair['id'] if self.repair else None})))

    def result(self, status: str, *, stage: str, completed: int = 0, total: int = 0, **details) -> dict:
        return {'format': 'ms.director_runtime_result/v1', 'status': status, 'stage': stage,
            'run_id': self.context['run_id'], 'completed': completed, 'total': total, **details}

    async def read(self, reference: dict, role: str) -> dict:
        return await self.runs._json(self.identity['project_id'], self.identity['user_id'], reference, role)

    async def put(self, value: dict, role: str = 'manifest') -> dict:
        artifact = await self.cloud.put(project_id=self.identity['project_id'], user_id=self.identity['user_id'],
            content=canonical(value), media_type='application/json', role=role)
        return artifact.reference()

    async def _attempt_exists(self, attempt_id: str) -> bool:
        rows = await self.client.select_rows('morpheuswire_production_attempts', filters={
            'id': 'eq.' + attempt_id, 'run_id': 'eq.' + self.context['run_id'], 'limit': '1'})
        return bool(rows)

    async def _attempt_is_reserved(self, attempt_id: str) -> bool:
        """A reservation is still capable of its first POST; existence is not spend."""
        rows = await self.client.select_rows('morpheuswire_production_attempts', filters={
            'id': 'eq.' + attempt_id, 'run_id': 'eq.' + self.context['run_id'], 'limit': '1'},
            columns='id,run_id,status,provider_request_id')
        statuses = {'reserved', 'submitting', 'submitted', 'reconcile_required', 'complete', 'canceled'}
        if (len(rows) != 1 or rows[0].get('id') != attempt_id
                or rows[0].get('run_id') != self.context['run_id']
                or rows[0].get('status') not in statuses):
            raise DirectorInputError('Existing attempt lacks its exact durable submission state')
        row = rows[0]
        if row['status'] == 'reserved' and row.get('provider_request_id') is not None:
            raise DirectorInputError('Reserved attempt contradicts its durable provider identity')
        return row['status'] == 'reserved'

    async def _stored_request(self, attempt_id: str, *, category: str, target_id: str) -> dict:
        rows = await self.client.select_rows('morpheuswire_production_attempts', filters={
            'id': 'eq.' + attempt_id, 'run_id': 'eq.' + self.context['run_id'], 'limit': '1'})
        if (len(rows) != 1 or rows[0].get('id') != attempt_id or rows[0].get('run_id') != self.context['run_id']
                or rows[0].get('category') != category or rows[0].get('target_id') != target_id):
            raise DirectorInputError('Historical request differs from the exact attempt/run/target')
        request = await self.read(rows[0]['input_manifest'], 'manifest')
        if not request.get('request_digest') or request.get('request_digest') != rows[0].get('request_digest'):
            raise DirectorInputError('Historical request differs from its immutable reservation')
        return request

    async def _restore_clip_director_input(self, attempt_id: str, target_id: str):
        request = await self._stored_request(attempt_id, category='agent', target_id=target_id + ':director')
        return await self.directors['clips'].restore_input(
            project_id=self.identity['project_id'], user_id=self.identity['user_id'],
            input_reference=request['input_reference'])

    async def _restore_frame_director_input(self, attempt_id: str, target_id: str):
        request = await self._stored_request(attempt_id, category='agent', target_id=target_id + ':director')
        return await self.directors['frames'].restore_input(
            project_id=self.identity['project_id'], user_id=self.identity['user_id'],
            input_reference=request['input_reference'])

    async def attempt_id(self, target: str, purpose: str, revision: dict) -> str:
        """Resume the authorized request lineage from durable records.

        Each replacement is derived from its immutable canceled predecessor.
        Concurrent/replacement workers select the same next ID; submitted,
        uncertain, failed or ordinary canceled attempts require an explicit
        replacement authorization. Later settlement never rewrites that choice.
        The current cloud claim still authorizes every reservation/submission.
        """
        original = candidate = self.id(target, purpose, revision)
        seen = set()
        for _ in range(128):
            if candidate in seen:
                raise DirectorInputError('Replacement authorization contains a cycle')
            seen.add(candidate)
            rows = await self.client.select_rows('morpheuswire_production_attempts', filters={
                'id': 'eq.' + candidate, 'run_id': 'eq.' + self.context['run_id'], 'limit': '1'})
            if not rows:
                if len(seen) > MAX_ATTEMPTS:
                    raise DirectorInputError(
                        'Canonical retry policy exhausted for this media target')
                return candidate
            row = rows[0]
            if row.get('category') == 'agent':
                from pipeline.production.replacements import ReasoningReplacements
                replacement = await ReasoningReplacements(self.client).for_original(
                    **self.identity, attempt_id=candidate)
                if replacement:
                    if replacement['revision_stamp'] != revision or replacement['original_attempt_id'] != candidate:
                        raise DirectorInputError('Replacement authorization differs from the exact paid request revision')
                    candidate = str(UUID(replacement['replacement_attempt_id']))
                    if not hasattr(self, 'replacement_attempt_ids'):
                        self.replacement_attempt_ids = set()
                    self.replacement_attempt_ids.add(candidate)
                    continue
            stopped = row.get('stopped_before_submission') or {}
            if (row.get('status') != 'canceled' or stopped.get('format') != 'ms.owner_stop_before_submission/v1'
                    or stopped.get('reason') != 'owner_stop'):
                return candidate
            if (row.get('cancel_requested') is not True
                    or any(row.get(key) is not None for key in ('provider_request_id', 'receipt', 'response_manifest',
                                                                'terminal_receipt', 'job_id', 'fence_token'))
                    or type(stopped.get('fence_version')) is not int or stopped['fence_version'] < 1
                    or not stopped.get('stopped_at')):
                raise DirectorInputError('Stopped attempt lacks exact durable proof that submission never began')
            try:
                UUID(stopped['job_id'])
                UUID(stopped['fence_token'])
            except (KeyError, TypeError, ValueError, AttributeError) as exc:
                raise DirectorInputError('Stopped attempt lacks the original authenticated worker fence') from exc
            replacement_lineage = candidate in getattr(self, 'replacement_attempt_ids', set())
            candidate = str(uuid5(UUID(original), 'resume-after-owner-stop:' + candidate))
            if replacement_lineage:
                self.replacement_attempt_ids.add(candidate)
        raise DirectorInputError('Too many pre-submission Stop records; inspect this logical request before resuming')

    def reasoning_reservation_options(self, attempt_id: str, *, purpose: str = 'normal') -> dict:
        if attempt_id in getattr(self, 'replacement_attempt_ids', set()):
            return {'repair': True, 'purpose': 'contract_repair'}
        if self.context.get('director_contract_version') and self.repair and purpose == 'normal':
            purpose = self.repair['purpose']
        return {'repair': bool(self.repair), 'purpose': purpose}

    async def _ensure_observer_affordability(self, **identities) -> dict:
        from pipeline.production.observer_affordability import (
            ensure_observer_affordability,
        )

        return await ensure_observer_affordability(self, **identities)

    async def _pending(self, paid: dict, stage: str, target: str, completed: int, total: int) -> dict:
        reason = paid['status']
        status = 'awaiting_provider' if reason in {'awaiting_same_response', 'awaiting_terminal_status',
            'awaiting_same_artifact', 'submission_already_started', 'awaiting_wallet_settlement'} else 'needs_input'
        cause = {key: paid[key] for key in ('source_error', 'runtime_classification', 'reason_code',
            'upstream_code', 'field_path', 'requires_user_input', 'repair_classification') if key in paid}
        from pipeline.production.repair_policy import execution_repair_classification
        classification = execution_repair_classification(paid)
        if classification:
            cause['repair_classification'] = classification
        reference = await self.put({'format': 'ms.director_pending/v1', 'target_id': target, **cause,
            'reason': reason, 'attempt_id': paid.get('attempt', {}).get('id'),
            'provider_reason': paid.get('reason'),
            'output_reference': paid.get('output_reference'), 'diagnostic_reference': paid.get('diagnostic_reference')})
        return self.result(status, stage=stage, target_id=target, completed=completed, total=total,
            diagnostic_reference=reference, reason=paid.get('reason', reason), **cause,
            next_check_at=paid.get('next_check_at'))

    async def _review(self, stage: str, state: dict) -> dict | None:
        self.repair = None
        # A later retake review supersedes a rejected candidate only for this
        # exact target/revision. Earlier paid artifacts stay in cloud history.
        reviews = await self.runs.reviews(**self.identity)
        for row in reversed(reviews):
            if row['stage'] != stage or row['revision_stamp'] != state['revision_stamp']:
                continue
            if self.context.get('only') is not None and row['target_id'] not in self.context['only']:
                continue
            slot = next((slot for slot in state['slots'] if slot[stage[:-1] + '_id'] == row['target_id']), None)
            if slot is None or slot.get('accepted_take_id'):
                continue
            candidate = await self.read(row['candidate_reference'], 'manifest')
            if (candidate.get('format') != 'ms.director_review/v1' or candidate.get('stage') != stage
                    or candidate.get('target_id') != row['target_id'] or candidate.get('revision_stamp') != row['revision_stamp']):
                raise DirectorInputError('Owner review candidate identity changed')
            if row['decision'] == 'rejected':
                from pipeline.production.repair_policy import repair_authorization
                auth = repair_authorization(plan=self.context['plan'], purpose='semantic_replan')
                if not auth.allowed:
                    return self.result('needs_input', stage=stage, target_id=row['target_id'], review_id=row['id'],
                        completed=sum(bool(slot.get('accepted_take_id')) for slot in state['slots']),
                        total=len(state['slots']), reason=auth.reason_code)
                self.repair = {**row, 'candidate': candidate, 'purpose': 'semantic_replan'}
                return None
            if row['decision'] == 'pending' and stage == 'frames':
                acceptance = dict(candidate['acceptance'])
                if set(acceptance) & (set(self.identity) | set(self.fence)
                        | {'review_mode', 'review_reason', 'machine_verdict_reference'}):
                    raise DirectorInputError('Stored candidate cannot set identity, fence or review authority')
                # Repair #801 resume mints: commit provenance must cite the settled
                # observer attempt artifact, not a validate-only unwrap put.
                observer_attempt_id = acceptance.get('observer_attempt_id')
                observation_reference = acceptance.get('observation_reference') or {}
                if observer_attempt_id and isinstance(observation_reference, dict):
                    rows = await self.client.select_rows('morpheuswire_production_attempts', filters={
                        'id': 'eq.' + str(observer_attempt_id),
                        'run_id': 'eq.' + self.context['run_id'], 'limit': '1'})
                    settled = rows[0] if rows else None
                    settled_artifact_id = settled.get('artifact_id') if settled else None
                    if (settled and settled.get('status') == 'complete' and settled_artifact_id
                            and observation_reference.get('artifact_id') != settled_artifact_id):
                        artifact, _ = await self.cloud.read(
                            project_id=self.identity['project_id'], user_id=self.identity['user_id'],
                            artifact_id=settled_artifact_id,
                            maximum_bytes=self.limits.images.max_total_bytes)
                        acceptance['observation_reference'] = artifact.reference()
                await self.board.commit(**self.identity, **self.fence, **acceptance,
                    review_mode='automatic',
                    review_reason='Paid frame take committed sequentially under the authorized automatic production policy.')
                self.repair = None
                return None
            if (row['decision'] == 'pending' and stage == 'clips'
                    and self.context.get('review_policy') == 'automatic_clear'):
                return await self._machine_take_review(stage, row, candidate, state)
            if row['decision'] != 'approved':
                return self.result('pending_review' if row['decision'] == 'pending' else 'needs_input', stage=stage,
                    target_id=row['target_id'], review_id=row['id'],
                    completed=sum(bool(slot.get('accepted_take_id')) for slot in state['slots']), total=len(state['slots']))
            if row.get('reviewer_user_id') != self.identity['user_id']:
                raise DirectorInputError('Take approval requires the actual authenticated owner')
            acceptance = dict(candidate['acceptance'])
            if set(acceptance) & (set(self.identity) | set(self.fence) | {'review_mode', 'review_reason'}):
                raise DirectorInputError('Stored candidate cannot set identity, fence or human approval')
            service = self.board if stage == 'frames' else self.clips
            await service.commit(**self.identity, **self.fence, **acceptance,
                review_mode='human', review_reason=row['reason'])
            return None
        return None

    async def _machine_take_review(self, stage: str, row: dict, candidate: dict, state: dict) -> dict | None:
        """Consume saved clip evidence without rerendering."""
        from pipeline.directing.clip_candidate_lineage import recover
        row, candidate = await recover(self, row, candidate)
        evidence = await self.read(candidate['acceptance']['observation_evidence_reference'], 'manifest')
        if not evidence.get('av_observation'):
            upgraded = await self._complete_clip_observation(row, candidate, evidence, state)
            if 'status' in upgraded:
                return upgraded
            row, candidate = upgraded['row'], upgraded['candidate']
        acceptance = dict(candidate['acceptance'])
        if set(acceptance) & (set(self.identity) | set(self.fence)
                | {'review_mode', 'review_reason', 'machine_verdict_reference'}):
            raise DirectorInputError('Stored candidate cannot set identity, fence or review authority')
        verdict = await self.machine_reviews.clip(**self.identity, **self.fence,
            candidate_reference=row['candidate_reference'])
        value = verdict['verdict']
        if value['decision'] == 'accept':
            await self.clips.commit(**self.identity, **self.fence, **acceptance,
                review_mode='automatic', review_reason=value['reason'],
                machine_verdict_reference=verdict['verdict_reference'])
            self.repair = None
            return None
        if value['decision'] == 'blocked':
            diagnostic = await self.put({'format': 'ms.machine_take_blocked/v1',
                'stage': stage, 'target_id': row['target_id'], 'actor': 'machine',
                'reason': value['reason'], 'verdict_reference': verdict['verdict_reference']})
            return self.result('needs_input', stage=stage, target_id=row['target_id'],
                completed=sum(bool(slot.get('accepted_take_id')) for slot in state['slots']), total=len(state['slots']),
                diagnostic_reference=diagnostic, reason=value['reason'])
        from pipeline.production.repair_policy import repair_authorization
        repair_purpose = 'semantic_replan' if self.context.get('director_contract_version') else 'contract_repair'
        auth = repair_authorization(plan=self.context['plan'], purpose=repair_purpose)
        if not auth.allowed:
            diagnostic = await self.put({'format': 'ms.machine_take_blocked/v1',
                'stage': stage, 'target_id': row['target_id'], 'actor': 'machine',
                'reason': value['reason'], 'verdict_reference': verdict['verdict_reference']})
            return self.result('needs_input', stage=stage, target_id=row['target_id'],
                completed=sum(bool(slot.get('accepted_take_id')) for slot in state['slots']),
                total=len(state['slots']), diagnostic_reference=diagnostic, reason=auth.reason_code)
        self.repair = {'id': verdict['id'], 'actor': 'machine', 'candidate': candidate,
            'target_id': row['target_id'], 'reason': value['reason'],
            'verdict_reference': verdict['verdict_reference'], 'purpose': repair_purpose,
            'repair_classification': 'semantic_replan',
            'repair_verdict_id': verdict['id']}
        return None

    async def _complete_clip_observation(self, row, candidate, evidence, state):
        """Add a separately paid observation; preserve original video and request manifests."""
        from pipeline.production.autonomous_av import observe_clip
        target = candidate['target_id']
        completed = sum(bool(slot.get('accepted_take_id')) for slot in state['slots'])
        acceptance = dict(candidate['acceptance'])
        av = await observe_clip(self, artifact_reference=candidate['artifact_reference'],
            input_reference=acceptance['input_reference'], request_reference=acceptance['request_reference'])
        if av['status'] != 'ready':
            return await self._pending(av, 'clips', target, completed, len(state['slots']))
        reference = await self.put({**evidence, 'av_observation': av})
        observer_id = str(uuid5(UUID(self.identity['run_id']), 'complete-av-observer:'+row['candidate_reference']['artifact_id']))
        if not await self._attempt_exists(observer_id):
            prepared = await prepare_observer(cloud=self.cloud, project_id=self.identity['project_id'],
                user_id=self.identity['user_id'], director_input_reference=acceptance['input_reference'],
                artifact_reference=candidate['artifact_reference'], observation_id='observation_'+observer_id,
                limits=self.limits, observation_evidence_reference=reference)
            await self.observer.reserve(**self.identity, attempt_id=observer_id,
                input_reference=await self.put(prepared.record()), route=director_route(self.config),
                usage_job_id=self.context['usage_job_id'], repair=False, purpose='normal')
        result = await self.observer.execute(**self.identity, **self.fence, attempt_id=observer_id)
        if result['status'] != 'observation_ready':
            return await self._pending(result, 'clips', target, completed, len(state['slots']))
        acceptance.update(observer_attempt_id=observer_id, observation_reference=result['output_reference'],
            observation_evidence_reference=reference,
            acceptance_id=str(uuid5(UUID(acceptance['acceptance_id']), 'full-av-evidence')))
        upgraded = {**candidate, 'acceptance': acceptance, 'observation_reference': result['output_reference']}
        candidate_ref = await self.put(upgraded)
        review_id = str(uuid5(UUID(row['id']), 'full-av-evidence'))
        await self.runs.publish_review(**self.identity, **self.fence, review_id=review_id, stage='clips',
            target_id=target, revision_stamp=candidate['revision_stamp'], candidate_reference=candidate_ref)
        return {'row': {**row, 'id': review_id, 'candidate_reference': candidate_ref}, 'candidate': upgraded}

    async def _catalog_inputs(self, catalog: dict, intent: dict) -> list[ImageSelection]:
        from pipeline.directing.coverage_capacity import catalog_selections
        return catalog_selections(catalog, intent)

    def _image_options(self) -> list[dict]:
        common = {'schema_version': '1.0.0', 'capability_revision': self.config['capability_revision'],
            'provider_id': 'replicate', 'model_id': MODEL, 'max_input_images': 14,
            'supports_temporal_anchors': False, 'first_frame_conditioning': False,
            'min_output_duration_ms': 0, 'max_output_duration_ms': 0,
            'allowed_resolutions': ['provider_default'], 'allowed_aspect_ratios': ['16:9'], 'audio_behavior': 'none',
            'idempotency': 'unknown', 'reconciliation': 'request_id', 'tariff_revision': self.config['tariff_revision'],
            'canary_status': 'passed', 'evidence_url': 'https://replicate.com/google/nano-banana-2-lite/api/schema',
            'checked_at': self.config['recorded_at']}
        return [{'capability': {**common, 'operation': operation}, 'request_profile_id': PROFILE_ID,
                 'enabled': True, 'eligibility': 'eligible', 'exclusion_reasons': []}
                for operation in ('generate', 'edit', 'reuse')]

    async def _prepare_target(self, stage: str, intent: dict, state: dict, slot_index: int):
        revision = state['revision_stamp']
        refs = self.context['refs']
        catalog = await self.read(refs['catalog'], 'catalog')
        look_ref = refs['looks'][intent['scene_id']]
        look = await self.read(look_ref, 'look')
        catalog_selected = await self._catalog_inputs(catalog, intent)
        # Original candidates remain available to the renderer; the director
        # inspects their catalog representations instead of duplicate pixels.
        selected = list(catalog_selected) if stage == 'frames' else []
        observations, observation_refs, sample_refs, board_refs = [], [], [], []
        boards = {}
        continuity = {'previous_clip_artifact_id': None, 'previous_observation_id': None}
        prior_ids = []
        if slot_index:
            previous = state['slots'][slot_index-1]
            if not previous.get('accepted_take_id') or not previous.get('acceptance'):
                raise DirectorInputError('The immediately preceding authored take is not accepted')
            record = previous['acceptance']['record']
            observation = await self.read(record['observation'], 'observation')
            observations.append(observation)
            observation_refs.append(record['observation'])
            prior_ids.append(record['artifact']['artifact_id'])
            if self.context.get('director_contract_version'):
                from pipeline.directing.observed_state import validate_observation
                await validate_observation(observation, require_state=True)
                continuity['accepted_predecessor_state'] = {'artifact': record['artifact'],
                    'observation_reference': record['observation'], 'state': observation['observed_state']}
            if stage == 'frames':
                selected.append(ImageSelection(record['artifact'], (previous['frame_id'],), ('previous_frame',)))
            else:
                sample_refs.append(record['observation_evidence'])
                continuity = {**continuity, 'previous_clip_artifact_id': record['artifact']['artifact_id'],
                              'previous_observation_id': observation['observation_id']}
        if stage == 'frames':
            from pipeline.directing.rolling_frame_board import (
                prepare_rolling_frame_board,
            )
            rolling = await prepare_rolling_frame_board(self, intent, state, slot_index)
            selected.extend(rolling['selections'])
            observations.extend(rolling['observations'])
            observation_refs.extend(rolling['observation_references'])
            prior_ids.extend(rolling['prior_accepted_artifact_ids'])
            boards = {'rolling_scene': rolling['scene_storyboard'],
                'context_reference': rolling['context_reference']}
        if stage == 'clips':
            frame_state = await self.board.snapshot(**self.identity)
            if frame_state['revision_stamp'] != revision:
                raise DirectorInputError('Frame acceptance board changed during video preparation')
            if self.context.get('review_policy') == 'automatic_clear':
                budget = await self.runs.budget.snapshot(**self.identity)
                if budget['revision_stamp'] != revision:
                    raise DirectorInputError('Timing budget changed during video preparation')
                from pipeline.production.spend_envelope import remaining_clip_timing_budget
                continuity['remaining_timing_budget'] = remaining_clip_timing_budget(
                    plan=budget['plan'], counters=budget['counters'], slots=state['slots'])
            accepted = {slot['frame_id']: slot for slot in frame_state['slots']
                if slot.get('acceptance') and slot.get('accepted_take_id') == slot['acceptance'].get('id')}
            # Validate the complete authored candidate set, but transport only
            # deliberate anchors. Older/other frames remain exact Chronicle
            # panel lineage rather than repeated full-resolution attachments.
            frames = list(dict.fromkeys([*intent['required_frame_ids'], *intent.get('eligible_frame_ids', [])]))
            anchors = _clip_anchor_selections(intent, accepted)
            selected.extend(anchors)
            selected.extend(_clip_predecessor_inputs(intent, accepted, frames))
            if self.context.get('director_contract_version'):
                from pipeline.directing.rolling_frame_board import prepare_rolling_frame_board
                rolling = await prepare_rolling_frame_board(self, intent, frame_state, len(frame_state['slots']),
                    completed_frame_sequence=True,
                    direct_image_artifact_ids=[row.reference['artifact_id'] for row in anchors])
                selected.extend(rolling['selections'])
                selected.append(_clip_board_selection(rolling['scene_storyboard']))
                observations.extend(rolling['observations'])
                observation_refs.extend(rolling['observation_references'])
                prior_ids.extend(rolling['prior_accepted_artifact_ids'])
                board_refs.append(rolling['scene_storyboard']['provenance_reference'])
                boards = {'rolling_scene': rolling['scene_storyboard'], 'context_reference': rolling['context_reference']}
            else:
                derived = await build_visual_board(board=self.board, **self.identity, expected_revision=revision,
                    frame_ids=frames, catalog_reference=refs['catalog'], purpose='provider_guidance')
                board_refs.append(derived['provenance'])
                board_ref = {key: derived['board'][key] for key in ('artifact_id', 'sha256', 'media_type', 'durable_uri')}
                selected.append(ImageSelection(board_ref, tuple(frames), ('storyboard',)))
        if self.repair:
            rejected = self.repair['candidate']
            observation = await self.read(rejected['observation_reference'], 'observation')
            observations.append(observation)
            observation_refs.append(rejected['observation_reference'])
            if stage == 'frames':
                selected.append(ImageSelection(rejected['artifact_reference'], (self.repair['target_id'],), ()))
            else:
                sample_refs.append(rejected['acceptance']['observation_evidence_reference'])
            continuity['rejected_take'] = {'artifact': rejected['artifact_reference'], 'accepted': False,
                'observation': observation, 'owner_review_reason': self.repair['reason']}
            if self.repair.get('actor') == 'machine':
                # Model feedback is never labeled as an owner's review action.
                feedback = continuity['rejected_take']
                feedback['machine_review_reason'] = feedback.pop('owner_review_reason')
                feedback['machine_verdict_reference'] = self.repair['verdict_reference']
        selected = _merge_image_selections(selected)
        exact_observations = {}
        for reference, observation in zip(observation_refs, observations, strict=True):
            previous = exact_observations.get(reference['artifact_id'])
            if previous is not None and previous != (reference, observation):
                raise DirectorInputError('One observation identity maps to different rolling context evidence')
            exact_observations[reference['artifact_id']] = (reference, observation)
        observation_refs = [row[0] for row in exact_observations.values()]
        observations = [row[1] for row in exact_observations.values()]
        prior_ids = list(dict.fromkeys(prior_ids))
        if stage == 'clips':
            predecessor_id = continuity.get('previous_clip_artifact_id')
            observation_refs, observations, prior_ids = _clip_transported_evidence(
                selected, observation_refs, observations, prior_ids,
                retain_artifact_ids=(predecessor_id,) if predecessor_id else ())
        target = intent['frame_id' if stage == 'frames' else 'clip_id']
        source, graph = await self.read(refs['source'], 'source'), await self.read(refs['graph'], 'graph')
        from pipeline.storyatom.budget_plan_adapter import story_atom_budget_plan
        from pipeline.directing.observed_state import story_atom_observation
        runtime_context = {'project_id': self.identity['project_id'], 'revision_stamp': revision,
            'context_manifest_id': 'context_' + self.id(target, 'context', revision),
            'scope': intent['scene_id'], 'catalog': catalog, 'look_snapshots': {intent['scene_id']: look},
            'budget_plan': story_atom_budget_plan(self.context['plan']), 'source_reference': refs['source'],
            'graph_reference': refs['graph'], 'source_sha256': source['source_sha256'],
            'prior_accepted_artifact_ids': prior_ids, 'observations': [story_atom_observation(row) for row in observations],
            'board_id': 'board_' + self.context['run_id'], 'capability_id': revision['capability_revision'],
            'budget_snapshot_id': revision['budget_revision'],
            'visual_artifact_ids': [row.reference['artifact_id'] for row in selected]}
        from pipeline.directing.contract_version import version, version_fields, require_same_version
        require_same_version(self.context, intent)
        runtime_context.update(version_fields(self.context))
        if stage == 'clips':
            runtime_context['clip_plan'] = await self.read(refs['clip_plan'], 'intent')
            runtime_context['clip_plan_reference'] = refs['clip_plan']
        projection = (await contract_call({'operation': 'production_target_context', 'context': {'projected_graph': graph,
            'source_text': source['text'], 'source_grid': source['grid'], 'runtime_context': runtime_context, 'intent': intent}}))['result']
        accepted_frames = sum(bool(slot.get('accepted_take_id')) for slot in state.get('slots') or [])
        guidance = dict(self.context.get('production_guidance') or {})
        guidance['accepted_frames'] = accepted_frames
        if guidance.get('desired_frame_count') is None and state.get('slots') is not None:
            # Coverage/Chrono pack is the frame budget when project guidance is unset.
            guidance['desired_frame_count'] = len(state['slots'])
        notes = {'production_guidance': guidance}
        if self.repair and self.repair.get('actor') != 'machine':
            notes['retake_request'] = self.repair['reason']
        task = {'CALL': {'agent_role': 'image_director' if stage == 'frames' else 'video_director',
            'prompt_release': SEMANTICS_RELEASE if version(self.context) else RELEASE if stage == 'frames' else VIDEO_RELEASE,
            **version_fields(self.context), 'execution_mode': 'production',
            'decision_id': 'direction_' + self.id(target, 'decision', revision),
            'reference_binding_ids': ['ref_' + str(index) for index in range(1, len(selected)+1)],
            'context_manifest': projection['context_manifest']},
            'PROJECT': {'project_id': self.identity['project_id'], 'production_run_id': self.context['run_id']},
            'STORY_SLICE': projection['story_slice'], 'CATALOG': {'reference': refs['catalog'], 'snapshot': catalog},
            'LOOK': {'reference': look_ref, 'snapshot': look}, 'CONTINUITY': continuity, 'MEDIA': {}, 'BOARDS': boards,
            'EXECUTION': {'operation_options': self._image_options() if stage == 'frames' else video_operation_options(evidence={
                row['request_profile_id']: {'account_access': True, 'budget_authorized': True, 'transport_canary_passed': True,
                    'capability_revision': self.config['capability_revision'], 'tariff_revision': self.config['tariff_revision'],
                    'schema_sha256': row.get('schema_sha256'),
                    **({'explicit_resolution_authorized': True}
                       if row.get('explicit_resolution_authorized') is True else {})}
                for row in self.config['videos']})},
            'USER_NOTES': notes,
            'TARGET_FRAME' if stage == 'frames' else 'TARGET_CLIP': {'intent': intent, 'intent_sha256': digest(intent), 'pinned_references': None}}
        if version(self.context):
            from pipeline.directing.reference_bindings import scheduler_bindings
            candidates = scheduler_bindings(selected)
            task['CALL']['reference_candidates'] = candidates
            task['CALL']['reference_binding_ids'] = [row['binding_id'] for row in candidates]
            task['CALL']['repair_classification'] = self.repair.get('repair_classification', self.repair['purpose']) if self.repair else None
            task['CALL']['direction_content_contract'] = 'storyatom.director_content/v2'
        task['CALL']['observer_evidence_contract'] = 'closed-artifacts/v1'
        task['CALL']['production_assignment_contract'] = 'ms.production_assignment/v1'
        if stage == 'frames':
            task['CALL']['visual_input_contract'] = 'catalog-originals/v1'
        if stage == 'clips' and not version(self.context):
            from pipeline.directing.renderer_projection import POLICY
            from pipeline.directing.director_renderer_prompt import POLICY as DIRECTOR_PROMPT_POLICY
            task['EXECUTION']['renderer_projection'] = dict(POLICY)
            task['EXECUTION']['director_renderer_prompt'] = dict(DIRECTOR_PROMPT_POLICY)
            task['EXECUTION']['renderer_capacity'] = {**video_renderer_capacity(task),
                'instruction': 'Write the entire provider prompt in selection.visual_guidance within the selected cap. '
                    'The compiler adds no prose. Preserve required meaning; no content may be truncated.'}
        required_ids = [row.reference['artifact_id'] for row in (catalog_selected if stage == 'frames' else selected)]
        if stage == 'frames':
            required_ids = list(dict.fromkeys([*required_ids, *prior_ids]))
        args = {'cloud': self.cloud, 'project_id': self.identity['project_id'], 'user_id': self.identity['user_id'],
            'task': task, 'selections': selected, 'required_visual_artifact_ids': required_ids,
            'observation_references': observation_refs}
        if stage == 'frames':
            return await prepare_image_director(**args, limits=self.limits.images)
        return await prepare_video_director(**args, limits=self.limits, video_sample_references=sample_refs,
            board_provenance_references=board_refs)

    async def _prepare_clip_emit_repair(self, live, *, remint_id, predecessor, pointer, code,
                                        output_reference, instruction_sha256):
        """Attach the rejected pointer to a new clip request. The settled reply stays put."""
        from pipeline.directing.clip_selection_contract import clip_selection_repair_instruction
        from pipeline.directing.video_media import prepare_video_director
        task = json.loads(live.assembled.task_json)
        task['CALL']['decision_id'] = 'direction_' + remint_id
        task['EXECUTION']['compiler_feedback'] = {
            'format': 'ms.director_contract_repair/v1', 'actor': 'machine',
            'previous_attempt_id': predecessor, 'previous_decision_reference': output_reference,
            'instruction_sha256': instruction_sha256, 'upstream_code': code, 'field_path': pointer,
            'instruction': clip_selection_repair_instruction(pointer=pointer, code=code)}
        return await prepare_video_director(
            cloud=self.cloud, project_id=self.identity['project_id'], user_id=self.identity['user_id'],
            task=task, selections=[ImageSelection(row['reference'], tuple(row['source_ids']),
                tuple(row['allowed_reference_roles'])) for row in live.selection_records],
            required_visual_artifact_ids=live.required_visual_artifact_ids, limits=self.limits,
            observation_references=task['CONTINUITY']['observation_artifacts'],
            video_sample_references=live.video_sample_references,
            board_provenance_references=live.board_provenance_references)

    async def _frame_prompt_remint(self, directed, *, restored, target, revision, intent, state, index,
                                    stage: str = 'frames'):
        """Mint one director attempt when live emit bytes differ from a delivered reply.

        Same shape as owner_prompt_remint: a new attempt id from the live
        instruction digest, reserved as contract_repair, with the settled
        attempt left delivered. A later claim resumes that id and does not
        POST the recorded reply again. A second digest suffix is refused.
        Frames and clips share this path. The settled reply is not rewritten.
        """
        if stage not in ('frames', 'clips'):
            return None
        if not settled_frame_director_contract_failure(directed):
            return None
        live = await self._prepare_target(stage, intent, state, index)
        live_sha = getattr(getattr(live, 'assembled', None), 'instruction_sha256', None)
        recorded_sha = getattr(getattr(restored, 'assembled', None), 'instruction_sha256', None)
        if not isinstance(live_sha, str) or len(live_sha) < 16 or live_sha == recorded_sha:
            return None
        suffix = '_prompt_' + live_sha[:16]
        if target.endswith(suffix):
            return None
        predecessor = (directed.get('attempt') or {}).get('id')
        if stage == 'clips':
            pointer = directed.get('field_path')
            code = directed.get('upstream_code')
            output_reference = directed.get('output_reference')
            if (not isinstance(predecessor, str)
                    or not isinstance(pointer, str) or not pointer.startswith('/')
                    or not isinstance(code, str) or not code.isascii() or not code.replace('_', '').isalnum()
                    or not code.isupper()
                    or not isinstance(output_reference, dict) or not output_reference.get('artifact_id')):
                return None
            remint_id = live_emit_clip_attempt_id(predecessor, live_sha)
        else:
            remint_id = await self.attempt_id(target + suffix, 'director', revision)
        director = self.directors[stage]
        if await self._attempt_exists(remint_id):
            request = await self._stored_request(remint_id, category='agent', target_id=target + ':director')
            prepared = await director.restore_input(
                project_id=self.identity['project_id'], user_id=self.identity['user_id'],
                input_reference=request['input_reference'])
            input_ref = request['input_reference']
        else:
            prepared = live
            if stage == 'clips':
                prepared = await self._prepare_clip_emit_repair(
                    live, remint_id=remint_id, predecessor=predecessor, pointer=pointer,
                    code=code, output_reference=output_reference, instruction_sha256=live_sha)
                if getattr(getattr(prepared, 'assembled', None), 'instruction_sha256', None) != live_sha:
                    raise DirectorInputError('Live emit repair changed the instruction digest')
            input_ref = await self.put(prepared.record())
            try:
                if stage == 'clips':
                    from pipeline.production.board import canonical
                    await self.client.rpc('morpheuswire_bind_clip_director_rewrite', {
                        'p_run_id': self.identity['run_id'],
                        'p_owner_user_id': self.identity['user_id'],
                        'p_predecessor_id': predecessor, 'p_attempt_id': remint_id,
                        'p_input_reference': input_ref,
                        'p_input_canonical': canonical(prepared.record()).decode('utf-8'),
                        **{'p_' + key: value for key, value in self.fence.items()},
                    })
                await director.reserve(**self.identity, attempt_id=remint_id, input_reference=input_ref,
                    route=director_route(self.config), usage_job_id=self.context['usage_job_id'],
                    repair=True, purpose='contract_repair')
            except Exception as exc:
                code = reservation_rule(exc)
                if code is None:
                    raise
                return {'directed': {'status': 'needs_input', 'reason': code,
                    'repair_classification': 'contract_repair', 'attempt': directed.get('attempt') or {}},
                    'prepared': prepared, 'input_ref': input_ref, 'attempt_id': remint_id}
        fresh = await director.execute(**self.identity, **self.fence, attempt_id=remint_id)
        return {'directed': fresh, 'prepared': prepared, 'input_ref': input_ref, 'attempt_id': remint_id}

    async def execute_lane(self, stage: str) -> dict:
        service = self.board if stage == 'frames' else self.clips
        refs = self.context['refs']
        state = await service.snapshot(**self.identity)
        if not state.get('lane'):
            if stage == 'frames':
                from pipeline.directing.coverage_capacity import (
                    check_runtime_coverage_capacity,
                )
                await check_runtime_coverage_capacity(self)
            args = {'coverage_reference': refs['coverage']} if stage == 'frames' else {'intent_reference': refs['clip_lane']}
            await service.register(**self.identity, **self.fence, revision_stamp=state['revision_stamp'],
                review_policy=('automatic_clear' if stage == 'frames'
                    or self.context.get('review_policy') == 'automatic_clear' else 'human_every_clip'), **args)
            state = await service.snapshot(**self.identity)
        target_key = 'frame_id' if stage == 'frames' else 'clip_id'
        selected_ids = self.context.get('only')
        if stage == 'frames' and selected_ids is not None:
            # Recovery ledgers identify failed frame work by Story Atom event
            # CIDs (``evt_beat_...`` / ``evt_ids``), while the registered
            # production lane is keyed by authored frame slots (``scene_...``).
            # Translate at this boundary before ``only=`` is checked. Unknown
            # IDs remain untouched and fail closed against the authored lane.
            coverage = await self.read(refs['coverage'], 'intent')
            self.context['only'] = _normalize_frame_only_targets(
                selected_ids, coverage.get('frame_intents'),
            )
            selected_ids = self.context['only']
        if selected_ids is not None and not set(selected_ids).issubset({slot[target_key] for slot in state['slots']}):
            raise DirectorInputError(
                f'Requested {target_key} is absent from the exact authored production lane'
            )
        # forcePhase6 / binding force continues unfinished work; the lane loop
        # already skips accepted takes. Replacement requires an explicit only=
        # that names an accepted slot — not merely prior accepts in the lane.
        if (self.context.get('force') and selected_ids is not None
                and any(slot.get('accepted_take_id') for slot in state['slots']
                        if slot[target_key] in selected_ids)):
            raise DirectorInputError('Replacing an accepted take requires an explicit revised retake authorization')
        pending = await self._review(stage, state)
        if pending:
            return pending
        state = await service.snapshot(**self.identity)
        lane = await self.read(refs['coverage' if stage == 'frames' else 'clip_lane'], 'intent')
        intents = {item['frame_id' if stage == 'frames' else 'clip_id']: item
                   for item in lane['frame_intents' if stage == 'frames' else 'clip_intents']}
        total = len(state['slots'])
        completed = sum(bool(slot.get('accepted_take_id')) for slot in state['slots'])
        # A thin automatic_clear frames lane never dispatches a paid observer,
        # so it must not earmark one: the mandatory-observation hold had no
        # release on the frames commit and drained held_micro_usd and
        # agent_call_cap once per accepted frame. Read the policy from the
        # registered lane, which is the same source the reservation trigger and
        # the commit RPC use, so Python and SQL cannot disagree about the gate.
        thin_observer = stage == 'frames' and (state.get('lane') or {}).get('review_policy') == 'automatic_clear'
        for index, slot in enumerate(state['slots']):
            if slot.get('accepted_take_id'):
                continue
            target = slot['frame_id' if stage == 'frames' else 'clip_id']
            if selected_ids is not None and target not in selected_ids:
                raise DirectorInputError('The next required authored target is outside this authorized retry scope: ' + target)
            revision = state['revision_stamp']
            director_id = await self.attempt_id(target, 'director', revision)
            director_exists = await self._attempt_exists(director_id)
            director_needs_capacity = not director_exists or await self._attempt_is_reserved(director_id)
            if stage == 'frames' and director_needs_capacity:
                from pipeline.directing.visual_capacity import (
                    check_runtime_look_capacity,
                )
                await check_runtime_look_capacity(self)
            prepared = (
                await self._restore_clip_director_input(director_id, target)
                if stage == 'clips' and director_exists
                else await self._restore_frame_director_input(director_id, target)
                if stage == 'frames' and director_exists
                else await self._prepare_target(stage, intents[target], state, index))
            if stage == 'frames':
                if director_needs_capacity:
                    preflight_still_observer_capacity(prepared, limits=self.limits)
            else:
                if director_needs_capacity and self.context.get('director_contract_version') == 'storyatom.director_semantics/v2':
                    from pipeline.directing.duration import preflight_duration_capacity
                    preflight_duration_capacity(prepared)
                # Locked facts cannot be shortened by another paid director
                # call. Refuse impossible renderer floors before reserving it.
                try:
                    preflight_video_renderer(prepared)
                except VideoProfileError as exc:
                    if self.context.get('review_policy') != 'automatic_clear' or director_exists:
                        raise
                    from pipeline.directing.clip_capacity_repair import repair_capacity
                    repaired = await repair_capacity(self, prepared, exc)
                    if repaired['status'] == 'repair_ready':
                        return await self.execute_lane(stage)
                    return repaired
                if (director_needs_capacity
                        and self.context.get('review_policy') != 'automatic_clear'):
                    preflight_video_observer_capacity(prepared, limits=self.limits)
            input_ref = await self.put(prepared.record())
            director = self.directors[stage]
            prospective_media_id = await self.attempt_id(target, 'render', revision)
            observer_id = await self.attempt_id(target, 'observer', revision)
            if director_needs_capacity and not thin_observer:
                await self._ensure_observer_affordability(
                    stage=stage, target=target, revision=revision, director_id=director_id,
                    media_id=prospective_media_id, observer_id=observer_id)
            if not director_exists:
                await director.reserve(**self.identity, attempt_id=director_id, input_reference=input_ref,
                    route=director_route(self.config), usage_job_id=self.context['usage_job_id'],
                    **self.reasoning_reservation_options(director_id))
            directed = await director.execute(**self.identity, **self.fence, attempt_id=director_id)
            if directed['status'] != 'direction_ready' and stage in ('frames', 'clips'):
                # Reliability Contract rule 1: the delivered reply stays. Rule 2:
                # a new prompt may be issued before any render of this target.
                adopted = await self._frame_prompt_remint(
                    directed, restored=prepared, target=target, revision=revision,
                    intent=intents[target], state=state, index=index, stage=stage)
                if adopted is not None:
                    directed = adopted['directed']
                    prepared = adopted['prepared']
                    input_ref = adopted['input_ref']
                    # The unpaid observation stays on the settled clip director.
                    # Video reserve must name that director. Acceptance records
                    # the successor from the delivered reply.
                    if stage != 'clips':
                        director_id = adopted['attempt_id']
            if directed['status'] != 'direction_ready':
                return await self._pending(directed, stage, target, completed, total)
            decision_ref = directed['output_reference']
            decision = await self.read(decision_ref, 'observation')
            repaired_compiled = None
            media_id = prospective_media_id
            media_exists = await self._attempt_exists(media_id) if stage != 'frames' else False
            required_duration_execution = None
            stored_paid_request = None
            if stage == 'clips' and media_exists:
                from pipeline.directing.video_routes import validate_compiled_video_request
                # Load the paid request before repair walk so a thinner compiler
                # cannot bind an earlier decision whose timing differs.
                stored_paid_request = validate_compiled_video_request(await self._stored_request(
                    media_id, category='video', target_id=target))
                required_duration_execution = stored_paid_request.get('duration_execution')
            if stage == 'clips' and self.context.get('review_policy') == 'automatic_clear':
                from pipeline.directing.video_direction_repair import compile_with_repairs
                result = await compile_with_repairs(self, prepared, directed, target=target,
                    revision=revision, route=director_route(self.config),
                    allow_new=not media_exists,
                    required_duration_execution=required_duration_execution)
                if result['status'] == 'pending':
                    return await self._pending(result['directed'], stage, target, completed, total)
                prepared, directed, decision = result['prepared'], result['directed'], result['decision']
                decision_ref = directed['output_reference']
                input_ref = await self.put(prepared.record())
                repaired_compiled = result['compiled']
            direction = decision['result'] if stage == 'frames' else decision['envelope']['result']
            request_ref = None
            if stage == 'frames' and direction['operation'] == 'reuse':
                accepted_ids = {row['acceptance']['record']['artifact']['artifact_id']
                    for row in state['slots'] if row.get('accepted_take_id') and row.get('acceptance')}
                if direction['base_artifact_id'] not in accepted_ids:
                    raise DirectorInputError('Reuse requires an accepted clean frame; rejected feedback is not a reusable take')
                artifact_ref = next(image.artifact.reference() for image in prepared.attachments
                                    if image.artifact.artifact_id == direction['base_artifact_id'])
                media_id = None
            else:
                media_id = prospective_media_id
                media_exists = await self._attempt_exists(media_id)
                if stage == 'clips' and media_exists:
                    if stored_paid_request is None:
                        from pipeline.directing.video_routes import (
                            validate_compiled_video_request,
                        )
                        stored_paid_request = validate_compiled_video_request(await self._stored_request(
                            media_id, category='video', target_id=target))
                    compiled = stored_paid_request
                else:
                    compiled = repaired_compiled or await (compile_image_direction(prepared, decision) if stage == 'frames'
                                                          else compile_video_direction(prepared, decision))
                request_ref = await self.put(compiled)
                settings = self.config['image'] if stage == 'frames' else next(
                    row for row in self.config['videos'] if row['request_profile_id'] == compiled['request_profile_id'])
                maximum = {'output_images': 1} if stage == 'frames' else {
                    'generated_ms': compiled.get('output_timing_policy', {}).get(
                        'maximum_returned_duration_ms', compiled['timing']['target_duration_ms']),
                    'input_images': len(compiled['references'])}
                renderer = self.renderers[stage]
                media_needs_capacity = not media_exists or await self._attempt_is_reserved(media_id)
                if media_needs_capacity and director_exists:
                    # Recover purchased direction first. A new render must
                    # still leave capacity for its unknown output; existing
                    # paid output instead uses actual observer deduplication.
                    if stage == 'frames':
                        from pipeline.directing.visual_capacity import (
                            check_runtime_look_capacity,
                        )
                        await check_runtime_look_capacity(self)
                        preflight_still_observer_capacity(prepared, limits=self.limits)
                    elif self.context.get('review_policy') != 'automatic_clear':
                        preflight_video_observer_capacity(prepared, limits=self.limits)
                    if not thin_observer:
                        await self._ensure_observer_affordability(
                            stage=stage, target=target, revision=revision, director_id=director_id,
                            media_id=media_id, observer_id=observer_id)
                if not media_exists:
                    try:
                        await renderer.reserve(**self.identity, **self.fence, usage_job_id=self.context['usage_job_id'],
                            attempt_id=media_id, target_id=target, compiled=compiled,
                            tariff=tariff(settings['tariff']), maximum_quantities=maximum, repair=bool(self.repair))
                    except SupabaseRequestError as exc:
                        if exc.database_code not in {'55P03', '40001'}:
                            raise
                        reference = await self.put({'format': 'ms.media_reservation_retry/v1',
                            'run_id': self.context['run_id'], 'stage': stage, 'target_id': target,
                            'attempt_id': media_id, 'revision_stamp': revision, **self.fence,
                            'request_reference': request_ref, 'request_digest': compiled['request_digest'],
                            'reason': 'database_transaction_retry', 'database_code': exc.database_code})
                        return self.result('awaiting_reservation', stage=stage, target_id=target,
                            completed=completed, total=total, diagnostic_reference=reference)
                rendered = await renderer.execute(**self.identity, **self.fence, attempt_id=media_id,
                    project_dir=self.project_dir, stage=stage)
                if rendered['status'] != 'delivered':
                    return await self._pending(rendered, stage, target, completed, total)
                artifact_ref = rendered['output_reference']
            evidence_ref = None
            if stage == 'clips':
                # Sparse visual evidence truthfully retains its limits and is
                # also the durable measured-duration source for acceptance.
                sampled = await derive_video_samples(cloud=self.cloud, project_id=self.identity['project_id'],
                    user_id=self.identity['user_id'], reference=artifact_ref, clip_id=target,
                    timestamps_ms=(), limits=self.limits, plan_from_measured_duration=True)
                evidence_ref = sampled['manifest']
                # Use independently decoded cloud bytes for the complete
                # delivery range. The compiled policy bounds codec padding;
                # the requested creative duration remains unchanged.
                delivery_timing = measured_video_timing(
                    compiled, sampled['evidence']['measured_media']['duration_ms'])
            skip_paid_observer = (stage in {'frames', 'clips'}
                and self.context.get('review_policy') == 'automatic_clear')
            if skip_paid_observer:
                from pipeline.directing.clear_observation import (
                    build_clear_clip_observation,
                    build_clear_frame_observation,
                )
                # Clear observation only needs context_manifest_id from the
                # reserved input record. Do not re-assemble live prompts (that
                # falsely fails restore after agent_prompts release drifts).
                input_record = await self.read(input_ref, 'manifest')
                if stage == 'frames':
                    from pipeline.directing.media import director_task_from_input_record
                    task = director_task_from_input_record(input_record)
                else:
                    from pipeline.directing.video_media import video_director_task_from_input_record
                    task = video_director_task_from_input_record(input_record)
                context_manifest_id = task['CALL']['context_manifest']['context_manifest_id']
                require_state = bool(task['CALL'].get('director_contract_version')
                    or task['TARGET_FRAME' if stage == 'frames' else 'TARGET_CLIP']['intent'].get('director_contract_version'))
                clear = (build_clear_frame_observation(
                    observation_id='observation_' + observer_id, artifact_id=artifact_ref['artifact_id'],
                    frame_id=target, context_manifest_id=context_manifest_id, require_state=require_state)
                    if stage == 'frames' else build_clear_clip_observation(
                        observation_id='observation_' + observer_id, artifact_id=artifact_ref['artifact_id'],
                        clip_id=target, context_manifest_id=context_manifest_id, require_state=require_state))
                observation_ref = await self.put(clear, role='observation')
                observation = clear
                observer_attempt_id = None
            else:
                observation_input = await prepare_observer(cloud=self.cloud, project_id=self.identity['project_id'],
                    user_id=self.identity['user_id'], director_input_reference=input_ref, artifact_reference=artifact_ref,
                    observation_id='observation_' + observer_id, limits=self.limits, observation_evidence_reference=evidence_ref)
                observer_ref = await self.put(observation_input.record())
                if not await self._attempt_exists(observer_id):
                    await self.observer.reserve(**self.identity, attempt_id=observer_id, input_reference=observer_ref,
                        route=director_route(self.config), usage_job_id=self.context['usage_job_id'],
                        **self.reasoning_reservation_options(observer_id))
                observed = await self.observer.execute(**self.identity, **self.fence, attempt_id=observer_id)
                if observed['status'] != 'observation_ready':
                    return await self._pending(observed, stage, target, completed, total)
                observation_ref = observed['output_reference']
                observation = await self.read(observation_ref, 'observation')
                observer_attempt_id = observer_id
            acceptance = {'acceptance_id': self.id(target, 'acceptance', revision),
                'frame_id' if stage == 'frames' else 'clip_id': target, 'expected_revision_stamp': revision,
                'board_revision': 'board_' + self.id(target, 'accepted_board', revision),
                'predecessor_take_id': state['slots'][index-1]['accepted_take_id'] if index else None,
                'input_reference': input_ref, 'direction_reference': decision_ref, 'artifact_reference': artifact_ref,
                'observation_reference': observation_ref,
                'director_attempt_id': directed['attempt']['id'] if stage == 'clips' else director_id,
                'observer_attempt_id': observer_attempt_id}
            if stage == 'frames':
                acceptance['image_attempt_id'] = media_id
            else:
                acceptance.update(video_attempt_id=media_id, request_reference=request_ref,
                    observation_evidence_reference=evidence_ref,
                    delivered_start_ms=delivery_timing['delivered_start_ms'],
                    delivered_end_ms=delivery_timing['delivered_end_ms'])
            policy = self.context.get('review_policy')
            automatic = stage == 'frames' or policy == 'automatic_clear'
            if automatic:
                await service.commit(**self.identity, **self.fence, **acceptance,
                    review_mode='automatic', review_reason=(
                        ('Paid frame take committed sequentially under the authorized automatic production policy.'
                         if stage == 'frames' else
                         'Paid clip take committed sequentially under the authorized automatic production policy.')
                        if policy == 'automatic_clear' else
                        'Exact still observation is clear under the authorized review policy.'))
                # Re-enter from current durable accepted pointers. This cannot
                # build a later frame from an unaccepted image in memory.
                return self.result('accepted', stage=stage, target_id=target, completed=completed+1, total=total)
            candidate = await self.put({'format': 'ms.director_review/v1', 'stage': stage, 'target_id': target,
                'revision_stamp': revision, 'acceptance': acceptance, 'artifact_reference': artifact_ref,
                'observation_reference': observation_ref})
            review_id = self.id(target, 'review', revision)
            await self.runs.publish_review(**self.identity, **self.fence, review_id=review_id, stage=stage,
                target_id=target, revision_stamp=revision, candidate_reference=candidate)
            if stage == 'clips' and self.context.get('review_policy') == 'automatic_clear':
                row = {'id': review_id, 'stage': stage, 'target_id': target, 'candidate_reference': candidate}
                pending = await self._machine_take_review(stage, row, await self.read(candidate, 'manifest'), state)
                if pending:
                    return pending
                return self.result('repair_ready' if self.repair else 'accepted', stage=stage,
                    target_id=target, completed=completed if self.repair else completed+1, total=total)
            return self.result('pending_review', stage=stage, target_id=target, review_id=review_id,
                completed=completed, total=total)
        return self.result('complete', stage=stage, completed=completed, total=total)


async def _execute_claimed(persistence, *, context: dict, project_dir: Path) -> dict:
    from core.usage_tracking import activate_usage_context

    # load_claimed_run has verified this persisted usage row against the
    # current owner/project/job and live fence. Bind it for legacy item-wallet
    # reservation; this context manager emits no usage or settlement itself.
    # Old paid recovery occurs before this scope and retains its original row.
    job_key = {'prepare': 'production_prepare', 'frames': 'frame_generation', 'clips': 'video_generation'}[context['operation']]
    with activate_usage_context(
        project_id=context['project_id'], user_id=str(UUID(context['user_id'])),
        usage_job_id=str(UUID(context['usage_job_id'])), run_id=job_key,
        phase=context['operation'], handler='ms_director', tier='execute',
        team_id=None, billing_item_id=None,
    ):
        return await _execute_with_usage(persistence, context=context, project_dir=project_dir)


async def _execute_with_usage(persistence, *, context: dict, project_dir: Path) -> dict:
    config = await load_executor_config(persistence, project_id=context['project_id'], user_id=context['user_id'],
        reference=context['refs']['executor_config'], revision_stamp=context['revision_stamp'], plan=context['plan'])
    from pipeline.directing.image_transport import ReplicateImageTransport
    from pipeline.directing.video_transport import VideoTransportSuite
    from pipeline.production.media_execution import PaidMediaExecution
    # Complete source/reference reasoning can approach the old five-minute
    # limit. Keep a finite one-hour total deadline inside the worker watchdog;
    # image URL validity covers this interval plus a five-minute margin.
    reasoning = XaiResponsesTransport(api_key=os.environ.get('XAI_API_KEY', ''), timeout_seconds=3600, maximum_response_bytes=8_000_000)
    image = ReplicateImageTransport(api_key=os.environ.get('REPLICATE_API_TOKEN', ''))
    video = VideoTransportSuite(xai_api_key=os.environ.get('XAI_API_KEY', ''),
        replicate_api_key=os.environ.get('REPLICATE_API_TOKEN', ''))
    from pipeline.directing.av_transport import ReplicateAVTransport
    from pipeline.production.autonomous_av import ProductionAVObservation
    av = ReplicateAVTransport(api_key=os.environ.get('REPLICATE_API_TOKEN', ''))
    try:
        runtime = DirectorRuntime(persistence, context=context, config=config, project_dir=project_dir,
            reasoning_transport=reasoning,
            image_execution=PaidMediaExecution(persistence, transport=image, category='image', limits=media_limits(config)),
            video_execution=PaidMediaExecution(persistence, transport=video, category='video', limits=media_limits(config)))
        runtime.av_observer = ProductionAVObservation(persistence, transport=av)
        if context['operation'] == 'prepare':
            from pipeline.directing.intent_authoring import prepare_claimed_production
            result = await prepare_claimed_production(runtime)
            if result['status'] == 'complete':
                from pipeline.production.automatic_continuation import (
                    request_continuation,
                )
                await request_continuation(runtime, stage='prepare')
            return result
        if context['operation'] == 'clips' and not runtime.context['refs'].get('clip_lane'):
            from pipeline.directing.intent_authoring import prepare_claimed_production
            preparation = await prepare_claimed_production(runtime)
            if preparation['status'] != 'complete':
                # This remains the owner's authorized video job while each
                # reasoning request and checkpoint keeps its own durable ID.
                return {**preparation, 'stage': 'clips'}
            if not runtime.context['refs'].get('clip_lane'):
                raise DirectorInputError('Video preparation did not persist a complete authored clip lane')
        while True:
            result = await runtime.execute_lane(context['operation'])
            if result['status'] not in {'accepted', 'repair_ready'}:
                if result['status'] == 'complete':
                    if context['operation'] == 'clips' and runtime.context.get('review_policy') == 'automatic_clear':
                        from pipeline.production.autonomous_output import assemble
                        # The lane's own accepted counts travel with assembly so
                        # an export failure cannot report a complete lane as 0/0.
                        result['assembly_reference'] = await assemble(runtime, progress=result)
                    from pipeline.production.automatic_continuation import (
                        request_continuation,
                    )
                    await request_continuation(runtime, stage=context['operation'])
                return result
    finally:
        await reasoning.aclose()
        await image.aclose()
        await video.aclose()
        await av.aclose()


def _safe_failure_details(exc: Exception) -> dict:
    """Locate operational failures without copying HTTP bodies, locals or source."""
    repository = Path(__file__).resolve().parents[2]
    sites, trace = [], exc.__traceback__
    while trace is not None:
        code = trace.tb_frame.f_code
        filename = Path(code.co_filename)
        if filename.is_absolute() and filename.is_relative_to(repository):
            sites.append({'path': filename.relative_to(repository).as_posix(),
                'function': code.co_name, 'line': trace.tb_lineno})
        trace = trace.tb_next
    status = getattr(exc, 'status_code', None)
    return {'call_sites': sites[-8:],
        'http_status': status if type(status) is int and 100 <= status <= 599 else None}


def _cloud_failure_message(exc: Exception) -> str:
    """Expose only an exact known SQL condition, never the HTTP response body."""
    import httpx

    cause = exc.__cause__
    if isinstance(cause, httpx.HTTPStatusError) and cause.response.status_code == 400:
        try:
            details = cause.response.json()
        except ValueError:
            details = None
        code = details.get('message') if isinstance(details, dict) and details.get('code') == 'P0001' else None
        if code in {'production_av_observation_funding_required', 'production_av_observation_call_capacity_required'}:
            return 'The remaining authorized budget or observation call allowance cannot cover full video/audio evaluation. No new clip was submitted.'
        if code == 'production_run_purpose_limit':
            return ('This production plan has used its approved response-repair or creative-replan call allowance. '
                'No new request was submitted. Review the existing results and approve a revised plan before requesting another repair.')
    return ('Morpheus could not complete a cloud-state operation. '
        'A Morpheus operator must resolve the cloud-state error before this plan resumes.')


async def run_claimed(persistence, *, project_dir: Path) -> dict:
    recovery, binding, identity = await _recover_before_authoring(persistence, project_dir=project_dir)
    context = None
    try:
        pending = [row for row in recovery['results'] if row['result']['status'] not in {
            'delivered','paid_response_recovered','provider_failed','operator_replaced_pending_reconciliation',
            'quality_report_ready','report_with_warnings'}]
        if pending:
            artifact = await ProductionRuns(persistence).cloud.put(project_id=identity['project_id'], user_id=identity['user_id'],
                content=canonical(recovery), media_type='application/json', role='manifest')
            waiting = all(row['result']['status'] in {'awaiting_same_response','awaiting_same_artifact',
                'awaiting_terminal_status','awaiting_wallet_settlement'} for row in pending)
            return {'format': 'ms.director_runtime_result/v1', 'status': 'awaiting_provider' if waiting else 'needs_input',
                'run_id': identity['run_id'], 'stage': binding['operation'], 'completed': 0, 'total': 0,
                'next_check_at': min((row['result']['next_check_at'] for row in pending), default=None)
                    if all(row['result'].get('next_check_at') for row in pending) else None,
                'diagnostic_reference': artifact.reference()}
        context = await load_claimed_run(persistence, project_id=project_dir.name)
        if context is None:
            raise DirectorInputError('Director runtime requires an explicit current cloud worker claim')
        return await _execute_claimed(persistence, context=context, project_dir=project_dir)
    except Exception as exc:  # noqa: BLE001 - bare-except-ok: persists a redacted cloud diagnostic and needs_input
        # Detailed model contract diagnostics remain private cloud artifacts;
        # HTTP bodies can contain credentials or signed URLs. Keep their type
        # and safe location separately from the operator-facing explanation.
        from core.production_outcomes import exception_fields
        from persistence.client import SupabaseRequestError
        from pipeline.directing.video_routes import VideoProfileError
        from pipeline.storyatom.contracts import HandoffContractError
        from pipeline.directing.av_profiles import AVAuditError
        from pipeline.production.clips import ClipAcceptanceError
        from pipeline.production.output import ProductionOutputError
        if isinstance(exc, SupabaseRequestError):
            message = _cloud_failure_message(exc)
        else:
            message = str(exc)[:8000] if isinstance(exc, (DirectorInputError, HandoffContractError, VideoProfileError,
                AVAuditError, ClipAcceptanceError, ProductionOutputError)) else type(exc).__name__
        cause = {}
        from pipeline.directing.duration import DurationBlock
        from pipeline.production.autonomous_output import AssemblyIncomplete
        if isinstance(exc, AssemblyIncomplete):
            # Post-lane assembly: report the clip lane's real progress and the
            # exact export kind that stopped, not a discarded 0/0 (#838).
            cause = exc.report()
        elif isinstance(exc, DurationBlock):
            cause = {**exc.details, 'reason': exc.reason_code, 'reason_code': exc.reason_code, 'repair_classification': 'capability_block'
                if exc.reason_code == 'capability_block' else 'contract_repair'}
        elif isinstance(exc, HandoffContractError) and exc.code:
            code = 'storyatom_' + str(exc.code).lower()
            cause = {'reason': code, 'reason_code': code, 'requires_user_input': False,
                'source_error': {'system': 'story_atom', 'code': exc.code, 'pointer': exc.pointer},
                'upstream_code': exc.code, 'field_path': exc.pointer,
                'runtime_classification': {'code': code, 'class': 'contract_validation',
                    'requires_user_input': False, 'repairability': 'contract_repair_required'}}
        artifact = await ProductionRuns(persistence).cloud.put(project_id=identity['project_id'], user_id=identity['user_id'],
            content=canonical({'format': 'ms.director_runtime_diagnostic/v1', 'run_id': identity['run_id'],
                'stage': binding['operation'], 'revision_stamp': context['revision_stamp'] if context else None,
                'paid_recovery': recovery,
                'error_type': type(exc).__name__, 'message': message,
                **exception_fields(exc),
                'failure_details': _safe_failure_details(exc), **cause}), media_type='application/json', role='manifest')
        hint = {}
        if isinstance(exc, DirectorInputError) and any(text in message for text in (
                'Restored director input differs', 'Restored video director input changed',
                'Restored owner context changed')):
            # Prompt-release drift after reserve: automatic_clear can requeue.
            hint = {'recovery_class': 'restore_input_drift', 'retryable': True}
        return {'format': 'ms.director_runtime_result/v1', 'status': 'needs_input', 'run_id': identity['run_id'],
            'stage': binding['operation'], 'completed': 0, 'total': 0, 'diagnostic_reference': artifact.reference(),
            **cause, **hint}


async def _recover_before_authoring(persistence, *, project_dir: Path):
    """Authenticate the actual claim before using env identity for GET recovery."""
    from pipeline.directing.image_transport import ReplicateImageTransport
    from pipeline.directing.video_transport import VideoTransportSuite
    from pipeline.production.recovery import recover_paid_requests

    binding = json.loads(os.environ.get('MORPHEUSWIRE_MS_DIRECTOR_CONTEXT', '{}'))
    if binding.get('mode') != 'ms.director' or binding.get('operation') not in {'prepare','frames','clips'}:
        raise DirectorInputError('Director recovery requires an explicit worker mode and operation')
    identity = {'project_id': project_dir.name, 'user_id': str(UUID(os.environ.get('MORPHEUSWIRE_CURRENT_USER_ID', ''))),
        'run_id': str(UUID(binding['run_id']))}
    fence = {key: binding[key] for key in ('job_id','fence_token','fence_version')}
    class Unavailable:
        async def recover(self, *args, **kwargs):
            raise PaidDirectorError('Original provider credentials unavailable for paid recovery')
        retrieve = recover
        fetch = recover
    xai_key, image_key = os.environ.get('XAI_API_KEY', ''), os.environ.get('REPLICATE_API_TOKEN', '')
    reasoning = XaiResponsesTransport(api_key=xai_key, timeout_seconds=60, maximum_response_bytes=8_000_000) if xai_key else Unavailable()
    image = ReplicateImageTransport(api_key=image_key) if image_key else Unavailable()
    video = VideoTransportSuite(xai_api_key=xai_key, replicate_api_key=image_key)
    from pipeline.directing.av_transport import ReplicateAVTransport
    av = ReplicateAVTransport(api_key=image_key) if image_key else Unavailable()
    recovery = {'format': 'ms.paid_recovery/v1', 'run_id': identity['run_id'], 'results': [], 'next_cursor': None}
    try:
        while True:
            page = await recover_paid_requests(persistence, **identity, **fence, project_dir=project_dir,
                reasoning_transport=reasoning, image_transport=image, video_transport=video, av_transport=av,
                maximum_attempts=20, after_attempt_id=recovery['next_cursor'], include_replaced=False)
            recovery['results'].extend(page['results'])
            recovery['next_cursor'] = page['next_cursor']
            if page['next_cursor'] is None:
                break
    finally:
        for transport in (reasoning, image, video, av):
            if hasattr(transport, 'aclose'):
                await transport.aclose()
    return recovery, binding, identity


def main(argv: list[str] | None = None) -> int:
    args = argparse.ArgumentParser(description='Run one claimed cloud director lane')
    args.add_argument('--project-dir', type=Path, required=True)
    parsed = args.parse_args(argv)
    from persistence.runtime import get_persistence_client
    try:
        result = asyncio.run(run_claimed(get_persistence_client(), project_dir=parsed.project_dir))
    except Exception as exc:  # noqa: BLE001 - bare-except-ok: emits bounded failure protocol for durable worker journaling
        # Raw SDK/provider payloads and signed URLs never go to worker stdout.
        binding = json.loads(os.environ.get('MORPHEUSWIRE_MS_DIRECTOR_CONTEXT', '{}'))
        result = {'format': 'ms.director_runtime_result/v1', 'status': 'needs_input',
            'run_id': binding.get('run_id'), 'stage': binding.get('operation'), 'completed': 0, 'total': 0,
            'error_type': type(exc).__name__}
    print(json.dumps(result, ensure_ascii=False, sort_keys=True), flush=True)
    return 0 if result['status'] == 'complete' else 75


if __name__ == '__main__':
    raise SystemExit(main())
