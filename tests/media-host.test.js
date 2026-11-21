import { test } from 'node:test';
import assert from 'node:assert/strict';
import { HOSTS, matchHost } from '../src/core/hosts.js';
import { negotiate } from '../src/core/router.js';
import { TOOLS, appOnlyAllowed, toolsFor } from '../src/core/tools/index.js';
import { mcpService, sdkService, stack } from './stack.js';
import { PROJECT } from './helpers.js';

const UPLOADS = ['reserve_media_upload', 'finalize_media_upload'];
const APP_TOOLS = ['select_media', 'refresh_media_preview'];
const ALL = ['projects:read', 'projects:write', 'media:read', 'media:write'];
const studio = (scopes = ALL, service = mcpService) => negotiate({ clientInfo: { name: 'morpheuswire-studio', version: '1' }, capabilities: {}, scopes, service });
const names = profile => toolsFor(profile).map(t => t.name);

test('the Studio is matched by its exact client name and lands as a chat surface', () => {
  const profile = studio();
  assert.deepEqual([profile.host, profile.surface, profile.tier], ['studio', 'chat_exposed', undefined]);
  assert.deepEqual(profile.allow_tools, UPLOADS);
  assert.equal(profile.signals[0], 'initialize');
  assert.equal(studio(ALL, sdkService).surface, 'chat_exposed', 'empty capabilities never make the Studio an inline app');
  assert.equal(matchHost('morpheuswire-studio').id, 'studio');
  assert.equal(matchHost('MorpheusWire-Studio').id, 'studio');
  assert.equal(matchHost('morpheuswire-studio-beta'), null, 'the match is anchored');
  assert.equal(matchHost('my-morpheuswire-studio'), null);
  assert.equal(HOSTS.find(h => h.id === 'studio').listed, false, 'the Studio is not offered in the connection catalog');
});

test('other hosts get no allow list, and the generic client gets none', () => {
  for (const host of HOSTS.filter(h => !['studio', 'claude', 'chatgpt'].includes(h.id))) assert.equal(host.allow, undefined, host.id);
  // Claude and ChatGPT hold bytes themselves: the two upload tools by name, nothing else app-only.
  for (const id of ['claude', 'chatgpt']) assert.deepEqual(HOSTS.find(h => h.id === id).allow, UPLOADS, id);
  assert.deepEqual(negotiate({ clientInfo: { name: 'some-agent' }, service: mcpService }).allow_tools, []);
  assert.deepEqual(negotiate({ clientInfo: { name: 'openai-mcp' }, service: mcpService }).allow_tools, UPLOADS);
  assert.deepEqual(negotiate({ clientInfo: { name: 'claude' }, service: mcpService }).allow_tools, UPLOADS);
  assert.deepEqual(negotiate({ hint: 'grok', service: mcpService }).allow_tools, []);
});

test('the Studio sees and can call the two upload tools, and nothing else app-only', () => {
  const list = names(studio());
  for (const name of UPLOADS) assert.ok(list.includes(name), 'missing ' + name);
  for (const name of APP_TOOLS) assert.ok(!list.includes(name), 'still listed: ' + name);
  assert.ok(appOnlyAllowed('reserve_media_upload', studio()));
  assert.ok(appOnlyAllowed('finalize_media_upload', studio()));
  assert.equal(appOnlyAllowed('select_media', studio()), false);
  assert.equal(appOnlyAllowed('refresh_media_preview', studio()), false);
});

test('the Studio needs media:write for the uploads, like any caller', () => {
  const readOnly = names(studio(['projects:read', 'media:read']));
  for (const name of UPLOADS) assert.ok(!readOnly.includes(name), 'read-only Studio lists ' + name);
});

test('generic and other chat hosts still cannot see or call the upload tools', () => {
  const generic = negotiate({ clientInfo: { name: 'some-agent' }, scopes: ALL, service: mcpService });
  const grok = negotiate({ hint: 'grok', scopes: ALL, service: mcpService });
  const cli = negotiate({ clientInfo: { name: 'claude-code' }, scopes: ALL, service: mcpService });
  for (const profile of [generic, grok, cli]) {
    for (const name of [...UPLOADS, ...APP_TOOLS]) {
      assert.equal(appOnlyAllowed(name, profile), false, profile.host + ' may call ' + name);
      assert.ok(!names(profile).includes(name), profile.host + ' lists ' + name);
    }
  }
});

test('the inline app still gets all four app-only tools', () => {
  const inline = { surface: 'inline_app', allow_tools: [] };
  for (const name of [...UPLOADS, ...APP_TOOLS]) assert.equal(appOnlyAllowed(name, inline), true, name);
});

test('the allow list changes nothing else: only the two upload tools move across to the Studio', () => {
  const studioNames = new Set(names(studio()));
  const genericNames = new Set(names(negotiate({ clientInfo: { name: 'some-agent' }, scopes: ALL, service: mcpService })));
  const extra = [...studioNames].filter(n => !genericNames.has(n));
  assert.deepEqual(extra.sort(), [...UPLOADS].sort());
  for (const tool of TOOLS.filter(t => !UPLOADS.includes(t.name))) {
    assert.equal(appOnlyAllowed(tool.name, studio()), appOnlyAllowed(tool.name, { surface: 'chat_exposed', allow_tools: [] }), tool.name);
  }
});

test('over HTTP the Studio can reserve and finish an upload, and select_media stays refused', async () => {
  const s = await stack();
  try {
    await s.rpc('initialize', { protocolVersion: '2025-06-18', capabilities: {}, clientInfo: { name: 'morpheuswire-studio', version: '1' } });
    const list = (await s.rpc('tools/list', {})).body.result.tools.map(t => t.name);
    for (const name of UPLOADS) assert.ok(list.includes(name), 'missing ' + name);
    for (const name of APP_TOOLS) assert.ok(!list.includes(name), 'still listed: ' + name);
    const reserved = await s.call('reserve_media_upload', { project_id: PROJECT, idempotency_key: 'studio-reserve-0001', filename: 'a.png', mime_type: 'image/png', size: 4 });
    assert.notEqual(reserved.isError, true, JSON.stringify(reserved.content));
    assert.match(reserved._meta.upload.signedUrl, /^https:\/\/storage\.test\/upload\//);
    const media_id = /media_[0-9a-f]{32}/.exec(reserved.content[0].text)?.[0];
    assert.ok(media_id, 'the receipt names the reserved media');
    // No bytes are stored here, so finalize is refused by the domain check; the point is that the gate let it through.
    const finalized = await s.call('finalize_media_upload', { project_id: PROJECT, media_id, idempotency_key: 'studio-finalize-0001' });
    assert.doesNotMatch(finalized.content[0].text, /unknown_tool/);
    const refused = await s.call('select_media', { project_id: PROJECT, idempotency_key: 'studio-select-0001', media_id: 'media_' + 'a'.repeat(32), session_id: 'studio', expected_selection_revision: 0 });
    assert.equal(refused.isError, true);
    assert.match(refused.content[0].text, /unknown_tool/);
  } finally { await s.close(); }
});

test('over HTTP a generic client is still refused the upload tools', async () => {
  const s = await stack();
  try {
    await s.rpc('initialize', { protocolVersion: '2025-06-18', capabilities: {}, clientInfo: { name: 'some-agent', version: '1' } });
    const list = (await s.rpc('tools/list', {})).body.result.tools.map(t => t.name);
    for (const name of UPLOADS) assert.ok(!list.includes(name), 'generic client lists ' + name);
    const r = await s.call('reserve_media_upload', { project_id: PROJECT, idempotency_key: 'generic-reserve-0001', filename: 'a.png', mime_type: 'image/png', size: 4 });
    assert.equal(r.isError, true);
    assert.match(r.content[0].text, /unknown_tool/);
  } finally { await s.close(); }
});

test('over HTTP a claude host on a chat surface reserves with data.upload, PUTs nothing here, and the Studio never gets data.upload', async () => {
  const s = await stack();
  try {
    const args = n => ({ project_id: PROJECT, idempotency_key: n, filename: 'a.png', mime_type: 'image/png', size: 4 });
    const list = (await s.rpc('tools/list', {}, { client: 'claude' })).body.result.tools.map(t => t.name);
    for (const name of UPLOADS) assert.ok(list.includes(name), 'claude misses ' + name);
    for (const name of APP_TOOLS) assert.ok(!list.includes(name), 'claude lists ' + name);
    const reserved = await s.call('reserve_media_upload', args('claude-reserve-0001'), { client: 'claude' });
    assert.notEqual(reserved.isError, true, JSON.stringify(reserved.content));
    assert.match(reserved.content[0].text, /Upload: PUT the bytes to https:\/\/storage\.test\/upload\/.*content-type: image\/png/);
    // Nothing was PUT, so finalize checks the stored bytes and refuses; the reservation stays pending.
    const media_id = /media_[0-9a-f]{32}/.exec(reserved.content[0].text)?.[0];
    const early = await s.call('finalize_media_upload', { project_id: PROJECT, media_id, idempotency_key: 'claude-finalize-0001' }, { client: 'claude' });
    assert.equal(early.isError, true);
    assert.doesNotMatch(early.content[0].text, /unknown_tool/);
    const studio = await s.call('reserve_media_upload', args('studio-reserve-0002'), { client: 'studio' });
    assert.doesNotMatch(studio.content[0].text, /Upload: PUT/);
    assert.match(studio._meta.upload.signedUrl, /^https:\/\/storage\.test\/upload\//);
    const refused = await s.call('select_media', { project_id: PROJECT, idempotency_key: 'claude-select-0001', media_id: 'media_' + 'a'.repeat(32), session_id: 's', expected_selection_revision: 0 }, { client: 'claude' });
    assert.match(refused.content[0].text, /unknown_tool/);
  } finally { await s.close(); }
});
