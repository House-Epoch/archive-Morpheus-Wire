import test from 'node:test';
import assert from 'node:assert/strict';
import { execFile } from 'node:child_process';
import { promisify } from 'node:util';
import { mkdtemp, readFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fixture, users, PROJECT } from './helpers.js';
import { makeRepo } from './stack.js';
import { callNativeMedia, nativeMediaCatalog } from '../src/core/native-media.js';
import { ffmpegRunner, mp4Info } from '../src/core/compose/assembly.js';
import { startAssembly, readAssembly } from '../src/core/compose/jobs.js';
const exec = promisify(execFile), workspace_id = 'workspace_music';
const scopes = ['projects:read','projects:write','media:read','media:write'];
const scope = { project_id: PROJECT, workspace_id, idempotency_key: 'render-music-one' };
const wait = ms => new Promise(r => setTimeout(r, ms));
async function finished(ctx, p = scope) {
  for (let i = 0; i < 200; i++) { const r = await readAssembly(ctx, p); if (r.data.state !== 'running') return r; await wait(20); }
  assert.fail('assembly never reached a terminal receipt');
}
test('real native render has a durable receipt, frozen audio, safe replay and downloadable MP4', async t => {
  const db = await fixture(); t.after(() => db.close()); const repo = makeRepo(db);
  const dir = await mkdtemp(join(tmpdir(), 'mw-real-cut-')); t.after(() => rm(dir, { recursive: true, force: true }));
  const clipPath = join(dir, 'clip.mp4'), songPath = join(dir, 'song.wav');
  await exec('ffmpeg', ['-v','error','-f','lavfi','-i','color=c=orange:s=128x72:r=24','-t','0.5','-c:v','libx264','-pix_fmt','yuv420p','-y',clipPath]);
  await exec('ffmpeg', ['-v','error','-f','lavfi','-i','sine=frequency=440:sample_rate=48000','-t','1','-y',songPath]);
  let n = 0;
  const put = async (path, mime_type) => { const b = await readFile(path), key = 'fixture-put-' + ++n;
    const m = await repo.media(users[0], 'reserve_media_upload', { project_id: PROJECT, filename: path.split(/[\\/]/).at(-1), mime_type, size: b.length, idempotency_key: key });
    await repo.store(m.object_path,b,mime_type); await repo.media(users[0], 'finalize_media_upload', { project_id: PROJECT, media_id: m.media_id, idempotency_key: key+'-done' }); return m.media_id; };
  const clip = await put(clipPath,'video/mp4'), song = await put(songPath,'audio/wav');
  let runs = 0, release;
  const paused = new Promise(r => { release = r; });
  const run = ffmpegRunner({});
  const ctx = { repo, owner: users[0], storyAtom: { requiredMedia: async () => ({}), linkMedia: async () => ({ held: false }), raiseFlag: async () => ({}) },
    runFfmpeg: async (...args) => { if (!args[0].includes('-frames:v')) runs++; await paused; return run(...args); } }; // the inline poster-frame cut is not a render
  await callNativeMedia(ctx, { owner: users[0], scopes }, 'set_master_audio', { ...scope, media_id: song, duration_sec: 1 });
  const request = { ...scope, clips: [clip,clip] };
  const [first, concurrent] = await Promise.all([
    callNativeMedia(ctx, { owner: users[0], scopes }, 'start_assembly', request), startAssembly(ctx, request)]);
  assert.equal(concurrent.data.state, 'running');
  assert.equal(first.data.state,'running'); assert.equal(first.data.next_action.tool,'read_assembly');
  assert.ok(!JSON.stringify(first).includes('lease_token'));
  const again = await startAssembly(ctx, request); assert.equal(again.data.state,'running');
  await assert.rejects(startAssembly(ctx, { ...request, clips: [clip] }), /idempotency_conflict/);
  await repo.media(users[0], 'clip_mute_set', { project_id: PROJECT, workspace_id, muted: [clip], idempotency_key: 'edit-after-render-start' });
  release();
  const ready = await finished(ctx); assert.equal(ready.data.state,'ready'); assert.equal(runs,1);
  assert.equal(ready.data.a1,song); assert.ok(ready.data.clips.every(c => !c.muted), 'A1/mute snapshot is frozen');
  const capability = await repo.media(users[0], 'media_capability', { project_id: PROJECT, media_id: ready.data.media_id });
  assert.equal(capability.status,'ready');
  const info = mp4Info(await repo.download(capability.object_path)); assert.equal(info.has_audio,true); assert.ok(info.duration_s >= 0.9);
  const delivered = await callNativeMedia(ctx, { owner: users[0], scopes }, 'get_media_delivery', { project_id: PROJECT, media_id: ready.data.media_id });
  assert.ok(delivered.data.url); assert.equal(delivered.data.mime_type,'video/mp4');
  assert.equal((await startAssembly(ctx,request)).data.media_id,ready.data.media_id); assert.equal(runs,1);
  assert.equal((await repo.assembly(users[1], 'read',scope)).state,'not_found');
  const flags = (await db.query("select relrowsecurity,has_table_privilege('anon','public.mwcp_assemblies','SELECT') anon_read,has_function_privilege('authenticated','public.mwcp_assembly_gateway(text,text,jsonb)','EXECUTE') auth_rpc from pg_class where relname='mwcp_assemblies'")).rows[0];
  assert.deepEqual(flags,{relrowsecurity:true,anon_read:false,auth_rpc:false});
  const catalog = nativeMediaCatalog(scopes).tools.map(t=>t.name);
  assert.ok(catalog.includes('start_assembly') && catalog.includes('read_assembly'));
  assert.ok(!catalog.includes('assemble_workspace'), 'long synchronous legacy handler stays out of Chat');
  // A renderer failure is a saved failure, not a completed cut or lost host session.
  const broken = { ...ctx, runFfmpeg: async () => { throw Error('assembly_unavailable'); } };
  const failureScope = { ...scope, idempotency_key: 'failed-render-key' };
  await startAssembly(broken,{ ...failureScope, clips:[clip] });
  const failed = await finished(broken,failureScope); assert.equal(failed.data.state,'failed'); assert.equal(failed.data.error_code,'assembly_unavailable');
  assert.equal(failed.data.next_action.tool,'start_assembly');
  await startAssembly(ctx,failed.data.next_action.arguments);
  assert.equal((await finished(ctx,failureScope)).data.state,'ready');
});
test('database lease prevents duplicate claims, detects interrupted renders and rejects stale completion', async t => {
  const db = await fixture(); t.after(() => db.close()); const repo = makeRepo(db);
  const request = { arguments: { ...scope, clips: ['media_'+'a'.repeat(32)], voiceovers: [], frame:'16:9' }, audio: { a1:null,muted:[] } };
  const p = { ...scope, request, request_hash:'a'.repeat(64) };
  const a = await repo.assembly(users[0],'claim',p), b = await repo.assembly(users[0],'claim',p);
  assert.equal(a.claimed,true); assert.equal(b.claimed,false); assert.equal(a.lease_token,b.lease_token);
  await assert.rejects(repo.assembly(users[0],'claim',{ ...p, request_hash:'b'.repeat(64) }),/idempotency_conflict/);
  await db.query("update public.mwcp_assemblies set lease_until=now()-interval '1 second'");
  assert.equal((await repo.assembly(users[0],'read',scope)).interrupted,true);
  const c = await repo.assembly(users[0],'claim',p); assert.equal(c.claimed,true); assert.notEqual(c.lease_token,a.lease_token);
  await assert.rejects(repo.assembly(users[0],'complete',{ ...scope,lease_token:a.lease_token,result:{} }),/assembly_lease_lost/);
  assert.equal((await repo.assembly(users[0],'read',scope)).state,'running');
});
