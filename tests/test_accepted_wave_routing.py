"""Current wave boundary integration through the real parser and Store."""
import json
from storyatom.intake.grid import Grid
from storyatom.intake.normalize import reflow
from storyatom.waves.spec import AGENTS, agents_for
from tests.test_wave_runner import RunnerTestCase, answer


class AcceptedWaveRoutingTests(RunnerTestCase):
    def test_all_outline_waves_read_accepted_store_without_viewer(self):
        self.grid = Grid(rows=reflow('The empty harbour falls silent.', 'source.txt'), files=['source.txt'])
        expected = {}
        seen = []
        def respond(number, user):
            name = next(name for name in AGENTS if user.startswith('# '+name+'\n') or '\n# '+name+'\n' in user)
            seen.append(name)
            for cid, text in expected.items():
                spec = AGENTS[name]
                if any(cid.startswith(p) for p in spec.load_bearing):
                    self.assertIn(text, user)
            self.assertNotIn('vw_', user)
            if name == 'presence_agent':
                return json.dumps({'patches': []})
            if name == 'dialogue_agent':
                return answer(coverage={'last_row_examined': len(self.grid.rows), 'source_last_row': len(self.grid.rows), 'silent': []})
            nodes = {'synopsis_agent': [{'cid': 'syn_main', 'body': 'Accepted synopsis prose'}],
                     'chrono_agent': [{'cid': 'chr_0001', 'body': 'Accepted chronological event'}]}.get(name, [])
            return answer(nodes)
        runner = self.runner(respond)
        waves = ('1','2','2.2','2.5','2.7','3','3.2','3.4','3.5','4')
        for wave in waves:
            report = self.run_async(runner.run_wave(wave))
            self.assertFalse(report.all_problems, (wave, report.all_problems))
            self.assertEqual(report.accepted_snapshot['wave'],wave)
            persisted = self.store._conn.execute('SELECT snapshot FROM wave_snapshots ORDER BY sequence DESC LIMIT 1').fetchone()
            self.assertEqual(json.loads(persisted['snapshot']),report.accepted_snapshot)
            self.assertNotIn('viewer_agent',report.accepted_snapshot['artifacts'])
            for node in self.store.nodes():
                if node.body:
                    expected[node.cid] = node.body
            self.assertFalse(self.store.unfinished_authoring_calls())
        self.assertEqual(sorted(seen), sorted(s.name for w in waves for s in agents_for(w, self.policy)))
        self.assertEqual(len(seen), len(set(seen)))
        self.assertEqual(self.store.nodes(prefix='vw_'), [])
