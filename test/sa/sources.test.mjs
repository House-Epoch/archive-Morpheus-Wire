import test from 'node:test';
import assert from 'node:assert/strict';
import { addSource, addUpload, segmentSource, sourceFormat } from '../../service/sa/sources.mjs';
import { extractDocument } from '../../service/upload.mjs';
import { docxToText } from '../../service/docx.mjs';
import { makePdf, makeDocx, makeZip } from '../helpers/documents.mjs';
import { projectWithTimePoints } from '../helpers/project.mjs';
import { countTokens } from '../../service/sa/tokens.mjs';
import { tokenText } from '../helpers/token_text.mjs';

const DOCX_MIME = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document';

test('DOCX -> plain text: paragraphs, tabs, breaks, entities; stored and deflated entries', () => {
  const doc = makeDocx(['INT. LAST LIGHT BAR - NIGHT', 'Evan pours &amp; waits.', 'JULIE<w:tab/>(quiet)<w:br/>You&apos;re late.']);
  assert.equal(docxToText(doc), 'INT. LAST LIGHT BAR - NIGHT\nEvan pours & waits.\nJULIE\t(quiet)\nYou\'re late.');
  assert.equal(docxToText(makeDocx(['stored entry'], { store: true })), 'stored entry');
  assert.throws(() => docxToText(makeZip({ 'other.xml': '<x/>' })), /DOCX_PARSE_FAILED/);
  assert.throws(() => docxToText(Buffer.from('PK\u0003\u0004 broken')), /DOCX_PARSE_FAILED/);
});

test('extractDocument accepts .docx and refuses other zips or mismatched names', async () => {
  const doc = makeDocx(['Hello there.']);
  assert.deepEqual(await extractDocument({ file_name: 'scene.docx', mime_type: DOCX_MIME }, doc), { text: 'Hello there.', file_name: 'scene.docx', format: 'docx' });
  assert.equal((await extractDocument({ mime_type: DOCX_MIME }, doc)).format, 'docx');
  assert.equal((await extractDocument({ file_name: 'archive.zip' }, doc)).format, 'docx');
  assert.equal((await extractDocument({}, doc)).format, 'docx');
  await assert.rejects(extractDocument({}, makeZip({ 'unrelated.txt': 'not a Word document' })), /DOCX_PARSE_FAILED/);
  await assert.rejects(extractDocument({ file_name: 'scene.pdf' }, doc), /UNSUPPORTED_FILE_TYPE/);
  await assert.rejects(extractDocument({ file_name: 'scene.docx', mime_type: 'application/pdf' }, doc), /FILE_TYPE_MISMATCH/);
  await assert.rejects(extractDocument({ file_name: 'empty.docx' }, makeDocx([])), /EMPTY_SOURCE/);
});

test('PDF, DOCX, TXT and MD uploads become plain text in sa_sources with format, hash and word count', async () => {
  const { store, project_id } = await projectWithTimePoints(0);
  const pdf = await addUpload(store, { project_id, bytes: makePdf('Evan pours a drink.'), file_name: 'julie.pdf', mime_type: 'application/pdf' });
  const docx = await addUpload(store, { project_id, bytes: makeDocx(['Julie walks in.']), file_name: 'julie.docx', mime_type: DOCX_MIME });
  const txt = await addUpload(store, { project_id, bytes: Buffer.from('Plain words here.\r\n'), file_name: 'notes.txt', mime_type: 'text/plain' });
  const md = await addUpload(store, { project_id, bytes: Buffer.from('# Julie\n\nA story.'), file_name: 'outline.md', mime_type: 'text/markdown' });
  assert.deepEqual([pdf, docx, txt, md].map(s => [s.id, s.format, s.text]), [
    ['source_0001', 'pdf', 'Evan pours a drink.'],
    ['source_0002', 'docx', 'Julie walks in.'],
    ['source_0003', 'txt', 'Plain words here.'],
    ['source_0004', 'md', '# Julie\n\nA story.'],
  ]);
  assert.equal(pdf.word_count, 4);
  assert.match(pdf.sha256, /^[0-9a-f]{64}$/);
  assert.equal((await store.list('sa_sources', { project_id })).length, 4);
  await assert.rejects(addUpload(store, { project_id, bytes: Buffer.from([0, 1, 2, 3]), file_name: 'x.bin' }), /UNSUPPORTED_FILE_TYPE/);
  await assert.rejects(addSource(store, { project_id, text: '   ' }), /EMPTY_SOURCE/);
});

test('host file objects go through the guarded downloader (injected here)', async () => {
  const { store, project_id } = await projectWithTimePoints(0);
  const getDocument = async file => extractDocument({ file_name: file.file_name }, makeDocx(['From the host.']));
  const s = await addUpload(store, { project_id, file: { download_url: 'https://files.example/x', file_id: 'file_1', file_name: 'host.docx' } }, { getDocument });
  assert.equal(s.format, 'docx'); assert.equal(s.file_name, 'host.docx');
});

test('segmentSource cuts exact 25-token time points, numbered after existing ones, with source spans', async () => {
  const { store, project_id } = await projectWithTimePoints(2);
  const src = await addSource(store, { project_id, text: tokenText(60) });
  const ids = await segmentSource(store, project_id, src.id);
  assert.deepEqual(ids, ['time_point_0003', 'time_point_0004', 'time_point_0005']);
  const last = await store.get('sa_time_points', { project_id, id: 'time_point_0005' });
  assert.equal(last.order, 5); assert.equal(countTokens(last.text), 10);
  assert.deepEqual(last.source_span, { source_id: src.id, word_start: 50, word_end: 59, token_start: 50, token_end: 60 });
  const first = await store.get('sa_time_points', { project_id, id: 'time_point_0003' });
  assert.equal(countTokens(first.text), 25);
  await assert.rejects(segmentSource(store, project_id, 'source_0099'), /NO_SUCH_SOURCE/);
});

test('sourceFormat maps names onto the sa_sources formats', () => {
  assert.equal(sourceFormat('text', 'a.MD'), 'md');
  assert.equal(sourceFormat('text', 'a.fountain'), 'text');
  assert.equal(sourceFormat('text', null), 'text');
  assert.equal(sourceFormat('pdf', 'a.pdf'), 'pdf');
});
