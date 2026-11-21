// SOURCES - DECIDED WITH NIK (uploads): Story Atom owns source conversion. PDF, DOCX, TXT and MD are converted to
// plain text on upload and stored as the sa_sources text, before EXTRACT runs. Then the text is cut into
// Legacy 25-word cut kept for old fixtures. Live ingest and recovery use token-slicer.mjs (~25 tokens = 1 sequential time point).
import { createHash, randomUUID } from 'node:crypto';

import { extractDocument, getUploadedDocument } from '../upload.mjs';
import { sourceId, timePointId, isTimePoint } from './ids.mjs';

export const TIME_POINT_WORDS = 25;
const words = text => text.split(/\s+/).filter(Boolean);

export function sourceFormat(format, fileName) {
  const ext = String(fileName || '').toLowerCase().split('.').at(-1);
  if (format === 'pdf' || format === 'docx') return format;
  if (ext === 'md' || ext === 'markdown') return 'md';
  if (ext === 'txt') return 'txt';
  return 'text';   // inline text, .fountain, .fdx
}

export async function addSource(store, { project_id, text, file_name = null, format = 'text', created_by = null }) {
  const body = String(text ?? '').replace(/\r\n?/g, '\n').trim();
  if (!body) throw new Error('EMPTY_SOURCE');
  for (let attempt = 0; attempt < 5; attempt++) {
    const n = (await store.list('sa_sources', { project_id })).length + 1;
    try {
      return await store.insert('sa_sources', { project_id, id: sourceId(n), file_name, format, text: body,
        sha256: createHash('sha256').update(body).digest('hex'), word_count: words(body).length, created_by });
    } catch (e) { if (e.message !== 'CONFLICT') throw e; }
  }
  throw new Error('SOURCE_ID_EXHAUSTED');
}

// an attached file (host file object with download_url) or raw bytes + name -> plain text -> sa_sources
export async function addUpload(store, { project_id, file, bytes, file_name, mime_type, created_by = null }, { getDocument = getUploadedDocument } = {}) {
  const doc = file ? await getDocument(file) : await extractDocument({ file_name, mime_type }, bytes);
  const name = doc.file_name || file_name || null;
  return addSource(store, { project_id, text: doc.text, file_name: name, format: sourceFormat(doc.format, name), created_by });
}

// one segmentation at a time per project in this process: numbering is max(order)+1, so two at once would collide
const locks = new Map();
export function withProjectLock(project_id, fn) {
  const prev = locks.get(project_id) || Promise.resolve();
  const run = prev.catch(() => {}).then(fn);
  const tail = run.catch(() => {});
  locks.set(project_id, tail);
  tail.then(() => { if (locks.get(project_id) === tail) locks.delete(project_id); });
  return run;
}

// The anchor of an insert-after placement: a time point of this project, or a coded error (caller input, not model output).
export async function placementAnchor(store, project_id, after_time_point) {
  const anchor = isTimePoint(after_time_point) ? await store.get('sa_time_points', { project_id, id: after_time_point }) : null;
  if (!anchor) throw new Error('NO_SUCH_TIME_POINT');
  return anchor;
}

// Appended time points: integer orders after the last one (no sub-order, as before insert-after existed).
function appendPlan(existing, m) {
  const start = Math.floor(existing.reduce((x, t) => Math.max(x, t.order), 0));
  return Array.from({ length: m }, (_, i) => ({ order: start + i + 1, id: timePointId(start + i + 1) }));
}

// Inserted time points: m orders strictly between the anchor and the next existing time point (or the next integer
// when the anchor is last). Ids are the anchor's id root plus a free _NN suffix, so no existing id is renumbered.
export function insertPlan(existing, anchor, m) {
  const lo = anchor.order, next = existing.reduce((m, t) => (t.order > lo && t.order < m ? t.order : m), Infinity);
  const hi = Number.isFinite(next) ? next : Math.floor(lo) + 1;
  const root = anchor.id.match(/^time_point_[0-9]{4,}/)[0], taken = new Set(existing.map(t => t.id));
  const plan = [];
  for (let i = 1; i <= m; i++) {
    const order = lo + (hi - lo) * i / (m + 1);
    if (!(order > (plan.at(-1)?.order ?? lo) && order < hi)) throw new Error('TIME_POINT_ORDER_EXHAUSTED');
    let k = 1;
    while (taken.has(`${root}_${String(k).padStart(2, '0')}`)) k++;
    const id = `${root}_${String(k).padStart(2, '0')}`;
    taken.add(id);
    plan.push({ order, id });
  }
  return plan;
}

/**
 * LEGACY word cut (old fixtures only; live paths use segmentSourceIntoTokenSlices). Numbered after the project's last time point.
 * after_time_point (a time point id): the new time points sit strictly between that time point and the next existing
 * one; existing rows are never touched. Unknown id -> NO_SUCH_TIME_POINT.
 * Idempotent: a source that already has time points returns those ids and adds nothing (each source word maps to
 * exactly one time point). All-or-nothing: if any insert fails, the time points written for this source are removed
 * again; a CONFLICT (another process took the id) retries from a fresh read.
 */
export function segmentSource(store, project_id, source_id, { after_time_point = null } = {}) {
  return withProjectLock(project_id, async () => {
    const src = await store.get('sa_sources', { project_id, id: source_id });
    if (!src) throw new Error('NO_SUCH_SOURCE');
    for (let attempt = 0; attempt < 5; attempt++) {
      const existing = await store.list('sa_time_points', { project_id }, { order: 'order.asc' });
      const mine = existing.filter(t => t.source_span?.source_id === source_id);
      if (mine.length) return mine.map(t => t.id);
      const w = words(src.text), chunks = [];
      for (let i = 0; i < w.length; i += TIME_POINT_WORDS) chunks.push(i);
      const plan = after_time_point === null ? appendPlan(existing, chunks.length)
        : insertPlan(existing, await placementAnchor(store, project_id, after_time_point), chunks.length);
      const ids = [];
      const rows = chunks.map((i, n) => ({ project_id, id: plan[n].id, order: plan[n].order, text: w.slice(i, i + TIME_POINT_WORDS).join(' '),
        source_span: { source_id, word_start: i, word_end: Math.min(i + TIME_POINT_WORDS, w.length) - 1 },
        location: null, cast: [], props: [], action: null, dialogue: [], time_of_day: null, media: [] }));
      try {
        // Speed (seen live: 835 time points took ~65 s): on the commit store every insert outside a transaction was its own
        // durable commit. One transaction writes the whole cut as ONE commit and undoes itself on any failure.
        if (typeof store.transaction === 'function' && store.commit) {
          await store.transaction(project_id, async () => { for (const r of rows) { await store.insert('sa_time_points', r); ids.push(r.id); } });
          return ids;
        }
        for (const r of rows) { await store.insert('sa_time_points', r); ids.push(r.id); }
        return ids;
      } catch (e) {
        for (const id of ids) await store.remove('sa_time_points', { project_id, id }).catch(() => {});
        if (e.message !== 'CONFLICT') throw e;
      }
    }
    throw new Error('TIME_POINT_ID_EXHAUSTED');
  });
}


// Signed upload reservations so external agents can upload a local script file via HTTP PUT/POST without pasting 50 KB into chat.
// Persisted in Supabase Storage (`studio-attachments/reserved-uploads/<token>.json`) when SUPABASE_URL + SUPABASE_SECRET_KEY are set,
// so reservations survive redeployments and multi-replica routing, with no silent catch blocks.
const UPLOAD_TTL_MS = 15 * 60 * 1000;
const UPLOAD_BUCKET = 'studio-attachments';
const _uploadReservations = new Map();

function supabaseStorageConfig(env = process.env) {
  const url = String(env?.SUPABASE_URL || '').replace(/\/+$/, '');
  const key = String(env?.SUPABASE_SECRET_KEY || env?.SUPABASE_SERVICE_ROLE_KEY || '').trim();
  if (!url || !key) return null;
  const auth = { apikey: key, ...(key.startsWith('eyJ') ? { Authorization: `Bearer ${key}` } : {}) };
  return { url, auth };
}

async function saveReservationToStorage(rec, { fetchImpl = globalThis.fetch, env = process.env } = {}) {
  const cfg = supabaseStorageConfig(env);
  if (!cfg) return;
  const serialized = JSON.stringify({
    upload_token: rec.upload_token,
    user: rec.user,
    file_name: rec.file_name,
    expires_at: rec.expires_at,
    bytes_b64: rec.bytes ? Buffer.from(rec.bytes).toString('base64') : null,
    text: rec.text ?? null,
    mime_type: rec.mime_type ?? null,
  });
  const objectUrl = `${cfg.url}/storage/v1/object/${UPLOAD_BUCKET}/reserved-uploads/${rec.upload_token}.json`;
  const putObject = () => fetchImpl(objectUrl, {
    method: 'POST',
    signal: AbortSignal.timeout(15000),
    headers: { ...cfg.auth, 'Content-Type': 'application/json', 'x-upsert': 'true' },
    body: serialized,
  });
  let res = await putObject();
  if (!res.ok && (res.status === 404 || res.status === 400)) {
    const bodyText = await res.text();
    if (/bucket.*not.*found/i.test(bodyText)) {
      const createRes = await fetchImpl(`${cfg.url}/storage/v1/bucket`, {
        method: 'POST',
        signal: AbortSignal.timeout(15000),
        headers: { ...cfg.auth, 'Content-Type': 'application/json' },
        body: JSON.stringify({ id: UPLOAD_BUCKET, name: UPLOAD_BUCKET, public: false }),
      });
      if (!createRes.ok && createRes.status !== 409) {
        throw new Error(`UPLOAD_STORAGE_BUCKET_FAILED:${createRes.status}`);
      }
      res = await putObject();
    } else {
      throw new Error(`UPLOAD_STORAGE_WRITE_FAILED:${res.status}`);
    }
  }
  if (!res.ok) {
    throw new Error(`UPLOAD_STORAGE_WRITE_FAILED:${res.status}`);
  }
}

async function removeReservationFromStorage(token, { fetchImpl = globalThis.fetch, env = process.env } = {}) {
  const cfg = supabaseStorageConfig(env);
  if (!cfg) return;
  const objectUrl = `${cfg.url}/storage/v1/object/${UPLOAD_BUCKET}/reserved-uploads/${token}.json`;
  const res = await fetchImpl(objectUrl, {
    method: 'DELETE',
    signal: AbortSignal.timeout(10000),
    headers: cfg.auth,
  });
  if (!res.ok && res.status !== 404 && res.status !== 400) {
    throw new Error(`UPLOAD_STORAGE_DELETE_FAILED:${res.status}`);
  }
}

async function loadReservationFromStorage(token, { fetchImpl = globalThis.fetch, env = process.env } = {}) {
  const cfg = supabaseStorageConfig(env);
  if (!cfg) return null;
  const objectUrl = `${cfg.url}/storage/v1/object/${UPLOAD_BUCKET}/reserved-uploads/${token}.json`;
  const res = await fetchImpl(objectUrl, {
    method: 'GET',
    signal: AbortSignal.timeout(15000),
    headers: cfg.auth,
  });
  if (res.status === 404 || res.status === 400) return null;
  if (!res.ok) {
    throw new Error(`UPLOAD_STORAGE_READ_FAILED:${res.status}`);
  }
  const parsed = JSON.parse(await res.text());
  if (!parsed || parsed.expires_at <= Date.now()) {
    await removeReservationFromStorage(token, { fetchImpl, env });
    return null;
  }
  const rec = {
    upload_token: parsed.upload_token,
    user: parsed.user,
    file_name: parsed.file_name,
    expires_at: parsed.expires_at,
    bytes: parsed.bytes_b64 ? Buffer.from(parsed.bytes_b64, 'base64') : null,
    text: parsed.text ?? null,
    mime_type: parsed.mime_type ?? null,
  };
  _uploadReservations.set(token, rec);
  return rec;
}

function sweepExpiredReservations() {
  const now = Date.now();
  for (const [k, v] of _uploadReservations.entries()) {
    if (v.expires_at <= now) _uploadReservations.delete(k);
  }
}

export async function reserveSourceUpload({ user, file_name = 'script.md', publicUrl = '', fetchImpl = globalThis.fetch, env = process.env } = {}) {
  sweepExpiredReservations();
  const upload_token = `upload_${randomUUID().replace(/-/g, '')}`;
  const base = String(publicUrl || env?.SA_PUBLIC_URL || process.env.SA_PUBLIC_URL || '').replace(/\/+$/, '');
  const upload_url = `${base}/upload/${upload_token}`;
  const rec = {
    upload_token,
    user,
    file_name: file_name || 'script.md',
    expires_at: Date.now() + UPLOAD_TTL_MS,
    bytes: null,
    text: null,
    mime_type: null,
  };
  _uploadReservations.set(upload_token, rec);
  await saveReservationToStorage(rec, { fetchImpl, env });
  return {
    upload_token,
    upload_url,
    file_name: file_name || 'script.md',
    expires_in_seconds: UPLOAD_TTL_MS / 1000,
    how: 'PUT or POST the raw file bytes (or JSON {text, file_name}) to upload_url, then pass source_path: upload_token (or upload_url) to story_atom_start or story_atom_add_source.',
  };
}

export async function putReservedSource(tokenInput, { bytes = null, text = null, file_name = null, mime_type = null } = {}, { fetchImpl = globalThis.fetch, env = process.env } = {}) {
  sweepExpiredReservations();
  const match = String(tokenInput || '').match(/upload_[0-9a-f]{32}/i);
  const token = match ? match[0].toLowerCase() : null;
  const rec = token ? (_uploadReservations.get(token) || await loadReservationFromStorage(token, { fetchImpl, env })) : null;
  if (!rec || rec.expires_at <= Date.now()) throw new Error('NO_SUCH_UPLOAD_RESERVATION');
  if (file_name) rec.file_name = file_name;
  if (mime_type) rec.mime_type = mime_type;
  if (typeof text === 'string' && text.trim()) {
    rec.text = text;
    rec.bytes = null;
  } else if (bytes && bytes.length > 0) {
    rec.bytes = Buffer.isBuffer(bytes) ? bytes : Buffer.from(bytes);
    rec.text = null;
  } else {
    throw new Error('EMPTY_SOURCE');
  }
  _uploadReservations.set(token, rec);
  await saveReservationToStorage(rec, { fetchImpl, env });
  return {
    ok: true,
    upload_token: rec.upload_token,
    file_name: rec.file_name,
    bytes_received: rec.bytes ? rec.bytes.length : Buffer.byteLength(rec.text || '', 'utf8'),
  };
}

export async function getReservedSource(tokenOrUrl, { fetchImpl = globalThis.fetch, env = process.env } = {}) {
  sweepExpiredReservations();
  const match = String(tokenOrUrl || '').match(/upload_[0-9a-f]{32}/i);
  if (!match) return null;
  const token = match[0].toLowerCase();
  const cached = _uploadReservations.get(token);
  const rec = (cached && (cached.text || cached.bytes)) ? cached : (await loadReservationFromStorage(token, { fetchImpl, env }) || cached);
  if (!rec || rec.expires_at <= Date.now()) return null;
  if (!rec.text && !rec.bytes) return null;
  return rec;
}
