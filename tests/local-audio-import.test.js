import test from 'node:test';
import assert from 'node:assert/strict';
import http from 'node:http';
import { localAudioFetcher, localAudioUrl } from '../src/core/execution/host-audio-import.js';

function wav() {
  const b = Buffer.alloc(44 + 16000); b.write('RIFF'); b.writeUInt32LE(b.length - 8, 4); b.write('WAVEfmt ', 8);
  b.writeUInt32LE(16, 16); b.writeUInt16LE(1, 20); b.writeUInt16LE(1, 22); b.writeUInt32LE(8000, 24);
  b.writeUInt32LE(16000, 28); b.writeUInt16LE(2, 32); b.writeUInt16LE(16, 34); b.write('data', 36); b.writeUInt32LE(16000, 40); return b;
}
const listen = server => new Promise(r => server.listen(0, '127.0.0.1', () => r(server.address().port)));
const file = (url, extra = {}) => ({ download_url: url, file_id: 'local_song', mime_type: 'audio/wav', ...extra });

test('local mode accepts only the engine source-file route on its own loopback port', async t => {
  const hits = [];
  const server = http.createServer((req, res) => { hits.push(req.url); res.writeHead(200, { 'content-type': 'audio/wav' }); res.end(wav()); });
  const port = await listen(server); t.after(() => server.close());
  const fetchLocal = localAudioFetcher(port);
  const ok = `http://127.0.0.1:${port}/api/projects/pr_abc-1/file/source/${encodeURIComponent('Sana la Gente.wav')}`;
  const got = await fetchLocal(file(ok));
  assert.equal(got.duration_ms, 1000); assert.equal(got.mime, 'audio/wav'); assert.equal(hits.length, 1);

  for (const bad of [
    `http://127.0.0.1:${port + 1}/api/projects/pr_abc/file/source/a.wav`,   // other port
    `http://localhost:${port}/api/projects/pr_abc/file/source/a.wav`,       // other host
    `http://0.0.0.0:${port}/api/projects/pr_abc/file/source/a.wav`,
    `https://127.0.0.1:${port}/api/projects/pr_abc/file/source/a.wav`,      // not http
    `http://user:pw@127.0.0.1:${port}/api/projects/pr_abc/file/source/a.wav`,
    `http://127.0.0.1:${port}/api/projects/pr_abc/file/renders/a.wav`,      // not the source route
    `http://127.0.0.1:${port}/api/media/a.wav`,
    `http://127.0.0.1:${port}/api/projects/pr_abc/file/source/..%2Fsecret.wav`,
    `http://127.0.0.1:${port}/api/projects/pr_abc/file/source/a/b.wav`,
    'https://files.oaiusercontent.com/song.wav',
    'not a url',
  ]) await assert.rejects(fetchLocal(file(bad)), /audio_file_origin_not_allowed/, bad);
  assert.equal(hits.length, 1, 'refused URLs never reach the network');
  assert.equal(localAudioUrl(ok, port + 1), null);
});

test('local audio fetch is bounded, verified and type-checked like the cloud path', async t => {
  let mode = 'big';
  const server = http.createServer((req, res) => {
    if (mode === 'missing') { res.writeHead(404); return res.end(); }
    if (mode === 'text') { res.writeHead(200, { 'content-type': 'audio/wav' }); return res.end('not audio at all'); }
    if (mode === 'hang') return;   // never answers
    res.writeHead(200, { 'content-type': 'audio/wav' }); res.end(wav());
  });
  const port = await listen(server); t.after(() => { server.closeAllConnections(); server.close(); });
  const url = `http://127.0.0.1:${port}/api/projects/pr_abc/file/source/a.wav`;
  await assert.rejects(localAudioFetcher(port, { maxBytes: 1000 })(file(url)), /audio_file_download_failed/);   // size cap
  mode = 'missing'; await assert.rejects(localAudioFetcher(port)(file(url)), /audio_file_download_failed/);
  mode = 'text'; await assert.rejects(localAudioFetcher(port)(file(url)), /invalid_audio/);
  mode = 'hang'; await assert.rejects(localAudioFetcher(port, { timeoutMs: 200 })(file(url)), /audio_file_download_failed/);   // timeout
  mode = 'ok'; await assert.rejects(localAudioFetcher(port)(file(url, { mime_type: 'audio/mpeg' })), /type_mismatch/);
  assert.equal((await localAudioFetcher(port)(file(url))).duration_ms, 1000);
});
