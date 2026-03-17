/**
 * Community Detection — Label Propagation
 * =========================================
 * Each node starts with its own label. On each iteration, every node
 * adopts the most common label among its neighbors (weighted by edge weight).
 * Converges when no labels change.
 *
 * Discovers natural entity clusters from graph structure alone —
 * without being told what the factions are.
 */

import type { Graph } from './types.js';

export interface Community {
  id: string;
  members: string[];
  size: number;
}

/**
 * Detect communities via weighted label propagation.
 * Returns Map<entityName, communityLabel>.
 */
export function detectCommunities(
  graph: Graph,
  maxIterations = 50
): Map<string, string> {
  const nodeNames = Array.from(graph.adjacency.keys());
  const labels = new Map<string, string>();

  // Initialize: each node is its own community
  for (const name of nodeNames) {
    labels.set(name, name);
  }

  for (let iter = 0; iter < maxIterations; iter++) {
    let changed = false;

    // Shuffle node order to avoid oscillation
    const shuffled = [...nodeNames].sort(() => Math.random() - 0.5);

    for (const node of shuffled) {
      const neighbors = graph.adjacency.get(node);
      if (!neighbors || neighbors.size === 0) continue;

      // Count weighted votes for each label among neighbors
      const labelVotes = new Map<string, number>();
      for (const [neighbor, weight] of neighbors) {
        const neighborLabel = labels.get(neighbor) ?? neighbor;
        labelVotes.set(neighborLabel, (labelVotes.get(neighborLabel) ?? 0) + weight);
      }

      // Pick the label with the most votes
      let bestLabel = labels.get(node)!;
      let bestVotes = 0;
      for (const [label, votes] of labelVotes) {
        if (votes > bestVotes) {
          bestVotes = votes;
          bestLabel = label;
        }
      }

      if (bestLabel !== labels.get(node)) {
        labels.set(node, bestLabel);
        changed = true;
      }
    }

    if (!changed) break;
  }

  return labels;
}

/**
 * Group communities into named clusters with member lists.
 * Sorts by size (largest first).
 */
export function getCommunityList(labels: Map<string, string>): Community[] {
  const groups = new Map<string, string[]>();

  for (const [name, label] of labels) {
    if (!groups.has(label)) groups.set(label, []);
    groups.get(label)!.push(name);
  }

  return Array.from(groups.entries())
    .map(([id, members]) => ({ id, members, size: members.length }))
    .sort((a, b) => b.size - a.size);
}
