// SAMO 03 upload override: convert source files to plain text before extraction.
// Upload transport, URL authorization and local-path policy stay in upload/file-start.
import { getDocument } from 'pdfjs-dist/legacy/build/pdf.mjs';
import mammoth from 'mammoth';

export const MAX_UPLOAD_BYTES = 25 * 1024 * 1024;
export const MAX_EXTRACTED_CHARS = 2_000_000;
export const MAX_PDF_PAGES = 500;
const DOCX_MIME = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document';
function cleanFileName(value) {
  if (typeof value !== 'string' || !value.trim()) return '';
  return value.split(/[\\/]/).at(-1).replace(/[\u0000-\u001f\u007f]/g, '').slice(0, 255).trim();
}

function detectedFormat(bytes) {
  const head = bytes.subarray(0, Math.min(bytes.length, 1024)).toString('latin1');
  if (/%PDF-\d(?:\.\d)?/.test(head)) return 'pdf';
  if (bytes.length >= 4 && [0x04034b50, 0x06054b50, 0x08074b50].includes(bytes.readUInt32LE(0))) return 'docx';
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
  if (format === 'binary') throw new Error('UNSUPPORTED_FILE_TYPE');
  if (format === 'docx') {
    if (mime && ![DOCX_MIME, 'application/octet-stream'].includes(mime) || extension && extension !== 'docx') {
      throw new Error('FILE_TYPE_MISMATCH');
    }
    return name;
  }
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

async function extractDocx(bytes) {
  const parts = [];
  let length = 0;
  const append = text => {
    length += text.length;
    if (length > MAX_EXTRACTED_CHARS) throw new Error('DOCUMENT_TEXT_TOO_LARGE');
    parts.push(text);
  };
  const collect = element => {
    if (element.type === 'text') append(element.value);
    else if (element.type === 'tab') append('\t');
    else if (element.type === 'break') append('\n');
    else {
      for (const child of element.children || []) collect(child);
      if (element.type === 'paragraph') append('\n\n');
    }
  };
  try {
    // extractRawText drops Word breaks and can join separate source words. The
    // documented transform hook preserves them; the empty result prevents any
    // image/HTML conversion. Mammoth is pinned because its transform API evolves.
    const result = await mammoth.convertToHtml({ buffer: bytes }, {
      externalFileAccess: false,
      includeEmbeddedStyleMap: false,
      transformDocument: document => {
        collect(document);
        return { ...document, children: [] };
      },
    });
    if (result.messages.some(message => message.type === 'error')) throw new Error('DOCX_PARSE_FAILED');
    return parts.join('');
  } catch (error) {
    if (error?.message === 'DOCUMENT_TEXT_TOO_LARGE') throw error;
    throw new Error('DOCX_PARSE_FAILED');
  }
}

export async function extractDocument(file, bytes) {
  if (!Buffer.isBuffer(bytes) || bytes.length === 0) throw new Error('EMPTY_FILE');
  if (bytes.length > MAX_UPLOAD_BYTES) throw new Error('FILE_TOO_LARGE');
  const format = detectedFormat(bytes);
  const fileName = assertMetadataMatches(file, format);
  let text = format === 'pdf' ? await extractPdf(bytes) : format === 'docx' ? await extractDocx(bytes) : decodeText(bytes);
  if (format === 'text' && cleanFileName(file.file_name).toLowerCase().endsWith('.fdx')) text = extractFdxText(text);
  if (text.length > MAX_EXTRACTED_CHARS) throw new Error('DOCUMENT_TEXT_TOO_LARGE');
  if (!text.trim()) throw new Error(format === 'pdf' ? 'PDF_NO_EXTRACTABLE_TEXT' : 'EMPTY_FILE');
  return { text, file_name: fileName || null, format };
}
