// SOURCES - DECIDED WITH NIK (uploads): Story Atom owns source conversion. PDF, DOCX, TXT and MD are converted to
// plain text on upload and stored as the sa_sources text, before EXTRACT runs. Then the text is cut into
// 25-word time points (rule 17: 25 words = 1 time point = 5 s), numbered after any existing ones.
import { createHash } from 'node:crypto';
import { extractDocument, getUploadedDocument } from '../upload.mjs';
import { sourceId, timePointId } from './ids.mjs';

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

export async function segmentSource(store, project_id, source_id) {
  const src = await store.get('sa_sources', { project_id, id: source_id });
  if (!src) throw new Error('NO_SUCH_SOURCE');
  const w = words(src.text), start = (await store.list('sa_time_points', { project_id })).length, ids = [];
  for (let i = 0; i < w.length; i += TIME_POINT_WORDS) {
    const order = start + ids.length + 1, id = timePointId(order);
    await store.insert('sa_time_points', { project_id, id, order, text: w.slice(i, i + TIME_POINT_WORDS).join(' '),
      source_span: { source_id, word_start: i, word_end: Math.min(i + TIME_POINT_WORDS, w.length) - 1 },
      location: null, cast: [], props: [], action: null, dialogue: [], time_of_day: null });
    ids.push(id);
  }
  return ids;
}
