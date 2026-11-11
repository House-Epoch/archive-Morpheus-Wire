import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { TOOLS } from '../../service/sa/tools.mjs';

// Full tool-name parity sweep (audit #6): every story_atom_* name the agent-facing docs mention must be a tool
// that exists, and every offered tool must be mentioned somewhere an agent reads - a rename on either side fails
// here instead of silently stranding an agent on a name nothing answers to.
const DOCS = ['skill/SKILL.md', 'skill/CONNECT.md']
  .map(p => readFileSync(new URL('../../' + p, import.meta.url), 'utf8')).join('\n');
// Person-only by design: the widget press backing the approval card. It is hidden from agent catalogs and must
// stay unnamed in agent instructions; naming it here is the deliberate exception, reviewed with the tool list.
const INTENTIONALLY_UNNAMED = new Set(['story_atom_press']);

test('every story_atom_* name in the skill docs is an offered tool', () => {
  const offered = new Set(TOOLS.map(t => t.name));
  const named = [...new Set(DOCS.match(/story_atom_[a-z_]+/g) ?? [])];
  assert.deepEqual(named.filter(n => !offered.has(n)), []);
});

test('every offered tool is mentioned in the skill docs, except the intentionally unnamed', () => {
  const missing = TOOLS.map(t => t.name).filter(n => !INTENTIONALLY_UNNAMED.has(n) && !DOCS.includes(n));
  assert.deepEqual(missing, []);
});

test('the repo agent file carries the same operator flow block as the served skill', () => {
  const block = (text, end) => { const i = text.indexOf('OPERATOR FLOW (read first'); return text.slice(i, text.indexOf(end, i)).trimEnd(); };
  const skill = readFileSync(new URL('../../skill/SKILL.md', import.meta.url), 'utf8');
  const agents = readFileSync(new URL('../../AGENTS.md', import.meta.url), 'utf8');
  assert.equal(block(agents, '\nExecute'), block(skill, '\nWhile NOT SATISFIED'));
});
