"""Optional cache survives new hosts solely through Supabase interfaces."""
from uuid import uuid4
import pytest
from pipeline.storyatom.audience_context import CloudAudienceCache
from tests.test_ms_cloud_artifacts import StorageDouble

class AudienceCloud(StorageDouble):
    async def select_rows(self, table, *, filters, columns=None):
        if table == 'morpheuswire_project_assets' and 'metadata->>namespace' in filters:
            return [row for row in self.rows.values() if row['project_id'] == filters['project_id'][3:]
                and row['metadata']['namespace'] == filters['metadata->>namespace'][3:]
                and row['metadata']['source_request_id'] == filters['metadata->>source_request_id'][3:]][:2]
        return await super().select_rows(table, filters=filters, columns=columns)

@pytest.mark.asyncio
async def test_new_host_rehydrates_cache_and_distinct_input_keys_do_not_alias():
    cloud = AudienceCloud()
    first = CloudAudienceCache(cloud, project_id='test-project', user_id=cloud.user)
    artifact = {'format':'storyatom.audience_context/v1','text':'The audience suspects a debt.',
                'scope':'feature-length','graph_revision':'graph','source_hash':'source'}
    assert await first.read('a'*64) is None
    await first.write('a'*64, artifact)
    del first
    replacement = CloudAudienceCache(cloud, project_id='test-project', user_id=cloud.user)
    assert await replacement.read('a'*64) == artifact
    assert await replacement.read('b'*64) is None
    await replacement.write('b'*64, artifact)
    assert await replacement.read('b'*64) == artifact
    assert len(cloud.rows) == 2
    assert all(row['storage_bucket']=='project-assets' for row in cloud.rows.values())

@pytest.mark.asyncio
async def test_cache_enforces_owner_and_artifact_integrity():
    cloud = AudienceCloud()
    cache = CloudAudienceCache(cloud, project_id='test-project', user_id=cloud.user)
    await cache.write('a'*64, {'text':'Context'})
    with pytest.raises(PermissionError):
        await CloudAudienceCache(cloud, project_id='test-project', user_id=str(uuid4())).read('a'*64)
    cloud.corrupt = True
    with pytest.raises(Exception, match='checksum|integrity|verification'):
        await cache.read('a'*64)
