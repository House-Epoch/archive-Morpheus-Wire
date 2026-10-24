import test from 'node:test';
import assert from 'node:assert/strict';
import { PROP_REFERENCES, generatePropReferences } from './index.mjs';

const stub = (reply = { ok: true, data: { wave: 'references', state: 'pending_approval' } }) => {
  const calls = [];
  const run = async (ctx, name, json) => { calls.push([name, JSON.parse(json)]); return reply; };
  return { calls, run };
};
const PROJECT = 'project_julie';

test('descriptor names the skill, requires project and props, and is marked lowest priority', () => {
  assert.equal(PROP_REFERENCES.name, 'generate-prop-references');
  assert.deepEqual(PROP_REFERENCES.input_schema.required, ['project_id', 'props']);
  assert.match(PROP_REFERENCES.description, /state/i);
});

test('estimate maps to the wave tool, references, prefixed by prop node', async () => {
  const s = stub();
  await generatePropReferences({ ctx: {}, run: s.run, project_id: PROJECT, props: ['letter', 'knife'] });
  assert.deepEqual(s.calls, [['wave', { action: 'estimate', project_id: PROJECT, wave: 'references', include: ['letter:', 'knife:'] }]]);
});

test('step request asks for approval of the same wave', async () => {
  const s = stub();
  await generatePropReferences({ ctx: {}, run: s.run, project_id: PROJECT, props: ['letter'], step: 'request' });
  assert.equal(s.calls[0][1].action, 'request_approval');
});

test('bad input is invalid_request and nothing is called', async () => {
  const bad = [
    { project_id: PROJECT },
    { project_id: PROJECT, props: [] },
    { project_id: PROJECT, props: ['Letter'] },
    { project_id: PROJECT, props: ['letter'], states: ['torn'] },
    { props: ['letter'] },
  ];
  for (const input of bad) {
    const s = stub();
    await assert.rejects(generatePropReferences({ ctx: {}, run: s.run, ...input }), e => e.code === 'invalid_request');
    assert.equal(s.calls.length, 0);
  }
});

test('a refused wave call keeps the tool error as the code', async () => {
  const s = stub({ ok: false, data: { error: 'auto_check_failed' } });
  await assert.rejects(generatePropReferences({ ctx: {}, run: s.run, project_id: PROJECT, props: ['letter'] }), e => e.code === 'auto_check_failed');
});
