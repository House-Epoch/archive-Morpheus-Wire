// Chat files to plain text. One mechanical converter, no model: the Studio runs it once at upload (studio/store.mjs) and
// keeps the text beside the file. Formats: plain text and Markdown, .docx, legacy .doc, Final Draft .fdx (XML), and PDF.
import { inflateRawSync } from 'node:zlib';
import path from 'node:path';

export const CONVERT_CHARS = 600000; // the most text one file keeps (build_graph's text maxLength)
const PDF_PAGES = 200; // a 25 MB file can hold thousands of blank pages; the text cap alone never stops those
const DOCX_TYPE = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document';
const FDX_TYPE = 'application/x-fdx';
const XML_TYPES = new Set(['application/xml', 'text/xml']); // Final Draft files are sometimes sent as generic XML
const TEXT_TYPES = new Set(['text/plain', 'text/markdown']);

/** True when the upload is a Final Draft file: its own MIME, or generic XML named .fdx. */
export const isFdx = (name, type) => type === FDX_TYPE || (XML_TYPES.has(type) && /\.fdx$/i.test(String(name ?? '')));

/**
 * The plain text of one chat file: { text, format, truncated }. Throws when the file cannot be read or holds no text.
 * text is capped at CONVERT_CHARS (truncated says so); nothing else is cut.
 */
export async function toPlainText({ name, type, bytes }) {
  const buf = Buffer.from(bytes);
  let format, text;
  if (isFdx(name, type)) { format = 'fdx'; text = fdxText(buf.toString('utf8')); }
  else if (TEXT_TYPES.has(type)) { format = 'text'; text = buf.toString('utf8').replace(/^﻿/, '').replace(/\r\n?/g, '\n'); }
  else if (type === DOCX_TYPE) { format = 'docx'; text = await docxText(buf); }
  else if (type === 'application/msword') { format = 'doc'; text = await docText(buf); }
  else if (type === 'application/pdf') { format = 'pdf'; text = await pdfText(buf); }
  else throw new Error('unsupported_type');
  const capped = capText(text);
  if (!capped.text.trim()) throw new Error('no_text');
  return { text: capped.text, format, truncated: capped.truncated };
}

function capText(text) {
  const truncated = text.length > CONVERT_CHARS;
  return { text: truncated ? text.slice(0, CONVERT_CHARS) : text, truncated };
}

const tidy = s => s.replace(/[ \t]+/g, ' ').replace(/\n{3,}/g, '\n\n').trim();

/** Extracts the text of a PDF (pdf.js legacy build), up to PDF_PAGES pages. Throws when the file cannot be parsed. */
export async function pdfText(bytes) {
  const { getDocument } = await import('pdfjs-dist/legacy/build/pdf.mjs');
  const task = getDocument({ data: new Uint8Array(bytes), useSystemFonts: false, isEvalSupported: false, verbosity: 0 });
  try {
    const doc = await task.promise;
    let out = '';
    for (let n = 1; n <= Math.min(doc.numPages, PDF_PAGES) && out.length <= CONVERT_CHARS; n++) {
      const content = await (await doc.getPage(n)).getTextContent();
      for (const item of content.items) out += (item.str || '') + (item.hasEOL ? '\n' : ' ');
      out += '\n';
    }
    return tidy(out);
  } finally { await task.destroy(); } // also runs when the load itself failed
}

// A .docx is a zip; mammoth inflates all of it in memory. Refuse one whose declared unpacked size is out of proportion (a zip bomb).
const DOCX_UNPACKED = 50 * 1024 * 1024;

/**
 * The total unpacked size of a zip, measured by inflating each entry under a shared budget: the declared sizes are not trusted.
 * Infinity when the zip is unreadable, zip64, uses another compression method, or unpacks past the cap.
 */
export function zipUnpackedSize(bytes) {
  try {
    const eocd = bytes.lastIndexOf(Buffer.from([0x50, 0x4b, 0x05, 0x06]), bytes.length - 22);
    if (eocd < 0 || eocd + 22 > bytes.length) return Infinity;
    const count = bytes.readUInt16LE(eocd + 10), size = bytes.readUInt32LE(eocd + 12), offset = bytes.readUInt32LE(eocd + 16);
    // Canonical layout only: no zip64, no data before the first entry, the directory ends exactly at the end record.
    if (!count || count === 0xffff || offset === 0xffffffff || offset + size !== eocd || bytes.readUInt32LE(0) !== 0x04034b50) return Infinity;
    let total = 0, at = offset;
    for (let n = 0; n < count; n++) {
      if (at + 46 > eocd || bytes.readUInt32LE(at) !== 0x02014b50) return Infinity;
      const method = bytes.readUInt16LE(at + 10), packed = bytes.readUInt32LE(at + 20), local = bytes.readUInt32LE(at + 42);
      if (local + 30 > bytes.length || bytes.readUInt32LE(local) !== 0x04034b50) return Infinity;
      const start = local + 30 + bytes.readUInt16LE(local + 26) + bytes.readUInt16LE(local + 28);
      const data = bytes.subarray(start, start + packed);
      if (data.length !== packed) return Infinity;
      const budget = DOCX_UNPACKED - total;
      if (budget <= 0) return Infinity;
      if (method === 0) { if (data.length > budget) return Infinity; total += data.length; }
      else if (method === 8) total += inflateRawSync(data, { maxOutputLength: budget }).length; // throws once the output would pass the budget
      else return Infinity;
      at += 46 + bytes.readUInt16LE(at + 28) + bytes.readUInt16LE(at + 30) + bytes.readUInt16LE(at + 32);
    }
    return at === eocd ? total : Infinity;
  } catch {
    return Infinity;
  }
}

/** Extracts the raw text of a .docx (mammoth). Throws when the file is not a readable Word document or is too large unpacked. */
export async function docxText(bytes) {
  if (zipUnpackedSize(Buffer.from(bytes)) > DOCX_UNPACKED) throw new Error('docx_unpacked_too_large');
  const { default: mammoth } = await import('mammoth');
  const { value } = await mammoth.extractRawText({ buffer: Buffer.from(bytes) });
  return tidy(value);
}

/** Extracts the body text of a legacy .doc (word-extractor, pure JS). Throws when it cannot read the file. */
export async function docText(bytes) {
  // A real legacy .doc is an OLE file. A zip (a .docx renamed .doc) is refused: it would unpack without the .docx size guard.
  if (bytes[0] === 0x50 && bytes[1] === 0x4b) throw new Error('not_ole');
  const { default: WordExtractor } = await import('word-extractor');
  const doc = await new WordExtractor().extract(Buffer.from(bytes));
  return tidy(doc.getBody());
}

const XML_ENTITY = { amp: '&', lt: '<', gt: '>', quot: '"', apos: "'" };
/** Decodes the XML entities a Final Draft file uses. &amp; goes last, so "&amp;lt;" stays "&lt;". */
const codePoint = (m, n) => (n <= 0x10ffff ? String.fromCodePoint(n) : m); // a bad reference stays as written
const decodeXml = s => s
  .replace(/&(lt|gt|quot|apos);/g, (m, n) => XML_ENTITY[n])
  .replace(/&#x([0-9a-f]+);/gi, (m, h) => codePoint(m, parseInt(h, 16)))
  .replace(/&#(\d+);/g, (m, d) => codePoint(m, Number(d)))
  .replace(/&amp;/g, '&');

/**
 * The elements called `name` in an XML string, as [attributes, inner text] pairs. A linear indexOf scan, not a nested regex:
 * an unclosed tag ends the scan instead of rescanning the rest of the file (no quadratic time on a hostile file).
 */
function elements(xml, name) {
  const open = '<' + name, close = '</' + name + '>';
  const out = [];
  let at = 0;
  for (;;) {
    const start = xml.indexOf(open, at);
    if (start < 0) break;
    const next = xml[start + open.length] ?? '';
    if (!/[\s/>]/.test(next)) { at = start + open.length; continue; } // a longer name such as <TextBox> is not <Text>
    const tagEnd = xml.indexOf('>', start);
    if (tagEnd < 0) break;
    const attrs = xml.slice(start + open.length, tagEnd);
    if (attrs.endsWith('/')) { out.push([attrs.slice(0, -1), '']); at = tagEnd + 1; continue; }
    const end = xml.indexOf(close, tagEnd + 1);
    if (end < 0) break;
    out.push([attrs, xml.slice(tagEnd + 1, end)]);
    at = end + close.length;
  }
  return out;
}

/**
 * The text of a Final Draft (.fdx) screenplay: one block per <Paragraph>, its <Text> runs joined, entities decoded.
 * Scene headings and character names are upper case. Blocks are separated by a blank line. No XML library.
 */
export function fdxText(xml) {
  const blocks = [];
  for (const [attrs, body] of elements(xml, 'Paragraph')) {
    const type = (attrs.match(/\bType="([^"]*)"/) || [])[1] || '';
    const runs = elements(body, 'Text').map(([, inner]) => decodeXml(inner));
    let line = runs.join('').replace(/\s+/g, ' ').trim();
    if (!line) continue;
    if (type === 'Scene Heading' || type === 'Character') line = line.toUpperCase();
    blocks.push(line);
  }
  return blocks.join('\n\n');
}

/** A file name without its extension, for a default name (build_graph, add_source). */
export const baseName = name => path.basename(String(name ?? ''), path.extname(String(name ?? ''))) || String(name ?? '');
