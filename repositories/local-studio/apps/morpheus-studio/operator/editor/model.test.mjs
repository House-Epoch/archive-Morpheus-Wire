import test from 'node:test';
import assert from 'node:assert/strict';
import {
  starterTimeline, newId, validateTimeline, timelineDuration, clipEnd, mapWords, dialogueFromTranscript, mergeDialogue,
} from './model.mjs';

const media = new Map([
  ['em_v', { kind: 'video', duration: 10, has_audio: true, has_video: true }],
  ['em_a', { kind: 'audio', duration: 8, has_audio: true, has_video: false }],
  ['em_i', { kind: 'image', duration: 0, has_audio: false, has_video: true }],
]);

function full() {
  const t = starterTimeline();
  t.tracks[0].clips.push({ id: 'c1', media_id: 'em_v', start: 0, in: 0, out: 4, transition_out: { type: 'fade', duration: 0.5 } });
  t.tracks[0].clips.push({ id: 'c2', media_id: 'em_i', start: 4, in: 0, out: 3.5, transition_in: { type: 'dissolve', duration: 1 } });
  t.tracks[2].clips.push({ id: 'c3', media_id: 'em_a', start: 1, in: 0.5, out: 6, volume: 0.8, fade_in: 0.3, fade_out: 0.5 });
  t.tracks[4].clips.push({ id: 'c4', start: 1, end: 3.2, text: 'Hello there.', source_clip: 'c1', words: [{ text: 'Hello', start: 1, end: 1.4 }] });
  t.overlays.push({ id: 'o1', type: 'title', text: 'Night Train', start: 0, end: 3 });
  return t;
}
const check = t => validateTimeline(t, { media });

test('starterTimeline has the five default tracks', () => {
  const t = starterTimeline();
  assert.equal(t.version, 1);
  assert.deepEqual([t.width, t.height, t.fps], [1280, 720, 30]);
  assert.deepEqual(t.tracks.map(x => [x.id, x.kind]), [['v1', 'video'], ['v2', 'video'], ['a1', 'audio'], ['a2', 'audio'], ['d1', 'dialogue']]);
  assert.deepEqual(t.overlays, []);
  assert.equal(t.captions, false);
  assert.equal(check(t).ok, true);
});

test('newId has prefix and 8 hex', () => {
  assert.match(newId('c'), /^c_[0-9a-f]{8}$/);
  assert.notEqual(newId('c'), newId('c'));
});

test('a full valid timeline passes and is normalized', () => {
  const r = check(full());
  assert.deepEqual(r.errors, []);
  assert.equal(r.ok, true);
  const c1 = r.timeline.tracks[0].clips[0];
  assert.equal(c1.volume, 1);
  assert.equal(c1.transition_in, null);
  assert.deepEqual(c1.transition_out, { type: 'fade', duration: 0.5 });
  assert.equal(r.timeline.tracks[0].muted, false);
  const a = r.timeline.tracks[2].clips[0];
  assert.equal(a.volume, 0.8);
  const o = r.timeline.overlays[0];
  assert.deepEqual([o.size, o.color, o.position, o.background], [64, '#ffffff', 'center', null]);
  assert.equal(timelineDuration(r.timeline), 7.5);
});

test('defaults by overlay type, rounding, unknown keys dropped', () => {
  const t = full();
  t.overlays.push({ id: 'o2', type: 'lower_third', text: 'x', start: 1.23456, end: 2, junk: 1 });
  t.overlays.push({ id: 'o3', type: 'caption', text: 'x', start: 0, end: 1 });
  t.tracks[0].clips[0].extra = 'drop me';
  t.tracks[0].clips[0].out = 3.00049;
  t.bogus = true;
  const r = check(t);
  assert.equal(r.ok, true);
  assert.equal(r.timeline.bogus, undefined);
  assert.equal(r.timeline.tracks[0].clips[0].extra, undefined);
  assert.equal(r.timeline.tracks[0].clips[0].out, 3);
  const [, lt, cap] = r.timeline.overlays;
  assert.deepEqual([lt.size, lt.position, lt.start, lt.junk], [36, 'lower_left', 1.235, undefined]);
  assert.deepEqual([cap.size, cap.position], [32, 'bottom']);
});

const bad = (mutate, expected) => {
  const t = full();
  mutate(t);
  const r = check(t);
  assert.equal(r.ok, false, 'should fail: ' + expected);
  assert.equal(r.timeline, null);
  assert.ok(r.errors.some(e => e.includes(expected)), `expected "${expected}" in ${JSON.stringify(r.errors)}`);
};

test('reports each kind of structural error', () => {
  bad(t => { t.tracks[0].clips[1].out = 0; }, 'tracks[0].clips[1]: out must be greater than in');
  bad(t => { t.tracks[0].clips[0].in = -1; }, 'in must be between');
  bad(t => { t.tracks[0].clips[0].start = -1; }, 'start must be between');
  bad(t => { t.tracks[0].clips[0].out = 11; }, 'out exceeds the media duration');
  bad(t => { t.tracks[0].clips[1].out = 601; }, 'out must be at most 600 for images');
  bad(t => { t.tracks[0].clips[0].media_id = 'em_missing'; }, 'not found');
  bad(t => { t.tracks[0].clips[0].media_id = 'em_a'; }, 'audio item cannot go on a video track');
  bad(t => { t.tracks[2].clips[0].media_id = 'em_i'; }, 'image item cannot go on a audio track');
  bad(t => { t.tracks[0].clips[0].id = 'c2'; }, 'duplicate id "c2"');
  bad(t => { t.overlays[0].id = 'v1'; }, 'duplicate id "v1"');
  bad(t => { t.version = 2; }, 'version: must be 1');
  bad(t => { t.width = 1281; }, 'width: must be an even integer');
  bad(t => { t.height = 10; }, 'height: must be an even integer');
  bad(t => { t.fps = 61; }, 'fps: must be a number');
  bad(t => { t.captions = 'yes'; }, 'captions: must be true or false');
  bad(t => { t.tracks[0].kind = 'film'; }, 'kind must be one of');
  bad(t => { t.tracks[0].clips[0].volume = 'loud'; }, 'volume must be a number');
  bad(t => { t.tracks[0].clips[0].transition_in = { type: 'wipe', duration: 1 }; }, 'transition_in.type must be one of');
  bad(t => { t.tracks[0].clips[0].transition_in = { type: 'fade', duration: 0 }; }, 'transition_in.duration');
  bad(t => { t.overlays[0].type = 'sticker'; }, 'overlays[0]: type must be one of');
  bad(t => { t.overlays[0].end = 0; }, 'overlays[0]: end must be greater than start');
  bad(t => { t.overlays[0].position = 'left'; }, 'position must be one of');
  bad(t => { t.overlays[0].color = 'red'; }, 'color must look like');
  bad(t => { t.overlays[0].text = 'x'.repeat(501); }, 'text must be at most 500');
  bad(t => { t.tracks[4].clips[0].end = 1; }, 'end must be greater than start');
  bad(t => { t.tracks[4].clips[0].words = 'no'; }, 'words must be an array');
  bad(t => { t.tracks.push({ id: 'd2', kind: 'dialogue', clips: [] }); }, 'at most 1 dialogue track');
  bad(t => { for (let i = 0; i < 7; i++) t.tracks.push({ id: 'vx' + i, kind: 'video', clips: [] }); }, 'at most 8 video tracks');
  bad(t => { for (let i = 0; i < 7; i++) t.tracks.push({ id: 'ax' + i, kind: 'audio', clips: [] }); }, 'at most 8 audio tracks');
  bad(t => { t.tracks[0].clips[0].out = 5; t.tracks[0].clips[1].start = 1195; t.tracks[0].clips[1].out = 600; }, 'total length must be at most 1200');
  bad(t => {
    for (let i = 0; i < 500; i++) t.tracks[1].clips.push({ id: 'k' + i, media_id: 'em_v', start: 0, in: 0, out: 1 });
  }, 'at most 500 clips');
  assert.equal(validateTimeline(null).ok, false);
  assert.equal(validateTimeline({ version: 1 }).ok, false);
});

test('clipEnd and timelineDuration', () => {
  assert.equal(clipEnd({ start: 2, in: 1, out: 4.5 }), 5.5);
  assert.equal(clipEnd({ start: 2, end: 3 }), 3);
  assert.equal(timelineDuration(starterTimeline()), 0);
  const t = full();
  t.overlays[0].end = 20;
  assert.equal(timelineDuration(t), 20);
  t.tracks[4].clips[0].end = 25;
  assert.equal(timelineDuration(t), 25);
});

const clip = { id: 'cc', start: 10, in: 2, out: 5 };

test('mapWords clamps to the clip and shifts to timeline time', () => {
  const words = [
    { text: 'before', start: 0.5, end: 1.5 },
    { text: 'edge', start: 1.5, end: 2.5 },
    { text: 'inside', start: 3, end: 3.5 },
    { text: 'tail', start: 4.8, end: 5.6 },
    { text: 'after', start: 6, end: 7 },
  ];
  assert.deepEqual(mapWords(words, clip), [
    { text: 'edge', start: 10, end: 10.5 },
    { text: 'inside', start: 11, end: 11.5 },
    { text: 'tail', start: 12.8, end: 13 },
  ]);
});

const words = [
  ['Evan,', 2.1, 2.5], ['the', 2.6, 2.7], ['train', 2.7, 3.0], ['leaves.', 3.0, 3.4],
  ['Hurry', 3.6, 3.9], ['up', 3.9, 4.1], ['please', 5.5, 5.9], ['now', 6.0, 6.3],
].map(([text, start, end]) => ({ text, start, end }));

test('dialogueFromTranscript with segments', () => {
  const segments = [{ start: 2.1, end: 3.4, text: ' Evan, the train leaves. ' }, { start: 3.6, end: 6.3, text: 'Hurry up please now' }, { start: 8, end: 9, text: 'gone' }];
  const d = dialogueFromTranscript({ words, segments }, clip);
  assert.equal(d.length, 2);
  assert.equal(d[0].text, 'Evan, the train leaves.');
  assert.equal(d[0].source_clip, 'cc');
  assert.match(d[0].id, /^c_[0-9a-f]{8}$/);
  assert.deepEqual([d[0].start, d[0].end], [10.1, 11.4]);
  assert.equal(d[0].words.length, 4);
  // second segment crosses the clip end (5): kept words only, joined
  assert.equal(d[1].text, 'Hurry up');
  assert.deepEqual([d[1].start, d[1].end], [11.6, 12.1]);
});

test('dialogueFromTranscript without segments splits on punctuation and gaps', () => {
  const d = dialogueFromTranscript({ words }, clip);
  assert.deepEqual(d.map(x => x.text), ['Evan, the train leaves.', 'Hurry up']);
  const e = dialogueFromTranscript({ words }, { id: 'z', start: 0, in: 0, out: 100 });
  assert.deepEqual(e.map(x => x.text), ['Evan, the train leaves.', 'Hurry up', 'please now']);
  assert.deepEqual(dialogueFromTranscript({ words }, { id: 'z', start: 0, in: 50, out: 60 }), []);
});

test('mergeDialogue replaces only that source clip and creates the track', () => {
  const t = full();
  const mk = (id, start, source) => ({ id, start, end: start + 1, text: id, source_clip: source, words: [] });
  t.tracks[4].clips = [mk('old1', 5, 'c1'), mk('keep', 2, 'c2')];
  const m = mergeDialogue(t, 'c1', [mk('n2', 9, 'c1'), mk('n1', 0, 'c1')]);
  assert.deepEqual(m.tracks[4].clips.map(c => c.id), ['n1', 'keep', 'n2']);
  assert.equal(t.tracks[4].clips.length, 2, 'input not mutated');
  const noTrack = { ...starterTimeline(), tracks: [] };
  const m2 = mergeDialogue(noTrack, 'c1', [mk('x', 1, 'c1')]);
  assert.equal(m2.tracks.length, 1);
  assert.deepEqual([m2.tracks[0].id, m2.tracks[0].kind], ['d1', 'dialogue']);
});
