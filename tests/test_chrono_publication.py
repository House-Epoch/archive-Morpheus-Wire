"""Cloud pointer orchestration; Store and SQL contracts are tested separately."""
from copy import deepcopy
import hashlib
from uuid import uuid4

import pytest

from pipeline.storyatom import chrono_publication as repair
from pipeline.storyatom import source_repair as legacy
from tests.test_ms_source_repair import SourceCloud

BUILD = 'abcdef123456' + 'a'*28


class PublicationCloud(SourceCloud):
    async def select_rows(self, table, *, filters, columns=None):
        if table == 'morpheuswire_source_repairs':
            return [deepcopy(self.source_receipt)]
        if table == 'morpheuswire_chrono_publications':
            if 'project_id' in filters:
                return list(deepcopy(self.receipts).values())
            record = self.receipts.get(filters['id'][3:])
            return [deepcopy(record)] if record else []
        return await super().select_rows(table, filters=filters, columns=columns)

    async def rpc(self, name, args):
        if name == 'morpheuswire_publish_chrono_response':
            name = 'morpheuswire_publish_source_repair'
        return await super().rpc(name, args)


@pytest.fixture
def cloud(monkeypatch):
    monkeypatch.setattr(legacy, 'PROJECT', repair.PROJECT)
    monkeypatch.setenv('MORPHEUSWIRE_BUILD_REVISION', BUILD)
    db = PublicationCloud()
    for path in repair.PATHS+repair.INPUTS:
        raw, identity = ('original:'+path).encode(), str(uuid4())
        db.rows[identity] = dict(id=identity, project_id=repair.PROJECT, logical_path=path,
            storage_bucket='project-assets', storage_object_path='source/'+identity,
            checksum_sha256=hashlib.sha256(raw).hexdigest(), byte_size=len(raw),
            content_type=repair.artifact_type(path)[1], asset_kind='project_file', metadata={})
        db.objects['project-assets/source/'+identity] = raw
    db.source_receipt = {'project_id': repair.PROJECT, 'owner_user_id': repair.OWNER,
        'after_assets': [repair.pointer(r) for r in db.rows.values() if r['logical_path'] in repair.SOURCE_PATHS]}
    monkeypatch.setattr(repair, 'CHECKPOINT_SHA', next(r['checksum_sha256'] for r in db.rows.values() if r['logical_path'] == repair.PATHS[0]))
    monkeypatch.setattr(repair, 'require_checkpoint_source_authority', lambda *_: {
        'canonical_documents': ['source_files/'+repair.SOURCE], 'authoritative_row_count': 1382})
    db.applied = []
    async def sdk(project, mode, publication_id, authority):
        if mode == 'apply':
            db.applied.append(project)
            for path in repair.PATHS:
                (project/path).write_bytes(('published:'+path).encode())
        else:
            assert all(not p.exists() for p in db.applied), 'Discard all apply scratch before cold verification'
            assert (project/repair.PATHS[0]).read_bytes().startswith(b'published:')
        return {'total_chr': 484, 'provider_submissions': 0, 'paid_history_sha256': 'unchanged'}
    monkeypatch.setattr(repair, 'sdk', sdk)
    return db


@pytest.mark.asyncio
async def test_cloud_publish_discard_restore_and_second_application_no_op(cloud):
    identity = str(uuid4())
    result = await repair.run_publication(cloud, publication_id=identity, build_revision=BUILD, apply=True)
    assert result['status'] == 'complete'
    assert len(cloud.publishes) == 1
    await repair.require_verified_publication(cloud, repair.PROJECT)
    again = await repair.run_publication(cloud, publication_id=identity, build_revision=BUILD, apply=True)
    assert again['status'] == 'verified_existing' and len(cloud.publishes) == 1


@pytest.mark.asyncio
async def test_review_does_not_write_cloud_or_dispatch(cloud):
    before = deepcopy(cloud.rows)
    result = await repair.run_publication(cloud, publication_id=str(uuid4()), build_revision=BUILD)
    assert result['status'] == 'eligible' and cloud.rows == before
    assert not cloud.claims and not cloud.publishes and not cloud.requests


@pytest.mark.asyncio
async def test_pointer_failure_leaves_authority_unchanged(cloud):
    before = deepcopy(cloud.rows)
    cloud.fail_publish = True
    with pytest.raises(ValueError):
        await repair.run_publication(cloud, publication_id=str(uuid4()), build_revision=BUILD, apply=True)
    assert all(cloud.rows[k] == v for k,v in before.items()) and not cloud.receipts


@pytest.mark.asyncio
async def test_failed_publication_can_resume_same_identity_from_cloud(cloud):
    identity = str(uuid4())
    cloud.fail_publish = True
    with pytest.raises(ValueError):
        await repair.run_publication(cloud, publication_id=identity, build_revision=BUILD, apply=True)
    cloud.fail_publish = False
    result = await repair.run_publication(cloud, publication_id=identity, build_revision=BUILD, apply=True)
    assert result['status'] == 'complete' and len(cloud.receipts) == 1


@pytest.mark.asyncio
async def test_terminal_failure_stays_blocked_until_explicit_verification(cloud):
    identity = str(uuid4())
    cloud.fail_terminal = True
    with pytest.raises(ValueError):
        await repair.run_publication(cloud, publication_id=identity, build_revision=BUILD, apply=True)
    with pytest.raises(ValueError, match='Cold verification'):
        await repair.require_verified_publication(cloud, repair.PROJECT)
    cloud.fail_terminal, cloud.live = False, False
    result = await repair.run_publication(cloud, publication_id=identity, build_revision=BUILD, apply=True)
    assert result['status'] == 'verified_existing' and len(cloud.publishes) == 1
    await repair.require_verified_publication(cloud, repair.PROJECT)


@pytest.mark.asyncio
async def test_source_receipt_and_build_conflicts_stop_before_claim(cloud):
    with pytest.raises(ValueError, match='exact deployed build'):
        await repair.run_publication(cloud, publication_id=str(uuid4()), build_revision='d'*40, apply=True)
    cloud.source_receipt['after_assets'][2]['checksum_sha256'] = 'd'*64
    with pytest.raises(ValueError, match='source pointer changed'):
        await repair.run_publication(cloud, publication_id=str(uuid4()), build_revision=BUILD, apply=True)
    assert not cloud.claims
