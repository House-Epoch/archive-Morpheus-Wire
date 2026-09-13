import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from storyatom.store.db import Store


class ChronoPublicationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'store.db'
        self.store = Store(self.path, 'publication')
        self.addCleanup(lambda: self.store.close())
        s = self.store
        s.write_node(cid='spk_0001', type='spk', wave='2.5', authored_by='speech_tags', run='dialogue', fields={})
        self.raw = {'nodes': [{'cid': 'chr_0001', 'dialogue': ['spk_0001'], 'participants': []}]}
        fields = dict(self.raw['nodes'][0], edges=[{'to': 'spk_0001', 'type': 'delivers'}])
        for cid, run in [('chr_0001', 'paid'), ('chr_0002', 'old')]:
            s.write_node(cid=cid, type='chr', wave='3', authored_by='chrono_agent', run=run,
                         fields=dict(fields, cid=cid), scope='feature-length')
            s.write_edge(from_cid=cid, to_cid='spk_0001', type='delivers', authored_by='chrono_agent', run=run)
        seq = s.begin_authoring_call(run='paid', agent='chrono_agent', wave='3', scope='feature-length',
                                    target=None, receipt_hash='a'*64, source_revision='b'*64)
        response = json.dumps(self.raw)
        s.finish_authoring_call(seq, parsed=True, has_more=False, blocking_problems=['persisted duplicate'],
                                response_text=response, usage={'finish_reason': 'stop'})
        self.request = dict(sequence=seq, response_sha256=hashlib.sha256(response.encode()).hexdigest(),
                            receipt_hash='a'*64, source_revision='b'*64, publication_id='repair',
                            authority_proof={'checkpoint_sha256': 'c'*64, 'source_repair_receipt': 'source-repair',
                                             'build_revision': 'build', 'story_atom_pin': 'pin'})

    def history(self):
        return [tuple(r) for r in self.store._conn.execute('select * from authoring_calls')]

    def publish(self):
        return self.store.publish_preserved_chrono(**self.request)

    def test_acceptance_survives_reopen_with_unchanged_paid_history_and_replay(self):
        before = self.history()
        proof = self.publish()
        self.assertEqual(len(self.store.nodes(prefix='chr_')), 1)
        self.assertEqual(len(self.store.edges()), 1)
        self.assertEqual(self.store._conn.execute('select count(*) from edges').fetchone()[0], 2)
        self.assertEqual(self.history(), before)
        self.store.close()
        self.store = Store(self.path, 'publication')
        self.assertEqual(self.publish(), proof)
        self.assertEqual(self.store.unfinished_authoring_calls(), [])
        receipt = self.store.complete_authoring_receipt(agent='chrono_agent', scope='feature-length',
                                                       target=None, receipt_hash='a'*64)
        self.assertEqual(receipt['acceptance_kind'], 'preserved_response_publication')
        self.assertEqual(self.history(), before)

    def test_identity_and_response_mismatch_leave_graph_unchanged(self):
        for key in ('response_sha256', 'source_revision', 'receipt_hash'):
            with self.subTest(key=key):
                original = self.request[key]
                self.request[key] = 'd'*64
                with self.assertRaises(ValueError): self.publish()
                self.request[key] = original
                self.assertEqual(len(self.store.nodes(prefix='chr_')), 2)
                self.assertEqual(len(self.store.edges()), 2)

    def test_locked_obsolete_node_is_not_retired(self):
        self.store.lock('chr_0002', 'dialogue', author='human:owner', run='edit', scope='feature-length')
        with self.assertRaises(ValueError): self.publish()
        self.assertEqual(len(self.store.nodes(prefix='chr_')), 2)

    def test_failure_after_retirement_rolls_back_every_mutation(self):
        self.store._conn.execute("""CREATE TRIGGER reject_publication BEFORE INSERT ON authoring_publications
            BEGIN SELECT RAISE(ABORT, 'injected publication failure'); END""")
        before = self.history()
        with self.assertRaises(Exception): self.publish()
        self.assertEqual(len(self.store.nodes(prefix='chr_')), 2)
        self.assertEqual(len(self.store.edges()), 2)
        self.assertEqual(self.history(), before)
        self.assertEqual(self.store.patches_for('chr_0002')[-1].author, 'agent:chrono_agent')

    def test_post_publication_edit_revokes_acceptance(self):
        self.publish()
        self.store.patch_field('chr_0001', 'dialogue', [], author='human:owner', run='edit', scope='feature-length')
        self.assertEqual(len(self.store.unfinished_authoring_calls()), 1)
        self.assertIsNone(self.store.complete_authoring_receipt(agent='chrono_agent', scope='feature-length',
                                                               target=None, receipt_hash='a'*64))
        with self.assertRaises(ValueError): self.publish()

    def test_newer_submission_blocks_publication(self):
        self.store.begin_authoring_call(run='new', agent='chrono_agent', wave='3', scope='feature-length', target=None)
        with self.assertRaises(ValueError): self.publish()


from tests.test_wave_runner import RunnerTestCase, answer
from storyatom.waves.spec import AGENTS
from storyatom.waves.runner import WaveRunner


class ChronoRunnerPublicationTests(RunnerTestCase):
    def test_replacement_reuses_paid_response_without_calling_provider_again(self):
        self.seed_cast('ren')
        (self.tmp / 'source').mkdir()
        (self.tmp / 'source/grid.json').write_text(json.dumps(self.grid.to_dict()), encoding='utf-8')
        runner = self.runner(lambda n, user: answer([{'cid': 'dlg_0001', 'speaker': 'cast_ren',
            'mode': 'quoted', 'line': 'Get off my dock,', 'extent': [3, 3]}],
            coverage={'last_row_examined': len(self.grid.rows), 'source_last_row': len(self.grid.rows), 'silent': []}))
        self.run_async(runner.run_wave('2.5'))
        speech = self.store.nodes(prefix='spk_')[0].cid
        self.store.write_node(cid='chr_0002', type='chr', wave='3', authored_by='chrono_agent',
                              run='older-attempt', scope=self.policy.scope.name, fields={'dialogue': [speech]})
        self.client.responder = lambda n, user: answer([{'cid': 'chr_0001', 'dialogue': [speech]}])
        result = self.run_async(runner.run_agent(AGENTS['chrono_agent']))
        self.assertTrue(result.calls[0].blocking_problems)
        calls = [tuple(r) for r in self.store._conn.execute('select * from authoring_calls order by sequence')]
        row = dict(self.store._conn.execute('select * from authoring_calls order by sequence desc limit 1').fetchone())
        # Historical checkpoint fixture: the retired per-row writer left this
        # paid row current. New atomic authoring above correctly rolled it back.
        self.assertIsNone(self.store.node('chr_0001', scope=self.policy.scope.name))
        self.store.write_node(cid='chr_0001',type='chr',wave='3',authored_by='chrono_agent',
            run=row['run'],scope=self.policy.scope.name,fields={'cid':'chr_0001','dialogue':[speech],
                'edges':[{'to':speech,'type':'delivers'}]})
        self.store.write_edge(from_cid='chr_0001', to_cid=speech, type='delivers', authored_by='chrono_agent', run=row['run'])
        proof = self.store.publish_preserved_chrono(sequence=row['sequence'],
            response_sha256=hashlib.sha256(row['response_text'].encode()).hexdigest(),
            receipt_hash=row['receipt_hash'], source_revision=row['source_revision'], publication_id='test-publication',
            authority_proof={'checkpoint_sha256': 'a'*64, 'source_repair_receipt': 'source',
                             'build_revision': 'test', 'story_atom_pin': 'test'})
        self.assertEqual(proof['ownership']['claimed'], 1)
        purchases = self.client.attempts
        self.client.responder = lambda *_: (_ for _ in ()).throw(AssertionError('provider repurchased'))
        replacement = WaveRunner(store=self.store, grid=self.grid, policy=self.policy,
                                 client_pool=self.pool, prompts=self.prompts)
        for agent in ('dialogue_agent', 'chrono_agent'):
            report = self.run_async(replacement.run_agent(AGENTS[agent]))
            self.assertTrue(any('receipt_reuse' in note for note in report.notes))
        self.assertEqual(self.client.attempts, purchases)
        self.assertEqual(calls, [tuple(r) for r in self.store._conn.execute('select * from authoring_calls order by sequence')])


if __name__ == '__main__': unittest.main()
