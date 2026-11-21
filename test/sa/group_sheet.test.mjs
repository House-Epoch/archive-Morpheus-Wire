// One sheet per group (Nik 2026-11-05): casting says how many people one cast entry is, and the sheet and the board read it.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { submitForm, fieldsOf } from '../../service/sa/forms.mjs';
import { identityFields, groupSize } from '../../service/sa/media-inputs.mjs';
import { projectWithTimePoints } from '../helpers/project.mjs';

test('a cast entry carries how many people it is; casting is asked for it', async () => {
  assert.equal(fieldsOf('characters').people?.enrichment, true);
  const casting = fs.readFileSync(new URL('../../docs/legacy-pregraph/skills-run/sa-enrich/prompts/enrich_casting.md', import.meta.url), 'utf8');
  assert.match(casting, /"people":1/);
  assert.match(casting, /"people": how many people this entry is/);
});

test('identity fields say how many people a group is, and nothing for one person', async () => {
  const { store, project_id } = await projectWithTimePoints(2);
  await submitForm(store, { project_id, kind: 'characters', entries: [
    { name: 'The Three Ghostbusters', people: 3, time_points: ['time_point_0001'] },
    { name: 'Venkman', people: 1, time_points: ['time_point_0002'] }] });
  const ids = await store.list('sa_nodes', { project_id, kind: 'characters' });
  const id = name => ids.find(n => n.name === name).id;
  assert.equal((await identityFields(store, project_id, id('The Three Ghostbusters'))).people, 3);
  assert.equal('people' in (await identityFields(store, project_id, id('Venkman'))), false);
  assert.equal(groupSize({ fields: { people: '2' } }), 2);
  assert.equal(groupSize({ fields: {} }), null);
});

test('the board lists a group with how many people it is, and a person with nothing extra', async () => {
  const { createStore } = await import('../../service/sa/store/index.mjs');
  const { boardInputs } = await import('../../service/sa/media-inputs.mjs');
  const store = createStore({}, { log: () => {} });
  const P = 'project_group_board', W = 'workspace_main';
  await store.insert('sa_projects', { id: P, name: 'x' });
  for (const n of [
    { id: 'location_firehouse', kind: 'locations', name: 'the firehouse', fields: {} },
    { id: 'character_ghostbusters', kind: 'characters', name: 'The Ghostbusters', fields: { people: 3 } },
    { id: 'character_janine', kind: 'characters', name: 'Janine', fields: {} },
  ]) await store.insert('sa_nodes', { project_id: P, level: 4, version: 1, media: [], ...n });
  await store.insert('sa_time_points', { project_id: P, media: [], id: 'time_point_0001', order: 1, text: 'They suit up.', location: 'location_firehouse', cast: ['character_ghostbusters', 'character_janine'], props: [], dialogue: [] });
  await store.insert('sa_workspaces', { project_id: P, id: W, name: 'Main', output: 'film', time_points: ['time_point_0001'], media: {} });
  const b = await boardInputs(store, { project_id: P, workspace_id: W, time_point: 'time_point_0001' });
  const by = Object.fromEntries(b.cast.map(c => [c.node, c]));
  assert.equal(by.character_ghostbusters.people, 3);
  assert.equal('people' in by.character_janine, false);
});
