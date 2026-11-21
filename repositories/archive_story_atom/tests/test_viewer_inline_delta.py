import copy
import json
import tempfile
import unittest
from pathlib import Path

from storyatom.agents.roles import example_document
from storyatom.agents.runner import _write_nodes
from storyatom.agents.viewer_delta import decode, encode as indexed_encode
from storyatom.agents.viewer_inline_delta import FORMAT, encode
from storyatom.store.db import Store
from storyatom.waves.spec import AGENTS


class ViewerInlineDeltaTests(unittest.TestCase):
    def test_new_example_and_historical_wire_have_identical_canonical_semantics(self):
        raw = json.loads(example_document('viewer_agent'))
        self.assertEqual(raw['format'], FORMAT)
        self.assertNotIn('text', raw)
        original = copy.deepcopy(raw)
        events = ['chr_0031', 'chr_0032']
        nodes = decode(raw, events)
        self.assertEqual(nodes[0]['holds'], nodes[1]['holds'])
        self.assertEqual(decode(indexed_encode(nodes), events), nodes)
        self.assertEqual(decode(encode(nodes), events), nodes)
        self.assertEqual(raw, original)
        raw['nodes'][1]['holds'] = [0, ['A corrected understanding.', nodes[0]['holds'][0]]]
        raw['nodes'][1]['withheld'] = [0, []]
        corrected = decode(raw, events)
        self.assertEqual(corrected[1]['holds'], raw['nodes'][1]['holds'][1])
        self.assertEqual(corrected[1]['withheld'], [])
        self.assertEqual(corrected[1]['disclosed'], [])

    def test_a_complete_large_trace_needs_no_text_table_and_late_invalid_text_writes_nothing(self):
        events = [f'chr_{i:04d}' for i in range(1, 376)]
        canonical = [{'cid': event.replace('chr_', 'vw_'), 'chr_id': event,
            'holds': ['Ren has the account.'], 'withheld': ['Who changed it remains unknown.'],
            'asymmetry': [], 'disclosed': [], 'tension': f'The audience awaits the evidence at {event}.',
            'delivery': 'restatement'} for event in events]
        canonical[0]['disclosed'] = [{'what': 'Ren has the account.', 'how': 'shown'}]
        canonical[0]['delivery'] = 'reveal'
        raw = encode(canonical)
        self.assertEqual(decode(raw, events), canonical)
        variants = []
        for value in (0, 374, True, None, '', ['missing text']):
            bad = copy.deepcopy(raw)
            bad['nodes'][-1]['tension'] = value
            variants.append(bad)
        for field, value in [('holds', [0, [169]]), ('disclosed', [[170, 'shown']]),
                             ('holds', [999, []]), ('holds', [0, ['duplicate', 'duplicate']]),
                             ('cid', 'vw_9999'), ('body', 'Cannot discard semantic fields')]:
            bad = copy.deepcopy(raw)
            bad['nodes'][-1][field] = value
            variants.append(bad)
        bad = copy.deepcopy(raw)
        bad['text'] = ['Forbidden text table']
        variants.append(bad)
        with tempfile.TemporaryDirectory() as directory:
            with Store.open(Path(directory), 'inline-test') as store:
                for i, event in enumerate(events):
                    store.write_node(cid=event, type='chr', wave='3', authored_by='chrono_agent',
                                     run='fixture', fields={'cid': event, 'lane_seq': i + 1})
                for bad in variants:
                    with self.subTest(last=bad['nodes'][-1], table='text' in bad):
                        with self.assertRaises(ValueError):
                            decode(bad, events)
                        problems = []
                        writes, _ = _write_nodes(AGENTS['viewer_agent'], bad, store=store, run='test',
                            scope=None, freedom=None, problems=problems, advisories=[])
                        self.assertEqual(writes, [])
                        self.assertTrue(problems)
                        self.assertEqual(store.nodes(prefix='vw_'), [])
