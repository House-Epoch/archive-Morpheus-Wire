"""Immutable decoded-media contract evidence, separate from visual review."""
from __future__ import annotations

import json
from uuid import UUID

from pipeline.production.artifacts import CloudArtifacts


class MediaContractError(ValueError):
    pass


async def _diagnostic(cloud, *, project_id, user_id, reference, request_digest, output_reference):
    artifact, raw = await cloud.read(project_id=project_id, user_id=user_id,
        artifact_id=reference['artifact_id'], maximum_bytes=1_000_000)
    if artifact.reference() != reference or artifact.role != 'observation' or artifact.media_type != 'application/json':
        raise MediaContractError('Exact decoded media contract diagnostic required')
    value = json.loads(raw)
    if (not isinstance(value, dict) or value.get('format') != 'ms.media_contract_diagnostic/v1'
            or value.get('request_digest') != request_digest or value.get('output_reference') != output_reference
            or not isinstance(value.get('contract_warnings'), list)):
        raise MediaContractError('Media contract diagnostic differs from the exact paid request and output')
    return value


async def record_media_contract(persistence, *, run_id, user_id, attempt_id, request_digest,
        output_reference, diagnostic_reference, contract_warnings, namespace='production'):
    """Persist the worker's exact cloud evidence before accepting or settling it.

    Completed-attempt recovery may register an older immutable diagnostic. It
    never changes the bought artifact, its warning verdict or its wallet.
    """
    rows = await persistence.select_rows('morpheuswire_production_budgets', filters={
        'id': 'eq.' + str(UUID(run_id)), 'owner_user_id': 'eq.' + str(UUID(user_id)), 'limit': '1'})
    if not rows:
        raise MediaContractError('Media contract run belongs to another owner')
    value = await _diagnostic(CloudArtifacts(persistence, namespace=namespace), project_id=rows[0]['project_id'], user_id=user_id,
        reference=diagnostic_reference, request_digest=request_digest, output_reference=output_reference)
    if value['contract_warnings'] != contract_warnings:
        raise MediaContractError('Media contract warnings differ from the immutable diagnostic')
    return await persistence.rpc('morpheuswire_record_media_contract', {
        'p_run_id': str(UUID(run_id)), 'p_owner_user_id': str(UUID(user_id)),
        'p_attempt_id': str(UUID(attempt_id)), 'p_request_digest': request_digest,
        'p_output_reference': output_reference, 'p_diagnostic_reference': diagnostic_reference,
        'p_contract_warnings': contract_warnings})


async def require_clean_media_contract(persistence, cloud, *, project_id, user_id, run_id,
        attempt_id, output_reference):
    if attempt_id is None:
        origins = await persistence.select_rows('morpheuswire_production_generated_media', filters={
            'run_id': 'eq.' + str(UUID(run_id)), 'target_kind': 'eq.frame',
            'artifact_reference->>artifact_id': 'eq.' + output_reference['artifact_id'],
            'provider_receipt->>image_attempt_id': 'not.is.null', 'order': 'created_at.asc', 'limit': '1'})
        if not origins or origins[0].get('artifact_reference') != output_reference:
            raise MediaContractError('Original paid media contract proof required for reuse')
        source = origins[0]
        attempt_id = (source.get('provider_receipt') or {}).get('image_attempt_id')
        if attempt_id is None:
            raise MediaContractError('Original paid attempt required for reuse')
    filters = {'run_id': 'eq.' + str(UUID(run_id)), 'output_reference->>artifact_id':
        'eq.' + output_reference['artifact_id'], 'limit': '2'}
    filters['attempt_id'] = 'eq.' + str(UUID(attempt_id))
    rows = await persistence.select_rows('morpheuswire_media_contract_checks', filters=filters)
    if len(rows) != 1 or rows[0].get('output_reference') != output_reference:
        raise MediaContractError('Exact paid media contract proof required before generated-media reuse')
    proof = rows[0]
    diagnostic = await _diagnostic(cloud, project_id=project_id, user_id=user_id,
        reference=proof['diagnostic_reference'], request_digest=proof['request_digest'], output_reference=output_reference)
    if diagnostic['contract_warnings'] != proof['contract_warnings'] or proof['contract_warnings']:
        raise MediaContractError('Unresolved media contract warnings prevent generated-media reuse; the paid artifact is retained')
