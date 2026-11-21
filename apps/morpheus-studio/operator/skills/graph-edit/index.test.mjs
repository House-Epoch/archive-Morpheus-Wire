import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, rm } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { graphEdit } from './index.mjs';
import { createFileStore, createMemoryStore } from '../../store.mjs';

const P = 'project_test';

/** A small in-memory Story Atom: nodes and moments. Writes apply the forms the way the graph does; a refused retire comes back in `rejected`. */
function fakeGraph({ nodes = base().nodes, moments = base().moments, parents = base().parents, building = null, drop = false, refuse = {}, store = createMemoryStore() } = {}) {
  const N = structuredClone(nodes);
  const M = structuredClone(moments);
  const Pa = structuredClone(parents);
  const calls = [];
  const ctx = {
    project: P, calls, activeBuild: () => building, store, person: { id: 'u1' },
    async sa(name, args) {
      calls.push({ name, args });
      if (name === 'story_atom_find') {
        const q = String(args.query).toLowerCase();
        const hits = Object.values(N).filter(n => !n.retired && n.name.toLowerCase().includes(q));
        return { structuredContent: { nodes: hits.map(n => ({ node: n.node, kind: n.kind, name: n.name, version: n.version, time_points: n.time_point_ids.length })) } };
      }
      if (name === 'story_atom_node') {
        if (args.node in M) return { structuredContent: { project_id: P, time_points: [{ time_point: args.node, ...structuredClone(M[args.node]) }] } };
        const n = N[args.node];
        if (!n) return { isError: true, content: [{ type: 'text', text: 'That node was not found.' }] };
        return { structuredContent: { project_id: P,
          node: { node: n.node, kind: n.kind, name: n.name, version: n.version, retired: Boolean(n.retired), fields: structuredClone(n.fields), time_point_ids: [...n.time_point_ids] },
          semantic_relations: structuredClone(n.semantic_relations ?? []) } };
      }
      if (name === 'story_atom_graph') {
        return { structuredContent: { project_id: P,
          nodes: Object.values(N).filter(n => !n.retired).map(n => ({ id: n.node, kind: n.kind, name: n.name, version: n.version, fields: structuredClone(n.fields), time_points: [...n.time_point_ids] })),
          parents: structuredClone(Pa),
          semantic: Object.values(N).flatMap(n => (n.semantic_relations ?? []).map(r => ({ node: n.node, ...structuredClone(r) }))) } };
      }
      if (name === 'story_atom_change') {
        const rejected = [];
        calls[calls.length - 1].forms = structuredClone(args.forms);
        if (!drop) apply(args.forms, N, M, Pa, refuse, rejected);
        return { structuredContent: { written: [], rejected } };
      }
      throw new Error('unexpected ' + name);
    },
  };
  return { ctx, N, M, calls, writes: () => calls.filter(c => c.name === 'story_atom_change') };
}

function apply(forms, N, M, Pa, refuse, rejected) {
  for (const e of forms.time_point ?? []) {
    for (const k of ['cast', 'props', 'location']) if (k in e) M[e.time_point][k] = e[k];
  }
  for (const kind of ['characters', 'locations', 'props', 'state', 'wardrobe']) {
    for (const e of forms[kind] ?? []) {
      const n = N[e.node];
      if (refuse[e.node]) { rejected.push({ kind: 'invalid_form', node: e.node, message: refuse[e.node] }); continue; }
      if ('name' in e) n.name = e.name;
      if ('parent' in e) n.fields.parent = e.parent;
      if ('of_node' in e) n.fields.of_node = e.of_node;
      if ('worn_by' in e) n.fields.worn_by = [...e.worn_by];
      if ('owner' in e) n.fields.owner = e.owner;
      if ('born_from' in e) Pa[e.node] = [...e.born_from];
      if ('time_points' in e) n.time_point_ids = [...e.time_points];
      n.version += 1;
    }
  }
  for (const e of forms.characters ?? []) {
    if (!('notes' in e) || refuse[e.node]) continue;   // Story Atom appends a notes line, skipping an exact repeat
    const have = (N[e.node].fields.notes ?? '').split('\n').filter(Boolean);
    N[e.node].fields.notes = [...new Set([...have, e.notes])].join('\n');
  }
  for (const e of forms.semantic_relation ?? []) {
    const rel = (N[e.node].semantic_relations ??= []);
    const i = rel.findIndex(r => r.relation === e.relation && r.target === e.target);
    if (e.operation === 'remove') { if (i >= 0) rel.splice(i, 1); } else if (i < 0) rel.push({ relation: e.relation, target: e.target, time_points: e.time_points });
  }
  for (const e of forms.node_retire ?? []) {
    const n = N[e.node];
    if (refuse[e.node]) { rejected.push({ kind: 'invalid_form', node: e.node, message: refuse[e.node] }); continue; }
    if (e.expected_version !== n.version) { rejected.push({ kind: 'write_conflict', node: e.node, message: 'Node version changed; re-read before retiring.' }); continue; }
    n.retired = true;
  }
}

/** The graph: two characters with the same moments, a place, a prop with an owner slot, and a third character in another moment. */
function base() {
  const node = (node, kind, name, time_point_ids, fields = {}, version = 1) => ({ node, kind, name, version, fields, time_point_ids, retired: false, semantic_relations: [] });
  return {
    parents: {},
    nodes: {
      character_grant: node('character_grant', 'characters', 'Mr. Grant', ['time_point_0001', 'time_point_0002'], {}, 3),
      character_adult: node('character_adult', 'characters', 'as an adult business owner', ['time_point_0002']),
      character_julie: node('character_julie', 'characters', 'Julie', ['time_point_0001'], {}, 2),
      character_rosa: node('character_rosa', 'characters', 'Rosa', ['time_point_0003']),
      location_bath: node('location_bath', 'locations', 'Bathroom', ['time_point_0002']),
      location_house: node('location_house', 'locations', 'Julie House', ['time_point_0001']),
      location_shop: node('location_shop', 'locations', 'Shop', ['time_point_0003']),
      prop_key: node('prop_key', 'props', 'Brass key', ['time_point_0001']),
    },
    moments: {
      time_point_0001: { cast: ['character_grant', 'character_julie'], props: ['prop_key'], location: 'location_house' },
      time_point_0002: { cast: ['character_grant', 'character_adult'], props: [], location: 'location_bath' },
      time_point_0003: { cast: ['character_rosa'], props: [], location: 'location_shop' },
    },
  };
}

const input = (op, extra = {}) => ({ op, ...extra });
/** The person's yes, in a later message: the plan is made, the person writes again, then the confirm runs. */
async function yes(g, a) {
  await graphEdit({ ctx: g.ctx, ...a, confirm: false });
  await g.ctx.store.appendChat('u1', P, [{ role: 'user', content: 'yes' }]);
  return graphEdit({ ctx: g.ctx, ...a });
}

test('rename: the new name goes in the characters form, and the read shows it', async () => {
  const g = fakeGraph();
  const out = await graphEdit({ ctx: g.ctx, ...input('rename', { node: 'Julie', name: 'Juliet' }) });
  assert.deepEqual(g.writes()[0].forms, { characters: [{ node: 'character_julie', name: 'Juliet' }] });
  assert.deepEqual(out.done, ['It is now called Juliet.']);
  assert.equal(out.tell, 'It is now called Juliet.');
});

test('link refers_to between two characters: the source time points go in full', async () => {
  const g = fakeGraph();
  const out = await graphEdit({ ctx: g.ctx, ...input('link', { node: 'Mr. Grant', target: 'Julie', relation: 'refers_to' }) });
  assert.deepEqual(g.writes()[0].forms, { semantic_relation: [{ node: 'character_grant', operation: 'add', relation: 'refers_to', target: 'character_julie', time_points: ['time_point_0001', 'time_point_0002'] }] });
  assert.deepEqual(out.done, ['Mr. Grant is now linked to Julie.']);
});

test('link persona: a "persona of" note goes on both characters, with each other name', async () => {
  const g = fakeGraph();
  const out = await graphEdit({ ctx: g.ctx, ...input('link', { node: 'Mr. Grant', target: 'Julie', relation: 'persona' }) });
  assert.deepEqual(g.writes()[0].forms, { characters: [
    { node: 'character_grant', expected_version: 3, notes: 'persona of Julie (character_julie)' },
    { node: 'character_julie', expected_version: 2, notes: 'persona of Mr. Grant (character_grant)' },
  ] });
  assert.equal(g.N.character_grant.fields.notes, 'persona of Julie (character_julie)');
  assert.equal(g.N.character_julie.fields.notes, 'persona of Mr. Grant (character_grant)');
  assert.deepEqual(out.done, ['Mr. Grant and Julie are now personas of each other.']);
  assert.equal(g.N.character_grant.semantic_relations.length, 0);
});

test('link persona: the note is appended to existing notes, and the form carries only the new line', async () => {
  const g = fakeGraph();
  g.N.character_grant.fields.notes = 'age: 60';
  await graphEdit({ ctx: g.ctx, ...input('link', { node: 'Mr. Grant', target: 'Julie', relation: 'persona' }) });
  assert.deepEqual(g.writes()[0].forms.characters[0], { node: 'character_grant', expected_version: 3, notes: 'persona of Julie (character_julie)' });
  assert.equal(g.N.character_grant.fields.notes, 'age: 60\npersona of Julie (character_julie)');
});

test('link persona: already in both notes → nothing is written', async () => {
  const g = fakeGraph();
  g.N.character_grant.fields.notes = 'persona of Julie (character_julie)';
  g.N.character_julie.fields.notes = 'persona of Mr. Grant (character_grant)';
  const out = await graphEdit({ ctx: g.ctx, ...input('link', { node: 'Mr. Grant', target: 'Julie', relation: 'persona' }) });
  assert.equal(g.writes().length, 0);
  assert.deepEqual(out.done, ['Mr. Grant and Julie are already personas of each other.']);
});

test('link persona: only the missing side is written when one note is already there', async () => {
  const g = fakeGraph();
  g.N.character_julie.fields.notes = 'persona of Mr. Grant (character_grant)';
  await graphEdit({ ctx: g.ctx, ...input('link', { node: 'Mr. Grant', target: 'Julie', relation: 'persona' }) });
  assert.deepEqual(g.writes()[0].forms, { characters: [{ node: 'character_grant', expected_version: 3, notes: 'persona of Julie (character_julie)' }] });
});

test('link persona: a read-back that does not show the notes is not claimed', async () => {
  const g = fakeGraph({ drop: true });
  const out = await graphEdit({ ctx: g.ctx, ...input('link', { node: 'Mr. Grant', target: 'Julie', relation: 'persona' }) });
  assert.deepEqual(out.done, []);
  assert.deepEqual(out.not_done, ['Mr. Grant and Julie are not marked as personas yet.']);
  assert.doesNotMatch(out.tell, /now/);
});

test('link persona: a refused write is reported as not done', async () => {
  const g = fakeGraph({ refuse: { character_grant: 'refused' } });
  const out = await graphEdit({ ctx: g.ctx, ...input('link', { node: 'Mr. Grant', target: 'Julie', relation: 'persona' }) });
  assert.deepEqual(out.done, []);
  assert.equal(out.not_done.length, 1);
  assert.match(out.not_done[0], /not linked as personas/);
});

test('link persona: a place cannot be a persona', async () => {
  const g = fakeGraph();
  const out = await graphEdit({ ctx: g.ctx, ...input('link', { node: 'Bathroom', target: 'Julie', relation: 'persona' }) });
  assert.equal(g.writes().length, 0);
  assert.deepEqual(out.not_done, ["Bathroom and Julie can't be linked as personas."]);
});

test('unlink persona: not supported yet, and nothing is written', async () => {
  const g = fakeGraph();
  const out = await graphEdit({ ctx: g.ctx, ...input('unlink', { node: 'Mr. Grant', target: 'Julie', relation: 'persona' }) });
  assert.equal(g.writes().length, 0);
  assert.deepEqual(out.not_done, ['Removing a persona note from Mr. Grant is not supported yet.']);
});

test('unlink refers_to: the remove form carries the source time points, and the read shows it gone', async () => {
  const g = fakeGraph();
  g.N.character_grant.semantic_relations = [{ relation: 'refers_to', target: 'character_julie', time_points: ['time_point_0001'] }];
  const out = await graphEdit({ ctx: g.ctx, ...input('unlink', { node: 'Mr. Grant', target: 'Julie', relation: 'refers_to' }) });
  assert.deepEqual(g.writes()[0].forms, { semantic_relation: [{ node: 'character_grant', operation: 'remove', relation: 'refers_to', target: 'character_julie', time_points: ['time_point_0001', 'time_point_0002'] }] });
  assert.deepEqual(out.done, ['Mr. Grant is no longer linked to Julie.']);
});

test('link owner: the prop owner field gets the character id', async () => {
  const g = fakeGraph();
  const out = await graphEdit({ ctx: g.ctx, ...input('link', { node: 'Brass key', target: 'Julie', relation: 'owner' }) });
  assert.deepEqual(g.writes()[0].forms, { props: [{ node: 'prop_key', owner: 'character_julie' }] });
  assert.deepEqual(out.done, ['Julie now owns Brass key.']);
});

test('unlink owner: the field is cleared, and only when that character owns it', async () => {
  const g = fakeGraph();
  g.N.prop_key.fields.owner = 'character_julie';
  const out = await graphEdit({ ctx: g.ctx, ...input('unlink', { node: 'Brass key', target: 'Julie', relation: 'owner' }) });
  assert.deepEqual(g.writes()[0].forms, { props: [{ node: 'prop_key', owner: '' }] });
  assert.deepEqual(out.done, ['Brass key has no owner now.']);
  const other = await graphEdit({ ctx: fakeGraph().ctx, ...input('unlink', { node: 'Brass key', target: 'Julie', relation: 'owner' }) });
  assert.deepEqual(other.not_done, ['Julie does not own Brass key.']);
});

test('nest: a place goes inside a place by its parent field; a character says plainly it cannot be nested', async () => {
  const g = fakeGraph();
  const out = await graphEdit({ ctx: g.ctx, ...input('nest', { node: 'Bathroom', target: 'Julie House' }) });
  assert.deepEqual(g.writes()[0].forms, { locations: [{ node: 'location_bath', parent: 'location_house' }] });
  assert.deepEqual(out.done, ['Bathroom is now inside Julie House.']);
  const no = fakeGraph();
  const refused = await graphEdit({ ctx: no.ctx, ...input('nest', { node: 'Mr. Grant', target: 'Julie House' }) });
  assert.deepEqual(refused.not_done, ['Mr. Grant can\'t go under Julie House: a place goes inside a place, a state under what it changes, wardrobe under who wears it.']);
  assert.equal(no.writes().length, 0);
});

test('link present_at: the moment\'s cast list goes in full, and the character\'s own moments too', async () => {
  const g = fakeGraph();
  const out = await graphEdit({ ctx: g.ctx, ...input('link', { node: 'Rosa', relation: 'present_at', time_point: 'time_point_0002' }) });
  assert.deepEqual(g.writes()[0].forms, {
    time_point: [{ time_point: 'time_point_0002', cast: ['character_grant', 'character_adult', 'character_rosa'] }],
    characters: [{ node: 'character_rosa', time_points: ['time_point_0003', 'time_point_0002'] }],
  });
  assert.deepEqual(out.done, ['Rosa is now in that part of the story.']);
});

test('unlink present_at: the cast list goes in full without the member', async () => {
  const g = fakeGraph();
  const out = await graphEdit({ ctx: g.ctx, ...input('unlink', { node: 'Mr. Grant', relation: 'present_at', time_point: 'time_point_0002' }) });
  assert.deepEqual(g.writes()[0].forms, {
    time_point: [{ time_point: 'time_point_0002', cast: ['character_adult'] }],
    characters: [{ node: 'character_grant', time_points: ['time_point_0001'] }],
  });
  assert.deepEqual(out.done, ['Mr. Grant is no longer in that part of the story.']);
});

test('move: a moment moves from one place to another; both nodes\' moment lists go in full', async () => {
  const g = fakeGraph();
  const out = await graphEdit({ ctx: g.ctx, ...input('move', { node: 'Bathroom', target: 'Julie House', time_point: 'time_point_0002' }) });
  assert.deepEqual(g.writes()[0].forms, {
    time_point: [{ time_point: 'time_point_0002', location: 'location_house' }],
    locations: [{ node: 'location_bath', time_points: [] }, { node: 'location_house', time_points: ['time_point_0001', 'time_point_0002'] }],
  });
  assert.deepEqual(out.done, ['That part of the story is now with Julie House, not Bathroom.']);
});

test('move between two characters: the cast and both moment lists are sent whole', async () => {
  const g = fakeGraph();
  await graphEdit({ ctx: g.ctx, ...input('move', { node: 'Mr. Grant', target: 'Julie', time_point: 'time_point_0002' }) });
  assert.deepEqual(g.writes()[0].forms, {
    time_point: [{ time_point: 'time_point_0002', cast: ['character_adult', 'character_julie'] }],
    characters: [{ node: 'character_grant', time_points: ['time_point_0001'] }, { node: 'character_julie', time_points: ['time_point_0001', 'time_point_0002'] }],
  });
});

test('no match: a question, and nothing written', async () => {
  const g = fakeGraph();
  const out = await graphEdit({ ctx: g.ctx, ...input('rename', { node: 'Nobody', name: 'X' }) });
  assert.deepEqual(out, { ask: 'I can\'t find Nobody in the story. Who do you mean?' });
  assert.equal(g.writes().length, 0);
});

test('two matches: a question with the choices, and nothing written', async () => {
  const nodes = base().nodes;
  nodes.location_grant_house = { node: 'location_grant_house', kind: 'locations', name: 'Grant House', version: 1, fields: {}, time_point_ids: [], retired: false, semantic_relations: [] };
  const g = fakeGraph({ nodes });
  const out = await graphEdit({ ctx: g.ctx, ...input('rename', { node: 'Grant', name: 'X' }) });
  assert.deepEqual(out, { ask: 'Which one do you mean: Mr. Grant or Grant House?', choices: ['Mr. Grant', 'Grant House'] });
  assert.equal(g.writes().length, 0);
});

test('retire without confirm: the plan and the question, nothing written', async () => {
  const g = fakeGraph();
  const out = await graphEdit({ ctx: g.ctx, ...input('retire', { node: 'as an adult business owner' }) });
  assert.equal(out.ask, 'Shall I do that?');
  assert.match(out.plan, /^I will retire as an adult business owner\./);
  assert.equal(g.writes().length, 0);
});

test('retire with confirm: the node_retire form carries the version read and its own moments', async () => {
  const g = fakeGraph();
  const out = await yes(g, input('retire', { node: 'as an adult business owner', confirm: true }));
  assert.deepEqual(g.writes()[0].forms, { node_retire: [{ node: 'character_adult', expected_version: 1, reason: 'retired at the person\'s request', time_points: ['time_point_0002'] }] });
  assert.deepEqual(out.done, ['as an adult business owner is retired. It no longer shows in the story.']);
  assert.equal(g.N.character_adult.retired, true);
});

test('retire refused by the graph: the plain reason, and the node is still there', async () => {
  const g = fakeGraph({ refuse: { character_adult: 'Incoming references remain: born_from:character_grant' } });
  const out = await yes(g, input('retire', { node: 'as an adult business owner', confirm: true }));
  assert.deepEqual(out.not_done, ['I couldn\'t retire as an adult business owner: other parts of the story still link to it.']);
  assert.equal(g.N.character_adult.retired, false);
  assert.deepEqual(out.done, []);
});

test('fold: the name decides the winner, whichever way it was asked; the plan first, nothing written', async () => {
  const g1 = fakeGraph();
  const a = await graphEdit({ ctx: g1.ctx, ...input('fold', { node: 'as an adult business owner', target: 'Mr. Grant' }) });
  const g2 = fakeGraph();
  const b = await graphEdit({ ctx: g2.ctx, ...input('fold', { node: 'Mr. Grant', target: 'as an adult business owner' }) });
  assert.equal(a.plan, 'as an adult business owner will be folded into Mr. Grant: its moments and links move to Mr. Grant, and as an adult business owner drops out of the story. This cannot be undone.');
  assert.equal(b.plan, a.plan);
  assert.equal(a.ask, 'Shall I do that?');
  assert.equal(g1.writes().length + g2.writes().length, 0);
});

test('fold with confirm: moments move to the winner in full, then the loser retires with the winner as replacement', async () => {
  const g = fakeGraph();
  const out = await yes(g, input('fold', { node: 'as an adult business owner', target: 'Mr. Grant', confirm: true }));
  const [moves, retire] = g.writes();
  assert.deepEqual(moves.forms, {
    time_point: [{ time_point: 'time_point_0002', cast: ['character_grant'] }],
    characters: [{ node: 'character_grant', time_points: ['time_point_0001', 'time_point_0002'] }],
  });
  assert.deepEqual(retire.forms, { node_retire: [{ node: 'character_adult', expected_version: 1, reason: 'folded into Mr. Grant', time_points: ['time_point_0002'], replacement: 'character_grant' }] });
  assert.deepEqual(out.done, ['The moments of as an adult business owner are now with Mr. Grant.', 'as an adult business owner is folded into Mr. Grant and no longer shows in the story.']);
  assert.equal(g.N.character_adult.retired, true);
});

test('fold: two names of the same kind (both proper, or both descriptive) ask which one stays', async () => {
  const proper = await graphEdit({ ctx: fakeGraph().ctx, ...input('fold', { node: 'Julie', target: 'Mr. Grant' }) });
  assert.deepEqual(proper, { ask: 'Which one stays: Julie or Mr. Grant?', choices: ['Julie', 'Mr. Grant'] });
  const nodes = base().nodes;
  nodes.character_vendor = { node: 'character_vendor', kind: 'characters', name: 'a vendor', version: 1, fields: {}, time_point_ids: [], retired: false, semantic_relations: [] };
  const desc = await graphEdit({ ctx: fakeGraph({ nodes }).ctx, ...input('fold', { node: 'as an adult business owner', target: 'a vendor' }) });
  assert.deepEqual(desc, { ask: 'Which one stays: as an adult business owner or a vendor?', choices: ['as an adult business owner', 'a vendor'] });
});

test('fold: a refusal at the retire step says what moved and what is still there', async () => {
  const g = fakeGraph({ refuse: { character_adult: 'Incoming references remain: node:character_x' } });
  const out = await yes(g, input('fold', { node: 'as an adult business owner', target: 'Mr. Grant', confirm: true }));
  assert.deepEqual(out.done, ['The moments of as an adult business owner are now with Mr. Grant.']);
  assert.deepEqual(out.not_done, ['as an adult business owner is still in the story: other parts of the story still link to it.']);
  assert.equal(g.N.character_adult.retired, false);
});

test('a read-back that does not show the change is not claimed', async () => {
  const g = fakeGraph({ drop: true });
  const out = await graphEdit({ ctx: g.ctx, ...input('rename', { node: 'Julie', name: 'Juliet' }) });
  assert.equal(g.writes().length, 1);
  assert.deepEqual(out.done, []);
  assert.deepEqual(out.not_done, ['The name did not change; it is still Julie.']);
  assert.doesNotMatch(out.tell, /now called/);
});

test('a build of this story running or awaiting approval: nothing is written', async () => {
  for (const status of ['running', 'awaiting_approval']) {
    const g = fakeGraph({ building: { project: P, status } });
    const out = await graphEdit({ ctx: g.ctx, ...input('rename', { node: 'Julie', name: 'Juliet' }) });
    assert.equal(out.tell, 'I\'ll make that change once the story is built.');
    assert.equal(g.writes().length, 0);
  }
});

test('a build of another project does not hold this one', async () => {
  const g = fakeGraph({ building: { project: 'project_other', status: 'running' } });
  const out = await graphEdit({ ctx: g.ctx, ...input('rename', { node: 'Julie', name: 'Juliet' }) });
  assert.equal(g.writes().length, 1);
  assert.deepEqual(out.done, ['It is now called Juliet.']);
});

test('a link between two kinds that cannot take it is refused plainly, with no write', async () => {
  const g = fakeGraph();
  const out = await graphEdit({ ctx: g.ctx, ...input('link', { node: 'Julie', target: 'Brass key', relation: 'refers_to' }) });
  assert.deepEqual(out.not_done, ['Julie and Brass key can\'t be linked that way.']);
  assert.equal(g.writes().length, 0);
});

test('bad input: an unknown op, a missing open project, a missing moment or relation are errors', async () => {
  const g = fakeGraph();
  await assert.rejects(() => graphEdit({ ctx: g.ctx, op: 'merge' }), /unknown_op/);
  await assert.rejects(() => graphEdit({ ctx: { ...g.ctx, project: null }, op: 'rename', node: 'Julie', name: 'X' }), /no_project/);
  await assert.rejects(() => graphEdit({ ctx: g.ctx, ...input('link', { node: 'Rosa', target: 'Julie', relation: 'present_at' }) }), /time_point_required/);
  await assert.rejects(() => graphEdit({ ctx: g.ctx, ...input('link', { node: 'Rosa', target: 'Julie' }) }), /relation_required/);
});

test('fold with outgoing facts: the loser\'s facts go to the winner (not to itself), leave the loser, then the loser retires', async () => {
  const g = fakeGraph();
  g.N.character_adult.semantic_relations = [
    { relation: 'refers_to', target: 'character_julie', time_points: ['time_point_0002'] },
    { relation: 'refers_to', target: 'character_grant', time_points: ['time_point_0002'] },
  ];
  const out = await yes(g, input('fold', { node: 'as an adult business owner', target: 'Mr. Grant', confirm: true }));
  const add = g.writes().find(w => w.forms.semantic_relation?.some(e => e.operation === 'add'));
  assert.deepEqual(add.forms, { semantic_relation: [{ node: 'character_grant', operation: 'add', relation: 'refers_to', target: 'character_julie', time_points: ['time_point_0002'] }] });
  const remove = g.writes().find(w => w.forms.semantic_relation?.some(e => e.operation === 'remove' && e.node === 'character_adult'));
  assert.deepEqual(remove.forms, { semantic_relation: [
    { node: 'character_adult', operation: 'remove', relation: 'refers_to', target: 'character_julie', time_points: ['time_point_0002'] },
    { node: 'character_adult', operation: 'remove', relation: 'refers_to', target: 'character_grant', time_points: ['time_point_0002'] },
  ] });
  assert.deepEqual(g.N.character_grant.semantic_relations, [{ relation: 'refers_to', target: 'character_julie', time_points: ['time_point_0002'] }]);
  assert.deepEqual(g.N.character_adult.semantic_relations, []);
  assert.equal(g.writes().at(-1).forms.node_retire[0].node, 'character_adult');
  assert.equal(g.N.character_adult.retired, true);
  assert.match(out.done.join(' '), /The links of as an adult business owner are now with Mr\. Grant\./);
});

test('fold with incoming facts: a fact another item holds on the loser is re-pointed to the winner, then the loser retires', async () => {
  const g = fakeGraph();
  g.N.character_julie.semantic_relations = [{ relation: 'refers_to', target: 'character_adult', time_points: ['time_point_0001'] }];
  const out = await yes(g, input('fold', { node: 'as an adult business owner', target: 'Mr. Grant', confirm: true }));
  const re = g.writes().find(w => w.forms.semantic_relation?.some(e => e.node === 'character_julie'));
  assert.deepEqual(re.forms.semantic_relation, [
    { node: 'character_julie', operation: 'remove', relation: 'refers_to', target: 'character_adult', time_points: ['time_point_0001'] },
    { node: 'character_julie', operation: 'add', relation: 'refers_to', target: 'character_grant', time_points: ['time_point_0001'] },
  ]);
  assert.deepEqual(g.N.character_julie.semantic_relations, [{ relation: 'refers_to', target: 'character_grant', time_points: ['time_point_0001'] }]);
  assert.equal(g.N.character_adult.retired, true);
  assert.match(out.done.join(' '), /Links to as an adult business owner now point at Mr\. Grant\./);
});

test('fold with a prop owned by the loser: the owner moves to the winner, then the loser retires', async () => {
  const g = fakeGraph();
  g.N.prop_key.fields.owner = 'character_adult';
  await yes(g, input('fold', { node: 'as an adult business owner', target: 'Mr. Grant', confirm: true }));
  const owner = g.writes().find(w => w.forms.props);
  assert.deepEqual(owner.forms, { props: [{ node: 'prop_key', owner: 'character_grant' }] });
  assert.equal(g.N.prop_key.fields.owner, 'character_grant');
  assert.equal(g.writes().at(-1).forms.node_retire[0].node, 'character_adult');
  assert.equal(g.N.character_adult.retired, true);
});

test('fold with a place whose parent is the loser: the parent moves to the winner, then the loser retires', async () => {
  const nodes = base().nodes;
  nodes.location_back = { node: 'location_back', kind: 'locations', name: 'a back room', version: 1, fields: {}, time_point_ids: ['time_point_0003'], retired: false, semantic_relations: [] };
  nodes.location_bath.fields.parent = 'location_back';
  const g = fakeGraph({ nodes });
  const out = await yes(g, input('fold', { node: 'a back room', target: 'Julie House', confirm: true }));
  const [, nest, retire] = g.writes();
  assert.deepEqual(nest.forms, { locations: [{ node: 'location_bath', parent: 'location_house' }] });
  assert.equal(g.N.location_bath.fields.parent, 'location_house');
  assert.deepEqual(retire.forms.node_retire[0], { node: 'location_back', expected_version: 1, reason: 'folded into Julie House', time_points: ['time_point_0003'], replacement: 'location_house' });
  assert.equal(g.N.location_back.retired, true);
  assert.equal(out.done.at(-1), 'a back room is folded into Julie House and no longer shows in the story.');
});

test('fold with a state of the loser: the state moves under the winner (of_node), then the loser retires', async () => {
  const nodes = base().nodes;
  nodes.state_soaked = { node: 'state_soaked', kind: 'state', name: 'soaked', version: 1, fields: { of_node: 'character_adult' }, time_point_ids: [], retired: false, semantic_relations: [] };
  const g = fakeGraph({ nodes });
  await yes(g, input('fold', { node: 'as an adult business owner', target: 'Mr. Grant', confirm: true }));
  assert.deepEqual(g.writes().find(w => w.forms.state).forms, { state: [{ node: 'state_soaked', of_node: 'character_grant' }] });
  assert.equal(g.N.character_adult.retired, true);
});

test('nest: a place never goes inside a place that is already inside it', async () => {
  const nodes = base().nodes;
  nodes.location_bath.fields.parent = 'location_house';
  const g = fakeGraph({ nodes });
  const out = await graphEdit({ ctx: g.ctx, ...input('nest', { node: 'Julie House', target: 'Bathroom' }) });
  assert.deepEqual(out.not_done, ['Julie House can\'t go inside Bathroom: Bathroom is already inside Julie House.']);
  assert.equal(g.writes().length, 0);
});

test('fold with a child whose born_from is the loser: the child\'s parents move to the winner, then the loser retires', async () => {
  const g = fakeGraph({ parents: { character_rosa: ['character_adult'] } });
  await yes(g, input('fold', { node: 'as an adult business owner', target: 'Mr. Grant', confirm: true }));
  const born = g.writes().find(w => w.forms.characters?.some(e => 'born_from' in e));
  assert.deepEqual(born.forms, { characters: [{ node: 'character_rosa', born_from: ['character_grant'] }] });
  assert.equal(g.N.character_adult.retired, true);
});

test('fold with a reference that cannot move: nothing is written, nothing retired, and the reply says what is left', async () => {
  const g = fakeGraph();
  g.N.character_rosa.fields.favourite = 'character_adult';
  const out = await yes(g, input('fold', { node: 'as an adult business owner', target: 'Mr. Grant', confirm: true }));
  assert.deepEqual(out.done, []);
  assert.deepEqual(out.not_done, [
    'Rosa still points at as an adult business owner.',
    'as an adult business owner is still in the story, so nothing was retired.',
    'To finish, move the rest to Mr. Grant first, then fold again.',
  ]);
  assert.equal(g.writes().length, 0);
  assert.equal(g.N.character_adult.retired, false);
});

test('fold where a move is refused partway: the retire is not sent, and the reply lists what did move', async () => {
  const g = fakeGraph();
  g.N.character_adult.semantic_relations = [{ relation: 'refers_to', target: 'character_julie', time_points: ['time_point_0002'] }];
  const realCall = g.ctx.sa;
  g.ctx.sa = async (name, args) => {
    if (name === 'story_atom_change' && args.forms.semantic_relation?.some(e => e.operation === 'add')) {
      g.calls.push({ name, args, forms: structuredClone(args.forms) });
      return { structuredContent: { written: [], rejected: [{ kind: 'invalid_form', message: 'refused' }] } };
    }
    return realCall(name, args);
  };
  const out = await yes(g, input('fold', { node: 'as an adult business owner', target: 'Mr. Grant', confirm: true }));
  assert.deepEqual(out.done, ['The moments of as an adult business owner are now with Mr. Grant.']);
  assert.deepEqual(out.not_done, [
    'Links from as an adult business owner could not move to Mr. Grant: the graph would not take that change.',
    'as an adult business owner is still in the story, so nothing was retired.',
    'To finish, move the rest to Mr. Grant first, then fold again.',
  ]);
  assert.equal(g.writes().some(w => w.forms.node_retire), false);
  assert.equal(g.N.character_adult.retired, false);
});

// Confirm is applied only against a plan: the same op and nodes, from an earlier message of the person's, within 30 minutes.
const refusal = /^Error: confirm_first: tell the person the plan and ask; apply only after their yes\.$/;
// A confirm with no plan of the person's to apply is answered with the plan (told and asked), never applied (loop 8).
const planNotApplied = async p => { const r = await p; assert.ok(r?.plan || r?.ask, 'a plan or a question, never an apply: ' + JSON.stringify(r)); };
const says = (g, text = 'yes') => g.ctx.store.appendChat('u1', P, [{ role: 'user', content: text }]);

test('confirm in the same message as the plan: refused, nothing written, the plan kept', async () => {
  const g = fakeGraph();
  await graphEdit({ ctx: g.ctx, ...input('retire', { node: 'as an adult business owner' }) });
  await planNotApplied(graphEdit({ ctx: g.ctx, ...input('retire', { node: 'as an adult business owner', confirm: true }) }));
  assert.equal(g.writes().length, 0);
  assert.equal(g.N.character_adult.retired, false);
  assert.ok(await g.ctx.store.readGraphPlan('u1', P));
});

test('confirm after a new person message: applies, and the plan is cleared', async () => {
  const g = fakeGraph();
  await graphEdit({ ctx: g.ctx, ...input('retire', { node: 'as an adult business owner' }) });
  await says(g);
  const out = await graphEdit({ ctx: g.ctx, ...input('retire', { node: 'as an adult business owner', confirm: true }) });
  assert.equal(g.N.character_adult.retired, true);
  assert.match(out.tell, /retired/);
  assert.equal(await g.ctx.store.readGraphPlan('u1', P), null);
  // the applied plan is gone: a confirm for another node, after a new message, has nothing to apply
  await says(g, 'yes again');
  await planNotApplied(graphEdit({ ctx: g.ctx, ...input('retire', { node: 'Rosa', confirm: true }) }));
  assert.equal(g.N.character_rosa.retired, false);
});

test('confirm for different nodes than the plan: refused, nothing written', async () => {
  const g = fakeGraph();
  await graphEdit({ ctx: g.ctx, ...input('retire', { node: 'as an adult business owner' }) });
  await says(g);
  await planNotApplied(graphEdit({ ctx: g.ctx, ...input('retire', { node: 'Rosa', confirm: true }) }));
  assert.equal(g.writes().length, 0);
  assert.equal(g.N.character_rosa.retired, false);
});

test('confirm for a different op than the plan: refused, nothing written', async () => {
  const g = fakeGraph();
  await graphEdit({ ctx: g.ctx, ...input('fold', { node: 'as an adult business owner', target: 'Mr. Grant' }) });
  await says(g);
  await planNotApplied(graphEdit({ ctx: g.ctx, ...input('retire', { node: 'as an adult business owner', confirm: true }) }));
  assert.equal(g.writes().length, 0);
});

test('no plan: confirm refused, nothing written', async () => {
  const g = fakeGraph();
  await says(g);
  await planNotApplied(graphEdit({ ctx: g.ctx, ...input('fold', { node: 'as an adult business owner', target: 'Mr. Grant', confirm: true }) }));
  assert.equal(g.writes().length, 0);
});

test('a plan older than 30 minutes is void: confirm refused, nothing written', async () => {
  const g = fakeGraph();
  await graphEdit({ ctx: g.ctx, ...input('retire', { node: 'as an adult business owner' }) });
  const plan = await g.ctx.store.readGraphPlan('u1', P);
  await g.ctx.store.writeGraphPlan('u1', P, { ...plan, at: Date.now() - 30 * 60 * 1000 - 1 });
  await says(g);
  await planNotApplied(graphEdit({ ctx: g.ctx, ...input('retire', { node: 'as an adult business owner', confirm: true }) }));
  assert.equal(g.writes().length, 0);
});

test('plan survives a store reload: the plan is read from disk by a new store, then applied', async () => {
  const dir = await mkdtemp(path.join(os.tmpdir(), 'graph-edit-plan-'));
  try {
    const g = fakeGraph({ store: createFileStore(dir) });
    await graphEdit({ ctx: g.ctx, ...input('retire', { node: 'as an adult business owner' }) });
    // a restart: a new store on the same folder, and the person writes again
    const reloaded = fakeGraph({ store: createFileStore(dir) });
    await says(reloaded);
    const out = await graphEdit({ ctx: reloaded.ctx, ...input('retire', { node: 'as an adult business owner', confirm: true }) });
    assert.equal(reloaded.N.character_adult.retired, true);
    assert.match(out.tell, /retired/);
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
});

// Two nodes share one name: the question says which is which by moment count, and the answer goes back to the same op.
const twoOwners = () => {
  const nodes = base().nodes;
  nodes.character_adult.time_point_ids = ['time_point_0002'];
  nodes.character_adult_b = { node: 'character_adult_b', kind: 'characters', name: 'as an adult business owner', version: 1, fields: {}, time_point_ids: ['time_point_0004', 'time_point_0005', 'time_point_0006'], retired: false, semantic_relations: [] };
  return nodes;
};

test('two same-named matches: the question says which is which by moments, and the options are kept for the answer', async () => {
  const g = fakeGraph({ nodes: twoOwners() });
  const out = await graphEdit({ ctx: g.ctx, ...input('rename', { node: 'as an adult business owner', name: 'Mr. Grant' }) });
  assert.deepEqual(out, { ask: 'Which one do you mean: the one in a single scene or the one in most of the story?', choices: ['the one in a single scene', 'the one in most of the story'] });
  assert.equal(g.writes().length, 0);
  const plan = await g.ctx.store.readGraphPlan('u1', P);
  assert.equal(plan.kind, 'choice');
  assert.deepEqual(plan.options.map(o => o.node), ['character_adult', 'character_adult_b']);
});

test('the person answers in words: the same op runs on the node they meant, and the read shows the rename', async () => {
  const g = fakeGraph({ nodes: twoOwners() });
  await graphEdit({ ctx: g.ctx, ...input('rename', { node: 'as an adult business owner', name: 'Mr. Grant' }) });
  await says(g, 'The one in most of the story.');
  const out = await graphEdit({ ctx: g.ctx, ...input('rename', { choice: 'The one in most of the story.' }) });
  assert.equal(g.N.character_adult_b.name, 'Mr. Grant');
  assert.equal(g.N.character_adult.name, 'as an adult business owner');
  assert.deepEqual(out, { done: ['It is now called Mr. Grant.'], not_done: [], tell: 'It is now called Mr. Grant.' });
  assert.equal(await g.ctx.store.readGraphPlan('u1', P), null);
});

test('the person answers with an option index: index 1 is the second choice, the one in most of the story', async () => {
  const g = fakeGraph({ nodes: twoOwners() });
  await graphEdit({ ctx: g.ctx, ...input('rename', { node: 'as an adult business owner', name: 'Mr. Grant' }) });
  await says(g, 'the small one');
  await graphEdit({ ctx: g.ctx, ...input('rename', { choice: 1 }) });
  assert.equal(g.N.character_adult_b.name, 'Mr. Grant');
  assert.equal(g.N.character_adult.name, 'as an adult business owner');
});

test('an answer that matches no option: the same question again with the same choices, and nothing written', async () => {
  const g = fakeGraph({ nodes: twoOwners() });
  await graphEdit({ ctx: g.ctx, ...input('rename', { node: 'as an adult business owner', name: 'Mr. Grant' }) });
  await says(g, 'Julie');
  const out = await graphEdit({ ctx: g.ctx, ...input('rename', { choice: 'Julie' }) });
  assert.deepEqual(out, { ask: 'Which one do you mean: the one in a single scene or the one in most of the story?', choices: ['the one in a single scene', 'the one in most of the story'] });
  assert.equal(g.writes().length, 0);
  assert.equal((await g.ctx.store.readGraphPlan('u1', P)).kind, 'choice');
});

test('an answer with no question on record: refused, nothing written', async () => {
  const g = fakeGraph({ nodes: twoOwners() });
  await says(g, 'The one in most of the story.');
  await assert.rejects(graphEdit({ ctx: g.ctx, ...input('rename', { choice: 'The one in most of the story.' }) }), /./); // a stray choice is dropped; a rename with no node still fails
  assert.equal(g.writes().length, 0);
});

test('fold: the person\'s own words name the one that stays, so the which-one question is not asked again', async () => {
  const { keeperSaid } = await import('./index.mjs');
  const ctxSaying = text => ({ person: { id: 'u1' }, store: { readChat: async () => [{ role: 'user', content: text }] } });
  const A = { name: 'Uncle Tom' }, B = { name: 'Tom' };
  assert.equal(await keeperSaid(ctxSaying('Keep Tom, fold Uncle Tom into him.'), 'p', A, B), B);
  assert.equal(await keeperSaid(ctxSaying('Fold Tom into Uncle Tom.'), 'p', A, B), A);
  assert.equal(await keeperSaid(ctxSaying('Uncle Tom stays.'), 'p', A, B), A);
  assert.equal(await keeperSaid(ctxSaying('They are the same man.'), 'p', A, B), null);
});

test('nest: a prop with the same name as the place never makes it ask which one', async () => {
  const b = base();
  b.nodes.prop_bath = { ...b.nodes.location_bath, node: 'prop_bath', kind: 'props', name: 'Bathroom', fields: {} };
  const g = fakeGraph({ nodes: b.nodes });
  const out = await graphEdit({ ctx: g.ctx, ...input('nest', { node: 'Bathroom', target: 'Julie House' }) });
  assert.equal(out.ask, undefined, 'only places are candidates for nest');
  assert.deepEqual(g.writes()[0].forms, { locations: [{ node: 'location_bath', parent: 'location_house' }] });
});

test('nest: a state goes under what it changes (of_node); wardrobe under the cast member who wears it (worn_by)', async () => {
  const b = base();
  b.nodes.state_x = { ...b.nodes.location_bath, node: 'state_x', kind: 'state', name: 'soaked coat', fields: { of_node: 'location_bath' } };
  b.nodes.wardrobe_coat = { ...b.nodes.location_bath, node: 'wardrobe_coat', kind: 'wardrobe', name: 'grey coat', fields: { worn_by: [] } };
  const g = fakeGraph({ nodes: b.nodes });
  const s = await graphEdit({ ctx: g.ctx, ...input('nest', { node: 'soaked coat', target: 'Mr. Grant' }) });
  assert.deepEqual(g.writes()[0].forms, { state: [{ node: 'state_x', of_node: 'character_grant' }] });
  assert.deepEqual(s.done, ['soaked coat is now a state of Mr. Grant.']);
  const w = await graphEdit({ ctx: g.ctx, ...input('nest', { node: 'grey coat', target: 'Mr. Grant' }) });
  assert.deepEqual(g.writes()[1].forms, { wardrobe: [{ node: 'wardrobe_coat', worn_by: ['character_grant'] }] });
  assert.deepEqual(w.done, ['grey coat is now worn by Mr. Grant.']);
});

test('nest: a person with the same name as the holding place never makes the holder ask which one', async () => {
  const b = base();
  b.nodes.character_house = { ...b.nodes.location_bath, node: 'character_house', kind: 'characters', name: 'Julie House', fields: {} };
  const g = fakeGraph({ nodes: b.nodes });
  const out = await graphEdit({ ctx: g.ctx, ...input('nest', { node: 'Bathroom', target: 'Julie House' }) });
  assert.equal(out.ask, undefined);
  assert.deepEqual(g.writes()[0].forms, { locations: [{ node: 'location_bath', parent: 'location_house' }] });
});

// alias / unalias: one person under several names (Nik 2026-10-30), a born_from edge from the alias to the canonical character.
/** The base graph plus a culture and an event node, which a character's born_from may also hold and which must never be dropped. */
function withLore(parents) {
  const b = base();
  b.nodes.culture_guild = { ...b.nodes.location_shop, node: 'culture_guild', kind: 'culture', name: 'The Guild', fields: {}, time_point_ids: [] };
  b.nodes.event_fire = { ...b.nodes.location_shop, node: 'event_fire', kind: 'events', name: 'The Fire', fields: {}, time_point_ids: [] };
  return fakeGraph({ nodes: b.nodes, parents });
}
const pinned = (op, node, target) => input(op, { node, ...(target ? { target } : {}), pins: { node, ...(target ? { target } : {}) } });

test('alias: the node comes from the target, and its culture and event parents stay', async () => {
  const g = withLore({ character_julie: ['culture_guild', 'event_fire'] });
  const out = await graphEdit({ ctx: g.ctx, ...pinned('alias', 'character_julie', 'character_rosa') });
  assert.deepEqual(g.writes().map(w => w.forms), [{ characters: [{ node: 'character_julie', expected_version: 2, born_from: ['culture_guild', 'event_fire', 'character_rosa'] }] }]);
  assert.deepEqual(out.done, ['Julie and Rosa are now one person.']);
  assert.deepEqual(out.names, { node: { id: 'character_julie', name: 'Julie' }, target: { id: 'character_rosa', name: 'Rosa' } });
  assert.equal(g.ctx.calls.filter(c => c.name === 'story_atom_graph').length, 2, 'read before the write and read back after it');
  assert.equal(await g.ctx.store.readGraphPlan('u1', P), null, 'no plan is stored: the press is the approval');
});

test('alias: a cycle is refused (the target already comes from the node), and nothing is written', async () => {
  const g = withLore({ character_rosa: ['event_fire', 'character_julie'] });
  const out = await graphEdit({ ctx: g.ctx, ...pinned('alias', 'character_julie', 'character_rosa') });
  assert.equal(g.writes().length, 0);
  assert.deepEqual(out.done, []);
  assert.deepEqual(out.not_done, ["Rosa already comes from Julie, so Julie can't also come from Rosa."]);
});

test('alias: a cycle through a middle name is refused too', async () => {
  const g = withLore({ character_rosa: ['character_adult'], character_adult: ['character_julie'] });
  const out = await graphEdit({ ctx: g.ctx, ...pinned('alias', 'character_julie', 'character_rosa') });
  assert.equal(g.writes().length, 0);
  assert.match(out.not_done[0], /Rosa already comes from Julie/);
});

test('alias: two names already one person (through a shared parent) are left as they are', async () => {
  const g = withLore({ character_julie: ['character_grant'], character_rosa: ['character_grant'] });
  const out = await graphEdit({ ctx: g.ctx, ...pinned('alias', 'character_julie', 'character_rosa') });
  assert.equal(g.writes().length, 0);
  assert.deepEqual(out.done, ['Julie and Rosa are already one person.']);
});

test('alias: a node that is already a name of someone joins the target through the top of its identity', async () => {
  const g = withLore({ character_julie: ['event_fire', 'character_grant'], character_grant: ['culture_guild'] });
  const out = await graphEdit({ ctx: g.ctx, ...pinned('alias', 'character_julie', 'character_rosa') });
  assert.deepEqual(g.writes().map(w => w.forms), [{ characters: [{ node: 'character_grant', expected_version: 3, born_from: ['culture_guild', 'character_rosa'] }] }]);
  assert.deepEqual(out.done, ['Julie and Rosa are now one person.']);
});

test('alias: not a character, or the same node, is refused with plain words and nothing is written', async () => {
  const g = withLore({});
  const place = await graphEdit({ ctx: g.ctx, ...pinned('alias', 'character_julie', 'location_bath') });
  assert.deepEqual(place.not_done, ['Only two characters can be marked as one person; Bathroom is not a character.']);
  const self = await graphEdit({ ctx: g.ctx, ...pinned('alias', 'character_julie', 'character_julie') });
  assert.deepEqual(self.not_done, ['Julie is already that person.']);
  assert.equal(g.writes().length, 0);
});

test('alias: a pinned node that is gone is an error, never another node picked by name', async () => {
  const g = withLore({});
  await assert.rejects(graphEdit({ ctx: g.ctx, ...pinned('alias', 'character_gone', 'character_rosa') }), /not found/);
  g.N.character_rosa.retired = true;
  await assert.rejects(graphEdit({ ctx: g.ctx, ...pinned('alias', 'character_julie', 'character_rosa') }), /node_not_found/);
  assert.equal(g.writes().length, 0);
});

test('alias: while the story is building nothing is written', async () => {
  const g = fakeGraph({ building: { project: P, status: 'running' } });
  const out = await graphEdit({ ctx: g.ctx, ...pinned('alias', 'character_julie', 'character_rosa') });
  assert.equal(out.held, true);
  assert.equal(g.writes().length, 0);
});

test('alias: a refused write says why in plain words', async () => {
  const g = fakeGraph({ refuse: { character_julie: 'write_conflict' } });
  const out = await graphEdit({ ctx: g.ctx, ...pinned('alias', 'character_julie', 'character_rosa') });
  assert.deepEqual(out.not_done, ['Julie and Rosa are not one person yet: the story changed while I was working.']);
});

test('unalias: both directions go (its own character parents, and it in other characters\' born_from); culture and events stay', async () => {
  const g = withLore({
    character_julie: ['culture_guild', 'character_grant'],
    character_rosa: ['event_fire', 'character_julie'],
    character_adult: ['character_julie', 'character_grant'],
  });
  const out = await graphEdit({ ctx: g.ctx, ...pinned('unalias', 'character_julie') });
  assert.deepEqual(g.writes().map(w => w.forms), [{ characters: [
    { node: 'character_julie', expected_version: 2, born_from: ['culture_guild'] },
    { node: 'character_adult', expected_version: 1, born_from: ['character_grant'] },
    { node: 'character_rosa', expected_version: 1, born_from: ['event_fire'] },
  ] }]);
  assert.deepEqual(out.done, ['Julie is its own person again.']);
  assert.deepEqual(out.names, { node: { id: 'character_julie', name: 'Julie' } });
  const after = (await g.ctx.sa('story_atom_graph', {})).structuredContent.parents;
  assert.deepEqual(after, { character_julie: ['culture_guild'], character_rosa: ['event_fire'], character_adult: ['character_grant'] });
});

test('unalias: a character with no other names is already its own person, and nothing is written', async () => {
  const g = withLore({ character_julie: ['culture_guild'] });
  const out = await graphEdit({ ctx: g.ctx, ...pinned('unalias', 'character_julie') });
  assert.equal(g.writes().length, 0);
  assert.deepEqual(out.done, ['Julie is already its own person.']);
});

test('place: moments with no location are set to a place, the place lists them, and the read confirms it', async () => {
  const moments = { ...base().moments, time_point_0008: { location: null, cast: [], props: [] }, time_point_0009: { location: null, cast: [], props: [] } };
  const g = fakeGraph({ moments });
  const out = await graphEdit({ ctx: g.ctx, ...input('place', { target: 'Julie House', time_points: ['time_point_0008', 'time_point_0009'] }) });
  assert.deepEqual(g.writes()[0].forms, {
    time_point: [{ time_point: 'time_point_0008', location: 'location_house' }, { time_point: 'time_point_0009', location: 'location_house' }],
    locations: [{ node: 'location_house', time_points: ['time_point_0001', 'time_point_0008', 'time_point_0009'] }],
  });
  assert.deepEqual(out.done, ['Those 2 parts of the story now happen in Julie House.']);
  assert.deepEqual(out.not_done, []);
});

test('place needs a time point', async () => {
  const g = fakeGraph();
  await assert.rejects(graphEdit({ ctx: g.ctx, ...input('place', { target: 'Julie House' }) }), /time_point_required/);
});
