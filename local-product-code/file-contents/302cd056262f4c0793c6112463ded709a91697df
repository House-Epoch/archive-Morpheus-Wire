// A graph built only from lower-level kinds (cast, places, props, time of day) written with no born_from: the validator
// still reports each node, but marks that no parent candidates exist; once a parent-kind node exists the mark is gone.
import test from 'node:test';
import assert from 'node:assert/strict';
import { submitForm } from '../../service/sa/forms.mjs';
import { validateProject } from '../../service/sa/validator.mjs';
import { projectWithTimePoints } from '../helpers/project.mjs';

const born = v => v.problems.filter(p => p.kind === 'missing_born_from');

test('empty born_from with no node of any allowed parent kind is marked no_candidates', async () => {
  const { store, project_id } = await projectWithTimePoints(5);
  for (let i = 1; i <= 5; i++) {
    const tp = ['time_point_000' + i];
    await submitForm(store, { project_id, kind: 'characters', entries: [{ name: 'Cast ' + i, time_points: tp }] });
    await submitForm(store, { project_id, kind: 'locations', entries: [{ name: 'Place ' + i, time_points: tp }] });
    await submitForm(store, { project_id, kind: 'props', entries: [{ name: 'Prop ' + i, time_points: tp }] });
  }
  const first = await validateProject(store, project_id, { raiseFlags: false });
  assert.equal(born(first).length, 15);
  assert.ok(born(first).every(p => p.no_candidates === true));
  // one parent-kind node now exists for locations (setting) and characters (culture): those children are real misses
  await submitForm(store, { project_id, kind: 'culture', entries: [{ name: 'Some Culture', time_points: ['time_point_0001'] }] });
  const second = await validateProject(store, project_id, { raiseFlags: false });
  const byKind = k => born(second).filter(p => p.node.startsWith(k));
  assert.ok(byKind('character_').length === 5 && byKind('character_').every(p => p.no_candidates === false));
  assert.ok(byKind('prop_').every(p => p.no_candidates === false));      // props may be born from culture
  assert.ok(byKind('location_').every(p => p.no_candidates === true));   // setting / world still absent
});
