import {test} from 'node:test';
import assert from 'node:assert/strict';
import * as P from '../src/core/prompts/presets.js';

test('location step 1 draft is the spec sentence with name, style and contents filled',()=>{
  assert.equal(P.locationDraftPrompt({style_line:'Graphic noir, muted teal.', name:'THE LAST LIGHT BAR', contents:['jukebox','stairs','taps']}),
    'Graphic noir, muted teal. Dollhouse cutaway seen from exactly 90 degrees above: THE LAST LIGHT BAR, with the roof lifted off, satellite-map style orthographic projection, every wall perfectly straight and parallel to the image edges, the whole building fits inside the frame with margin. Contents: jukebox, stairs, taps. Neutral overcast light, no shadows, no people, plain white surround, no labels.');
});

test('location step 1 drops the contents sentence when there are no contents',()=>{
  const s = P.locationDraftPrompt({style_line:'', name:'ALLEY', contents:[]});
  assert.ok(!s.includes('Contents'));
  assert.ok(s.startsWith('Dollhouse cutaway seen from exactly 90 degrees above: ALLEY, with the roof lifted off'));
  assert.ok(s.endsWith('plain white surround, no labels.'));
});

test('location step 2 perspective is the spec sentence with name, contents and lighting',()=>{
  assert.equal(P.locationPerspectivePrompt({name:'THE LAST LIGHT BAR', contents:['jukebox','stairs'], lighting:'late evening warm practicals'}),
    'The reference image is a top-down floor plan of THE LAST LIGHT BAR. Render a perspective view at eye level inside this exact space, matching the floor plan\'s layout and object placement. jukebox, stairs. Crisp detail, rich real textures, late evening warm practicals, no people, no text.');
});

test('location step 2 without contents or lighting keeps the rest of the sentence',()=>{
  assert.equal(P.locationPerspectivePrompt({name:'ALLEY', contents:[], lighting:''}),
    'The reference image is a top-down floor plan of ALLEY. Render a perspective view at eye level inside this exact space, matching the floor plan\'s layout and object placement. Crisp detail, rich real textures, no people, no text.');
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
  const plain = P.locationPerspectivePrompt({name:'ALLEY', contents:[], lighting:''});
  assert.equal(P.locationPerspectivePrompt({name:'ALLEY', contents:[], lighting:'', styleMatch:true}),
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

test('cast turnaround keeps the head trio when there is no mark and the base gradient',()=>{
  assert.equal(P.castTurnaroundPrompt({style_line:'Graphic noir, muted teal.', name:'EVAN MERCER', look:'mid-40s, short dark hair, grey suit', mark:'none'}),
    'Graphic noir, muted teal. One 16:9 turnaround sheet of EVAN MERCER: mid-40s, short dark hair, grey suit. A · FRONT 9:16 · full body · neutral · white-grey gradient bg. B · BACK 9:16 · full body · neutral · white-grey gradient bg. C · ICON (3/4 face) 1:1 · head + shoulders · white. D · EYES close-up. E1 L-profile, E2 R-profile, E3 back of head.');
});

test('cast turnaround replaces the head trio with a mark close-up when the cast has a mark',()=>{
  const s = P.castTurnaroundPrompt({style_line:'', name:'RUTH', look:'older woman', mark:'scar across left eyebrow'});
  assert.ok(s.endsWith('E · close-up of the mark: scar across left eyebrow.'));
  assert.ok(!s.includes('L-profile'));
  assert.ok(s.includes('C · ICON (3/4 face) 1:1 · head + shoulders · white.'));
});

test('board edit prompt numbers each scene and quotes dialogue in the spec format',()=>{
  assert.equal(P.boardEditPrompt({frames:[
    {shot:'wide', action:'Evan slides the glass down the bar top', speaker:'EVAN', line:'Sit down.'},
    {shot:'close', action:'Mara looks at the door', speaker:'', line:''},
  ]}),
    'Edit image 1. Paint all 2 scenes into the cells of the template in ONE image, one scene per cell, in order. Scene 1 (wide): Evan slides the glass down the bar top. EVAN: "Sit down." Scene 2 (close): Mara looks at the door.');
});

test('board edit prompt accepts 1 to 6 frames and rejects 0 or 7',()=>{
  const f = {action:'a'};
  for (let n = 1; n <= 6; n++) assert.ok(P.boardEditPrompt({frames:Array(n).fill(f)}).includes(`Paint all ${n} scenes`));
  assert.throws(()=>P.boardEditPrompt({frames:[]}), /board_frames_out_of_range/);
  assert.throws(()=>P.boardEditPrompt({frames:Array(7).fill(f)}), /board_frames_out_of_range/);
});

test('board input order is template, cast, location, props, with the style as text',()=>{
  const r = P.boardInputOrder({template:'T', cast:['C1','C2'], location:'L', props:['P1'], style_line:'  Graphic noir, muted teal.  '});
  assert.deepEqual(r, {images:['T','C1','C2','L','P1'], style_sentence:'Graphic noir, muted teal.'});
});

test('board input order works without a location and with no props',()=>{
  assert.deepEqual(P.boardInputOrder({template:'T', cast:['C1']}), {images:['T','C1'], style_sentence:''});
  assert.throws(()=>P.boardInputOrder({cast:['C1']}), /board_template_required/);
});
