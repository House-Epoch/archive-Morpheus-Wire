import {test} from 'node:test';
import assert from 'node:assert/strict';
import * as P from '../src/core/prompts/presets.js';

test('location step 1 draft is the spec sentence with name, style and contents filled',()=>{
  assert.equal(P.locationDraftPrompt({style_line:'Graphic noir, muted teal.', name:'THE LAST LIGHT BAR', contents:['jukebox','stairs','taps']}),
    'Graphic noir, muted teal. Full-environment top-down orthographic map grounded in its continuous surrounding world and parent exterior — never an isolated floating room or cutout in empty space. Dollhouse cutaway seen from exactly 90 degrees above: THE LAST LIGHT BAR, with the roof lifted off, satellite-map style orthographic projection, every wall perfectly straight and parallel to the image edges, the whole building fits inside the frame with margin. Contents: jukebox, stairs, taps. Include all details of the entire environment inside and outside the perimeter so the location sits naturally within its surrounding area and parent environment, never floating in the middle of nowhere. Neutral overcast light, no shadows, no people, no labels.');
});

test('location step 1 drops the contents sentence when there are no contents',()=>{
  const s = P.locationDraftPrompt({style_line:'', name:'ALLEY', contents:[]});
  assert.ok(!s.includes('Contents'));
  assert.ok(s.startsWith(P.TOP_DOWN_ENV_PREFIX + ' Dollhouse cutaway seen from exactly 90 degrees above: ALLEY, with the roof lifted off'));
  assert.ok(s.endsWith(P.TOP_DOWN_SURROUND_APPENDIX));
});

test('location step 2 perspective is the spec sentence with name, contents and lighting',()=>{
  assert.equal(P.locationPerspectivePrompt({name:'THE LAST LIGHT BAR', contents:['jukebox','stairs'], lighting:'late evening warm practicals'}),
    'The reference image is a top-down floor plan of THE LAST LIGHT BAR. Render a perspective view at eye level inside this exact space, matching the floor plan\'s layout and object placement. jukebox, stairs. Crisp detail, rich real textures, late evening warm practicals, no people, no text.');
});

test('location step 2 without contents keeps the rest of the sentence, lighting included',()=>{
  assert.equal(P.locationPerspectivePrompt({name:'ALLEY', contents:[], lighting:'dusk light'}),
    'The reference image is a top-down floor plan of ALLEY. Render a perspective view at eye level inside this exact space, matching the floor plan\'s layout and object placement. Crisp detail, rich real textures, dusk light, no people, no text.');
});

test('location step 2 with no lighting drops the fragment and invents none (owner ruling 2026-11-11: a descriptive field never blocks)',()=>{
  for (const lighting of [undefined, null, '', '   ']) {
    const out = P.locationPerspectivePrompt({name:'ALLEY', contents:[], lighting});
    assert.match(out, /Crisp detail, rich real textures, no people, no text\./, String(lighting));
    assert.ok(!/undefined|null/.test(out));
  }
});

test('location step 3 is one static string that never takes arguments',()=>{
  const want = 'Edit image 2. Keep the dollhouse cutaway exactly the same: same layout, walls, objects and placement, seen from exactly 90 degrees above. Match quality to image 1: same texture, material detail, clarity and liveliness.';
  assert.equal(P.locationFinalPrompt(), want);
  assert.equal(P.LOCATION_FINAL_PROMPT, want);
  assert.deepEqual(P.LOCATION_FINAL_INPUTS, ['perspective', 'draft']);
});

test('round 2: no automatic drift analysis or top-down choice exists in the prompt layer',()=>{
  assert.equal(P.chooseLocationTopdown, undefined);
});

test('location step 2 with the style reference ends with the match line; without it the sentence is unchanged',()=>{
  const plain = P.locationPerspectivePrompt({name:'ALLEY', contents:[], lighting:'dusk light'});
  assert.equal(P.locationPerspectivePrompt({name:'ALLEY', contents:[], lighting:'dusk light', styleMatch:true}),
    plain + ' Match the art style, palette and rendering of image 2 exactly.');
});

test('location contents tags are the whole slice with every person and their actions stripped',()=>{
  const slice = {
    node: 'location_diner', name: 'Diner', interior_exterior: 'interior',
    description: 'A chrome diner with a long counter. Julie wipes the counter every night. Tall windows face the street.',
    cast: [{ name: 'Julie', role: 'waitress' }, { name: 'Marcus', role: 'cook' }],
    actions: ['Julie pours coffee', 'Marcus slams the grill'],
    fixtures: ['neon sign', { name: 'booth row', description: 'red vinyl booths. Marcus sits in the third one.' }],
    props: [{ name: 'jukebox', description: 'chrome, lit' }, { type: 'character', name: 'Julie' }],
    sublocations: [{ name: 'back kitchen', description: 'steel counters' }],
    layout_notes: 'Counter runs left to right. Julie stands behind it.',
  };
  const tags = P.locationContentsTags(slice);
  const text = tags.join(' | ');
  for (const gone of ['Julie', 'Marcus', 'pours', 'slams', 'wipes', 'sits', 'stands']) assert.ok(!text.includes(gone), gone);
  assert.ok(tags.includes('interior'));
  assert.ok(text.includes('chrome diner with a long counter'));
  assert.ok(text.includes('Tall windows face the street.'));
  assert.ok(text.includes('neon sign') && text.includes('booth row: red vinyl booths') && text.includes('jukebox: chrome, lit'));
  assert.ok(text.includes('back kitchen: steel counters'));
  assert.ok(text.includes('Counter runs left to right.'));
});

test('location contents with no cast keep the description and drop nothing else',()=>{
  assert.deepEqual(P.locationContentsTags({ interior_exterior: 'exterior', description: 'Alley behind the bar.', props: ['dumpster'] }),
    ['exterior', 'Alley behind the bar.', 'dumpster']);
});

test('grid shape follows cols = ceil(sqrt N), rows = ceil(N / cols) with white padding',()=>{
  assert.deepEqual(P.gridShape(1), {cols:1, rows:1, padding:0});
  assert.deepEqual(P.gridShape(2), {cols:2, rows:1, padding:0});
  assert.deepEqual(P.gridShape(4), {cols:2, rows:2, padding:0});
  assert.deepEqual(P.gridShape(5), {cols:3, rows:2, padding:1});
  assert.deepEqual(P.gridShape(6), {cols:3, rows:2, padding:0});
  assert.deepEqual(P.gridShape(9), {cols:3, rows:3, padding:0});
  assert.deepEqual(P.gridShape(16), {cols:4, rows:4, padding:0});
  assert.throws(()=>P.gridShape(0), /grid_states_required/);
});

test('prop base is text only: the preset prop sentence, the prop slice and the STYLE LINE, no image reference in the text',()=>{
  assert.equal(P.propBasePrompt({style_line:'Graphic noir, muted teal.', name:'REVOLVER', look:'six-shot, blued steel, walnut grip'}),
    'Graphic noir, muted teal. REVOLVER: six-shot, blued steel, walnut grip. One image, one 1:1 prop, isolated, 3/4 view, neutral studio light, plain white surround. No people, no text, no labels.');
  assert.ok(!P.propBasePrompt({style_line:'x', name:'K', look:'y'}).includes('image 2'));
});

test('prop state grid is an edit of image 1 only: the state deltas in cell order and the rows x cols',()=>{
  const s = P.propGridEditPrompt({name:'REVOLVER', states:['chrome','fired','rusted']});
  assert.ok(s.startsWith('Edit image 1. Image 1 is the only reference: the base prop REVOLVER.'));
  assert.ok(s.includes('2 columns by 2 rows of equal square cells'));
  assert.ok(s.includes('Cell 1 is the base exactly as in image 1.'));
  assert.ok(s.includes('in reading order: 2 chrome, 3 fired, 4 rusted.'));
  assert.ok(!s.includes('Leave the spare cells white.'), 'base + 3 states = 4 cells fill a 2x2 grid: no spare cell');
});

test('prop state grid with an odd cell count adds white padding and says so; no style image is named',()=>{
  const s = P.propGridEditPrompt({name:'KEY', states:['worn','bent']});
  assert.ok(s.includes('2 columns by 2 rows'));
  assert.ok(s.includes('Leave the spare cells white.'));
  assert.ok(!s.includes('image 2'));
});

// CAST STEP 1 (Story House 420:2381), verbatim: the sentences are the spec's, the [FIELDS] are filled, one spec line per line.
const CAST_HEAD = 'Image 1 is the template: follow its lines and panel borders exactly; do not move, redraw, add or change any line or border. Replace the grey mannequin in every panel with ONE character, EVAN MERCER, in exactly the same pose, framing, crop and scale as the mannequin in that panel, each panel filled edge to edge.';
const CAST_PANELS = [
  "Panel A (left): full-body FRONT view, the whole figure from head to feet, in the mannequin's pose and scale.",
  'Panel B (middle): full-body BACK view, the same pose and scale as A.',
  "Panel C (right, large): three-quarter bust icon, head and shoulders, in the mannequin's angle and framing.",
  "Panel D (top-right strip): close-up of both eyes, framed as the mannequin's eyes.",
  'Bottom-right strip: E1 left profile of the head, E2 right profile of the head (the mirror of E1), E3 back of the head.'];
const CAST_CELLS = [
  'Cell A (left): full-body FRONT view, standing, neutral pose, arms relaxed, head to feet inside the cell.',
  'Cell B (middle): full-body BACK view, same pose and same scale as A.',
  'Cell C (right, large): three-quarter face portrait, head and shoulders.',
  'Cell D (top-right strip): close-up of both eyes.',
  'Bottom-right strip: E1 left profile of the head, E2 right profile of the head, E3 back of the head.'];
const CAST_TAIL = "Same person, same face, same proportions and same wardrobe in every cell. Keep each panel's plain studio background. Even neutral studio light. No text, labels, numbers, borders or watermarks inside the cells.";
const CAST_PRINTS = 'Any print on clothing is invented: never a real band, brand or logo.';
const castFields = { style_line: 'Graphic noir, muted teal.', name: 'EVAN MERCER', appearance: 'mid-40s, short dark hair', age: '45', wardrobe: 'grey suit' };

test('cast turnaround is the verbatim CAST STEP 1 prompt with the graph fields filled (no mark, no photo)',()=>{
  assert.equal(P.castTurnaroundPrompt(castFields), [CAST_HEAD, 'Character: mid-40s, short dark hair. Age 45. Wearing grey suit.', ...CAST_PANELS, CAST_TAIL, CAST_PRINTS,
    'Match the art style, palette and rendering of image 2 exactly, never a face, body or person from it. Graphic noir, muted teal.'].join('\n'));
});

test('cast turnaround: the mark sentence appears only when there is a notable mark, in the strip position',()=>{
  const s = P.castTurnaroundPrompt({ ...castFields, mark: 'scar across left eyebrow' });
  assert.ok(s.includes('\nReplace the bottom-right strip with one close-up of scar across left eyebrow.\n'));
  assert.ok(s.indexOf('Replace the bottom-right strip') > s.indexOf('Bottom-right strip: E1'));
  assert.equal(P.castTurnaroundPrompt({ ...castFields, mark: 'none' }), P.castTurnaroundPrompt(castFields), '"none" is no mark');
  assert.ok(!P.castTurnaroundPrompt(castFields).includes('Replace the bottom-right strip'));
});

test('cast turnaround with a portrait: edit the template with the person from image 1, the portrait overriding the words',()=>{
  const s = P.castTurnaroundPrompt({ ...castFields, photo: true }).split('\n');
  assert.ok(s[0].startsWith('Edit image 2. Image 2 is a character reference sheet template:'));
  assert.ok(s[0].includes('Replace the grey mannequin in every panel with the person from image 1,'));
  assert.ok(s[1].startsWith('Image 1 is the identity reference: one real, specific person.'));
  assert.ok(s[1].includes('image 1 overrides any written description'));
  assert.ok(s[1].includes('Do not beautify, slim, age, de-age, average or genericise the face'));
  assert.equal(s[2], 'Match their build and weight as seen in image 1: do not make them leaner, taller, more muscular or more polished than they are.');
  assert.equal(s[3], 'Wearing grey suit.');
  assert.ok(s.includes(CAST_PRINTS));
  assert.equal(s.at(-1), 'Take only the colour palette and rendering from image 3, never a face, body or person. Graphic noir, muted teal.');
  assert.ok(!s.join(' ').includes('mid-40s'), 'no written look competes with the portrait');
});

test('cast turnaround with a portrait keeps the panels and the mark',()=>{
  const s = P.castTurnaroundPrompt({ ...castFields, photo: true, mark: 'scar across left eyebrow' });
  for (const panel of CAST_PANELS) assert.ok(s.includes(panel));
  assert.ok(s.includes('Replace the bottom-right strip with one close-up of scar across left eyebrow.'));
});

test('cast turnaround without a portrait keeps its words and names no identity image',()=>{
  const s = P.castTurnaroundPrompt(castFields);
  assert.ok(s.startsWith('Image 1 is the template:'));
  assert.ok(s.includes('Character: mid-40s, short dark hair.'));
  assert.ok(!s.includes('identity reference'));
});

test('board edit prompt pins each scene to its 2x2 quadrant with blank pure-white unused cells and 90% safe margin',()=>{
  assert.equal(P.boardEditPrompt({frames:[
    {shot:'wide', action:'Evan slides the glass down the bar top', speaker:'EVAN', line:'Sit down.'},
    {shot:'close', action:'Mara looks at the door', speaker:'', line:''},
  ]}),
    'Edit image, maintain guided cells, paint all 2 scenes into the 2×2 quadrant cells of image 1 in ONE image, one scene per quadrant cell, in order. Scene 1 — Cell 1 (top-left) (wide): Evan slides the glass down the bar top. Scene 2 — Cell 2 (top-right) (close): Mara looks at the door. Leave Cell 3 (bottom-left), Cell 4 (bottom-right) of the 2×2 grid completely blank pure white; never stretch 2 scenes across the full canvas or into a 1×2 layout. ' + P.BOARD_TAIL);
});

test('board edit prompt accepts 1 to 4 frames and rejects 0 or 5',()=>{
  const f = {action:'a'};
  for (let n = 1; n <= 4; n++) assert.ok(P.boardEditPrompt({frames:Array(n).fill(f)}).includes(`paint all ${n} scenes`));
  assert.ok(!P.boardEditPrompt({frames:Array(4).fill(f)}).includes('completely blank pure white'), '4 frames leave no unused cells');
  assert.ok(P.BOARD_TAIL.includes('90% safe margin'));
  assert.throws(()=>P.boardEditPrompt({frames:[]}), /board_frames_out_of_range/);
  assert.throws(()=>P.boardEditPrompt({frames:Array(5).fill(f)}), /board_frames_out_of_range/);
});

test('board input order is the cell guide, location, cast, props, with the style as text',()=>{
  const r = P.boardInputOrder({template:'T', cast:['C1','C2'], location:'L', props:['P1'], style_line:'  Graphic noir, muted teal.  '});
  assert.deepEqual(r, {images:['T','L','C1','C2','P1'], style_sentence:'Graphic noir, muted teal.'});
});

test('board input order works without a location and with no props',()=>{
  assert.deepEqual(P.boardInputOrder({template:'T', cast:['C1']}), {images:['T','C1'], style_sentence:''});
  assert.throws(()=>P.boardInputOrder({cast:['C1']}), /board_template_required/);
});

// AGE VARIANT (MEDIA_LOCKED §3): an edit of image 1 (the base sheet), the same cells and crops, the same person at the age.
test('age variant: an edit of image 1 with the same cells as the cast sheet, the person at the age, and no style image', () => {
  const s = P.identityVariantPrompt({ ...castFields, age: '70', style_line: 'Graphic noir, muted teal.' });
  assert.equal(s, ['Edit image, maintain guided cells, repaint the SAME person in image 1, EVAN MERCER, at age 70 in every cell, changing only the apparent age.',
    'Character: mid-40s, short dark hair. Age 70. Wearing grey suit.', ...CAST_CELLS, CAST_TAIL,
    'Keep the art style, palette and rendering of image 1 exactly. Graphic noir, muted teal.'].join('\n'));
  assert.ok(!s.includes('image 2') && !s.includes('image 3'), 'image 1 is the only image');
});

test('age variant: the notable mark goes to the strip, as on the cast sheet, and "none" is no mark', () => {
  const s = P.identityVariantPrompt({ ...castFields, age: '70', mark: 'scar across left eyebrow' });
  assert.ok(s.includes('\nReplace the bottom-right strip with one close-up of scar across left eyebrow.\n'));
  assert.equal(P.identityVariantPrompt({ ...castFields, age: '70', mark: 'none' }), P.identityVariantPrompt({ ...castFields, age: '70' }));
});

// LOCATION STATE (MEDIA_LOCKED §4): physical change only, an edit of the base top-down, no time of day.
test('location state: an edit of image 1 (the base top-down) that changes only the physical state, with no time of day', () => {
  const s = P.locationStatePrompt({ name: 'THE LAST LIGHT BAR', state: 'bar shutters nailed closed' });
  assert.equal(s, 'Edit image 1. Image 1 is the top-down dollhouse cutaway of THE LAST LIGHT BAR. Change only the physical state of the space: bar shutters nailed closed. Keep the layout, walls, objects and placement exactly as in image 1, seen from exactly 90 degrees above. Physical change only: no change of time of day, light, weather or people. No labels, plain white surround.');
  assert.ok(!s.includes('image 2'));
});

test('subtractDialogue subtracts explicit dialogue lines, voiceover asterisks, and quotes from time-point source', () => {
  const source = 'The glass door chimes. *The pale one has opened. Bring the ledger.* Mei steps over the threshold and says, "I came for the slip."';
  const dialogue = [
    { speaker: 'person_lin', line: 'The pale one has opened. Bring the ledger.', position: 'off_screen' },
    { speaker: 'person_mei', line: 'I came for the slip.', position: 'on_screen' },
  ];
  const cleaned = P.subtractDialogue(source, dialogue);
  assert.equal(cleaned, 'The glass door chimes. Mei steps over the threshold and says');
  assert.ok(!cleaned.includes('pale one'));
  assert.ok(!cleaned.includes('came for the slip'));
});
