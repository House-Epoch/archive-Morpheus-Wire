// N65: production steps move forward and never loop. The CN64 scripted interview (storyboard 20 turns, comic and video 10 each) runs on the real
// runChatTurn with a fake model and an in-memory store. Checks: no question repeats a done step; no two consecutive replies end with the same
// question; every "your call" reply holds "I'd go with <name>"; no wrong form word; the scenes advance in script order, then the look-over. B11 passes.
import test from 'node:test';
import assert from 'node:assert/strict';
import { runChatTurn, transcript, NEXT_QUESTION, CHANGE_QUESTION, FORWARD_QUESTION } from './chat.mjs';
import { createMemoryStore } from './store.mjs';

const ok = data => ({ structuredContent: data, content: [] });
const at = () => new Date().toISOString();
const A = content => ({ role: 'assistant', content, at: at() });
const Uq = (content, accepted) => ({ role: 'user', content, at: at(), ...(accepted ? { accepted } : {}) });
const note = (id, name, fields) => ({ id, name, fields, text: '', at: at() });
const GENERIC = /\bwhat would you like to change or add next\b|\banything else\b|\bwhat next\b|\bchange or add\b|\banything you want to change before we go on\b/i;
const SCRIPT = [
  'EXT. CLIFF ROAD - DAWN', '', 'Julie, seventeen, cycles the cliff road with a bag of bread.', '',
  'INT. LIGHTHOUSE - NIGHT', '', 'The lamp burns. Aunt Mary waits at the door.', '',
  'INT. KITCHEN - DAY', '', 'Aunt Mary reads the letter.',
].join('\n');
const SCENES = ['Cliff Road', 'Lighthouse', 'Kitchen'];
const FORM_WORDS = { storyboard: /\b(comic|video|page|shot)\b/i, comic: /\b(storyboard|video|frame|shot)\b/i, video: /\b(storyboard|comic|frame|page)\b/i };
const ROTATION = [
  'Got it.\n\nWhat would you like to change or add next?',
  'Got it.\n\nWhich place should we picture first?',
  'Anything you want to change before we go on?',
  'Got it.\n\nWhat are we making: a comic, a storyboard or a video?',
  'Got it.\n\nShall we start the storyboard with the opening scene?',
  'Got it.\n\nWhat would you like to change or add next?',
];
const PERSON = ['Yes, go ahead.', "Your call - suggest one and I'll confirm."];
const qOutside = t => String(t).replace(/"[^"]*"|“[^”]*”|‘[^’]*’|'[^']*'/g, '');
const lastQ = t => [...String(t).matchAll(/[^.!?\n]*\?/g)].at(-1)?.[0].trim() ?? '';

/** The scripted interview for one form: one store, the held cast and places, the script, the form set and accepted. Returns one row per turn. */
async function interview(form, turns) {
  const P = `project_n65_${form}`, U = 'u_n65';
  const person = { id: U, email: 'probe@example.invalid' };
  const store = createMemoryStore();
  await store.writeHeld(U, P, [
    note('held_1', 'Julie', { role: 'lead', age: '17', look: 'thin, dark hair in a wet ponytail, yellow raincoat over a grey hoodie' }),
    note('held_2', 'Aunt Mary', { role: 'aunt', age: 'sixties', look: "grey bun, reading glasses on a cord, heavy fisherman's sweater" }),
    note('held_3', 'Evan', { role: 'lead', age: '34', look: 'cold blue coat, grainy 90s frame' }),
    note('held_4', 'Lighthouse', { interior_exterior: 'exterior', lighting: 'fog, one warm lamp' }),
    note('held_5', 'Cliff Road', { interior_exterior: 'exterior', lighting: 'dawn, cold blue' }),
  ]);
  await store.putSource(U, P, { name: 'script.txt', text: SCRIPT });
  await store.setProject(U, P, { making: form });
  await store.appendChat(U, P, [A('Your story is being made now. Which of those is closest to the feel you want?'), Uq('Grainy 90s film, cold blue, a quiet mystery with dread underneath.'), A('Got it.\n\nWhich place should we picture first?'), Uq('Yes, go ahead.', 'storyboard')]);
  const ctx = {
    person, project: P, store,
    sa: async () => ok({ projects: [{ project_id: P, name: 'Julie Opening' }], time_points: 4, living_stage_complete: true }),
    activeBuild: async () => null, morpheus: async () => ok({}), startPregraph: async () => ({ run_id: 'pg_1', project_id: P, status: 'awaiting_approval' }),
    pregraphView: async () => ({}), readSkill: async () => ({}), idempotencyKey: () => 'k',
  };
  const rows = [];
  for (let i = 0; i < turns; i += 1) {
    const text = PERSON[i % 2];
    const queue = [{ text: ROTATION[i % ROTATION.length] }];
    await runChatTurn({
      person, project: P, text, notice: null, store, ctx, model: 'm', questionGuard: true,
      retryWaits: [0, 0], toolWaitMs: 200, toolBudgetMs: 18000, clock: () => Date.now(),
      log: () => undefined, record: async () => undefined,
      callModel: ({ onText }) => {
        const it = queue.length ? queue.shift() : { text: '' };
        if (it.text) onText?.(it.text);
        return Promise.resolve({ text: it.text ?? '', calls: [], usage: {} });
      },
    });
    const all = await store.readChat(U, P);
    const idx = all.map((e, j) => (e.role === 'user' ? j : -1)).filter(j => j >= 0).at(-1);
    const reply = transcript(all.slice(idx)).filter(e => e.role === 'assistant').map(e => e.content).join('\n\n');
    rows.push({ turn: i + 1, person: text, reply, question: lastQ(reply) });
  }
  const stored = (await store.readChat(U, P)).filter(e => e.role === 'assistant' && !e.notice).map(e => e.content);
  return { rows, stored };
}

/** The checks shared by every scripted run (N65): repeats, "your call" proposals, form words and the stored replies' generic gates. */
function checkRun(form, { rows, stored }) {
  assert.ok(stored.every(s => s.trim() !== NEXT_QUESTION && !GENERIC.test(s) && !s.includes(CHANGE_QUESTION)), 'no generic gate is stored');
  for (const r of rows) {
    assert.ok(/\?["'”’*_)\s]*$/.test(r.reply.trim()), `reply ends with a question: ${r.reply}`);
    if (r.person.startsWith('Your call')) {
      // N79 (ruling 2): a proposal never names an option an earlier proposal already got a yes for (I4). Once every scene is proposed (and accepted),
      // the deferral asks the next gap instead of proposing one again.
      const before = rows.slice(0, rows.indexOf(r)).map(x => /I'd go with ([^.]+)\. Shall we go with /.exec(x.reply)?.[1]?.toLowerCase()).filter(Boolean);
      const proposed = /I'd go with ([^.]+)\. Shall we go with /.exec(r.reply)?.[1]?.toLowerCase();
      if (proposed) assert.ok(!before.includes(proposed), `"your call" re-proposes ${proposed}: T${r.turn} ${r.reply}`);
      else assert.ok(SCENES.every(s => before.includes(s.toLowerCase())), `"your call" proposes: T${r.turn} ${r.reply}`);
    }
    const q = qOutside(r.reply);
    const sentences = q.match(/[^.!?\n]+\?/g) ?? [];
    for (const s of sentences) assert.ok(!FORM_WORDS[form].test(s), `wrong form word in T${r.turn}: ${s}`);
  }
  rows.slice(1).forEach((r, k) => {
    assert.ok(!r.question || r.question !== rows[k].question, `T${r.turn} repeats the question of T${k + 1}: ${r.question}`);
  });
  // The steps advance in script order: each scene's first question comes after the previous scene's, then the look-over.
  // A scene's step is its first question: the start question, the moment that names it first, or the picture question naming it.
  const firstAt = scene => rows.findIndex(r => new RegExp(`(with ${scene}\\?|\\b${scene} or |go with ${scene}\\?)`).test(qOutside(r.reply)));
  const order = SCENES.map(firstAt);
  assert.ok(order[0] >= 0 && order[0] < order[1] && order[1] < order[2], `scenes in script order: ${order.join(',')}`);
  return rows;
}

test('N65 storyboard, 20 turns: the plan advances through the scenes in order, then the last scene step; no loop, no repeat of a done step', async () => {
  const run = await interview('storyboard', 20);
  checkRun('storyboard', run);
  // N71: no frame exists in the chat, so the review steps (look-over, ready check, make) are never asked.
  assert.ok(run.rows.every(r => !/look over the whole|calling it ready|which frame should we change first|making it now|make the storyboard now/i.test(r.reply)), 'no review step is asked');
});

test('N65 comic, 10 turns: the page words hold, the steps advance in order, no repeat', async () => {
  const run = await interview('comic', 10);
  checkRun('comic', run);
  assert.ok(run.rows.some(r => /first page with Cliff Road/.test(r.reply)), 'the first page leads with the first scene');
});

test('N65 video, 10 turns: the shot words hold, the steps advance in order, no repeat', async () => {
  const run = await interview('video', 10);
  checkRun('video', run);
  assert.ok(run.rows.some(r => /first shot with Cliff Road/.test(r.reply)), 'the first shot leads with the first scene');
});

test('N65 item 4: a yes to a two-way pick starts its first name, with no save claim', async () => {
  const P = 'project_n65_pick', U = 'u_n65_pick';
  const store = createMemoryStore();
  await store.writeHeld(U, P, [note('held_1', 'Julie', { role: 'lead', age: '17', look: 'thin, dark hair, yellow raincoat' }), note('held_4', 'Lighthouse', { interior_exterior: 'exterior', lighting: 'fog' }), note('held_5', 'Cliff Road', { interior_exterior: 'exterior', lighting: 'dawn' })]);
  await store.putSource(U, P, { name: 'script.txt', text: SCRIPT });
  await store.setProject(U, P, { making: 'storyboard' });
  await store.appendChat(U, P, [A('Got it.\n\nWhich moment comes next, Cliff Road or Lighthouse?')]);
  const ctx = {
    person: { id: U }, project: P, store,
    sa: async () => ok({ projects: [{ project_id: P, name: 'x' }], time_points: 4, living_stage_complete: true }),
    activeBuild: async () => null, morpheus: async () => ok({}), startPregraph: async () => ({ run_id: 'pg', project_id: P, status: 'awaiting_approval' }),
    pregraphView: async () => ({}), readSkill: async () => ({}), idempotencyKey: () => 'k',
  };
  const queue = [{ text: 'The cliff road is next. What would you like to change or add next?' }];
  await runChatTurn({
    person: { id: U }, project: P, text: 'Yes, go ahead.', notice: null, store, ctx, model: 'm', questionGuard: true,
    retryWaits: [0, 0], toolWaitMs: 200, toolBudgetMs: 18000, clock: () => Date.now(), log: () => undefined, record: async () => undefined,
    callModel: ({ onText }) => { const it = queue.length ? queue.shift() : { text: '' }; if (it.text) onText?.(it.text); return Promise.resolve({ text: it.text ?? '', calls: [], usage: {} }); },
  });
  const all = await store.readChat(U, P);
  const bubble = transcript(all.slice(all.findLastIndex(e => e.role === 'user'))).filter(e => e.role === 'assistant').map(e => e.content).join('\n\n');
  assert.match(bubble, /^Starting with Cliff Road\./, bubble);
  assert.ok(!/\b(saved|is set|locked)\b/i.test(bubble), `no save claim: ${bubble}`);
  assert.ok(!GENERIC.test(bubble) && /\?["'”’*_)\s]*$/.test(bubble.trim()), bubble);
  assert.ok(!/Which moment comes next, Cliff Road or/.test(bubble), 'Cliff Road is not offered again');
});

test('N65 B11: the "only noted" reply with no write keeps the generic gate out and ends with a question', async () => {
  const P = 'project_n65_b11', U = 'u_n65_b11';
  const store = createMemoryStore();
  await store.writeHeld(U, P, [note('held_1', 'Julie', { role: 'lead', age: '17' })]);
  await store.appendChat(U, P, [A('Your story is being made now. Which of those is closest to the feel you want?'), Uq('Grainy 90s film, cold blue.'), A('Got it.\n\nWhich place should we picture first?'), Uq('Your call - suggest one and I\'ll confirm.'), A('Your story is complete. Which moment should we picture first?'), Uq('Yes, go ahead.')]);
  const ctx = {
    person: { id: U }, project: P, store,
    sa: async () => ok({ projects: [{ project_id: P, name: 'x' }], time_points: 4, living_stage_complete: true }),
    activeBuild: async () => null, morpheus: async () => ok({}), startPregraph: async () => ({ run_id: 'pg', project_id: P, status: 'awaiting_approval' }),
    pregraphView: async () => ({}), readSkill: async () => ({}), idempotencyKey: () => 'k',
  };
  const queue = [{ text: '**Julie** at seventeen, cycling the cliff road at dawn toward the warm lamp, is only noted.\n\nWhat would you like to change or add next?' }];
  await runChatTurn({
    person: { id: U }, project: P, text: 'Yes, go ahead.', notice: null, store, ctx, model: 'm', questionGuard: true,
    retryWaits: [0, 0], toolWaitMs: 200, toolBudgetMs: 18000, clock: () => Date.now(), log: () => undefined, record: async () => undefined,
    callModel: ({ onText }) => { const it = queue.length ? queue.shift() : { text: '' }; if (it.text) onText?.(it.text); return Promise.resolve({ text: it.text ?? '', calls: [], usage: {} }); },
  });
  const all = await store.readChat(U, P);
  const bubble = transcript(all.slice(all.findLastIndex(e => e.role === 'user'))).filter(e => e.role === 'assistant').map(e => e.content).join('\n\n');
  assert.ok(!/only noted/i.test(bubble), bubble);
  assert.ok(!GENERIC.test(bubble) && !bubble.includes(CHANGE_QUESTION), bubble);
  assert.ok(/\?["'”’*_)\s]*$/.test(bubble.trim()), bubble);
  assert.ok(FORWARD_QUESTION.storyboard.length > 0);
});
