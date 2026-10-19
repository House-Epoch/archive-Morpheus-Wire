import { readFileSync } from 'node:fs';
import { startRun } from './core.mjs';
import { getUploadedDocument, extractDocument } from './upload.mjs';

function sourceDocument(document) {
  return { text: document.text, name: document.file_name ? document.file_name.replace(/\.[^.]+$/, '') : undefined };
}

export async function startUploadedRun({ file, name, agent }, {
  getDocument = getUploadedDocument,
  start = startRun,
} = {}) {
  return start({ name, agent }, { loadSource: async () => sourceDocument(await getDocument(file)) });
}

// The run is reserved before download/conversion. The existing next/submit loop
// waits for source readiness; no server-side model fills a graph form.
const isUrl = s => /^https?:\/\//i.test(String(s));

export async function startSourceRun({ source_path, name, agent }, {
  getDocument = getUploadedDocument,
  extract = extractDocument,
  readFile = readFileSync,
  textOnly = process.env.SA_TEXT_ONLY === 'true',
  start = startRun,
} = {}) {
  const src = String(source_path || '').trim();
  if (!src) throw new Error('MISSING_SOURCE');
  if (isUrl(src)) {
    let fileName = null;
    try { const u = new URL(src); fileName = decodeURIComponent(u.pathname.split('/').filter(Boolean).at(-1) || '') || null; }
    catch { throw new Error('INVALID_FILE_URL'); }
    return start({ name, agent }, { loadSource: async () => sourceDocument(await getDocument({
      download_url: src, file_id: 'source_path', ...(fileName ? { file_name: fileName } : {}),
    })) });
  }
  if (textOnly) throw new Error('SOURCE_PATH_DISABLED');
  return start({ name, agent }, { loadSource: async () => {
    let bytes;
    try { bytes = readFile(src); } catch { throw new Error('NO_SUCH_SOURCE'); }
    const fileName = src.split(/[\\/]/).at(-1) || null;
    return sourceDocument(await extract({ file_name: fileName }, bytes));
  } });
}
