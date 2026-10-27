import test from 'node:test';
import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import { devOpen, devRequestAllowed, isLoopbackUrl } from '../../service/sa/dev-local.mjs';
import { previewUrlOk } from '../../service/sdk/graph-media.mjs';
import { createApp } from '../../service/app.mjs';
import { createStore } from '../../service/sa/store/index.mjs';

const req = ({ addr = '127.0.0.1', host = 'localhost:3216', origin } = {}) => ({ socket: { remoteAddress: addr }, headers: { host, ...(origin === undefined ? {} : { origin }) } });

test('dev mode is tokenless local dev only', () => {
  assert.equal(devOpen({ SA_DEV_USER: 'user_dev' }), true);
  assert.equal(devOpen({ SA_DEV_USER: 'user_dev', SERVICE_TOKEN: 'x' }), false);
  assert.equal(devOpen({}), false);
});

test('a dev request is served only from this machine: loopback peer, loopback Host, no Origin or a loopback one', () => {
  assert.equal(devRequestAllowed(req()), true);
  assert.equal(devRequestAllowed(req({ addr: '::1', host: '[::1]:3216' })), true);
  assert.equal(devRequestAllowed(req({ origin: 'http://localhost:5911' })), true);
  assert.equal(devRequestAllowed(req({ addr: '192.168.1.20' })), false, 'another machine on the network');
  assert.equal(devRequestAllowed(req({ host: 'attacker.example:3216' })), false, 'DNS rebinding');
  assert.equal(devRequestAllowed(req({ origin: 'https://attacker.example' })), false, 'another website');
  assert.equal(devRequestAllowed(req({ origin: 'null' })), false, 'an opaque origin');
});

test('preview URLs: https always; a loopback http URL only in local dev', () => {
  assert.equal(previewUrlOk('https://cdn.example/a.webp'), true);
  assert.equal(previewUrlOk('http://localhost:3217/dev-storage/a.png'), false);
  assert.equal(previewUrlOk('http://localhost:3217/dev-storage/a.png', { localPreviews: true }), true);
  assert.equal(previewUrlOk('http://example.com/a.png', { localPreviews: true }), false);
  assert.equal(previewUrlOk('javascript:alert(1)', { localPreviews: true }), false);
  assert.equal(isLoopbackUrl('http://127.0.0.1:1/x'), true);
  assert.equal(isLoopbackUrl('http://localhost.attacker.example/x'), false);
});

test('a tokenless dev service refuses a request from another website with 403', async () => {
  const store = createStore({}, { log: () => {} });
  const server = createServer(createApp({ store, env: { SA_DEV_USER: 'user_dev' } }));
  await new Promise(r => server.listen(0, '127.0.0.1', r));
  const url = `http://127.0.0.1:${server.address().port}/mcp`;
  try {
    const body = JSON.stringify({ jsonrpc: '2.0', id: 1, method: 'tools/list' });
    const evil = await fetch(url, { method: 'POST', headers: { 'content-type': 'application/json', origin: 'https://attacker.example' }, body });
    assert.equal(evil.status, 403);
    const local = await fetch(url, { method: 'POST', headers: { 'content-type': 'application/json', origin: 'http://localhost:5911' }, body });
    assert.notEqual(local.status, 403);
  } finally { server.close(); }
});

test('a detail edit keeps a node\'s base picture (rebase link) current; other pictures of the node go stale', async () => {
  const { markMediaStale } = await import('../../service/sa/stale.mjs');
  const rows = new Map();
  const node = { id: 'character_a', project_id: 'p', media: [
    { link_id: 'l1', role: 'icon', media_id: 'm1', rebase: true, stale: false },
    { link_id: 'l2', role: 'sheet', media_id: 'm2', rebase: false, stale: false },
  ] };
  rows.set('character_a', node);
  const store = {
    list: async table => (table === 'sa_nodes' ? [...rows.values()] : []),
    update: async (table, key, patch) => { const r = { ...rows.get(key.id), ...patch }; rows.set(key.id, r); return r; },
  };
  await markMediaStale(store, 'p', ['character_a'], 'changed', { keep: l => l.rebase === true });
  const media = rows.get('character_a').media;
  assert.equal(media.find(l => l.link_id === 'l1').stale, false, 'the base picture stays');
  assert.equal(media.find(l => l.link_id === 'l2').stale, true, 'a picture made from the old details goes stale');
});

// EJ: the picture is the source; the look's words are read from it. A change to a media style's words never makes its pictures stale,
// and linking the same picture again (Morpheus hands the same link) makes a stale one current again.
test('a media style keeps its style reference and clean pick when its words change; the same link handed again is current again', async () => {
  const { updateNode } = await import('../../service/sa/nodes.mjs');
  const { linkMedia } = await import('../../service/sa/media.mjs');
  const store = createStore({}, { log: () => {} });
  const P = 'project_look_words';
  const M = c => 'media_' + c.repeat(32);
  await store.insert('sa_nodes', { project_id: P, id: 'media_style_look', kind: 'media_style', level: 6, name: 'Look', fields: { style_line: 'plain' }, version: 1, media: [
    { link_id: 'link_' + 'a'.repeat(32), node: 'media_style_look', media_id: M('a'), role: 'style_ref', rebase: false, stale: false },
    { link_id: 'link_' + 'b'.repeat(32), node: 'media_style_look', media_id: M('b'), role: 'reference', rebase: false, stale: false },
    { link_id: 'link_' + 'c'.repeat(32), node: 'media_style_look', media_id: M('c'), role: 'cover', rebase: false, stale: false },
  ] });
  await updateNode(store, { project_id: P, id: 'media_style_look', expected_version: 1, patch: { fields: { style_line: 'warm film photograph' } } });
  let media = (await store.get('sa_nodes', { project_id: P, id: 'media_style_look' })).media;
  assert.deepEqual(media.map(l => [l.role, Boolean(l.stale)]), [['style_ref', false], ['reference', false], ['cover', true]]);
  // A stale clean pick, handed again with its link id, is current again; a replaced one would stay replaced.
  await store.update('sa_nodes', { project_id: P, id: 'media_style_look' }, { media: media.map(l => (l.role === 'reference' ? { ...l, stale: true } : l)) });
  const again = await linkMedia(store, { project_id: P, link_id: 'link_' + 'b'.repeat(32), node: 'media_style_look', media_id: M('b'), role: 'reference' });
  assert.equal(again.refreshed, true);
  media = (await store.get('sa_nodes', { project_id: P, id: 'media_style_look' })).media;
  assert.equal(media.find(l => l.role === 'reference').stale, false);
  assert.equal(media.length, 3, 'no second link');
});

test('a replaced style reference handed again is current again and replaces the newer one (newest request wins, as in Morpheus Wire)', async () => {
  const { linkMedia } = await import('../../service/sa/media.mjs');
  const store = createStore({}, { log: () => {} });
  const P = 'project_look_again';
  const M = c => 'media_' + c.repeat(32), L = c => 'link_' + c.repeat(32);
  await store.insert('sa_projects', { id: P, name: 'x' });
  await store.insert('sa_nodes', { project_id: P, id: 'media_style_look', kind: 'media_style', level: 6, name: 'Look', fields: {}, version: 1, media: [
    { link_id: L('a'), node: 'media_style_look', media_id: M('a'), role: 'style_ref', rebase: false, stale: false, superseded: true },
    { link_id: L('b'), node: 'media_style_look', media_id: M('b'), role: 'style_ref', rebase: false, stale: false },
  ] });
  const again = await linkMedia(store, { project_id: P, link_id: L('a'), node: 'media_style_look', media_id: M('a'), role: 'style_ref' });
  assert.equal(again.refreshed, true);
  const media = (await store.get('sa_nodes', { project_id: P, id: 'media_style_look' })).media;
  assert.deepEqual(media.map(l => [l.media_id, Boolean(l.superseded)]), [[M('b'), true], [M('a'), false]]);
});

test('a person picture handed again as the base becomes the base, so later words on the record never make it stale', async () => {
  const { linkMedia } = await import('../../service/sa/media.mjs');
  const { updateNode } = await import('../../service/sa/nodes.mjs');
  const store = createStore({}, { log: () => {} });
  const P = 'project_base_again';
  const M = 'media_' + 'd'.repeat(32), L = 'link_' + 'd'.repeat(32);
  await store.insert('sa_projects', { id: P, name: 'x' });
  await store.insert('sa_nodes', { project_id: P, id: 'character_ada', kind: 'characters', level: 4, name: 'Ada', fields: {}, version: 1, media: [
    { link_id: L, node: 'character_ada', media_id: M, role: 'reference', rebase: false, stale: true, stale_reason: 'changed' }] });
  const again = await linkMedia(store, { project_id: P, link_id: L, node: 'character_ada', media_id: M, role: 'reference', rebase: true });
  assert.equal(again.refreshed, true);
  await updateNode(store, { project_id: P, id: 'character_ada', expected_version: 1, patch: { fields: { appearance: 'From the picture: tall.' } } });
  const link = (await store.get('sa_nodes', { project_id: P, id: 'character_ada' })).media[0];
  assert.deepEqual([link.rebase, Boolean(link.stale)], [true, false]);
});
