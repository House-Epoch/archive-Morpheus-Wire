import tempfile
import unittest
from pathlib import Path

from storyatom.store.db import Store


class StaleReviewTests(unittest.TestCase):
    def test_exact_review_preserves_authorship_and_other_scope(self):
        with tempfile.TemporaryDirectory() as root, Store(Path(root)/'store.db', 'story') as store:
            for scope in ('comic', 'feature-length'):
                store.write_node(cid='chr_0001', type='chr', wave='3',
                                 authored_by='chrono_agent', run='paid', scope=scope,
                                 fields={'line': 'Wan holds Mei\'s hand.'})
            store.flag_stale([('chr_0001', 'identity binding changed')], author='machine:repair', run='repair')
            before = store.node('chr_0001', scope='comic')
            store.review_stale(before, author='machine:review', run='review',
                               evidence='Dialogue identity corrected; event already names the canonical participant.')
            after = store.node('chr_0001', scope='comic')
            self.assertFalse(after.stale)
            for field in ('fields', 'body', 'version', 'run', 'authored_by', 'locked'):
                self.assertEqual(getattr(before, field), getattr(after, field))
            self.assertTrue(store.node('chr_0001', scope='feature-length').stale)
            self.assertEqual(store.patches_for('chr_0001')[-1].kind, 'stale_review')
            with self.assertRaises(ValueError):
                store.review_stale(before, author='machine:review', run='review', evidence='Replay')

    def test_content_change_and_empty_evidence_are_rejected(self):
        with tempfile.TemporaryDirectory() as root, Store(Path(root)/'store.db', 'story') as store:
            store.write_node(cid='chr_0001', type='chr', wave='3', authored_by='chrono_agent',
                             run='paid', fields={'line': 'original'})
            store.flag_stale([('chr_0001', 'changed')], author='machine:repair', run='repair')
            before = store.node('chr_0001')
            with self.assertRaises(ValueError):
                store.review_stale(before, author='machine:review', run='review', evidence=' ')
            store.patch_field('chr_0001', 'line', 'changed', author='machine:edit', run='edit')
            with self.assertRaises(ValueError):
                store.review_stale(before, author='machine:review', run='review', evidence='Old review')
            self.assertTrue(store.node('chr_0001').stale)
