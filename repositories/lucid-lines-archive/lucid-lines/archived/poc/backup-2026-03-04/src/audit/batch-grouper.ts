/**
 * Batch Grouper — Graph-Closeness Batching
 * ==========================================
 * Groups entities by graph proximity for parallel processing.
 * Entities that share edges should be in the same batch so the
 * LLM can resolve relationships within a single context window.
 *
 * Strategy:
 *   1. Start with graph community assignments as initial clusters
 *   2. Split large communities into sub-groups by edge density
 *   3. Group orphans (no edges) by entity type
 *   4. Each batch includes 1-hop neighbor context
 *
 * Zero API cost. Pure graph computation.
 */

import type { ScoredEntity } from './type-scorer.js';
import type { AliasGroup } from './alias-detector.js';

// ─── Types ─────────────────────────────────────────────────

export interface EntityBatch {
  id: number;
  entities: string[];           // entity names in this batch
  reason: string;               // why these are grouped
  entityDetails: Map<string, ScoredEntity>;  // full scored data per entity
  neighborContext: string[];    // 1-hop neighbor names (for LLM context)
  aliasGroups: AliasGroup[];    // alias groups within this batch
}

// ─── Batch Building ───────────────────────────────────────

/**
 * Build graph-closeness batches for parallel processing.
 *
 * @param entities - Scored entities (confirmed + ambiguous)
 * @param communities - Map<entityName, communityId> from graph community detection
 * @param graphEdges - Map<entityName, Set<neighborName>> from graph adjacency
 * @param aliasGroups - Detected alias groups
 * @param maxBatchSize - Maximum entities per batch (default 15)
 */
export function buildClosenessBatches(
  entities: ScoredEntity[],
  communities: Map<string, string>,
  graphEdges: Map<string, Set<string>>,
  aliasGroups: AliasGroup[],
  maxBatchSize = 15
): EntityBatch[] {
  const batches: EntityBatch[] = [];
  const assigned = new Set<string>();
  let batchId = 0;

  // Build entity lookup
  const entityMap = new Map<string, ScoredEntity>();
  for (const e of entities) {
    entityMap.set(e.name, e);
  }

  // Build alias lookup: entity → canonical
  const aliasToCanonical = new Map<string, string>();
  for (const group of aliasGroups) {
    for (const alias of group.aliases) {
      aliasToCanonical.set(alias, group.canonical);
    }
  }

  // ── Step 1: Group by graph community ──
  const communityGroups = new Map<string, string[]>();
  for (const entity of entities) {
    if (assigned.has(entity.name)) continue;

    const communityId = communities.get(entity.name) ?? 'orphan';

    if (!communityGroups.has(communityId)) {
      communityGroups.set(communityId, []);
    }
    communityGroups.get(communityId)!.push(entity.name);
  }

  // ── Step 2: Split large communities, build batches ──
  for (const [communityId, members] of communityGroups) {
    if (communityId === 'orphan') continue; // handle orphans separately

    if (members.length <= maxBatchSize) {
      // Whole community fits in one batch
      const batch = createBatch(
        batchId++,
        members,
        `Community: ${communityId}`,
        entityMap,
        graphEdges,
        aliasGroups
      );
      batches.push(batch);
      members.forEach(m => assigned.add(m));
    } else {
      // Split large community by sub-clustering
      const subGroups = splitCommunity(members, graphEdges, maxBatchSize);
      for (const subGroup of subGroups) {
        const batch = createBatch(
          batchId++,
          subGroup,
          `Community: ${communityId} (sub-group)`,
          entityMap,
          graphEdges,
          aliasGroups
        );
        batches.push(batch);
        subGroup.forEach(m => assigned.add(m));
      }
    }
  }

  // ── Step 3: Group orphans by entity type ──
  const orphansByType = new Map<string, string[]>();
  for (const entity of entities) {
    if (assigned.has(entity.name)) continue;

    const type = entity.deducedType;
    if (!orphansByType.has(type)) {
      orphansByType.set(type, []);
    }
    orphansByType.get(type)!.push(entity.name);
  }

  for (const [type, orphans] of orphansByType) {
    // Split into batches of maxBatchSize
    for (let i = 0; i < orphans.length; i += maxBatchSize) {
      const chunk = orphans.slice(i, i + maxBatchSize);
      const batch = createBatch(
        batchId++,
        chunk,
        `Type group: ${type}`,
        entityMap,
        graphEdges,
        aliasGroups
      );
      batches.push(batch);
      chunk.forEach(m => assigned.add(m));
    }
  }

  // ── Step 4: Ensure alias groups stay together ──
  // (Move aliases into the same batch as their canonical)
  for (const group of aliasGroups) {
    const canonicalBatch = batches.find(b => b.entities.includes(group.canonical));
    if (!canonicalBatch) continue;

    for (const alias of group.aliases) {
      const aliasBatch = batches.find(b => b.entities.includes(alias));
      if (aliasBatch && aliasBatch !== canonicalBatch) {
        // Move alias to canonical's batch
        aliasBatch.entities = aliasBatch.entities.filter(e => e !== alias);
        if (!canonicalBatch.entities.includes(alias)) {
          canonicalBatch.entities.push(alias);
          const detail = entityMap.get(alias);
          if (detail) canonicalBatch.entityDetails.set(alias, detail);
        }
      }
    }
  }

  // Remove empty batches
  return batches.filter(b => b.entities.length > 0);
}

// ─── Helpers ─────────────────────────────────────────────

/**
 * Create an EntityBatch with neighbor context and alias info.
 */
function createBatch(
  id: number,
  members: string[],
  reason: string,
  entityMap: Map<string, ScoredEntity>,
  graphEdges: Map<string, Set<string>>,
  aliasGroups: AliasGroup[]
): EntityBatch {
  const entityDetails = new Map<string, ScoredEntity>();
  const neighborSet = new Set<string>();

  for (const name of members) {
    const detail = entityMap.get(name);
    if (detail) entityDetails.set(name, detail);

    // Collect 1-hop neighbors
    const neighbors = graphEdges.get(name);
    if (neighbors) {
      for (const n of neighbors) {
        if (!members.includes(n)) {
          neighborSet.add(n);
        }
      }
    }
  }

  // Find alias groups that involve any member of this batch
  const batchAliases = aliasGroups.filter(
    g => members.includes(g.canonical) || g.aliases.some(a => members.includes(a))
  );

  return {
    id,
    entities: [...members],
    reason,
    entityDetails,
    neighborContext: [...neighborSet].slice(0, 20), // cap neighbor context
    aliasGroups: batchAliases,
  };
}

/**
 * Split a large community into sub-groups by greedy edge-density clustering.
 * Entities with the most shared edges go into the same sub-group.
 */
function splitCommunity(
  members: string[],
  graphEdges: Map<string, Set<string>>,
  maxSize: number
): string[][] {
  const groups: string[][] = [];
  const remaining = new Set(members);

  while (remaining.size > 0) {
    const group: string[] = [];

    // Seed with the highest-degree remaining member
    let bestSeed = '';
    let bestDegree = -1;
    for (const name of remaining) {
      const neighbors = graphEdges.get(name);
      const degree = neighbors ? [...neighbors].filter(n => remaining.has(n)).length : 0;
      if (degree > bestDegree) {
        bestDegree = degree;
        bestSeed = name;
      }
    }

    if (!bestSeed) {
      // Fallback: just take remaining
      group.push(...remaining);
      remaining.clear();
    } else {
      group.push(bestSeed);
      remaining.delete(bestSeed);

      // Greedily add neighbors
      while (group.length < maxSize && remaining.size > 0) {
        let bestNeighbor = '';
        let bestOverlap = -1;

        for (const candidate of remaining) {
          const neighbors = graphEdges.get(candidate);
          if (!neighbors) continue;

          // Count how many current group members this candidate connects to
          let overlap = 0;
          for (const g of group) {
            if (neighbors.has(g)) overlap++;
          }

          if (overlap > bestOverlap) {
            bestOverlap = overlap;
            bestNeighbor = candidate;
          }
        }

        if (bestNeighbor && bestOverlap > 0) {
          group.push(bestNeighbor);
          remaining.delete(bestNeighbor);
        } else {
          break; // no more connected candidates
        }
      }
    }

    groups.push(group);
  }

  return groups;
}
