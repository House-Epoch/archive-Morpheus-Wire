import test from 'node:test';
import assert from 'node:assert/strict';
import { createSpatialHostPort } from '../studio/v2-spatial-host.mjs';

test('spatial host resolves scope from authenticated invocation context outside payload', async () => {
  const calls = [];
  const store = { buildSpatialPrevis: async (...args) => { calls.push(args); return { compiledDigest: 'digest' }; } };
  const port = createSpatialHostPort({ store, mediaContext: async (projectId, identity, options) => {
    assert.equal(identity, 'verified'); assert.equal(options.access, 'read');
    return { projectId, ownerAuthId: identity };
  } });
  const payload = { ownerContext: { ownerAuthId: 'forged' }, tpId: 'tp_0001' };
  await assert.rejects(() => port.buildPrevis({ projectId: 'project', payload }), /spatial_verified_owner_required/);
  const output = await port.buildPrevis({ projectId: 'project', payload, context: { projectId: 'project', ownerAuthId: 'verified' } });
  assert.equal(output.compiledDigest, 'digest');
  assert.equal(calls.length, 1);
  assert.equal(calls[0][1].tpId, payload.tpId);
  assert.equal(calls[0][2], 'verified');
});

test('capture host requests pinned write context and rejects a mismatched owner scope before capture', async () => {
  let captures = 0;
  const port = createSpatialHostPort({ store: { renderSpatialCaptures: async () => { captures++; } },
    mediaContext: async (projectId, identity, options) => {
      assert.equal(options.access, 'write'); return { projectId, ownerAuthId: 'other' };
    } });
  await assert.rejects(() => port.renderCapture({ projectId: 'project', context: { projectId: 'project', ownerAuthId: 'verified' } }), /spatial_owner_scope_mismatch/);
  assert.equal(captures, 0);
});
