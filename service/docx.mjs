// DOCX -> plain text without dependencies: read word/document.xml out of the zip and keep the text runs.
// (DECIDED WITH NIK: Story Atom converts PDF, DOCX, TXT and MD uploads to plain text before EXTRACT.)
import { inflateRawSync } from 'node:zlib';

const MAX_XML_BYTES = 64 * 1024 * 1024;
export const isZip = bytes => bytes.length > 4 && bytes.readUInt32LE(0) === 0x04034b50;

function readEntry(zip, wanted) {
  // End of central directory: last 22..(22 + 65535) bytes
  let eocd = -1;
  for (let i = zip.length - 22; i >= Math.max(0, zip.length - 22 - 0xffff); i--) if (zip.readUInt32LE(i) === 0x06054b50) { eocd = i; break; }
  if (eocd < 0) throw new Error('DOCX_PARSE_FAILED');
  const count = zip.readUInt16LE(eocd + 10);
  let p = zip.readUInt32LE(eocd + 16);
  for (let n = 0; n < count; n++) {
    if (p + 46 > zip.length || zip.readUInt32LE(p) !== 0x02014b50) throw new Error('DOCX_PARSE_FAILED');
    const method = zip.readUInt16LE(p + 10), size = zip.readUInt32LE(p + 20), full = zip.readUInt32LE(p + 24);
    const nameLen = zip.readUInt16LE(p + 28), extraLen = zip.readUInt16LE(p + 30), commentLen = zip.readUInt16LE(p + 32);
    const local = zip.readUInt32LE(p + 42), name = zip.toString('utf8', p + 46, p + 46 + nameLen);
    if (name === wanted) {
      if (zip.readUInt32LE(local) !== 0x04034b50) throw new Error('DOCX_PARSE_FAILED');
      const start = local + 30 + zip.readUInt16LE(local + 26) + zip.readUInt16LE(local + 28), data = zip.subarray(start, start + size);
      if (full > MAX_XML_BYTES) throw new Error('DOCUMENT_TEXT_TOO_LARGE');
      if (method === 0) return data;
      if (method === 8) return inflateRawSync(data, { maxOutputLength: MAX_XML_BYTES });
      throw new Error('DOCX_PARSE_FAILED');
    }
    p += 46 + nameLen + extraLen + commentLen;
  }
  throw new Error('DOCX_PARSE_FAILED');
}

const ENTITIES = { amp: '&', lt: '<', gt: '>', quot: '"', apos: "'" };
// a numeric entity outside Unicode (&#99999999;) is a broken document, not an internal error
const codePoint = n => { if (!Number.isInteger(n) || n < 0 || n > 0x10ffff) throw new Error('DOCX_PARSE_FAILED'); return String.fromCodePoint(n); };
const decode = s => s.replace(/&(amp|lt|gt|quot|apos);/g, (_m, e) => ENTITIES[e])
  .replace(/&#(\d+);/g, (_m, c) => codePoint(Number(c)))
  .replace(/&#x([0-9a-f]+);/gi, (_m, c) => codePoint(Number.parseInt(c, 16)));

export function docxToText(bytes) {
  let xml;
  try { xml = readEntry(bytes, 'word/document.xml').toString('utf8'); }
  catch (e) { throw new Error(e.message === 'DOCUMENT_TEXT_TOO_LARGE' ? e.message : 'DOCX_PARSE_FAILED'); }
  const body = xml.replace(/<w:tab\/>/g, '\t').replace(/<w:(br|cr)\b[^>]*\/>/g, '\n').replace(/<\/w:p>/g, '\n');
  let out = '';
  for (const m of body.matchAll(/<w:t(?:\s[^>]*)?>([\s\S]*?)<\/w:t>|(\n|\t)/g)) out += m[1] !== undefined ? decode(m[1]) : m[2];
  return out.replace(/[ \t]+\n/g, '\n').replace(/\n{3,}/g, '\n\n').trim();
}
