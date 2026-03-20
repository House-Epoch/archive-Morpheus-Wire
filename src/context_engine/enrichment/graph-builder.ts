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
 * - Temporal arc analysis (relationship trajectories over time)
 * - Narrative role detection (protagonist, antagonist, mentor, etc.)
 * - Per-scene importance heatmaps
 * - Graph structural metrics (density, clustering, diameter, bridges)
 */

import type {
  DialogueLine,
  SceneFrame,
  GraphNode,
  GraphEdge,
  EntityGraph,
  TemporalArc,
  NarrativeRole,
  GraphMetrics,
} from '../types.js';

// ═══════════════════════════════════════════════════════════════════════════════
// SEMANTIC EDGE EXTRACTION HELPERS
// ═══════════════════════════════════════════════════════════════════════════════

/**
 * Extract possession edges (character → prop) from raw text.
 * Pattern: "Name's <thing>"
 */
function extractPossessionEdges(graph: EntityGraph, rawText: string, chars: string[]): void {
  for (const char of chars) {
    const escChar = char.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    const possRe = new RegExp(`${escChar}'s\\s+(\\w+(?:\\s+\\w+)?)`, 'gi');
    const propCounts = new Map<string, number>();

    let m: RegExpExecArray | null;
    while ((m = possRe.exec(rawText)) !== null) {
      const prop = m[1].trim();
      if (prop.length < 2) continue;
      propCounts.set(prop, (propCounts.get(prop) ?? 0) + 1);
    }

    for (const [prop, weight] of propCounts.entries()) {
      graph.edges.push({
        source: char,
        target: prop,
        weight,
        edgeType: 'possession',
        evidence: [`${char}'s ${prop} (${weight} occurrence${weight > 1 ? 's' : ''})`],
      });
    }
  }
}

/**
 * Extract containment edges (location → character) from scenes.
 * Pattern: character appears in a scene with a location.
 */
function extractContainmentEdges(graph: EntityGraph, scenes: SceneFrame[], chars: string[]): void {
  for (const scene of scenes) {
    const loc = scene.location;
    if (!loc) continue;

    for (const char of scene.characters_present) {
      graph.edges.push({
        source: loc,
        target: char,
        weight: 1,
        edgeType: 'containment',
        evidence: [`${char} present in scene at ${loc}`],
      });
    }
  }
}

/**
 * Extract authority edges (character → character) from raw text.
 * Pattern: command/instruction language like "Name orders", "Name tells"
 */
function extractAuthorityEdges(graph: EntityGraph, rawText: string, chars: string[]): void {
  const authorityPatterns = ['orders', 'commands', 'instructs', 'tells', 'directs'];

  for (const char of chars) {
    const escChar = char.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

    for (const pattern of authorityPatterns) {
      const re = new RegExp(`${escChar}\\s+${pattern}\\s+(\\w+)`, 'gi');
      let m: RegExpExecArray | null;

      while ((m = re.exec(rawText)) !== null) {
        const target = m[1];
        if (target && chars.includes(target)) {
          graph.edges.push({
            source: char,
            target,
            weight: 1,
            edgeType: 'authority',
            evidence: [`${char} ${pattern} ${target}`],
          });
        }
      }
    }
  }
}

/**
 * Extract conflict edges (character ↔ character) from raw text.
 * Pattern: conflict language like "fights", "opposes", "attacks"
 */
function extractConflictEdges(graph: EntityGraph, rawText: string, chars: string[]): void {
  const conflictPatterns = ['fights', 'attacks', 'opposes', 'battles', 'confronts'];

  for (const char of chars) {
    const escChar = char.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

    for (const pattern of conflictPatterns) {
      const re = new RegExp(`${escChar}\\s+${pattern}\\s+(\\w+)`, 'gi');
      let m: RegExpExecArray | null;

      while ((m = re.exec(rawText)) !== null) {
        const target = m[1];
        if (target && chars.includes(target)) {
          const existing = graph.edges.find(
            e => (e.source === char && e.target === target && e.edgeType === 'conflict') ||
                 (e.source === target && e.target === char && e.edgeType === 'conflict'),
          );

          if (existing) {
            existing.weight += 1;
            if (existing.evidence) existing.evidence.push(`${char} ${pattern} ${target}`);
          } else {
            graph.edges.push({
              source: char,
              target,
              weight: 1,
              edgeType: 'conflict',
              evidence: [`${char} ${pattern} ${target}`],
            });
          }
        }
      }
    }
  }
}

/**
 * Extract kinship and alliance edges (character ↔ character) from raw text.
 * Pattern: family/relationship language like "brother", "friend", "ally"
 */
function extractKinshipAllianceEdges(graph: EntityGraph, rawText: string, chars: string[]): void {
  const kinshipPatterns = ['brother', 'sister', 'father', 'mother', 'child', 'parent', 'family'];
  const alliancePatterns = ['ally', 'friend', 'companion', 'partner', 'teammate'];

  for (const char of chars) {
    const escChar = char.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

    for (const pattern of kinshipPatterns) {
      const re = new RegExp(`${escChar}'s?\\s+${pattern}\\s+(\\w+)`, 'gi');
      let m: RegExpExecArray | null;

      while ((m = re.exec(rawText)) !== null) {
        const target = m[1];
        if (target && chars.includes(target)) {
          graph.edges.push({
            source: char,
            target,
            weight: 1,
            edgeType: 'kinship',
            evidence: [`${char}'s ${pattern} ${target}`],
          });
        }
      }
    }

    for (const pattern of alliancePatterns) {
      const re = new RegExp(`${escChar}'s?\\s+${pattern}\\s+(\\w+)`, 'gi');
      let m: RegExpExecArray | null;

      while ((m = re.exec(rawText)) !== null) {
        const target = m[1];
        if (target && chars.includes(target)) {
          graph.edges.push({
            source: char,
            target,
            weight: 1,
            edgeType: 'alliance',
            evidence: [`${char}'s ${pattern} ${target}`],
          });
        }
      }
    }
  }
}

/**
 * Extract aversion edges (character X location) - entities that never co-occur.
 * Called after all positive edges are built.
 */
function extractAversionEdges(graph: EntityGraph, scenes: SceneFrame[], chars: string[]): void {
  // Stub: Identify never-co-occurring pairs
  // For now, this is minimal — could be enhanced with scene presence analysis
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
 * - Possession: entity owns/holds/carries objects
 * - Containment: locations contain entities
 * - Authority: entity commands/instructs another
 * - Conflict: entities fight/oppose each other
 * - Kinship/Alliance: family ties or cooperative relationships
 * - Aversion: entities that never co-occur despite high individual presence
 */
export function buildGraph(
  scenes: SceneFrame[],
  dialogueLines?: DialogueLine[],
  entityMetadata?: Record<string, { age?: string; gender?: string; summary?: string }>,
): EntityGraph {
  const graph: EntityGraph = {
    nodes: {},
    edges: [],
    sceneTransitions: [],
    edgesByType: {},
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
      charDialogue[dl.character] = (charDialogue[dl.character] ?? 0) + 1;
    }
  }

  // Create character nodes
  const allChars = new Set<string>(Object.keys(charScenes));
  if (dialogueLines) {
    for (const dl of dialogueLines) {
      allChars.add(dl.character);
    }
  }

  for (const char of allChars) {
    graph.nodes[char] = {
      name: char,
      entityType: 'character',
      sceneCount: charScenes[char] ?? 0,
      dialogueCount: charDialogue[char] ?? 0,
      importance: 0,
      metadata: entityMetadata?.[char],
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
      if (a.character !== b.character) {
        const key = [a.character, b.character].sort().join('|||');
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

  // ── Semantic edge types (all build from raw text)
  const rawText = scenes.map(s => s.raw_text).join('\n');

  extractPossessionEdges(graph, rawText, Array.from(allChars));
  extractContainmentEdges(graph, scenes, Array.from(allChars));
  extractAuthorityEdges(graph, rawText, Array.from(allChars));
  extractConflictEdges(graph, rawText, Array.from(allChars));
  extractKinshipAllianceEdges(graph, rawText, Array.from(allChars));

  // Aversion edges computed after all positive edges
  extractAversionEdges(graph, scenes, Array.from(allChars));

  // Build edge lookup by type
  for (const edge of graph.edges) {
    if (!(edge.edgeType in graph.edgesByType)) {
      graph.edgesByType[edge.edgeType] = [];
    }
    graph.edgesByType[edge.edgeType].push(edge);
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
// TEMPORAL ARC AND NARRATIVE STRUCTURE ANALYSIS
// ═══════════════════════════════════════════════════════════════════════════════

/**
 * Compute temporal relationship arcs across scenes.
 *
 * For each entity pair with edges, divides the story into quartiles and measures
 * edge weight per quartile to classify relationship trajectories:
 *   - stable: weight varies <20% across quartiles
 *   - growing: weight increases monotonically (>=50% increase from Q1 to Q4)
 *   - declining: weight decreases monotonically
 *   - volatile: weight changes direction 2+ times
 *   - one-shot: edges exist in only 1 quartile
 *
 * Returns array of temporal arcs with phase-by-phase intensity tracking.
 */
export function computeTemporalArcs(
  graph: EntityGraph,
  scenes: SceneFrame[],
): TemporalArc[] {
  const arcs: TemporalArc[] = [];
  const totalScenes = scenes.length;

  if (totalScenes === 0) return arcs;

  // Build entity->scenes mapping
  const entityScenes = new Map<string, Set<number>>();
  for (let i = 0; i < scenes.length; i++) {
    for (const char of scenes[i].characters_present) {
      if (!entityScenes.has(char)) entityScenes.set(char, new Set());
      entityScenes.get(char)!.add(i);
    }
  }

  // Divide scenes into quartiles
  const quartileSize = Math.ceil(totalScenes / 4);
  const quartiles: [number, number][] = [
    [0, Math.min(quartileSize - 1, totalScenes - 1)],
    [quartileSize, Math.min(quartileSize * 2 - 1, totalScenes - 1)],
    [quartileSize * 2, Math.min(quartileSize * 3 - 1, totalScenes - 1)],
    [quartileSize * 3, totalScenes - 1],
  ];

  // For each edge pair, compute temporal trajectory
  const edgePairs = new Map<string, GraphEdge[]>();
  for (const edge of graph.edges) {
    const pairKey = [edge.source, edge.target].sort().join('|||');
    if (!edgePairs.has(pairKey)) {
      edgePairs.set(pairKey, []);
    }
    edgePairs.get(pairKey)!.push(edge);
  }

  for (const [pairKey, edges] of edgePairs.entries()) {
    const [entityA, entityB] = pairKey.split('|||');

    // Compute weight per quartile for each edge type
    const phaseData: Map<string, number[]> = new Map();

    for (const edge of edges) {
      if (!phaseData.has(edge.edgeType)) {
        phaseData.set(edge.edgeType, [0, 0, 0, 0]);
      }
      const weights = phaseData.get(edge.edgeType)!;

      // Distribute edge weight across quartiles based on scene presence
      const scenesA = entityScenes.get(entityA) ?? new Set();
      const scenesB = entityScenes.get(entityB) ?? new Set();
      const commonScenes = Array.from(scenesA).filter(s => scenesB.has(s)).sort((a, b) => a - b);

      for (const sceneIdx of commonScenes) {
        const quartile = Math.min(3, Math.floor((sceneIdx / totalScenes) * 4));
        weights[quartile] += edge.weight / Math.max(1, commonScenes.length);
      }
    }

    // Analyze each edge type separately
    for (const [edgeType, weights] of phaseData.entries()) {
      const phases = quartiles.map((range, q) => ({
        sceneRange: range,
        edgeType,
        intensity: weights[q],
      }));

      // Classify trajectory
      const nonZeroWeights = weights.filter(w => w > 0);
      let trajectory: 'stable' | 'growing' | 'declining' | 'volatile' | 'one-shot';

      if (nonZeroWeights.length === 0) {
        trajectory = 'one-shot';
      } else if (nonZeroWeights.length === 1) {
        trajectory = 'one-shot';
      } else {
        const avgWeight = nonZeroWeights.reduce((a, b) => a + b, 0) / nonZeroWeights.length;
        const variance = nonZeroWeights.reduce((a, w) => a + Math.abs(w - avgWeight), 0) / nonZeroWeights.length;
        const relativeVariance = avgWeight > 0 ? variance / avgWeight : 0;

        if (relativeVariance < 0.2) {
          trajectory = 'stable';
        } else if (weights[3] >= weights[0] * 1.5 && weights.every((w, i) => i === 0 || w >= weights[i - 1] || w === 0)) {
          trajectory = 'growing';
        } else if (weights[0] >= weights[3] * 1.5 && weights.every((w, i) => i === 0 || w <= weights[i - 1] || w === 0)) {
          trajectory = 'declining';
        } else {
          trajectory = 'volatile';
        }
      }

      // Find peak scene
      let peakScene = 0;
      let peakDensity = 0;
      const scenesA = entityScenes.get(entityA) ?? new Set();
      const scenesB = entityScenes.get(entityB) ?? new Set();
      for (const scene of scenesA) {
        if (scenesB.has(scene)) {
          const sceneDensity = graph.edges.filter(
            e => (e.source === entityA && e.target === entityB) ||
                 (e.source === entityB && e.target === entityA),
          ).reduce((sum, e) => sum + e.weight, 0);
          if (sceneDensity > peakDensity) {
            peakDensity = sceneDensity;
            peakScene = scene;
          }
        }
      }

      arcs.push({
        entityA,
        entityB,
        phases,
        trajectory,
        peakScene,
      });
    }
  }

  return arcs;
}

/**
 * Detect narrative roles based on graph structure and importance metrics.
 *
 * Role detection heuristics:
 *   - Protagonist: Highest composite importance + highest dialogue degree + >60% scene presence
 *   - Antagonist: High importance + high conflict edges + appears throughout or late + high betweenness
 *   - Mentor: Connected to protagonist + higher authority edges (source) + early-to-mid scenes + lower total scenes
 *   - Ally: High co-occurrence with protagonist + alliance/kinship edges + similar temporal distribution
 *   - Catalyst: Low total scenes but HIGH betweenness + appears at narrative turning points
 *   - Background: Low importance, low connectivity, <20% scene presence
 */
export function detectNarrativeRoles(
  graph: EntityGraph,
  scenes: SceneFrame[],
  importance: Map<string, { composite: number; pagerank: number; betweenness: number; degree: number }>,
): Map<string, NarrativeRole> {
  const roles = new Map<string, NarrativeRole>();
  const nodeNames = Object.keys(graph.nodes);

  if (nodeNames.length === 0) return roles;

  // Compute scene presence
  const scenePresence = computeScenePresence(graph, scenes);
  const betweenness = computeBetweenness(graph);

  // Find dialogue degrees
  const dialogueDegree = new Map<string, number>();
  for (const name of nodeNames) {
    let count = 0;
    for (const edge of graph.edges) {
      if (edge.edgeType === 'dialogue' && (edge.source === name || edge.target === name)) {
        count++;
      }
    }
    dialogueDegree.set(name, count);
  }

  // Find protagonist (highest composite importance + dialogue + scene presence)
  let protagonist: string | null = null;
  let maxProtScore = 0;

  for (const name of nodeNames) {
    if (graph.nodes[name]?.entityType !== 'character') continue;

    const imp = importance.get(name);
    const presence = scenePresence.get(name);
    const dialDeg = dialogueDegree.get(name) ?? 0;

    if (imp && presence) {
      const protScore = imp.composite * 0.5 + (dialDeg / Math.max(1, nodeNames.length)) * 0.3 + presence.presenceRatio * 0.2;
      if (protScore > maxProtScore) {
        maxProtScore = protScore;
        protagonist = name;
      }
    }
  }

  // Detect conflict degree with protagonist
  const conflictWithProtag = new Map<string, number>();
  if (protagonist) {
    for (const edge of graph.edges) {
      if (edge.edgeType === 'conflict') {
        if (edge.source === protagonist) {
          conflictWithProtag.set(edge.target, (conflictWithProtag.get(edge.target) ?? 0) + edge.weight);
        } else if (edge.target === protagonist) {
          conflictWithProtag.set(edge.source, (conflictWithProtag.get(edge.source) ?? 0) + edge.weight);
        }
      }
    }
  }

  // Assign roles
  for (const name of nodeNames) {
    if (graph.nodes[name]?.entityType !== 'character') {
      roles.set(name, {
        role: 'background',
        confidence: 0,
        signals: ['Non-character entity'],
      });
      continue;
    }

    const imp = importance.get(name);
    const presence = scenePresence.get(name);
    const bt = betweenness.get(name) ?? 0;
    const dialDeg = dialogueDegree.get(name) ?? 0;

    if (!imp || !presence) {
      roles.set(name, {
        role: 'background',
        confidence: 0,
        signals: ['Insufficient data'],
      });
      continue;
    }

    const signals: string[] = [];
    let role: 'protagonist' | 'antagonist' | 'mentor' | 'ally' | 'catalyst' | 'background' = 'background';
    let confidence = 0;

    // Check protagonist
    if (name === protagonist) {
      role = 'protagonist';
      confidence = Math.min(1, imp.composite + presence.presenceRatio * 0.3);
      signals.push('Highest composite importance');
      signals.push(`Dialogue degree: ${dialDeg}`);
      signals.push(`Scene presence: ${(presence.presenceRatio * 100).toFixed(0)}%`);
    } else if (presence.presenceRatio < 0.2) {
      // Low scene presence
      if (bt > 0.3) {
        // High betweenness = catalyst
        role = 'catalyst';
        confidence = Math.min(0.8, bt * 0.6 + (1 - presence.presenceRatio) * 0.2);
        signals.push(`High betweenness: ${bt.toFixed(2)}`);
        signals.push(`Rare but impactful scenes`);
      } else {
        // Low presence, low betweenness = background
        role = 'background';
        confidence = 0.3;
        signals.push(`Low scene presence: ${(presence.presenceRatio * 100).toFixed(0)}%`);
      }
    } else {
      // Medium-to-high presence
      const conflictScore = conflictWithProtag.get(name) ?? 0;

      if (conflictScore > 0 && imp.composite > 0.3) {
        // Antagonist signals
        role = 'antagonist';
        confidence = Math.min(0.9, (conflictScore / 10) * 0.4 + bt * 0.3 + imp.composite * 0.3);
        signals.push(`Conflict with protagonist: ${conflictScore.toFixed(1)}`);
        signals.push(`Betweenness: ${bt.toFixed(2)}`);
      } else if (protagonist && presence.distribution[0] > presence.distribution[3]) {
        // Appears earlier = potential mentor
        const authEdges = graph.edges.filter(
          e => e.edgeType === 'authority' && e.source === name,
        ).length;

        if (authEdges > 0) {
          role = 'mentor';
          confidence = Math.min(0.7, (presence.distribution[0] / 0.3) * 0.4 + (authEdges / 3) * 0.3 + imp.composite * 0.3);
          signals.push(`Early appearance: Q1=${presence.distribution[0].toFixed(2)}`);
          signals.push(`Authority edges: ${authEdges}`);
        } else {
          role = 'ally';
          confidence = Math.min(0.7, presence.presenceRatio * 0.4 + imp.composite * 0.3 + (dialDeg / 10) * 0.3);
          signals.push(`Consistent presence: ${(presence.presenceRatio * 100).toFixed(0)}%`);
          signals.push(`Dialogue connections: ${dialDeg}`);
        }
      } else {
        role = 'ally';
        confidence = Math.min(0.7, presence.presenceRatio * 0.4 + imp.composite * 0.3 + (dialDeg / 10) * 0.3);
        signals.push(`Moderate presence: ${(presence.presenceRatio * 100).toFixed(0)}%`);
        signals.push(`Dialogue degree: ${dialDeg}`);
      }
    }

    roles.set(name, {
      role,
      confidence: Math.round(confidence * 1000) / 1000,
      signals,
    });
  }

  return roles;
}

/**
 * Compute per-scene importance heatmap for entities.
 *
 * For each entity, produces a per-scene importance array normalized to [0, 1].
 * Scene importance = (dialogue_lines * 2) + (action_mentions * 1) + (is_first_mention ? 0.5 : 0) + (in_slug ? 0.3 : 0)
 *
 * Returns Map<entityName, number[]> where array length = number of scenes.
 */
export function computeImportanceHeatmap(
  graph: EntityGraph,
  scenes: SceneFrame[],
): Map<string, number[]> {
  const heatmap = new Map<string, number[]>();
  const nodeNames = Object.keys(graph.nodes);

  // Initialize per-entity heatmap
  for (const name of nodeNames) {
    heatmap.set(name, new Array(scenes.length).fill(0));
  }

  // Track first mention per entity
  const firstMentionScene = new Map<string, number>();

  // Process each scene
  for (let sceneIdx = 0; sceneIdx < scenes.length; sceneIdx++) {
    const scene = scenes[sceneIdx];

    // Dialogue lines per character in scene
    const dialogueCount = new Map<string, number>();
    for (const line of scene.dialogue_lines) {
      dialogueCount.set(line.character, (dialogueCount.get(line.character) ?? 0) + 1);
    }

    // Action mentions per character (simple heuristic: count occurrences in raw text)
    const actionCount = new Map<string, number>();
    for (const char of scene.characters_present) {
      const actionMatches = (scene.raw_text.match(new RegExp(char, 'g')) ?? []).length;
      actionCount.set(char, Math.max(0, actionMatches - (dialogueCount.get(char) ?? 0)));
    }

    // Compute importance for each character in scene
    for (const char of scene.characters_present) {
      let importance = 0;

      // Dialogue contribution
      importance += (dialogueCount.get(char) ?? 0) * 2;

      // Action mention contribution
      importance += (actionCount.get(char) ?? 0) * 1;

      // First mention bonus
      if (!firstMentionScene.has(char)) {
        firstMentionScene.set(char, sceneIdx);
        importance += 0.5;
      }

      // Scene slug mention bonus (location presence)
      if (scene.location && char === scene.location) {
        importance += 0.3;
      }

      const hm = heatmap.get(char)!;
      hm[sceneIdx] = importance;
    }
  }

  // Normalize each entity's heatmap to [0, 1] relative to their peak
  for (const [name, hm] of heatmap.entries()) {
    const maxImportance = Math.max(...hm, 1);
    for (let i = 0; i < hm.length; i++) {
      hm[i] = maxImportance > 0 ? Math.round((hm[i] / maxImportance) * 1000) / 1000 : 0;
    }
  }

  return heatmap;
}

/**
 * Compute graph density metrics and structural properties.
 *
 * Includes:
 *   - Total nodes, edges, density
 *   - Average degree and clustering coefficient
 *   - Diameter (longest shortest path)
 *   - Connected components count
 *   - Isolated nodes (zero edges)
 *   - Bridge edges (removal increases component count)
 */
export function computeGraphMetrics(graph: EntityGraph): GraphMetrics {
  const nodeNames = Object.keys(graph.nodes);
  const N = nodeNames.length;
  const E = graph.edges.length;

  // Calculate density
  const maxEdges = (N * (N - 1)) / 2;
  const density = maxEdges > 0 ? E / maxEdges : 0;

  // Build adjacency for metric calculations
  const adj = buildAdjacency(graph);

  // Average degree
  let totalDegree = 0;
  for (const neighbors of adj.values()) {
    totalDegree += neighbors.size;
  }
  const avgDegree = N > 0 ? totalDegree / N : 0;

  // Clustering coefficient per node
  let totalCC = 0;
  let ccCount = 0;

  for (const [node, neighbors] of adj.entries()) {
    const k = neighbors.size;
    if (k < 2) continue;

    let triangles = 0;
    const neighborArray = Array.from(neighbors.keys());

    for (let i = 0; i < neighborArray.length; i++) {
      for (let j = i + 1; j < neighborArray.length; j++) {
        const ni = neighborArray[i];
        const nj = neighborArray[j];
        if (adj.get(ni)?.has(nj)) {
          triangles++;
        }
      }
    }

    const possibleTriangles = (k * (k - 1)) / 2;
    const cc = possibleTriangles > 0 ? triangles / possibleTriangles : 0;
    totalCC += cc;
    ccCount++;
  }

  const avgClusteringCoeff = ccCount > 0 ? totalCC / ccCount : 0;

  // Diameter (BFS from each node, find longest shortest path)
  let diameter = 0;

  for (const startNode of nodeNames) {
    const visited = new Set<string>();
    const queue: [string, number][] = [[startNode, 0]];
    visited.add(startNode);

    while (queue.length > 0) {
      const [node, dist] = queue.shift()!;
      if (dist > diameter) diameter = dist;

      const neighbors = adj.get(node);
      if (neighbors) {
        for (const neighbor of neighbors.keys()) {
          if (!visited.has(neighbor)) {
            visited.add(neighbor);
            queue.push([neighbor, dist + 1]);
          }
        }
      }
    }
  }

  // Connected components
  const visited = new Set<string>();
  let componentCount = 0;

  for (const node of nodeNames) {
    if (visited.has(node)) continue;

    componentCount++;
    const queue = [node];
    visited.add(node);

    while (queue.length > 0) {
      const current = queue.shift()!;
      const neighbors = adj.get(current);
      if (neighbors) {
        for (const neighbor of neighbors.keys()) {
          if (!visited.has(neighbor)) {
            visited.add(neighbor);
            queue.push(neighbor);
          }
        }
      }
    }
  }

  // Isolated nodes
  const isolatedNodes: string[] = [];
  for (const name of nodeNames) {
    const neighbors = adj.get(name);
    if (!neighbors || neighbors.size === 0) {
      isolatedNodes.push(name);
    }
  }

  // Bridge edges detection (Tarjan-like approach)
  const bridgeEdges: Array<{ source: string; target: string }> = [];

  for (const edge of graph.edges) {
    // Temporarily remove edge
    const adjCopy = new Map<string, Set<string>>();
    for (const [node, neighbors] of adj.entries()) {
      adjCopy.set(node, new Set(neighbors.keys()));
    }

    const source = adjCopy.get(edge.source);
    const target = adjCopy.get(edge.target);
    if (source) source.delete(edge.target);
    if (target) target.delete(edge.source);

    // Count components in modified graph
    const visitedMod = new Set<string>();
    let componentCountMod = 0;

    for (const node of nodeNames) {
      if (visitedMod.has(node)) continue;

      componentCountMod++;
      const queue = [node];
      visitedMod.add(node);

      while (queue.length > 0) {
        const current = queue.shift()!;
        const neighbors = adjCopy.get(current);
        if (neighbors) {
          for (const neighbor of neighbors) {
            if (!visitedMod.has(neighbor)) {
              visitedMod.add(neighbor);
              queue.push(neighbor);
            }
          }
        }
      }
    }

    // If component count increased, this is a bridge
    if (componentCountMod > componentCount) {
      bridgeEdges.push({ source: edge.source, target: edge.target });
    }
  }

  return {
    totalNodes: N,
    totalEdges: E,
    density: Math.round(density * 1000) / 1000,
    avgDegree: Math.round(avgDegree * 1000) / 1000,
    avgClusteringCoeff: Math.round(avgClusteringCoeff * 1000) / 1000,
    diameter,
    components: componentCount,
    isolatedNodes,
    bridgeEdges,
  };
}

// ═══════════════════════════════════════════════════════════════════════════════
// GRAPH ANALYSIS HELPERS
// ═══════════════════════════════════════════════════════════════════════════════

/**
 * Build adjacency map from EntityGraph edges (bidirectional, weighted).
 * Internal helper for all graph algorithms.
 */
function buildAdjacency(graph: EntityGraph): Map<string, Map<string, number>> {
  const adj = new Map<string, Map<string, number>>();

  // Seed all nodes (including isolated ones)
  for (const name of Object.keys(graph.nodes)) {
    if (!adj.has(name)) adj.set(name, new Map());
  }

  for (const edge of graph.edges) {
    if (!adj.has(edge.source)) adj.set(edge.source, new Map());
    if (!adj.has(edge.target)) adj.set(edge.target, new Map());

    const fwd = adj.get(edge.source)!;
    fwd.set(edge.target, (fwd.get(edge.target) ?? 0) + edge.weight);

    const rev = adj.get(edge.target)!;
    rev.set(edge.source, (rev.get(edge.source) ?? 0) + edge.weight);
  }

  return adj;
}

/**
 * Betweenness Centrality — bridge character detection.
 * Used internally by narrative role detection.
 */
function computeBetweenness(graph: EntityGraph): Map<string, number> {
  const adj = buildAdjacency(graph);
  const nodeNames = Array.from(adj.keys());
  const N = nodeNames.length;
  const cb = new Map<string, number>();

  for (const name of nodeNames) cb.set(name, 0);
  if (N <= 2) return cb;

  // Brandes' algorithm
  for (const s of nodeNames) {
    const stack: string[] = [];
    const pred = new Map<string, string[]>();
    const sigma = new Map<string, number>();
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

      const neighbors = adj.get(v);
      if (!neighbors) continue;

      for (const w of neighbors.keys()) {
        if (dist.get(w)! < 0) {
          queue.push(w);
          dist.set(w, dist.get(v)! + 1);
        }
        if (dist.get(w) === dist.get(v)! + 1) {
          sigma.set(w, sigma.get(w)! + sigma.get(v)!);
          pred.get(w)!.push(v);
        }
      }
    }

    // Back-propagation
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
    for (const [name, score] of cb.entries()) {
      cb.set(name, score / normFactor);
    }
  }

  return cb;
}

/**
 * Scene Presence — temporal positioning of entities across scenes.
 * Used internally by narrative role detection.
 */
function computeScenePresence(
  graph: EntityGraph,
  scenes: SceneFrame[],
): Map<string, {
  firstScene: number;
  lastScene: number;
  presenceRatio: number;
  distribution: number[];
}> {
  const result = new Map<string, {
    firstScene: number;
    lastScene: number;
    presenceRatio: number;
    distribution: number[];
  }>();

  const totalScenes = scenes.length;
  if (totalScenes === 0) return result;

  // Build entity -> scene set
  const entityScenes = new Map<string, Set<number>>();

  for (let i = 0; i < scenes.length; i++) {
    const scene = scenes[i];
    for (const char of scene.characters_present) {
      if (!entityScenes.has(char)) entityScenes.set(char, new Set());
      entityScenes.get(char)!.add(i);
    }
  }

  for (const [entity, sceneSet] of entityScenes.entries()) {
    const sceneIndices = Array.from(sceneSet).sort((a, b) => a - b);
    const firstScene = sceneIndices[0];
    const lastScene = sceneIndices[sceneIndices.length - 1];
    const presenceRatio = sceneIndices.length / totalScenes;

    // Distribution across 4 quartiles
    const distribution = [0, 0, 0, 0];
    for (const idx of sceneIndices) {
      const quartile = Math.min(3, Math.floor((idx / totalScenes) * 4));
      distribution[quartile]++;
    }
    // Normalize by scenes per quartile
    const quartileSize = Math.ceil(totalScenes / 4);
    for (let q = 0; q < 4; q++) {
      distribution[q] = quartileSize > 0
        ? Math.round((distribution[q] / quartileSize) * 1000) / 1000
        : 0;
    }

    result.set(entity, { firstScene, lastScene, presenceRatio, distribution });
  }

  return result;
}

// ═══════════════════════════════════════════════════════════════════════════════
// CONFIDENCE PROPAGATION + DEDUP
// ═══════════════════════════════════════════════════════════════════════════════

/**
 * Propagate confidence scores through graph edges.
 *
 * Entities connected to high-confidence entities get a confidence boost
 * proportional to edge weight. Isolated or weakly-connected entities
 * get penalized. Runs iteratively until convergence (max 5 rounds).
 *
 * Mutates node importance in-place.
 */
export function propagateConfidence(
  graph: EntityGraph,
  initialConfidence: Map<string, number>,
  dampingFactor = 0.85,
  maxIterations = 5,
): Map<string, number> {
  const confidence = new Map<string, number>(initialConfidence);
  const nodeNames = Object.keys(graph.nodes);

  if (nodeNames.length === 0) return confidence;

  // Initialize any missing nodes
  for (const name of nodeNames) {
    if (!confidence.has(name)) {
      confidence.set(name, graph.nodes[name].importance || 0.5);
    }
  }

  const adj = buildAdjacency(graph);

  for (let iter = 0; iter < maxIterations; iter++) {
    const prevConfidence = new Map<string, number>(confidence);
    let maxDelta = 0;

    for (const node of nodeNames) {
      const neighbors = adj.get(node);
      if (!neighbors || neighbors.size === 0) {
        // Isolated node: slight decay
        const prev = prevConfidence.get(node) ?? 0.5;
        confidence.set(node, prev * 0.95);
        continue;
      }

      // Sum neighbor contributions weighted by edge weight
      let neighborSum = 0;
      let totalWeight = 0;

      for (const [neighbor, weight] of neighbors.entries()) {
        const neighborConf = prevConfidence.get(neighbor) ?? 0.5;
        neighborSum += neighborConf * weight;
        totalWeight += weight;
      }

      const avgNeighborConf = totalWeight > 0 ? neighborSum / totalWeight : 0;
      const selfConf = prevConfidence.get(node) ?? 0.5;

      // Damped update: blend self confidence with neighbor average
      const newConf = dampingFactor * selfConf + (1 - dampingFactor) * avgNeighborConf;
      const clamped = Math.max(0, Math.min(1, newConf));
      confidence.set(node, Math.round(clamped * 1000) / 1000);

      maxDelta = Math.max(maxDelta, Math.abs(clamped - selfConf));
    }

    // Converged if max change < 0.001
    if (maxDelta < 0.001) break;
  }

  // Write back to node importance
  for (const [name, conf] of confidence.entries()) {
    if (graph.nodes[name]) {
      graph.nodes[name].importance = conf;
    }
  }

  return confidence;
}

/**
 * Detect noise clusters — weakly-connected subgraphs of low-confidence entities.
 *
 * A noise cluster is a connected component where:
 * - All members have importance < threshold (default 0.2)
 * - The component has <= maxSize members (default 3)
 * - No member has dialogue edges
 *
 * Returns array of entity name arrays, each representing a noise cluster.
 */
export function detectNoiseClusters(
  graph: EntityGraph,
  threshold = 0.2,
  maxSize = 3,
): string[][] {
  const adj = buildAdjacency(graph);
  const nodeNames = Object.keys(graph.nodes);
  const visited = new Set<string>();
  const noiseClusters: string[][] = [];

  for (const startNode of nodeNames) {
    if (visited.has(startNode)) continue;

    // BFS to find connected component
    const component: string[] = [];
    const queue = [startNode];
    visited.add(startNode);

    while (queue.length > 0) {
      const node = queue.shift()!;
      component.push(node);

      const neighbors = adj.get(node);
      if (neighbors) {
        for (const neighbor of neighbors.keys()) {
          if (!visited.has(neighbor)) {
            visited.add(neighbor);
            queue.push(neighbor);
          }
        }
      }
    }

    // Check if this component qualifies as noise
    if (component.length > maxSize) continue;

    const allLowConfidence = component.every(
      name => (graph.nodes[name]?.importance ?? 0) < threshold,
    );
    if (!allLowConfidence) continue;

    // Check no dialogue edges
    const hasDialogue = component.some(name =>
      graph.edges.some(
        e => e.edgeType === 'dialogue' && (e.source === name || e.target === name),
      ),
    );
    if (hasDialogue) continue;

    noiseClusters.push(component);
  }

  return noiseClusters;
}

/**
 * Detect potential aliases using graph structure.
 *
 * Two entities are alias candidates if:
 * - They never co-occur in the same scene (aversion pattern)
 * - They share many of the same neighbors (Jaccard similarity > 0.5)
 * - At least one has low scene count relative to the other
 *
 * Returns array of [entityA, entityB, confidence] tuples.
 */
export function detectGraphAliases(
  graph: EntityGraph,
  scenes: SceneFrame[],
): Array<[string, string, number]> {
  const aliases: Array<[string, string, number]> = [];
  const adj = buildAdjacency(graph);
  const charNames = Object.keys(graph.nodes).filter(
    n => graph.nodes[n].entityType === 'character',
  );

  // Build scene presence sets
  const scenePresence = new Map<string, Set<number>>();
  for (let i = 0; i < scenes.length; i++) {
    for (const char of scenes[i].characters_present) {
      if (!scenePresence.has(char)) scenePresence.set(char, new Set());
      scenePresence.get(char)!.add(i);
    }
  }

  for (let i = 0; i < charNames.length; i++) {
    for (let j = i + 1; j < charNames.length; j++) {
      const a = charNames[i];
      const b = charNames[j];

      // Check never co-occur
      const scenesA = scenePresence.get(a) ?? new Set();
      const scenesB = scenePresence.get(b) ?? new Set();
      const cooccur = Array.from(scenesA).some(s => scenesB.has(s));
      if (cooccur) continue;

      // Check neighbor overlap (Jaccard similarity)
      const neighborsA = new Set(adj.get(a)?.keys() ?? []);
      const neighborsB = new Set(adj.get(b)?.keys() ?? []);

      if (neighborsA.size === 0 && neighborsB.size === 0) continue;

      let intersection = 0;
      for (const n of neighborsA) {
        if (neighborsB.has(n)) intersection++;
      }

      const union = new Set([...neighborsA, ...neighborsB]).size;
      const jaccard = union > 0 ? intersection / union : 0;

      if (jaccard < 0.5) continue;

      // Check scene count ratio (one should be much lower than the other)
      const countA = graph.nodes[a]?.sceneCount ?? 0;
      const countB = graph.nodes[b]?.sceneCount ?? 0;
      const ratio = Math.min(countA, countB) / Math.max(countA, countB, 1);

      // Alias confidence based on jaccard and inverse ratio
      const confidence = Math.round((jaccard * 0.6 + (1 - ratio) * 0.4) * 1000) / 1000;

      if (confidence > 0.4) {
        aliases.push([a, b, confidence]);
      }
    }
  }

  return aliases.sort((a, b) => b[2] - a[2]);
}

/**
 * Infer entity types from graph structure when NER classification is uncertain.
 *
 * Heuristics:
 * - Entities with dialogue edges → character
 * - Entities that are only containment targets → character (contained in location)
 * - Entities that are only containment sources → location
 * - Entities with authority/conflict edges → character
 * - Entities with possession edges as source → character
 * - Entities with high co-occurrence but no dialogue → location (setting)
 *
 * Mutates graph nodes in-place. Returns count of type changes.
 */
export function inferTypesFromGraph(graph: EntityGraph): number {
  let changes = 0;

  for (const [name, node] of Object.entries(graph.nodes)) {
    // Only infer for uncertain or when evidence is strong enough to override
    const relatedEdges = graph.edges.filter(
      e => e.source === name || e.target === name,
    );

    if (relatedEdges.length === 0) continue;

    // Count edge types
    const hasDialogue = relatedEdges.some(e => e.edgeType === 'dialogue');
    const hasAuthority = relatedEdges.some(
      e => e.edgeType === 'authority' && e.source === name,
    );
    const hasConflict = relatedEdges.some(e => e.edgeType === 'conflict');
    const hasPossessionAsSource = relatedEdges.some(
      e => e.edgeType === 'possession' && e.source === name,
    );
    const isContainmentSource = relatedEdges.some(
      e => e.edgeType === 'containment' && e.source === name,
    );
    const isContainmentTarget = relatedEdges.some(
      e => e.edgeType === 'containment' && e.target === name,
    );

    let inferredType: 'character' | 'location' | null = null;

    // Strong character signals
    if (hasDialogue || hasAuthority || hasConflict || hasPossessionAsSource) {
      inferredType = 'character';
    }
    // Containment source = location
    else if (isContainmentSource && !isContainmentTarget) {
      inferredType = 'location';
    }
    // Containment target only = character (someone inside a location)
    else if (isContainmentTarget && !isContainmentSource) {
      inferredType = 'character';
    }
    // High co-occurrence, no dialogue = likely location/setting
    else if (node.dialogueCount === 0 && node.sceneCount > 2) {
      inferredType = 'location';
    }

    if (inferredType && inferredType !== node.entityType) {
      node.entityType = inferredType;
      changes++;
    }
  }

  return changes;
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
