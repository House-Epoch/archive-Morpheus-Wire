import test from 'node:test';
import assert from 'node:assert/strict';
import { fillRest } from './fill-rest.mjs';

const P = 'project_orchid_gambit';
const NODES = [
  { id: 'character_mei', name: 'Mei', kind: 'characters' },
  { id: 'character_madame_chou', name: 'Madame Chou', kind: 'characters' },
  { id: 'character_chou', name: 'Chou', kind: 'characters' },
  { id: 'location_lu_xian_pavilion', name: 'LU XIAN PAVILION', kind: 'locations', fields: {} },
  { id: 'location_grand_hall', name: 'Grand Hall', kind: 'locations', fields: { parent: 'location_lu_xian_pavilion' } },
  { id: 'location_quay', name: 'QUAY', kind: 'locations', fields: {} },
];
const ctx = {
  async sa(name, args) {
    if (name === 'story_atom_find') return { structuredContent: { nodes: NODES.filter(n => n.kind === args.kind) } };
    if (name === 'story_atom_node') {
      const n = NODES.find(x => x.id === args.node);
      return { structuredContent: { node: n, media: n.id === 'character_mei' ? [{ role: 'icon', media_id: 'media_' + '1'.repeat(32) }] : [] } };
    }
    if (name === 'story_atom_graph') return { structuredContent: { nodes: NODES, parents: { character_chou: ['character_madame_chou'] } } };
    throw new Error('unexpected ' + name);
  },
};
function fakes(fail = []) {
  const calls = [], chat = [];
  const runTool = async (_ctx, name, raw) => {
    const args = JSON.parse(raw);
    calls.push([name, args]);
    if (name === 'media') return { ok: true, data: { linked: true } };
    if (name === 'wave') return { ok: true, data: { wave_id: 'wave_' + '0'.repeat(32), estimate: 12 } };
    return fail.includes(args.node) ? { ok: true, data: { tell: 'could not draw' } } : { ok: true, data: { explore: [{ id: 'ex_' + '0'.repeat(12), label: args.node }] } };
  };
  const store = { appendChat: async (_u, _p, entries) => { chat.push(...entries); } };
  return { calls, chat, runTool, store };
}

test('fillRest draws every missing parent cast member and place, then asks for the references wave', async () => {
  const f = fakes();
  const out = await fillRest({ ctx, store: f.store, user: 'u1', project: P, runTool: f.runTool });
  // Mei has her picture, Chou folds into Madame Chou, the Grand Hall sits inside the pavilion: none of them is drawn.
  assert.deepEqual(f.calls.filter(c => c[0] === 'fill_fields').map(c => c[1].node), ['character_madame_chou', 'location_lu_xian_pavilion', 'location_quay']);
  // A new free picture each time (fresh), never an edit of an earlier card (explore_id), which would be paid.
  assert.ok(f.calls.every(c => c[0] !== 'fill_fields' || (c[1].action === 'explore' && c[1].fresh === true && !c[1].explore_id)), 'free new pictures only');
  // fill_fields refuses a project_id (its schema takes the project from the context).
  assert.ok(f.calls.every(c => c[0] !== 'fill_fields' || !('project_id' in c[1])));
  assert.deepEqual(f.calls.at(-1), ['wave', { action: 'request_approval', wave: 'references', project_id: P }]);
  assert.deepEqual(out.made.map(m => m.name), ['Madame Chou', 'LU XIAN PAVILION', 'QUAY']);
  assert.equal(out.remaining, 0);
  assert.deepEqual(out.wave, { ok: true });
  // Auto-approved: each picture is linked on its node (role icon), then the list is posted and the references card asked for.
  assert.deepEqual(f.calls.filter(c => c[0] === 'media').map(c => [c[1].name, c[1].role, c[1].explore_id]), [['Madame Chou', 'icon', 'ex_' + '0'.repeat(12)], ['LU XIAN PAVILION', 'icon', 'ex_' + '0'.repeat(12)], ['QUAY', 'icon', 'ex_' + '0'.repeat(12)]]);
  // Pictures go to the graph, not the chat: the chat gets one list and the references card only.
  assert.deepEqual(f.chat.filter(e => e.role === 'tool').map(e => e.name), ['wave']);
  assert.equal(f.chat.filter(e => e.role === 'assistant').length, 2);
  assert.ok(f.chat.some(e => e.role === 'assistant' && /Saved 3 pictures to the story: Madame Chou, LU XIAN PAVILION, QUAY\./.test(e.content)));
});

test('fillRest says which picture could not be made and still finishes the rest', async () => {
  const f = fakes(['location_quay']);
  const out = await fillRest({ ctx, store: f.store, user: 'u1', project: P, runTool: f.runTool });
  assert.deepEqual(out.made.map(m => m.ok), [true, true, false]);
  assert.ok(f.chat.some(e => e.role === 'assistant' && /Not made: QUAY\./.test(e.content)));
});

test('fillRest draws every picture at once, and locks an unlocked style only once', async () => {
  let inFlight = 0, most = 0, locked = false, locks = 0;
  const chat = [];
  const runTool = async (_ctx, name, raw) => {
    const args = JSON.parse(raw);
    if (name === 'cover') { locks += 1; locked = true; return { ok: true, data: { linked: true } }; }
    if (name === 'wave') return { ok: true, data: {} };
    if (name === 'media') return { ok: true, data: { linked: true } };
    inFlight += 1; most = Math.max(most, inFlight);
    await new Promise(r => setTimeout(r, 5));
    inFlight -= 1;
    return locked ? { ok: true, data: { explore: [{ id: 'ex_' + args.node }] } } : { ok: true, data: { ready: false } };
  };
  const store = { appendChat: async (_u, _p, rows) => { chat.push(...rows); } };
  const out = await fillRest({ ctx, store, user: 'u1', project: P, runTool });
  assert.ok(most > 1, 'pictures run together, not one by one');
  assert.equal(locks, 1, 'the style is locked once');
  assert.deepEqual(out.made.map(m => m.ok), out.made.map(() => true));
});
