// LOCAL MODE side door: the agent-facing /mcp endpoint never offers or runs the person-only press. Cloud is unchanged.
import test from 'node:test';
import assert from 'node:assert/strict';
import { startStoryAtom } from '../helpers/sa_server.mjs';

test('local mode: /mcp refuses story_atom_press and omits it from tools/list', async t => {
  const sa = await startStoryAtom({ env: { SA_LOCAL_USER: 'user_local' } }); t.after(sa.close);
  const names = (await sa.mcp(null, 'tools/list')).tools.map(x => x.name);
  assert.ok(names.includes('story_atom_projects'));
  assert.ok(!names.includes('story_atom_press'));
  const r = await sa.mcp(null, 'tools/call', { name: 'story_atom_press', arguments: { ticket: 'x', payload: {} } });
  assert.equal(r.isError, true);
  assert.equal(r.structuredContent.code, 'PRESS_NOT_FROM_WIDGET');
});

test('cloud mode: story_atom_press is unchanged (still listed)', async t => {
  const sa = await startStoryAtom(); t.after(sa.close);
  const { token } = await sa.signIn('ada');
  const names = (await sa.mcp(token, 'tools/list')).tools.map(x => x.name);
  assert.ok(names.includes('story_atom_press'));
});
