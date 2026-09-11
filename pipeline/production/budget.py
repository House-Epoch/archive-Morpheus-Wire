"""MS budget transaction client; Supabase is the only execution authority.

No retry submits to a provider here. A caller must obey ``may_submit`` and
persist its receipt before downloading. An uncertain RPC result is recovered
by the same attempt ID, never by creating a replacement request.
"""
from __future__ import annotations

from collections.abc import Mapping
from uuid import UUID

from pipeline.production.artifacts import CloudArtifacts
from pipeline.production.tariffs import TariffSnapshot, _integer
from pipeline.storyatom.contracts import contract_call


class ProductionBudget:
    def __init__(self, persistence, *, namespace: str = 'production'):
        self.artifacts = CloudArtifacts(persistence, namespace=namespace)
        self.client = persistence

    @staticmethod
    def _ids(run_id: str, user_id: str, attempt_id: str | None = None) -> dict:
        result = {'p_run_id': str(UUID(run_id)), 'p_owner_user_id': str(UUID(user_id))}
        if attempt_id is not None:
            result['p_attempt_id'] = str(UUID(attempt_id))
        return result

    async def create(self, *, project_id: str, user_id: str, run_id: str,
                     plan: dict, revision_stamp: dict) -> dict:
        await self.artifacts.authorize(project_id, user_id)
        from pipeline.production.spend_envelope import validate_spend_authorization
        validate_spend_authorization(plan)
        await contract_call({'operation': 'validate', 'type': 'RevisionStamp', 'value': revision_stamp})
        if plan['budget_revision'] != revision_stamp['budget_revision']:
            raise ValueError('Budget revision must match the frozen production revisions')
        return await self.client.rpc('morpheuswire_create_production_budget', {
            **self._ids(run_id, user_id), 'p_project_id': project_id,
            'p_plan': plan, 'p_revision_stamp': revision_stamp,
        })

    async def revise(self, *, run_id: str, user_id: str, expected_revision_stamp: dict,
                     plan: dict, revision_stamp: dict) -> dict:
        """Change numeric caps atomically without erasing prior authorization.

        Coverage, tariff and accepted-board changes have separate ownership.
        Existing submitted attempts keep their old receipts and holds; old
        unsubmitted attempts must be canceled before replacement reservation.
        """
        for stamp in (expected_revision_stamp, revision_stamp):
            await contract_call({'operation': 'validate', 'type': 'RevisionStamp', 'value': stamp})
        from pipeline.production.spend_envelope import validate_spend_authorization
        validate_spend_authorization(plan)
        if plan['budget_revision'] != revision_stamp['budget_revision']:
            raise ValueError('Budget revision must match the frozen production revisions')
        return await self.client.rpc('morpheuswire_revise_production_budget', {
            **self._ids(run_id, user_id), 'p_expected_revision_stamp': expected_revision_stamp,
            'p_plan': plan, 'p_revision_stamp': revision_stamp,
        })

    async def reserve_attempt(self, *, run_id: str, user_id: str, attempt_id: str,
                              target_id: str, category: str, repair: bool,
                              request_digest: str, tariff: TariffSnapshot,
                              maximum_quantities: Mapping[str, int],
                              revision_stamp: dict, generated_ms: int = 0,
                              purpose: str = 'normal', input_manifest: dict | None = None,
                              usage_job_id: str | None = None, job_id: str | None = None,
                              fence_token: str | None = None, fence_version: int | None = None) -> dict:
        snapshot = tariff.reservation_snapshot(maximum_quantities)
        await contract_call({'operation': 'validate', 'type': 'RevisionStamp', 'value': revision_stamp})
        _integer(generated_ms, 'generated duration', positive=category == 'video')
        if category not in {'image', 'video', 'agent'} or type(repair) is not bool:
            raise ValueError('Explicit production category and repair classification required')
        if category != 'video' and generated_ms:
            raise ValueError('Only video attempts reserve generated duration')
        # A duration-priced route cannot price one bound and reserve a smaller
        # duration against the run limit. Other route dimensions remain exact.
        if 'generated_ms' in maximum_quantities and maximum_quantities['generated_ms'] != generated_ms:
            raise ValueError('Tariff and run duration bounds must agree')
        payload = {
            **self._ids(run_id, user_id, attempt_id), 'p_target_id': target_id,
            'p_category': category, 'p_repair': repair, 'p_request_digest': request_digest,
            'p_tariff_snapshot': snapshot, 'p_revision_stamp': revision_stamp,
            'p_maximum_micro_usd': snapshot['maximum_micro_usd'], 'p_generated_ms': generated_ms,
            'p_purpose': purpose,
        }
        if input_manifest is not None:
            await self._manifest(run_id, user_id, input_manifest, 'manifest')
            payload['p_input_manifest'] = dict(input_manifest)
        rpc = 'morpheuswire_reserve_production_request' if input_manifest is not None else 'morpheuswire_reserve_production_attempt'
        if usage_job_id is not None:
            if input_manifest is None:
                raise ValueError('Director usage attribution requires durable input')
            payload['p_usage_job_id'] = str(UUID(usage_job_id))
            if category in {'image', 'video'}:
                _integer(fence_version, 'fence version', positive=True)
                payload.update(p_job_id=str(UUID(job_id)), p_fence_token=str(UUID(fence_token)), p_fence_version=fence_version)
                rpc = 'morpheuswire_reserve_media_request'
            else:
                rpc = 'morpheuswire_reserve_director_request'
        return await self.client.rpc(rpc, payload)

    async def begin_submission(self, *, run_id: str, user_id: str, attempt_id: str,
                               job_id: str, fence_token: str, fence_version: int,
                               request_digest: str, require_input: bool = False, require_usage: bool = False) -> dict:
        _integer(fence_version, 'fence version', positive=True)
        rpc = ('morpheuswire_begin_director_request' if require_usage else
               'morpheuswire_begin_production_request' if require_input else 'morpheuswire_begin_production_submission')
        return await self.client.rpc(rpc, {
            **self._ids(run_id, user_id, attempt_id), 'p_job_id': str(UUID(job_id)),
            'p_fence_token': str(UUID(fence_token)), 'p_fence_version': fence_version,
            'p_request_digest': request_digest,
        })

    async def _manifest(self, run_id: str, user_id: str, reference: dict, role: str) -> None:
        rows = await self.client.select_rows('morpheuswire_production_budgets', filters={
            'id': 'eq.'+str(UUID(run_id)), 'owner_user_id': 'eq.'+str(UUID(user_id)), 'limit': '1'})
        if not rows:
            raise PermissionError('Production run unavailable')
        artifact, _ = await self.artifacts.read(project_id=rows[0]['project_id'], user_id=user_id,
            artifact_id=reference.get('artifact_id'))
        if artifact.reference() != reference or artifact.role != role or artifact.media_type != 'application/json':
            raise ValueError('Production manifest differs from its exact cloud identity')

    async def record_response(self, *, run_id: str, user_id: str, attempt_id: str,
                              request_digest: str, provider_request_id: str, response_manifest: dict) -> dict:
        await self._manifest(run_id, user_id, response_manifest, 'observation')
        return await self.client.rpc('morpheuswire_record_production_response', {
            **self._ids(run_id, user_id, attempt_id), 'p_request_digest': request_digest,
            'p_provider_request_id': provider_request_id, 'p_response_manifest': dict(response_manifest),
        })

    async def record_diagnostic(self, *, run_id: str, user_id: str, attempt_id: str,
                                request_digest: str, diagnostic_manifest: dict) -> dict:
        await self._manifest(run_id, user_id, diagnostic_manifest, 'observation')
        return await self.client.rpc('morpheuswire_record_production_diagnostic', {
            **self._ids(run_id, user_id, attempt_id), 'p_request_digest': request_digest,
            'p_diagnostic_manifest': dict(diagnostic_manifest),
        })

    async def record_receipt(self, *, run_id: str, user_id: str, attempt_id: str,
                             request_digest: str, provider_request_id: str, receipt: dict) -> dict:
        # Raw provider bodies can contain expiring URLs and are deliberately
        # outside this API. Only durable identity/provenance is persisted.
        allowed = {'provider', 'model', 'operation', 'request_id', 'status',
                   'received_at', 'idempotency_key', 'response_digest'}
        if set(receipt) - allowed or receipt.get('request_id') != provider_request_id:
            raise ValueError('Receipt must contain only durable provider provenance')
        return await self.client.rpc('morpheuswire_record_production_receipt', {
            **self._ids(run_id, user_id, attempt_id), 'p_request_digest': request_digest,
            'p_provider_request_id': provider_request_id, 'p_receipt': receipt,
        })

    async def recover_attempt(self, *, run_id: str, user_id: str, attempt_id: str) -> dict:
        return await self.client.rpc('morpheuswire_recover_production_attempt', self._ids(run_id, user_id, attempt_id))

    async def cancel_attempt(self, *, run_id: str, user_id: str, attempt_id: str) -> dict:
        return await self.client.rpc('morpheuswire_cancel_production_attempt', self._ids(run_id, user_id, attempt_id))

    async def settle_attempt(self, *, run_id: str, user_id: str, attempt_id: str,
                             actual_micro_usd: int, actual_generated_ms: int,
                             outcome: str, terminal_receipt: dict,
                             artifact_id: str | None = None, provider_usage: dict | None = None) -> dict:
        _integer(actual_micro_usd, 'actual charge')
        _integer(actual_generated_ms, 'actual generated duration')
        if artifact_id is not None:
            rows = await self.client.select_rows('morpheuswire_production_budgets', filters={
                'id': 'eq.'+str(UUID(run_id)), 'owner_user_id': 'eq.'+str(UUID(user_id)), 'limit': '1'})
            if not rows:
                raise PermissionError('Production run unavailable')
            await self.artifacts.read(project_id=rows[0]['project_id'], user_id=user_id,
                                      artifact_id=str(UUID(artifact_id)))
        payload = {
            **self._ids(run_id, user_id, attempt_id), 'p_actual_micro_usd': actual_micro_usd,
            'p_actual_generated_ms': actual_generated_ms, 'p_outcome': outcome,
            'p_artifact_id': str(UUID(artifact_id)) if artifact_id is not None else None,
            'p_terminal_receipt': terminal_receipt,
        }
        if provider_usage is not None:
            payload['p_provider_usage'] = provider_usage
        return await self.client.rpc('morpheuswire_settle_director_request' if provider_usage is not None
                                     else 'morpheuswire_settle_production_attempt', payload)

    async def snapshot(self, *, project_id: str, user_id: str, run_id: str) -> dict:
        """Read-only snapshot; never reserves, repairs, or dispatches work."""
        await self.artifacts.authorize(project_id, user_id)
        rows = await self.client.select_rows('morpheuswire_production_budgets', filters={
            'id': 'eq.'+str(UUID(run_id)), 'project_id': 'eq.'+project_id,
            'owner_user_id': 'eq.'+str(UUID(user_id)), 'limit': '1'})
        if not rows:
            raise FileNotFoundError('Production run unavailable')
        return rows[0]
