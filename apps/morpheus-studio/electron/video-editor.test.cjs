const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { readTimeline, saveTimeline, validateTimeline } = require('./video-editor.cjs');
test('timeline persists edits, rejects stale agents and confines media', () => {
  const root=fs.mkdtempSync(path.join(os.tmpdir(),'morpheus-timeline-test-'));
  // Explicit invalid-media byte fixture. Rendering real media is a separate live gate.
  fs.writeFileSync(path.join(root,'test.png'),'test fixture');
  const t=readTimeline(root);
  t.clips.push({id:'c',trackId:'v1',kind:'image',path:'test.png',start:0,trim:0,duration:90,volume:1,name:'test'});
  const saved=saveTimeline(root,t,0);
  assert.deepEqual(readTimeline(root),saved);
  assert.throws(()=>saveTimeline(root,t,0),/changed on disk/);
  const bad=structuredClone(saved);bad.clips[0].path='../outside.png';
  assert.throws(()=>validateTimeline(root,bad),/project media file/);
  bad.clips[0].path='test.png';bad.clips[0].trackId='a1';
  assert.throws(()=>validateTimeline(root,bad),/kind does not match/);
});
