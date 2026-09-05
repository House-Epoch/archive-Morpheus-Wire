"""Real authoring/store/package wiring; provider responses are synthetic."""
import sqlite3

from storyatom.package.compiler import compile_packages
from storyatom.package.handoff import current_authoring_revision
from storyatom.package.projected_store import ProjectedStore
from storyatom.package.rehydrate import rehydrate_graph
from storyatom.store.db import Store
from storyatom.waves.runner import AuthoringWaveFailed
from test_wave_runner import RunnerTestCase, answer


class TestIncompleteAuthorship(RunnerTestCase):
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
        store.finish_authoring_call(a, parsed=True, has_more=True)
        # Back up through SQLite, including committed WAL pages. This is a
        # checkpoint fixture, not a claim of full cloud application recovery.
        with sqlite3.connect(tmp_path / 'checkpoint.db') as snapshot:
            store._conn.backup(snapshot)
    original.unlink()
    with Store(tmp_path / 'checkpoint.db', 'project') as restored:
        assert restored.unfinished_authoring_calls(scope='comic')[0]['status'] == 'incomplete'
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
