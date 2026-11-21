"""Exercise the public appearance resolver with complete projection fixtures.

No provider calls or guessed transition timestamps. The authored from/to edges
establish an unambiguous chain; each declared before/after side selects a cut.
"""
from copy import deepcopy
from itertools import product
import unittest

from storyatom.contracts import ContractError
from storyatom.contracts.appearance import resolve_appearances


SCOPE = 'short-film'


def node(cid, fields=None, scope=SCOPE):
    return {'cid': cid, 'scope': scope, 'fields': fields or {}, 'stale': False}


def state(cid, kind='condition'):
    return node(cid, {'cast_id': 'cast_ren', 'age_id': 'age_ren_adult',
                      'kind': kind, 'lane': 'lane_now', 'applies': ['chr_now']})


def graph():
    return {'nodes': [node('cast_ren', {'ages': ['age_ren_adult']}, None),
                      node('age_ren_adult', {}, None), node('lane_now'),
                      node('chr_now', {'lane': 'lane_now'}),
                      state('state_coat', 'wardrobe'), state('state_scar')],
            'edges': [], 'unfinished_authoring_calls': []}


def chain(value, names=('clean', 'wet', 'dry'), *, kind='condition', prefix='surface'):
    ids = ['state_' + name for name in names]
    value['nodes'].extend(state(cid, kind) for cid in ids)
    triggers = []
    for index, (before, after) in enumerate(zip(ids, ids[1:])):
        # Deliberately reverse lexical names; order comes from edges, not IDs.
        trigger = f'state_trigger_{prefix}_{len(ids)-index}'
        value['nodes'].append(node(trigger, {'on': 'chr_now', 'from': before, 'to': after}))
        triggers.append(trigger)
    return ids, triggers


def appearance(sides=None, **changes):
    return {'cast_id': 'cast_ren', 'age_id': 'age_ren_adult', 'chr_id': 'chr_now',
            'lane_id': 'lane_now', 'start_ms': 0, 'end_ms': 1000, 'visible': True,
            'trigger_sides': sides or {}, **changes}


def resolve(value, sides=None, *, appearances=None):
    return resolve_appearances(projected_graph=value, scope=SCOPE, duration_ms=1000,
                               appearances=[appearance(sides)] if appearances is None else appearances)


class AppearanceTransitionChainTests(unittest.TestCase):
    def assert_chain_position(self, cut, count=3, kind='condition'):
        value = graph()
        if kind == 'wardrobe':
            value['nodes'] = [n for n in value['nodes'] if n['cid'] != 'state_coat']
        ids, triggers = chain(value, tuple(f'stage_{i}' for i in range(count)), kind=kind)
        sides = {trigger: 'after' if i < cut else 'before' for i, trigger in enumerate(triggers)}
        result = resolve(value, sides)
        row = result['appearances'][0]
        if kind == 'condition':
            self.assertEqual(row['base_state_id'], 'state_coat')
            self.assertEqual(row['condition_state_ids'], sorted(['state_scar', ids[cut]]))
        else:
            self.assertEqual(row['base_state_id'], ids[cut])
            self.assertEqual(row['condition_state_ids'], ['state_scar'])
        self.assertEqual(set(result['required_state_ids']), set([row['base_state_id'], *row['condition_state_ids']]))

    def test_before_two_changes_resolves_original_state(self):
        self.assert_chain_position(0)

    def test_between_two_changes_resolves_middle_state(self):
        self.assert_chain_position(1)

    def test_after_two_changes_resolves_final_state(self):
        self.assert_chain_position(2)

    def test_every_boundary_of_long_condition_chain(self):
        for cut in range(6):
            with self.subTest(cut=cut):
                self.assert_chain_position(cut, 6)

    def test_every_boundary_of_wardrobe_chain(self):
        for cut in range(4):
            with self.subTest(cut=cut):
                self.assert_chain_position(cut, 4, 'wardrobe')

    def test_every_side_combination_accepts_only_a_consistent_cut(self):
        value = graph()
        ids, triggers = chain(value, ('one', 'two', 'three', 'four', 'five'))
        for bits in product((False, True), repeat=len(triggers)):
            sides = {trigger: 'after' if bit else 'before' for trigger, bit in zip(triggers, bits)}
            valid = list(bits) == sorted(bits, reverse=True)
            with self.subTest(bits=bits):
                if valid:
                    row = resolve(value, sides)['appearances'][0]
                    self.assertIn(ids[sum(bits)], row['condition_state_ids'])
                    self.assertEqual(len(set(ids) & set(row['condition_state_ids'])), 1)
                else:
                    with self.assertRaisesRegex(ContractError, 'APPEARANCE_INSTANT_REQUIRED'):
                        resolve(value, sides)

    def test_disconnected_condition_chains_select_independently(self):
        value = graph()
        _, first = chain(value, ('clean', 'wet', 'dry'), prefix='surface')
        _, second = chain(value, ('intact', 'torn'), prefix='fabric')
        sides = {**{t: 'before' for t in first}, second[0]: 'after'}
        self.assertEqual(resolve(value, sides)['appearances'][0]['condition_state_ids'],
                         ['state_clean', 'state_scar', 'state_torn'])

    def test_non_transition_condition_is_preserved(self):
        self.assertIn('state_scar', resolve(graph())['required_state_ids'])

    def test_single_trigger_before_stays_compatible(self):
        value = graph(); _, triggers = chain(value, ('clean', 'wet'))
        self.assertEqual(resolve(value, {triggers[0]: 'before'})['appearances'][0]['condition_state_ids'],
                         ['state_clean', 'state_scar'])

    def test_single_trigger_after_stays_compatible(self):
        value = graph(); _, triggers = chain(value, ('clean', 'wet'))
        self.assertEqual(resolve(value, {triggers[0]: 'after'})['appearances'][0]['condition_state_ids'],
                         ['state_scar', 'state_wet'])

    def test_no_trigger_stays_compatible(self):
        self.assertEqual(resolve(graph())['required_state_ids'], ['state_coat', 'state_scar'])

    def test_node_and_trigger_dictionary_order_do_not_author_timing(self):
        value = graph(); _, triggers = chain(value)
        sides = {t: 'after' for t in triggers}
        original = resolve(value, sides)
        value['nodes'].reverse()
        self.assertEqual(resolve(value, dict(reversed(list(sides.items())))), original)

    def test_missing_trigger_side_is_not_guessed(self):
        value = graph(); _, triggers = chain(value)
        with self.assertRaisesRegex(ContractError, 'APPEARANCE_INSTANT_REQUIRED'):
            resolve(value, {triggers[0]: 'before'})

    def test_unknown_trigger_side_is_rejected(self):
        value = graph(); _, triggers = chain(value)
        with self.assertRaisesRegex(ContractError, 'APPEARANCE_INSTANT_REQUIRED'):
            resolve(value, {**{t: 'before' for t in triggers}, 'state_trigger_other': 'before'})

    def test_invalid_side_value_is_rejected(self):
        value = graph(); _, triggers = chain(value)
        for bad in ('during', True, None, 1):
            with self.subTest(value=bad), self.assertRaisesRegex(ContractError, 'APPEARANCE_INSTANT_REQUIRED'):
                resolve(value, {triggers[0]: bad, triggers[1]: 'before'})

    def test_branch_without_occurrence_order_is_not_guessed(self):
        value = graph(); ids, triggers = chain(value, ('clean', 'wet'))
        value['nodes'].extend([state('state_dry'), node('state_trigger_branch',
                              {'on': 'chr_now', 'from': ids[0], 'to': 'state_dry'})])
        with self.assertRaisesRegex(ContractError, 'APPEARANCE_INPUT_REQUIRED'):
            resolve(value, {triggers[0]: 'before', 'state_trigger_branch': 'before'})

    def test_merge_without_occurrence_order_is_not_guessed(self):
        value = graph(); ids, triggers = chain(value, ('clean', 'wet'))
        value['nodes'].extend([state('state_dry'), node('state_trigger_merge',
                              {'on': 'chr_now', 'from': 'state_dry', 'to': ids[1]})])
        with self.assertRaisesRegex(ContractError, 'APPEARANCE_INPUT_REQUIRED'):
            resolve(value, {triggers[0]: 'after', 'state_trigger_merge': 'after'})

    def test_cycle_without_occurrence_order_is_not_guessed(self):
        value = graph(); ids, triggers = chain(value)
        value['nodes'].append(node('state_trigger_return', {'on': 'chr_now', 'from': ids[-1], 'to': ids[0]}))
        with self.assertRaisesRegex(ContractError, 'APPEARANCE_INPUT_REQUIRED'):
            resolve(value, {**{t: 'after' for t in triggers}, 'state_trigger_return': 'after'})

    def test_duplicate_transition_endpoints_need_explicit_occurrences(self):
        value = graph(); ids, triggers = chain(value, ('clean', 'wet'))
        value['nodes'].append(node('state_trigger_duplicate', {'on': 'chr_now', 'from': ids[0], 'to': ids[1]}))
        with self.assertRaisesRegex(ContractError, 'APPEARANCE_INPUT_REQUIRED'):
            resolve(value, {triggers[0]: 'before', 'state_trigger_duplicate': 'before'})

    def test_duplicate_applicable_trigger_identity_cannot_be_overwritten(self):
        value = graph(); _, triggers = chain(value, ('clean', 'wet'))
        duplicate = deepcopy(next(n for n in value['nodes'] if n['cid'] == triggers[0]))
        duplicate['scope'] = None
        value['nodes'].append(duplicate)
        with self.assertRaisesRegex(ContractError, 'APPEARANCE_INPUT_REQUIRED'):
            resolve(value, {triggers[0]: 'before'})

    def test_transition_in_another_scope_is_not_selected(self):
        value = graph(); _, triggers = chain(value, ('clean', 'wet'))
        other = deepcopy(next(n for n in value['nodes'] if n['cid'] == triggers[0]))
        other['scope'] = 'comic'; value['nodes'].append(other)
        self.assertIn('state_clean', resolve(value, {triggers[0]: 'before'})['required_state_ids'])

    def test_stale_endpoint_is_rejected(self):
        value = graph(); ids, triggers = chain(value)
        next(n for n in value['nodes'] if n['cid'] == ids[-1])['stale'] = True
        with self.assertRaisesRegex(ContractError, 'APPEARANCE_INPUT_REQUIRED'):
            resolve(value, {t: 'before' for t in triggers})

    def test_missing_endpoint_is_not_generated(self):
        value = graph(); ids, triggers = chain(value)
        value['nodes'] = [n for n in value['nodes'] if n['cid'] != ids[-1]]
        with self.assertRaisesRegex(ContractError, 'APPEARANCE_INPUT_REQUIRED'):
            resolve(value, {t: 'before' for t in triggers})

    def test_cross_kind_transition_is_not_reinterpreted(self):
        value = graph(); ids, triggers = chain(value, ('clean', 'wet'))
        next(n for n in value['nodes'] if n['cid'] == ids[1])['fields']['kind'] = 'wardrobe'
        with self.assertRaisesRegex(ContractError, 'APPEARANCE_INPUT_REQUIRED'):
            resolve(value, {triggers[0]: 'before'})

    def test_overlapping_different_chain_positions_still_fail(self):
        value = graph(); _, triggers = chain(value)
        rows = [appearance({t: 'before' for t in triggers}), appearance({t: 'after' for t in triggers})]
        with self.assertRaisesRegex(ContractError, 'APPEARANCE_INSTANT_REQUIRED'):
            resolve(value, appearances=rows)

    def test_adjacent_chain_positions_preserve_every_used_state(self):
        value = graph(); ids, triggers = chain(value)
        rows = [appearance({t: 'after' if i < cut else 'before' for i, t in enumerate(triggers)},
                           start_ms=cut*300, end_ms=(cut+1)*300) for cut in range(3)]
        result = resolve(value, appearances=rows)
        self.assertEqual([r['condition_state_ids'] for r in result['appearances']],
                         [sorted(['state_scar', s]) for s in ids])
        self.assertEqual(set(result['required_state_ids']), {'state_coat', 'state_scar', *ids})

    def test_voice_only_does_not_create_a_visual_state_requirement(self):
        value = graph(); chain(value)
        result = resolve(value, appearances=[appearance(visible=False)])
        self.assertEqual(result['required_state_ids'], [])
        self.assertIsNone(result['appearances'][0]['base_state_id'])

    def test_resolution_does_not_modify_source_graph_or_appearances(self):
        value = graph(); _, triggers = chain(value)
        rows = [appearance({t: 'after' for t in triggers})]
        before = deepcopy((value, rows)); resolve(value, appearances=rows)
        self.assertEqual((value, rows), before)


if __name__ == '__main__':
    unittest.main()
