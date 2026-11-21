import test from 'node:test';
import assert from 'node:assert/strict';
import { NATIVE_MEDIA_TOOLS, nativeMediaCatalog } from '../src/core/native-media.js';
import { SCOPES } from '../src/core/config.js';

// Full name parity for the native bridge catalog (audit #6): the catalog builder silently drops a listed name
// that no longer resolves to a tool, so a rename on either side would shrink the agent's surface unnoticed.
test('every listed native tool resolves in the full-scope catalog, in list order', () => {
  const catalog = nativeMediaCatalog([...SCOPES]);
  assert.deepEqual(catalog.tools.map(t => t.name), [...NATIVE_MEDIA_TOOLS]);
});
