"""Viewer retirement must not remove canonical story or historical evidence."""
from pathlib import Path
import unittest

from storyatom.context.assembly import build
from storyatom.intake.grid import Grid
from storyatom.intake.normalize import reflow
from storyatom.policy import resolve_policy
from storyatom.store.db import Store
from storyatom.waves.spec import AGENTS, GLOBAL_SEMANTIC_AGENTS, agents_at, owner_of_namespace


class AudienceMigrationTests(unittest.TestCase):
    def test_retired_viewer_has_no_active_owner_or_dispatch(self):
        self.assertNotIn('viewer_agent', AGENTS)
        self.assertNotIn('viewer_agent', GLOBAL_SEMANTIC_AGENTS)
        self.assertNotIn('viewer_agent', [s.name for s in agents_at('3.5')])
        with self.assertRaises(KeyError):
            owner_of_namespace('vw_')
        self.assertFalse(any('vw_' in spec.load_bearing for spec in AGENTS.values()))

    def test_low_level_transport_cannot_execute_retired_ownership(self):
        import asyncio
        from dataclasses import replace
        from unittest.mock import AsyncMock
        from storyatom.agents.runner import call_agent
        from storyatom.context.assembly import Payload
        client = AsyncMock()
        with Store(Path(':memory:'), 'story') as store:
            retired = replace(AGENTS['arc_agent'], name='viewer_agent', namespaces=('vw_',))
            with self.assertRaisesRegex(ValueError, 'Retired graph ownership'):
                asyncio.run(call_agent(spec=retired, payload=Payload(system='', user='', segments=[], prefix_hash='', images=[]),
                                       client=client, store=store, run='new'))
            client.chat_json.assert_not_called()
            self.assertEqual(store.nodes(), [])

    def test_wave_four_reads_canonical_state_without_viewer_and_ignores_legacy_nodes(self):
        with Store(Path(':memory:'), 'story') as store:
            for prefix in ('syn_', 'chr_', 'nar_', 'ke_', 'arc_', 'spk_', 'dlgx_'):
                store.write_node(cid=prefix+'0001', type=prefix[:-1], wave='3',
                    authored_by='fixture', run='accepted', fields={'line': 'canonical-'+prefix})
            grid = Grid(rows=reflow('Ren hides the ledger.', 'source.txt'), files=['source.txt'])
            for role, scope in [('scene_agent', 'full-feature'), ('cuts_agent', 'trailer'), ('page_agent', 'comic')]:
                with self.subTest(role=role):
                    policy = resolve_policy('balanced', scope, project='story')
                    before = build(store=store, grid=grid, agent=AGENTS[role], policy=policy,
                                   role_prompt='Read the story.', output_mandate='Return JSON.')
                    self.assertIn('canonical-chr_', before.user)
                    self.assertNotIn('vw_', before.user)
                    store.write_node(cid='vw_0001', type='vw', wave='3.5',
                        authored_by='viewer_agent', run='historical', fields={'text': 'LEGACY_VIEWER_SECRET'})
                    after = build(store=store, grid=grid, agent=AGENTS[role], policy=policy,
                                  role_prompt='Read the story.', output_mandate='Return JSON.')
                    self.assertEqual(before.user, after.user)
                    self.assertIsNotNone(store.node('vw_0001'))
