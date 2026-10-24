import test from 'node:test';
import assert from 'node:assert/strict';
import { TOOLS, ageIn, canon, clothingIn, currentPhrases, present, WRITE, withArticle } from './fill-fields.mjs';
import { FILL_STEPS } from '../skills/fill-media-fields/index.mjs';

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
const LENA_APPEARANCE = 'early thirties, sharp jaw, dark hair pinned up and coming loose, silver ear cuff, black driver’s coat with a torn yellow lining; thin scar on her chin.';
const lena = (extra = {}) => node('characters', 'Lena Voss', { appearance: LENA_APPEARANCE, ...extra });
// The same character before any age is written (no age words in the appearance).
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
  assert.deepEqual(currentPhrases({ fields: { appearance: LENA_APPEARANCE } }), { age: 'early thirties', wardrobe: 'black driver’s coat' });
  assert.deepEqual(currentPhrases({ fields: { appearance: 'short hair', wardrobe: 'a red dress' } }), { wardrobe: 'a red dress' });
  assert.deepEqual(currentPhrases({ fields: {} }), {});
});

test('check: all present gives the ready tell and names what the story already has', async () => {
  const ctx = fakeCtx({ n: lena({ marks: ['thin scar on her chin'] }) });
  const out = await tool.handler(ctx, { action: 'check', node: 'Lena Voss' });
  assert.deepEqual(out.missing, []);
  assert.deepEqual(out.found, { age: 'early thirties', wardrobe: 'black driver’s coat' });
  assert.equal(out.tell, 'Lena Voss has everything the picture needs. The story already has early thirties and black driver’s coat. Say if you want any changed.');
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

test('node lookup: when the node read fails, the exact name is found with story_atom_find and read by its id', async () => {
  const miss = { isError: true, content: [{ type: 'text', text: 'That node was not found; search with story_atom_find.' }] };
  const ctx = fakeCtx({
    n: miss,
    find: { structuredContent: { nodes: [{ node: 'arc_last_ride', kind: 'arcs', name: 'Lena Voss' }, { node: 'character_lena_voss', kind: 'characters', name: 'Lena Voss' }] } },
    byId: { character_lena_voss: lena({ marks: ['thin scar on her chin'] }) },
  });
  const out = await tool.handler(ctx, { action: 'check', node: 'lena voss' });
  assert.equal(out.node_name, 'Lena Voss');
  assert.equal(out.type, 'cast');
  assert.deepEqual(ctx.calls.filter(c => c[1] === 'story_atom_find')[0][2], { project_id: P, query: 'lena voss' });
});

test('node lookup: no exact name fails with node_not_found; two exact visual matches fail as ambiguous', async () => {
  const miss = { isError: true, content: [{ type: 'text', text: 'not found' }] };
  await assert.rejects(tool.handler(fakeCtx({ n: miss, find: { structuredContent: { nodes: [{ node: 'x', kind: 'characters', name: 'Lenas' }] } } }), { action: 'check', node: 'Lena' }), /node_not_found/);
  const two = { structuredContent: { nodes: [{ node: 'a', kind: 'characters', name: 'Lena Voss' }, { node: 'b', kind: 'characters', name: 'Lena Voss' }] } };
  await assert.rejects(tool.handler(fakeCtx({ n: miss, find: two }), { action: 'check', node: 'Lena Voss' }), /node_ambiguous/);
});

test('explore passes the options and returns id and label only, with the fixed tell', async () => {
  const options = [{ label: 'Early 30s', prompt: 'a woman in her early 30s' }, { label: 'Mid 30s', prompt: 'a woman in her mid 30s' }];
  const ctx = fakeCtx({ explore: [{ id: 'explore_1', url: '/studio-api/explore/explore_1', label: 'Early 30s' }, { id: 'explore_2', url: '/studio-api/explore/explore_2', label: 'Mid 30s' }] });
  const out = await tool.handler(ctx, { action: 'explore', options });
  assert.deepEqual(ctx.calls[0], ['explore', options]);
  // The model sees only id and label; the card builds the address from the id.
  assert.deepEqual(out.explore, [{ id: 'explore_1', label: 'Early 30s' }, { id: 'explore_2', label: 'Mid 30s' }]);
  assert.doesNotMatch(JSON.stringify(out), /url|studio-api|\.png/);
  assert.match(out.tell, /^Here are quick examples\. They are only for choosing, not final pictures\./);
  assert.match(out.tell, /The images show on a card by themselves; never write links, image addresses or ids\./);
});

test('explore: limit, unavailable and failed give a plain tell with the options in words and no explore array', async () => {
  const options = [{ label: 'Red coat', prompt: 'red coat' }, { label: 'Grey coat', prompt: 'grey coat' }];
  for (const code of ['explore_limit', 'explore_unavailable', 'explore_failed']) {
    const err = Object.assign(new Error(code), { code });
    const out = await tool.handler(fakeCtx({ explore: err }), { action: 'explore', options });
    assert.equal('explore' in out, false, code);
    assert.deepEqual(out.options, ['Red coat', 'Grey coat']);
    assert.match(out.tell, /Red coat and Grey coat/, code);
    assert.doesNotMatch(out.tell, /explore_|inbox_|appearance|wardrobe/, code);
  }
});

test('explore refuses more than 4 options and empty labels', async () => {
  const ctx = fakeCtx();
  await assert.rejects(tool.handler(ctx, { action: 'explore', options: [1, 2, 3, 4, 5].map(i => ({ label: 'L' + i, prompt: 'p' })) }), /options_required/);
  await assert.rejects(tool.handler(ctx, { action: 'explore', options: [{ label: ' ', prompt: 'p' }] }), /invalid_options/);
  assert.equal(ctx.calls.length, 0);
});

test('write builds one correction note with the contract mapping and sends it through graphNote', async () => {
  const ctx = fakeCtx({ n: node('characters', 'Julie', { appearance: 'short dark hair' }), running: true });
  const out = await tool.handler(ctx, { action: 'write', node: 'Julie', fields: { age: 'mid-30s', wardrobe: 'a faded green raincoat', marks: 'a small scar over her left eyebrow' } });
  const note = ctx.calls.find(c => c[0] === 'note');
  assert.equal(note[1], P);
  assert.equal(note[2].kind, 'correction');
  assert.equal(note[2].text, LEAD + 'Julie\'s age is mid-30s. Julie now wears a faded green raincoat. Julie has a small scar over her left eyebrow.');
  assert.deepEqual(out, { accepted: true, note_id: 'inbox_4', tell: 'Saved. I\'m adding that to the story now.' });
  assert.equal(ctx.calls.some(c => c[0] === 'start'), false);
});

test('write: the Lena Voss case: an equal age is not written, the outfit replaces the story\'s coat, the scar gets an article', async () => {
  const ctx = fakeCtx({ n: lena(), running: true });
  const out = await tool.handler(ctx, { action: 'write', node: 'Lena Voss', fields: { age: 'early 30s', wardrobe: 'dark green driver\'s coat worn open', marks: 'thin scar on her chin' } });
  const text = ctx.calls.find(c => c[0] === 'note')[2].text;
  assert.equal(text, LEAD
    + 'Lena Voss now wears a dark green driver\'s coat worn open (replacing black driver’s coat). '
    + 'Lena Voss has a thin scar on her chin.');
  assert.equal(out.accepted, true);
});

test('write: values the story already holds (after normalising) are not written again; nothing is sent', async () => {
  const ctx = fakeCtx({ n: lena({ marks: ['a thin scar on her chin'] }), running: true });
  const out = await tool.handler(ctx, { action: 'write', node: 'Lena Voss', fields: { age: 'early thirties', marks: 'thin scar on her chin' } });
  assert.equal(ctx.calls.some(c => c[0] === 'note'), false);
  assert.equal(ctx.calls.some(c => c[0] === 'start' || c[0] === 'status'), false);
  assert.deepEqual(out, { accepted: false, already: true, tell: 'That is already in the story.' });
});

test('write: a value equal to the story after normalising is dropped from a mixed write', async () => {
  const ctx = fakeCtx({ n: lena({ marks: ['thin scar on her chin'] }), running: true });
  await tool.handler(ctx, { action: 'write', node: 'Lena Voss', fields: { age: 'Early 30s', wardrobe: 'dark green coat' } });
  assert.equal(ctx.calls.find(c => c[0] === 'note')[2].text, LEAD + 'Lena Voss now wears a dark green coat (replacing black driver’s coat).');
});

test('equivalent values: digit decades, word decades, teens, case, apostrophes and articles all match', () => {
  assert.equal(canon('early 30s'), canon('early thirties'));
  assert.equal(canon('mid-30s'), canon('Mid Thirties'));
  assert.equal(canon('10s'), canon('teens'));
  assert.equal(canon('90s'), canon('nineties'));
  assert.equal(canon('a Dark Green Driver’s Coat'), canon('dark green drivers coat'));
  assert.notEqual(canon('early 30s'), canon('late thirties'));
});

test('articles: a singular clothing or mark value gets a or an; determined, numbered, possessive and plural values do not', () => {
  assert.equal(withArticle('dark green driver\'s coat worn open'), 'a dark green driver\'s coat worn open');
  assert.equal(withArticle('thin scar on her chin'), 'a thin scar on her chin');
  assert.equal(withArticle('a faded green raincoat'), 'a faded green raincoat');
  assert.equal(withArticle('an ear cuff'), 'an ear cuff');
  assert.equal(withArticle('2 scars'), '2 scars');
  assert.equal(withArticle('Julie\'s scar'), 'Julie\'s scar');
  assert.equal(withArticle('her left eyebrow scar'), 'her left eyebrow scar');
  assert.equal(withArticle('freckles'), 'freckles');
  assert.equal(withArticle('rain boots'), 'rain boots');
  assert.equal(withArticle('eyepatch'), 'an eyepatch');
});

test('write starts the loop first when none is running (same as graph_note)', async () => {
  const ctx = fakeCtx({ n: node('locations', 'Kitchen', {}), running: false });
  await tool.handler(ctx, { action: 'write', node: 'Kitchen', fields: { lighting: 'warm lamplight', interior_exterior: 'interior', description: 'a cramped room with yellow walls' } });
  assert.deepEqual(ctx.calls.map(c => c[0]), ['sa', 'status', 'start', 'note']);
  assert.equal(ctx.calls[3][2].text, LEAD + 'The light is warm lamplight. Kitchen is set inside. A cramped room with yellow walls.');
});

test('write maps prop fields into the prop text', async () => {
  const ctx = fakeCtx({ n: node('props', 'Satchel', {}) });
  await tool.handler(ctx, { action: 'write', node: 'Satchel', fields: { material: 'worn leather', details: 'a brass clasp' } });
  assert.equal(ctx.calls.find(c => c[0] === 'note')[2].text, LEAD + 'Satchel is made of worn leather. A brass clasp.');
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

test('receipt after applied: tells only what is in the story now (landed and not landed)', async () => {
  // The story after the note keeps the old coat and has no age: the scar is not on the node either, so it is written and not yet there.
  const ctx = fakeCtx({ n: lenaNoAge(), after: lenaNoAge(), running: true });
  await tool.handler(ctx, { action: 'write', node: 'Lena Voss', fields: { age: 'early 30s', wardrobe: 'dark green driver\'s coat worn open', marks: 'thin scar on her chin' } });
  const out = await tool.handler(ctx, { action: 'receipt', note_id: 'inbox_4' });
  assert.equal(out.status, 'applied');
  assert.deepEqual(out.landed, []);
  assert.deepEqual(out.not_landed, ['age early 30s', 'the outfit (dark green driver\'s coat worn open)', 'thin scar on her chin']);
  assert.equal(out.tell, 'Not in the story yet: age early 30s, the outfit (dark green driver\'s coat worn open) and thin scar on her chin. Want me to send those again?');
});

test('receipt after applied: a story that shows the new age, coat and scar reports all of them as saved', async () => {
  const after = node('characters', 'Lena Voss', { appearance: 'early 30s, sharp jaw, silver ear cuff, dark green driver\'s coat worn open; thin scar on her chin.' });
  const ctx = fakeCtx({ n: lenaNoAge(), after, running: true });
  await tool.handler(ctx, { action: 'write', node: 'Lena Voss', fields: { age: 'early 30s', wardrobe: 'dark green driver\'s coat worn open', marks: 'thin scar on her chin' } });
  const out = await tool.handler(ctx, { action: 'receipt', note_id: 'inbox_4' });
  assert.deepEqual(out.not_landed, []);
  assert.equal(out.tell, 'Saved: age early 30s, the outfit (dark green driver\'s coat worn open) and thin scar on her chin.');
});

test('receipt after applied with no record of the note: says so, claims nothing', async () => {
  const ctx = fakeCtx({ n: lena() });
  const out = await tool.handler(ctx, { action: 'receipt', note_id: 'inbox_99' });
  assert.deepEqual(out.landed, []);
  assert.deepEqual(out.not_landed, []);
  assert.equal(out.tell, 'I don\'t have the details for that note any more. Tell me what to write.');
});

test('the mapping has one writer per field and the sentences name no field', () => {
  assert.deepEqual(Object.keys(WRITE.cast), ['appearance', 'age', 'wardrobe', 'marks']);
  assert.equal(WRITE.location.interior_exterior('Kitchen', 'exterior'), 'Kitchen is set outside.');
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

test('description length is within the limit and the tool schema is closed', () => {
  assert.ok(tool.description.length <= 260, String(tool.description.length));
  assert.equal(tool.params.additionalProperties, false);
  assert.equal(typeof tool.handler, 'function');
});
