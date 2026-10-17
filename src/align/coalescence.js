/**
 * Step 2.1: Disjoint-Set (Union-Find) Coalescence Resolver
 * Merges provisional entities and partial names into Canonical Master Nodes
 * using the 4-Rank Specificity Hierarchy:
 * Rank 1: Full Proper Name ("Bill Hampshire")
 * Rank 2: Title / Surname ("Officer Reed")
 * Rank 3: First Name / Moniker ("Bill", "Evan")
 * Rank 4: Visual Descriptor ("A Limping Man", "Provisional Stub")
 */

export class DisjointSetCoalescence {
  constructor(initialEntities = []) {
    // canonical_id -> entity record
    this.entities = new Map();
    // child_id -> winner_canonical_id
    this.redirectMap = new Map();

    for (const ent of initialEntities) {
      this.entities.set(ent.canonical_id, {
        ...ent,
        akas: ent.akas || [ent.display_name],
        merged_into_id: null
      });
    }
  }

  find(id) {
    let current = id;
    while (this.redirectMap.has(current)) {
      current = this.redirectMap.get(current);
    }
    // Path compression
    if (current !== id) {
      this.redirectMap.set(id, current);
    }
    return current;
  }

  /**
   * Coalesce two entities together.
   * Lower rank integer wins (Rank 1 wins over Rank 2, 3, 4).
   */
  coalesce(entityIdA, entityIdB) {
    const rootAId = this.find(entityIdA);
    const rootBId = this.find(entityIdB);

    if (rootAId === rootBId) return rootAId; // Already coalesced

    const entA = this.entities.get(rootAId);
    const entB = this.entities.get(rootBId);

    if (!entA || !entB) return rootAId;

    // Winner selection: Lower rank integer wins
    let winner, loser;
    if (entA.specificity_rank <= entB.specificity_rank) {
      winner = entA;
      loser = entB;
    } else {
      winner = entB;
      loser = entA;
    }

    // 1. Fold loser's akas and display name into winner
    const mergedAkas = new Set([...winner.akas, ...loser.akas, loser.display_name, loser.canonical_id]);
    winner.akas = Array.from(mergedAkas);

    // 2. Union active temporal points
    const mergedTps = new Set([...winner.active_tps, ...loser.active_tps]);
    winner.active_tps = Array.from(mergedTps).sort();

    // 3. Mark loser as merged and point to winner
    loser.merged_into_id = winner.canonical_id;
    this.redirectMap.set(loser.canonical_id, winner.canonical_id);

    return winner.canonical_id;
  }

  /**
   * Resolves an array of entity IDs, returning canonical master IDs without duplicates.
   */
  resolveEntityIds(entityIds) {
    const canonicals = new Set();
    for (const id of entityIds) {
      canonicals.add(this.find(id));
    }
    return Array.from(canonicals);
  }

  /**
   * Returns only active canonical master entities (omits merged losers)
   */
  getActiveEntities() {
    return Array.from(this.entities.values()).filter(e => e.merged_into_id === null);
  }
}
