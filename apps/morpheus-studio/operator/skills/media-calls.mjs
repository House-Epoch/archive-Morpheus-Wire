// Shared by the six media skills (generate-cast-references, generate-location-references, generate-prop-references, suggest-states,
// build-storyboard, make-references). Each skill's entry maps its inputs onto chat tools of studio/tools.mjs through runTool, the same
// path the chat agent takes, so the tool's own validation and guards still apply. No behaviour of its own.
import { runTool, validateArgs } from '../tools.mjs';

export const PROJECT = { type: 'string', pattern: '^project_[a-z0-9_]{1,160}$', description: 'An existing Story Atom project.' };
export const NODE = { type: 'string', pattern: '^[a-z][a-z0-9]*(_[a-z0-9]+)*$', maxLength: 160, description: 'A graph node id.' };
export const TIME_POINT = { type: 'string', pattern: '^time_point_[0-9a-z_]{1,60}$', maxLength: 80, description: 'A time point id.' };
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
 * The wave tool's arguments for one approval request. `nodes` (optional) become item prefixes "<node>:" so every item of those nodes is
 * included (the wave tool takes item keys or prefixes ending in ":"). `exclude` is passed through as item keys. Absent nodes: the wave's
 * scope is all. The approval card returned carries the price the person sees.
 */
export function waveArgs({ project_id, workspace_id, wave, nodes, exclude }) {
  return {
    action: 'request_approval',
    project_id,
    ...(workspace_id ? { workspace_id } : {}),
    wave,
    ...(nodes ? { include: nodes.map(n => `${n}:`) } : {}),
    ...(exclude?.length ? { exclude } : {}),
  };
}

export const WAVE_ID = { type: 'string', pattern: '^wave_[0-9a-f]{32}$', description: 'The finished wave to review.' };
export const DECISION = {
  type: 'object',
  properties: {
    item: { type: 'string', minLength: 1, maxLength: 200, description: 'An item key from the results list.' },
    decision: { type: 'string', enum: ['keep', 'redo'] },
    note: { type: 'string', maxLength: 500 },
  },
  required: ['item', 'decision'],
  additionalProperties: false,
};

/** Throws invalid_request unless decisions hold 1 to 500 entries, each item once (the validator has no uniqueness rule for objects). */
export function checkDecisions(decisions) {
  if (!Array.isArray(decisions) || decisions.length < 1 || decisions.length > 500) throw invalid({ errors: ['decisions: needs 1 to 500 items'] });
  if (new Set(decisions.map(d => d.item)).size !== decisions.length) throw invalid({ errors: ['decisions: each item once'] });
}

/** The review tool's arguments: only the fields the action takes (undefined ones are left out). */
export function reviewArgs({ project_id, action, wave_id, decisions }) {
  return Object.fromEntries(Object.entries({ action, project_id, wave_id, decisions }).filter(([, v]) => v !== undefined));
}

export const MEDIA = { type: 'string', pattern: '^media_[0-9a-f]{32}$', description: 'An existing media id.' };
export const GROUNDING_NOTE = 'Grounding media, e.g. from SpatialLang, if applicable.';

/**
 * Links each grounding media to its slot (role board, through the media tool's ground action) one after another, before the wave is
 * asked for. `items` are { node, slot, media_id }. A repeat is the same keyed write, so it does not duplicate.
 */
export async function linkGrounding(ctx, project_id, items, run = runTool) {
  for (const it of items) await callTool(ctx, 'media', { action: 'ground', project_id, node: it.node, slot: it.slot, media_id: it.media_id }, run);
}
