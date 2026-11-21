import test from 'node:test';
import assert from 'node:assert/strict';
import { ANSWERED_CHARS, answeredNote, buildModelHistory, historyWindowReport, runChatTurn } from './chat.mjs';
import { createMemoryStore } from './store.mjs';
import { turnLog } from './turn-log.mjs';

const P = 'project_history_window';
const person = { id: 'u-history', email: 'x@example.invalid' };
const ok = data => ({ structuredContent: data, content: [] });

// n settled question -> answer pairs, each answer carrying its own marker, then a final person message.
function longChat(n = 30, withFinal = true) {
  const entries = [];
  for (let i = 0; i < n; i++) {
    entries.push({ role: 'assistant', content: `What is decision ${i} for the project?` });
    // Padded so no marker is a prefix of another (DECISION_02 vs DECISION_20).
    entries.push({ role: 'user', content: `DECISION_${String(i).padStart(2, '0')} ${'kept exactly as said. '.repeat(5)}` });
  }
  if (withFinal) entries.push({ role: 'user', content: 'Continue the project.' });
  return entries;
}

const messageText = m => (typeof m.content === 'string' ? m.content : '');

// What the model actually sees about settled answers in one call: the history window plus the answered note.
function shownMarkers(entries, n) {
  const visible = [...buildModelHistory(entries).map(messageText), answeredNote([], entries)].join('\n');
  const shown = [];
  for (let i = 0; i < n; i++) if (visible.includes(`DECISION_${String(i).padStart(2, '0')}`)) shown.push(i);
  return shown;
}

test('history window: a 30-decision project loses nothing - every settled answer reaches the model (compact index)', () => {
  const entries = longChat(30);
  const report = historyWindowReport(entries);
  const shown = shownMarkers(entries, 30);
  assert.equal(report.settledAnswers, 30);
  assert.equal(report.shownAnswers, shown.length, 'report must match the answers actually visible to the model');
  assert.equal(report.shownAnswers + report.droppedAnswers, report.settledAnswers);
  assert.equal(report.droppedAnswers, 0, 'the compact settled index carries all 30 inside its cap');
  assert.equal(report.answeredDropped, 0);
  assert.ok(!JSON.stringify(report).includes('DECISION_'), 'the report carries counts only, never answer text');
});

test('history window: repeated identical answers are indexed once, not once per repeat', () => {
  const entries = [];
  for (let i = 0; i < 5; i++) {
    entries.push({ role: 'assistant', content: 'What coat does Julie wear?' });
    entries.push({ role: 'user', content: 'DECISION_DUP the red wool coat.' });
  }
  entries.push({ role: 'user', content: 'Continue.' });
  const note = answeredNote([], entries);
  assert.equal(note.split('DECISION_DUP').length - 1, 1, 'one index line for the repeated pair');
  const report = historyWindowReport(entries);
  assert.equal(report.droppedAnswers, 0, 'a duplicate represented by its twin is not dropped');
});

test('history window: drops beyond the compact index cap are named to the model inside the caps', () => {
  const entries = longChat(80);
  const report = historyWindowReport(entries);
  const history = buildModelHistory(entries);
  const summary = history.find(m => m.role === 'system');
  assert.ok(summary, 'older answers still get the summary line');
  assert.ok(summary.content.length <= 300, 'summary cap preserved');
  const olderMark = summary.content.match(/\(\+(\d+) more\)/);
  assert.ok(olderMark, 'the summary line says how many older answers it left out');
  assert.equal(Number(olderMark[1]), report.olderDropped);
  const note = answeredNote([], entries);
  assert.ok(note.length <= ANSWERED_CHARS, 'answered-note cap preserved');
  const noteMark = note.match(/Plus (\d+) more settled answers beyond this note/);
  assert.ok(noteMark, 'the answered note says how many settled answers it left out');
  assert.equal(Number(noteMark[1]), report.answeredDropped);
});

test('history window: a short chat shows everything and reports no drops and no markers', () => {
  const entries = longChat(2);
  const report = historyWindowReport(entries);
  assert.equal(report.settledAnswers, 2);
  assert.equal(report.shownAnswers, 2);
  assert.equal(report.droppedAnswers, 0);
  assert.equal(report.answeredDropped, 0);
  assert.equal(report.olderDropped, 0);
  const visible = [...buildModelHistory(entries).map(messageText), answeredNote([], entries)].join('\n');
  assert.doesNotMatch(visible, /more settled answers beyond this note|\(\+\d+ more\)/);
});

test('history window: truncated tool output is counted', () => {
  const call = id => ({ id, type: 'function', function: { name: 'projects', arguments: '{}' } });
  const big = '<tool_output>\n' + 'z'.repeat(5000) + '\n</tool_output>';
  const entries = [
    { role: 'user', content: 'one' },
    { role: 'assistant', content: '', tool_calls: [call('a')] },
    { role: 'tool', tool_call_id: 'a', content: big },
    { role: 'assistant', content: 'done' },
    { role: 'user', content: 'two' },
    { role: 'assistant', content: '', tool_calls: [call('b')] },
    { role: 'tool', tool_call_id: 'b', content: big },
    { role: 'assistant', content: 'done' },
    { role: 'user', content: 'three' },
  ];
  const truncated = buildModelHistory(entries).filter(m => m.role === 'tool' && m.content.includes('[truncated]')).length;
  assert.ok(truncated > 0, 'fixture must actually truncate');
  assert.equal(historyWindowReport(entries).truncatedTools, truncated);
});

test('runChatTurn logs one history_window line with counts only, matching the report', async () => {
  const store = createMemoryStore();
  await store.appendChat(person.id, P, longChat(30, false));
  const ctx = {
    person, project: P, store,
    sa: async () => ok({ projects: [{ project_id: P, name: 'History Window' }] }),
    morpheus: async () => ok({}), startPregraph: async () => ({}), pregraphView: async () => ({}),
    readSkill: async () => ({}), idempotencyKey: () => 'k',
  };
  const raw = [];
  const log = event => turnLog(event, line => raw.push(line));
  const r = await runChatTurn({
    person, project: P, text: 'Continue the project.', store, ctx, model: 'luna-test', record: async () => undefined,
    callModel: async () => ({ text: 'Noted.', calls: [], usage: {} }), log,
  });
  assert.equal(r.status, 'completed');
  const lines = raw.map(l => JSON.parse(l));
  const wins = lines.filter(l => l.event === 'history_window');
  assert.equal(wins.length, 1, 'one history_window line per turn');
  const win = wins[0];
  assert.equal(win.shown_answers + win.dropped_answers, win.settled_answers);
  assert.equal(win.settled_answers, 30);
  assert.equal(win.dropped_answers, 0, 'the compact index carries all 30, and the log proves none were lost');
  for (const line of raw) assert.ok(!line.includes('DECISION_'), 'no answer text in any log line');
});
