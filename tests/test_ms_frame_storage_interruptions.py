"""Image lifecycle faults at synthetic Storage HTTP boundaries; no live spend."""
from copy import deepcopy

import pytest

from pipeline.production.artifacts import CloudArtifacts
from pipeline.production.media_execution import PaidMediaExecution
from tests.test_ms_frame_interruption_chain import PodDied
from tests.test_ms_paid_media_execution import setup


@pytest.mark.asyncio
@pytest.mark.parametrize('fault', ['object_write_failed', 'upload_response_lost', 'index_write_failed', 'index_response_lost'])
async def test_unindexed_or_uncertain_image_upload_cold_replays_exact_bytes_without_repurchase(monkeypatch, tmp_path, fault):
    db, service, args, transport, *_ = await setup(monkeypatch, tmp_path)
    original = db._request
    fired = False
    image_key = None

    async def request(method, path, **kwargs):
        nonlocal fired, image_key
        obj = path.startswith('/storage/') and '/frame/' in path
        index = (kwargs.get('json') or {}).get('metadata', {}).get('role') == 'frame'
        selected = obj if fault.startswith(('object', 'upload')) else index
        if selected and not fired:
            fired = True
            image_key = path.removeprefix('/storage/v1/object/') if obj else None
            if fault.endswith('response_lost'):
                await original(method, path, **kwargs)
            raise ConnectionError('Synthetic Storage boundary disconnect')
        return await original(method, path, **kwargs)
    db._request = request
    assert (await service.execute(**args))['status'] == 'awaiting_same_response'
    try:
        result = await service.execute(**args)
    except (ConnectionError, KeyError):
        # Failed object verification/indexing cannot settle a paid item yet.
        assert not db.settlements and db.attempt['status'] == 'submitted'
        result = None
    assert fired and db.attempt['provider_request_id'] == 'provider-one'
    # Explicitly discard all service objects and use a new empty scratch path.
    store_before = deepcopy(db.objects)
    scratch = tmp_path/'new-pod'/'test-project'
    scratch.mkdir(parents=True)
    assert list(scratch.iterdir()) == []
    fresh = PaidMediaExecution(db, transport=transport, category='image', namespace='test-paid-media')
    fresh.budget = service.budget
    recovered = await fresh.execute(**{**args, 'project_dir':scratch})
    assert recovered['status'] == 'delivered'
    if result is not None:
        assert result['output_reference'] == recovered['output_reference']
    cloud = CloudArtifacts(db, namespace='test-paid-media')
    artifact, raw = await cloud.read(project_id=args['project_id'], user_id=db.user,
        artifact_id=recovered['output_reference']['artifact_id'])
    assert artifact.reference() == recovered['output_reference'] and raw.startswith(b'\xff\xd8')
    assert all(db.objects[key] == raw for key, raw in store_before.items())
    if image_key and fault == 'upload_response_lost':
        assert image_key in store_before and db.objects[image_key] == store_before[image_key]
    assert (await fresh.execute(**{**args, 'project_dir':scratch}))['output_reference'] == recovered['output_reference']
    assert db.events.count('POST') == db.events.count('wallet_reserved') == 1
    assert len(db.settlements) == db.events.count('budget_settled') == 1


@pytest.mark.asyncio
async def test_process_dies_after_paid_post_without_identity_and_fresh_services_never_resubmit(monkeypatch, tmp_path):
    db, service, args, transport, *_ = await setup(monkeypatch, tmp_path)
    async def uncertain(request, *, on_identity):
        assert db.attempt['status'] == 'submitting' and db.attempt['media_wallet']
        db.events.append('POST')
        raise PodDied('Provider accepted; response and identity never reached the worker')
    transport.submit = uncertain
    with pytest.raises(PodDied):
        await service.execute(**args)
    immutable = deepcopy(db.attempt)
    for number in range(3):
        scratch = tmp_path/str(number)/'test-project'
        scratch.mkdir(parents=True)
        fresh = PaidMediaExecution(db, transport=transport, category='image', namespace='test-paid-media')
        fresh.budget = service.budget
        result = await fresh.execute(**{**args, 'project_dir':scratch})
        assert result['status'] == 'operator_reconciliation'
        assert db.attempt == immutable and list(scratch.iterdir()) == []
    assert db.events.count('POST') == db.events.count('wallet_reserved') == 1
    assert not db.settlements and next(iter(db.wallets.values()))['status'] == 'reserved'
