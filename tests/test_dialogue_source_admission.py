import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from storyatom.contracts import digest
from storyatom.agents.runner import _dialogue_source_problem, _write_nodes
from storyatom.intake.grid import Grid
from storyatom.intake.normalize import reflow
from storyatom.store.db import Store
from storyatom.waves.spec import AGENTS

class DialogueSourceAdmission(unittest.TestCase):
    def test_versioned_source_quote_resolves_runtime_extent_without_mutating_paid_output(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'source').mkdir()
            text = 'Night pressed against the windows while the old gate slowly opened. “Wait here,” Mara said. “I will return.”'
            grid = Grid(rows=reflow(text, 'pitch.md'), files=['pitch.md']).to_dict()
            (root / 'source/grid.json').write_text(json.dumps(grid), encoding='utf-8')
            quote = text
            paid = {'nodes': [{
                'cid': 'dlg_0001', 'mode': 'quoted', 'line': 'Wait here, I will return.',
                'source_quote': quote
            }]}
            original = deepcopy(paid)
            with Store(root / 'store.db', 'story') as store:
                problems = []
                written, _ = _write_nodes(
                    AGENTS['dialogue_agent'], paid, store=store, run='test', scope=None,
                    freedom=None, problems=problems, advisories=[],
                    expected_source_grid_digest=digest(grid),
                    source_anchor_contract='storyatom.source_anchor/v1')
                self.assertEqual(problems, [])
                self.assertEqual(written, ['dlg_0001'])
                self.assertEqual(paid, original)
                fields = store.node('dlg_0001').fields
                self.assertEqual(fields['extent'], [1, 2])
                self.assertEqual(fields['line'], 'Wait here, I will return.')
                self.assertEqual(fields['source_quote'], quote)
                self.assertEqual(fields['source_anchor_receipt']['format'], 'storyatom.source_anchor/v1')
                self.assertEqual(fields['source_anchor_receipt']['source_grid_digest'], digest(grid))
                from types import SimpleNamespace
                from storyatom.contracts.production_authoring import _check_source
                _check_source([SimpleNamespace(cid='dlg_0001', fields=fields)], text, grid)

    def test_versioned_dialogue_anchor_refuses_bad_quotes_and_model_coordinates(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'source').mkdir()
            text = '“Wait here,” Mara said. “I will return.”\n“Wait here,” another speaker called.'
            grid = Grid(rows=reflow(text, 'pitch.md'), files=['pitch.md']).to_dict()
            (root / 'source/grid.json').write_text(json.dumps(grid), encoding='utf-8')
            digest_value = digest(grid)
            cases = [
                ({'source_quote': 'Wait here,'}, 'SOURCE_ANCHOR_AMBIGUOUS'),
                ({'source_quote': 'A fabricated line.'}, 'SOURCE_ANCHOR_NOT_FOUND'),
                ({'source_quote': '“Wait here,” Mara said. “I will return.”', 'line': 'Wait there,'}, 'SOURCE_DIALOGUE_MISMATCH'),
                ({'source_quote': '“Wait here,” Mara said.', 'extent': [1, 1]}, 'SOURCE_ANCHOR_CONFLICT'),
                ({'extent': [1, 1]}, 'SOURCE_ANCHOR_CONFLICT'),
                ({}, 'SOURCE_ANCHOR_REQUIRED'),
                ({'source_quote': '“Wait here,” Mara said.', 'source_anchor_receipt': {}}, 'SOURCE_ANCHOR_CONFLICT'),
                ({'source_quote': '“Wait here,” Mara said.', 'speaker': 'cast_not_declared'},
                 'unresolved canonical body ID'),
            ]
            with Store(root / 'store.db', 'story') as store:
                for index, (fields, expected) in enumerate(cases, 1):
                    with self.subTest(expected=expected, fields=fields):
                        node = {'cid': f'dlg_{index:04}', 'mode': 'quoted',
                                'line': 'Wait here,', **fields}
                        problems = []
                        written, _ = _write_nodes(
                            AGENTS['dialogue_agent'], {'nodes': [node]}, store=store,
                            run='test', scope=None, freedom=None, problems=problems,
                            advisories=[], expected_source_grid_digest=digest_value,
                            source_anchor_contract='storyatom.source_anchor/v1')
                        self.assertEqual(written, [])
                        self.assertIsNone(store.node(node['cid']))
                        self.assertTrue(any(expected in problem for problem in problems), problems)

    def test_versioned_dialogue_anchor_refuses_stale_request_grid_digest(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'source').mkdir()
            grid = Grid(rows=reflow('“Wait here,” Mara said.', 'pitch.md'), files=['pitch.md']).to_dict()
            (root / 'source/grid.json').write_text(json.dumps(grid), encoding='utf-8')
            with Store(root / 'store.db', 'story') as store:
                problems = []
                written, _ = _write_nodes(
                    AGENTS['dialogue_agent'],
                    {'nodes': [{'cid': 'dlg_0001', 'mode': 'quoted', 'line': 'Wait here,',
                                'source_quote': '“Wait here,” Mara said.'}]},
                    store=store, run='test', scope=None, freedom=None, problems=problems,
                    advisories=[], expected_source_grid_digest='0' * 64,
                    source_anchor_contract='storyatom.source_anchor/v1')
                self.assertEqual(written, [])
                self.assertIsNone(store.node('dlg_0001'))
                self.assertTrue(any('SOURCE_ANCHOR_GRID_CHANGED' in problem for problem in problems), problems)

    def test_dialogue_contract_and_quote_instruction_are_in_request_payload(self):
        from storyatom.context.assembly import build
        from storyatom.policy import resolve_policy
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            grid = Grid(rows=reflow('“Wait here,” Mara said.', 'pitch.md'), files=['pitch.md'])
            with Store(root / 'store.db', 'story') as store:
                payload = build(
                    store=store, grid=grid, agent=AGENTS['dialogue_agent'],
                    policy=resolve_policy('balanced', 'full-feature', project='story', run='test'),
                    role_prompt='Dialogue extraction.', output_mandate='Extract the source.',
                    role_anchor='', registries=[])
                self.assertEqual(payload.source_anchor_contract, 'storyatom.source_anchor/v1')
                self.assertEqual(payload.source_grid_digest, digest(grid.to_dict()))

    def test_invalid_coordinates_are_refused_before_canonical_write(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            (root/'source').mkdir()
            text='"Wait here," Mara said. "I will return."\nA different line.'
            grid=Grid(rows=reflow(text,'pitch.md'),files=['pitch.md'])
            (root/'source/grid.json').write_text(json.dumps(grid.to_dict()),encoding='utf-8')
            with Store(root/'store.db','story') as store:
                spec=AGENTS['dialogue_agent']
                for line,extent in [('Wait here,',[0,1]),('Wait here,',[2,1]),('Wait here,',[100,100])]:
                    node={'cid':'dlg_0001','mode':'quoted','line':line,'extent':extent}
                    problems=[]
                    written,_=_write_nodes(spec,{'nodes':[node]},store=store,run='test',scope=None,freedom=None,problems=problems,advisories=[])
                    self.assertEqual(written,[])
                    self.assertIsNone(store.node('dlg_0001'))
                    self.assertTrue(any('SOURCE_EXTENT_BOUNDS' in p for p in problems))
                invented = {'cid': 'dlg_0999', 'mode': 'quoted', 'line': 'Pay me tomorrow.', 'extent': [1, 1]}
                self.assertIn('SOURCE_DIALOGUE_MISMATCH', _dialogue_source_problem(spec, invented, store=store))
                for index,line in enumerate(['Wait here,','I will return.','Wait here, I will return.'],1):
                    node={'cid':f'dlg_{index:04}','mode':'quoted','line':line,'extent':[1,1]}
                    self.assertEqual(_dialogue_source_problem(spec,node,store=store),'')
                    problems=[]
                    _write_nodes(spec,{'nodes':[node]},store=store,run='test',scope=None,freedom=None,problems=problems,advisories=[])
                    self.assertEqual(problems,[])
                    self.assertEqual(store.node(node['cid']).fields['line'],line)

    def test_missing_grid_and_extent_fail_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with Store(root/'store.db','story') as store:
                node={'cid':'dlg_0001','mode':'quoted','line':'Wait.', 'extent': [1, 1]}
                self.assertIn('source grid',_dialogue_source_problem(AGENTS['dialogue_agent'],node,store=store))
                (root/'source').mkdir()
                grid = Grid(rows=reflow('Wait.', 'pitch.md'), files=['pitch.md'])
                (root/'source/grid.json').write_text(json.dumps(grid.to_dict()), encoding='utf-8')
                node.pop('extent')
                self.assertIn('exact source extent', _dialogue_source_problem(AGENTS['dialogue_agent'], node, store=store))

    def test_choreography_coordinates_are_refused_before_canonical_write(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'source').mkdir()
            grid = Grid(rows=reflow('Mara opens the door.', 'pitch.md'), files=['pitch.md'])
            (root / 'source/grid.json').write_text(json.dumps(grid.to_dict()), encoding='utf-8')
            with Store(root / 'store.db', 'story') as store:
                node = {'cid': 'cho_0006', 'extent': [2782, 2790]}
                problems = []
                written, _ = _write_nodes(AGENTS['choreography_agent'], {'nodes': [node]},
                    store=store, run='test', scope=None, freedom=None, problems=problems, advisories=[])
                self.assertEqual(written, [])
                self.assertIsNone(store.node(node['cid']))
                self.assertTrue(any('SOURCE_EXTENT_BOUNDS' in problem for problem in problems))
                self.assertEqual(node['extent'], [2782, 2790])

    def test_paraphrase_mode_does_not_claim_verbatim_words(self):
        with tempfile.TemporaryDirectory() as directory:
            with Store(Path(directory)/'store.db','story') as store:
                node={'cid':'dlg_0001','mode':'indirect','line':'Mara asked him to wait.'}
                self.assertEqual(_dialogue_source_problem(AGENTS['dialogue_agent'],node,store=store), '')
