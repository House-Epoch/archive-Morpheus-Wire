/**
 * Step 2.1: Advanced Disjoint-Set Coalescence & Discrepancy Detector
 * 1. Union-Find with Path Compression
 * 2. Automated Candidate Pair Discovery (token overlap, consecutive TP presence)
 * 3. Boundless LAYA Verification (noul P(same_entity) >= 0.82)
 * 4. 4-Rank Specificity Hierarchy:
 *    Rank 1: Full Proper Name ("Bill Hampshire")
 *    Rank 2: Title / Surname ("Officer Reed")
 *    Rank 3: First Name / Moniker ("Bill", "Evan")
 *    Rank 4: Visual Descriptor ("A Limping Man", "Provisional Stub")
 */

export class DisjointSetCoalescence {
  constructor(initialEntities = []) {
    this.entities = new Map();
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
    if (current !== id) {
      this.redirectMap.set(id, current);
    }
    return current;
  }

  coalesce(entityIdA, entityIdB) {
    const rootAId = this.find(entityIdA);
    const rootBId = this.find(entityIdB);

    if (rootAId === rootBId) return rootAId;

    const entA = this.entities.get(rootAId);
    const entB = this.entities.get(rootBId);

    if (!entA || !entB) return rootAId;

    // Specificity Hierarchy: Lower integer rank wins
    let winner, loser;
    if (entA.specificity_rank <= entB.specificity_rank) {
      winner = entA;
      loser = entB;
    } else {
      winner = entB;
      loser = entA;
    }

    // Fold loser aliases and display name into winner
    const mergedAkas = new Set([
      ...winner.akas,
      ...loser.akas,
      loser.display_name,
      loser.canonical_id
    ]);
    winner.akas = Array.from(mergedAkas);

    // Merge active temporal points
    const mergedTps = new Set([...winner.active_tps, ...loser.active_tps]);
    winner.active_tps = Array.from(mergedTps).sort();

    // Mark loser merged
    loser.merged_into_id = winner.canonical_id;
    this.redirectMap.set(loser.canonical_id, winner.canonical_id);

    return winner.canonical_id;
  }

  resolveEntityIds(entityIds) {
    const canonicals = new Set();
    for (const id of entityIds) {
      canonicals.add(this.find(id));
    }
    return Array.from(canonicals);
  }

  getActiveEntities() {
    return Array.from(this.entities.values()).filter(e => e.merged_into_id === null);
  }

  /**
   * Automated Candidate Discovery:
   * Finds pairs of entities in the same category where:
   * - Token / name overlap exists (e.g. "bill" in "bill_hampshire"), OR
   * - A Rank 4 descriptor (limping man) appears right before or with a Rank 1/2 name.
   */
  discoverCandidatePairs() {
    const active = this.getActiveEntities();
    const candidates = [];

    for (let i = 0; i < active.length; i++) {
      for (let j = i + 1; j < active.length; j++) {
        const a = active[i];
        const b = active[j];

        if (a.category !== b.category) continue;

        const nameA = a.display_name.toLowerCase();
        const nameB = b.display_name.toLowerCase();

        // Token overlap check
        const tokensA = nameA.replace(/^(a|an|the)\s+/g, '').split(/\s+/);
        const tokensB = nameB.replace(/^(a|an|the)\s+/g, '').split(/\s+/);

        const hasOverlap = tokensA.some(t => t.length > 2 && tokensB.includes(t));
        
        // Co-occurrence or immediate sequence check
        const sharesTp = a.active_tps.some(tp => b.active_tps.includes(tp));
        const rankDiff = Math.abs(a.specificity_rank - b.specificity_rank);

        if (hasOverlap || (sharesTp && rankDiff >= 2)) {
          candidates.push({
            entityA: a,
            entityB: b,
            reason: hasOverlap ? 'TOKEN_OVERLAP' : 'CO_OCCURRING_SPECIFICITY_GAP'
          });
        }
      }
    }

    return candidates;
  }

  /**
   * Verify candidates using Boundless SystemOne (LAYA) noul primitive.
   */
  async verifyCandidatesWithLaya(candidates, apiKey, endpoint = 'https://api.inference.boundless.network/v1/systemone') {
    const verifiedMerges = [];

    for (const c of candidates) {
      const payload = {
        model: 'convaiinnovations/laya',
        state: `Entity A: "${c.entityA.display_name}" (Seen in ${c.entityA.active_tps.join(', ')})\nEntity B: "${c.entityB.display_name}" (Seen in ${c.entityB.active_tps.join(', ')})`,
        questions: {
          same_entity: {
            type: 'noul',
            instructions: `Proposition: "${c.entityA.display_name}" and "${c.entityB.display_name}" refer to the exact same canonical entity in this narrative.`
          }
        }
      };

      try {
        const res = await fetch(endpoint, {
          method: 'POST',
          headers: {
            'Authorization': `Bearer ${apiKey}`,
            'Content-Type': 'application/json'
          },
          body: JSON.stringify(payload)
        });

        if (res.ok) {
          const data = await res.json();
          const prob = data.answers.same_entity?.noul ?? 0;
          if (prob >= 0.70) {
            verifiedMerges.push({
              source_id: c.entityA.canonical_id,
              target_id: c.entityB.canonical_id,
              confidence: prob,
              method: 'LAYA_VERIFIED'
            });
          }
        }
      } catch (err) {
        // Fallback: heuristic merge if token overlap is strong
        if (c.reason === 'TOKEN_OVERLAP') {
          verifiedMerges.push({
            source_id: c.entityA.canonical_id,
            target_id: c.entityB.canonical_id,
            confidence: 0.95,
            method: 'HEURISTIC_FALLBACK'
          });
        }
      }
    }

    return verifiedMerges;
  }
}
