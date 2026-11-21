import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readdirSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

// The six media skills, each entered the way the chat would enter it: its own index.mjs, with the tool runner stubbed.
// Every entry must resolve (no 'not available', no unknown skill) and reach the chat tools it names (wave, states, review).
const PROJECT = 'project_julie_opening';
const CASES = [
  { skill: 'generate-cast-references', fn: 'generateCastReferences', input: { project_id: PROJECT, cast: ['cast_maya'] }, tool: 'wave' },
  { skill: 'generate-location-references', fn: 'generateLocationReferences', input: { project_id: PROJECT, locations: ['location_kitchen'] }, tool: 'wave' },
  { skill: 'generate-prop-references', fn: 'generatePropReferences', input: { project_id: PROJECT, props: ['prop_knife'] }, tool: 'wave' },
  { skill: 'suggest-states', fn: 'suggestStates', input: { project_id: PROJECT, action: 'list' }, tool: 'states' },
  { skill: 'build-storyboard', fn: 'buildStoryboard', input: { project_id: PROJECT, time_points: ['time_point_0001'] }, tool: 'wave' },
  { skill: 'make-references', fn: 'makeReferences', input: { project_id: PROJECT, scope: 'all' }, tool: 'wave' },
];

// Answers any chat tool with a successful, empty-but-shaped result, and records each call.
const stubRun = () => {
  const calls = [];
  const run = async (ctx, name, json) => {
    calls.push([name, JSON.parse(json)]);
    return { ok: true, data: { wave: 'references', state: 'pending_approval', items: [], suggestions: [], states: [] } };
  };
  return { calls, run };
};

test('the six media skills are all on disk: one folder with SKILL.md and index.mjs each', () => {
  const dir = fileURLToPath(new URL('./skills/', import.meta.url));
  const folders = new Set(readdirSync(dir, { withFileTypes: true }).filter(d => d.isDirectory()).map(d => d.name));
  for (const c of CASES) {
    assert.ok(folders.has(c.skill), c.skill + ' folder');
    assert.ok(existsSync(new URL(`./skills/${c.skill}/SKILL.md`, import.meta.url)), c.skill + ' SKILL.md');
  }
});

for (const c of CASES) {
  test(`media skill entry: ${c.skill} resolves and reaches the ${c.tool} tool (no 'not available')`, async () => {
    const mod = await import(new URL(`./skills/${c.skill}/index.mjs`, import.meta.url));
    assert.equal(typeof mod[c.fn], 'function', `${c.fn} is exported`);
    const s = stubRun();
    const out = await mod[c.fn]({ ctx: { person: { id: 'u1' } }, run: s.run, ...c.input });
    assert.ok(out && typeof out === 'object', 'returns a result');
    assert.ok(s.calls.length >= 1, 'calls at least one chat tool');
    assert.ok(s.calls.some(([name]) => name === c.tool), `calls ${c.tool}: ${s.calls.map(([n]) => n).join(', ')}`);
    assert.doesNotMatch(JSON.stringify(out), /not available/);
  });
}
