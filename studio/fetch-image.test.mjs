const pub = async () => [{ address: '93.184.216.34', family: 4 }];
import test from 'node:test';
import assert from 'node:assert/strict';
import { fetchImageCapped } from './fetch-image.mjs';

const reply = ({ type = 'image/png', length = null, chunks = [[1, 2, 3]], ok = true } = {}) => async () => ({
  ok, headers: { get: h => (h === 'content-type' ? type : h === 'content-length' ? length : null) },
  body: (async function* () { for (const c of chunks) yield new Uint8Array(c); })(),
});

test('a picture is read from https, or http on this machine only, as an image, under the cap', async () => {
  assert.deepEqual((await fetchImageCapped('https://cdn.example/a.png', { lookup: pub, fetchImpl: reply() }))?.bytes, Buffer.from([1, 2, 3]));
  assert.ok(await fetchImageCapped('http://localhost:3217/dev-storage/a.png', { lookup: pub, fetchImpl: reply() }));
  assert.equal(await fetchImageCapped('http://example.com/a.png', { lookup: pub, fetchImpl: reply() }), null, 'plain http elsewhere');
  assert.equal(await fetchImageCapped('file:///etc/passwd', { lookup: pub, fetchImpl: reply() }), null);
  assert.equal(await fetchImageCapped('https://cdn.example/a', { lookup: pub, fetchImpl: reply({ type: 'text/html' }) }), null, 'not an image');
  assert.equal(await fetchImageCapped('https://cdn.example/a.png', { max: 2, lookup: pub, fetchImpl: reply({ length: '3' }) }), null, 'declared too large');
  assert.equal(await fetchImageCapped('https://cdn.example/a.png', { max: 4, lookup: pub, fetchImpl: reply({ chunks: [[1, 2, 3], [4, 5]] }) }), null, 'streamed past the cap');
  assert.equal(await fetchImageCapped('https://cdn.example/a.png', { lookup: pub, fetchImpl: reply({ ok: false }) }), null);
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
    assert.equal(await fetchImageCapped(url, { lookup: pub, fetchImpl }), null, url);
  }
  assert.equal(called, 0);
});

test('a local http link outside dev storage, and an https name that resolves to a private address, are never fetched', async () => {
  const ok = async () => ({ ok: true, headers: new Map([['content-type', 'image/png']]), body: [new Uint8Array([1])] });
  assert.equal(await fetchImageCapped('http://localhost:3911/studio-api/x.png', { lookup: pub, fetchImpl: ok }), null);
  const inside = async () => [{ address: '10.0.0.5', family: 4 }];
  assert.equal(await fetchImageCapped('https://cdn.example/a.png', { lookup: inside, fetchImpl: ok }), null);
});

test('carrier-grade NAT, benchmark and NAT64 addresses are private too', async () => {
  const ok = async () => ({ ok: true, headers: new Map([['content-type', 'image/png']]), body: [new Uint8Array([1])] });
  for (const address of ['100.64.0.1', '100.127.255.1', '198.18.0.1', '64:ff9b::a00:1'])
    assert.equal(await fetchImageCapped('https://cdn.example/a.png', { lookup: async () => [{ address }], fetchImpl: ok }), null, address);
  assert.ok(await fetchImageCapped('https://cdn.example/a.png', { lookup: async () => [{ address: '100.128.0.1' }], fetchImpl: ok }));
});

test('multicast and reserved addresses are never fetched', async () => {
  const ok = async () => ({ ok: true, headers: new Map([['content-type', 'image/png']]), body: [new Uint8Array([1])] });
  for (const address of ['224.0.0.1', '239.255.255.250', '240.0.0.1', '255.255.255.255'])
    assert.equal(await fetchImageCapped('https://cdn.example/a.png', { lookup: async () => [{ address }], fetchImpl: ok }), null, address);
  assert.ok(await fetchImageCapped('https://cdn.example/a.png', { lookup: async () => [{ address: '203.0.113.9' }], fetchImpl: ok }));
});

test('IPv6 multicast, all link-local and 6to4 addresses are never fetched; a public IPv6 address is', async () => {
  const ok = async () => ({ ok: true, headers: new Map([['content-type', 'image/png']]), body: [new Uint8Array([1])] });
  for (const address of ['ff02::1', 'fe9a::1', 'febf::1', '2002:a00:1::1'])
    assert.equal(await fetchImageCapped('https://cdn.example/a.png', { lookup: async () => [{ address }], fetchImpl: ok }), null, address);
  assert.ok(await fetchImageCapped('https://cdn.example/a.png', { lookup: async () => [{ address: '2606:4700::1' }], fetchImpl: ok }));
});
