import test from 'node:test';
import assert from 'node:assert/strict';
import { AGENT_ROLES, resolveJobScopedTools } from '../src/context/assemble.mjs';

test('each role can request a bounded skill and read the Story owner', () => {
  const requestedTools = ['skills.discover', 'skills.read', 'story.inspect'];
  for (const role of AGENT_ROLES) {
    const tools = resolveJobScopedTools({role, requestedTools});
    assert.deepEqual(tools.granted, requestedTools);
    assert.deepEqual(tools.denied, []);
  }
});

test('a job selection can narrow the role tools and cannot widen them', () => {
  const requestedTools = ['skills.read', 'story.inspect', 'media.submitPrepared'];
  const tools = resolveJobScopedTools({
    role: 'concierge', requestedTools, allowedToolsOverride: ['skills.read', 'media.submitPrepared'],
  });
  assert.deepEqual(tools.granted, ['skills.read']);
  assert.deepEqual(tools.denied, ['story.inspect', 'media.submitPrepared']);
});
