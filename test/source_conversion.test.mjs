import test from 'node:test';
import assert from 'node:assert/strict';
import { deflateRawSync } from 'node:zlib';
import { extractDocument, MAX_EXTRACTED_CHARS, MAX_UPLOAD_BYTES } from '../service/source_conversion.mjs';
import { getUploadedDocument, readableUploadError } from '../service/upload.mjs';
import { startSourceRun, startUploadedRun } from '../service/file-start.mjs';

const docxMime = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document';
const metadata = { file_name: 'scene.docx', mime_type: docxMime };

// Minimal real ZIP fixtures, including the central directory, avoid another test dependency.
function zip(entries) {
  const local = [], central = [];
  let offset = 0;
  for (const [name, value] of Object.entries(entries)) {
    const filename = Buffer.from(name), data = Buffer.from(value), compressed = deflateRawSync(data);
    let crc = 0xffffffff;
    for (const byte of data) {
      crc ^= byte;
      for (let bit = 0; bit < 8; bit++) crc = (crc >>> 1) ^ (0xedb88320 & -(crc & 1));
    }
    crc = (crc ^ 0xffffffff) >>> 0;
    const header = Buffer.alloc(30);
    header.writeUInt32LE(0x04034b50, 0); header.writeUInt16LE(20, 4); header.writeUInt16LE(8, 8);
    header.writeUInt32LE(crc, 14); header.writeUInt32LE(compressed.length, 18); header.writeUInt32LE(data.length, 22);
    header.writeUInt16LE(filename.length, 26);
    const index = Buffer.alloc(46);
    index.writeUInt32LE(0x02014b50, 0); index.writeUInt16LE(20, 4); index.writeUInt16LE(20, 6); index.writeUInt16LE(8, 10);
    index.writeUInt32LE(crc, 16); index.writeUInt32LE(compressed.length, 20); index.writeUInt32LE(data.length, 24);
    index.writeUInt16LE(filename.length, 28); index.writeUInt32LE(offset, 42);
    local.push(header, filename, compressed); central.push(index, filename);
    offset += header.length + filename.length + compressed.length;
  }
  const directory = Buffer.concat(central), end = Buffer.alloc(22);
  end.writeUInt32LE(0x06054b50, 0); end.writeUInt16LE(central.length / 2, 8); end.writeUInt16LE(central.length / 2, 10);
  end.writeUInt32LE(directory.length, 12); end.writeUInt32LE(offset, 16);
  return Buffer.concat([...local, directory, end]);
}

function docx(body, extra = {}) {
  return zip({
    '[Content_Types].xml': '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>',
    'word/document.xml': `<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><w:body>${body}</w:body></w:document>`,
    ...extra,
  });
}
const paragraph = text => `<w:p><w:r><w:t>${text}</w:t></w:r></w:p>`;

test('DOCX becomes plain text preserving run joins, line breaks, tabs and paragraph order', async () => {
  const bytes = docx('<w:p><w:r><w:t>Ev</w:t></w:r><w:r><w:t>an</w:t><w:br/><w:t>arrives.</w:t><w:tab/><w:t>Julie waits.</w:t></w:r></w:p>' + paragraph('A &amp; B &lt; C.') + '<w:tbl><w:tr><w:tc>' + paragraph('Bar') + '</w:tc><w:tc>' + paragraph('Night') + '</w:tc></w:tr></w:tbl>');
  const result = await extractDocument(metadata, bytes);
  assert.equal(result.format, 'docx');
  assert.equal(result.file_name, 'scene.docx');
  assert.equal(result.text, 'Evan\narrives.\tJulie waits.\n\nA & B < C.\n\nBar\n\nNight\n\n');
  assert.doesNotMatch(result.text, /<w:|<p>|<table>/);
});

test('DOCX hyperlink text stays text and external relationship is not included', async () => {
  const bytes = docx('<w:p><w:hyperlink r:id="link_external"><w:r><w:t>Open the door.</w:t></w:r></w:hyperlink></w:p>', {
    'word/_rels/document.xml.rels': '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="link_external" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink" Target="https://invalid.example/private" TargetMode="External"/></Relationships>',
  });
  const result = await extractDocument(metadata, bytes);
  assert.equal(result.text, 'Open the door.\n\n');
});

test('UTF-8 TXT and MD remain plain source text without rewriting content', async () => {
  for (const [file_name, mime_type] of [['scene.txt', 'text/plain'], ['scene.md', 'text/markdown']]) {
    const text = '# Scene\nEvan says **hello**.\nJulie smiles.\n';
    const result = await extractDocument({ file_name, mime_type }, Buffer.from('\uFEFF' + text));
    assert.equal(result.text, text);
    assert.equal(result.format, 'text');
  }
});

test('DOCX validates archive and document shape and uses stable parse errors', async () => {
  for (const bytes of [
    Buffer.from('PK\u0003\u0004not_a_zip'),
    zip({ 'notes.txt': 'not_a_word_document' }),
    zip({ 'word/document.xml': '<w:document><w:body><w:p>' }),
  ]) await assert.rejects(extractDocument(metadata, bytes), /DOCX_PARSE_FAILED/);
  await assert.rejects(extractDocument(metadata, docx('')), /EMPTY_FILE/);
  assert.match(readableUploadError(new Error('DOCX_PARSE_FAILED')), /DOCX could not be read/);
});

test('DOCX honors existing metadata and byte/text limits', async () => {
  const bytes = docx(paragraph('Julie waits.'));
  await assert.rejects(extractDocument({ file_name: 'scene.txt', mime_type: 'text/plain' }, bytes), /FILE_TYPE_MISMATCH/);
  await assert.rejects(extractDocument(metadata, Buffer.alloc(MAX_UPLOAD_BYTES + 1)), /FILE_TOO_LARGE/);
  await assert.rejects(extractDocument(metadata, docx(paragraph('a'.repeat(MAX_EXTRACTED_CHARS)))), /DOCUMENT_TEXT_TOO_LARGE/);
});

test('uploaded DOCX conversion completes before the existing run receives source text', async () => {
  const bytes = docx(paragraph('Evan enters the bar.'));
  const started = [];
  const result = await startUploadedRun({
    file: { ...metadata, file_id: 'source_uploaded_document', download_url: 'https://files.example.test/scene.docx' },
    name: 'source_conversion_trial', agent: 'contract_test',
  }, {
    getDocument: file => getUploadedDocument(file, { downloadImpl: async () => ({ data: bytes }) }),
    start: async (input, { loadSource }) => { const source = await loadSource(); const prepared = { ...input, text: source.text, name: input.name || source.name }; started.push(prepared); return { run: 'run_source_conversion_trial', text: prepared.text }; },
  });
  assert.equal(started.length, 1);
  assert.deepEqual(started[0], { text: 'Evan enters the bar.\n\n', name: 'source_conversion_trial', agent: 'contract_test' });
  assert.equal(result.text, started[0].text);
});

test('invalid DOCX never starts extraction, and the local-path gate remains before reading', async () => {
  let starts = 0, reads = 0;
  await assert.rejects(startUploadedRun({ file: metadata }, {
    getDocument: file => extractDocument(file, Buffer.from('PK\u0003\u0004broken')),
    start: async (_input, { loadSource }) => { await loadSource(); starts++; },
  }), /DOCX_PARSE_FAILED/);
  await assert.rejects(startSourceRun({ source_path: 'C:\\private\\scene.docx' }, {
    textOnly: true,
    readFile: () => { reads++; },
    start: async (_input, { loadSource }) => { await loadSource(); starts++; },
  }), /SOURCE_PATH_DISABLED/);
  assert.equal(starts, 0);
  assert.equal(reads, 0);
});

test('source_path DOCX URL still passes through the guarded document loader', async () => {
  const requested = [];
  const bytes = docx(paragraph('Julie opens the door.'));
  const result = await startSourceRun({ source_path: 'https://files.example.test/scene.docx' }, {
    textOnly: true,
    getDocument: file => { requested.push(file); return getUploadedDocument(file, { downloadImpl: async () => ({ data: bytes }) }); },
    start: async (input, { loadSource }) => ({ ...input, ...(await loadSource()) }),
  });
  assert.equal(requested[0].file_name, 'scene.docx');
  assert.equal(result.text, 'Julie opens the door.\n\n');
});
