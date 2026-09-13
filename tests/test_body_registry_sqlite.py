"""Full SQLite and context assembly replay of the Wave 2.2 handoff."""
import tempfile
import unittest
from pathlib import Path

from storyatom.context import assembly
from storyatom.intake.grid import Grid
from storyatom.intake.normalize import reflow
from storyatom.policy import resolve_policy
from storyatom.store.db import Store
from storyatom.waves.spec import AGENTS


class BodyRegistrySQLiteTests(unittest.TestCase):
    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory()
        self.addCleanup(self.scratch.cleanup)
        self.store = Store(Path(self.scratch.name) / 'store.db', 'bodies')
        self.addCleanup(self.store.close)
        self.grid = Grid(rows=reflow('The porter joined the crowd.', 'source.txt'), files=['source.txt'])
        self.policy = resolve_policy('balanced', 'feature-length', project='bodies', run='r1', frame_budget=8)
        for cid in ('xtr_porter', 'crd_market'):
            self.write(cid)

    def write(self, cid):
        self.store.write_node(cid=cid, type=cid.split('_')[0], wave='2.2',
            authored_by='body_roster_agent', run='r1', scope=None,
            fields={'description': 'Exact upstream body ' + cid})

    def build(self, name, registries=None):
        return assembly.build(store=self.store, grid=self.grid, agent=AGENTS[name],
            policy=self.policy, registries=registries)

    def test_actual_downstream_assemblers_receive_complete_bodies(self):
        for name in ('dialogue_agent', 'choreography_agent', 'chrono_agent', 'presence_agent'):
            with self.subTest(agent=name):
                text = self.build(name).user
                for cid in ('xtr_porter', 'crd_market'):
                    self.assertIn('Exact upstream body ' + cid, text)

    def test_body_agent_never_reads_its_own_wave(self):
        text = self.build('body_roster_agent').user
        self.assertNotIn('Exact upstream body xtr_porter', text)
        self.assertNotIn('Exact upstream body crd_market', text)

    def test_frozen_context_survives_sibling_write_and_database_reopen(self):
        frozen = assembly.registry_segments(self.store, '3.5', policy=self.policy)
        first = self.build('presence_agent', frozen)
        self.write('xtr_guard')
        second = self.build('presence_agent', frozen)
        self.assertEqual(first.user, second.user)
        self.assertEqual(first.prefix_hash, second.prefix_hash)
        self.assertNotIn('Exact upstream body xtr_guard', second.user)
        self.assertIn('Exact upstream body xtr_guard', self.build('presence_agent').user)
        # SQLite durability is vendor evidence, not a consumer cloud-recovery claim.
        other = Store(Path(self.scratch.name) / 'store.db', 'bodies')
        try:
            self.assertIsNotNone(other.node('xtr_guard'))
        finally:
            other.close()
