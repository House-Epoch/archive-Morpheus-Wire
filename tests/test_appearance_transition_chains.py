"""Public resolver regressions; run in the complete installed StoryAtom checkout."""
from copy import deepcopy
import json
import os
import subprocess
import sys
import unittest

from storyatom.contracts import ContractError
from storyatom.contracts.appearance import resolve_appearances


def fixture(kind='wardrobe'):
    def node(cid, fields, scope='short-film'):
        return {'cid': cid, 'fields': fields, 'scope': scope, 'stale': False}
    rows = [node('cast_ren', {'ages': ['age_ren_adult']}, None),
            node('age_ren_adult', {}, None), node('lane_present', {}),
            node('chr_event', {'lane': 'lane_present'})]
    for name in ('a', 'b', 'c'):
        rows.append(node('state_'+name, {'cast_id': 'cast_ren', 'age_id': 'age_ren_adult',
            'lane': 'lane_present', 'applies': ['chr_event'], 'kind': kind}))
    if kind == 'condition':
        rows.append(node('state_coat', {'cast_id': 'cast_ren', 'age_id': 'age_ren_adult',
            'lane': 'lane_present', 'applies': ['chr_event'], 'kind': 'wardrobe'}))
        rows.append(node('state_mud', {'cast_id': 'cast_ren', 'age_id': 'age_ren_adult',
            'lane': 'lane_present', 'applies': ['chr_event'], 'kind': 'condition'}))
    rows += [node('state_trigger_first', {'on': 'chr_event', 'from': 'state_a', 'to': 'state_b'}),
             node('state_trigger_second', {'on': 'chr_event', 'from': 'state_b', 'to': 'state_c'})]
    return {'nodes': rows, 'edges': [], 'unfinished_authoring_calls': []}


def appearance(first, second, *, start=0, end=1000):
    return {'cast_id': 'cast_ren', 'age_id': 'age_ren_adult', 'chr_id': 'chr_event',
            'lane_id': 'lane_present', 'start_ms': start, 'end_ms': end, 'visible': True,
            'trigger_sides': {'state_trigger_first': first, 'state_trigger_second': second}}


class AppearanceTransitionChainTests(unittest.TestCase):
    def resolve(self, row, graph=None):
        return resolve_appearances(projected_graph=fixture() if graph is None else graph,
            scope='short-film', duration_ms=1000, appearances=[row])

    def test_before_both_resolves_initial_state(self):
        self.assertEqual(self.resolve(appearance('before', 'before'))['required_state_ids'], ['state_a'])

    def test_between_changes_resolves_middle_state(self):
        self.assertEqual(self.resolve(appearance('after', 'before'))['required_state_ids'], ['state_b'])

    def test_after_both_resolves_final_state(self):
        self.assertEqual(self.resolve(appearance('after', 'after'))['required_state_ids'], ['state_c'])

    def test_contradictory_instant_stays_a_contract_error(self):
        with self.assertRaisesRegex(ContractError, 'APPEARANCE_INSTANT_REQUIRED'):
            self.resolve(appearance('before', 'after'))

    def test_condition_chain_keeps_unrelated_condition_and_base(self):
        for first, second, state in (('before', 'before', 'state_a'),
                                      ('after', 'before', 'state_b'), ('after', 'after', 'state_c')):
            with self.subTest(state=state):
                result = self.resolve(appearance(first, second), fixture('condition'))
                self.assertEqual(result['appearances'][0]['base_state_id'], 'state_coat')
                self.assertEqual(result['appearances'][0]['condition_state_ids'], [state, 'state_mud'])

    def test_projection_order_does_not_change_resolution(self):
        graph = fixture(); graph['nodes'].reverse()
        self.assertEqual(self.resolve(appearance('after', 'after'), graph),
                         self.resolve(appearance('after', 'after')))

    def test_graph_and_requested_appearance_are_not_rewritten(self):
        graph, row = fixture('condition'), appearance('before', 'before')
        original = deepcopy((graph, row))
        self.resolve(row, graph)
        self.assertEqual((graph, row), original)

    def test_overlapping_different_chain_instants_remain_invalid(self):
        with self.assertRaisesRegex(ContractError, 'APPEARANCE_INSTANT_REQUIRED'):
            resolve_appearances(projected_graph=fixture(), scope='short-film', duration_ms=1000,
                appearances=[appearance('before', 'before'), appearance('after', 'after')])

    def test_adjacent_instants_keep_their_distinct_states(self):
        result = resolve_appearances(projected_graph=fixture(), scope='short-film', duration_ms=1000,
            appearances=[appearance('before', 'before', end=400),
                         appearance('after', 'before', start=400, end=700),
                         appearance('after', 'after', start=700)])
        self.assertEqual(result['required_state_ids'], ['state_a', 'state_b', 'state_c'])

    def test_branching_state_change_requires_input(self):
        graph = fixture()
        graph['nodes'][-1]['fields']['from'] = 'state_a'
        with self.assertRaisesRegex(ContractError, 'APPEARANCE_INPUT_REQUIRED'):
            self.resolve(appearance('before', 'before'), graph)

    def test_cyclic_state_change_requires_occurrence_ordering(self):
        graph = fixture()
        graph['nodes'].append({'cid': 'state_trigger_return', 'scope': 'short-film',
            'fields': {'on': 'chr_event', 'from': 'state_c', 'to': 'state_a'}})
        row = appearance('after', 'after'); row['trigger_sides']['state_trigger_return'] = 'after'
        with self.assertRaisesRegex(ContractError, 'APPEARANCE_INPUT_REQUIRED'):
            self.resolve(row, graph)

    def test_voice_only_stays_nonvisual(self):
        row = appearance('before', 'before'); row.update(visible=False, trigger_sides={})
        result = self.resolve(row)
        self.assertEqual(result['required_state_ids'], [])
        self.assertIsNone(result['appearances'][0]['base_state_id'])

    def test_contract_subprocess_resolves_full_chain_without_provider_credentials(self):
        env = {key: value for key, value in os.environ.items() if key in
               {'PATH', 'SYSTEMROOT', 'WINDIR', 'TEMP', 'TMP', 'LANG', 'LC_ALL'}}
        env['PYTHONUTF8'] = '1'
        request = {'operation': 'resolve_appearances', 'context': {
            'projected_graph': fixture(), 'scope': 'short-film', 'duration_ms': 1000,
            'appearances': [appearance('after', 'after')]}}
        proc = subprocess.run([sys.executable, '-m', 'storyatom.contracts'],
            input=json.dumps(request), capture_output=True, text=True, env=env, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stdout)
        self.assertEqual(json.loads(proc.stdout)['result']['required_state_ids'], ['state_c'])


if __name__ == '__main__':
    unittest.main()
