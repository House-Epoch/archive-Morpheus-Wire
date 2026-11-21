// Node unit tests for the details panel markup (src/panel.ts), the owner's redesign ported from Cloud Studio. No browser.
// Run: node --test test/panel.test.mjs   (from display/graph-navigator; Node >= 22.13 strips the types)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { detailHtml, kindOf, nameOf, cleanAliases, rankMedia, splitLine, linesOf, passage, initials } from '../src/panel.ts';

const TP = 'TIME_POINT';
const graph = {
  timepoints: [
    { id: 'time_point_0001', index: 0, label: 'Neon alley at night', thumbnail_url: 'https://cdn.test/tp1.webp', props: { dialogue: ['Where were you?', "Out. Don't ask."] } },
    { id: 'time_point_0002', index: 1, label: 'time_point_0002' },
    { id: 'time_point_0003', index: 2, label: 'rooftop' },
  ],
  nodes: [
    { id: 'cast_mei', type: 'L4.CAST', label: 'Mei Lin', props: { age: 31, notes: 'build note', identities: [
      { name: 'Mei', is_base: false, icon_media_id: 'm_icon' }, { name: 'Mei (base)', is_base: true, sheet_media_id: 'm_sheet' }] },
      media: [
        { media_id: 'm_frame', thumbnail_url: 'https://cdn.test/frame.webp', role: 'frame', label: 'Frame', time_point: 'time_point_0003' },
        { media_id: 'm_profile', thumbnail_url: 'https://cdn.test/profile.webp', role: 'icon', label: 'Profile', section: 'profile' },
        { media_id: 'm_icon', thumbnail_url: 'https://cdn.test/icon.webp', role: 'icon', label: 'Icon' },
        { media_id: 'm_sheet', thumbnail_url: 'https://cdn.test/sheet.webp', role: 'sheet', label: 'Sheet' },
      ] },
    { id: 'cast_jun', type: 'L4.CAST', label: 'Jun' },
    { id: 'loc_alley', type: 'L4.LOCATION', label: 'Neon Alley', props: { mood: 'wet', parent: 'loc_city' } },
    { id: 'dlg_1', type: 'L6.DIALOGUE', label: '1. JUN Where were you?' },
    { id: 'dlg_2', type: 'L6.DIALOGUE', label: "2. MEI LIN (V.O.) Out. Don't ask." },
  ],
  edges: [
    { source: 'cast_mei', target: 'time_point_0001', kind: 'time_point' },
    { source: 'cast_mei', target: 'time_point_0003', kind: 'time_point' },
    { source: 'cast_jun', target: 'time_point_0001', kind: 'time_point' },
    { source: 'loc_alley', target: 'time_point_0001', kind: 'time_point' },
    { source: 'loc_alley', target: 'time_point_0002', kind: 'time_point' },
    { source: 'cast_mei', target: 'loc_alley', kind: 'visits' },
    { source: 'dlg_1', target: 'time_point_0001', kind: 'time_point' },
    { source: 'dlg_1', target: 'cast_jun', kind: 'spoken_by' },
    { source: 'dlg_2', target: 'time_point_0001', kind: 'time_point' },
    { source: 'dlg_2', target: 'cast_mei', kind: 'spoken_by' },
  ],
};
function view({ inView = i => i === 0, identity = null, open = [], script = null } = {}) {
  const nodes = new Map([...graph.timepoints.map(t => ({ ...t, type: TP, timeIndex: t.index })), ...graph.nodes].map(n => [n.id, n]));
  const links = new Map(), push = (a, l) => (links.get(a) ?? links.set(a, []).get(a)).push(l);
  for (const e of graph.edges) { push(e.source, { id: e.target, kind: e.kind, out: true }); push(e.target, { id: e.source, kind: e.kind, out: false }); }
  const ids = id => (links.get(id) ?? []).map(l => l.id);
  return { node: id => nodes.get(id), neighbours: ids, scoped: ids, links: id => links.get(id) ?? [], inView: tp => inView(tp.timeIndex), identity, open: new Set(open), script };
}
const parts = (over = {}) => ({ rename: null, confirm: '', identities: '', locked: false, ...over });
const node = id => view().node(id);
const text = html => html.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ');

test('plain words: kinds, names that are only ids, initials', () => {
  assert.equal(kindOf('L4.CAST'), 'Character');
  assert.equal(kindOf('TIME_POINT'), 'Time point');
  assert.equal(kindOf('L5.story_arc'), 'Story arc');
  assert.equal(nameOf(node('time_point_0002')), '');
  assert.equal(nameOf({ id: 'x', type: 'L4.LOCATION', label: 'loc_some_place' }), 'Location');
  assert.equal(nameOf(node('cast_mei')), 'Mei Lin');
  assert.equal(initials('Mei Lin (young)'), 'ML');
});

test('other names drop fragments of the main name and repeats, at most three', () => {
  assert.deepEqual(cleanAliases('Mei Lin', ['Mei', 'MEI LIN', 'The Ghost', 'the ghost', 'Dr. X', 'Lin', 'Wraith', 'Red']), ['The Ghost', 'Dr. X', 'Wraith', '+1 more']);
  assert.deepEqual(cleanAliases('Jun', []), []);
});

test('media rank: identity references (base look first), then profile, then the rest', () => {
  const ranked = rankMedia(node('cast_mei'));
  assert.deepEqual(ranked.map(m => m.media_id), ['m_sheet', 'm_icon', 'm_profile', 'm_frame']);
  assert.deepEqual(ranked.map(m => m.reference), [true, true, true, false]);
});

test('dialogue lines split into number, speaker and words; the time point lines settle the cut', () => {
  assert.deepEqual(splitLine("55. EVAN (V.O.) I'd never seen it", []), { n: 55, who: 'EVAN (V.O.)', text: "I'd never seen it" });
  assert.deepEqual(splitLine('3. MEI LIN Out. Do not', ['Out. Do not']), { n: 3, who: 'MEI LIN', text: 'Out. Do not' });
  const lines = linesOf(view(), node('time_point_0001'), 'cast_mei');
  assert.deepEqual(lines.map(l => [l.who, l.text, l.mine]), [['JUN', 'Where were you?', false], ['MEI LIN (V.O.)', "Out. Don't ask.", true]]);
});

test('a character: picture first, then name, other names, counts, media, time points, dialogue', () => {
  const identity = { names: [{ id: 'cast_mei', label: 'Mei Lin', timepoints: ['time_point_0001'] }, { id: 'cast_ghost', label: 'The Ghost', timepoints: ['time_point_0003'] }], areas: [], disguises: [] };
  const html = detailHtml(view({ identity }), node('cast_mei'), parts({ confirm: '<div data-merge-confirm></div>', identities: '<section data-identities></section>' }));
  const at = s => { const i = html.indexOf(s); assert.ok(i >= 0, s); return i; };
  // The base look's sheet leads; it is not repeated under Media.
  assert.match(html, /<figure class="mwp-hero is-cast"><img data-preview src="https:\/\/cdn\.test\/sheet\.webp" alt="Mei Lin preview">/);
  const gallery = html.slice(html.indexOf('data-media-gallery'), html.indexOf('aria-label="Time points"'));
  assert.doesNotMatch(gallery, /sheet\.webp/);
  assert.match(gallery, /icon\.webp/);
  assert.ok(at('mwp-hero') < at('mwp-title') && at('mwp-title') < at('Also known as The Ghost') && at('Also known as') < at('data-merge-confirm')
    && at('data-merge-confirm') < at('data-identities') && at('data-identities') < at('aria-label="Media"') && at('aria-label="Media"') < at('aria-label="Time points"')
    && at('aria-label="Time points"') < at('aria-label="Dialogue"'), 'section order');
  assert.match(text(html), /2 connections 2 time points/);
  assert.match(html, /<span class="mwp-tag">Reference<\/span><span>Icon<\/span>/);
  // Time point rows: the picture, else the label; each opens the time point; the in-view legend shows.
  assert.match(html, /data-node="time_point_0001" aria-label="Time point 1">\s*<img src="https:\/\/cdn\.test\/tp1\.webp"[^>]*><span class="mwp-tile-l"><b>1<\/b> Neon alley at night/);
  assert.match(html, /class="mwp-tile" data-node="time_point_0003"[^>]*>\s*<span class="mwp-tile-n">3<\/span><span class="mwp-tile-l">Rooftop/);
  assert.match(html, /mwp-legend/);
  // Dialogue as a script block, the open character's line marked.
  assert.match(html, /<div class="mwp-line is-self"><span class="mwp-who">MEI LIN \(V\.O\.\)<\/span><p>Out\. Don't ask\.<\/p>/);
  assert.match(html, /<div class="mwp-line"><span class="mwp-who">JUN<\/span><p>Where were you\?<\/p>/);
  // Script by name lists each name; details keep plain props only (never notes, identities or parents).
  assert.match(html, /Script by name/);
  assert.match(text(html), /Age 31/);
  assert.doesNotMatch(text(html), /build note|cast_|time_point_|m_sheet/);
});

test('a location without a picture gets a square monogram, its kind, links and details', () => {
  const html = detailHtml(view(), node('loc_alley'), parts());
  assert.match(html, /<div class="mwp-hero is-empty" aria-hidden="true"><span class="mwp-mono">NA<\/span><\/div>/);
  assert.match(html, /<p class="mwp-kind">Location<\/p>/);
  assert.match(html, /Connections in view/);
  assert.match(html, /data-node="cast_mei" title="Mei Lin">Mei Lin</);
  assert.match(text(html), /Mood wet/);
  assert.doesNotMatch(text(html), /loc_city|Parent/);
  // A time point whose label is only its id reads "Time point 2".
  assert.match(html, /<span class="mwp-tile-l is-quiet">Time point 2</);
});

test('the rename pencil, its form while busy, and its error', () => {
  const mei = node('cast_mei');
  assert.match(detailHtml(view(), mei, parts({ rename: { editing: false, busy: false, error: '' } })), /<div class="mwp-title-row"><h3 class="mwp-title">Mei Lin<\/h3><button type="button" data-rename-act="edit" aria-label="Rename Mei Lin"/);
  const busy = detailHtml(view(), mei, parts({ rename: { editing: true, busy: true, error: '' }, locked: true }));
  assert.match(busy, /data-rename-input aria-label="New name" maxlength="120" value="Mei Lin" readonly class="mwp-input"/);
  assert.match(busy, /data-rename-act="save" disabled class="mwp-btn is-primary">Saving…</);
  assert.match(busy, /data-rename-act="cancel" disabled class="mwp-btn">Cancel</);
  assert.match(busy, /data-mwp-act="close" disabled/, 'close waits while a save is in flight');
  const failed = detailHtml(view(), mei, parts({ rename: { editing: true, busy: false, error: 'Name <taken>' } }));
  assert.match(failed, /<p role="alert" class="mwp-error">Name &lt;taken&gt;<\/p>/);
  assert.doesNotMatch(failed, /" disabled /);
  assert.doesNotMatch(detailHtml(view(), mei, parts()), /data-rename-act/);
});

test('show all toggles cut long lists', () => {
  const many = { ...node('cast_mei'), media: Array.from({ length: 9 }, (_, i) => ({ media_id: 'f' + i, thumbnail_url: `https://cdn.test/f${i}.webp`, role: 'frame', label: 'Frame ' + i })) };
  const shut = detailHtml(view(), many, parts());
  assert.equal(shut.match(/data-media-id=/g).length, 6);
  assert.match(shut, /data-mwp-act="toggle" data-key="media">Show all 8</);
  const open = detailHtml(view({ open: ['media'] }), many, parts());
  assert.equal(open.match(/data-media-id=/g).length, 8);
  assert.match(open, /data-key="media">Show less</);
});

test('script text: hidden until asked, then fetched, grouped, and failures said plainly', () => {
  const identity = { names: [{ id: 'cast_mei', label: 'Mei Lin', timepoints: ['time_point_0001', 'time_point_0002', 'time_point_0003'] }], areas: [], disguises: [] };
  const asked = [];
  const source = (texts, failed = []) => ({ text: id => texts[id], waiting: () => false, failed: id => failed.includes(id), want: ids => asked.push(...ids) });
  assert.doesNotMatch(detailHtml(view({ identity }), node('cast_mei'), parts()), /Show script/, 'no script without the host option');
  assert.match(detailHtml(view({ identity, script: source({}) }), node('cast_mei'), parts()), /data-key="src:cast_mei" aria-expanded="false">Show script</);
  const loading = detailHtml(view({ identity, script: source({}), open: ['src:cast_mei'] }), node('cast_mei'), parts());
  assert.deepEqual(asked, ['time_point_0001', 'time_point_0002', 'time_point_0003']);
  assert.match(loading, /role="status">Loading…/);
  const got = detailHtml(view({ identity, script: source({ time_point_0001: 'Rain hits the alley', time_point_0002: 'and she runs.', time_point_0003: 'roof wind' }), open: ['src:cast_mei'] }), node('cast_mei'), parts());
  assert.match(got, /data-node="time_point_0001">1–3<\/button>Rain hits the alley and she runs\. roof wind…/);
  const failed = detailHtml(view({ identity, script: source({}, ['time_point_0001', 'time_point_0002', 'time_point_0003']), open: ['src:cast_mei'] }), node('cast_mei'), parts());
  assert.match(failed, /role="alert">The script could not be loaded\./);
  assert.equal(passage(['the end']), '…the end…');
});

test('provenance shows as a badge next to the kind, and not again as a property', () => {
  for (const [provenance, label] of [['evidence', 'Evidence'], ['inferred', 'Inferred']]) {
    const html = detailHtml(view(), { id: 'wardrobe_coat', type: 'L6.WARDROBE', label: 'Red raincoat', props: { provenance, appearance: 'red' } }, parts());
    assert.match(html, new RegExp(`<p class="mwp-kind">Wardrobe <span class="mwp-tag" data-provenance="${provenance}">${label}</span></p>`));
    assert.ok(!/provenance/i.test(text(html)), 'the badge is the only place provenance shows');
  }
  assert.ok(!/data-provenance/.test(detailHtml(view(), node('cast_jun'), parts())), 'no badge without provenance');
});

test('a person shows folded Inner life, Narrator and Perspective sections only when present', () => {
  const evan = { id: 'cast_evan', type: 'L4.CAST', label: 'Evan', props: {
    interior: [{ backstory: 'Raised by his aunt', hides: 'The debt', believes: 'He can fix it', fears: 'Being found out', time_points: ['time_point_0001', 'time_point_0003'], provenance: 'inferred' }],
    narrator: [{ mode: 'first person, looking back', time_points: ['time_point_0002'], provenance: 'evidence' }],
    perspective: [{ how: 'Close on his hands', time_points: [], provenance: 'inferred' }] } };
  const html = detailHtml(view(), evan, parts()), t = text(html);
  assert.match(html, /aria-label="Inner life"/);
  assert.match(t, /Backstory Raised by his aunt Hides The debt Believes He can fix it Fears Being found out Time points 1–3 \(2\)/);
  assert.match(t, /Narrator Mode first person, looking back Time point 2/);
  assert.match(t, /Perspective How Close on his hands/);
  const bare = detailHtml(view(), { ...evan, props: { interior: [], narrator: [{}] } }, parts());
  assert.doesNotMatch(bare, /Inner life|aria-label="Narrator"|aria-label="Perspective"/);
  assert.doesNotMatch(detailHtml(view(), node('cast_jun'), parts()), /Inner life/);
});

test('a wearer panel lists each outfit once under Outfits: its picture and name, the card opening it; none stay in Media', () => {
  const v = view();
  const outfit = { id: 'wardrobe_mei_coat', type: 'L4.WARDROBE', label: 'Navy coat' };
  const nodes = v.node;
  v.node = id => id === outfit.id ? outfit : nodes(id);
  const mei = { ...node('cast_mei'), media: [...node('cast_mei').media,
    { media_id: 'm_coat_icon', thumbnail_url: 'https://cdn.test/coat-icon.webp', role: 'state', slot: 'state_icon', label: 'Navy coat', section: 'appearance', source_node: outfit.id },
    { media_id: 'm_coat_sheet', thumbnail_url: 'https://cdn.test/coat-sheet.webp', role: 'state', slot: 'wardrobe', label: 'Navy coat', section: 'appearance', source_node: outfit.id }] };
  const html = detailHtml(v, mei, parts());
  const [mediaPart, lookPart] = html.split('aria-label="Outfits"');
  assert.ok(lookPart, 'an Outfits section');
  assert.ok(!mediaPart.slice(mediaPart.indexOf('aria-label="Media"')).includes('coat-'), 'outfit pictures are not repeated under Media');
  const looks = lookPart.split('</section>')[0];
  assert.match(looks, /<span class="mwp-n">1<\/span>/, 'one card per outfit, not one per picture');
  assert.match(looks, /coat-icon\.webp/);
  assert.doesNotMatch(looks, /coat-sheet\.webp/, 'the other pictures stay in the outfit panel');
  assert.match(looks, /<button type="button" class="mwp-look" data-node="wardrobe_mei_coat" aria-label="Open Navy coat">/);
  assert.match(looks, /<span><span class="mwp-look-name">Navy coat<\/span><span class="mwp-go" aria-hidden="true">›<\/span><\/span>/, 'named (its own element, so a long name ellipsizes), with the same chevron as other openable rows');
  assert.doesNotMatch(text(lookPart.split('</section>')[0]), /wardrobe_|m_coat/, 'no ids in the words');
});
