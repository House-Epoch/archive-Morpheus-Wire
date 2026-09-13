"""Presence outputs cannot become inputs to its predecessors or siblings."""
from storyatom.waves.runner import WaveRunner
from storyatom.waves.receipt import work_receipt_hash
from storyatom.waves.spec import AGENTS
from tests.test_wave_runner import RunnerTestCase, answer


class PresenceInputTests(RunnerTestCase):
    def test_completed_presence_does_not_change_earlier_or_sibling_requests(self):
        self.seed_cast('ren')
        self.store.write_node(cid='xtr_guard', type='xtr', wave='2.2', authored_by='body_roster_agent',
            run='source', fields={'name': 'Guard', 'role': 'guards the door'})
        self.store.write_node(cid='chr_0001', type='chr', wave='3', authored_by='chrono_agent',
            run='source', scope=self.policy.scope.name, fields={'lane_seq': 1})
        self.runner(lambda *_: answer())

        def receipts():
            runner = WaveRunner(store=self.store, grid=self.grid, policy=self.policy,
                client_pool=self.pool, prompts=self.prompts)
            values = {}
            for agent in ('dialogue_agent', 'chrono_agent', 'movement_action_agent', 'presence_agent'):
                spec = AGENTS[agent]
                payload = runner._payload(spec, None, runner._ask(spec, None))
                values[agent] = work_receipt_hash(spec=spec, payload=payload,
                    scope=self.policy.scope.name if spec.scope_sensitive else None, target=None)
            return values, runner

        before, _ = receipts()
        fields = {'name': 'Guard', 'role': 'guards the door', 'applies': ['chr_0001'],
                  'applies_by_scope': {self.policy.scope.name: ['chr_0001']}}
        self.store.write_node(cid='xtr_guard', type='xtr', wave='2.2', authored_by='body_roster_agent',
            run='presence', fields=fields)
        after, runner = receipts()
        self.assertEqual(after, before)
        node = self.store.node('xtr_guard')
        self.assertEqual(node.fields, fields)
        self.assertIn('applies_by_scope', '\n'.join(runner._node_lines(node)))
        self.store.write_node(cid='xtr_guard', type='xtr', wave='2.2', authored_by='body_roster_agent',
            run='actual-source-edit', fields={**fields, 'role': 'opens the door'})
        changed, _ = receipts()
        self.assertTrue(all(changed[agent] != before[agent] for agent in before))
