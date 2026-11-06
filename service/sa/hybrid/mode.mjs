// Which graph build the Story Atom tools run. The hybrid is the default; the legacy engine stays reachable for one release
// as a rollback: STORY_ATOM_BUILD=legacy in the environment, or build: 'legacy' in the run config. Config wins over env.
export const HYBRID_STEPS = Object.freeze(['roster', 'time_graph', 'grouped', 'culture_bind', 'enrich', 'l5', 'l6', 'staging', 'compile', 'write']);

const MODES = new Set(['hybrid', 'legacy']);
const clean = value => (typeof value === 'string' ? value.trim().toLowerCase() : '');

export function buildMode(config = {}, env = process.env) {
  const fromConfig = clean(config?.build);
  if (MODES.has(fromConfig)) return fromConfig;
  const fromEnv = clean(env?.STORY_ATOM_BUILD);
  if (MODES.has(fromEnv)) return fromEnv;
  return 'hybrid';
}
