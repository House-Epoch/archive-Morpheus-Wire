// Review fixes (2026-11-10): a visible persona's performer is kept as shown; a prop with no node is named, not dropped.
import test from 'node:test';
import assert from 'node:assert/strict';
import { visibleOf, unresolvedPropsWarning } from '../src/core/tools/execution.js';

const manifest = {
  time_point: 'time_point_0909',
  visible: [{ node: 'character_officer_reed', performer: 'character_julie_hart' }, { node: 'character_evan_mercer', performer: null }],
  props_visible: ['prop_license', { node: 'prop_cap' }, { name: 'tail light' }],
};

test('visibleOf keeps the performer of a visible persona and separates unresolved props', () => {
  const v = visibleOf(manifest);
  assert.deepEqual(v.cast, ['character_officer_reed', 'character_evan_mercer', 'character_julie_hart']);
  assert.deepEqual(v.performers, ['character_julie_hart']);
  assert.deepEqual(v.props, ['prop_license', 'prop_cap']);
  assert.deepEqual(v.prop_names, ['tail light']);
});

test('a board cast filter built from visibleOf keeps the performer only when the board has that person', () => {
  const shown = new Set(visibleOf(manifest).cast);
  const reveal = [{ node: 'character_officer_reed' }, { node: 'character_julie_hart' }, { node: 'character_ben_russo' }];
  assert.deepEqual(reveal.filter(c => shown.has(c.node)).map(c => c.node), ['character_officer_reed', 'character_julie_hart']);
  const ordinary = [{ node: 'character_officer_reed' }, { node: 'character_evan_mercer' }];
  assert.deepEqual(ordinary.filter(c => shown.has(c.node)).map(c => c.node), ['character_officer_reed', 'character_evan_mercer']);
});

test('unresolved props produce one warning that names them; none when every prop has a node', () => {
  const w = unresolvedPropsWarning([manifest]);
  assert.equal(w.length, 1);
  assert.equal(w[0].code, 'props_unresolved');
  assert.deepEqual(w[0].props, ['tail light']);
  assert.deepEqual(unresolvedPropsWarning([{ visible: [], props_visible: ['prop_license'] }]), []);
  assert.deepEqual(unresolvedPropsWarning(null), []);
});
