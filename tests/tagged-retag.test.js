import test from 'node:test';
import assert from 'node:assert/strict';
import { fixture, media, readyMedia, users, PROJECT } from './helpers.js';

// v21: the tagged copy row records the tag it carries after it is replaced in place (EJ Q4: paired with its clean original).
test('derive_retag updates the one tagged row of a clean original; another person or a clean row is not found', async t => {
  const db = await fixture(); t.after(() => db.close());
  const clean = await readyMedia(db, { key: 'reserve-retag-clean' });
  const slot = await media(db, 'derive_reserve', { project_id: PROJECT, clean_media_id: clean.media_id, size: 10, metadata: { kind: 'morpheus.tagged_copy/v1', tag_key: 'k1', label: 'JULIE' } });
  await db.query("insert into storage.objects(bucket_id,name,metadata) values('mwcp-media',$1,$2::jsonb)", [slot.object_path, JSON.stringify({ size: 10, mimetype: 'image/png' })]);
  await media(db, 'derive_finalize', { project_id: PROJECT, media_id: slot.media_id, sha256: 'a'.repeat(64) });
  const retag = p => media(db, 'derive_retag', { project_id: PROJECT, media_id: slot.media_id, sha256: 'b'.repeat(64), size: 12, metadata: { kind: 'morpheus.tagged_copy/v1', tag_key: 'k2', label: 'JULES' }, ...p });
  const row = await retag();
  assert.deepEqual([row.media_id, row.metadata.tag_key, row.metadata.label], [slot.media_id, 'k2', 'JULES']);
  const capability = await media(db, 'media_capability', { project_id: PROJECT, media_id: clean.media_id });
  assert.equal(capability.tagged.metadata.tag_key, 'k2', 'the clean original now reads its copy under the new tag');
  await assert.rejects(media(db, 'derive_retag', { project_id: PROJECT, media_id: slot.media_id, sha256: 'b'.repeat(64), size: 12, metadata: {} }, users[1]), /not_found/);
  await assert.rejects(retag({ media_id: clean.media_id }), /not_found/);
  await assert.rejects(retag({ sha256: 'nope' }), /invalid_request/);
});
