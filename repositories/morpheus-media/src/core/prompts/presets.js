// Preset prompts for the reference and storyboard steps. Source of truth: Figma section 413:2401, extracted to
// _audit/logs/figma-spec-413-2401.txt. Each export quotes its spec line; the wording is kept verbatim and only the
// [PLACEHOLDERS] are filled from arguments. Where the spec has no full sentence (prop grid, cast sheet, board edit),
// the function is composed from the spec's own fragments and says so in its comment (INFERRED).

const clean = s => String(s ?? '').trim();
// Falsy parts (0, false, '') are optional fragments and drop out before they can print as text.
const join = (...parts) => parts.filter(Boolean).map(clean).filter(Boolean).join(' ');
const tags = list => (list || []).map(clean).filter(Boolean).join(', ');

// Spec 168:2299, line 374, "STEP 1 · TOP-DOWN DRAFT · 16:9 · text only":
//   "PROMPT [STYLE LINE] + Dollhouse cutaway seen from exactly 90 degrees above: [LOCATION NAME], with the roof lifted off,
//    satellite-map style orthographic projection, every wall perfectly straight and parallel to the image edges, the whole
//    building fits inside the frame with margin. Contents: [GRAPH CONTENTS TAGS]. Neutral overcast light, no shadows, no
//    people, plain white surround, no labels."
// INFERRED: the spec's "+" joins the style line to the prompt; it is a space here, not a literal "+".
// INFERRED: with no contents, the "Contents: ." sentence is dropped rather than left empty.
// EXPLORATION (EJ 2026-10-27): when the person picked an exploration picture of the place, it is image 1 and the sentence after the
// style line says so. Without it the prompt is the text-only draft above, unchanged.
export const TOP_DOWN_ENV_PREFIX = 'Full-environment top-down orthographic map grounded in its continuous surrounding world and parent exterior — never an isolated floating room or cutout in empty space.';
export const TOP_DOWN_SURROUND_APPENDIX = 'Include all details of the entire environment inside and outside the perimeter so the location sits naturally within its surrounding area and parent environment, never floating in the middle of nowhere. Neutral overcast light, no shadows, no people, no labels.';

export function locationDraftPrompt({ style_line, name, contents = [], parent_contents = [], exploration = false, grounding = 0 }) {
  const first = exploration ? 2 : 1, last = first + grounding - 1;
  const c = tags(contents);
  const p = tags(parent_contents);
  return join(style_line,
    exploration && 'Use image 1, the place the person chose, as the visual reference: preserve its recognisable layout and style, and redraw it as this top-down view.',
    grounding > 0 && `${grounding === 1 ? `Image ${first} is a grounding render` : `Images ${first}–${last} are grounding renders`} of this place${grounding === 3 ? ' (top-down, then left and right perspective views)' : ''}: match their layout, structure and proportions exactly; take no colour, style or lighting from them.`,
    grounding > 0 && HOLD_GEOMETRY,
    TOP_DOWN_ENV_PREFIX,
    `Dollhouse cutaway seen from exactly 90 degrees above: ${clean(name)}, with the roof lifted off, satellite-map style orthographic projection, every wall perfectly straight and parallel to the image edges, the whole building fits inside the frame with margin.`,
    c && `Contents: ${c}.`,
    p && `Surrounding parent environment outside perimeter: ${p}.`,
    TOP_DOWN_SURROUND_APPENDIX);
}

// Spec 168:2304, line 379, "STEP 2 · PERSPECTIVE = ICON · 1:1 · input: STEP 1":
//   "PROMPT The reference image is a top-down floor plan of [LOCATION NAME]. Render a perspective view at eye level inside
//    this exact space, matching the floor plan's layout and object placement. [GRAPH CONTENTS TAGS]. Crisp detail, rich
//    real textures, [LIGHTING], no people, no text."
// INFERRED: an empty contents list drops that fragment; the rest of the sentence stays verbatim.
// LIGHTING is required (Nik, morning prep): a missing lighting is refused (preset_field_missing), never dropped and never
// defaulted. The route gate (route-prompts.js PRESET_FIELDS) refuses it first; this guard keeps the function honest on its own.
// Round 2: image 2 is the STYLE REFERENCE, so the step 2 prompt ends with the match line (styleMatch). Used by the location
// icon and by a sub-location's own step 2 (its input is the parent's step 1 draft).
export const STYLE_MATCH_LINE = 'Match the art style, palette and rendering of image 2 exactly.';
// A location with a world: its render is edited into the real place. Found on the bench (logs/location-bench): a painted draft or style
// picture sent as an equal second image costs the geometry. A look-only picture after the render, the exploration picture the person
// picked or else the style picture, is told it changes no position, size or framing (benched in evidence/quick-wins/2-location-look).
const WORLD_KEEP = 'every wall, opening, pillar, stair, bed, table and other object, with its same outline, size and position';
const WORLD_ONLY = 'Each shape in the blockout becomes the real thing in the same place, and the only large objects in the place are the ones in the blockout.';
const WORLD_DETAIL = 'real materials on every surface, plants growing inside any beds, small things resting on the tabletops. Open floor stays open floor: put nothing new standing on it, and add no new pillar, furniture, bed, plant, wall or opening.';
// A description or lighting sits mid-sentence here, so its own closing mark comes off.
const worldPhrase = text => clean(text).replace(/[\s.,;:]+$/, '');
const worldItems = items => (clean(items) ? 'The things in it: ' + clean(items) + '.' : '');
// The place's era, architecture and scene looks, read from its tags by the labels Story Atom and locationContentsTags give them.
const LOOK_TAG = /^(?:Architecture|Era|Scene look): /;
export const worldLook = contents => [...new Set((contents ?? []).map(c => worldPhrase(c)).filter(c => LOOK_TAG.test(c)))].map(c => c + '.').join(' ');
// What image 2 is, when a look picture is sent: the style line before it then names a picture that is really there.
const LOOK_PICTURE = Object.freeze({ exploration: "the person's chosen picture of this place", style: 'the style reference picture' });
const worldReference = reference => LOOK_PICTURE[reference]
  && `Image 2 is ${LOOK_PICTURE[reference]} and carries that look: take only its materials, colours, mood and light. It changes no position, size or framing in image 1.`;

export function worldTopDownPrompt({ name, description, items, style_line, look = '', reference = null, perspective = false }) {
  return join(`Edit image 1. Image 1 is a plain 3D blockout of ${clean(name)} seen straight down from above with the roof off${worldPhrase(description) ? ': ' + worldPhrase(description) : ''}. Repaint it as a real overhead photograph of that place in even overcast light.`, look, style_line,
    !perspective && worldReference(reference),
    `Keep exactly: the camera, framing and straight-down view; ${WORLD_KEEP}. ${WORLD_ONLY}`,
    `Detail goes on and in what is already there: ${WORLD_DETAIL} Outside the walls, plain ground only.`,
    worldItems(items),
    perspective && 'Image 2 is the same place seen from inside and carries that look: take only its materials, colours and plants from it. It changes no position, size or framing in image 1.',
    'No people. No readable words or letters anywhere: signs, screens, flyers, posters and shirts stay blank or show plain shapes.');
}

export function worldPerspectivePrompt({ name, description, items, lighting, style_line, look = '', reference = null }) {
  return join(`Edit image 1. Image 1 is a plain 3D blockout of the inside of ${clean(name)}${worldPhrase(description) ? ': ' + worldPhrase(description) : ''}${worldPhrase(lighting) ? ', ' + worldPhrase(lighting) : ''}. Repaint it as a real photographed place.`, look, style_line, worldReference(reference),
    `Keep exactly: the camera position, lens and perspective; ${WORLD_KEEP} and distance from the camera. ${WORLD_ONLY}`,
    `Detail goes on and in what is already there: ${WORLD_DETAIL}`,
    worldItems(items),
    'No people. No readable words or letters anywhere: signs, screens, flyers, posters and shirts stay blank or show plain shapes.');
}

// A grounding render is the space's real geometry, so the painter is told to hold to it, not take it as inspiration.
const HOLD_GEOMETRY = 'Treat that render as exact geometry, not inspiration: the same walls, openings, objects, sizes and positions, from the same viewpoint. Add, remove, move or resize nothing; paint only surfaces, materials and light onto what is already there.';

// Lighting is optional text (owner ruling 2026-11-11: a missing descriptive field warns, never blocks): without it the fragment drops out.
export function locationPerspectivePrompt({ name, contents = [], lighting, styleMatch = false, grounded = false }) {
  const c = tags(contents);
  return join(`The reference image is a top-down floor plan of ${clean(name)}.`,
    "Render a perspective view at eye level inside this exact space, matching the floor plan's layout and object placement.",
    grounded && 'Image 3 is a plain grounding render from inside this same space. Keep its camera position and where everything stands. Take no colour or style from it, and do not draw its tags or text.',
    grounded && HOLD_GEOMETRY,
    c && `${c}.`,
    'Crisp detail, rich real textures,',
    clean(lighting) && `${clean(lighting)},`,
    'no people, no text.',
    styleMatch && STYLE_MATCH_LINE);
}

// [GRAPH CONTENTS TAGS] (round 2, Nik): the FULL Story Atom location slice (node + description, sub-locations, props and
// objects, fixtures, layout notes, interior|exterior) with ALL people and cast and their actions stripped.
// Structural strip: any key naming people or actions is dropped, and any item typed as a person is dropped.
// Text strip (INFERRED heuristic): a sentence of a remaining text that names a cast member is dropped too.
// Only the slice's own location fields are read (description, fixtures, props, objects, sub-locations, layout notes,
// interior_exterior); cast, people and action keys are never read, so they never reach the tags.
const PERSON_TYPES = new Set(['person', 'character', 'cast', 'actor', 'people', 'identity']);
const castNames = slice => {
  const names = [];
  for (const k of ['cast', 'people', 'characters', 'performers', 'actors']) {
    for (const p of [].concat(slice?.[k] ?? [])) names.push(typeof p === 'string' ? p : clean(p?.name));
  }
  return names.map(clean).filter(Boolean);
};
// Drop the sentences that name anyone in the cast (their actions are sentences about them).
const dropPeopleSentences = (text, names) => {
  if (!names.length) return clean(text);
  return clean(String(text ?? '').split(/(?<=[.!?])\s+/).filter(s => !names.some(n => s.toLowerCase().includes(n.toLowerCase()))).join(' '));
};
export function locationContentsTags(slice = {}) {
  const names = castNames(slice);
  const keep = v => !(v && typeof v === 'object' && PERSON_TYPES.has(clean(v.type ?? v.kind).toLowerCase()));
  const text = v => {
    if (typeof v === 'string') return dropPeopleSentences(v, names);
    if (!v || typeof v !== 'object') return '';
    return [v.name, v.description, v.state, v.notes].map(x => dropPeopleSentences(x, names)).filter(Boolean).join(': ');
  };
  const list = key => [].concat(slice[key] ?? []).filter(keep).map(text).filter(Boolean);
  const kind = clean(slice.interior_exterior ?? slice.type).toLowerCase();
  const parentItems = [].concat(
    slice.parent_slice?.parents ?? [],
    slice.parent_slice?.surrounding ?? [],
    slice.parents ?? [],
    slice.parent && typeof slice.parent === 'object' ? [slice.parent] : [],
    slice.surrounding ?? [],
    slice.environment ?? []
  ).filter(keep).map(p => {
    const t = text(p);
    return t ? `Surrounding parent environment: ${t}` : '';
  }).filter(Boolean);
  const out = [
    kind === 'interior' || kind === 'exterior' ? kind : '',
    dropPeopleSentences(slice.description, names),
    dropPeopleSentences(slice.appearance, names),
    ...list('fixtures'),
    ...[['Architecture', slice.architecture], ['Era', slice.era], ['Weather', slice.weather]].map(([label, v]) => (dropPeopleSentences(v, names) ? `${label}: ${dropPeopleSentences(v, names)}` : '')),
    ...[].concat(slice.scene_looks ?? []).filter(l => l && typeof l === 'object').map(l => [l.look, l.lighting && `lit ${clean(l.lighting)}`, l.weather].map(x => dropPeopleSentences(x, names)).filter(Boolean).join(', ')).filter(Boolean).map(l => `Scene look: ${l}`),
    ...list('props'),
    ...list('objects'),
    ...list('sublocations'),
    ...list('sub_locations'),
    dropPeopleSentences(slice.layout_notes ?? slice.layout, names),
    ...parentItems,
  ].map(clean).filter(Boolean);
  return [...new Set(out)];
}

// Prop base (round 2): TEXT ONLY, Seedream 5 Flash. The preset prop prompt, the prop slice (look) and the STYLE LINE; no
// template, no style image. INFERRED: the spec file gives the prop section as a summary; the wording is composed from the
// same fragments as the earlier grid prompt, and is not yet checked against the Story House prop text (node 168:2311).
export function propBasePrompt({ style_line, name, look, photo = false }) {
  if (photo) return join('Edit image 1. Keep the exact product geometry, proportions, brand marks, label typography, and industrial design from image 1.', style_line, nameLook(name, look), 'One image, one 1:1 prop, isolated, 3/4 view, neutral studio light, plain white surround. No people.');
  return join(style_line,
    nameLook(name, look),
    'One image, one 1:1 prop, isolated, 3/4 view, neutral studio light, plain white surround.',
    'No people, no text, no labels.');
}

/**
 * Product hero (audit #10): the showcase still. The product input, when one is given, is the truth: its geometry,
 * proportions, brand marks and label typography are never redesigned. Selling points are shown, never lettered
 * onto the picture.
 */
export function productHeroPrompt({ name = '', look = '', scene = '', selling_points = [], style_line = '' }) {
  const points = (Array.isArray(selling_points) ? selling_points : [selling_points]).map(clean).filter(Boolean);
  return join(style_line,
    'One product showcase hero image: exactly the product shown, never redesign it - same geometry, proportions, materials, brand marks and label typography.',
    nameLook(name, look),
    clean(scene) && `Setting: ${clean(scene)}.`,
    points.length && `Show, do not write: ${points.join('; ')}.`,
    'The product is the hero: large in frame, sharp, commercially lit, nothing covering or distorting it. No invented text, logos or packaging claims.');
}

/**
 * Music video clip (audit #10): performance and rhythm lead; dialogue and plot do not. The frozen clip prompt
 * still comes from the board - this preset is the direct-route prompt for a caller-named music-video generation.
 */
export function musicVideoPrompt({ performance = '', beat = '', motif = '', style_line = '' }) {
  return join(style_line,
    'Music video clip: performance energy over plot, cuts and camera moves on the beat.',
    clean(performance),
    clean(beat) && `Rhythm: ${clean(beat)}.`,
    clean(motif) && `Repeating visual motif: ${clean(motif)}.`);
}

// Prop state grid (round 2): an EDIT of the base; image 1 = the base is the ONLY image, no style image. The prompt lists the
// state deltas and the rows x cols. INFERRED (see propBasePrompt). Cell 1 is the base unchanged; states follow in order.
export function propGridEditPrompt({ name, states = [] }) {
  const { cols, rows, padding } = gridShape(states.length + 1);
  const deltas = states.map((s, i) => `${i + 2} ${clean(s)}`);
  return join('Edit image 1. Image 1 is the only reference: the base prop ' + clean(name) + '.',
    `Lay out ${cols} columns by ${rows} rows of equal square cells on one white canvas, each cell the same prop, the same view and the same scale.`,
    'Cell 1 is the base exactly as in image 1.',
    deltas.length && `Change only the physical state in each following cell, in reading order: ${deltas.join(', ')}.`,
    padding && 'Leave the spare cells white.',
    'Isolated, 3/4 view, no people, no text, no labels.');
}

// Spec 168:2309, line 384, "STEP 3 · FINAL TOP-DOWN · 16:9 · image 1 = STEP 2, image 2 = STEP 1 · STATIC PROMPT":
//   "PROMPT Edit image 2. Keep the dollhouse cutaway exactly the same: same layout, walls, objects and placement, seen from
//    exactly 90 degrees above. Match quality to image 1: same texture, material detail, clarity and liveliness."
// Spec line 385 RULES: "Step 3 prompt never changes." So this is a constant, never filled.
export const LOCATION_FINAL_PROMPT = 'Edit image 2. Keep the dollhouse cutaway exactly the same: same layout, walls, objects and placement, seen from exactly 90 degrees above. Match quality to image 1: same texture, material detail, clarity and liveliness.';
// Spec line 382: image 1 = STEP 2 (perspective), image 2 = STEP 1 (draft).
export const LOCATION_FINAL_INPUTS = Object.freeze(['perspective', 'draft']);
export function locationFinalPrompt() { return LOCATION_FINAL_PROMPT; }

// LOCATION STATE (MEDIA_LOCKED §4, Nano Banana 2.1): "States: physical change only, edit of base top-down, pinned to time
// points. Time of day is NOT a state." Image 1 = the base top-down (the only image). The prompt names the physical change and
// forbids any other change, time of day included. INFERRED: the wording is composed from the §4 rule and the step 3 sentence.
export function locationStatePrompt({ name, state }) {
  return join(`Edit image 1. Image 1 is the top-down dollhouse cutaway of ${clean(name)}.`,
    `Change only the physical state of the space: ${clean(state)}.`,
    'Keep the layout, walls, objects and placement exactly as in image 1, seen from exactly 90 degrees above.',
    'Physical change only: no change of time of day, light, weather or people.',
    'No labels, plain white surround.');
}

// Round 2 (Nik): NO automatic drift analysis or fallback. The person may choose to keep step 1 as the top-down; that is an
// explicit link (preset-links.js keepDraftAsTopdown), never a computed choice.

// Spec 168:2385-2424 and sticky 168:2425: "cols = ceil(√N) · rows = ceil(N ÷ cols) · canvas = cols × rows squares";
// "pads with white cells so the cut lines stay exact".
export function gridShape(n) {
  if (!Number.isInteger(n) || n < 1) throw new Error('grid_states_required');
  const cols = Math.ceil(Math.sqrt(n));
  const rows = Math.ceil(n / cols);
  return { cols, rows, padding: cols * rows - n };
}

// THE GUIDE EDIT PRESET (EJ 2026-10-26): every prompt that paints onto a guide (guides.js: the cast sheet, an age variant of a sheet,
// a storyboard's cell guide) opens with this, then the route's own prompt. Image 1 is the guide; its cells and lines stay put.
export const GUIDE_EDIT = 'Edit image, maintain guided cells,';
// Image regeneration (Nik 2026-11-03): the first words are always "Edit image"; everything after says what to change and how to correct it.
export function imageEditPrompt(change) {
  const said = clean(change).replace(/^edit image[\s,:.-]*/i, '');
  if (!said) throw new Error('change_required');
  return `Edit image, ${said}`;
}

// Spec 420:2381 (CAST STEP 1), verbatim, filled from the graph. Source: _media/runs/spec-round2-verbatim.md.
// The bracketed fields are CHARACTER NAME, APPEARANCE, AGE, WARDROBE, NOTABLE MARK (optional, with its own sentence) and the
// project's STYLE LINE. Each sentence of the spec is one line. The photo line is added only when image 3 (the person's
// own photo) is sent, and goes straight after the character line.
const CAST_MARK_SENTENCE = 'Replace the bottom-right strip with one close-up of';
// A supplied portrait is the person (Nik, bench of 2026-11-05, logs/board-bench/cast_identity): it goes first, it overrides the words,
// and only colour and rendering come from the style picture, which can show a person of its own who would otherwise take over the sheet.
const CAST_IDENTITY = 'Image 1 is the identity reference: one real, specific person. This sheet must show that exact person and nobody else, and image 1 overrides any written description of how they look. Keep identical: face shape, jawline and chin, cheekbones, forehead, nose shape and width, lip shape, eye shape, colour and spacing, brows, ears, hairline, hair colour, texture and length, facial hair, skin tone, skin texture, moles and marks, apparent age and body build. Anyone who knows this person must recognise them instantly in every panel and from every angle. Do not beautify, slim, age, de-age, average or genericise the face, and do not invent a similar-looking person. Take only the person from image 1: not the clothing, pose, expression, lighting, background or any lettering in it.';
const CAST_BUILD = 'Match their build and weight as seen in image 1: do not make them leaner, taller, more muscular or more polished than they are.';
const CAST_PRINTS = 'Any print on clothing is invented: never a real band, brand or logo.';
// The cell lines of the reference sheet, shared by the cast sheet and its age variants (the same cells, the same crops).
const SHEET_CELLS = [
  'Cell A (left): full-body FRONT view, standing, neutral pose, arms relaxed, head to feet inside the cell.',
  'Cell B (middle): full-body BACK view, same pose and same scale as A.',
  'Cell C (right, large): three-quarter face portrait, head and shoulders.',
  'Cell D (top-right strip): close-up of both eyes.',
  'Bottom-right strip: E1 left profile of the head, E2 right profile of the head, E3 back of the head.',
];
const SHEET_TAIL = "Same person, same face, same proportions and same wardrobe in every cell. Keep each panel's plain studio background. Even neutral studio light. No text, labels, numbers, borders or watermarks inside the cells.";
// The cast sheet's own panel lines (client spec, mannequin template): each panel names the mannequin pose it takes over.
const CAST_PANELS = [
  "Panel A (left): full-body FRONT view, the whole figure from head to feet, in the mannequin's pose and scale.",
  'Panel B (middle): full-body BACK view, the same pose and scale as A.',
  "Panel C (right, large): three-quarter bust icon, head and shoulders, in the mannequin's angle and framing.",
  "Panel D (top-right strip): close-up of both eyes, framed as the mannequin's eyes.",
  'Bottom-right strip: E1 left profile of the head, E2 right profile of the head (the mirror of E1), E3 back of the head.',
];
// A field as one sentence: its own closing stop kept, never doubled (a description that ends in a period read "..").
const sentence = v => clean(v).replace(/[\s.]+$/, '') + '.';
// A prop's name and look; with no look given the name stands alone.
const nameLook = (name, look) => (clean(look) ? `${clean(name)}: ${clean(look)}.` : `${clean(name)}.`);
const notableMark = mark => (clean(mark) && clean(mark) !== 'none' ? clean(mark) : null);
// GROUP SHEET (Nik 2026-11-05: one sheet per group): a cast entry of several people fills every panel with all of them, inside the
// template's own lines, so the crops still fall where the guide puts them. One person keeps the sheet above, word for word.
const groupPanels = n => [
  `Panel A (left): all ${n} of them, full-body FRONT view, standing side by side, every figure from head to feet.`,
  'Panel B (middle): all of them, full-body BACK view, in the same order and scale as A.',
  'Panel C (right, large): head and shoulders of all of them together, in three-quarter view.',
  'Panel D (top-right strip): the eyes of each of them, side by side.',
  'Bottom-right strip: E1 their heads in left profile, E2 in right profile, E3 the backs of their heads.',
];
const groupTail = n => `The same ${n} people in every panel and in the same order, each keeping their own face, build and clothes. Fit all of them inside each panel's lines: never add a row, a panel or a line. Keep each panel's plain studio background. Even neutral studio light. No text, labels, numbers, borders or watermarks inside the cells.`;
// The descriptive cast fields are optional (owner ruling 2026-11-11): a field the graph does not give drops out of its sentence.
const castWords = (appearance, age, wardrobe, agesWord = 'Age') => [clean(appearance) && sentence(appearance), clean(age) && `${agesWord} ${clean(age)}.`, clean(wardrobe) && `Wearing ${sentence(wardrobe)}`].filter(Boolean).join(' ');
// The look line: the STYLE REFERENCE picture (image n) carries the look when it is sent; the style line is text after it. With no
// picture (none confirmed yet) only the style line, if any, is said, and no image number that is not there is named.
const styleTail = (style_image, n, style_line, photo = false) => (style_image === false ? clean(style_line)
  : (photo ? `Take only the colour palette and rendering from image ${n}, never a face, body or person.` : `Match the art style, palette and rendering of image ${n} exactly, never a face, body or person from it.`) + (clean(style_line) ? ' ' + clean(style_line) : ''));
export function castTurnaroundPrompt({ style_line, name, appearance, age, wardrobe, mark, photo = false, people, style_image = true }) {
  const notable = notableMark(mark);
  const group = Number.isFinite(Number(people)) && Number(people) > 1 ? Math.floor(Number(people)) : 0;
  const words = castWords(appearance, age, wardrobe, group ? 'Ages' : 'Age');
  if (group) return [
    photo
      ? `Edit image 2. Image 2 is a character reference sheet template: follow its lines and panel borders exactly; do not move, redraw, add or change any line or border. Replace the grey mannequin in every panel with the ${group} people of ${clean(name)} from image 1, in the mannequin's framing and scale.`
      : `Image 1 is the template: follow its lines and panel borders exactly; do not move, redraw, add or change any line or border. Replace the grey mannequin in every panel with the whole group, ${clean(name)}: ${group} different people together, in the mannequin's framing and scale.`,
    photo ? CAST_IDENTITY : words && `The group: ${words}`,
    photo && clean(wardrobe) && `Wearing ${sentence(wardrobe)}`,
    ...groupPanels(group),
    notable && `${CAST_MARK_SENTENCE} ${notable}.`,
    groupTail(group),
    CAST_PRINTS,
    styleTail(style_image, photo ? 3 : 2, style_line, photo),
  ].filter(Boolean).map(clean).join('\n').trim();
  if (photo) return [
    'Edit image 2. Image 2 is a character reference sheet template: follow its lines and panel borders exactly; do not move, redraw, add or change any line or border. Replace the grey mannequin in every panel with the person from image 1, in exactly the same pose, framing, crop and scale as the mannequin in that panel, each panel filled edge to edge.',
    CAST_IDENTITY,
    CAST_BUILD,
    clean(wardrobe) && `Wearing ${sentence(wardrobe)}`,
    ...CAST_PANELS,
    notable && `${CAST_MARK_SENTENCE} ${notable}.`,
    SHEET_TAIL,
    CAST_PRINTS,
    styleTail(style_image, 3, style_line, true),
  ].filter(Boolean).map(clean).join('\n').trim();
  return [
    `Image 1 is the template: follow its lines and panel borders exactly; do not move, redraw, add or change any line or border. Replace the grey mannequin in every panel with ONE character, ${clean(name)}, in exactly the same pose, framing, crop and scale as the mannequin in that panel, each panel filled edge to edge.`,
    words && `Character: ${words}`,
    ...CAST_PANELS,
    notable && `${CAST_MARK_SENTENCE} ${notable}.`,
    SHEET_TAIL,
    CAST_PRINTS,
    styleTail(style_image, 2, style_line),
  ].filter(Boolean).map(clean).join('\n').trim();
}

// CAST SHEET BY CELLS (EJ 2026-10-26): one single picture per cell of the cast guide. Image 1 is the style reference. Step 1 (front,
// portrait): image 2 is the person's approved portrait when there is one. Step 2: image 2 is the step 1 front, image 3 the step 1
// portrait, so every cell is the same person in the same clothes.
export const CAST_CELL_SHOTS = Object.freeze({
  front: 'a full-body FRONT view, standing, neutral pose, arms relaxed, the whole figure from head to feet in frame, on a soft white-to-grey gradient',
  portrait: 'a three-quarter face portrait, head and shoulders, on pure white',
  back: 'a full-body BACK view, the same pose and scale as image 2, the whole figure from head to feet in frame, on a soft white-to-grey gradient',
  eyes: 'an extreme close-up of both eyes, level and centered across the middle of the frame, from brow to cheekbone',
  profile_left: 'the head in LEFT profile, facing left, head and neck, on a soft white-to-grey gradient',
  profile_right: 'the head in RIGHT profile, facing right, head and neck, on a soft white-to-grey gradient',
  back_head: 'the back of the head seen from directly behind, head and neck, the face not visible, on a soft white-to-grey gradient',
});
export function castCellPrompt(piece, { style_line, name, appearance, age, wardrobe, mark, photo = false }) {
  const notable = notableMark(mark);
  const first = piece === 'front' || piece === 'portrait';
  return [
    `One picture of ONE character, ${clean(name)}: ${CAST_CELL_SHOTS[piece]}. A single view of one person only, never a second figure or a second view.`,
    `Character: ${sentence(appearance)} Age ${clean(age)}. Wearing ${sentence(wardrobe)}`,
    notable && `Notable mark: ${notable}.`,
    first ? (photo && 'Match the person in image 2 exactly.') : 'The same person as images 2 and 3: the same face, hair, proportions and wardrobe.',
    'Even neutral studio light. No text, labels, numbers, borders or watermarks.',
    `Match the art style, palette and rendering of image 1 exactly. ${clean(style_line)}`,
  ].filter(Boolean).map(clean).join('\n').trim();
}

// AGE VARIANT (MEDIA_LOCKED §3, Nano Banana 2.1): an EDIT of the identity's base sheet (image 1 = the base, the only image),
// its own full sheet with the same cells and crops, the same person at the variant's age. No style image: image 1 carries the
// look, so the STYLE LINE is text and the match line refers to image 1. INFERRED: the wording follows the cast sentences.
export function identityVariantPrompt({ style_line, name, appearance, age, wardrobe, mark }) {
  const notable = notableMark(mark);
  return [
    `${GUIDE_EDIT} repaint the SAME person in image 1, ${clean(name)}, at age ${clean(age)} in every cell, changing only the apparent age.`,
    `Character: ${castWords(appearance, age, wardrobe)}`,
    ...SHEET_CELLS,
    notable && `${CAST_MARK_SENTENCE} ${notable}.`,
    SHEET_TAIL,
    `Keep the art style, palette and rendering of image 1 exactly. ${clean(style_line)}`,
  ].filter(Boolean).map(clean).join('\n').trim();
}

// WARDROBE (Nano Banana 2.1): an EDIT of the identity's base sheet (image 1 = the base, the only image),
// its own full sheet with the same cells and crops, the same person wearing the target outfit in every cell.
export function wardrobePrompt({ style_line, name, appearance, age, wardrobe, mark }) {
  const notable = notableMark(mark);
  const charParts = [
    appearance ? sentence(appearance) : '',
    age ? `Age ${clean(age)}.` : '',
    `Wearing ${sentence(wardrobe)}`,
  ].filter(Boolean).join(' ');
  return [
    `${GUIDE_EDIT} repaint the SAME person in image 1, ${clean(name)}, wearing ${clean(wardrobe)} in every cell, changing only the wardrobe and clothing while keeping the same face, hair, body, proportions and poses.`,
    `Character: ${charParts}`,
    ...SHEET_CELLS,
    notable && `${CAST_MARK_SENTENCE} ${notable}.`,
    SHEET_TAIL,
    `Keep the art style, palette and rendering of image 1 exactly.${clean(style_line) ? ' ' + clean(style_line) : ''}`,
  ].filter(Boolean).map(clean).join('\n').trim();
}

// Spec 168:2773, line 165: "Input 1 = template · then tagged references (cast, location, props) · style sentence.
// Preset prompt + agent's form → all four scenes painted into the cells in ONE image." Frame fields: spec line 276
// "block · seconds · per frame: action, shot, line+speaker"; dialogue format line 185 'EVAN: "Dialogue line for this beat."'.
// INFERRED: the spec has no full edit sentence. This is composed from those fragments; a board can have 1 to 4 frames.
// A frame's dialogue is a list of { speaker, line } (a storyboard's text bands), or the single speaker/line pair.
export const BOARD_QUADRANTS = Object.freeze([
  'Cell 1 (top-left)',
  'Cell 2 (top-right)',
  'Cell 3 (bottom-left)',
  'Cell 4 (bottom-right)',
]);
export const BOARD_TAIL = 'Light each scene for its own time of day, even where the style reference shows another. Every person wears exactly what their sheet shows, the same garments and colours in every cell where they appear. Scenes in the same place share one set: the same walls, windows, furniture and lamps, and what defines the place on its sheet. Keep every subject, key prop, hand action, and floor/counter contact framed within the inner 90% safe margin of its cell, well above the bottom cut line so nothing is cropped. Purely visual scene frames showing physical action only, completely replacing any guide text in image 1. No text, no dialogue, no speech bubbles, no subtitles, no captions, no labels, no numbers or watermarks inside any frame.';
export function subtractDialogue(excerpt = '', dialogue = []) {
  let out = String(excerpt ?? '');
  const list = Array.isArray(dialogue) ? dialogue : (dialogue ? [dialogue] : []);
  for (const d of list) {
    const line = typeof d === 'string' ? d : String(d?.line ?? d?.text ?? d?.verbatim ?? '');
    const trimmed = line.trim();
    if (!trimmed) continue;
    const escaped = trimmed.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    const pat = new RegExp(`["\\u201C'*]?\\s*${escaped}\\s*["\\u201D'*]?`, 'gi');
    out = out.replace(pat, ' ');
  }
  return clean(
    out
      .replace(/[“"][^”"]*[”"]/g, ' ')
      .replace(/\*[^*]{1,300}\*/g, ' ')
      .replace(/\s+/g, ' ')
      .replace(/^[,;:\-\u2014\s]+|[,;:\-\u2014\s]+$/g, '')
  );
}
export function boardEditPrompt({ frames = [], grounded = false, legend = '' }) {
  if (frames.length < 1 || frames.length > 4) throw new Error('board_frames_out_of_range');
  const scenes = frames.map((f, i) => {
    const act = clean(f.action);
    const vrb = subtractDialogue(f.verbatim, f.dialogue);
    const body = act && vrb && act !== vrb ? `${act.replace(/[\s.]+$/, '')} (${vrb.replace(/[\s.]+$/, '')})` : (act || vrb || clean(f.verbatim));
    const setting = [clean(f.where), clean(f.time_of_day)].filter(Boolean).join(', ');
    return `Scene ${i + 1} — ${BOARD_QUADRANTS[i]}${setting ? ` [${setting}]` : ''}${f.shot ? ` (${clean(f.shot)})` : ''}: ${body.replace(/[\s.]+$/, '')}.`;
  });
  const unused = BOARD_QUADRANTS.slice(frames.length);
  const spare = unused.length
    ? `Leave ${unused.join(', ')} of the 2×2 grid completely blank pure white; never stretch ${frames.length === 1 ? '1 scene' : `${frames.length} scenes`} across the full canvas or into a 1×2 layout.`
    : '';
  return join(`${GUIDE_EDIT} paint all ${frames.length} scenes into the 2×2 quadrant cells of image 1 in ONE image, one scene per quadrant cell, in order.`,
    ...scenes,
    grounded && 'Each cell of image 1 holds a plain stand-in render of that scene. It shows placement only: keep its camera, and where each person and thing stands. Who each person is, and how they and the place look, comes only from the other images.',
    grounded && HOLD_GEOMETRY,
    legend && 'The renders have a small number label on each item. They mean:\n' + legend + '\nDo not draw these labels.',
    spare,
    BOARD_TAIL);
}

// One frame of a board staged in a world, edited from its render (Nik's opening line, benched in logs/board-bench). Render, cast, style, then the
// location last, so the location and look come through. The words say only what each block is, the room and the time: action, clothes and
// descriptions all moved things. Blind: every word beyond the fixed text comes from the fields.
const FRAME_PERSON = /^\S+ = .+? \(person\)/;
// Story Atom's staging line for the moment (Nik 2026-11-05, benched in evidence/quick-wins/1-staging): the camera and every place stay as the
// render has them; the frame takes only how each person is staged. Story Atom's fixed lip-sync words are for the clip and leave the still.
const LIP_SYNC = /,? is (?:not )?lip-syncing/g;
// castImages / propImages: { name, image } per picture sent, in the order the inputs are sent (image numbers follow that order): each person's
// crop and each prop's cell, named so the prompt says which of them each image shows.
/**
 * One framing line for a named output that is not a story film (audit #10). Story forms need no framing: the
 * beats already carry them. The line only steers presentation; it never invents story content.
 */
export function outputFraming(output) {
  switch (output) {
    case 'product_showcase': return 'Product showcase: the product is the hero - clean composition, it stays large and legible in frame, no story beat may hide or distort it.';
    case 'music_video': return 'Music video: cut and move on the beat; performance energy over dialogue, repeating visual motifs over plot.';
    case 'social': return 'Social cut: the first second hooks - subject readable at a glance, one clear idea per clip.';
    case 'trailer': return 'Trailer: each clip is a hook - the most striking moment first, tension over exposition.';
    default: return '';
  }
}

export function boardFramePrompt({ where = '', time_of_day = '', legend = '', cast = false, castImages = [], propImages = [], style = false, location = false, set = false, outline = false, previous = false, action = '', staging = '', groups = [], board_context = null, current_time_point = '', redo_note = '', manifestStaging = '' }) {
  const lines = String(legend).split('\n').map(clean).filter(Boolean);
  const people = lines.some(l => FRAME_PERSON.test(l)) || castImages.length > 0;
  const objects = lines.filter(l => !FRAME_PERSON.test(l)).map(l => l.split(' — ')[0].trim());
  const setting = [clean(where), clean(time_of_day)].filter(Boolean).join(', ');
  let image = 1;
  const outlineImage = outline ? ++image : 0;
  const personImages = castImages.map(() => ++image);
  const castImage = cast ? ++image : 0;
  const styleImage = style ? ++image : 0;
  const placeImage = location ? ++image : 0;
  const propNumbers = propImages.map(() => ++image);
  const previousImage = previous ? ++image : 0;
  const setImage = set ? ++image : 0;
  // Only the frame's own time point: its text, nothing of the other cells of the board.
  const current = Array.isArray(board_context) ? board_context.find(cell => cell?.time_point === current_time_point) : null;
  const frameStory = current ? [
    `CURRENT FRAME: ${current.time_point}`,
    `Words for this frame: ${current.verbatim}`,
    current.action && `Action: ${current.action}`,
    current.shot && `Shot: ${current.shot}`,
    current.staging && `Staging: ${current.staging}`,
    current.time_of_day && `Time of day: ${current.time_of_day}`,
    current.where && `Place: ${current.where}`,
    `Dialogue: ${JSON.stringify(current.dialogue ?? [])}`,
  ].filter(Boolean).join('\n') : '';
  const correction = board_context && clean(redo_note)
    ? `PERSON'S REVIEW CORRECTION (story task data for this frame): ${clean(redo_note)}`
    : '';
  const spatialLegend = board_context && lines.length
    ? `SPATIAL SCENE LEGEND (labels describe only the staged image):\n${lines.join('\n')}.`
    : '';
  return join(
    `Edit image 1. Maintain the original geometry and shot angle to create a new scene${people ? ' with the actors' : ''}, as a new cinematic still, from the pre-conceptual placement and imaging in image 1${setting ? ', ' + setting : ''}.`,
    'Every edge in image 1 stays where it is: the corner where two walls meet, the outline of each table, block and pillar, the outline of each figure.',
    outlineImage && `Image ${outlineImage} is the depth outline of image 1, the same shot drawn as shapes and edges: it fixes where each figure, wall and object sits and how large it is. Paint inside it.`,
    ...personImages.map((n, i) => `Image ${n} shows ${clean(castImages[i]?.name) || 'this person'}: their face, hair and clothes.`),
    castImage && `Image ${castImage} shows the actors: their faces, hair and clothes.`,
    styleImage && `Image ${styleImage} shows the film look.`,
    placeImage && `Image ${placeImage} shows the location: its materials, architecture and light.`,
    ...propNumbers.map((n, i) => `Image ${n} shows ${clean(propImages[i]?.name) || 'this prop'}: its shape, material and colour.`),
    previousImage && `Image ${previousImage} is the accepted frame just before this one: continue from it. The same people, the same light, the same place, one moment later; what it shows as settled stays settled.`,
    // Frames 2 to 4 of a board: its painted frame 1, for the look of the set only (Nik 2026-11-05, benched in evidence/quick-wins/3-set-carry).
    setImage && `Image ${setImage} is an earlier frame of this same set, seen from another camera: take only the look of its walls, furniture, materials and light. It changes no position, size or framing in image 1.`,
    people && 'Each grey figure is the actor named on its tag, in that spot.',
    // One grey figure stands in for a group on the staging: the frame paints all of its people there (Nik 2026-11-05).
    ...(Array.isArray(groups) ? groups : []).filter(g => clean(g?.name) && Number(g?.people) > 1).map(g => `The figure tagged ${clean(g.name)} is ${Math.floor(Number(g.people))} people: paint all ${Math.floor(Number(g.people))} of them in that spot${castImage ? `, as image ${castImage} shows them` : ''}.`),
    !board_context && objects.length && "Each object's number label means:\n" + objects.join('\n') + '.',
    clean(staging) && `The camera, the framing and every ${people ? "figure's place stay exactly as image 1 has them, and every grey figure is still painted as its actor" : 'place stay exactly as image 1 has them'}. From this staging take only how each person sits or stands, where they face and look, what they do and wear: ${clean(String(staging).replace(LIP_SYNC, ''))}`,
    clean(action) && `In this moment: ${clean(action)}`,
    clean(manifestStaging) && `Frame manifest: ${clean(manifestStaging)}.`,
    frameStory,
    correction,
    spatialLegend,
    'Leave out every tag, label, ring and arrow. No readable words or letters anywhere: signs, screens, flyers, posters and shirts stay blank or show plain shapes.');
}

// Spec line 279 (E · FLOW step 2): "template + tagged references + style sentence + PRESET edit prompt". Input order (Nik 2026-10-28, D-20261028-016):
// 1 the cell guide (grid input png), 2 the location sheet, 3 the cast sheet, 4 the prop sheet, 5 the style reference sheet (when present).
export function boardInputOrder({ template, cast = [], location, props = [], style_ref, style_line }) {
  if (!template) throw new Error('board_template_required');
  return {
    images: [template, ...(location ? [location] : []), ...cast, ...props, ...(style_ref ? [style_ref] : [])],
    style_sentence: clean(style_line),
  };
}

// Video clip lip-sync & audio preservation presets (Nik 2026-10-27, D-20261027-039 & D-20261027-040):
// Boolean/mode lipsync selector: true = singing lip-sync pre-prompt, false = spoken acting lip-sync pre-prompt, 'voiceover' = voiceover narration pre-prompt.
// Maintain sample audio skill string preserves reference vocal timing; style_line is always placed last.
export const LIPSYNC_SINGING_PREPROMPT = 'Singing lip-sync performance: synchronize mouth movements, vowel shapes, breath phrasing, and rhythmic cadence precisely to the vocal melody and lyrics.';
export const LIPSYNC_ACTING_PREPROMPT = 'Spoken acting lip-sync performance: synchronize natural conversational mouth articulation, consonants, and facial micro-expressions to the spoken dialogue.';
export const LIPSYNC_VOICEOVER_PREPROMPT = 'Voiceover narration only: characters in frame keep lips closed and natural facial expressions while narration plays.';
export const MAINTAIN_SAMPLE_AUDIO_SKILL = 'Maintain original audio from sample audio';
export const GROUNDING_VIDEO_DECOUPLE_PREPROMPT = 'Use [Video1] only as a representative guide for spatial positioning, room layout, and camera blocking; do not copy its rigid stand-in figures, mannequin poses, or untextured 3D blockout geometry. Decouple the acting from the reference video blocking and replace every stand-in proxy with real, natural, expressive human performance, fluid body movement, and authentic physical acting as described in each beat window, taking all character appearance, wardrobe, set materials, and film look from the image references.';

// The clip prompt in three parts, in the order the model reads them: style (the style line, always first so a budget cut never takes it),
// header (the fixed text: preprompts, grounding decouple, the caller's [ImageN] reference header), body (the beats and dialogue).
export function clipPromptPieces({ action = '', dialogue = '', lipsync = null, maintain_sample_audio = false, grounding_video = false, style_line = '', header = '' } = {}) {
  const pre = lipsync === true
    ? LIPSYNC_SINGING_PREPROMPT
    : lipsync === false
      ? LIPSYNC_ACTING_PREPROMPT
      : lipsync === 'voiceover'
        ? LIPSYNC_VOICEOVER_PREPROMPT
        : '';
  const audioSkill = (maintain_sample_audio || lipsync === true) ? `${MAINTAIN_SAMPLE_AUDIO_SKILL}.` : '';
  const actionClean = clean(action);
  const groundingDecouple = grounding_video && !actionClean.includes(GROUNDING_VIDEO_DECOUPLE_PREPROMPT) ? GROUNDING_VIDEO_DECOUPLE_PREPROMPT : '';
  return { style_line: clean(style_line), header: join(pre, audioSkill, groundingDecouple, header), body: join(actionClean, dialogue) };
}
export function videoClipPrompt(args = {}) {
  const { style_line, header, body } = clipPromptPieces(args);
  return join(style_line, header, body);
}

// Seedance reads at most `max` characters (native-higgsfield.js SEEDANCE_PROMPT_MAX; passed in by the caller, 2000 here). The style line is
// kept first; the fixed header is cut before the beats; the style line is cut only when it alone is too long. Returns the text and every cut.
export function budgetClipPrompt({ style_line = '', header = '', body = '', max = 2000 } = {}) {
  const parts = { style: clean(style_line), header: clean(header), body: clean(body) };
  const text = () => ['style', 'header', 'body'].map(k => parts[k]).filter(Boolean).join(' ');
  // Keys: style_line, header, body (the clipPromptPieces names, with style_line for the style).
  const cut = [];
  for (const part of ['header', 'body', 'style']) {
    const excess = text().length - max;
    if (excess <= 0) break;
    const from = parts[part].length;
    parts[part] = parts[part].slice(0, Math.max(0, from - excess)).trimEnd();
    cut.push({ part, from, to: parts[part].length });
  }
  return { text: text(), cut };
}

// A cast STATE picture (route cast_state): an edit of the identity sheet (image 1) that changes only the state. INFERRED composition from
// the identity-variant and wardrobe wording above; the state text is the caller's (Story Atom's graph state), kept verbatim.
export function castStatePrompt({ style_line = '', name, state, appearance = '', wardrobe = '' } = {}) {
  return join(
    `Edit image 1, the identity sheet of ${clean(name)}. Change only the state: ${clean(state)}.`,
    'Keep the same person, face, age, hair, build, wardrobe, pose layout, cell layout and camera framing of image 1 exactly; the state is the only change.',
    appearance ? `Appearance (unchanged): ${clean(appearance)}.` : '',
    wardrobe ? `Wardrobe (unchanged): ${clean(wardrobe)}.` : '',
    clean(style_line),
  );
}

// A storyboard FRAME repaint (route frame_regenerate): an edit of one frame (image 1) that changes only its action. INFERRED composition;
// the caller's action, place and time of day are kept verbatim. redo_note is appended by jobs.js when the caller did not put it in.
export function frameRegeneratePrompt({ action = '', where = '', time_of_day = '', redo_note = '' } = {}) {
  return join(
    'Edit image 1: repaint this storyboard frame, keeping the same people, their wardrobe, the set, the camera angle and the framing.',
    action ? `Change only the action: ${clean(action)}.` : '',
    where ? `Place: ${clean(where)}.` : '',
    time_of_day ? `Time of day: ${clean(time_of_day)}.` : '',
    redo_note ? `Correction: ${clean(redo_note)}.` : '',
  );
}
