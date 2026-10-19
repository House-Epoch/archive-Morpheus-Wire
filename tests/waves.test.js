import { test } from 'node:test';
import assert from 'node:assert/strict';
import { hash } from '../src/core/db.js';
import { PRICE_TABLE, priceItems, selected, tablePrice } from '../src/core/execution/waves.js';
import { sdkService, stack } from './stack.js';

// Generation waves (v0.11): the service counts each chunk of paid media from the graph and prices it; the person approves
// the itemized wave once in a browser session; jobs for its items are then admitted, each reserving its item's credits.
const NOTES = {
  1: [
    { id: 'span_main', level: 1, kind: 'span', title: 'The crossing', body: 'Ren crosses the strait to bring her brother home.', fields: { root: true, clock: 'world' } },
    { id: 'point_0001', level: 1, kind: 'point', title: 'Ren reaches the harbour', body: 'Ren arrives at dusk.', during: ['span_main'] },
    { id: 'point_0002', level: 1, kind: 'point', title: 'The storm breaks', body: 'The storm catches the boat.', during: ['span_main'] },
  ],
  2: [{ id: 'principles_tides', level: 2, kind: 'principles', title: 'The tide decides', body: 'No boat leaves against the tide.', during: ['span_main'], depends_on: ['span_main'] }],
  3: [{ id: 'existence_human', level: 3, kind: 'existence', title: 'Humans', body: 'People of the coast.', during: ['span_main'], depends_on: ['principles_tides'] }],
  4: [
    { id: 'character_ren', level: 4, kind: 'character', title: 'Ren', body: 'Seventeen, quick.', at: ['point_0001', 'point_0002'], depends_on: ['existence_human'],
      fields: { ages: [{ at: 'point_0001', age: 17, slug: 'seventeen' }] } },
    { id: 'location_harbour', level: 4, kind: 'location', title: 'The harbour', body: 'Stone quays.', at: ['point_0001', 'point_0002'], depends_on: ['span_main'],
      fields: { places: [{ at: 'point_0001', title: 'The net loft', slug: 'loft' }] } },
    { id: 'prop_lantern', level: 4, kind: 'prop', title: 'Storm lantern', body: 'Brass.', at: ['point_0002'], depends_on: ['span_main'],
      fields: { modes: [{ at: 'point_0002', title: 'Lit', slug: 'lit', appearance: 'glowing amber' }] } },
  ],
  5: [{ id: 'wardrobe_ren_oilskin', level: 5, kind: 'wardrobe', title: 'Ren in the oilskin', body: 'A borrowed oilskin.', at: ['point_0002'], depends_on: ['character_ren'],
    fields: { wardrobe: { top: 'oilskin coat' }, conditions: [{ at: 'point_0002', label: 'soaked', slug: 'soaked' }] } }],
  6: [{ id: 'dialogue_0002_ren', level: 6, kind: 'dialogue', title: 'Ren: Hold', body: 'Hold the line!', at: ['point_0002'], depends_on: ['character_ren'], fields: { speaker: 'character_ren' } }],
};

async function storyProject(t) {
  const s = await stack({ service: sdkService, env: { HOMEPAGE_ORIGIN: 'https://home.test' } });
  t.after(() => s.close());
  let n = 0;
  const key = p => p + '-key-' + String(++n).padStart(4, '0');
  const call = async (name, args) => {
    const r = await s.call(name, args, { client: 'chatgpt' });
    if (r.isError) return { error: r.structuredContent?.code || r.content[0].text.split(':')[0], message: r.content[0].text };
    return { data: r._meta['mw/payload'] };
  };
  const gw = async (action, p) => (await s.db.query('select public.mwcp_gateway($1,$2,$3::jsonb,$4) r', [hash(s.token), action, JSON.stringify(p), 'https://plugin.test/mcp'])).rows[0].r;
  const created = await gw('create_project', { idempotency_key: key('create'), graph_skeleton: 'vault-v1', manifest: { name: 'Crossing', scope: 'film', mediaStyle: 'live_clear', aspectRatio: '16:9', creativeFreedom: 'balanced' },
    onboarding: { projectScope: 'film', mediaStyle: 'live_clear', aspectRatio: '16:9', creativeFreedom: 'balanced' } });
  const id = created.id;
  for (let l = 1; l <= 6; l++) {
    const w = await s.call('run_graph_batch', { project_id: id, idempotency_key: key('level' + l), notes: NOTES[l] }, { client: 'chatgpt' });
    assert.notEqual(w.isError, true, w.content?.[0]?.text);
    const c = await s.call('complete_level', { project_id: id, idempotency_key: key('confirm' + l), level: l }, { client: 'chatgpt' });
    assert.notEqual(c.isError, true, c.content?.[0]?.text);
  }
  const q = await s.call('questionnaire', { project_id: id, idempotency_key: key('q'), premise: 'A crossing.', approved_by_user: true }, { client: 'chatgpt' });
  assert.notEqual(q.isError, true, q.content?.[0]?.text);
  const stages = async () => (await gw('project_state', { project_id: id })).stage.stages;
  await gw('stage_complete', { project_id: id, idempotency_key: key('s'), stage: 'brief', expected_stage_version: 0, approved_by_user: true });
  const story = (await stages()).find(x => x.id === 'story');
  await gw('stage_complete', { project_id: id, idempotency_key: key('s'), stage: 'story', expected_stage_version: story.version, approved_by_user: true });
  return { s, id, key, gw, call };
}
const wave = async (s, action, p) => (await s.db.query('select public.mwcp_waves_gateway($1,$2,$3,$4::jsonb) r', [hash(s.token), 'https://plugin.test/mcp', action, JSON.stringify(p)])).rows[0].r;
const exec = async (s, action, p) => {
  try { return (await s.db.query('select public.mwcp_execution($1,$2,$3,$4::jsonb) r', [hash(s.token), 'https://plugin.test/mcp', action, JSON.stringify(p)])).rows[0].r; }
  catch (e) { return { error: e.message }; }
};

test('price table: per item and per second, as Morpheus sends each route', () => {
  assert.equal(tablePrice({ model: 'soul_2', aspect_ratio: '3:4', quality: '2k' }), 1);
  assert.equal(tablePrice({ model: 'gpt_image_2_5', variant: 'flare', quality: 'high', resolution: '4k' }), 4.25);
  assert.equal(tablePrice({ model: 'gpt_image_2_5', variant: 'flare', quality: 'medium' }), 0.5);
  assert.equal(tablePrice({ model: 'seedance_2_5', mode: 'omni_reference', resolution: '480p', duration: 10 }, 10), 30);
  assert.equal(tablePrice({ model: 'seedance_2_5', mode: 'omni_reference', resolution: '720p' }, 10), null, 'only 480p is in the table');
  assert.equal(tablePrice({ model: 'grok_video_v15', resolution: '480p' }, 15), 37.5);
  assert.match(PRICE_TABLE.checked, /^\d{4}-\d{2}-\d{2}$/);
  assert.deepEqual(selected([{ key: 'plate:a:base' }, { key: 'plate:a:tour' }, { key: 'moodboard:1' }], { exclude: ['plate:a:tour'] }).map(i => i.key), ['plate:a:base', 'moodboard:1']);
  assert.deepEqual(selected([{ key: 'plate:a:base' }, { key: 'moodboard:1' }], { include: ['moodboard:'] }).map(i => i.key), ['moodboard:1']);
});

test('live quotes use the provider get_cost only when its schema takes it; others fall back to the table', async () => {
  const calls = [];
  const ctx = { identity: { owner: 'u' }, providers: { session: async (_p, _o, op) => op({
    tools: async () => [{ name: 'generate_image', inputSchema: { properties: { params: { properties: { get_cost: { type: 'boolean' } } } } } }, { name: 'generate_video', inputSchema: { properties: {} } }],
    call: async (name, args) => { calls.push([name, args]); return { content: [{ type: 'text', text: JSON.stringify({ cost: { credits: 2 } }) }] }; },
  }) } };
  const items = [
    { key: 'plate:a:base', tool: 'generate_image', model: 'soul_2', params: { model: 'soul_2', quality: '2k' }, fallback_params: null },
    { key: 'clip:board_01', tool: 'generate_video', model: 'seedance_2_5', params: { model: 'seedance_2_5', mode: 'omni_reference', resolution: '480p', duration: 4 }, fallback_params: null },
  ];
  const priced = await priceItems(ctx, items);
  assert.deepEqual(calls.map(([n, a]) => [n, a.params.get_cost]), [['generate_image', true]], 'never calls a tool without get_cost');
  assert.deepEqual(priced.items.map(i => [i.credits, i.price_source]), [[2, 'provider_quote'], [12, 'price_table']]);
  assert.equal(priced.price_source, 'mixed');
  assert.equal(priced.estimate_credits, 14);
  assert.equal(priced.ceiling_credits, 17.5);
});

test('waves: counted from the graph, approved once in a browser session, then jobs are admitted against the ceiling', async t => {
  const { s, id, key, call, gw } = await storyProject(t);
  // References: six samples (no style reference yet), then only the plates the graph needs. One age is the identity plate.
  const est = await call('estimate_wave', { project_id: id, wave: 'references' });
  assert.equal(est.error, undefined, est.message);
  assert.deepEqual(est.data.items.map(i => i.key), ['moodboard:1', 'moodboard:2', 'moodboard:3', 'moodboard:4', 'moodboard:5', 'moodboard:6',
    'plate:character_ren:base', 'plate:wardrobe_ren_oilskin:base', 'plate:wardrobe_ren_oilskin:condition:soaked', 'plate:prop_lantern:base', 'plate:prop_lantern:mode:lit',
    'plate:location_harbour:base', 'plate:location_harbour:place:loft', 'plate:location_harbour:tour']);
  assert.equal(est.data.price_source, 'price_table');
  assert.equal(est.data.estimate_credits, 10.65);
  assert.equal(est.data.ceiling_credits, 13.32);
  const noTour = await call('estimate_wave', { project_id: id, wave: 'references', exclude: ['plate:location_harbour:tour'] });
  assert.equal(noTour.data.items.length, 13);

  // Freezing recounts on the server; the approval page is on the homepage; an MCP token cannot approve.
  const req = await call('request_wave_approval', { project_id: id, wave: 'references', idempotency_key: key('wave') });
  assert.equal(req.error, undefined, req.message);
  assert.equal(req.data.state, 'pending_approval');
  assert.equal(req.data.estimate_credits, 10.65);
  assert.match(req.data.approval_url, /^https:\/\/home\.test\/#\/approve\?wave=[0-9a-f-]{36}&service=https%3A%2F%2Fplugin\.test$/);
  const w = req.data;
  const spec = (model, stage = 'references') => ({ kind: 'morpheus.provider_request/v1', provider: 'higgsfield', stage, tool: 'generate_image', arguments: { params: { model, prompt: 'x' } },
    schema_hash: 'a'.repeat(64), source_commit: 'b'.repeat(40), story_revision: undefined, project_revision: undefined });
  const project = (await s.db.query('select revision,story_revision from public.mwcp_projects where id=$1', [id])).rows[0];
  const frozen = (model, stage) => ({ ...spec(model, stage), story_revision: project.story_revision, project_revision: project.revision });
  assert.match((await exec(s, 'prepare', { project_id: id, idempotency_key: key('job'), wave_id: w.id, item_key: 'moodboard:1', spec: frozen('soul_2', 'moodboard') })).error, /WAVE_NOT_APPROVED/);
  const url = s.url.replace('/mcp', '') + '/operations/waves/' + w.id;
  const review = await fetch(url, { headers: { origin: 'https://home.test', authorization: 'Bearer session-0' } });
  assert.equal(review.status, 200);
  const reviewed = await review.json();
  assert.equal(reviewed.project_name, 'Crossing');
  assert.equal(reviewed.items.length, 14);
  assert.equal(reviewed.owner_user_id, undefined);
  const consent = { manifest_hash: w.manifest_hash, expected_version: w.version, approved_by_user: true };
  const post = (auth, body = consent) => fetch(url + '/approve', { method: 'POST', headers: { origin: 'https://home.test', authorization: 'Bearer ' + auth, 'content-type': 'application/json' }, body: JSON.stringify(body) });
  assert.equal((await post(s.token)).status, 401);
  const ok = await post('session-0');
  assert.equal(ok.status, 200);
  const approved = await ok.json();
  assert.equal(approved.state, 'approved');

  // Admitted at once, reserving the item's credits on the job's model; the fallback reserves the fallback price.
  const j1 = await exec(s, 'prepare', { project_id: id, idempotency_key: key('job'), wave_id: w.id, item_key: 'plate:character_ren:base', spec: frozen('soul_2') });
  assert.equal(j1.error, undefined, j1.error);
  assert.equal(j1.state, 'approved');
  assert.equal(Number(j1.reserved_credits), 1);
  const again = await exec(s, 'prepare', { project_id: id, idempotency_key: j1.idempotency_key, wave_id: w.id, item_key: 'plate:character_ren:base', spec: frozen('soul_2') });
  assert.equal(again.id, j1.id, 'idempotent: no second reservation');
  const fb = await exec(s, 'prepare', { project_id: id, idempotency_key: key('job'), wave_id: w.id, item_key: 'plate:prop_lantern:base', spec: frozen('soul_2') });
  assert.equal(Number(fb.reserved_credits), 1, 'prop base fallback is Soul 2 at 1 credit');
  assert.match((await exec(s, 'prepare', { project_id: id, idempotency_key: key('job'), wave_id: w.id, item_key: 'plate:character_ren:base', spec: frozen('gpt_image_2_5') })).error, /WAVE_ITEM_MISMATCH/);
  assert.match((await exec(s, 'prepare', { project_id: id, idempotency_key: key('job'), wave_id: w.id, item_key: 'plate:nobody:base', spec: frozen('soul_2') })).error, /WAVE_ITEM_UNKNOWN/);
  assert.match((await exec(s, 'prepare', { project_id: id, idempotency_key: key('job'), wave_id: w.id, item_key: 'moodboard:1', spec: frozen('soul_2', 'references') })).error, /WAVE_ITEM_MISMATCH/, 'stage must match');
  let read = await wave(s, 'read', { project_id: id, wave_id: w.id });
  assert.equal(Number(read.reserved_credits), 2);
  // Retries of an item draw on the same ceiling until it is spent.
  let last;
  for (let i = 0; i < 20; i++) { last = await exec(s, 'prepare', { project_id: id, idempotency_key: key('retry'), wave_id: w.id, item_key: 'moodboard:1', spec: frozen('soul_2', 'moodboard') }); if (last.error) break; }
  assert.match(last.error, /WAVE_BUDGET_EXCEEDED/);
  read = await wave(s, 'read', { project_id: id, wave_id: w.id });
  assert.ok(Number(read.reserved_credits) <= Number(read.ceiling_credits));
  // Cancelling before dispatch gives the reservation back.
  const before = Number(read.reserved_credits);
  const cancelled = await exec(s, 'cancel', { project_id: id, job_id: j1.id, expected_version: j1.version });
  assert.equal(cancelled.state, 'cancelled', cancelled.error);
  read = await wave(s, 'read', { project_id: id, wave_id: w.id });
  assert.equal(Number(read.reserved_credits), before - 1);
  assert.ok((await call('read_wave', { project_id: id })).data.waves.some(x => x.id === w.id));

  // Cover: one 2:3 item; without a style reference it is a first image from text (Soul 2).
  const cover = await call('estimate_wave', { project_id: id, wave: 'cover' });
  assert.deepEqual(cover.data.items.map(i => [i.key, i.route, i.model, i.credits]), [['cover', 'cover_base', 'soul_2', 1]]);
  // Boards and clips are counted per block of the cut.
  assert.equal((await call('estimate_wave', { project_id: id, wave: 'frames' })).error, 'PLAN_REFUSED');
  await gw('cut_set', { project_id: id, idempotency_key: key('cut'), moments: ['point_0001', 'point_0002'], duration_seconds: 10 });
  const frames = await call('estimate_wave', { project_id: id, wave: 'frames' });
  assert.deepEqual(frames.data.items.map(i => [i.key, i.credits, i.fallback_credits]), [['board:board_01', 4.25, 3]]);
  const output = await call('estimate_wave', { project_id: id, wave: 'output', voiceover_lines: 2 });
  assert.deepEqual(output.data.items.map(i => [i.key, i.seconds ?? null, i.credits, i.fallback_credits]),
    [['clip_board_01', 10, 30, 25], ['vo:1', null, 0.15, 0.3], ['vo:2', null, 0.15, 0.3]]);
  assert.equal(output.data.items[0].params.resolution, '480p');
});
