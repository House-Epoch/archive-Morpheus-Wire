"""Claimed cloud worker for Morpheus-owned sequential media generation.

Every resume starts with the current Supabase run and fence. Each generated
artifact advances through its exact durable generated-media transaction; no
creative acceptance decision or local output directory determines progress.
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
    PaidObserver, prepare_observer, preflight_still_observer_capacity,
    preflight_video_observer_capacity,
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
from pipeline.directing.prompts import RELEASE, VIDEO_RELEASE, SEMANTICS_RELEASE, FRAME_TURN_RELEASE, DirectorInputError
from pipeline.production.retry_policy import MAX_ATTEMPTS
from pipeline.directing.video_compile import (
    compile_video_direction,
    preflight_video_renderer,
    video_renderer_capacity,
)
from pipeline.directing.video_media import prepare_video_director
from pipeline.directing.video_routes import (
    HIGGSFIELD_SEEDANCE_IMAGE_PROFILE,
    HIGGSFIELD_SEEDANCE_REFERENCE_PROFILE,
    VideoProfileError,
    measured_video_timing,
    video_operation_options,
)
from pipeline.directing.video_samples import derive_video_samples
from pipeline.production.board import ProductionBoard, canonical, digest
from pipeline.production.clips import ProductionClips
from pipeline.production.generated_media import new_record as generated_media_record
from pipeline.production.generated_media import artifact as generated_artifact, fact as generated_fact, record as generated_record
from pipeline.production.autonomous_av import ProductionAVObservation, observe_clip
from pipeline.production.runs import ProductionRuns, load_claimed_run
from pipeline.production.visual_board import build_visual_board
from pipeline.storyatom.contracts import contract_call


def _director_operation_cost(token_settlement: dict, media_settlement: dict | None = None,
                             *, media_attempt_id: str | None = None) -> dict:
    """Describe one operation's already-settled token and media components.

    Media wallet settlement is authoritative and idempotent; this function only
    reports it alongside the token charge and never performs another debit.
    """
    token_fee = int(token_settlement.get('charged_credits', token_settlement.get('actual_credits', 0)) or 0)
    token_cost = float(token_settlement.get('actual_base_cost_usd') or 0.0)
    routes = []
    if token_settlement.get('cost_route'):
        routes.append({'component': 'director_tokens', **token_settlement['cost_route']})
    settlements = [{'component': 'director_tokens', 'usage_job_id': token_settlement.get('usage_job_id'),
                    'credit_fee': token_fee, 'provider_actual_cost_usd': token_cost,
                    'already_settled': bool(token_settlement.get('reason') == 'no_delta')}]
    media_fee = 0
    media_cost = 0.0
    if media_settlement:
        media_fee = int(media_settlement.get('settled_credits', media_settlement.get('charged_credits', 0)) or 0)
        media_cost = float(media_settlement.get('actual_cost_usd') or media_settlement.get('actual_base_cost_usd') or 0.0)
        routes.append({'component': 'media', 'basis': media_settlement.get('cost_basis', 'provider_settled')})
        settlements.append({'component': 'media', 'media_attempt_id': media_attempt_id,
                            'credit_fee': media_fee, 'provider_actual_cost_usd': media_cost,
                            'already_settled': True})
    return {'settled': bool(token_settlement.get('settled', True)),
            'credit_fee': token_fee + media_fee,
            'provider_actual_cost_usd': token_cost + media_cost,
            'cost_routes': routes, 'settlements': settlements,
            'token_settlement': token_settlement, 'media_settlement': media_settlement}


def _mechanical_generated_record(candidate: dict, *, target_id: str, intent_sha256: str,
                                provider_receipt: dict, predecessor_id: str | None = None,
                                observation_reference: dict | None = None,
                                machine_acceptance: dict | None = None) -> dict:
    """Translate a paid candidate into the new non-review fact contract."""
    return generated_media_record(
        target_id=target_id, intent_sha256=intent_sha256,
        operation=candidate.get('operation', 'generate'),
        input_reference=candidate['input_reference'],
        direction_reference=candidate['direction_reference'],
        artifact_reference=candidate['artifact_reference'],
        provider_receipt=provider_receipt, predecessor_id=predecessor_id,
        observation_reference=observation_reference,
        **({'machine_acceptance': machine_acceptance} if machine_acceptance is not None else {}),
        **({key: candidate[key] for key in ('request_reference', 'frame_takes', 'timing',
                                             'measured_media', 'delivery', 'video_samples_reference',
                                             'video_decision_id', 'selected_moments') if key in candidate}))


def _clip_predecessor_inputs(intent, generated, selected_frame_ids):
    """Attach a declared preceding generated still without making it an anchor."""
    order = list(generated)
    position = order.index(intent['opening_frame_id'])
    previous_id = order[position-1] if position else None
    current_artifacts = {generated_artifact(generated[key])['artifact_id'] for key in selected_frame_ids}
    result = []
    for reference in intent['base_design']['references']:
        if reference['role'] != 'previous_frame' or reference['artifact_id'] in current_artifacts:
            continue
        artifact = generated_artifact(generated[previous_id]) if previous_id else None
        if artifact is None or reference['artifact_id'] != artifact['artifact_id']:
            raise DirectorInputError('Clip continuity reference is not its exact preceding generated frame')
        result.append(ImageSelection(artifact, (previous_id,), ('previous_frame',)))
    return result


def _merge_image_selections(selections):
    """One byte-identical attachment can ground several generated frame slots."""
    merged = {}
    for selection in selections:
        selection = ImageSelection(selection.reference,
            tuple(dict.fromkeys(selection.source_ids)),
            tuple(dict.fromkeys(selection.allowed_reference_roles)))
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


def _clip_anchor_selections(intent: dict, generated: dict) -> list[ImageSelection]:
    """Select only authored clip anchors; other generated frames stay in lineage."""
    required = list(dict.fromkeys([*intent['required_frame_ids'], *intent.get('eligible_frame_ids', [])]))
    for frame_id in required:
        if frame_id not in generated:
            raise DirectorInputError('Video needs the generated authored frame: ' + frame_id)
    artifact_to_frame = {
        generated_artifact(slot)['artifact_id']: frame_id
        for frame_id, slot in generated.items()
    }
    roles = {}
    opening = intent.get('opening_frame_id')
    if opening:
        if opening not in generated:
            raise DirectorInputError('Video needs the generated authored frame: ' + opening)
        roles.setdefault(opening, []).append('opening_anchor')
    deliberate_roles = {'opening_anchor', 'closing_anchor', 'action_beat', 'montage_cut'}
    for binding in intent.get('base_design', {}).get('references', []):
        role = binding.get('role')
        if role not in deliberate_roles:
            continue
        frame_id = artifact_to_frame.get(binding.get('artifact_id'))
        if frame_id is None or frame_id not in required:
            raise DirectorInputError('Clip anchor is not a generated authored frame')
        if role not in roles.setdefault(frame_id, []):
            roles[frame_id].append(role)
    return [ImageSelection(generated_artifact(generated[frame_id]), (frame_id,), tuple(anchor_roles))
            for frame_id, anchor_roles in roles.items()]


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
                 image_execution, video_execution, av_transport=None):
        self.client, self.context, self.config, self.project_dir = persistence, context, config, project_dir
        self.runs = ProductionRuns(persistence)
        self.cloud = self.runs.cloud
        self.limits = media_limits(config)
        self.board = ProductionBoard(persistence, limits=self.limits.images)
        self.clips = ProductionClips(persistence, limits=self.limits)
        from pipeline.production.video_decisions import ProductionVideoDecisions
        self.video_decisions = ProductionVideoDecisions(persistence)
        self.directors = {
            'frames': PaidImageDirector(persistence, transport=reasoning_transport, limits=self.limits.images),
            'clips': PaidVideoDirector(persistence, transport=reasoning_transport, limits=self.limits)}
        self.renderers = {'frames': image_execution, 'clips': video_execution}
        self.observer = PaidObserver(persistence, transport=reasoning_transport, limits=self.limits)
        self.av_observer = ProductionAVObservation(persistence, transport=av_transport)
        self.identity = {key: context[key] for key in ('project_id', 'user_id', 'run_id')}
        self.fence = {key: context[key] for key in ('job_id', 'fence_token', 'fence_version')}
        self.repair = None
        self.replacement_attempt_ids = set()
        self._moment_storyboard_cache = None

    def id(self, target: str, purpose: str, revision: dict) -> str:
        return str(uuid5(UUID(self.context['run_id']), digest({'target': target, 'purpose': purpose, 'revision': revision,
            'repair_id': self.repair['id'] if self.repair else None})))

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

    async def _settle_postpaid_operation(self, *, media_settlement: dict | None = None,
                                         media_attempt_id: str | None = None,
                                         operation_attempt_id: str | None = None,
                                         target_id: str | None = None) -> dict:
        """Charge this completed Director usage incrementally when no hold exists."""
        if os.environ.get('MORPHEUSWIRE_DIRECTOR_POSTPAID') != '1':
            return {'settled': False, 'reason': 'hold_or_legacy_run'}
        from core.economy_settlement import settle_postpaid_usage_job
        result = await settle_postpaid_usage_job(
            self.identity['user_id'], f"{self.identity['project_id']}:{self.context['operation']}",
            usage_job_id=self.context['usage_job_id'])
        if result is None:
            raise DirectorInputError('Director credit settlement is unavailable')
        summary = _director_operation_cost(result, media_settlement, media_attempt_id=media_attempt_id)
        operation_key = operation_attempt_id or self.context['usage_job_id']
        token_total = float(result.get('total_credits') or summary['credit_fee'])
        media_fee = int((media_settlement or {}).get('settled_credits',
                         (media_settlement or {}).get('charged_credits', 0)) or 0)
        media_cost = float((media_settlement or {}).get('actual_cost_usd') or
                           (media_settlement or {}).get('actual_base_cost_usd') or 0.0)
        event_metadata = {
            'format': 'ms.director_cost_settled/v1',
            'settlement': {
                'usageJobId': self.context['usage_job_id'], 'attemptId': operation_key, 'operationId': operation_key,
                'creditFee': summary['credit_fee'],
                'providerActualCostUsd': summary['provider_actual_cost_usd'],
                'costRoutes': summary['cost_routes'], 'components': summary['settlements'],
            },
            'cumulativeRunTotals': {
                'creditFee': token_total + media_fee,
                'providerActualCostUsd': float(result.get('actual_base_cost_usd') or 0.0) + media_cost,
            },
            'operation': self.context['operation'], 'targetId': target_id,
        }
        append_event = getattr(self.client, 'rpc', None)
        if not callable(append_event):
            raise DirectorInputError('Director settlement event persistence is unavailable')
        await append_event('morpheuswire_append_progressive_run_event', {
            'p_run_id': self.context['run_id'],
            'p_event_id': 'director_cost_settled:' + self.context['usage_job_id'] + ':' + operation_key,
            'p_kind': 'director_cost_settled', 'p_operation_id': operation_key,
            'p_usage_job_id': self.context['usage_job_id'], 'p_metadata': event_metadata,
        })
        return summary

    async def _ensure_postpaid_affordability(self) -> None:
        """Refuse a new paid call when the wallet is already exhausted.

        This is deliberately a read-only boundary check: completion settlement
        remains the sole debit. A concurrent caller can still win the wallet
        race, so settlement failure remains authoritative and stops the run.
        """
        if os.environ.get('MORPHEUSWIRE_DIRECTOR_POSTPAID') != '1':
            return
        from core.economy import economy_enabled
        from core.spend_guard import may_continue
        from persistence import get_economy_persistence
        if not economy_enabled():
            return
        persistence = get_economy_persistence()
        if persistence is None:
            return
        wallet = await persistence.get_wallet(self.identity['user_id'])
        balance = float((wallet or {}).get('balance_credits') or 0)
        decision = may_continue(balance)
        if not decision.allowed:
            raise DirectorInputError(
                f'Director credits are exhausted before the next paid operation (balance={int(balance)})'
            )

    @staticmethod
    def _observer_id(media_id: str) -> str:
        return str(uuid5(UUID(media_id), 'generated-media-observer/v1'))

    async def _require_observed_progress(self, stage: str, count: int) -> None:
        if count < 0:
            raise DirectorInputError('Generated media progress count is invalid')
        observed = await self.client.rpc('morpheuswire_observed_generated_progress', {
            'p_run_id': self.identity['run_id'], 'p_owner_user_id': self.identity['user_id'],
            'p_stage': stage,
        })
        if (not isinstance(observed, dict) or type(observed.get('total')) is not int
                or type(observed.get('accepted')) is not int
                or observed['total'] != count or observed['accepted'] != count):
            raise DirectorInputError(
                'Current generated media lacks exact accepted observer proof; '
                'pause this run for operator reconciliation')

    async def _preflight_observer_budget(self, *, stage: str, target: str, revision: dict,
                                         media_id: str, media_maximum: int, director_id: str,
                                         request_reference: dict, compiled: dict) -> None:
        """Commit mandatory inspection capacity before a new renderer purchase."""
        from pipeline.production.observer_affordability import ensure_generated_observation_commitment
        await ensure_generated_observation_commitment(self, stage=stage, target=target,
            revision=revision, director_id=director_id, media_id=media_id,
            media_maximum=media_maximum, request_reference=request_reference, compiled=compiled)

    async def _observe_generated(self, *, stage: str, target: str, media_id: str,
                                 director_input_reference: dict, artifact_reference: dict,
                                 completed: int, total: int, selected_moment: dict | None = None,
                                 evidence_reference: dict | None = None,
                                 request_reference: dict | None = None) -> dict:
        """Resume one exact observer after the paid output has been published."""
        observer_id = self._observer_id(media_id)
        if stage == 'clips':
            if evidence_reference is None or request_reference is None:
                raise DirectorInputError('Clip observation requires its decoded samples and renderer request')
            av = await observe_clip(self, artifact_reference=artifact_reference,
                input_reference=director_input_reference, request_reference=request_reference)
            if av['status'] != 'ready':
                return {'status': 'pending', 'result': await self._pending(av, stage, target, completed, total)}
            evidence = await self.read(evidence_reference, 'manifest')
            evidence_reference = await self.put({**evidence, 'av_observation': {
                'attempt_id': av['attempt_id'], 'report_reference': av['report_reference']}})
        exists = await self._attempt_exists(observer_id)
        if not exists:
            prepared = await prepare_observer(cloud=self.cloud,
                project_id=self.identity['project_id'], user_id=self.identity['user_id'],
                director_input_reference=director_input_reference,
                artifact_reference=artifact_reference,
                observation_id=str(uuid5(UUID(media_id), 'observation/v1')),
                limits=self.limits, selected_moment=selected_moment,
                observation_evidence_reference=evidence_reference)
            input_reference = await self.put(prepared.record())
            await self._ensure_postpaid_affordability()
            await self.observer.reserve(**self.identity, attempt_id=observer_id,
                input_reference=input_reference, route=director_route(self.config),
                usage_job_id=self.context['usage_job_id'],
                **self.reasoning_reservation_options(observer_id))
        observed = await self.observer.execute(**self.identity, **self.fence, attempt_id=observer_id)
        if observed['status'] != 'observation_ready':
            return {'status': 'pending', 'result': await self._pending(observed, stage, target, completed, total)}
        await self._settle_postpaid_operation(operation_attempt_id=observer_id, target_id=target)
        observation_reference = observed['output_reference']
        observation = await self.read(observation_reference, 'observation')
        blocking = [row for row in observation['differences'] if row['severity'] == 'blocking']
        review_only = stage == 'frames' and observation['recommendation'] != 'accept'
        if blocking or observation['recommendation'] == 'reject' or review_only:
            reason_code = ('observed_generated_media_review_required' if review_only and not blocking
                else 'observed_generated_media_rejected')
            diagnostic_reference = await self.put({
                'format': 'ms.observed_generated_rejection/v1',
                'run_id': self.identity['run_id'], 'stage': stage, 'target_id': target,
                'media_attempt_id': media_id, 'observer_attempt_id': observer_id,
                'artifact_reference': artifact_reference,
                'observation_reference': observation_reference,
                'reason_code': reason_code,
                'requires_user_input': True,
            })
            return {'status': 'rejected', 'result': self.result('needs_input', stage=stage,
                target_id=target, completed=completed, total=total,
                reason=('The saved frame observation needs review before it can advance.'
                    if review_only and not blocking else
                    'The saved observation found blocking differences. Review the paid output before authorizing a bounded replacement.'),
                reason_code=reason_code,
                requires_user_input=True,
                runtime_classification={'class': 'observer_rejection',
                    'requires_user_input': True, 'repairability': 'human_input_required'},
                observation_reference=observation_reference,
                diagnostic_reference=diagnostic_reference)}
        request = await self.read(observed['attempt']['input_manifest'], 'manifest')
        observer_input = await self.read(request['input_reference'], 'manifest')
        proof = {
            'observer_attempt_id': observer_id,
            'observer_request_canonical': canonical(request).decode(),
            'observer_input_canonical': canonical(observer_input).decode(),
            'observation_canonical': canonical(observation).decode(),
        }
        if stage == 'clips':
            evidence = await self.read(evidence_reference, 'manifest')
            proof['evidence_canonical'] = canonical(evidence).decode()
            proof['av_report_canonical'] = canonical(
                await self.read(evidence['av_observation']['report_reference'], 'observation')).decode()
            av_rows = await self.client.select_rows('morpheuswire_production_attempts', filters={
                'id': 'eq.' + evidence['av_observation']['attempt_id'],
                'run_id': 'eq.' + self.identity['run_id'], 'limit': '1'})
            if len(av_rows) != 1 or not av_rows[0].get('input_manifest'):
                raise DirectorInputError('Full audiovisual report has no exact paid request')
            proof['av_request_canonical'] = canonical(
                await self.read(av_rows[0]['input_manifest'], 'manifest')).decode()
        return {'status': 'accepted', 'observation_reference': observation_reference,
                'observer_attempt_id': observer_id, 'evidence_reference': evidence_reference,
                'proof': proof}

    async def _commit_observed(self, *, stage: str, target: str, generated_media_id: str,
                               revision: dict, predecessor_id: str | None, record: dict,
                               proof: dict, moment_id: str | None = None) -> dict:
        if stage == 'frames' and moment_id is None:
            raise DirectorInputError('Accepted frame requires its selected moment')
        return await self.client.rpc('morpheuswire_commit_observed_generated_media', {
            'p_run_id': self.identity['run_id'], 'p_owner_user_id': self.identity['user_id'],
            'p_generated_media_id': generated_media_id, 'p_stage': stage,
            'p_target_id': target, 'p_moment_id': moment_id,
            'p_expected_revision_stamp': revision,
            'p_board_revision': 'board_' + generated_media_id,
            'p_predecessor_id': predecessor_id, 'p_record': record,
            'p_proof': proof,
            **{'p_' + key: value for key, value in self.fence.items()},
        })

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

    async def _prepare_moment_video_target(self, intent: dict, *, state: dict, slot_index: int):
        """Prepare the authored clip brief against all completed Director moments."""
        from pipeline.production.video_decisions import available_moments, build_moment_storyboard
        from pipeline.directing.contract_version import version, version_fields, require_same_version

        refs, revision = self.context['refs'], state['revision_stamp']
        frame_state = await self.board.director_moment_snapshot(**self.identity)
        expected_revision = dict(self.context['revision_stamp'])
        expected_revision['board_revision'] = frame_state['revision_stamp'].get('board_revision')
        if frame_state.get('revision_stamp') != expected_revision:
            raise DirectorInputError('Selected frame state differs from the authorized video revision')
        moments = available_moments(frame_state)
        storyboard_key = digest({'revision_stamp': frame_state['revision_stamp'], 'moments': moments})
        cached_storyboard = self._moment_storyboard_cache
        if cached_storyboard and cached_storyboard['key'] == storyboard_key:
            storyboard, storyboard_reference = cached_storyboard['value']
        else:
            storyboard, storyboard_reference = await build_moment_storyboard(self, moments)
            self._moment_storyboard_cache = {
                'key': storyboard_key, 'value': (storyboard, storyboard_reference)}
        selected = [storyboard]
        continuity = {}
        video_sample_references = ()
        if slot_index:
            prior_slot = state['slots'][slot_index - 1]
            prior_fact = generated_fact(prior_slot)
            if not prior_fact or prior_fact.get('id') != prior_slot.get('generated_media_id'):
                raise DirectorInputError('Previous clip has no current durable generated-media fact')
            prior_record = generated_record(prior_slot)
            prior_artifact = generated_artifact(prior_slot)
            sample_reference = prior_record.get('video_samples_reference')
            if not isinstance(sample_reference, dict) or not sample_reference.get('artifact_id'):
                raise DirectorInputError('Previous clip has no durable temporal sample manifest')
            continuity = {
                'previous_clip_artifact_id': prior_artifact.get('artifact_id'),
                'previous_clip_generated_media_id': prior_fact['id'],
                'previous_clip_decision_id': prior_record.get('video_decision_id'),
            }
            video_sample_references = (sample_reference,)
        source = await self.read(refs['source'], 'source')
        graph = await self.read(refs['graph'], 'graph')
        catalog = await self.read(refs['catalog'], 'catalog')
        look_ref = refs['looks'][intent['scene_id']]
        look = await self.read(look_ref, 'look')
        from pipeline.directing.production_context import project_video_story_context
        context_manifest, story_slice = project_video_story_context(
            graph=graph, source=source, intent=intent,
            context_manifest_id='context_' + self.id(intent['clip_id'], 'context', revision),
            revision=revision, source_reference=refs['source'], graph_reference=refs['graph'])
        require_same_version(self.context, intent)
        options = video_operation_options(evidence={
            row['request_profile_id']: {'account_access': True, 'budget_authorized': True,
                'transport_canary_passed': True, 'capability_revision': self.config['capability_revision'],
                'tariff_revision': self.config['tariff_revision'], 'schema_sha256': row.get('schema_sha256')}
            for row in self.config['videos']})
        from pipeline.directing.av_profiles import MAXIMUM_AV_IMAGE_REFERENCES
        task = {'CALL': {'agent_role': 'video_director',
                'prompt_release': SEMANTICS_RELEASE if (
                    version(self.context) or intent.get('format') == 'morpheus.video_assignment/v1'
                ) else VIDEO_RELEASE,
                **version_fields(self.context), 'execution_mode': 'production',
                'selected_moment_video_contract': 'morpheus.selected_moment_video/v1',
                'maximum_selected_frame_ids': MAXIMUM_AV_IMAGE_REFERENCES,
                'decision_id': 'direction_' + self.id(intent['clip_id'], 'decision', revision),
                'reference_binding_ids': [], 'context_manifest': context_manifest,
                'available_video_moments': moments},
            'PROJECT': {'project_id': self.identity['project_id'], 'production_run_id': self.context['run_id']},
            'STORY_SLICE': story_slice,
            'CATALOG': {'reference': refs['catalog'], 'snapshot': catalog},
            'LOOK': {'reference': look_ref, 'snapshot': look}, 'CONTINUITY': continuity, 'MEDIA': {}, 'BOARDS': {},
            'EXECUTION': {'operation_options': options},
            'USER_NOTES': {'production_guidance': {
                'selected_moment_video_contract': 'morpheus.selected_moment_video/v1',
                'instruction': ('Chronology is read-only context. Inspect every storyboard label M0001, M0002, and so on, then choose exact generated Morpheus moment decision IDs from available_video_moments. '
                    + f'Select at most {MAXIMUM_AV_IMAGE_REFERENCES} moments so the full audiovisual profile can inspect every original image. '
                    + 'Keep the authored clip count and creative brief. Choose a whole-second duration inside the offered route and remaining run limits, and explain that choice in duration_reason. Choose opening and closing anchors only when the offered renderer capability supports them; otherwise choose its supported generated-frame references. Never rely on required or eligible legacy frame-slot IDs. Default production resolution is 480p. '
                    + ('The only eligible renderer is the selected Higgsfield Seedance 2.5 480p profile. Use whole-second durations from four seconds through the exact maximum offered by the assignment and remaining run budget (never above the provider limit of 30 seconds). A fixed clip shorter than four seconds is invalid; do not clamp, pad, trim, or switch providers. Preserve the original ordered image URLs and assigned roles exactly. '
                       if self._higgsfield_only_video_config() else '')
                    + (intent.get('brief', '') + ' Preferred duration: ' + str(intent.get('base_design', {}).get('target_duration_ms', 5000)) + ' ms.'
                       if intent.get('format') == 'morpheus.video_assignment/v1' else ''))}},
            'TARGET_CLIP': {'intent': intent, 'intent_sha256': digest(intent), 'pinned_references': None}}
        task['BOARDS'] = {'selected_moment_storyboard': {
            'reference': storyboard_reference, 'board': storyboard.reference}}
        if version(self.context):
            from pipeline.production.video_decisions import moment_reference_candidates
            candidates = moment_reference_candidates(moments)
            task['CALL']['reference_candidates'] = candidates
            task['CALL']['reference_binding_ids'] = [row['binding_id'] for row in candidates]
            task['CALL']['repair_classification'] = None
        task['CALL']['production_assignment_contract'] = 'ms.production_assignment/v1'
        return await prepare_video_director(cloud=self.cloud, project_id=self.identity['project_id'],
            user_id=self.identity['user_id'], task=task, selections=selected,
            required_visual_artifact_ids=[], limits=self.limits,
            video_sample_references=video_sample_references,
            board_provenance_references=[storyboard_reference])

    async def _prepare_target(self, stage: str, intent: dict, state: dict, slot_index: int):
        if stage != 'clips':
            raise DirectorInputError('Frame targets are selected through the Morpheus moment-turn contract')
        return await self._prepare_moment_video_target(intent, state=state, slot_index=slot_index)

    async def _prepare_frame_turn(self, *, state: dict, frame_budget: int, turn_id: str):
        """Prepare one Morpheus-owned turn from chronology and generated media."""
        from pipeline.directing.director_moments import FRAME_TURN_CONTRACT, FRAME_TURN_SCHEMA, chronology_context_from_story

        refs, revision = self.context['refs'], state['revision_stamp']
        source, graph = await self.read(refs['source'], 'source'), await self.read(refs['graph'], 'graph')
        chronology = chronology_context_from_story(graph=graph, source=source)
        catalog = await self.read(refs['catalog'], 'catalog')
        selected = []
        for entry in catalog.get('entries', []):
            for variant in entry.get('variants', []):
                for asset in variant.get('assets', []):
                    if (asset.get('approval') != 'approved' or asset.get('look_revision') != catalog.get('look_revision')
                            or asset.get('role') not in {'identity', 'state', 'place', 'look'}):
                        continue
                    selected.append(ImageSelection(asset['artifact'],
                        tuple(dict.fromkeys((entry['entity_id'], variant['variant_id'],
                            *variant.get('component_ids', [])))),
                        (asset['role'],)))
        prior_artifact_ids, prior_selections = [], []
        for moment in state.get('moments', []):
            if not moment.get('generated_media_id'):
                continue
            record = generated_record(moment)
            artifact = record['artifact']
            prior_artifact_ids.append(artifact['artifact_id'])
            prior_selections.append(ImageSelection(artifact,
                (moment['decision_reference']['decision_id'],), ('previous_frame',)))
        # Preserve all exact identities in text and a bounded recent pixel window.
        prior_selections = prior_selections[-3:]
        selected = _merge_image_selections(selected)
        reference_slots = max(0, self.limits.images.max_images - len(prior_selections))
        selected = [*selected[:reference_slots], *prior_selections]
        looks = {scene_id: await self.read(look_ref, 'look')
            for scene_id, look_ref in (refs.get('looks') or {}).items()}
        context_manifest = {'complete': True, 'unresolved_required_ids': [],
            'revision': revision, 'target_id': turn_id,
            'context_manifest_id': 'context_' + turn_id,
            'source_sha256': source.get('source_sha256'), 'graph_reference': refs['graph']}
        task = {
            'CALL': {'agent_role': 'image_director', 'prompt_release': FRAME_TURN_RELEASE,
                'frame_turn_contract': FRAME_TURN_CONTRACT, 'execution_mode': 'production',
                'decision_id': 'turn_' + turn_id, 'reference_binding_ids': [],
                'context_manifest': context_manifest},
            'PROJECT': {'project_id': self.identity['project_id'], 'production_run_id': self.identity['run_id']},
            'STORY_SLICE': {'cached_story_context': {
                'format': 'morpheus.read_only_story_context/v1', 'scope': 'chronology',
                'source_reference': refs['source'], 'source_sha256': source['source_sha256'],
                'source_text': source.get('text'), 'source_grid': source.get('grid'),
                'graph_reference': refs['graph'], 'authored_sources': graph,
                'authored_edges': [], 'complete_chronology_ids': [row.get('chr_id') or row.get('id') for row in chronology],
                'required_ids': [], 'authoring_revision': revision['story_revision']},
                'chronology_context': chronology, 'selected_count': len(state.get('moments', [])),
                'frame_budget': frame_budget},
            'CATALOG': {'reference': refs['catalog'], 'snapshot': catalog},
            'LOOK': {'snapshots': looks}, 'CONTINUITY': {
                'prior_generated_artifact_ids': prior_artifact_ids,
                'note': 'Prior selected and generated frames are rolling visual context; none is mandatory.'},
            'MEDIA': {}, 'BOARDS': {},
            'EXECUTION': {'operation_options': self._image_options(),
                'director_response_schema': FRAME_TURN_SCHEMA},
            'USER_NOTES': {'production_guidance': self.context.get('production_guidance') or {}},
            'TARGET_FRAME': {'contract': FRAME_TURN_CONTRACT, 'turn_id': turn_id},
        }
        return await prepare_image_director(cloud=self.cloud,
            project_id=self.identity['project_id'], user_id=self.identity['user_id'],
            task=task, selections=selected,
            required_visual_artifact_ids=[row.reference['artifact_id'] for row in prior_selections],
            limits=self.limits.images)

    async def _execute_frame_turn(self) -> dict:
        from pipeline.directing.director_moments import validate_director_frame_result
        state = await self.board.director_moment_snapshot(**self.identity)
        expected_revision = dict(self.context['revision_stamp'])
        expected_revision['board_revision'] = state['revision_stamp'].get('board_revision')
        if state.get('revision_stamp') != expected_revision:
            raise DirectorInputError('Selected frame state differs from the authorized run revision')
        moments = state.get('moments') or []
        frame_budget = self._frame_budget()
        completed = sum(bool(row.get('generated_media_id')) for row in moments)
        await self._require_observed_progress('frames', completed)
        if state.get('finished'):
            await self._ensure_default_video_lane(state, moments)
            return self.result('complete', stage='frames', completed=completed, total=completed)

        pending_moment = next((row for row in moments if not row.get('generated_media_id')), None)
        only = self.context.get('only')
        if only is not None and (pending_moment is None or
                pending_moment['decision_reference'].get('decision_id') not in only):
            raise DirectorInputError('Frame retry scope has no unresolved selected decision; generated frames cannot be replaced')
        revision = state['revision_stamp']
        if pending_moment:
            moment = pending_moment
            decision_ref = moment['decision_reference']['reference']
            decision = await self.read(decision_ref, 'observation')
            input_ref = moment['decision_reference']['input_reference']
            prepared = await self.directors['frames'].restore_input(
                project_id=self.identity['project_id'], user_id=self.identity['user_id'], input_reference=input_ref)
            turn_id = f"turn_{moment['position']:05d}"
            director_id = moment['turn_attempt_id']
            decision_id = moment['decision_reference']['decision_id']
        else:
            if only is not None:
                raise DirectorInputError('Frame retry scope cannot create a new Director decision')
            position = len(moments) + 1
            turn_id = f'turn_{position:05d}'
            director_id = await self.attempt_id(turn_id, 'director', revision)
            director_exists = await self._attempt_exists(director_id)
            prepared = (await self._restore_frame_director_input(director_id, turn_id)
                if director_exists else await self._prepare_frame_turn(state=state, frame_budget=frame_budget, turn_id=turn_id))
            preflight_still_observer_capacity(prepared, limits=self.limits)
            input_ref = await self.put(prepared.record())
            director = self.directors['frames']
            if not director_exists:
                route = director_route(self.config)
                await self._ensure_postpaid_affordability()
                await director.reserve(**self.identity, attempt_id=director_id, input_reference=input_ref,
                    route=route, usage_job_id=self.context['usage_job_id'],
                    **self.reasoning_reservation_options(director_id))
            directed = await director.execute(**self.identity, **self.fence, attempt_id=director_id)
            if directed['status'] != 'direction_ready':
                return await self._pending(directed, 'frames', turn_id, completed, frame_budget)
            await self._settle_postpaid_operation(
                operation_attempt_id=director_id, target_id=turn_id)
            decision_ref = directed['output_reference']
            decision = await self.read(decision_ref, 'observation')
            story_slice = json.loads(prepared.assembled.task_json)['STORY_SLICE']
            frame_turn_contract = json.loads(prepared.assembled.task_json)['CALL']['frame_turn_contract']
            direction = validate_director_frame_result(decision['result'],
                frame_budget=frame_budget, selected_count=len(moments),
                chronology=story_slice['chronology_context'],
                available_reference_ids={row.artifact.artifact_id for row in prepared.attachments
                    if row.artifact.role != 'pdf'},
                allowed_models={self.config['image'].get('model_id', MODEL)},
                contract=frame_turn_contract)
            if direction['status'] in {'finished', 'sequence_complete'}:
                await self.board.mark_director_finished(**self.identity,
                    revision_stamp=revision, frame_budget=frame_budget,
                    decision_reference={'decision_id': 'decision_' + director_id, 'reference': decision_ref}, **self.fence)
                await self._ensure_default_video_lane(state, moments)
                return self.result('complete', stage='frames', completed=completed, total=completed)
            decision_id = str(uuid5(UUID(self.context['run_id']), 'frame-decision/v1:' + decision_ref['artifact_id']))
            moment = await self.board.append_director_moment(**self.identity,
                revision_stamp=revision, position=len(moments)+1, frame_budget=frame_budget,
                turn_attempt_id=director_id, chronology_context=direction['chronology_context'],
                decision_reference={'decision_id': decision_id, 'reference': decision_ref,
                    'input_reference': input_ref, 'prompt': direction['prompt'],
                    'reference_ids': direction['reference_ids'], 'model': direction['model']}, **self.fence)

        preflight_still_observer_capacity(prepared, limits=self.limits)
        compiled = await compile_image_direction(prepared, decision)
        request_ref = await self.put(compiled)
        image_settings = self.config['image']
        image_attempt_id = str(uuid5(UUID(decision_id), 'frame-render/v1'))
        exists = await self._attempt_exists(image_attempt_id)
        pricing = tariff(image_settings['tariff'])
        if not exists:
            await self._preflight_observer_budget(stage='frames', target=decision_id,
                revision=revision, media_id=image_attempt_id, director_id=director_id,
                request_reference=request_ref, compiled=compiled,
                media_maximum=pricing.reservation_snapshot({'output_images': 1})['maximum_micro_usd'])
            await self._ensure_postpaid_affordability()
            await self.renderers['frames'].reserve(**self.identity, **self.fence,
                usage_job_id=self.context['usage_job_id'], attempt_id=image_attempt_id,
                target_id=decision_id, compiled=compiled, tariff=pricing,
                maximum_quantities={'output_images': 1}, repair=bool(self.repair))
        rendered = await self.renderers['frames'].execute(**self.identity, **self.fence,
            attempt_id=image_attempt_id, project_dir=self.project_dir, stage='frames')
        if rendered['status'] != 'delivered':
            return await self._pending(rendered, 'frames', decision_id, completed, frame_budget)
        observation = await self._observe_generated(stage='frames', target=decision_id,
            media_id=image_attempt_id, director_input_reference=input_ref,
            artifact_reference=rendered['output_reference'], completed=completed,
            total=frame_budget, selected_moment={
                'decision_id': decision_id,
                'prompt': moment['decision_reference']['prompt'],
                'chronology_context': moment['chronology_context']})
        if observation['status'] != 'accepted':
            return observation['result']
        previous_id = next((row.get('generated_media_id') for row in reversed(moments)
            if row.get('generated_media_id')), None)
        generated_media_id = str(uuid5(UUID(decision_id), 'generated-media/v1'))
        generated = generated_media_record(target_id=decision_id,
            intent_sha256=digest(moment['chronology_context']), operation=compiled['operation'],
            input_reference=input_ref, direction_reference=decision_ref,
            artifact_reference=rendered['output_reference'],
            provider_receipt={'director_attempt_id': director_id, 'media_attempt_id': image_attempt_id,
                'observer_attempt_id': observation['observer_attempt_id']},
            predecessor_id=previous_id, request_reference=request_ref,
            observation_reference=observation['observation_reference'],
            machine_acceptance={'format': 'morpheus.machine_generated_acceptance/v1',
                'decision': 'accept', 'actor': 'machine', 'reviewer_user_id': None,
                'observation_id': str(uuid5(UUID(image_attempt_id), 'observation/v1'))})
        await self._commit_observed(stage='frames', target=decision_id,
            moment_id=moment['id'], generated_media_id=generated_media_id,
            revision=revision, predecessor_id=previous_id, record=generated,
            proof=observation['proof'])
        self.context['revision_stamp'] = {**revision, 'board_revision': 'board_' + generated_media_id}
        settlement = await self._settle_postpaid_operation(
            media_settlement=rendered.get('wallet_settlement'), media_attempt_id=image_attempt_id,
            operation_attempt_id=image_attempt_id, target_id=decision_id)
        return self.result('generated', stage='frames', target_id=decision_id,
            completed=completed+1, total=frame_budget, director_cost=settlement)

    async def _ensure_default_video_lane(self, frame_state: dict, moments: list[dict]) -> None:
        """Persist one Morpheus-owned assignment once the storyboard is finished."""
        if self.context.get('plan', {}).get('video_enabled') is not True:
            return
        refs = self.context['refs']
        if refs.get('clip_lane'):
            return
        scenes = self.context.get('plan', {}).get('scene_ids') or []
        scene_id = next((scene for scene in scenes if scene in refs.get('looks', {})), None)
        if not scene_id:
            raise DirectorInputError('A ready scene look is required to create the default video assignment')
        look = await self.read(refs['looks'][scene_id], 'look')
        guidance = self.context.get('production_guidance') or {}
        from pipeline.production.video_lane import default_video_lane
        from pipeline.production.spend_envelope import plan_generated_video_ms_fuse
        minimum_duration_ms = 4000 if self._higgsfield_only_video_config() else 1000
        authorized_video_ms = plan_generated_video_ms_fuse(self.context['plan'])
        maximum_video_ms = min(8000, (authorized_video_ms // 1000) * 1000)
        if maximum_video_ms < minimum_duration_ms:
            raise DirectorInputError('Higgsfield default video is unavailable because the authorized run duration is below its four-second minimum')
        chronology_ids = []
        for row in moments:
            context = row.get('chronology_context') or {}
            if context.get('chr_id'):
                chronology_ids.append(context['chr_id'])
            chronology_ids.extend(context.get('chronology_ids') or [])
        lane = default_video_lane(run_id=self.context['run_id'],
            revision_stamp=self.context.get('authorized_revision_stamp') or self.context['revision_stamp'],
            scene_id=scene_id, look=look, chronology_ids=chronology_ids,
            preferred_duration_ms=guidance.get('preferred_video_duration_ms', 5000),
            brief=((guidance.get('video_brief') or '') + (f' Use a whole-second duration from 4 through {maximum_video_ms // 1000} seconds; do not clamp, pad, trim, or switch providers.'
                if minimum_duration_ms == 4000 else '')) or None,
            duration_selectable=guidance.get('video_duration_selectable', True),
            maximum_duration_ms=maximum_video_ms,
            minimum_duration_ms=minimum_duration_ms,
            director_contract_version=self.context.get('director_contract_version'))
        reference = await self.put(lane, 'intent')
        from pipeline.production.runs import ProductionRuns
        receipt = await ProductionRuns(self.client).attach(
            project_id=self.identity['project_id'], user_id=self.identity['user_id'],
            run_id=self.context['run_id'], expected_version=self.context['context_version'],
            refs={'clip_lane': reference}, job_id=self.context['job_id'],
            fence_token=self.context['fence_token'], fence_version=self.context['fence_version'])
        refs['clip_lane'] = reference
        self.context['context_version'] = receipt['version']

    def _higgsfield_only_video_config(self) -> bool:
        """True only for a new-run executor set already guarded as Higgsfield-only."""
        videos = (self.config or {}).get('videos') if isinstance(getattr(self, 'config', None), dict) else None
        profile_ids = [row.get('request_profile_id') for row in videos if isinstance(row, dict)] if isinstance(videos, list) else []
        higgsfield_ids = {HIGGSFIELD_SEEDANCE_IMAGE_PROFILE, HIGGSFIELD_SEEDANCE_REFERENCE_PROFILE}
        if not any(identity in higgsfield_ids for identity in profile_ids):
            return False
        from pipeline.directing.executor_config import require_higgsfield_new_run_config
        require_higgsfield_new_run_config(self.config)
        return True

    def _frame_budget(self) -> int:
        cap = self.context['plan'].get('runaway_request_fuse')
        if type(cap) is int:
            cap //= 2
        else:
            cap = self.context['plan'].get('upper_frames') or self.context['plan'].get('image_attempt_cap')
        if type(cap) is not int or cap < 0:
            raise DirectorInputError('Authorized run request fuse is unavailable as a frame budget')
        requested = (self.context.get('production_guidance') or {}).get('desired_frame_count')
        return min(cap, requested) if type(requested) is int and requested >= 0 else cap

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
        predecessor = (directed.get('attempt') or {}).get('id')
        director = self.directors[stage]
        if stage == 'clips' and isinstance(predecessor, str):
            # A changed release must first replay an already bound successor.
            # Otherwise every deploy would skip paid, settled repair evidence
            # and try to mint another request from the original predecessor.
            rewrites = await self.client.select_rows('morpheuswire_clip_director_rewrites', filters={
                'predecessor_id': 'eq.' + predecessor, 'limit': '2'})
            if len(rewrites) > 1:
                raise DirectorInputError('Clip Director rewrite predecessor is ambiguous')
            if rewrites:
                successor = rewrites[0]['attempt_id']
                if await self._attempt_exists(successor):
                    request = await self._stored_request(successor, category='agent',
                        target_id=target + ':director')
                    input_ref = request['input_reference']
                else:
                    # The rewrite claim and reservation are separate durable
                    # steps. A worker can die between them; reuse its exact
                    # cloud input and deterministic successor ID.
                    input_ref = rewrites[0]['input_reference']
                prepared = await director.restore_input(
                    project_id=self.identity['project_id'], user_id=self.identity['user_id'],
                    input_reference=input_ref)
                if not await self._attempt_exists(successor):
                    await self._ensure_postpaid_affordability()
                    await director.reserve(**self.identity, attempt_id=successor,
                        input_reference=input_ref, route=director_route(self.config),
                        usage_job_id=self.context['usage_job_id'], repair=True,
                        purpose='contract_repair')
                fresh = await director.execute(**self.identity, **self.fence,
                    attempt_id=successor)
                return {'directed': fresh, 'prepared': prepared, 'input_ref': input_ref,
                    'attempt_id': successor}
        live = await self._prepare_target(stage, intent, state, index)
        live_sha = getattr(getattr(live, 'assembled', None), 'instruction_sha256', None)
        recorded_sha = getattr(getattr(restored, 'assembled', None), 'instruction_sha256', None)
        if not isinstance(live_sha, str) or len(live_sha) < 16 or live_sha == recorded_sha:
            return None
        suffix = '_prompt_' + live_sha[:16]
        if target.endswith(suffix):
            return None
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
                await self._ensure_postpaid_affordability()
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
        if stage == 'frames':
            return await self._execute_frame_turn()
        if stage not in {'clips'}:
            raise DirectorInputError('Unknown production media stage')
        # Fresh requests require the exact finished storyboard before reading
        # clip execution state. A recorded clip attempt may restore its pinned
        # historical input and continue its original request after that check.
        from pipeline.production.video_decisions import available_moments
        moment_state = await self.board.director_moment_snapshot(**self.identity)
        expected_revision = dict(self.context['revision_stamp'])
        expected_revision['board_revision'] = moment_state.get('revision_stamp', {}).get('board_revision')
        try:
            if moment_state.get('revision_stamp') != expected_revision:
                raise DirectorInputError('Selected frame state differs from the authorized video revision')
            available_moments(moment_state)
        except DirectorInputError:
            if not await self._has_existing_clip_director_attempt():
                raise
        await self._require_observed_progress('frames', sum(
            bool(moment.get('generated_media_id'))
            for moment in moment_state.get('moments') or []))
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
            await service.register_generated(**self.identity, **self.fence, revision_stamp=state['revision_stamp'], **args)
            state = await service.snapshot(**self.identity)
        await self._require_observed_progress(stage,
            sum(bool(slot.get('generated_media_id')) for slot in state['slots']))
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
        # Recovery may resume unfinished work but cannot replace a completed
        # generated artifact without a separate user-authored revision.
        if (self.context.get('force') and selected_ids is not None
                and any(slot.get('generated_media_id') for slot in state['slots']
                        if slot[target_key] in selected_ids)):
            raise DirectorInputError('Replacing a generated artifact requires an explicit revised authorization')
        state = await service.snapshot(**self.identity)
        cached_lane = getattr(self, '_clip_lane_preflight_cache', None)
        if (stage == 'clips' and isinstance(cached_lane, dict)
                and cached_lane.get('reference') == refs.get('clip_lane')):
            lane = cached_lane['value']
        else:
            lane = await self.read(refs['coverage' if stage == 'frames' else 'clip_lane'], 'intent')
        intents = {item['frame_id' if stage == 'frames' else 'clip_id']: item
                   for item in lane['frame_intents' if stage == 'frames' else 'clip_intents']}
        total = len(state['slots'])
        completed = sum(bool(slot.get('generated_media_id')) for slot in state['slots'])
        for index, slot in enumerate(state['slots']):
            if slot.get('generated_media_id'):
                continue
            target = slot['frame_id' if stage == 'frames' else 'clip_id']
            intent = intents[target]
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
                else await self._prepare_target(stage, intent, state, index))
            if stage == 'clips':
                preflight_video_observer_capacity(prepared, limits=self.limits)
                if director_needs_capacity and self.context.get('director_contract_version') == 'storyatom.director_semantics/v2':
                    from pipeline.directing.duration import preflight_duration_capacity
                    preflight_duration_capacity(prepared)
                # Locked facts cannot be shortened by another paid director
                # call. Refuse impossible renderer floors before reserving it.
                try:
                    preflight_video_renderer(prepared)
                except VideoProfileError:
                    # Renderer limits are mechanical constraints, not a reason
                    # to rewrite a completed creative direction or manufacture
                    # an approval/repair state.
                    raise
                if self._higgsfield_only_video_config():
                    prepared_intent = json.loads(prepared.assembled.task_json)['TARGET_CLIP']['intent']
                    authority = prepared_intent.get('duration_authority') or {}
                    fixed_ms = authority.get('fixed_ms')
                    maximum_ms = authority.get('maximum_ms')
                    if authority.get('mode') == 'fixed' and (type(fixed_ms) is not int or fixed_ms < 4000):
                        raise DirectorInputError(
                            'Current fixed clip is shorter than Higgsfield’s four-second minimum; revise the source intent before paid reasoning')
                    if authority.get('mode') == 'director_selectable' and (
                            type(maximum_ms) is not int or maximum_ms < 4000):
                        raise DirectorInputError(
                            'Current duration authority has no intersection with Higgsfield’s four-second minimum')
                    if not authority and 'target_duration_ms' not in prepared_intent.get('allowed_changes', []):
                        authored_ms = (prepared_intent.get('base_design') or {}).get('target_duration_ms')
                        if type(authored_ms) is int and authored_ms < 4000:
                            raise DirectorInputError(
                                'Current fixed clip is shorter than Higgsfield’s four-second minimum; revise the source intent before paid reasoning')
            input_ref = await self.put(prepared.record())
            director = self.directors[stage]
            if not director_exists:
                await self._ensure_postpaid_affordability()
                await director.reserve(**self.identity, attempt_id=director_id, input_reference=input_ref,
                    route=director_route(self.config), usage_job_id=self.context['usage_job_id'],
                    **self.reasoning_reservation_options(director_id))
            directed = await director.execute(**self.identity, **self.fence, attempt_id=director_id)
            if directed['status'] != 'direction_ready' and stage in ('frames', 'clips'):
                # Reliability Contract rule 1: the delivered reply stays. Rule 2:
                # a new prompt may be issued before any render of this target.
                adopted = await self._frame_prompt_remint(
                    directed, restored=prepared, target=target, revision=revision,
                    intent=intent, state=state, index=index, stage=stage)
                if adopted is not None:
                    directed = adopted['directed']
                    prepared = adopted['prepared']
                    input_ref = adopted['input_ref']
                    # Selected video decisions and generated-media receipts
                    # must name the same paid attempt that supplied this
                    # decision, including a restored contract-repair successor.
                    director_id = adopted['attempt_id']
            if directed['status'] != 'direction_ready':
                return await self._pending(directed, stage, target, completed, total)
            await self._settle_postpaid_operation(
                operation_attempt_id=director_id, target_id=target)
            decision_ref = directed['output_reference']
            decision = await self.read(decision_ref, 'observation')
            selected_moment = None
            if stage == 'frames':
                selected_moment = await self.board.append_director_moment(
                    **self.identity, revision_stamp=revision, position=index + 1,
                    chronology_context={'scene_id': intent.get('scene_id'),
                                        'chronology_ids': intent.get('evt_ids') or intent.get('chr_ids') or []},
                    decision_reference={'decision_id': decision_ref.get('artifact_id'),
                                        'reference': decision_ref}, **self.fence)
            selected_video_moments = None
            video_decision_id = None
            prepared_task = json.loads(prepared.assembled.task_json) if stage == 'clips' else None
            historical_video_replay = (stage == 'clips' and director_exists
                and prepared_task['CALL'].get('selected_moment_video_contract') != 'morpheus.selected_moment_video/v1')
            if stage == 'clips':
                if historical_video_replay:
                    # Existing paid legacy inputs are replayed exactly. They
                    # cannot be promoted into current generated-media facts,
                    # which require a durable selected-moment decision.
                    video_decision_id = None
                else:
                    from pipeline.production.video_decisions import validate_selected_moments
                    result = decision.get('envelope', decision).get('result')
                    if not isinstance(result, dict):
                        raise DirectorInputError('Video direction response has no selected-moment result')
                    available = prepared_task['CALL']['available_video_moments']
                    by_artifact = {row['artifact_reference']['artifact_id']: row for row in available}
                    by_decision = {row['decision_id']: row for row in available}
                    references = {ref['artifact_id']: ref for ref in result['references']}
                    selected_video_moments = validate_selected_moments([
                        {'decision_id': decision_id,
                         'artifact_reference': by_decision[decision_id]['artifact_reference'],
                         'role': references.get(by_decision[decision_id]['artifact_reference']['artifact_id'], {}).get('role', 'context')}
                        for decision_id in result['selected_frame_ids']
                    ], available)
                    video_decision_id = str(uuid5(UUID(self.context['run_id']),
                        'video-decision/v1:' + decision_ref['artifact_id']))
                    decision_record = {'decision_id': video_decision_id, 'reference': decision_ref}
                    if directed.get('projection_reference'):
                        decision_record['source_output_reference'] = directed['source_output_reference']
                        decision_record['projection_reference'] = directed['projection_reference']
                    await self.video_decisions.append(**self.identity, clip_id=target, position=index+1,
                        intent_sha256=digest(intent), decision_id=video_decision_id,
                        turn_attempt_id=director_id, input_reference=input_ref,
                        decision_reference=decision_record,
                        selected_moments=selected_video_moments, revision_stamp=revision, **self.fence)
            prospective_media_id = (str(uuid5(UUID(video_decision_id), 'video-render/v1'))
                if stage == 'clips' and video_decision_id else await self.attempt_id(target, 'render', revision))
            media_id = prospective_media_id
            media_exists = await self._attempt_exists(media_id) if stage != 'frames' else False
            stored_paid_request = None
            if stage == 'clips' and media_exists:
                from pipeline.directing.video_routes import validate_compiled_video_request
                # Load the paid request before repair walk so a thinner compiler
                # cannot bind an earlier decision whose timing differs.
                stored_paid_request = validate_compiled_video_request(await self._stored_request(
                    media_id, category='video', target_id=target))
            direction = decision['result'] if stage == 'frames' else decision['envelope']['result']
            request_ref = None
            if stage == 'frames' and direction['operation'] == 'reuse':
                generated_ids = {generated_artifact(row)['artifact_id']
                    for row in state['slots'] if generated_fact(row)}
                if direction['base_artifact_id'] not in generated_ids:
                    raise DirectorInputError('Reuse requires an existing generated frame artifact')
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
                    if stage == 'frames':
                        compiled = await compile_image_direction(prepared, decision)
                    else:
                        prepared_task = json.loads(prepared.assembled.task_json)
                        result = decision.get('envelope', decision).get('result')
                        available = prepared_task['CALL']['available_video_moments']
                        actual_selections = []
                        for binding in result['references']:
                            candidate = next((row for row in available
                                if row['artifact_reference']['artifact_id'] == binding['artifact_id']), None)
                            if candidate is None:
                                raise DirectorInputError('Video renderer reference is not a selected generated moment')
                            actual_selections.append(ImageSelection(candidate['artifact_reference'],
                                (candidate['decision_id'],), ('opening_anchor', 'closing_anchor', 'action_beat', 'montage_cut')))
                        board_selection = next((ImageSelection(row['reference'], tuple(row['source_ids']),
                                tuple(row['allowed_reference_roles'])) for row in prepared.selection_records
                                if row['reference']['artifact_id'] == prepared_task['BOARDS']['selected_moment_storyboard']['board']['artifact_id']), None)
                        if board_selection is None:
                            raise DirectorInputError('Video decision input lost its selected-moment storyboard')
                        render_prepared = await prepare_video_director(cloud=self.cloud,
                            project_id=self.identity['project_id'], user_id=self.identity['user_id'],
                            task=prepared_task, selections=[board_selection, *actual_selections],
                            required_visual_artifact_ids=[row.reference['artifact_id'] for row in actual_selections],
                            limits=self.limits, board_provenance_references=prepared.board_provenance_references)
                        from pipeline.directing.decision import validate_video_direction
                        decision = await validate_video_direction(render_prepared, decision)
                        selected_profile = decision['selection']['request_profile_id']
                        if selected_profile in {HIGGSFIELD_SEEDANCE_IMAGE_PROFILE, HIGGSFIELD_SEEDANCE_REFERENCE_PROFILE}:
                            from pipeline.directing.higgsfield_video_inputs import compile_signed_higgsfield_video
                            compiled = await compile_signed_higgsfield_video(cloud=self.cloud,
                                prepared=render_prepared, decision=decision,
                                project_id=self.identity['project_id'], user_id=self.identity['user_id'])
                        else:
                            compiled = await compile_video_direction(render_prepared, decision)
                request_ref = await self.put(compiled)
                settings = self.config['image'] if stage == 'frames' else next(
                    row for row in self.config['videos'] if row['request_profile_id'] == compiled['request_profile_id'])
                maximum = {'output_images': 1} if stage == 'frames' else {
                    'generated_ms': compiled.get('output_timing_policy', {}).get(
                        'maximum_returned_duration_ms', compiled['timing']['target_duration_ms']),
                    'input_images': len(compiled['references'])}
                renderer = self.renderers[stage]
                media_needs_capacity = not media_exists or await self._attempt_is_reserved(media_id)
                media_pricing = tariff(settings['tariff'])
                if stage == 'clips' and not media_exists:
                    await self._preflight_observer_budget(stage=stage, target=target,
                        revision=revision, media_id=media_id, director_id=director_id,
                        request_reference=request_ref, compiled=compiled,
                        media_maximum=media_pricing.reservation_snapshot(maximum)['maximum_micro_usd'])
                if media_needs_capacity and director_exists:
                    # Preserve mechanical image look limits before reserving
                    # another paid renderer attempt.
                    if stage == 'frames':
                        from pipeline.directing.visual_capacity import (
                            check_runtime_look_capacity,
                        )
                        await check_runtime_look_capacity(self)
                if not media_exists:
                    try:
                        await self._ensure_postpaid_affordability()
                        await renderer.reserve(**self.identity, **self.fence, usage_job_id=self.context['usage_job_id'],
                            attempt_id=media_id, target_id=target, compiled=compiled,
                            tariff=media_pricing, maximum_quantities=maximum, repair=bool(self.repair))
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
            # also the durable measured-duration source for delivery metadata.
                sampled = await derive_video_samples(cloud=self.cloud, project_id=self.identity['project_id'],
                    user_id=self.identity['user_id'], reference=artifact_ref, clip_id=target,
                    timestamps_ms=(), limits=self.limits, plan_from_measured_duration=True)
                evidence_ref = sampled['manifest']
                # Use independently decoded cloud bytes for the complete
                # delivery range. The compiled policy bounds codec padding;
                # the requested creative duration remains unchanged.
                delivery_timing = measured_video_timing(
                    compiled, sampled['evidence']['measured_media']['duration_ms'])
                observation = await self._observe_generated(stage='clips', target=target,
                    media_id=media_id, director_input_reference=input_ref,
                    artifact_reference=artifact_ref, completed=completed, total=total,
                    evidence_reference=evidence_ref, request_reference=request_ref)
                if observation['status'] != 'accepted':
                    return observation['result']
                evidence_ref = observation['evidence_reference']
            previous_id = state['slots'][index-1].get('generated_media_id') if index else None
            generated_media_id = (str(uuid5(UUID(video_decision_id), 'generated-media/v1'))
                if stage == 'clips' else self.id(target, 'generated_media', revision))
            generated = {'operation': direction.get('operation', 'generate'),
                'input_reference': input_ref, 'direction_reference': decision_ref,
                'artifact_reference': artifact_ref,
                **({'request_reference': request_ref} if request_ref else {}),
                **({'video_decision_id': video_decision_id,
                    'selected_moments': selected_video_moments} if stage == 'clips' else {}),
                **({'timing': delivery_timing,
                    'delivery': {'start_ms': delivery_timing['delivered_start_ms'],
                                 'end_ms': delivery_timing['delivered_end_ms']},
                    'measured_media': sampled['evidence']['measured_media'],
                    'video_samples_reference': evidence_ref} if stage == 'clips' else {})}
            mechanical = _mechanical_generated_record(
                generated, target_id=target, intent_sha256=digest(intent),
                predecessor_id=previous_id,
                provider_receipt={'director_attempt_id': directed['attempt']['id'] if stage == 'clips' else director_id,
                                  'media_attempt_id': media_id,
                                  'observer_attempt_id': observation['observer_attempt_id']},
                observation_reference=observation['observation_reference'],
                machine_acceptance={'format': 'morpheus.machine_generated_acceptance/v1',
                    'decision': 'accept', 'actor': 'machine', 'reviewer_user_id': None,
                    'observation_id': str(uuid5(UUID(media_id), 'observation/v1'))})
            await self._commit_observed(stage=stage, target=target,
                moment_id=selected_moment['id'] if selected_moment else None,
                generated_media_id=generated_media_id, revision=revision,
                predecessor_id=previous_id, record=mechanical, proof=observation['proof'])
            settlement = await self._settle_postpaid_operation(
                media_settlement=rendered.get('wallet_settlement') if stage != 'frames' or direction['operation'] != 'reuse' else None,
                media_attempt_id=media_id, operation_attempt_id=media_id or director_id,
                target_id=target)
            return self.result('generated', stage=stage, target_id=target, completed=completed+1, total=total,
                director_cost=settlement)
        return self.result('complete', stage=stage, completed=completed, total=total)

    async def _has_existing_clip_director_attempt(self) -> bool:
        """Find a durable attempt from the pinned lane without a clip snapshot."""
        reference = (self.context.get('refs') or {}).get('clip_lane')
        if not isinstance(reference, dict):
            return False
        lane = await self.read(reference, 'intent')
        if not isinstance(lane, dict) or not isinstance(lane.get('clip_intents'), list):
            return False
        self._clip_lane_preflight_cache = {'reference': reference, 'value': lane}
        revision = self.context['revision_stamp']
        for intent in lane['clip_intents']:
            if not isinstance(intent, dict) or not isinstance(intent.get('clip_id'), str):
                continue
            attempt = await self.attempt_id(intent['clip_id'], 'director', revision)
            if await self._attempt_exists(attempt):
                return True
        return False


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
    from pipeline.directing.av_transport import ReplicateAVTransport
    from pipeline.production.media_execution import PaidMediaExecution
    # Complete source/reference reasoning can approach the old five-minute
    # limit. Keep a finite one-hour total deadline inside the worker watchdog;
    # image URL validity covers this interval plus a five-minute margin.
    reasoning = XaiResponsesTransport(api_key=os.environ.get('XAI_API_KEY', ''), timeout_seconds=3600, maximum_response_bytes=8_000_000)
    image = ReplicateImageTransport(api_key=os.environ.get('REPLICATE_API_TOKEN', ''))
    video = VideoTransportSuite(xai_api_key=os.environ.get('XAI_API_KEY', ''),
        replicate_api_key=os.environ.get('REPLICATE_API_TOKEN', ''),
        higgsfield_api_key=os.environ.get('HF_KEY', ''))
    av_key = os.environ.get('REPLICATE_API_TOKEN', '')
    av = ReplicateAVTransport(api_key=av_key) if context['operation'] == 'clips' else None
    try:
        runtime = DirectorRuntime(persistence, context=context, config=config, project_dir=project_dir,
            reasoning_transport=reasoning,
            image_execution=PaidMediaExecution(persistence, transport=image, category='image', limits=media_limits(config)),
            video_execution=PaidMediaExecution(persistence, transport=video, category='video', limits=media_limits(config)),
            av_transport=av)
        if context['operation'] == 'prepare':
            from pipeline.directing.intent_authoring import prepare_claimed_production
            result = await prepare_claimed_production(runtime)
            return result
        result = await runtime.execute_lane(context['operation'])
        if result['status'] == 'complete':
            if context['operation'] == 'clips':
                from pipeline.production.autonomous_output import assemble
                # The lane's generated counts travel with assembly so an export
                # failure cannot report a complete lane as 0/0.
                result['assembly_reference'] = await assemble(runtime, progress=result)
        return result
    finally:
        await reasoning.aclose()
        await image.aclose()
        await video.aclose()
        if av is not None:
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

    if isinstance(exc, SupabaseRequestError) and exc.database_code in {'42703', '42883', '42P01'}:
        return ('The cloud database schema rejected a production operation. '
            'A Morpheus operator must align the deployed migration before this plan resumes.')
    cause = exc.__cause__
    if isinstance(cause, httpx.HTTPStatusError) and cause.response.status_code == 400:
        try:
            details = cause.response.json()
        except ValueError:
            details = None
        code = details.get('message') if isinstance(details, dict) and details.get('code') == 'P0001' else None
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
        from pipeline.production.clips import GeneratedMediaClipError
        from pipeline.production.output import ProductionOutputError
        from pipeline.production.runs import ProductionRunError
        if isinstance(exc, SupabaseRequestError):
            message = _cloud_failure_message(exc)
        else:
            message = str(exc)[:8000] if isinstance(exc, (DirectorInputError, HandoffContractError, VideoProfileError,
                AVAuditError, GeneratedMediaClipError, ProductionOutputError, ProductionRunError)) else type(exc).__name__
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
            # Prompt-release drift after reserve can be recovered with the same
            # durable attempt identity; no provider response is rewritten.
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
    video = VideoTransportSuite(xai_api_key=xai_key, replicate_api_key=image_key,
        higgsfield_api_key=os.environ.get('HF_KEY', ''))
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
    import sys
    code = main()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)
