import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { CALL_ALLOW, callAllowed } from './allow.mjs';
import { FORBIDDEN, LINK_ROLES, TOOLS, linkKey, runTool } from './tools.mjs';
import { mediaTools } from './media.mjs';
import { createMemoryStore } from './store.mjs';

const P = 'project_julie_opening';
const N = 'node_story_atom_7';
const MEDIA = 'media_' + 'a'.repeat(32);
const TP = 'time_point_0012';
const ok = data => ({ structuredContent: data, content: [{ type: 'text', text: JSON.stringify(data) }] });

// Chat ctx whose morpheus(native, args) records the native name it was given, as the chat tool path calls it.
function chatCtx() {
  const calls = [];
  return {
    calls,
    ctx: {
      person: { id: 'u1' }, project: P, store: null, idempotencyKey: () => 'studio_fixed',
      // link reads only the target record (the safety check of a picture on a person); this one is a place.
      async sa(name, args) {
        if (name === 'story_atom_node') return ok({ node: { id: args.node, kind: 'locations', name: 'A place', fields: {} } });
        throw new Error('sa must not be called by link except to read the target');
      },
      async morpheus(native, args) { calls.push([native, args]); return ok({ linked: true }); },
    },
  };
}

// A person-scoped MCP stand-in for mediaTools: sdk lists morpheus_* tools, mw lists native ones.
function fakeMcp({ sdkTools = [], mwTools = [] } = {}) {
  const log = [];
  const make = (service, list) => ({ tools: list.map(name => ({ name })), call: async (name, args) => { log.push([service, name, args]); return ok({ service, name }); } });
  const services = { sdk: make('sdk', sdkTools), mw: make('mw', mwTools), sa: make('sa', []) };
  return { log, mcp: async (_person, service) => services[service] };
}

test('linkKey: sha256 of project|node|media|role|time_point, 24 hex chars after link_', () => {
  const key = linkKey(P, N, MEDIA, 'frame', TP);
  const want = 'link_' + createHash('sha256').update([P, N, MEDIA, 'frame', TP].join('|')).digest('hex').slice(0, 24);
  assert.equal(key, want);
  assert.match(key, /^link_[0-9a-f]{24}$/);
});

test('linkKey: same inputs give the same key; any changed field gives a different key; absent time point is empty', () => {
  assert.equal(linkKey(P, N, MEDIA, 'icon', undefined), linkKey(P, N, MEDIA, 'icon', null));
  assert.equal(linkKey(P, N, MEDIA, 'icon'), linkKey(P, N, MEDIA, 'icon', ''));
  assert.equal(linkKey(P, N, MEDIA, 'icon'), linkKey(P, N, MEDIA, 'icon'));
  const base = linkKey(P, N, MEDIA, 'state', TP);
  assert.notEqual(base, linkKey('project_other', N, MEDIA, 'state', TP));
  assert.notEqual(base, linkKey(P, 'node_other', MEDIA, 'state', TP));
  assert.notEqual(base, linkKey(P, N, 'media_' + 'b'.repeat(32), 'state', TP));
  assert.notEqual(base, linkKey(P, N, MEDIA, 'frame', TP));
  assert.notEqual(base, linkKey(P, N, MEDIA, 'state', 'time_point_0013'));
});

test('link: valid input calls link_node_media once with the deterministic key and the project', async () => {
  const { ctx, calls } = chatCtx();
  const r = await runTool(ctx, 'media', JSON.stringify({ action: 'link', media_id: MEDIA, node: N, role: 'icon', label: 'Base look' }));
  assert.equal(r.ok, true);
  assert.equal(calls.length, 1);
  assert.equal(calls[0][0], 'link_node_media');
  assert.deepEqual(calls[0][1], { project_id: P, media_id: MEDIA, node: N, role: 'icon', label: 'Base look', idempotency_key: linkKey(P, N, MEDIA, 'icon', undefined) });
  assert.equal('time_point' in calls[0][1], false, 'absent time point is not sent');
  assert.equal('workspace_id' in calls[0][1], false);
});

test('link: frame needs a time point and sends it; key includes it', async () => {
  const { ctx, calls } = chatCtx();
  const missing = await runTool(ctx, 'media', JSON.stringify({ action: 'link', media_id: MEDIA, node: N, role: 'frame' }));
  assert.deepEqual(missing, { ok: false, data: { error: 'time_point_required_for_frame' } });
  assert.equal(calls.length, 0, 'nothing is sent when the input is refused');
  const r = await runTool(ctx, 'media', JSON.stringify({ action: 'link', media_id: MEDIA, node: N, role: 'frame', time_point: TP, workspace_id: 'ws_1' }));
  assert.equal(r.ok, true);
  assert.equal(calls[0][1].time_point, TP);
  assert.equal(calls[0][1].workspace_id, 'ws_1');
  assert.equal(calls[0][1].idempotency_key, linkKey(P, N, MEDIA, 'frame', TP));
});

test('link: coded errors for missing media_id, node and role', async () => {
  const { ctx, calls } = chatCtx();
  assert.deepEqual(await runTool(ctx, 'media', JSON.stringify({ action: 'link', node: N, role: 'icon' })), { ok: false, data: { error: 'media_id_required' } });
  assert.deepEqual(await runTool(ctx, 'media', JSON.stringify({ action: 'link', media_id: MEDIA, role: 'icon' })), { ok: false, data: { error: 'node_required' } });
  assert.deepEqual(await runTool(ctx, 'media', JSON.stringify({ action: 'link', media_id: MEDIA, node: N })), { ok: false, data: { error: 'role_required' } });
  assert.equal(calls.length, 0);
});

test('link: schema refuses bad media id, time point, role and an empty node', async () => {
  const { ctx, calls } = chatCtx();
  const bad = [
    { action: 'link', media_id: 'media_XYZ', node: N, role: 'icon' },
    { action: 'link', media_id: MEDIA, node: N, role: 'state_of_mind' },
    { action: 'link', media_id: MEDIA, node: '', role: 'icon' },
    { action: 'link', media_id: MEDIA, node: '   ', role: 'icon' },
    { action: 'link', media_id: MEDIA, node: 'Hero Node', role: 'icon' },
    { action: 'link', media_id: MEDIA, node: 'n'.repeat(161), role: 'icon' },
    { action: 'link', media_id: MEDIA, node: N, role: 'icon', workspace_id: 'Bad WS' },
    { action: 'link', media_id: MEDIA, node: N, role: 'icon', workspace_id: 'w'.repeat(161) },
    { action: 'link', media_id: MEDIA, node: N, role: 'icon', label: '' },
    { action: 'link', media_id: MEDIA, node: N, role: 'icon', label: 'x'.repeat(101) },
    { action: 'link', media_id: MEDIA, node: N, role: 'icon', approve: true },
    { action: 'link', media_id: MEDIA, node: N, role: 'icon', rebase: 'yes' },
  ];
  for (const args of bad) {
    const r = await runTool(ctx, 'media', JSON.stringify(args));
    assert.equal(r.ok, false, JSON.stringify(args));
    assert.equal(r.data.error, 'invalid_arguments', JSON.stringify(args));
  }
  assert.equal(calls.length, 0);
});

test('link: role enum is exactly the live Morpheus link_node_media roles', () => {
  assert.deepEqual(LINK_ROLES, ['reference', 'icon', 'state', 'sheet', 'frame', 'clip', 'comic_page', 'cover', 'style_ref', 'audio_track', 'voiceover', 'assembly']);
  const media = TOOLS.find(t => t.name === 'media');
  assert.deepEqual(media.params.properties.role.enum, LINK_ROLES);
  assert.deepEqual(media.params.properties.action.enum, ['list', 'delivery', 'link', 'import_workspace', 'ground', 'edit_image', 'custom_world', 'custom_scene']);
  assert.match(media.params.properties.role.description, /icon = base picture \(never a state\)/);
  assert.match(media.params.properties.role.description, /state = another look\./);
  assert.match(media.params.properties.role.description, /frame = time point frame\./);
  assert.match(media.description, /never say ids/i);
});

test('link: node and workspace_id accept live-schema ids; node pattern rejects capitals and spaces', async () => {
  const { ctx, calls } = chatCtx();
  const r = await runTool(ctx, 'media', JSON.stringify({ action: 'link', media_id: MEDIA, node: 'hero_face_2', role: 'icon', workspace_id: 'ws_main_cut' }));
  assert.equal(r.ok, true);
  assert.equal(calls[0][1].node, 'hero_face_2');
  assert.equal(calls[0][1].workspace_id, 'ws_main_cut');
  assert.equal((await runTool(ctx, 'media', JSON.stringify({ action: 'link', media_id: MEDIA, node: 'Hero', role: 'icon' }))).data.error, 'invalid_arguments');
  assert.equal(calls.length, 1);
});

test('import_workspace: sends the arguments Morpheus import_workspace_media takes', async () => {
  const { ctx, calls } = chatCtx();
  const r = await runTool(ctx, 'media', JSON.stringify({ action: 'import_workspace', media_id: MEDIA, node: 'time_point_0001', role: 'frame', time_point: 'time_point_0001', workspace_id: 'ws_trailer', from_workspace_id: 'ws_film' }));
  assert.equal(r.ok, true);
  assert.equal(calls[0][0], 'import_workspace_media');
  const { project_id, idempotency_key, ...sent } = calls[0][1];
  assert.ok(project_id && idempotency_key);
  assert.deepEqual(sent, { workspace_id: 'ws_trailer', source_workspace_id: 'ws_film', media_id: MEDIA, node: 'time_point_0001', role: 'frame', time_point: 'time_point_0001' });
  const missing = await runTool(ctx, 'media', JSON.stringify({ action: 'import_workspace', workspace_id: 'ws_trailer', from_workspace_id: 'ws_film' }));
  assert.equal(missing.ok, false);
  assert.equal(calls.length, 1);
});

test('link: time point sub-id is refused with a coded error before any call', async () => {
  const { ctx, calls } = chatCtx();
  const sub = 'time_point_0012_02';
  assert.deepEqual(await runTool(ctx, 'media', JSON.stringify({ action: 'link', media_id: MEDIA, node: N, role: 'frame', time_point: sub })), { ok: false, data: { error: 'time_point_sub_id_not_supported' } });
  assert.deepEqual(await runTool(ctx, 'media', JSON.stringify({ action: 'link', media_id: MEDIA, node: sub, role: 'icon' })), { ok: false, data: { error: 'time_point_sub_id_not_supported' } });
  assert.deepEqual(await runTool(ctx, 'media', JSON.stringify({ action: 'link', media_id: MEDIA, node: N, role: 'icon', time_point: 'tp_1' })), { ok: false, data: { error: 'time_point_invalid' } });
  assert.equal(calls.length, 0, 'no call reaches Morpheus for a sub-id');
});

test('link: frame uses the node as its time point when time_point is missing; errors when neither is a time point', async () => {
  const { ctx, calls } = chatCtx();
  const r = await runTool(ctx, 'media', JSON.stringify({ action: 'link', media_id: MEDIA, node: TP, role: 'frame' }));
  assert.equal(r.ok, true);
  assert.equal(calls[0][1].node, TP);
  assert.equal(calls[0][1].time_point, TP, 'time point is sent as the node');
  assert.equal(calls[0][1].idempotency_key, linkKey(P, TP, MEDIA, 'frame', TP));
  // Node is a time point and time_point is given: both are sent as given.
  await runTool(ctx, 'media', JSON.stringify({ action: 'link', media_id: MEDIA, node: TP, role: 'frame', time_point: 'time_point_0013' }));
  assert.equal(calls[1][1].time_point, 'time_point_0013');
  // Neither a time point: refused before any call.
  assert.deepEqual(await runTool(ctx, 'media', JSON.stringify({ action: 'link', media_id: MEDIA, node: N, role: 'frame' })), { ok: false, data: { error: 'time_point_required_for_frame' } });
  assert.equal(calls.length, 2);
});

test('link: rebase is sent only when true', async () => {
  const { ctx, calls } = chatCtx();
  await runTool(ctx, 'media', JSON.stringify({ action: 'link', media_id: MEDIA, node: N, role: 'icon', rebase: true }));
  assert.equal(calls[0][1].rebase, true);
  await runTool(ctx, 'media', JSON.stringify({ action: 'link', media_id: MEDIA, node: N, role: 'icon', rebase: false }));
  assert.equal('rebase' in calls[1][1], false);
  await runTool(ctx, 'media', JSON.stringify({ action: 'link', media_id: MEDIA, node: N, role: 'icon' }));
  assert.equal('rebase' in calls[2][1], false);
  const media = TOOLS.find(t => t.name === 'media');
  assert.equal(media.params.properties.rebase.type, 'boolean');
  assert.match(media.params.properties.rebase.description, /replaces base look/);
});

test('link: project comes from the open project, or fails with project_id_required', async () => {
  const { ctx, calls } = chatCtx();
  await runTool(ctx, 'media', JSON.stringify({ action: 'link', media_id: MEDIA, node: N, role: 'cover' }));
  assert.equal(calls[0][1].project_id, P);
  const none = { ...ctx, project: null };
  const r = await runTool(none, 'media', JSON.stringify({ action: 'link', media_id: MEDIA, node: N, role: 'cover' }));
  assert.equal(r.ok, false);
  assert.match(r.data.error, /^project_id_required/);
});

test('list and delivery are unchanged: link-only fields are not sent to list_media', async () => {
  const { ctx, calls } = chatCtx();
  await runTool(ctx, 'media', JSON.stringify({ action: 'list', limit: 5 }));
  assert.deepEqual(calls[0], ['list_media', { project_id: P, limit: 5 }]);
  await runTool(ctx, 'media', JSON.stringify({ action: 'delivery', media_id: MEDIA }));
  assert.deepEqual(calls[1], ['get_media_delivery', { project_id: P, media_id: MEDIA }]);
});

test('wiring: chat link goes to the SDK tool morpheus_link_node_media when the SDK lists it', async () => {
  const { mcp, log } = fakeMcp({ sdkTools: ['morpheus_link_node_media'], mwTools: ['link_node_media'] });
  const tools = mediaTools({ id: 'u1' }, mcp);
  const { ctx } = chatCtx();
  ctx.morpheus = (native, args) => tools.call(native, args);
  const r = await runTool(ctx, 'media', JSON.stringify({ action: 'link', media_id: MEDIA, node: N, role: 'sheet' }));
  assert.equal(r.ok, true);
  assert.equal(log.length, 1);
  assert.equal(log[0][0], 'sdk');
  assert.equal(log[0][1], 'morpheus_link_node_media');
  assert.equal(log[0][2].idempotency_key, linkKey(P, N, MEDIA, 'sheet:base', undefined), 'a sheet on a story record is its base');
});

test('wiring: falls back to Morpheus Wire native link_node_media when the SDK does not list it', async () => {
  const { mcp, log } = fakeMcp({ sdkTools: [], mwTools: ['link_node_media'] });
  const tools = mediaTools({ id: 'u1' }, mcp);
  const { ctx } = chatCtx();
  ctx.morpheus = (native, args) => tools.call(native, args);
  const r = await runTool(ctx, 'media', JSON.stringify({ action: 'link', media_id: MEDIA, node: N, role: 'icon' }));
  assert.equal(r.ok, true);
  assert.equal(log[0][0], 'mw');
  assert.equal(log[0][1], 'link_node_media');
});

// EJ: any picture the person picks goes to the story. A picked sketch (explore_id) is stored in Morpheus Wire first, then linked.
const EXPLORE = 'ex_0123456789ab';
test('link with explore_id: the sketch is uploaded through ctx.exploreMedia, then linked with the uploaded media id', async () => {
  const { ctx, calls } = chatCtx();
  const uploads = [];
  ctx.exploreMedia = async id => { uploads.push(id); return { media_id: MEDIA }; };
  const r = await runTool(ctx, 'media', JSON.stringify({ action: 'link', explore_id: EXPLORE, node: N, role: 'icon' }));
  assert.equal(r.ok, true, JSON.stringify(r));
  assert.deepEqual(uploads, [EXPLORE], 'one upload, of the picked sketch');
  assert.equal(calls.length, 1);
  assert.deepEqual(calls[0], ['link_node_media', { project_id: P, media_id: MEDIA, node: N, role: 'icon', idempotency_key: linkKey(P, N, MEDIA, 'icon', undefined) }]);
  // A bad id, no upload path, or an upload with no media id: refused with a coded error, and nothing is linked.
  const link = (c, explore_id = EXPLORE) => runTool(c, 'media', JSON.stringify({ action: 'link', explore_id, node: N, role: 'icon' }));
  assert.deepEqual(await link(ctx, 'ex_nope'), { ok: false, data: { error: 'explore_id_invalid' } });
  assert.deepEqual(await link({ ...ctx, exploreMedia: undefined }), { ok: false, data: { error: 'explore_link_unavailable' } });
  assert.deepEqual(await link({ ...ctx, exploreMedia: async () => ({}) }), { ok: false, data: { error: 'explore_upload_failed' } });
  assert.equal(calls.length, 1);
});

test('link by name while the story builds: the picture is held under its name (pictures), returns held, and links nothing yet', async () => {
  const { ctx, calls } = chatCtx();
  ctx.store = createMemoryStore();
  ctx.activeBuild = async () => ({ run_id: 'pg_1', project: P, status: 'running' });
  const r = await runTool(ctx, 'media', JSON.stringify({ action: 'link', media_id: MEDIA, name: 'Julie', role: 'icon' }));
  assert.equal(r.ok, true, JSON.stringify(r));
  assert.equal(r.data.held, true);
  assert.match(r.data.tell, /noted for Julie/);
  assert.equal(calls.length, 0, 'nothing reaches Morpheus while the story builds');
  const [note, ...rest] = await ctx.store.readHeld('u1', P);
  assert.equal(rest.length, 0);
  assert.equal(note.name, 'Julie');
  assert.deepEqual(note.fields, {});
  assert.deepEqual(note.pictures, [{ media_id: MEDIA, role: 'icon' }]);
  // The same picture again (any case, role defaulting to icon) stays one picture on the one note.
  await runTool(ctx, 'media', JSON.stringify({ action: 'link', media_id: MEDIA, name: 'julie' }));
  const again = await ctx.store.readHeld('u1', P);
  assert.equal(again.length, 1);
  assert.deepEqual(again[0].pictures, [{ media_id: MEDIA, role: 'icon' }]);
});

test('allowlist: link_node_media is NOT on the page /studio-api/call route, and is not forbidden on the chat path', () => {
  assert.equal(callAllowed('sdk', 'link_node_media'), false);
  assert.equal(callAllowed('sdk', 'morpheus_link_node_media'), false);
  assert.equal(CALL_ALLOW.sdk.includes('link_node_media'), false);
  assert.equal(FORBIDDEN.has('link_node_media'), false);
  assert.equal(FORBIDDEN.has('morpheus_link_node_media'), false);
});

test('link: a style reference goes to the story look node whatever node the chat named', async () => {
  const links = [], sas = [];
  const MEDIA_S = 'media_' + 'd'.repeat(32);
  const ctx = {
    project: 'project_one', person: { id: 'u1' }, conversationId: null,
    activeBuild: () => null,
    store: { readHeld: async () => [], writeHeld: async () => {} },
    sa: async (name, args) => {
      sas.push([name, args]);
      if (name === 'story_atom_find') return { structuredContent: { nodes: args.kind === 'media_style' ? [{ node: 'media_style_look', name: 'Look', kind: 'media_style' }] : [] } };
      if (name === 'story_atom_projects') return { structuredContent: { current_workspace_id: 'workspace_film', time_points: 4 } };
      return { structuredContent: {} };
    },
    morpheus: async (name, args) => { links.push([name, args]); return { structuredContent: { ok: true } }; },
  };
  const r = await runTool(ctx, 'media', JSON.stringify({ action: 'link', media_id: MEDIA_S, node: 'media_style', role: 'style_ref' }));
  assert.equal(r.ok, true, JSON.stringify(r.data));
  // The style reference is composed from the one picture (compose_style_sheet, a single picture), then linked.
  const composed = links.filter(([name]) => name === 'compose_style_sheet');
  assert.equal(composed.length, 1);
  assert.equal(composed[0][1].pictures.length, 1);
  const linked = links.filter(([name]) => name !== 'compose_style_sheet');
  assert.equal(linked.length, 1);
  assert.equal(linked[0][1].node, 'media_style_look');
  assert.equal(linked[0][1].role, 'style_ref');
  assert.equal(linked[0][1].workspace_id, 'workspace_film');
});

test('media list: each picture the person attached carries its file name', async () => {
  const A = 'media_' + 'a'.repeat(32), B = 'media_' + 'b'.repeat(32);
  const ctx = {
    project: 'project_one', person: { id: 'u1' },
    store: { readChat: async () => [{ role: 'user', content: 'this is the look', files: [{ id: 'att_0000000000000001', name: 'look.png', kind: 'image', media_id: A }] }] },
    morpheus: async () => ({ structuredContent: { media: [{ media_id: A, width: 10 }, { media_id: B, width: 20 }] } }),
  };
  const r = await runTool(ctx, 'media', JSON.stringify({ action: 'list' }));
  assert.equal(r.ok, true, JSON.stringify(r.data));
  const media = (r.data.media ?? r.data.structuredContent?.media);
  assert.equal(media.find(m => m.media_id === A).name, 'look.png');
  assert.equal(media.find(m => m.media_id === B).name, undefined);
});

test('link: any role onto a minor character is checked first, and a record that cannot be read is never linked', async () => {
  const linked = [];
  const base = { person: { id: 'u1' }, project: P, store: null, idempotencyKey: () => 'k', morpheus: async (n, a) => { linked.push(a); return ok({ linked: true }); } };
  const minor = { ...base, describePicture: async (_id, kind) => (kind === 'safety' ? 'SUGGESTIVE' : ''),
    sa: async name => (name === 'story_atom_node' ? ok({ node: { id: 'character_kid', kind: 'characters', name: 'Kid', fields: { appearance: 'Aged twelve.' } } }) : ok({})) };
  const r = await runTool(minor, 'media', JSON.stringify({ action: 'link', media_id: MEDIA, node: 'character_kid', role: 'cover' }));
  assert.equal((r.data?.structuredContent ?? r.data)?.refused, 'minor_picture', JSON.stringify(r.data));
  const unreadable = { ...base, sa: async () => { throw new Error('down'); } };
  const u = await runTool(unreadable, 'media', JSON.stringify({ action: 'link', media_id: MEDIA, node: 'character_kid', role: 'icon' }));
  assert.equal((u.data?.structuredContent ?? u.data)?.refused, 'unchecked', JSON.stringify(u.data));
  assert.equal(linked.length, 0);
});

test('link: a minor character\'s picture that passed the safety look carries the mark Morpheus Wire needs for image 3; an adult\'s carries none', async () => {
  const linked = [];
  const ctxFor = appearance => ({ person: { id: 'u1' }, project: P, store: null, idempotencyKey: () => 'k', describePicture: async (_id, kind) => (kind === 'safety' ? 'CLEAN' : ''),
    morpheus: async (n, a) => { linked.push(a); return ok({ linked: true }); },
    sa: async name => (name === 'story_atom_node' ? ok({ node: { id: 'character_kid', kind: 'characters', name: 'Kid', fields: { appearance } } }) : ok({})) });
  await runTool(ctxFor('Aged twelve.'), 'media', JSON.stringify({ action: 'link', media_id: MEDIA, node: 'character_kid', role: 'reference' }));
  await runTool(ctxFor('A woman of forty.'), 'media', JSON.stringify({ action: 'link', media_id: MEDIA, node: 'character_kid', role: 'reference' }));
  assert.deepEqual(linked.map(a => a.association_meta), [{ safety: 'clean' }, undefined]);
});

test('wave: a call with no wave name is the references wave, its names become record ids, and an unconfirmed story is asked first', async () => {
  const sent = [];
  let confirmed = false;
  const ctx = {
    person: { id: 'u1' }, project: P, store: null, idempotencyKey: () => 'k',
    sa: async (name, args) => {
      if (name === 'story_atom_projects') return ok({ story_confirmed: confirmed });
      if (name === 'story_atom_find') return ok({ nodes: args.kind === 'characters' && /ada/i.test(args.query) ? [{ node: 'character_ada', name: 'Ada', kind: 'characters' }] : [] });
      if (name === 'story_atom_node') return ok({ node: { id: args.node, kind: 'characters', name: 'Ada', fields: { appearance: 'A woman of thirty in a grey coat.', age: '30', wardrobe: 'grey coat' } } });
      return ok({});
    },
    morpheus: async (native, args) => { sent.push([native, args]); return ok({ items: [], estimate_credits: 0 }); },
  };
  // WP3: an unconfirmed story is advisory: the references card is still requested, with a story_not_confirmed warning.
  const first = await runTool(ctx, 'wave', JSON.stringify({ action: 'request_approval', include: ['Ada'] }));
  assert.equal(first.data.warnings[0].code, 'story_not_confirmed');
  assert.match(first.data.warnings[0].message, /confirm/);
  assert.equal(sent.length, 1);
  assert.equal(sent[0][1].wave, 'references');
  assert.deepEqual(sent[0][1].include, ['character_ada:']);
  confirmed = true;
  const second = await runTool(ctx, 'wave', JSON.stringify({ action: 'request_approval', include: ['Ada'] }));
  assert.equal(second.data.warnings, undefined);
  assert.equal(sent.length, 2);
  assert.equal(sent[1][1].wave, 'references');
  assert.deepEqual(sent[1][1].include, ['character_ada:']);
});

test('link: a reference with no picture named is the record\'s own icon', async () => {
  const sent = [];
  const ICON = 'media_' + 'c'.repeat(32);
  const ctx = {
    person: { id: 'u1' }, project: P, store: null, idempotencyKey: () => 'k',
    describePicture: async (_id, kind) => (kind === 'safety' ? 'CLEAN' : ''),
    sa: async (name, args) => {
      if (name === 'story_atom_find') return ok({ nodes: args.kind === 'characters' ? [{ node: 'character_ada', name: 'Ada', kind: 'characters' }] : [] });
      if (name === 'story_atom_node') return ok({ node: { id: 'character_ada', node: 'character_ada', kind: 'characters', name: 'Ada', fields: { appearance: 'A woman of thirty.' } }, media: [{ role: 'icon', media_id: ICON }] });
      if (name === 'story_atom_projects') return ok({ time_points: 4 });
      return ok({});
    },
    activeBuild: () => null,
    morpheus: async (native, args) => { sent.push([native, args]); return ok({ linked: true }); },
  };
  const r = await runTool(ctx, 'media', JSON.stringify({ action: 'link', name: 'Ada', role: 'reference' }));
  assert.equal(r.ok, true, JSON.stringify(r.data));
  assert.equal(sent.at(-1)[1].media_id, ICON);
  assert.equal(sent.at(-1)[1].role, 'reference');
});
