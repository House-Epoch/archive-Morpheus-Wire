/**
 * Context Engine — Unified Pipeline Orchestrator
 *
 * Wires all stages of the context pipeline:
 * 1. Parse script -> SceneFrame[]
 * 2. Extract entities -> EntityProfile[]
 * 3. Resolve + deduplicate -> ResolveResult
 * 4. Enrich entities -> EnrichedEntity[]
 * 5. Build graph -> EntityGraph
 * 6. Infer composition -> CompositionResult[]
 * 7. Map glyphs -> prompt fragments
 */

import { parseScriptAuto } from './extraction/scene-parser.js';
import { extractAllEntities } from './extraction/entity-extractor.js';
import { runResolve } from './extraction/resolve-pipeline.js';
import { EntityEnricher } from './enrichment/entity-enricher.js';
import { buildGraph } from './enrichment/graph-builder.js';
import { CompositionEngine } from './structure/composition-engine.js';

import type {
  SceneFrame,
  ScriptFormat,
  ResolveResult,
  EnrichedEntity,
  EntityGraph,
  CompositionResult,
} from './types.js';

export interface ContextEngineOptions {
  apiKey?: string;
}

export interface ContextEngineResult {
  format: ScriptFormat;
  scenes: SceneFrame[];
  resolveResult: ResolveResult;
  enrichedEntities: Record<string, EnrichedEntity>;
  graph: EntityGraph;
  compositionResults: CompositionResult[];
}

export class ContextEngine {
  private enricher: EntityEnricher;
  private compositionEngine: CompositionEngine;

  constructor(private opts: ContextEngineOptions = {}) {
    this.enricher = new EntityEnricher(opts.apiKey);
    this.compositionEngine = new CompositionEngine();
  }

  /**
   * Run the full context pipeline on a script.
   */
  async run(scriptText: string): Promise<ContextEngineResult> {
    // Stage 1: Parse script into scenes
    const [format, scenes] = parseScriptAuto(scriptText);
    console.log(`[ENGINE] Parsed ${scenes.length} scenes (format=${format})`);

    // Stage 2: Extract entity candidates
    const allChars = [...new Set(scenes.flatMap(s => s.characters_present))];
    const allLocs = [...new Set(scenes.map(s => s.location).filter(Boolean))];
    const entityFieldsMap = extractAllEntities(scriptText, allChars, allLocs);

    // Build minimal candidates for resolve
    const candidates = Object.keys(entityFieldsMap).map(name => ({
      name,
      mentionCount: 1,
      contexts: [],
      entityType: entityFieldsMap[name].entityType || 'unknown',
    }));
    console.log(`[ENGINE] Extracted ${candidates.length} entity candidates`);

    // Stage 3: Resolve + deduplicate
    const resolveResult = runResolve(candidates, scriptText);
    console.log(`[ENGINE] Confirmed ${resolveResult.confirmed.length} entities`);

    // Stage 4: Enrich entities
    const enrichedEntities = await this.enricher.enrich(scriptText, scenes);
    console.log(`[ENGINE] Enriched ${Object.keys(enrichedEntities).length} entities`);

    // Stage 5: Build entity graph
    const graph = buildGraph(scenes);
    console.log(`[ENGINE] Built graph: ${Object.keys(graph.nodes).length} nodes, ${graph.edges.length} edges`);

    // Stage 6: Infer composition per scene
    const compositionResults = scenes.map((scene, idx) =>
      this.compositionEngine.inferComposition(scene, scenes, idx),
    );
    console.log(`[ENGINE] Inferred composition for ${compositionResults.length} scenes`);

    return {
      format,
      scenes,
      resolveResult,
      enrichedEntities,
      graph,
      compositionResults,
    };
  }
}
