'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { rendererBoundary } = require('./renderer-boundary.cjs');

test('renderer trust remains fixed after navigation and rejects sibling frames', () => {
  const boundary = rendererBoundary({ devUrl: 'http://localhost:5173' });
  const mainFrame = { url: 'http://localhost:5173/?surface=studio', origin: 'http://localhost:5173' };
  const contents = { mainFrame };
  assert.equal(boundary.allowedFrame(mainFrame, contents), true);
  assert.equal(boundary.allowedFrame({ ...mainFrame }, contents), false);
  assert.equal(boundary.allowedFrame(null, contents), false);
  for (const url of ['https://evil.invalid', 'http://localhost:5173.evil.invalid',
                     'http://localhost:5174', 'blob:http://localhost:5173/opaque',
                     'about:blank', 'javascript:alert(1)', 'file:///C:/index.html']) {
    mainFrame.url = url;
    assert.equal(boundary.allowedFrame(mainFrame, contents), false, url);
    assert.equal(boundary.allowedUrl(url), false, url);
  }
  mainFrame.url = 'http://localhost:5173';
  mainFrame.origin = 'null';
  assert.equal(boundary.allowedFrame(mainFrame, contents), false);
});

test('the installed app origin is trusted; other app hosts are not', () => {
  const boundary = rendererBoundary({ devUrl: 'http://localhost:5173' });
  const mainFrame = { url: 'app://studio/index.html', origin: 'app://studio' };
  const contents = { mainFrame };
  assert.equal(boundary.allowedUrl('app://studio/index.html'), true);
  assert.equal(boundary.allowedFrame(mainFrame, contents), true);
  assert.equal(boundary.allowedUrl('app://evil/index.html'), false);
  mainFrame.origin = 'null';
  assert.equal(boundary.allowedFrame(mainFrame, contents), false);
});
