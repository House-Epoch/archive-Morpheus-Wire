"""Shared paid image/video execution from durable inputs and exact wallet leases.

No provider retries, provider fallbacks, local persistence authority, or ceiling
substitution for actual cost. A response and cloud artifact precede settlement;
recovery only reads the same provider ID and reuses the same post-paid wallet.
"""
from __future__ import annotations

import asyncio
import json
from contextlib import nullcontext
from decimal import Decimal, InvalidOperation
from io import BytesIO
from pathlib import Path
from uuid import UUID

from PIL import Image, UnidentifiedImageError

from core.usage_tracking import activate_usage_context
from persistence.client import SupabaseRequestError
from pipeline.directing.media import DirectorMediaLimits, _dimensions
from pipeline.directing.paid import PaidDirectorError, ProviderHTTPFailure
from pipeline.directing.prompts import DirectorInputError
from pipeline.directing.video_samples import VideoEvidenceLimits, _decode
from pipeline.media.billing import MediaItemLease, reserve_media_item
from pipeline.production.artifacts import CloudArtifacts
from pipeline.production.board import canonical, digest
from pipeline.production.budget import ProductionBudget
from pipeline.production.media_contract import record_media_contract
from pipeline.production.tariffs import Meter, TariffSnapshot, _integer


def restore_tariff(value: dict) -> TariffSnapshot:
    return TariffSnapshot(revision=value['revision'], provider=value['provider'], model=value['model'],
        operation=value['operation'], recorded_at=value['recorded_at'],
        meters=tuple(Meter(row['name'], row['micro_usd_per_unit'], row['units_per_price']) for row in value['meters']),
        fixed_micro_usd=value['fixed_micro_usd'], surcharge_basis_points=value['surcharge_basis_points'],
        fees_and_taxes_included=value['fees_and_taxes_included'], additional_max_micro_usd=value['additional_max_micro_usd'])


class PaidMediaExecution:
    def __init__(self, persistence, *, transport, category: str, namespace='production',
            limits: VideoEvidenceLimits | None = None):
        if category not in {'image', 'video'}:
            raise PaidDirectorError('An exact installed media category is required')
        self.category, self.transport, self.client = category, transport, persistence
        self.cloud = CloudArtifacts(persistence, namespace=namespace)
        self.budget = ProductionBudget(persistence, namespace=namespace)
        self.limits = limits or VideoEvidenceLimits(DirectorMediaLimits(14, 20_000_000, 100_000_000, 40_000_000))
        self.limits.validate()

    async def _append_progressive_settlement_event(self, *, run_id: str, attempt: dict,
                                                    actual_micro_usd: int, cost_basis: str,
                                                    settled_credits: int | None) -> None:
        """Project an already-settled production media charge for live UI cost."""
        usage_job_id = str(attempt.get('usage_job_id') or '').strip()
        attempt_id = str(attempt.get('id') or '').strip()
        if not usage_job_id or not attempt_id:
            return
        try:
            UUID(str(run_id))
            UUID(usage_job_id)
            UUID(attempt_id)
        except (TypeError, ValueError):
            # Non-production callers do not have the production run contract;
            # preserve their existing RPC sequence and recovery behavior.
            return
        await self.client.rpc('morpheuswire_append_progressive_run_event', {
            'p_run_id': str(run_id),
            'p_event_id': 'media_settled:' + attempt_id,
            'p_kind': 'director_cost_settled',
            'p_operation_id': attempt_id,
            'p_usage_job_id': usage_job_id,
            'p_metadata': {
                'format': 'ms.media_cost_settled/v1',
                'settlement': {
                    'usageJobId': usage_job_id, 'attemptId': attempt_id, 'operationId': attempt_id,
                    'creditFee': int(settled_credits or 0),
                    'providerActualCostUsd': int(actual_micro_usd) / 1_000_000,
                    'costRoutes': [{'component': 'media', 'basis': cost_basis}],
                    'components': [{'component': 'media', 'mediaAttemptId': attempt_id,
                                    'creditFee': int(settled_credits or 0),
                                    'providerActualCostUsd': int(actual_micro_usd) / 1_000_000,
                                    'alreadySettled': True}],
                },
            },
        })

    def validate_request(self, value: dict, *, for_submission=False) -> dict:
        if self.category == 'image':
            from pipeline.directing.image_compile import validate_compiled_image_request
            return validate_compiled_image_request(value, for_submission=for_submission)
        from pipeline.directing.video_routes import validate_compiled_video_request
        return validate_compiled_video_request(value, for_submission=for_submission)

    def request_facts(self, request: dict) -> dict:
        if self.category == 'image':
            return {'provider': request['provider'], 'model': request['model'], 'operation': 'image',
                'revision': request['revision'], 'generated_ms': 0, 'quantities': {'output_images': 1}, 'stage': 'frames'}
        profile = request['profile']
        requested_ms = request['timing']['generated_duration_ms']
        generated_ms = request.get('output_timing_policy', {}).get('maximum_returned_duration_ms', requested_ms)
        return {'provider': profile['provider'], 'model': profile['model'], 'operation': profile['operation'],
            'revision': request['branch_revision'], 'generated_ms': generated_ms,
            'quantities': {'generated_ms': generated_ms,
                'input_images': len(request['references'])}, 'stage': 'clips',
            **({'billing_quantity_policy': request['billing_quantity_policy'],
                'output_timing_policy': request['output_timing_policy']} if request.get('billing_quantity_policy') else {})}

    async def reserve(self, *, project_id: str, user_id: str, run_id: str, attempt_id: str,
            target_id: str, compiled: dict, tariff: TariffSnapshot, maximum_quantities: dict | None = None,
            usage_job_id: str, job_id: str, fence_token: str, fence_version: int, repair: bool = False) -> dict:
        usage_job_id, job_id, fence_token = (str(UUID(value)) for value in (usage_job_id, job_id, fence_token))
        _integer(fence_version, 'fence version', positive=True)
        request = self.validate_request(compiled, for_submission=True)
        facts = self.request_facts(request)
        if (tariff.provider, tariff.model, tariff.operation) != (facts['provider'], facts['model'], facts['operation']):
            raise PaidDirectorError('Renderer tariff differs from the exact selected profile')
        quantities = facts['quantities']
        if maximum_quantities is not None and maximum_quantities != quantities:
            raise PaidDirectorError('Renderer price bounds differ from complete submitted inputs')
        # Meter checks and fees are validated before Storage or budget mutations.
        tariff.maximum_charge(quantities)
        budget = await self.budget.snapshot(project_id=project_id, user_id=user_id, run_id=run_id)
        if budget['revision_stamp'] != facts['revision'] or budget['plan']['tariff_revision'] != tariff.revision:
            raise PaidDirectorError('Renderer request or tariff is stale for the authorized run')
        artifact = await self.cloud.put(project_id=project_id, user_id=user_id,
            content=canonical(request), media_type='application/json', role='manifest')
        return await self.budget.reserve_attempt(run_id=run_id, user_id=user_id, attempt_id=attempt_id,
            target_id=target_id, category=self.category, repair=repair, request_digest=request['request_digest'],
            tariff=tariff, maximum_quantities=quantities, revision_stamp=facts['revision'],
            generated_ms=facts['generated_ms'], input_manifest=artifact.reference(), usage_job_id=usage_job_id,
            job_id=job_id, fence_token=fence_token, fence_version=fence_version)

    async def _read(self, project_id, user_id, reference, role):
        artifact, raw = await self.cloud.read(project_id=project_id, user_id=user_id,
            artifact_id=reference['artifact_id'], maximum_bytes=self.limits.images.max_total_bytes)
        if artifact.reference() != reference or artifact.role != role or artifact.media_type != 'application/json':
            raise PaidDirectorError('Paid media manifest differs from its exact cloud identity')
        return json.loads(raw)

    async def _restore(self, project_id, user_id, attempt):
        if not attempt.get('input_manifest'):
            raise PaidDirectorError('Paid renderer attempt has no durable input')
        request = self.validate_request(await self._read(project_id, user_id, attempt['input_manifest'], 'manifest'))
        facts = self.request_facts(request)
        tariff = restore_tariff(attempt['tariff_snapshot'])
        if (attempt['category'] != self.category or request['request_digest'] != attempt['request_digest']
                or facts['revision'] != attempt['revision_stamp']
                or tariff.reservation_snapshot(facts['quantities']) != attempt['tariff_snapshot']
                or (tariff.provider, tariff.model, tariff.operation) != (facts['provider'], facts['model'], facts['operation'])):
            raise PaidDirectorError('Durable media input differs from its exact paid reservation')
        return request, facts, tariff

    async def _http_diagnostic(self, project_id, user_id, ids, attempt, failure):
        if isinstance(failure, ProviderHTTPFailure):
            diagnostic = await self.cloud.put(project_id=project_id, user_id=user_id,
                content=canonical(failure.evidence), media_type='application/json', role='observation')
            return await self.budget.record_diagnostic(**ids, request_digest=attempt['request_digest'],
                diagnostic_manifest=diagnostic.reference())
        return attempt

    async def _archived_output(self, project_id, user_id, attempt, response):
        """Recover exact paid pixels from cloud before touching expiring delivery URLs."""
        found = None
        for reference in attempt.get('diagnostic_manifests', []):
            diagnostic = await self._read(project_id, user_id, reference, 'observation')
            if diagnostic.get('format') != 'ms.media_contract_diagnostic/v1':
                continue
            if (diagnostic.get('request_digest') != attempt['request_digest']
                    or response.get('id') != attempt.get('provider_request_id')):
                raise PaidDirectorError('Archived media diagnostic differs from its exact paid request')
            output, raw_ref = diagnostic['output_reference'], diagnostic['raw_artifact_reference']
            typed, pixels = await self.cloud.read(project_id=project_id, user_id=user_id,
                artifact_id=output['artifact_id'], maximum_bytes=self.limits.max_video_bytes)
            original, raw = await self.cloud.read(project_id=project_id, user_id=user_id,
                artifact_id=raw_ref['artifact_id'], maximum_bytes=self.limits.max_video_bytes)
            role = 'frame' if self.category == 'image' else 'clip'
            if (typed.reference() != output or original.reference() != raw_ref or typed.role != role
                    or original.role != role or original.media_type != 'application/octet-stream'
                    or pixels != raw or not isinstance(diagnostic.get('contract_warnings'), list)
                    or not isinstance(diagnostic.get('observed'), dict)):
                raise PaidDirectorError('Archived typed and original paid pixels or contract evidence differ')
            current = {'raw': raw, 'diagnostic': diagnostic, 'diagnostic_reference': reference}
            if found is not None and found != current:
                raise PaidDirectorError('Multiple different archived media contracts require reconciliation')
            found = current
        return found

    async def _attribute_settled_wallet(self, *, project_id, user_id, run_id, attempt,
            output_reference, diagnostic_reference, response_reference, job_id, fence_token, fence_version):
        binding = attempt.get('media_wallet')
        if not binding:
            return
        rows = await self.client.select_rows('morpheuswire_media_item_charges', filters={
            'id': 'eq.' + binding['item_charge_id'], 'project_id': 'eq.' + project_id,
            'user_id': 'eq.' + user_id, 'limit': '2'})
        if len(rows) != 1:
            raise PaidDirectorError('Exact original media wallet required for usage attribution')
        wallet = rows[0]
        if wallet.get('status') != 'settled' or wallet.get('usage_job_id') is not None:
            return
        # A terminal retry can reuse job_id while replacing the queue payload.
        # PostgreSQL resolves and later rechecks the unique original lifetime.
        resolved = await self.client.rpc('morpheuswire_resolve_original_media_usage',
            ProductionBudget._ids(run_id, user_id, attempt['id']))
        expected = {'format': 'ms.original_media_usage/v1', 'run_id': run_id, 'attempt_id': attempt['id'],
            'project_id': project_id, 'owner_user_id': user_id, 'original_job_id': attempt['job_id']}
        if (not isinstance(resolved, dict) or any(resolved.get(key) != value for key, value in expected.items())
                or not resolved.get('usage_job_id')):
            raise PaidDirectorError('Original media usage resolution differs from the exact paid identity')
        usage = str(UUID(resolved['usage_job_id']))
        await self.client.rpc('morpheuswire_attribute_settled_media_usage', {
            **ProductionBudget._ids(run_id, user_id, attempt['id']), 'p_original_job_id': str(UUID(attempt['job_id'])),
            'p_usage_job_id': str(UUID(usage)), 'p_request_digest': attempt['request_digest'],
            'p_provider_request_id': attempt['provider_request_id'], 'p_output_reference': output_reference,
            'p_diagnostic_reference': diagnostic_reference, 'p_response_reference': response_reference,
            'p_job_id': str(UUID(job_id)), 'p_fence_token': str(UUID(fence_token)), 'p_fence_version': fence_version})

    async def _wallet(self, *, project_id, user_id, run_id, attempt, project_dir, stage, facts):
        """Restore the same lease without calling the legacy release/retry path."""
        if Path(project_dir).name != project_id or stage != facts['stage']:
            raise PaidDirectorError('Wallet scope differs from the cloud project or media stage')
        binding = attempt.get('media_wallet')
        filters = {'project_id': 'eq.'+project_id, 'user_id': 'eq.'+user_id,
            'item_id': 'eq.'+attempt['target_id'], 'input_hash': 'eq.'+attempt['request_digest'],
            'metadata->>production_attempt_id': 'eq.'+attempt['id'], 'limit': '2'}
        if binding:
            filters['id'] = 'eq.'+binding['item_charge_id']
        rows = await self.client.select_rows('morpheuswire_media_item_charges', filters=filters)
        if len(rows) > 1:
            raise PaidDirectorError('Ambiguous wallet attempt binding; operator reconciliation required')
        if rows:
            row = rows[0]
            if (row['status'] not in {'reserved', 'settled'} or row['provider'] != facts['provider']
                    or row['model'] != facts['model'] or row['stage'] != stage
                    or attempt.get('usage_job_id') and row.get('usage_job_id') != attempt['usage_job_id']
                    or binding and row['status'] == 'reserved' and row.get('lease_token') != binding['lease_token']):
                raise PaidDirectorError('Existing media wallet lease changed; no second provider call allowed')
            lease = MediaItemLease(enabled=True, should_execute=row['status'] == 'reserved',
                item_charge_id=row['id'], lease_token=(binding or {}).get('lease_token') or row.get('lease_token') or '',
                item_id=attempt['target_id'], stage=stage, max_cost_usd=float(row['max_cost_usd']),
                metadata=row.get('metadata') or {}, _closed=row['status'] == 'settled')
        elif binding or attempt.get('provider_request_id') or attempt['status'] != 'reserved':
            raise PaidDirectorError('Paid request wallet binding unavailable; preserve receipt for operator reconciliation')
        else:
            authorization = await self.client.get_media_execution_authorization(project_id, stage,
                authoring_revision=facts['revision']['story_revision'], production_run_id=run_id)
            metadata = (authorization or {}).get('metadata') or {}
            if (not authorization or authorization.get('actor_id') != user_id
                    or authorization.get('project_id') != project_id or authorization.get('stage') != stage
                    or authorization.get('status') != 'authorized'
                    or authorization.get('authoring_revision') != facts['revision']['story_revision']
                    or metadata.get('mode') != 'ms.director'
                    or metadata.get('production_run_id') != run_id
                    or metadata.get('budget_revision') != attempt['revision_stamp']['budget_revision']):
                raise PaidDirectorError('A current media grant for this exact production run and budget is required')
            # A fresh worker may carry another usage in its context. New media
            # attempts already own their immutable original usage at creation.
            usage_scope = (activate_usage_context(project_id=project_id, user_id=user_id,
                usage_job_id=str(UUID(attempt['usage_job_id'])), run_id='frame_generation' if stage=='frames' else 'video_generation',
                team_id=None, billing_item_id=None) if attempt.get('usage_job_id') else nullcontext())
            with usage_scope:
                lease = await reserve_media_item(project_dir=project_dir, stage=stage, item_id=attempt['target_id'],
                    input_hash=attempt['request_digest'], provider=facts['provider'], model=facts['model'],
                    max_cost_usd=attempt['maximum_micro_usd']/1_000_000, durable_artifact_path=None,
                    recover_interrupted_reservation=False,
                    metadata={'production_attempt_id': attempt['id'], 'production_run_id': run_id,
                        'mode': 'ms.director',
                        'budget_revision': attempt['revision_stamp']['budget_revision'],
                        'request_digest': attempt['request_digest']})
        if not lease.enabled or not lease.item_charge_id:
            raise PaidDirectorError('Paid media requires the live per-item wallet; legacy billing is ineligible')
        if not binding:
            if not lease.should_execute or not lease.lease_token:
                raise PaidDirectorError('A new production attempt cannot reuse a settled wallet item')
            attempt = await self.client.rpc('morpheuswire_bind_production_media_wallet', {
                **ProductionBudget._ids(run_id, user_id, attempt['id']),
                'p_item_charge_id': str(UUID(lease.item_charge_id)), 'p_lease_token': str(UUID(lease.lease_token))})
        return lease, attempt

    def _output_url(self, response):
        if self.category == 'video':
            value = response.get('video') or {}
            if isinstance(value, dict) and value.get('url'):
                return value['url']
        output = response.get('output')
        if isinstance(output, str):
            return output
        if isinstance(output, list) and len(output) == 1 and isinstance(output[0], str):
            return output[0]
        return None

    async def inspect_output(self, raw, *, include_frame_rate=False, include_track_timing=False):
        if self.category == 'image':
            def inspect():
                try:
                    with Image.open(BytesIO(raw)) as image:
                        media_type = {'PNG': 'image/png', 'JPEG': 'image/jpeg', 'WEBP': 'image/webp'}.get(image.format)
                except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
                    raise PaidDirectorError('Provider image bytes are unreadable') from None
                if media_type is None:
                    raise PaidDirectorError('Provider image format is outside the installed decoder')
                width, height = _dimensions(raw, media_type, self.limits.images.max_pixels)
                return {'media_type': media_type, 'role': 'frame', 'generated_ms': 0, 'width': width, 'height': height}
            return await asyncio.to_thread(inspect)
        measured, _ = await asyncio.to_thread(_decode, raw, (), self.limits,
            include_frame_rate=include_frame_rate, include_track_timing=include_track_timing)
        if include_frame_rate:
            try:
                measured, _ = await asyncio.to_thread(_decode, raw, (), self.limits,
                    include_frame_rate=True, full_stream_decode=True, include_track_timing=include_track_timing)
            except DirectorInputError:
                # Retain a valid measured header and actual invoice for money
                # reconciliation, but never accept corrupt or undecodable media.
                measured['full_stream_decode_passed'] = False
        return {'media_type': 'video/mp4', 'role': 'clip', 'generated_ms': measured['duration_ms'], 'measured_media': measured}

    def _observed_cost(self, *, response, facts, tariff, observed):
        usage = response.get('usage')
        ticks = usage.get('cost_in_usd_ticks') if isinstance(usage, dict) else None
        if facts['provider'] == 'xai' and type(ticks) is int and ticks >= 0:
            return _integer((ticks + 9999)//10000, 'actual provider micro-USD'), 'provider_invoice'
        if not tariff.fees_and_taxes_included or tariff.additional_max_micro_usd not in {None, 0}:
            return None, 'unobserved_fees_or_invoice'
        quantities = {'output_images': 1} if self.category == 'image' else {
            'generated_ms': observed['generated_ms'], 'input_images': facts['quantities']['input_images']}
        if self.category == 'video' and facts['provider'] == 'higgsfield':
            # Public lifecycle responses do not report the account's billed
            # amount. A tariff estimate can reserve funds, but cannot prove
            # actual cost for settlement.
            return None, 'higgsfield_actual_invoice_unavailable'
        if self.category == 'video' and facts['provider'] == 'replicate' and facts['model'] == 'bytedance/seedance-2.5':
            # Replicate's current billingConfig explicitly names this metric.
            # AAC/container padding is delivered media, never billable seconds.
            metrics, submitted = response.get('metrics') or {}, response.get('input') or {}
            if not isinstance(metrics, dict) or not isinstance(submitted, dict):
                return None, 'unobserved_seedance_billable_metric'
            try:
                seconds = Decimal(str(metrics['video_output_duration_seconds']))
            except (KeyError, InvalidOperation):
                return None, 'unobserved_seedance_billable_metric'
            if (not seconds.is_finite() or seconds <= 0 or seconds * 1000 != int(seconds * 1000)
                    or metrics.get('model_variant') != 'non_video_in' or metrics.get('resolution_target') != '480p'
                    or submitted.get('resolution') != '480p' or submitted.get('reference_videos')
                    or seconds != submitted.get('duration')):
                return None, 'seedance_billing_metric_or_tier_mismatch'
            policy = facts.get('billing_quantity_policy')
            if policy and seconds > policy['maximum_metric_quantity']:
                return None, 'seedance_billing_metric_exceeds_authorized_quantity'
            measured = observed.get('measured_media') or {}
            if policy and (measured.get('full_stream_decode_passed') is not True
                    or measured.get('frame_rate') != '24/1'
                    or type(measured.get('motion_duration_ms')) is not int
                    or not int(seconds*1000) <= measured['motion_duration_ms'] <= int(seconds*1000)+42):
                return None, 'seedance_billing_metric_requires_decoded_motion_evidence'
            quantities['generated_ms'] = int(seconds * 1000)
            return tariff.maximum_charge(quantities), 'observed_units_at_authorized_fee_inclusive_tariff'
        if self.category == 'video' and facts['provider'] == 'xai':
            # Reconcile the billed provider interval with independent decode.
            try:
                provider_ms = Decimal(str(response['video']['duration'])) * 1000
            except (KeyError, TypeError, InvalidOperation):
                return None, 'unobserved_provider_duration'
            if not provider_ms.is_finite() or provider_ms != observed['generated_ms']:
                return None, 'provider_duration_differs_from_measured_output'
        return tariff.maximum_charge(quantities), 'observed_units_at_authorized_fee_inclusive_tariff'

    async def _settled_seedance_cost(self, *, project_id, user_id, attempt, request, artifact, response_reference):
        """Finish an interrupted historical settlement at its already-paid amount.

        The named-metric correction is append-only after the original budget and
        usage settle; it must not change an already-debited wallet mid-recovery.
        """
        if (request.get('billing_quantity_policy') or request.get('profile', {}).get('model') != 'bytedance/seedance-2.5'
                or not attempt.get('media_wallet')):
            return None
        rows = await self.client.select_rows('morpheuswire_media_item_charges', filters={
            'id': 'eq.'+attempt['media_wallet']['item_charge_id'], 'project_id': 'eq.'+project_id,
            'user_id': 'eq.'+user_id, 'limit': '2'})
        if len(rows) != 1 or rows[0]['status'] != 'settled':
            return None
        row, metadata = rows[0], rows[0].get('metadata') or {}
        if (row.get('provider_request_id') != attempt['provider_request_id']
                or row.get('input_hash') != attempt['request_digest']
                or row.get('artifact_content_hash') != artifact.sha256
                or metadata.get('production_attempt_id') != attempt['id']
                or metadata.get('cloud_artifact') != artifact.reference()
                or metadata.get('response_reference') != response_reference
                or metadata.get('cost_basis') != 'observed_units_at_authorized_fee_inclusive_tariff'):
            raise PaidDirectorError('Historical settled Seedance wallet requires exact paid artifact and response evidence')
        try:
            amount = Decimal(str(row['actual_cost_usd'])) * 1_000_000
        except (KeyError, InvalidOperation):
            raise PaidDirectorError('Historical settled Seedance wallet amount is unavailable') from None
        if not amount.is_finite() or amount < 0 or amount != int(amount):
            raise PaidDirectorError('Historical settled Seedance wallet amount is not exact micro-USD')
        return int(amount), metadata['cost_basis']

    async def execute(self, *, project_id: str, user_id: str, run_id: str, attempt_id: str,
            project_dir: Path | str, stage: str, job_id: str, fence_token: str, fence_version: int) -> dict:
        await self.budget.snapshot(project_id=project_id, user_id=user_id, run_id=run_id)
        ids = {'run_id': str(UUID(run_id)), 'user_id': str(UUID(user_id)), 'attempt_id': str(UUID(attempt_id))}
        recovered = await self.budget.recover_attempt(**ids)
        attempt = recovered['attempt']
        if attempt['category'] != self.category:
            raise PaidDirectorError('Attempt belongs to a different media category')
        if attempt['status'] == 'complete':
            if attempt.get('artifact_id'):
                artifact, _ = await self.cloud.read(project_id=project_id, user_id=user_id,
                    artifact_id=attempt['artifact_id'], maximum_bytes=self.limits.max_video_bytes)
                warnings = []
                matched_diagnostic = False
                for reference in attempt.get('diagnostic_manifests', []):
                    diagnostic = await self._read(project_id, user_id, reference, 'observation')
                    if (diagnostic.get('format') == 'ms.media_contract_diagnostic/v1'
                            and diagnostic.get('output_reference') == artifact.reference()):
                        matched_diagnostic = True
                        warnings.extend(diagnostic['contract_warnings'])
                        await record_media_contract(self.client, run_id=run_id, user_id=user_id, attempt_id=attempt_id,
                            request_digest=attempt['request_digest'], output_reference=artifact.reference(),
                            diagnostic_reference=reference, contract_warnings=diagnostic['contract_warnings'],
                            namespace=self.cloud.namespace)
                if not matched_diagnostic:
                    return {'status': 'needs_input', 'attempt': attempt, 'output_reference': artifact.reference(),
                        'reason': 'exact_media_contract_diagnostic_required', 'contract_warnings': []}
                return {'status': 'delivered_with_warnings' if warnings else 'delivered' if attempt['outcome'] == 'delivered' else 'provider_failed',
                    'attempt': attempt, 'output_reference': artifact.reference(), 'contract_warnings': warnings}
            return {'status': 'provider_failed', 'attempt': attempt}
        if recovered['action'] in {'cancel_stale_reservation', 'operator_reconciliation', 'no_submission'}:
            return {'status': recovered['action'], 'attempt': attempt}
        transport = (self.transport.for_provider(attempt['tariff_snapshot']['provider'])
            if hasattr(self.transport, 'for_provider') else self.transport)
        # Read a bought result before checking authoring or wallet availability.
        if attempt.get('response_manifest'):
            response = await self._read(project_id, user_id, attempt['response_manifest'], 'observation')
        elif attempt.get('provider_request_id'):
            try:
                if attempt['tariff_snapshot']['provider'] == 'higgsfield':
                    response = await transport.recover(attempt['provider_request_id'], receipt=attempt.get('receipt'))
                else:
                    response = await transport.recover(attempt['provider_request_id'])
            except (PaidDirectorError, ProviderHTTPFailure) as exc:
                attempt = await self._http_diagnostic(project_id, user_id, ids, attempt, exc)
                return {'status': 'awaiting_same_response', 'attempt': attempt, 'reason': type(exc).__name__}
        else:
            request, facts, _ = await self._restore(project_id, user_id, attempt)
            # A request reserved before a profile retirement may be recovered,
            # but it cannot acquire a wallet or a submitting marker now.
            self.validate_request(request, for_submission=True)
            if facts['provider'] == 'higgsfield':
                from pipeline.directing.higgsfield_video_inputs import require_higgsfield_input_lifetime, verify_higgsfield_source_origin
                try:
                    await verify_higgsfield_source_origin(self.cloud.client.settings.url)
                    require_higgsfield_input_lifetime(request, origin=self.cloud.client.settings.url)
                except DirectorInputError:
                    return {'status': 'operator_reconciliation', 'attempt': attempt,
                        'reason': 'higgsfield_original_input_urls_unavailable'}
            lease, attempt = await self._wallet(project_id=project_id, user_id=user_id, run_id=run_id,
                attempt=attempt, project_dir=project_dir, stage=stage, facts=facts)
            begun = await self.client.rpc('morpheuswire_begin_media_request', {
                **ProductionBudget._ids(run_id, user_id, attempt_id), 'p_job_id': str(UUID(job_id)),
                'p_fence_token': str(UUID(fence_token)), 'p_fence_version': fence_version,
                'p_request_digest': attempt['request_digest']})
            if not begun['may_submit']:
                return {'status': 'submission_already_started', 'attempt': begun['attempt']}
            attempt = begun['attempt']
            compiled_request_text = None
            if facts['provider'] == 'higgsfield':
                manifest_artifact, manifest_bytes = await self.cloud.read(project_id=project_id,
                    user_id=user_id, artifact_id=attempt['input_manifest']['artifact_id'],
                    maximum_bytes=self.limits.images.max_total_bytes)
                if (manifest_artifact.reference() != attempt['input_manifest']
                        or manifest_artifact.role != 'manifest'
                        or manifest_bytes != canonical(request)):
                    raise PaidDirectorError('Higgsfield source is not the exact immutable compiled request')
                compiled_request_text = manifest_bytes.decode('utf-8')

            async def register_higgsfield_intent(intent, source_text, body_text):
                if facts['provider'] != 'higgsfield' or source_text != compiled_request_text:
                    raise PaidDirectorError('Higgsfield intent source differs from the original attempt manifest')
                return await self.budget.register_higgsfield_submission_intent(
                    attempt_id=attempt['id'], job_id=job_id, fence_token=fence_token,
                    fence_version=fence_version, intent=intent,
                    compiled_request_text=source_text, request_body_text=body_text)

            async def authorize_higgsfield_replay(intent):
                if facts['provider'] != 'higgsfield':
                    raise PaidDirectorError('Replay authority is available only for Higgsfield')
                try:
                    await verify_higgsfield_source_origin(self.cloud.client.settings.url)
                    require_higgsfield_input_lifetime(request, origin=self.cloud.client.settings.url)
                except DirectorInputError as exc:
                    raise PaidDirectorError(str(exc)) from None
                return await self.budget.authorize_higgsfield_submission_replay(
                    attempt_id=attempt['id'], job_id=job_id, fence_token=fence_token,
                    fence_version=fence_version, intent=intent)

            async def received_identity(identity, *, receipt=None):
                nonlocal attempt
                if facts['provider'] == 'higgsfield':
                    result = await self.budget.record_higgsfield_submission_receipt(
                        attempt_id=attempt['id'], job_id=job_id, fence_token=fence_token,
                        fence_version=fence_version, provider_receipt=receipt)
                    if (not isinstance(result, dict) or result.get('recorded') is not True
                            or result.get('provider_request_id') != identity):
                        raise PaidDirectorError('Higgsfield purchase identity was not durably recorded')
                    attempt['provider_request_id'] = identity
                    attempt['receipt'] = {**attempt.get('receipt', {}), **receipt}
                    return result
                stored = {'provider': facts['provider'], 'model': facts['model'],
                        'operation': facts['operation'], 'request_id': identity,
                        'response_digest': digest({'request_id': identity, 'request_digest': attempt['request_digest']})}
                if receipt is not None:
                    raise PaidDirectorError('Only the exact Higgsfield receipt RPC may persist lifecycle URLs')
                attempt = await self.budget.record_receipt(**ids, request_digest=attempt['request_digest'],
                    provider_request_id=identity, receipt=stored)
            try:
                submit_options = {'on_identity': received_identity}
                if facts['provider'] == 'higgsfield':
                    submit_options.update(register_intent=register_higgsfield_intent,
                        authorize_replay=authorize_higgsfield_replay,
                        compiled_request_text=compiled_request_text)
                with lease.usage_context():
                    response = await transport.submit(request, **submit_options)
            except (PaidDirectorError, ProviderHTTPFailure) as exc:
                attempt = await self._http_diagnostic(project_id, user_id, ids, attempt, exc)
                return {'status': 'awaiting_same_response' if attempt.get('provider_request_id') else 'operator_reconciliation',
                    'attempt': attempt, 'reason': type(exc).__name__}
            if response.get('status') == 'reconcile_required':
                return {'status': 'operator_reconciliation', 'attempt': attempt,
                    'reason': 'higgsfield_request_id_saved_without_safe_recovery_url'}
        if response.get('id') != attempt.get('provider_request_id'):
            raise PaidDirectorError('Provider result identity differs from its durable paid receipt')
        status = response.get('status')
        if status not in {'done', 'succeeded', 'failed', 'canceled', 'cancelled', 'expired'}:
            return {'status': 'awaiting_same_response', 'attempt': attempt}
        raw_response = await self.cloud.put(project_id=project_id, user_id=user_id,
            content=canonical(response), media_type='application/json', role='observation')
        attempt = await self.budget.record_response(**ids, request_digest=attempt['request_digest'],
            provider_request_id=response['id'], response_manifest=raw_response.reference())
        archived = await self._archived_output(project_id, user_id, attempt, response)
        url = self._output_url(response)
        if archived is None and not url:
            # No zero-cost assumption for a provider rejection. The immutable
            # response survives for invoice reconciliation and explicit retry.
            return {'status': 'awaiting_actual_cost' if status in {'failed','canceled','cancelled','expired'} else 'needs_input',
                'attempt': attempt, 'response_reference': raw_response.reference()}
        if archived is not None:
            raw = archived['raw']
        else:
            try:
                if attempt['tariff_snapshot']['provider'] == 'higgsfield':
                    raw = await transport.fetch(url, request_id=attempt['provider_request_id'],
                        receipt=attempt['receipt'])
                else:
                    raw = await transport.fetch(url)
            except (PaidDirectorError, ProviderHTTPFailure) as exc:
                return {'status': 'awaiting_same_artifact', 'attempt': attempt,
                    'response_reference': raw_response.reference(), 'reason': type(exc).__name__}
        # Persist paid bytes before decode. Invalid bytes remain an observable
        # purchased artifact, never permission to create another provider call.
        artifact = await self.cloud.put(project_id=project_id, user_id=user_id, content=raw,
            media_type='application/octet-stream',
            role='frame' if self.category == 'image' else 'clip', source_request_id=response['id'])
        common = {'attempt': attempt, 'output_reference': artifact.reference(), 'response_reference': raw_response.reference()}
        try:
            request, facts, tariff = await self._restore(project_id, user_id, attempt)
            observed = (await self.inspect_output(raw, include_frame_rate=True, include_track_timing=True)
                if request.get('billing_quantity_policy') else await self.inspect_output(raw, include_frame_rate=True)
                if request.get('output_quality_policy') else await self.inspect_output(raw))
        except (ValueError, PaidDirectorError) as exc:
            return {'status': 'delivered_with_warnings', **common, 'reason': type(exc).__name__}
        if response.get('model') != facts['model']:
            return {'status': 'delivered_with_warnings', **common, 'reason': 'provider_model_changed'}
        # The raw immutable blob precedes decoding. A separate typed artifact
        # preserves the same bytes without claiming the requested format won.
        source = artifact
        artifact = await self.cloud.put(project_id=project_id, user_id=user_id, content=raw,
            media_type=observed['media_type'], role=observed['role'], source_request_id=response['id'])
        warnings = []
        if self.category == 'image':
            requested_type = {'png': 'image/png', 'jpg': 'image/jpeg'}[request['payload']['input']['output_format']]
            if requested_type != observed['media_type']:
                warnings.append({'code': 'provider_output_format_mismatch',
                    'requested_media_type': requested_type, 'actual_media_type': observed['media_type']})
        elif request.get('output_timing_policy'):
            from pipeline.directing.video_routes import (
                VideoProfileError,
                measured_video_timing,
            )
            try:
                measured_video_timing(request, observed['generated_ms'])
            except VideoProfileError:
                warnings.append({'code': 'provider_output_duration_outside_policy',
                    'actual_duration_ms': observed['generated_ms'], 'policy': request['output_timing_policy']})
        if self.category == 'video':
            from pipeline.directing.video_routes import video_quality_warnings
            warnings.extend(video_quality_warnings(request, observed.get('measured_media', {})))
        if archived is not None and (archived['diagnostic']['observed'] != observed
                or archived['diagnostic']['contract_warnings'] != warnings
                or archived['diagnostic']['output_reference'] != artifact.reference()
                or archived['diagnostic']['raw_artifact_reference'] != source.reference()):
            raise PaidDirectorError('Reproduced cloud media contract differs from its immutable archive')
        common.update(output_reference=artifact.reference(), raw_artifact_reference=source.reference(), contract_warnings=warnings)
        diagnostic = await self.cloud.put(project_id=project_id, user_id=user_id, media_type='application/json',
            role='observation', content=canonical({'format': 'ms.media_contract_diagnostic/v1',
                'request_digest': attempt['request_digest'], 'raw_artifact_reference': source.reference(),
                'output_reference': artifact.reference(), 'contract_warnings': warnings, 'observed': observed}))
        attempt = await self.budget.record_diagnostic(**ids, request_digest=attempt['request_digest'],
            diagnostic_manifest=diagnostic.reference())
        common['attempt'] = attempt
        await record_media_contract(self.client, run_id=run_id, user_id=user_id, attempt_id=attempt_id,
            request_digest=attempt['request_digest'], output_reference=artifact.reference(),
            diagnostic_reference=diagnostic.reference(), contract_warnings=warnings, namespace=self.cloud.namespace)
        settled_cost = await self._settled_seedance_cost(project_id=project_id, user_id=user_id, attempt=attempt,
            request=request, artifact=artifact, response_reference=raw_response.reference())
        cost, cost_basis = settled_cost or self._observed_cost(response=response, facts=facts, tariff=tariff, observed=observed)
        if cost is None:
            return {'status': 'awaiting_actual_cost', **common, 'reason': cost_basis}
        try:
            lease, attempt = await self._wallet(project_id=project_id, user_id=user_id, run_id=run_id,
                attempt=attempt, project_dir=project_dir, stage=stage, facts=facts)
            wallet_result = await lease.settle(actual_cost_usd=cost/1_000_000,
                provider_request_id=response['id'], artifact_content_hash=artifact.sha256,
                metadata={'production_attempt_id': attempt_id, 'cloud_artifact': artifact.reference(),
                    'response_reference': raw_response.reference(), 'cost_basis': cost_basis})
        except Exception as exc:  # noqa: BLE001 - bare-except-ok: persisted paid artifacts survive uncertain wallet outcomes
            return {'status': 'awaiting_wallet_settlement', **common, 'reason': type(exc).__name__}
        try:
            await self._attribute_settled_wallet(project_id=project_id, user_id=user_id, run_id=run_id, attempt=attempt,
                output_reference=artifact.reference(), diagnostic_reference=diagnostic.reference(),
                response_reference=raw_response.reference(), job_id=job_id, fence_token=fence_token, fence_version=fence_version)
            # Wallet settlement is idempotent. If this budget RPC fails, recovery
            # sees the same settled wallet and cannot debit it a second time.
            production_usage_job_id = attempt.get('usage_job_id')
            attempt = await self.client.rpc('morpheuswire_settle_media_request', {
                **ProductionBudget._ids(run_id, user_id, attempt_id), 'p_actual_micro_usd': cost,
                'p_job_id': str(UUID(job_id)), 'p_fence_token': str(UUID(fence_token)),
                'p_fence_version': fence_version,
                'p_actual_generated_ms': observed['generated_ms'], 'p_artifact_id': artifact.artifact_id,
                'p_terminal_receipt': {'request_id': response['id'], 'status': 'succeeded',
                    'response_digest': raw_response.sha256, 'actual_micro_usd': cost,
                    'actual_generated_ms': observed['generated_ms']}, 'p_cost_basis': cost_basis,
                'p_provider_cost_ticks': (response.get('usage') or {}).get('cost_in_usd_ticks') if cost_basis == 'provider_invoice' else None})
            await self._append_progressive_settlement_event(run_id=run_id,
                attempt={**attempt, 'usage_job_id': attempt.get('usage_job_id') or production_usage_job_id},
                actual_micro_usd=cost, cost_basis=cost_basis,
                settled_credits=(wallet_result or {}).get('settled_credits'))
        except SupabaseRequestError as exc:
            if exc.database_code not in {'55P03', '40001'}:
                raise
            return {'status': 'awaiting_wallet_settlement', **common, 'reason': 'database_transaction_retry'}
        return {'status': 'delivered_with_warnings' if warnings else 'delivered',
            'attempt': attempt, 'output_reference': artifact.reference(), 'contract_warnings': warnings,
            'response_reference': raw_response.reference(), 'wallet_settlement': wallet_result,
            'cost_basis': cost_basis, 'measured_media': observed.get('measured_media')}


class PaidVideoExecution(PaidMediaExecution):
    def __init__(self, persistence, **kwargs):
        super().__init__(persistence, category='video', **kwargs)


class PaidImageExecution(PaidMediaExecution):
    def __init__(self, persistence, **kwargs):
        super().__init__(persistence, category='image', **kwargs)
