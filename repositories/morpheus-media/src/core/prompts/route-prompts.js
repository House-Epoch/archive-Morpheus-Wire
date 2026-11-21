import { LOCATION_FINAL_INPUTS, worldLook, worldPerspectivePrompt, worldTopDownPrompt, boardEditPrompt, boardFramePrompt, castStatePrompt, castTurnaroundPrompt, frameRegeneratePrompt, identityVariantPrompt, locationDraftPrompt, locationFinalPrompt, locationPerspectivePrompt, locationStatePrompt, productHeroPrompt, propBasePrompt, propGridEditPrompt, wardrobePrompt } from './presets.js';

// Route prompts built by code (04: schema → media, no agent judgement). For these routes the caller gives the graph fields
// below and never a prompt. A prompt sent with one replaces the template (prompt_override first), with a warning (agent steer). The other routes keep caller prompts.
export const PRESET_ROUTES = Object.freeze(new Set(['cast_turnaround', 'identity_variant', 'cast_state', 'wardrobe', 'prop_base', 'prop_grid', 'product_hero', 'location_draft', 'location_icon', 'location_final', 'location_state', 'sublocation', 'storyboard', 'board_frame', 'frame_regenerate']));

// The graph fields each route reads (owner ruling 2026-11-11: a missing style line or descriptive field never blocks a generation).
// `required`: without it the job has no subject (a name, the state an edit makes, the cells of a grid): refused, preset_field_missing.
// `optional`: descriptive text the prompt uses when the graph gives it; when it does not, the job is prepared and a warning names the
// node and field (graph_field_missing). The STYLE REFERENCE picture carries the look; the style line is text beside it.
// `fromStoryAtom`: read from Story Atom when the caller leaves them out; a node's own answer (identity, location, prop slice) also fills
// any field the caller did not give (graphAnswerFields), so a partial `graph` argument adds to the graph read, never replaces it.
export const PRESET_FIELDS = Object.freeze({
  cast_turnaround: { required: ['name'], optional: ['appearance', 'age', 'wardrobe', 'style_line'], fromStoryAtom: ['style_line'] },
  // identity_variant: an edit of the parent's base sheet (image 1 only); the age is what the variant changes.
  identity_variant: { required: ['name', 'age'], optional: ['appearance', 'wardrobe', 'style_line'], fromStoryAtom: ['style_line'] },
  // wardrobe: an edit of the wearer's base sheet (image 1 only) changing only the outfit.
  wardrobe: { required: ['name', 'wardrobe'], optional: ['style_line'], fromStoryAtom: ['style_line', 'wardrobe_slice', 'identity'] },
  // cast_state: an edit of the identity sheet (image 1, its base via stateInputs in jobs.js) changing only the state.
  cast_state: { required: ['name', 'state'], optional: ['style_line'], fromStoryAtom: ['style_line'] },
  // frame_regenerate: an edit of one storyboard frame (its input is the caller's or the item's, taken as given). Nothing is required by code.
  frame_regenerate: { required: [], fromStoryAtom: [] },
  // prop_slice (Story Atom graph field: name, description, material, details) fills name and look when the caller omits them.
  prop_base: { required: ['name'], optional: ['look', 'style_line'], fromStoryAtom: ['style_line', 'prop_slice'] },
  // The product showcase still: the prop slice names and describes the product; scene and selling points are the caller's.
  product_hero: { required: ['name'], optional: ['look', 'style_line'], fromStoryAtom: ['style_line', 'prop_slice'] },
  // The state grid is an edit of the base: the base is the only image; its states set the cells.
  prop_grid: { required: ['name', 'states'], fromStoryAtom: ['prop_slice'] },
  location_draft: { required: ['name'], optional: ['style_line'], fromStoryAtom: ['style_line', 'contents'] },
  location_icon: { required: ['name'], optional: ['lighting'], fromStoryAtom: ['contents', 'lighting'] },
  location_final: { required: [], fromStoryAtom: [] },
  // A location state: physical change only, an edit of the base top-down (image 1). No contents or style image: the state is the text.
  location_state: { required: ['name', 'state'], fromStoryAtom: [] },
  sublocation: { required: ['name'], optional: ['lighting'], fromStoryAtom: ['contents', 'lighting'] },
  storyboard: { required: [], optional: ['style_line'], fromStoryAtom: ['style_line'] },
  board_frame: { required: [], fromStoryAtom: [] },
});

// Story Atom's answer for a node as preset fields: a place answers with `location` (its slice carries the name), a person with
// `identity` (name, appearance, age, wardrobe, mark, people), a wardrobe with `wardrobe_slice`, a prop with `prop_slice`. Top-level
// fields win. Used by both doors (prepare_wave_item and prepare_provider_job) so they read the same graph.
export function graphAnswerFields(raw = {}) {
  const who = raw.identity ?? {};
  const wSlice = raw.wardrobe_slice ?? null;
  const wText = wSlice ? [wSlice.name, wSlice.appearance].filter(Boolean).join(': ') || wSlice.name : null;
  const out = { ...raw,
    name: raw.name ?? raw.location?.name ?? who.character_name ?? wSlice?.name ?? raw.prop_slice?.name,
    appearance: raw.appearance ?? who.appearance, age: raw.age ?? (who.age == null ? undefined : String(who.age)),
    wardrobe: raw.wardrobe ?? wText ?? who.wardrobe, mark: raw.mark ?? who.notable_mark, people: raw.people ?? who.people,
    location_slice: raw.location_slice ?? raw.location };
  return Object.fromEntries(Object.entries(out).filter(([, v]) => v !== undefined && v !== null));
}

// The descriptive fields a route reads that are still unset: prepared anyway, named in a warning.
export const missingOptionalFields = (route, fields) => (PRESET_FIELDS[route]?.optional ?? []).filter(k => !isSet(fields[k]));

// The input steps each preset route takes, in the order its prompt names them (image 1, image 2). Exactly one input per step.
// location_icon / sublocation: image 1 = step 1 draft, image 2 = style reference. location_final: image 1 = step 2 perspective,
// image 2 = step 1 draft. prop_grid: the base, the only image.
export const PRESET_STEPS = Object.freeze({
  location_icon: ['draft', 'style'],
  sublocation: ['draft', 'style'],
  location_final: LOCATION_FINAL_INPUTS,
  prop_grid: ['base'],
  location_state: ['base'],
});

export const coded = (code, details = {}, status = 400) => Object.assign(Error(code), { status, details });
export const isSet = v => v !== undefined && v !== null && !(typeof v === 'string' && v.trim() === '');

// The prop slice (Story Atom graph field prop_slice: name, description, material, details) as the fields the prop routes need.
// Only the fields the caller left unset are filled; look = description, material and details, in that order. Returns the filled
// fields only, so jobs.js presetFields merges them with one line: Object.assign(fields, propSliceFill(fields)).
export function propSliceFill(fields) {
  const slice = fields.prop_slice;
  if (!slice || typeof slice !== 'object') return {};
  const out = {};
  const text = v => String(v ?? '').trim();
  if (isSet(slice.name) && !isSet(fields.name)) out.name = text(slice.name);
  const look = [slice.description, slice.material, slice.details].map(text).filter(Boolean).join(', ');
  if (look && !isSet(fields.look)) out.look = look;
  return out;
}

export function wardrobeSliceFill(fields) {
  const slice = fields.wardrobe_slice && typeof fields.wardrobe_slice === 'object' ? fields.wardrobe_slice : null;
  const who = fields.identity && typeof fields.identity === 'object' ? fields.identity : null;
  if (!slice && !who) return {};
  const out = {};
  const text = v => String(v ?? '').trim();
  if (!isSet(fields.name)) {
    const n = text(who?.character_name) || text(slice?.name);
    if (n) out.name = n;
  }
  if (!isSet(fields.wardrobe)) {
    const w = [text(slice?.name), text(slice?.appearance)].filter(Boolean).join(': ') || text(who?.wardrobe);
    if (w) out.wardrobe = w;
  }
  if (!isSet(fields.appearance) && isSet(who?.appearance)) out.appearance = text(who.appearance);
  if (!isSet(fields.age) && who?.age != null && text(who.age)) out.age = text(who.age);
  if (!isSet(fields.mark) && isSet(who?.notable_mark)) out.mark = text(who.notable_mark);
  return out;
}

// The fields a preset route still lacks after the caller's values (Story Atom not yet asked).
export function missingPresetFields(route, fields) {
  return PRESET_FIELDS[route].required.filter(k => !isSet(fields[k]));
}

// The prompt of a preset route from its graph fields. `frames` (storyboard only): the board's time points as
// { action, dialogue: [{ speaker, line }] }, one per frame, in cell order.
export function presetPrompt(route, f) {
  switch (route) {
    case 'cast_turnaround': return castTurnaroundPrompt({ ...f, photo: f.photo === true });
    case 'prop_base': return propBasePrompt({ style_line: f.style_line, name: f.name, look: f.look, photo: f.photo === true });
    case 'product_hero': return productHeroPrompt({ style_line: f.style_line, name: f.name, look: f.look, scene: f.scene, selling_points: f.selling_points ?? [] });
    // Cell 1 is the base (image 1); the states follow in the order given (gridShape and the cut lines depend on that order).
    case 'prop_grid': return propGridEditPrompt({ name: f.name, states: f.states ?? [] });
    case 'location_draft': if (f.groundingLegend) return worldTopDownPrompt(worldFields(f));
      return withLegend(f, locationDraftPrompt({ style_line: f.style_line, name: f.name, contents: f.contents ?? [], exploration: f.exploration === true, grounding: f.grounding ?? 0 }));
    case 'location_icon': if (f.groundingLegend) return worldPerspectivePrompt({ ...worldFields(f), lighting: f.lighting });
      return withLegend(f, locationPerspectivePrompt({ name: f.name, contents: f.contents ?? [], lighting: f.lighting, styleMatch: f.style_image !== false, grounded: f.grounding > 0 }));
    // A sub-location's own step 2: the same perspective sentence, its input the parent's step 1 draft (no top-down of its own).
    case 'sublocation': return locationPerspectivePrompt({ name: f.name, contents: f.contents ?? [], lighting: f.lighting, styleMatch: f.style_image !== false });
    case 'location_final': if (f.groundingLegend) return worldTopDownPrompt({ ...worldFields(f), perspective: true });
      return locationFinalPrompt();
    case 'location_state': return locationStatePrompt({ name: f.name, state: f.state });
    case 'cast_state': return castStatePrompt({ style_line: f.style_line, name: f.name, state: f.state, appearance: f.appearance, wardrobe: f.wardrobe });
    case 'frame_regenerate': return frameRegeneratePrompt({ action: f.action, where: f.where, time_of_day: f.time_of_day, redo_note: f.redo_note });
    case 'identity_variant': return identityVariantPrompt({ style_line: f.style_line, name: f.name, appearance: f.appearance, age: f.age, wardrobe: f.wardrobe, mark: f.mark });
    case 'wardrobe': return wardrobePrompt({ style_line: f.style_line, name: f.name, appearance: f.appearance, age: f.age, wardrobe: f.wardrobe, mark: f.mark });
    // The style is a sentence in the prompt, not an image (the board's style reference is retired).
    case 'board_frame': return boardFramePrompt({ where: f.where, time_of_day: f.time_of_day, legend: f.frame_legend, cast: f.cast, castImages: f.cast_images, propImages: f.prop_images, style: f.style, location: f.location, set: f.set, outline: f.outline, previous: f.previous_frame, action: f.action, staging: f.staging, groups: f.groups, board_context: f.board_context, current_time_point: f.current_time_point, redo_note: f.redo_note, manifestStaging: f.manifest_staging });
    case 'storyboard': return [String(f.style_line ?? '').trim(), boardEditPrompt({ frames: f.frames, grounded: Boolean(f.board_legend), legend: f.board_legend ?? '' })].join(' ');
    default: throw coded('preset_route_unknown', { route });
  }
}

// Preset inputs in the order their prompt names them. location_final: image 1 = step 2 (perspective), image 2 = step 1
// (draft), never changed. location_icon: its one input is the step 1 draft. location_draft: none, or the picked exploration picture
// as image 1, then up to three grounding images. cast_turnaround: the person's own portrait first (optional),
// then the STYLE REFERENCE (required); the service adds the template, after the portrait. Other routes
// take their inputs as given.
// A world's render has no labels in it: the legend, without its codes, says what each shape is.
const worldFields = f => ({
  name: f.name,
  style_line: f.style_line,
  look: worldLook(f.contents),
  reference: f.exploration === true ? 'exploration' : f.style_image === true ? 'style' : null,
  description: (f.contents ?? []).map(c => String(c)).find(c => c.length > 40 && !/^(refers_to|parent|Surrounding)/.test(c)) ?? '',
  // Each thing with its descriptor (what it really is: "Small motor ferry (white hull, ...)"): the descriptor is written for the image
  // model, and cutting it lost story facts such as a ferry's colour (live run 2026-11-11: the white ferry was painted dark).
  items: String(f.groundingLegend).split('\n').map(l => {
    const [label, ...rest] = l.replace(/^[A-Z]\d{3}(?:\S*[A-Z]\d{3})?\s*=\s*/, '').split(' — ');
    const what = rest.join(' — ').trim().slice(0, 140);
    return label.trim() ? label.trim() + (what && what.toLowerCase() !== label.trim().toLowerCase() ? ' (' + what + ')' : '') : '';
  }).filter(Boolean).filter((v, i, all) => all.indexOf(v) === i).join(', '),
});

// The numbers on a grounding picture, told as text: they place things, and are never drawn.
const withLegend = (f, prompt) => (f.groundingLegend
  ? prompt + '\nThe grounding picture has a small number label on each item. They mean:\n' + f.groundingLegend + '\nDo not draw these labels.'
  : prompt);

export function orderPresetInputs(route, inputs) {
  if (route === 'cast_turnaround') {
    const style = inputs.filter(i => i.step === 'style'), photo = inputs.filter(i => i.step === 'photo');
    // The style reference is image 2 when one is confirmed; with none the sheet is still made (owner ruling 2026-11-11), with a warning.
    if (style.length > 1 || photo.length > 1 || inputs.length !== style.length + photo.length) throw coded('cast_turnaround_inputs', { expected: ['style?', 'photo?'] });
    return [...photo, ...style];
  }
  // location_draft: no input (text only), or the one picked exploration picture (image 1) and then up to three grounding images.
  if (route === 'location_draft') {
    const exploration = inputs.filter(i => i.step === 'exploration'), grounding = inputs.filter(i => i.step === 'grounding');
    if (exploration.length > 1 || grounding.length > 3 || inputs.length !== exploration.length + grounding.length) throw coded('location_draft_inputs', { expected: ['exploration?', 'grounding{0,3}'] });
    return [...exploration, ...grounding];
  }
  // location_icon: its draft and style, then the one optional picture from inside the place's world.
  if (route === 'location_icon' && inputs.some(i => i.step === 'grounding')) {
    const grounding = inputs.filter(i => i.step === 'grounding');
    if (grounding.length > 1) throw coded('location_icon_inputs', { expected: [...PRESET_STEPS.location_icon, 'grounding'] });
    return [...orderPresetInputs(route, inputs.filter(i => i.step !== 'grounding')), ...grounding];
  }
  const expected = PRESET_STEPS[route];
  if (route === 'prop_base' && inputs.some(i => i.step === 'photo')) {
    const photo = inputs.filter(i => i.step === 'photo');
    if (photo.length > 1 || inputs.length !== photo.length) throw coded('prop_base_inputs', { expected: ['photo?'] });
    return photo;
  }
  if (!expected) {
    if (inputs.some(i => i.step !== undefined)) throw coded('input_step_not_allowed', { route });
    return inputs;
  }
  // A style step may be absent (no style reference confirmed yet): the job is prepared without it and warned; every other step is exactly one.
  const steps = expected.map(step => inputs.filter(i => i.step === step));
  const ok = (s, k) => s.length === 1 || (s.length === 0 && expected[k] === 'style');
  if (inputs.length !== steps.reduce((n, s) => n + s.length, 0) || !steps.every(ok)) throw coded(route + '_inputs', { expected });
  return steps.flat();
}
