// Chat attachments: the upload allowlist, the stored metadata, and what each kind becomes in the chat model's turn.
//   Images go to the model as image parts (data URLs), PDFs, Word documents, Final Draft files and text files as the text
//   the Studio converted once at upload (studio/convert.mjs, studio/store.mjs), audio and video as a note.
import { execFileSync } from 'node:child_process';
import { writeFileSync, unlinkSync } from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { isFdx } from './convert.mjs';
const TP_SEC = 8; // default audio phrase window when no explicit beat grid is supplied

/**
 * Inspects a real audio attachment buffer (>= 256 bytes) with ffprobe to extract duration_s,
 * 8-second beat count (ceil(duration_s / 8)), and any embedded ID3 lyrics. Returns null on fake/tiny buffers.
 */
export function inspectAudio(bytes) {
  if (!bytes || bytes.length < 256) return null;
  const tmp = path.join(os.tmpdir(), 'mw-audio-' + process.pid + '-' + Date.now() + '-' + Math.random().toString(36).slice(2, 8) + '.mp3');
  try {
    writeFileSync(tmp, bytes);
    const out = execFileSync('ffprobe', ['-v', 'quiet', '-print_format', 'json', '-show_format', tmp], { encoding: 'utf8', timeout: 4000 });
    const fmt = JSON.parse(out)?.format;
    const dur = Number(fmt?.duration);
    if (!Number.isFinite(dur) || dur <= 0) return null;
    const duration_s = Math.round(dur * 10) / 10;
    const beats = Math.max(1, Math.ceil(dur / TP_SEC));
    const tags = fmt?.tags || {};
    const lyricsKey = Object.keys(tags).find(k => k.toLowerCase().startsWith('lyrics') || k.toLowerCase() === 'uslt');
    const lyrics = lyricsKey && typeof tags[lyricsKey] === 'string' ? tags[lyricsKey].trim().slice(0, 6000) : null;
    return { duration_s, beats, lyrics };
  } catch {
    return null;
  } finally {
    try { unlinkSync(tmp); } catch {}
  }
}

export const ATTACHMENT_LIMIT = 25 * 1024 * 1024;
export const ATTACHMENT_ID = /^att_[0-9a-f]{16}$/;
const TEXT_CHARS = 200000; // what one turn shows the model; build_graph and add_source read the whole text by attachment_id

const KINDS = {
  'image/png': 'image', 'image/jpeg': 'image', 'image/webp': 'image', 'image/gif': 'image',
  'application/pdf': 'pdf',
  // .docx is read as text; legacy .doc (application/msword) is read when word-extractor can (see docNote).
  'application/vnd.openxmlformats-officedocument.wordprocessingml.document': 'doc', 'application/msword': 'doc',
  'application/x-fdx': 'doc', // Final Draft; also sent as application/xml or text/xml when named .fdx (below)
  'audio/mpeg': 'audio', 'audio/wav': 'audio', 'audio/x-wav': 'audio', 'audio/ogg': 'audio', 'audio/mp4': 'audio', 'audio/x-m4a': 'audio', 'audio/aac': 'audio',
  'video/mp4': 'video', 'video/webm': 'video', 'video/quicktime': 'video',
  'text/plain': 'text', 'text/markdown': 'text',
};
/** The kinds whose text the Studio converts once at upload and keeps beside the file. */
export const TEXT_KINDS = new Set(['pdf', 'doc', 'text']);

const fail = (status, message) => Object.assign(new Error(message), { status });

/** Validates one upload and returns its stored metadata. The name is display text only: it never becomes a path. */
export function attachmentMeta({ name, type, bytes }) {
  const kind = KINDS[type] || (isFdx(name, type) ? 'doc' : null);
  if (!kind) throw fail(415, 'attachment_type');
  if (!bytes || !bytes.length) throw fail(400, 'invalid_attachment');
  if (bytes.length > ATTACHMENT_LIMIT) throw fail(413, 'attachment_too_large');
  const clean = String(name ?? '').replace(/[\u0000-\u001f\u007f"]/g, ' ').trim();
  if (!clean || clean.length > 200) throw fail(400, 'invalid_name');
  return { name: clean, type, size: bytes.length, kind };
}

/** The metadata a transcript and the stored chat entry keep (never bytes). */
export const attachmentRef = ({ id, name, type, size, kind, media_id, vision_summary }) => ({ id, name, type, size, kind, ...(media_id ? { media_id } : {}), ...(vision_summary ? { vision_summary } : {}) });

// Morpheus Wire takes these image types only (its mime enum has no GIF).
const MEDIA_EXT = { 'image/png': '.png', 'image/jpeg': '.jpg', 'image/webp': '.webp' };

/**
 * An attached image also goes into Morpheus Wire, so the chat can link it to a story node. upload(file) is
 * uploadMedia bound to the person's session. Whatever fails, the attachment stays usable: media_id or media_error is
 * stored on it (the error is the coded reason, such as media_upload_unavailable).
 */
export async function storeAttachmentMedia({ store, user, project, attachment, bytes, type, upload, describeImage }) {
  let media;
  if (!MEDIA_EXT[type]) media = { media_error: 'media_type_unsupported' };
  else {
    try {
      const [stored, vision_summary] = await Promise.all([
        upload({ bytes, mime_type: type, filename: attachment.id + MEDIA_EXT[type], idempotency_key: 'attachment-upload-' + attachment.id }),
        typeof describeImage === 'function' ? Promise.resolve(describeImage({ bytes, type })).catch(() => '') : Promise.resolve(''),
      ]);
      media = { media_id: stored.media_id, ...(vision_summary ? { vision_summary } : {}) };
    } catch (error) { media = { media_error: error?.message || 'media_upload_failed' }; }
  }
  await store.attachMedia(user, project, attachment.id, media);
  return { ...attachment, ...media };
}

const DOC_LABEL = { pdf: 'PDF', doc: 'document', text: 'text' };

/**
 * The user message content for one turn: the text plus what each attached file becomes for the model.
 * Document files arrive with their converted text (text, words) or convert_error (store.getAttachmentText); they are not converted here.
 * With images the content is an OpenAI-style parts array (text first, then one image_url per image); otherwise a string.
 */
export async function turnContent(text, files = [], { inspect = inspectAudio } = {}) {
  const notes = [], images = [];
  for (const f of files) {
    if (f.kind === 'image') {
      images.push({ type: 'image_url', image_url: { url: 'data:' + f.type + ';base64,' + Buffer.from(f.bytes).toString('base64') } });
      // Purpose first (Nik D-20261028-022): an image is the look, a character, a place or an important prop; ask unless the person said.
      if (f.media_id) notes.push(`[Attached image "${f.name}" is in Morpheus Wire as ${f.media_id}. If the person did not say what it is for, ask in one line: the story's look, a character, a place or an important prop. Then link it (media link with that media_id and the name, or role style_ref for the look; before the story is ready it waits and lands then).]`);
      else if (f.media_error) notes.push(`[Attached image "${f.name}" is held by the Studio. It is not in Morpheus Wire (${f.media_error}), so it cannot be linked to a story node yet.]`);
    } else if (TEXT_KINDS.has(f.kind)) {
      notes.push(documentNote(f));
    } else if (f.kind === 'audio') {
      notes.push(audioNote(f, f.bytes ? inspect(f.bytes) : null));
    } else {
      notes.push(`[Attached ${f.kind} "${f.name}" (id ${f.id}, ${f.type}, ${f.size} bytes). The Studio holds the file.]`);
    }
  }
  const str = [text, ...notes].filter(Boolean).join('\n\n');
  return images.length ? [{ type: 'text', text: str }, ...images] : str;
}

// Audio (Nik D-20261028-022): the chat knows the track's length, its 8-second beat count, any lyrics and its transcript, and asks
// what the track is for before acting on it.
const AUDIO_TEXT_CHARS = 6000;

/**
 * Aligns lyric or transcript text to 8-second time-point beats (Beat 1 = 0-8s, Beat 2 = 8-16s, ...).
 * Supports LRC timestamps ([mm:ss.xx]) or proportional word slicing across the track's beat count.
 */
export function alignLyricsToBeats(text, beats) {
  const raw = String(text ?? '').replace(/^Transcript:\s*/i, '').trim();
  const n = Math.max(1, Math.min(120, Number(beats) || 0));
  if (!raw || !Number.isFinite(n) || n <= 0) return '';
  const lrcMatches = [...raw.matchAll(/\[(\d{1,2}):(\d{2})(?:\.(\d{1,3}))?\]([^\[]*)/g)];
  if (lrcMatches.length >= 2) {
    const buckets = Array.from({ length: n }, () => []);
    for (const m of lrcMatches) {
      const sec = Number(m[1]) * 60 + Number(m[2]) + (m[3] ? Number('0.' + m[3]) : 0);
      const idx = Math.min(n - 1, Math.max(0, Math.floor(sec / TP_SEC)));
      const line = m[4].replace(/\s+/g, ' ').trim();
      if (line) buckets[idx].push(line);
    }
    return buckets.map((lines, i) => lines.length ? `Beat ${i + 1} (${i * TP_SEC}-${(i + 1) * TP_SEC}s): "${lines.join(' / ')}"` : null).filter(Boolean).join('; ');
  }
  const words = raw.split(/\s+/).filter(Boolean);
  if (words.length < 4) return '';
  const out = [];
  for (let i = 0; i < n; i++) {
    const start = Math.floor((i * words.length) / n);
    const end = Math.floor(((i + 1) * words.length) / n);
    const slice = words.slice(start, Math.max(start + 1, end)).join(' ');
    if (slice) out.push(`Beat ${i + 1} (${i * TP_SEC}-${(i + 1) * TP_SEC}s): "${slice}"`);
  }
  return out.slice(0, 36).join('; ');
}

export function audioNote(f, info = null) {
  if (!info && Number.isFinite(f?.duration_sec)) info = { duration_s: f.duration_sec, beats: f.estimated_beats };
  const head = `[Attached audio "${f.name}" (id ${f.id}, ${f.type}, ${f.size} bytes). The Studio holds the file.`;
  if (!info && !f.vision_summary) return head + ']';
  const parts = [head];
  if (info) parts.push(`Length ${info.duration_s} s = ${info.beats} beats of ${TP_SEC} s (one time point each).`);
  if (info?.lyrics) parts.push(`Embedded lyrics: ${info.lyrics.slice(0, AUDIO_TEXT_CHARS)}`);
  if (f.vision_summary) parts.push(String(f.vision_summary).slice(0, AUDIO_TEXT_CHARS));
  const lyricSource = info?.lyrics || f.vision_summary || '';
  if (info?.beats && lyricSource) {
    const aligned = alignLyricsToBeats(lyricSource, info.beats);
    if (aligned) parts.push(`Per-beat ${TP_SEC}s lyric alignment: ${aligned.slice(0, 3000)}`);
  }
  parts.push('If the person did not say, ask what it is for: a music video soundtrack, narration or voiceover, or a reference. For a soundtrack, offer a story sized to exactly that many beats, synced to the words (build_graph action write)'
    + (f.media_id ? `, and make it the workspace song (workspace action song, media_id ${f.media_id}${info ? `, duration_sec ${info.duration_s}` : ''}): each clip is then made with its own slice of the song.` : '.'));
  return parts.join(' ') + ']';
}

/** Whisper transcript of an uploaded audio file ('' when it cannot be read). Over 25 MB is skipped (the API limit). */
export async function transcribeAudio({ key, bytes, type, name, fetchImpl = fetch, model = 'whisper-1', timeoutMs = 45000 }) {
  if (!key || !bytes?.length || bytes.length > 25 * 1024 * 1024) return '';
  try {
    const form = new FormData();
    form.append('model', model);
    form.append('response_format', 'text');
    form.append('file', new Blob([bytes], { type: type || 'audio/mpeg' }), name || 'audio.mp3');
    const res = await fetchImpl('https://api.openai.com/v1/audio/transcriptions', { method: 'POST', headers: { Authorization: 'Bearer ' + key }, body: form, signal: AbortSignal.timeout(timeoutMs) });
    if (!res.ok) return '';
    return String(await res.text()).replace(/\s+/g, ' ').trim().slice(0, AUDIO_TEXT_CHARS);
  } catch { return ''; }
}

/** What the model reads about one converted document: its text up to TEXT_CHARS, or the reason it could not be read. */
function documentNote(f) {
  const label = DOC_LABEL[f.kind];
  if (f.convert_error || typeof f.text !== 'string') {
    // Legacy .doc that no reader could open: the model is told how to get the text.
    if (f.type === 'application/msword') return `[Attached document "${f.name}" is an old .doc file; ask the person to save it as .docx or PDF to read it]`;
    return `[Attached ${label} "${f.name}" (${f.id}) could not be read]`;
  }
  const more = f.text.length > TEXT_CHARS ? ' (first 200000 characters shown; build_graph and add_source read the full text with attachment_id)' : '';
  return `[Attached ${label} "${f.name}" (${f.id}, ${f.words} words): ${f.text.slice(0, TEXT_CHARS)}${more}]`;
}
