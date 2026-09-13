"""Retired paid Viewer history is immutable evidence, never recovery authority."""
from pathlib import Path
import unittest
from storyatom.contracts import ContractError
from storyatom.store.db import Store
from storyatom.store.legacy_outcome import mapping
from storyatom.package.projected_store import ProjectedStore

class HistoricalViewerTests(unittest.TestCase):
    def test_old_calls_remain_readable_but_cannot_be_replaced(self):
        with Store(Path(':memory:'), 'story') as store:
            store._conn.execute("INSERT INTO authoring_calls(project,run,agent,wave,scope,target,status) VALUES ('story','historical','viewer_agent','3.5','','','started')")
            store._conn.commit()
            before = tuple(store._conn.execute('SELECT * FROM authoring_calls').fetchone())
            self.assertFalse(store.unfinished_authoring_calls())
            with self.assertRaisesRegex(ContractError, 'RETIRED_AUTHORING_CONTRACT'):
                store.begin_authoring_call(run='new', agent='viewer_agent',wave='3.5',scope=None,target=None)
            self.assertEqual(tuple(store._conn.execute('SELECT * FROM authoring_calls').fetchone()),before)
            self.assertIsNone(mapping(store,1))

    def test_graph_only_legacy_records_do_not_block_new_consumers(self):
        store = ProjectedStore({'nodes':[{'cid':'vw_0001','fields':{'text':'Historical'}}],
                                'unfinished_authoring_calls':[{'agent':'viewer_agent','obsolete_metadata':True}]})
        self.assertIsNotNone(store.node('vw_0001'))
        self.assertEqual(store.nodes(), [])
        self.assertEqual(store.unfinished_authoring_calls(), [])
        with self.assertRaisesRegex(ValueError,'Unsupported'):
            ProjectedStore({'graph_contract':'storyatom.graph/unknown','nodes':[]})
