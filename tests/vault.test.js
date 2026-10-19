import { test } from 'node:test';
import assert from 'node:assert/strict';
import { hash } from '../src/core/db.js';
import { sdkService, stack } from './stack.js';
import { buildDeterministicTimeNodes } from '../src/core/vault/slicing.js';

// The six-level vault through the MCP tools (docs/plans/cloud-story-atom-vault.md §11): rules, staleness, projection,
// packs and the level gate. Real SQL in PGlite; the inline-app surface returns the whole payload in _meta.
async function vaultStack() {
  const s = await stack({ service: sdkService });
  let n = 0;
  const call = async (name, args) => {
    const r = await s.call(name, args, { client: 'chatgpt' });
    return r.isError ? { error: r.structuredContent?.code || r.content[0].text, message: r.content[0].text, details: r.structuredContent?.details } : { data: r._meta['mw/payload'], text: r.content[0].text, digest: r.structuredContent };
  };
  const key = p => p + '-key-' + String(++n).padStart(4, '0');
  const gw = async (action, p) => (await s.db.query('select public.mwcp_gateway($1,$2,$3::jsonb,$4) r', [hash(s.token), action, JSON.stringify(p), 'https://plugin.test/mcp'])).rows[0].r;
  const node = async (id, cid) => (await s.db.query('select * from public.mwcp_story_nodes where project_id=$1 and cid=$2', [id, cid])).rows[0];
  const upload = async (id, name) => {
    const { asset_id, object_path } = await gw('reserve_media_upload', { project_id: id, idempotency_key: key('reserve'), filename: name, mime_type: 'image/png', size: 10 });
    await s.db.query("insert into storage.objects(bucket_id,name,metadata) values('mwcp-media',$1,'{\"size\":10,\"mimetype\":\"image/png\"}')", [object_path]);
    await gw('finalize_media_upload', { project_id: id, idempotency_key: key('final'), asset_id });
    return asset_id;
  };
  return { s, call, key, gw, node, upload };
}

const LEVELS = {
  1: [
    { id: 'span_main', level: 1, kind: 'span', title: 'The crossing', body: 'Ren, a harbour runner, crosses the strait to bring her brother home; the crossing costs her the harbour.', fields: { root: true, clock: 'world' } },
    { id: 'point_0001', level: 1, kind: 'point', title: 'Ren reaches the harbour', body: 'Ren arrives at dusk.', during: ['span_main'] },
    { id: 'point_0002', level: 1, kind: 'point', title: 'The storm breaks', body: 'The storm catches the boat mid-strait.', during: ['span_main'] },
    { id: 'point_0010', level: 1, kind: 'point', title: 'Landfall', body: 'They land on the far shore.', during: ['span_main'] },
    { id: 'genre_sea', level: 1, kind: 'genre', title: 'Sea adventure', body: 'Weather as antagonist.' },
    { id: 'theme_loyalty', level: 1, kind: 'theme', title: 'Loyalty outlives its master', body: 'Ren keeps faith with a brother who left.' },
  ],
  2: [
    { id: 'principles_tides', level: 2, kind: 'principles', title: 'The tide decides who sails', body: 'No boat leaves against the tide.', during: ['span_main'], depends_on: ['span_main'] },
    { id: 'tone_salt', level: 2, kind: 'tone', title: 'Salt and hope', body: 'Weathered, warm.', during: ['span_main'], depends_on: ['theme_loyalty'] },
  ],
  3: [
    { id: 'existence_human', level: 3, kind: 'existence', title: 'Humans', body: 'People of the coast: wiry, weathered.', during: ['span_main'], depends_on: ['principles_tides'] },
    { id: 'event_storm', level: 3, kind: 'event', title: 'The spring storm', body: 'A storm out of season.', at: ['point_0002'], depends_on: ['principles_tides'] },
  ],
  4: [
    { id: 'character_ren', level: 4, kind: 'character', title: 'Ren', body: 'Seventeen, quick, stubborn.', at: ['point_0001', 'point_0002'], depends_on: ['existence_human'],
      fields: { gender: 'female', hair: 'cropped black', ages: [{ at: 'point_0001', age: 12, slug: 'twelve' }] } },
    { id: 'location_harbour', level: 4, kind: 'location', title: 'The harbour', body: 'Stone quays under a lighthouse.', at: ['point_0001'], depends_on: ['span_main'],
      fields: { places: [{ at: 'point_0001', title: 'The net loft', slug: 'loft' }] } },
    { id: 'prop_lantern', level: 4, kind: 'prop', title: 'Storm lantern', body: 'Brass, smoked glass.', at: ['point_0002'], depends_on: ['span_main'],
      fields: { modes: [{ at: 'point_0002', title: 'Lit', slug: 'lit', appearance: 'glowing amber' }] } },
    { id: 'narrative_crossing', level: 4, kind: 'narrative', title: 'Ren\'s crossing', body: 'The thread of the crossing.', during: ['span_main'], depends_on: ['span_main'] },
  ],
  5: [
    { id: 'wardrobe_ren_oilskin', level: 5, kind: 'wardrobe', title: 'Ren in the oilskin', body: 'A borrowed oilskin.', at: ['point_0002'], depends_on: ['character_ren'],
      fields: { wardrobe: { top: 'oilskin coat', footwear: 'sea boots' }, carried: ['prop_lantern'], conditions: [{ at: 'point_0002', label: 'soaked', slug: 'soaked' }] } },
    { id: 'perspective_audience', level: 5, kind: 'perspective', title: 'The audience', body: 'Learns of the storm only when it breaks.', at: ['point_0001', 'point_0002'],
      depends_on: ['narrative_crossing'], fields: { holder: 'audience' } },
    { id: 'plot_main', level: 5, kind: 'plot', title: 'Told in order', body: 'Straight telling.', during: ['span_main'], depends_on: ['narrative_crossing'],
      fields: { steps: [{ point: 'point_0001' }, { point: 'point_0002' }, { point: 'point_0010' }] } },
  ],
  6: [
    { id: 'media_style_main', level: 6, kind: 'media_style', title: 'Soft light', body: 'Soft-light live action.', during: ['span_main'], depends_on: ['tone_salt'], fields: { style_id: 'live_soft_light' } },
    { id: 'dialogue_0002_ren', level: 6, kind: 'dialogue', title: 'Ren: Hold the line', body: 'Hold the line!', at: ['point_0002'], depends_on: ['character_ren'], fields: { speaker: 'character_ren' } },
  ],
};

async function project(v, name = 'Crossing') {
  const created = await v.call('create_project', { idempotency_key: v.key('create'), name });
  return created.data.id;
}
async function writeLevel(v, id, level, notes = LEVELS[level]) {
  return v.call('run_graph_batch', { project_id: id, idempotency_key: v.key('level' + level), notes });
}
async function storyVersion(v, id) {
  return (await v.call('get_project_state', { project_id: id })).data.stage.stages.find(s => s.id === 'story').version;
}
async function confirm(v, id, level) {
  return v.call('complete_level', { project_id: id, idempotency_key: v.key('confirm' + level), level });
}

test('vault rules: levels, time, depends_on, folded kinds, principles approval, cycles and the SQL kind check', async () => {
  const v = await vaultStack();
  try {
    const id = await project(v);
    assert.equal((await v.s.db.query('select graph_skeleton from public.mwcp_projects where id=$1', [id])).rows[0].graph_skeleton, 'vault-v1');
    assert.equal((await writeLevel(v, id, 1)).error, undefined);
    // Genre and theme may omit time; the others are bound or unresolved.
    assert.equal((await v.node(id, 'genre_sea')).fields.unresolved, undefined);
    assert.equal((await v.node(id, 'point_0001')).fields.level, 1);
    const loose = await v.call('write_story_node', { project_id: id, idempotency_key: v.key('n'), id: 'culture_drift', level: 3, kind: 'culture', title: 'Drift', body: 'Unplaced.' });
    assert.equal(loose.error, undefined, loose.message);
    assert.equal((await v.node(id, 'culture_drift')).fields.unresolved, true);
    const onLoose = await v.call('write_story_node', { project_id: id, idempotency_key: v.key('n'), id: 'existence_fish', level: 3, kind: 'existence', title: 'Fish', body: 'x', during: ['span_main'], depends_on: ['culture_drift'] });
    assert.equal(onLoose.error, 'VAULT_RULE'); assert.match(onLoose.message, /unresolved/);
    // A note depending on a later level; level 6 on level 6; wrong level for a kind; time bindings that are not time.
    await writeLevel(v, id, 2);
    const later = await v.call('write_story_node', { project_id: id, idempotency_key: v.key('n'), id: 'tone_late', level: 2, kind: 'tone', title: 'x', body: 'x', during: ['span_main'], depends_on: ['culture_drift'] });
    assert.equal(later.error, 'VAULT_RULE'); assert.match(later.message, /same level or an earlier one/);
    const wrongLevel = await v.call('write_story_node', { project_id: id, idempotency_key: v.key('n'), id: 'tone_x', level: 3, kind: 'tone', title: 'x', body: 'x', during: ['span_main'] });
    assert.equal(wrongLevel.error, 'VAULT_RULE');
    const badTime = await v.call('write_story_node', { project_id: id, idempotency_key: v.key('n'), id: 'era_x', level: 2, kind: 'era', title: 'x', body: 'x', at: ['span_main'] });
    assert.equal(badTime.error, 'VAULT_RULE'); assert.match(badTime.message, /at lists point ids/);
    const sixOnSix = await v.call('run_graph_batch', { project_id: id, idempotency_key: v.key('b'), notes: [
      { id: 'color_dusk', level: 6, kind: 'color', title: 'Dusk', body: 'x', during: ['span_main'] },
      { id: 'sound_wind', level: 6, kind: 'sound', title: 'Wind', body: 'x', during: ['span_main'], depends_on: ['color_dusk'] }] });
    assert.equal(sixOnSix.error, 'VAULT_RULE'); assert.match(sixOnSix.message, /levels 1–5/);
    // Folded facts are not kinds; the old shape cannot write a v1.5 type onto a vault, in JS or in SQL.
    const age = await v.call('graph_node', { project_id: id, idempotency_key: v.key('n'), cid: 'age_ren_child', type: 'age', fields: {} });
    assert.equal(age.error, 'KIND_NOT_IN_VAULT'); assert.match(age.message, /character\.fields\.ages/);
    for (const type of ['subloc', 'mode', 'body', 'crowd', 'condition', 'speech_tag', 'cho']) {
      assert.equal((await v.call('graph_node', { project_id: id, idempotency_key: v.key('n'), cid: type + '_x', type, fields: {} })).error, 'KIND_NOT_IN_VAULT', type);
    }
    const cast = await v.call('graph_node', { project_id: id, idempotency_key: v.key('n'), cid: 'cast_ren', type: 'cast', fields: { name: 'Ren' } });
    assert.equal(cast.error, 'KIND_NOT_IN_VAULT');
    await assert.rejects(v.gw('story_write', { project_id: id, idempotency_key: v.key('sql'), nodes: [{ cid: 'cast_ren', type: 'cast', fields: { name: 'Ren' } }] }), /KIND_NOT_IN_VAULT/);
    const doc = await v.gw('read_graph', { project_id: id, limit: 100 });
    const graph = JSON.parse(doc.content);
    graph.nodes.push({ cid: 'cast_ren', type: 'cast', fields: { name: 'Ren' } });
    await assert.rejects(v.gw('save_graph', { project_id: id, idempotency_key: v.key('save'), graph, expected_project_revision: doc.project_revision, expected_document_revision: doc.revision }), /KIND_NOT_IN_VAULT/);
    // Wardrobe is the one state that is its own note.
    assert.equal((await v.call('write_story_node', { project_id: id, idempotency_key: v.key('n'), id: 'wardrobe_coat', level: 5, kind: 'wardrobe', title: 'Coat', body: 'A wool coat.' })).error, undefined);
    // Principles change only with the person's approval.
    const revise = { project_id: id, cid: 'principles_tides', fields: { rule: 'The tide and the moon decide.' } };
    assert.equal((await v.call('update_story_node', { ...revise, idempotency_key: v.key('u') })).error, 'APPROVAL_REQUIRED');
    assert.equal((await v.call('update_story_node', { ...revise, idempotency_key: v.key('u'), approved_by_user: true })).error, undefined);
    // A depends_on loop is refused; dropping a dependency drops its edge.
    await writeLevel(v, id, 3, LEVELS[3]);
    const loop = await v.call('run_graph_batch', { project_id: id, idempotency_key: v.key('b'), notes: [
      { id: 'world_a', level: 3, kind: 'world', title: 'A', body: 'x', during: ['span_main'], depends_on: ['world_b'] },
      { id: 'world_b', level: 3, kind: 'world', title: 'B', body: 'x', during: ['span_main'], depends_on: ['world_a'] }] });
    assert.equal(loop.error, 'DEPENDENCY_CYCLE');
    const edges = async cid => (await v.s.db.query("select t.cid from public.mwcp_story_edges e join public.mwcp_story_nodes f on f.node_id=e.from_node_id join public.mwcp_story_nodes t on t.node_id=e.to_node_id where f.cid=$1 and e.type='depends_on' order by t.cid", [cid])).rows.map(r => r.cid);
    assert.deepEqual(await edges('event_storm'), ['principles_tides']);
    await v.call('update_story_node', { project_id: id, idempotency_key: v.key('u'), cid: 'event_storm', fields: { depends_on: ['existence_human'] } });
    assert.deepEqual(await edges('event_storm'), ['existence_human']);
  } finally { await v.s.close(); }
});

test('vault staleness flows along depends_on, never along time bindings', async () => {
  const v = await vaultStack();
  try {
    const id = await project(v);
    await writeLevel(v, id, 1); await writeLevel(v, id, 2);
    await v.call('update_story_node', { project_id: id, idempotency_key: v.key('u'), cid: 'span_main', fields: { note: 'retold' } });
    for (const p of ['point_0001', 'point_0002', 'point_0010']) assert.equal((await v.node(id, p)).is_stale, false, p);
    const tides = await v.node(id, 'principles_tides');
    assert.equal(tides.is_stale, true);
    assert.match(tides.stale_reason, /^possibly_wrong: span_main/);
  } finally { await v.s.close(); }
});

test('the vault through production: level gate, story gate, the cut, the time window, dissection, packs, exports and plates', async () => {
  const v = await vaultStack();
  try {
    const id = await project(v);
    // Media and later levels wait for the passes, in order.
    await writeLevel(v, id, 1);
    assert.equal((await confirm(v, id, 2)).error, 'LEVEL_PASS_MISSING');
    assert.equal((await v.call('plan_plate', { project_id: id, target: 'span_main' })).error, 'PLAN_REFUSED');
    const level1 = await v.call('complete_level', { project_id: id, idempotency_key: v.key('c'), level: 1 });
    assert.equal(level1.error, undefined, level1.message);
    const pack1 = await v.call('vault_pack', { project_id: id });
    assert.equal(pack1.data.level, 2);
    assert.match(pack1.data.prompt, /^# Level 2/);
    assert.deepEqual(pack1.data.allowed_kinds, ['setting', 'era', 'principles', 'tone', 'story_time', 'progression']);
    assert.equal(pack1.digest.data.prompt.length, pack1.data.prompt.length, 'the model reads the whole prompt');
    for (let l = 2; l <= 6; l++) {
      if (l > 1) { const w = await writeLevel(v, id, l); assert.equal(w.error, undefined, w.message); }
      const c = await confirm(v, id, l);
      assert.equal(c.error, undefined, c.message);
    }
    // The root-span media style became the project's.
    assert.equal((await v.s.db.query('select manifest->>\'mediaStyle\' s from public.mwcp_projects where id=$1', [id])).rows[0].s, 'live_soft_light');
    // Story gate: brief, then the six passes with the root span, a character and a point.
    await v.call('questionnaire', { project_id: id, idempotency_key: v.key('q'), premise: 'A crossing.', approved_by_user: true });
    let state = (await v.call('get_project_state', { project_id: id })).data;
    assert.equal(state.levels.filter(l => l.status === 'confirmed').length, 6);
    assert.equal(state.counts.chr, 3);
    await v.call('complete_stage', { project_id: id, idempotency_key: v.key('s'), stage: 'brief', expected_stage_version: 0, approved_by_user: true });
    const story = await v.call('complete_stage', { project_id: id, idempotency_key: v.key('s'), stage: 'story', expected_stage_version: await storyVersion(v, id), approved_by_user: true });
    assert.equal(story.error, undefined, story.message);
    state = (await v.call('get_project_state', { project_id: id })).data;
    assert.equal(state.stage.recommended_next_stage, 'moodboard');
    // The time window: point_0001 before point_0010; the cut takes points.
    const win = await v.call('get_time_window', { project_id: id });
    assert.equal(win.data.kind, 'morpheus.time_window/v1');
    assert.deepEqual(win.data.points.map(p => p.cid), ['point_0001', 'point_0002', 'point_0010']);
    assert.deepEqual(win.data.chr_events, win.data.points);
    const cut = await v.call('set_cut', { project_id: id, idempotency_key: v.key('cut'), moments: ['point_0001', 'point_0002'], duration_seconds: 10 });
    assert.equal(cut.error, undefined, cut.message);
    // Dissection from a point: what is at it, then the depends_on chain up.
    const at = await v.call('vault_at_time', { project_id: id, time: 'point_0002' });
    const ids = at.data.notes.map(n => n.id);
    for (const x of ['point_0002', 'span_main', 'event_storm', 'character_ren', 'wardrobe_ren_oilskin', 'dialogue_0002_ren', 'principles_tides', 'existence_human']) assert.ok(ids.includes(x), x);
    const spanCut = await v.call('vault_at_time', { project_id: id, time: 'span_main' });
    assert.ok(spanCut.data.notes.some(n => n.id === 'plot_main'));
    // Search, neighbours, path, communities; every read is logged on the project.
    assert.deepEqual((await v.call('vault_search', { project_id: id, query: 'lantern' })).data.notes.map(n => n.id), ['prop_lantern']);
    assert.ok((await v.call('vault_neighbors', { project_id: id, id: 'character_ren' })).data.notes.some(n => n.id === 'wardrobe_ren_oilskin'));
    assert.equal((await v.call('vault_path', { project_id: id, from: 'dialogue_0002_ren', to: 'theme_loyalty' })).data.found, true);
    const groups = (await v.call('vault_communities', { project_id: id })).data.communities;
    assert.equal(groups[0].span, 'span_main');
    assert.deepEqual(groups[0].narratives.map(n => n.id), ['narrative_crossing']);
    assert.ok((await v.s.db.query('select count(*)::int n from public.mwcp_vault_queries where project_id=$1', [id])).rows[0].n >= 5);
    // Viewer: the audience does not know of the storm at point_0001.
    await v.call('update_story_node', { project_id: id, idempotency_key: v.key('u'), cid: 'point_0001', fields: { knowledge: { audience: { event_storm: ['Unknowing'] } } } });
    await v.call('update_story_node', { project_id: id, idempotency_key: v.key('u'), cid: 'point_0002', fields: { knowledge: { audience: { event_storm: ['Knowing'] } } } });
    const veiled = (await v.call('vault_pack', { project_id: id, level: 4, viewer: 'audience', at: 'point_0001' })).data;
    assert.deepEqual(veiled.viewer.withheld, ['event_storm']);
    assert.ok(!veiled.dependable.some(n => n.id === 'event_storm'));
    assert.ok((await v.call('vault_pack', { project_id: id, level: 4, viewer: 'audience', at: 'point_0002' })).data.dependable.some(n => n.id === 'event_storm'));
    // Exports: Obsidian links only depends_on and relates_to; the desktop file renames prefixes.
    const vaultFiles = (await v.call('vault_export', { project_id: id, limit: 40 })).data.files;
    const ren = vaultFiles.find(f => f.path === 'vault/L4/character_ren.md').content;
    assert.match(ren, /^---\nid: "character_ren"\nlevel: 4\nkind: "character"\nat: \["point_0001", "point_0002"\]/);
    assert.deepEqual([...ren.matchAll(/\[\[([^\]]+)\]\]/g)].map(m => m[1]), ['existence_human']);
    assert.ok(vaultFiles.some(f => f.path === 'vault/Time index.md' && /point_0010: Landfall/.test(f.content)));
    const desktop = JSON.parse((await v.call('vault_export', { project_id: id, format: 'electron' })).data.files[0].content);
    assert.equal(desktop.nodes.find(n => n.cid === 'cast_ren').type, 'cast');
    assert.ok(desktop.nodes.some(n => n.cid === 'chr_0010' && n.type === 'chr'));
    assert.ok(desktop.nodes.some(n => n.cid === 'age_ren_twelve' && n.type === 'age'));
    assert.ok(desktop.nodes.some(n => n.cid === 'aes_tides' && n.type === 'aes'));
    assert.ok(desktop.nodes.find(n => n.cid === 'aes_tides').fields.tone.some(t => t.id === 'tone_salt'), 'tone rides on the exported aes note');
    assert.equal(desktop.nodes.some(n => n.type === 'tone'), false);
    assert.equal(desktop.nodes[0].type, 'syn');
    // Plates: a state plate waits for its base and the style reference; the input hash moves when a wardrobe plate changes.
    assert.equal((await v.call('plan_plate', { project_id: id, target: 'character_ren', plate: 'age', slug: 'twelve' })).error, 'PLAN_REFUSED');
    const base = await v.call('plan_plate', { project_id: id, target: 'character_ren' });
    assert.equal(base.data.route.model, 'soul_2');
    assert.deepEqual(base.data.inputs, []);
    const style = await v.upload(id, 'moodboard.png'), renBase = await v.upload(id, 'ren.png');
    await v.call('link_node_media', { project_id: id, idempotency_key: v.key('l'), cid: 'span_main', asset_id: style, role: 'style_guide', is_primary_thumbnail: false });
    await v.call('link_node_media', { project_id: id, idempotency_key: v.key('l'), cid: 'character_ren', asset_id: renBase, role: 'reference', is_primary_thumbnail: false, association_meta: { plate: 'base' } });
    const agePlate = (await v.call('plan_plate', { project_id: id, target: 'character_ren', plate: 'age', slug: 'twelve' })).data;
    assert.deepEqual(agePlate.inputs.map(i => [i.role, i.asset_id]), [['base', renBase], ['style', style]]);
    assert.match(agePlate.prompt, /never copy its content or its stamp\.$/);
    const board = await v.upload(id, 'board.png');
    await v.call('link_node_media', { project_id: id, idempotency_key: v.key('l'), targets: [{ cid: 'point_0002', association_meta: { board_id: 'board_01' } }], asset_id: board, role: 'director_board', is_primary_thumbnail: false });
    const current = async () => (await v.s.db.query('select public.mwcp_current(m) c from public.mwcp_node_media m where m.asset_id=$1', [board])).rows[0].c;
    assert.equal(await current(), true);
    const oilskin = await v.upload(id, 'oilskin.png');
    await v.call('link_node_media', { project_id: id, idempotency_key: v.key('l'), cid: 'wardrobe_ren_oilskin', asset_id: oilskin, role: 'reference', is_primary_thumbnail: false, association_meta: { plate: 'base' } });
    assert.equal(await current(), false, 'a new wardrobe plate makes the board not current');
    // No provider job was prepared by any plan.
    assert.equal((await v.s.db.query('select count(*)::int c from public.mwcp_execution_jobs')).rows[0].c, 0);
  } finally { await v.s.close(); }
});

test('older v1.5 projects keep the wave graph: syn, cast and chr satisfy the story gate; points and chr share the window', async () => {
  const v = await vaultStack();
  try {
    const id = await project(v, 'Legacy');
    await v.s.db.query("update public.mwcp_projects set graph_skeleton='v1.5' where id=$1", [id]);
    const w = await v.call('run_graph_batch', { project_id: id, idempotency_key: v.key('b'), nodes: [{ cid: 'syn_story', type: 'syn', body: 'x' }, { cid: 'cast_ren', type: 'cast', fields: { name: 'Ren' } },
      { cid: 'chr_0003', type: 'chr', fields: { participants: ['cast_ren'] } }, { cid: 'chr_0001', type: 'chr' }, { cid: 'point_0010', type: 'point' }, { cid: 'point_0001', type: 'point' }] });
    assert.equal(w.error, undefined, w.message);
    assert.equal((await v.call('run_graph_batch', { project_id: id, idempotency_key: v.key('b'), notes: [LEVELS[1][0]] })).error, 'VAULT_RULE');
    const win = (await v.call('get_time_window', { project_id: id })).data;
    assert.equal(win.kind, 'morpheus.chr_window/v1');
    assert.deepEqual(win.points.map(p => p.cid), ['point_0001', 'point_0010', 'chr_0001', 'chr_0003']);
    await v.call('questionnaire', { project_id: id, idempotency_key: v.key('q'), premise: 'x', approved_by_user: true });
    await v.call('complete_stage', { project_id: id, idempotency_key: v.key('s'), stage: 'brief', expected_stage_version: 0, approved_by_user: true });
    assert.equal((await v.call('complete_stage', { project_id: id, idempotency_key: v.key('s'), stage: 'story', expected_stage_version: await storyVersion(v, id), approved_by_user: true })).error, undefined);
  } finally { await v.s.close(); }
});

test('Level 1 chronology metadata survives graph writes and declared links navigate both directions', async () => {
  const v = await vaultStack();
  try {
    const id = await project(v, 'Chronology verification');
    const notes = [
      { id: 'span_main', level: 1, kind: 'span', title: 'Julie story', body: 'A photograph reveals a concealed history.', fields: { root: true, clock: 'world' } },
      { id: 'point_0001', level: 1, kind: 'point', title: 'Julie poses for a photograph', body: 'Julie is photographed fifty years earlier.',
        during: ['span_main'], fields: { chronology: { story_order: 1, source_order: 20, delivery_order: 2,
          evidence: [{ source_id: 'julie-screenplay', start: 440, end: 512, mode: 'evidence' }] } } },
      { id: 'point_0002', level: 1, kind: 'point', title: 'Bartender finds photograph', body: 'The bartender discovers the photograph.',
        during: ['span_main'], relates_to: ['point_0001'], fields: { chronology: { story_order: 2, source_order: 10, delivery_order: 1,
          evidence: [{ source_id: 'julie-screenplay', start: 100, end: 180, mode: 'extent' }] } } },
      { id: 'genre_thriller', level: 1, kind: 'genre', title: 'Thriller', body: 'Revelation and dread.' },
      { id: 'theme_identity', level: 1, kind: 'theme', title: 'Hidden identity', body: 'Appearances conceal history.' },
    ];
    const write = await v.call('run_graph_batch', { project_id: id, idempotency_key: v.key('chrono'), notes });
    assert.equal(write.error, undefined, write.message);
    const first = await v.node(id, 'point_0001');
    const second = await v.node(id, 'point_0002');
    assert.deepEqual(first.fields.chronology, notes[1].fields.chronology);
    assert.deepEqual(second.fields.chronology, notes[2].fields.chronology);
    const n1 = await v.call('vault_neighbors', { project_id: id, id: 'point_0001' });
    const n2 = await v.call('vault_neighbors', { project_id: id, id: 'point_0002' });
    assert.equal(n1.error, undefined, n1.message);
    assert.equal(n2.error, undefined, n2.message);
    assert.ok(n1.data.notes.some(n => n.id === 'point_0002'), 'inbound relation is navigable');
    assert.ok(n2.data.notes.some(n => n.id === 'point_0001'), 'outbound relation is navigable');
  } finally { await v.s.close(); }
});

test('Story Atom v2.0 35-node L1-L6 lens-per-layer pass graphs all 35 canonical kinds in chunks with full relationships', async () => {
  const v = await vaultStack();
  try {
    const id = await project(v, 'V2 Lens Orchestration');
    const LENS_PASSES = {
      1: [
        { id: 'span_main', level: 1, kind: 'span', title: 'The Crossing', body: 'Ren crosses the storm-struck strait to bring her brother home.', fields: { root: true, clock: 'world' } },
        { id: 'point_0001', level: 1, kind: 'point', title: 'Ren reaches the harbour', body: 'Ren arrives at the quay at dusk.', during: ['span_main'], fields: { chronology: { story_order: 1 } } },
        { id: 'point_0002', level: 1, kind: 'point', title: 'The storm breaks', body: 'The gale strikes mid-strait.', during: ['span_main'], fields: { chronology: { story_order: 2 } } },
        { id: 'time_root', level: 1, kind: 'time', title: 'World Time Axis', body: 'Chronological spine of the crossing.', fields: { root_span: 'span_main', chronological_order: ['point_0001', 'point_0002'] } },
        { id: 'space_strait', level: 1, kind: 'space', title: 'Harbour and Strait Topology', body: 'Enclosed stone harbour opening onto a 3-mile tidal strait.', during: ['span_main'], fields: { scale: 'city', ground_plane_rule: 'Sea-level tidal plane' } },
        { id: 'genre_sea', level: 1, kind: 'genre', title: 'Maritime survival drama', body: 'Weather as antagonist.', fields: { primary_genre: 'Drama', sub_genre: 'Maritime Survival' } },
        { id: 'theme_loyalty', level: 1, kind: 'theme', title: 'Loyalty outlives abandonment', body: 'Keeping faith with kin.', fields: { central_thesis: 'Duty to kin endures.' } },
      ],
      2: [
        { id: 'setting_harbour_coast', level: 2, kind: 'setting', title: 'Northern Tidal Strait', body: 'Cold basalt coast.', during: ['span_main'], depends_on: ['span_main', 'space_strait', 'genre_sea'] },
        { id: 'era_steam_sail', level: 2, kind: 'era', title: 'Late Sail Era', body: 'Oar, lugsail, and oil beacons.', during: ['span_main'], depends_on: ['span_main', 'setting_harbour_coast'] },
        { id: 'principles_tides', level: 2, kind: 'principles', title: 'The tide decides', body: 'No boat leaves against the ebb.', during: ['span_main'], depends_on: ['genre_sea', 'theme_loyalty', 'setting_harbour_coast'] },
        { id: 'tone_salt', level: 2, kind: 'tone', title: 'Salt and resolve', body: 'Weathered and unsentimental.', during: ['span_main'], depends_on: ['genre_sea', 'theme_loyalty'] },
        { id: 'story_time_present', level: 2, kind: 'story_time', title: 'Present Night Lane', body: 'Dusk-to-dawn crossing lane.', during: ['span_main'], depends_on: ['span_main'], fields: { lane_type: 'present', chronological_rank: 1, beat_ids: ['point_0001', 'point_0002'] } },
        { id: 'progression_crossing', level: 2, kind: 'progression', title: 'Storm compression', body: 'Slow burn tightening into real-time survival.', during: ['span_main'], depends_on: ['span_main', 'story_time_present', 'tone_salt'], fields: { pacing_enum: 'slow_burn', avg_tokens_per_beat: 180 } },
      ],
      3: [
        { id: 'world_strait_ports', level: 3, kind: 'world', title: 'Strait Charter Ports', body: 'Tide-locked ports.', during: ['span_main'], depends_on: ['setting_harbour_coast', 'era_steam_sail', 'principles_tides'] },
        { id: 'culture_harbour_runners', level: 3, kind: 'culture', title: 'Harbour Runners', body: 'Close-knit tidal boatmen.', during: ['span_main'], depends_on: ['world_strait_ports', 'era_steam_sail', 'principles_tides'] },
        { id: 'existence_human', level: 3, kind: 'existence', title: 'Coastal Humans', body: 'Cold-adapted coastal workers.', during: ['span_main'], depends_on: ['world_strait_ports', 'principles_tides'] },
        { id: 'advancement_storm_optics', level: 3, kind: 'advancement', title: 'Shutter Lanterns', body: 'Pressurized brass storm lanterns.', during: ['span_main'], depends_on: ['world_strait_ports', 'culture_harbour_runners', 'era_steam_sail', 'principles_tides'] },
        { id: 'event_storm', level: 3, kind: 'event', title: 'The Spring Gale', body: 'Gale collides with the ebb current.', at: ['point_0002'], depends_on: ['span_main', 'space_strait', 'story_time_present', 'world_strait_ports'] },
      ],
      4: [
        { id: 'character_ren', level: 4, kind: 'character', title: 'Ren', body: 'Seventeen, quick, stubborn.', at: ['point_0001', 'point_0002'], depends_on: ['existence_human', 'culture_harbour_runners', 'world_strait_ports'] },
        { id: 'location_harbour', level: 4, kind: 'location', title: 'Harbour Quay', body: 'Stone quays under a lighthouse.', at: ['point_0001'], depends_on: ['span_main', 'space_strait', 'setting_harbour_coast', 'era_steam_sail', 'world_strait_ports'] },
        { id: 'prop_lantern', level: 4, kind: 'prop', title: 'Storm Lantern', body: 'Brass shutter lantern.', at: ['point_0002'], depends_on: ['span_main', 'advancement_storm_optics', 'era_steam_sail', 'world_strait_ports', 'location_harbour'] },
        { id: 'faction_guild', level: 4, kind: 'faction', title: 'Pilots Guild', body: 'Port watchmen.', during: ['span_main'], depends_on: ['culture_harbour_runners', 'world_strait_ports', 'character_ren'] },
        { id: 'narrative_crossing', level: 4, kind: 'narrative', title: 'Ren Crossing Thread', body: 'A-story crossing thread.', during: ['span_main'], depends_on: ['theme_loyalty', 'event_storm', 'character_ren'] },
        { id: 'information_signal_code', level: 4, kind: 'information', title: 'Two-Flash Signal', body: 'Two amber flashes mark the leeward cove.', at: ['point_0001', 'point_0002'], depends_on: ['event_storm', 'character_ren', 'narrative_crossing'] },
      ],
      5: [
        { id: 'goal_rescue_brother', level: 5, kind: 'goal', title: 'Rescue brother', body: 'Row across the strait.', during: ['span_main'], depends_on: ['character_ren', 'narrative_crossing', 'information_signal_code'] },
        { id: 'conflict_crossing_gale', level: 5, kind: 'conflict', title: 'Ren vs Gale', body: 'Ebb current and squall.', at: ['point_0002'], depends_on: ['goal_rescue_brother', 'character_ren', 'principles_tides', 'event_storm'] },
        { id: 'arc_ren_steadfast', level: 5, kind: 'arc', title: 'Tested Fidelity', body: 'Holds course against the gale.', during: ['span_main'], depends_on: ['character_ren', 'theme_loyalty', 'conflict_crossing_gale', 'goal_rescue_brother'] },
        { id: 'plot_main', level: 5, kind: 'plot', title: 'Chronological telling', body: 'Straight telling.', during: ['span_main'], depends_on: ['narrative_crossing', 'story_time_present', 'event_storm', 'conflict_crossing_gale'], fields: { steps: [{ point: 'point_0001' }, { point: 'point_0002' }] } },
        { id: 'perspective_audience', level: 5, kind: 'perspective', title: 'Close third with Ren', body: 'Inside the lantern circle.', at: ['point_0001', 'point_0002'], depends_on: ['character_ren', 'information_signal_code', 'plot_main'], fields: { holder: 'audience' } },
        { id: 'narrator_camera_eye', level: 5, kind: 'narrator', title: 'Observational lens', body: 'Immediate non-diegetic eye.', during: ['span_main'], depends_on: ['perspective_audience', 'tone_salt', 'character_ren'] },
        { id: 'relationship_ren_guild', level: 5, kind: 'relationship', title: 'Ren and Guild', body: 'Defiant runner.', during: ['span_main'], depends_on: ['character_ren', 'faction_guild', 'conflict_crossing_gale'] },
        { id: 'motifs_shutter_lamp', level: 5, kind: 'motifs', title: 'Amber Storm Lantern', body: 'Kept faith against black water.', at: ['point_0001', 'point_0002'], depends_on: ['theme_loyalty', 'prop_lantern', 'location_harbour', 'narrative_crossing'] },
        { id: 'character_interior_ren_storm', level: 5, kind: 'character_interior', title: 'Suppressed terror', body: 'Counts oar strokes against wave period.', at: ['point_0002'], depends_on: ['character_ren', 'information_signal_code', 'arc_ren_steadfast', 'conflict_crossing_gale', 'relationship_ren_guild'] },
      ],
      6: [
        { id: 'color_storm_amber', level: 6, kind: 'color', title: 'Slate and Amber', body: 'Slate water and 2200K oil flame.', during: ['span_main'], depends_on: ['tone_salt', 'setting_harbour_coast', 'motifs_shutter_lamp'] },
        { id: 'media_style_main', level: 6, kind: 'media_style', title: 'Soft-light live action', body: '35mm coastal cinematography.', during: ['span_main'], depends_on: ['genre_sea', 'tone_salt', 'era_steam_sail'], fields: { style_id: 'live_soft_light' } },
        { id: 'sound_storm_strait', level: 6, kind: 'sound', title: 'Thole-pins and surf', body: 'Creaking ash oars.', at: ['point_0002'], depends_on: ['event_storm', 'setting_harbour_coast', 'tone_salt'] },
        { id: 'ambience_strait_squall', level: 6, kind: 'ambience', title: 'Horizontal spray', body: 'Salt spray across gunwales.', at: ['point_0002'], depends_on: ['setting_harbour_coast', 'location_harbour', 'span_main'] },
        { id: 'wardrobe_ren_oilskin', level: 6, kind: 'wardrobe', title: 'Ren in oilskin', body: 'Tarred oilskin coat.', at: ['point_0002'], depends_on: ['character_ren', 'culture_harbour_runners', 'era_steam_sail', 'event_storm'], fields: { wardrobe: { top: 'oilskin coat' } } },
        { id: 'camera_0002_bow', level: 6, kind: 'camera', title: 'Low handheld bow MCU', body: '35mm low angle from bow.', at: ['point_0002'], depends_on: ['space_strait', 'location_harbour', 'perspective_audience', 'narrator_camera_eye', 'tone_salt'] },
        { id: 'movement_0002_ren', level: 6, kind: 'movement', title: 'Ren hauls port oar', body: 'Plants right boot and hauls port stroke.', at: ['point_0002'], depends_on: ['character_ren', 'space_strait', 'location_harbour', 'event_storm', 'goal_rescue_brother'], fields: { actor: 'character_ren', sequence: 1 } },
        { id: 'dialogue_0002_ren', level: 6, kind: 'dialogue', title: 'Ren: Hold the line', body: 'Hold the line!', at: ['point_0002'], depends_on: ['character_ren', 'relationship_ren_guild', 'goal_rescue_brother', 'conflict_crossing_gale', 'information_signal_code', 'character_interior_ren_storm'], relates_to: ['movement_0002_ren'], fields: { speaker: 'character_ren', sequence: 2 } },
        { id: 'narrative_voice_main', level: 6, kind: 'narrative_voice', title: 'Terse maritime parataxis', body: 'Short concrete clauses.', during: ['span_main'], depends_on: ['narrator_camera_eye', 'perspective_audience', 'tone_salt', 'character_interior_ren_storm'] },
      ],
    };
    for (let level = 1; level <= 6; level++) {
      const pack = await v.call('vault_pack', { project_id: id, level });
      assert.equal(pack.error, undefined, pack.message);
      assert.equal(pack.data.level, level);
      const batch = await writeLevel(v, id, level, LENS_PASSES[level]);
      assert.equal(batch.error, undefined, batch.message);
      const done = await confirm(v, id, level);
      assert.equal(done.error, undefined, done.message);
    }
    const state = (await v.call('get_project_state', { project_id: id })).data;
    assert.equal(state.levels.filter(l => l.status === 'confirmed').length, 6);
    assert.equal(state.counts.nodes, 42);
    const kindRows = (await v.s.db.query('select distinct type from public.mwcp_story_nodes where project_id=$1', [id])).rows;
    const savedTypes = new Set(kindRows.map(r => r.type));
    for (const note of Object.values(LENS_PASSES).flat()) assert.ok(savedTypes.has(note.kind), note.kind);
    const beat = (await v.call('vault_at_time', { project_id: id, time: 'point_0002', entity: 'character_ren' })).data;
    assert.equal(beat.spine.complete, true);
    assert.deepEqual(beat.spine.dialogue.map(d => d.id), ['dialogue_0002_ren']);
    assert.deepEqual(beat.spine.movement.map(m => m.id), ['movement_0002_ren']);
  } finally { await v.s.close(); }
});

test('deterministic 25-token temporal slicing generates simple time_1, time_2 points and anchors upper levels', async () => {
  const sourceText = 'Ren arrived at the harbour before dusk. The basalt quays were slick with freezing spray as the storm began to tighten across the strait. ' +
    'She hauled the heavy wooden ash oar into the rowlock, checking the leather collar twice. A shuttered brass lantern sat on the floorboards, unlit, cold, and smelling of whale oil. ' +
    'The watchman shouted from the lighthouse tower that no boat leaves against the ebb, but Ren shoved off into the black water.';
  const { allTimeNotes, timePointNotes } = buildDeterministicTimeNodes(sourceText, { spanId: 'span_main' });
  assert.ok(timePointNotes.length >= 2);
  assert.equal(timePointNotes[0].id, 'time_1');
  assert.equal(timePointNotes[0].fields.slice_id, 'T1');
  assert.equal(timePointNotes[1].id, 'time_2');
  assert.equal(timePointNotes[1].fields.slice_id, 'T2');

  const v = await vaultStack();
  try {
    const id = await project(v, 'Deterministic Slicing Test');
    const rootSpan = { id: 'span_main', level: 1, kind: 'span', title: 'Crossing', body: 'Ren crosses the strait.', fields: { root: true, clock: 'world' } };
    const genre = { id: 'genre_sea', level: 1, kind: 'genre', title: 'Maritime Drama', body: 'Survival drama.' };
    const theme = { id: 'theme_loyalty', level: 1, kind: 'theme', title: 'Loyalty', body: 'Fidelity to kin.' };
    const space = { id: 'space_strait', level: 1, kind: 'space', title: 'Strait', body: 'Harbour topology.', during: ['span_main'] };

    // Level 1: Deterministic time nodes pre-populate the time floor + single L1 agent pass for theme, genre, space, span
    const l1Batch = await v.call('run_graph_batch', { project_id: id, idempotency_key: v.key('l1'), notes: [rootSpan, genre, theme, space, ...allTimeNotes] });
    assert.equal(l1Batch.error, undefined, l1Batch.message);
    const c1 = await confirm(v, id, 1);
    assert.equal(c1.error, undefined, c1.message);

    // Level 2 (R2): Points to the deterministic time points that showcase them
    const setting = { id: 'setting_harbour', level: 2, kind: 'setting', title: 'Basalt Harbour', body: 'Cold basalt coast.', at: ['time_1'], depends_on: ['span_main', 'space_strait', 'genre_sea'] };
    const l2Batch = await v.call('run_graph_batch', { project_id: id, idempotency_key: v.key('l2'), notes: [setting] });
    assert.equal(l2Batch.error, undefined, l2Batch.message);
    const c2 = await confirm(v, id, 2);
    assert.equal(c2.error, undefined, c2.message);

    // Verify time resolution via vault_at_time on time_1
    const atTime1 = (await v.call('vault_at_time', { project_id: id, time: 'time_1' })).data;
    assert.ok(atTime1.notes.some(n => n.id === 'time_1'));
    assert.ok(atTime1.notes.some(n => n.id === 'setting_harbour'));
  } finally { await v.s.close(); }
});
