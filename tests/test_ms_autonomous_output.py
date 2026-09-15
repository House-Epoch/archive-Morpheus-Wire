"""Actual FFmpeg assembly with cloud adapters and discarded scratch, not live footage."""
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from pipeline.production import autonomous_output
from tests.test_ms_av_observation import clip
from tests.test_ms_production_output import setup


@pytest.mark.asyncio
async def test_video_worker_persists_and_rehydrates_final_assembly_without_browser(monkeypatch, clip):
    db, service, identity, put = await setup()
    for slot in db.snapshot['clips']:
        record = slot['acceptance']['record']
        record['artifact'] = await put(clip, 'clip', 'video/mp4')
        from pipeline.directing.video_samples import _decode
        from tests.test_ms_video_media import LIMITS
        record['measured_media'], _ = _decode(clip, (), LIMITS)
        record['delivery'] = {'start_ms': 0, 'end_ms': record['measured_media']['duration_ms']}
    original_rpc = db.rpc
    claims = []
    async def rpc(name, args):
        if name == 'morpheuswire_validate_paid_recovery_claim':
            claims.append(args)
            return {}
        return await original_rpc(name, args)
    db.rpc = rpc
    monkeypatch.setattr(autonomous_output, 'ProductionOutput', lambda _: service)
    run = db.snapshot['run']
    runtime = SimpleNamespace(client=db, identity={**identity, 'run_id': run['run_id']},
        context=run['context'], fence={'job_id': 'claim', 'fence_token': 'lease', 'fence_version': 1}, put=put)
    reference = await autonomous_output.assemble(runtime)
    async def read(project, user, ref, role):
        return await service._json(identity, ref, role)
    runs = SimpleNamespace(cloud=service.cloud, _json=read)
    # Re-read only cloud records after every temporary export directory is gone.
    result = await autonomous_output.verify(db, runs, **identity, run_id=run['run_id'], reference=reference)
    assert len(claims) == 4 and [item['kind'] for item in result['exports']] == ['images','storyboard','clips','film']


async def _assembly_runtime(monkeypatch, clip):
    db, service, identity, put = await setup()
    for slot in db.snapshot['clips']:
        record = slot['acceptance']['record']
        record['artifact'] = await put(clip, 'clip', 'video/mp4')
        from pipeline.directing.video_samples import _decode
        from tests.test_ms_video_media import LIMITS
        record['measured_media'], _ = _decode(clip, (), LIMITS)
        record['delivery'] = {'start_ms': 0, 'end_ms': record['measured_media']['duration_ms']}
    original_rpc = db.rpc

    async def rpc(name, args):
        if name == 'morpheuswire_validate_paid_recovery_claim':
            return {}
        return await original_rpc(name, args)

    db.rpc = rpc
    monkeypatch.setattr(autonomous_output, 'ProductionOutput', lambda _: service)
    run = db.snapshot['run']
    runtime = SimpleNamespace(client=db, identity={**identity, 'run_id': run['run_id']},
        context=run['context'], fence={'job_id': 'claim', 'fence_token': 'lease', 'fence_version': 1}, put=put)
    return db, service, identity, runtime


@pytest.mark.asyncio
async def test_resumed_assembly_reuses_every_export_already_minted_for_this_fingerprint(monkeypatch, clip):
    db, service, identity, runtime = await _assembly_runtime(monkeypatch, clip)
    first = await autonomous_output.assemble(runtime)
    uploads = len([row for row in db.requests if row[1].startswith('/storage/')])

    async def refuse(**kwargs):
        raise AssertionError('a durable export for this fingerprint must not be rebuilt')

    monkeypatch.setattr(service, 'export', refuse)
    second = await autonomous_output.assemble(runtime)
    # Content-addressed: the resumed assembly manifest is the same artifact.
    assert second == first
    assert len([row for row in db.requests if row[1].startswith('/storage/')]) == uploads
    async def read(project, user, ref, role):
        return await service._json(identity, ref, role)
    result = await autonomous_output.verify(db, SimpleNamespace(cloud=service.cloud, _json=read),
        **identity, run_id=runtime.identity['run_id'], reference=second)
    assert [item['kind'] for item in result['exports']] == list(autonomous_output.EXPORT_KINDS)


@pytest.mark.asyncio
async def test_failed_export_kind_keeps_earlier_kinds_and_reports_the_real_lane_counts(monkeypatch, clip):
    db, service, identity, runtime = await _assembly_runtime(monkeypatch, clip)
    real_export = service.export

    async def export(*, kind, **kwargs):
        if kind == 'clips':
            raise RuntimeError('EntityTooLarge')
        return await real_export(kind=kind, **kwargs)

    monkeypatch.setattr(service, 'export', export)
    with pytest.raises(autonomous_output.AssemblyIncomplete) as caught:
        await autonomous_output.assemble(runtime, progress={'completed': 23, 'total': 23})
    failure = caught.value
    assert failure.kind == 'clips' and failure.completed_kinds == ['images', 'storyboard']
    report = failure.report()
    assert (report['completed'], report['total']) == (23, 23)
    assert report['reason_code'] == 'assembly_export_failed' and report['requires_user_input'] is False
    assert report['assembly'] == {'failing_kind': 'clips', 'completed_kinds': ['images', 'storyboard'],
        'remaining_kinds': ['clips', 'film'], 'resumable': True}
    assert 'EntityTooLarge' in str(failure)
    # The kinds that landed stay durable and are reused, not repurchased.
    assert await service.existing_export(**identity, projection=await service.current(
        **identity, authoring_revision=runtime.context['authoring_revision'], previews=False),
        kind='images') is not None
    monkeypatch.setattr(service, 'export', real_export)
    reference = await autonomous_output.assemble(runtime, progress={'completed': 23, 'total': 23})
    async def read(project, user, ref, role):
        return await service._json(identity, ref, role)
    result = await autonomous_output.verify(db, SimpleNamespace(cloud=service.cloud, _json=read),
        **identity, run_id=runtime.identity['run_id'], reference=reference)
    assert [item['kind'] for item in result['exports']] == list(autonomous_output.EXPORT_KINDS)


@pytest.mark.asyncio
async def test_export_streams_clip_bytes_into_the_archive_instead_of_preloading_them(monkeypatch, clip):
    """Every accepted clip used to sit in RAM at 200 MB each before the zip opened."""
    from pathlib import Path
    from tempfile import TemporaryDirectory

    _, service, identity, runtime = await _assembly_runtime(monkeypatch, clip)
    projection = await service.current(**identity,
        authoring_revision=runtime.context['authoring_revision'], previews=False)
    assert len(projection['clips']) > 1
    real_read = service.cloud.read
    with TemporaryDirectory() as scratch:
        archive = Path(scratch) / 'clips.zip'
        fetched = []

        async def read(**kwargs):
            artifact, raw = await real_read(**kwargs)
            if artifact.role == 'clip':
                # Lazy reads happen inside the open archive; eager preloading
                # would have drained every clip before the zip existed.
                fetched.append((artifact.artifact_id, archive.exists()))
            return artifact, raw

        monkeypatch.setattr(service.cloud, 'read', read)
        await service.export(**identity, projection=projection, kind='clips', destination=Path(scratch))
    # Identity preflight reads the index, so each clip is downloaded once only.
    assert len(fetched) == len(projection['clips'])
    assert all(during_archive for _, during_archive in fetched)


@pytest.mark.asyncio
async def test_worker_result_reports_the_failing_export_kind_not_a_discarded_lane(monkeypatch, tmp_path):
    import json
    from unittest.mock import AsyncMock
    from uuid import uuid4

    from pipeline.directing import runtime as runtime_module
    from pipeline.production.runs import ProductionRuns
    from tests.test_ms_cloud_artifacts import StorageDouble

    db = StorageDouble()
    identity = {'project_id': 'test-project', 'user_id': db.user, 'run_id': str(uuid4())}
    monkeypatch.setattr(runtime_module, '_recover_before_authoring', AsyncMock(return_value=(
        {'format': 'ms.paid_recovery/v1', 'results': []}, {'operation': 'clips'}, identity)))
    monkeypatch.setattr(runtime_module, 'load_claimed_run',
        AsyncMock(return_value={**identity, 'revision_stamp': {'board_revision': 'board-1'}}))
    monkeypatch.setattr(runtime_module, '_execute_claimed', AsyncMock(
        side_effect=autonomous_output.AssemblyIncomplete(
            'Automatic assembly stopped on the clips export: EntityTooLarge',
            kind='clips', completed_kinds=['images', 'storyboard'], completed=23, total=23)))
    result = await runtime_module.run_claimed(db, project_dir=tmp_path / 'test-project')
    assert result['status'] == 'needs_input' and result['stage'] == 'clips'
    assert (result['completed'], result['total']) == (23, 23)
    assert result['assembly']['failing_kind'] == 'clips'
    assert result['assembly']['remaining_kinds'] == ['clips', 'film']
    _, raw = await ProductionRuns(db).cloud.read(project_id='test-project', user_id=db.user,
        artifact_id=result['diagnostic_reference']['artifact_id'])
    diagnostic = json.loads(raw)
    assert diagnostic['reason_code'] == 'assembly_export_failed'
    assert diagnostic['assembly']['completed_kinds'] == ['images', 'storyboard']
