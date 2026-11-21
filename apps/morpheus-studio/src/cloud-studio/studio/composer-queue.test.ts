import test from 'node:test';
import assert from 'node:assert/strict';
import { canStage, clipboardFiles, noticeMayRun, sendAction, shouldFlush, type ComposerGate } from './composer-queue.ts';

const open: ComposerGate = { busy: false, loading: false, conversationId: 'c1', uploading: false, queued: false, failed: false };
const running: ComposerGate = { ...open, busy: true };

test('typing, drop, paste and attach stay open while a reply runs', () => {
  assert.equal(canStage(running), true);
  assert.equal(canStage(open), true);
});

test('staging is closed only while the conversation loads or none is open', () => {
  assert.equal(canStage({ ...open, loading: true }), false);
  assert.equal(canStage({ ...open, conversationId: '' }), false);
});

test('Send sends at once when no reply runs', () => {
  assert.equal(sendAction(open, true), 'send');
});

test('Send during a running reply holds the message instead of dropping or sending it', () => {
  assert.equal(sendAction(running, true), 'queue');
});

test('Send waits for uploads: a file still uploading is never sent or held without its id', () => {
  assert.equal(sendAction({ ...open, uploading: true }, true), 'none');
  assert.equal(sendAction({ ...running, uploading: true }, true), 'none');
});

test('only one message is held at a time, so a second Send cannot double a turn', () => {
  assert.equal(sendAction({ ...running, queued: true }, true), 'none');
  assert.equal(sendAction({ ...open, queued: true }, true), 'none');
});

test('an empty composer sends nothing', () => {
  assert.equal(sendAction(open, false), 'none');
  assert.equal(sendAction(running, false), 'none');
});

test('the held message goes out once the reply ends, not before', () => {
  assert.equal(shouldFlush({ ...running, queued: true }), false);
  assert.equal(shouldFlush({ ...open, queued: true }), true);
  assert.equal(shouldFlush({ ...open, queued: false }), false);
});

test('the held message waits while the conversation loads and after a failed turn (never ahead of the failed one)', () => {
  assert.equal(shouldFlush({ ...open, queued: true, loading: true }), false);
  assert.equal(shouldFlush({ ...open, queued: true, failed: true }), false);
  assert.equal(shouldFlush({ ...open, queued: true, conversationId: '' }), false);
});

test('build notices wait behind a held person message', () => {
  assert.equal(noticeMayRun({ ...open, queued: true }), false);
  assert.equal(noticeMayRun(open), true);
  assert.equal(noticeMayRun(running), false);
});

// Simulates the page: a reply runs, the person sends twice and the reply ends; exactly one held turn goes out, in order.
test('a send during a reply is neither lost nor doubled across the reply ending', () => {
  let g: ComposerGate = { ...running };
  const sent: string[] = [];
  let held: string | null = null;
  const press = (text: string) => { const a = sendAction(g, !!text); if (a === 'send') sent.push(text); if (a === 'queue') { held = text; g = { ...g, queued: true }; } };
  press('next scene');
  press('next scene');
  assert.deepEqual(sent, []);
  g = { ...g, busy: false };
  for (let render = 0; render < 3; render++) {
    if (held && shouldFlush(g)) { sent.push(held); held = null; g = { ...g, queued: false, busy: true }; }
  }
  assert.deepEqual(sent, ['next scene']);
});

const file = (name: string) => new File(['x'], name, { type: 'image/png' });

test('a pasted screenshot is read from the clipboard files', () => {
  const f = file('shot.png');
  assert.deepEqual(clipboardFiles({ files: [f], items: [] }), [f]);
});

test('a pasted image only on clipboard items is read too', () => {
  const f = file('copied.png');
  assert.deepEqual(clipboardFiles({ files: [], items: [{ kind: 'string', getAsFile: () => null }, { kind: 'file', getAsFile: () => f }] }), [f]);
});

test('a text-only paste yields no files', () => {
  assert.deepEqual(clipboardFiles({ files: [], items: [{ kind: 'string', getAsFile: () => null }] }), []);
  assert.deepEqual(clipboardFiles({}), []);
});
