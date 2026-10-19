import json
from storyatom.waves.viewer_contract import replacement_diagnostic
from tests.test_wave_runner import RunnerTestCase


class ViewerRepairDiagnosticTests(RunnerTestCase):
    def test_diagnostic_is_bound_to_paid_request_and_does_not_change_history(self):
        args = dict(run='old', agent='viewer_agent', wave='3.5', scope='full-feature', target=None,
                    receipt_hash='receipt', source_revision='source')
        old = self.store.begin_authoring_call(**args)
        raw = json.dumps({'format': 'viewer.delta.v1', 'text': ['one'], 'nodes': [
            {'cid': 'vw_0001', 'holds': [0, [0, 4]], 'disclosed': [[4, 'shown']], 'tension': 0}]})
        self.store.finish_authoring_call(old, parsed=True, has_more=False,
            blocking_problems=['invalid reference'], response_text=raw)
        current = self.store.begin_authoring_call(**{**args, 'run': 'replacement'})
        before = [tuple(r) for r in self.store._conn.execute('select * from authoring_calls')]
        diagnostic = replacement_diagnostic(self.store, current)
        self.assertIn('declared 1 text entries but used 2 invalid text references', diagnostic)
        self.assertIn('NOT an event ordinal', diagnostic)
        self.assertEqual([tuple(r) for r in self.store._conn.execute('select * from authoring_calls')], before)
        for key, value in (('receipt_hash', 'changed'), ('source_revision', 'changed'), ('scope', 'comic')):
            with self.subTest(key=key):
                self.store._conn.execute(f'UPDATE authoring_calls SET {key}=? WHERE sequence=?', (value, current))
                self.assertEqual(replacement_diagnostic(self.store, current), '')
                self.store._conn.execute(f'UPDATE authoring_calls SET {key}=? WHERE sequence=?', (args[key], current))
        self.assertEqual(replacement_diagnostic(self.store, old), '')
        self.assertEqual(replacement_diagnostic(self.store, None), '')
