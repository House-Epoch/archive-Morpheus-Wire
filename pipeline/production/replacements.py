"""Explicit owner authorization of one new request without forgiving old debt."""
from __future__ import annotations

import base64
import hashlib
import json
from uuid import UUID, uuid5

from pipeline.directing.paid import _provider_storage_limit
from pipeline.production.board import canonical
from pipeline.production.runs import ProductionRunError, ProductionRuns

TABLE = 'morpheuswire_reasoning_replacements'


def _missing_response(value: dict, *, request_digest: str, provider_request_id: str) -> bool:
    """Exact retained GET failure; never evidence that the original was free."""
    if (value.get('format') != 'morpheus.provider_http_failure/v1'
            or value.get('status_code') != 404 or value.get('body_truncated') is not False
            or value.get('request_digest') != request_digest
            or value.get('provider_request_id') != provider_request_id):
        return False
    try:
        body = base64.b64decode(value['body_base64'], validate=True)
        parsed = json.loads(body)
        return (hashlib.sha256(body).hexdigest() == value.get('body_sha256')
            and parsed.get('code') == 'not-found'
            and parsed.get('error') == f'Response with id={provider_request_id} not found')
    except (KeyError, ValueError, TypeError, AttributeError):
        return False


class ReasoningReplacements:
    def __init__(self, persistence, *, namespace: str = 'production'):
        self.client = persistence
        self.runs = ProductionRuns(persistence, namespace=namespace)
        self.cloud = self.runs.cloud

    async def list_for_run(self, *, project_id: str, user_id: str, run_id: str) -> list[dict]:
        await self.runs.get(project_id=project_id, user_id=user_id, run_id=run_id)
        return await self.client.select_rows(TABLE, filters={'project_id': 'eq.' + project_id,
            'owner_user_id': 'eq.' + str(UUID(user_id)), 'run_id': 'eq.' + str(UUID(run_id)), 'order': 'created_at.asc'})

    async def for_original(self, *, project_id: str, user_id: str, run_id: str, attempt_id: str) -> dict | None:
        rows = await self.list_for_run(project_id=project_id, user_id=user_id, run_id=run_id)
        return next((row for row in rows if row['original_attempt_id'] == str(UUID(attempt_id))), None)

    async def authorize(self, *, project_id: str, user_id: str, run_id: str, expected_version: int,
                        attempt_id: str, reason: str, unavailable_response: bool = False) -> dict:
        """Persist a reviewed mapping only. No reserve, submission or settlement."""
        run_id, user_id, attempt_id = str(UUID(run_id)), str(UUID(user_id)), str(UUID(attempt_id))
        if type(expected_version) is not int or expected_version < 1 or not isinstance(reason, str) or not 1 <= len(reason.strip()) <= 8000:
            raise ProductionRunError('Replacement requires the exact context version and an explicit owner reason')
        reason = reason.strip()
        if type(unavailable_response) is not bool:
            raise ProductionRunError('Explicit recovery evidence mode required')
        run = await self.runs.get(project_id=project_id, user_id=user_id, run_id=run_id)
        existing = await self.for_original(project_id=project_id, user_id=user_id, run_id=run_id, attempt_id=attempt_id)
        if existing:
            if existing['context_version'] != expected_version or existing['reason'] != reason:
                raise ProductionRunError('Replacement authorization is immutable; refresh the existing decision')
            return existing
        budget = await self.runs.budget.snapshot(project_id=project_id, user_id=user_id, run_id=run_id)
        if run['status'] == 'closed' or run['version'] != expected_version or budget['state'] != 'authorized':
            raise ProductionRunError('Production context changed or is not authorized')
        rows = await self.client.select_rows('morpheuswire_production_attempts', filters={
            'id': 'eq.' + attempt_id, 'run_id': 'eq.' + run_id, 'limit': '1'})
        if len(rows) != 1:
            raise ProductionRunError('Original paid attempt is unavailable')
        attempt = rows[0]
        if (attempt['category'] != 'agent' or attempt['status'] != 'submitted' or not attempt.get('provider_request_id')
                or attempt['revision_stamp'] != budget['revision_stamp']
                or any(attempt.get(key) is not None for key in ('actual_micro_usd', 'actual_generated_ms',
                    'artifact_id', 'response_manifest', 'terminal_receipt', 'outcome'))):
            raise ProductionRunError('Replacement requires an unresolved reasoning request at the current revision')
        diagnostic = None
        for ref in attempt.get('diagnostic_manifests', []):
            artifact, raw = await self.cloud.read(project_id=project_id, user_id=user_id,
                artifact_id=ref['artifact_id'], maximum_bytes=16 * 1024 * 1024)
            if artifact.reference() != ref or artifact.role != 'observation' or artifact.media_type != 'application/json':
                raise ProductionRunError('Original provider diagnostic identity changed')
            value = json.loads(raw)
            predicate = _missing_response if unavailable_response else _provider_storage_limit
            if predicate(value, request_digest=attempt['request_digest'],
                                       provider_request_id=attempt['provider_request_id']):
                diagnostic = (ref, raw)
                break
        if diagnostic is None:
            raise ProductionRunError('Replacement requires exact retained provider missing-response evidence'
                if unavailable_response else 'Replacement requires exact retained provider storage-limit evidence')
        failure_kind = 'provider_response_unavailable' if unavailable_response else 'provider_storage_limit'
        proof = {'format': 'ms.unavailable_reasoning_replacement_authorization/v1' if unavailable_response else 'ms.reasoning_replacement_authorization/v1',
            'authorization_id': str(uuid5(UUID(attempt_id), f'ms.{failure_kind}.authorization/v1')),
            'replacement_attempt_id': str(uuid5(UUID(attempt_id), f'ms.{failure_kind}.replacement/v1')),
            'original_attempt_id': attempt_id, 'run_id': run_id, 'project_id': project_id, 'owner_user_id': user_id,
            'context_version': expected_version, 'revision_stamp': budget['revision_stamp'], 'reason': reason,
            'diagnostic_reference': diagnostic[0], 'original_request_digest': attempt['request_digest'],
            'original_provider_request_id': attempt['provider_request_id'], 'original_usage_job_id': attempt['usage_job_id'],
            'original_maximum_micro_usd': attempt['maximum_micro_usd'], 'target_id': attempt['target_id']}
        raw_proof = canonical(proof)
        artifact = await self.cloud.put(project_id=project_id, user_id=user_id, role='manifest',
            media_type='application/json', content=raw_proof, source_request_id=proof['authorization_id'])
        rpc = 'morpheuswire_authorize_unavailable_reasoning_replacement' if unavailable_response else 'morpheuswire_authorize_reasoning_replacement'
        return await self.client.rpc(rpc, {
            'p_project_id': project_id, 'p_owner_user_id': user_id, 'p_run_id': run_id,
            'p_expected_version': expected_version, 'p_original_attempt_id': attempt_id,
            'p_proof_canonical': raw_proof.decode('utf-8'), 'p_proof_reference': artifact.reference(),
            'p_diagnostic_canonical': diagnostic[1].decode('utf-8')})
