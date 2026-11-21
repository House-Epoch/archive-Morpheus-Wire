import test from 'node:test';
import assert from 'node:assert/strict';
import { fixture, users, PROJECT } from './helpers.js';
import { makeRepo } from './stack.js';
import { fetchHostAudio, inspectAudio, importAudio } from '../src/core/execution/host-audio-import.js';
import { verifyOutput } from '../src/core/execution/provider-output.js';
import { callNativeMedia, nativeMediaCatalog } from '../src/core/native-media.js';

const workspace_id = 'workspace_music', scopes = ['projects:read','projects:write','media:read','media:write'];
const file = { download_url: 'https://files.oaiusercontent.com/song.wav?private=secret', file_id: 'file_song', mime_type: 'audio/wav' };
const p = { project_id: PROJECT, workspace_id, file, idempotency_key: 'song-import-test' };
function wav() {
  const b = Buffer.alloc(44 + 16000); b.write('RIFF'); b.writeUInt32LE(b.length - 8, 4); b.write('WAVEfmt ', 8);
  b.writeUInt32LE(16, 16); b.writeUInt16LE(1, 20); b.writeUInt16LE(1, 22); b.writeUInt32LE(8000, 24);
  b.writeUInt32LE(16000, 28); b.writeUInt16LE(2, 32); b.writeUInt16LE(16, 34); b.write('data', 36); b.writeUInt32LE(16000, 40); return b;
}
test('host audio validates origin, bytes, declared type and real decoded duration', async () => {
  const bytes = wav(), options = { lookup: async () => [{ address: '8.8.8.8', family: 4 }],
    downloadImpl: async (_v, limits) => { assert.ok(limits.maxBytes <= 52428800); return { bytes, contentType: 'audio/wav' }; } };
  const actual = await fetchHostAudio(file, options);
  assert.equal(actual.duration_ms, 1000); assert.equal(actual.mime, 'audio/wav');
  assert.equal(actual.sha256, verifyOutput(bytes, 'audio/wav').sha256);
  await assert.rejects(fetchHostAudio({ ...file, download_url: 'https://attacker.example/song.wav' }, options), /origin_not_allowed/);
  await assert.rejects(fetchHostAudio(file, { ...options, lookup: async () => [{ address: '127.0.0.1', family: 4 }] }), /download_failed/);
  await assert.rejects(fetchHostAudio({ ...file, mime_type: 'audio/mpeg' }, options), /type_mismatch/);
  await assert.rejects(inspectAudio(Buffer.from('ID3garbage'), 'audio/mpeg'), /invalid_audio/);
});
test('native audio import is private, idempotent, recoverable and never invents tempo', async t => {
  const db = await fixture(); t.after(() => db.close()); const repo = makeRepo(db), bytes = wav();
  let downloads = 0;
  const ctx = { repo, owner: users[0], storyAtom: { requiredMedia: async (owner, project, ws) => {
    assert.equal(owner, users[0]); assert.equal(project, PROJECT); assert.equal(ws, workspace_id);
  }, linkMedia: async () => ({ delivered: true, held: false }) },
  fetchHostAudio: async () => { downloads++; return { bytes, ...verifyOutput(bytes, 'audio/wav'), duration_ms: 1000 }; } };
  const denied = { ...ctx, storyAtom: { requiredMedia: async () => { throw Error('not_found'); } } };
  await assert.rejects(importAudio(denied, p), /not_found/); assert.equal(downloads, 0);
  const catalog = nativeMediaCatalog(scopes).tools;
  assert.deepEqual(catalog.find(t => t.name === 'import_audio')._meta['openai/fileParams'], ['file']);
  await assert.rejects(callNativeMedia(ctx, { owner: users[0], scopes: ['projects:read'] }, 'import_audio', p), /invalid_scope/);
  const one = await callNativeMedia(ctx, { owner: users[0], scopes }, 'import_audio', p);
  const two = await importAudio(ctx, { ...p, file: { ...file, download_url: file.download_url + '&renewed=1' } });
  assert.equal(one.data.media_id, two.data.media_id); assert.equal(one.data.paid, false); assert.equal(one.data.linked, false);
  assert.equal(one.data.duration_sec, 1);
  const rows = (await db.query('select metadata from public.mwcp_media')).rows;
  assert.equal(rows.length, 1); assert.ok(!JSON.stringify(rows).includes('private=secret'));
  await assert.rejects(repo.media(users[1], 'media_capability', { project_id: PROJECT, media_id: one.data.media_id }), /not_found/);
  const args = one.data.next_action.arguments;
  const a1 = await callNativeMedia(ctx, { owner: users[0], scopes }, 'set_master_audio', args);
  assert.equal(a1.data.timing_status, 'tempo_required');
  const saved = await callNativeMedia(ctx, { owner: users[0], scopes }, 'get_workspace_audio', { project_id: PROJECT, workspace_id });
  assert.equal(saved.data.a1.bpm, null); assert.equal(saved.data.a1.beats_per_bar, null); assert.deepEqual(saved.data.a1.blocks, []);
  await assert.rejects(callNativeMedia(ctx, { owner: users[0], scopes }, 'set_master_audio', { ...args, bpm: 120 }));
  const changed = { ...ctx, fetchHostAudio: async () => { const altered = Buffer.from(bytes); altered[100] = 3; return { bytes: altered, ...verifyOutput(altered, 'audio/wav'), duration_ms: 1000 }; } };
  await assert.rejects(importAudio(changed, p), /idempotency_conflict/);
  let failStore = true;
  const retry = { ...ctx, repo: { ...repo, store: async (...args) => { if (failStore) { failStore = false; throw Error('storage_offline'); } return repo.store(...args); } } };
  await assert.rejects(importAudio(retry, { ...p, idempotency_key: 'retry-audio-file' }), /storage_offline/);
  assert.equal((await importAudio(retry, { ...p, idempotency_key: 'retry-audio-file' })).data.status, 'ready');
});
