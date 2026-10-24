import { LOCATION_FINAL_INPUTS, boardEditPrompt, castTurnaroundPrompt, locationDraftPrompt, locationFinalPrompt, locationPerspectivePrompt, propBasePrompt, propGridEditPrompt } from './presets.js';

// Route prompts built by code (04: schema → media, no agent judgement). For these routes the caller gives the graph fields
// below and never a prompt; a prompt sent with one is refused with preset_route_prompt. The other routes keep caller prompts.
export const PRESET_ROUTES = Object.freeze(new Set(['cast_turnaround', 'prop_base', 'prop_grid', 'location_draft', 'location_icon', 'location_final', 'sublocation', 'storyboard']));

// The graph fields each route needs. `required` must all be set once Story Atom has been asked; `fromStoryAtom` are read
// from Story Atom when the caller leaves them out (STYLE LINE, location CONTENTS).
export const PRESET_FIELDS = Object.freeze({
  cast_turnaround: { required: ['name', 'appearance', 'age', 'wardrobe', 'style_line'], fromStoryAtom: ['style_line'] },
  prop_base: { required: ['name', 'look', 'style_line'], fromStoryAtom: ['style_line'] },
  // The state grid is an edit of the base: the base is the only image, so the STYLE LINE is not needed here.
  prop_grid: { required: ['name', 'states'], fromStoryAtom: [] },
  location_draft: { required: ['name', 'style_line'], fromStoryAtom: ['style_line', 'contents'] },
  location_icon: { required: ['name'], fromStoryAtom: ['contents'] },
  location_final: { required: [], fromStoryAtom: [] },
  sublocation: { required: ['name'], fromStoryAtom: ['contents'] },
  storyboard: { required: ['style_line'], fromStoryAtom: ['style_line'] },
});

// The input steps each preset route takes, in the order its prompt names them (image 1, image 2). Exactly one input per step.
// location_icon / sublocation: image 1 = step 1 draft, image 2 = style reference. location_final: image 1 = step 2 perspective,
// image 2 = step 1 draft. prop_grid: the base, the only image.
export const PRESET_STEPS = Object.freeze({
  location_icon: ['draft', 'style'],
  sublocation: ['draft', 'style'],
  location_final: LOCATION_FINAL_INPUTS,
  prop_grid: ['base'],
});

export const coded = (code, details = {}, status = 400) => Object.assign(Error(code), { status, details });
export const isSet = v => v !== undefined && v !== null && !(typeof v === 'string' && v.trim() === '');

// The fields a preset route still lacks after the caller's values (Story Atom not yet asked).
export function missingPresetFields(route, fields) {
  return PRESET_FIELDS[route].required.filter(k => !isSet(fields[k]));
}

// The prompt of a preset route from its graph fields. `frames` (storyboard only): the board's time points as
// { action, dialogue: [{ speaker, line }] }, one per frame, in cell order.
export function presetPrompt(route, f) {
  switch (route) {
    case 'cast_turnaround': return castTurnaroundPrompt({ ...f, photo: f.photo === true });
    case 'prop_base': return propBasePrompt({ style_line: f.style_line, name: f.name, look: f.look });
    // Cell 1 is the base (image 1); the states follow in the order given (gridShape and the cut lines depend on that order).
    case 'prop_grid': return propGridEditPrompt({ name: f.name, states: f.states ?? [] });
    case 'location_draft': return locationDraftPrompt({ style_line: f.style_line, name: f.name, contents: f.contents ?? [] });
    case 'location_icon': return locationPerspectivePrompt({ name: f.name, contents: f.contents ?? [], lighting: f.lighting, styleMatch: true });
    // A sub-location's own step 2: the same perspective sentence, its input the parent's step 1 draft (no top-down of its own).
    case 'sublocation': return locationPerspectivePrompt({ name: f.name, contents: f.contents ?? [], lighting: f.lighting, styleMatch: true });
    case 'location_final': return locationFinalPrompt();
    // The style is a sentence in the prompt, not an image (the board's style reference is retired).
    case 'storyboard': return [f.style_line.trim(), boardEditPrompt({ frames: f.frames })].join(' ');
    default: throw coded('preset_route_unknown', { route });
  }
}

// Preset inputs in the order their prompt names them. location_final: image 1 = step 2 (perspective), image 2 = step 1
// (draft), never changed. location_icon: its one input is the step 1 draft. cast_turnaround: image 2 = the STYLE REFERENCE
// (required), image 3 = the person's own photo (optional); image 1, the template, is added by the service. Other routes
// take their inputs as given.
export function orderPresetInputs(route, inputs) {
  if (route === 'cast_turnaround') {
    const style = inputs.filter(i => i.step === 'style'), photo = inputs.filter(i => i.step === 'photo');
    if (style.length !== 1 || photo.length > 1 || inputs.length !== style.length + photo.length) throw coded('cast_turnaround_inputs', { expected: ['style', 'photo?'] });
    return [...style, ...photo];
  }
  const expected = PRESET_STEPS[route];
  if (!expected) {
    if (inputs.some(i => i.step !== undefined)) throw coded('input_step_not_allowed', { route });
    return inputs;
  }
  const steps = expected.map(step => inputs.filter(i => i.step === step));
  if (inputs.length !== expected.length || steps.some(s => s.length !== 1)) throw coded(route + '_inputs', { expected });
  return steps.map(([input]) => input);
}
