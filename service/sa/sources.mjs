// SOURCES - DECIDED WITH NIK (uploads): Story Atom owns source conversion. PDF, DOCX, TXT and MD are converted to
// plain text on upload and stored as the sa_sources text, before EXTRACT runs. Then the text is cut into
// exact 25-token time points (o200k_base; 25 tokens = 1 time point, 5 s each), numbered after any existing ones.
import { createHash } from 'node:crypto';
import { extractDocument, getUploadedDocument } from '../upload.mjs';
import { cutTokens } from './tokens.mjs';
import { sourceId, timePointId } from './ids.mjs';

export { TIME_POINT_TOKENS } from './tokens.mjs';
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
function withProjectLock(project_id, fn) {
  const prev = locks.get(project_id) || Promise.resolve();
  const run = prev.catch(() => {}).then(fn);
  const tail = run.catch(() => {});
  locks.set(project_id, tail);
  tail.then(() => { if (locks.get(project_id) === tail) locks.delete(project_id); });
  return run;
}

/**
 * Cut a source into exact 25-token time points (o200k_base, lossless: window texts concatenate to the source), numbered after the project's last time point.
 * Idempotent: a source that already has time points returns those ids and adds nothing (each source token maps to
 * exactly one time point). All-or-nothing: if any insert fails, the time points written for this source are removed
 * again; a numbering CONFLICT (another process took the number) retries from a fresh count.
 */
export function segmentSource(store, project_id, source_id) {
  return withProjectLock(project_id, async () => {
    const src = await store.get('sa_sources', { project_id, id: source_id });
    if (!src) throw new Error('NO_SUCH_SOURCE');
    for (let attempt = 0; attempt < 5; attempt++) {
      const existing = await store.list('sa_time_points', { project_id }, { order: 'order.asc' });
      const mine = existing.filter(t => t.source_span?.source_id === source_id);
      if (mine.length) return mine.map(t => t.id);
      const w = cutTokens(src.text), start = existing.reduce((m, t) => Math.max(m, t.order), 0), ids = [];
      try {
        for (const win of w) {
          const order = start + ids.length + 1, id = timePointId(order);
          // word_start/word_end are the legacy key names (the sa_core unique index reads word_start); they now hold TOKEN offsets
          await store.insert('sa_time_points', { project_id, id, order, text: win.text,
            source_span: { source_id, word_start: win.token_start, word_end: win.token_end - 1, token_start: win.token_start, token_end: win.token_end },
            location: null, cast: [], props: [], action: null, dialogue: [], time_of_day: null, media: [] });
          ids.push(id);
        }
        return ids;
      } catch (e) {
        for (const id of ids) await store.remove('sa_time_points', { project_id, id }).catch(() => {});
        if (e.message !== 'CONFLICT') throw e;
      }
    }
    throw new Error('TIME_POINT_ID_EXHAUSTED');
  });
}
