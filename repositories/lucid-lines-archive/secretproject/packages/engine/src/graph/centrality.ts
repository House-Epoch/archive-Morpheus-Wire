/**
 * Centrality — Betweenness + Degree
 * ===================================
 * Betweenness centrality: how often a node sits on the shortest path
 * between two other nodes. High betweenness = bridge character.
 *
 * Uses Brandes' algorithm (O(V*E)) — fast enough for screenplay graphs
 * which typically have <200 nodes and <2000 edges.
 */

import type { Graph } from './types.js';

/**
 * Compute betweenness centrality for all nodes.
 * Returns Map<entityName, score> normalized to [0, 1].
 *
 * Brandes' algorithm for unweighted shortest paths.
 */
export function computeBetweenness(graph: Graph): Map<string, number> {
  const nodeNames = Array.from(graph.adjacency.keys());
  const N = nodeNames.length;
  const cb = new Map<string, number>();

  for (const name of nodeNames) cb.set(name, 0);

  if (N <= 2) return cb;

  // Brandes' algorithm
  for (const s of nodeNames) {
    // BFS from source s
    const stack: string[] = [];
    const pred = new Map<string, string[]>();
    const sigma = new Map<string, number>(); // number of shortest paths
    const dist = new Map<string, number>();
    const delta = new Map<string, number>();

    for (const v of nodeNames) {
      pred.set(v, []);
      sigma.set(v, 0);
      dist.set(v, -1);
      delta.set(v, 0);
    }

    sigma.set(s, 1);
    dist.set(s, 0);
    const queue: string[] = [s];

    while (queue.length > 0) {
      const v = queue.shift()!;
      stack.push(v);

      const neighbors = graph.adjacency.get(v);
      if (!neighbors) continue;

      for (const w of neighbors.keys()) {
        // w found for the first time?
        if (dist.get(w)! < 0) {
          queue.push(w);
          dist.set(w, dist.get(v)! + 1);
        }
        // shortest path to w via v?
        if (dist.get(w) === dist.get(v)! + 1) {
          sigma.set(w, sigma.get(w)! + sigma.get(v)!);
          pred.get(w)!.push(v);
        }
      }
    }

    // Accumulation — back-propagation of dependencies
    while (stack.length > 0) {
      const w = stack.pop()!;
      for (const v of pred.get(w)!) {
        const contribution = (sigma.get(v)! / sigma.get(w)!) * (1 + delta.get(w)!);
        delta.set(v, delta.get(v)! + contribution);
      }
      if (w !== s) {
        cb.set(w, cb.get(w)! + delta.get(w)!);
      }
    }
  }

  // Normalize by (N-1)*(N-2) for undirected graph
  const normFactor = (N - 1) * (N - 2);
  if (normFactor > 0) {
    for (const [name, score] of cb) {
      cb.set(name, score / normFactor);
    }
  }

  return cb;
}

/**
 * Compute degree centrality for all nodes.
 * degree_centrality = number_of_connections / (N - 1)
 */
export function computeDegreeCentrality(graph: Graph): Map<string, number> {
  const nodeNames = Array.from(graph.adjacency.keys());
  const N = nodeNames.length;
  const result = new Map<string, number>();

  if (N <= 1) {
    for (const name of nodeNames) result.set(name, 0);
    return result;
  }

  for (const name of nodeNames) {
    const neighbors = graph.adjacency.get(name);
    const degree = neighbors ? neighbors.size : 0;
    result.set(name, degree / (N - 1));
  }

  return result;
}
