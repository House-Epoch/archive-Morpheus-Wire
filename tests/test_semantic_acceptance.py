"""Rejected semantic batches retain delivery evidence, never partial graph truth."""
import json
from storyatom.waves.runner import AuthoringWaveFailed
from storyatom.waves.spec import AGENTS
from tests.test_wave_runner import RunnerTestCase, answer

class SemanticAcceptanceTests(RunnerTestCase):
    def test_late_validation_failure_rolls_back_earlier_valid_write_and_preserves_paid_text(self):
        self.store.write_node(cid='syn_main',type='syn',wave='1',authored_by='synopsis_agent',run='old',fields={'body':'accepted before'})
        before = self.store.node('syn_main')
        raw = answer([{'cid':'syn_main','body':'unaccepted replacement'},
                      {'cid':'syn_other','body':'bad source extent','extent':[9999,10000]}])
        runner = self.runner(lambda *_:raw)
        result = self.run_async(runner.run_agent(AGENTS['synopsis_agent']))
        self.assertTrue(result.calls[0].blocking_problems)
        self.assertEqual(result.cid_writes, [])
        self.assertEqual(self.store.node('syn_main'), before)
        self.assertIsNone(self.store.node('syn_other'))
        ledger = self.store._conn.execute('SELECT * FROM authoring_calls').fetchone()
        self.assertEqual(ledger['response_text'],raw)
        self.assertEqual(ledger['status'],'incomplete')
        with self.assertRaises(AuthoringWaveFailed):
            self.run_async(runner.run_wave('2'))
        self.assertEqual(self.client.attempts,1)

    def test_direct_schema_and_reference_failures_do_not_repair_or_mint(self):
        for raw in [answer([{'cid':'vw_0001'}]),answer([{'cid':'chr_0001','participants':['cast_missing']}]),
                    '{"nodes": [], "nodes": []}', '{"nodes": [], "extra": NaN}']:
            with self.subTest(raw=raw):
                runner = self.runner(lambda *_:raw)
                # Independent logical source revisions avoid testing the retry fuse here.
                from storyatom.intake.grid import Grid
                from storyatom.intake.normalize import reflow
                runner.grid = Grid(rows=reflow(raw,'test.txt'),files=['test.txt'])
                report = self.run_async(runner.run_agent(AGENTS['chrono_agent']))
                self.assertTrue(report.calls[0].blocking_problems)
                self.assertEqual(self.store.nodes(),[])
                self.assertEqual(self.client.attempts,1)

    def test_accepted_values_are_not_semantically_rewritten(self):
        node={'cid':'syn_main','body':'Exact prose, including  spaces.','motifs':['B','A','B']}
        runner=self.runner(lambda *_:answer([node]))
        result=self.run_async(runner.run_agent(AGENTS['synopsis_agent']))
        self.assertFalse(result.calls[0].blocking_problems)
        self.assertEqual(self.store.node('syn_main').fields,node)
