// Chat attachments: the upload allowlist, the stored metadata, and what each kind becomes in the chat model's turn.
//   Images go to the model as image parts (data URLs), PDFs, Word documents and text files as extracted text, audio and video as a note.
import { inflateRawSync } from 'node:zlib';

export const ATTACHMENT_LIMIT = 25 * 1024 * 1024;
export const ATTACHMENT_ID = /^att_[0-9a-f]{16}$/;
const TEXT_CHARS = 200000;
const PDF_PAGES = 200; // a 25 MB file can hold thousands of blank pages; the text cap alone never stops those

const KINDS = {
  'image/png': 'image', 'image/jpeg': 'image', 'image/webp': 'image', 'image/gif': 'image',
  'application/pdf': 'pdf',
  // .docx is read as text; legacy .doc (application/msword) is accepted but cannot be read here (see docNote).
  'application/vnd.openxmlformats-officedocument.wordprocessingml.document': 'doc', 'application/msword': 'doc',
  'audio/mpeg': 'audio', 'audio/wav': 'audio', 'audio/x-wav': 'audio', 'audio/ogg': 'audio', 'audio/mp4': 'audio', 'audio/x-m4a': 'audio', 'audio/aac': 'audio',
  'video/mp4': 'video', 'video/webm': 'video', 'video/quicktime': 'video',
  'text/plain': 'text', 'text/markdown': 'text',
};

const fail = (status, message) => Object.assign(new Error(message), { status });

/** Validates one upload and returns its stored metadata. The name is display text only: it never becomes a path. */
export function attachmentMeta({ name, type, bytes }) {
  const kind = KINDS[type];
  if (!kind) throw fail(415, 'attachment_type');
  if (!bytes || !bytes.length) throw fail(400, 'invalid_attachment');
  if (bytes.length > ATTACHMENT_LIMIT) throw fail(413, 'attachment_too_large');
  const clean = String(name ?? '').replace(/[\u0000-\u001f\u007f"]/g, ' ').trim();
  if (!clean || clean.length > 200) throw fail(400, 'invalid_name');
  return { name: clean, type, size: bytes.length, kind };
}

/** The metadata a transcript and the stored chat entry keep (never bytes). */
export const attachmentRef = ({ id, name, type, size, kind, media_id }) => ({ id, name, type, size, kind, ...(media_id ? { media_id } : {}) });

// Morpheus Wire takes these image types only (its mime enum has no GIF).
const MEDIA_EXT = { 'image/png': '.png', 'image/jpeg': '.jpg', 'image/webp': '.webp' };

/**
 * An attached image also goes into Morpheus Wire, so the chat can link it to a story node. upload(file) is
 * uploadMedia bound to the person's session. Whatever fails, the attachment stays usable: media_id or media_error is
 * stored on it (the error is the coded reason, such as media_upload_unavailable).
 */
export async function storeAttachmentMedia({ store, user, project, attachment, bytes, type, upload }) {
  let media;
  if (!MEDIA_EXT[type]) media = { media_error: 'media_type_unsupported' };
  else {
    try {
      const stored = await upload({ bytes, mime_type: type, filename: attachment.id + MEDIA_EXT[type], idempotency_key: 'attachment-upload-' + attachment.id });
      media = { media_id: stored.media_id };
    } catch (error) { media = { media_error: error?.message || 'media_upload_failed' }; }
  }
  await store.attachMedia(user, project, attachment.id, media);
  return { ...attachment, ...media };
}

/** Extracts the text of a PDF (pdf.js legacy build). Throws when the file cannot be parsed. */
export async function pdfText(bytes) {
  const { getDocument } = await import('pdfjs-dist/legacy/build/pdf.mjs');
  const task = getDocument({ data: new Uint8Array(bytes), useSystemFonts: false, isEvalSupported: false, verbosity: 0 });
  try {
    const doc = await task.promise;
    let out = '';
    for (let n = 1; n <= Math.min(doc.numPages, PDF_PAGES) && out.length < TEXT_CHARS; n++) {
      const content = await (await doc.getPage(n)).getTextContent();
      for (const item of content.items) out += (item.str || '') + (item.hasEOL ? '\n' : ' ');
      out += '\n';
    }
    return out.replace(/[ \t]+/g, ' ').replace(/\n{3,}/g, '\n\n').trim().slice(0, TEXT_CHARS);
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
  return value.replace(/[ \t]+/g, ' ').replace(/\n{3,}/g, '\n\n').trim().slice(0, TEXT_CHARS);
}

/**
 * The user message content for one turn: the text plus what each attached file becomes for the model.
 * With images the content is an OpenAI-style parts array (text first, then one image_url per image); otherwise a string.
 */
export async function turnContent(text, files = []) {
  const notes = [], images = [];
  for (const f of files) {
    if (f.kind === 'image') {
      images.push({ type: 'image_url', image_url: { url: 'data:' + f.type + ';base64,' + Buffer.from(f.bytes).toString('base64') } });
      if (f.media_id) notes.push(`[Attached image "${f.name}" is in Morpheus Wire as ${f.media_id}. Use that media_id to link it to a story node.]`);
      else if (f.media_error) notes.push(`[Attached image "${f.name}" is held by the Studio. It is not in Morpheus Wire (${f.media_error}), so it cannot be linked to a story node yet.]`);
    } else if (f.kind === 'pdf') {
      notes.push(await pdfNote(f));
    } else if (f.kind === 'doc') {
      notes.push(await docNote(f));
    } else if (f.kind === 'text') {
      notes.push(`[Attached text "${f.name}": ${Buffer.from(f.bytes).toString('utf8').slice(0, TEXT_CHARS)}]`);
    } else {
      notes.push(`[Attached ${f.kind} "${f.name}" (id ${f.id}, ${f.type}, ${f.size} bytes). The Studio holds the file.]`);
    }
  }
  const str = [text, ...notes].filter(Boolean).join('\n\n');
  return images.length ? [{ type: 'text', text: str }, ...images] : str;
}

async function docNote(f) {
  // Legacy .doc is a binary (OLE) format; no reader for it is installed, so the model is told how to get the text.
  if (f.type === 'application/msword') return `[Attached document "${f.name}" is an old .doc file; ask the person to save it as .docx or PDF to read it]`;
  try {
    const text = await docxText(f.bytes);
    if (!text) throw new Error('no_text');
    return `[Attached document "${f.name}": ${text}]`;
  } catch {
    return `[Attached document "${f.name}" could not be read]`;
  }
}

async function pdfNote(f) {
  try {
    const text = await pdfText(f.bytes);
    if (!text) throw new Error('no_text');
    return `[Attached PDF "${f.name}": ${text}]`;
  } catch {
    return `[Attached PDF "${f.name}" could not be read]`;
  }
}
