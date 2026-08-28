/**
 * Turning graph ids into words a reader recognises.
 *
 * Outline items reference cast, locations and props by id (`cast_lyra`,
 * `loc_high_forest`). Printing those raw put database keys on the page —
 * live on app.morpheuswire.io every shot card in the Script tab was
 * captioned with them. The entity's real name wins when it has loaded;
 * otherwise a readable version of the id stands in, because the outline
 * arrives before the entities do.
 */

/** Prefixes that name the kind of thing, which the surrounding UI already
 *  makes obvious. */
const ID_PREFIXES = /^(cast|loc|subloc|prop|xtr|state|age|mode|entity|scene|beat|frame)_/;

/**
 * Replaces entity tags embedded in authored prose with reader-facing names.
 * The database ids remain untouched everywhere else; this is only for text
 * that a member reads in the studio.
 */
export function humanizeEntityTags(value: string, names?: Record<string, string>): string {
  return value.replace(
    /\b(?:cast|loc|subloc|prop|xtr|entity)_[a-z0-9_-]+\b/gi,
    (entityId) => displayName(entityId, names),
  );
}

/** `subloc_dance_terrace` → "Dance terrace". */
export function prettifyId(value: string): string {
  const stripped = value.trim().replace(ID_PREFIXES, '').replace(/[_-]+/g, ' ').trim();
  if (!stripped) return value.trim();
  return stripped.charAt(0).toUpperCase() + stripped.slice(1);
}

/** The user's own name for an id when we have it, a readable id when not. */
export function displayName(value: string, names?: Record<string, string>): string {
  const raw = value.trim();
  if (!raw) return '';
  const known = names?.[raw];
  if (known) return known;
  return prettifyId(raw);
}

/**
 * "Lyra · festival dance" rather than "cast_lyra · state_lyra_festival_dance".
 * State ids repeat the entity they belong to, so that repetition is dropped
 * once the entity is already named beside it.
 */
export function displayState(
  entityId: string,
  stateId: string,
  names?: Record<string, string>,
): string {
  const entity = displayName(entityId, names);
  if (!stateId) return entity;
  let state = prettifyId(stateId);
  const bareEntity = entityId.replace(ID_PREFIXES, '').replace(/[_-]+/g, ' ').trim();
  if (bareEntity) {
    // `(\s+|$)` matters: a state id that is only the entity name
    // (`state_lyra`) has to strip to nothing, or the pill reads "Lyra · lyra".
    state = state.replace(new RegExp(`^${bareEntity}(\\s+|$)`, 'i'), '').trim();
  }
  if (!state) return entity;
  return entity ? `${entity} · ${state.toLowerCase()}` : state;
}
