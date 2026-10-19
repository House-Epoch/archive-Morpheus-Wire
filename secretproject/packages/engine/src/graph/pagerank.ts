/**
 * PageRank — Iterative Graph Importance
 * ======================================
 * Ported from coalescent project pagerank.py
 *
 * Unlike raw mention counts, PageRank propagates importance through
 * the graph. A character connected to important characters becomes
 * more important — even if they're rarely mentioned directly.
 *
 * damping = 0.85, convergence = 1e-6, max 100 iterations.
 */

import type { Graph } from './types.js';

export interface PageRankOptions {
  damping?: number;        // default 0.85
  convergence?: number;    // default 1e-6
  maxIterations?: number;  // default 100
}

/**
 * Compute PageRank scores for all nodes in the graph.
 * Returns Map<entityName, score> where scores sum to ~1.0.
 */
export function computePageRank(
  graph: Graph,
  options: PageRankOptions = {}
): Map<string, number> {
  const d = options.damping ?? 0.85;
  const epsilon = options.convergence ?? 1e-6;
  const maxIter = options.maxIterations ?? 100;

  const nodeNames = Array.from(graph.adjacency.keys());
  const N = nodeNames.length;

  if (N === 0) return new Map();

  // Initialize all scores to 1/N
  let scores = new Map<string, number>();
  for (const name of nodeNames) {
    scores.set(name, 1 / N);
  }

  // Precompute outgoing weight sums for normalization
  const outWeightSum = new Map<string, number>();
  for (const [name, neighbors] of graph.adjacency) {
    let sum = 0;
    for (const w of neighbors.values()) sum += w;
    outWeightSum.set(name, sum);
  }

  // Iterate until convergence
  let iterations = 0;
  for (let iter = 0; iter < maxIter; iter++) {
    const newScores = new Map<string, number>();
    let maxDelta = 0;

    for (const name of nodeNames) {
      // Sum contributions from all neighbors pointing to this node
      let sum = 0;
      const neighbors = graph.adjacency.get(name);
      if (neighbors) {
        for (const [neighbor, weight] of neighbors) {
          const neighborScore = scores.get(neighbor) ?? 0;
          const neighborOutWeight = outWeightSum.get(neighbor) ?? 1;
          sum += (neighborScore * weight) / neighborOutWeight;
        }
      }

      const newScore = (1 - d) / N + d * sum;
      newScores.set(name, newScore);

      const delta = Math.abs(newScore - (scores.get(name) ?? 0));
      if (delta > maxDelta) maxDelta = delta;
    }

    scores = newScores;
    iterations = iter + 1;

    if (maxDelta < epsilon) break;
  }

  return scores;
}

/**
 * Get PageRank results sorted by score (descending).
 */
export function rankedPageRank(
  graph: Graph,
  options?: PageRankOptions
): Array<{ name: string; score: number }> {
  const scores = computePageRank(graph, options);
  return Array.from(scores.entries())
    .map(([name, score]) => ({ name, score }))
    .sort((a, b) => b.score - a.score);
}
