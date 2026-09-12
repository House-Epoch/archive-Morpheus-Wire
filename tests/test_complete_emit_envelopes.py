"""Complete envelopes and compact chronology preserve paid evidence and graph meaning."""
import json
from storyatom.agents.roles import output_mandate, example_document
from storyatom.agents.runner import _has_more
from storyatom.waves.spec import AGENTS
from tests.test_wave_runner import RunnerTestCase

class CompleteEnvelopeTests(RunnerTestCase):
    def test_all_worked_answers_and_generated_envelopes_omit_flag(self):
        for name,spec in AGENTS.items():
            with self.subTest(agent=name):
                example=json.loads(example_document(name))
                self.assertNotIn('has_more',example)
                self.assertNotIn('"has_more":',output_mandate(name))
                problems=[]
                self.assertFalse(_has_more(spec,example,problems))
                self.assertEqual(problems,[])

    def test_any_flag_rejects_before_graph_write_and_preserves_paid_bytes(self):
        for value in [False,True,None,'false',0]:
            with self.subTest(value=value):
                text=json.dumps({'nodes':[{'cid':'chr_0001','dialogue':[]}],'edges':[],'has_more':value})
                runner=self.runner(lambda n,user:text)
                result=self.run_async(runner.run_agent(AGENTS['chrono_agent']))
                self.assertTrue(result.calls[0].blocking_problems)
                self.assertIsNone(self.store.node('chr_0001',scope=self.policy.scope.name))
                row=self.store._conn.execute('select response_text from authoring_calls order by sequence desc limit 1').fetchone()
                self.assertEqual(row[0],text)
                # Each subcase is its own isolated paid attempt budget.
                self.store._conn.execute('delete from authoring_calls')
                self.store._conn.commit()

    def test_presence_missing_dependency_blocks_without_completion_flag(self):
        text=json.dumps({'patches':[],'missing_upstream':['A source-established porter has no body identity.']})
        runner=self.runner(lambda n,user:text)
        result=self.run_async(runner.run_agent(AGENTS['presence_agent']))
        self.assertTrue(any('missing_upstream' in p for p in result.calls[0].blocking_problems))
        self.assertFalse(result.calls[0].has_more)

    def test_compact_chrono_materializes_edges_without_changing_paid_response(self):
        self.seed_cast('ren')
        self.store.write_node(cid='spk_dlg_0001_0001',type='speech_tag',wave='2.5',authored_by='speech_tags',run='seed',fields={'parent':'dlg_0001','speaker':'cast_ren','text':'Wait.'})
        text=json.dumps({'nodes':[{'cid':'lane_1','name':'present','relation':'present'},{'cid':'chr_0001','lane':'lane_1','lane_seq':1,'line':'cast_ren waits','participants':['cast_ren'],'dialogue':['spk_dlg_0001_0001']}],'edges':[]})
        runner=self.runner(lambda n,user:text)
        result=self.run_async(runner.run_agent(AGENTS['chrono_agent']))
        self.assertFalse(result.calls[0].blocking_problems,result.calls[0].blocking_problems)
        node=self.store.node('chr_0001',scope=self.policy.scope.name)
        self.assertNotIn('grain',node.fields)
        self.assertEqual(node.scope,self.policy.scope.name)
        self.assertEqual({(e.to_cid,e.type) for e in self.store.edges_from('chr_0001')},{('cast_ren','participates_in'),('spk_dlg_0001_0001','delivers')})
        row=self.store._conn.execute('select response_text from authoring_calls order by sequence desc limit 1').fetchone()
        self.assertEqual(row[0],text)


    def test_capacity_block_precedes_provider_and_submission_receipt(self):
        for i in range(500):
            self.store.write_node(cid=f'spk_dlg_{i:04d}_0001',type='speech_tag',wave='2.5',authored_by='speech_tags',run='seed',fields={'parent':f'dlg_{i:04d}','text':'Wait.'})
        runner=self.runner(lambda n,user:self.fail('Capacity block purchased a request'))
        from storyatom.contracts import ContractError
        with self.assertRaises(ContractError) as caught:
            self.run_async(runner.run_agent(AGENTS['chrono_agent']))
        self.assertIn('CHRONO_OUTPUT_CAPACITY',str(caught.exception))
        self.assertEqual(self.client.attempts,0)
        self.assertEqual(self.store._conn.execute('select count(*) from authoring_calls').fetchone()[0],0)

    def test_reconciliation_retires_old_children_without_reauthoring_dialogue(self):
        from storyatom.package.speech_tags import assemble_speech_tags
        from storyatom.waves.receipt import accepted_semantic_artifact
        for cid,line in [('dlg_0001',' '.join('word'+str(i) for i in range(20))),('dlg_0002','Wait here.')]:
            self.store.write_node(cid=cid,type='dlg',wave='2.5',authored_by='dialogue_agent',run='paid-old',fields={'line':line,'speaker':'cast_ren','mode':'quoted'})
        assemble_speech_tags(self.store,run='old')
        for cid,mode in [('dlg_0001','quoted'),('dlg_0002','indirect')]:
            self.store.write_node(cid=cid,type='dlg',wave='2.5',authored_by='dialogue_agent',run='paid-current',fields={'line':'Wait here.','speaker':'cast_ren','mode':mode})
        fingerprint=accepted_semantic_artifact(self.store,AGENTS['dialogue_agent'],None)
        result=assemble_speech_tags(self.store,run='reconcile')
        self.assertEqual(set(result['nodes_retired']),{'spk_dlg_0001_0002','spk_dlg_0002_0001'})
        self.assertEqual([n.cid for n in self.store.nodes(prefix='spk_')],['spk_dlg_0001_0001'])
        self.assertEqual(fingerprint,accepted_semantic_artifact(self.store,AGENTS['dialogue_agent'],None))
        self.assertEqual(self.store._conn.execute("select count(*) from nodes where cid='spk_dlg_0002_0001' and is_current=0").fetchone()[0],1)
        again=assemble_speech_tags(self.store,run='replacement-worker')
        self.assertEqual(again['nodes_written'],0)
        self.assertEqual(again['nodes_retired'],[])
