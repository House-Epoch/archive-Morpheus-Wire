// Read-only allowlist for the page's generic POST /studio-api/call. Exact names only; approvals and anything in the
// chat registry's FORBIDDEN set are always denied, whatever the list says.
import { FORBIDDEN } from './tools.mjs';

export const CALL_ALLOW = Object.freeze({
  sa: Object.freeze(['story_atom_find', 'story_atom_node', 'story_atom_window', 'story_atom_flags']),
  mw: Object.freeze([]),
  sdk: Object.freeze(['open_workspace', 'get_project_state', 'list_media', 'list_node_media', 'get_media_delivery']),
});

const NEVER = new Set([
  'story_atom_press', 'story_atom_approve', 'story_atom_approval', 'get_approval_state',
  'request_wave_approval', 'morpheus_request_wave_approval',
]);

/** True only for an exact listed name on an own-property service, and never for an approval or forbidden tool. */
export function callAllowed(service, name) {
  if (typeof service !== 'string' || typeof name !== 'string') return false;
  if (FORBIDDEN.has(name) || NEVER.has(name)) return false;
  if (!Object.hasOwn(CALL_ALLOW, service)) return false;
  const list = CALL_ALLOW[service];
  return Array.isArray(list) && list.includes(name);
}
