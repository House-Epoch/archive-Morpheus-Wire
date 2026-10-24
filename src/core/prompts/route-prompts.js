import { LOCATION_FINAL_INPUTS, boardEditPrompt, castTurnaroundPrompt, locationDraftPrompt, locationFinalPrompt, locationPerspectivePrompt, propGridPrompt } from './presets.js';

// Route prompts built by code (04: schema → media, no agent judgement). For these routes the caller gives the graph fields
// below and never a prompt; a prompt sent with one is refused with preset_route_prompt. The other routes keep caller prompts.
export const PRESET_ROUTES = Object.freeze(new Set(['cast_turnaround', 'prop_grid', 'location_draft', 'location_icon', 'location_final', 'storyboard']));

// The graph fields each route needs. `required` must all be set once Story Atom has been asked; `fromStoryAtom` are read
// from Story Atom when the caller leaves them out (STYLE LINE, location CONTENTS).
export const PRESET_FIELDS = Object.freeze({
  cast_turnaround: { required: ['name', 'appearance', 'age', 'wardrobe', 'style_line'], fromStoryAtom: ['style_line'] },
  prop_grid: { required: ['name', 'look', 'states', 'style_line'], fromStoryAtom: ['style_line'] },
  location_draft: { required: ['name', 'style_line'], fromStoryAtom: ['style_line', 'contents'] },
  location_icon: { required: ['name'], fromStoryAtom: ['contents'] },
  location_final: { required: [], fromStoryAtom: [] },
  storyboard: { required: ['style_line'], fromStoryAtom: ['style_line'] },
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
    // The base is cell 1; the states follow in the order given (gridShape and the cut lines depend on that order).
    case 'prop_grid': return propGridPrompt({ style_line: f.style_line, name: f.name, look: f.look, states: ['base', ...(f.states ?? [])] });
    case 'location_draft': return locationDraftPrompt({ style_line: f.style_line, name: f.name, contents: f.contents ?? [] });
    case 'location_icon': return locationPerspectivePrompt({ name: f.name, contents: f.contents ?? [], lighting: f.lighting });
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
  const stepped = inputs.filter(i => i.step !== undefined);
  if (route === 'location_final') {
    const steps = LOCATION_FINAL_INPUTS.map(step => inputs.filter(i => i.step === step));
    if (inputs.length !== LOCATION_FINAL_INPUTS.length || steps.some(s => s.length !== 1)) throw coded('location_final_inputs', { expected: LOCATION_FINAL_INPUTS });
    return steps.map(([input]) => input);
  }
  if (route === 'location_icon' && (inputs.length !== 1 || inputs[0].step !== 'draft')) throw coded('location_icon_input_missing', { expected: ['draft'] });
  if (route !== 'location_icon' && stepped.length) throw coded('input_step_not_allowed', { route });
  return inputs;
}
