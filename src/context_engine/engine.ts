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
import {
  buildFramePrompt,
  type SceneFrame as PrompterSceneFrame,
  type EntityFields as PrompterEntityFields,
  type FramePromptResult,
} from './glyphs/auto-prompter.js';

import type {
  SceneFrame,
  ScriptFormat,
  ResolveResult,
  EnrichedEntity,
  EntityGraph,
  CompositionResult,
  EntityFields,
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

export interface ScenePromptResult {
  sceneNumber: number;
  sceneHeading: string;
  frames: FramePromptResult[];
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

  /**
   * Full pipeline: script text → list of scene prompts with glyph strings.
   *
   * Port of Python script_to_prompts(). Chains: scene parser → entity
   * extraction → resolve → graph → composition → buildFramePrompt() per scene.
   */
  async scriptToPrompts(scriptText: string): Promise<ScenePromptResult[]> {
    const { scenes } = await this.run(scriptText);
    if (scenes.length === 0) return [];

    // Extract entity fields directly (run() enriches but we need raw fields for glyph mapping)
    const allChars = [...new Set(scenes.flatMap(s => s.characters_present))];
    const allLocs = [...new Set(scenes.map(s => s.location).filter(Boolean))];
    const entityFieldsMap = extractAllEntities(scriptText, allChars, allLocs);

    // Convert types.ts EntityFields → auto-prompter EntityFields
    const prompterFields: Record<string, PrompterEntityFields> = {};
    for (const [name, ef] of Object.entries(entityFieldsMap)) {
      prompterFields[name] = toPrompterEntityFields(ef);
    }

    // Convert types.ts SceneFrame[] → auto-prompter SceneFrame[]
    const prompterScenes = scenes.map(toPrompterSceneFrame);

    // Build one frame prompt per scene
    const results: ScenePromptResult[] = [];
    for (let si = 0; si < scenes.length; si++) {
      const frame = buildFramePrompt(prompterScenes[si], prompterFields, si);
      results.push({
        sceneNumber: scenes[si].scene_number,
        sceneHeading: scenes[si].scene_heading,
        frames: [frame],
      });
    }

    console.log(`[ENGINE] Generated prompts for ${results.length} scenes`);
    return results;
  }
}

// ─── Converters ──────────────────────────────────────────────────────────────

function toPrompterSceneFrame(s: SceneFrame): PrompterSceneFrame {
  return {
    sceneNumber: s.scene_number,
    sceneHeading: s.scene_heading,
    intExt: s.int_ext,
    location: s.location,
    timeOfDay: s.time_of_day,
    actionDescription: s.action_description,
    charactersPresent: s.characters_present,
    dialogueLines: s.dialogue_lines.map(dl => ({
      character: dl.character,
      text: dl.text,
    })),
    moodKeywords: s.mood_keywords,
  };
}

function toPrompterEntityFields(ef: EntityFields): PrompterEntityFields {
  return {
    hairLength: ef.hairLength ?? undefined,
    hairStyle: ef.hairStyle ?? undefined,
    hairColor: ef.hairColor ?? undefined,
    build: ef.build ?? undefined,
    skin: ef.skin ?? undefined,
    clothing: ef.clothing,
    clothingStyle: ef.clothingStyle ?? undefined,
    props: ef.props,
    era: ef.era ?? undefined,
    rawDescription: ef.rawDescription,
  };
}
