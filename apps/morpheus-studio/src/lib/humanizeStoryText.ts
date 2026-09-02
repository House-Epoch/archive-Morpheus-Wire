import { displayName, displayState, prettifyId } from './entityDisplayNames';

/**
 * Story Atom writes prose with graph ids in it — "cast_mara stands at the end of
 * loc_harbour_pier holding prop_lantern in mode_lantern_held" — because ids are
 * what the next agent needs. A person reading the Outline or the Script needs
 * the names. This rewrites every id token in a sentence to the name the user
 * gave it (or a readable form of the id), and turns chronicle ranges such as
 * "chr_0001 → chr_0011" into "moments 1–11". The graph is never touched; this
 * is display only.
 */

const ENTITY_TOKEN = /\b(cast|xtr|crd|loc|subloc|prop|spc|cul)_[a-z0-9]+(?:_[a-z0-9]+)*\b/gi;
const STATE_TOKEN = /\b(state|age|mode)_[a-z0-9]+(?:_[a-z0-9]+)*\b/gi;
const MOMENT_RANGE = /\bchr_(\d+)\s*(?:→|->|to)\s*chr_(\d+)\b/gi;
const MOMENT_TOKEN = /\bchr_(\d+)\b/gi;
const LANE_TOKEN = /\blane_(\d+)\b/gi;
const AT_AGE = /\s+at\s+age_[a-z0-9_]+/gi;

function ordinal(value: string): string {
  return String(parseInt(value, 10) || value);
}

function stateWords(token: string, names?: Record<string, string>): string {
  const known = names?.[token];
  if (known) return known;
  const match = token.match(/^(state|age|mode)_([a-z0-9]+)(?:_(.+))?$/i);
  if (!match) return prettifyId(token);
  const kind = match[1].toLowerCase();
  const owner = match[2];
  if (kind === 'mode') {
    // `mode_lantern_held` reads "lantern held": the prop name is part of the mode.
    return prettifyId(token).toLowerCase();
  }
  // `state_mara_waiting_for_last_ferry` alongside Mara reads "waiting for last ferry".
  const ownerId = `cast_${owner}`;
  const words = displayState(ownerId, token, names);
  const ownerName = displayName(ownerId, names);
  const stripped = words.startsWith(`${ownerName} · `) ? words.slice(ownerName.length + 3) : words;
  return (stripped || prettifyId(token)).toLowerCase();
}

export function humanizeStoryText(value: unknown, names?: Record<string, string>): string {
  const text = value == null ? '' : String(value);
  if (!text.trim()) return '';
  return text
    .replace(MOMENT_RANGE, (_m, a: string, b: string) => `moments ${ordinal(a)}–${ordinal(b)}`)
    .replace(MOMENT_TOKEN, (_m, n: string) => `moment ${ordinal(n)}`)
    .replace(LANE_TOKEN, (_m, n: string) => `timeline ${ordinal(n)}`)
    // "cast_dana at age_dana_adult — state_x" → "Dana — waiting for the ferry";
    // the age band is identity, not something to read on every line.
    .replace(AT_AGE, '')
    .replace(ENTITY_TOKEN, (token) => displayName(token, names))
    .replace(STATE_TOKEN, (token) => stateWords(token, names));
}

/** A lane label: the authored name when the packet carries it, else "Timeline N". */
export function laneLabel(
  laneId: string,
  lanes?: Array<{ cid?: string; name?: string; relation?: string }> | null,
): { title: string; relation: string } {
  const row = (lanes || []).find((lane) => String(lane.cid || '') === laneId);
  const name = String(row?.name || '').trim();
  const relation = String(row?.relation || '').trim();
  if (name) {
    return { title: name.charAt(0).toUpperCase() + name.slice(1), relation };
  }
  const number = laneId.match(/(\d+)$/)?.[1];
  return { title: number ? `Timeline ${parseInt(number, 10)}` : 'Timeline', relation };
}
