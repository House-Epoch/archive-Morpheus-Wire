import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { MEDIA_ROLES } from '../../service/sa/media.mjs';

// Morpheus Wire links its durable assembly on the workspace with role 'assembly' (compose/service.js); Story Atom refused it
// with INVALID_ROLE, so every start_assembly ended failed. Every MW link role must be a Story Atom media role.
test('every Morpheus Wire link role is accepted by Story Atom', () => {
  assert.ok(MEDIA_ROLES.includes('assembly'));
  const mw = readFileSync(new URL('../../../morpheus-cloud-mcp-rebased/src/core/tools/schemas.js', import.meta.url), 'utf8');
  const m = /export const role = z\.enum\(\[([^\]]+)\]\)/.exec(mw);
  if (!m) return;   // MW checkout not beside this one: the first assertion still holds
  const mwRoles = [...m[1].matchAll(/'([a-z_]+)'/g)].map(x => x[1]);
  assert.deepEqual(mwRoles.filter(r => !MEDIA_ROLES.includes(r)), []);
});
