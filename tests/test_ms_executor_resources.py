from copy import deepcopy
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest

from pipeline.production.board import canonical, digest
from pipeline.production.executor_resources import (
    DOC,
    FORMAT,
    ExecutorResourceAmendment,
    resource_body,
    validate_resource_change,
)
from pipeline.production.runs import ProductionRunError
from tests.test_ms_executor_config import config_fixture


def pair():
    old = config_fixture()
    old['limits']['images']['max_images'] = 14
    new = deepcopy(old)
    new.update(revision='test-resource-32', recorded_at=datetime.now(timezone.utc).isoformat())
    new['limits']['images']['max_images'] = 32
    review = {'format': FORMAT, 'old_revision': old['revision'], 'old_config_sha256': digest(old),
        'new_revision': new['revision'], 'old_max_images': 14, 'new_max_images': 32,
        'protocol_sha256': digest(resource_body(old)), 'provider_documentation': DOC,
        'provider_image_count_limit': None, 'operator_authorized': True,
        'reason': 'Retain complete director and observer context, including rejected-take evidence.',
        'recorded_at': new['recorded_at']}
    reference = {'artifact_id': 'resource-review', 'sha256': digest(review)}
    new['evidence_references'].append(reference)
    return old, new, review, reference


def test_review_changes_only_resource_count_and_retains_evidence_and_expiry():
    old, new, review, reference = pair()
    frozen = deepcopy([old, new, review])
    assert validate_resource_change(old, new, review, reference)['new_max_images'] == 32
    assert [old, new, review] == frozen
    assert new['expires_at'] == old['expires_at']
    assert new['director'] == old['director'] and new['videos'] == old['videos'] and new['image'] == old['image']


@pytest.mark.parametrize('change', ['same_count', 'above_bound', 'price', 'provider', 'capability',
    'tariff', 'context_tokens', 'output_tokens', 'per_image_bytes', 'total_bytes', 'samples',
    'expiry', 'replace_evidence', 'permission', 'source', 'count_claim', 'protocol_hash', 'new_revision'])
def test_other_changes_cannot_hide_inside_resource_amendment(change):
    old, new, review, reference = pair()
    if change == 'same_count':
        new['limits']['images']['max_images'] = review['new_max_images'] = 14
    elif change == 'above_bound':
        new['limits']['images']['max_images'] = review['new_max_images'] = 33
    elif change == 'price':
        new['director']['tariff']['meters'][0]['micro_usd_per_unit'] += 1
    elif change == 'provider':
        new['director']['model'] = 'grok-4.3'
        new['director']['tariff']['model'] = 'grok-4.3'
    elif change in {'capability', 'tariff'}:
        new[change+'_revision'] += '-changed'
    elif change in {'context_tokens', 'output_tokens'}:
        new['director']['context_window_tokens' if change == 'context_tokens' else 'max_output_tokens'] += 1
    elif change in {'per_image_bytes', 'total_bytes'}:
        new['limits']['images']['max_image_bytes' if change == 'per_image_bytes' else 'max_total_bytes'] += 1
    elif change == 'samples':
        new['limits']['max_samples'] += 1
    elif change == 'expiry':
        new['expires_at'] = '2099-02-01T00:00:00Z'
    elif change == 'replace_evidence':
        new['evidence_references'] = [reference]
    elif change == 'permission':
        review['operator_authorized'] = False
    elif change == 'source':
        review['provider_documentation'] = 'https://example.invalid/unverified'
    elif change == 'count_claim':
        review['provider_image_count_limit'] = 32
    elif change == 'protocol_hash':
        review['protocol_sha256'] = 'f'*64
    else:
        review['new_revision'] = 'another'
    with pytest.raises((ProductionRunError, ValueError)):
        validate_resource_change(old, new, review, reference)


@pytest.mark.asyncio
async def test_prepare_then_discard_operator_and_rehydrate_exact_owned_proposal(monkeypatch):
    old, new, review, review_ref = pair()
    cloud_bytes = {}
    mutations = []

    async def put(**kw):
        value = __import__('json').loads(kw['content'])
        ref = {'artifact_id': str(uuid4()), 'sha256': digest(value)}
        cloud_bytes[ref['artifact_id']] = kw['content']
        return SimpleNamespace(reference=lambda: ref)

    async def read(project, user, ref, role):
        assert (project, user, role) == ('project', 'owner', 'manifest')
        value = __import__('json').loads(cloud_bytes[ref['artifact_id']])
        assert digest(value) == ref['sha256']
        return value

    old_ref = (await put(content=canonical(old))).reference()
    cloud_bytes[review_ref['artifact_id']] = canonical(review)
    row = {'version': 5, 'status': 'ready', 'context': {'refs': {'executor_config': old_ref},
        'review_policy': 'human_every_frame', 'revision_stamp': {'story_revision': 'same'},
        'prerequisites': []}, 'context_reference': {'artifact_id': 'old-context'}}

    async def get(**kw):
        assert kw == {'project_id': 'project', 'user_id': 'owner', 'run_id': 'run'}
        return deepcopy(row)

    async def select(table, **kw):
        assert table == 'morpheuswire_director_executor_configs'
        assert kw['filters']['revision'] == 'eq.'+new['revision']
        return [{'config': new, 'sha256': digest(new)}]

    async def rpc(name, args):
        mutations.append((name, args))
        return {'resulting_version': 6}

    client = SimpleNamespace(select_rows=select, rpc=rpc)
    monkeypatch.setattr('pipeline.production.executor_resources.ProductionRuns',
        lambda _: SimpleNamespace(cloud=SimpleNamespace(put=put), get=get, _json=read))
    operator = ExecutorResourceAmendment(client)
    prepared = await operator.prepare(project_id='project', user_id='owner', run_id='run',
        expected_version=5, amendment_id=str(uuid4()), new_revision=new['revision'], review_reference=review_ref)
    assert not mutations and row['version'] == 5
    assert prepared['applied'] is False and prepared['provider_posts'] == prepared['financial_changes'] == 0
    proposal_ref = prepared['proposal_reference']
    original_proposal = canonical(prepared['proposal']).decode()
    del operator, prepared
    # A replacement operator reads only the durable proposal reference.
    replacement = ExecutorResourceAmendment(client)
    assert await replacement.apply(project_id='project', user_id='owner', proposal_reference=proposal_ref) == {'resulting_version': 6}
    assert mutations == [('morpheuswire_amend_executor_resources', {'p_owner_user_id': 'owner',
        'p_proposal_reference': proposal_ref, 'p_proposal_canonical': original_proposal})]
