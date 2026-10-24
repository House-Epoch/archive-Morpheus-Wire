import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

// The Studio chat's `skill` run (studio/chat-tools/skill.mjs on int-release) finds a picture skill in studio/skills/<name>/index.mjs,
// imports it at call time and calls its entry with { ...input, ctx }. The six cases below run each entry that way, with the tool runner
// stubbed through input.run (a JSON tool call cannot carry a function, so the input spread is the seam). Each case must reach its wave or
// states call, and none may answer "not available".
const HERE = path.dirname(fileURLToPath(import.meta.url));
const SKILLS = path.join(HERE, 'skills');
const DISPATCHER = path.join(HERE, 'chat-tools', 'skill.mjs');
const PROJECT = 'project_julie';

const CASES = [
  { name: 'generate-cast-references', fn: 'generateCastReferences', input: { project_id: PROJECT, cast: ['julie'] }, tool: 'wave', wave: 'references' },
  { name: 'generate-location-references', fn: 'generateLocationReferences', input: { project_id: PROJECT, locations: ['cafe'] }, tool: 'wave', wave: 'references' },
  { name: 'generate-prop-references', fn: 'generatePropReferences', input: { project_id: PROJECT, props: ['mug'] }, tool: 'wave', wave: 'references' },
  { name: 'make-references', fn: 'makeReferences', input: { project_id: PROJECT, scope: 'all' }, tool: 'wave', wave: 'references' },
  { name: 'suggest-states', fn: 'suggestStates', input: { project_id: PROJECT, action: 'list' }, tool: 'states', action: 'list' },
  { name: 'build-storyboard', fn: 'buildStoryboard', input: { project_id: PROJECT, time_points: ['time_point_1'] }, tool: 'wave', wave: 'storyboards' },
];

const CTX = { idempotencyKey: () => 'key' };

/** A tool runner stub: records each call and answers ok with a plain data object, the way runTool would. */
const stub = () => {
  const calls = [];
  const run = async (ctx, name, json) => {
    calls.push([name, JSON.parse(json)]);
    return { ok: true, data: { state: 'pending_approval', items: [] } };
  };
  return { calls, run };
};

/** The dispatcher's own step: import the skill's index.mjs at call time, then call its entry with the input and the context. */
async function runLikeDispatcher(c, run) {
  const mod = await import(pathToFileURL(path.join(SKILLS, c.name, 'index.mjs')).href);
  assert.equal(typeof mod[c.fn], 'function', `${c.name} has no ${c.fn} export`);
  return mod[c.fn]({ ...c.input, run, ctx: CTX });
}

/** The assertions every case shares: the right tool was reached and nothing answered "not available". */
function assertReached(c, s, out) {
  assert.ok(s.calls.length >= 1, `${c.name}: no tool call`);
  const [tool, args] = s.calls[s.calls.length - 1];
  assert.equal(tool, c.tool, `${c.name}: expected the ${c.tool} tool`);
  if (c.wave) assert.equal(args.wave, c.wave, `${c.name}: expected wave ${c.wave}`);
  if (c.action) assert.equal(args.action, c.action, `${c.name}: expected action ${c.action}`);
  assert.equal(args.project_id, PROJECT, `${c.name}: project not passed through`);
  assert.doesNotMatch(JSON.stringify(out ?? null), /not available/i, `${c.name}: answered "not available"`);
  assert.notEqual(out?.available, false, `${c.name}: answered available:false`);
}

for (const c of CASES) {
  test(`${c.name}: entry reaches the ${c.tool} tool and does not answer "not available"`, async () => {
    const s = stub();
    const out = await runLikeDispatcher(c, s.run);
    assertReached(c, s, out);
  });
}

test('the six picture skills are exactly the cases above, each with a real index.mjs', () => {
  assert.deepEqual(CASES.map(c => c.name).sort(), [
    'build-storyboard', 'generate-cast-references', 'generate-location-references', 'generate-prop-references', 'make-references', 'suggest-states',
  ]);
  for (const c of CASES) assert.ok(existsSync(path.join(SKILLS, c.name, 'index.mjs')), `${c.name}/index.mjs missing`);
});

test('real dispatcher: run reaches each picture skill through studio/chat-tools/skill.mjs', { skip: existsSync(DISPATCHER) ? false : 'studio/chat-tools/skill.mjs is not on this branch (contract-only)' }, async () => {
  const { skillTool } = await import(pathToFileURL(DISPATCHER).href);
  const tool = skillTool({ chatSkillsDir: path.join(HERE, 'chat-skills'), skillsDir: SKILLS });
  for (const c of CASES) {
    const s = stub();
    const out = await tool.handler(CTX, { action: 'run', name: c.name, input: { ...c.input, run: s.run } });
    assertReached(c, s, out);
  }
});
