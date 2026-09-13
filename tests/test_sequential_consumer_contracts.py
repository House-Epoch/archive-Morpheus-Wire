import copy
import json
import subprocess
import sys
import unittest
import tempfile
import os
from pathlib import Path

from storyatom.contracts import ContractError
from storyatom.contracts.appearance import resolve_appearances
from storyatom.contracts.semantic_profile import semantic_profile, FORMAT
from storyatom.package.rehydrate import rehydrate_graph
from storyatom.store.db import Store
from storyatom.waves.spec import AGENTS, GLOBAL_SEMANTIC_AGENTS
from storyatom.contracts.semantic_profile import resolve_semantic_policy
from storyatom.waves.runner import AuthoringWaveFailed
from tests.test_wave_runner import RunnerTestCase, answer


class SemanticDispatchTests(RunnerTestCase):
    def test_each_enabled_agent_dispatches_once_with_actual_runner(self):
        for freedom in ('strict', 'creative'):
            plan = semantic_profile(profile=FORMAT, freedom=freedom, scope='short-film', expand_prompt=False)
            policy = resolve_semantic_policy(freedom, 'short-film', project='harbour', run=freedom, expand_prompt=False)
            runner = self.runner(lambda n, user: answer(), policy=policy)
            for call in plan['calls']:
                self.run_async(runner.run_agent(AGENTS[call['agent']]))
            self.assertEqual(self.client.attempts, len(plan['calls']))

    def test_later_waves_refused_before_any_dispatch(self):
        policy = resolve_semantic_policy('strict', 'short-film', expand_prompt=False)
        runner = self.runner(lambda n, user: self.fail('forbidden dispatch'), policy=policy)
        for waves in (['1', '4'], ['1', '1'], ['2', '1']):
            with self.assertRaises(AuthoringWaveFailed):
                self.run_async(runner.run(waves))
        with self.assertRaises(AuthoringWaveFailed):
            self.run_async(runner.run_agent(AGENTS['scene_agent']))
        self.assertEqual(self.client.attempts, 0)

    def test_creative_expansion_remains_explicit_only_for_new_profile(self):
        from storyatom.policy import resolve_policy
        self.assertTrue(resolve_policy('creative', 'short-film').runs_expand_prompt())
        self.assertFalse(resolve_semantic_policy('creative', 'short-film', expand_prompt=False).runs_expand_prompt())


class SemanticProfileTests(unittest.TestCase):
    def test_cli_intake_freezes_profile_and_refuses_reinterpretation(self):
        with tempfile.TemporaryDirectory() as scratch:
            source = Path(scratch) / 'source.txt'
            source.write_text('A porter arrives.', encoding='utf-8')
            env = {**os.environ, 'STORYATOM_SANDBOX_ROOT': str(Path(scratch) / 'sandboxes')}
            command = [sys.executable, '-m', 'storyatom', 'intake', str(source), '--name', 'Profile',
                       '--project-id', 'profile-test', '--freedom', 'creative', '--scope', 'short-film',
                       '--frame-budget', '8', '--story-profile', FORMAT]
            first = subprocess.run(command, capture_output=True, text=True, env=env)
            self.assertEqual(first.returncode, 0, first.stderr)
            status_path = Path(scratch) / 'sandboxes/profile-test/status.json'
            before = status_path.read_bytes()
            status = json.loads(before)
            self.assertEqual(status['story_profile'], FORMAT)
            self.assertFalse(status['expand_prompt'])
            self.assertNotIn('4', status['waves'])
            changed = subprocess.run(command + ['--expand-prompt'], capture_output=True, text=True, env=env)
            self.assertNotEqual(changed.returncode, 0)
            self.assertEqual(status_path.read_bytes(), before)

    def test_roster_is_executable_truth(self):
        for freedom in ('strict', 'balanced', 'creative'):
            for expand in (False, True):
                if freedom == 'strict' and expand:
                    continue
                plan = semantic_profile(profile=FORMAT, freedom=freedom, scope='short-film', expand_prompt=expand)
                expected = GLOBAL_SEMANTIC_AGENTS - ({'expand_prompt_agent'} if not expand else set())
                if freedom == 'strict':
                    expected -= {'dlgx_agent'}
                self.assertEqual({c['agent'] for c in plan['calls']}, expected)
                self.assertEqual(len(plan['calls']), len(expected))
                self.assertEqual(plan['waves'][-1], '3.5')
                self.assertFalse(plan['semantic_continuation'])
                self.assertTrue(all(AGENTS[c['agent']].wave == c['wave'] for c in plan['calls']))

    def test_subprocess_exports_new_profile(self):
        proc = subprocess.run([sys.executable, '-m', 'storyatom.contracts'], input=json.dumps({
            'operation': 'semantic_profile', 'context': {'profile': FORMAT, 'freedom': 'strict',
                'scope': 'short-film', 'expand_prompt': False}}), capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stdout)
        self.assertNotIn('3.2', json.loads(proc.stdout)['result']['waves'])

    def test_strict_expansion_is_not_silently_changed(self):
        with self.assertRaises(ContractError):
            semantic_profile(profile=FORMAT, freedom='strict', scope='short-film', expand_prompt=True)


class AppearanceTests(unittest.TestCase):
    def setUp(self):
        self.store = Store(Path(':memory:'), 'appearance')
        self.addCleanup(self.store.close)
        self.write('cast_ren', {'ages': ['age_young', 'age_old']}, None)
        self.write('age_young', {}, None)
        self.write('age_old', {}, None)
        self.write('lane_now', {})
        self.write('lane_flashback', {})
        self.write('chr_now', {'lane': 'lane_now'})
        self.write('chr_then', {'lane': 'lane_flashback'})
        self.state('state_coat', 'wardrobe')
        self.state('state_wet', 'condition')
        self.state('state_mud', 'condition')
        self.state('state_child', 'wardrobe', age='age_young', event='chr_then', lane='lane_flashback')

    def write(self, cid, fields, scope='short-film'):
        self.store.write_node(cid=cid, type=cid.split('_')[0], wave='3.5',
            authored_by='fixture', run='r1', fields=fields, scope=scope)

    def state(self, cid, kind, age='age_old', event='chr_now', lane='lane_now'):
        self.write(cid, {'cast_id': 'cast_ren', 'age_id': age, 'kind': kind, 'lane': lane, 'applies': [event]})

    def appearance(self, **changes):
        return {'cast_id': 'cast_ren', 'age_id': 'age_old', 'chr_id': 'chr_now', 'lane_id': 'lane_now',
                'start_ms': 500, 'end_ms': 1000, 'visible': True, 'trigger_sides': {}, **changes}

    def resolve(self, appearances, graph=None):
        return resolve_appearances(projected_graph=graph or rehydrate_graph(self.store), scope='short-film',
                                   duration_ms=1000, appearances=appearances)

    def test_late_entrant_all_conditions_two_ages_and_voice_only(self):
        rows = [self.appearance(), self.appearance(start_ms=0, end_ms=500, age_id='age_young',
                chr_id='chr_then', lane_id='lane_flashback'), self.appearance(visible=False)]
        result = self.resolve(rows)
        self.assertEqual(result['required_state_ids'], ['state_coat', 'state_mud', 'state_wet', 'state_child'])
        self.assertIsNone(result['appearances'][-1]['base_state_id'])

    def test_mid_event_requires_declared_instant_and_resolves_each_side(self):
        self.state('state_clean', 'condition')
        self.write('state_trigger_rain', {'on': 'chr_now', 'from': 'state_clean', 'to': 'state_wet'})
        with self.assertRaisesRegex(ContractError, 'APPEARANCE_INSTANT_REQUIRED'):
            self.resolve([self.appearance()])
        before = self.resolve([self.appearance(trigger_sides={'state_trigger_rain': 'before'})])
        after = self.resolve([self.appearance(trigger_sides={'state_trigger_rain': 'after'})])
        self.assertIn('state_clean', before['required_state_ids'])
        self.assertNotIn('state_wet', before['required_state_ids'])
        self.assertNotIn('state_clean', after['required_state_ids'])
        self.assertIn('state_wet', after['required_state_ids'])

    def test_ambiguous_base_never_chooses_arbitrary_state(self):
        self.state('state_uniform', 'wardrobe')
        with self.assertRaisesRegex(ContractError, 'APPEARANCE_INPUT_REQUIRED'):
            self.resolve([self.appearance()])

    def test_trigger_sides_cannot_overlap_with_incompatible_realizations(self):
        self.state('state_clean', 'condition')
        self.write('state_trigger_rain', {'on': 'chr_now', 'from': 'state_clean', 'to': 'state_wet'})
        before = self.appearance(trigger_sides={'state_trigger_rain': 'before'})
        after = self.appearance(trigger_sides={'state_trigger_rain': 'after'})
        with self.assertRaisesRegex(ContractError, 'APPEARANCE_INSTANT_REQUIRED'):
            self.resolve([before, after])
        before.update(start_ms=0, end_ms=500)
        self.assertIn('state_wet', self.resolve([before, after])['required_state_ids'])

    def test_duplicate_projection_and_conflicting_ownership_fail_closed(self):
        graph = rehydrate_graph(self.store)
        graph['nodes'].append(copy.deepcopy(graph['nodes'][0]))
        with self.assertRaisesRegex(ContractError, 'INVALID_GRAPH'):
            self.resolve([self.appearance()], graph)
        self.write('cast_other', {'ages': ['age_old']}, None)
        with self.assertRaisesRegex(ContractError, 'APPEARANCE_AGE_MISMATCH'):
            self.resolve([self.appearance()])

    def test_stale_condition_is_not_silently_dropped(self):
        graph = rehydrate_graph(self.store)
        next(n for n in graph['nodes'] if n['cid'] == 'state_wet')['stale'] = True
        with self.assertRaisesRegex(ContractError, 'APPEARANCE_INPUT_REQUIRED'):
            self.resolve([self.appearance()], graph)

    def test_wrong_lane_and_wrong_age_are_rejected(self):
        for changes in ({'lane_id': 'lane_flashback'}, {'age_id': 'age_young'}):
            with self.subTest(changes=changes), self.assertRaises(ContractError):
                self.resolve([self.appearance(**changes)])

    def test_projection_is_unchanged_and_repeated_subject_deduplicates_requirements(self):
        graph = rehydrate_graph(self.store)
        original = copy.deepcopy(graph)
        self.assertEqual(len(self.resolve([self.appearance(), self.appearance()], graph)['required_state_ids']), 3)
        self.assertEqual(graph, original)

    def test_real_subprocess_resolves_projection(self):
        request = {'operation': 'resolve_appearances', 'context': {'projected_graph': rehydrate_graph(self.store),
            'scope': 'short-film', 'duration_ms': 1000, 'appearances': [self.appearance()]}}
        proc = subprocess.run([sys.executable, '-m', 'storyatom.contracts'], input=json.dumps(request),
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stdout)
        self.assertIn('state_coat', json.loads(proc.stdout)['result']['required_state_ids'])
