import { readFileSync } from 'node:fs';
import { startRun } from './core.mjs';
import { getUploadedDocument, extractDocument } from './upload.mjs';

export async function startUploadedRun({ file, name, agent }, {
  getDocument = getUploadedDocument,
  start = startRun,
} = {}) {
  const document = await getDocument(file);
  const inferredName = document.file_name ? document.file_name.replace(/\.[^.]+$/, '') : undefined;
  return start({ text: document.text, name: name || inferredName, agent });
}

// source_path is the public attachment argument: the host may transform an uploaded file's
// path into a URL (fetched through the guarded downloader), or a local path may be read
// directly when the deployment is not text-only.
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
    const document = await getDocument({ download_url: src, file_id: 'source_path', ...(fileName ? { file_name: fileName } : {}) });
    const inferredName = document.file_name ? document.file_name.replace(/\.[^.]+$/, '') : undefined;
    return start({ text: document.text, name: name || inferredName, agent });
  }
  if (textOnly) throw new Error('SOURCE_PATH_DISABLED');
  let bytes;
  try { bytes = readFile(src); } catch { throw new Error('NO_SUCH_SOURCE'); }
  const fileName = String(src).split(/[\\/]/).at(-1) || null;
  const document = await extract({ file_name: fileName }, bytes);
  return start({ text: document.text, name: name || (fileName ? fileName.replace(/\.[^.]+$/, '') : undefined), agent });
}
