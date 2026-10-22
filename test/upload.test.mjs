import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

import { TOOLS } from '../service/sa/tools.mjs';
const startTool = TOOLS.find(t => t.name === 'story_atom_start');   // the served start tool
import {
  OPENAI_FILE_SCHEMA,
  downloadFile,
  extractDocument,
  getUploadedDocument,
  validateDownloadUrl,
} from '../service/upload.mjs';
import { startUploadedRun } from '../service/file-start.mjs';

test('served skill directs attachments through file and limits use to isolated service', () => {
  const skills = [
    readFileSync(new URL('../skill/SKILL.md', import.meta.url), 'utf8'),
    readFileSync(new URL('../test-plugin/skills/story-atom-pregraph/SKILL.md', import.meta.url), 'utf8'),
  ];
  // Production guidance follows the exposed upload interface and preserves a complete-text fallback.
  assert.match(skills[0], /follow the actual `file` parameter shown by the host/);
  assert.match(skills[0], /upload interface explicitly requests an absolute local file path/);
  assert.match(skills[0], /`source_path` accepts a reachable HTTPS download URL/);
  assert.match(skills[0], /cannot read an untransformed host path/);
  assert.match(skills[0], /extract the complete text before submitting `text`/);
  for (const name of ['story_atom_start', 'story_atom_add_source']) {
    assert.deepEqual(TOOLS.find(t => t.name === name)._meta['openai/fileParams'], ['file']);
  }
  assert.match(skills[1], /no attachment[\s\S]*`text`/);
  for (const skill of skills) {
    assert.doesNotMatch(skill, /accepts inline synthetic or non-sensitive test text only|has no source-file access/);
  }
  // only the test-plugin skill is limited to the isolated pregraph test service; the served skill is the production one
  assert.match(skills[1], /isolated Story Atom pregraph test service/);
  assert.match(skills[1], /never production|Never route this test to the production Story Atom service/);
});

function makePdf(text) {
  const content = `BT /F1 12 Tf 72 720 Td (${text.replace(/[()\\]/g, '\\$&')}) Tj ET`;
  const objects = [
    '<< /Type /Catalog /Pages 2 0 R >>',
    '<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
    '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>',
    '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
    `<< /Length ${Buffer.byteLength(content)} >>\nstream\n${content}\nendstream`,
  ];
  let pdf = '%PDF-1.4\n';
  const offsets = [0];
  for (let i = 0; i < objects.length; i++) {
    offsets.push(Buffer.byteLength(pdf));
    pdf += `${i + 1} 0 obj\n${objects[i]}\nendobj\n`;
  }
  const xrefOffset = Buffer.byteLength(pdf);
  pdf += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n`;
  for (const offset of offsets.slice(1)) pdf += `${String(offset).padStart(10, '0')} 00000 n \n`;
  pdf += `trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${xrefOffset}\n%%EOF`;
  return Buffer.from(pdf, 'latin1');
}

test('start tool declares the complete OpenAI file parameter, source_path, and text input', () => {
  assert.deepEqual(startTool._meta['openai/fileParams'], ['file']);
  assert.deepEqual(startTool.inputSchema.$defs.OpenAIFile, OPENAI_FILE_SCHEMA);
  assert.deepEqual(OPENAI_FILE_SCHEMA.required, ['download_url', 'file_id']);
  assert.ok('mime_type' in OPENAI_FILE_SCHEMA.properties);
  assert.ok('file_name' in OPENAI_FILE_SCHEMA.properties);
  assert.ok(startTool.inputSchema.properties.text);
  assert.ok(startTool.inputSchema.properties.source_path);
  assert.deepEqual(startTool.inputSchema.anyOf, [{ required: ['file'] }, { required: ['source_path'] }, { required: ['text'] }]);
});

test('download URL policy requires HTTPS and rejects private destinations', async () => {
  await assert.rejects(validateDownloadUrl('http://example.com/file.pdf'), /FILE_URL_NOT_ALLOWED/);
  await assert.rejects(validateDownloadUrl('https://127.0.0.1/file.pdf'), /FILE_URL_NOT_ALLOWED/);
  await assert.rejects(
    validateDownloadUrl('https://files.example.test/file.pdf', { lookupImpl: async () => [{ address: '10.1.2.3', family: 4 }] }),
    /FILE_URL_NOT_ALLOWED/,
  );
  const checked = await validateDownloadUrl('https://files.example.test/file.pdf', {
    lookupImpl: async () => [{ address: '8.8.8.8', family: 4 }],
  });
  assert.equal(checked.url.hostname, 'files.example.test');
});

test('redirects are revalidated before any second request', async () => {
  let requests = 0;
  await assert.rejects(downloadFile('https://files.example.test/first', {
    lookupImpl: async hostname => [{ address: hostname === 'files.example.test' ? '8.8.8.8' : '127.0.0.1', family: 4 }],
    requestImpl: async () => { requests++; return { status: 302, location: 'https://127.0.0.1/secret' }; },
  }), /FILE_URL_NOT_ALLOWED/);
  assert.equal(requests, 1);
});

test('uploaded UTF-8 script is extracted without exposing its temporary URL', async () => {
  const bytes = Buffer.from('\uFEFFINT. TEST ROOM - NIGHT\nA quiet room.\n', 'utf8');
  const file = { file_id: 'file_test_1', download_url: 'https://files.example.test/a.txt', mime_type: 'text/plain', file_name: 'scene.txt' };
  let requestedUrl;
  const document = await getUploadedDocument(file, {
    downloadImpl: async url => { requestedUrl = url; return { data: bytes }; },
  });
  assert.equal(requestedUrl, file.download_url);
  assert.equal(document.format, 'text');
  assert.equal(document.file_name, 'scene.txt');
  assert.equal(document.text, 'INT. TEST ROOM - NIGHT\nA quiet room.\n');
});

test('Final Draft XML is reduced to screenplay text', async () => {
  const bytes = Buffer.from('<?xml version="1.0"?><FinalDraft><Content><Paragraph><Text>INT. ROOM &amp; HALL</Text></Paragraph><Paragraph><Text>She waits.</Text></Paragraph></Content></FinalDraft>');
  const document = await extractDocument({ file_name: 'scene.fdx', mime_type: 'application/octet-stream' }, bytes);
  assert.equal(document.text, 'INT. ROOM & HALL She waits.');
});

test('uploaded PDF text enters the existing start-run path', async () => {
  const bytes = makePdf('A lighthouse keeper opens the door.');
  const started = [];
  const result = await startUploadedRun({
    file: { file_id: 'file_pdf_test', download_url: 'https://files.example.test/script.pdf', mime_type: 'application/pdf', file_name: 'Lighthouse Draft.pdf' },
    agent: 'contract-test',
  }, {
    getDocument: file => getUploadedDocument(file, { downloadImpl: async () => ({ data: bytes }) }),
    start: input => { started.push(input); return { job: 'A_point', source: input.text }; },
  });
  assert.equal(result.job, 'A_point');
  assert.match(result.source, /lighthouse keeper opens the door/);
  assert.equal(started.length, 1);
  assert.equal(started[0].name, 'Lighthouse Draft');
  assert.equal(started[0].agent, 'contract-test');
  assert.equal(started[0].text, result.source);
});

test('wrong, empty, and non-UTF-8 files return stable user-facing errors', async () => {
  await assert.rejects(extractDocument({ file_name: 'scene.pdf', mime_type: 'application/pdf' }, Buffer.from('plain text')), /FILE_TYPE_MISMATCH/);
  await assert.rejects(extractDocument({ file_name: 'scene.txt', mime_type: 'text/plain' }, Buffer.alloc(0)), /EMPTY_FILE/);
  await assert.rejects(extractDocument({ file_name: 'scene.txt', mime_type: 'text/plain' }, Buffer.from([0xff, 0xfe])), /UNSUPPORTED_FILE_ENCODING/);
  await assert.rejects(extractDocument({ file_name: 'scene.docx', mime_type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document' }, Buffer.from('not a document')), /UNSUPPORTED_FILE_TYPE/);
});


test('host DOCX with only required file fields is converted by content', async () => {
  const { makeDocx, makeZip } = await import('./helpers/documents.mjs');
  const file={file_id:'opaque_upload',download_url:'https://files.example.test/opaque'};
  const document=await getUploadedDocument(file,{downloadImpl:async()=>({data:makeDocx(['ACT ONE','Complete source words.']),contentType:'application/octet-stream'})});
  assert.equal(document.format,'docx');
  assert.equal(document.text,'ACT ONE\nComplete source words.');
  await assert.rejects(getUploadedDocument(file,{downloadImpl:async()=>({data:makeZip({'not-word.txt':'not docx'}),contentType:'application/zip'})}),/DOCX_PARSE_FAILED/);
  // A concrete contradictory MIME type is not silently bypassed.
  await assert.rejects(getUploadedDocument({...file,mime_type:'application/pdf'},{downloadImpl:async()=>({data:makeDocx(['Words'])})}),/UNSUPPORTED_FILE_TYPE/);
});
