import json
import tempfile
import unittest
from pathlib import Path

from storyatom.store.db import Store, LockedFieldError


class SourceAuthorityRetirement(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store.open(Path(self.tmp.name), 'source-proof')
        self.addCleanup(self.store.close)
        self.fields = {'line': 'Keep the orchid.', 'mode': 'quoted', 'extent': [12, 12]}
        self.store.write_node(cid='dlg_copy', type='dlg', wave='2.5', authored_by='dialogue_agent',
                              run='paid-original', fields=self.fields)
        self.proof = {'format': 'storyatom.source_alias_retirement/v1', 'cid': 'dlg_copy',
                      'reason': 'duplicate_source_alias', 'canonical_source_sha256': 'a' * 64}

    def retire(self, fields=None):
        self.store.retire_source_dialogue('dlg_copy', expected_fields=fields or self.fields,
                                          authority_proof=self.proof, run='reviewed-source-repair')

    def test_retirement_preserves_history_and_does_not_create_paid_receipt(self):
        before = self.store._conn.execute('select count(*) from authoring_calls').fetchone()[0]
        self.retire()
        self.assertIsNone(self.store.node('dlg_copy'))
        row = self.store._conn.execute("select fields,is_current from nodes where cid='dlg_copy'").fetchone()
        self.assertEqual(json.loads(row['fields']), self.fields)
        self.assertEqual(row['is_current'], 0)
        self.assertEqual(self.store._conn.execute('select count(*) from authoring_calls').fetchone()[0], before)
        self.assertEqual(len([p for p in self.store.patches_for('dlg_copy') if p.author == 'store:source_authority']), 2)

    def test_locked_record_cannot_be_retired(self):
        self.store.lock('dlg_copy', 'line', author='human:owner', run='owner-edit')
        with self.assertRaises(LockedFieldError): self.retire()
        self.assertIsNotNone(self.store.node('dlg_copy'))

    def test_stale_proposal_cannot_retire_changed_semantics(self):
        self.store.patch_field('dlg_copy', 'line', 'A newer owner edit.', author='human:owner', run='newer')
        with self.assertRaisesRegex(ValueError, 'reviewed current record'): self.retire()
        self.assertEqual(self.store.node('dlg_copy').fields['line'], 'A newer owner edit.')

    def test_authority_proof_is_required(self):
        self.proof['canonical_source_sha256'] = ''
        with self.assertRaisesRegex(ValueError, 'authority proof'): self.retire()
        self.assertIsNotNone(self.store.node('dlg_copy'))


if __name__ == '__main__': unittest.main()
