import { lookup } from 'node:dns/promises';
import { BlockList, isIP } from 'node:net';
import https from 'node:https';
import { getDocument } from 'pdfjs-dist/legacy/build/pdf.mjs';
import { isZip, docxToText } from './docx.mjs';

export const MAX_UPLOAD_BYTES = 25 * 1024 * 1024;
export const MAX_EXTRACTED_CHARS = 2_000_000;
export const MAX_PDF_PAGES = 500;
export const DOWNLOAD_TIMEOUT_MS = 12_000;

export const OPENAI_FILE_SCHEMA = {
  type: 'object',
  description: 'The service receives an uploaded-file object with download_url and file_id. A supporting host may expose a local-path upload interface for this annotated parameter. Without that explicit interface, supply the object or extract the complete document and submit text; the service cannot read an untransformed host path.',
  properties: {
    download_url: { type: 'string' },
    file_id: { type: 'string' },
    mime_type: { type: 'string' },
    file_name: { type: 'string' },
  },
  required: ['download_url', 'file_id'],
  additionalProperties: false,
};

const blockedIPv4 = new BlockList();
const blockedIPv6 = new BlockList();
for (const [address, prefix, type] of [
  ['0.0.0.0', 8, 'ipv4'], ['10.0.0.0', 8, 'ipv4'], ['100.64.0.0', 10, 'ipv4'],
  ['127.0.0.0', 8, 'ipv4'], ['169.254.0.0', 16, 'ipv4'], ['172.16.0.0', 12, 'ipv4'],
  ['192.0.0.0', 24, 'ipv4'], ['192.0.2.0', 24, 'ipv4'], ['192.88.99.0', 24, 'ipv4'],
  ['192.168.0.0', 16, 'ipv4'], ['198.18.0.0', 15, 'ipv4'], ['198.51.100.0', 24, 'ipv4'],
  ['203.0.113.0', 24, 'ipv4'], ['224.0.0.0', 4, 'ipv4'], ['240.0.0.0', 4, 'ipv4'],
  ['::', 128, 'ipv6'], ['::1', 128, 'ipv6'], ['::ffff:0:0', 96, 'ipv6'],
  ['64:ff9b:1::', 48, 'ipv6'], ['100::', 64, 'ipv6'], ['2001::', 23, 'ipv6'],
  ['2001:db8::', 32, 'ipv6'], ['2002::', 16, 'ipv6'], ['fc00::', 7, 'ipv6'],
  ['fe80::', 10, 'ipv6'], ['ff00::', 8, 'ipv6'],
]) (type === 'ipv4' ? blockedIPv4 : blockedIPv6).addSubnet(address, prefix, type);

function isPublicAddress(address, family = isIP(address)) {
  if (family === 4) return !blockedIPv4.check(address, 'ipv4');
  if (family === 6) return !blockedIPv6.check(address, 'ipv6');
  return false;
}

async function resolvePublic(hostname, lookupImpl = lookup) {
  if (!hostname || hostname.endsWith('.') || hostname === 'localhost' || hostname.includes('..')) {
    throw new Error('FILE_URL_NOT_ALLOWED');
  }
  if (isIP(hostname)) throw new Error('FILE_URL_NOT_ALLOWED');
  let records;
  let timer;
  try {
    records = await Promise.race([
      lookupImpl(hostname, { all: true, verbatim: true }),
      new Promise((_, reject) => { timer = setTimeout(() => reject(new Error('FILE_DOWNLOAD_TIMEOUT')), DOWNLOAD_TIMEOUT_MS); }),
    ]);
  }
  catch (error) {
    if (error?.message === 'FILE_DOWNLOAD_TIMEOUT') throw error;
    throw new Error('FILE_HOST_UNAVAILABLE');
  }
  finally { clearTimeout(timer); }
  if (!records.length || records.some(record => !isPublicAddress(record.address, record.family))) {
    throw new Error('FILE_URL_NOT_ALLOWED');
  }
  return records.find(record => record.family === 4) || records[0];
}

export async function validateDownloadUrl(downloadUrl, { lookupImpl = lookup } = {}) {
  let url;
  try { url = new URL(downloadUrl); } catch { throw new Error('INVALID_FILE_URL'); }
  if (url.protocol !== 'https:' || url.username || url.password || url.port && url.port !== '443') {
    throw new Error('FILE_URL_NOT_ALLOWED');
  }
  const resolved = await resolvePublic(url.hostname, lookupImpl);
  return { url, resolved };
}

function getHttps(url, resolved, { timeoutMs = DOWNLOAD_TIMEOUT_MS, maxBytes = MAX_UPLOAD_BYTES } = {}) {
  return new Promise((resolve, reject) => {
    const request = https.request({
      protocol: 'https:', hostname: url.hostname, port: 443,
      path: `${url.pathname}${url.search}`, method: 'GET', servername: url.hostname,
      headers: { accept: 'application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,text/plain,text/markdown,application/octet-stream' },
      lookup: (_hostname, options, callback) => {
        const records = [{ address: resolved.address, family: resolved.family }];
        if (options?.all) callback(null, records);
        else callback(null, resolved.address, resolved.family);
      },
    }, response => {
      const status = response.statusCode ?? 0;
      if ([301, 302, 303, 307, 308].includes(status)) {
        response.resume();
        resolve({ status, location: response.headers.location });
        return;
      }
      if (status < 200 || status >= 300) {
        response.resume();
        reject(new Error('FILE_DOWNLOAD_FAILED'));
        return;
      }
      const declaredSize = Number(response.headers['content-length'] || 0);
      if (declaredSize > maxBytes) {
        response.destroy();
        reject(new Error('FILE_TOO_LARGE'));
        return;
      }
      const chunks = [];
      let size = 0;
      response.on('data', chunk => {
        size += chunk.length;
        if (size > maxBytes) {
          response.destroy(new Error('FILE_TOO_LARGE'));
          return;
        }
        chunks.push(chunk);
      });
      response.on('end', () => resolve({ status, data: Buffer.concat(chunks), contentType: response.headers['content-type'] || '' }));
      response.on('error', error => reject(error.message === 'FILE_TOO_LARGE' ? error : new Error('FILE_DOWNLOAD_FAILED')));
    });
    const deadline = setTimeout(() => request.destroy(new Error('FILE_DOWNLOAD_TIMEOUT')), timeoutMs);
    request.setTimeout(timeoutMs, () => request.destroy(new Error('FILE_DOWNLOAD_TIMEOUT')));
    request.on('close', () => clearTimeout(deadline));
    request.on('error', error => reject(['FILE_TOO_LARGE', 'FILE_DOWNLOAD_TIMEOUT'].includes(error.message) ? error : new Error('FILE_DOWNLOAD_FAILED')));
    request.end();
  });
}

export function readableUploadError(error) {
  const messages = {
    CHOOSE_ONE_SOURCE: 'Provide exactly one source: an attached file (file or source_path) or text, not several.',
    MISSING_SOURCE: 'Attach a script or provide its text to start a Story Atom run.',
    NO_SUCH_SOURCE: 'The source file could not be found. Attach the file again or provide its text.',
    SOURCE_PATH_DISABLED: 'This cloud service cannot read a host workspace path. Supply an uploaded-file object or the complete extracted source text.',
    INVALID_FILE: 'The service needs an uploaded-file object with download_url and file_id. The host did not supply one. Use its supported upload interface, or extract the complete source and submit text; an untransformed workspace path cannot be read here.',
    INVALID_FILE_URL: 'The attachment download link was invalid. Please attach the file again.',
    FILE_URL_NOT_ALLOWED: 'The attachment link did not pass the secure download checks.',
    FILE_HOST_UNAVAILABLE: 'The attachment host could not be reached. Please try again.',
    FILE_DOWNLOAD_TIMEOUT: 'Downloading the attachment took too long. Please try again.',
    FILE_DOWNLOAD_FAILED: 'The attachment could not be downloaded. Please attach it again.',
    FILE_TOO_LARGE: 'The upload exceeds the 25 MB file limit.',
    EMPTY_FILE: 'The attached file is empty.',
    UNSUPPORTED_FILE_TYPE: 'Use a PDF, a Word .docx, or a UTF-8 script file: .txt, .md, .fountain, or .fdx.',
    DOCX_PARSE_FAILED: 'The Word document could not be read. Try saving it again as a standard .docx.',
    FILE_TYPE_MISMATCH: 'The file contents do not match the file type or name.',
    UNSUPPORTED_FILE_ENCODING: 'Text scripts must use UTF-8 encoding.',
    PDF_TOO_MANY_PAGES: `PDFs are limited to ${MAX_PDF_PAGES} pages.`,
    DOCUMENT_TEXT_TOO_LARGE: 'The extracted document text exceeds the 2 million character limit.',
    PDF_NO_EXTRACTABLE_TEXT: 'This PDF has no selectable text. Use a text based PDF or provide the script text.',
    PDF_PARSE_FAILED: 'The PDF could not be read. Try saving it again as a standard PDF.',
    EMPTY_SOURCE: 'The attached document contains no usable text.',
  };
  return messages[error?.message] || 'The document could not be processed. Please try again.';
}

export async function downloadFile(downloadUrl, {
  lookupImpl = lookup,
  requestImpl = getHttps,
  maxBytes = MAX_UPLOAD_BYTES,
  timeoutMs = DOWNLOAD_TIMEOUT_MS,
  maxRedirects = 2,
} = {}) {
  let current = downloadUrl;
  for (let redirects = 0; redirects <= maxRedirects; redirects++) {
    const { url, resolved } = await validateDownloadUrl(current, { lookupImpl });
    const result = await requestImpl(url, resolved, { maxBytes, timeoutMs });
    if (result.data) return result;
    if (![301, 302, 303, 307, 308].includes(result.status) || !result.location || redirects === maxRedirects) {
      throw new Error('FILE_DOWNLOAD_FAILED');
    }
    try { current = new URL(result.location, url).href; } catch { throw new Error('INVALID_FILE_URL'); }
  }
  throw new Error('FILE_DOWNLOAD_FAILED');
}

function cleanFileName(value) {
  if (typeof value !== 'string' || !value.trim()) return '';
  return value.split(/[\\/]/).at(-1).replace(/[\u0000-\u001f\u007f]/g, '').slice(0, 255).trim();
}

function detectedFormat(bytes) {
  const head = bytes.subarray(0, Math.min(bytes.length, 1024)).toString('latin1');
  if (/%PDF-\d(?:\.\d)?/.test(head)) return 'pdf';
  if (isZip(bytes)) return 'zip';
  if (bytes.includes(0)) return 'binary';
  return 'text';
}

function assertMetadataMatches(file, format) {
  const mime = String(file.mime_type || '').split(';')[0].trim().toLowerCase();
  const name = cleanFileName(file.file_name);
  const extension = name.includes('.') ? name.split('.').at(-1).toLowerCase() : '';
  const pdfHint = mime === 'application/pdf' || extension === 'pdf';
  const textMimes = new Set(['text/plain', 'text/markdown', 'application/x-fountain', 'application/octet-stream']);
  const textExtensions = new Set(['txt', 'md', 'fountain', 'fdx', 'text']);
  if (format === 'zip') {   // the only zip we take is a Word .docx
    const docxMime = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document';
    const docxHint = extension === 'docx' || mime === docxMime;
    // Host uploads may contain only file_id + download_url. DOCX is a ZIP:
    // allow neutral metadata, then require word/document.xml in docxToText.
    const neutral = ['', 'zip', 'bin'].includes(extension) && ['', 'application/octet-stream', 'application/zip', 'application/x-zip-compressed'].includes(mime);
    if (neutral || docxHint && (!extension || extension === 'docx') && ['', docxMime, 'application/octet-stream', 'application/zip'].includes(mime)) return name;
    throw new Error(docxHint ? 'FILE_TYPE_MISMATCH' : 'UNSUPPORTED_FILE_TYPE');
  }
  if (format === 'binary') throw new Error('UNSUPPORTED_FILE_TYPE');
  if (format === 'pdf' && (mime && mime !== 'application/pdf' && !['application/octet-stream', ''].includes(mime) || extension && extension !== 'pdf')) {
    throw new Error('FILE_TYPE_MISMATCH');
  }
  if (format === 'text' && (pdfHint || mime && !textMimes.has(mime) || extension && !textExtensions.has(extension))) {
    throw new Error(pdfHint ? 'FILE_TYPE_MISMATCH' : 'UNSUPPORTED_FILE_TYPE');
  }
  return name;
}

function decodeText(bytes) {
  try { return new TextDecoder('utf-8', { fatal: true }).decode(bytes).replace(/^\uFEFF/, ''); }
  catch { throw new Error('UNSUPPORTED_FILE_ENCODING'); }
}

function extractFdxText(text) {
  return text
    .replace(/<\?xml[\s\S]*?\?>/gi, ' ')
    .replace(/<!--([\s\S]*?)-->/g, ' ')
    .replace(/<!\[CDATA\[([\s\S]*?)\]\]>/g, '$1')
    .replace(/<[^>]*>/g, ' ')
    .replace(/&(?:amp|lt|gt|quot|apos);/g, entity => ({ '&amp;': '&', '&lt;': '<', '&gt;': '>', '&quot;': '"', '&apos;': "'" })[entity])
    .replace(/&#(\d+);/g, (_entity, code) => String.fromCodePoint(Number(code)))
    .replace(/&#x([0-9a-f]+);/gi, (_entity, code) => String.fromCodePoint(Number.parseInt(code, 16)))
    .replace(/[\t ]+/g, ' ')
    .replace(/ *\n+ */g, '\n')
    .trim();
}

async function extractPdf(bytes) {
  const loadingTask = getDocument({
    data: new Uint8Array(bytes),
    disableWorker: true,
    isEvalSupported: false,
    useSystemFonts: false,
    verbosity: 0,
  });
  try {
    const document = await loadingTask.promise;
    if (document.numPages > MAX_PDF_PAGES) throw new Error('PDF_TOO_MANY_PAGES');
    const pages = [];
    let charCount = 0;
    for (let pageNumber = 1; pageNumber <= document.numPages; pageNumber++) {
      const page = await document.getPage(pageNumber);
      const { items } = await page.getTextContent();
      const line = items.map(item => item.str + (item.hasEOL ? '\n' : ' ')).join('').trim();
      charCount += line.length;
      if (charCount > MAX_EXTRACTED_CHARS) throw new Error('DOCUMENT_TEXT_TOO_LARGE');
      pages.push(line);
      page.cleanup();
    }
    const text = pages.filter(Boolean).join('\n\n').trim();
    if (!text) throw new Error('PDF_NO_EXTRACTABLE_TEXT');
    return text;
  } catch (error) {
    if (error instanceof Error && /^[A-Z_]+$/.test(error.message)) throw error;
    throw new Error('PDF_PARSE_FAILED');
  } finally {
    await loadingTask.destroy().catch(() => {});
  }
}

export async function extractDocument(file, bytes) {
  if (!Buffer.isBuffer(bytes) || bytes.length === 0) throw new Error('EMPTY_FILE');
  if (bytes.length > MAX_UPLOAD_BYTES) throw new Error('FILE_TOO_LARGE');
  const format = detectedFormat(bytes);
  const fileName = assertMetadataMatches(file, format);
  let text = format === 'pdf' ? await extractPdf(bytes) : format === 'zip' ? docxToText(bytes) : decodeText(bytes);
  if (format === 'text' && cleanFileName(file.file_name).toLowerCase().endsWith('.fdx')) text = extractFdxText(text);
  if (text.length > MAX_EXTRACTED_CHARS) throw new Error('DOCUMENT_TEXT_TOO_LARGE');
  if (!text.trim()) throw new Error(format === 'pdf' ? 'PDF_NO_EXTRACTABLE_TEXT' : format === 'zip' ? 'EMPTY_SOURCE' : 'EMPTY_FILE');
  return { text, file_name: fileName || null, format: format === 'zip' ? 'docx' : format };
}

export function validateUploadedFile(file) {
  if (!file || typeof file !== 'object' || Array.isArray(file)) throw new Error('INVALID_FILE');
  if (typeof file.file_id !== 'string' || !file.file_id.trim() || file.file_id.length > 256) throw new Error('INVALID_FILE');
  if (typeof file.download_url !== 'string' || !file.download_url.trim() || file.download_url.length > 8192) throw new Error('INVALID_FILE_URL');
  if (file.file_name != null && (typeof file.file_name !== 'string' || file.file_name.length > 1024)) throw new Error('INVALID_FILE');
  if (file.mime_type != null && (typeof file.mime_type !== 'string' || file.mime_type.length > 128)) throw new Error('INVALID_FILE');
  return file;
}

export async function getUploadedDocument(file, options = {}) {
  validateUploadedFile(file);
  const downloaded = await (options.downloadImpl || downloadFile)(file.download_url, options.downloadOptions || {});
  return extractDocument({ ...file, mime_type: file.mime_type || downloaded.contentType || '' }, downloaded.data);
}

