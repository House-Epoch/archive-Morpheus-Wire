import { startRun } from './core.mjs';
import { getUploadedDocument } from './upload.mjs';

export async function startUploadedRun({ file, name, agent }, {
  getDocument = getUploadedDocument,
  start = startRun,
} = {}) {
  const document = await getDocument(file);
  const inferredName = document.file_name ? document.file_name.replace(/\.[^.]+$/, '') : undefined;
  return start({ text: document.text, name: name || inferredName, agent });
}
