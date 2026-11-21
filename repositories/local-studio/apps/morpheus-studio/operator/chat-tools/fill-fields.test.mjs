import test from 'node:test';
import assert from 'node:assert/strict';
import { CAST_FRAMING, TOOLS, addClothing, castFraming, ageIn, agesOf, canon, checklistOf, clothingIn, currentPhrases, imageOf, normName, pickByName, present, setAge, swapClothing, withArticle, FILL_STEPS } from './fill-fields.mjs';


const P = 'project_julie_opening';
const LEAD = 'Correction from the person, this replaces what the story says: ';
const tool = TOOLS.find(t => t.name === 'fill_fields');

// A node as story_atom_node returns it (unwrapped by the sa helper from structuredContent).
const node = (kind, name, fields = {}, description = '', extra = {}) => ({ structuredContent: { node: { node: name.toLowerCase().replace(/\W+/g, '_'), kind, name, description, fields, ...extra } } });

// Fake ctx. sa('story_atom_node') returns `n` (or `after` once a note was sent, or `byId[node]` when given); sa('story_atom_find') returns `find`.
function fakeCtx({ n, after, byId = {}, find, running = true, explore, receipt = { status: 'applied' }, noteId = 'inbox_4' } = {}) {
  const calls = [];
  const state = { wrote: false };
  return {
    calls, project: P, person: { id: 'u1', email: 'x@example.invalid' },
    async sa(name, args) {
      calls.push(['sa', name, args]);
      if (name === 'story_atom_find') return find ?? { structuredContent: { nodes: [] } };
      if (args.node in byId) return byId[args.node];
      if (state.wrote && after) return after;
      return n;
    },
    async explore(options) {
      calls.push(['explore', options]);
      if (explore instanceof Error) throw explore;
      return explore ?? [{ id: 'explore_1', url: '/studio-api/explore/explore_1', prompt: options[0].prompt, label: options[0].label }];
    },
    graphNote: {
      async status(project) { calls.push(['status', project]); return { started: running, running, settled: !running }; },
      async start(project) { calls.push(['start', project]); return { started: true, running: true }; },
      async note(project, body) { calls.push(['note', project, body]); state.wrote = true; return noteId ? { id: noteId } : null; },
      async receipt(project, id) { calls.push(['receipt', project, id]); return receipt; },
    },
  };
}

// The Lena Voss node as the proof read it: the story already says early thirties and a black coat.
const LENA_APPEARANCE = 'Early thirties, sharp jaw, dark hair pinned up and coming loose, silver ear cuff, black driver’s coat with a torn yellow lining; thin scar on her chin.';
const lena = (extra = {}) => node('characters', 'Lena Voss', { appearance: LENA_APPEARANCE, ...extra });
// The vendor as the proof read it (run 2): the name is "a vendor".
const VENDOR_APPEARANCE = 'In their fifties, with cropped hair, sharp eyes, and steam on their cheeks; has a gold tooth.';
const vendor = (extra = {}) => node('characters', 'a vendor', { appearance: VENDOR_APPEARANCE, ...extra });
// The Lena story before any age is written (no age words in the appearance).
const lenaNoAge = (extra = {}) => node('characters', 'Lena Voss', { appearance: 'sharp jaw, silver ear cuff, black driver’s coat with a torn yellow lining', ...extra });

test('check on a cast node: finds the missing fields and the tell names them in plain words', async () => {
  const ctx = fakeCtx({ n: node('characters', 'Julie', { appearance: 'short dark hair and a quick smile' }) });
  const out = await tool.handler(ctx, { action: 'check', node: 'Julie' });
  assert.equal(out.type, 'cast');
  assert.equal(out.node_name, 'Julie');
  assert.deepEqual(out.missing, ['age', 'wardrobe', 'marks']);
  assert.deepEqual(out.present, ['appearance']);
  assert.equal(out.tell, 'Julie still needs: age, outfit and any marks. Let\'s pick them.');
  assert.equal(out.steps, FILL_STEPS);
  assert.equal(ctx.calls[0][1], 'story_atom_node');
  assert.equal(ctx.calls[0][2].node, 'Julie');
});

test('age: digits and word forms in the appearance text count as present', async () => {
  const yes = ['in her mid-30s, short dark hair', '34 years old, tall', 'age 34, freckles', 'in her 30s', 'early thirties, sharp jaw',
    'a man in his fifties', 'late twenties', 'mid forties', 'in her teens', 'in her thirty-something', 'eighties, frail', 'seventies'];
  for (const appearance of yes) assert.equal(present('cast', 'age', { fields: { appearance } }), true, appearance);
  for (const appearance of ['short dark hair', 'a quick smile', 'tall and thin']) assert.equal(present('cast', 'age', { fields: { appearance } }), false, appearance);
  assert.equal(present('cast', 'age', { fields: { age: '34' } }), true);
  assert.equal(ageIn('She is early thirties.'), 'early thirties');
});

test('wardrobe: a named clothing item in the appearance or description counts as present', async () => {
  const yes = [
    { fields: { appearance: 'black driver’s coat with a torn yellow lining' } },
    { fields: { appearance: 'worn black tee, dark trousers' } },
    { fields: { appearance: 'in a faded raincoat' } },
    { fields: { appearance: 'short hair' }, description: 'Wears a grey uniform on shift' },
  ];
  for (const n of yes) assert.equal(present('cast', 'wardrobe', n), true, JSON.stringify(n));
  assert.equal(present('cast', 'wardrobe', { fields: { appearance: 'short dark hair and a quick smile' } }), false);
  assert.equal(present('cast', 'wardrobe', { fields: { wardrobe: 'a green raincoat' } }), true);
  assert.equal(present('cast', 'wardrobe', { fields: {}, children: ['wardrobe_green_coat', 'character_her'] }), true);
  assert.equal(present('cast', 'wardrobe', { fields: {}, children: ['character_her'] }), false);
});

test('clothingIn returns the phrase with its colour and drops leading articles', () => {
  assert.equal(clothingIn('silver ear cuff, black driver’s coat with a torn yellow lining'), 'black driver’s coat');
  assert.equal(clothingIn('she wears a faded green raincoat'), 'faded green raincoat');
  assert.equal(clothingIn('worn black tee, dark trousers'), 'black tee');
  assert.equal(clothingIn('short dark hair'), null);
});

test('currentPhrases: the age and outfit the story already states', () => {
  assert.deepEqual(currentPhrases({ fields: { appearance: LENA_APPEARANCE } }), { age: 'Early thirties', wardrobe: 'black driver’s coat' });
  assert.deepEqual(currentPhrases({ fields: { appearance: 'short hair', wardrobe: 'a red dress' } }), { wardrobe: 'a red dress' });
  assert.deepEqual(currentPhrases({ fields: {} }), {});
});

test('the appearance edits: swap the clothing clause, add an outfit, set or add an age', () => {
  assert.equal(swapClothing(LENA_APPEARANCE, 'dark green driver\'s coat worn open').text,
    'Early thirties, sharp jaw, dark hair pinned up and coming loose, silver ear cuff, a dark green driver\'s coat worn open; thin scar on her chin.');
  assert.equal(swapClothing('short hair', 'a red dress'), null);
  assert.equal(addClothing(VENDOR_APPEARANCE, 'grey apron over a dark work shirt'),
    'In their fifties, with cropped hair, sharp eyes, and steam on their cheeks, wearing a grey apron over a dark work shirt; has a gold tooth.');
  assert.equal(addClothing('', 'a red dress'), 'Wearing a red dress.');
  assert.equal(setAge('In their fifties, sharp eyes', 'early 30s'), 'In their early 30s, sharp eyes');
  assert.equal(setAge('sharp eyes', 'early 30s'), 'aged early 30s, sharp eyes');
});

test('check: all present gives the ready tell and names what the story already has', async () => {
  const ctx = fakeCtx({ n: lena({ marks: ['thin scar on her chin'] }) });
  const out = await tool.handler(ctx, { action: 'check', node: 'Lena Voss' });
  assert.deepEqual(out.missing, []);
  assert.deepEqual(out.found, { age: 'Early thirties', wardrobe: 'black driver’s coat' });
  assert.equal(out.tell, 'Lena Voss has everything the picture needs. The story already has Early thirties and black driver’s coat. Say if you want any changed.');
});

test('check finds the missing fields per type: location and prop', async () => {
  const loc = await tool.handler(fakeCtx({ n: node('locations', 'Julie\'s House', {}, '') }), { action: 'check', node: 'Julie\'s House' });
  assert.equal(loc.type, 'location');
  assert.deepEqual(loc.missing, ['description', 'lighting', 'interior_exterior']);
  assert.equal(loc.tell, 'Julie\'s House still needs: what it looks like, the lighting and inside or outside. Let\'s pick them.');

  const lit = await tool.handler(fakeCtx({ n: node('locations', 'Kitchen', { appearance: 'A dim kitchen, inside the flat' }) }), { action: 'check', node: 'Kitchen' });
  assert.deepEqual(lit.missing, []);

  const prop = await tool.handler(fakeCtx({ n: node('props', 'Satchel', { material: 'leather' }, 'A worn satchel') }), { action: 'check', node: 'Satchel' });
  assert.equal(prop.type, 'prop');
  assert.deepEqual(prop.missing, ['details']);
  assert.deepEqual(prop.present, ['description', 'material']);
});

test('check on a node that is not a character, place or prop: nothing to fill', async () => {
  const out = await tool.handler(fakeCtx({ n: node('time_points', 'Morning', {}) }), { action: 'check', node: 'Morning' });
  assert.equal(out.type, null);
  assert.deepEqual(out.missing, []);
});

test('name lookup: the normalised exact name wins; a single whole-word match is used; visual kinds first; several are ambiguous', () => {
  assert.equal(normName('a vendor'), 'vendor');
  assert.equal(normName('Lena Voss\'s'), 'lena voss');
  const nodes = [{ node: 'character_a_vendor', kind: 'characters', name: 'a vendor' }, { node: 'action_x', kind: 'action', name: 'the vendor at a steam stall and more' }];
  assert.equal(pickByName(nodes, 'vendor').node, 'character_a_vendor');
  assert.equal(pickByName(nodes, 'Vendor').node, 'character_a_vendor');
  // Whole words only: "vend" is not inside "vendor".
  assert.throws(() => pickByName(nodes, 'vend'), /node_not_found/);
  // A single contained match (not exact) is used.
  assert.equal(pickByName([{ node: 'character_lena', kind: 'characters', name: 'Lena Voss' }], 'Lena').node, 'character_lena');
  // Exact beats contained.
  assert.equal(pickByName([{ node: 'a', kind: 'characters', name: 'Lena' }, { node: 'b', kind: 'characters', name: 'Lena Voss' }], 'lena').node, 'a');
  // Two visual matches: ambiguous.
  assert.throws(() => pickByName([{ node: 'a', kind: 'characters', name: 'Lena Voss' }, { node: 'b', kind: 'characters', name: 'Lena Voss' }], 'Lena Voss'), /node_ambiguous/);
  assert.throws(() => pickByName([], 'vendor'), /node_not_found/);
});

test('node lookup: "vendor" finds "a vendor" when the node read by the given name fails', async () => {
  const miss = { isError: true, content: [{ type: 'text', text: 'That node was not found; search with story_atom_find.' }] };
  const ctx = fakeCtx({
    n: miss,
    find: { structuredContent: { nodes: [{ node: 'character_a_vendor', kind: 'characters', name: 'a vendor' }, { node: 'location_steam_stall', kind: 'locations', name: 'steam stall' }] } },
    byId: { character_a_vendor: vendor() },
  });
  const out = await tool.handler(ctx, { action: 'check', node: 'vendor' });
  assert.equal(out.node_name, 'a vendor');
  assert.equal(out.type, 'cast');
  // The fillable kinds are searched by name (a whole-story search lists actions first).
  assert.deepEqual(ctx.calls.filter(c => c[1] === 'story_atom_find')[0][2], { project_id: P, query: 'vendor', kind: 'characters' });
});

test('explore makes one picture per call (the first option) and returns id and label only, with the fixed tell', async () => {
  const options = [{ label: 'Early 30s', prompt: 'a woman in her early 30s' }, { label: 'Mid 30s', prompt: 'a woman in her mid 30s' }];
  const ctx = fakeCtx({ explore: [{ id: 'explore_1', url: '/studio-api/explore/explore_1', label: 'Early 30s' }, { id: 'explore_2', url: '/studio-api/explore/explore_2', label: 'Mid 30s' }] });
  const out = await tool.handler(ctx, { action: 'explore', options });
  // Nik 2026-10-29: one by one. A single card shows one picture, so only the chat's first option is made, in its words; the
  // prompt also carries the story's world rule (none built here).
  const sent = ctx.calls.find(c => c[0] === 'explore')[1];
  assert.deepEqual(sent.map(o => o.label), ['Early 30s']);
  for (const [i, o] of sent.entries()) {
    assert.ok(o.prompt.startsWith(options[i].prompt), o.prompt);
    assert.match(o.prompt, /true to this world and its period; nothing modern unless the story is set now\./);
  }
  assert.deepEqual(out.explore, [{ id: 'explore_1', label: 'Early 30s' }, { id: 'explore_2', label: 'Mid 30s' }]);
  assert.doesNotMatch(JSON.stringify(out), /url|studio-api|\.png/);
  assert.match(out.tell, /^Here is one picture\. It shows on its card with Approve and Not this buttons; never write links, image addresses or ids\./);
  // The card's Approve saves it (card-decision.mjs); the chat links it only on a yes in words.
  assert.match(out.tell, /Approve on the card saves it on its story card by itself; never link it for them\. Only if they say yes in words: media link, explore_id, role icon\./);
  assert.doesNotMatch(out.tell, /only for choosing/);
});

test('explore: a name alone sketches from what the story says (no options needed, nothing invented)', async () => {
  const ctx = fakeCtx({ n: lena() });
  const out = await tool.handler(ctx, { action: 'explore', node: 'Lena Voss' });
  const sent = ctx.calls.find(c => c[0] === 'explore')[1];
  assert.deepEqual(sent.map(o => o.label), ['Lena Voss']);
  for (const o of sent) {
    assert.match(o.prompt, /^Lena Voss, a character\./);
    assert.match(o.prompt, /The story says: /);
    assert.match(o.prompt, /invent no extra traits/);
  }
  assert.equal(out.node_name, 'Lena Voss');
  assert.equal(out.type, 'cast');
  assert.ok(Array.isArray(out.explore));
});

test('explore: with no options and no name it asks for who to sketch', async () => {
  await assert.rejects(tool.handler(fakeCtx(), { action: 'explore' }), /node_required/);
});

test('explore: when the graph is not built yet, a character name still sketches plain options without failing', async () => {
  const ctx = fakeCtx({ n: { isError: true, content: [{ type: 'text', text: 'not found' }] } });
  const out = await tool.handler(ctx, { action: 'explore', node: 'Ada' });
  assert.equal(out.node_name, 'Ada');
  assert.equal(out.type, 'cast');
  assert.ok(Array.isArray(out.explore) && out.explore.length >= 1);
});

test('explore: injects project story era and setting context into sketch prompts so historical characters never drift into modern clothes', async () => {
  const base = fakeCtx({ n: node('characters', 'Mei', { appearance: 'sixteen, watchful' }) });
  const ctx = {
    ...base,
    async storyContext() {
      return {
        promptContext: 'Era/Period: Ming Dynasty (period-accurate attire and architecture, no modern jeans or contemporary clothing). Story settings: Lu Xian Pavilion, Flower Shop, Canal',
      };
    },
  };
  await tool.handler(ctx, { action: 'explore', node: 'Mei' });
  const sent = ctx.calls.find(c => c[0] === 'explore')[1];
  assert.equal(sent.length, 1);
  for (const o of sent) {
    assert.match(o.prompt, /Ming Dynasty/);
    assert.match(o.prompt, /Lu Xian Pavilion/);
    assert.match(o.prompt, /no modern jeans/);
  }
});

test('explore: unavailable and failed give a plain tell with the options in words and no explore array', async () => {
  const options = [{ label: 'Red coat', prompt: 'red coat' }, { label: 'Grey coat', prompt: 'grey coat' }];
  for (const code of ['explore_unavailable', 'explore_failed']) {
    const err = Object.assign(new Error(code), { code });
    const out = await tool.handler(fakeCtx({ explore: err }), { action: 'explore', options });
    assert.equal('explore' in out, false, code);
    assert.deepEqual(out.options, ['Red coat']);
    assert.match(out.tell, /choices in words: Red coat\./, code);
    assert.doesNotMatch(out.tell, /explore_|inbox_|appearance|wardrobe/, code);
  }
});

test('explore: not connected and unreachable give their notices with the options in words; a cast sketch is tagged for the cast folder', async () => {
  const options = [{ label: 'Red coat', prompt: 'red coat' }, { label: 'Grey coat', prompt: 'grey coat' }];
  const notConnected = await tool.handler(fakeCtx({ explore: Object.assign(new Error('x'), { code: 'explore_not_connected' }) }), { action: 'explore', options });
  assert.equal('explore' in notConnected, false);
  assert.match(notConnected.tell, /^I can't make pictures until Morpheus is connected\. Use Connect Morpheus at the top, then ask again\. Here are the choices in words: Red coat\./);
  assert.deepEqual(notConnected.options, ['Red coat']);
  const unreachable = await tool.handler(fakeCtx({ explore: Object.assign(new Error('x'), { code: 'explore_unreachable' }) }), { action: 'explore', options });
  assert.equal('explore' in unreachable, false);
  assert.match(unreachable.tell, /^The Morpheus picture service can't be reached right now\. Here are the choices in words: Red coat\. Pick one, or tell me what to change\. Try again in a moment\.$/);
  const ctx = fakeCtx({ n: lena() });
  await tool.handler(ctx, { action: 'explore', node: 'Lena Voss' });
  const sent = ctx.calls.find(c => c[0] === 'explore')[1];
  assert.ok(sent.length && sent.every(o => o.kind === 'cast'), 'cast folder');
});

test('explore refuses more than 4 options and empty labels', async () => {
  const ctx = fakeCtx();
  await assert.rejects(tool.handler(ctx, { action: 'explore', options: [1, 2, 3, 4, 5].map(i => ({ label: 'L' + i, prompt: 'p' })) }), /options_required/);
  await assert.rejects(tool.handler(ctx, { action: 'explore', options: [{ label: ' ', prompt: 'p' }] }), /invalid_options/);
  assert.equal(ctx.calls.length, 0);
});

test('write: the Lena Voss case. The outfit replaces the coat clause; the note carries the full new appearance text', async () => {
  const ctx = fakeCtx({ n: lena(), running: true });
  const out = await tool.handler(ctx, { action: 'write', node: 'Lena Voss', fields: { wardrobe: 'dark green driver\'s coat worn open' } });
  const note = ctx.calls.find(c => c[0] === 'note')[2];
  assert.equal(note.kind, 'correction');
  assert.equal(note.text, LEAD
    + 'Lena Voss\'s appearance is now: "Early thirties, sharp jaw, dark hair pinned up and coming loose, silver ear cuff, a dark green driver\'s coat worn open; thin scar on her chin.".');
  assert.equal(out.accepted, true);
});

test('write: the vendor case. The outfit is added as "wearing ..." into the appearance text; nothing else is repeated', async () => {
  const ctx = fakeCtx({ n: vendor(), running: true });
  await tool.handler(ctx, { action: 'write', node: 'a vendor', fields: { wardrobe: 'grey apron over a dark work shirt' } });
  assert.equal(ctx.calls.find(c => c[0] === 'note')[2].text, LEAD
    + 'a vendor\'s appearance is now: "In their fifties, with cropped hair, sharp eyes, and steam on their cheeks, wearing a grey apron over a dark work shirt; has a gold tooth.".');
});

test('write: values the story already holds (after normalising) are not written again; nothing is sent', async () => {
  const ctx = fakeCtx({ n: lena({ marks: ['a thin scar on her chin'] }), running: true });
  const out = await tool.handler(ctx, { action: 'write', node: 'Lena Voss', fields: { age: 'early thirties', marks: 'thin scar on her chin' } });
  assert.equal(ctx.calls.some(c => c[0] === 'note'), false);
  assert.equal(ctx.calls.some(c => c[0] === 'start' || c[0] === 'status'), false);
  assert.deepEqual(out, { accepted: false, already: true, tell: 'That is already in the story.' });
});

test('write: an age equal to the story\'s after normalising is dropped; a different age replaces the stated one', async () => {
  const same = fakeCtx({ n: vendor(), running: true });
  await tool.handler(same, { action: 'write', node: 'a vendor', fields: { age: 'Fifties' } });
  assert.equal(same.calls.some(c => c[0] === 'note'), false);

  const diff = fakeCtx({ n: vendor(), running: true });
  await tool.handler(diff, { action: 'write', node: 'a vendor', fields: { age: 'early 30s' } });
  assert.equal(diff.calls.find(c => c[0] === 'note')[2].text, LEAD + 'a vendor\'s appearance is now: "In their early 30s, with cropped hair, sharp eyes, and steam on their cheeks; has a gold tooth.".');
});

test('write: a mark the text does not name is written as its own sentence with an article', async () => {
  const ctx = fakeCtx({ n: node('characters', 'Julie', { appearance: 'short dark hair' }), running: true });
  await tool.handler(ctx, { action: 'write', node: 'Julie', fields: { age: 'mid-30s', wardrobe: 'a faded green raincoat', marks: 'small scar over her left eyebrow' } });
  assert.equal(ctx.calls.find(c => c[0] === 'note')[2].text, LEAD
    + 'Julie\'s appearance is now: "aged mid-30s, short dark hair, wearing a faded green raincoat.". Julie has a small scar over her left eyebrow.');
});

test('write starts the loop first when none is running (same as graph_note)', async () => {
  const ctx = fakeCtx({ n: node('locations', 'Kitchen', {}), running: false });
  await tool.handler(ctx, { action: 'write', node: 'Kitchen', fields: { lighting: 'warm lamplight', interior_exterior: 'interior', description: 'a cramped room with yellow walls' } });
  assert.deepEqual(ctx.calls.map(c => c[0]), ['sa', 'status', 'start', 'note']);
  assert.equal(ctx.calls[3][2].text, LEAD + 'Kitchen\'s description is now: "A cramped room with yellow walls, lit by warm lamplight, set inside.".');
});

test('write: the prop\'s material and details are folded into its description', async () => {
  const ctx = fakeCtx({ n: node('props', 'Satchel', {}) });
  await tool.handler(ctx, { action: 'write', node: 'Satchel', fields: { material: 'worn leather', details: 'a brass clasp' } });
  assert.equal(ctx.calls.find(c => c[0] === 'note')[2].text, LEAD + 'Satchel\'s description is now: "Made of worn leather, a brass clasp.".');
});

test('write refuses empty fields and never writes values that were not chosen', async () => {
  const ctx = fakeCtx({ n: node('characters', 'Julie', {}) });
  await assert.rejects(tool.handler(ctx, { action: 'write', node: 'Julie', fields: {} }), /fields_required/);
  await assert.rejects(tool.handler(ctx, { action: 'write', node: 'Julie', fields: { age: '   ' } }), /fields_required/);
  assert.equal(ctx.calls.some(c => c[0] === 'note'), false);
});

test('write refuses a field the node type does not have', async () => {
  const ctx = fakeCtx({ n: node('characters', 'Julie', {}) });
  await assert.rejects(tool.handler(ctx, { action: 'write', node: 'Julie', fields: { lighting: 'warm' } }), /invalid_field/);
  assert.equal(ctx.calls.some(c => c[0] === 'note'), false);
});

test('write reports a note that did not land', async () => {
  const ctx = fakeCtx({ n: node('characters', 'Julie', {}), noteId: null });
  const out = await tool.handler(ctx, { action: 'write', node: 'Julie', fields: { marks: 'a scar' } });
  assert.equal(out.accepted, false);
  assert.equal(out.tell, 'That didn\'t land. Do you want me to send it again?');
});

test('receipt: a non-applied status keeps its plain tell and reads no story', async () => {
  for (const [status, tell] of [['failed', 'That didn\'t land. Do you want me to send it again?'], ['routed', 'Still working on that.']]) {
    const ctx = fakeCtx({ receipt: { status } });
    const out = await tool.handler(ctx, { action: 'receipt', note_id: 'inbox_4' });
    assert.deepEqual(ctx.calls, [['receipt', P, 'inbox_4']]);
    assert.deepEqual(out, { note_id: 'inbox_4', status, tell });
  }
  await assert.rejects(tool.handler(fakeCtx(), { action: 'receipt', note_id: 'x' }), /invalid_id/);
});

test('receipt after applied: a story that keeps the old coat and has no new words reports the outfit and the age as not landed', async () => {
  const ctx = fakeCtx({ n: lenaNoAge(), after: lenaNoAge(), running: true });
  await tool.handler(ctx, { action: 'write', node: 'Lena Voss', fields: { age: 'early 30s', wardrobe: 'dark green driver\'s coat worn open' } });
  const out = await tool.handler(ctx, { action: 'receipt', note_id: 'inbox_4' });
  assert.equal(out.status, 'applied');
  assert.deepEqual(out.landed, []);
  assert.deepEqual(out.not_landed, ['age early 30s', 'the outfit (dark green driver\'s coat worn open)']);
  assert.equal(out.tell, 'Not in the story yet: age early 30s and the outfit (dark green driver\'s coat worn open). Want me to send those again?');
});

test('receipt after applied: the vendor\'s new outfit and age are reported as saved when the story shows them', async () => {
  const after = vendor({ appearance: 'In their early 30s, with cropped hair, sharp eyes, and steam on their cheeks, wearing a grey apron over a dark work shirt; has a gold tooth.' });
  const ctx = fakeCtx({ n: vendor(), after, running: true });
  await tool.handler(ctx, { action: 'write', node: 'a vendor', fields: { age: 'early 30s', wardrobe: 'grey apron over a dark work shirt' } });
  const out = await tool.handler(ctx, { action: 'receipt', note_id: 'inbox_4' });
  assert.deepEqual(out.not_landed, []);
  assert.equal(out.tell, 'Saved: age early 30s and the outfit (grey apron over a dark work shirt).');
});

test('receipt after applied: the outfit does not count as saved while the old clothing words remain', async () => {
  const after = lena({ appearance: LENA_APPEARANCE.replace('black driver’s coat with a torn yellow lining', 'black driver’s coat, dark green driver\'s coat worn open') });
  const ctx = fakeCtx({ n: lena(), after, running: true });
  await tool.handler(ctx, { action: 'write', node: 'Lena Voss', fields: { wardrobe: 'dark green driver\'s coat worn open' } });
  const out = await tool.handler(ctx, { action: 'receipt', note_id: 'inbox_4' });
  assert.deepEqual(out.landed, []);
  assert.deepEqual(out.not_landed, ['the outfit (dark green driver\'s coat worn open)']);
});

test('receipt after applied with no record of the note: says so, claims nothing', async () => {
  const ctx = fakeCtx({ n: lena() });
  const out = await tool.handler(ctx, { action: 'receipt', note_id: 'inbox_99' });
  assert.deepEqual(out.landed, []);
  assert.deepEqual(out.not_landed, []);
  assert.equal(out.tell, 'I don\'t have the details for that note any more. Tell me what to write.');
});

test('the steps tell the chat that images are on the card and never to write links or ids', () => {
  assert.match(FILL_STEPS, /The images show on a card by themselves; never write links, image addresses or ids\./);
});

test('the steps tell the chat to repeat only the receipt tell and offer one re-send', () => {
  assert.match(FILL_STEPS, /receipt/);
  assert.match(FILL_STEPS, /repeat only its tell/);
  assert.match(FILL_STEPS, /once/);
  assert.ok(FILL_STEPS.length < 1200, String(FILL_STEPS.length));
});

test('equivalent values and articles', () => {
  assert.equal(canon('early 30s'), canon('early thirties'));
  assert.equal(canon('a Dark Green Driver’s Coat'), canon('dark green drivers coat'));
  assert.notEqual(canon('early 30s'), canon('late thirties'));
  assert.equal(withArticle('thin scar on her chin'), 'a thin scar on her chin');
  assert.equal(withArticle('rain boots'), 'rain boots');
  assert.equal(withArticle('2 scars'), '2 scars');
});

test('description length is within the limit and the tool schema is closed', () => {
  assert.ok(tool.description.length <= 260, String(tool.description.length));
  assert.equal(tool.params.additionalProperties, false);
  assert.equal(typeof tool.handler, 'function');
});

// Character profile (checklist, image beats text, separate ages), style fields, and the mid-build hold.
const withMedia = (n, media) => ({ structuredContent: { ...n.structuredContent, media } });
const lenaMedia = media => withMedia(lena(), media);
const itemsMissing = out => Object.fromEntries(out.checklist.map(g => [g.group, g.missing]));

test('checklist: the missing items per group, with simple word cues (Lena: no species, skin or eyes words; no height, build or condition)', async () => {
  const out = await tool.handler(fakeCtx({ n: lena() }), { action: 'check', node: 'Lena Voss' });
  assert.deepEqual(itemsMissing(out), { identity: ['species', 'skin', 'eyes'], per_age: ['height', 'build'], states: ['condition'] });
  assert.equal(out.checklist[0].label, 'Identity (fixed at any age)');
  assert.equal(out.has_image, undefined, 'no media list in the read: the image check is skipped');
  assert.equal(out.missing.length, 1, 'the contract missing list is unchanged (wardrobe, age and marks are present; only appearance-derived checks run)');
});

test('image beats text: a node with a reference or icon picture gets the per-age and state items only', async () => {
  const out = await tool.handler(fakeCtx({ n: lenaMedia([{ role: 'reference', media_id: 'm_1', stale: false }]) }), { action: 'check', node: 'Lena Voss' });
  assert.equal(out.has_image, true);
  assert.deepEqual(out.checklist.map(g => g.group), ['per_age', 'states']);
  assert.deepEqual(itemsMissing(out), { per_age: ['height', 'build'], states: ['condition'] });
});

test('no picture yet (media list without reference or icon): all three groups are asked', async () => {
  const out = await tool.handler(fakeCtx({ n: lenaMedia([{ role: 'frame', media_id: 'm_2' }]) }), { action: 'check', node: 'Lena Voss' });
  assert.equal(out.has_image, false);
  assert.deepEqual(out.checklist.map(g => g.group), ['identity', 'per_age', 'states']);
});

test('imageOf and checklistOf: unknown shape gives undefined; the groups follow the picture', () => {
  assert.equal(imageOf({ media: undefined }), undefined);
  assert.equal(imageOf({ media: [{ role: 'icon' }] }), true);
  assert.equal(imageOf({ media: [] }), false);
  assert.deepEqual(checklistOf({ description: '', fields: {} }, undefined).map(g => g.group), ['identity', 'per_age', 'states']);
  assert.deepEqual(checklistOf({ description: '', fields: {} }, true).map(g => g.group), ['per_age', 'states']);
});

test('agesOf: one entry per age, each starting with its age; a line without an age is refused', () => {
  assert.deepEqual(agesOf('8: small, gap teeth, bob cut; 30: tall, lean, short hair'), [
    { age: '8', text: 'small, gap teeth, bob cut' },
    { age: '30', text: 'tall, lean, short hair' },
  ]);
  assert.deepEqual(agesOf('early 30s: tall.'), [{ age: 'early 30s', text: 'tall' }]);
  assert.throws(() => agesOf('small, gap teeth'), /invalid_ages/);
  assert.throws(() => agesOf(''), /invalid_ages/);
});

test('write identity and one age: identity first, then one "At <age>:" sentence even for one age; one correction note', async () => {
  const ctx = fakeCtx({ n: lena(), running: true });
  const out = await tool.handler(ctx, { action: 'write', node: 'Lena Voss', fields: { identity: 'human, pale skin, dark hair, green eyes', ages: '34: tall, lean, short hair' } });
  const notes = ctx.calls.filter(c => c[0] === 'note');
  assert.equal(notes.length, 1);
  assert.equal(notes[0][2].text, LEAD + `Lena Voss's appearance is now: "Human, pale skin, dark hair, green eyes. ${LENA_APPEARANCE} At 34: tall, lean, short hair.".`);
  assert.equal(out.accepted, true);
});

test('write two ages: each age is its own sentence, in the order given', async () => {
  const ctx = fakeCtx({ n: lena(), running: true });
  await tool.handler(ctx, { action: 'write', node: 'Lena Voss', fields: { ages: '8: small, gap teeth, bob cut; 30: tall, lean, short hair' } });
  const note = ctx.calls.find(c => c[0] === 'note')[2];
  assert.equal(note.text, LEAD + `Lena Voss's appearance is now: "${LENA_APPEARANCE} At 8: small, gap teeth, bob cut. At 30: tall, lean, short hair.".`);
});

test('write ages in a wrong form is refused before anything is sent; identity is not allowed on a place', async () => {
  const ctx = fakeCtx({ n: lena(), running: true });
  await assert.rejects(tool.handler(ctx, { action: 'write', node: 'Lena Voss', fields: { ages: 'small, gap teeth' } }), /invalid_ages/);
  assert.equal(ctx.calls.filter(c => c[0] === 'note').length, 0);
  const kitchen = fakeCtx({ n: node('locations', 'Kitchen', { description: 'A small kitchen.' }) });
  await assert.rejects(tool.handler(kitchen, { action: 'write', node: 'Kitchen', fields: { identity: 'x' } }), /invalid_field/);
});

test('style: a media style node is checked for the look line, genre and tone', async () => {
  const out = await tool.handler(fakeCtx({ n: node('media_style', 'Wet Neon', { style_line: '' }) }), { action: 'check', node: 'Wet Neon' });
  assert.equal(out.type, 'style');
  assert.deepEqual(out.missing, ['style_line', 'genre', 'tone']);
  assert.equal(out.checklist, undefined);
  assert.match(out.tell, /still needs: the look in one line, the genre and the tone/);
});

test('style write: one correction with only the parts given', async () => {
  const ctx = fakeCtx({ n: node('media_style', 'Wet Neon', {}), running: true });
  await tool.handler(ctx, { action: 'write', node: 'Wet Neon', fields: { style_line: 'Night, wet neon, cyan and magenta', genre: 'Thriller.', tone: 'Tense' } });
  assert.equal(ctx.calls.find(c => c[0] === 'note')[2].text, LEAD + 'The story\'s look and style is now: "Night, wet neon, cyan and magenta". Genre: Thriller. Tone: Tense.');
  const only = fakeCtx({ n: node('media_style', 'Wet Neon', {}), running: true });
  await tool.handler(only, { action: 'write', node: 'Wet Neon', fields: { genre: 'Thriller' } });
  assert.equal(only.calls.find(c => c[0] === 'note')[2].text, LEAD + 'Genre: Thriller.');
});

test('mid-build: a write for this project while its build is awaiting approval or running is held; no graph note is sent', async () => {
  for (const status of ['awaiting_approval', 'running']) {
    const ctx = { ...fakeCtx({ n: lena(), running: true }), activeBuild: () => ({ run_id: 'pg_9', project: P, status, source_hash: null }) };
    const out = await tool.handler(ctx, { action: 'write', node: 'Lena Voss', fields: { wardrobe: 'dark green driver\'s coat worn open' } });
    assert.deepEqual(out, { accepted: false, building: true, tell: null, note: 'A build is running: hold this with cover hold; it is written when the build is done.' });
    assert.equal(ctx.calls.filter(c => c[0] === 'note' || c[0] === 'start').length, 0);
  }
});

test('mid-build does not hold: a finished build, another project\'s build, or no activeBuild writes as before', async () => {
  const done = { ...fakeCtx({ n: lena(), running: true }), activeBuild: () => ({ run_id: 'pg_9', project: P, status: 'done' }) };
  assert.equal((await tool.handler(done, { action: 'write', node: 'Lena Voss', fields: { age: 'mid-30s' } })).accepted, true);
  const other = { ...fakeCtx({ n: lena(), running: true }), activeBuild: () => ({ run_id: 'pg_8', project: 'project_mara', status: 'running' }) };
  assert.equal((await tool.handler(other, { action: 'write', node: 'Lena Voss', fields: { age: 'mid-30s' } })).accepted, true);
  assert.equal((await tool.handler(fakeCtx({ n: lena(), running: true }), { action: 'write', node: 'Lena Voss', fields: { age: 'mid-30s' } })).accepted, true);
});

test('the steps tell the chat about the checklist, separate ages, the picture rule and the build hold', () => {
  assert.match(FILL_STEPS, /checklist/);
  assert.match(FILL_STEPS, /Each age is its own entry/);
  assert.match(FILL_STEPS, /has_image true/);
  assert.match(FILL_STEPS, /If write says building, do not write again/);
  assert.ok(FILL_STEPS.length < 1200, String(FILL_STEPS.length));
});

// EJ loop (Gate B): a sketch from the node alone drew a modern person in jeans, in grey pencil, for a period story. Every sketch now
// carries the story's own world (setting, world, culture) and the chosen look, read from the built story.
test('explore: every sketch carries the story world and the chosen look; with no look it asks for a color concept frame', async () => {
  const { storyWorld, sketchContext, forgetWorld } = await import('./fill-fields.mjs');
  const kinds = { setting: 'node_setting', world: 'node_world', culture: 'node_culture', media_style: 'node_style' };
  const reads = {
    node_setting: { node: { node: 'node_setting', kind: 'setting', description: 'A walled harbour town of rope walks and tide mills.' } },
    node_world: { node: { node: 'node_world', kind: 'world', description: 'Sailing ships, oil lamps and hand-set type.' } },
    node_culture: { node: { node: 'node_culture', kind: 'culture', description: 'Guild apprentices wear leather aprons.' } },
    node_style: { node: { node: 'node_style', kind: 'media_style', fields: { style_line: 'weathered live-action period drama', tone: 'brooding' } } },
  };
  const ctx = { project: 'project_world', calls: [], async sa(name, args) {
    this.calls.push([name, args]);
    if (name === 'story_atom_find') return { structuredContent: { nodes: args.kind in kinds ? [{ node: kinds[args.kind], kind: args.kind, name: args.kind }] : [] } };
    return reads[args.node] ? { structuredContent: reads[args.node] } : { structuredContent: { node: { node: args.node, kind: 'characters', name: 'Wren', fields: {} } } };
  }, async explore(options) { this.calls.push(['explore', options]); return [{ id: 'ex_1', label: options[0].label }]; } };
  forgetWorld('project_world');
  const w = await storyWorld(ctx, 'project_world');
  assert.equal(w.world, 'A walled harbour town of rope walks and tide mills. Sailing ships, oil lamps and hand-set type. Guild apprentices wear leather aprons.');
  assert.equal(w.look, 'weathered live-action period drama; brooding');
  await tool.handler(ctx, { action: 'explore', node: 'Wren' });
  const sent = ctx.calls.find(c => c[0] === 'explore')[1];
  for (const o of sent) {
    assert.match(o.prompt, /The story's world: A walled harbour town/);
    assert.match(o.prompt, /The chosen look: weathered live-action period drama; brooding\./);
    assert.doesNotMatch(o.prompt, /pencil|sketch/i);
  }
  assert.match(sketchContext({}), /^Render as a clean visual frame in the target medium \(live action cinema, 2D\/3D animation, Unreal\/3D render, or stylistic art — never painterly concept art unless requested\), not a pencil drawing\./);
  forgetWorld('project_world');
});

test('explore: held mid-build details join the sketch, and the result says what the sketches were drawn from', async () => {
  const { forgetWorld } = await import('./fill-fields.mjs');
  forgetWorld(P);
  const held = [{ id: 'held_1', name: 'Lena Voss', fields: { wardrobe: 'a moss-green rain cape' } }];
  const ctx = { ...fakeCtx({ n: lena() }), store: { readHeld: async () => held } };
  const out = await tool.handler(ctx, { action: 'explore', node: 'Lena Voss' });
  const sent = ctx.calls.find(c => c[0] === 'explore')[1];
  for (const o of sent) assert.match(o.prompt, /moss-green rain cape/);
  assert.deepEqual(out.drawn_from.saved_details.sort(), ['appearance', 'wardrobe']);
  assert.doesNotMatch(out.tell, /no saved details/);
  const bare = await tool.handler({ ...fakeCtx({ n: node('characters', 'Ash', {}) }), store: { readHeld: async () => [] } }, { action: 'explore', node: 'Ash' });
  assert.deepEqual(bare.drawn_from.saved_details, []);
  assert.match(bare.tell, /They carry no saved details for this one yet: save what the person said, then sketch again\./);
  forgetWorld(P);
});

// EJ loop (Gate 3, live): "Ada" was refused as ambiguous (the whole-story search lists actions first) and "hair" as an invalid field.
test('write: a lead found by name among the fillable kinds, everyday words mapped to their fields', async () => {
  const { plainFields } = await import('./fill-fields.mjs');
  assert.deepEqual(plainFields('cast', [['hair', 'long and loose, a red ribbon'], ['face', 'freckled'], ['clothing', 'a faded jacket'], ['age', '16']]),
    [['appearance', 'long and loose, a red ribbon; freckled'], ['wardrobe', 'a faded jacket'], ['age', '16']]);
  assert.deepEqual(plainFields('location', [['light', 'paper lanterns']]), [['lighting', 'paper lanterns']]);
  assert.deepEqual(plainFields('cast', [['nonsense', 'x']]), [['nonsense', 'x']]);
  const ash = node('characters', 'Ash', {});
  const ctx = fakeCtx({ n: { isError: true, content: [{ type: 'text', text: 'not found' }] }, byId: { [ash.structuredContent?.node?.node ?? 'character_ash']: ash } });
  const calls = [];
  ctx.sa = async (name, args) => {
    calls.push([name, args]);
    if (name === 'story_atom_find' && args.kind === 'characters') return { structuredContent: { nodes: [{ node: 'character_ash', kind: 'characters', name: 'Ash' }] } };
    if (name === 'story_atom_find' && args.kind === 'locations') return { structuredContent: { nodes: [{ node: 'location_ash_s_room', kind: 'locations', name: "Ash's room" }] } };
    if (name === 'story_atom_find') return { structuredContent: { nodes: [] } };
    if (args.node === 'character_ash') return ash;
    return { isError: true, content: [{ type: 'text', text: 'not found' }] };
  };
  const out = await tool.handler(ctx, { action: 'write', node: 'Ash', fields: { hair: 'cropped grey' } });
  assert.ok(calls.some(([n, a]) => n === 'story_atom_find' && a.kind === 'characters'), JSON.stringify(calls));
  assert.notEqual(out?.error, 'node_ambiguous');
});

test('explore before the build: a held story look steers the sketch at once', async () => {
  const { forgetWorld, storyWorld } = await import('./fill-fields.mjs');
  forgetWorld(P);
  const held = [{ id: 'held_1', name: 'the story look', fields: { style_line: 'grainy live-action western', tone: 'dusty and quiet' } }];
  const ctx = { ...fakeCtx({ n: { isError: true, content: [{ type: 'text', text: 'not found' }] } }), store: { readHeld: async () => held } };
  assert.equal((await storyWorld(ctx, P)).look, 'grainy live-action western; dusty and quiet');
  await tool.handler(ctx, { action: 'explore', node: 'Rider' });
  const sent = ctx.calls.find(c => c[0] === 'explore')[1];
  for (const o of sent) assert.match(o.prompt, /The chosen look: grainy live-action western; dusty and quiet\./);
  forgetWorld(P);
});

test('explore: "the story look" sketches the look itself (key frame, character and place in it), never a character found loosely', async () => {
  const { forgetWorld } = await import('./fill-fields.mjs');
  forgetWorld(P);
  const ctx = fakeCtx({ n: lena(), find: { structuredContent: { nodes: [] } } });
  const out = await tool.handler(ctx, { action: 'explore', node: 'the story look' });
  assert.equal(out.type, 'style');
  assert.equal(out.node_name, 'the story look');
  // The style trial's four test scenes (morpheus-media-style), never the story's own characters or places.
  const trial = ctx.calls.find(c => c[0] === 'explore')[1];
  assert.deepEqual(trial.map(o => o.label), ['Look']);
  for (const o of trial) assert.match(o.prompt, /not (a character|characters|a named place) of the story/);
  forgetWorld(P);
});

test('explore before the build: the world read from the story text (ctx.preWorld) is in every sketch', async () => {
  const { forgetWorld } = await import('./fill-fields.mjs');
  forgetWorld(P);
  const ctx = { ...fakeCtx({ n: { isError: true, content: [{ type: 'text', text: 'not found' }] }, find: { structuredContent: { nodes: [] } } }), preWorld: 'A walled harbour town of the age of sail.' };
  await tool.handler(ctx, { action: 'explore', node: 'the story look' });
  for (const o of ctx.calls.find(c => c[0] === 'explore')[1]) assert.match(o.prompt, /The story's world: A walled harbour town of the age of sail\./);
  forgetWorld(P);
});

test('explore takes candidate looks written as { name, description } and adds no save-first note to a look', async () => {
  const { TOOLS: FILL } = await import('./fill-fields.mjs');
  const tool = FILL.find(t => t.name === 'fill_fields');
  const sent = [];
  const ctx = {
    project: 'project_one', person: { id: 'u1' },
    sa: async (name) => (name === 'story_atom_find' ? { nodes: [] } : {}),
    explore: async options => { sent.push(...options); return options.map((o, i) => ({ id: 'ex_' + String(i).padStart(12, '0'), label: o.label })); },
  };
  const r = await tool.handler(ctx, { action: 'explore', node: 'the story look', options: [{ name: 'Soft ink', description: 'muted ink-wash textures' }, { name: 'Bright fable', description: 'saturated storybook colour' }] });
  assert.deepEqual(r.explore.map(e => e.label), ['Soft ink', 'Bright fable']);
  assert.match(sent[0].prompt, /^muted ink-wash textures/);
  assert.doesNotMatch(r.tell, /save what the person said/);
});

test('explore after the look: refused until the style reference is set, then drawn with the style sheet and the subject picture as inputs', async () => {
  const { TOOLS: FILL } = await import('./fill-fields.mjs');
  const tool = FILL.find(t => t.name === 'fill_fields');
  const PNG = Buffer.from([0x89, 0x50, 0x4e, 0x47, 1, 2, 3]);
  const STYLE = 'media_' + '1'.repeat(32), FACE = 'media_' + '2'.repeat(32);
  let styled = false;
  const sent = [];
  const ctx = {
    project: 'project_one', person: { id: 'u1' },
    mediaBytes: async () => PNG,
    sa: async (name, args) => {
      if (name === 'story_atom_find') return { structuredContent: { nodes: args.kind === 'media_style' ? [{ node: 'media_style_look', name: 'Look', kind: 'media_style' }] : [] } };
      if (name === 'story_atom_node' && args.node === 'media_style_look') return { structuredContent: { node: { node: 'media_style_look', kind: 'media_style', name: 'Look', fields: {} }, media: styled ? [{ role: 'style_ref', media_id: STYLE }] : [] } };
      if (name === 'story_atom_node') return { structuredContent: { node: { node: 'character_hero', kind: 'characters', name: 'Hero', fields: { appearance: 'tall, grey coat' } }, media: [{ role: 'icon', media_id: FACE }] } };
      return { structuredContent: {} };
    },
    explore: async options => { sent.push(...options); return options.map((o, i) => ({ id: 'ex_' + String(i).padStart(12, '0'), label: o.label })); },
  };
  const no = await tool.handler(ctx, { action: 'explore', node: 'character_hero' });
  assert.equal(no.ready, false);
  assert.equal(sent.length, 0, 'nothing drawn before the look');
  styled = true;
  const yes = await tool.handler(ctx, { action: 'explore', node: 'character_hero' });
  assert.ok(yes.explore.length > 0);
  assert.ok(sent.every(o => o.references.length === 2 && o.references[0].type === 'image/png'), 'style sheet and subject picture');
  assert.match(sent[0].prompt, /The first image is the style reference only/);
  assert.match(sent[0].prompt, /The second image is Hero's own picture/);
});

test('an age in words counts with "aged" or "years old", never a number word alone; clothes count as an outfit', async () => {
  const { ageIn } = await import('./fill-fields.mjs');
  assert.equal(ageIn('Aged sixteen; wearing a green wool coat'), 'Aged sixteen');
  assert.equal(ageIn('a forty-two-year-old merchant'), 'forty-two-year-old');
  assert.equal(ageIn('two people walk in'), null);
});

test('a character is sketched as the man or woman the story shows: a word in its look, else the pronouns of its mentions', async () => {
  const { personOf, sketchOptions } = await import('./fill-fields.mjs');
  const tom = { name: 'Tom', description: '', fields: { appearance: 'Lean baker, simple indigo work robe.', notes: 'absorbs mention "He" at time_point_0005\nabsorbs mention "his" at time_point_0006\nabsorbs mention "you" at time_point_0075' } };
  assert.equal(personOf(tom), 'man');
  assert.equal(personOf({ fields: { appearance: 'From the picture: young adult woman, brown hair in a plait' } }), 'woman');
  assert.equal(personOf({ fields: { appearance: 'Lean baker' } }), null, 'unknown when the story does not say');
  assert.match(sketchOptions(tom, 'cast')[0].prompt, /^Tom, a man\. /);
  assert.doesNotMatch(sketchOptions(tom, 'cast')[0].prompt, /absorbs mention/, 'the notes themselves never reach the prompt');
});

test('explore: a minor character\'s own picture is used only when the safety look finds nothing suggestive', async () => {
  const { TOOLS: FILL } = await import('./fill-fields.mjs');
  const tool = FILL.find(t => t.name === 'fill_fields');
  const PNG = Buffer.from([0x89, 0x50, 0x4e, 0x47, 1, 2, 3]);
  const STYLE = 'media_' + '1'.repeat(32), FACE = 'media_' + '2'.repeat(32);
  const sent = [];
  let verdict = 'SUGGESTIVE';
  const ctx = {
    project: 'project_one', person: { id: 'u1' },
    mediaBytes: async () => PNG,
    describePicture: async (_id, kind) => (kind === 'safety' ? verdict : ''),
    sa: async (name, args) => {
      if (name === 'story_atom_find') return { structuredContent: { nodes: args.kind === 'media_style' ? [{ node: 'media_style_look', name: 'Look', kind: 'media_style' }] : [] } };
      if (name === 'story_atom_node' && args.node === 'media_style_look') return { structuredContent: { node: { node: 'media_style_look', kind: 'media_style', name: 'Look', fields: {} }, media: [{ role: 'style_ref', media_id: STYLE }] } };
      if (name === 'story_atom_node') return { structuredContent: { node: { node: 'character_kid', kind: 'characters', name: 'Kid', fields: { appearance: 'Aged fourteen, plain grey dress.' } }, media: [{ role: 'reference', media_id: FACE }] } };
      return { structuredContent: {} };
    },
    explore: async options => { sent.push(...options); return options.map((o, i) => ({ id: 'ex_' + String(i).padStart(12, '0'), label: o.label })); },
  };
  await tool.handler(ctx, { action: 'explore', node: 'character_kid' });
  assert.ok(sent.length > 0 && sent.every(o => o.references.length === 1), 'the style reference only');
  assert.doesNotMatch(sent[0].prompt, /second image/);
  sent.length = 0;
  verdict = 'CLEAN';
  await tool.handler(ctx, { action: 'explore', node: 'character_kid' });
  assert.ok(sent.every(o => o.references.length === 2), 'a clean picture is used');
});

test('explore style: fluidly logs candidate_style on the one look picture with graph-sampled anthology demographics without pre-locking', async () => {
  const { TOOLS: FILL, forgetWorld } = await import('./fill-fields.mjs');
  const tool = FILL.find(t => t.name === 'fill_fields');
  forgetWorld('project_anth');
  const sent = [];
  const ctx = {
    project: 'project_anth',
    person: { id: 'u1' },
    sa: async (name, args) => {
      if (name === 'story_atom_find' && args.kind === 'characters') {
        return { structuredContent: { nodes: [
          { node: 'character_elena', kind: 'characters', name: 'Elena' },
          { node: 'character_leo', kind: 'characters', name: 'Leo' },
        ] } };
      }
      if (name === 'story_atom_node' && args.node === 'character_elena') {
        return { structuredContent: { node: { node: 'character_elena', kind: 'characters', name: 'Elena', fields: { appearance: 'Woman in her early thirties, wearing a linen coat.' } } } };
      }
      if (name === 'story_atom_node' && args.node === 'character_leo') {
        return { structuredContent: { node: { node: 'character_leo', kind: 'characters', name: 'Leo', fields: { appearance: 'Teenage boy aged sixteen, wearing a wool vest.' } } } };
      }
      return { structuredContent: { nodes: [] } };
    },
    explore: async options => {
      sent.push(...options);
      return options.map((o, i) => ({ id: 'ex_' + String(i + 1).padStart(12, '0'), label: o.label }));
    },
  };
  const candidate = 'Anamorphic 35mm shot, warm amber tungsten lighting, teal-and-ochre color grading, stylized 2.5D hand-painted cel animation';
  const out = await tool.handler(ctx, {
    action: 'explore',
    node: 'the story look',
    candidate_style: candidate,
  });
  assert.equal(out.type, 'style');
  assert.equal(out.candidate_style, candidate);
  assert.equal(out.style_locked, false);
  assert.match(out.anthology_demographics, /adult human/);
  assert.match(out.anthology_demographics, /teen human/);
  assert.equal(sent.length, 1);
  for (const o of sent) {
    assert.equal(o.size, '16:9');
    assert.equal(o.first_base, true);
    assert.ok(o.prompt.includes(candidate), 'consistent candidate style prompt on the look picture');
  }
  assert.match(sent[0].prompt, /adult human/);
  assert.match(sent[0].prompt, /teen human/);
  forgetWorld('project_anth');
});

test('explore style bootstrap: first pass practices the analyzed core aesthetic prompt on Z-Image (first_base: true), and redoes it on Nano Banana 2.1 with the given sample(s) as image input when failing to get close enough', async () => {
  const { TOOLS: FILL, forgetWorld } = await import('./fill-fields.mjs');
  const tool = FILL.find(t => t.name === 'fill_fields');
  forgetWorld('project_style_copy');
  const sent = [];
  const fakeJpg = Buffer.from([0xff, 0xd8, 0xff, 0xe0, 0x00, 0x10, 0x4a, 0x46, 0x49, 0x46]);
  const fakePng = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]);
  const chatHistory = [
    {
      role: 'user',
      content: 'Here are two sample images from the film look I want.',
      files: [
        { id: 'att_1', name: 'sample1.jpg', kind: 'image', media_id: 'media_sample_1', vision_summary: 'Aesthetic prompt: Live-action 35mm anamorphic film photography, shallow depth of field, warm amber tungsten lantern lighting against cool slate shadows, natural Kodak 2383 film grain. Subject: Young woman in indigo coat.' },
        { id: 'att_2', name: 'sample2.png', kind: 'image', media_id: 'media_sample_2', vision_summary: 'Aesthetic prompt: High-contrast chiaroscuro rim light and wet stone reflections. Subject: Courtyard at night.' },
      ],
    },
  ];
  const ctx = {
    project: 'project_style_copy',
    person: { id: 'u1' },
    store: { readChat: async () => chatHistory },
    mediaBytes: async id => (id === 'media_sample_1' ? fakeJpg : id === 'media_sample_2' ? fakePng : null),
    exploreBytes: async id => (/^ex_/.test(id) ? fakePng : null),
    sa: async () => ({ structuredContent: { nodes: [] } }),
    explore: async options => {
      sent.push(options);
      return options.map((o, i) => ({ id: 'ex_' + String(i + 1).padStart(12, '0'), label: o.label }));
    },
  };

  // Pass 1 (Bootstrap Practice): Analyzes the sample images' core aesthetic prompt and practices replicating it on Z-Image (first_base: true, no image input)
  const firstOut = await tool.handler(ctx, {
    action: 'explore',
    node: 'the story look',
  });
  assert.equal(firstOut.type, 'style');
  assert.equal(sent.at(-1).length, 1);
  for (const o of sent.at(-1)) {
    assert.equal(o.first_base, true, 'first style pass practices the aesthetic prompt via Z-Image (first_base: true)');
    assert.equal(o.references, undefined, 'no image input on first prompt-practice pass');
    assert.ok(o.prompt.includes('Live-action 35mm anamorphic film photography'), 'must inject analyzed aesthetic prompt from sample 1');
    assert.ok(o.prompt.includes('High-contrast chiaroscuro rim light'), 'must inject analyzed aesthetic prompt from sample 2');
  }

  // Pass 2 (Redo on Nano Banana 2.1 with given samples as input when Pass 1 fails to get close enough):
  const fallbackOut = await tool.handler(ctx, {
    action: 'explore',
    node: 'the story look',
    use_sample_input: true,
  });
  assert.equal(fallbackOut.type, 'style');
  assert.equal(sent.at(-1).length, 1);
  for (const o of sent.at(-1)) {
    assert.ok(o.prompt.startsWith('Create a new image, copy style from image 1. '), 'must prefix style copy instruction on fallback');
    assert.ok(o.prompt.includes('Live-action 35mm anamorphic film photography'), 'must still include the aesthetic prompt');
    assert.equal(o.references?.length, 2, 'must pass all given sample images as references to Nano Banana 2.1');
    assert.equal(o.references[0].type, 'image/jpeg');
    assert.equal(o.references[1].type, 'image/png');
    assert.equal(o.first_base, undefined, 'must not set first_base when redoing on Nano Banana 2.1 with sample image inputs');
  }
  forgetWorld('project_style_copy');
});

// Live loop (project_the_orchids_gambit): the person turned down the first style set and asked for more styles; the next set
// was drawn as gpt-image-2 edits of the rejected set's image 1, so no new look came back.
test('explore style redo: after a rejected style set, the next set draws fresh (no reference to the rejected image 1)', async () => {
  const { TOOLS: FILL, forgetWorld } = await import('./fill-fields.mjs');
  const tool = FILL.find(t => t.name === 'fill_fields');
  forgetWorld('project_style_redo');
  const sent = [];
  const fakePng = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]);
  const rejectedSet = { role: 'tool', name: 'fill_fields', ok: true, structured: { type: 'style', explore: [{ id: 'ex_aaaaaaaaaaaa' }, { id: 'ex_bbbbbbbbbbbb' }] } };
  for (const words of ['show more styles', 'I do not like these, other looks please']) {
    const chatHistory = [{ role: 'user', content: 'Make it a noir thriller.' }, rejectedSet, { role: 'user', content: words }];
    const ctx = {
      project: 'project_style_redo',
      person: { id: 'u1' },
      store: { readChat: async () => chatHistory },
      exploreBytes: async id => (/^ex_/.test(id) ? fakePng : null),
      sa: async () => ({ structuredContent: { nodes: [] } }),
      explore: async options => { sent.push(options); return options.map((o, i) => ({ id: 'ex_' + String(i + 1).padStart(12, '0'), label: o.label })); },
    };
    const out = await tool.handler(ctx, { action: 'explore', node: 'the story look', candidate_style: 'hand-inked graphic novel, flat cel shading' });
    assert.equal(out.type, 'style');
    assert.equal(sent.at(-1).length, 1, words);
    for (const o of sent.at(-1)) {
      assert.equal(o.first_base, true, `${words}: a redo draws a fresh set`);
      assert.equal(o.references, undefined, `${words}: the rejected image is not the reference`);
      assert.ok(!o.prompt.startsWith('Create a new image, copy style from image 1.'), `${words}: no copy of the rejected look`);
    }
  }
  // Even without rejection words, a style set's first image is never taken as the person's pick.
  const quiet = [rejectedSet, { role: 'user', content: 'hmm' }];
  const ctx = { project: 'project_style_redo', person: { id: 'u1' }, store: { readChat: async () => quiet }, exploreBytes: async () => fakePng,
    sa: async () => ({ structuredContent: { nodes: [] } }), explore: async options => { sent.push(options); return options.map((o, i) => ({ id: 'ex_' + String(i + 1).padStart(12, '0'), label: o.label })); } };
  await tool.handler(ctx, { action: 'explore', node: 'the story look' });
  for (const o of sent.at(-1)) assert.equal(o.references, undefined);
  forgetWorld('project_style_redo');
});

test('explore iteration routing: first & fresh uses Z-Image (first_base: true), iterating on explore_id or prior sketch uses gpt-image-2 edit (first_base: false with reference image), and fresh: true resets to Z-Image', async () => {
  const { TOOLS: FILL, forgetWorld } = await import('./fill-fields.mjs');
  const tool = FILL.find(t => t.name === 'fill_fields');
  forgetWorld('project_iter');
  const PNG_STYLE = Buffer.from([0x89, 0x50, 0x4e, 0x47, 1, 1, 1]);
  const PNG_PRIOR = Buffer.from([0x89, 0x50, 0x4e, 0x47, 2, 2, 2]);
  const STYLE_ID = 'media_' + '1'.repeat(32);
  const sent = [];
  const chatHistory = [];
  const ctx = {
    project: 'project_iter',
    person: { id: 'u1' },
    mediaBytes: async id => (id === STYLE_ID ? PNG_STYLE : null),
    exploreBytes: async id => (id === 'ex_000000000001' ? PNG_PRIOR : null),
    store: { readChat: async () => chatHistory },
    sa: async (name, args) => {
      if (name === 'story_atom_find') return { structuredContent: { nodes: args.kind === 'media_style' ? [{ node: 'media_style_look', name: 'Look', kind: 'media_style' }] : [] } };
      if (name === 'story_atom_node' && args.node === 'media_style_look') {
        return { structuredContent: { node: { node: 'media_style_look', kind: 'media_style', name: 'Look', fields: { style_line: '35mm film' } }, media: [{ role: 'style_ref', media_id: STYLE_ID }] } };
      }
      if (name === 'story_atom_node') {
        return { structuredContent: { node: { node: 'character_mei', kind: 'characters', name: 'Mei', fields: { appearance: '24, indigo coat' } }, media: [] } };
      }
      return { structuredContent: {} };
    },
    explore: async options => {
      sent.push(options);
      return options.map((o, i) => ({ id: 'ex_' + String(i + 1).padStart(12, '0'), label: o.label }));
    },
  };

  // 1. First & fresh character exploration -> first_base: true (Z-Image)
  const first = await tool.handler(ctx, { action: 'explore', node: 'Mei' });
  assert.equal(sent.at(-1)[0].first_base, true, 'first and fresh character image uses first_base: true (Z-Image)');
  assert.equal(sent.at(-1)[0].references.length, 1, 'only style sheet is attached on first call');

  // Record the exploration tool result in chat history
  chatHistory.push({ role: 'tool', name: 'fill_fields', ok: true, structured: first });

  // 2. Iterating on the character (auto-detected from chat history or explicit explore_id) -> first_base is undefined/false and prior sketch is passed in references[1] for OpenAI gpt-image-2 edit
  await tool.handler(ctx, { action: 'explore', node: 'Mei', explore_id: 'ex_000000000001', options: [{ label: 'Closer', prompt: 'warmer lantern light on her face' }] });
  assert.equal(sent.at(-1)[0].first_base, undefined, 'iterating on prior image uses OpenAI gpt-image-2 edit (not first_base)');
  assert.equal(sent.at(-1)[0].references.length, 2, 'style sheet + prior exploration sketch passed as references');
  assert.deepEqual(sent.at(-1)[0].references[1].bytes, PNG_PRIOR);

  // 3. User completely denies the prior image and asks for a brand-new fresh one (fresh: true) -> resets to first_base: true (Z-Image)
  await tool.handler(ctx, { action: 'explore', node: 'Mei', fresh: true });
  assert.equal(sent.at(-1)[0].first_base, true, 'fresh: true resets to Z-Image (first_base: true)');
  assert.equal(sent.at(-1)[0].references.length, 1, 'prior rejected sketch is excluded');
  forgetWorld('project_iter');
});

test('MEDIA_STYLE_PREFIX (D-20261028-022): a text-only Z-Image sketch starts with the locked look line', async () => {
  const { TOOLS: FILL, forgetWorld } = await import('./fill-fields.mjs');
  const tool = FILL.find(t => t.name === 'fill_fields');
  forgetWorld('project_prefix');
  const PNG = Buffer.from([0x89, 0x50, 0x4e, 0x47, 1, 1, 1]);
  const STYLE = 'media_' + '1'.repeat(32);
  const sent = [];
  const ctx = {
    project: 'project_prefix', person: { id: 'u1' },
    mediaBytes: async () => PNG,
    sa: async (name, args) => {
      if (name === 'story_atom_find') return { structuredContent: { nodes: args.kind === 'media_style' ? [{ node: 'media_style_look', name: 'Look', kind: 'media_style' }] : [] } };
      if (name === 'story_atom_node' && args.node === 'media_style_look') return { structuredContent: { node: { node: 'media_style_look', kind: 'media_style', name: 'Look', fields: { style_line: '2D cel-shaded anime, crisp ink linework' } }, media: [{ role: 'style_ref', media_id: STYLE }] } };
      if (name === 'story_atom_node') return { structuredContent: { node: { node: 'character_mei', kind: 'characters', name: 'Mei', fields: { appearance: '24, indigo coat' } }, media: [] } };
      return { structuredContent: {} };
    },
    explore: async options => { sent.push(...options); return options.map((o, i) => ({ id: 'ex_' + String(i + 1).padStart(12, '0'), label: o.label })); },
  };
  await tool.handler(ctx, { action: 'explore', node: 'Mei' });
  assert.ok(sent.length > 0);
  for (const o of sent) {
    assert.equal(o.first_base, true);
    assert.ok(o.prompt.startsWith('2D cel-shaded anime, crisp ink linework'), o.prompt.slice(0, 80));
  }
  forgetWorld('project_prefix');
});

test('character profile preset (Nik 2026-10-30): every cast picture is a close-up face or a front full body on a plain background, never a scene', async () => {
  // A name alone: the first picture is the close-up facial portrait, with the preset last so nothing after it turns it into a scene.
  const first = fakeCtx({ n: lena() });
  await tool.handler(first, { action: 'explore', node: 'Lena Voss' });
  const [one] = first.calls.find(c => c[0] === 'explore')[1];
  assert.ok(one.prompt.endsWith(CAST_FRAMING.face), one.prompt);
  // The chat's own option asking for the whole figure gets the front full-body framing, even if it asked for a scene.
  const full = fakeCtx({ n: lena() });
  await tool.handler(full, { action: 'explore', node: 'Lena Voss', options: [{ label: 'Full body', prompt: 'Lena standing on the pier at dusk' }] });
  const [two] = full.calls.find(c => c[0] === 'explore')[1];
  assert.ok(two.prompt.endsWith(CAST_FRAMING.full), two.prompt);
  assert.match(two.prompt, /Never an in-scene, environment or story-moment shot\./);
  // Nik 2026-10-30: "it should be a single person in the shot, so add that to the prefix, solo subject": first in both framings.
  for (const framing of [CAST_FRAMING.face, CAST_FRAMING.full]) assert.ok(framing.startsWith('Solo subject: only this one person in the frame, no other people. '), framing);
  assert.match(one.prompt, /Solo subject: only this one person in the frame, no other people\. Character profile picture: close-up facial portrait/);
  assert.equal(castFraming('Portrait, head and shoulders'), CAST_FRAMING.face);
  assert.equal(castFraming('head-to-toe outfit check'), CAST_FRAMING.full);
});

// Nik 2026-10-30 (option A, "1.a."): an edit of a character's picture runs on the person's own Higgsfield account (ctx.castEdit,
// Morpheus Wire cast_edit), approved only by the card's paid "Make this change" press in this turn; the first picture stays on Z-Image.
function castEditCtx({ said, noticeTurn = false, castEdit } = {}) {
  const PNG = Buffer.from([0x89, 0x50, 0x4e, 0x47, 1, 2, 3]);
  const STYLE = 'media_' + '1'.repeat(32), FACE = 'media_' + '2'.repeat(32);
  const calls = { castEdit: [], explore: [] };
  const ctx = {
    project: 'project_one', person: { id: 'u1' }, noticeTurn,
    mediaBytes: async () => PNG,
    store: { readChat: async () => (said ? [{ role: 'user', content: said.content, ...(said.stamp ? { card_decision: said.stamp } : {}) }] : []) },
    sa: async (name, args) => {
      if (name === 'story_atom_find') return { structuredContent: { nodes: args.kind === 'media_style' ? [{ node: 'media_style_look', name: 'Look', kind: 'media_style' }] : [] } };
      if (name === 'story_atom_node' && args.node === 'media_style_look') return { structuredContent: { node: { node: 'media_style_look', kind: 'media_style', name: 'Look', fields: {} }, media: [{ role: 'style_ref', media_id: STYLE }] } };
      if (name === 'story_atom_node') return { structuredContent: { node: { node: 'character_mei', kind: 'characters', name: 'Mei', fields: { appearance: 'eighteen, long black hair' } }, media: [{ role: 'reference', media_id: FACE }] } };
      return { structuredContent: {} };
    },
    explore: async options => { calls.explore.push(options); return [{ id: 'ex_000000000001', label: options[0].label }]; },
    castEdit: castEdit ?? (async args => { calls.castEdit.push(args); return [{ id: 'ex_00000000000e', url: '/studio-api/explore/ex_00000000000e', label: args.label, prompt: args.prompt }]; }),
  };
  return { ctx, calls, STYLE, FACE };
}
const paidPress = { content: 'Not this for Mei. Change: shorter hair', stamp: { card: 'ex_000000000009', decision: 'reject', kind: 'single', name: 'Mei', paid: true } };

test('cast edit: the card\'s paid press runs one Higgsfield edit (image 1 her picture, image 2 the style sheet) with the change and the framing preset', async () => {
  const { TOOLS: FILL, CAST_FRAMING } = await import('./fill-fields.mjs');
  const tool = FILL.find(t => t.name === 'fill_fields');
  const { ctx, calls, STYLE, FACE } = castEditCtx({ said: paidPress });
  const out = await tool.handler(ctx, { action: 'explore', node: 'character_mei' });
  assert.equal(calls.explore.length, 0, 'never the sketch models for an edit');
  assert.equal(calls.castEdit.length, 1);
  const [sent] = calls.castEdit;
  // Both are linked in tag roles, so each names its node (Morpheus Wire input_node_required; live 2026-10-30 09:48 UTC).
  assert.deepEqual(sent.reference_media_ids, [{ media_id: FACE, node: 'character_mei' }, { media_id: STYLE, node: 'media_style_look' }]);
  assert.match(sent.prompt, /^Edit image 1, Mei's current picture/);
  assert.match(sent.prompt, /Requested change: shorter hair\./);
  assert.ok(sent.prompt.endsWith(CAST_FRAMING.face), sent.prompt);
  assert.deepEqual(out.explore, [{ id: 'ex_00000000000e', label: sent.label }]);
  // One press pays one edit: a second edit in the same turn is refused.
  const again = await tool.handler(ctx, { action: 'explore', node: 'character_mei' });
  assert.equal(again.ready, false);
  assert.equal(calls.castEdit.length, 1);
});

test('cast edit: the paid press decides the call; the model\'s fresh, malformed options or other card never make it a free new picture', async () => {
  // Live 2026-10-30 11:44 UTC: after Lin's press the chat sent options { background, preserve } (invalid_options), then fresh: true.
  const { TOOLS: FILL } = await import('./fill-fields.mjs');
  const tool = FILL.find(t => t.name === 'fill_fields');
  for (const args of [{ fresh: true }, { options: [{ background: 'plain grey', preserve: 'keep her face' }] }, { fresh: true, explore_id: 'ex_00000000000f' }]) {
    const { ctx, calls } = castEditCtx({ said: paidPress });
    const out = await tool.handler(ctx, { action: 'explore', node: 'Mei', ...args });
    assert.equal(calls.explore.length, 0, JSON.stringify(args));
    assert.equal(calls.castEdit.length, 1, JSON.stringify(args));
    assert.match(calls.castEdit[0].prompt, /Requested change: shorter hair\./);
    assert.equal(out.explore.length, 1);
  }
  // Live 14:50 UTC: after Lin's press the chat named Min Ju twice. Another character named, or none, still runs the pressed card's edit.
  for (const args of [{ node: 'Min Ju' }, { node: 'character_min_ju', options: [{ background: 'grey' }] }, {}]) {
    const { ctx, calls } = castEditCtx({ said: paidPress });
    const nodes = [];
    const read = ctx.sa;
    ctx.sa = async (name, a) => { if (name === 'story_atom_node') nodes.push(a.node); return read(name, a); };
    await tool.handler(ctx, { action: 'explore', ...args });
    assert.equal(calls.explore.length, 0, JSON.stringify(args));
    assert.equal(calls.castEdit.length, 1, JSON.stringify(args));
    assert.equal(nodes[0], 'Mei', JSON.stringify(args));
  }
});

test('cast edit: no price press is needed: a typed change, an unpaid Not this, or a turn the Studio started still edits once, with its cost as information', async () => {
  const { TOOLS: FILL } = await import('./fill-fields.mjs');
  const tool = FILL.find(t => t.name === 'fill_fields');
  for (const setup of [{ said: { content: 'make her hair shorter' } },
    { said: { ...paidPress, stamp: { ...paidPress.stamp, paid: undefined } } }, { said: paidPress, noticeTurn: true }]) {
    const { ctx, calls } = castEditCtx(setup);
    const out = await tool.handler(ctx, { action: 'explore', node: 'character_mei' });
    assert.equal(out.tell?.includes('Make this change'), false, JSON.stringify(setup));
    assert.equal(out.ready, undefined, JSON.stringify(setup));
    assert.equal(calls.castEdit.length, 1, JSON.stringify(setup));
    assert.equal(calls.explore.length, 0, JSON.stringify(setup));
    assert.deepEqual(out.cost_info, { credits: 1.5, payer: 'higgsfield' });
  }
});

test('cast edit: a cast member with a subject picture and no press calls ctx.castEdit (no press refusal)', async () => {
  const { TOOLS: FILL } = await import('./fill-fields.mjs');
  const tool = FILL.find(t => t.name === 'fill_fields');
  const { ctx, calls } = castEditCtx({});
  const out = await tool.handler(ctx, { action: 'explore', node: 'character_mei' });
  assert.equal(calls.castEdit.length, 1);
  assert.equal(calls.explore.length, 0);
  assert.match(calls.castEdit[0].prompt, /^Edit image 1, Mei's current picture/);
  assert.deepEqual(out.explore, [{ id: 'ex_00000000000e', label: calls.castEdit[0].label }]);
});

test('cast edit: one edit per turn is idempotency, not a price stop: the second is not made again', async () => {
  const { TOOLS: FILL } = await import('./fill-fields.mjs');
  const tool = FILL.find(t => t.name === 'fill_fields');
  const { ctx, calls } = castEditCtx({});
  await tool.handler(ctx, { action: 'explore', node: 'character_mei' });
  const again = await tool.handler(ctx, { action: 'explore', node: 'character_mei' });
  assert.equal(again.ready, false);
  assert.match(again.tell, /one character picture edit per turn/);
  assert.equal(calls.castEdit.length, 1);
});

test('cast edit: a fresh picture stays on Z-Image with no press; a person without Higgsfield is told, with nothing charged', async () => {
  const { TOOLS: FILL } = await import('./fill-fields.mjs');
  const tool = FILL.find(t => t.name === 'fill_fields');
  const fresh = castEditCtx();
  await tool.handler(fresh.ctx, { action: 'explore', node: 'character_mei', fresh: true });
  assert.equal(fresh.calls.castEdit.length, 0);
  assert.equal(fresh.calls.explore[0][0].first_base, true, 'first-base Z-Image');
  const off = castEditCtx({ said: paidPress, castEdit: async () => { throw Object.assign(new Error('payer_not_connected'), { status: 409 }); } });
  const out = await tool.handler(off.ctx, { action: 'explore', node: 'character_mei' });
  assert.match(out.tell, /not connected\. Nothing was charged/);
  assert.equal(out.explore, undefined);
});

test('cast edit: the sketch the person pressed Not this on is the one edited, uploaded first as Morpheus Wire media', async () => {
  const { TOOLS: FILL } = await import('./fill-fields.mjs');
  const tool = FILL.find(t => t.name === 'fill_fields');
  const { ctx, calls, STYLE } = castEditCtx({ said: paidPress });
  const SKETCH = 'media_' + '3'.repeat(32), uploaded = [];
  ctx.exploreBytes = async () => Buffer.from([0x89, 0x50, 0x4e, 0x47, 9]);
  ctx.exploreMedia = async id => { uploaded.push(id); return { media_id: SKETCH }; };
  await tool.handler(ctx, { action: 'explore', node: 'character_mei', explore_id: 'ex_000000000009' });
  assert.deepEqual(uploaded, ['ex_000000000009']);
  // The fresh sketch upload is linked nowhere, so it names no node; the style sheet does.
  assert.deepEqual(calls.castEdit[0].reference_media_ids, [{ media_id: SKETCH }, { media_id: STYLE, node: 'media_style_look' }]);
});

test('cast edit: a refused job tells Morpheus Wire\'s reason, so the chat record shows why', async () => {
  const { TOOLS: FILL } = await import('./fill-fields.mjs');
  const tool = FILL.find(t => t.name === 'fill_fields');
  const { ctx } = castEditCtx({ said: paidPress, castEdit: async () => { throw Object.assign(new Error('higgsfield_job_unavailable'), { status: 502, code: 'input_node_required' }); } });
  const out = await tool.handler(ctx, { action: 'explore', node: 'character_mei' });
  assert.equal(out.tell, 'The edit did not come through: higgsfield_job_unavailable (input_node_required)');
});
