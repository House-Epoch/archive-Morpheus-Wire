import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { existsSync, readFileSync } from 'node:fs';
import { SHARED_CONTRACT, STUDIO_STEP_TOOLS, SYSTEM } from './chat-instructions.mjs';

// ONE CONTRACT (Nik, D5): the production flow and the co-author guidance are written once, in Story Atom skill/shared-contract.md, and reach
// the Studio chat word for word from studio/shared-contract.md. The same hash is pinned in Story Atom's test/sa/shared_contract.test.mjs: a
// change to either copy fails here until both copies and both pins change together. The surfaces differ only in the tool names per step.
const SHARED_CONTRACT_SHA256 = '08fac64907b2970712635413fc82ac4b81bff90e45f3d6514b86e529bafe5a9a';
// Per-repository vault metadata is outside the exact pinned instruction body.
const norm = t => t.replace(/\r\n?/g, '\n').replace(/^---\n[\s\S]*?\n---(?:\n|$)/, '').trim();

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

// Owner decision 2026-11-11: the external catalog's own instruction text and flow are retired. Its endpoints stay (the Story Atom connector
// reads the tools, API operations, handoffs and delivery from it); what it says about how to work is the shared contract plus a pointer.
test('external catalog: same tools and API operations, and the shared contract instead of a second rule set', async () => {
  const { default: express } = await import('express');
  const { mountExternalAgent, EXTERNAL_INSTRUCTIONS } = await import('./external-agent.mjs');
  const app = express();
  app.get('/studio-api/projects', (_q, r) => r.json({}));
  const catalog = mountExternalAgent(app, { json: express.json(), serviceToken: 'x'.repeat(32), verifyPerson: async () => null,
    modelTools: () => [{ name: 'projects' }], executeTool: async () => null, publicOrigin: 'https://studio.test', loopbackOrigin: 'http://127.0.0.1:1', sourceCommit: 'c' }).catalog();
  assert.equal(catalog.instructions, EXTERNAL_INSTRUCTIONS);
  assert.ok(catalog.instructions.startsWith(SHARED_CONTRACT));
  assert.ok(catalog.instructions.length < SHARED_CONTRACT.length + 500, 'a pointer, not a second rule set');
  assert.deepEqual(catalog.tools, [{ name: 'projects' }]);
  assert.ok(catalog.api_operations.some(op => op.operation === 'GET /studio-api/projects'));
  assert.ok(Array.isArray(catalog.handoffs) && typeof catalog.delivery === 'string');
});
