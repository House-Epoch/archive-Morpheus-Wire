import { test } from 'node:test';
import assert from 'node:assert/strict';
import { pictureOnNode, dropOf } from './node-picture.mjs';
import { TOOLS, runTool, validateArgs } from './tools.mjs';
import { transcript } from './chat.mjs';

const P = 'project_orchid_rebuild';
const MEDIA = 'media_' + 'b'.repeat(32);
const ATT = 'att_' + '0123456789abcdef';
const ok = data => ({ structuredContent: data, content: [{ type: 'text', text: JSON.stringify(data) }] });
const NODES = {
  character_mei: { id: 'character_mei', kind: 'characters', name: 'Mei', fields: { age: '34' } },
  character_lily: { id: 'character_lily', kind: 'characters', name: 'Lily', fields: { age: '15' } },
  location_bakery: { id: 'location_bakery', kind: 'locations', name: 'The Bakery', fields: {} },
  prop_locket: { id: 'prop_locket', kind: 'props', name: 'Silver Locket', fields: {} },
  time_point_0003: { id: 'time_point_0003', kind: 'time_points', name: 'Scene 3', fields: {} },
};

// The person's chat tools as the route hands them over: Story Atom reads the node, Morpheus Wire takes the link.
function world({ verdict = 'CLEAN', file = { name: 'mei.png', type: 'image/png', size: 2048, kind: 'image', media_id: MEDIA } } = {}) {
  const calls = [], entries = [];
  const ctx = {
    person: { id: 'u1' }, project: P, store: null, idempotencyKey: () => 'studio_fixed',
    async sa(name, args) { if (name === 'story_atom_node') return NODES[args.node] ? ok({ node: NODES[args.node], media: [] }) : ok(null); return ok({}); },
    async morpheus(native, args) { calls.push([native, args]); return ok({ linked: true }); },
    describePicture: async () => verdict,
  };
  const store = { entries, appendChat: async (_u, _p, rows) => { entries.push(...rows); } };
  const files = { getAttachment: async (_u, _p, id) => (id === ATT && file ? { ...file, bytes: Buffer.from('x') } : null) };
  const tool = [];
  const run = async (c, name, json) => { tool.push({ ctx: c, name, args: JSON.parse(json) }); return runTool(c, name, json); };
  return { ctx, store, files, calls, tool, drop: node => pictureOnNode({ ctx, store, files, user: 'u1', project: P, body: { node, attachment_id: ATT }, runTool: run }) };
}
const links = calls => calls.filter(([native]) => native === 'link_node_media').map(([, a]) => a);

test('drop: the args the route hands media link pass that tool\'s real schema', async () => {
  const w = world();
  await w.drop('location_bakery');
  const media = TOOLS.find(t => t.name === 'media');
  assert.deepEqual(validateArgs(media.params, w.tool[0].args), { ok: true, errors: [] });
  assert.deepEqual(w.tool[0].args, { action: 'link', node: 'location_bakery', media_id: MEDIA, role: 'icon', project_id: P });
  assert.equal(w.tool[0].ctx.personApproved, true);
});

for (const [node, kind, name] of [['character_mei', 'cast', 'Mei'], ['location_bakery', 'location', 'The Bakery'], ['prop_locket', 'prop', 'Silver Locket']]) {
  test(`drop on a ${kind}: the picture becomes ${name}'s icon in Morpheus Wire, and the conversation records it`, async () => {
    const w = world();
    const out = await w.drop(node);
    assert.deepEqual({ saved: out.saved, node: out.node, kind: out.kind, name: out.name, media_id: out.media_id }, { saved: true, node, kind, name, media_id: MEDIA });
    const [link] = links(w.calls);
    assert.deepEqual({ node: link.node, role: link.role, media_id: link.media_id, project_id: link.project_id }, { node, role: 'icon', media_id: MEDIA, project_id: P });
    const [said, reply, row] = w.store.entries;
    assert.equal(said.role, 'user');
    assert.equal(said.content, `Use this picture for ${name}.`);
    assert.deepEqual({ node: said.picture_drop.node, kind: said.picture_drop.kind, attachment: said.picture_drop.attachment }, { node, kind, attachment: ATT });
    assert.deepEqual(said.files, [{ id: ATT, name: 'mei.png', type: 'image/png', size: 2048, kind: 'image', media_id: MEDIA }]);
    assert.equal(reply.tool_calls[0].id, row.tool_call_id);
    assert.equal(reply.tool_calls[0].function.name, 'media');
    assert.equal(row.ok, true);
    // After a reload the chat shows the person's message with the picture they dropped.
    const shown = transcript(w.store.entries).find(m => m.role === 'user');
    assert.equal(shown.files[0].id, ATT);
  });
}

test('drop on a minor: the safety check runs, a suggestive picture is refused, nothing is linked or recorded', async () => {
  const w = world({ verdict: 'SUGGESTIVE: plunging neckline' });
  await assert.rejects(w.drop('character_lily'), e => e.status === 422 && e.message === 'picture_refused' && /under eighteen/.test(e.detail));
  assert.equal(links(w.calls).length, 0);
  assert.equal(w.store.entries.length, 0);
  // A clean one is linked, marked clean as Morpheus Wire requires for a minor's sheet.
  const clean = world();
  await clean.drop('character_lily');
  assert.deepEqual(links(clean.calls)[0].association_meta, { safety: 'clean' });
});

test('drop: refused for a node that is not a character, place or prop, or that is not in the story', async () => {
  const w = world();
  await assert.rejects(w.drop('time_point_0003'), e => e.status === 422 && e.message === 'node_kind');
  await assert.rejects(w.drop('character_nobody'), e => e.status === 404 && e.message === 'node_not_found');
  assert.equal(w.calls.length, 0);
  assert.equal(w.store.entries.length, 0);
});

test('drop: a file that is missing, not a picture, or never reached Morpheus Wire is refused before any write', async () => {
  await assert.rejects(world({ file: null }).drop('prop_locket'), e => e.status === 404 && e.message === 'attachment_not_found');
  await assert.rejects(world({ file: { name: 'a.pdf', type: 'application/pdf', size: 9, kind: 'pdf' } }).drop('prop_locket'), e => e.status === 415);
  const gif = world({ file: { name: 'a.gif', type: 'image/gif', size: 9, kind: 'image', media_error: 'media_type_unsupported' } });
  await assert.rejects(gif.drop('prop_locket'), e => e.status === 409 && e.detail === 'media_type_unsupported');
  assert.equal(gif.calls.length, 0);
});

test('drop: a failed link stamps nothing', async () => {
  const w = world();
  w.ctx.morpheus = async () => { throw new Error('mw_down'); };
  await assert.rejects(w.drop('prop_locket'), e => e.status === 502 && e.message === 'picture_link_failed');
  assert.equal(w.store.entries.length, 0);
});

test('dropOf: node ids and attachment ids are checked', () => {
  assert.deepEqual(dropOf({ node: 'prop_locket', attachment_id: ATT }), { node: 'prop_locket', attachment: ATT });
  for (const body of [{}, { node: 'Prop Locket', attachment_id: ATT }, { node: 'prop_locket', attachment_id: 'att_x' }, { node: 'p'.repeat(161), attachment_id: ATT }, null]) {
    assert.throws(() => dropOf(body), e => e.status === 400, JSON.stringify(body));
  }
});
