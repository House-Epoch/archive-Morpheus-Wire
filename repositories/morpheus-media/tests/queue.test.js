import test from 'node:test';
import assert from 'node:assert/strict';
import { randomBytes } from 'node:crypto';
import sharp from 'sharp';
import { users, PROJECT } from './helpers.js';
import { stack } from './stack.js';
import { fakeStoryAtom } from './fake-story-atom.js';
import { higgsfield } from './fake-higgsfield.js';
import { sealer } from '../src/core/providers.js';
import { storyAtom } from '../src/core/story-atom.js';
import { verifyOutput } from '../src/core/execution/provider-output.js';
import { EXTEND_PREFIX, STILL_MISSING, compareDialogue, extensionPrompt, words } from '../src/core/execution/dialogue.js';

const WS = 'workspace_trailer';
const mp4 = () => { const b = Buffer.alloc(64); b.write('\0\0\0\x18ftypisom', 0, 'latin1'); return b; };
const PNG = await sharp({ create: { width: 640, height: 360, channels: 3, background: '#335577' } }).png().toBuffer();
const png = () => PNG;
const jobOf = r => { assert.equal(r.isError, undefined, r.content?.[0]?.text); return r._meta['mw/execution']; };

// Everything wired: a fake Story Atom (with a controllable clock), a fake Higgsfield, Whisper and FFmpeg stand-ins.
async function wired(t, { transcripts = [] } = {}) {
  const sa = await fakeStoryAtom(); t.after(sa.close);
  const remote = await higgsfield(); t.after(remote.close);
  const clock = { now: Date.parse('2026-10-19T12:00:00Z') };
  const heard = [...transcripts], trimmed = [];
  const tokenKey = randomBytes(32).toString('base64');
  const s = await stack({
    env: { SA_INTERNAL_URL: sa.url, SERVICE_TOKEN: sa.token, PROVIDER_TOKEN_KEY: tokenKey, PROVIDER_DISPATCH_ENABLED: 'true', AUTO_CLIP_EXTENSION: 'true' },
    discover: async () => ({ resource: remote.url }),
    fetchOutput: async (provider, url, o) => { const bytes = o.expectedKind === 'video' ? mp4() : png(); return { bytes, ...verifyOutput(bytes, null, o.expectedKind), source_host: new URL(url).hostname }; },
    storyAtom: repo => storyAtom({ url: sa.url, serviceToken: sa.token, repo, now: () => clock.now }),
    transcribe: async () => { if (!heard.length) throw Object.assign(Error('transcription_unavailable'), { status: 503 }); return heard.shift(); },
    trimTail: async (bytes, seconds) => { trimmed.push(seconds); return mp4(); },
    // A clip needs its storyboard approved (storyboard-prepare-gate.test.js). These tests are about the Whisper check after a
    // clip, so the board read answers approved; the approval store is not in this test database.
    waveFor: wave => async (owner, action, p) => (action === 'storyboard_read' ? { board: p.board, approved: true } : wave(owner, action, p)),
  });
  t.after(s.close);
  sa.state.tokens.set(s.token, { user_id: users[0] });
  await s.db.query("select public.mwcp_provider('conn_put',$1::jsonb)", [JSON.stringify({ owner: users[0], provider: 'higgsfield', authorization_server: 'https://auth.test', client_id: 'test', access_enc: sealer(tokenKey).seal('provider-test-secret'), scope: 'images' })]);
  const approve = async job => {
    const r = await fetch(s.url + '/internal/approve', { method: 'POST', headers: { 'content-type': 'application/json', authorization: 'Bearer ' + sa.token, 'x-user-id': users[0] },
      body: JSON.stringify(sa.press(users[0], 'approve', { project_id: PROJECT, workspace_id: job.workspace_id, job_id: job.job_id, manifest_hash: job.manifest_hash, expected_version: job.version })) });
    assert.equal(r.status, 200); return r.json();
  };
  const read = async id => s.repo.execution(users[0], 'read', { project_id: PROJECT, job_id: id });
  return { sa, remote, s, clock, approve, read, trimmed, queue: s.app.locals.queue };
}
const image = (key, node) => ({ project_id: PROJECT, workspace_id: WS, provider: 'higgsfield', route: 'person_age', tool: 'generate_image', prompt: 'Character turnaround sheet of ' + node,
  arguments: { params: { model: 'nano_banana_2_1' } }, association: { role: 'reference', node, slot: 'cast_turnaround', workspace_id: WS }, output_key: WS + ':' + node + '_cast_turnaround', idempotency_key: key });

test('dialogue comparison: word for word, in order, struck time points, the first missing one and the extension prompt', () => {
  assert.deepEqual(words('Where were you? — I\'m “here”, at 9!'), ['where', 'were', 'you', "i'm", 'here', 'at', '9']);
  const tps = [{ time_point: 'time_point_0001', lines: ['Where were you?'] }, { time_point: 'time_point_0002', lines: [] },
    { time_point: 'time_point_0003', lines: ['At the station.', 'Waiting.'] }, { time_point: 'time_point_0004', lines: ['For whom?'] }];
  assert.deepEqual(compareDialogue('uh where were you, um, at the station waiting for whom', tps).complete, true);
  const cut = compareDialogue('Where were you? At the station', tps);
  assert.deepEqual([cut.complete, cut.struck, cut.first_missing, cut.missing], [false, ['time_point_0001', 'time_point_0002'], 'time_point_0003', ['time_point_0003', 'time_point_0004']]);
  assert.deepEqual(cut.remaining.map(r => r.time_point), ['time_point_0003', 'time_point_0004']);
  // Out of order is not present: the later line was heard only before the earlier one.
  assert.equal(compareDialogue('at the station waiting where were you for whom', tps).first_missing, 'time_point_0003');
  assert.equal(extensionPrompt(cut.remaining, 'JULIE: red coat'), 'Finish scene dialogue. At the station. Waiting. For whom? JULIE: red coat');
  assert.ok(extensionPrompt([], '').startsWith(EXTEND_PREFIX));
});

test('queue: Story Atom down → running jobs finish and are held, nothing new starts, a flag after a minute; back → delivered and resumed', async t => {
  const { sa, remote, s, clock, approve, read, queue } = await wired(t);
  const running = jobOf(await s.call('prepare_provider_job', image('queue-run-0001', 'character_julie')));
  await approve(running);
  assert.equal((await queue.tick()).started, 1);
  assert.equal((await read(running.job_id)).state, 'response_received');
  const waiting = jobOf(await s.call('prepare_provider_job', image('queue-wait-0001', 'character_evan')));
  await approve(waiting);
  // Story Atom goes away; the provider finishes the running job.
  sa.down(); remote.state.status = 'completed';
  const generated = remote.count('generate_image');
  const r1 = await queue.tick();
  assert.deepEqual([r1.collected, r1.started, r1.held], [1, 0, 1]);
  assert.equal((await read(running.job_id)).state, 'ingested', 'the running job finished and its result is stored');
  assert.equal((await read(waiting.job_id)).state, 'approved', 'nothing new starts while Story Atom is unreachable');
  assert.equal(remote.count('generate_image'), generated);
  // Its link is held, not lost; executing by hand is refused too.
  const heldNow = (await s.db.query("select kind from public.mwcp_outbox where delivered_at is null order by outbox_id")).rows.map(r => r.kind);
  // The sheet's link and its eight dissected crops (04), all held.
  assert.deepEqual(heldNow, Array(9).fill('link_media'));
  const manual = await s.repo.execution(users[0], 'read', { project_id: PROJECT, job_id: waiting.job_id });
  assert.equal(manual.state, 'approved');
  // After a minute, one flag for the project.
  clock.now += 61_000;
  await queue.tick(); await queue.tick();
  const outageFlags = (await s.db.query("select payload from public.mwcp_outbox where kind='raise_flag'")).rows.map(r => r.payload.kind);
  assert.deepEqual(outageFlags, ['story_atom_unreachable']);
  // Back: held links and flags are delivered in order, then the queue resumes.
  sa.up();
  const r2 = await queue.tick();
  assert.equal(r2.started, 1);
  await new Promise(r => setTimeout(r, 50));
  assert.deepEqual(sa.state.links[0] && [sa.state.links[0].node, sa.state.links[0].role, sa.state.links[0].workspace_id], ['character_julie', 'reference', WS]);
  assert.deepEqual([...new Set(sa.state.links.map(l => l.node))], ['character_julie']);
  assert.equal(sa.state.links.length, 9, 'the sheet and its eight crops');
  assert.deepEqual(sa.state.flags.map(f => f.kind), ['story_atom_unreachable']);
  assert.equal((await s.db.query('select count(*)::int n from public.mwcp_outbox where delivered_at is null')).rows[0].n, 0);
  assert.equal((await read(waiting.job_id)).state, 'response_received');
  // The local link is marked as synced with Story Atom.
  const links = await s.repo.media(users[0], 'node_links', { project_id: PROJECT, node: 'character_julie' });
  assert.equal(links.links[0].synced, true);
});

test('queue: an approved job that cannot be submitted is cancelled (nothing spent) and flagged', async t => {
  const { sa, s, approve, read, queue } = await wired(t);
  const job = jobOf(await s.call('prepare_provider_job', image('queue-bad-0001', 'character_julie')));
  await approve(job);
  // The provider's tool changed meaning since the job was frozen.
  await s.db.query("update public.mwcp_execution_jobs set spec=jsonb_set(spec,'{schema_hash}','\"" + 'f'.repeat(64) + "\"'),version=version+1 where job_id=$1", [job.job_id]);
  await queue.tick();
  const after = await read(job.job_id);
  assert.equal(after.state, 'cancelled');
  assert.deepEqual(sa.state.flags.map(f => [f.kind, f.project_id]), [['provider_failure', PROJECT]]);
});

const clip = (key, extra = {}) => ({ project_id: PROJECT, workspace_id: WS, provider: 'higgsfield', route: 'clip', node: 'board_0001', tool: 'generate_video', prompt: 'GENRE: drama. One continuous shot sequence following the director board, frames 1→2.',
  arguments: { params: { model: 'seedance_2_5', mode: 'omni_reference', resolution: '480p', bitrate_mode: 'standard', generate_audio: true } },
  association: { role: 'clip', targets: [{ node: 'time_point_0001', time_point: 'time_point_0001' }, { node: 'time_point_0002', time_point: 'time_point_0002' }], workspace_id: WS },
  dialogue: [{ time_point: 'time_point_0001', lines: ['Where were you?'] }, { time_point: 'time_point_0002', lines: ['At the station.'] }],
  tag_details: 'JULIE: red coat', output_key: WS + ':board_0001_clip', idempotency_key: key, ...extra });

test('Whisper check: a clip whose dialogue is cut off gets ONE automatic extension from its last seconds, then a flag', async t => {
  const { sa, remote, s, approve, read, trimmed, queue } = await wired(t, { transcripts: ['Where were you?', 'nothing useful'] });
  remote.state.url = 'https://cdn.higgsfield.ai/out/clip.mp4';
  const job = jobOf(await s.call('prepare_provider_job', clip('clip-0001')));
  assert.deepEqual(job.spec.dialogue.map(d => d.time_point), ['time_point_0001', 'time_point_0002']);
  await approve(job);
  await queue.tick();                       // submit the clip
  remote.state.status = 'completed';
  await queue.tick();                       // collect it: transcribe, compare, extend (and submit the extension)
  const clipJob = await read(job.job_id);
  assert.equal(clipJob.state, 'ingested');
  assert.deepEqual(trimmed, [3], 'the last 3 seconds are the extension input');
  const ext = (await s.db.query('select job_id from public.mwcp_execution_jobs where extension_of=$1', [job.job_id])).rows[0];
  assert.ok(ext, 'one extension job');
  const extension = await read(ext.job_id);
  assert.deepEqual([extension.spec.route, extension.wave_id, extension.output_key], ['clip_extend', null, WS + ':board_0001_clip:extension']);
  assert.equal(extension.spec.arguments.params.prompt, 'Finish scene dialogue. At the station. JULIE: red coat');
  assert.deepEqual([extension.spec.arguments.params.mode, extension.spec.arguments.params.resolution, extension.spec.arguments.params.generate_audio], ['video_edit', '720p', true]);
  assert.deepEqual(extension.spec.inputs.map(i => i.role), ['video_references']);
  assert.deepEqual(extension.spec.dialogue.map(d => d.time_point), ['time_point_0002']);
  // Covered by the clip's approval: admitted without a new one.
  assert.ok(['approved', 'response_received'].includes(extension.state));
  const checks = (await s.db.query('select outcome,struck,missing from public.mwcp_dialogue_checks where job_id=$1', [job.job_id])).rows;
  assert.deepEqual(checks.map(c => [c.outcome, c.struck, c.missing]), [['extended', ['time_point_0001'], ['time_point_0002']]]);
  // The clip snaps back to both time points.
  const links = await s.repo.media(users[0], 'node_links', { project_id: PROJECT, node: 'time_point_0002' });
  assert.equal(links.links[0].time_point, 'time_point_0002');
  // The extension renders; dialogue still missing → a flag, and no second extension.
  await queue.tick(); await queue.tick();
  assert.equal((await read(ext.job_id)).state, 'ingested');
  const flags = sa.state.flags.filter(f => f.kind === 'dialogue_incomplete');
  assert.equal(flags.length, 1); assert.equal(flags[0].message, STILL_MISSING); assert.equal(flags[0].node, 'time_point_0002');
  assert.equal((await s.db.query('select count(*)::int n from public.mwcp_execution_jobs where extension_of is not null')).rows[0].n, 1);
  await assert.rejects(s.repo.execution(users[0], 'prepare_extension', { project_id: PROJECT, extension_of: job.job_id, idempotency_key: 'extend-again-01', spec: { ...extension.spec, tag_details: 'x' } }), /EXTENSION_USED/);
  await assert.rejects(s.repo.execution(users[0], 'prepare_extension', { project_id: PROJECT, extension_of: ext.job_id, idempotency_key: 'extend-again-02', spec: extension.spec }), /invalid_state/);
});

test('Whisper check: complete dialogue strikes every time point; no Whisper means a flag, never a guess', async t => {
  const { sa, remote, s, approve, read, queue } = await wired(t, { transcripts: ['Where were you? At the station.'] });
  remote.state.url = 'https://cdn.higgsfield.ai/out/clip.mp4';
  const a = jobOf(await s.call('prepare_provider_job', clip('clip-full-01', { output_key: WS + ':board_0002_clip' })));
  await approve(a); await queue.tick(); remote.state.status = 'completed'; await queue.tick();
  assert.equal((await read(a.job_id)).state, 'ingested');
  assert.deepEqual((await s.db.query('select outcome,struck from public.mwcp_dialogue_checks where job_id=$1', [a.job_id])).rows.map(c => [c.outcome, c.struck]), [['complete', ['time_point_0001', 'time_point_0002']]]);
  assert.equal((await s.db.query('select count(*)::int n from public.mwcp_execution_jobs where extension_of is not null')).rows[0].n, 0);
  // The next clip: Whisper unavailable.
  remote.state.status = 'in_progress';
  const b = jobOf(await s.call('prepare_provider_job', clip('clip-none-01', { output_key: WS + ':board_0003_clip' })));
  await approve(b); await queue.tick(); remote.state.status = 'completed'; await queue.tick();
  assert.deepEqual((await s.db.query('select outcome from public.mwcp_dialogue_checks where job_id=$1', [b.job_id])).rows.map(c => c.outcome), ['unavailable']);
  assert.ok(sa.state.flags.some(f => f.kind === 'dialogue_check_unavailable'));
});

test('queue: with dispatch switched off the runner touches nothing', async () => {
  const { queueRunner } = await import('../src/core/queue.js');
  let scanned = 0;
  const runner = queueRunner({ config: { executionEnabled: false }, repo: { queueScan: async () => { scanned++; return { queued: [], running: [] }; } }, storyAtom: { enabled: false } });
  assert.deepEqual(await runner.tick(), { skipped: 'dispatch_disabled' });
  assert.equal(scanned, 0);
});

test('a timed-out submit is kept for the next tick, never cancelled as unspent', async () => {
  const { transientDispatch } = await import('../src/core/queue.js');
  assert.equal(transientDispatch('MCP error -32001: Request timed out'), true);
  assert.equal(transientDispatch('provider_unavailable'), true);
  assert.equal(transientDispatch('preset_field_missing'), false);
});

test('a job waiting on its parent is re-prepared at most once a minute', async () => {
  const { requeueWaiting } = await import('../src/core/queue.js');
  const tried = new Map([['job_' + 'a'.repeat(32), 1000]]);
  assert.deepEqual(await requeueWaiting({}, { job_id: 'job_' + 'a'.repeat(32), project_id: 'project_x', version: 1 }, { tried, now: 30000 }), { skipped: 'recent' });
});

test('a waiting job is never re-prepared, and nothing is cancelled, while a parent is still missing', async () => {
  const { requeueWaiting } = await import('../src/core/queue.js');
  const job = 'job_' + 'b'.repeat(32);
  const calls = [];
  const ctx = { owner: 'user_x', repo: {
    execution: async (...a) => { calls.push(['execution', a[1]]); return { job_id: job, project_id: 'project_x', version: 1, state: 'approved', wave_id: 'wave_' + 'c'.repeat(32), item_key: 'location_x:location_final',
      spec: { provider: 'higgsfield', route: 'location_final', waiting_parent: { missing: [{ step: 'icon', node: 'location_x', slot: 'location_icon' }] } } }; },
    media: async (_o, action) => { calls.push(['media', action]); return { links: [{ slot: 'location_icon', is_stale: true }] }; } } };
  const r = await requeueWaiting(ctx, { job_id: job, project_id: 'project_x', version: 1 }).catch(e => ({ error: e.message }));
  assert.deepEqual(r, { waiting: 'icon of location_x' });
  assert.ok(!calls.some(c => /prepare|cancel/.test(String(c[1]))), 'no prepare and no cancel');
});
