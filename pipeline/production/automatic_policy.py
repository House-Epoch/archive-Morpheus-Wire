"""Explicit automatic policy authority; immutable cloud proposals, no provider calls."""
from __future__ import annotations

import json
from uuid import UUID

from persistence.pipeline_jobs import service_build_revision
from pipeline.production.runs import ProductionRunError, ProductionRuns, canonical

POLICY = 'automatic_clear'
HISTORY = 'morpheuswire_production_policy_amendments'


def cloud_dispatch_revision() -> str:
    revision = service_build_revision()
    if revision == 'dev':
        raise ProductionRunError('Automatic production requires an identified deployed cloud worker')
    return revision


class AutomaticPolicy:
    def __init__(self, persistence):
        self.client = persistence
        self.runs = ProductionRuns(persistence)

    async def prepare(self, *, project_id: str, user_id: str, run_id: str, amendment_id: str,
                      expected_version: int, reason: str) -> tuple[dict, dict]:
        user_id, run_id, amendment_id = str(UUID(user_id)), str(UUID(run_id)), str(UUID(amendment_id))
        if not isinstance(reason, str) or not 1 <= len(reason.strip()) <= 8000:
            raise ProductionRunError('Give the instruction for continuing automatically within this budget')
        row = await self.runs.get(project_id=project_id, user_id=user_id, run_id=run_id)
        history = await self.client.select_rows(HISTORY, filters={
            'id': 'eq.' + amendment_id, 'run_id': 'eq.' + run_id, 'owner_user_id': 'eq.' + user_id,
            'project_id': 'eq.' + project_id, 'limit': '1'})
        if history:
            prior = history[0]
            if prior['expected_version'] != expected_version or prior['proposal']['reason'] != reason.strip():
                raise ProductionRunError('This automatic policy instruction already has a different immutable identity')
            body = await self.runs._json(project_id, user_id, prior['proposal_reference'], 'manifest')
            if body != prior['proposal']:
                raise ProductionRunError('Automatic policy history differs from its exact cloud bytes')
            return body, prior['proposal_reference']
        if row['version'] != expected_version or row['status'] == 'closed':
            raise ProductionRunError('Production context changed; refresh before continuing automatically')
        if row['context']['review_policy'] == POLICY:
            raise ProductionRunError('This production already continues automatically within its budget')
        original = await self.runs._json(project_id, user_id, row['context_reference'], 'manifest')
        if original != row['context']:
            raise ProductionRunError('Production context differs from its immutable cloud reference')
        budget = await self.runs.budget.snapshot(project_id=project_id, user_id=user_id, run_id=run_id)
        updated = {**json.loads(canonical(original)), 'review_policy': POLICY}
        reference = (await self.runs.cloud.put(project_id=project_id, user_id=user_id,
            content=canonical(updated), role='manifest', media_type='application/json', source_request_id=run_id)).reference()
        proposal = {'format': 'ms.automatic_policy_amendment/v1', 'amendment_id': amendment_id,
            'run_id': run_id, 'project_id': project_id, 'owner_user_id': user_id, 'expected_version': expected_version,
            'old_context_reference': row['context_reference'], 'new_context_reference': reference,
            'new_context_canonical': canonical(updated).decode(), 'revision_stamp': budget['revision_stamp'],
            'plan': budget['plan'], 'review_policy': POLICY, 'reason': reason.strip()}
        stored = await self.runs.cloud.put(project_id=project_id, user_id=user_id, content=canonical(proposal),
            role='manifest', media_type='application/json', source_request_id=amendment_id)
        return proposal, stored.reference()

    async def amend(self, **kwargs) -> dict:
        revision = cloud_dispatch_revision()
        proposal, reference = await self.prepare(**kwargs)
        return await self.client.rpc('morpheuswire_amend_automatic_policy', {
            'p_owner_user_id': proposal['owner_user_id'], 'p_proposal_reference': reference,
            'p_proposal_canonical': canonical(proposal).decode(), 'p_worker_revision': revision})
