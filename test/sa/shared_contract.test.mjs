import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { existsSync, readFileSync } from 'node:fs';
import { SKILL, TOOLS } from '../../service/sa/tools.mjs';
import { createHostInstructions } from '../../service/sdk/host-instructions.mjs';

// ONE CONTRACT (Nik, D5): skill/shared-contract.md is the one source of the production flow and the co-author guidance. Outside agents read
// it in the served skill and the composed host text; the web Studio chat reads the same words from its copy (cloud-studio
// studio/shared-contract.md), whose test pins this same hash. Change the text: update this file, copy it there, update both pins.
const SHARED_CONTRACT_SHA256 = '08fac64907b2970712635413fc82ac4b81bff90e45f3d6514b86e529bafe5a9a';
// Per-repository vault metadata is outside the exact pinned instruction body.
const norm = t => t.replace(/\r\n?/g, '\n').replace(/^---\n[\s\S]*?\n---(?:\n|$)/, '').trim();
const SHARED = norm(readFileSync(new URL('../../skill/shared-contract.md', import.meta.url), 'utf8'));

test('shared contract: the source is the pinned text and both outside surfaces carry it word for word, first', async () => {
  assert.equal(createHash('sha256').update(SHARED).digest('hex'), SHARED_CONTRACT_SHA256, 'changed? copy it to cloud-studio and update both pins');
  assert.ok(norm(SKILL()).includes(SHARED), 'served skill');
  assert.ok(norm(readFileSync(new URL('../../AGENTS.md', import.meta.url), 'utf8')).includes(SHARED), 'AGENTS.md');
  const { text } = await createHostInstructions().compose({ skill: SKILL(), tools: TOOLS.map(t => ({ name: t.name })) });
  assert.ok(norm(text).startsWith(SHARED), 'the composed host text opens with it');
  // The shared words name no tool: each surface binds its own tools per step after it.
  assert.doesNotMatch(SHARED, /\b(story_atom|morpheus)_[a-z_]+|\bget_skill\b/);
  assert.match(norm(SKILL()), new RegExp(SHARED.slice(-40).replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '\\nTOOLS FOR EACH STEP ON THIS CONNECTION'));
});

test('shared contract: identical to the web Studio copy when that checkout sits beside this one', t => {
  const copy = new URL('../../../cloud-studio/studio/shared-contract.md', import.meta.url);
  if (!existsSync(copy)) return t.skip('cloud-studio checkout not beside this repo; the pinned hash still holds both sides');
  assert.equal(norm(readFileSync(copy, 'utf8')), SHARED);
});
