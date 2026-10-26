import test from 'node:test';
import assert from 'node:assert/strict';
import { fetchImageCapped } from './fetch-image.mjs';

const reply = ({ type = 'image/png', length = null, chunks = [[1, 2, 3]], ok = true } = {}) => async () => ({
  ok, headers: { get: h => (h === 'content-type' ? type : h === 'content-length' ? length : null) },
  body: (async function* () { for (const c of chunks) yield new Uint8Array(c); })(),
});

test('a picture is read from https, or http on this machine only, as an image, under the cap', async () => {
  assert.deepEqual((await fetchImageCapped('https://cdn.example/a.png', { fetchImpl: reply() }))?.bytes, Buffer.from([1, 2, 3]));
  assert.ok(await fetchImageCapped('http://localhost:3217/a.png', { fetchImpl: reply() }));
  assert.equal(await fetchImageCapped('http://example.com/a.png', { fetchImpl: reply() }), null, 'plain http elsewhere');
  assert.equal(await fetchImageCapped('file:///etc/passwd', { fetchImpl: reply() }), null);
  assert.equal(await fetchImageCapped('https://cdn.example/a', { fetchImpl: reply({ type: 'text/html' }) }), null, 'not an image');
  assert.equal(await fetchImageCapped('https://cdn.example/a.png', { max: 2, fetchImpl: reply({ length: '3' }) }), null, 'declared too large');
  assert.equal(await fetchImageCapped('https://cdn.example/a.png', { max: 4, fetchImpl: reply({ chunks: [[1, 2, 3], [4, 5]] }) }), null, 'streamed past the cap');
  assert.equal(await fetchImageCapped('https://cdn.example/a.png', { fetchImpl: reply({ ok: false }) }), null);
});

test('the delivery link is found wherever Morpheus puts it', async () => {
  const { deliveryUrlOf } = await import('./fetch-image.mjs');
  assert.equal(deliveryUrlOf({ _meta: { delivery_url: 'https://cdn.example/a.webp' } }), 'https://cdn.example/a.webp');
  assert.equal(deliveryUrlOf({ structuredContent: { delivery_url: 'https://cdn.example/b.webp' } }), 'https://cdn.example/b.webp');
  // The local Morpheus: only a markdown link in its display text.
  const local = { _meta: { returnDisplay: '[Open the image](http://localhost:3217/dev-storage/p/m/a.png) - private link, works for 5 minutes.' }, content: [{ type: 'text', text: 'Here is a private link.' }] };
  assert.equal(deliveryUrlOf(local), 'http://localhost:3217/dev-storage/p/m/a.png');
  assert.equal(deliveryUrlOf({ content: [{ type: 'text', text: 'no link here' }] }), null);
});

test('the display-text link is followed only to the local dev storage', async () => {
  const { deliveryUrlOf } = await import('./fetch-image.mjs');
  assert.equal(deliveryUrlOf({ content: [{ text: '[Open](https://evil.example/x.png)' }] }), null);
  assert.equal(deliveryUrlOf({ content: [{ text: '[Open](http://localhost:3217/other/x.png)' }] }), null);
  assert.equal(deliveryUrlOf({ content: [{ text: '[Open](http://127.0.0.1:3217/dev-storage/p/m/x.png)' }] }), 'http://127.0.0.1:3217/dev-storage/p/m/x.png');
});

test('an https link to a private or loopback address is never fetched', async () => {
  const { fetchImageCapped } = await import('./fetch-image.mjs');
  let called = 0;
  const fetchImpl = async () => { called++; return { ok: true, headers: { get: () => 'image/png' }, body: null }; };
  for (const url of ['https://10.0.0.5/a.png', 'https://192.168.1.2/a.png', 'https://169.254.169.254/latest', 'https://127.0.0.1/a.png', 'https://[::1]/a.png', 'https://[fd00::1]/a.png']) {
    assert.equal(await fetchImageCapped(url, { fetchImpl }), null, url);
  }
  assert.equal(called, 0);
});
