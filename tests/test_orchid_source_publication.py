"""Cloud orchestration failures; real SQL transaction contracts live in tests/postgres."""
from copy import deepcopy
import hashlib
from pathlib import Path
from uuid import uuid4

import pytest

from pipeline.storyatom import orchid_source_repair as repair
from pipeline.storyatom import source_repair as legacy
from tests.test_ms_source_repair import SourceCloud


class OrchidCloud(SourceCloud):
    async def rpc(self, name, args):
        if name == 'morpheuswire_publish_source_authority_repair':
            assert len(args['p_before']) == len(args['p_after']) == 7
            name = 'morpheuswire_publish_source_repair'
        return await super().rpc(name, args)


@pytest.fixture
def cloud(monkeypatch):
    monkeypatch.setattr(legacy, 'PROJECT', repair.PROJECT)
    db = OrchidCloud()
    for path in repair.PATHS + repair.INPUTS:
        raw = ('original:' + path).encode()
        identity = str(uuid4())
        db.rows[identity] = dict(id=identity, project_id=repair.PROJECT, logical_path=path,
            storage_bucket='project-assets', storage_object_path='source/'+identity,
            checksum_sha256=hashlib.sha256(raw).hexdigest(), byte_size=len(raw),
            content_type=repair.artifact_type(path)[1], asset_kind='project_file', metadata={})
        db.objects['project-assets/source/'+identity] = raw
    monkeypatch.setattr(repair, 'CHECKPOINT_SHA', next(r['checksum_sha256'] for r in db.rows.values() if r['logical_path'].endswith('/store.db')))
    applied = []
    async def sdk(project, mode, repair_id, expected=None):
        if mode == 'apply':
            applied.append(project)
            for path in repair.PATHS[:5]:
                (project/path).write_bytes(('reconciled:'+path).encode())
        if mode == 'verify':
            assert applied and all(not path.exists() for path in applied), 'Apply scratch must be discarded before verification'
            assert (project/repair.PATHS[0]).read_bytes().startswith(b'reconciled:')
        return {'history': {'calls_sha256': 'unchanged'}, 'authoring_calls': 73}
    monkeypatch.setattr(repair, 'sdk', sdk)
    def documents(project):
        for path in repair.PATHS[5:]:
            (project/path).write_bytes(('reconciled:'+path).encode())
    monkeypatch.setattr(repair, 'reconcile_documents', documents)
    monkeypatch.setattr(repair, 'verify_authority', lambda _: {'canonical_documents': 1})
    db.applied = applied
    return db


@pytest.mark.asyncio
async def test_seven_pointer_publish_discard_restore_and_replay(cloud):
    repair_id = str(uuid4())
    original = deepcopy(cloud.rows)
    result = await repair.run_repair(cloud, repair_id=repair_id, apply=True)
    assert result['status'] == 'complete' and result['verification']['scratch_discarded']
    assert len(cloud.applied) == 1
    assert len(cloud.publishes) == 1
    for row in original.values():
        if row['logical_path'] in repair.INPUTS:
            assert cloud.rows[row['id']] == row
        else:
            assert cloud.rows[row['id']]['checksum_sha256'] != row['checksum_sha256']
    replay = await repair.run_repair(cloud, repair_id=repair_id, apply=True)
    assert replay['status'] == 'verified_existing' and len(cloud.applied) == 1


@pytest.mark.asyncio
async def test_publication_failure_preserves_all_visible_pointers(cloud):
    before = deepcopy(cloud.rows)
    cloud.fail_publish = True
    with pytest.raises(ValueError, match='pointer conflict'):
        await repair.run_repair(cloud, repair_id=str(uuid4()), apply=True)
    assert all(cloud.rows[key] == value for key, value in before.items())
    assert not cloud.receipts
    assert all(not p.exists() for p in cloud.applied)


@pytest.mark.asyncio
async def test_review_has_no_cloud_writes_or_claim(cloud):
    before = deepcopy(cloud.rows)
    result = await repair.run_repair(cloud, repair_id=str(uuid4()))
    assert result['status'] == 'reviewed' and cloud.rows == before
    assert not cloud.requests and not cloud.claims and not cloud.applied


@pytest.mark.asyncio
async def test_changed_checkpoint_stops_before_claim(cloud):
    row = next(v for v in cloud.rows.values() if v['logical_path'] == repair.PATHS[0])
    raw = b'changed checkpoint'
    row.update(checksum_sha256=hashlib.sha256(raw).hexdigest(), byte_size=len(raw))
    cloud.objects[row['storage_bucket']+'/'+row['storage_object_path']] = raw
    with pytest.raises(ValueError, match='checkpoint changed'):
        await repair.run_repair(cloud, repair_id=str(uuid4()), apply=True)
    assert not cloud.claims and not cloud.applied


@pytest.mark.asyncio
async def test_active_owner_work_blocks_reconciliation(cloud):
    cloud.jobs['owner-work'] = {'status': 'running', 'job_key': 'owner-work'}
    with pytest.raises(ValueError, match='active work'):
        await repair.run_repair(cloud, repair_id=str(uuid4()), apply=True)
    assert not cloud.claims and not cloud.requests


@pytest.mark.asyncio
async def test_corrupt_cloud_bytes_fail_before_provider_free_sdk(cloud):
    cloud.corrupt = True
    with pytest.raises(ValueError, match='cloud asset bytes'):
        await repair.run_repair(cloud, repair_id=str(uuid4()), apply=True)
    assert not cloud.applied and not cloud.claims
