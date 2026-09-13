"""Real authoring/store/package wiring; provider responses are synthetic."""
import json
import sqlite3
from unittest.mock import patch

from storyatom.package.compiler import compile_packages
from storyatom.package.handoff import current_authoring_revision
from storyatom.package.projected_store import ProjectedStore
from storyatom.package.rehydrate import rehydrate_graph
from storyatom.store.db import Store
from storyatom.waves.runner import AuthoringWaveFailed
from storyatom.waves.spec import AGENTS
from tests.test_wave_runner import RunnerTestCase, answer


class TestIncompleteAuthorship(RunnerTestCase):
    def test_exact_chrono_recovery_preserves_complete_siblings(self):
        failed = self.store.begin_authoring_call(run='old', agent='chrono_agent', wave='3', scope='full-feature', target=None)
        self.store.finish_authoring_call(failed, parsed=True, has_more=True)
        for agent in ('relation_agent', 'faction_agent', 'lore_agent'):
            call = self.store.begin_authoring_call(run='old', agent=agent, wave='3', scope=None, target=None)
            self.store.finish_authoring_call(call, parsed=True, has_more=False)
        runner = self.runner(lambda n, user: answer([{'cid': 'chr_0001', 'dialogue': []}]))
        runner.resume_incomplete = True
        self.run_async(runner.run(['3']))
        self.assertEqual(self.client.attempts, 1)
        self.assertEqual(self.store.unfinished_authoring_calls(), [])

    def test_changed_upstream_invalidates_sibling_recovery(self):
        failed = self.store.begin_authoring_call(run='old', agent='chrono_agent', wave='3', scope='full-feature', target=None)
        self.store.finish_authoring_call(failed, parsed=True, has_more=True)
        sibling = self.store.begin_authoring_call(run='old', agent='relation_agent', wave='3', scope=None, target=None)
        self.store.finish_authoring_call(sibling, parsed=True, has_more=False)
        changed = self.store.begin_authoring_call(run='new', agent='dialogue_agent', wave='2.5', scope=None, target='slice')
        self.store.finish_authoring_call(changed, parsed=True, has_more=False)
        self.assertFalse(self.store.completed_chrono_sibling_for_recovery(agent='relation_agent', scope='full-feature'))

    def test_upstream_change_before_chrono_failure_invalidates_older_sibling(self):
        for agent, wave, complete in [('relation_agent', '3', True),
                                      ('dialogue_agent', '2.5', True),
                                      ('chrono_agent', '3', False)]:
            call = self.store.begin_authoring_call(run='repair', agent=agent, wave=wave,
                scope='full-feature' if agent == 'chrono_agent' else None, target=None)
            self.store.finish_authoring_call(call, parsed=True, has_more=not complete)
        self.assertFalse(self.store.completed_chrono_sibling_for_recovery(
            agent='relation_agent', scope='full-feature'))

    def test_unclaimed_speech_is_structural_even_when_model_claims_complete(self):
        for index in range(207):
            self.store.write_node(
                cid=f'spk_{index:04d}', type='spk', wave='2.5',
                authored_by='assemble', run='source', fields={},
            )
        runner = self.runner(lambda n, user: answer([
            {'cid': 'chr_0001', 'line': 'A preserved beginning.', 'dialogue': []},
        ]))
        with self.assertRaisesRegex(AuthoringWaveFailed, 'chrono_agent:main'):
            self.run_async(runner.run(['3', '4']))
        self.assertEqual(self.client.attempts, 1)
        self.assertEqual([a.agent for a in runner.report.waves[0].agents], ['chrono_agent'])
        failed = self.store.unfinished_authoring_calls()[0]
        self.assertEqual(len(failed['blocking_problems']), 207)
        self.assertIsNone(self.store.node('chr_0001', scope='full-feature'))

    def test_rejected_node_stops_downstream_even_with_valid_json_and_false_flag(self):
        raw = answer([{'cid': 'chr_0001', 'line': 'Kept.'}, {'line': 'No usable identity.'}])
        runner = self.runner(lambda n, user: raw)
        with self.assertRaisesRegex(AuthoringWaveFailed, 'authoring_incomplete'):
            self.run_async(runner.run(['3', '4']))
        self.assertEqual([wave.wave for wave in runner.report.waves], ['3'])
        call = runner.report.waves[0].agents[0].calls[0]
        self.assertTrue(call.parsed)
        self.assertFalse(call.has_more)
        self.assertTrue(call.blocking_problems)
        self.assertIsNone(self.store.node('chr_0001', scope='full-feature'))
        self.assertEqual(self.store.unfinished_authoring_calls()[0]['blocking_problems'], call.blocking_problems)
        self.assertEqual(next(self.tmp.rglob('*.output.json')).read_text(encoding='utf-8'), raw)
        projected = ProjectedStore(rehydrate_graph(self.store))
        self.assertEqual(projected.unfinished_authoring_calls()[0]['blocking_problems'], call.blocking_problems)
        self.seed_cast('ren')
        package = compile_packages(ProjectedStore(rehydrate_graph(self.store)), families={'cast'})
        self.assertTrue(package['packages'])
        self.assertTrue(all(not item['provider_ready'] for item in package['packages']))
        persisted = json.loads((self.tmp / 'run_report.json').read_text(encoding='utf-8'))
        self.assertEqual(persisted['waves'][0]['agents'][0]['by_call'][0]['blocking_problems'], call.blocking_problems)

    def test_absent_completion_field_still_requires_speech_coverage(self):
        self.store.write_node(cid='spk_dlg_0001_0001', type='speech_tag', wave='2.5',
            authored_by='speech_tags', run='seed', fields={'text':'Wait.'})
        runner = self.runner(lambda n, user: json.dumps({'nodes': []}))
        with self.assertRaisesRegex(AuthoringWaveFailed, 'authoring_incomplete'):
            self.run_async(runner.run(['3', '4']))
        self.assertEqual([wave.wave for wave in runner.report.waves], ['3'])
        self.assertEqual(self.client.attempts, 1)
        self.assertEqual(self.store.unfinished_authoring_calls()[0]['status'], 'incomplete')

    def test_string_completion_is_never_inferred_complete(self):
        runner = self.runner(lambda n, user: json.dumps({'nodes': [], 'has_more': 'false'}))
        with self.assertRaisesRegex(AuthoringWaveFailed, 'authoring_incomplete'):
            self.run_async(runner.run(['3', '4']))
        self.assertEqual([wave.wave for wave in runner.report.waves], ['3'])
        self.assertEqual(self.client.attempts, 1)
        self.assertEqual(self.store.unfinished_authoring_calls()[0]['status'], 'incomplete')

    def test_integer_completion_is_never_inferred_complete(self):
        runner = self.runner(lambda n, user: json.dumps({'nodes': [], 'has_more': 0}))
        with self.assertRaisesRegex(AuthoringWaveFailed, 'authoring_incomplete'):
            self.run_async(runner.run(['3', '4']))
        self.assertEqual([wave.wave for wave in runner.report.waves], ['3'])
        self.assertEqual(self.client.attempts, 1)
        self.assertEqual(self.store.unfinished_authoring_calls()[0]['status'], 'incomplete')

    def test_null_completion_is_never_inferred_complete(self):
        runner = self.runner(lambda n, user: json.dumps({'nodes': [], 'has_more': None}))
        with self.assertRaisesRegex(AuthoringWaveFailed, 'authoring_incomplete'):
            self.run_async(runner.run(['3', '4']))
        self.assertEqual([wave.wave for wave in runner.report.waves], ['3'])
        self.assertEqual(self.client.attempts, 1)
        self.assertEqual(self.store.unfinished_authoring_calls()[0]['status'], 'incomplete')

    def test_duplicate_node_does_not_silently_supersede_first_authored_row(self):
        runner = self.runner(lambda n, user: answer([
            {'cid': 'chr_0001', 'line': 'First line.'},
            {'cid': 'chr_0001', 'line': 'A different line.'},
        ]))
        with self.assertRaisesRegex(AuthoringWaveFailed, 'authoring_incomplete'):
            self.run_async(runner.run(['3']))
        self.assertIsNone(self.store.node('chr_0001', scope='full-feature'))
        self.assertIn('duplicate node', self.store.unfinished_authoring_calls()[0]['blocking_problems'][0])

    def test_rejected_edge_remains_a_blocker_when_its_node_was_written(self):
        runner = self.runner(lambda n, user: answer([
            {'cid': 'chr_0001', 'edges': [{'type': 'speaks', 'to': None}]},
        ]))
        with self.assertRaisesRegex(AuthoringWaveFailed, 'authoring_incomplete'):
            self.run_async(runner.run(['3', '4']))
        self.assertIn('runtime-owned fields', self.store.unfinished_authoring_calls()[0]['blocking_problems'][0])

    def test_rejected_patch_rolls_back_other_patches_and_keeps_diagnostics(self):
        self.store.write_node(cid='xtr_clerk',type='xtr',wave='2.2',authored_by='body_roster_agent',
            run='run1',fields={'label':'Clerk'})
        self.store.write_node(cid='chr_0001',type='chr',wave='3',authored_by='chrono_agent',run='run1',fields={})
        runner=self.runner(lambda *_: json.dumps({'patches':[
            {'cid':'xtr_clerk','field':'applies','value':['chr_0001']},
            {'cid':'xtr_missing','field':'applies','value':['chr_0001']}]}))
        result=self.run_async(runner.run_agent(AGENTS['presence_agent']))
        self.assertTrue(result.calls[0].blocking_problems)
        self.assertNotIn('applies_by_scope',self.store.node('xtr_clerk').fields)
        self.assertIn('has no declared node',self.store.unfinished_authoring_calls()[0]['blocking_problems'][0])

    def test_advisory_diagnostics_do_not_become_execution_failures(self):
        runner = self.runner(lambda n, user: answer([{'cid': 'cast_ren_smith'}]))
        with patch('storyatom.agents.runner.speech_emit_problems', return_value=['A quality observation.']):
            report = self.run_async(runner.run_agent(AGENTS['cast_agent']))
        self.assertTrue(report.problems)
        self.assertIn('A quality observation.', report.problems)
        self.assertEqual(report.calls[0].blocking_problems, [])
        self.assertEqual(self.store.unfinished_authoring_calls(), [])

    def test_resume_cannot_skip_the_unfinished_owner(self):
        call = self.store.begin_authoring_call(run='r1', agent='dialogue_agent', wave='2.5', scope=None, target=None)
        self.store.finish_authoring_call(call, parsed=True, has_more=True)
        runner = self.runner(lambda n, user: answer())
        with self.assertRaisesRegex(AuthoringWaveFailed, 'dialogue_agent'):
            self.run_async(runner.run(['8']))
        self.assertEqual(self.client.attempts, 0)

    def test_unfinished_wave_stops_and_manual_package_cannot_bypass_it(self):
        runner = self.runner(lambda n, user: answer([{'cid': f'chr_{n:04d}'}], has_more=True))
        with self.assertRaisesRegex(AuthoringWaveFailed, 'authoring_incomplete'):
            self.run_async(runner.run(['3', '4']))
        self.assertEqual([wave.wave for wave in runner.report.waves], ['3'])
        self.assertTrue(self.store.unfinished_authoring_calls())
        self.seed_cast('ren')
        package = compile_packages(self.store, families={'cast'})
        self.assertTrue(any(g['kind'] == 'authoring_incomplete' for g in package['gaps']))
        self.assertTrue(package['packages'])
        self.assertTrue(all(not p['provider_ready'] for p in package['packages']))

    def test_earlier_wave_can_be_reauthored_without_erasing_later_failure(self):
        call = self.store.begin_authoring_call(run='r1', agent='frame_agent', wave='6', scope=None, target='scene_1')
        self.store.finish_authoring_call(call, parsed=True, has_more=True)
        runner = self.runner(lambda n, user: answer())
        self.run_async(runner.run(['1']))
        self.assertGreater(self.client.attempts, 0)
        self.assertEqual(self.store.unfinished_authoring_calls()[0]['agent'], 'frame_agent')


def test_checkpoint_carries_failure_and_exact_subject_completion(tmp_path):
    original = tmp_path / 'authoring.db'
    with Store(original, 'project') as store:
        a = store.begin_authoring_call(run='r1', agent='dialogue_agent', wave='2.5', scope=None, target='slice_1')
        store.finish_authoring_call(a, parsed=True, has_more=False, blocking_problems=['dialogue_agent: node refused'])
        # Back up through SQLite, including committed WAL pages. This is a
        # checkpoint fixture, not a claim of full cloud application recovery.
        with sqlite3.connect(tmp_path / 'checkpoint.db') as snapshot:
            store._conn.backup(snapshot)
    original.unlink()
    with Store(tmp_path / 'checkpoint.db', 'project') as restored:
        assert restored.unfinished_authoring_calls(scope='comic')[0]['status'] == 'incomplete'
        assert restored.unfinished_authoring_calls()[0]['blocking_problems'] == ['dialogue_agent: node refused']
        other = restored.begin_authoring_call(run='r2', agent='dialogue_agent', wave='2.5', scope=None, target='slice_2')
        restored.finish_authoring_call(other, parsed=True, has_more=False)
        assert len(restored.unfinished_authoring_calls()) == 1
        exact = restored.begin_authoring_call(run='r3', agent='dialogue_agent', wave='2.5', scope=None, target='slice_1')
        restored.finish_authoring_call(exact, parsed=True, has_more=False)
        assert restored.unfinished_authoring_calls() == []
        assert restored._conn.execute('SELECT count(*) FROM authoring_calls').fetchone()[0] == 3


def test_scope_and_interrupted_attempts_are_not_silently_cleared(tmp_path):
    with Store(tmp_path / 'store.db', 'project') as store:
        old = store.begin_authoring_call(run='r1', agent='frame_agent', wave='6', scope='comic', target='scene_1')
        current = store.begin_authoring_call(run='r2', agent='frame_agent', wave='6', scope='comic', target='scene_1')
        store.finish_authoring_call(old, parsed=True, has_more=False)
        assert store.unfinished_authoring_calls(scope='comic')[0]['sequence'] == current
        assert store.unfinished_authoring_calls(scope='full-feature') == []
        store.finish_authoring_call(current, parsed=False, has_more=False)
        assert store.unfinished_authoring_calls(scope='comic')[0]['status'] == 'unparsed'
    with Store(tmp_path / 'store.db', 'other-project') as other:
        assert other.unfinished_authoring_calls() == []


def test_older_completion_checkpoint_gains_diagnostics_without_clearing_failure(tmp_path):
    with sqlite3.connect(tmp_path / 'store.db') as con:
        con.execute('''CREATE TABLE authoring_calls (
            sequence INTEGER PRIMARY KEY, project TEXT, run TEXT, agent TEXT,
            wave TEXT, scope TEXT, target TEXT, status TEXT)''')
        con.execute("INSERT INTO authoring_calls VALUES (1, 'project', 'r1', 'dialogue_agent', '2.5', '', '', 'incomplete')")
    with Store(tmp_path / 'store.db', 'project') as store:
        finding = store.unfinished_authoring_calls()[0]
        assert finding['status'] == 'incomplete'
        assert finding['blocking_problems'] == []
        call = store.begin_authoring_call(run='r2', agent='dialogue_agent', wave='2.5', scope=None, target=None)
        store.finish_authoring_call(call, parsed=True, has_more=False, blocking_problems=['refused node'])
        assert store.unfinished_authoring_calls()[0]['blocking_problems'] == ['refused node']


def test_unfinished_result_invalidates_package_revision_without_changing_story(tmp_path):
    with Store(tmp_path / 'store.db', 'project') as store:
        before = current_authoring_revision(store, scope='short-film')
        call = store.begin_authoring_call(run='r1', agent='chrono_agent', wave='3', scope='short-film', target=None)
        store.finish_authoring_call(call, parsed=True, has_more=True)
        assert current_authoring_revision(store, scope='short-film') != before
        assert store.nodes() == []
        assert compile_packages(store, scope='comic')['gaps'] == []
        projected = ProjectedStore(rehydrate_graph(store))
        assert current_authoring_revision(projected, scope='short-film') == current_authoring_revision(store, scope='short-film')
        assert compile_packages(projected, scope='comic')['gaps'] == []
