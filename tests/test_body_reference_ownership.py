"""Invalid actor IDs stop at their writer, before paid downstream work."""
from storyatom.waves.runner import AuthoringWaveFailed
from storyatom.waves.spec import AGENTS
from test_wave_runner import RunnerTestCase, answer


class TestBodyReferenceOwnership(RunnerTestCase):
    def test_carried_prop_must_be_declared_before_state_write(self):
        from storyatom.agents.runner import _body_reference_problems
        spec = AGENTS['states_agent']
        problems = _body_reference_problems(spec, {'carried':['prop_fan']}, store=self.store, scope='feature-length')
        self.assertIn('carried[0]', problems[0])
        self.store.write_node(cid='prop_fan', type='prop', wave='2', authored_by='prop_agent',
                              run='run1', fields={'name':'folded fan'})
        self.assertEqual(_body_reference_problems(spec, {'carried':['prop_fan']},
                         store=self.store, scope='feature-length'), [])
        self.assertEqual(_body_reference_problems(spec, {'carried':[]},
                         store=self.store, scope='feature-length'), [])

    def setUp(self):
        super().setUp()
        self.seed_cast('mei')
        self.store.write_node(cid='xtr_sister_wan', type='xtr', wave='2.2',
                              authored_by='body_roster_agent', run='run1',
                              fields={'label': 'Sister Wan', 'appearance': 'Grey silk robe'})
        self.store.write_node(cid='crd_watch', type='crd', wave='2.2',
                              authored_by='body_roster_agent', run='run1',
                              fields={'label': 'Watch'})

    def test_false_cast_prefix_is_not_written_or_promoted(self):
        raw = answer([{'cid': 'dlg_0001', 'speaker': 'cast_sister_wan',
                       'addressee': ['cast_mei'], 'line': 'Come with me.'}])
        runner = self.runner(lambda n, user: raw)
        with self.assertRaisesRegex(AuthoringWaveFailed, 'authoring_incomplete'):
            self.run_async(runner.run(['2.5', '3']))
        self.assertIsNone(self.store.node('dlg_0001'))
        self.assertIsNone(self.store.node('cast_sister_wan'))
        self.assertIsNotNone(self.store.node('xtr_sister_wan'))
        self.assertEqual(self.client.attempts, 1)
        self.assertIn('cast_sister_wan', self.store.unfinished_authoring_calls()[0]['blocking_problems'][0])
        self.assertEqual(next(self.tmp.rglob('*.output.json')).read_text(encoding='utf-8'), raw)

    def test_actual_extra_and_crowd_ids_are_accepted_and_present_near_ask(self):
        def respond(n, user):
            self.assertIn('## EXACT BODY IDENTITIES', user)
            self.assertIn('xtr_sister_wan', user)
            self.assertIn('Grey silk robe', user)
            self.assertIn('crd_watch', user)
            return answer([{'cid': 'dlg_0001', 'speaker': 'xtr_sister_wan',
                            'addressee': ['crd_watch'], 'line': 'Come with me.'}])
        runner = self.runner(respond)
        report = self.run_async(runner.run_agent(AGENTS['dialogue_agent']))
        self.assertEqual(report.calls[0].blocking_problems, [])
        self.assertEqual(self.store.node('dlg_0001').fields['speaker'], 'xtr_sister_wan')

    def test_faction_member_must_resolve_without_rewriting_it(self):
        runner = self.runner(lambda n, user: answer([{
            'cid': 'fac_pavilion', 'members': [{'id': 'cast_sister_wan', 'rank': 'elder'}],
        }]))
        report = self.run_async(runner.run_agent(AGENTS['faction_agent']))
        self.assertIn('undeclared reference cast_sister_wan', report.calls[0].blocking_problems[0])
        self.assertIsNone(self.store.node('fac_pavilion'))

    def test_faction_has_all_contract_identity_registries(self):
        self.assertTrue({'cast_', 'xtr_', 'crd_', 'loc_'} <= set(AGENTS['faction_agent'].load_bearing))
        self.assertIn('crd_', AGENTS['dialogue_agent'].load_bearing)
        def respond(n, user):
            self.assertIn('## EXACT BODY IDENTITIES', user)
            self.assertIn('xtr_sister_wan', user)
            return answer([{'cid': 'fac_pavilion', 'members': [{'id': 'xtr_sister_wan', 'rank': 'elder'}]}])
        report = self.run_async(self.runner(respond).run_agent(AGENTS['faction_agent']))
        self.assertEqual(report.calls[0].blocking_problems, [])

    def test_unnamed_narration_keeps_its_gap_without_fabricating_a_body(self):
        raw = answer([{'cid': 'dlg_0001', 'speaker_gap': {'expression': 'a voice', 'first_seen': 'r0001'},
                       'addressee': [], 'line': 'A voice called.', 'mode': 'narration'}])
        report = self.run_async(self.runner(lambda n, user: raw).run_agent(AGENTS['dialogue_agent']))
        self.assertEqual(report.calls[0].blocking_problems, [])
        self.assertNotIn('speaker', self.store.node('dlg_0001').fields)
