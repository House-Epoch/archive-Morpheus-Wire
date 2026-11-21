"""Body declarations must reach downstream waves without same-wave leakage."""
from __future__ import annotations

from dataclasses import dataclass, field
import unittest
from unittest.mock import patch

from storyatom.context import registries


@dataclass
class FixtureNode:
    cid: str
    fields: dict = field(default_factory=dict)
    body: str = ''
    cid_history: list = field(default_factory=list)
    stale: bool = False
    stale_reason: str = ''


class FixtureStore:
    def edges_from(self, cid):
        return []


class BodyRegistryVisibilityTests(unittest.TestCase):
    def setUp(self):
        self.store = FixtureStore()
        self.nodes = {
            'cast_': [FixtureNode('cast_ren', {'name': 'Ren'})],
            'xtr_': [FixtureNode('xtr_porter', {'name': 'Porter', 'body': 'Blue coat'})],
            'crd_': [FixtureNode('crd_market', {'name': 'Market crowd'})],
        }
        self.reads = []

        def read(store, prefix, *, scope):
            self.assertIs(store, self.store)
            self.reads.append((prefix, scope))
            return self.nodes.get(prefix, [])

        self.query_patch = patch.object(registries, 'registry', side_effect=read)
        self.query_patch.start()
        self.addCleanup(self.query_patch.stop)

    def text(self, wave, scope='feature-length'):
        return '\n'.join(segment.text for segment in
                         registries.wave_registries(self.store, wave, scope=scope))

    def test_body_namespaces_are_in_the_entity_registry(self):
        self.assertIn('xtr_', registries.WAVE_2_PREFIXES)
        self.assertIn('crd_', registries.WAVE_2_PREFIXES)
        self.assertEqual(len(registries.WAVE_2_PREFIXES), len(set(registries.WAVE_2_PREFIXES)))

    def test_body_roster_reads_cast_but_not_its_own_writes(self):
        text = self.text('2.2')
        self.assertIn('cast_ren', text)
        self.assertNotIn('xtr_porter', text)
        self.assertNotIn('crd_market', text)
        self.assertNotIn(('xtr_', 'feature-length'), self.reads)

    def test_dialogue_reads_both_body_namespaces(self):
        text = self.text('2.5')
        self.assertIn('xtr_porter', text)
        self.assertIn('crd_market', text)
        self.assertIn('Blue coat', text)

    def test_all_remaining_semantic_waves_read_bodies_once(self):
        for wave in ('2.7', '3', '3.2', '3.4', '3.5'):
            with self.subTest(wave=wave):
                self.reads.clear()
                text = self.text(wave)
                self.assertIn('xtr_porter', text)
                self.assertIn('crd_market', text)
                self.assertEqual(self.reads.count(('xtr_', 'feature-length')), 1)
                self.assertEqual(self.reads.count(('crd_', 'feature-length')), 1)

    def test_earlier_waves_do_not_read_future_body_declarations(self):
        for wave in ('1', '2'):
            with self.subTest(wave=wave):
                text = self.text(wave)
                self.assertNotIn('xtr_porter', text)
                self.assertNotIn('crd_market', text)

    def test_scope_is_forwarded_without_substitution(self):
        self.text('3.5', scope='comic')
        self.assertIn(('xtr_', 'comic'), self.reads)
        self.assertTrue(all(scope == 'comic' for _, scope in self.reads))

    def test_frozen_registry_segments_remain_unchanged_after_new_writes(self):
        frozen = registries.wave_registries(self.store, '3.5', scope='feature-length')
        before = tuple(segment.text for segment in frozen)
        self.nodes['xtr_'].append(FixtureNode('xtr_guard', {'name': 'Guard'}))
        self.assertEqual(tuple(segment.text for segment in frozen), before)
        self.assertIn('xtr_guard', self.text('3.5'))
        self.assertNotIn('xtr_guard', '\n'.join(before))

    def test_later_standalone_consumers_still_receive_body_records(self):
        self.assertIn('xtr_porter', self.text('7'))
        self.assertIn('crd_market', self.text('10'))


if __name__ == '__main__':
    unittest.main()
