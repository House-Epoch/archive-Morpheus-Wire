import test from 'node:test';
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { mkdtempSync, rmSync, writeFileSync, readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createServer } from 'node:net';
import { startSourceRun } from '../service/file-start.mjs';
import { tokenText } from './helpers/token_text.mjs';

// Unit: startSourceRun — URL branch (host attachment-path-to-URL transformation)
test('startSourceRun fetches a URL attachment through the guarded downloader', async () => {
  const seen = [];
  const started = [];
  await startSourceRun({ source_path: 'https://files.example.com/uploads/screenplay.txt', agent: 'unit' }, {
    getDocument: async file => { seen.push(file); return { text: 'alpha bravo charlie', file_name: 'screenplay.txt', format: 'text' }; },
    start: async opts => { started.push(opts); return { ok: true }; },
  });
  assert.deepEqual(seen, [{ download_url: 'https://files.example.com/uploads/screenplay.txt', file_id: 'source_path', file_name: 'screenplay.txt' }]);
  assert.equal(started[0].text, 'alpha bravo charlie');
  assert.equal(started[0].name, 'screenplay');
});

// Unit: startSourceRun — local path branch, and isolation
test('startSourceRun reads a local script unless the deployment is text-only', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'storyatom-srcpath-'));
  const p = join(dir, 'scene.txt');
  writeFileSync(p, 'INT. ROOM - DAY\nMilo enters.');
  const started = [];
  const opts = { start: async o => { started.push(o); return { ok: true }; } };
  await startSourceRun({ source_path: p, agent: 'unit' }, opts);
  assert.match(started[0].text, /Milo enters/);
  assert.equal(started[0].name, 'scene');
  await assert.rejects(() => startSourceRun({ source_path: p }, { ...opts, textOnly: true }), /SOURCE_PATH_DISABLED/);
  await assert.rejects(() => startSourceRun({ source_path: join(dir, 'missing.txt') }, opts), /NO_SUCH_SOURCE/);
  rmSync(dir, { recursive: true, force: true });
});

// Server-level: the published MCP interface accepts source_path end to end
test('served start reads a local source_path, refuses paths when text-only, routes URLs to the downloader', async () => {
  const { startStoryAtom } = await import('./helpers/sa_server.mjs');
  const { settled } = await import('../service/sa/runs.mjs');
  const { openFlags } = await import('../service/sa/flags.mjs');
  const dir = mkdtempSync(join(tmpdir(), 'storyatom-srcpath-srv-'));
  const p = join(dir, 'script.txt');
  writeFileSync(p, tokenText(60));
  const failDownload = async () => { throw new Error('FILE_DOWNLOAD_FAILED'); };
  const open = await startStoryAtom({ deps: { textOnly: false, getDocument: failDownload } });
  const closed = await startStoryAtom({ deps: { textOnly: true, getDocument: failDownload } });
  try {
    const startSchema = (await open.mcp(null, 'tools/list', {})).tools.find(t => t.name === 'story_atom_start').inputSchema;
    assert.ok(startSchema.properties.source_path, 'source_path is part of the published contract');
    assert.deepEqual(startSchema.anyOf.map(x => x.required[0]).sort(), ['file', 'source_path', 'text']);
    // local path: a background ingest run cuts 60 words into 3 time points
    const nik = await open.signIn('Nik');
    const started = await open.call(nik.token, 'story_atom_start', { source_path: p, name: 'srcpath-test' });
    await settled(started.run);
    assert.equal((await open.call(nik.token, 'story_atom_run', { run: started.run })).result.time_points, 3);
    // text-only deployment: local path refused with the structured message, code, stage and correlation id
    const eve = await closed.signIn('Eve');
    const refused = await closed.mcp(eve.token, 'tools/call', { name: 'story_atom_start', arguments: { source_path: p } });
    assert.equal(refused.isError, true);
    assert.match(refused.content[0].text, /cannot read a host workspace path/);
    assert.deepEqual([refused.structuredContent.code, refused.structuredContent.stage], ['SOURCE_PATH_DISABLED', 'source-selection']);
    assert.ok(refused.structuredContent.cid);
    const entry = closed.logs.at(-1);
    assert.deepEqual([entry.code, entry.stage, entry.tool, entry.cid], ['SOURCE_PATH_DISABLED', 'source-selection', 'story_atom_start', refused.structuredContent.cid]);
    assert.equal(JSON.stringify(closed.logs).includes(String(p)), false, 'log must never record source contents or paths');
    assert.equal((await closed.store.list('sa_projects', {})).length, 0, 'nothing is created for a refused source');
    // a URL source_path is fetched even in text-only mode; a failed download fails the run and raises a flag
    const urlTry = await closed.call(eve.token, 'story_atom_start', { source_path: 'https://example.com/nope.txt' });
    await settled(urlTry.run);
    assert.equal((await closed.call(eve.token, 'story_atom_run', { run: urlTry.run })).error, 'FILE_DOWNLOAD_FAILED');
    assert.deepEqual((await openFlags(closed.store, urlTry.project_id)).map(f => f.kind), ['source_rejected']);
  } finally { await open.close(); await closed.close(); rmSync(dir, { recursive: true, force: true }); }
});
