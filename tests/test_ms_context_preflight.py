"""Missing required context is durable execution failure before model spend."""
import json
from unittest.mock import patch

from storyatom.contracts import ContractError
from storyatom.package.compiler import compile_packages
from storyatom.package.projected_store import ProjectedStore
from storyatom.package.rehydrate import rehydrate_graph
from storyatom.waves.runner import AuthoringWaveFailed
from storyatom.waves.spec import AGENTS
from test_wave_runner import RunnerTestCase, answer


class TestContextPreflight(RunnerTestCase):
    def test_later_scene_failure_is_found_before_any_sibling_is_submitted(self):
        self.seed_cast('ren')
        for index in range(1, 5):
            self.store.write_node(cid=f'scene_{index:04d}', type='scene', wave='4',
                authored_by='scene_agent', run='run1', scope=self.policy.scope.name,
                fields={'required': ['cast_missing' if index == 4 else 'cast_ren']})
        runner = self.runner(lambda n, user: answer())
        with self.assertRaisesRegex(AuthoringWaveFailed, 'cast_missing'):
            self.run_async(runner.run_agent(AGENTS['beat_agent']))
        self.assertEqual(self.client.attempts, 0)
        calls = self.store.unfinished_authoring_calls()
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]['target'], 'scene_0004')
        self.assertIn('provider_submitted=false', calls[0]['blocking_problems'][0])

    def seed_scene(self, *, missing='evt_required'):
        self.store.write_node(cid='scene_0001', type='scene', wave='4', authored_by='scene_agent',
            run='run1', scope=self.policy.scope.name, fields={'events': ['chr_0001'], 'required': [missing]})
        self.store.write_node(cid='chr_0001', type='chr', wave='3', authored_by='chrono_agent',
            run='run1', scope=self.policy.scope.name, fields={})

    def test_missing_dependency_stops_before_submission_and_blocks_graph_only_package(self):
        self.seed_scene()
        self.seed_cast('ren')
        old = self.store.begin_authoring_call(run='old', agent='frame_agent', wave='6',
            scope=self.policy.scope.name, target='scene_0001')
        self.store.finish_authoring_call(old, parsed=True, has_more=False)
        events = []
        runner = self.runner(lambda n, user: answer(), on_event=events.append)
        with self.assertRaisesRegex(AuthoringWaveFailed, 'evt_required'):
            self.run_async(runner.run(['6', '7']))
        self.assertEqual(self.client.attempts, 0)
        self.assertEqual([w.wave for w in runner.report.waves], ['6'])
        finding = self.store.unfinished_authoring_calls()[0]
        self.assertEqual((finding['agent'], finding['target'], finding['status']),
            ('frame_agent', 'scene_0001', 'incomplete'))
        self.assertIn('provider_submitted=false', finding['blocking_problems'][0])
        self.assertEqual([e['event'] for e in events].count('call.blocked'), 1)
        projected = ProjectedStore(rehydrate_graph(self.store))
        restored = projected.unfinished_authoring_calls()[0]
        self.assertEqual(restored, {key: finding[key] for key in restored})
        package = compile_packages(projected, families={'cast'})
        self.assertTrue(package['packages'])
        self.assertTrue(all(not row['provider_ready'] for row in package['packages']))
        report = json.loads((self.tmp/'run_report.json').read_text(encoding='utf-8'))
        self.assertIn('evt_required', json.dumps(report))
        self.assertEqual(list(self.tmp.rglob('*.output.json')), [])

    def test_another_scope_cannot_satisfy_the_required_id(self):
        self.seed_scene()
        self.store.write_node(cid='evt_required', type='evt', wave='5', authored_by='beat_agent',
            run='run1', scope='comic', fields={})
        runner = self.runner(lambda n, user: answer())
        with self.assertRaisesRegex(AuthoringWaveFailed, 'evt_required'):
            self.run_async(runner.run_agent(AGENTS['frame_agent']))
        self.assertEqual(self.client.attempts, 0)

    def test_context_overflow_is_checkpointed_without_a_model_attempt(self):
        self.seed_scene()
        runner = self.runner(lambda n, user: answer())
        with patch('storyatom.context.working_set.resolve', side_effect=ContractError(
                'CONTEXT_OVERFLOW', '/required_ids', 'required closure exceeds configured capacity')):
            with self.assertRaisesRegex(AuthoringWaveFailed, 'CONTEXT_OVERFLOW'):
                self.run_async(runner.run(['6']))
        self.assertEqual(self.client.attempts, 0)
        self.assertIn('CONTEXT_OVERFLOW', self.store.unfinished_authoring_calls()[0]['blocking_problems'][0])

    def test_exact_subject_can_resume_after_owner_supplies_missing_context(self):
        self.seed_scene()
        runner = self.runner(lambda n, user: answer())
        with self.assertRaises(AuthoringWaveFailed):
            self.run_async(runner.run_agent(AGENTS['frame_agent']))
        self.store.write_node(cid='evt_required', type='evt', wave='5', authored_by='beat_agent',
            run='repair', scope=self.policy.scope.name, fields={'description': 'Authored required event.'})
        runner = self.runner(lambda n, user: answer([{'cid': 'frame_scene_0001_0001',
            'evt_id': 'evt_required', 'container_id': 'scene_0001'}]))
        report = self.run_async(runner.run_agent(AGENTS['frame_agent']))
        self.assertEqual(self.client.attempts, 1)
        self.assertEqual(self.store.unfinished_authoring_calls(), [])
        self.assertIn('Authored required event.', self.client.prompts[0][1])
        self.assertEqual(report.cid_writes, ['frame_scene_0001_0001'])
        self.assertEqual(self.store._conn.execute('select count(*) from authoring_calls').fetchone()[0], 2)
