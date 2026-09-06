"""Explicit pre-media resource changes; paid manifests and money remain immutable."""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from uuid import UUID

from pipeline.directing.executor_config import TABLE, validate_config
from pipeline.production.board import canonical, digest
from pipeline.production.runs import ProductionRunError, ProductionRuns

DOC = 'https://docs.x.ai/developers/model-capabilities/images/understanding'
FORMAT = 'ms.executor_resource_review/v1'


def resource_body(config):
    """Protocol and pricing identity, excluding only this reviewed count bound."""
    value = deepcopy(config)
    for key in ('revision', 'recorded_at', 'evidence_references'):
        value.pop(key)
    value['limits']['images'].pop('max_images')
    return value


def validate_resource_change(old, new, review, review_reference):
    validate_config(old)
    validate_config(new)
    before, after = old['limits']['images']['max_images'], new['limits']['images']['max_images']
    expected = {
        'format', 'old_revision', 'old_config_sha256', 'new_revision', 'old_max_images',
        'new_max_images', 'protocol_sha256', 'provider_documentation',
        'provider_image_count_limit', 'operator_authorized', 'reason', 'recorded_at',
    }
    if (set(review) != expected or review['format'] != FORMAT
            or review['operator_authorized'] is not True
            or review['provider_documentation'] != DOC or review['provider_image_count_limit'] is not None
            or not isinstance(review['reason'], str) or not 1 <= len(review['reason'].strip()) <= 8000
            or review['old_revision'] != old['revision'] or review['new_revision'] != new['revision']
            or review['old_config_sha256'] != digest(old) or review['old_max_images'] != before
            or review['new_max_images'] != after or review['protocol_sha256'] != digest(resource_body(old))
            or type(before) is not int or type(after) is not int or not 1 <= before < after <= 32
            or resource_body(old) != resource_body(new) or old['revision'] == new['revision']
            or new['evidence_references'] != [*old['evidence_references'], review_reference]
            or review['recorded_at'] != new['recorded_at']):
        raise ProductionRunError('Resource amendment can only increase the reviewed image count through 32')
    recorded = datetime.fromisoformat(new['recorded_at'].replace('Z', '+00:00'))
    previous = datetime.fromisoformat(old['recorded_at'].replace('Z', '+00:00'))
    if not previous <= recorded <= datetime.now(timezone.utc):
        raise ProductionRunError('Resource review must be current and cannot extend provider evidence expiry')
    return {'old_max_images': before, 'new_max_images': after, 'protocol_sha256': digest(resource_body(old))}


class ExecutorResourceAmendment:
    def __init__(self, client):
        self.client = client
        self.runs = ProductionRuns(client)
        self.cloud = self.runs.cloud

    async def prepare(self, *, project_id, user_id, run_id, expected_version,
                      amendment_id, new_revision, review_reference):
        """Persist a reviewable proposal only; no run/registry/queue/provider mutation."""
        amendment_id = str(UUID(amendment_id))
        row = await self.runs.get(project_id=project_id, user_id=user_id, run_id=run_id)
        if row['version'] != expected_version or row['status'] == 'closed':
            raise ProductionRunError('Refresh the exact active run before preparing its resource amendment')
        old_ref = row['context']['refs']['executor_config']
        old = await self.runs._json(project_id, user_id, old_ref, 'manifest')
        records = await self.client.select_rows(TABLE, filters={'revision': 'eq.'+new_revision,
            'active': 'eq.true', 'limit': '1'})
        if len(records) != 1 or records[0]['sha256'] != digest(records[0]['config']):
            raise ProductionRunError('New resource configuration needs an exact active server registry record')
        new = records[0]['config']
        review = await self.runs._json(project_id, user_id, review_reference, 'manifest')
        bounds = validate_resource_change(old, new, review, review_reference)
        new_ref = (await self.cloud.put(project_id=project_id, user_id=user_id,
            content=canonical(new), role='manifest', media_type='application/json')).reference()
        context = deepcopy(row['context'])
        context['refs']['executor_config'] = new_ref
        # The executor count changes no story/prerequisite identity. A later
        # coverage read recomputes its exact capacity against this pinned config.
        context_ref = (await self.cloud.put(project_id=project_id, user_id=user_id,
            content=canonical(context), role='manifest', media_type='application/json')).reference()
        proposal = {'format': 'ms.executor_resource_amendment/v1', 'amendment_id': amendment_id,
            'project_id': project_id, 'owner_user_id': user_id, 'run_id': run_id,
            'expected_version': expected_version, 'old_context_reference': row['context_reference'],
            'old_config_reference': old_ref, 'old_revision': old['revision'],
            'new_revision': new_revision, 'new_config_reference': new_ref,
            'old_config_canonical': canonical(old).decode(), 'new_config_canonical': canonical(new).decode(),
            'protocol_canonical': canonical(resource_body(old)).decode(),
            'new_context_reference': context_ref, 'new_context_canonical': canonical(context).decode(),
            'resource_review_reference': review_reference, 'resource_review_canonical': canonical(review).decode(), 'bounds': bounds}
        reference = (await self.cloud.put(project_id=project_id, user_id=user_id,
            content=canonical(proposal), role='manifest', media_type='application/json')).reference()
        return {'proposal_reference': reference, 'proposal': proposal, 'applied': False,
                'provider_posts': 0, 'financial_changes': 0}

    async def apply(self, *, project_id, user_id, proposal_reference):
        """Apply one separately prepared, immutable proposal with DB locks/CAS."""
        proposal = await self.runs._json(project_id, user_id, proposal_reference, 'manifest')
        if proposal.get('project_id') != project_id or proposal.get('owner_user_id') != user_id:
            raise ProductionRunError('Resource proposal belongs to another project or owner')
        return await self.client.rpc('morpheuswire_amend_executor_resources', {
            'p_owner_user_id': user_id, 'p_proposal_reference': proposal_reference,
            'p_proposal_canonical': canonical(proposal).decode()})
