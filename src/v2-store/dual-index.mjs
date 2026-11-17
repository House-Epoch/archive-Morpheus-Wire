import {
  CARD_PREFIX_PATTERN,
  ENTITY_LINK_PATTERN,
  evaluateDependencies,
  isEntityUlid,
  validateDualLinkIndex,
} from '@morpheus/contracts';

/**
 * Normalizes `@entity:ent_<ulid>`, `@ent_<ulid>`, or `ent_<ulid>` to bare `ent_<ulid>`.
 * @param {string} ref
 * @returns {string}
 */
export function normalizeEntityRef(ref) {
  if (typeof ref !== 'string') return '';
  const match = ref.match(ENTITY_LINK_PATTERN);
  return match ? match[1] : ref;
}

/**
 * Loads separate `class_lexicon` and `cards` indices for a single project.
 * Entity links (`@entity` / `ent_<ulid>`) and card links (`@card` / `@wardrobe:...`)
 * never share an index.
 * @param {import('postgres').Sql} tx
 * @param {string} projectId
 */
export async function loadProjectLinkIndices(tx, projectId) {
  const [entityRows, cardRows] = await Promise.all([
    tx`
      SELECT entity_id, canonical_name, display_label, entity_class, scoped_aliases, authorship, revision
      FROM story_private.class_lexicon
      WHERE project_id = ${projectId}
    `,
    tx`
      SELECT card_id, card_type, natural_key, facets, authorship, revision
      FROM story_private.cards
      WHERE project_id = ${projectId}
    `,
  ]);

  const entityMap = new Map();
  const entityIds = new Set();
  for (const row of entityRows) {
    entityMap.set(row.entity_id, row);
    entityIds.add(row.entity_id);
  }

  const cardMap = new Map();
  const cardRefs = new Set();
  for (const row of cardRows) {
    cardMap.set(row.card_id, row);
    cardRefs.add(row.card_id);
    if (row.natural_key) {
      cardRefs.add(row.natural_key);
      cardMap.set(row.natural_key, row);
      if (!row.natural_key.startsWith('@')) {
        const typedRef = `@${row.card_type}:${row.natural_key}`;
        cardRefs.add(typedRef);
        cardMap.set(typedRef, row);
        const genericRef = `@card:${row.natural_key}`;
        cardRefs.add(genericRef);
        cardMap.set(genericRef, row);
      }
    }
  }

  return { entityMap, entityIds, cardMap, cardRefs };
}

/**
 * Resolves a list of typed references (`{ kind: 'entity' | 'card', ref, cardType? }`)
 * strictly through the Dual Link Index (`story_private.class_lexicon` vs `story_private.cards`).
 * Reports tombstones if a resolved entity/card has been merged or split.
 * @param {import('postgres').Sql} tx
 * @param {string} projectId
 * @param {Array<{ kind: 'entity' | 'card', ref: string, cardType?: string }>} references
 */
export async function resolveDualLinks(tx, projectId, references) {
  const indices = await loadProjectLinkIndices(tx, projectId);
  const validation = validateDualLinkIndex(references, {
    classLexicon: indices.entityIds,
    cards: indices.cardRefs,
  });

  const resolved = [];
  for (const item of references) {
    if (!item || typeof item !== 'object') continue;
    if (item.kind === 'entity') {
      const normalized = normalizeEntityRef(item.ref);
      const row = indices.entityMap.get(normalized) ?? null;
      if (row) {
        const tombstone = Array.isArray(row.scoped_aliases)
          ? row.scoped_aliases.find((a) => a && typeof a === 'object' && a._tombstone)?.['_tombstone'] ?? null
          : null;
        resolved.push({
          kind: 'entity',
          ref: item.ref,
          entityId: row.entity_id,
          canonicalName: row.canonical_name,
          displayLabel: row.display_label,
          authorship: row.authorship,
          tombstone,
        });
      }
    } else if (item.kind === 'card') {
      const key = item.ref;
      const altKey = typeof key === 'string' && !key.startsWith('@') ? `@card:${key}` : key;
      const row = indices.cardMap.get(key) ?? indices.cardMap.get(altKey) ?? null;
      if (row) {
        resolved.push({
          kind: 'card',
          ref: item.ref,
          cardId: row.card_id,
          cardType: row.card_type,
          naturalKey: row.natural_key,
          authorship: row.authorship,
          tombstone: row.facets?._tombstone ?? null,
        });
      }
    }
  }

  return {
    valid: validation.valid,
    errors: validation.errors,
    resolved,
  };
}

/**
 * Evaluates prerequisite dependencies for an out-of-order submission.
 * Merges optional caller-provided `availableIds` / `availableRevisions` with live
 * `story_private` revisions/IDs from the current transaction when `tx` & `projectId` are supplied.
 * Never discards valid submissions; returns `status: 'pending'` + ordered `prerequisite_notice`s.
 * @param {string} contractId
 * @param {Record<string, unknown>} item
 * @param {{
 *   tx?: import('postgres').Sql,
 *   projectId?: string,
 *   availableIds?: Set<string> | string[],
 *   availableRevisions?: Record<string, number>,
 * }} [options]
 */
export async function evaluateSubmissionDependencies(contractId, item, options = {}) {
  const availableIds = new Set(options.availableIds ? Array.from(options.availableIds) : []);
  const availableRevisions = { ...(options.availableRevisions || {}) };

  if (options.tx && options.projectId) {
    const [lexRows, cardRows, planRows] = await Promise.all([
      options.tx`
        SELECT entity_id, revision, authorship
        FROM story_private.class_lexicon
        WHERE project_id = ${options.projectId} AND authorship <> 'retired'
      `,
      options.tx`
        SELECT card_id, card_type, natural_key, authorship
        FROM story_private.cards
        WHERE project_id = ${options.projectId} AND authorship <> 'retired'
      `,
      options.tx`
        SELECT MAX(revision)::int AS max_rev
        FROM story_private.presentation_plans
        WHERE project_id = ${options.projectId}
      `,
    ]);

    for (const r of lexRows) {
      availableIds.add(r.entity_id);
    }
    if (lexRows.length > 0 && availableRevisions['story.class_lexicon/1'] === undefined) {
      availableRevisions['story.class_lexicon/1'] = Math.max(...lexRows.map((r) => Number(r.revision)));
    }
    for (const c of cardRows) {
      availableIds.add(c.card_id);
      if (c.natural_key) availableIds.add(c.natural_key);
    }
    const maxPlanRev = planRows[0]?.max_rev;
    if (typeof maxPlanRev === 'number' && maxPlanRev > 0 && availableRevisions['story.presentation_plan/1'] === undefined) {
      availableRevisions['story.presentation_plan/1'] = maxPlanRev;
    }
  }

  return evaluateDependencies(contractId, item, { availableIds, availableRevisions });
}

export { CARD_PREFIX_PATTERN, ENTITY_LINK_PATTERN, isEntityUlid };
