// Turns the project's state into a render plan (see render.mjs). Source of truth: Morpheus Wire's latest READY durable
// assembly (table mwcp_assemblies, read straight from the local database). No ready assembly -> the time-point fallback.
import fs from 'node:fs';
import path from 'node:path';
import { findFfmpeg, probeFile, STILL_S } from './render.mjs';

const AUDIO_EXT = /\.(mp3|wav|m4a|aac|ogg|flac)$/i;
const idOf = x => (x && typeof x === 'object' ? x.media_id : x) ?? null;

/** Latest ready assembly row for the project, or null (also null when this Morpheus Wire has no assembly table yet). */
export async function latestReadyAssembly(db, projectId) {
  try {
    const r = await db.query("select idempotency_key, state, workspace_id, result, updated_at from public.mwcp_assemblies where owner_user_id='user_local' and project_id=$1 and state='ready' and result is not null order by updated_at desc limit 1", [projectId]);
    return r.rows[0] || null;
  } catch { return null; }
}

/** The A1 song and muted clip ids the person saved (set_master_audio / set_clip_audio); newest workspace row. */
export async function savedAudio(db, projectId) {
  try {
    const r = await db.query("select workspace_id, a1, muted from public.mwcp_workspace_audio where owner_user_id='user_local' and project_id=$1 order by updated_at desc limit 1", [projectId]);
    return r.rows[0] || null;
  } catch { return null; }
}

export async function resolveRenderPlan(rt, projectId) {
  const ffmpeg = findFfmpeg();
  const all = projectId ? ((await rt.local.repo.media('user_local', 'list_media', { project_id: projectId })).media || []).filter(m => m.status === 'ready') : [];
  const byId = new Map(all.map(m => [m.media_id, m]));
  const fileOf = m => path.join(rt.local.mediaDir, ...String(m.object_path).split('/'));
  const kindOf = m => (String(m.mime_type).startsWith('video') ? 'video' : 'image');
  const clipFor = (m, muted) => {
    const file = fileOf(m);
    if (!fs.existsSync(file)) return null;
    const kind = kindOf(m);
    let dur_s = STILL_S, has_audio = false;
    if (kind === 'video') {
      const p = probeFile(file, ffmpeg);
      dur_s = p?.duration ?? (m.duration_ms ? m.duration_ms / 1000 : 0);
      has_audio = Boolean(p?.streams.some(s => s.codec_type === 'audio'));
    }
    return { kind, file, dur_s, muted, has_audio, media_id: m.media_id, time_point: m.time_point ?? null };
  };
  const audioClip = (id) => { const m = byId.get(id); if (!m || !String(m.mime_type).startsWith('audio/')) return null; const file = fileOf(m); return fs.existsSync(file) ? { media_id: id, file } : null; };

  const row = await latestReadyAssembly(rt.local.db, projectId);
  const res = row?.result;
  if (res && Array.isArray(res.clips) && res.clips.length) {
    const clips = res.clips.map(c => { const m = byId.get(c.media_id); return m && /^(image|video)\//.test(m.mime_type) ? clipFor(m, Boolean(c.muted)) : null; }).filter(Boolean);
    if (clips.length) {
      const a1 = audioClip(idOf(res.a1));
      const voiceovers = (res.voiceovers || []).map(v => { const a = audioClip(idOf(v)); return a ? { ...a, at_seconds: Number(v.at_seconds) || 0 } : null; }).filter(Boolean);
      return { mode: 'assembly', assembly: { idempotency_key: row.idempotency_key, state: row.state, media_id: res.media_id ?? null }, clips, a1, voiceovers };
    }
  }

  // fallback: the story's moments with sound. Only frame / clip / comic_page links on time points become shots.
  let timepoints = [];
  try { timepoints = (await rt.graph()).graph.timepoints || []; } catch {}
  let links = [], audioRows = [];
  try {
    links = (await rt.local.db.query("select link_id, media_id, node, time_point, role, workspace_id, created_at from public.mwcp_node_media where project_id=$1 and is_current and not is_stale and variant='clean' and role = any($2)", [projectId, [...SHOT_ROLES, 'voiceover']])).rows;
  } catch { /* an older Morpheus Wire db */ }
  try {
    audioRows = (await rt.local.db.query("select workspace_id, a1, muted, updated_at from public.mwcp_workspace_audio where owner_user_id='user_local' and project_id=$1", [projectId])).rows;
  } catch {}
  const usable = links.filter(l => { const m = byId.get(l.media_id); return m && (l.role === 'voiceover' ? String(m.mime_type).startsWith('audio/') : /^(image|video)\//.test(m.mime_type)); });
  const picked = selectShots(usable.filter(l => SHOT_ROLES.includes(l.role)), timepoints);
  const clips = [];
  for (const sh of picked) {
    const c = clipFor(byId.get(sh.link.media_id), false);
    if (c) clips.push({ ...c, time_point: sh.time_point, role: sh.link.role, workspace_id: sh.link.workspace_id ?? null });
  }
  if (!clips.length) throw Object.assign(new Error('No story frames or clips are linked to time points yet'), { status: 409 });
  let t = 0;
  for (const c of clips) { c.start_s = Number(t.toFixed(3)); t += c.dur_s; }
  const ws = pickAudioRow(audioRows, clips);
  const muted = new Set(Array.isArray(ws?.muted) ? ws.muted : []);
  for (const c of clips) c.muted = muted.has(c.media_id);
  let a1 = audioClip(idOf(ws?.a1));
  if (!a1) {
    const srcDir = path.join(rt.dir, 'source');
    const first = fs.existsSync(srcDir) ? fs.readdirSync(srcDir).filter(f => AUDIO_EXT.test(f)).sort()[0] : null;
    a1 = first ? { file: path.join(srcDir, first) } : null;
  }
  const voiceovers = placeVoiceovers(usable.filter(l => l.role === 'voiceover'), clips, timepoints)
    .map(v => { const a = audioClip(v.media_id); return a ? { ...a, at_seconds: v.at_seconds, time_point: v.time_point } : null; }).filter(Boolean);
  return { mode: 'fallback', assembly: null, clips, a1, voiceovers, warning: !a1 && !voiceovers.length ? 'silent' : null };
}

// ---- pure parts of the fallback (unit tested) ---------------------------------------------------------------------

export const SHOT_ROLES = ['clip', 'frame', 'comic_page'];
const ROLE_RANK = { clip: 3, frame: 2, comic_page: 1 };
const when = x => { const n = x instanceof Date ? x.getTime() : Date.parse(x); return Number.isFinite(n) ? n : 0; };

/** The time point a link belongs to: its time_point when known, else its node when that is a time point id; null otherwise. */
export function linkTimePoint(link, timepoints) {
  const ids = new Set(timepoints.map(t => t.id));
  return link.time_point && ids.has(link.time_point) ? link.time_point : link.node && ids.has(link.node) ? link.node : null;
}

/** One shot per time point: clip over frame over comic_page, newest link wins; ordered by time point index. -> [{time_point, link}] */
export function selectShots(links, timepoints = []) {
  const index = new Map(timepoints.map(t => [t.id, Number(t.index)]));
  const best = new Map();
  for (const l of links) {
    if (!ROLE_RANK[l.role]) continue;
    const tp = linkTimePoint(l, timepoints); if (!tp) continue;
    const cur = best.get(tp);
    if (!cur || ROLE_RANK[l.role] > ROLE_RANK[cur.role] || (ROLE_RANK[l.role] === ROLE_RANK[cur.role] && when(l.created_at) > when(cur.created_at))) best.set(tp, l);
  }
  return [...best].map(([time_point, link]) => ({ time_point, link })).sort((a, b) => index.get(a.time_point) - index.get(b.time_point));
}

/** The audio row to use: the workspace owning most shots (newest breaks ties), else the newest row. */
export function pickAudioRow(rows, shots) {
  if (!rows?.length) return null;
  const count = new Map();
  for (const s of shots) if (s.workspace_id) count.set(s.workspace_id, (count.get(s.workspace_id) || 0) + 1);
  return [...rows].sort((a, b) => (count.get(b.workspace_id) || 0) - (count.get(a.workspace_id) || 0) || when(b.updated_at) - when(a.updated_at))[0];
}

/** Voiceover links -> [{media_id, time_point, at_seconds}] at the start of the shot on their time point, or the nearest following shot.
 *  shots: [{time_point, start_s}] in cut order. A voiceover with no shot at or after its time point is dropped. */
export function placeVoiceovers(voLinks, shots, timepoints = []) {
  const index = new Map(timepoints.map(t => [t.id, Number(t.index)]));
  const out = [];
  for (const l of [...voLinks].sort((a, b) => when(a.created_at) - when(b.created_at))) {
    const tp = linkTimePoint(l, timepoints); if (!tp) continue;
    const shot = shots.find(s => index.get(s.time_point) >= index.get(tp));
    if (shot) out.push({ media_id: l.media_id, time_point: shot.time_point, at_seconds: shot.start_s });
  }
  return out.sort((a, b) => a.at_seconds - b.at_seconds);
}

/** Story placement of each media item from its current clean links (read-only on the local Morpheus Wire db + Story Atom store). */
export async function storyOrder(rt, projectId, timepoints = []) {
  const at = new Map(), derived = new Set();
  const index = new Map(timepoints.map(t => [t.id, Number(t.index)]));
  try {
    for (const r of (await rt.local.db.query("select media_id from public.mwcp_media where project_id=$1 and source='derived'", [projectId])).rows) derived.add(r.media_id);
    const links = (await rt.local.db.query("select media_id, node, time_point from public.mwcp_node_media where project_id=$1 and is_current and variant='clean'", [projectId])).rows;
    const nodeFirst = new Map();
    for (const l of links) {
      let tp = l.time_point && index.has(l.time_point) ? l.time_point : index.has(l.node) ? l.node : null;
      if (!tp && l.node) {
        if (!nodeFirst.has(l.node)) {
          const n = await rt.store.get('sa_nodes', { project_id: projectId, id: l.node }).catch(() => null);
          const tps = (n?.time_points || []).filter(t => index.has(t)).sort((a, b) => index.get(a) - index.get(b));
          nodeFirst.set(l.node, tps[0] ?? null);
        }
        tp = nodeFirst.get(l.node);
      }
      if (tp && (!at.has(l.media_id) || index.get(tp) < index.get(at.get(l.media_id)))) at.set(l.media_id, tp);
    }
  } catch { /* an older Morpheus Wire db: fall back to list order */ }
  return { at, derived };
}
