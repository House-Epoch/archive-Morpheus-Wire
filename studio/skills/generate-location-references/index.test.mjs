import test from 'node:test';
import assert from 'node:assert/strict';
import { LOCATION_REFERENCES, generateLocationReferences } from './index.mjs';

const stub = (reply = { ok: true, data: { wave: 'references', state: 'pending_approval' } }) => {
  const calls = [];
  const run = async (ctx, name, json) => { calls.push([name, JSON.parse(json)]); return reply; };
  return { calls, run };
};
const PROJECT = 'project_julie';

test('descriptor names the skill and requires project and locations', () => {
  assert.equal(LOCATION_REFERENCES.name, 'generate-location-references');
  assert.deepEqual(LOCATION_REFERENCES.input_schema.required, ['project_id', 'locations']);
  assert.match(LOCATION_REFERENCES.description, /sub-location/i);
});

test('estimate maps to the wave tool, references, prefixed by location node', async () => {
  const s = stub();
  const out = await generateLocationReferences({ ctx: {}, run: s.run, project_id: PROJECT, locations: ['bathroom', 'house'] });
  assert.deepEqual(s.calls, [['wave', { action: 'estimate', project_id: PROJECT, wave: 'references', include: ['bathroom:', 'house:'] }]]);
  assert.equal(out.state, 'pending_approval');
});

test('step request asks for approval of the same wave', async () => {
  const s = stub();
  await generateLocationReferences({ ctx: {}, run: s.run, project_id: PROJECT, locations: ['house'], step: 'request' });
  assert.equal(s.calls[0][1].action, 'request_approval');
  assert.equal(s.calls[0][1].wave, 'references');
});

test('bad input is invalid_request and nothing is called', async () => {
  const bad = [
    { project_id: PROJECT },
    { project_id: PROJECT, locations: [] },
    { project_id: PROJECT, locations: ['house', 'house'] },
    { project_id: PROJECT, locations: ['house'], drift_check: true },
    { project_id: PROJECT, locations: ['house'], step: 'drift' },
    { locations: ['house'] },
  ];
  for (const input of bad) {
    const s = stub();
    await assert.rejects(generateLocationReferences({ ctx: {}, run: s.run, ...input }), e => e.code === 'invalid_request');
    assert.equal(s.calls.length, 0);
  }
});

test('a refused wave call keeps the tool error as the code', async () => {
  const s = stub({ ok: false, data: { error: 'invalid_arguments', errors: ['args.wave: must be one of'] } });
  await assert.rejects(generateLocationReferences({ ctx: {}, run: s.run, project_id: PROJECT, locations: ['house'] }), e => e.code === 'invalid_arguments');
});
