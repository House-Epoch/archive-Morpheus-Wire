import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

// Every rpc the repository calls must be routable by the local client (local mode had no mwcp_assembly_gateway:
// start_assembly / read_assembly failed with "unknown rpc" in the local app).
test('local client routes every repository rpc', () => {
  const db = readFileSync(new URL('../src/core/db.js', import.meta.url), 'utf8');
  const local = readFileSync(new URL('../src/core/local.js', import.meta.url), 'utf8');
  const names = [...new Set([...db.matchAll(/rpc\('([a-z_]+)'/g)].map(m => m[1]))];
  const missing = names.filter(n => !new RegExp('^  ' + n + ':', 'm').test(local));
  assert.deepEqual(missing, []);
});
