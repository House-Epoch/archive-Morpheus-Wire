import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, mkdir, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { STEPS_CAP, SKILL_NAMES, RUNNABLE_NAMES, TOOLS, skillTool } from './skill.mjs';
import { modelTools, runTool, TOOLS as REGISTRY } from '../tools.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REAL_CHAT_SKILLS = path.join(HERE, '..', 'chat-skills');
const REAL_SKILLS = path.join(HERE, '..', 'skills');
const ctxObj = { marker: 'studio-ctx' };

/** A temp folder tree from { 'relative/path': text }. The caller removes it. */
async function tree(files = {}) {
  const dir = await mkdtemp(path.join(tmpdir(), 'skill-tool-'));
  for (const [rel, text] of Object.entries(files)) {
    await mkdir(path.dirname(path.join(dir, rel)), { recursive: true });
    await writeFile(path.join(dir, rel), text, 'utf8');
  }
  return dir;
}
async function withTree(files, fn) {
  const dir = await tree(files);
  try { return await fn(dir); } finally { await rm(dir, { recursive: true, force: true }); }
}
/** The handler of a skill tool built on the given folders. */
const handlerFor = dirs => skillTool(dirs).handler;

test('the skill tool is in the model tools: closed schema, description under 260, whole entry under 500 chars', () => {
  const entry = modelTools().find(t => t.function.name === 'skill');
  assert.ok(entry, 'skill is a model tool');
  assert.ok(JSON.stringify(entry).length <= 500, 'skill JSON ' + JSON.stringify(entry).length);
  assert.ok(entry.function.description.length < 260);
  assert.equal(entry.function.parameters.additionalProperties, false);
  assert.deepEqual(entry.function.parameters.properties.action.enum, ['load', 'run']);
  assert.deepEqual(entry.function.parameters.required, ['action', 'name']);
  assert.equal(TOOLS.length, 1);
  assert.equal(TOOLS[0].name, 'skill');
});

test('the skill names are the thirteen contract names in phase order, then the two reviews of a finished wave, then graph-enrichment, then the Phase 7 pair', () => {
  assert.deepEqual(SKILL_NAMES, ['story-first', 'pre-graph', 'graph-note', 'graph-edit', 'add-source', 'create-cover', 'fill-media-fields', 'suggest-states',
    'generate-cast-references', 'generate-location-references', 'generate-prop-references', 'make-references', 'build-storyboard',
    'review-references', 'review-storyboard', 'graph-enrichment', 'directing-craft', 'intake', 'story-delta']);
});

test('load review-references / review-storyboard on the real folder: their steps, with keep or redo and the person\'s own Approve', async () => {
  for (const name of ['review-references', 'review-storyboard']) {
    const r = await TOOLS[0].handler({}, { action: 'load', name });
    assert.match(r.steps, /action: "results"/);
    assert.match(r.steps, /"keep" \| "redo"/);
    assert.match(r.steps, /runs at once/);
    assert.ok(r.steps.length <= STEPS_CAP);
  }
});

test('load on the real folders: the chat-skills note for pre-graph, frontmatter stripped, under the cap', async () => {
  const r = await TOOLS[0].handler({}, { action: 'load', name: 'pre-graph' });
  assert.equal(r.name, 'pre-graph');
  assert.equal(r.tell, null);
  assert.match(r.steps, /^# Build the graph \(pre-graph\)/);
  assert.doesNotMatch(r.steps, /^---|version: 3/m);
  assert.ok(r.steps.length <= STEPS_CAP);


});

test('load on the real folders: story-first carries the thin-story questions and no phase list', async () => {
  const r = await TOOLS[0].handler({}, { action: 'load', name: 'story-first' });
  assert.match(r.steps, /When the story is thin \(an idea, a mood, a few sentences\), ask investigative questions before drafting/);
  assert.match(r.steps, /One question per reply./);
  assert.doesNotMatch(r.steps, /Phases:/);
});

test('load proof: fill-media-fields SKILL.md sections (When to use it, Conversation-driven operation) from the real folder, under the cap', async () => {
  await withTree({}, async empty => {
    const r = await handlerFor({ chatSkillsDir: empty, skillsDir: REAL_SKILLS })({}, { action: 'load', name: 'fill-media-fields' });
    assert.equal(r.name, 'fill-media-fields');
    assert.match(r.steps, /^## When to use it/m);
    assert.match(r.steps, /^## Conversation-driven operation/m);
    assert.doesNotMatch(r.steps, /^## What it does/m, 'other sections are not loaded');
    assert.ok(r.steps.length <= STEPS_CAP, 'length ' + r.steps.length);
    assert.equal(r.tell, null);
  });
});

test('load proof: pre-graph SKILL.md sections, when no chat-skills note exists', async () => {
  await withTree({}, async empty => {
    const r = await handlerFor({ chatSkillsDir: empty, skillsDir: REAL_SKILLS })({}, { action: 'load', name: 'pre-graph' });
    assert.match(r.steps, /^## When to use it/m);
    assert.match(r.steps, /^## Conversation-driven operation/m);
    assert.doesNotMatch(r.steps, /^## Errors and what they mean/m);
  });
});

test('load: steps are capped at 6000 characters', async () => {
  const long = '---\nname: big\n---\n# big\n\n## When to use it\n' + 'word '.repeat(4000) + '\n';
  await withTree({ 'skills/fill-media-fields/SKILL.md': long }, async dir => {
    const r = await handlerFor({ chatSkillsDir: path.join(dir, 'none'), skillsDir: path.join(dir, 'skills') })({}, { action: 'load', name: 'fill-media-fields' });
    assert.equal(STEPS_CAP, 6000);
    assert.equal(r.steps.length, STEPS_CAP);
    assert.match(r.steps, /^## When to use it/);
  });
});

test('load: the chat-skills note wins over SKILL.md when both exist', async () => {
  await withTree({ 'notes/pre-graph.md': '---\nversion: 3\n---\nNOTE TEXT\n', 'skills/pre-graph/SKILL.md': '## When to use it\nSKILL TEXT\n' }, async dir => {
    const r = await handlerFor({ chatSkillsDir: path.join(dir, 'notes'), skillsDir: path.join(dir, 'skills') })({}, { action: 'load', name: 'pre-graph' });
    assert.equal(r.steps, 'NOTE TEXT');
  });
});

test('load: a picture skill with no folder is not available, with the existing tool it runs through', async () => {
  await withTree({}, async empty => {
    const h = handlerFor({ chatSkillsDir: empty, skillsDir: empty });
    assert.deepEqual(await h({}, { action: 'load', name: 'build-storyboard' }), { available: false, use: 'wave storyboards', tell: null });
    assert.deepEqual(await h({}, { action: 'load', name: 'generate-cast-references' }), { available: false, use: 'wave references', tell: null });
    assert.deepEqual(await h({}, { action: 'load', name: 'suggest-states' }), { available: false, use: 'states', tell: null });
  });
});

test('load: a known skill with no steps and no folder is not available (no tool to name)', async () => {
  await withTree({}, async empty => {
    assert.deepEqual(await handlerFor({ chatSkillsDir: empty, skillsDir: empty })({}, { action: 'load', name: 'create-cover' }), { available: false, use: null, tell: null });
  });
});

test('load: an unknown name is refused with unknown_skill', async () => {
  await assert.rejects(() => TOOLS[0].handler({}, { action: 'load', name: 'not-a-skill' }), /unknown_skill/);
});

test('run: calls the entry with the input and the Studio context; the input cannot replace the context', async () => {
  await withTree({ 'skills/generate-cast-references/index.mjs': 'export async function generateCastReferences(args) { return { got: args }; }\n' }, async dir => {
    const r = await handlerFor({ chatSkillsDir: dir, skillsDir: path.join(dir, 'skills') })(ctxObj, { action: 'run', name: 'generate-cast-references', input: { ctx: 'evil', n: 2 } });
    assert.equal(r.got.ctx, ctxObj);
    assert.equal(r.got.n, 2);
  });
});

test('run: the entry is imported at call time, not when the tool is built', async () => {
  await withTree({ 'skills/suggest-states/index.mjs': 'throw new Error("imported-at-call");\n' }, async dir => {
    const h = handlerFor({ chatSkillsDir: dir, skillsDir: path.join(dir, 'skills') });
    assert.ok(typeof h === 'function', 'building the tool does not import the folder');
    await assert.rejects(() => h({}, { action: 'run', name: 'suggest-states', input: {} }), /imported-at-call/);
  });
});

test('run: a picture skill with no folder is not available', async () => {
  await withTree({}, async empty => {
    assert.deepEqual(await handlerFor({ chatSkillsDir: empty, skillsDir: empty })({}, { action: 'run', name: 'generate-location-references', input: {} }),
      { available: false, use: 'wave references', tell: null });
  });
});

test('run: a folder without its entry function is no_entry', async () => {
  await withTree({ 'skills/make-references/index.mjs': 'export const other = 1;\n' }, async dir => {
    await assert.rejects(() => handlerFor({ chatSkillsDir: dir, skillsDir: path.join(dir, 'skills') })({}, { action: 'run', name: 'make-references', input: {} }), /no_entry/);
  });
});

test('run: any name that is not one of the six picture skills is not_runnable', async () => {
  await assert.rejects(() => TOOLS[0].handler({}, { action: 'run', name: 'pre-graph', input: {} }), /not_runnable/);
  await assert.rejects(() => TOOLS[0].handler({}, { action: 'run', name: 'story-first', input: {} }), /not_runnable/);
});

test('run review-references / review-storyboard: reach the review entry beside make-references / build-storyboard', async () => {
  await withTree({
    'skills/make-references/index.mjs': 'export async function reviewReferences(args) { return { refs: args }; }\n',
    'skills/build-storyboard/index.mjs': 'export async function reviewStoryboard(args) { return { board: args }; }\n',
  }, async dir => {
    const h = handlerFor({ chatSkillsDir: dir, skillsDir: path.join(dir, 'skills') });
    const refs = await h(ctxObj, { action: 'run', name: 'review-references', input: { action: 'results', wave_id: 'w' } });
    assert.equal(refs.refs.ctx, ctxObj);
    assert.equal(refs.refs.action, 'results');
    const board = await h(ctxObj, { action: 'run', name: 'review-storyboard', input: { action: 'submit' } });
    assert.equal(board.board.action, 'submit');
  });
});

test('load graph-edit on the real folder: its steps (when to use it, conversation-driven operation), under the cap', async () => {
  const r = await TOOLS[0].handler({}, { action: 'load', name: 'graph-edit' });
  assert.equal(r.name, 'graph-edit');
  assert.match(r.steps, /^## When to use it/m);
  assert.match(r.steps, /^## Conversation-driven operation/m);
  assert.match(r.steps, /name: graph-edit/);
  assert.doesNotMatch(r.steps, /^## What it does/m);
  assert.ok(r.steps.length <= STEPS_CAP, 'length ' + r.steps.length);
});

test('run graph-edit: reaches its entry with the input and the Studio context; the input cannot replace the context', async () => {
  await withTree({ 'skills/graph-edit/index.mjs': 'export async function graphEdit(args) { return { got: args }; }\n' }, async dir => {
    const r = await handlerFor({ chatSkillsDir: dir, skillsDir: path.join(dir, 'skills') })(ctxObj, { action: 'run', name: 'graph-edit', input: { op: 'rename', ctx: 'evil', node: 'Julie' } });
    assert.equal(r.got.ctx, ctxObj);
    assert.equal(r.got.op, 'rename');
    assert.equal(r.got.node, 'Julie');
  });
});

test('run graph-edit on the real entry: no open project is refused by the entry itself', async () => {
  await assert.rejects(() => TOOLS[0].handler({ project: null }, { action: 'run', name: 'graph-edit', input: { op: 'rename', node: 'Julie', name: 'X' } }), /no_project/);
});

test('through runTool: an unknown skill is a failed result, never a throw; a load returns the steps', async () => {
  const ctx = { person: { id: 'u1' }, project: null, store: null };
  const bad = await runTool(ctx, 'skill', JSON.stringify({ action: 'load', name: 'nope' }));
  assert.equal(bad.ok, false);
  assert.equal(bad.data.error, 'unknown_skill');
  const good = await runTool(ctx, 'skill', JSON.stringify({ action: 'load', name: 'graph-note' }));
  assert.equal(good.ok, true);
  assert.match(good.data.steps, /Graph note \(Studio chat\)/);
});

test('the module imports nothing from tools.mjs, chat.mjs or server.mjs (no cycle)', async () => {
  const src = await readFile(path.join(HERE, 'skill.mjs'), 'utf8');
  // Import lines only (the header comment names the files on purpose).
  assert.doesNotMatch(src, /^import[^\n]*from '[^']*\/(tools|chat|server)\.mjs'/m);
  assert.match(src, /^import[^\n]*from '\.\.\/tool-helpers\.mjs'/m);
});

// ---- Step text against the real tool registry (tools.mjs). A mention is tool(args) where args starts with action: or a key list.
const KNOWN_WRONG = [
  ['add_source', 'submit'], ['review', 'list'], ['wave', 'results'], ['fill_fields', 'read'],
  ['cover', 'status'], ['cover', 'explore'], ['build_graph', 'start'], ['build_graph', 'retry'], ['build_graph', 'resume'],
];
const CALL = /\b([a-z][a-z0-9_]*)\(([^()]*)\)/g;
const LEAD_ACTION = /^action:\s*((?:"[a-z_]+"\s*\|?\s*)+)/;
const registry = new Map(REGISTRY.map(t => [t.name, t]));
const mentionsIn = text => [...text.matchAll(CALL)].map(m => ({ tool: m[1], args: m[2].trim() }));
const stepsOfSkill = async name => (await TOOLS[0].handler({}, { action: 'load', name })).steps;

test('every skill step names only registered tools, real actions, and a skill run of a runnable skill that is the one described', async () => {
  for (const name of SKILL_NAMES) {
    const steps = await stepsOfSkill(name);
    assert.equal(typeof steps, 'string', name + ' has steps');
    for (const { tool, args } of mentionsIn(steps)) {
      const spec = registry.get(tool);
      assert.ok(spec, `${name}: ${tool} is not a registered tool`);
      const values = spec.params?.properties?.action?.enum;
      const lead = LEAD_ACTION.exec(args);
      if (!lead) {
        assert.equal(values, undefined, `${name}: ${tool}(...) has no action:, but ${tool} takes action (${values?.join(', ')})`);
        continue;
      }
      assert.ok(values, `${name}: ${tool} has no action parameter, so action: is wrong`);
      for (const [, action] of lead[1].matchAll(/"([a-z_]+)"/g)) assert.ok(values.includes(action), `${name}: ${tool} action "${action}" is not real`);
      if (tool === 'skill' && lead[1].includes('"run"')) {
        const named = /^action:\s*"run",\s*name:\s*"([a-z-]+)"/.exec(args);
        assert.ok(named, `${name}: a skill run reads action: "run", name: "..."`);
        assert.ok(RUNNABLE_NAMES.includes(named[1]), `${name}: ${named[1]} is not runnable`);
        assert.equal(named[1], name, `${name} describes a run of ${named[1]}`);
      }
    }
  }
});

test('no step text uses a known-wrong action word for its tool', async () => {
  for (const name of SKILL_NAMES) {
    for (const { tool, args } of mentionsIn(await stepsOfSkill(name))) {
      const lead = LEAD_ACTION.exec(args);
      for (const [wrongTool, word] of KNOWN_WRONG) {
        if (tool === wrongTool) assert.ok(!(lead && lead[1].includes(`"${word}"`)), `${name}: ${tool} "${word}" is not an action`);
      }
    }
  }
});
