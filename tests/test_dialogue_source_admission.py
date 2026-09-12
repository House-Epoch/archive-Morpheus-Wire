import json
import tempfile
import unittest
from pathlib import Path
from storyatom.agents.runner import _dialogue_source_problem, _write_nodes
from storyatom.intake.grid import Grid
from storyatom.intake.normalize import reflow
from storyatom.store.db import Store
from storyatom.waves.spec import AGENTS

class DialogueSourceAdmission(unittest.TestCase):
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
