import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, readFile, rm } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { PDFDocument, StandardFonts } from 'pdf-lib';
import { ZipArchive } from 'archiver';
import { createFileStore, createMemoryStore } from './store.mjs';
import { CONVERT_CHARS, fdxText, toPlainText } from './convert.mjs';
import { runChatTurn } from './chat.mjs';
import { TOOLS as PRE_GRAPH } from './chat-tools/pre-graph.mjs';
import { TOOLS as ADD_SOURCE } from './chat-tools/add-source.mjs';
import { ATTACHMENT_ID } from './attachments.mjs';

const P = 'project_julie_opening';
const person = { id: 'u1', email: 'x@example.invalid' };
const MARKER = 'MARA LIGHTS THE LAMP FOR THE LAST TIME.';
const SAMPLES = 'C:/Users/Nikoles/Downloads/morpheuswire cloud app/_debug/runs/files';
const DOCX_TYPE = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document';
const WORD_NS = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main';
const flat = s => String(s).replace(/\s+/g, ' ');

/** A real sample file from the samples folder, or null while it is not there yet. */
async function sample(name) {
  try { return await readFile(path.join(SAMPLES, name)); } catch { return null; }
}

/** A sample-backed test: skipped with a message while the sample is missing. */
const withSample = (name, fn) => test('sample ' + name + ': the marker sentence is in the converted text', async t => {
  const bytes = await sample(name);
  if (!bytes) return t.skip(name + ' is not in the samples folder yet');
  return fn(bytes, t);
});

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

/** A minimal Word document whose body is the given paragraphs (built with archiver). */
const docxBytes = paragraphs => zipOf([
  ['[Content_Types].xml', '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>'],
  ['_rels/.rels', '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>'],
  ['word/document.xml', `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document xmlns:w="${WORD_NS}"><w:body>${paragraphs.map(p => `<w:p><w:r><w:t xml:space="preserve">${p}</w:t></w:r></w:p>`).join('')}</w:body></w:document>`],
]);

const pdfBytes = async text => {
  const pdf = await PDFDocument.create();
  const page = pdf.addPage([600, 200]);
  page.drawText(text, { x: 40, y: 120, size: 16, font: await pdf.embedFont(StandardFonts.Helvetica) });
  return Buffer.from(await pdf.save());
};

const FDX = `<?xml version="1.0" encoding="UTF-8" standalone="no" ?>
<FinalDraft DocumentType="Script" Template="No" Version="12">
  <Content>
    <Paragraph Type="Scene Heading"><Text>int. kitchen - night</Text></Paragraph>
    <Paragraph Type="Action"><Text>Mara lights the lamp. </Text><Text>Tom &amp; Ann &lt;wait&gt;.</Text></Paragraph>
    <Paragraph Type="Character"><Text>mara</Text></Paragraph>
    <Paragraph Type="Parenthetical"><Text>(quietly)</Text></Paragraph>
    <Paragraph Type="Dialogue"><Text>It&apos;s late &#233;.</Text></Paragraph>
    <Paragraph Type="Action"><Text/></Paragraph>
    <Paragraph Type="Transition"><Text>CUT TO:</Text></Paragraph>
  </Content>
</FinalDraft>`;

// ---------------------------------------------------------------- the converter

withSample('screenplay-sample.docx', async bytes => {
  const out = await toPlainText({ name: 'screenplay-sample.docx', type: DOCX_TYPE, bytes });
  assert.equal(out.format, 'docx');
  assert.ok(flat(out.text).includes(MARKER));
});

test('docx built here (archiver): the body text is converted', async () => {
  const out = await toPlainText({ name: 'brief.docx', type: DOCX_TYPE, bytes: await docxBytes([MARKER, 'Second line.']) });
  assert.equal(out.format, 'docx');
  assert.ok(flat(out.text).includes(MARKER));
});

withSample('screenplay-sample.pdf', async bytes => {
  const out = await toPlainText({ name: 'screenplay-sample.pdf', type: 'application/pdf', bytes });
  assert.equal(out.format, 'pdf');
  assert.ok(flat(out.text).includes(MARKER));
});

test('pdf built here (pdf-lib): the text is converted', async () => {
  const out = await toPlainText({ name: 'brief.pdf', type: 'application/pdf', bytes: await pdfBytes(MARKER) });
  assert.ok(flat(out.text).includes(MARKER));
});

withSample('screenplay-sample.fdx', async bytes => {
  const out = await toPlainText({ name: 'screenplay-sample.fdx', type: 'application/x-fdx', bytes });
  assert.equal(out.format, 'fdx');
  assert.ok(flat(out.text).includes(MARKER));
});

withSample('screenplay-sample.doc', async bytes => {
  const out = await toPlainText({ name: 'screenplay-sample.doc', type: 'application/msword', bytes });
  assert.equal(out.format, 'doc');
  assert.ok(flat(out.text).includes(MARKER));
});

for (const name of ['screenplay-sample.md', 'screenplay-sample.txt', 'screenplay-sample.fountain']) {
  withSample(name, async bytes => {
    const type = name.endsWith('.md') ? 'text/markdown' : 'text/plain';
    const out = await toPlainText({ name, type, bytes });
    assert.equal(out.format, 'text');
    assert.ok(flat(out.text).includes(MARKER));
  });
}

test('plain text: the BOM is stripped and CRLF becomes LF; the text is otherwise kept as written', async () => {
  const out = await toPlainText({ name: 'notes.txt', type: 'text/plain', bytes: Buffer.from('\uFEFFOne.\r\n\r\nTwo.\r\n') });
  assert.equal(out.text, 'One.\n\nTwo.\n');
  assert.equal(out.format, 'text');
  assert.equal(out.truncated, false);
});

test('Final Draft: one block per paragraph, runs joined, entities decoded, headings and names in capitals', () => {
  assert.equal(fdxText(FDX), [
    'INT. KITCHEN - NIGHT',
    'Mara lights the lamp. Tom & Ann <wait>.',
    'MARA',
    '(quietly)',
    "It's late é.",
    'CUT TO:',
  ].join('\n\n'));
});

test('Final Draft: the same file arrives as application/x-fdx, or as generic XML named .fdx', async () => {
  const bytes = Buffer.from(FDX);
  assert.equal((await toPlainText({ name: 'a.fdx', type: 'application/x-fdx', bytes })).format, 'fdx');
  assert.equal((await toPlainText({ name: 'a.fdx', type: 'application/xml', bytes })).format, 'fdx');
  assert.equal((await toPlainText({ name: 'a.fdx', type: 'text/xml', bytes })).format, 'fdx');
  await assert.rejects(toPlainText({ name: 'a.xml', type: 'application/xml', bytes }), /unsupported_type/);
});

test('Final Draft: a hostile file with unclosed tags is scanned in linear time', () => {
  // 20000 closed blocks, then an unclosed paragraph full of unclosed runs: each open tag must stop the scan, not rescan the file.
  const hostile = '<Paragraph Type="Action"><Text>x</Text></Paragraph>'.repeat(20000)
    + '<Paragraph Type="Action">' + '<Text>'.repeat(50000) + '<Paragraph Type="Action">'.repeat(20000);
  const started = Date.now();
  assert.equal(fdxText(hostile), Array(20000).fill('x').join('\n\n'), 'the closed blocks are read');
  assert.ok(Date.now() - started < 2000, 'no quadratic rescan');
});

test('legacy .doc: a zip (a renamed .docx) is refused before any reader runs', async () => {
  await assert.rejects(toPlainText({ name: 'renamed.doc', type: 'application/msword', bytes: await docxBytes(['hello']) }), /not_ole/);
});

test('a file with no readable text is an error, not an empty answer', async () => {
  await assert.rejects(toPlainText({ name: 'empty.txt', type: 'text/plain', bytes: Buffer.from(' \n ') }), /no_text/);
  await assert.rejects(toPlainText({ name: 'bad.pdf', type: 'application/pdf', bytes: Buffer.from('not a pdf') }));
  await assert.rejects(toPlainText({ name: 'bad.doc', type: 'application/msword', bytes: Buffer.from('not a doc') }));
});

test('the converter caps the text at CONVERT_CHARS and says so', async () => {
  const big = 'a'.repeat(CONVERT_CHARS + 5000);
  const out = await toPlainText({ name: 'big.md', type: 'text/markdown', bytes: Buffer.from(big) });
  assert.equal(out.text.length, CONVERT_CHARS);
  assert.equal(out.truncated, true);
});

// ---------------------------------------------------------------- the chat file: converted once, read by id

const longScript = 'Filler line for the long case, kept in full. '.repeat(6000) + '\n' + MARKER; // over 200000 characters

/** A tool ctx on a store: the open project is empty unless time_points says otherwise. Records what the tools send on. */
function chatCtx(store, { time_points = 0 } = {}) {
  const calls = [];
  return {
    calls,
    person, project: P, store,
    async sa(name, args) { calls.push(['sa', name, args]); return { structuredContent: { project_id: P, time_points } }; },
    async startPregraph(args) { calls.push(['startPregraph', args]); return { run_id: 'pg_1', project_id: args.project_id ?? P, status: 'awaiting_approval' }; },
    async pregraphView() { return { status: 'running' }; },
    addSource: {
      async suggest(project_id, args) { calls.push(['suggest', project_id, args]); return {}; },
      async view() { return { status: 'suggested', result: { form: {} } }; },
      async submit() { return {}; },
      async cancel() { return {}; },
    },
  };
}
const tool = (list, name) => list.find(t => t.name === name);

test('a long chat text file: build_graph {attachment_id} sends the FULL text to the start call', async () => {
  const store = createMemoryStore();
  const made = await store.putAttachment('u1', P, { name: 'script.md', type: 'text/markdown', bytes: Buffer.from(longScript) });
  assert.equal(made.kind, 'text');
  assert.ok(made.words > 30000, 'the words are counted at upload');
  const ctx = chatCtx(store);
  const out = await tool(PRE_GRAPH, 'build_graph').handler(ctx, { attachment_id: made.id });
  const start = ctx.calls.find(c => c[0] === 'startPregraph')[1];
  assert.equal(start.text.length, longScript.length, 'every character reaches the start call');
  assert.equal(start.text, longScript);
  assert.equal(start.name, 'script', 'the name defaults to the file name without its extension');
  assert.equal(out.status, 'awaiting_approval');
});

test('a chat PDF: build_graph {attachment_id} sends its extracted text to the start call', async () => {
  const store = createMemoryStore();
  const made = await store.putAttachment('u1', P, { name: 'brief.pdf', type: 'application/pdf', bytes: await pdfBytes(MARKER) });
  assert.equal(made.kind, 'pdf');
  assert.equal(made.convert_error, undefined);
  const ctx = chatCtx(store);
  await tool(PRE_GRAPH, 'build_graph').handler(ctx, { attachment_id: made.id });
  const start = ctx.calls.find(c => c[0] === 'startPregraph')[1];
  assert.ok(flat(start.text).includes(MARKER));
  assert.equal(start.name, 'brief');
});

test('build_graph {attached: true} with no pasted script falls back to the newest readable chat document', async () => {
  const store = createMemoryStore();
  await store.putAttachment('u1', P, { name: 'older.pdf', type: 'application/pdf', bytes: await pdfBytes('OLDER PAGE') });
  await new Promise(resolve => setTimeout(resolve, 5));
  await store.putAttachment('u1', P, { name: 'screenplay.pdf', type: 'application/pdf', bytes: await pdfBytes(MARKER) });
  const ctx = chatCtx(store);
  await tool(PRE_GRAPH, 'build_graph').handler(ctx, { attached: true });
  const start = ctx.calls.find(c => c[0] === 'startPregraph')[1];
  assert.ok(flat(start.text).includes(MARKER), 'the newest document is the one built');
});

test('add_source {attachment_id} sends the full text to suggest, named after the file', async () => {
  const store = createMemoryStore();
  const made = await store.putAttachment('u1', P, { name: 'new-scene.md', type: 'text/markdown', bytes: Buffer.from(longScript) });
  const ctx = chatCtx(store);
  await tool(ADD_SOURCE, 'add_source').handler(ctx, { action: 'suggest', attachment_id: made.id });
  const sent = ctx.calls.find(c => c[0] === 'suggest');
  assert.equal(sent[2].text, longScript);
  assert.equal(sent[2].name, 'new-scene');
});

test('an unreadable chat file: build_graph {attachment_id} is refused as attachment_unreadable; an unknown id as attachment_not_found', async () => {
  const store = createMemoryStore();
  const bad = await store.putAttachment('u1', P, { name: 'broken.pdf', type: 'application/pdf', bytes: Buffer.from('not a pdf at all') });
  assert.equal(bad.convert_error, 'unreadable', 'the upload still succeeds');
  const ctx = chatCtx(store);
  await assert.rejects(tool(PRE_GRAPH, 'build_graph').handler(ctx, { attachment_id: bad.id }), { message: 'attachment_unreadable' });
  await assert.rejects(tool(PRE_GRAPH, 'build_graph').handler(ctx, { attachment_id: 'att_' + '0'.repeat(16) }), { message: 'attachment_not_found' });
  assert.equal(ctx.calls.filter(c => c[0] === 'startPregraph').length, 0, 'nothing is started');
});

test('the newest readable document is the fallback: an unreadable newer file is skipped', async () => {
  const store = createMemoryStore();
  await store.putAttachment('u1', P, { name: 'good.md', type: 'text/markdown', bytes: Buffer.from(MARKER) });
  await new Promise(resolve => setTimeout(resolve, 5));
  await store.putAttachment('u1', P, { name: 'broken.pdf', type: 'application/pdf', bytes: Buffer.from('not a pdf') });
  const found = await store.latestDocumentAttachment('u1', P);
  assert.equal(found.name, 'good.md');
  assert.equal(found.text, MARKER);
});

test('file store: text is converted once at upload and kept as <id>.txt; an older file without it is converted on first read', async () => {
  const dir = await mkdtemp(path.join(os.tmpdir(), 'convert-'));
  try {
    const store = createFileStore(dir);
    const made = await store.putAttachment('u1', P, { name: 'brief.txt', type: 'text/plain', bytes: Buffer.from(MARKER) });
    assert.match(made.id, ATTACHMENT_ID);
    assert.equal(made.words, MARKER.split(' ').length);
    const txt = path.join(dir, 'attachments', 'u1', P, made.id + '.txt');
    assert.equal(await readFile(txt, 'utf8'), MARKER);
    await rm(txt); // as if it were uploaded before conversion ran
    const back = await store.getAttachmentText('u1', P, made.id);
    assert.deepEqual(back, { name: 'brief.txt', text: MARKER, words: made.words });
    assert.equal(await readFile(txt, 'utf8'), MARKER, 'the text is kept after the on-demand conversion');
    assert.equal(await store.getAttachmentText('u2', P, made.id), null, 'another person never reads it');
  } finally { await rm(dir, { recursive: true, force: true }); }
});

test('file store: an unreadable upload keeps the file, records convert_error, and reads back as unreadable', async () => {
  const dir = await mkdtemp(path.join(os.tmpdir(), 'convert-'));
  try {
    const store = createFileStore(dir);
    const made = await store.putAttachment('u1', P, { name: 'broken.pdf', type: 'application/pdf', bytes: Buffer.from('nope') });
    assert.equal(made.convert_error, 'unreadable');
    assert.equal((await store.getAttachment('u1', P, made.id)).size, 4, 'the file itself is kept');
    assert.deepEqual(await store.getAttachmentText('u1', P, made.id), { name: 'broken.pdf', text: null, words: 0, convert_error: 'unreadable' });
  } finally { await rm(dir, { recursive: true, force: true }); }
});

test('a chat turn with a long text file: the model sees 200000 characters and is told the rest is read by attachment_id', async () => {
  const store = createMemoryStore();
  const made = await store.putAttachment('u1', P, { name: 'script.md', type: 'text/markdown', bytes: Buffer.from(longScript) });
  const files = [{ id: made.id, ...(await store.getAttachment('u1', P, made.id)) }];
  const seen = [];
  await runChatTurn({
    person, project: P, text: 'Read it.', files, store, ctx: chatCtx(store), model: 'm', record: async () => undefined,
    callModel: async ({ messages }) => { seen.push(messages); return { text: 'Done.', calls: [] }; },
  });
  const content = [...seen[0]].reverse().find(m => m.role === 'user').content;
  assert.ok(content.includes(`[Attached text "script.md" (${made.id}, ${made.words} words): `));
  assert.ok(content.includes('(first 200000 characters shown; build_graph and add_source read the full text with attachment_id)]'));
  assert.ok(!content.includes(MARKER), 'the end of the long file is not in the turn');
});
