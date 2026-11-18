import test from 'node:test';
import assert from 'node:assert/strict';
import { createSpatialOwnerHost } from '../studio/v2-spatial-owner.mjs';

test('missing explicit spatial DB never borrows another pool or activates cache authority', async () => {
  let constructed = false;
  const host = createSpatialOwnerHost({ sql: null, spatialNode: { createSpatialOwnerPort() { constructed = true; } } });
  assert.equal(host.spatialOwner, null);
  await assert.rejects(() => host.spatialContext('project', 'owner'), /spatial_database_unavailable/);
  assert.equal(constructed, false);
});

test('spatial context verifies Story access and pins the actual owner fence only for writes', async () => {
  let pinned = 0;
  const repository = { getWriteContext: async (ctx) => { pinned++; return { ...ctx, expectedEpoch: 7, callerImpl: 'candidate' }; } };
  const host = createSpatialOwnerHost({ sql: {}, spatialNode: { createSpatialOwnerPort: () => repository },
    verifiedPrincipal: (id) => id === 'verified' ? 'owner' : null,
    resolveProjectAccess: async ({ projectId, verifiedAuthId }) => projectId === 'project' && verifiedAuthId === 'owner'
      ? { projectId, accessRole: 'owner' } : null,
  });
  const read = await host.spatialContext('project', 'verified', { access: 'read' });
  assert.deepEqual(read, { projectId: 'project', ownerAuthId: 'owner', principalId: 'owner' });
  assert.equal(pinned, 0);
  const write = await host.spatialContext('project', 'verified', { access: 'write' });
  assert.equal(write.expectedEpoch, 7); assert.equal(pinned, 1);
  await assert.rejects(() => host.spatialContext('other', 'verified'), /spatial_project_not_found/);
  await assert.rejects(() => host.spatialContext('project', 'unverified'), /spatial_verified_owner_required/);
  assert.equal(pinned, 1);
});
