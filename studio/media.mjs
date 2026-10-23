// A workspace's real media, read as the signed-in person: shared by the Video Editor (studio/editor.mjs) and the Comic
// export (studio/comic.mjs). Media rows come from Morpheus Wire's list_media; which workspace and role a media item
// belongs to comes from its node links (list_node_media on each of the workspace's time points). Delivery links are
// private and last 300 seconds, so files are downloaded to a local cache by media id and links are fetched fresh.
import { createWriteStream } from 'node:fs';
import { mkdir, rename, stat, rm } from 'node:fs/promises';
import path from 'node:path';
import { Readable } from 'node:stream';
import { pipeline } from 'node:stream/promises';

const MEDIA_ID = /^media_[0-9a-f]{32}$/;
export const isMediaId = id => typeof id === 'string' && MEDIA_ID.test(id);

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
  return { url, mime_type: d.mime_type ?? null, expires_at: Date.now() + (Number(d.expires_in) || 300) * 1000 };
}

const EXT = { 'video/mp4': '.mp4', 'video/webm': '.webm', 'audio/mpeg': '.mp3', 'audio/wav': '.wav', 'audio/ogg': '.ogg', 'image/png': '.png', 'image/jpeg': '.jpg', 'image/webp': '.webp' };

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
