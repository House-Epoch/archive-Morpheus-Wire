// Shared by the six media skills (generate-cast-references, generate-location-references, generate-prop-references, suggest-states,
// build-storyboard, make-references). Each skill's entry maps its inputs onto chat tools of studio/tools.mjs through runTool, the same
// path the chat agent takes, so the tool's own validation and guards still apply. No behaviour of its own.
import { runTool, validateArgs } from '../tools.mjs';

export const PROJECT = { type: 'string', pattern: '^project_[a-z0-9_]{1,160}$', description: 'An existing Story Atom project.' };
export const NODE = { type: 'string', pattern: '^[a-z][a-z0-9]*(_[a-z0-9]+)*$', maxLength: 160, description: 'A graph node id.' };
export const TIME_POINT = { type: 'string', pattern: '^time_point_[0-9a-z_]{1,60}$', maxLength: 80, description: 'A time point id.' };
export const STEP = {
  type: 'string', enum: ['estimate', 'request'],
  description: 'estimate: price and list the items, writes nothing. request: put the wave in front of the person for their approval (nothing is made before it).',
};

/** The coded refusal of an entry call: input that does not match the skill's descriptor. */
export const invalid = details => Object.assign(new Error('invalid_request'), { code: 'invalid_request', ...(details ? { details } : {}) });

/** Checks the caller's input against the skill's descriptor schema (the same validator the chat tools use). Returns the input. */
export function checkInput(schema, input) {
  if (!input || typeof input !== 'object' || Array.isArray(input)) throw invalid();
  const v = validateArgs(schema, input);
  if (!v.ok) throw invalid({ errors: v.errors });
  return input;
}

/** Throws invalid_request when an array field breaks its size or uniqueness rule (the validator has no minItems / maxItems). */
export function checkList(name, list, { min = 1, max = 50 } = {}) {
  if (!Array.isArray(list) || list.length < min || list.length > max) throw invalid({ errors: [`${name}: needs ${min} to ${max} items`] });
  if (new Set(list.map(String)).size !== list.length) throw invalid({ errors: [`${name}: items must be unique`] });
}

/** Calls one chat tool through runTool. A refused call throws with the tool's own error text as its code. */
export async function callTool(ctx, name, args, run = runTool) {
  const r = await run(ctx, name, JSON.stringify(args));
  if (!r?.ok) {
    const code = r?.data?.error ?? 'tool_error';
    throw Object.assign(new Error(code), { code, details: r?.data });
  }
  return r.data;
}

/**
 * The wave tool's arguments for one wave. `nodes` (optional) become item prefixes "<node>:" so every item of those nodes is included
 * (the wave tool takes item keys or prefixes ending in ":"). `exclude` is passed through as item keys. Absent nodes: the wave's scope is all.
 */
export function waveArgs({ project_id, wave, step = 'estimate', nodes, exclude }) {
  return {
    action: step === 'request' ? 'request_approval' : 'estimate',
    project_id,
    wave,
    ...(nodes ? { include: nodes.map(n => `${n}:`) } : {}),
    ...(exclude?.length ? { exclude } : {}),
  };
}
