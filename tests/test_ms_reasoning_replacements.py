"""Cloud proof service boundary; the guarded SQL is separately executed in PGlite."""
import hashlib
import json
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from pipeline.production.artifacts import ArtifactError
from pipeline.production.board import canonical
from pipeline.production.replacements import ReasoningReplacements
from pipeline.production.runs import ProductionRunError
from tests.test_ms_cloud_artifacts import StorageDouble
from tests.test_ms_reasoning_storage_failure import DIGEST, RESPONSE, evidence


async def setup():
    db = StorageDouble()
    db.run = {'run_id': str(uuid4()), 'project_id': 'test-project', 'owner_user_id': db.user,
              'status': 'pending_preparation', 'version': 3}
    revision = {'board_revision': 'board-one', 'budget_revision': 'budget-one'}
    db.budget = {'id': db.run['run_id'], 'project_id': 'test-project', 'owner_user_id': db.user,
                 'state': 'authorized', 'revision_stamp': revision, 'held_micro_usd': 2598304}
    db.attempt = {'id': str(uuid4()), 'run_id': db.run['run_id'], 'category': 'agent', 'status': 'submitted',
                  'revision_stamp': revision, 'request_digest': DIGEST, 'provider_request_id': RESPONSE,
                  'usage_job_id': str(uuid4()), 'maximum_micro_usd': 2598304, 'target_id': 'visual-owner:owner'}
    db.mappings, db.calls = [], []
    original_select = db.select_rows

    async def select(table, *, filters, columns=None):
        if table == 'morpheuswire_production_runs':
            return [deepcopy(db.run)] if all(filters[key] == 'eq.' + db.run[key]
                for key in ('run_id', 'project_id', 'owner_user_id')) else []
        if table == 'morpheuswire_production_budgets':
            assert filters['owner_user_id'] == 'eq.' + db.user
            return [deepcopy(db.budget)]
        if table == 'morpheuswire_production_attempts':
            return [deepcopy(db.attempt)] if filters['id'] == 'eq.' + db.attempt['id'] else []
        if table == 'morpheuswire_reasoning_replacements':
            assert filters['owner_user_id'] == 'eq.' + db.user
            assert filters['run_id'] == 'eq.' + db.run['run_id']
            return deepcopy(db.mappings)
        return await original_select(table, filters=filters, columns=columns)

    db.select_rows = select

    async def rpc(name, args):
        assert name == 'morpheuswire_authorize_reasoning_replacement'
        db.calls.append(deepcopy(args))
        proof = json.loads(args['p_proof_canonical'])
        assert hashlib.sha256(args['p_proof_canonical'].encode()).hexdigest() == args['p_proof_reference']['sha256']
        assert hashlib.sha256(args['p_diagnostic_canonical'].encode()).hexdigest() == proof['diagnostic_reference']['sha256']
        row = {key:proof[key] for key in proof if key != 'format'}
        row.update(proof_reference=args['p_proof_reference'], created_at='2026-09-06T00:00:00Z')
        db.mappings.append(row)
        return deepcopy(row)

    db.rpc = rpc
    service = ReasoningReplacements(db, namespace='test-replacements')
    artifact = await service.cloud.put(project_id='test-project', user_id=db.user, role='observation',
                                        media_type='application/json', content=canonical(evidence()))
    db.attempt['diagnostic_manifests'] = [artifact.reference()]
    options = {'project_id': 'test-project', 'user_id': db.user, 'run_id': db.run['run_id'],
               'expected_version': 3, 'attempt_id': db.attempt['id'], 'reason': 'Keep original debt; authorize one separate repair.'}
    return db, service, options


@pytest.mark.asyncio
async def test_exact_cloud_authorization_survives_service_discard_without_reservation_or_rewrite():
    db, service, options = await setup()
    original = deepcopy(db.attempt), deepcopy(db.budget)
    result = await service.authorize(**options)
    assert result['original_attempt_id'] == db.attempt['id']
    assert result['replacement_attempt_id'] != result['original_attempt_id']
    assert result['original_maximum_micro_usd'] == 2598304
    del service
    recovered = ReasoningReplacements(db, namespace='test-replacements')
    assert await recovered.authorize(**options) == result
    assert len(db.calls) == 1 and (db.attempt, db.budget) == original
    assert await recovered.for_original(**{key:options[key] for key in ('project_id','user_id','run_id','attempt_id')}) == result
    with pytest.raises(ProductionRunError, match='immutable'):
        await recovered.authorize(**{**options, 'reason': 'Rewrite the decision'})


@pytest.mark.asyncio
@pytest.mark.parametrize('change', ['owner', 'attempt', 'version', 'closed', 'board', 'settled', 'missing_diagnostic', 'corrupt'])
async def test_service_rejects_foreign_stale_settled_or_unverifiable_inputs_before_authorization(change):
    db, service, options = await setup()
    if change == 'owner':
        options['user_id'] = str(uuid4())
    elif change == 'attempt':
        options['attempt_id'] = str(uuid4())
    elif change == 'version':
        options['expected_version'] = 2
    elif change == 'closed':
        db.run['status'] = 'closed'
    elif change == 'board':
        db.attempt['revision_stamp'] = {**db.attempt['revision_stamp'], 'board_revision': 'old-board'}
    elif change == 'settled':
        db.attempt['actual_micro_usd'] = 123
    elif change == 'missing_diagnostic':
        db.attempt['diagnostic_manifests'] = []
    else:
        db.corrupt = True
    with pytest.raises((PermissionError, ProductionRunError, ArtifactError)):
        await service.authorize(**options)
    assert not db.calls and not db.mappings

@pytest.mark.asyncio
async def test_operator_missing_response_mapping_retains_original_debt_and_cloud_failure():
    import base64
    db, service, options = await setup()
    body = canonical({'code': 'not-found', 'error': f'Response with id={RESPONSE} not found'})
    missing = {'format': 'morpheus.provider_http_failure/v1', 'status_code': 404,
        'body_truncated': False, 'body_base64': base64.b64encode(body).decode(),
        'body_sha256': hashlib.sha256(body).hexdigest(), 'request_digest': DIGEST,
        'provider_request_id': RESPONSE}
    ref = await service.cloud.put(project_id=options['project_id'], user_id=db.user,
        role='observation', media_type='application/json', content=canonical(missing))
    terminal = await service.cloud.put(project_id=options['project_id'], user_id=db.user,
        role='observation', media_type='application/json', content=canonical({**missing,
            'failure_class': 'provider_response_unavailable',
            'missing_since': (datetime.now(timezone.utc) - timedelta(minutes=11)).isoformat()}))
    db.attempt['diagnostic_manifests'] = [ref.reference(), terminal.reference()]
    original = deepcopy(db.attempt), deepcopy(db.budget)
    original_rpc = db.rpc
    async def rpc(name, args):
        assert name == 'morpheuswire_authorize_unavailable_reasoning_replacement'
        assert json.loads(args['p_proof_canonical'])['format'] == 'ms.unavailable_reasoning_replacement_authorization/v1'
        return await original_rpc('morpheuswire_authorize_reasoning_replacement', args)
    db.rpc = rpc
    result = await service.authorize(**options, unavailable_response=True)
    assert result['diagnostic_reference'] == terminal.reference()
    assert (db.attempt, db.budget) == original
    assert await service.authorize(**options, unavailable_response=True) == result


@pytest.mark.asyncio
@pytest.mark.parametrize('change', ['unclassified', 'missing_timestamp', 'invalid_timestamp', 'naive_timestamp', 'recent', 'future'])
async def test_client_unavailable_mode_cannot_bypass_durable_terminal_recovery(change):
    import base64
    db, service, options = await setup()
    now = datetime.now(timezone.utc)
    body = canonical({'code': 'not-found', 'error': f'Response with id={RESPONSE} not found'})
    missing = {'format': 'morpheus.provider_http_failure/v1', 'status_code': 404,
        'body_truncated': False, 'body_base64': base64.b64encode(body).decode(),
        'body_sha256': hashlib.sha256(body).hexdigest(), 'request_digest': DIGEST,
        'provider_request_id': RESPONSE, 'failure_class': 'provider_response_unavailable',
        'missing_since': (now - timedelta(minutes=11)).isoformat()}
    if change == 'unclassified':
        missing.pop('failure_class')
    elif change == 'missing_timestamp':
        missing.pop('missing_since')
    else:
        missing['missing_since'] = {'invalid_timestamp': 'invalid',
            'naive_timestamp': (now - timedelta(minutes=11)).replace(tzinfo=None).isoformat(),
            'recent': (now - timedelta(minutes=1)).isoformat(),
            'future': (now + timedelta(minutes=11)).isoformat()}[change]
    ref = await service.cloud.put(project_id=options['project_id'], user_id=db.user,
        role='observation', media_type='application/json', content=canonical(missing))
    db.attempt['diagnostic_manifests'] = [ref.reference()]
    original = deepcopy(db.attempt), deepcopy(db.budget)
    with pytest.raises(ProductionRunError, match='terminal.*recovery window'):
        await service.authorize(**options, unavailable_response=True)
    assert not db.calls and not db.mappings
    assert (db.attempt, db.budget) == original


def test_missing_response_requires_exact_paid_identity_and_complete_404_body():
    import base64
    from pipeline.directing.paid import _missing_response
    body = canonical({'code': 'not-found', 'error': f'Response with id={RESPONSE} not found'})
    value = {'format': 'morpheus.provider_http_failure/v1', 'status_code': 404,
        'body_truncated': False, 'body_base64': base64.b64encode(body).decode(),
        'body_sha256': hashlib.sha256(body).hexdigest(), 'request_digest': DIGEST,
        'provider_request_id': RESPONSE}
    assert _missing_response(value, request_digest=DIGEST, provider_request_id=RESPONSE)
    for key, wrong in [('status_code', 500), ('body_truncated', True), ('body_sha256', 'a'*64),
                       ('provider_request_id', 'other'), ('request_digest', 'b'*64), ('body_base64', 'invalid')]:
        assert not _missing_response({**value, key: wrong}, request_digest=DIGEST, provider_request_id=RESPONSE)
