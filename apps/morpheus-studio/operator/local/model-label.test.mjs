// model_call log lines name what actually ran. Local (STUDIO_LOCAL=1) turns run on the user's CLI (cli-route), so the line names that
// CLI and its model; cloud mode keeps the exact fields it always had ({ event, turn_id, model, ms, status }).
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { modelLog, noticeOf, runChatTurn } from '../chat.mjs';
import { createMemoryStore } from '../store.mjs';

const P = 'project_julie_opening';
const person = { id: 'u1', email: 'x@example.invalid' };
const ok = data => ({ structuredContent: data, content: [] });
const mkCtx = store => ({
  person, project: P, store,
  sa: async (name) => (name === 'story_atom_projects' ? ok({ projects: [{ project_id: P, name: 'Julie Opening' }], time_points: 0 }) : ok({})),
  activeBuild: async () => null,
  morpheus: async () => ok({}), startPregraph: async () => ({ run_id: 'pg_1', project_id: P, status: 'awaiting_approval' }),
  pregraphView: async () => ({}), readSkill: async () => ({}), idempotencyKey: () => 'k',
});

// Each test points the home folder at its own temp dir, so the settings file read by modelLog is the one written here.
const home = fs.mkdtempSync(path.join(os.tmpdir(), 'model-label-'));
const settingsFile = path.join(home, '.morpheuswire', 'settings.json');
const writeSettings = llm => { fs.mkdirSync(path.dirname(settingsFile), { recursive: true }); fs.writeFileSync(settingsFile, JSON.stringify({ llm })); };
const withEnv = async (vars, fn) => {
  const keys = ['STUDIO_LOCAL', 'HOME', 'USERPROFILE', ...Object.keys(vars)];
  const saved = Object.fromEntries(keys.map(k => [k, process.env[k]]));
  Object.assign(process.env, { HOME: home, USERPROFILE: home }, vars);
  for (const [k, v] of Object.entries(vars)) if (v === undefined) delete process.env[k];
  try { return await fn(); }
  finally { for (const k of keys) { if (saved[k] === undefined) delete process.env[k]; else process.env[k] = saved[k]; } }
};

// One notice turn: one model call, no tools. Returns the parsed model_call lines the turn logged.
const modelCallLines = async () => {
  const store = createMemoryStore();
  const lines = [];
  const callModel = async () => ({ text: 'Learning is done, your story is taking shape. Shall I sketch Julie in her green coat first?', calls: [], usage: {} });
  await runChatTurn({ person, project: P, text: '', notice: noticeOf({ run: 'pg_1', step: 'learning' }), store, ctx: mkCtx(store), callModel, model: 'gpt-6-luna', questionGuard: true, log: e => lines.push(e) });
  return lines.filter(e => e.event === 'model_call');
};

test('local: modelLog names the CLI provider and its model from the settings', async () => {
  writeSettings({ providerId: 'claude', modelId: 'claude-opus-test' });
  await withEnv({ STUDIO_LOCAL: '1' }, () => {
    assert.deepEqual(modelLog('gpt-6-luna'), { model: 'claude-opus-test', provider: 'claude' });
  });
});

test('local: modelLog falls back to the provider name when no model is set', async () => {
  writeSettings({ providerId: 'codex' });
  await withEnv({ STUDIO_LOCAL: '1' }, () => {
    assert.deepEqual(modelLog('gpt-6-luna'), { model: 'codex', provider: 'codex' });
  });
});

test('cloud: modelLog returns the cloud model only, with no provider field', async () => {
  writeSettings({ providerId: 'claude', modelId: 'claude-opus-test' });
  await withEnv({ STUDIO_LOCAL: undefined }, () => {
    assert.deepEqual(modelLog('gpt-6-luna'), { model: 'gpt-6-luna' });
  });
});

test('local turn: the model_call line names the CLI, not gpt-6-luna', async () => {
  writeSettings({ providerId: 'claude', modelId: 'claude-opus-test' });
  const calls = await withEnv({ STUDIO_LOCAL: '1' }, modelCallLines);
  assert.ok(calls.length >= 1, 'the turn logged a model_call line');
  for (const line of calls) {
    assert.equal(line.provider, 'claude');
    assert.equal(line.model, 'claude-opus-test');
    assert.notEqual(line.model, 'gpt-6-luna');
  }
});

test('cloud turn: the model_call line keeps its exact fields and the cloud model name', async () => {
  writeSettings({ providerId: 'claude', modelId: 'claude-opus-test' });
  const calls = await withEnv({ STUDIO_LOCAL: undefined }, modelCallLines);
  assert.ok(calls.length >= 1, 'the turn logged a model_call line');
  for (const line of calls) {
    assert.deepEqual(Object.keys(line), ['event', 'turn_id', 'model', 'ms', 'status']);
    assert.equal(line.model, 'gpt-6-luna');
    assert.equal(line.status, 'ok');
  }
});
