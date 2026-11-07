import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, rm } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { PDFDocument, StandardFonts } from 'pdf-lib';
import { ZipArchive } from 'archiver';
import { createFileStore, createMemoryStore } from './store.mjs';
import { buildModelHistory, runChatTurn, transcript } from './chat.mjs';
import { ATTACHMENT_ID, attachmentMeta, attachmentRef, storeAttachmentMedia, turnContent } from './attachments.mjs';
import { zipUnpackedSize } from './convert.mjs';

const P = 'project_julie_opening';
const person = { id: 'u1', email: 'x@example.invalid' };
const PNG_B64 = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==';
const PNG = Buffer.from(PNG_B64, 'base64');

const pdfBytes = async text => {
  const pdf = await PDFDocument.create();
  const page = pdf.addPage([400, 200]);
  page.drawText(text, { x: 40, y: 120, size: 24, font: await pdf.embedFont(StandardFonts.Helvetica) });
  return Buffer.from(await pdf.save());
};

/** Runs one turn with the given files; returns the messages the model received on its first call, and the store. */
async function turn(store, { text, files = [], script = [{ text: 'Got it.', calls: [] }] }) {
  const seen = [];
  const callModel = async ({ messages }) => { seen.push(messages); return script.shift() || { text: '', calls: [] }; };
  await runChatTurn({ person, project: P, store, ctx: {}, text, files, callModel, model: 'luna-test', record: async () => undefined });
  return seen;
}
const DOCX_TYPE = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document';
const WORD_NS = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main';

/** A zip (stored, no compression) of the given name-to-text entries. Used to build a real minimal .docx. */
async function zipOf(entries) {
  const zip = new ZipArchive({ zlib: { level: 0 } });
  const chunks = [];
  zip.on('data', c => chunks.push(c));
  const done = new Promise((resolve, reject) => { zip.on('end', resolve); zip.on('error', reject); });
  for (const [name, text] of entries) zip.append(text, { name });
  zip.finalize();
  await done;
  return Buffer.concat(chunks);
}

/** A minimal Word document whose body is the given paragraphs. */
const docxBytes = paragraphs => zipOf([
  ['[Content_Types].xml', '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>'],
  ['_rels/.rels', '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>'],
  ['word/document.xml', `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document xmlns:w="${WORD_NS}"><w:body>${paragraphs.map(p => `<w:p><w:r><w:t xml:space="preserve">${p}</w:t></w:r></w:p>`).join('')}</w:body></w:document>`],
]);

const lastUser = messages => [...messages].reverse().find(m => m.role === 'user');

for (const kind of ['file', 'memory']) {
  test(kind + ' store: attachment put and get, owner only, never trusts the name for paths', async () => {
    const dir = await mkdtemp(path.join(os.tmpdir(), 'studio-att-'));
    try {
      const store = kind === 'file' ? createFileStore(dir) : createMemoryStore();
      const made = await store.putAttachment('u1', P, { name: '../../escape.png', type: 'image/png', bytes: PNG });
      assert.match(made.id, ATTACHMENT_ID);
      assert.deepEqual({ name: made.name, type: made.type, size: made.size, kind: made.kind }, { name: '../../escape.png', type: 'image/png', size: PNG.length, kind: 'image' });
      const got = await store.getAttachment('u1', P, made.id);
      assert.equal(got.type, 'image/png');
      assert.equal(got.size, PNG.length);
      assert.deepEqual(Buffer.from(got.bytes), PNG);
      assert.equal(await store.getAttachment('u2', P, made.id), null, 'another person never reads it');
      assert.equal(await store.getAttachment('u1', 'project_other', made.id), null, 'another project never reads it');
      assert.equal(await store.getAttachment('u1', P, '../att_0000000000000000'), null);
      assert.equal(await store.getAttachment('u1', P, 'att_' + '0'.repeat(16)), null);
      await assert.rejects(store.putAttachment('u1', P, { name: 'x.exe', type: 'application/x-msdownload', bytes: PNG }), { status: 415, message: 'attachment_type' });
      await assert.rejects(store.putAttachment('u1', P, { name: 'x.png', type: 'image/png', bytes: Buffer.alloc(25 * 1024 * 1024 + 1) }), { status: 413, message: 'attachment_too_large' });
      await assert.rejects(store.putAttachment('u1', P, { name: '   ', type: 'image/png', bytes: PNG }), { status: 400, message: 'invalid_name' });
      await assert.rejects(store.putAttachment('../u', P, { name: 'x.png', type: 'image/png', bytes: PNG }), { status: 400, message: 'invalid_user' });
    } finally { await rm(dir, { recursive: true, force: true }); }
  });
}

test('chat turn with an image: the model gets an image_url part, the stored entry has no bytes', async () => {
  const store = createMemoryStore();
  const made = await store.putAttachment('u1', P, { name: 'shot.png', type: 'image/png', bytes: PNG });
  const files = [{ id: made.id, ...(await store.getAttachment('u1', P, made.id)) }];
  const seen = await turn(store, { text: 'What is in this image?', files });
  const content = lastUser(seen[0]).content;
  assert.equal(content[0].type, 'text');
  assert.equal(content[0].text, 'What is in this image?');
  assert.equal(content[1].type, 'image_url');
  assert.equal(content[1].image_url.url, 'data:image/png;base64,' + PNG_B64);
  const entries = await store.readChat('u1', P);
  assert.deepEqual(entries[0].files, [{ id: made.id, name: 'shot.png', type: 'image/png', size: PNG.length, kind: 'image' }]);
  assert.ok(!JSON.stringify(entries).includes(PNG_B64), 'no base64 in the persisted chat');
  assert.equal(entries[0].files[0].bytes, undefined);
});

test('history rebuild: later turns never resend image bytes, only a note', async () => {
  const store = createMemoryStore();
  const made = await store.putAttachment('u1', P, { name: 'shot.png', type: 'image/png', bytes: PNG });
  const files = [{ id: made.id, ...(await store.getAttachment('u1', P, made.id)) }];
  await turn(store, { text: 'What is in this image?', files });
  const later = await turn(store, { text: 'And the colours?' });
  const messages = later[0];
  assert.ok(!JSON.stringify(messages).includes(PNG_B64), 'no base64 in the second turn');
  const earlier = messages.filter(m => m.role === 'user')[0];
  assert.equal(earlier.content, `What is in this image?\n\n[Earlier image "shot.png" (${made.id})]`);
  assert.equal(lastUser(messages).content, 'And the colours?');
  assert.equal(buildModelHistory(await store.readChat('u1', P)).filter(m => m.role === 'user')[0].content, earlier.content);
});

test('chat turn with a PDF: the extracted text reaches the model; an unreadable PDF is noted', async () => {
  const store = createMemoryStore();
  const good = await store.putAttachment('u1', P, { name: 'brief.pdf', type: 'application/pdf', bytes: await pdfBytes('MORPHEUS PDF PROOF') });
  const bad = await store.putAttachment('u1', P, { name: 'broken.pdf', type: 'application/pdf', bytes: Buffer.from('not a pdf at all') });
  const files = [];
  for (const f of [good, bad]) files.push({ id: f.id, ...(await store.getAttachment('u1', P, f.id)) });
  const seen = await turn(store, { text: 'Read the brief.', files });
  const content = lastUser(seen[0]).content;
  assert.equal(typeof content, 'string', 'PDFs add text, no image parts');
  assert.match(content, new RegExp(`\\[Attached PDF "brief\\.pdf" \\(${good.id}, \\d+ words\\): [^\\]]*MORPHEUS PDF PROOF`));
  assert.ok(content.includes(`[Attached PDF "broken.pdf" (${bad.id}) could not be read]`));
});

test('chat turn with an audio note: the model gets the note, the Studio keeps the file', async () => {
  const store = createMemoryStore();
  const made = await store.putAttachment('u1', P, { name: 'note.mp3', type: 'audio/mpeg', bytes: Buffer.from('ID3fake') }); // 7 bytes
  const files = [{ id: made.id, ...(await store.getAttachment('u1', P, made.id)) }];
  const seen = await turn(store, { text: 'Listen.', files });
  assert.equal(lastUser(seen[0]).content, `Listen.\n\n[Attached audio "note.mp3" (id ${made.id}, audio/mpeg, 7 bytes). The Studio holds the file.]`);
  const entries = await store.readChat('u1', P);
  assert.equal(entries[0].files[0].kind, 'audio');
});

test('turnContent: a text-only turn stays a plain string; transcript exposes files on user turns', async () => {
  assert.equal(await turnContent('hello', []), 'hello');
  const store = createMemoryStore();
  const made = await store.putAttachment('u1', P, { name: 'shot.png', type: 'image/png', bytes: PNG });
  const files = [{ id: made.id, ...(await store.getAttachment('u1', P, made.id)) }];
  await turn(store, { text: 'Look.', files });
  const messages = transcript(await store.readChat('u1', P));
  assert.deepEqual(messages[0].files, [{ id: made.id, name: 'shot.png', type: 'image/png', size: PNG.length, kind: 'image' }]);
  assert.equal(messages[0].content, 'Look.');
});

test('Word attachments: the allowlist takes .docx and legacy .doc as kind doc; text stays text', () => {
  assert.equal(attachmentMeta({ name: 'brief.docx', type: DOCX_TYPE, bytes: PNG }).kind, 'doc');
  assert.equal(attachmentMeta({ name: 'old.doc', type: 'application/msword', bytes: PNG }).kind, 'doc');
  assert.equal(attachmentMeta({ name: 'notes.md', type: 'text/markdown', bytes: PNG }).kind, 'text');
  assert.equal(attachmentMeta({ name: 'notes.txt', type: 'text/plain', bytes: PNG }).kind, 'text');
});

test('chat turn with a .docx: the extracted text reaches the model; a broken .docx is noted', async () => {
  const store = createMemoryStore();
  const good = await store.putAttachment('u1', P, { name: 'brief.docx', type: DOCX_TYPE, bytes: await docxBytes(['MORPHEUS DOCX PROOF', 'Second line.']) });
  const bad = await store.putAttachment('u1', P, { name: 'broken.docx', type: DOCX_TYPE, bytes: Buffer.from('not a zip at all') });
  assert.equal(good.kind, 'doc');
  const files = [];
  for (const f of [good, bad]) files.push({ id: f.id, ...(await store.getAttachment('u1', P, f.id)) });
  const seen = await turn(store, { text: 'Read the brief.', files });
  const content = lastUser(seen[0]).content;
  assert.equal(typeof content, 'string', 'documents add text, no image parts');
  assert.match(content, new RegExp(`\\[Attached document "brief\\.docx" \\(${good.id}, \\d+ words\\): [^\\]]*MORPHEUS DOCX PROOF`));
  assert.ok(content.includes(`[Attached document "broken.docx" (${bad.id}) could not be read]`));
  const entries = await store.readChat('u1', P);
  assert.equal(entries[0].files[0].kind, 'doc');
});

test('chat turn with a zip-bomb .docx: refused before extraction (declared unpacked size over the cap)', async () => {
  // 60 MB of zeros deflates to a few KB: a small upload that would unpack in memory.
  const zip = new ZipArchive({ zlib: { level: 9 } });
  const chunks = [];
  zip.on('data', c => chunks.push(c));
  const done = new Promise((resolve, reject) => { zip.on('end', resolve); zip.on('error', reject); });
  zip.append(Buffer.alloc(60 * 1024 * 1024), { name: 'word/document.xml' });
  zip.finalize();
  await done;
  const bomb = Buffer.concat(chunks);
  assert.ok(zipUnpackedSize(bomb) > 50 * 1024 * 1024, 'the guard reads the declared unpacked size');
  assert.ok(zipUnpackedSize(await docxBytes(['small'])) < 1024 * 1024, 'a normal docx is far under the cap');
  assert.ok(bomb.length < 1024 * 1024, 'the upload itself is small');
  const store = createMemoryStore();
  const made = await store.putAttachment('u1', P, { name: 'bomb.docx', type: DOCX_TYPE, bytes: bomb });
  const files = [{ id: made.id, ...(await store.getAttachment('u1', P, made.id)) }];
  const seen = await turn(store, { text: 'Read it.', files });
  assert.equal(lastUser(seen[0]).content, `Read it.\n\n[Attached document "bomb.docx" (${made.id}) could not be read]`);
});

test('chat turn with a legacy .doc: accepted, and the model is told to ask for .docx or PDF', async () => {
  const store = createMemoryStore();
  const old = await store.putAttachment('u1', P, { name: 'old.doc', type: 'application/msword', bytes: Buffer.from([0xd0, 0xcf, 0x11, 0xe0, 0xa1, 0xb1, 0x1a, 0xe1]) });
  const files = [{ id: old.id, ...(await store.getAttachment('u1', P, old.id)) }];
  const seen = await turn(store, { text: 'Summarise it.', files });
  assert.equal(lastUser(seen[0]).content, 'Summarise it.\n\n[Attached document "old.doc" is an old .doc file; ask the person to save it as .docx or PDF to read it]');
});

const MEDIA = 'media_' + 'e'.repeat(32);

test('an attached image is stored in Morpheus Wire: media_id is kept on the attachment, the bytes stay local', async () => {
  const store = createMemoryStore();
  const made = await store.putAttachment('u1', P, { name: 'evan.png', type: 'image/png', bytes: PNG });
  const seen = [];
  const upload = async file => { seen.push(file); return { media_id: MEDIA, width: 1, height: 1 }; };
  const out = await storeAttachmentMedia({ store, user: 'u1', project: P, attachment: made, bytes: PNG, type: 'image/png', upload });
  assert.equal(out.media_id, MEDIA);
  assert.equal(out.media_error, undefined);
  assert.deepEqual(seen, [{ bytes: PNG, mime_type: 'image/png', filename: made.id + '.png', idempotency_key: 'attachment-upload-' + made.id }]);
  const held = await store.getAttachment('u1', P, made.id);
  assert.equal(held.media_id, MEDIA);
  assert.ok(held.bytes.equals(PNG), 'the local attachment is unchanged');
});

test('a refused Morpheus Wire upload keeps the attachment usable and records media_upload_unavailable', async () => {
  const store = createMemoryStore();
  const made = await store.putAttachment('u1', P, { name: 'evan.png', type: 'image/png', bytes: PNG });
  const upload = async () => { throw Object.assign(new Error('media_upload_unavailable'), { status: 503 }); };
  const out = await storeAttachmentMedia({ store, user: 'u1', project: P, attachment: made, bytes: PNG, type: 'image/png', upload });
  assert.equal(out.media_error, 'media_upload_unavailable');
  assert.equal(out.media_id, undefined);
  const held = await store.getAttachment('u1', P, made.id);
  assert.equal(held.media_error, 'media_upload_unavailable');
  assert.ok(held.bytes.equals(PNG));
  // The chat is told, and the model still gets the picture.
  const content = await turnContent('Use this as Evan\'s picture', [{ id: made.id, ...held }]);
  assert.equal(content[0].text, 'Use this as Evan\'s picture\n\n[Attached image "evan.png" is held by the Studio. It is not in Morpheus Wire (media_upload_unavailable), so it cannot be linked to a story node yet.]');
  assert.equal(content[1].type, 'image_url');
});

test('GIF is not a Morpheus Wire type: no upload is attempted and the reason is recorded', async () => {
  const store = createMemoryStore();
  const made = await store.putAttachment('u1', P, { name: 'loop.gif', type: 'image/gif', bytes: PNG });
  let called = false;
  const out = await storeAttachmentMedia({ store, user: 'u1', project: P, attachment: made, bytes: PNG, type: 'image/gif', upload: async () => { called = true; } });
  assert.equal(called, false);
  assert.equal(out.media_error, 'media_type_unsupported');
});

test('turnContent names the media_id of a stored image; attachmentRef keeps it only when present', async () => {
  const withMedia = { id: 'att_' + 'f'.repeat(16), name: 'evan.png', type: 'image/png', size: 8, kind: 'image', media_id: MEDIA, bytes: PNG };
  const content = await turnContent('Use it', [withMedia]);
  assert.equal(content[0].text, `Use it\n\n[Attached image "evan.png" is in Morpheus Wire as ${MEDIA}. If the person did not say what it is for, ask in one line: the story's look, a character, a place or an important prop. Then link it (media link with that media_id and the name, or role style_ref for the look; before the story is ready it waits and lands then).]`);
  assert.deepEqual(attachmentRef(withMedia), { id: withMedia.id, name: 'evan.png', type: 'image/png', size: 8, kind: 'image', media_id: MEDIA });
  const { media_id, ...plain } = withMedia;
  assert.deepEqual(attachmentRef(plain), { id: plain.id, name: 'evan.png', type: 'image/png', size: 8, kind: 'image' });
});

test('file store: attachMedia writes the link to disk and getAttachment returns it', async () => {
  const dir = await mkdtemp(path.join(os.tmpdir(), 'att-media-'));
  try {
    const store = createFileStore(dir);
    const made = await store.putAttachment('u1', P, { name: 'evan.png', type: 'image/png', bytes: PNG });
    await store.attachMedia('u1', P, made.id, { media_id: MEDIA });
    const back = await store.getAttachment('u1', P, made.id);
    assert.equal(back.media_id, MEDIA);
    assert.equal(back.media_error, undefined);
    assert.equal(back.kind, 'image');
    assert.ok(back.bytes.equals(PNG));
    await assert.rejects(store.attachMedia('u1', P, 'att_' + '0'.repeat(16), { media_id: MEDIA }), { status: 404 });
  } finally { await rm(dir, { recursive: true, force: true }); }
});

test('audio note (D-20261028-022): length, 7.5-second beats, lyrics and transcript reach the model, with the ask for what the track is for', async () => {
  const { turnContent } = await import('./attachments.mjs');
  const f = { id: 'att_0000000000000009', name: 'song.mp3', type: 'audio/mpeg', size: 4000, kind: 'audio', bytes: Buffer.alloc(4000), vision_summary: 'Transcript: under neon rain we run' };
  const out = await turnContent('Make a video for this', [f], { inspect: () => ({ duration_s: 62.4, beats: 9, lyrics: 'under neon rain' }) });
  assert.match(out, /Length 62\.4 s = 9 beats of 7\.5 s/);
  assert.match(out, /Embedded lyrics: under neon rain/);
  assert.match(out, /Transcript: under neon rain we run/);
  assert.match(out, /music video soundtrack, narration or voiceover, or a reference/);
});

test('transcribeAudio posts the file to the Whisper endpoint and returns its text; no key or a failure gives an empty string', async () => {
  const { transcribeAudio } = await import('./attachments.mjs');
  const seen = [];
  const fetchImpl = async (url, init) => { seen.push([url, init.body.get('model')]); return { ok: true, text: async () => '  hello   world ' }; };
  assert.equal(await transcribeAudio({ key: 'k', bytes: Buffer.alloc(10), type: 'audio/mpeg', name: 'a.mp3', fetchImpl }), 'hello world');
  assert.deepEqual(seen, [['https://api.openai.com/v1/audio/transcriptions', 'whisper-1']]);
  assert.equal(await transcribeAudio({ key: '', bytes: Buffer.alloc(10), fetchImpl }), '');
  assert.equal(await transcribeAudio({ key: 'k', bytes: Buffer.alloc(10), fetchImpl: async () => ({ ok: false }) }), '');
});

test('alignLyricsToBeats & audioNote: maps LRC timestamps and Whisper transcripts into 7.5s per-beat slices', async () => {
  const { alignLyricsToBeats, audioNote } = await import('./attachments.mjs');
  const lrc = '[00:01.00] Neon rain on the glass\n[00:10.50] Footsteps in the alley';
  const alignedLrc = alignLyricsToBeats(lrc, 2);
  assert.match(alignedLrc, /Beat 1 \(0-7\.5s\): "Neon rain on the glass"/);
  assert.match(alignedLrc, /Beat 2 \(7\.5-15s\): "Footsteps in the alley"/);

  const note = audioNote({
    id: 'att_song1',
    name: 'theme.mp3',
    size: 40960,
    duration_sec: 10,
    estimated_beats: 2,
    vision_summary: 'Transcript: First eight seconds of vocals here and then the second eight seconds of chorus',
  });
  assert.match(note, /Per-beat 7\.5s lyric alignment:/);
  assert.match(note, /Beat 1 \(0-7\.5s\):/);
  assert.match(note, /Beat 2 \(7\.5-15s\):/);
});
