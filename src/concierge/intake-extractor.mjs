import crypto from 'node:crypto';
import zlib from 'node:zlib';

const SUPPORTED_FORMATS = new Set(['docx', 'pdf', 'txt', 'md', 'text']);

function decodeXmlEntities(xml) {
  return xml
    .replace(/&amp;/g, '&')
    .replace(/&lt;/g, '<')
    .replace(/&gt;/g, '>')
    .replace(/&quot;/g, '"')
    .replace(/&apos;/g, "'")
    .replace(/&#x([0-9a-fA-F]+);/g, (_, hex) => String.fromCodePoint(parseInt(hex, 16)))
    .replace(/&#([0-9]+);/g, (_, dec) => String.fromCodePoint(parseInt(dec, 10)));
}

/**
 * Extracts entries from a PKZIP archive buffer using the Central Directory
 * (handles data-descriptor bit 3 ZIPs produced by Word / LibreOffice / docx libs).
 * @param {Buffer} zipBuffer
 * @returns {Map<string, { method: number, data: Buffer }>}
 */
export function readZipEntries(zipBuffer) {
  if (!Buffer.isBuffer(zipBuffer) || zipBuffer.length < 22) {
    throw new Error('Invalid ZIP/DOCX buffer: too short');
  }

  let eocdOffset = -1;
  const minOffset = Math.max(0, zipBuffer.length - 65557);
  for (let i = zipBuffer.length - 22; i >= minOffset; i -= 1) {
    if (zipBuffer.readUInt32LE(i) === 0x06054b50) {
      eocdOffset = i;
      break;
    }
  }
  if (eocdOffset === -1) {
    throw new Error('Invalid ZIP/DOCX archive: missing End of Central Directory');
  }

  const totalEntries = zipBuffer.readUInt16LE(eocdOffset + 10);
  const cdOffset = zipBuffer.readUInt32LE(eocdOffset + 16);
  const entries = new Map();
  let cursor = cdOffset;

  for (let i = 0; i < totalEntries; i += 1) {
    if (cursor + 46 > zipBuffer.length || zipBuffer.readUInt32LE(cursor) !== 0x02014b50) {
      throw new Error('Corrupt ZIP/DOCX central directory header');
    }
    const compressionMethod = zipBuffer.readUInt16LE(cursor + 10);
    const compressedSize = zipBuffer.readUInt32LE(cursor + 20);
    const nameLen = zipBuffer.readUInt16LE(cursor + 28);
    const extraLen = zipBuffer.readUInt16LE(cursor + 30);
    const commentLen = zipBuffer.readUInt16LE(cursor + 32);
    const localHeaderOffset = zipBuffer.readUInt32LE(cursor + 42);
    const fileName = zipBuffer.subarray(cursor + 46, cursor + 46 + nameLen).toString('utf8');
    cursor += 46 + nameLen + extraLen + commentLen;

    if (localHeaderOffset + 30 > zipBuffer.length || zipBuffer.readUInt32LE(localHeaderOffset) !== 0x04034b50) {
      continue;
    }
    const localNameLen = zipBuffer.readUInt16LE(localHeaderOffset + 26);
    const localExtraLen = zipBuffer.readUInt16LE(localHeaderOffset + 28);
    const dataStart = localHeaderOffset + 30 + localNameLen + localExtraLen;
    const rawSlice = zipBuffer.subarray(dataStart, dataStart + compressedSize);

    let data;
    if (compressionMethod === 0) {
      data = Buffer.from(rawSlice);
    } else if (compressionMethod === 8) {
      data = zlib.inflateRawSync(rawSlice);
    } else {
      continue;
    }
    entries.set(fileName, { method: compressionMethod, data });
  }
  return entries;
}

/**
 * Extracts plain text from a `.docx` buffer by reading `word/document.xml`
 * via pure Node `zlib`. Zero external dependencies.
 * @param {Buffer} buffer
 * @returns {string}
 */
export function extractDocxText(buffer) {
  const entries = readZipEntries(buffer);
  const docEntry = entries.get('word/document.xml');
  if (!docEntry) {
    throw new Error('Invalid DOCX archive: missing word/document.xml');
  }
  const xml = docEntry.data.toString('utf8');
  const paragraphs = [];
  const pRegex = /<w:p\b[^>]*>([\s\S]*?)<\/w:p>/g;
  let pm;
  while ((pm = pRegex.exec(xml)) !== null) {
    const body = pm[1]
      .replace(/<w:tab\s*\/>/g, '\t')
      .replace(/<w:br\s*[^>]*\/>/g, '\n');
    const runs = [];
    const tRegex = /<w:t(?:\s+[^>]*)?>([\s\S]*?)<\/w:t>/g;
    let tm;
    while ((tm = tRegex.exec(body)) !== null) {
      runs.push(decodeXmlEntities(tm[1]));
    }
    const line = runs.join('').trimEnd();
    if (line.length > 0) {
      paragraphs.push(line);
    }
  }
  return paragraphs.join('\n\n').trim();
}

function decodePdfLiteralString(raw) {
  let out = '';
  for (let i = 0; i < raw.length; i += 1) {
    const ch = raw[i];
    if (ch !== '\\') {
      out += ch;
      continue;
    }
    i += 1;
    if (i >= raw.length) break;
    const esc = raw[i];
    if (esc === 'n') out += '\n';
    else if (esc === 'r') out += '\r';
    else if (esc === 't') out += '\t';
    else if (esc === 'b') out += '\b';
    else if (esc === 'f') out += '\f';
    else if (esc === '(' || esc === ')' || esc === '\\') out += esc;
    else if (esc === '\r' || esc === '\n') {
      if (esc === '\r' && raw[i + 1] === '\n') i += 1;
    } else if (/[0-7]/.test(esc)) {
      let oct = esc;
      if (/[0-7]/.test(raw[i + 1] ?? '')) { oct += raw[++i]; }
      if (/[0-7]/.test(raw[i + 1] ?? '')) { oct += raw[++i]; }
      out += String.fromCharCode(parseInt(oct, 8));
    } else {
      out += esc;
    }
  }
  return out;
}

function decodePdfHexString(hexRaw) {
  const hex = hexRaw.replace(/\s+/g, '');
  const padded = hex.length % 2 === 1 ? `${hex}0` : hex;
  const bytes = Buffer.from(padded, 'hex');
  if (bytes.length >= 2 && bytes[0] === 0xfe && bytes[1] === 0xff) {
    let out = '';
    for (let i = 2; i + 1 < bytes.length; i += 2) {
      out += String.fromCharCode(bytes.readUInt16BE(i));
    }
    return out;
  }
  return bytes.toString('latin1');
}

function extractTextFromPdfContentStream(content) {
  const chunks = [];
  const btRegex = /\bBT\b([\s\S]*?)\bET\b/g;
  let bm;
  while ((bm = btRegex.exec(content)) !== null) {
    const block = bm[1];
    const opRegex = /(\((?:\\.|[^\\()])*\)|<[0-9a-fA-F\s]+>)\s*(?:Tj|'|")|\[([\s\S]*?)\]\s*TJ/g;
    let om;
    while ((om = opRegex.exec(block)) !== null) {
      if (om[1]) {
        const tok = om[1];
        chunks.push(tok.startsWith('(') ? decodePdfLiteralString(tok.slice(1, -1)) : decodePdfHexString(tok.slice(1, -1)));
      } else if (om[2]) {
        const inner = om[2];
        const partRegex = /\((?:\\.|[^\\()])*\)|<[0-9a-fA-F\s]+>/g;
        let part;
        const joined = [];
        while ((part = partRegex.exec(inner)) !== null) {
          const tok = part[0];
          joined.push(tok.startsWith('(') ? decodePdfLiteralString(tok.slice(1, -1)) : decodePdfHexString(tok.slice(1, -1)));
        }
        if (joined.length > 0) chunks.push(joined.join(''));
      }
    }
    if (chunks.length > 0) chunks.push('\n');
  }
  return chunks.join(' ').replace(/[ \t]+\n/g, '\n').replace(/\n{3,}/g, '\n\n').trim();
}

/**
 * Pure-Node fallback PDF text extractor for uncompressed & `/FlateDecode` streams.
 * Host applications (such as cloud-studio) may pass a richer `pdfExtractor` adapter hook.
 * @param {Buffer} buffer
 * @returns {string}
 */
export function extractPdfTextBasic(buffer) {
  const latin = buffer.toString('latin1');
  if (!latin.startsWith('%PDF-')) {
    throw new Error('Invalid PDF header');
  }

  const parts = [];
  const streamRegex = /<<([\s\S]*?)>>\s*stream\r?\n([\s\S]*?)\r?\n?endstream/g;
  let sm;
  while ((sm = streamRegex.exec(latin)) !== null) {
    const dict = sm[1];
    const streamBodyLatin = sm[2];
    let streamText = streamBodyLatin;
    if (/\/FlateDecode\b/.test(dict)) {
      const startOffset = sm.index + sm[0].indexOf('stream') + 6;
      const newlineLen = latin[startOffset] === '\r' && latin[startOffset + 1] === '\n' ? 2 : 1;
      const bodyStart = startOffset + newlineLen;
      const bodyEnd = bodyStart + streamBodyLatin.length;
      const compressed = buffer.subarray(bodyStart, bodyEnd);
      try {
        streamText = zlib.inflateSync(compressed).toString('latin1');
      } catch {
        continue;
      }
    }
    const extracted = extractTextFromPdfContentStream(streamText);
    if (extracted) parts.push(extracted);
  }
  return parts.join('\n\n').trim();
}

function inferFormat({ fileName = '', mimeType = '', format = null }) {
  if (format && SUPPORTED_FORMATS.has(String(format).toLowerCase())) {
    const norm = String(format).toLowerCase();
    return norm === 'text' ? 'txt' : norm;
  }
  const lowerName = String(fileName).toLowerCase();
  if (lowerName.endsWith('.docx')) return 'docx';
  if (lowerName.endsWith('.pdf')) return 'pdf';
  if (lowerName.endsWith('.md')) return 'md';
  if (lowerName.endsWith('.txt')) return 'txt';

  const lowerMime = String(mimeType).toLowerCase();
  if (lowerMime.includes('wordprocessingml')) return 'docx';
  if (lowerMime.includes('pdf')) return 'pdf';
  return 'txt';
}

function toBuffer(input) {
  if (Buffer.isBuffer(input)) return input;
  if (input instanceof Uint8Array) return Buffer.from(input);
  if (typeof input === 'string') return Buffer.from(input, 'base64');
  return null;
}

/**
 * Extracts structured script text from `.docx`, `.pdf`, `.txt`, or `.md` intake payloads.
 * Supports pluggable `pdfExtractor` / `docxExtractor` adapter hooks while working standalone
 * in pure Node with zero external dependencies.
 */
export async function extractIntakeScript({
  fileName = 'script.txt',
  mimeType = '',
  format = null,
  text = null,
  contentBase64 = null,
  buffer = null,
  docxExtractor = null,
  pdfExtractor = null,
} = {}) {
  const resolvedFormat = inferFormat({ fileName, mimeType, format });

  let extractedText = '';
  let rawBytes = null;

  if (typeof text === 'string' && text.trim().length > 0 && !contentBase64 && !buffer) {
    extractedText = text.trim();
    rawBytes = Buffer.from(extractedText, 'utf8');
  } else {
    rawBytes = toBuffer(buffer ?? contentBase64);
    if (!rawBytes || rawBytes.length === 0) {
      throw new Error('Intake payload requires non-empty text, contentBase64, or buffer');
    }

    if (resolvedFormat === 'docx') {
      extractedText = typeof docxExtractor === 'function'
        ? await docxExtractor(rawBytes, { fileName, mimeType })
        : extractDocxText(rawBytes);
    } else if (resolvedFormat === 'pdf') {
      extractedText = typeof pdfExtractor === 'function'
        ? await pdfExtractor(rawBytes, { fileName, mimeType })
        : extractPdfTextBasic(rawBytes);
    } else {
      extractedText = rawBytes.toString('utf8').trim();
    }
  }

  const normalizedText = String(extractedText ?? '').replace(/\r\n/g, '\n').trim();
  if (!normalizedText) {
    throw new Error(`No readable script text could be extracted from ${fileName}`);
  }

  const sha256 = crypto.createHash('sha256').update(rawBytes).digest('hex');
  const words = normalizedText.split(/\s+/).filter(Boolean);
  const lines = normalizedText.split('\n').filter((l) => l.trim().length > 0);
  const estimatedTimePoints = Math.max(1, Math.ceil(words.length / 25));

  return {
    ok: true,
    contract: 'story.intake_extracted/1',
    fileName,
    format: resolvedFormat,
    byteLength: rawBytes.length,
    sha256,
    wordCount: words.length,
    lineCount: lines.length,
    estimatedTimePoints,
    text: normalizedText,
  };
}
