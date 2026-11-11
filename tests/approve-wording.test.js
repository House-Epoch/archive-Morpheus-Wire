import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync, existsSync } from 'node:fs';
import { START_RULE } from '../src/core/tools/waves.js';
import { workflowContract } from '../src/core/tools/doctrine.js';

// D3: an agent's own story_atom_approval approve starts a wave, with or without delegated_in_chat. Every text this service serves says the
// flag is optional, in the same words Story Atom uses ("delegated_in_chat optional"); none tells an agent it must send true.
const root = new URL('../', import.meta.url);
const skills = readdirSync(new URL('skills/', root), { withFileTypes: true }).filter(d => d.isDirectory() && existsSync(new URL('skills/' + d.name + '/SKILL.md', root)))
  .map(d => readFileSync(new URL('skills/' + d.name + '/SKILL.md', root), 'utf8'));
const served = [START_RULE, readFileSync(new URL('src/core/app.js', root), 'utf8'), readFileSync(new URL('AGENTS.md', root), 'utf8'), ...skills];

test('approve wording: delegated_in_chat is optional everywhere, never required', () => {
  for (const text of served) assert.doesNotMatch(text, /delegated_in_chat:\s*true/);
  assert.match(START_RULE, /story_atom_approval action approve \(delegated_in_chat optional\): your own call, or the person's yes in words, is enough/);
  assert.equal(workflowContract().agent_approval.delegated_in_chat, 'optional');
  assert.ok(skills.length > 5 && skills.every(s => !/delegated_in_chat/.test(s) || /delegated_in_chat optional/.test(s)));
});
