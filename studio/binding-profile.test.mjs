// Binding v2 "Clean Gold" is the default profile; BINDING_PROFILE=classic restores the earlier binding; each switch can be set alone.
import test from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import path from 'node:path';

const here = path.dirname(fileURLToPath(import.meta.url));
const configWith = env => {
  const code = "const { CONFIG } = await import('./pregraph.mjs'); const c = CONFIG; console.log(JSON.stringify({ profile: c.bindingProfile, merge: c.bindingMergeRules, skipProps: c.bindingSkipProps, evidence: c.bindingListEvidence, rounds: c.bindingToolRounds ?? null }));";
  const clean = Object.fromEntries(Object.entries(process.env).filter(([k]) => !k.startsWith('BINDING_')));
  const r = spawnSync(process.execPath, ['--input-type=module', '-e', code], { cwd: here, env: { ...clean, ...env }, encoding: 'utf8' });
  assert.equal(r.status, 0, r.stderr);
  return JSON.parse(r.stdout.trim().split('\n').at(-1));
};

test('Clean Gold is the default binding profile', () => {
  assert.deepEqual(configWith({}), { profile: 'clean-gold', merge: true, skipProps: true, evidence: true, rounds: 2 });
});
test('BINDING_PROFILE=classic restores the earlier binding', () => {
  assert.deepEqual(configWith({ BINDING_PROFILE: 'classic' }), { profile: 'classic', merge: false, skipProps: false, evidence: false, rounds: null });
});
test('each switch can be set alone', () => {
  assert.equal(configWith({ BINDING_SKIP_PROPS: '0' }).skipProps, false);
  assert.equal(configWith({ BINDING_PROFILE: 'classic', BINDING_MERGE_RULES: '1' }).merge, true);
  assert.equal(configWith({ BINDING_TOOL_ROUNDS: '4' }).rounds, 4);
});
