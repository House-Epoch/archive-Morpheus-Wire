import { test } from 'node:test';
import assert from 'node:assert/strict';
import { approveOnCard, findCard, rejectStamp } from './card-decision.mjs';
import { needPersonApproval } from './tool-helpers.mjs';
import { TOOLS, validateArgs } from './tools.mjs';
import { transcript } from './chat.mjs';

const STYLE = ['ex_000000000001', 'ex_000000000002', 'ex_000000000003', 'ex_000000000004', 'ex_000000000005', 'ex_000000000006'];
// The look card shows ONE picture; an older chat may still hold six sketches, of which the first is the card.
const LOOK = [STYLE[0]];
const MEI = 'ex_00000000000a';
const card = (id, structured) => [
  { role: 'assistant', content: '', tool_calls: [{ id, type: 'function', function: { name: 'fill_fields', arguments: '{}' } }] },
  { role: 'tool', tool_call_id: id, name: 'fill_fields', ok: true, content: '', structured },
];
const chatWithCards = () => [
  { role: 'user', content: 'Show me looks.' },
  ...card('c1', { type: 'style', node_name: 'the story look', explore: STYLE.map(id => ({ id, label: 'x' })) }),
  ...card('c2', { type: 'cast', node_name: 'Mei', explore: [{ id: MEI, label: 'Portrait' }] }),
];
function fakeStore(entries = chatWithCards()) {
  return { entries, readChat: async () => entries, appendChat: async (_u, _p, rows) => { entries.push(...rows); } };
}
const okTool = calls => async (ctx, name, json) => { calls.push({ ctx, name, args: JSON.parse(json) }); return { ok: true, data: { linked: true } }; };

test('findCard: the card whose shown sketches match the press, in order; none otherwise', () => {
  const entries = chatWithCards();
  assert.deepEqual(findCard(entries, LOOK), { kind: 'style', name: 'the story look', ids: LOOK });
  assert.deepEqual(findCard(entries, [MEI]), { kind: 'single', name: 'Mei', ids: [MEI], cast: true });
  assert.equal(findCard(entries, STYLE), null);
  assert.equal(findCard(entries, ['ex_00000000000f']), null);
});

test('approve: the style card is saved as the look (cover style_ref with the one picture), as the person, with no chat turn', async () => {
  const store = fakeStore(), calls = [];
  const out = await approveOnCard({ ctx: { project: 'p' }, store, user: 'u', project: 'p', body: { explore_ids: LOOK }, runTool: okTool(calls) });
  assert.equal(out.decision, 'approve');
  assert.equal(calls.length, 1);
  assert.equal(calls[0].name, 'cover');
  assert.deepEqual(calls[0].args, { action: 'style_ref', explore_id: LOOK[0], explore_ids: LOOK });
  assert.equal(calls[0].ctx.personApproved, true);
  const [said, reply, row] = store.entries.slice(-3);
  assert.equal(said.role, 'user');
  assert.deepEqual({ card: said.card_decision.card, decision: said.card_decision.decision }, { card: LOOK.join(','), decision: 'approve' });
  assert.equal(reply.tool_calls[0].id, row.tool_call_id);
  assert.equal(row.ok, true);
  // A second press answers the first one and writes nothing again.
  const again = await approveOnCard({ ctx: {}, store, user: 'u', project: 'p', body: { explore_ids: LOOK }, runTool: okTool(calls) });
  assert.equal(again.already, true);
  assert.equal(calls.length, 1);
});

test('approve: a cast card is linked as that character\'s icon', async () => {
  const store = fakeStore(), calls = [];
  await approveOnCard({ ctx: {}, store, user: 'u', project: 'p', body: { explore_ids: [MEI] }, runTool: okTool(calls) });
  assert.deepEqual(calls[0].args, { action: 'link', name: 'Mei', explore_id: MEI, role: 'icon', project_id: 'p' });
  assert.match(store.entries.at(-2).content, /Mei's picture is saved/);
});

test('approve: a failed write stamps nothing; an unknown card or bad ids are refused', async () => {
  const store = fakeStore();
  const before = store.entries.length;
  const failing = async () => ({ ok: false, data: { error: 'explore_upload_failed' } });
  await assert.rejects(approveOnCard({ ctx: {}, store, user: 'u', project: 'p', body: { explore_ids: [MEI] }, runTool: failing }), e => e.status === 502);
  assert.equal(store.entries.length, before);
  await assert.rejects(approveOnCard({ ctx: {}, store, user: 'u', project: 'p', body: { explore_ids: ['ex_00000000000f'] }, runTool: failing }), e => e.status === 404);
  await assert.rejects(approveOnCard({ ctx: {}, store, user: 'u', project: 'p', body: { explore_ids: ['nope'] }, runTool: failing }), e => e.status === 400);
});

test('rejectStamp: a Not this answer carries the card\'s stamp; a decided card refuses it; no press, no stamp', async () => {
  const store = fakeStore();
  assert.equal(rejectStamp(store.entries, undefined), null);
  const stamp = rejectStamp(store.entries, { explore_ids: [MEI] });
  assert.deepEqual({ card: stamp.card, decision: stamp.decision, name: stamp.name }, { card: MEI, decision: 'reject', name: 'Mei' });
  await approveOnCard({ ctx: {}, store, user: 'u', project: 'p', body: { explore_ids: [MEI] }, runTool: okTool([]) });
  assert.throws(() => rejectStamp(store.entries, { explore_ids: [MEI] }), e => e.status === 409);
});

test('needPersonApproval: a turn the Studio started on its own never approves; the person\'s turn or press does', () => {
  assert.throws(() => needPersonApproval({ noticeTurn: true }), /needs_person_approval/);
  assert.doesNotThrow(() => needPersonApproval({ noticeTurn: true, personApproved: true }));
  assert.doesNotThrow(() => needPersonApproval({ noticeTurn: false }));
  assert.doesNotThrow(() => needPersonApproval({}));
});

test('transcript: a press shows as the person\'s message with its stamp, so the card keeps it after a reload', async () => {
  const store = fakeStore();
  await approveOnCard({ ctx: {}, store, user: 'u', project: 'p', body: { explore_ids: LOOK }, runTool: okTool([]) });
  const said = transcript(store.entries).filter(m => m.role === 'user').at(-1);
  assert.equal(said.content, 'Yes to the style reference.');
  assert.deepEqual(said.decision, { card: LOOK.join(','), decision: 'approve' });
});

test('approve: the arguments sent pass the real tool schemas (live 2026-10-30: cover refused project_id)', async () => {
  for (const ids of [LOOK, [MEI]]) {
    const calls = [];
    await approveOnCard({ ctx: {}, store: fakeStore(), user: 'u', project: 'p', body: { explore_ids: ids }, runTool: okTool(calls) });
    const tool = TOOLS.find(t => t.name === calls[0].name);
    assert.deepEqual(validateArgs(tool.params, calls[0].args), { ok: true, errors: [] }, calls[0].name);
  }
});

test('rejectStamp: "Make this change" on a character card is paid (one Higgsfield edit); never on the look, never without the press', () => {
  const entries = chatWithCards();
  assert.equal(rejectStamp(entries, { explore_ids: [MEI], paid: true }).paid, true);
  assert.equal(rejectStamp(entries, { explore_ids: [MEI] }).paid, undefined);
  assert.equal(rejectStamp(entries, { explore_ids: LOOK, paid: true }).paid, undefined, 'the look is not a cast edit');
});
