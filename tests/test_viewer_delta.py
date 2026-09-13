import copy
import json
import tempfile
import unittest
from pathlib import Path

from storyatom.agents.roles import example_document, output_mandate
from storyatom.agents.runner import _write_nodes, _viewer_emit_problems
from storyatom.agents.viewer_delta import decode, encode, FORMAT
from storyatom.store.db import Store
from storyatom.waves.spec import AGENTS


class ViewerDeltaTests(unittest.TestCase):
    def setUp(self):
        self.raw = encode(decode(json.loads(example_document('viewer_agent')), ['chr_0031', 'chr_0032']))
        self.events = ['chr_0031', 'chr_0032']

    def test_real_example_decodes_to_unchanged_canonical_schema(self):
        nodes = decode(self.raw, self.events)
        self.assertEqual(_viewer_emit_problems(nodes, set(self.events)), [])
        self.assertEqual(nodes[0]['holds'], nodes[1]['holds'])
        self.assertEqual(nodes[0]['withheld'], nodes[1]['withheld'])
        self.assertEqual(nodes[1]['disclosed'], [])
        self.assertEqual(decode(encode(nodes), self.events), nodes)
        self.assertIn('viewer.inline_delta.v1', output_mandate('viewer_agent'))

    def test_explicit_edits_preserve_corrections_and_order_without_inference(self):
        raw = copy.deepcopy(self.raw)
        raw['nodes'][1]['holds'] = [0, [1, 0]]
        raw['nodes'][1]['withheld'] = [0, []]
        nodes = decode(raw, self.events)
        self.assertEqual(nodes[1]['holds'], [raw['text'][1], raw['text'][0]])
        self.assertEqual(nodes[1]['withheld'], [])
        self.assertEqual(nodes[1]['disclosed'], [])

    def test_malformed_replacement_never_writes_a_partial_trace(self):
        variants = []
        for bad in (-1, True, 999, '0'):
            raw = copy.deepcopy(self.raw)
            raw['nodes'][1]['tension'] = bad
            variants.append(raw)
        for field, value in [('cid','vw_9999'), ('holds',[99, []]), ('holds',[0,[0,0]]),
                             ('delivery', []), ('disclosed', [[0, []]]), ('chr_id','chr_0032')]:
            raw = copy.deepcopy(self.raw)
            raw['nodes'][1][field] = value
            variants.append(raw)
        raw = copy.deepcopy(self.raw)
        raw['nodes'].reverse()
        variants.append(raw)
        raw = copy.deepcopy(self.raw)
        raw['text'].append('Unreferenced knowledge must not disappear')
        variants.append(raw)
        raw = copy.deepcopy(self.raw)
        raw['text'].append(raw['text'][0])
        variants.append(raw)
        raw = copy.deepcopy(self.raw)
        raw['nodes'].pop()
        variants.append(raw)
        with tempfile.TemporaryDirectory() as directory:
            with Store.open(Path(directory), 'delta-test') as store:
                for n, event in enumerate(self.events):
                    store.write_node(cid=event, type='chr', wave='3', authored_by='chrono_agent', run='fixture',
                                     fields={'cid':event, 'lane_seq':n+1})
                for raw in variants:
                    with self.subTest(raw=raw):
                        with self.assertRaises(ValueError):
                            decode(raw, self.events)
                        problems = []
                        writes, _ = _write_nodes(AGENTS['viewer_agent'],raw,store=store,run='test',scope=None,
                                                 freedom=None,problems=problems,advisories=[])
                        self.assertEqual(writes, [])
                        self.assertTrue(problems)
                        self.assertEqual(store.nodes(prefix='vw_'), [])

    def test_writer_materializes_compact_response_without_changing_paid_bytes(self):
        before = json.dumps(self.raw)
        with tempfile.TemporaryDirectory() as directory:
            with Store.open(Path(directory), 'delta-test') as store:
                for n,event in enumerate(self.events):
                    store.write_node(cid=event,type='chr',wave='3',authored_by='chrono_agent',run='fixture',
                                     fields={'cid':event,'lane_seq':n+1})
                problems = []
                writes, _ = _write_nodes(AGENTS['viewer_agent'], self.raw, store=store, run='test', scope=None,
                                         freedom=None, problems=problems, advisories=[])
                self.assertEqual(problems, [])
                self.assertEqual(writes, ['vw_0031','vw_0032'])
                self.assertEqual(store.node('vw_0032').fields['holds'], [self.raw['text'][0]])
        self.assertEqual(json.dumps(self.raw), before)

    def test_encoder_cannot_discard_unrecognized_semantics(self):
        nodes = decode(self.raw, self.events)
        nodes[0]['tags'] = {'meaning':'important'}
        with self.assertRaises(ValueError):
            encode(nodes)
