/**
 * Glyph Graph Builder — Entity relationship graph + importance scoring
 *
 * Builds character co-occurrence graph, importance ranking, scene transitions.
 * Pure TypeScript — no external deps beyond stdlib.
 *
 * Features:
 * - Co-occurrence tracking across scenes
 * - Dialogue-based relationship extraction
 * - Sequential scene transition edges
 * - 5-factor importance scoring (PageRank-like, betweenness, degree)
 */

// ═══════════════════════════════════════════════════════════════════════════════
// TYPES
// ═══════════════════════════════════════════════════════════════════════════════

export interface DialogueLine {
  speaker: string;
  text: string;
  offset: number;
}

export interface SceneFrame {
  scene_number: number;
  scene_heading: string;
  location: string;
  time_of_day: string;
  int_ext: string;
  characters_present: string[];
  dialogue_lines: DialogueLine[];
  action_description: string;
  mood_keywords: string[];
  offset: number;
}

export interface GraphNode {
  name: string;
  entityType: 'character' | 'location';
  sceneCount: number;
  dialogueCount: number;
  importance: number;
}

export interface GraphEdge {
  source: string;
  target: string;
  weight: number;
  edgeType: 'co-occurrence' | 'dialogue' | 'transition';
}

export interface EntityGraph {
  nodes: Record<string, GraphNode>;
  edges: GraphEdge[];
  sceneTransitions: Array<[number, number]>;
}

// ═══════════════════════════════════════════════════════════════════════════════
// GRAPH CONSTRUCTION
// ═══════════════════════════════════════════════════════════════════════════════

/**
 * Build entity graph from parsed scenes and dialogue.
 *
 * Edges:
 * - Character co-occurrence: characters appearing in the same scene
 * - Dialogue: speakers who talk to each other (consecutive lines)
 * - Scene transitions: sequential scene connections
 */
export function buildGraph(
  scenes: SceneFrame[],
  dialogueLines?: DialogueLine[],
): EntityGraph {
  const graph: EntityGraph = {
    nodes: {},
    edges: [],
    sceneTransitions: [],
  };

  // ── Build nodes from scene characters
  const charScenes: Record<string, number> = {};
  const charDialogue: Record<string, number> = {};

  for (const scene of scenes) {
    for (const char of scene.characters_present) {
      charScenes[char] = (charScenes[char] ?? 0) + 1;
    }
  }

  if (dialogueLines) {
    for (const dl of dialogueLines) {
      charDialogue[dl.speaker] = (charDialogue[dl.speaker] ?? 0) + 1;
    }
  }

  // Create character nodes
  const allChars = new Set<string>(Object.keys(charScenes));
  if (dialogueLines) {
    for (const dl of dialogueLines) {
      allChars.add(dl.speaker);
    }
  }

  for (const char of allChars) {
    graph.nodes[char] = {
      name: char,
      entityType: 'character',
      sceneCount: charScenes[char] ?? 0,
      dialogueCount: charDialogue[char] ?? 0,
      importance: 0,
    };
  }

  // Add location nodes
  for (const scene of scenes) {
    const loc = scene.location;
    if (!loc) continue;
    if (!(loc in graph.nodes)) {
      graph.nodes[loc] = {
        name: loc,
        entityType: 'location',
        sceneCount: 1,
        dialogueCount: 0,
        importance: 0,
      };
    } else if (graph.nodes[loc].entityType === 'location') {
      graph.nodes[loc].sceneCount += 1;
    }
  }

  // ── Co-occurrence edges
  const cooccur: Record<string, number> = {};
  for (const scene of scenes) {
    const chars = scene.characters_present;
    for (let i = 0; i < chars.length; i++) {
      for (let j = i + 1; j < chars.length; j++) {
        const key = [chars[i], chars[j]].sort().join('|||');
        cooccur[key] = (cooccur[key] ?? 0) + 1;
      }
    }
  }

  for (const [key, weight] of Object.entries(cooccur)) {
    const parts = key.split('|||');
    graph.edges.push({
      source: parts[0],
      target: parts[1],
      weight,
      edgeType: 'co-occurrence',
    });
  }

  // ── Dialogue edges
  if (dialogueLines && dialogueLines.length >= 2) {
    const sortedDl = [...dialogueLines].sort((a, b) => a.offset - b.offset);
    const dialEdges: Record<string, number> = {};

    for (let i = 0; i < sortedDl.length - 1; i++) {
      const a = sortedDl[i];
      const b = sortedDl[i + 1];
      if (a.speaker !== b.speaker) {
        const key = [a.speaker, b.speaker].sort().join('|||');
        dialEdges[key] = (dialEdges[key] ?? 0) + 1;
      }
    }

    for (const [key, weight] of Object.entries(dialEdges)) {
      const parts = key.split('|||');
      graph.edges.push({
        source: parts[0],
        target: parts[1],
        weight,
        edgeType: 'dialogue',
      });
    }
  }

  // ── Scene transitions
  for (let i = 0; i < scenes.length - 1; i++) {
    graph.sceneTransitions.push([
      scenes[i].scene_number,
      scenes[i + 1].scene_number,
    ]);
  }

  // ── Compute importance
  computeImportance(graph);

  return graph;
}

// ═══════════════════════════════════════════════════════════════════════════════
// IMPORTANCE SCORING
// ═══════════════════════════════════════════════════════════════════════════════

/**
 * 5-factor importance scoring (simplified PageRank-like).
 *
 * Factors:
 * 1. Scene presence (how many scenes)
 * 2. Dialogue volume (how many lines)
 * 3. Degree centrality (how many unique connections)
 * 4. Edge weight sum (total co-occurrence strength)
 * 5. Type weight (characters > locations)
 */
function computeImportance(graph: EntityGraph): void {
  const nodeNames = Object.keys(graph.nodes);
  if (nodeNames.length === 0) return;

  // Degree centrality
  const degree: Record<string, number> = {};
  const edgeWeight: Record<string, number> = {};

  for (const edge of graph.edges) {
    degree[edge.source] = (degree[edge.source] ?? 0) + 1;
    degree[edge.target] = (degree[edge.target] ?? 0) + 1;
    edgeWeight[edge.source] = (edgeWeight[edge.source] ?? 0) + edge.weight;
    edgeWeight[edge.target] = (edgeWeight[edge.target] ?? 0) + edge.weight;
  }

  // Normalize each factor to [0, 1]
  const nodeValues = Object.values(graph.nodes);
  const maxScenes = Math.max(...nodeValues.map(n => n.sceneCount), 1);
  const maxDialogue = Math.max(...nodeValues.map(n => n.dialogueCount), 1);
  const maxDegree = Math.max(...Object.values(degree), 1);
  const maxEdgeW = Object.keys(edgeWeight).length > 0
    ? Math.max(...Object.values(edgeWeight), 1)
    : 1;

  for (const [name, node] of Object.entries(graph.nodes)) {
    const fScene = node.sceneCount / maxScenes;
    const fDialogue = node.dialogueCount / maxDialogue;
    const fDegree = (degree[name] ?? 0) / maxDegree;
    const fEdge = (edgeWeight[name] ?? 0) / maxEdgeW;
    const fType = node.entityType === 'character' ? 1.0 : 0.3;

    // Weighted composite
    node.importance =
      0.25 * fScene +
      0.25 * fDialogue +
      0.20 * fDegree +
      0.15 * fEdge +
      0.15 * fType;
  }
}

// ═══════════════════════════════════════════════════════════════════════════════
// QUERIES
// ═══════════════════════════════════════════════════════════════════════════════

/** Return top N characters by importance. */
export function getTopCharacters(graph: EntityGraph, n = 10): GraphNode[] {
  const chars = Object.values(graph.nodes).filter(node => node.entityType === 'character');
  return chars.sort((a, b) => b.importance - a.importance).slice(0, n);
}

/** Get all edges involving a character. */
export function getCharacterConnections(graph: EntityGraph, name: string): GraphEdge[] {
  return graph.edges.filter(e => e.source === name || e.target === name);
}

/** Get characters present in a specific scene. */
export function getSceneCharacters(
  graph: EntityGraph,
  scenes: SceneFrame[],
  sceneNumber: number,
): string[] {
  for (const scene of scenes) {
    if (scene.scene_number === sceneNumber) {
      return scene.characters_present;
    }
  }
  return [];
}
