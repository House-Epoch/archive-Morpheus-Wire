'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const { pathToFileURL } = require('node:url');
const { rendererBoundary } = require('./renderer-boundary.cjs');
test('renderer trust remains fixed after navigation and rejects sibling frames', () => {
  const distHtml = path.resolve('fixture/index.html');
  const boundary = rendererBoundary({ devUrl: 'http://localhost:5173', distHtml });
  const mainFrame = { url: 'http://localhost:5173/?surface=studio', origin: 'http://localhost:5173' };
  const contents = { mainFrame };
  assert.equal(boundary.allowedFrame(mainFrame, contents), true);
  assert.equal(boundary.allowedFrame({ ...mainFrame }, contents), false);
  assert.equal(boundary.allowedFrame(null, contents), false);
  for (const url of ['https://evil.invalid', 'http://localhost:5173.evil.invalid',
                     'http://localhost:5174', 'blob:http://localhost:5173/opaque',
                     'about:blank', 'javascript:alert(1)']) {
    mainFrame.url = url;
    assert.equal(boundary.allowedFrame(mainFrame, contents), false, url);
    assert.equal(boundary.allowedUrl(url), false, url);
  }
  mainFrame.url = 'http://localhost:5173';
  mainFrame.origin = 'null';
  assert.equal(boundary.allowedFrame(mainFrame, contents), false);
  mainFrame.url = pathToFileURL(distHtml).href + '?surface=studio';
  assert.equal(boundary.allowedFrame(mainFrame, contents), true);
  mainFrame.url = pathToFileURL(path.resolve('fixture/other.html')).href;
  assert.equal(boundary.allowedFrame(mainFrame, contents), false);
});
