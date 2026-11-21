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

test('the wave tool gets the approval request for references, prefixed by location node', async () => {
  const s = stub();
  const out = await generateLocationReferences({ ctx: {}, run: s.run, project_id: PROJECT, locations: ['bathroom', 'house'] });
  assert.deepEqual(s.calls, [['wave', { action: 'request_approval', project_id: PROJECT, wave: 'references', include: ['bathroom:', 'house:'] }]]);
  assert.equal(out.state, 'pending_approval');
});

test('the approval request is for the same wave', async () => {
  const s = stub();
  await generateLocationReferences({ ctx: {}, run: s.run, project_id: PROJECT, locations: ['house'] });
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

// Grounding media (optional): linked to the location's slots with role board, through the media tool, before the wave call.
const M1 = 'media_' + '1'.repeat(32);
const M2 = 'media_' + '2'.repeat(32);
const SPATIAL = 'Grounding media, e.g. from SpatialLang, if applicable.';

test('grounding: schema exposes the optional field with the SpatialLang sentence, and it is not required', () => {
  const g = LOCATION_REFERENCES.input_schema.properties.grounding;
  assert.equal(g.type, 'array');
  assert.ok(g.description.includes(SPATIAL));
  assert.deepEqual(Object.keys(g.items.properties), ['node', 'top_down', 'left', 'right']);
  assert.equal(LOCATION_REFERENCES.input_schema.required.includes('grounding'), false);
});

test('grounding: each media is linked to its slot before the wave call', async () => {
  const s = stub();
  await generateLocationReferences({ ctx: {}, run: s.run, project_id: PROJECT, locations: ['house', 'bathroom'],
    grounding: [{ node: 'house', top_down: M1, left: M2 }, { node: 'bathroom', right: M1 }] });
  assert.deepEqual(s.calls.map(c => c[0]), ['media', 'media', 'media', 'wave']);
  assert.deepEqual(s.calls.slice(0, 3).map(c => c[1]), [
    { action: 'ground', project_id: PROJECT, node: 'house', slot: 'grounding_top_down', media_id: M1 },
    { action: 'ground', project_id: PROJECT, node: 'house', slot: 'grounding_left', media_id: M2 },
    { action: 'ground', project_id: PROJECT, node: 'bathroom', slot: 'grounding_right', media_id: M1 },
  ]);
  assert.equal(s.calls[3][1].wave, 'references');
});

test('grounding: a node outside locations is invalid and nothing is called', async () => {
  const s = stub();
  await assert.rejects(generateLocationReferences({ ctx: {}, run: s.run, project_id: PROJECT, locations: ['house'], grounding: [{ node: 'garage', left: M1 }] }), e => e.code === 'invalid_request');
  assert.equal(s.calls.length, 0);
});
