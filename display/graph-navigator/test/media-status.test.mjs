// Node unit tests for the pictures notice (src/media-status.ts). No browser.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mediaStatusText } from '../src/media-status.ts';

test('the notice shows while pictures are being made or cannot be read, and never once they are in', () => {
  assert.equal(mediaStatusText({ status: 'partial', pending: 12 }), 'Pictures loading');
  assert.equal(mediaStatusText({ status: 'unavailable', pending: 0 }), 'Pictures unavailable. Retrying');
  assert.equal(mediaStatusText({ status: 'ready', pending: 0 }), null);
  assert.equal(mediaStatusText(undefined), null, 'a graph from before the field says nothing');
});

test('the notice never carries ids or counts', () => {
  for (const status of ['partial', 'unavailable']) assert.doesNotMatch(mediaStatusText({ status, pending: 42 }), /\d|_/);
});
