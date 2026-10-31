import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import express from 'express';
import { SYSTEM, OPEN_SYSTEM, FINAL_REPLY, PROMPT_VERSION, mountStudioInstructionRoutes } from './chat-instructions.mjs';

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
  assert.ok(doc.prompts.conversation.startsWith(SYSTEM(null, ['story-atom'])));
  assert.match(doc.prompts.conversation, /native image generation.*EXPLORATION candidates only/);
  assert.match(doc.prompts.conversation, /Upload a chosen exploration image.*link it to its story node/);
  assert.match(doc.prompts.conversation, /create a media_style node and set workspace\.media_style/);
  assert.match(doc.prompts.conversation, /style reference, cover, cast and location references, storyboard frames, and video through Morpheus Wire/);
  assert.doesNotMatch(doc.prompts.conversation, /six frames/);
  assert.equal(doc.prompts.opening, OPEN_SYSTEM);
  assert.equal(doc.prompts.final_reply, FINAL_REPLY);
  assert.equal(doc.version, PROMPT_VERSION);
  assert.equal(doc.source_commit, 'build-commit');
  assert.equal(doc.sha256, createHash('sha256').update(doc.content).digest('hex'));
  assert.deepEqual(doc.skill_catalog.map(skill => skill.name), ['story-first', 'review-storyboard']);
  const skill = await (await fetch(origin + '/skills/review-storyboard?action=run', { headers })).json();
  assert.equal(skill.result.steps, 'Complete steps for review-storyboard');
  assert.deepEqual(loaded, ['review-storyboard']);
  assert.equal((await fetch(origin + '/skills/not-registered', { headers })).status, 404);
  assert.deepEqual(loaded, ['review-storyboard']);
});

