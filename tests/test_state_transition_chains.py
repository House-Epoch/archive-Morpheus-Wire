"""Pure graph tests for chain instants, including every side combination."""
from copy import deepcopy
from itertools import permutations, product
import unittest

from storyatom.graph.state_transitions import StateTransitionError, active_transition_states


class StateTransitionChainTests(unittest.TestCase):
    def setUp(self):
        self.chain = {'rain': ('dry', 'wet'), 'freeze': ('wet', 'frozen')}

    def test_before_all_changes(self):
        self.assertEqual(active_transition_states(self.chain, {'rain': 'before', 'freeze': 'before'}), {'dry'})

    def test_between_changes(self):
        self.assertEqual(active_transition_states(self.chain, {'rain': 'after', 'freeze': 'before'}), {'wet'})

    def test_after_all_changes(self):
        self.assertEqual(active_transition_states(self.chain, {'rain': 'after', 'freeze': 'after'}), {'frozen'})

    def test_impossible_side_order_is_rejected(self):
        with self.assertRaises(StateTransitionError) as raised:
            active_transition_states(self.chain, {'rain': 'before', 'freeze': 'after'})
        self.assertEqual(raised.exception.code, 'APPEARANCE_INSTANT_REQUIRED')

    def test_all_combinations_on_chains_up_to_six_transitions(self):
        for length in range(1, 7):
            chain = {f't{i}': (f's{i}', f's{i+1}') for i in range(length)}
            for values in product(('before', 'after'), repeat=length):
                with self.subTest(length=length, sides=values):
                    sides = dict(zip(chain, values))
                    cut = values.count('after')
                    if values == ('after',) * cut + ('before',) * (length-cut):
                        self.assertEqual(active_transition_states(chain, sides), {f's{cut}'})
                    else:
                        with self.assertRaises(StateTransitionError):
                            active_transition_states(chain, sides)

    def test_independent_condition_chains_can_coexist(self):
        chain = {**self.chain, 'injury': ('healthy', 'hurt')}
        self.assertEqual(active_transition_states(chain,
            {'rain': 'after', 'freeze': 'before', 'injury': 'after'}), {'wet', 'hurt'})

    def test_row_and_trigger_name_order_do_not_supply_chronology(self):
        chain = {'z_last': ('b', 'c'), 'a_first': ('c', 'd'), 'm_middle': ('a', 'b')}
        sides = {'z_last': 'before', 'a_first': 'before', 'm_middle': 'after'}
        for items in permutations(chain.items()):
            with self.subTest(items=items):
                self.assertEqual(active_transition_states(dict(items), sides), {'b'})

    def test_empty_transition_set(self):
        self.assertEqual(active_transition_states({}, {}), frozenset())

    def test_cycles_fail_even_with_a_separate_valid_chain(self):
        for chain in ({'a': ('x', 'y'), 'b': ('y', 'x')},
                      {'a': ('x', 'y'), 'b': ('y', 'x'), 'c': ('u', 'v')}):
            with self.subTest(chain=chain), self.assertRaises(StateTransitionError) as raised:
                active_transition_states(chain, {key: 'before' for key in chain})
            self.assertEqual(raised.exception.code, 'APPEARANCE_INPUT_REQUIRED')

    def test_forks_merges_repeated_edges_and_self_loops_fail(self):
        cases = ({'a': ('x', 'y'), 'b': ('x', 'z')},
                 {'a': ('x', 'z'), 'b': ('y', 'z')},
                 {'a': ('x', 'y'), 'b': ('x', 'y')}, {'a': ('x', 'x')})
        for chain in cases:
            with self.subTest(chain=chain), self.assertRaises(StateTransitionError):
                active_transition_states(chain, {key: 'before' for key in chain})

    def test_missing_extra_or_invalid_sides_fail(self):
        for sides in ({'rain': 'before'}, {'rain': 'before', 'freeze': 'before', 'other': 'after'},
                      {'rain': True, 'freeze': 'before'}, {'rain': ['before'], 'freeze': 'before'}):
            with self.subTest(sides=sides), self.assertRaises(StateTransitionError):
                active_transition_states(self.chain, sides)

    def test_malformed_topology_inputs_raise_domain_errors(self):
        cases = (None, [], {'t': 'ab'}, {'t': ('a',)}, {'t': ([], 'b')},
                 {'t': ('a', None)}, {'': ('a', 'b')}, {'t': (' a', 'b')})
        for chain in cases:
            sides = {key: 'before' for key in chain} if isinstance(chain, dict) else {}
            with self.subTest(chain=chain), self.assertRaises(StateTransitionError):
                active_transition_states(chain, sides)
        with self.assertRaises(StateTransitionError):
            active_transition_states({}, [])

    def test_inputs_remain_unchanged(self):
        sides = {'rain': 'after', 'freeze': 'before'}
        before = deepcopy((self.chain, sides))
        active_transition_states(self.chain, sides)
        self.assertEqual((self.chain, sides), before)

    def test_long_chain_uses_no_recursive_traversal(self):
        chain = {str(i): (f's{i}', f's{i+1}') for i in range(2000)}
        self.assertEqual(active_transition_states(chain, {key: 'after' for key in chain}), {'s2000'})


if __name__ == '__main__':
    unittest.main()
