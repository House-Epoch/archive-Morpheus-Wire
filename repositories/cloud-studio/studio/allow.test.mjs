import test from 'node:test';
import assert from 'node:assert/strict';
import { CALL_ALLOW, callAllowed } from './allow.mjs';
import { FORBIDDEN } from './tools.mjs';

test('listed names are allowed on their own service', () => {
  for (const [service, names] of Object.entries(CALL_ALLOW)) for (const n of names) assert.equal(callAllowed(service, n), true, `${service}/${n}`);
  assert.equal(callAllowed('sa', 'story_atom_find'), true);
  assert.equal(callAllowed('sdk', 'open_workspace'), true);
});

test('a listed name on the wrong service is denied', () => {
  assert.equal(callAllowed('mw', 'story_atom_find'), false);
  assert.equal(callAllowed('sa', 'open_workspace'), false);
});

test('approvals, execution, start and tricks are denied', () => {
  for (const n of ['story_atom_press', 'story_atom_approve', 'story_atom_approval', 'get_approval_state', 'request_wave_approval',
    'morpheus_request_wave_approval', 'morpheus_execute_provider_job', 'story_atom_start', 'constructor', '__proto__', 'toString', 'hasOwnProperty']) {
    for (const s of ['sa', 'mw', 'sdk']) assert.equal(callAllowed(s, n), false, `${s}/${n}`);
  }
  for (const s of ['constructor', '__proto__', 'toString', 'nope', '', undefined, null, 5]) assert.equal(callAllowed(s, 'story_atom_find'), false);
  for (const n of [undefined, null, 5, {}, ['story_atom_find'], '']) assert.equal(callAllowed('sa', n), false);
});

test('every FORBIDDEN entry is denied on every service', () => {
  assert.ok(FORBIDDEN.size > 0);
  for (const n of FORBIDDEN) for (const s of Object.keys(CALL_ALLOW)) assert.equal(callAllowed(s, n), false, `${s}/${n}`);
});

test('the allowlist is frozen', () => {
  assert.ok(Object.isFrozen(CALL_ALLOW));
});
