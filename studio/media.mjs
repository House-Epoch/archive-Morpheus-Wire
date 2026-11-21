// A workspace's real media, read as the signed-in person: shared by the Video Editor (studio/editor.mjs) and the Comic
// export (studio/comic.mjs). Media rows come from Morpheus Wire's list_media; which workspace and role a media item
// belongs to comes from its node links (list_node_media on each of the workspace's time points). Delivery links are
// private and last 300 seconds, so files are downloaded to a local cache by media id and links are fetched fresh.
import { randomUUID } from 'node:crypto';
import { createWriteStream } from 'node:fs';
import { mkdir, rename, stat, rm } from 'node:fs/promises';
import path from 'node:path';
import { Readable } from 'node:stream';
import { pipeline } from 'node:stream/promises';

const MEDIA_ID = /^media_[0-9a-f]{32}$/;
export const isMediaId = id => typeof id === 'string' && MEDIA_ID.test(id);
// The one media id a text tool answer names (a reserve receipt names exactly one); null when it names none or several different ones.
export const mediaIdInText = result => {
  const text = (result?.content || []).map(c => (typeof c?.text === 'string' ? c.text : '')).join('\n');
  const ids = [...new Set(text.match(/\bmedia_[0-9a-f]{32}\b/g) || [])];
  return ids.length === 1 ? ids[0] : null;
};
const UPLOAD_MIME = ['image/jpeg', 'image/png', 'image/webp', 'video/mp4', 'video/webm', 'audio/mpeg', 'audio/wav', 'audio/ogg'];
const UPLOAD_MAX = 52428800;
const UPLOAD_FILENAME = /^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$/;

/**
 * A caller for Morpheus media tools on the person's own surface: the SDK service's morpheus_<name> tools (what the
 * Studio already reads), falling back to Morpheus Wire's native <name> when the SDK does not list it.
 * mcp is server.mjs's mcp(person, service) -> { tools, call(name, args) }.
 */
export function mediaTools(person, mcp) {
  return {
    async call(native, args) {
      const sdk = await mcp(person, 'sdk');
      if (sdk.tools.some(t => t.name === 'morpheus_' + native)) return sdk.call('morpheus_' + native, args);
      const mw = await mcp(person, 'mw');
      if (mw.tools.some(t => t.name === native)) return mw.call(native, args);
      throw Object.assign(new Error(native + ' is not available'), { status: 502 });
    },
    async sa(name, args) { return (await mcp(person, 'sa')).call(name, args); },
  };
}

const data = result => {
  if (result?.isError) throw Object.assign(new Error((result.content || []).map(c => c.text).join(' ') || 'tool_error'), { status: 502 });
  return result?.structuredContent ?? (() => { try { return JSON.parse(result?.content?.[0]?.text ?? 'null'); } catch { return null; } })() ?? {};
};

/** The project's workspaces: { id, name, output, time_points }. */
export async function listWorkspaces(tools, project) {
  const out = data(await tools.sa('story_atom_workspace', { project_id: project, action: 'list' }));
  return (out.workspaces || []).map(w => ({ id: w.id ?? w.workspace_id, name: w.name ?? w.id, output: w.output, time_points: w.time_points || [] }));
}

/** Every clean media row of the project, keyed by media id (list_media pages through 100 at a time). */
async function mediaRows(tools, project) {
  const rows = new Map();
  for (let offset = 0; offset < 5000; offset += 100) {
    const page = data(await tools.call('list_media', { project_id: project, limit: 100, offset })).media || [];
    for (const m of page) rows.set(m.media_id, m);
    if (page.length < 100) break;
  }
  return rows;
}

const ROLE = { clip: 'clips', audio_track: 'audio', voiceover: 'audio', comic_page: 'pages' };

/**
 * One workspace's media in running order: clips (video), audio (song = audio_track / A1, voiceover) and comic pages.
 * Each item: { media_id, role, time_point, mime_type, width, height, duration_s }.
 */
export async function workspaceMedia(tools, project, workspaceId) {
  const workspace = (await listWorkspaces(tools, project)).find(w => w.id === workspaceId);
  if (!workspace) throw Object.assign(new Error('workspace_not_found'), { status: 404 });
  const [rows, linkLists] = await Promise.all([
    mediaRows(tools, project),
    Promise.all(workspace.time_points.map(tp => tools.call('list_node_media', { project_id: project, node: tp }).then(r => data(r).links || []).catch(() => []))),
  ]);
  const out = { workspace, clips: [], audio: [], pages: [] };
  const seen = new Set();
  linkLists.forEach((links, order) => {
    const sorted = [...links].sort((a, b) => (Number(a.slot) || 0) - (Number(b.slot) || 0) || (Number(a.request_seq) || 0) - (Number(b.request_seq) || 0));
    for (const link of sorted) {
      const bucket = ROLE[link.role];
      if (!bucket || !isMediaId(link.media_id) || seen.has(link.media_id)) continue;
      if (link.workspace_id && link.workspace_id !== workspaceId) continue;
      if (link.is_current === false || link.is_stale === true || (link.variant && link.variant !== 'clean')) continue;
      const row = rows.get(link.media_id);
      if (row && row.status && row.status !== 'ready') continue;
      seen.add(link.media_id);
      out[bucket].push(item(link.media_id, link.role === 'audio_track' ? 'song' : link.role, link.time_point ?? workspace.time_points[order], row));
    }
  });
  // The workspace's A1 recording (the song), when it is saved on the workspace rather than linked to a time point.
  try {
    const a = data(await tools.call('get_workspace_audio', { project_id: project, workspace_id: workspaceId }));
    const a1 = typeof a.a1 === 'string' ? a.a1 : a.a1?.media_id;
    if (isMediaId(a1) && !seen.has(a1)) { seen.add(a1); out.audio.unshift(item(a1, 'song', null, rows.get(a1))); }
  } catch { /* no saved A1 */ }
  return out;
}

function item(media_id, role, time_point, row) {
  return {
    media_id, role, time_point,
    mime_type: row?.mime_type ?? null,
    width: row?.width ?? null, height: row?.height ?? null,
    duration_s: row?.duration_ms != null ? Number(row.duration_ms) / 1000 : null,
  };
}

/** A fresh private delivery link for one media item: { url, mime_type, expires_at } (valid about 300 s). */
export async function deliveryLink(tools, project, media_id) {
  if (!isMediaId(media_id)) throw Object.assign(new Error('invalid_media'), { status: 400 });
  const result = await tools.call('get_media_delivery', { project_id: project, media_id });
  const d = data(result);
  const url = d.url || result?._meta?.delivery_url || result?._meta?.url;
  if (!url) throw Object.assign(new Error('delivery_unavailable'), { status: 502 });
  return { url, mime_type: d.mime_type ?? null, expires_at: Date.now() + (Number(d.expires_in) || 604800) * 1000 };
}

const coded = (code, status, cause) => Object.assign(new Error(code), { status, ...(cause ? { cause } : {}) });
// Morpheus Wire refuses the upload tools on a Studio session (APP_ONLY, or the media scope is missing): mediaTools says
// "is not available" for a tool it does not list, and the server answers "unknown_tool" or "This connection lacks media:...".
const MEDIA_REFUSED = /is not available|unknown_tool|lacks .*media:/;
const stepFailed = (code, cause) => MEDIA_REFUSED.test(cause?.message || '') ? coded('media_upload_unavailable', 503, cause) : coded(code, 502, cause);
const TRANSIENT_UPLOAD = /upstream_timeout|timed? ?out|\b50[234]\b|bad gateway|service unavailable/i;
async function callUploadStep(fn) {
  try { return await fn(); }
  catch (cause) {
    if (!TRANSIENT_UPLOAD.test(String(cause?.message || ''))) throw cause;
    await new Promise(r => setTimeout(r, 350));
    return fn();
  }
}

/**
 * Store bytes as a Morpheus Wire media item: reserve_media_upload, PUT the bytes to the signed upload URL that the reserve
 * result carries in _meta.upload ({ path, token, signedUrl }), then finalize_media_upload. Resolves { media_id, width, height }
 * (width and height null unless the finalize result or the image header gives them). Each step fails with its own code.
 * tools is mediaTools(person, mcp); fetchImpl is injectable for tests.
 */
export async function uploadMedia(tools, project, { bytes, mime_type, filename, idempotency_key = 'media-upload-' + randomUUID() }, { fetchImpl = fetch } = {}) {
  if (typeof project !== 'string' || !project) throw coded('upload_invalid', 400);
  if (!(bytes instanceof Uint8Array) || !bytes.length || bytes.length > UPLOAD_MAX) throw coded('upload_invalid', 400);
  if (!UPLOAD_MIME.includes(mime_type) || !UPLOAD_FILENAME.test(filename || '') || filename.includes('..')) throw coded('upload_invalid', 400);
  let reserved;
  try { reserved = await callUploadStep(() => tools.call('reserve_media_upload', { project_id: project, idempotency_key: idempotency_key + ':reserve', filename, mime_type, size: bytes.length })); }
  catch (cause) { throw stepFailed('upload_reserve_failed', cause); }
  // Morpheus Wire answers the Studio host (tier 2, chat_exposed surface) in markdown with no structuredContent, so the reserved media_id
  // is read from the text when the structured data has none (live 2026-10-25: reserve succeeded, the Studio recorded upload_reserve_failed).
  const media_id = data(reserved).media_id ?? mediaIdInText(reserved);
  if (!isMediaId(media_id)) throw coded('upload_reserve_failed', 502);
  if (data(reserved).status === 'ready') {
    const size = imageSize(bytes) || {};
    return { media_id, width: size.width || null, height: size.height || null };
  }
  const target = reserved?._meta?.upload;
  if (typeof target?.signedUrl !== 'string' || !target.signedUrl) throw coded('upload_capability_missing', 502);
  let put;
  try {
    put = await callUploadStep(() => fetchImpl(target.signedUrl, { method: 'PUT', headers: { 'Content-Type': mime_type }, body: bytes, signal: AbortSignal.timeout(120000) }));
    if (put && (put.status === 502 || put.status === 503 || put.status === 504)) {
      await new Promise(r => setTimeout(r, 350));
      put = await fetchImpl(target.signedUrl, { method: 'PUT', headers: { 'Content-Type': mime_type }, body: bytes, signal: AbortSignal.timeout(120000) });
    }
  }
  catch (cause) { throw coded('upload_put_failed', 502, cause); }
  if (!put.ok) throw Object.assign(coded('upload_put_failed', 502), { upload_status: put.status });
  let final;
  try { final = data(await callUploadStep(() => tools.call('finalize_media_upload', { project_id: project, idempotency_key: idempotency_key + ':finalize', media_id }))); }
  catch (cause) { throw stepFailed('upload_finalize_failed', cause); }
  if (final.status !== undefined && final.status !== 'ready') throw coded('upload_not_ready', 409);
  const size = imageSize(bytes) || {};
  return { media_id, width: Number(final.width) || size.width || null, height: Number(final.height) || size.height || null };
}

// Pixel size from an image header (PNG, JPEG, WebP); null for anything else, such as video or audio.
export function imageSize(bytes) {
  const b = Buffer.from(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  if (b.length > 24 && b.readUInt32BE(0) === 0x89504e47 && b.toString('ascii', 12, 16) === 'IHDR') return { width: b.readUInt32BE(16), height: b.readUInt32BE(20) };
  if (b.length > 4 && b[0] === 0xff && b[1] === 0xd8) {
    for (let i = 2; i + 9 < b.length && b[i] === 0xff;) {
      const marker = b[i + 1];
      if (marker >= 0xc0 && marker <= 0xcf && marker !== 0xc4 && marker !== 0xc8 && marker !== 0xcc) return { width: b.readUInt16BE(i + 7), height: b.readUInt16BE(i + 5) };
      i += 2 + b.readUInt16BE(i + 2);
    }
    return null;
  }
  if (b.length > 30 && b.toString('ascii', 0, 4) === 'RIFF' && b.toString('ascii', 8, 12) === 'WEBP') {
    const chunk = b.toString('ascii', 12, 16);
    if (chunk === 'VP8X') return { width: 1 + b.readUIntLE(24, 3), height: 1 + b.readUIntLE(27, 3) };
    if (chunk === 'VP8 ') return { width: b.readUInt16LE(26) & 0x3fff, height: b.readUInt16LE(28) & 0x3fff };
    if (chunk === 'VP8L') { const v = b.readUInt32LE(21); return { width: (v & 0x3fff) + 1, height: ((v >> 14) & 0x3fff) + 1 }; }
  }
  return null;
}

export const EXT = { 'video/mp4': '.mp4', 'video/webm': '.webm', 'audio/mpeg': '.mp3', 'audio/wav': '.wav', 'audio/ogg': '.ogg', 'image/png': '.png', 'image/jpeg': '.jpg', 'image/webp': '.webp' };

/**
 * The media file in the local cache (dir/<media_id><ext>), downloaded once. A link that has lapsed (403/400) is
 * replaced by a fresh one and the download retried, so a long render never depends on a 300-second link.
 */
export async function cachedFile(tools, project, media_id, dir, mime_type = null) {
  await mkdir(dir, { recursive: true });
  const known = EXT[mime_type];
  if (known) { const p = path.join(dir, media_id + known); if (await stat(p).then(s => s.size > 0, () => false)) return p; }
  for (let attempt = 0; attempt < 3; attempt++) {
    const link = await deliveryLink(tools, project, media_id);
    const r = await fetch(link.url, { signal: AbortSignal.timeout(300000) });
    if (r.status === 400 || r.status === 403) continue;
    if (!r.ok || !r.body) throw Object.assign(new Error('download_failed ' + r.status), { status: 502 });
    const type = (link.mime_type || r.headers.get('content-type') || '').split(';')[0].trim();
    const file = path.join(dir, media_id + (EXT[type] || known || ''));
    const part = file + '.part';
    try { await pipeline(Readable.fromWeb(r.body), createWriteStream(part)); await rename(part, file); }
    catch (e) { await rm(part, { force: true }); throw e; }
    return file;
  }
  throw Object.assign(new Error('delivery_expired'), { status: 502 });
}

/**
 * The bytes of one media file from a fresh delivery link, retried when a link has lapsed (the same rule as cachedFile).
 * Used by the Supabase comic cache (studio/state-supabase.mjs cachedMediaFile), which stores the bytes itself.
 */
export async function deliveredBytes(tools, project, media_id) {
  for (let attempt = 0; attempt < 3; attempt++) {
    const link = await deliveryLink(tools, project, media_id);
    const r = await fetch(link.url, { signal: AbortSignal.timeout(300000) });
    if (r.status === 400 || r.status === 403) continue;
    if (!r.ok || !r.body) throw Object.assign(new Error('download_failed ' + r.status), { status: 502 });
    const type = (link.mime_type || r.headers.get('content-type') || '').split(';')[0].trim() || null;
    return { bytes: Buffer.from(await r.arrayBuffer()), mime_type: type };
  }
  throw Object.assign(new Error('delivery_expired'), { status: 502 });
}
