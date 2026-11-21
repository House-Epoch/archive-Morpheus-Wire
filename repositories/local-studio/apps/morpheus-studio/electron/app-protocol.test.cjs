const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { handleAppRequest } = require('./app-protocol.cjs');

function fixture() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'mw-app-'));
  fs.mkdirSync(path.join(dir, 'assets'));
  fs.writeFileSync(path.join(dir, 'index.html'), '<html>studio</html>');
  fs.writeFileSync(path.join(dir, 'assets', 'app.js'), 'console.log(1)');
  const media = path.join(dir, 'clip.mp4');
  fs.writeFileSync(media, Buffer.alloc(1000, 7));
  return { dir, media };
}
const req = (url, headers = {}) => ({ url, headers: new Headers(headers) });

test('serves UI files and the app shell for client routes', async () => {
  const { dir } = fixture();
  const js = handleAppRequest(req('app://studio/assets/app.js'), { distDir: dir, mediaFile: () => null });
  assert.equal(js.status, 200);
  assert.equal(js.headers.get('content-type'), 'text/javascript');
  const route = handleAppRequest(req('app://studio/projects/123'), { distDir: dir, mediaFile: () => null });
  assert.equal(await route.text(), '<html>studio</html>');
  const missing = handleAppRequest(req('app://studio/assets/missing.js'), { distDir: dir, mediaFile: () => null });
  assert.equal(missing.status, 404);
});

test('project media goes through the containment check and supports ranges', async () => {
  const { dir, media } = fixture();
  const seen = [];
  const mediaFile = (url) => { seen.push(url); return url.endsWith('/file/clip.mp4') ? media : null; };
  const ranged = handleAppRequest(req('app://studio/api/projects/p1/file/clip.mp4', { range: 'bytes=10-19' }), { distDir: dir, mediaFile });
  assert.equal(ranged.status, 206);
  assert.equal(ranged.headers.get('content-range'), 'bytes 10-19/1000');
  assert.equal((await ranged.arrayBuffer()).byteLength, 10);
  const full = handleAppRequest(req('app://studio/api/projects/p1/file/clip.mp4'), { distDir: dir, mediaFile });
  assert.equal(full.headers.get('content-length'), '1000');
  const denied = handleAppRequest(req('app://studio/api/projects/p1/file/..%2F..%2Fsecret'), { distDir: dir, mediaFile });
  assert.equal(denied.status, 404);
  assert.ok(seen.every(url => url.startsWith('http://localhost/api/projects/p1/file/')));
});

test('never serves files outside dist', () => {
  const { dir } = fixture();
  const outside = path.join(path.dirname(dir), 'mw-outside.txt');
  fs.writeFileSync(outside, 'secret');
  const res = handleAppRequest(req(`app://studio/..%2F${path.basename(outside)}`), { distDir: dir, mediaFile: () => null });
  assert.equal(res.status, 404);
});
