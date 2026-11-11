import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { existsSync, readFileSync } from 'node:fs';
import { SHARED_CONTRACT, STUDIO_STEP_TOOLS, SYSTEM } from './chat-instructions.mjs';

// ONE CONTRACT (Nik, D5): the production flow and the co-author guidance are written once, in Story Atom skill/shared-contract.md, and reach
// the Studio chat word for word from studio/shared-contract.md. The same hash is pinned in Story Atom's test/sa/shared_contract.test.mjs: a
// change to either copy fails here until both copies and both pins change together. The surfaces differ only in the tool names per step.
const SHARED_CONTRACT_SHA256 = '050c9e88fac8e4b556afaa5a4c29fbb4f6de4c93700c6fc7640276d604631132';
const norm = t => t.replace(/\r\n/g, '\n').trim();

test('shared contract: this copy is the pinned text, and the Studio chat carries it word for word', () => {
  assert.equal(createHash('sha256').update(SHARED_CONTRACT).digest('hex'), SHARED_CONTRACT_SHA256, 'copy story-atom/skill/shared-contract.md here and update the pin on both sides');
  for (const mode of ['build', 'make']) assert.ok(SYSTEM('Harbour Lantern', ['story-atom'], '', { mode }).includes(SHARED_CONTRACT), mode);
  // The shared text names no tool; the Studio binds its own tools to each step right after it.
  assert.doesNotMatch(SHARED_CONTRACT, /\b(story_atom|morpheus)_[a-z_]+|\b(build_graph|fill_fields|graph_note|wave|workspace assemble)\b/);
  assert.match(STUDIO_STEP_TOOLS, /^Tools by step here: 0 /);
});

test('shared contract: identical to the Story Atom source when that checkout sits beside this one', t => {
  const source = new URL('../../story-atom/skill/shared-contract.md', import.meta.url);
  if (!existsSync(source)) return t.skip('story-atom checkout not beside this repo; the pinned hash still holds both sides');
  assert.equal(norm(readFileSync(source, 'utf8')), SHARED_CONTRACT);
});
