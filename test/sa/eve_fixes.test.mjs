// Regression tests for the 2026-11-02 review fixes, built from the exact live inputs that failed (InterKnotted Ep 1).
import test from 'node:test';
import assert from 'node:assert/strict';
import { buildStoryMap, absorbedLookQuotes, characterLookText } from '../../service/sa/story-map.mjs';
import { isRoleOrMentionLabel } from '../../service/sa/same-as.mjs';
import { createMemoryStore } from '../../service/sa/store/memory.mjs';
import { createUser, createProject } from '../../service/sa/projects.mjs';
import { readStoryMap, readNode } from '../../service/sa/reads.mjs';

const KIRYA_LINE = 'I told you the High Forest throws the best parties!';
const TEXT = 'staring down at the crowd.\nHer ears rose so sharply they nearly touched.\nKirya leaned into her shoulder, triumphant.\n'
  + `KIRYA:  “${KIRYA_LINE}”\nLYRA:  “Yeah!”\nLyra shouted over the music.\n`
  + 'LYRA:  “You got me!”\nShe launched herself down the stairs before Kirya could take the first step.';

function slices() {
  const a = TEXT.indexOf('KIRYA:'), b = TEXT.indexOf('LYRA:  “You');
  const span = (s, e) => ({ source_id: 'source_0001', char_start: s, char_end: e });
  return [
    { project_id: 'p', id: 'time_point_0007', order: 7, text: TEXT.slice(0, a).trim(), source_span: span(0, a - 1) },
    { project_id: 'p', id: 'time_point_0008', order: 8, text: TEXT.slice(a, b).trim(), source_span: span(a, b - 1) },
    { project_id: 'p', id: 'time_point_0009', order: 9, text: TEXT.slice(b).trim(), source_span: span(b, TEXT.length) },
  ];
}

test('two speaker cues in one time point both surface (Lyra "Yeah!" was dropped at time_point_0008)', () => {
  const map = buildStoryMap({ project_id: 'p', nodes: [], timePoints: slices(), edges: [], sources: [{ project_id: 'p', id: 'source_0001', text: TEXT }] });
  const tp8 = map.time_points.find(r => r.id === 'time_point_0008');
  assert.deepEqual(tp8.dialogue.map(d => [d.speaker, d.line]), [['KIRYA', KIRYA_LINE], ['LYRA', 'Yeah!']]);
  const tp9 = map.time_points.find(r => r.id === 'time_point_0009');
  assert.deepEqual(tp9.dialogue.map(d => [d.speaker, d.line]), [['LYRA', 'You got me!']]);
});

test('two speaker cues in one time point both surface even when the graph already has a dialogue node for the first', () => {
  const node = { id: 'dialogue_i_told_you', kind: 'dialogue', level: 6, name: KIRYA_LINE, fields: { line: KIRYA_LINE }, time_points: ['time_point_0008'] };
  const map = buildStoryMap({ project_id: 'p', nodes: [node], timePoints: slices(), edges: [], sources: [{ project_id: 'p', id: 'source_0001', text: TEXT }] });
  const lines = map.time_points.find(r => r.id === 'time_point_0008').dialogue.map(d => d.line);
  assert.ok(lines.includes(KIRYA_LINE));
  assert.ok(lines.includes('Yeah!'), 'second cue kept');
  assert.equal(lines.filter(l => l === KIRYA_LINE).length, 1, 'no duplicate of the node line');
});

test('absorbed-mention notes in the binding format are parsed (at time_point_N: "quote")', () => {
  const notes = [
    'absorbs mention "His" at time_point_0111: "His golden mane was longer"',
    'absorbs mention "he" at time_point_0069: "KIRYA: “The mane. The shoulders.”"',
    'legacy line kept',
  ].join('\n');
  assert.deepEqual(absorbedLookQuotes(notes), ['His golden mane was longer', 'KIRYA: “The mane. The shoulders.”']);
});

async function seeded() {
  const store = createMemoryStore();
  const u = await createUser(store, { name: 'eve' });
  const p = await createProject(store, { owner_id: u.id, name: 'Eve Fix' });
  const pid = p.id;
  await store.insert('sa_time_points', { project_id: pid, id: 'time_point_0001', order: 1, text: 'The figure turned. Commander Lyron Alsire filled the doorway.', cast: ['character_lyron'], dialogue: [], props: [], media: [] });
  for (let i = 2; i <= 9; i++) await store.insert('sa_time_points', { project_id: pid, id: `time_point_000${i}`, order: i, text: `Lyron waited ${i}.`, cast: ['character_lyron'], dialogue: [], props: [], media: [] });
  const notes = Array.from({ length: 8 }, (_, i) => `absorbs mention "he" at time_point_000${i + 1}: "He stood by the door number ${i + 1}"`).join('\n');
  await store.insert('sa_nodes', { project_id: pid, id: 'character_lyron', kind: 'characters', level: 4, name: 'Lyron', version: 1,
    fields: { appearance: 'seemed too large for the doorway', notes }, time_points: Array.from({ length: 9 }, (_, i) => `time_point_000${i + 1}`), media: [] });
  return { store, pid };
}

test('node read compresses absorbed mentions and never repeats the look', async () => {
  const { store, pid } = await seeded();
  const out = await readNode(store, pid, 'character_lyron');
  assert.equal(out.node.fields.absorbed_mentions_count, 8);
  assert.ok(!/^absorbs mention/m.test(out.node.fields.notes), 'raw mention lines compressed');
  const t = out.node.traits || '';
  assert.equal(t.split('seemed too large for the doorway').length - 1, 1, `look appears once: ${t}`);
});

test('story_map board_ids are real board ids, never null', async () => {
  const { store, pid } = await seeded();
  const map = await readStoryMap(store, pid);
  assert.ok(Array.isArray(map.board_ids));
  assert.ok(map.board_ids.length > 0, 'boards exist for a 9-point scene');
  assert.ok(map.board_ids.every(id => typeof id === 'string' && id.startsWith('board_')), JSON.stringify(map.board_ids));
});

test('absorbed quotes match look words whole, and are evidence only: they never make has_look true', () => {
  const notes = [
    'absorbs mention "He" at time_point_0134: "Welcome home, Commander. If you need anyone to show you what changed"',
    'absorbs mention "you" at time_point_0011: "KIRYA: \u201cYou say that about anywhere with\u201d"',
    'absorbs mention "His" at time_point_0111: "His golden mane was longer"',
  ].join('\n');
  assert.deepEqual(absorbedLookQuotes(notes), ['His golden mane was longer'], 'no "hat" inside "what"/"that"');
  const tps = [{ project_id: 'p', id: 'time_point_0001', order: 1, text: 'Lyron stood.', cast: ['character_lyron'], dialogue: [], props: [] }];
  const node = { id: 'character_lyron', kind: 'characters', level: 4, name: 'Lyron', fields: { notes }, time_points: ['time_point_0001'] };
  const map = buildStoryMap({ project_id: 'p', nodes: [node], timePoints: tps, edges: [], sources: [] });
  const r = map.cast_roster.find(c => c.id === 'character_lyron');
  assert.equal(r.has_look, false, 'evidence alone is not a look');
  assert.deepEqual(r.look_evidence, ['His golden mane was longer']);
});

test('readiness counts leads and extras apart: an extra with a look never counts toward lead coverage', () => {
  const tps = [1, 2, 3].map(i => ({ project_id: 'p', id: `time_point_000${i}`, order: i, text: 'Lyra crossed the bridge past the bridge worker.', cast: ['character_lyra', 'character_bridge_worker'], dialogue: [], props: [] }));
  const lyra = { id: 'character_lyra', kind: 'characters', level: 4, name: 'Lyra', fields: {}, time_points: tps.map(x => x.id) };
  const worker = { id: 'character_bridge_worker', kind: 'characters', level: 4, name: 'bridge worker', fields: { appearance: 'young, long-tailed' }, time_points: ['time_point_0002'] };
  const map = buildStoryMap({ project_id: 'p', nodes: [lyra, worker], timePoints: tps, edges: [], sources: [] });
  const r = map.indexes.readiness_report;
  assert.equal(r.characters.find(c => c.id === 'character_bridge_worker').is_extra, true, 'precondition: the role label is an extra');
  const sum = r.summary;
  assert.equal(sum.lead_cast_total, 1);
  assert.equal(sum.lead_cast_with_look, 0);
  assert.deepEqual(sum.lead_cast_missing_look, ['Lyra']);
  assert.equal(sum.extras_with_look, 1);
  assert.equal(sum.characters_with_look, undefined, 'the mixed count is gone');
  assert.equal(sum.ready_for_references, false);
});

test('look compile never doubles a noun the value already names (Julie: "medium skin skin")', () => {
  const look = characterLookText({ fields: { age: '33', skin: 'medium skin', hair_color: 'dark', eyes: 'brown eyes' } });
  assert.equal(look, '33; medium skin; dark hair; brown eyes');
  assert.ok(!/skin skin|eyes eyes|hair hair/i.test(look));
  assert.equal(characterLookText({ fields: { skin: 'varied skin tones', eyes: 'varied eye colors' } }), 'varied skin tones; varied eye colors');
});
test('role labels are extras, real names stay lead cast (Julie roster)', () => {
  for (const role of ['staff', 'VENDOR', 'ASSISTANT', 'SALESPERSON', 'teenager', 'Campaign Photographer', 'MALE MODEL', 'adult male model', 'an ATTENDANT'])
    assert.equal(isRoleOrMentionLabel(role), true, role);
  for (const name of ['Julie Hart', 'EVAN MERCER', 'Daniel', 'OFC. K. REED', 'Dr. Leena Shah', 'NORA'])
    assert.equal(isRoleOrMentionLabel(name), false, name);
});
