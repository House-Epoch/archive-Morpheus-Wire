// Turns the project's state into a render plan (see render.mjs). Source of truth: Morpheus Wire's latest READY durable
// assembly (table mwcp_assemblies, read straight from the local database). No ready assembly -> the time-point fallback.
import fs from 'node:fs';
import path from 'node:path';
import { findFfmpeg, probeFile, orderByTimePoint, STILL_S } from './render.mjs';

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

  // fallback: time-point order, ONE audio track
  let timepoints = [];
  try { timepoints = (await rt.graph()).graph.timepoints || []; } catch {}
  const saved = await savedAudio(rt.local.db, projectId);
  const muted = new Set(Array.isArray(saved?.muted) ? saved.muted : []);
  const story = await storyOrder(rt, projectId, timepoints);
  // pictures the person made (not the code-made crops of a sheet), each placed at its story time point: its own time point
  // link, else the earliest time point of the graph node it is linked to (a character / location reference)
  const pics = orderByTimePoint(all.filter(m => /^(image|video)\//.test(m.mime_type) && !story.derived.has(m.media_id))
    .map(m => ({ ...m, time_point: story.at.get(m.media_id) ?? m.time_point ?? null })), timepoints);
  const clips = pics.map(m => clipFor(m, muted.has(m.media_id))).filter(Boolean);
  let a1 = audioClip(idOf(saved?.a1));
  if (!a1) {
    const srcDir = path.join(rt.dir, 'source');
    const first = fs.existsSync(srcDir) ? fs.readdirSync(srcDir).filter(f => AUDIO_EXT.test(f)).sort()[0] : null;
    a1 = first ? { file: path.join(srcDir, first) } : null;
  }
  return { mode: 'fallback', assembly: null, clips, a1, voiceovers: [] };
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
