// Chat attachments: the upload allowlist, the stored metadata, and what each kind becomes in the chat model's turn.
//   Images go to the model as image parts (data URLs), PDFs and text files as extracted text, audio and video as a note.
export const ATTACHMENT_LIMIT = 25 * 1024 * 1024;
export const ATTACHMENT_ID = /^att_[0-9a-f]{16}$/;
const TEXT_CHARS = 200000;
const PDF_PAGES = 200; // a 25 MB file can hold thousands of blank pages; the text cap alone never stops those

const KINDS = {
  'image/png': 'image', 'image/jpeg': 'image', 'image/webp': 'image', 'image/gif': 'image',
  'application/pdf': 'pdf',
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
    } else if (f.kind === 'text') {
      notes.push(`[Attached text "${f.name}": ${Buffer.from(f.bytes).toString('utf8').slice(0, TEXT_CHARS)}]`);
    } else {
      notes.push(`[Attached ${f.kind} "${f.name}" (id ${f.id}, ${f.type}, ${f.size} bytes). The Studio holds the file.]`);
    }
  }
  const str = [text, ...notes].filter(Boolean).join('\n\n');
  return images.length ? [{ type: 'text', text: str }, ...images] : str;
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
