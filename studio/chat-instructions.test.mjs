import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import express from 'express';
import { SYSTEM, OPEN_SYSTEM, FINAL_REPLY, PROMPT_VERSION, APPROVAL_STATEMENT, SHARED_CONTRACT, mountStudioInstructionRoutes } from './chat-instructions.mjs';
import { mountExternalAgent } from './external-agent.mjs';

test('built instructions (chat and external catalog): one approval statement, no "you never approve", a recommended flow with no order mandate', () => {
  const chat = SYSTEM(null, ['story-atom']);
  const external = mountExternalAgent(express(), { json: express.json(), serviceToken: 'x'.repeat(32), verifyPerson: async () => null,
    modelTools: () => [], executeTool: async () => null, publicOrigin: 'https://studio.test', loopbackOrigin: 'http://127.0.0.1:1', sourceCommit: 'test' }).catalog().instructions;
  assert.ok(chat.includes(APPROVAL_STATEMENT), 'approval statement present');
  // The external catalog no longer carries its own rule set: the shared contract and a pointer to the Story Atom connector.
  assert.ok(external.startsWith(SHARED_CONTRACT));
  for (const text of [chat, external]) {
    assert.doesNotMatch(text, /you never approve/i);
    assert.doesNotMatch(text, /a chat "yes" is not approval/i);
  }
  const flow = chat.slice(chat.indexOf('OPERATOR FLOW (read first'), chat.indexOf('Skills (full steps'));
  assert.match(flow, /a default, not a gate; out-of-order steps only warn/);
  assert.doesNotMatch(flow, /exactly|in this order|must .* before|only after/i);
  assert.doesNotMatch(external, /in this order|must [^.]* before/i);
  assert.doesNotMatch(external, /Recommended flow/);
});

test('authenticated export serves the full actual prompts and registered skills; skill reads cannot select execution', async t => {
  const app = express(), loaded = [];
  mountStudioInstructionRoutes(app, { skillNames: ['story-atom'], studioSkillNames: ['story-first', 'review-storyboard'],
    sourceCommit: 'build-commit', serviceToken: 'x'.repeat(32), tools: [{ type: 'function', function: { name: 'skill' } }],
    loadSkill: async name => { loaded.push(name); return { ok: true, data: { steps: 'Complete steps for ' + name } }; },
  });
  const server = app.listen(0, '127.0.0.1');
  await new Promise(resolve => server.once('listening', resolve));
  t.after(() => new Promise(resolve => server.close(resolve)));
  const origin = `http://127.0.0.1:${server.address().port}/studio-api/agent-instructions`;
  assert.equal((await fetch(origin)).status, 401);
  const headers = { Authorization: 'Bearer ' + 'x'.repeat(32) };
  const doc = await (await fetch(origin, { headers })).json();
  assert.equal(doc.prompts.conversation, SYSTEM(null, ['story-atom']));
  assert.doesNotMatch(doc.prompts.conversation, /six frames/);
  assert.equal(doc.prompts.opening, OPEN_SYSTEM);
  assert.equal(doc.prompts.final_reply, FINAL_REPLY);
  assert.equal(doc.version, PROMPT_VERSION);
  assert.equal(doc.entry_guide.uri, '/studio-api/agent-instructions/entry');
  assert.equal((await fetch(origin + '/entry')).status, 401);
  const guide = await (await fetch(origin + '/entry', { headers })).json();
  assert.equal(guide.sha256, createHash('sha256').update(guide.content).digest('hex'));
  assert.match(guide.content, /story\.readComprehension/);
  assert.match(guide.content, /retained compatibility guidance/);

  assert.equal(doc.source_commit, 'build-commit');
  assert.equal(doc.sha256, createHash('sha256').update(doc.content).digest('hex'));
  assert.deepEqual(doc.skill_catalog.map(skill => skill.name), ['story-first', 'review-storyboard']);
  const skill = await (await fetch(origin + '/skills/review-storyboard?action=run', { headers })).json();
  assert.equal(skill.result.steps, 'Complete steps for review-storyboard');
  assert.deepEqual(loaded, ['review-storyboard']);
  assert.equal((await fetch(origin + '/skills/not-registered', { headers })).status, 404);
  assert.deepEqual(loaded, ['review-storyboard']);
});

