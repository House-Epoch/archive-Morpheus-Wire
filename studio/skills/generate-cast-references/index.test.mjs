import test from 'node:test';
import assert from 'node:assert/strict';
import { CAST_REFERENCES, generateCastReferences } from './index.mjs';
import { waveArgs } from '../media-calls.mjs';

// The chat tool runner, stubbed: records each call and answers with the wave card the tool would give.
const stub = (reply = { ok: true, data: { wave: 'references', state: 'pending_approval' } }) => {
  const calls = [];
  const run = async (ctx, name, json) => { calls.push([name, JSON.parse(json)]); return reply; };
  return { calls, run };
};
const PROJECT = 'project_julie';

test('descriptor names the skill and requires project and cast', () => {
  assert.equal(CAST_REFERENCES.name, 'generate-cast-references');
  assert.deepEqual(CAST_REFERENCES.input_schema.required, ['project_id', 'cast']);
  assert.deepEqual(CAST_REFERENCES.input_schema.properties.step.enum, ['estimate', 'request']);
  assert.equal(CAST_REFERENCES.input_schema.additionalProperties, false);
});

test('estimate is the default: the wave tool is asked for references of the chosen cast, by node prefix', async () => {
  const s = stub();
  const out = await generateCastReferences({ ctx: {}, run: s.run, project_id: PROJECT, cast: ['julie', 'rosa'] });
  assert.deepEqual(s.calls, [['wave', { action: 'estimate', project_id: PROJECT, wave: 'references', include: ['julie:', 'rosa:'] }]]);
  assert.deepEqual(out, { wave: 'references', state: 'pending_approval' });
});

test('step request sends the wave for approval, never generating directly', async () => {
  const s = stub();
  await generateCastReferences({ ctx: {}, run: s.run, project_id: PROJECT, cast: ['julie'], step: 'request' });
  assert.equal(s.calls[0][0], 'wave');
  assert.equal(s.calls[0][1].action, 'request_approval');
  assert.ok(!s.calls.some(([name]) => /execute|prepare_provider|generate_image/.test(name)));
});

test('bad input is refused as invalid_request and nothing is called', async () => {
  const bad = [
    {},
    { project_id: PROJECT },
    { project_id: PROJECT, cast: [] },
    { project_id: PROJECT, cast: ['julie', 'julie'] },
    { project_id: 'julie', cast: ['julie'] },
    { project_id: PROJECT, cast: ['Julie Smith'] },
    { project_id: PROJECT, cast: ['julie'], step: 'generate' },
    { project_id: PROJECT, cast: ['julie'], wardrobe: 'red' },
    null,
  ];
  for (const input of bad) {
    const s = stub();
    await assert.rejects(generateCastReferences({ ctx: {}, run: s.run, ...input }), e => {
      assert.equal(e.code, 'invalid_request', JSON.stringify(input));
      return true;
    });
    assert.equal(s.calls.length, 0, JSON.stringify(input));
  }
});

test('a refused wave call keeps the tool error as the code', async () => {
  const s = stub({ ok: false, data: { error: 'project_id_required: open a project or pass project_id' } });
  await assert.rejects(generateCastReferences({ ctx: {}, run: s.run, project_id: PROJECT, cast: ['julie'] }), e => e.code === 'project_id_required: open a project or pass project_id');
});

test('waveArgs: no nodes means no include (the wave scope), and exclude is passed through only when given', () => {
  assert.deepEqual(waveArgs({ project_id: PROJECT, wave: 'references' }), { action: 'estimate', project_id: PROJECT, wave: 'references' });
  assert.deepEqual(waveArgs({ project_id: PROJECT, wave: 'references', step: 'request', nodes: ['julie'], exclude: ['julie:back'] }),
    { action: 'request_approval', project_id: PROJECT, wave: 'references', include: ['julie:'], exclude: ['julie:back'] });
});
