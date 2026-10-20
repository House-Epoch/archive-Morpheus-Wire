import test from 'node:test';
import assert from 'node:assert/strict';
import sharp from 'sharp';
import { EventEmitter } from 'node:events';
import { fetchHostStyle, hostFileOriginAllowed, importStyleReference, MAX_STYLE_BYTES } from '../src/core/execution/host-style-import.js';
import { callNativeMedia, nativeMediaCatalog } from '../src/core/native-media.js';

const owner = 'user_style_owner', project_id = 'project_style_test', workspace_id = 'workspace_film';
const scopes = ['projects:read', 'projects:write', 'media:read', 'media:write'];
const url = 'https://files.oaiusercontent.com/chosen.png?private_signed_capability=secret';
const attachment = { download_url: url, file_id: 'host-file-style', mime_type: 'image/png', file_name: 'chosen.png' };
const input = { project_id, workspace_id, file: attachment, selected_by_person: true, idempotency_key: 'chosen-style-one' };
const png = () => sharp({ create: { width: 200, height: 160, channels: 3, background: '#315b72' } }).png().toBuffer();
const publicLookup = async () => [{ address: '8.8.8.8', family: 4 }];
function repoFixture() {
  const records = new Map(), objects = new Map(), receipts = new Map(), events = [];
  let count = 0, failStore = false;
  const repo = {
    async media(user, action, p) {
      assert.equal(user, owner); events.push({ action, p: structuredClone(p) });
      const mutate = ['reserve_media_upload', 'finalize_media_upload'].includes(action);
      const fingerprint = JSON.stringify(p), prior = mutate && receipts.get(p.idempotency_key);
      if (prior) { if (prior.action !== action || prior.fingerprint !== fingerprint) throw Error('idempotency_conflict'); return structuredClone(prior.result); }
      let result;
      if (action === 'reserve_media_upload') {
        const media_id = 'media_' + (++count).toString(16).padStart(32, '0');
        result = { media_id, project_id, object_path: project_id + '/' + media_id + '/style.png', mime_type: p.mime_type, size: p.size, status: 'pending', variant: 'clean', metadata: p.metadata };
        records.set(media_id, structuredClone(result));
      } else if (action === 'media_capability') {
        result = { ...records.get(p.media_id), tagged: [...records.values()].find(a => a.clean_media_id === p.media_id && a.status === 'ready') };
      } else if (action === 'finalize_media_upload' || action === 'derive_finalize') {
        const row = records.get(p.media_id); assert.ok(objects.has(row.object_path));
        Object.assign(row, { status: 'ready', sha256: p.sha256 });
        result = { media_id: p.media_id, status: 'ready' };
      } else if (action === 'derive_reserve') {
        result = [...records.values()].find(a => a.clean_media_id === p.clean_media_id);
        if (!result) {
          const media_id = 'media_' + (++count).toString(16).padStart(32, '0');
          result = { media_id, project_id, object_path: project_id + '/' + media_id + '/tagged.png', clean_media_id: p.clean_media_id, variant: 'tagged', status: 'pending', size: p.size, mime_type: 'image/png' };
          records.set(media_id, result);
        }
      } else assert.fail('unexpected gateway action ' + action);
      if (mutate) receipts.set(p.idempotency_key, { action, fingerprint, result: structuredClone(result) });
      return structuredClone(result);
    },
    async store(path, bytes) { if (failStore) { failStore = false; throw Error('storage unavailable'); } objects.set(path, bytes); },
    async download(path) { return objects.get(path); },
    execution: () => assert.fail('import must not execute or approve a job'),
  };
  return { repo, records, objects, events, failNextStore: () => { failStore = true; } };
}
async function fixture() {
  const r = repoFixture(), bytes = await png(), calls = [], flags = [];
  const ctx = { owner, repo: r.repo,
    storyAtom: { raiseFlag: async (user, flag) => { assert.equal(user, owner); flags.push(flag); }, requiredMedia: async (...args) => { calls.push(args); return []; }, linkMedia: () => assert.fail('import must not link automatically') },
    providers: { session: () => assert.fail('import must not reach a provider') },
    fetchHostStyle: file => fetchHostStyle(file, { lookup: publicLookup, downloadImpl: async () => ({ bytes, contentType: 'image/png' }) }),
  };
  return { ...r, ctx, calls, flags };
}
test('native import has attachment schema/metadata and write scopes; no raw paths or approval fields', async () => {
  const descriptor = nativeMediaCatalog(scopes).tools.find(t => t.name === 'import_style_reference');
  assert.deepEqual(descriptor._meta['openai/fileParams'], ['file']);
  assert.equal(descriptor.annotations.readOnlyHint, false);
  assert.equal(descriptor.annotations.idempotentHint, true);
  assert.ok(descriptor.inputSchema.properties.file.properties.download_url);
  assert.ok(descriptor.inputSchema.properties.file.required.includes('file_id'));
  assert.equal(descriptor.inputSchema.properties.selected_by_person.const, true);
  assert.equal(descriptor.inputSchema.additionalProperties, false);
  assert.ok(!nativeMediaCatalog(['projects:read', 'media:read']).tools.some(t => t.name === 'import_style_reference'));
  await assert.rejects(callNativeMedia({}, { owner, scopes: ['projects:write'] }, 'import_style_reference', input), /invalid_scope/);
  for (const bad of [{ ...input, selected_by_person: false }, { ...input, file: '/workspace/chosen.png' }, { ...input, approve: true }])
    await assert.rejects(callNativeMedia({}, { owner, scopes }, 'import_style_reference', bad));
});
test('import verifies owned workspace before download/reservation', async () => {
  const x = await fixture();
  x.ctx.storyAtom.requiredMedia = async () => { throw Error('not_found'); };
  x.ctx.fetchHostStyle = () => assert.fail('unowned workspace reached downloader');
  await assert.rejects(importStyleReference(x.ctx, input), /not_found/);
  assert.equal(x.events.length, 0);
});
test('chosen import stores real clean/tagged bytes, stable provenance and next link only', async () => {
  const x = await fixture();
  const result = await callNativeMedia(x.ctx, { owner, scopes }, 'import_style_reference', input);
  assert.deepEqual(x.calls[0], [owner, project_id, workspace_id]);
  assert.equal(result.data.status, 'ready'); assert.equal(result.data.paid, false); assert.equal(result.data.linked, false);
  assert.equal(result.data.next_action.tool, 'link_node_media');
  assert.equal(result.data.next_action.arguments.role, 'style_ref');
  assert.equal(result.data.next_action.arguments.slot, 'style_reference');
  assert.equal(result.data.next_action.arguments.node, workspace_id);
  assert.equal(x.records.get(result.data.media_id).variant, 'clean');
  assert.equal(x.records.get(result.data.tagged_media_id).status, 'ready');
  assert.equal(x.records.get(result.data.tagged_media_id).variant, 'tagged');
  const tagged = x.objects.get(x.records.get(result.data.tagged_media_id).object_path);
  assert.equal((await sharp(tagged).metadata()).format, 'png');
  assert.notDeepEqual(tagged, x.objects.get(x.records.get(result.data.media_id).object_path));
  const fingerprint = JSON.stringify({ result, events: x.events });
  assert.ok(!fingerprint.includes('private_signed_capability'));
  assert.ok(!fingerprint.includes(attachment.file_id), 'expiring host transport identities do not bind durable idempotency');
  assert.equal(result.data.provenance.selection_asserted_by, 'agent_after_person_pick');
});
test('same bytes and idempotency key resume one media across renewed host capabilities; changed bytes conflict', async () => {
  const x = await fixture();
  const a = (await importStyleReference(x.ctx, input)).data;
  const b = (await importStyleReference(x.ctx, { ...input, file: { ...attachment, file_id: 'renewed-host-file', download_url: url + '&renewed=1' } })).data;
  assert.equal(a.media_id, b.media_id); assert.equal(a.tagged_media_id, b.tagged_media_id);
  assert.equal(x.records.size, 2);
  const other = await sharp({ create: { width: 200, height: 160, channels: 3, background: '#f11111' } }).png().toBuffer();
  x.ctx.fetchHostStyle = file => fetchHostStyle(file, { lookup: publicLookup, downloadImpl: async () => ({ bytes: other, contentType: 'image/png' }) });
  await assert.rejects(importStyleReference(x.ctx, input), /idempotency_conflict/);
  assert.equal(x.records.size, 2);
});
test('interrupted storage resumes saved reservation without duplicate clean media', async () => {
  const x = await fixture(); x.failNextStore();
  await assert.rejects(importStyleReference(x.ctx, input), /storage unavailable/);
  const saved = [...x.records.keys()][0];
  const result = await importStyleReference(x.ctx, input);
  assert.equal(result.data.media_id, saved); assert.equal(x.records.size, 2);
});
test('host download refuses non-host origins, credentials, redirects, private/mixed DNS and oversized data', async () => {
  assert.ok(hostFileOriginAllowed('files.oaiusercontent.com'));
  assert.ok(hostFileOriginAllowed('sdmntprtest.oaiusercontent.com'));
  assert.ok(!hostFileOriginAllowed('files.oaiusercontent.com.evil.example'));
  const forbidden = ['http://files.oaiusercontent.com/a.png', 'https://user:secret@files.oaiusercontent.com/a.png', 'https://files.oaiusercontent.com:8443/a.png', 'https://evil.example/a.png', 'https://127.0.0.1/a.png'];
  for (const download_url of forbidden) await assert.rejects(fetchHostStyle({ ...attachment, download_url }, { lookup: publicLookup, downloadImpl: () => assert.fail('unsafe URL downloaded') }));
  for (const answers of [[{ address: '127.0.0.1', family: 4 }], [{ address: '8.8.8.8', family: 4 }, { address: '169.254.169.254', family: 4 }], [{ address: '::ffff:127.0.0.1', family: 6 }]])
    await assert.rejects(fetchHostStyle(attachment, { lookup: async () => answers, downloadImpl: () => assert.fail('unsafe DNS downloaded') }));
  for (const statusCode of [302, 200]) {
    let pinned;
    const request = (_url, options, onResponse) => {
      pinned = options.lookup; const req = new EventEmitter(); req.destroy = () => {};
      req.end = () => queueMicrotask(() => { const res = new EventEmitter(); res.statusCode = statusCode;
        res.headers = { 'content-length': String(MAX_STYLE_BYTES + 1) }; res.resume = () => {}; res.destroy = () => {};
        onResponse(res); }); return req;
    };
    await assert.rejects(fetchHostStyle(attachment, { lookup: publicLookup, request }), /style_file_download_failed/);
    assert.equal(await new Promise((resolve, reject) => pinned('ignored.evil.example', {}, (e, address) => e ? reject(e) : resolve(address))), '8.8.8.8');
  }
});
test('image signature, MIME, full decoder and size constraints reject invalid imports before storage', async () => {
  const good = await png();
  for (const [bytes, contentType, fileMime] of [[Buffer.from('<svg/>'), 'image/svg+xml', 'image/svg+xml'], [good, 'image/jpeg', 'image/png'], [good, 'image/png', 'image/webp'], [good.subarray(0, 40), 'image/png', 'image/png'], [Buffer.alloc(MAX_STYLE_BYTES + 1), 'image/png', 'image/png']]) {
    await assert.rejects(fetchHostStyle({ ...attachment, mime_type: fileMime }, { lookup: publicLookup, downloadImpl: async () => ({ bytes, contentType }) }));
  }
  const tiny = await sharp({ create: { width: 20, height: 20, channels: 3, background: '#fff' } }).png().toBuffer();
  await assert.rejects(fetchHostStyle(attachment, { lookup: publicLookup, downloadImpl: async () => ({ bytes: tiny, contentType: 'image/png' }) }), /invalid_style_image/);
});

test('tagging failure raises the canonical flag, preserves the error, and resumes the same clean media', async () => {
  const x = await fixture(), store = x.repo.store;
  x.repo.store = async (path, bytes, type) => { if (path.endsWith('/tagged.png')) throw Error('derivative storage unavailable'); return store(path, bytes, type); };
  await assert.rejects(importStyleReference(x.ctx, input), /derivative storage unavailable/);
  assert.equal(x.flags.length, 1);
  assert.equal(x.flags[0].kind, 'tagging_failed');
  assert.equal(x.flags[0].node, workspace_id);
  assert.equal(x.flags[0].project_id, project_id);
  const clean = [...x.records.values()].find(m => m.variant === 'clean');
  assert.equal(clean.status, 'ready');
  x.repo.store = store;
  const recovered = (await importStyleReference(x.ctx, input)).data;
  assert.equal(recovered.media_id, clean.media_id);
  assert.equal(x.records.size, 2);
});
test('EXIF-oriented JPEG style imports produce a tagged copy on the correctly rotated canvas', async () => {
  for (const orientation of [6, 8]) {
    const x = await fixture();
    const bytes = await sharp({ create: { width: 200, height: 160, channels: 3, background: '#315b72' } }).jpeg().withMetadata({ orientation }).toBuffer();
    x.ctx.fetchHostStyle = file => fetchHostStyle(file, { lookup: publicLookup, downloadImpl: async () => ({ bytes, contentType: 'image/jpeg' }) });
    const result = await importStyleReference(x.ctx, { ...input, file: { ...attachment, mime_type: 'image/jpeg', file_name: 'chosen.jpg' } });
    assert.equal(result.data.width, 160); assert.equal(result.data.height, 200);
    const tagged = x.objects.get(x.records.get(result.data.tagged_media_id).object_path);
    const info = await sharp(tagged).metadata();
    assert.equal(info.width, 160); assert.equal(info.height, 200);
    assert.equal(x.flags.length, 0);
  }
});
