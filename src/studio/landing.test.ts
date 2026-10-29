import test from 'node:test';
import assert from 'node:assert/strict';
import { landingHash, pickProject, routeProject } from './landing.ts';

const NONE: ReadonlySet<string> = new Set();
const ID = 'project_abc_123';

test('a fresh load, reload or return to a project address lands on the shelf', () => {
  assert.equal(landingHash('#/studio/' + ID, NONE), '#/studio');
  assert.equal(landingHash('#studio/' + ID, NONE), '#/studio');
  assert.equal(landingHash('#/studio', NONE), '#/studio');
});

test('a sign-in return lands on the shelf and keeps its result for the payer notice', () => {
  // Older tabs stored the project address before the sign-in; the reload after it is not a pick.
  assert.equal(landingHash('#/studio/' + ID + '?provider=higgsfield&status=connected', NONE), '#/studio?provider=higgsfield&status=connected');
  assert.equal(landingHash('#/studio?provider=runway&status=denied', NONE), '#/studio?provider=runway&status=denied');
});

test('a stale, archived or malformed project address falls back to the shelf', () => {
  // An archived or deleted project is never picked from its old address, so it is not opened from it.
  assert.equal(landingHash('#/studio/project_archived_1', new Set(['project_other'])), '#/studio');
  assert.equal(landingHash('#/studio/not-a-project', NONE), '#/studio');
  assert.equal(landingHash('#/studio/%E0%A4%A', NONE), '#/studio');
  assert.equal(routeProject('studio/%E0%A4%A'), null);
});

test('a picked project opens its room', () => {
  assert.equal(landingHash('#/studio/' + ID, new Set([ID])), '#/studio/' + ID);
  assert.equal(landingHash('#/studio/project_tape_9'), '#/studio');
  pickProject('project_tape_9');
  assert.equal(landingHash('#/studio/project_tape_9'), '#/studio/project_tape_9');
  assert.equal(routeProject('studio/project_tape_9'), 'project_tape_9');
});

test('other pages are left alone', () => {
  for (const hash of ['', '#/', '#/settings', '#/connectors?tab=media&provider=runway&status=connected', '#/workspace']) {
    assert.equal(landingHash(hash, NONE), hash);
  }
  assert.equal(routeProject('studio'), null);
});
