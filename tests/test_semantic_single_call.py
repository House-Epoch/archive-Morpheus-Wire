"""Global semantic topology and durable no-duplicate purchase contracts."""
import json

from storyatom.contracts import ContractError
from storyatom.intake.grid import Grid
from storyatom.intake.normalize import reflow
from storyatom.policy import resolve_policy
from storyatom.waves.runner import WaveRunner
from storyatom.waves.spec import AGENTS, GLOBAL_SEMANTIC_AGENTS, agents_for
from tests.test_wave_runner import RunnerTestCase, SOURCE, answer


class SemanticTopologyTests(RunnerTestCase):
    def test_all_semantic_agents_have_no_fanout(self):
        self.assertEqual(len(GLOBAL_SEMANTIC_AGENTS), 23)
        for name in GLOBAL_SEMANTIC_AGENTS:
            with self.subTest(agent=name):
                spec = AGENTS[name]
                self.assertEqual(spec.fanout, 'none')
                self.assertIsNone(spec.fanout_over)
                self.assertFalse(spec.runs_chained)

    def test_large_source_still_gets_one_dialogue_call(self):
        self.grid = Grid(rows=reflow(SOURCE * 400, 'whole.txt'), files=['whole.txt'])
        runner = self.runner(lambda n, user: answer())
        self.run_async(runner.run_agent(AGENTS['dialogue_agent']))
        self.assertEqual(self.client.attempts, 1)
        self.assertIn(self.grid.rows[-1].coordinate, self.client.prompts[0][1])
        self.assertNotIn('DIALOGUE SOURCE SLICE', self.client.prompts[0][1])

    def test_states_receives_all_cast_in_one_call(self):
        self.seed_cast('ren', 'sett', 'third')
        runner = self.runner(lambda n, user: answer())
        self.run_async(runner.run_agent(AGENTS['states_agent']))
        self.assertEqual(self.client.attempts, 1)
        for name in ('ren', 'sett', 'third'):
            self.assertIn(f'cast_{name}', self.client.prompts[0][1])

    def test_strict_freedom_never_dispatches_dlgx(self):
        policy = resolve_policy('strict', 'full-feature', project='harbour')
        self.assertEqual(agents_for('3.2', policy), [])
        runner = self.runner(lambda n, user: self.fail('STRICT purchased DLGX'), policy=policy)
        self.run_async(runner.run_agent(AGENTS['dlgx_agent']))
        self.assertEqual(self.client.attempts, 0)

    def test_accepted_dialogue_survives_chrono_failure_and_new_runner(self):
        self.seed_cast('ren')
        (self.tmp / 'source').mkdir()
        (self.tmp / 'source/grid.json').write_text(json.dumps(self.grid.to_dict()), encoding='utf-8')
        runner = self.runner(lambda n, user: answer([{'cid': 'dlg_0001', 'speaker': 'cast_ren',
            'mode': 'quoted', 'line': 'Get off my dock,', 'extent': [3, 3]}],
            coverage={'last_row_examined': len(self.grid.rows), 'source_last_row': len(self.grid.rows), 'silent': []}))
        self.run_async(runner.run_wave('2.5'))
        self.assertEqual(self.client.attempts, 1)
        self.assertEqual(len(self.store.nodes(prefix='dlg_')), 1)
        self.assertTrue(self.store.nodes(prefix='spk_'))
        self.client.responder = lambda n, user: answer(has_more=True)
        failed = self.run_async(runner.run_agent(AGENTS['chrono_agent']))
        self.assertTrue(failed.calls[0].blocking_problems)
        self.assertEqual(self.client.attempts, 2)
        second = WaveRunner(store=self.store, grid=self.grid, policy=self.policy,
            client_pool=self.pool, prompts=self.prompts)
        report = self.run_async(second.run_agent(AGENTS['dialogue_agent']))
        self.assertEqual(self.client.attempts, 2)
        self.assertTrue(any('receipt_reuse' in note for note in report.notes))
        speech = self.store.nodes(prefix='spk_')[0].cid
        self.client.responder = lambda n, user: answer([{'cid': 'chr_0001', 'dialogue': [speech]}])
        repaired = self.run_async(second.run_agent(AGENTS['chrono_agent']))
        self.assertFalse(repaired.calls[0].blocking_problems)
        self.assertEqual(self.client.attempts, 3)
        counts = self.store._conn.execute('SELECT agent,COUNT(*) FROM authoring_calls GROUP BY agent').fetchall()
        self.assertEqual({row[0]: row[1] for row in counts}, {'dialogue_agent': 1, 'chrono_agent': 2})

    def test_repair_limit_survives_new_runners(self):
        for attempt in range(3):
            runner = self.runner(lambda n, user: answer(has_more=True))
            self.run_async(runner.run_agent(AGENTS['chrono_agent']))
            self.assertEqual(self.client.attempts, 1)
        runner = self.runner(lambda n, user: self.fail('Repair fuse purchased call four'))
        with self.assertRaisesRegex(ContractError, 'SEMANTIC_REPAIR_LIMIT'):
            self.run_async(runner.run_agent(AGENTS['chrono_agent']))
        self.assertEqual(self.client.attempts, 0)
        failure = runner.report.waves[-1].agents[-1].failure
        self.assertEqual(failure['repair_classification'], 'repair_budget_exhausted')
        self.assertEqual(failure['representative_problem_codes'], ['SEMANTIC_REPAIR_LIMIT'])

    def test_unchanged_source_but_changed_declared_dependency_is_recorded(self):
        self.seed_cast('ren')
        runner = self.runner(lambda n, user: answer())
        self.run_async(runner.run_agent(AGENTS['relation_agent']))
        self.seed_cast('sett')
        second = WaveRunner(store=self.store, grid=self.grid, policy=self.policy,
            client_pool=self.pool, prompts=self.prompts)
        self.run_async(second.run_agent(AGENTS['relation_agent']))
        self.assertEqual(self.client.attempts, 2)
        row = self.store._conn.execute("SELECT * FROM authoring_calls ORDER BY sequence DESC LIMIT 1").fetchone()
        self.assertEqual(row['reason_for_retry'], 'dependencies_changed')
        self.assertTrue(row['source_revision'])
        self.assertTrue(row['dependency_revision'])
        self.assertTrue(row['accepted_artifact'])

    def test_unknown_submission_prevents_another_purchase(self):
        runner = self.runner(lambda n, user: self.fail('Unknown submission must be reconciled'))
        from storyatom.waves.receipt import digest_text
        self.store.begin_authoring_call(run='interrupted', agent='chrono_agent', wave='3',
            scope=self.policy.scope.name, target=None, receipt_hash='old',
            source_revision=digest_text(self.grid.render()))
        with self.assertRaisesRegex(ContractError, 'SEMANTIC_OUTCOME_UNKNOWN'):
            self.run_async(runner.run_agent(AGENTS['chrono_agent']))
        self.assertEqual(self.client.attempts, 0)
        self.assertEqual(runner.report.waves[-1].agents[-1].failure['repair_classification'], 'outcome_reconciliation')

    def test_only_existing_production_containers_can_fan_out(self):
        from dataclasses import replace
        runner = self.runner(lambda n, user: self.fail('Invalid topology bought a call'))
        for shape, prefix in [('per_source_chunk', None), ('per_event_chunk', None),
                              ('per_entity', 'cast_'), ('roster_then_each', None)]:
            with self.subTest(shape=shape):
                with self.assertRaises(ContractError):
                    runner._targets(replace(AGENTS['beat_agent'], fanout=shape, fanout_over=prefix))

    def test_dependency_change_on_same_runner_is_not_hidden_by_cached_context(self):
        self.seed_cast('ren')
        runner = self.runner(lambda n, user: answer())
        self.run_async(runner.run_agent(AGENTS['relation_agent']))
        self.seed_cast('sett')
        self.run_async(runner.run_agent(AGENTS['relation_agent']))
        self.assertEqual(self.client.attempts, 2)

    def test_accepted_expansion_reused_across_runs_without_leaking_into_strict(self):
        first_policy = resolve_policy('creative', 'feature-length', project='harbour', run='first')
        runner = self.runner(lambda n, user: answer([{'cid': 'exp_main', 'body': 'ACCEPTED EXPANDED PROSE'}]), policy=first_policy)
        self.run_async(runner.run_agent(AGENTS['expand_prompt_agent']))
        self.client.responder = lambda n, user: answer()
        self.run_async(runner.run_agent(AGENTS['synopsis_agent']))
        second_policy = resolve_policy('creative', 'feature-length', project='harbour', run='second')
        second = WaveRunner(store=self.store, grid=self.grid, policy=second_policy, client_pool=self.pool, prompts=self.prompts)
        self.run_async(second.run_agent(AGENTS['expand_prompt_agent']))
        self.run_async(second.run_agent(AGENTS['synopsis_agent']))
        self.assertEqual(self.client.attempts, 2)
        self.assertIn('ACCEPTED EXPANDED PROSE', self.client.prompts[-1][1])
        self.assertEqual(self.store.node('exp_main').run, 'first')
        strict = WaveRunner(store=self.store, grid=self.grid,
            policy=resolve_policy('strict', 'feature-length', project='harbour', run='strict'),
            client_pool=self.pool, prompts=self.prompts)
        self.run_async(strict.run_agent(AGENTS['synopsis_agent']))
        self.assertNotIn('ACCEPTED EXPANDED PROSE', self.client.prompts[-1][1])
        extraction = second._payload(AGENTS['dialogue_agent'], None, second._ask(AGENTS['dialogue_agent'], None))
        self.assertNotIn('ACCEPTED EXPANDED PROSE', extraction.user)

    def test_paid_response_survives_an_unexpected_validator_exception(self):
        from unittest.mock import patch
        raw = answer([{'cid': 'chr_0001'}])
        runner = self.runner(lambda n, user: raw)
        with patch('storyatom.package.speech_emit.chrono_speech_problems', side_effect=RuntimeError('validator crashed')):
            with self.assertRaisesRegex(RuntimeError, 'validator crashed'):
                self.run_async(runner.run_agent(AGENTS['chrono_agent']))
        row = self.store._conn.execute('SELECT * FROM authoring_calls').fetchone()
        self.assertEqual(row['response_text'], raw)
        self.assertTrue(json.loads(row['usage_evidence']))
        self.assertEqual(row['status'], 'started')
        with self.assertRaisesRegex(ContractError, 'SEMANTIC_OUTCOME_UNKNOWN'):
            self.run_async(runner.run_agent(AGENTS['chrono_agent']))
        self.assertEqual(self.client.attempts, 1)

    def test_incomplete_report_names_the_subject_even_outside_run_loop(self):
        from storyatom.waves._runner_llm import run_report_document
        runner = self.runner(lambda n, user: answer(has_more=True))
        self.run_async(runner.run_agent(AGENTS['chrono_agent']))
        report = run_report_document(runner.report)
        self.assertEqual(report['stopped_at'], '3')
        self.assertEqual(report['failures'][0]['failing_subject'], 'main')
        self.assertTrue(report['waves'][0]['agents'][0]['by_call'][0]['blocking_problems'])
